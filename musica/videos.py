"""Vídeos de renglón de la letra con acordes (fase 151).

«Así hago yo esta parte»: un vídeo corto colgado de un renglón, con una
etiqueta («Guitarra 1», «Guitarra 2») para repasar luego solo los de una.

**Quién.** Los ve quien puede ver la canción y tiene sesión. Los sube quien
puede editarla, su dueño o un invitado del libro (`InvitadoDeLibro`). Cada uno
borra y cambia los suyos; quien puede editar la canción, todos.

**El fichero no sale por `/media/`**: nginx no entrega `videos_renglon/` y la
única puerta es `video_ver`. En producción la vista no manda el fichero: le
dice a nginx cuál entregar (`X-Accel-Redirect`), que es quien sabe de rangos.
Sin rangos, Safari no reproduce un vídeo. En local, sin nginx, los rangos los
atiende la propia vista.
"""

import json
import mimetypes
import re
from pathlib import Path

from django.conf import settings
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseForbidden,
    JsonResponse,
)
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_POST

from cms.visibilidad import check_page_visibility
from martina_bescos_app.users.permisos import es_invitado_de
from musica.letras import puede_editar
from musica.models import RecursoPage, VideoDeRenglon


def puede_ver(page, request):
    return bool(request.user.is_authenticated and check_page_visibility(page, request) is None)


def puede_subir(page, request):
    user = request.user
    if not puede_ver(page, request):
        return False
    return bool(
        user.is_superuser
        or page.owner_id == user.pk
        or es_invitado_de(user, page)
        or puede_editar(page, user)
    )


def _puede_gestionar(page, user):
    return bool(user.is_superuser or page.owner_id == user.pk or puede_editar(page, user))


def _recurso(page_id):
    return get_object_or_404(RecursoPage, pk=page_id).specific


def _lista(page, request):
    gestiona = _puede_gestionar(page, request.user)
    videos = list(page.videos_de_renglon.select_related("autor"))
    etiquetas = list(VideoDeRenglon.ETIQUETAS_BASE)
    # Las etiquetas ya usadas en el libro entero: en la canción siguiente se
    # ofrece «Bajo» si alguien lo escribió en la anterior.
    usadas = (
        VideoDeRenglon.objects.filter(recurso__path__startswith=page.path[: -page.steplen])
        .values_list("etiqueta", flat=True)
        .distinct()
    )
    for etiqueta in sorted(usadas):
        if etiqueta not in etiquetas:
            etiquetas.append(etiqueta)
    return {
        "videos": [v.a_json(request.user, gestiona) for v in videos],
        "etiquetas": etiquetas,
        "puede_subir": puede_subir(page, request),
    }


@require_GET
def videos_de_recurso(request, page_id):
    page = _recurso(page_id)
    if not puede_ver(page, request):
        return HttpResponseForbidden("No puedes ver los vídeos de esta canción.")
    return JsonResponse(_lista(page, request))


@require_POST
def video_subir(request, page_id):
    page = _recurso(page_id)
    if not puede_subir(page, request):
        return HttpResponseForbidden("No puedes añadir vídeos a esta canción.")

    etiqueta = VideoDeRenglon.limpiar_etiqueta(request.POST.get("etiqueta"))
    if not etiqueta:
        return JsonResponse({"error": "Falta la etiqueta (por ejemplo, Guitarra 1)."}, status=400)

    archivo = request.FILES.get("archivo")
    enlace = (request.POST.get("enlace") or "").strip()
    if archivo and enlace:
        return JsonResponse({"error": "O un vídeo o un enlace, no las dos cosas."}, status=400)
    if archivo:
        if Path(archivo.name).suffix.lower() not in VideoDeRenglon.EXTENSIONES:
            return JsonResponse({"error": "Ese fichero no es un vídeo que sepa leer (mp4, mov, webm)."}, status=400)
        if archivo.size > VideoDeRenglon.TAMANO_MAXIMO:
            return JsonResponse({"error": "El vídeo pasa de 300 MB. Grábalo más corto."}, status=400)
    elif enlace:
        if not VideoDeRenglon.id_de_youtube(enlace):
            return JsonResponse({"error": "Ese enlace no es de un vídeo de YouTube."}, status=400)
    else:
        return JsonResponse({"error": "Falta el vídeo o el enlace."}, status=400)

    def entero(clave):
        valor = request.POST.get(clave, "")
        return min(int(valor), 30000) if str(valor).isdigit() else 0

    video = VideoDeRenglon(
        recurso=page,
        autor=request.user,
        etiqueta=etiqueta,
        nota=" ".join((request.POST.get("nota") or "").split())[:200],
        renglon_texto=(request.POST.get("texto") or "")[:300],
        renglon_ocurrencia=entero("ocurrencia"),
        renglon_indice=entero("indice"),
        enlace=enlace,
        estado=VideoDeRenglon.LISTO if enlace else VideoDeRenglon.PENDIENTE,
    )
    if archivo:
        video.bytes_original = archivo.size
        video.archivo.save(archivo.name, archivo, save=False)
    video.save()
    if archivo:
        from django.db import transaction

        from musica.tasks import comprimir_video_de_renglon

        # Al confirmar, no antes: las peticiones van en una transacción
        # (`ATOMIC_REQUESTS`) y Huey, que es otro proceso, buscaba un vídeo que
        # aún no estaba en la base y lo dejaba «pendiente» para siempre
        # (2026-12-19, primera subida en producción).
        transaction.on_commit(lambda: comprimir_video_de_renglon(video.pk))
    return JsonResponse(video.a_json(request.user, _puede_gestionar(page, request.user)), status=201)


def _video_mio(request, pk):
    """El vídeo, si quien lo pide puede cambiarlo o borrarlo; si no, None."""
    video = get_object_or_404(VideoDeRenglon.objects.select_related("autor"), pk=pk)
    page = video.recurso.specific
    if not puede_ver(page, request):
        return None, page
    if video.autor_id == request.user.pk or _puede_gestionar(page, request.user):
        return video, page
    return None, page


@require_POST
def video_guardar(request, pk):
    video, page = _video_mio(request, pk)
    if video is None:
        return HttpResponseForbidden("No puedes cambiar este vídeo.")
    try:
        datos = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponseBadRequest("JSON no válido.")
    if not isinstance(datos, dict):
        return HttpResponseBadRequest("JSON no válido.")
    campos = []
    if "etiqueta" in datos:
        etiqueta = VideoDeRenglon.limpiar_etiqueta(datos["etiqueta"])
        if not etiqueta:
            return JsonResponse({"error": "La etiqueta no puede quedar vacía."}, status=400)
        video.etiqueta = etiqueta
        campos.append("etiqueta")
    if "nota" in datos:
        video.nota = " ".join(str(datos["nota"] or "").split())[:200]
        campos.append("nota")
    if campos:
        video.save(update_fields=campos)
    return JsonResponse(video.a_json(request.user, _puede_gestionar(page, request.user)))


@require_POST
def video_borrar(request, pk):
    video, _ = _video_mio(request, pk)
    if video is None:
        return HttpResponseForbidden("No puedes borrar este vídeo.")
    video.delete()
    return JsonResponse({"ok": True})


_RANGO = re.compile(r"bytes=(\d*)-(\d*)$")


@require_GET
def video_ver(request, pk):
    video = get_object_or_404(VideoDeRenglon, pk=pk)
    if not puede_ver(video.recurso.specific, request):
        raise Http404("No existe.")
    fichero = video.fichero
    if not fichero:
        raise Http404("Este vídeo no tiene fichero.")
    tipo = mimetypes.guess_type(fichero.name)[0] or "video/mp4"

    if getattr(settings, "VIDEOS_POR_NGINX", False):
        respuesta = HttpResponse(content_type=tipo)
        # La ruta es la de nginx (`location ^~ /media/videos_renglon/`), no `MEDIA_URL`.
        respuesta["X-Accel-Redirect"] = "/media/" + fichero.name
        respuesta["Cache-Control"] = "private, max-age=3600"
        return respuesta

    # Sin nginx delante (local, tests): los rangos, a mano.
    total = fichero.size
    rango = _RANGO.match(request.headers.get("Range", "").strip())
    if not rango or (not rango.group(1) and not rango.group(2)):
        respuesta = FileResponse(fichero.open("rb"), content_type=tipo)
        respuesta["Accept-Ranges"] = "bytes"
        return respuesta
    if rango.group(1):
        inicio = int(rango.group(1))
        fin = min(int(rango.group(2)), total - 1) if rango.group(2) else total - 1
    else:
        inicio, fin = max(total - int(rango.group(2)), 0), total - 1
    if inicio > fin or inicio >= total:
        respuesta = HttpResponse(status=416)
        respuesta["Content-Range"] = f"bytes */{total}"
        return respuesta
    with fichero.open("rb") as f:
        f.seek(inicio)
        trozo = f.read(fin - inicio + 1)
    respuesta = HttpResponse(trozo, status=206, content_type=tipo)
    respuesta["Content-Range"] = f"bytes {inicio}-{fin}/{total}"
    respuesta["Accept-Ranges"] = "bytes"
    return respuesta
