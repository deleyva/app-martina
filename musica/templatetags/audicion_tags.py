"""Etiquetas de las fichas: audición (fase 111) y patrones de piano (fases 114 y 115)."""

import json

from django import template

from musica.services import patrones
from musica.services.audicion import DISTANCIAS, etiqueta_de_cents

register = template.Library()


@register.filter
def pares_json(valor):
    """Los pares de un test audiométrico como JSON para el reproductor."""
    pares = valor.get("pares") or []
    return json.dumps(
        [{"f": float(p.get("f") or 0), "sube": bool(p.get("sube"))} for p in pares]
    )


@register.filter
def cents_legibles(cents):
    """«¼ de tono · 50 cents»."""
    try:
        return etiqueta_de_cents(float(cents))
    except (TypeError, ValueError):
        return ""


@register.simple_tag
def ejercicios_a_pintar(ficha, solo=None):
    """`[(bloque, numero)]` de la ficha, o solo el del bloque `solo` (fase 112).

    Con `solo` y el bloque ya borrado devuelve una lista vacía, y el parcial lo
    dice; nunca cae a la ficha entera, que es justo lo que no se quiere ver.
    """
    ejercicios = ficha.ejercicios()
    if not solo:
        return ejercicios
    return [(b, n) for b, n in ejercicios if n and b.id == solo]


@register.simple_tag
def distancias_audicion():
    """[(clave, etiqueta)] para el selector del editor."""
    return [(clave, etiqueta_de_cents(cents)) for clave, cents, _ in DISTANCIAS]


@register.filter
def dictado_json(valor):
    """Lo que el reproductor de dictados necesita de un bloque `dictado_abc`."""
    return json.dumps(
        {
            "abc": valor.get("abc") or "",
            "tipo": valor.get("tipo") or "melodico",
            "tempo": int(valor.get("tempo") or 60),
            "timbre": valor.get("timbre") or "",
            "repeticiones": int(valor.get("repeticiones") or 2),
            "silencio": int(valor.get("silencio") if valor.get("silencio") is not None else 10),
            "cuenta_previa": bool(valor.get("cuenta_previa")),
        }
    )


@register.simple_tag
def timbres_dictado():
    """[(clave, etiqueta)] para el selector de timbre."""
    return [
        ("", "El de siempre (piano en melódicos, flauta en rítmicos)"),
        ("piano", "Piano"),
        ("epiano", "Piano eléctrico"),
        ("flauta", "Flauta"),
        ("sinte", "Sintetizador suave"),
    ]


# --- Patrones de piano (fases 114 y 115) ---------------------------------------


@register.filter
def patron_json(valor):
    """Lo que el navegador necesita de un bloque `patron_piano`: grados, no notas."""
    return json.dumps(patrones.para_el_navegador(valor))


@register.filter
def progresion_legible(valor):
    """«I – V – V – I», o «i – v – iv – i» en una menor; vacío si no se entiende."""
    return patrones.progresion_legible(valor)


@register.filter
def nombre_del_patron(clave):
    return patrones.nombre_del_patron(clave) or clave


@register.simple_tag
def patrones_de_piano():
    """[(id, nombre)] para el desplegable, de más fácil a más difícil."""
    return patrones.patrones()


@register.simple_tag
def tonalidades_de_piano(como=None):
    """[(id, nombre)] para el desplegable de quien mira.

    Con `como` (la tonalidad del patrón), solo las de su modo: transportar no
    cambia una progresión menor en una mayor.
    """
    return patrones.tonalidades(patrones.modo_de(como) if como else None)


@register.simple_tag
def tonalidades_de_piano_por_modo():
    """[("Mayores", [(id, nombre), …]), ("Menores", […])] para el desplegable del editor."""
    return patrones.tonalidades_por_modo()


# --- Rasgueos de ukelele, estilos y canciones enlazadas (fase 132) --------------


@register.simple_tag
def transportado(valor, transporte=None):
    """El valor del bloque, o el mismo llevado a una canción si se pinta en su artículo."""
    return transporte or valor


@register.filter
def rasgueo_json(valor):
    """Lo que el navegador necesita de un bloque `patron_rasgueo`."""
    return json.dumps(patrones.rasgueo_para_el_navegador(valor))


@register.filter
def nombre_del_rasgueo(clave):
    return patrones.nombre_del_patron(clave, patrones.RASGUEO) or clave


@register.simple_tag
def patrones_de_rasgueo():
    """[(id, nombre)] para el desplegable, de más fácil a más difícil."""
    return patrones.patrones(patrones.RASGUEO)


@register.simple_tag
def estilo_del_patron(clave, tipo="patron_piano"):
    """`{"nombre": "reggae", "url": …}` o vacío: el estilo es opcional.

    `url` es la de la unidad publicada de ese estilo (`tipo:unidad` y
    `estilo:<nombre>`), si la hay.
    """
    from musica.models import RecursoPage

    nombre = patrones.estilo_del_patron(clave, tipo)
    if not nombre:
        return {}
    unidad = (
        RecursoPage.objects.live()
        .filter(faceted_tags__name=f"estilo:{nombre}")
        .filter(faceted_tags__name="tipo:unidad")
        .first()
    )
    return {"nombre": nombre, "url": unidad.url if unidad else ""}


@register.simple_tag
def canciones_del_ejercicio(ficha, bloque_id):
    """Los enlaces de un patrón con sus canciones, la de meta primero."""
    from musica.models import PatronDeCancion

    return list(
        PatronDeCancion.objects.filter(ejercicio__ficha_id=ficha.pk, ejercicio__bloque_id=bloque_id)
        .select_related("cancion")
        .order_by("-es_meta", "cancion__title")
    )


@register.simple_tag
def ver_la_cancion(enlace):
    """Dónde abre «▶ Ver» la canción de un enlace, encima del patrón (fase 153)."""
    from musica.enlaces import url_de_la_cancion

    return url_de_la_cancion(enlace) or ""


@register.simple_tag
def canciones_enlazables():
    """[(pk, título)] de las canciones publicadas: las que tienen letra con acordes."""
    from musica.models import RecursoPage

    return list(RecursoPage.objects.live().exclude(chordpro="").order_by("title").values_list("pk", "title"))


@register.simple_tag(takes_context=True)
def patrones_de_la_cancion(context, page):
    """Lo que pinta «Para tocarla»: cada patrón enlazado, llevado a la canción.

    No sale un enlace cuyo ejercicio se borró de la ficha, ni el de una ficha
    sin publicar, ni el de una ficha que quien mira no puede ver (la de un
    libro privado o protegido): la canción no es una puerta de atrás al libro.
    """
    from musica.enlaces import patrones_visibles

    return patrones_visibles(page, context.get("request"))


@register.simple_tag
def patrones_enlazables():
    """[(pk de EjercicioDeFicha, rótulo)] de todos los patrones de las fichas publicadas."""
    from musica.models import DictadoPage

    opciones = []
    for ficha in DictadoPage.objects.live().order_by("title"):
        tipos = {b.id: b.block_type for b in ficha.content}
        if not set(tipos.values()) & set(patrones.TIPOS_ENLAZABLES):
            continue
        for ejercicio in ficha.material_por_ejercicio():
            if tipos.get(ejercicio.bloque_id) in patrones.TIPOS_ENLAZABLES:
                icono, titulo, tipo = ejercicio.describir()
                opciones.append((ejercicio.pk, f"{icono} {titulo} ({tipo})"))
    return opciones


# --- Partituras: riffs, arpegios y acompañamientos nota a nota (fase 134) -------


@register.filter
def partitura_json(valor):
    """Lo que el navegador necesita de un bloque `partitura`."""
    from musica.services import partituras

    return json.dumps(partituras.para_el_navegador(valor))


@register.filter
def nombre_de_partitura(valor):
    from musica.services import partituras

    return partituras.NOMBRES.get(valor.get("instrumento"), partituras.NOMBRES[partituras.UKELELE])


# --- Fase 143: el texto con formato y el «+» entre bloques --------------------


@register.filter
def texto_de_ficha(valor):
    """El texto de un bloque `texto`, con su formato (o en párrafos si es llano)."""
    from musica.services import texto_de_ficha

    return texto_de_ficha.para_pintar(valor)


@register.filter
def texto_para_editor(valor):
    """El HTML con el que se abre el editor de un bloque `texto`."""
    from musica.services import texto_de_ficha

    return texto_de_ficha.para_editor(valor)


# Los tipos del menú del «+», en el orden en que salen, y el `donde` con el que
# vuelve cada formulario si no se guarda (`_no_guardado` en `musica/audicion.py`).
# Los tres últimos no tienen aviso: si fallan, responden 400.
TIPOS_DEL_PANEL = (
    ("texto", "Texto", "nuevo-texto"),
    ("imagen", "Imagen", "nueva-imagen"),
    ("partitura", "Partitura", "nueva-partitura"),
    ("patron_rasgueo", "Rasgueo de ukelele", "nuevo-rasgueo"),
    ("patron_piano", "Patrón de piano", "nuevo"),
    ("dictado_abc", "Dictado en ABC", None),
    ("dictado_imagen", "Dictado con imagen", None),
    ("audiometrico", "Test audiométrico", None),
)


@register.simple_tag
def tipos_del_panel():
    """[(tipo, nombre)] del menú del «+»."""
    return [(tipo, nombre) for tipo, nombre, _ in TIPOS_DEL_PANEL]


@register.simple_tag
def panel_de_insertar(lista, no_guardado=None):
    """Dónde va el panel de añadir de la ficha y cómo (fase 143).

    `{"en": hueco, "tipo": tipo abierto o "", "abierto": bool}`. El hueco es
    `inicio` o el `id` del bloque de antes. Si añadir falló, el panel vuelve al
    hueco desde el que se mandó, abierto, con su tipo y su aviso. Si no, espera
    cerrado tras el último bloque, o abierto si la ficha está vacía.
    """
    from musica.services.audicion import AL_PRINCIPIO

    ids = [b.id for b, _ in lista]
    final = ids[-1] if ids else AL_PRINCIPIO
    donde = (no_guardado or {}).get("donde")
    tipo = next((t for t, _, d in TIPOS_DEL_PANEL if d and d == donde), "")
    if tipo:
        pedido = (no_guardado.get("intento") or {}).get("despues_de") or final
        en = pedido if pedido == AL_PRINCIPIO or pedido in ids else final
        return {"en": en, "tipo": tipo, "abierto": True}
    return {"en": final, "tipo": "", "abierto": not ids}
