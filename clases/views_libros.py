"""Pantallas de los libros que dan clase.

Vistas finas: todo lo que decide algo vive en `clases.libros_de_grupo`. Aquí solo
se comprueba el permiso, se traduce el POST y se pinta.

El permiso es siempre el mismo y por eso está en un solo sitio: manda el grupo,
no el profesor. La selección y el orden de un libro son del grupo (decisión del
principal, 2026-09-08), así que cualquier profesor del grupo ve y toca lo mismo.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from wagtail.models import Page

from clases import escaleras, libros_de_grupo
from clases.models import (
    ClassSession,
    ClassSessionItem,
    Escalera,
    Group,
    GroupBook,
    GroupBookItem,
)
from martina_bescos_app.users.permisos import es_profesor, grupo_del_profesor


def _grupo_del_profesor(request, group_id, incluir_plantillas=False):
    """Delega en `users.permisos`, que es donde vive la única comprobación.

    Se conserva el nombre local porque lo usan quince vistas de este fichero y
    porque toma `request`, que es lo cómodo aquí.
    """
    return grupo_del_profesor(request.user, group_id, incluir_plantillas)


def _libro_del_profesor(request, pk):
    """Vale igual para un libro de una clase y para uno de una plantilla.

    Es lo que permite que «Asignar un libro» y «Elegir elementos» sirvan para
    las dos cosas sin duplicar una sola línea: si el libro cuelga de algo tuyo,
    lo editas, sea clase o plantilla.
    """
    group_book = get_object_or_404(GroupBook.objects.select_related("group", "libro"), pk=pk)
    _grupo_del_profesor(request, group_book.group_id, incluir_plantillas=True)
    return group_book


# =============================================================================
# ASIGNAR LIBROS A UN GRUPO
# =============================================================================


@login_required
@user_passes_test(es_profesor)
def group_books_index(request, group_id):
    """Los libros del grupo, por secciones, con su avance.

    La misma pantalla sirve para una plantilla de nivel: montar «lo que se da en
    tercero» es exactamente asignar libros y elegir elementos.
    """
    grupo = _grupo_del_profesor(request, group_id, incluir_plantillas=True)

    asignados = []
    for group_book in libros_de_grupo.libros_activos(grupo):
        vistos, total = libros_de_grupo.progreso(group_book)
        asignados.append(
            {
                "group_book": group_book,
                "vistos": vistos,
                "total": total,
                "porcentaje": round(100 * vistos / total) if total else 0,
            }
        )

    inactivos = grupo.books.filter(activo=False).select_related("libro")
    ya_asignados = set(grupo.books.values_list("libro_id", flat=True))
    disponibles = [
        libro for libro in libros_de_grupo.libros_disponibles() if libro.pk not in ya_asignados
    ]

    return render(
        request,
        "clases/group_books/index.html",
        {
            "group": grupo,
            "asignados": asignados,
            "inactivos": inactivos,
            "disponibles": disponibles,
            "secciones": GroupBook.SECCIONES,
            "modos": GroupBook.MODOS,
            # Fase 93: la escalera de cada libro se elige aquí, donde se lee.
            "escaleras": Escalera.objects.all(),
        },
    )


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def group_book_add(request, group_id):
    """Asigna un libro al grupo. No crea ni una fila de material."""
    grupo = _grupo_del_profesor(request, group_id, incluir_plantillas=True)
    libro = get_object_or_404(Page, pk=request.POST.get("libro"))
    seccion = request.POST.get("seccion")
    modo = request.POST.get("modo", GroupBook.SECUENCIAL)

    if seccion not in dict(GroupBook.SECCIONES):
        messages.error(request, "Esa sección no existe.")
        return redirect("clases:group_books_index", group_id=grupo.pk)

    group_book, creado = GroupBook.objects.get_or_create(
        group=grupo,
        libro=libro,
        defaults={
            "seccion": seccion,
            "modo": modo,
            "added_by": request.user,
            # Fase 93: las canciones nacen con su escalera; el resto se elige a mano.
            "escalera": escaleras.por_defecto(seccion),
        },
    )
    if creado:
        messages.success(request, f"«{libro.title}» asignado a {grupo.name}.")
    else:
        messages.info(request, f"«{libro.title}» ya estaba asignado a {grupo.name}.")
    return redirect("clases:group_book_items", pk=group_book.pk)


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def group_book_update(request, pk):
    """Cambia sección, modo o si sigue activo."""
    group_book = _libro_del_profesor(request, pk)

    seccion = request.POST.get("seccion")
    if seccion in dict(GroupBook.SECCIONES):
        group_book.seccion = seccion
    modo = request.POST.get("modo")
    if modo in dict(GroupBook.MODOS):
        group_book.modo = modo
    if "escalera" in request.POST:
        # Vacío = sin escalera: el libro vuelve a comportarse como antes.
        valor = request.POST.get("escalera", "")
        group_book.escalera = Escalera.objects.filter(pk=valor).first() if valor else None
    if "activo" in request.POST:
        group_book.activo = request.POST.get("activo") == "1"
    group_book.save()

    messages.success(request, f"«{group_book.libro.title}» actualizado.")
    return redirect("clases:group_books_index", group_id=group_book.group_id)


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def group_book_remove(request, pk):
    """Quita el libro del grupo. Se lleva su avance, y por eso se avisa antes."""
    group_book = _libro_del_profesor(request, pk)
    group_id, titulo = group_book.group_id, group_book.libro.title
    group_book.delete()
    messages.success(request, f"«{titulo}» ya no está asignado a este grupo.")
    return redirect("clases:group_books_index", group_id=group_id)


# =============================================================================
# ELEGIR Y ORDENAR LOS ELEMENTOS DE UN LIBRO PARA UN GRUPO
# =============================================================================


@login_required
@user_passes_test(es_profesor)
def group_book_items(request, pk):
    """Qué elementos del libro se ven con este grupo, y en qué orden."""
    group_book = _libro_del_profesor(request, pk)
    filas = libros_de_grupo.enumerar(group_book)
    vistos, total = libros_de_grupo.progreso(group_book)

    # Agrupado por capítulo para poder encender y apagar capítulos enteros.
    # Se hace aquí y no con `{% regroup %}` porque ese exige que la lista venga
    # ordenada por la clave, y tras recolocar a mano los capítulos pueden quedar
    # entrelazados; agrupar en la vista respeta el orden y no pierde ninguno.
    bloques, indice = [], {}
    for fila in filas:
        capitulo = fila["capitulo"]
        clave = capitulo.pk if capitulo else None
        if clave not in indice:
            indice[clave] = len(bloques)
            bloques.append({"capitulo": capitulo, "filas": [], "encendidos": 0})
        bloque = bloques[indice[clave]]
        bloque["filas"].append(fila)
        if fila["item"] is None or fila["item"].incluido:
            bloque["encendidos"] += 1

    return render(
        request,
        "clases/group_books/items.html",
        {
            "group": group_book.group,
            "group_book": group_book,
            "filas": filas,
            "bloques": bloques,
            "encendidos": sum(
                1 for f in filas if f["item"] is None or f["item"].incluido
            ),
            "vistos": vistos,
            "total": total,
        },
    )


def _fila_de(group_book, tipo_id, objeto_id):
    """La fila de `enumerar` que corresponde a un medio concreto."""
    for fila in libros_de_grupo.enumerar(group_book):
        if fila["tipo"].pk == tipo_id and fila["objeto"].pk == objeto_id:
            return fila
    return None


def _alternar_marca(group_book, tipo_id, objeto_id, campo, clave=None):
    """Le da la vuelta a `incluido`, `a_casa` o `visto`, y devuelve la fila nueva.

    Los tres son reversibles: se dan toques por error, y sin vuelta atrás se
    deja de marcar por miedo.

    Vive aparte de la vista porque hay DOS pantallas que marcan lo mismo sobre
    el mismo `GroupBookItem` —la de elegir elementos de un libro y la de
    preparar la clase— y cada una pinta su propia fila. Con la decisión copiada
    en las dos, acabarían marcando cosas distintas.
    """
    fila = _fila_de(group_book, tipo_id, objeto_id)
    if fila is None:
        return None

    item = fila["item"]
    if campo == "incluido":
        cambios = {"incluido": not (item.incluido if item else True)}
    elif campo == "a_casa":
        cambios = {"a_casa": not (item.a_casa if item else False)}
    elif campo == "visto":
        ya = item is not None and item.estado == GroupBookItem.VISTO
        cambios = {"estado": GroupBookItem.PENDIENTE if ya else GroupBookItem.VISTO}
    elif campo == "peldano" and clave:
        # Fase 93: una casilla de la escalera. Marcar o desmarcar ESE peldaño;
        # el visto se deriva en `escaleras.fijar` (completa ⇒ visto).
        trabajados = list(item.peldanos) if item else []
        nuevos = (
            [c for c in trabajados if c != clave] if clave in trabajados else trabajados + [clave]
        )
        escaleras.fijar(group_book, fila["objeto"], fila["capitulo"], nuevos)
        cambios = {}
    else:
        cambios = {}

    if cambios:
        item, _ = libros_de_grupo.excepcion(
            group_book, fila["objeto"], capitulo=fila["capitulo"], **cambios
        )
        # La casita, marcada o quitada fuera de clase: si el elemento ya está en
        # alguna clase del grupo, baja o se retira ya.
        if "a_casa" in cambios:
            libros_de_grupo.sincronizar_a_casa(item)

    return _fila_de(group_book, tipo_id, objeto_id)


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def group_book_item_toggle(request, pk):
    """Cambia una propiedad de un elemento para este grupo. Devuelve su fila."""
    group_book = _libro_del_profesor(request, pk)
    tipo_id = int(request.POST.get("content_type"))
    objeto_id = int(request.POST.get("object_id"))

    fila = _alternar_marca(
        group_book, tipo_id, objeto_id, request.POST.get("campo"), request.POST.get("clave")
    )
    if fila is None:
        return render(request, "clases/group_books/partials/fila.html", {})
    vistos, total = libros_de_grupo.progreso(group_book)
    return render(
        request,
        "clases/group_books/partials/fila.html",
        {
            "group_book": group_book,
            "fila": fila,
            # `oob` hace que la respuesta arrastre también el contador: sin esto
            # la fila decía "visto" y el contador seguía en cero.
            "oob": True,
            "vistos": vistos,
            "total": total,
        },
    )


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def preparar_marca(request, pk):
    """Marca visto o para casa desde la pantalla de preparar la clase.

    **Qué resuelve.** El motor propone lo siguiente pendiente de cada libro, y
    hasta ahora la única forma de decirle «esto ya está, no me lo vuelvas a
    ofrecer» era meterlo en una clase y darlo por visto allí. Con muchos grupos
    a ritmos distintos eso obliga a pasar por la clase cosas que no se van a
    dar. Aquí la decisión se toma al preparar, y es POR GRUPO: cada `GroupBook`
    lleva su propio avance, así que 3-FH y 3-EA pueden ir por sitios distintos
    del mismo libro.

    Escribe exactamente donde escribe la otra pantalla —una fila de excepción en
    `GroupBookItem`— y por eso comparte motor con `group_book_item_toggle`. Lo
    único distinto es la fila que se devuelve, porque cada pantalla pinta la
    suya.
    """
    group_book = _libro_del_profesor(request, pk)
    fila = _alternar_marca(
        group_book,
        int(request.POST.get("content_type")),
        int(request.POST.get("object_id")),
        request.POST.get("campo"),
    )
    return render(
        request,
        "clases/class_sessions/partials/marcas.html",
        {"group_book": group_book, "fila": fila},
    )


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def group_book_bulk(request, pk):
    """Encender o apagar muchos elementos de una vez.

    Recarga la página entera en vez de devolver fragmentos: un «apagar capítulo»
    cambia veinte filas, y coserlas una a una por HTMX es más código y más sitios
    donde quedarse a medias que volver a pintar la lista.
    """
    group_book = _libro_del_profesor(request, pk)
    accion = request.POST.get("accion", "")

    clave = None
    if accion == "desde_aqui":
        clave = (int(request.POST["content_type"]), int(request.POST["object_id"]))
    elif accion.startswith("capitulo_"):
        clave = int(request.POST["capitulo"])

    cambiados = libros_de_grupo.marcar_en_bloque(group_book, accion, clave)

    if cambiados:
        messages.success(
            request,
            f"{cambiados} elemento{'s' if cambiados != 1 else ''} "
            f"cambiado{'s' if cambiados != 1 else ''}.",
        )
    else:
        messages.info(request, "No había nada que cambiar: ya estaba así.")
    return redirect("clases:group_book_items", pk=group_book.pk)


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def group_book_item_move(request, pk):
    """Sube o baja un elemento en el orden de ESTE grupo.

    Botones en vez de arrastrar: la clase se da con el iPad, y arrastrar en
    táctil dentro de una lista larga con scroll pelea con el propio scroll.
    """
    group_book = _libro_del_profesor(request, pk)
    tipo_id = int(request.POST.get("content_type"))
    objeto_id = int(request.POST.get("object_id"))
    delta = -1 if request.POST.get("hacia") == "arriba" else 1

    claves = [(f["tipo"].pk, f["objeto"].pk) for f in libros_de_grupo.enumerar(group_book)]
    actual = (tipo_id, objeto_id)
    if actual in claves:
        i = claves.index(actual)
        j = i + delta
        if 0 <= j < len(claves):
            claves[i], claves[j] = claves[j], claves[i]
            libros_de_grupo.recolocar(group_book, claves)

    return redirect("clases:group_book_items", pk=group_book.pk)


# =============================================================================
# PREPARAR LA SESIÓN
# =============================================================================


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def _claves_del_formulario(request):
    """Las claves `libro:tipo:objeto` que vienen marcadas, en el orden enviado.

    El orden del formulario ES el orden de la clase: la propuesta va por
    secciones y lo elegido a mano cuelga de su libro, así que respetarlo evita
    tener que recolocar a mano lo que ya salía bien colocado.
    """
    claves = []
    for crudo in request.POST.getlist("elementos"):
        partes = crudo.split(":")
        if len(partes) != 3:
            continue
        try:
            claves.append(tuple(int(p) for p in partes))
        except ValueError:
            continue
    return claves


def class_session_prepare(request, pk):
    """Mete en la sesión lo que el profesor ha dejado marcado.

    Dos caminos, y el de las claves manda: el formulario nuevo envía
    `elementos` —una casilla por elemento, más lo elegido dentro de los
    capítulos—, y el viejo enviaba `secciones`, que apagaba la sección entera.
    El segundo se queda para no romper nada que aún lo use.
    """
    session = get_object_or_404(ClassSession, pk=pk, teacher=request.user)
    claves = _claves_del_formulario(request)
    if claves:
        creados = libros_de_grupo.anadir_elementos(session, claves)
    elif request.POST.get("por_elementos"):
        # El formulario de casillas, enviado sin ninguna marcada: no es el
        # camino viejo. Sin esto, «desmarcar todo» y enviar metía la propuesta
        # entera (fase 118).
        messages.info(request, "No había nada marcado, así que no se ha añadido nada.")
        return redirect("clases:class_session_edit", pk=session.pk)
    else:
        secciones = request.POST.getlist("secciones") or None
        creados = libros_de_grupo.preparar_sesion(session, secciones)

    if creados:
        messages.success(
            request,
            f"{len(creados)} elemento{'s' if len(creados) != 1 else ''} añadido"
            f"{'s' if len(creados) != 1 else ''} desde los libros del grupo.",
        )
    else:
        messages.info(
            request,
            "No había nada nuevo que proponer: o los libros están al día, o ya estaban en la sesión.",
        )
    return redirect("clases:class_session_edit", pk=session.pk)


@login_required
@user_passes_test(es_profesor)
def class_session_prepare_preview(request, pk):
    """Qué metería el botón de preparar, antes de pulsarlo."""
    session = get_object_or_404(ClassSession, pk=pk, teacher=request.user)
    propuesta = libros_de_grupo.previsualizar_sesion(session.group, session=session)
    libros_de_grupo.anotar_recuento(
        propuesta, libros_de_grupo.recuento_en_clase(session.group)
    )

    # Un libro terminado, o cuyo siguiente ya está en la clase, desaparece de la
    # propuesta. Sin esto se llevaba por delante su desplegable, y con él la
    # única puerta a sus capítulos: «de cada libro» incluye los que hoy no
    # tienen nada que proponer.
    con_propuesta = {fila["group_book"].pk for fila in propuesta}
    sin_propuesta = [
        gb for gb in libros_de_grupo.libros_activos(session.group)
        if gb.pk not in con_propuesta
    ]

    return render(
        request,
        "clases/class_sessions/partials/preparar.html",
        {
            "session": session,
            "propuesta": propuesta,
            "sin_propuesta": sin_propuesta,
            "secciones": GroupBook.SECCIONES,
        },
    )


@login_required
@user_passes_test(es_profesor)
def class_session_book_picker(request, pk):
    """Los capítulos de un libro, para elegir a mano qué más entra en la clase.

    Se carga al abrir el desplegable y no al pintar la pantalla: enumerar un
    libro parsea el StreamField y el RichText de cada capítulo, y un grupo de
    cuarto tiene siete libros. Al abrir la sesión eso serían siete recorridos
    para mirar, casi siempre, ninguno.
    """
    session = get_object_or_404(ClassSession, pk=pk, teacher=request.user)
    group_book = get_object_or_404(
        GroupBook.objects.select_related("libro"),
        pk=request.GET.get("group_book"),
        group=session.group,
    )
    bloques = libros_de_grupo.por_capitulos(group_book)
    # La clave de cada fila se arma aquí: en la plantilla habría que encadenar
    # `stringformat` y `add`, que concatena por accidente cuando el `add`
    # numérico falla. Una clave mal armada no da error, solo deja de casar.
    recuento = libros_de_grupo.recuento_en_clase(session.group)
    for bloque in bloques:
        libros_de_grupo.anotar_recuento(bloque["filas"], recuento)
        for fila in bloque["filas"]:
            fila["clave"] = f"{fila['tipo'].pk}:{fila['objeto'].pk}"

    return render(
        request,
        "clases/class_sessions/partials/elegir_del_libro.html",
        {
            "session": session,
            "group_book": group_book,
            "bloques": bloques,
            # Lo que ya está en la clase se señala en vez de esconderse: que
            # falte sin explicación es lo que hace dudar de si se añadió.
            "ya_puestas_clave": {
                f"{tipo}:{objeto}"
                for tipo, objeto in libros_de_grupo.ya_en_la_sesion(session)
            },
            # Lo que la propuesta de arriba ya ofrece de este libro, para no
            # enseñar la misma casilla dos veces en la misma pantalla.
            "propuesto": request.GET.get("propuesto", ""),
        },
    )


POR_TANDA = 3


@login_required
@user_passes_test(es_profesor)
def class_session_book_next(request, pk):
    """Los pendientes que siguen a lo propuesto de un libro, de tres en tres.

    Salen ya desplegados bajo cada fila de «Preparar», empezando donde va el
    grupo: antes había que abrir el libro entero y adivinar el capítulo para
    coger un segundo elemento (2026-10-03). «3 más» vuelve aquí con `desde`.

    Llega en una segunda petición al pintarse la fila (`hx-trigger="load"`),
    no en la primera carga: enumerar un libro parsea cada capítulo, y la
    vista previa tiene que seguir saliendo al instante.
    """
    session = get_object_or_404(ClassSession, pk=pk, teacher=request.user)
    group_book = get_object_or_404(
        GroupBook.objects.select_related("libro"),
        pk=request.GET.get("group_book"),
        group=session.group,
    )
    desde_raw = request.GET.get("desde", "0")
    desde = int(desde_raw) if desde_raw.isdigit() else 0
    saltar = {
        f"{tipo}:{objeto}" for tipo, objeto in libros_de_grupo.ya_en_la_sesion(session)
    }
    if request.GET.get("propuesto"):
        saltar.add(request.GET["propuesto"])
    filas, hay_mas = libros_de_grupo.pendientes_tras(
        group_book, saltar=saltar, desde=desde, cuantos=POR_TANDA
    )
    libros_de_grupo.anotar_recuento(filas, libros_de_grupo.recuento_en_clase(session.group))
    return render(
        request,
        "clases/class_sessions/partials/siguientes_del_libro.html",
        {
            "session": session,
            "group_book": group_book,
            "filas": filas,
            "hay_mas": hay_mas,
            "siguiente_desde": desde + POR_TANDA,
            "es_primera_tanda": desde == 0,
            "propuesto": request.GET.get("propuesto", ""),
            "por_tanda": POR_TANDA,
        },
    )


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def class_session_item_visto(request, pk):
    """Da por visto un elemento de la clase, y avanza el libro del que salió."""
    item = get_object_or_404(
        ClassSessionItem.objects.select_related("session"), pk=pk, session__teacher=request.user
    )
    libros_de_grupo.marcar_visto(item, visto=not item.visto)
    return render(
        request,
        "clases/class_sessions/partials/visto.html",
        {"item": item},
    )


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def class_session_item_tratado(request, pk):
    """Apunta si el elemento se trabajó hoy en clase: `valor` = si, no o vacío.

    Lo usan el visor, al pasar de elemento, y la pantalla de la sesión, para
    corregir después. Las dos reciben el mismo botón pintado; el visor solo mira
    que la respuesta sea 200.
    """
    item = get_object_or_404(
        ClassSessionItem.objects.select_related("session"), pk=pk, session__teacher=request.user
    )
    valor = {"si": True, "no": False}.get(request.POST.get("valor", ""))
    # Fase 93: «+2» sube dos peldaños de golpe; por defecto, uno.
    saltos = 2 if request.POST.get("saltos") == "2" else 1
    libros_de_grupo.marcar_tratado(item, valor, saltos)
    return render(
        request,
        "clases/class_sessions/partials/tratado.html",
        {"item": item},
    )


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def class_session_item_peldano(request, pk):
    """«Hemos llegado hasta aquí»: fija los peldaños del grupo hasta `clave`
    incluida (fase 93). Lo usa la escalera del visor. Devuelve el estado nuevo
    en JSON; 404 si el elemento no viene de un libro con escalera."""
    from django.http import JsonResponse

    item = get_object_or_404(
        ClassSessionItem.objects.select_related("session", "group_book__escalera"),
        pk=pk,
        session__teacher=request.user,
    )
    if item.group_book_id is None or item.group_book.escalera is None or item.content_object is None:
        raise Http404("Este elemento no tiene escalera.")
    escaleras.hasta(
        item.group_book,
        item.content_object,
        item.source_page,
        request.POST.get("clave", ""),
        session=item.session,
    )
    # Lo fijado a mano manda sobre lo que el toque de tratado hubiera puesto.
    if item.peldanos_anadidos:
        item.peldanos_anadidos = []
        item.save(update_fields=["peldanos_anadidos"])
    return JsonResponse(escaleras.para_json(escaleras.estado_de(item)))


@login_required
@user_passes_test(es_profesor)
def class_session_preview_content(request, pk):
    """Enseña un elemento ANTES de meterlo en la clase.

    Es el ojo de la vista previa: sirve para decidir qué entra y qué no sin
    tener que añadirlo primero y quitarlo después.

    Se monta un `ClassSessionItem` **sin guardar** y se pinta con
    `render_item_content`, el mismo camino que usa la clase. Así lo que se ve
    aquí es exactamente lo que se verá luego; con un renderizador aparte las dos
    vistas acabarían discrepando.
    """

    from clases.views import render_item_content

    session = get_object_or_404(ClassSession, pk=pk, teacher=request.user)
    tipo = get_object_or_404(ContentType, pk=request.GET.get("content_type"))
    borrador = ClassSessionItem(
        session=session,
        content_type=tipo,
        object_id=request.GET.get("object_id"),
    )
    if borrador.content_object is None:
        return render(request, "clases/class_sessions/partials/sin_contenido.html", {})
    return render_item_content(request, borrador)


# =============================================================================
# PLANTILLAS PARA ESCRIBIR
# =============================================================================

# La página del sitio que las guarda. Es una página de Wagtail normal, así que
# las plantillas se editan desde el CMS y aquí no hay nada que tocar cuando se
# añade una. Si algún día se mueve, esto es lo único que cambia.
SLUG_PLANTILLAS = "plantillas-para-escribir"


@login_required
@user_passes_test(es_profesor)
def plantillas(request):
    """Las plantillas de escritura, para abrirlas en mitad de una clase.

    Salen de la página del sitio con `material_de`, el mismo recorrido que usan
    los libros: lo que esté puesto en esa página aparece aquí sin tocar código.

    **Con vuelta atrás a propósito.** Si esa página no da material practicable
    —porque enlaza a otras páginas en vez de llevar los ficheros dentro—, se
    enseña la página entera en un iframe. Prefiero eso a una rejilla vacía sin
    explicación: el profesor está delante de la clase y necesita la plantilla,
    no un diagnóstico.
    """
    from my_library.libros import material_de
    from wagtail.models import Page

    pagina = Page.objects.filter(slug=SLUG_PLANTILLAS).live().first()
    if pagina is None:
        return render(
            request,
            "clases/class_sessions/partials/plantillas.html",
            {"pagina": None, "medios": []},
        )

    concreta = pagina.specific
    medios = []
    for objeto in material_de(concreta):
        icono, titulo, tipo = libros_de_grupo.describir(objeto)
        medios.append(
            {
                "icono": icono,
                "titulo": titulo,
                "tipo": tipo,
                "tipo_pk": ContentType.objects.get_for_model(objeto).pk,
                "pk": objeto.pk,
                "url": getattr(getattr(objeto, "file", None), "url", "")
                or getattr(objeto, "url", ""),
            }
        )

    return render(
        request,
        "clases/class_sessions/partials/plantillas.html",
        {"pagina": concreta, "medios": medios},
    )


@login_required
@user_passes_test(es_profesor)
def contenido_de_medio(request):
    """Un medio cualquiera, con el visor de la clase.

    Lo usan la rejilla de plantillas y la pantalla de elegir elementos de un
    libro: las dos preguntan lo mismo —«enséñame esto a tamaño grande»— y tener
    dos vistas para eso acabaría en dos comportamientos distintos.

    Va por `render_item_content` como todo lo demás, sobre un
    `ClassSessionItem` sin guardar y sin sesión: aquí solo se le piden el tipo y
    el objeto. Así la plantilla se ve con el mismo visor de PDF que el resto de
    la clase, en vez de con el del navegador.

    No es solo estética. Un PDF dentro de un `iframe` se queda con el foco del
    teclado, y entonces `Escape` no llega a la página: el profesor se quedaba
    encerrado en la plantilla sin poder volver a la clase.
    """
    from clases.views import render_item_content

    tipo = get_object_or_404(ContentType, pk=request.GET.get("content_type"))
    borrador = ClassSessionItem(
        content_type=tipo,
        object_id=request.GET.get("object_id"),
    )
    if borrador.content_object is None:
        return render(request, "clases/class_sessions/partials/sin_contenido.html", {})
    return render_item_content(request, borrador)


# =============================================================================
# PANEL DE AVANCE
# =============================================================================


@login_required
@user_passes_test(es_profesor)
def progreso(request):
    """Por dónde va cada grupo, en una pantalla.

    Existe para responder a la pregunta con la que se prepara una clase: no
    "cuánto llevamos" sino "qué toca ahora en cada sitio", y con varios grupos
    del mismo nivel trabajando cosas distintas sin que eso sea un descontrol.
    """
    return render(
        request,
        "clases/group_books/progreso.html",
        {"paneles": libros_de_grupo.panel_de_progreso(request.user)},
    )


@login_required
@user_passes_test(es_profesor)
def lectura_profesor(request):
    """Lo que estás viendo en cada grupo y lo que viene, para irlo leyendo."""
    from clases import lectura

    cuando = request.GET.get("cuando")
    if cuando not in (lectura.EN_CLASE, lectura.PROXIMO):
        cuando = None
    grupos = [g for g in request.GET.getlist("grupo") if g.isdigit()]
    return render(
        request,
        "clases/lectura.html",
        {
            **lectura.lista_de_lectura(request.user, grupos, cuando),
            "cuando": cuando,
            "EN_CLASE": lectura.EN_CLASE,
            "PROXIMO": lectura.PROXIMO,
            "VISTO": lectura.VISTO,
            "aqui": request.get_full_path(),
        },
    )


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def lectura_alternar_libro(request, libro_id):
    """Oculta o vuelve a mostrar un libro en tu lista de lectura."""
    from django.utils.http import url_has_allowed_host_and_scheme

    from clases import lectura

    libro = get_object_or_404(Page, pk=libro_id)
    lectura.alternar_oculto(request.user, libro)
    volver = request.POST.get("next")
    if not volver or not url_has_allowed_host_and_scheme(
        volver, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        volver = "clases:lectura"
    return redirect(volver)


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def class_session_item_a_casa(request, pk):
    """Alterna, desde el visor, si el elemento se lo llevan a casa.

    Devuelve JSON y no HTML porque quien lo usa es el visor, que lleva su propio
    estado en la playlist y solo necesita saber cómo quedó.
    """
    from django.http import JsonResponse

    item = get_object_or_404(
        ClassSessionItem.objects.select_related("session"),
        pk=pk,
        session__teacher=request.user,
    )
    actual = GroupBookItem.objects.filter(
        group_book=item.group_book_id,
        content_type=item.content_type_id,
        object_id=item.object_id,
    ).first()
    nuevo = not (actual.a_casa if actual else False)

    fila = libros_de_grupo.marcar_a_casa(item, nuevo)
    if fila is None:
        # Un extra suelto no tiene libro donde apuntar la decisión.
        return JsonResponse({"a_casa": False, "aplicable": False})
    return JsonResponse({"a_casa": fila.a_casa, "aplicable": True})


# =============================================================================
# ARCHIVAR GRUPOS
# =============================================================================


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def group_archivar(request, group_id):
    """Saca un grupo del día a día, o lo devuelve.

    No borra nada: las sesiones, los libros y su avance se quedan donde estaban,
    y desarchivar lo devuelve todo tal cual. Por eso no pide confirmación.
    """
    grupo = _grupo_del_profesor(request, group_id)
    grupo.archivado = not grupo.archivado
    grupo.save(update_fields=["archivado"])

    if grupo.archivado:
        messages.success(
            request,
            f"«{grupo.name}» archivado. Sigue estando en «Ver clases archivadas».",
        )
    else:
        messages.success(request, f"«{grupo.name}» vuelve al día a día.")
    return redirect(request.POST.get("volver_a") or "clases:class_session_list")


# =============================================================================
# CREAR GRUPOS Y REPARTIR INVITACIONES
# =============================================================================

CURSO_POR_DEFECTO = "2026-2027"


@login_required
@user_passes_test(es_profesor)
def group_create(request):
    """Crear un grupo desde el frontend, sin pasar por el admin de Django.

    Es lo que faltaba para que un profesor invitado pueda usar esto solo: hasta
    hoy los grupos únicamente nacían en el admin, y dar acceso al admin era
    justamente lo que no se quería.
    """
    from clases.models import Subject

    if request.method == "POST":
        nombre = (request.POST.get("name") or "").strip()
        curso = (request.POST.get("academic_year") or CURSO_POR_DEFECTO).strip()
        asignatura = _asignatura_elegida(request)

        if not nombre:
            messages.error(request, "El grupo necesita un nombre.")
        elif asignatura is None:
            messages.error(request, "Elige una asignatura o escribe una nueva.")
        else:
            grupo, creado = Group.objects.get_or_create(
                name=nombre, subject=asignatura, academic_year=curso
            )
            grupo.teachers.add(request.user)
            if creado:
                messages.success(request, f"Grupo «{grupo.name}» creado.")
            else:
                messages.info(
                    request, f"«{grupo.name}» ya existía; ahora también das clase ahí."
                )
            return redirect("clases:group_books_index", group_id=grupo.pk)

    return render(
        request,
        "clases/group_books/group_create.html",
        {
            "asignaturas": Subject.objects.order_by("name"),
            "curso": CURSO_POR_DEFECTO,
        },
    )


# =============================================================================
# PLANTILLAS DE NIVEL
# =============================================================================


@login_required
@user_passes_test(es_profesor)
def niveles(request):
    """Las plantillas de nivel de este profesor, y el formulario para crear una.

    **Una plantilla es tuya, no del centro.** Si mañana otro profesor da tercero,
    tiene su propio tercero y nadie se pisa el de nadie: «lo que se da en
    tercero» es una decisión de quien da la clase, no del claustro.
    """
    from clases.models import Subject

    if request.method == "POST":
        nombre = (request.POST.get("name") or "").strip()
        asignatura = _asignatura_elegida(request)

        if not nombre:
            messages.error(request, "La plantilla necesita un nombre.")
        elif asignatura is None:
            messages.error(request, "Elige una asignatura o escribe una nueva.")
        else:
            plantilla, creada = Group.todos.get_or_create(
                name=nombre,
                subject=asignatura,
                academic_year=CURSO_POR_DEFECTO,
                defaults={"es_plantilla": True},
            )
            if not plantilla.es_plantilla:
                # Ya existía como CLASE con ese mismo nombre, asignatura y curso
                # —la clave única es esa terna—. Convertirla se llevaría por
                # delante a su alumnado, así que no se toca y se dice por qué.
                messages.error(
                    request,
                    f"Ya tienes una clase llamada «{nombre}». Ponle otro nombre a la "
                    "plantilla, por ejemplo «3.º ESO (plantilla)».",
                )
                return redirect("clases:niveles")
            plantilla.teachers.add(request.user)
            if creada:
                messages.success(request, f"Plantilla «{plantilla.name}» creada.")
            return redirect("clases:group_books_index", group_id=plantilla.pk)

    mias = (
        Group.todos.filter(es_plantilla=True, teachers=request.user)
        .select_related("subject")
        .order_by("name")
    )
    return render(
        request,
        "clases/group_books/niveles.html",
        {
            "plantillas": [
                {"grupo": p, "n_libros": p.books.filter(activo=True).count()}
                for p in mias
            ],
            "asignaturas": Subject.objects.order_by("name"),
        },
    )


@login_required
@user_passes_test(es_profesor)
def nivel_enviar(request, pk):
    """Manda un libro de una plantilla a los grupos que elijas.

    **Se envía UN libro, no la plantilla entera.** Es lo que hace que un libro
    nuevo en marzo no toque nada de lo que esos grupos ya llevaban: mandar la
    plantilla completa arrastraría los otros cinco libros y sus retoques, que es
    justo lo que nadie quiere en mitad de un trimestre.
    """
    group_book = _libro_del_profesor(request, pk)
    if not group_book.group.es_plantilla:
        raise Http404("Ese libro no es de una plantilla.")

    destinos = Group.del_profesor(request.user).select_related("subject")

    if request.method == "POST":
        elegidos = set(request.POST.getlist("grupos"))
        grupos = [g for g in destinos if str(g.pk) in elegidos]
        if not grupos:
            messages.error(request, "Elige al menos un grupo.")
            return redirect("clases:nivel_enviar", pk=pk)

        enviados = libros_de_grupo.enviar(group_book, grupos, autor=request.user)
        nombres = ", ".join(g.name for g, _ in enviados)
        messages.success(
            request,
            f"«{group_book.libro.title}» enviado a {nombres}. "
            "El avance de cada grupo se ha quedado como estaba.",
        )
        return redirect("clases:group_books_index", group_id=group_book.group_id)

    ya_asignados = {
        gb.group_id: gb
        for gb in GroupBook.objects.filter(
            group__in=destinos, libro=group_book.libro
        )
    }
    filas = [
        {
            "grupo": grupo,
            "ya_lo_tiene": grupo.pk in ya_asignados,
            "retoques": libros_de_grupo.retoques_que_pisa(
                group_book, ya_asignados.get(grupo.pk)
            ),
        }
        for grupo in destinos
    ]

    return render(
        request,
        "clases/group_books/enviar.html",
        {"group_book": group_book, "filas": filas},
    )


def _asignatura_elegida(request):
    """La asignatura del formulario: una existente o una nueva.

    **Se deduplica por nombre sin distinguir mayúsculas.** Las asignaturas son
    globales y las ve todo el profesorado en el desplegable: sin esto acabarían
    conviviendo «Lenguaje musical», «Lenguaje Musical» y «lenguaje musical».
    """
    from clases.models import Subject

    nueva = (request.POST.get("asignatura_nueva") or "").strip()
    if nueva:
        existente = Subject.objects.filter(name__iexact=nueva).first()
        if existente:
            return existente
        return Subject.objects.create(name=nueva, code=nueva[:10].upper())

    pk = request.POST.get("subject")
    return Subject.objects.filter(pk=pk).first() if pk else None


# =============================================================================
# INVITACIONES
# =============================================================================


def _es_administrador(user):
    """Quien puede repartir acceso de profesorado.

    **Solo `is_staff`, y no cualquier profesor.** Si un invitado pudiera invitar,
    el acceso se propagaría solo: bastaría un enlace reenviado para que entrara
    medio claustro. Repartir el rol es una decisión del administrador.
    """
    return bool(getattr(user, "is_authenticated", False) and user.is_staff)


@login_required
@user_passes_test(es_profesor)
def group_invitations(request, group_id):
    """Los enlaces para que el alumnado entre en un grupo."""
    from clases.models import GroupInvitation

    grupo = _grupo_del_profesor(request, group_id)

    if request.method == "POST":
        GroupInvitation.objects.create(
            group=grupo,
            rol=GroupInvitation.ALUMNADO,
            created_by=request.user,
            max_uses=_entero(request.POST.get("max_uses")),
        )
        messages.success(request, "Enlace creado. Cópialo y pásaselo a tu alumnado.")
        return redirect("clases:group_invitations", group_id=grupo.pk)

    return render(
        request,
        "clases/group_books/invitaciones.html",
        {
            "group": grupo,
            "invitaciones": grupo.invitations.filter(
                rol=GroupInvitation.ALUMNADO
            ).order_by("-created_at"),
        },
    )


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def invitation_revoke(request, pk):
    """Desactiva un enlace. No se borra: el contador de usos es historia."""
    from clases.models import GroupInvitation

    invitacion = get_object_or_404(GroupInvitation, pk=pk)
    if invitacion.group_id:
        _grupo_del_profesor(request, invitacion.group_id)
    elif not _es_administrador(request.user):
        from django.http import Http404

        raise Http404("Esa invitación no es tuya.")

    invitacion.is_active = False
    invitacion.save(update_fields=["is_active"])
    messages.success(request, "Enlace revocado: deja de funcionar ahora mismo.")
    return redirect(request.POST.get("volver_a") or "clases:profesorado")


def _entero(valor):
    try:
        n = int(valor)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


# =============================================================================
# PANEL DE PROFESORADO
# =============================================================================


@login_required
@user_passes_test(_es_administrador)
def profesorado(request):
    """Quién puede usar la aplicación como profesor, y por qué vía.

    Enseñar **de dónde le viene el acceso** a cada uno no es un adorno: quitarle
    el grupo de permisos a quien además da clase en un grupo no le quita nada, y
    sin decirlo parecería que sí.
    """
    from django.contrib.auth.models import Group as GrupoDePermisos

    from clases.models import GroupInvitation
    from martina_bescos_app.users.permisos import GRUPO_PROFESORADO

    User = request.user.__class__

    if request.method == "POST":
        GroupInvitation.objects.create(
            rol=GroupInvitation.PROFESORADO,
            created_by=request.user,
            max_uses=_entero(request.POST.get("max_uses")),
        )
        messages.success(request, "Enlace de profesorado creado.")
        return redirect("clases:profesorado")

    permisos = GrupoDePermisos.objects.filter(name=GRUPO_PROFESORADO).first()

    # El filtro se arma por trozos a propósito. Con `Q(groups=permisos)` y
    # `permisos` a `None`, Django traduce a `groups IS NULL` y se cuela **todo
    # usuario sin grupos de permisos**, o sea el alumnado entero. Visto en
    # pantalla el 2026-09-11, con tres alumnos listados como profesorado.
    criterio = Q(is_staff=True) | Q(teaching_groups__isnull=False)
    if permisos is not None:
        criterio |= Q(groups=permisos)

    candidatos = (
        User.objects.filter(criterio)
        .distinct()
        .prefetch_related("teaching_groups", "groups")
    )

    gente = []
    for u in candidatos:
        vias = []
        if u.is_staff:
            vias.append("administrador")
        if permisos and permisos in u.groups.all():
            vias.append("invitación")
        n_grupos = u.teaching_groups.count()
        if n_grupos:
            vias.append(f"{n_grupos} grupo{'s' if n_grupos != 1 else ''}")
        gente.append(
            {
                "user": u,
                "vias": vias,
                "por_invitacion": bool(permisos and permisos in u.groups.all()),
                "n_grupos": n_grupos,
            }
        )

    return render(
        request,
        "clases/group_books/profesorado.html",
        {
            "gente": sorted(gente, key=lambda g: g["user"].email),
            "invitaciones": GroupInvitation.objects.filter(
                rol=GroupInvitation.PROFESORADO
            ).order_by("-created_at"),
        },
    )


@login_required
@user_passes_test(_es_administrador)
@require_http_methods(["POST"])
def profesorado_revocar(request, user_id):
    """Le quita el grupo de permisos. Ni borra la cuenta ni toca sus grupos.

    Si además da clase en algún grupo, sigue siendo profesor por esa vía y la
    pantalla lo dice: quitarle los grupos es otra decisión, y se toma mirando a
    quién se quedan esas clases.
    """
    from django.contrib.auth.models import Group as GrupoDePermisos

    from martina_bescos_app.users.permisos import GRUPO_PROFESORADO, es_profesor

    User = request.user.__class__
    persona = get_object_or_404(User, pk=user_id)
    permisos = GrupoDePermisos.objects.filter(name=GRUPO_PROFESORADO).first()
    if permisos:
        persona.groups.remove(permisos)

    if es_profesor(persona):
        messages.warning(
            request,
            f"{persona.email} sigue teniendo acceso: da clase en "
            f"{persona.teaching_groups.count()} grupo(s) o es administrador.",
        )
    else:
        messages.success(request, f"{persona.email} ya no puede entrar como profesor.")
    return redirect("clases:profesorado")


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def tono_de_grupo_guardar(request, group_id, letra_id):
    """Guarda el tono que se ve como tono de clase del grupo (fase 63). 0 lo quita."""
    from django.http import JsonResponse

    from clases.models import TonoDeGrupo
    from musica.models import LetraConAcordes

    group = _grupo_del_profesor(request, group_id)
    letra = get_object_or_404(LetraConAcordes, pk=letra_id)
    try:
        semitonos = TonoDeGrupo.guardar(group, letra, request.POST.get("semitonos", ""), request.user)
    except (TypeError, ValueError) as error:
        return JsonResponse({"error": str(error) or "El tono tiene que ser un número"}, status=400)
    return JsonResponse({"ok": True, "semitonos": semitonos})


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def tamano_de_letra_guardar(request, letra_id):
    """Guarda el tamaño de letra de una canción, igual para todos los grupos (fase 79)."""
    from django.http import JsonResponse

    from musica.models import LetraConAcordes

    letra = get_object_or_404(LetraConAcordes, pk=letra_id)
    try:
        tamano = letra.guardar_tamano(request.POST.get("tamano", ""))
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse({"ok": True, "tamano": tamano})


@login_required
@user_passes_test(es_profesor)
@require_http_methods(["POST"])
def resumen_de_letra_guardar(request, letra_id):
    """Guarda el 📋 Resumen escrito a mano de una canción (fase 127).

    Es de la canción, como el tamaño: lo ve todo el que abre su resumen.
    Vacío lo quita y vuelve el calculado.
    """
    from django.http import JsonResponse

    from musica.models import LetraConAcordes

    letra = get_object_or_404(LetraConAcordes, pk=letra_id)
    try:
        resumen = letra.guardar_resumen(request.POST.get("resumen", ""))
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse({"ok": True, "resumen": resumen, "desfasado": letra.resumen_desfasado})
