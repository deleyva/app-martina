"""Tareas en segundo plano de `musica` (Huey)."""

import logging
import os
import subprocess
import tempfile
import threading

from django.core.files.base import File
from huey.contrib.djhuey import db_task

logger = logging.getLogger(__name__)

# El servidor tiene 3,8 GB de memoria y es donde se da clase (se colgó entero
# el 2026-11-21). Por eso: 480p, un solo hilo, `veryfast`, prioridad baja y de
# uno en uno (`_DE_UNO_EN_UNO`: los trabajadores de Huey son hilos). Un vídeo de un minuto del móvil se queda en 3-6 MB.
ORDEN_FFMPEG = [
    "nice", "-n", "15",
    "ffmpeg", "-nostdin", "-y", "-i", "{entrada}",
    "-vf", "scale=-2:'min(480,ih)'",
    "-r", "24",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
    "-pix_fmt", "yuv420p",
    "-threads", "1",
    "-c:a", "aac", "-b:a", "96k", "-ac", "2",
    "-movflags", "+faststart",
    "{salida}",
]
TIEMPO_MAXIMO = 20 * 60
_DE_UNO_EN_UNO = threading.Lock()


def comprimir(entrada, salida):
    """Lanza ffmpeg. Devuelve "" si fue bien, o el final de su queja."""
    orden = [p.format(entrada=entrada, salida=salida) for p in ORDEN_FFMPEG]
    try:
        r = subprocess.run(orden, capture_output=True, text=True, timeout=TIEMPO_MAXIMO, check=False)
    except subprocess.TimeoutExpired:
        return "ffmpeg tardó más de 20 minutos."
    except FileNotFoundError:
        return "ffmpeg no está instalado."
    if r.returncode != 0 or not os.path.exists(salida) or os.path.getsize(salida) == 0:
        return (r.stderr or "ffmpeg falló sin decir por qué.")[-1500:]
    return ""


@db_task()
def comprimir_video_de_renglon(video_id):
    """Comprime el vídeo subido y, si sale bien, borra el original.

    Si falla, el original se queda y el vídeo se sigue viendo: se pierde
    espacio, no el vídeo.
    """
    from musica.models import VideoDeRenglon

    video = VideoDeRenglon.objects.filter(pk=video_id).first()
    if video is None or not video.archivo or video.comprimido:
        return
    video.estado = VideoDeRenglon.PROCESANDO
    video.save(update_fields=["estado"])

    descriptor, salida = tempfile.mkstemp(suffix=".mp4", prefix="video_renglon_")
    os.close(descriptor)
    try:
        with _DE_UNO_EN_UNO:
            error = comprimir(video.archivo.path, salida)
        if error:
            logger.error("Vídeo de renglón %s: %s", video_id, error)
            video.estado, video.error = VideoDeRenglon.FALLIDO, error
            video.save(update_fields=["estado", "error"])
            return
        with open(salida, "rb") as f:
            video.comprimido.save("comprimido.mp4", File(f), save=False)
        video.bytes_comprimido = video.comprimido.size
        almacen, nombre_original = video.archivo.storage, video.archivo.name
        video.archivo = ""
        video.estado, video.error = VideoDeRenglon.LISTO, ""
        video.save()
        almacen.delete(nombre_original)
    finally:
        if os.path.exists(salida):
            os.remove(salida)
