"""Canciones y patrones enlazados en los dos sentidos (fase 132).

Un `PatronDeCancion` une un patrón de una ficha (de piano o de rasgueo) con el
artículo de una canción que lo usa. Se crea desde la ficha, debajo del patrón,
o desde el artículo de la canción, en «Para tocarla»: es el mismo dato.

El permiso es el de Wagtail sobre la página desde la que se enlaza, como en el
resto de las fichas (`musica/audicion.py`). Quitar un enlace lo puede hacer
quien edite cualquiera de las dos páginas.

Un enlace no es contenido de la página: no pasa por revisiones ni por
publicar. Es una relación, como añadir un medio a una sesión.
"""

from django.db.models import Max
from django.http import HttpResponseBadRequest, HttpResponseForbidden, HttpResponseNotFound
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from musica.audicion import _ficha_editable, _puede_editar, _responder
from musica.models import DictadoPage, EjercicioDeFicha, PatronDeCancion, RecursoPage
from musica.services import audicion, patrones


def patrones_visibles(cancion, request, semitonos=0):
    """Los patrones enlazados a una canción que quien mira puede ver.

    No sale un enlace cuyo ejercicio se borró de la ficha, ni el de una ficha
    sin publicar, ni el de una ficha que quien mira no puede ver (la de un
    libro privado o protegido): la canción no es una puerta de atrás al libro.
    Lo usan «Para tocarla» y el «🎸 Patrones» del visor de letra (fase 137).
    """
    from cms.visibilidad import check_page_visibility

    # Sin `pk` es la vista previa de una canción que se está creando: aún no
    # puede tener enlaces, y la relación no se puede consultar (fase 138).
    if cancion.pk is None:
        return []
    resultado = []
    visibles = {}
    for enlace in cancion.patrones_enlazados.select_related("ejercicio__ficha"):
        ficha = enlace.ejercicio.ficha
        transporte = enlace.transporte(semitonos)
        if transporte is None or not ficha.live:
            continue
        if ficha.pk not in visibles:
            visibles[ficha.pk] = request is not None and check_page_visibility(ficha, request) is None
        if visibles[ficha.pk]:
            resultado.append({"enlace": enlace, "ficha": ficha, "transporte": transporte})
    return resultado


def rotulo_de(enlace):
    """«Estribillo · 🎹 I – IV»: lo que dice la pestaña del patrón en el visor."""
    icono, _, tipo = enlace.ejercicio.describir()
    if enlace.seccion:
        # Con la sección delante, del tipo basta lo primero: «Rasgueo de ukelele».
        return f"{enlace.seccion} · {icono} {tipo.split(' · ')[0]}"
    return f"{icono} {tipo}"


@require_GET
def patron_en_el_visor(request, pk):
    """Un patrón de la canción, para la capa del visor de letra (fase 137).

    Es el parcial de los libros en tamaño de clase, en el tono que se está
    viendo en la letra (`?tono=`, en semitonos). Quien no puede ver la canción
    o la ficha recibe un 404, igual que si el enlace no existiera.
    """
    from cms.visibilidad import check_page_visibility

    enlace = get_object_or_404(PatronDeCancion.objects.select_related("cancion", "ejercicio__ficha"), pk=pk)
    cancion = enlace.cancion
    if not cancion.live or check_page_visibility(cancion, request) is not None:
        return HttpResponseNotFound("No hay tal patrón.")
    try:
        semitonos = max(-11, min(11, int(request.GET.get("tono") or 0)))
    except ValueError:
        semitonos = 0
    for p in patrones_visibles(cancion, request, semitonos):
        if p["enlace"].pk == enlace.pk:
            return render(request, "musica/partials/patron_en_el_visor.html", p)
    return HttpResponseNotFound("No hay tal patrón.")


def _crear(cancion, ejercicio, post):
    """El enlace, creado o puesto al día. La canción de meta de una ficha es una sola."""
    seccion = (post.get("seccion") or "").strip()[:80]
    es_meta = bool(post.get("es_meta"))
    enlace, nuevo = PatronDeCancion.objects.get_or_create(
        cancion=cancion,
        ejercicio=ejercicio,
        defaults={
            "seccion": seccion,
            "es_meta": es_meta,
            "orden": (PatronDeCancion.objects.filter(cancion=cancion).aggregate(m=Max("orden"))["m"] or 0) + 1,
        },
    )
    if not nuevo:
        enlace.seccion, enlace.es_meta = seccion, es_meta
        enlace.save(update_fields=["seccion", "es_meta"])
    if es_meta:
        # «De meta» es de la canción en el capítulo: lo llevan todos sus
        # enlaces en esa ficha, y lo pierden los de las demás canciones.
        de_la_ficha = PatronDeCancion.objects.filter(ejercicio__ficha=ejercicio.ficha)
        de_la_ficha.exclude(cancion=cancion).update(es_meta=False)
        de_la_ficha.filter(cancion=cancion).update(es_meta=True)
    return enlace


@require_POST
def enlazar_cancion(request, page_id, bloque_id):
    """Desde la ficha: esta canción usa este patrón."""
    ficha, error = _ficha_editable(request, page_id)
    if error:
        return error
    try:
        if audicion.tipo_de(ficha, bloque_id) not in patrones.TIPOS_ENLAZABLES:
            raise audicion.EjercicioNoEncontrado(bloque_id)
    except audicion.EjercicioNoEncontrado:
        return HttpResponseNotFound("Ese patrón ya no está en la ficha.")
    try:
        cancion = RecursoPage.objects.get(pk=int(request.POST.get("cancion") or 0))
    except (ValueError, RecursoPage.DoesNotExist):
        return HttpResponseBadRequest("Elige una canción.")
    ejercicio, _ = EjercicioDeFicha.objects.get_or_create(ficha_id=ficha.pk, bloque_id=bloque_id)
    _crear(cancion, ejercicio, request.POST)
    return _responder(request, ficha)


@require_POST
def enlazar_patron(request, page_id):
    """Desde el artículo de la canción: se toca con este patrón."""
    cancion = get_object_or_404(RecursoPage, pk=page_id)
    if not _puede_editar(cancion, request.user):
        return HttpResponseForbidden("No puedes editar esta canción.")
    try:
        ejercicio = EjercicioDeFicha.objects.select_related("ficha").get(
            pk=int(request.POST.get("ejercicio") or 0)
        )
    except (ValueError, EjercicioDeFicha.DoesNotExist):
        return HttpResponseBadRequest("Elige un patrón.")
    bloque, _ = ejercicio.bloque_y_numero()
    if bloque is None or bloque.block_type not in patrones.TIPOS_ENLAZABLES:
        return HttpResponseBadRequest("Eso no es un patrón.")
    _crear(cancion, ejercicio, request.POST)
    return redirect((cancion.get_url(request) or "/") + "#para-tocarla")


def url_de_la_cancion(enlace):
    """Dónde abre «▶ Ver» la canción de un enlace (fase 153), o `None` sin letra.

    Es el visor de letra a pantalla completa, que ya trae el videoclip, la
    práctica y el resumen; `?enlace=` le dice desde qué patrón se abre.
    """
    from django.contrib.contenttypes.models import ContentType
    from django.urls import reverse

    letra = enlace.cancion.obtener_letra_con_acordes()
    if letra is None:
        return None
    tipo = ContentType.objects.get_for_model(letra)
    return reverse("my_library:view_content_object", args=[tipo.pk, letra.pk]) + f"?enlace={enlace.pk}"


def punto_de_la_capa(cancion, request):
    """Lo que el visor de letra necesita cuando se abre desde un patrón (fase 153).

    `None` si no se abre así, o si el `?enlace=` es de otra canción: el punto
    de un enlace no vale para otra. `guardar` solo va para quien edita la ficha.
    """
    from django.urls import reverse

    if request is None or cancion is None or cancion.pk is None:
        return None
    try:
        pk = int(request.GET.get("enlace") or 0)
    except ValueError:
        return None
    enlace = PatronDeCancion.objects.select_related("ejercicio__ficha").filter(pk=pk, cancion_id=cancion.pk).first()
    if enlace is None:
        return None
    punto = {"desde": enlace.video_desde, "parrafo": enlace.parrafo, "seccion": enlace.seccion}
    if _puede_editar(enlace.ejercicio.ficha, request.user):
        punto["guardar"] = reverse("musica:guardar_punto", args=[enlace.pk])
    return punto


def _entero(valor, maximo):
    """Un entero entre 0 y `maximo`, o `None` si viene vacío. `ValueError` si no es un número."""
    if valor in (None, ""):
        return None
    numero = int(float(valor))
    if not 0 <= numero <= maximo:
        raise ValueError(valor)
    return numero


@require_POST
def guardar_punto(request, pk):
    """«📌 Empezar aquí»: el segundo del vídeo y el párrafo de la letra (fase 153).

    Lo guarda quien puede editar la ficha del patrón. Vacíos, se quita el punto.
    """
    from django.http import JsonResponse

    enlace = get_object_or_404(PatronDeCancion.objects.select_related("ejercicio__ficha"), pk=pk)
    if not _puede_editar(enlace.ejercicio.ficha, request.user):
        return HttpResponseForbidden("No puedes editar esta ficha.")
    try:
        enlace.video_desde = _entero(request.POST.get("desde"), 6 * 3600)
        enlace.parrafo = _entero(request.POST.get("parrafo"), 2000)
    except ValueError:
        return HttpResponseBadRequest("Eso no es un punto de la canción.")
    enlace.save(update_fields=["video_desde", "parrafo"])
    return JsonResponse({"desde": enlace.video_desde, "parrafo": enlace.parrafo})


@require_POST
def quitar_enlace(request, pk):
    enlace = get_object_or_404(PatronDeCancion.objects.select_related("cancion", "ejercicio__ficha"), pk=pk)
    ficha, cancion = enlace.ejercicio.ficha, enlace.cancion
    if not (_puede_editar(ficha, request.user) or _puede_editar(cancion, request.user)):
        return HttpResponseForbidden("No puedes quitar este enlace.")
    enlace.delete()
    if request.POST.get("desde") == "cancion" or not _puede_editar(ficha, request.user):
        return redirect((cancion.get_url(request) or "/") + "#para-tocarla")
    return _responder(request, audicion.ficha_para_editar(DictadoPage.objects.get(pk=ficha.pk)))
