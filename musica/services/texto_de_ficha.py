"""El texto con formato de las fichas (fase 143).

Se guarda como texto enriquecido de Wagtail con las siete opciones de
`FORMATO_DE_TEXTO`, las mismas que deja el editor de la ficha (Tiptap) y que
ofrece Draftail en el admin. Lo que llega del navegador pasa por el filtro del
propio Wagtail antes de guardarse, como lo que se escribe en el admin: sin él,
la ficha pintaría tal cual lo que alguien hubiera mandado a mano.

Los textos de la fase 142 eran llanos (sin etiquetas). Se pintan y se abren en
el editor como párrafos, sin migrar datos.
"""

import re

from bs4 import BeautifulSoup
from django.utils.html import linebreaks, strip_tags, urlize
from django.utils.safestring import mark_safe
from wagtail.admin.rich_text.converters.editor_html import EditorHTMLConverter
from wagtail.templatetags.wagtailcore_tags import richtext

from musica.models import FORMATO_DE_TEXTO

# Lo que manda el navegador, contando etiquetas: un texto de 5000 letras con
# formato ocupa bastante más.
TAMANO_MAXIMO = 20000

_PARRAFO_VACIO = re.compile(r"<p>(?:\s|&nbsp;|<br\s*/?>)*</p>")


class TextoNoValido(ValueError):
    pass


def _convertidor():
    return EditorHTMLConverter(features=list(FORMATO_DE_TEXTO))


def es_llano(texto):
    """¿Un texto sin etiquetas, como los de la fase 142?"""
    return not (texto or "").lstrip().startswith("<")


def de_llano(texto):
    """Párrafos HTML para un texto llano: escapado, con sus enlaces y sus saltos.

    Una cadena normal, no «segura»: en el `<textarea>` del editor la plantilla
    tiene que escaparla otra vez, o un `&lt;b&gt;` escrito como texto entraría
    en el editor como negrita. Solo `para_pintar` la marca como segura.
    """
    return str(linebreaks(urlize(texto or "", autoescape=True)))


def _listas_sin_parrafos(html):
    """Tiptap mete un `<p>` en cada `<li>`; Draftail espera el texto suelto.

    Si un punto lleva varios párrafos, quedan separados por un salto de línea.
    """
    if "<li" not in html:
        return html
    sopa = BeautifulSoup(html, "html.parser")
    for li in sopa.find_all("li"):
        parrafos = li.find_all("p", recursive=False)
        for i, p in enumerate(parrafos):
            if i < len(parrafos) - 1:
                p.append(sopa.new_tag("br"))
            p.unwrap()
    return str(sopa)


def para_guardar(texto):
    """Lo que llega del formulario, listo para el bloque, o `TextoNoValido`."""
    texto = (texto or "").strip()
    if len(texto) > TAMANO_MAXIMO:
        raise TextoNoValido("El texto es demasiado largo: pártelo en dos.")
    html = de_llano(texto) if es_llano(texto) else texto
    limpio = _convertidor().to_database_format(html)
    limpio = _PARRAFO_VACIO.sub("", _listas_sin_parrafos(limpio)).strip()
    if not strip_tags(limpio).replace("&nbsp;", " ").strip():
        raise TextoNoValido("El texto está vacío.")
    return limpio


def _fuente(guardado):
    return getattr(guardado, "source", guardado) or ""


def para_editor(guardado):
    """El HTML con el que se abre el editor."""
    fuente = _fuente(guardado)
    if es_llano(fuente):
        return de_llano(fuente)
    return _convertidor().from_database_format(fuente)


def para_pintar(guardado):
    """El texto en la ficha: con formato, o en párrafos si es de la fase 142."""
    fuente = _fuente(guardado)
    if es_llano(fuente):
        return mark_safe(de_llano(fuente))
    return richtext(fuente)
