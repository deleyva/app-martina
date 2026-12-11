"""Lo que una plantilla necesita saber de un documento antes de enlazarlo."""

from django import template

from musica.models import DocumentoRestringido

register = template.Library()


@register.filter
def restringido(documento):
    """¿Está este PDF marcado para servirse solo por sus recortes?

    La URL de Wagtail de un PDF restringido da 404 a todo el mundo, también al
    profesorado (ver `musica.servido`). Una plantilla que la use para pintar la
    vista previa o para abrir el fichero se rompe en silencio: pdf.js dice
    `MissingPDFException` y la tarjeta se queda en «Error loading preview». Con
    este filtro la plantilla lo sabe antes y elige otra puerta.
    """
    return DocumentoRestringido.esta_restringido(getattr(documento, "pk", None))
