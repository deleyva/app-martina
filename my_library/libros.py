"""Meter un libro entero en la biblioteca de una vez.

Un libro es una `LibroPage` con capítulos `RecursoPage` debajo. Lo que se
practica no es el capítulo: son los medios que lleva dentro — las imágenes de
las partituras, los PDF, los audios. La convención ya existía y se ve en los
datos: los 23 elementos del libro de Jens Larsen son las imágenes de sus
capítulos, cada una con su capítulo en `source_page`.

**El problema que resuelve:** hasta ahora se añadían de uno en uno, con un botón
por medio. *Ukulele Aerobics* tiene 40 capítulos y estaba entero fuera de la
biblioteca, porque meterlo costaba cuarenta y pico clics.

**El orden importa y sale gratis.** Los elementos se crean recorriendo los
capítulos en el orden del árbol de Wagtail y, dentro de cada uno, en el orden en
que aparecen los medios. Como la cola de estudio ordena lo nuevo por pk, un
libro metido así entra en el orden del libro sin necesitar nada más. Para los
libros que ya estaban dentro eso era una casualidad; para estos, no.
"""

import logging

from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from my_library.models import LibraryItem

logger = logging.getLogger(__name__)


def capitulos_de(libro):
    """Los capítulos publicados del libro, en el orden del libro.

    Conviven DOS formas de libro, a propósito:

    - **Por árbol.** Un índice con páginas colgando debajo. Es como llegaron los
      libros importados (Jens Larsen, CAGED). El orden es el `path` de
      treebeard, o sea el que se ve y se arrastra en el explorador de Wagtail.
    - **Por referencia.** `LibroDeEstudioPage` apunta a páginas que viven en
      otro sitio del árbol. Es la única forma de que una canción esté en varios
      libros a la vez: en Wagtail una página tiene UN padre y su URL sale de
      ahí, así que agrupar por el árbol obliga a elegir un solo libro para
      siempre. El orden es el de los bloques.

    Se distinguen por capacidad y no por `isinstance` para no atar `my_library`
    a un tipo concreto de `cms`: cualquier página que sepa decir qué páginas
    referencia se comporta como un libro por referencia.

    **`.specific` primero, y no es opcional.** Preguntar por capacidad solo
    funciona si delante hay la clase de verdad. `GroupBook.libro` y
    `PlanItem.content_object` son FK a `wagtailcore.Page`, así que entregan una
    `Page` BASE: no tiene `paginas_referenciadas`, la pregunta sale que no, y un
    libro por referencia se trataba como libro de árbol. Como no tiene páginas
    hijas, el resultado era una lista vacía — y la pantalla decía «este libro no
    tiene material practicable todavía» sobre un libro lleno de capítulos.
    """
    from wagtail.models import Page

    from musica.models import DictadoPage, RecursoPage

    libro = getattr(libro, "specific", libro)

    referencias = getattr(libro, "paginas_referenciadas", None)
    if callable(referencias):
        return referencias()
    # Las fichas de audición (fase 111) son capítulos de árbol como los demás.
    return list(
        Page.objects.child_of(libro)
        .live()
        .type(RecursoPage, DictadoPage)
        .specific()
        .order_by("path")
    )


def _incrustado_en_el_cuerpo(pagina):
    """Lo que va dentro del texto, en orden ESTRICTO de aparición.

    Imágenes y embeds mezclados según dónde estén escritos, que es como se lee
    la página. `get_images()` no vale para esto: devuelve primero los adjuntos
    y luego el cuerpo, así que pierde justo el orden que aquí importa.

    Los embeds (YouTube, Vimeo…) se resuelven a `wagtail.embeds.models.Embed`,
    que es un modelo con pk y por tanto puede ser el contenido de un
    `LibraryItem` — la biblioteca ya guarda embeds así desde antes.
    """
    cuerpo = getattr(pagina, "body", None)
    if not cuerpo or "<embed" not in cuerpo:
        return []

    from bs4 import BeautifulSoup
    from wagtail.embeds.embeds import get_embed
    from wagtail.embeds.exceptions import EmbedException
    from wagtail.images import get_image_model

    sopa = BeautifulSoup(cuerpo, "html.parser")
    etiquetas = sopa.find_all("embed")

    # Las imágenes se resuelven en UNA consulta, no una por etiqueta.
    Imagen = get_image_model()
    ids = [t.get("id") for t in etiquetas if t.get("embedtype") == "image" and t.get("id")]
    imagenes = {str(i.pk): i for i in Imagen.objects.filter(pk__in=ids)} if ids else {}

    salida = []
    for etiqueta in etiquetas:
        tipo = etiqueta.get("embedtype")
        if tipo == "image":
            imagen = imagenes.get(str(etiqueta.get("id")))
            if imagen is not None:
                salida.append(imagen)
        elif tipo == "media" and etiqueta.get("url"):
            try:
                # Puede pegarle a la red la primera vez; después va de la BD.
                salida.append(get_embed(etiqueta["url"]))
            except EmbedException:
                # Un embed que el proveedor ya no sirve no puede tumbar el libro.
                continue
    return salida


def _de_los_adjuntos(pagina):
    """Los adjuntos del StreamField, por tipo y en el orden en que se pusieron.

    Se piden con `getattr` porque no todas las páginas referenciables tienen
    los mismos accesores: `RecursoPage` y `ScorePage` sí, `DictadoPage` no ninguno.
    """
    salida = []

    def _acceso(nombre):
        metodo = getattr(pagina, nombre, None)
        return list(metodo() or []) if callable(metodo) else []

    salida.extend(_acceso("get_images"))
    for campo, nombre in (
        ("pdf_file", "get_pdf_blocks"),
        ("audio_file", "get_audios"),
        ("video_file", "get_videos"),
    ):
        for bloque in _acceso(nombre):
            documento = bloque.get(campo) if hasattr(bloque, "get") else None
            if documento is not None:
                salida.append(documento)
    # Los recortes vienen ya resueltos al objeto, no como `StructValue`: un
    # recorte ES material con pk propia, no un envoltorio del que sacar algo.
    salida.extend(_acceso("get_recortes"))
    return salida


def _letra_con_acordes(pagina):
    """La letra con acordes (ChordPro) de una canción, si la tiene.

    Es material de sesión desde la fase 46, pero solo lo sabía la biblioteca de
    grupo: este recorrido, que es el que alimenta los libros de estudio y por
    tanto el panel «Preparar desde los libros», no la miraba, y en el selector
    de la sesión una canción con letra ofrecía los vídeos y el PDF pero no la
    letra (visto en producción el 2026-09-27, «Al cantar»).

    Por capacidad y no por tipo, como todo aquí. `obtener_letra_con_acordes`
    devuelve `None` sin ChordPro y no crea nada, así que enumerar un libro no
    siembra filas en canciones sin letra.
    """
    obtener = getattr(pagina, "obtener_letra_con_acordes", None)
    if not callable(obtener):
        return []
    letra = obtener()
    return [letra] if letra is not None else []


def _enlaces_externos(pagina):
    """Los enlaces a material con licencia que vive fuera, en su orden.

    Existen para los libros de Blink Learning: el centro tiene licencia de
    lectura, no de copia, así que el material se queda en su plataforma y aquí
    solo se guarda el puntero. Son medios de pleno derecho —tienen pk y por
    tanto pueden ser el contenido de un `LibraryItem` o de un
    `ClassSessionItem`— y por eso el motor de libros no necesita saber que el
    contenido está fuera.
    """
    enlaces = getattr(pagina, "enlaces_externos", None)
    if enlaces is None:
        return []
    return list(enlaces.all())


def _es_recorte(capitulo):
    """¿Este capítulo ES el material, en vez de contenerlo?

    Se pregunta por capacidad y no con `isinstance`, por la misma razón que
    `capitulos_de`: `my_library` no debe importar tipos concretos de `musica`.
    Un recorte es lo único del sistema que sabe decir a qué rango de páginas de
    qué documento apunta.
    """
    return hasattr(capitulo, "rango_paginas") and hasattr(capitulo, "documento")


def material_de(capitulo):
    """Los medios practicables de un capítulo, en orden de aparición.

    **Un recorte es el caso degenerado y va primero**: no tiene cuerpo ni
    adjuntos de los que sacar nada, porque él mismo es el material. Un capítulo
    normal APORTA medios; un capítulo-recorte ES un medio. Sin esta rama, un
    libro de recortes saldría vacío —sin error, que es la peor forma de fallar.

    **Primero el cuerpo, luego los adjuntos** (decisión del principal,
    2026-08-27). Dentro del cuerpo el orden es estricto: imágenes y embeds
    salen según dónde estén escritos, porque ahí es donde está el hilo con el
    que se explica la pieza.

    Los dos grupos NO se pueden entrelazar, y conviene que quede dicho: el
    cuerpo y los adjuntos son campos distintos del modelo, sin ningún orden
    común entre ellos. Cuál va primero es una regla elegida, no un dato que se
    pueda leer de la página.

    Se deduplica porque `get_images()` devuelve adjuntos Y cuerpo mezclados: sin
    esto, una imagen incrustada saldría dos veces, y la segunda con el orden
    equivocado.
    """
    if _es_recorte(capitulo):
        return [capitulo]
    # Una ficha antigua de audición se mete entera (fase 111). Una ficha nueva
    # aporta sus ejercicios uno a uno (fase 112): en clase se proyecta un test,
    # no la página de diez.
    if getattr(capitulo, "es_material_entero", False):
        return [capitulo]
    por_ejercicio = getattr(capitulo, "material_por_ejercicio", None)
    if callable(por_ejercicio):
        return por_ejercicio()

    objetos, vistos = [], set()
    fuentes = (
        list(_incrustado_en_el_cuerpo(capitulo))
        # Entre el cuerpo y los adjuntos (decisión del principal, 2026-09-27):
        # la letra sustituye en clase al cifrado PDF, que va justo detrás.
        + list(_letra_con_acordes(capitulo))
        + list(_de_los_adjuntos(capitulo))
        # Al final y no al principio: en un capítulo propio el enlace es
        # material extra que se consulta después de la partitura. En un
        # capítulo de Blink es lo único que hay, así que el sitio da igual.
        + list(_enlaces_externos(capitulo))
    )
    for objeto in fuentes:
        if objeto is None:
            continue
        clave = (objeto.__class__.__name__, objeto.pk)
        if clave in vistos:
            continue
        vistos.add(clave)
        objetos.append(objeto)
    return objetos


def material_del_libro(libro):
    """[(capitulo, objeto)] de todo el libro, en orden de libro."""
    salida = []
    for capitulo in capitulos_de(libro):
        for objeto in material_de(capitulo):
            salida.append((capitulo, objeto))
    return salida


def meter_libro(user, libro):
    """Mete el libro entero en la biblioteca. Devuelve (creados, ya_estaban).

    Idempotente: `LibraryItem` es único por (usuario, tipo, objeto), así que
    volver a pulsar no duplica nada. Importa que no duplique de verdad y no
    solo que no reviente: un elemento repetido saldría dos veces en la cola.
    """
    creados = ya_estaban = 0
    por_referencia = _por_referencia(libro)
    # Lo que su grupo apagó para el estudio no entra de golpe (fase 152), salvo
    # que ya tenga fila: entonces es que lo encendió para sí.
    apagados = _apagados_por_el_grupo(user, libro)
    con_fila = _ya_vistos(user, libro) if apagados else set()
    for capitulo, objeto in material_del_libro(libro):
        tipo = ContentType.objects.get_for_model(objeto)
        if (tipo.pk, objeto.pk) in apagados and (tipo.pk, objeto.pk) not in con_fila:
            continue
        _, creado = LibraryItem.objects.get_or_create(
            user=user,
            content_type=tipo,
            object_id=objeto.pk,
            defaults={
                # `source_page` es FK a `Page`: un capítulo-recorte no cabe ahí.
                "source_page": None if _es_recorte(capitulo) else capitulo,
                # Y sin esto, lo que se acaba de meter no se reconocería después
                # como perteneciente al libro. Antes daba igual porque todo
                # capítulo era una página; con recortes es la única atadura.
                "libro": libro if por_referencia else None,
            },
        )
        if creado:
            creados += 1
        else:
            ya_estaban += 1
    return creados, ya_estaban


def items_del_libro(user, libro, capitulos=None):
    """Los `LibraryItem` del usuario que pertenecen a este libro.

    Hay DOS formas de atar un elemento a su libro y ninguna sirve sola:

    - `source_page` — el capítulo-página del que salió. Es la única que existe
      en los libros de árbol, y la que llevan los elementos creados por
      `meter_libro`.
    - `libro` — la FK directa. Es la única posible para un capítulo-recorte,
      que no tiene página ninguna, y la que `siguiente_del_objetivo` ya
      rellenaba en los libros por referencia.

    **Sin la unión, un libro de recortes no reconoce ni uno solo de sus
    elementos.** `_ya_vistos` saldría vacío, la creación perezosa volvería a
    proponer los mismos primeros elementos en cada sesión y la cola se quedaría
    atascada para siempre. Sin error, que es la peor forma de fallar.
    """
    from my_library.models import LibraryItem

    if capitulos is None:
        capitulos = capitulos_de(libro)
    # Los recortes NO pueden ir en un `source_page__in`: su pk es de otra tabla
    # y coincidiría por accidente con el de una página cualquiera.
    paginas = [c for c in capitulos if not _es_recorte(c)]

    condicion = Q(libro=libro)
    if paginas:
        condicion |= Q(source_page__in=paginas)
    return LibraryItem.objects.filter(user=user).filter(condicion)


def _clave_de_capitulo(source_page_id, content_type_id, object_id):
    """Qué capítulo representa un elemento, sea página o recorte.

    Un elemento de capítulo-página se identifica por su página; uno de
    capítulo-recorte, por sí mismo, porque el recorte ES el capítulo.
    """
    if source_page_id:
        return ("pagina", source_page_id)
    return ("objeto", content_type_id, object_id)


def _ya_vistos(user, libro):
    """{(content_type_id, object_id)} del material del libro que ya tiene fila.

    Incluye los descartados a propósito: la lápida existe justamente para que
    el objetivo no vuelva a ofrecerlos.
    """
    return set(
        items_del_libro(user, libro).values_list("content_type_id", "object_id")
    )


def siguiente_del_objetivo(user, libro, cuantos=1):
    """Crea y devuelve los siguientes elementos del libro, en orden de libro.

    Esta es la creación perezosa: hasta que un elemento no toca, no existe.
    Se salta lo que ya tiene fila, descartado incluido, así que la cola avanza
    por el libro y no se atasca en lo que el principal ya dijo que no.

    **El `orden` es una foto del momento de crear.** Reordenar el libro después
    cambia el orden de lo que quede por crear, no el de lo ya creado. Para el
    uso normal —montar el libro y luego estudiarlo— es lo correcto y es barato;
    recalcularlo en cada sesión obligaría a recorrer todo el material del libro,
    parseando el StreamField y el RichText de cada capítulo, en cada carga.
    """
    from my_library.models import LibraryItem

    nuevos = []
    for capitulo, objeto, tipo, orden in candidatos_del_objetivo(user, libro, cuantos):
        item, _ = LibraryItem.objects.get_or_create(
            user=user,
            content_type=tipo,
            object_id=objeto.pk,
            defaults={
                # FK a `Page`: un capítulo-recorte no cabe ahí. Se ata al libro
                # por la FK `libro`, que ya se rellenaba en los libros por
                # referencia — y un libro de recortes siempre lo es.
                "source_page": None if _es_recorte(capitulo) else capitulo,
                "orden": orden,
                "libro": libro if _por_referencia(libro) else None,
            },
        )
        nuevos.append(item)
    return nuevos


def _por_referencia(libro):
    """`libro` solo se guarda en los libros por REFERENCIA: en los de árbol se
    deduce del path del padre, y guardarlo en unos sí y en otros no partiría en
    dos el grupo de un mismo libro. Ver `session._libro_de`.

    Con `.specific` por lo mismo que `capitulos_de`: una `Page` base contesta
    que no a cualquier pregunta por capacidad."""
    libro = getattr(libro, "specific", libro)
    return callable(getattr(libro, "paginas_referenciadas", None))


def candidatos_del_objetivo(user, libro, cuantos):
    """`[(capitulo, objeto, content_type, orden)]` de lo siguiente del libro.

    El recorrido, sin crear nada. Lo comparten la creación y la vista previa,
    que es la única forma de que la vista previa no mienta: si cada una hiciera
    su propio recorrido, acabarían discrepando.
    """
    vistos = _ya_vistos(user, libro)
    # Lo que el grupo del alumno apagó para el estudio (fase 152). Se salta SIN
    # crearle fila: si mañana el profesor lo enciende, vuelve a tocar.
    apagados = _apagados_por_el_grupo(user, libro)
    huellas = None  # se calculan con el primer fichero candidato
    salida = []
    # El índice de la enumeración COMPLETA es el ordinal: cuenta también lo que
    # se salta, que es lo que hace que el hueco de un elemento ya creado o
    # descartado no desplace a los que vienen detrás.
    for n, (capitulo, objeto) in enumerate(material_del_libro(libro)):
        if len(salida) >= cuantos:
            break
        tipo = ContentType.objects.get_for_model(objeto)
        if (tipo.pk, objeto.pk) in vistos:
            continue
        if (tipo.pk, objeto.pk) in apagados:
            continue
        vistos.add((tipo.pk, objeto.pk))
        # Una copia exacta de algo que ya tiene fila no se ofrece (fase 104).
        # Se salta sin crearle fila: si mañana se borra el original, la copia
        # vuelve a estar disponible, que es lo honesto.
        huella = _huella(objeto)
        if huella is not None:
            if huellas is None:
                huellas = _huellas_de_la_biblioteca(user)
            if (tipo.pk, huella) in huellas:
                continue
            huellas.add((tipo.pk, huella))
        salida.append((capitulo, objeto, tipo, n))
    return salida


def _apagados_por_el_grupo(user, libro):
    """Lo que los grupos de este usuario han apagado para el estudio.

    Import perezoso: `clases` depende de `my_library` y no al revés, y esta es
    la única pregunta que la biblioteca le hace a los grupos.
    """
    from clases.libros_de_grupo import apagados_para_estudiar

    return apagados_para_estudiar(user, libro)


# === ENCENDER Y APAGAR RECORTES PARA EL ESTUDIO (fase 152) ===
#
# Un recorte de teoría se lee una vez y ya está: tiene que seguir en el libro
# y en las clases, pero no en la cola de repasos. «Apagado» significa eso y
# nada más.
#
# Por usuario no hace falta nada nuevo: es la lápida de siempre
# (`LibraryItem.descartado`), puesta ANTES de que el objetivo llegue a ofrecer
# el recorte. Por grupo es `GroupBookItem.para_estudiar`, que para el alumnado
# hace de defecto.


def recortes_de(libro, capitulos=None):
    """`[(orden, recorte)]` de los capítulos-recorte, con su sitio en el libro.

    El orden es el índice en el material COMPLETO, el mismo ordinal que usa
    `candidatos_del_objetivo`: una lápida creada aquí y luego recuperada cae
    en el mismo sitio que si la hubiera creado la cola.
    """
    if capitulos is None:
        capitulos = capitulos_de(libro)
    salida, n = [], 0
    for capitulo in capitulos:
        if _es_recorte(capitulo):
            salida.append((n, capitulo))
            n += 1
        else:
            n += len(material_de(capitulo))
    return salida


def anotar_estudio(user, libro, capitulos, group_book=None):
    """Le cuelga a cada capítulo-recorte si está encendido, y devuelve
    `(encendidos, total)`.

    Deja en cada recorte `para_estudiar` y `apagado_por_el_grupo` (apagado
    por su profesor y no por él: la página lo dice, porque un interruptor que
    aparece apagado sin haberlo tocado desconcierta).

    Con `group_book` se mira lo que dice ESE grupo; sin él, lo que vale para
    el usuario: su fila si la tiene, y si no el defecto de sus grupos.
    """
    # Sin `recortes_de`: ese cuenta el material de los capítulos-página, que
    # es parsear su cuerpo, y aquí se pasa en cada visita a la página.
    recortes = [c for c in capitulos if _es_recorte(c)]
    if not recortes:
        return 0, 0
    tipo = ContentType.objects.get_for_model(recortes[0])

    if group_book is not None:
        apagados = set(
            group_book.items.filter(
                content_type=tipo, para_estudiar=False
            ).values_list("object_id", flat=True)
        )
        for recorte in recortes:
            recorte.para_estudiar = recorte.pk not in apagados
            recorte.apagado_por_el_grupo = False
    else:
        propias = {}
        if getattr(user, "is_authenticated", False):
            propias = dict(
                LibraryItem.objects.filter(
                    user=user, content_type=tipo, object_id__in=[r.pk for r in recortes]
                ).values_list("object_id", "descartado")
            )
        del_grupo = {pk for t, pk in _apagados_por_el_grupo(user, libro) if t == tipo.pk}
        for recorte in recortes:
            if recorte.pk in propias:
                recorte.para_estudiar = not propias[recorte.pk]
                recorte.apagado_por_el_grupo = False
            else:
                recorte.para_estudiar = recorte.pk not in del_grupo
                recorte.apagado_por_el_grupo = recorte.pk in del_grupo

    return sum(1 for r in recortes if r.para_estudiar), len(recortes)


def _intacto(item):
    """Una fila que nadie ha usado: se puede borrar sin perder nada."""
    return (
        item.times_viewed == 0
        and not item.favorite
        and not item.notes
        and not item.reviews.exists()
        and not item.sections.exists()
    )


def fijar_estudio(user, libro, recorte, quiero):
    """Enciende o apaga un recorte del libro PARA ESTE USUARIO.

    Apagar es poner la lápida, exista ya la fila o no. Encender tiene tres
    caminos, y el orden importa:

    - Su grupo lo tiene apagado: hace falta una fila viva que diga «yo sí».
    - Hay lápida intacta: se borra, y el recorte vuelve a ser uno más del
      libro, que saldrá cuando le toque. Dejarla viva lo metería en la cola
      hoy mismo, saltándose el orden.
    - Hay lápida con historial: se le quita el descarte y no se borra nada.
    """
    tipo = ContentType.objects.get_for_model(recorte)
    item = LibraryItem.objects.filter(
        user=user, content_type=tipo, object_id=recorte.pk
    ).first()

    if not quiero:
        if item is None:
            orden = next((n for n, r in recortes_de(libro) if r.pk == recorte.pk), 0)
            LibraryItem.objects.create(
                user=user,
                content_type=tipo,
                object_id=recorte.pk,
                libro=libro if _por_referencia(libro) else None,
                orden=orden,
                descartado=True,
            )
        elif not item.descartado:
            item.descartado = True
            item.save(update_fields=["descartado"])
        return

    apagado_por_el_grupo = (tipo.pk, recorte.pk) in _apagados_por_el_grupo(user, libro)
    if item is None:
        if apagado_por_el_grupo:
            orden = next((n for n, r in recortes_de(libro) if r.pk == recorte.pk), 0)
            LibraryItem.objects.create(
                user=user,
                content_type=tipo,
                object_id=recorte.pk,
                libro=libro if _por_referencia(libro) else None,
                orden=orden,
            )
        return
    if not item.descartado:
        return
    if _intacto(item) and not apagado_por_el_grupo:
        item.delete()
    else:
        item.descartado = False
        item.save(update_fields=["descartado"])


def _huella(objeto):
    """La huella SHA-1 del fichero del objeto, o None si no es un fichero.

    Es la de Wagtail (`get_file_hash`), que tienen imágenes y documentos: si la
    columna está vacía la calcula y la guarda, así que cada fichero se lee una
    sola vez en su vida. Un fichero que falta en el disco no tumba la sesión:
    se queda sin huella y se ofrece como hasta ahora.
    """
    obtener = getattr(objeto, "get_file_hash", None)
    if obtener is None:
        return None
    try:
        return obtener() or None
    except (OSError, ValueError) as error:
        logger.warning("Sin huella para %r: %s", objeto, error)
        return None


def _huellas_de_la_biblioteca(user):
    """{(content_type_id, huella)} de cada fichero que el usuario ya tiene.

    Cuentan las filas vivas y las descartadas, de este libro o de cualquier
    otro. Es lo que hace falta porque los libros repiten figuras: el de CAGED
    (medido el 2026-11-07) trae 22 grupos de imágenes idénticas byte a byte, una
    por capítulo, y cada copia es una `Image` distinta. Descartar una no
    descartaba las demás, y la siguiente volvía como material nuevo.
    """
    por_tipo = {}
    for tipo_id, objeto_id in LibraryItem.objects.filter(user=user).values_list(
        "content_type_id", "object_id"
    ):
        por_tipo.setdefault(tipo_id, []).append(objeto_id)

    huellas = set()
    for tipo_id, ids in por_tipo.items():
        modelo = ContentType.objects.get_for_id(tipo_id).model_class()
        if modelo is None or not hasattr(modelo, "get_file_hash"):
            continue
        for objeto in modelo.objects.filter(pk__in=ids):
            huella = _huella(objeto)
            if huella is not None:
                huellas.add((tipo_id, huella))
    return huellas


def previsualizar_relleno(user, cuota, seleccion=None, solo_libros=None):
    """Los elementos que `rellenar_para_sesion` crearía, SIN crearlos.

    Devuelve `LibraryItem` **sin guardar**, para que la vista previa monte la
    sesión exactamente igual que la montará el lanzamiento: se le pasan a
    `construir_sesion` junto a los reales y todo lo demás funciona igual.

    El pk negativo no es un truco sucio, es el requisito: `construir_sesion`
    usa el pk como clave para agrupar y ordenar, y `None` chocaría entre sí en
    cuanto hubiera dos. Negativo y decreciente los mantiene únicos, distintos
    de cualquier real, y en el orden en que se crearían. Nada del camino de
    lectura llama a `save()`.

    Se marcan con `es_nuevo` para que la plantilla pueda decir cuáles van a
    aparecer al empezar.
    """
    from my_library.models import LibraryItem

    items, siguiente_pk = [], -1
    for libro, cuantos in reparto_del_relleno(user, cuota, seleccion, solo_libros):
        for capitulo, objeto, tipo, orden in candidatos_del_objetivo(
            user, libro, cuantos
        ):
            item = LibraryItem(
                pk=siguiente_pk,
                user=user,
                content_type=tipo,
                object_id=objeto.pk,
                # Igual que en la creación real: FK a `Page`, un recorte no cabe.
                source_page=None if _es_recorte(capitulo) else capitulo,
                orden=orden,
                libro=libro if _por_referencia(libro) else None,
            )
            item.es_nuevo = True
            items.append(item)
            siguiente_pk -= 1
    return items


def progreso(user, libro):
    """(capitulos_tocados, capitulos_totales) del libro.

    Un capítulo cuenta como tocado en cuanto uno de sus elementos tiene al menos
    un repaso. Es lo que responde a "por dónde voy": «Semana 12 de 40».
    """
    from my_library.models import ReviewLog

    capitulos = capitulos_de(libro)
    # Un elemento de capítulo-página se agrupa por su página; uno de
    # capítulo-recorte, por sí mismo, porque el recorte ES el capítulo. Contar
    # solo por `source_page_id` metía todos los recortes en el mismo cubo
    # `None`, y un libro de cuarenta recortes marcaba «1 de 40» para siempre.
    con_repaso = {
        _clave_de_capitulo(*fila)
        for fila in ReviewLog.objects.filter(
            item__in=items_del_libro(user, libro, capitulos)
        ).values_list(
            "item__source_page_id", "item__content_type_id", "item__object_id"
        )
    }
    return len(con_repaso), len(capitulos)


def _sin_tocar_del_libro(user, libro, practicados):
    """Cuántos elementos DE ESTE LIBRO tiene el usuario sin practicar todavía."""
    return (
        items_del_libro(user, libro)
        .filter(descartado=False)
        .exclude(pk__in=practicados)
        .count()
    )


def facetas_del_libro(libro):
    """Las etiquetas facetadas que describen este libro.

    Son las de sus capítulos, que es donde viven de verdad: desde C37c las
    páginas etiquetan en `faceted_tags`, y un libro de piano lo es porque sus
    capítulos llevan `instrumento:piano`. Se suman también las del propio
    índice del libro si las tuviera, que hoy no es el caso de ningún tipo de
    página pero cuesta una línea y evita una sorpresa.

    Un capítulo no es siempre una página: desde los libros de recortes puede
    ser un `Recorte`, que etiqueta en `tags` como cualquier documento. Se mira
    el campo que tenga cada uno, con la misma regla que
    `LibraryItem.get_content_tags`. Preguntar solo por `faceted_tags` tumbaba
    el recuento de la sesión en cuanto un objetivo era un libro de recortes.
    """
    etiquetas = set()
    propias = getattr(libro, "faceted_tags", None)
    if propias is not None:
        etiquetas |= {t.name.lower() for t in propias.all()}
    for capitulo in capitulos_de(libro):
        etiquetas |= {t.name.lower() for t in _etiquetas_de(capitulo)}
    return etiquetas


def _etiquetas_de(capitulo):
    """Las etiquetas de un capítulo, esté donde estén.

    Una página las guarda en `faceted_tags`; un recorte, un documento o una
    imagen, en `tags`. Un capítulo sin ninguno de los dos no aporta ninguna.
    """
    for campo in ("faceted_tags", "tags"):
        gestor = getattr(capitulo, campo, None)
        if gestor is not None:
            return list(gestor.all())
    return []


def casa_con_la_seleccion(libro, seleccion):
    """¿Este libro es de lo que se ha elegido estudiar hoy?

    Misma regla que `session.filtrar_por_facetas`, y a propósito: Y entre
    facetas, O dentro de cada faceta. Una selección vacía no filtra nada.
    """
    from my_library import facets

    seleccion = {f: set(v) for f, v in (seleccion or {}).items() if v}
    if not seleccion:
        return True
    del_libro = facets.por_faceta(facetas_del_libro(libro))
    return all(del_libro.get(f, set()) & valores for f, valores in seleccion.items())


def rellenar_para_sesion(user, cuota, seleccion=None, solo_libros=None):
    """Crea material nuevo desde los objetivos activos, si hace falta.

    La cuota de novedad de la sesión es una cuarta parte (fase 5) y no se toca:
    el objetivo decide QUÉ entra, no cuánto. Esto solo se asegura de que haya
    material sin practicar disponible cuando la biblioteca se ha quedado seca.

    **Se mide por objetivo, no sobre la biblioteca entera.** Medirlo global era
    un defecto real, no una simplificación: el 2026-08-25, con dos objetivos
    puestos, el usuario tenía 28 elementos sin tocar —13 de un libro sin
    objetivo y 12 sueltos del índice— así que `cuota - sin_tocar` salía en
    negativo y esto devolvía `[]` **en cada sesión**. La creación perezosa
    estaba de hecho apagada, y ningún objetivo podía aportar nada. Un elemento
    suelto de hace meses no satisface la intención "quiero estudiarme CAGED".

    **Con varios objetivos, cada uno mantiene su propia reserva** de
    `techo(cuota / nº objetivos)` elementos sin tocar. Así ningún libro con
    material acumulado tapa a los demás: es la mitad de "alternar la cuota".
    La otra mitad está en `session.construir_sesion`, que reparte la novedad
    entre libros al ELEGIR — sin las dos, un libro con trece pendientes se
    queda con todos los huecos de novedad de todas las sesiones.

    **Y respeta el filtro de facetas de la sesión** (decisión del principal,
    2026-08-26: *"el filtro debería frenar también la creación. No quiero
    material acumulado"*). Antes esto corría antes del filtro y sin saber nada
    de él: elegir piano dejaba la sesión de piano, sí, pero ese mismo día se
    creaba material de los libros de guitarra, que se caía del filtro y se
    quedaba en la biblioteca sin tocar. Un mes estudiando solo piano dejaba las
    guitarras con material nuevo que nadie había pedido, compitiendo luego en
    las sesiones sin filtrar. Es la misma clase de defecto que la fase 12.

    Con el filtro puesto, la reserva se reparte entre los objetivos QUE CASAN:
    eligiendo piano con un solo libro de piano, sus tres huecos son suyos.

    Devuelve los elementos creados.
    """
    return [
        item
        for libro, cuantos in reparto_del_relleno(user, cuota, seleccion, solo_libros)
        for item in siguiente_del_objetivo(user, libro, cuantos)
    ]


def reparto_del_relleno(user, cuota, seleccion=None, solo_libros=None):
    """`[(libro, cuantos)]` — qué objetivo aporta cuánto. SIN efectos.

    Se extrajo de `rellenar_para_sesion` para que la vista previa use la MISMA
    aritmética que la creación en vez de una copia parecida. Una vista previa
    que calcula distinto que lo que va a pasar no es una vista previa: es otra
    respuesta a la misma pregunta, y tarde o temprano se contradicen.
    """
    from my_library.models import LibraryGoal, ReviewLog

    if cuota <= 0:
        return []

    objetivos = list(
        LibraryGoal.objects.filter(user=user, activo=True).order_by("created_at", "pk")
    )
    # Elegir un libro concreto es un filtro más fuerte que las facetas: dice
    # exactamente qué objetivo puede aportar hoy, sin aproximar por etiquetas.
    if solo_libros:
        objetivos = [o for o in objetivos if o.libro_id in set(solo_libros)]
    objetivos = [
        o for o in objetivos if casa_con_la_seleccion(o.libro.specific, seleccion)
    ]
    if not objetivos:
        return []

    practicados = set(
        ReviewLog.objects.filter(user=user).values_list("item_id", flat=True)
    )
    libros = {o.pk: o.libro.specific for o in objetivos}
    disponible = {
        o.pk: _sin_tocar_del_libro(user, libros[o.pk], practicados) for o in objetivos
    }

    # Reserva POR OBJETIVO, no un déficit global. Medido en producción el
    # 2026-08-25 con tres objetivos: la suma de material sin tocar de objetivo
    # era 15 y la cuota 2, así que un déficit global daba -13 y no se creaba
    # nada — con CAGED a cero. Un objetivo con trece elementos pendientes
    # tapaba a los otros dos. Cada objetivo mantiene ahora su propia reserva.
    reserva = -(-cuota // len(objetivos))  # techo de la división
    reparto = []
    for objetivo in objetivos:
        faltan = reserva - disponible[objetivo.pk]
        if faltan > 0:
            # Si el libro se ha acabado dará menos de lo pedido, y ya está: la
            # reserva es un techo por objetivo, no una cuota que llenar.
            reparto.append((libros[objetivo.pk], faltan))
    return reparto


def contexto_en_el_libro(item, palabras=60):
    """(texto, titulo_capitulo, url_capitulo) de dónde sale este elemento.

    Responde a "¿qué era esto?" sin salir de la sesión. El texto es el párrafo
    que rodea a la imagen en el cuerpo del capítulo: en estos libros las
    imágenes van incrustadas en el texto, así que lo que hay justo antes es la
    explicación del ejercicio.

    Devuelve `(None, None, None)` si el elemento no viene de una página, que es
    el caso de lo que se añadió suelto desde el índice.
    """
    from bs4 import BeautifulSoup

    if not item.source_page_id:
        return None, None, None

    capitulo = item.source_page.specific
    url = capitulo.url
    titulo = capitulo.title
    cuerpo = getattr(capitulo, "body", None)
    if not cuerpo:
        return None, titulo, url

    soup = BeautifulSoup(cuerpo, "html.parser")
    marca = soup.find("embed", embedtype="image", id=str(item.object_id))
    if marca is None:
        return None, titulo, url

    # El párrafo de antes explica el ejercicio; el de después, si lo hay, suele
    # comentarlo. Se cogen los dos y se recorta, que es lo que cabe en una
    # ventana sin taparte la partitura.
    trozos = []
    anterior = marca.find_previous(["p", "h2", "h3", "li"])
    if anterior is not None:
        trozos.append(anterior.get_text(" ", strip=True))
    siguiente = marca.find_next(["p", "h2", "h3", "li"])
    if siguiente is not None:
        trozos.append(siguiente.get_text(" ", strip=True))

    texto = " ".join(t for t in trozos if t)
    if not texto:
        return None, titulo, url

    corte = texto.split()
    if len(corte) > palabras:
        texto = " ".join(corte[:palabras]) + "…"
    return texto, titulo, url
