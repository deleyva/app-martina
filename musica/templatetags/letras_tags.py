import re

from django import template

from musica.letras import puede_editar

register = template.Library()

# El identificador de once caracteres de un vídeo, venga como venga el enlace:
# `watch?v=`, `youtu.be/`, `embed/` o `shorts/`.
_YOUTUBE_ID = re.compile(
    r"(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:[^\"'\s<>]*?&(?:amp;)?)?v=|embed/|shorts/)|youtu\.be/)([\w-]{11})"
)


def videoclip_de(page):
    """El videoclip de la canción: el primer vídeo de YouTube del cuerpo.

    La plantilla de PublishIES abre los recursos con el videoclip oficial y
    pone después un tutorial por instrumento, así que el primero es el bueno.
    `None` si no hay ninguno.
    """
    m = _YOUTUBE_ID.search(getattr(page, "body", "") or "")
    if not m:
        return None
    return {"id": m.group(1), "url": f"https://www.youtube.com/watch?v={m.group(1)}"}


@register.simple_tag
def videoclip(page):
    """`{% videoclip page as video %}` para el «📺 Vídeo» del visor (fase 85)."""
    return videoclip_de(page)


@register.simple_tag(takes_context=True)
def patrones_del_visor(context, page):
    """`{% patrones_del_visor page as patrones %}`: el «🎸 Patrones» del visor (fase 137).

    JSON con una entrada por patrón enlazado que quien mira puede ver: el
    rótulo de su pestaña y de dónde se trae. Vacío si no hay ninguno.
    """
    import json

    from django.urls import reverse

    from musica.enlaces import patrones_visibles, rotulo_de

    if not page:
        return ""
    lista = [
        {"rotulo": rotulo_de(p["enlace"]), "url": reverse("musica:patron_en_el_visor", args=[p["enlace"].pk])}
        for p in patrones_visibles(page, context.get("request"))
    ]
    return json.dumps(lista, ensure_ascii=False) if lista else ""


@register.simple_tag(takes_context=True)
def punto_de_la_capa(context, page):
    """`{% punto_de_la_capa page as capa %}`: el visor abierto desde un patrón (fase 153).

    JSON con el punto guardado en el enlace de `?enlace=`, o vacío si el visor
    no se ha abierto desde la tarjeta de un patrón.
    """
    import json

    from musica.enlaces import punto_de_la_capa as punto

    datos = punto(page, context.get("request"))
    return json.dumps(datos, ensure_ascii=False) if datos else ""


@register.filter
def editable_por(page, user):
    """`{% if page|editable_por:request.user %}`: el permiso de Wagtail."""
    return bool(page) and puede_editar(page, user)


@register.simple_tag
def pistas_de_practica(page, user):
    """Lo que necesita el reproductor de práctica del visor (fase 82).

    `mostrar` es falso cuando no hay nada que oír ni permiso para subir: el
    alumno de una canción sin pistas no ve ningún botón nuevo.
    """
    from django.urls import reverse

    puede = bool(page) and puede_editar(page, user)
    pistas = [p.a_json() for p in page.pistas_de_practica.all()] if page else []
    return {
        "mostrar": bool(pistas) or puede,
        "datos": {
            "pistas": pistas,
            "puedeEditar": puede,
            "subir": reverse("musica:pista_subir", args=[page.pk]) if puede else "",
        },
    }
