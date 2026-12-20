"""Biblioteca musical — `apps.iesmartinabescos.es`.

Sale de partir `cms` en la fase 25. Aquí vive todo lo que es música: el índice de
recursos, los libros que agrupan capítulos, las canciones, las partituras, los
dictados, los tests y los libros de estudio.

Dos cosas cambiaron de nombre al salir de `cms`, y son las que arreglan el lío:

- `BlogIndexPage` cuando colgaba de la biblioteca era «un libro». Ahora es
  `LibroPage`, un modelo propio, y ya no comparte formulario ni plantilla con el
  blog de un departamento.
- `BlogPage` cuando colgaba de la biblioteca era «una canción o un capítulo».
  Ahora es `RecursoPage`, y es la única que lleva ficha musical.

También desaparece `_is_blog_request()`: esta app solo se sirve en un host, así
que `get_template()` ya no decide nada por el `Host` de la petición.
"""

from functools import lru_cache

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import connection, models
from django.db.models.signals import post_delete
from django.db.utils import OperationalError, ProgrammingError
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.safestring import mark_safe
from modelcluster.contrib.taggit import ClusterTaggableManager
from modelcluster.fields import ParentalKey, ParentalManyToManyField
from taggit.managers import TaggableManager
from taggit.models import Tag, TaggedItemBase
from wagtail.admin.panels import FieldPanel, InlinePanel, MultiFieldPanel
from wagtail.blocks import (
    BooleanBlock,
    CharBlock,
    ChoiceBlock,
    DecimalBlock,
    FloatBlock,
    IntegerBlock,
    ListBlock,
    PageChooserBlock,
    RichTextBlock,
    StructBlock,
    TextBlock,
    URLBlock,
)
from wagtail.blocks.struct_block import StructBlockValidationError
from wagtail.documents.blocks import DocumentChooserBlock
from wagtail.embeds.blocks import EmbedBlock
from wagtail.embeds.embeds import get_embed
from wagtail.embeds.exceptions import EmbedException
from wagtail.fields import RichTextField, StreamField
from wagtail.images.blocks import ImageChooserBlock
from wagtail.models import Orderable, Page
from wagtail.snippets.blocks import SnippetChooserBlock
from wagtail.snippets.models import register_snippet

from cms.adjuntos import AdjuntosMixin, adjuntos_field
from cms.visibilidad import filter_visible_pages

# Las dos lenguas en que se imparte la materia. No es una tabla ni un ajuste:
# son dos, las sabe el código, y añadir una tercera es cambiar esta lista.
IDIOMAS_RECURSO = [
    ("es", "Español"),
    ("en", "English"),
]


class ScorePageTag(TaggedItemBase):
    content_object = ParentalKey(
        "musica.ScorePage", on_delete=models.CASCADE, related_name="tagged_items"
    )


class DictadoPageTag(TaggedItemBase):
    content_object = ParentalKey(
        "musica.DictadoPage", on_delete=models.CASCADE, related_name="tagged_items"
    )


class TestPageTag(TaggedItemBase):
    content_object = ParentalKey(
        "musica.TestPage", on_delete=models.CASCADE, related_name="tagged_items"
    )


class RecursoPageTag(TaggedItemBase):
    content_object = ParentalKey(
        "musica.RecursoPage", on_delete=models.CASCADE, related_name="tagged_items"
    )


class LibroPageTag(TaggedItemBase):
    content_object = ParentalKey(
        "musica.LibroPage", on_delete=models.CASCADE, related_name="tagged_items"
    )


class LibroDeEstudioPageTag(TaggedItemBase):
    content_object = ParentalKey(
        "musica.LibroDeEstudioPage", on_delete=models.CASCADE, related_name="tagged_items"
    )


class AudioDictadoBlock(StructBlock):
    # Renombrado al partir la app: se llamaba `AudioBlock` igual que el de
    # partituras (mas abajo), que lo pisaba. Funcionaba solo porque DictadoPage
    # se define antes de la redefinicion. Dos bloques distintos, dos nombres.
    """Bloque de audio para reproductores WaveSurfer.js"""

    title = CharBlock(
        max_length=255,
        help_text="Título del audio (ej: 'Dictado 1', 'Ejercicio rítmico')",
    )
    audio_file = DocumentChooserBlock(
        help_text="Archivo de audio (MP3, WAV, OGG, etc.)"
    )
    description = TextBlock(
        required=False, help_text="Descripción o instrucciones opcionales"
    )

    class Meta:
        icon = "media"
        label = "Audio"
        template = "cms/blocks/audio_block.html"


class AnswerImageBlock(StructBlock):
    """Bloque de imagen como respuesta (colapsable)"""

    title = CharBlock(
        max_length=255,
        default="Ver respuesta",
        help_text="Título del widget colapsable",
    )
    image = ImageChooserBlock(help_text="Imagen de la respuesta")
    caption = TextBlock(required=False, help_text="Pie de imagen opcional")
    is_collapsed = BooleanBlock(
        default=True,
        required=False,
        help_text="Si está marcado, la respuesta estará oculta por defecto",
    )

    class Meta:
        icon = "image"
        label = "Respuesta (Imagen)"
        template = "cms/blocks/answer_image_block.html"


class AnswerPDFBlock(StructBlock):
    """Bloque de PDF como respuesta (colapsable)"""

    title = CharBlock(
        max_length=255,
        default="Ver partitura",
        help_text="Título del widget colapsable",
    )
    pdf = DocumentChooserBlock(help_text="PDF de la respuesta")
    description = TextBlock(required=False, help_text="Descripción opcional")
    is_collapsed = BooleanBlock(
        default=True,
        required=False,
        help_text="Si está marcado, la respuesta estará oculta por defecto",
    )

    class Meta:
        icon = "doc-full"
        label = "Respuesta (PDF)"
        template = "cms/blocks/answer_pdf_block.html"


# --- Ejercicios de audición (fase 111) ---------------------------------------
#
# Una ficha de audición es una `DictadoPage` cuyos bloques son EJERCICIOS: un
# audio y una respuesta oculta, juntos. Los tres bloques de arriba (audio,
# respuesta en imagen, respuesta en PDF) van sueltos y se quedan por la ficha que
# ya existía; los nuevos no se mezclan con ellos.
#
# No llevan plantilla propia: los pinta `musica/partials/ficha.html`, que es el
# mismo parcial en la página, en el proyector y en el visor de estudio.


class ParAudiometricoBlock(StructBlock):
    """Un par del test: la frecuencia base y si el segundo sonido sube."""

    f = FloatBlock(help_text="Frecuencia base en Hz (240-600)")
    sube = BooleanBlock(required=False, help_text="Marcado: el segundo sonido es más agudo")


class AudiometricoBlock(StructBlock):
    """¿Sube o baja? Pares de sonidos separados por una fracción de tono.

    Los genera `musica.services.audicion.generar_audiometrico`; el navegador los
    sintetiza al reproducir, así que aquí no hay audio: solo los números.
    """

    titulo = CharBlock(max_length=120, required=False)
    cents = FloatBlock(help_text="Distancia entre los dos sonidos, en cents (50 = ¼ de tono)")
    pares = ListBlock(ParAudiometricoBlock())

    class Meta:
        icon = "media"
        label = "Test audiométrico"


class DictadoAbcBlock(StructBlock):
    """Un dictado escrito en ABC: la partitura es la respuesta y el audio sale de ella.

    El navegador lo toca con la metodología de clase (entero, de dos en dos
    compases repetidos con silencio para escribir, y entero al final). Si hay
    `audio` grabado, suena la grabación tal cual.
    """

    titulo = CharBlock(max_length=120, required=False)
    tipo = ChoiceBlock(
        choices=[("ritmico", "Rítmico"), ("melodico", "Melódico")],
        default="melodico",
    )
    abc = TextBlock(help_text="El dictado en notación ABC")
    tempo = IntegerBlock(default=60, min_value=30, max_value=200)
    timbre = CharBlock(max_length=40, required=False)
    repeticiones = IntegerBlock(default=2, min_value=1, max_value=4)
    silencio = IntegerBlock(default=10, min_value=0, max_value=60, help_text="Segundos para escribir")
    cuenta_previa = BooleanBlock(default=True, required=False)
    audio = DocumentChooserBlock(required=False, help_text="Grabación propia (opcional)")

    class Meta:
        icon = "media"
        label = "Dictado en ABC"


class DictadoImagenBlock(StructBlock):
    """Un dictado cuya respuesta es una imagen, con su audio grabado o subido."""

    titulo = CharBlock(max_length=120, required=False)
    imagen = ImageChooserBlock(required=False, help_text="La respuesta")
    audio = DocumentChooserBlock(required=False)

    class Meta:
        icon = "image"
        label = "Dictado con imagen"


class PatronPianoBlock(StructBlock):
    """Un patrón de acompañamiento de piano sobre una progresión (fase 114).

    Guarda unos pocos datos y ninguna nota: la progresión en grados (`I V V I`,
    un acorde por compás), el patrón, la tonalidad, el tempo y, desde la fase
    130, los compases por línea. Las notas, el
    cifrado y la partitura los calcula el navegador al pintar
    (`static/js/src/patron_piano.js`), así que transportar es cambiar un dato.

    `patron` y `tonalidad` son texto y no una lista cerrada, a propósito: la
    lista es el catálogo (`musica/patrones_piano.json`), y si viviera aquí cada
    patrón nuevo pediría una migración. Lo que no esté en el catálogo lo para
    `clean`, igual que una progresión que no se entienda.
    """

    titulo = CharBlock(max_length=120, required=False)
    progresion = CharBlock(max_length=120, help_text="Un acorde por compás, en grados: I V V I")
    patron = CharBlock(max_length=40, help_text="Identificador del catálogo: blancas, bajo-acorde, alberti…")
    tonalidad = CharBlock(max_length=4, default="C", help_text="C, G, F, D, Bb…")
    tempo = IntegerBlock(default=80, min_value=40, max_value=200)
    # Fase 130: cuántos compases van en cada línea; 0, los que diga el patrón.
    por_linea = IntegerBlock(default=0, min_value=0, max_value=4, required=False, help_text="Compases por línea; 0 es automático")

    def clean(self, value):
        from musica.services import patrones

        limpio = super().clean(value)
        try:
            limpio.update(patrones.valor_de_patron(dict(limpio)))
        except patrones.PatronNoValido as e:
            raise StructBlockValidationError(non_block_errors=[str(e)]) from None
        return limpio

    class Meta:
        icon = "media"
        label = "Patrón de piano"


class PartituraBlock(StructBlock):
    """Un riff, un arpegio o un acompañamiento escrito nota a nota (fase 134).

    No es un patrón del catálogo: es música concreta de una canción, en
    alphaTex. El ukelele sale con pentagrama y tablatura; el piano, con dos
    pentagramas. Lo pinta y lo toca alphaTab (`static/js/src/partitura.js`).
    """

    titulo = CharBlock(max_length=120, required=False)
    instrumento = ChoiceBlock(choices=[("ukelele", "Ukelele"), ("piano", "Piano")], default="ukelele")
    tex = TextBlock(help_text="Las notas en alphaTex. Ukelele: traste.cuerda (la cuerda 1 es la más aguda)")
    tempo = IntegerBlock(default=80, min_value=40, max_value=200)

    def clean(self, value):
        from musica.services import partituras

        limpio = super().clean(value)
        try:
            limpio.update(partituras.valor_de_partitura(dict(limpio), {"tempo": limpio.get("tempo")}))
        except partituras.PartituraNoValida as e:
            raise StructBlockValidationError(non_block_errors=[str(e)]) from None
        return limpio

    class Meta:
        icon = "doc-full"
        label = "Partitura"


class PatronRasgueoBlock(StructBlock):
    """Un rasgueo de ukelele sobre una progresión (fase 132).

    Gemelo de `PatronPianoBlock`: guarda la progresión en grados, el patrón (un
    identificador de `musica/patrones_rasgueo.json`), la tonalidad y el tempo.
    Los acordes, sus diagramas y la rejilla de flechas se calculan al pintar
    (`static/js/src/patron_rasgueo.js`).
    """

    titulo = CharBlock(max_length=120, required=False)
    progresion = CharBlock(max_length=120, help_text="Un acorde por compás, en grados: I IV I V")
    patron = CharBlock(max_length=40, help_text="Identificador del catálogo: negras, contratiempo, isleno…")
    tonalidad = CharBlock(max_length=4, default="C", help_text="C, G, F, Am…")
    tempo = IntegerBlock(default=80, min_value=40, max_value=200)

    def clean(self, value):
        from musica.services import patrones

        limpio = super().clean(value)
        try:
            limpio.update(patrones.valor_de_patron(dict(limpio), tipo=patrones.RASGUEO))
        except patrones.PatronNoValido as e:
            raise StructBlockValidationError(non_block_errors=[str(e)]) from None
        return limpio

    class Meta:
        icon = "media"
        label = "Rasgueo de ukelele"


# Fase 143: lo que deja poner el editor de la ficha (Tiptap) y lo mismo que
# ofrece Draftail en el admin. «Encabezado 1» es `h2` y «Encabezado 2», `h3`:
# el `h1` es el título de la página. El filtro de lo que llega del navegador
# está en `musica/services/texto_de_ficha.py`.
FORMATO_DE_TEXTO = ("h2", "h3", "bold", "italic", "ol", "ul", "link")


class TextoDeFichaBlock(StructBlock):
    """Un texto que acompaña a los ejercicios de una ficha (fase 142).

    Con formato desde la fase 143: texto enriquecido de Wagtail, que se escribe
    en la propia ficha con el editor. Los de la fase 142 eran llanos y se siguen
    pintando como párrafos. No es un ejercicio.
    """

    texto = RichTextBlock(features=list(FORMATO_DE_TEXTO))

    class Meta:
        icon = "doc-full"
        label = "Texto"


class ImagenDeFichaBlock(StructBlock):
    """Una imagen con su pie entre los ejercicios de una ficha (fase 142). No es un ejercicio."""

    imagen = ImageChooserBlock()
    pie = CharBlock(max_length=200, required=False)

    class Meta:
        icon = "image"
        label = "Imagen"


TIPOS_DE_EJERCICIO = ("audiometrico", "dictado_abc", "dictado_imagen", "patron_piano", "patron_rasgueo", "partitura")

# Fase 142: lo que acompaña a los ejercicios de una ficha nueva. No lleva número,
# no es material de clase y no vuelve «antigua» la ficha.
TIPOS_DE_ACOMPANAMIENTO = ("texto", "imagen")


class SlideBlock(StructBlock):
    """Slide: foto + audio con trim opcional"""
    image = ImageChooserBlock(help_text="Foto de la actuacion")
    caption = TextBlock(required=False, help_text="Pie de foto opcional")
    audio_file = DocumentChooserBlock(help_text="Grabacion de audio (MP3, WAV, OGG)")
    audio_title = CharBlock(max_length=255, required=False, help_text="Titulo del audio")
    start_time = DecimalBlock(required=False, help_text="Segundo de inicio (vacio = desde el principio)", min_value=0)
    end_time = DecimalBlock(required=False, help_text="Segundo de fin (vacio = hasta el final)", min_value=0)

    class Meta:
        icon = "image"
        label = "Slide (Foto + Audio)"


class DictadoPage(Page):
    """Página de dictado musical con audio y respuestas ocultas"""

    date = models.DateField("Fecha de publicación", default=timezone.now)
    intro = RichTextField(
        blank=True,
        help_text="Instrucciones del dictado o contexto para el estudiante",
    )

    # StreamField para contenido flexible: audios + respuestas
    content = StreamField(
        [
            ("audio", AudioDictadoBlock()),
            ("answer_image", AnswerImageBlock()),
            ("answer_pdf", AnswerPDFBlock()),
            ("audiometrico", AudiometricoBlock()),
            ("dictado_abc", DictadoAbcBlock()),
            ("dictado_imagen", DictadoImagenBlock()),
            ("patron_piano", PatronPianoBlock()),
            ("patron_rasgueo", PatronRasgueoBlock()),
            ("partitura", PartituraBlock()),
            ("texto", TextoDeFichaBlock()),
            ("imagen", ImagenDeFichaBlock()),
        ],
        blank=True,
        help_text=(
            "Ejercicios de audición (test audiométrico, dictado en ABC, dictado con "
            "imagen), patrones de piano, o audios y respuestas sueltos como en las "
            "fichas antiguas. Entre los ejercicios, textos e imágenes (fase 142)."
        ),
    )

    # Lo que el índice del libro pregunta para rotularla «Ficha de audición».
    # No es `es_material_entero`: hasta la fase 111 las dos cosas coincidían.
    es_ficha_de_audicion = True

    @property
    def es_ficha_de_piano(self):
        """¿Todo lo que tiene son patrones de piano? (fase 114).

        El índice del libro la rotula entonces «Ficha de piano». Una ficha
        vacía o mezclada sigue siendo «de audición», como hasta ahora.
        """
        return self._es_ficha_de("patron_piano", "piano")

    def _es_ficha_de(self, tipo_de_patron, instrumento):
        """¿Todo son patrones de ese tipo o partituras de ese instrumento? (fase 134).

        Los textos y las imágenes (fase 142) no cuentan: acompañan, no rotulan.
        """
        bloques = [b for b in self.content if b.block_type not in TIPOS_DE_ACOMPANAMIENTO]
        return bool(bloques) and all(
            b.block_type == tipo_de_patron
            or (b.block_type == "partitura" and b.value.get("instrumento") == instrumento)
            for b in bloques
        )

    @property
    def es_ficha_de_ukelele(self):
        """¿Todo lo que tiene son rasgueos de ukelele? (fase 132). Como la de piano."""
        return self._es_ficha_de("patron_rasgueo", "ukelele")

    # Fase 112: el material de una ficha nueva son sus ejercicios, uno a uno
    # (`material_por_ejercicio`); solo la ficha antigua de bloques sueltos se
    # ve entera. La pregunta la hace `my_library.libros.material_de`.
    @property
    def es_material_entero(self):
        return self.es_antigua

    # Categorías y tags para organización
    categories = ParentalManyToManyField("MusicCategory", blank=True)
    faceted_tags = ClusterTaggableManager(
        through="musica.DictadoPageTag",
        blank=True,
        verbose_name="Etiquetas facetadas",
        help_text="Vocabulario facetado (faceta:valor). Convive con las etiquetas de arriba mientras dura la migración.",
    )

    content_panels = Page.content_panels + [
        FieldPanel("date"),
        FieldPanel("intro"),
        FieldPanel("content"),
    ]

    promote_panels = Page.promote_panels + [
        FieldPanel("categories", widget=forms.CheckboxSelectMultiple),
        FieldPanel("faceted_tags", heading="Etiquetas facetadas"),
    ]

    # Fase 111: una ficha puede ser capítulo de un libro.
    parent_page_types = ["musica.MusicLibraryIndexPage", "musica.LibroPage"]
    subpage_types = []

    @property
    def es_antigua(self):
        """¿Ficha de bloques sueltos (audio, respuesta), anterior a la fase 111?

        La página las pinta como siempre, sin el editor de ejercicios: no se
        mezclan los dos estilos en una misma ficha.
        """
        validos = TIPOS_DE_EJERCICIO + TIPOS_DE_ACOMPANAMIENTO
        return any(b.block_type not in validos for b in self.content)

    def material_por_ejercicio(self):
        """Un `EjercicioDeFicha` por ejercicio, en el orden de la ficha (fase 112).

        Es lo que un libro ofrece a una sesión: un test o un dictado suelto, no
        la ficha entera. Las filas se crean al pedirlas, con UNA consulta para
        las que ya existen y un `bulk_create` para las que falten, porque esto
        corre cada vez que se enumera el libro.
        """
        ids = [b.id for b, numero in self.ejercicios() if numero]
        if not ids:
            return []
        existentes = {
            e.bloque_id: e
            for e in EjercicioDeFicha.objects.filter(ficha=self, bloque_id__in=ids)
        }
        faltan = [i for i in ids if i not in existentes]
        if faltan:
            EjercicioDeFicha.objects.bulk_create(
                [EjercicioDeFicha(ficha=self, bloque_id=i) for i in faltan],
                ignore_conflicts=True,
            )
            existentes.update(
                {
                    e.bloque_id: e
                    for e in EjercicioDeFicha.objects.filter(ficha=self, bloque_id__in=faltan)
                }
            )
        for e in existentes.values():
            # La ficha ya está cargada: que cada ejercicio no la vuelva a pedir.
            e.ficha = self
        return [existentes[i] for i in ids if i in existentes]

    def ejercicios(self):
        """Los bloques en orden, con el número de ejercicio de los que lo son.

        `[(bloque, numero)]`: `numero` es None para los bloques sueltos de las
        fichas antiguas (audio, respuesta), que no son ejercicios.
        """
        salida, n = [], 0
        for bloque in self.content:
            if bloque.block_type in TIPOS_DE_EJERCICIO:
                n += 1
                salida.append((bloque, n))
            else:
                salida.append((bloque, None))
        return salida

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        user = getattr(request, "user", None)
        # Sin `pk` es la vista previa de una ficha que se está creando: sus
        # botones mandan a vistas que la buscan por número (fase 138).
        context["puede_editar"] = bool(
            self.pk is not None
            and getattr(user, "is_authenticated", False)
            and self.permissions_for_user(user).can_edit()
        )
        from_session = request.GET.get("from_session")
        if from_session:
            from_edit = request.GET.get("from") == "edit"
            if from_edit:
                context["back_url"] = reverse(
                    "clases:class_session_edit", args=[from_session]
                )
            else:
                context["back_url"] = reverse(
                    "clases:class_session_view", args=[from_session]
                )
        return context

    def get_template(self, request, *args, **kwargs):
        return "musica/dictado_page.html"

    class Meta:
        verbose_name = "Dictado"
        verbose_name_plural = "Dictados"


class SlidesConAudioPage(Page):
    """Presentacion de slides con foto + audio"""
    date = models.DateField("Fecha", default=timezone.now)
    intro = RichTextField(blank=True, help_text="Descripcion breve")
    slides = StreamField([("slide", SlideBlock())], blank=True, help_text="Anade slides: cada uno con una foto y un audio")

    content_panels = Page.content_panels + [
        FieldPanel("date"),
        FieldPanel("intro"),
        FieldPanel("slides"),
    ]

    parent_page_types = ["musica.LibroPage"]
    subpage_types = []

    def get_template(self, request, *args, **kwargs):
        return "musica/slides_con_audio_page.html"

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        import json
        slides_data = []
        for block in self.slides:
            slide = block.value
            slides_data.append({
                "image_url": slide["image"].get_rendition("fill-1200x800").url,
                "image_alt": slide.get("caption") or "",
                "audio_url": slide["audio_file"].url,
                "audio_title": slide.get("audio_title") or "",
                "start_time": float(slide["start_time"]) if slide.get("start_time") else None,
                "end_time": float(slide["end_time"]) if slide.get("end_time") else None,
            })
        context["slides_json"] = json.dumps(slides_data)
        return context

    class Meta:
        verbose_name = "Slides con Audio"
        verbose_name_plural = "Slides con Audio"


class AnswerOptionBlock(StructBlock):
    """Opción de respuesta para preguntas tipo test"""

    text = CharBlock(max_length=255, help_text="Texto de la respuesta")
    image = ImageChooserBlock(required=False, help_text="Imagen opcional")
    is_correct = BooleanBlock(
        required=False, help_text="Marca esta casilla si la respuesta es correcta"
    )

    class Meta:
        icon = "tick"
        label = "Opción"


class QuestionBlock(StructBlock):
    """Pregunta con 4 opciones"""

    prompt = CharBlock(max_length=255, help_text="Enunciado principal de la pregunta")
    description = TextBlock(required=False, help_text="Contexto o aclaraciones")
    illustration = ImageChooserBlock(required=False, help_text="Imagen opcional")
    options = ListBlock(
        AnswerOptionBlock(),
        min_num=4,
        max_num=4,
        help_text="Cada pregunta debe tener exactamente 4 opciones",
    )
    explanation = TextBlock(
        required=False,
        help_text="Explicación que se mostrará al revelar la respuesta",
    )

    class Meta:
        icon = "help"
        label = "Pregunta de Test"


class TestPage(Page):
    """Página con preguntas tipo test"""

    date = models.DateField("Fecha de publicación", default=timezone.now)
    intro = models.CharField(
        max_length=250,
        blank=True,
        help_text="Breve descripción del test",
    )
    featured_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Imagen destacada para la tarjeta del test",
    )
    questions = StreamField(
        [
            ("question", QuestionBlock()),
        ],
        use_json_field=True,
    )
    categories = ParentalManyToManyField("MusicCategory", blank=True)
    faceted_tags = ClusterTaggableManager(
        through="musica.TestPageTag",
        blank=True,
        verbose_name="Etiquetas facetadas",
        help_text="Vocabulario facetado (faceta:valor). Convive con las etiquetas de arriba mientras dura la migración.",
    )

    content_panels = Page.content_panels + [
        FieldPanel("date"),
        FieldPanel("intro"),
        FieldPanel("featured_image"),
        FieldPanel("questions"),
    ]

    promote_panels = Page.promote_panels + [
        FieldPanel("categories", widget=forms.CheckboxSelectMultiple),
        FieldPanel("faceted_tags", heading="Etiquetas facetadas"),
    ]

    parent_page_types = ["musica.MusicLibraryIndexPage"]
    subpage_types = []

    def get_template(self, request, *args, **kwargs):
        return "musica/test_page.html"

    class Meta:
        verbose_name = "Test Musical"
        verbose_name_plural = "Tests Musicales"

    def clean(self):
        super().clean()
        errors = []
        for block in self.questions:
            if block.block_type != "question":
                continue
            correct_count = sum(
                1 for option in block.value["options"] if option["is_correct"]
            )
            if correct_count != 1:
                prompt = block.value["prompt"]
                errors.append(
                    ValidationError(
                        f"La pregunta '{prompt}' debe tener exactamente una respuesta correcta."
                    )
                )
        if errors:
            raise ValidationError({"questions": errors})


class PDFBlock(StructBlock):
    """Block para PDF - MUSIC PILLS"""

    title = CharBlock(max_length=200, help_text="Título del PDF")
    pdf_file = DocumentChooserBlock(help_text="Seleccionar archivo PDF")
    description = TextBlock(required=False, help_text="Descripción opcional")
    page_count = CharBlock(max_length=10, required=False, help_text="Número de páginas")

    class Meta:
        icon = "doc-full-inverse"
        label = "PDF Score"


class BookmarkBlock(StructBlock):
    """Block para bookmarks dentro de PDFs - MUSIC PILLS"""

    title = CharBlock(max_length=200)
    page_number = CharBlock(
        max_length=10, help_text="Número de página o rango (ej: '5' o '5-8')"
    )
    bookmark_type = CharBlock(
        max_length=10,
        help_text="Tipo: 'page' para página única, 'item' para rango de páginas",
    )
    notes = TextBlock(required=False)

    class Meta:
        icon = "bookmark"
        label = "Bookmark"


class MetadataBlock(StructBlock):
    """Block para metadatos musicales - MUSIC PILLS"""

    composer = CharBlock(max_length=200, required=False)
    key_signature = CharBlock(
        max_length=20, required=False, help_text="ej: C mayor, F# menor"
    )
    tempo = CharBlock(
        max_length=20, required=False, help_text="BPM o indicación de tempo"
    )
    difficulty = CharBlock(
        max_length=20,
        required=False,
        help_text="Principiante, Fácil, Intermedio, Avanzado, Experto",
    )
    duration_minutes = CharBlock(max_length=10, required=False)
    reference = CharBlock(
        max_length=200, required=False, help_text="Número de catálogo, opus, etc."
    )

    class Meta:
        icon = "tag"
        label = "Musical Metadata"


class AudioBlock(StructBlock):
    """Block para audio - MUSIC PILLS"""

    title = CharBlock(max_length=200, help_text="Título del audio")
    audio_file = DocumentChooserBlock(help_text="Seleccionar archivo audio")
    description = TextBlock(required=False, help_text="Descripción opcional")

    class Meta:
        icon = "media"
        label = "Audio"


class ImageBlock(StructBlock):
    """Block para imágenes - MUSIC PILLS"""

    title = CharBlock(max_length=200, help_text="Título de la imagen")
    image = ImageChooserBlock(help_text="Seleccionar imagen")
    caption = TextBlock(
        required=False, help_text="Texto alternativo para accesibilidad"
    )

    class Meta:
        icon = "image"
        label = "Image"


class URLCardBlock(StructBlock):
    title = CharBlock(max_length=200, help_text="Título del enlace")
    url = URLBlock(help_text="URL")

    class Meta:
        icon = "link"
        label = "URL"


@register_snippet
class MusicComposer(models.Model):
    """Compositor/Autor snippet - MUSIC PILLS"""

    name = models.CharField(max_length=200, unique=True)
    birth_year = models.PositiveIntegerField(null=True, blank=True)
    death_year = models.PositiveIntegerField(null=True, blank=True)
    bio = RichTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    panels = [
        FieldPanel("name"),
        MultiFieldPanel(
            [
                FieldPanel("birth_year"),
                FieldPanel("death_year"),
            ],
            heading="Fechas",
        ),
        FieldPanel("bio"),
    ]

    class Meta:
        ordering = ["name"]
        verbose_name = "Compositor Musical"
        verbose_name_plural = "Compositores Musicales"

    def __str__(self):
        return self.name


@register_snippet
class MusicCategory(models.Model):
    """Categorías jerárquicas - MUSIC PILLS"""

    name = models.CharField(max_length=100)
    parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="children"
    )
    description = RichTextField(blank=True)
    icon = models.CharField(max_length=50, blank=True, help_text="Clase CSS del icono")
    created_at = models.DateTimeField(auto_now_add=True)

    panels = [
        FieldPanel("name"),
        FieldPanel("parent"),
        FieldPanel("icon"),
        FieldPanel("description"),
    ]

    class Meta:
        verbose_name_plural = "Categorías Musicales"
        ordering = ["name"]
        unique_together = ["name", "parent"]
        verbose_name = "Categoría Musical"

    def __str__(self):
        if self.parent:
            return f"{self.parent.name} > {self.name}"
        return self.name

    @property
    def full_path(self):
        """Obtener ruta completa de la categoría"""
        path = [self.name]
        parent = self.parent
        while parent:
            path.insert(0, parent.name)
            parent = parent.parent
        return " > ".join(path)


@register_snippet
class Recorte(models.Model):
    """Un trozo de un PDF con nombre propio, tratado como contenido de pleno derecho.

    **El problema que resuelve.** Para que un alumno estudiara *Piano Adventures* o
    una suite de Bach había que trocear el PDF a mano: escanear partes, separar
    texto de imagen y crear una página por capítulo. Un recorte hace lo mismo sin
    tocar el fichero — apunta a un documento, a un rango de páginas y opcionalmente
    a un rectángulo dentro de la página, y le pone nombre. "Sailing Boat, páginas
    10-13" pasa a ser una cosa que existe.

    **Es un puntero, no una copia.** El PDF no se modifica, no se recorta en
    servidor y no se rasteriza: el visor pinta el documento original encuadrado.
    Rasterizar notación musical a un DPI fijo se ve mal, y es la misma decisión que
    ya tomó `clases/services/card_pdf.py` al usar renditions `width-` y no `fill-`
    para las study cards. Cualquier miniatura que se genere es caché derivada, como
    las renditions de Wagtail; el dato es el puntero.

    **Vive al nivel de un embed o una imagen, no al de una anotación.** Tiene pk
    propia, así que entra tal cual en los sitios que guardan contenido por
    `(ContentType, object_id)`: `LibraryItem`, `GroupBookItem` y `PlanItem` (hasta
    la fase 89, también la biblioteca de grupo). Eso es lo que lo separa de `ItemSection`, que es el recorte PRIVADO
    de un usuario sobre un elemento suyo y no se puede publicar ni asignar a un
    grupo. Los dos conviven y componen: un recorte publicado se puede trocear a su
    vez en secciones personales, y ninguno de los dos estorba al otro.

    Se llama `Recorte` y no `Fragmento` porque Wagtail ya traduce "Snippets" al
    español como "Fragmentos", y este modelo ES un snippet: el nombre chocaría con
    el de su propia categoría en el admin.
    """

    # PROTECT y no CASCADE a propósito. Un recorte publicado puede ser el capítulo
    # de un libro que varios grupos están estudiando; borrar el PDF de debajo se
    # llevaría por delante ese capítulo sin que nadie se entere. Con PROTECT, el
    # admin de Wagtail se niega a borrar el documento y dice por qué, que es el
    # aviso más barato que existe.
    documento = models.ForeignKey(
        "wagtaildocs.Document",
        on_delete=models.PROTECT,
        related_name="recortes",
        verbose_name="PDF de origen",
        help_text="El documento del que se recorta. No se modifica nunca.",
    )
    nombre = models.CharField(
        max_length=200,
        verbose_name="Nombre",
        help_text='Cómo lo llamas: "Sailing Boat", "Allemande", "el ejercicio de terceras"',
    )

    # Índice dentro del PDF, empezando en 1 — NO el número impreso en el papel.
    # Ver `pagina_offset_impresa` justo debajo para por qué son dos cosas.
    pagina_desde = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        verbose_name="Página desde",
        help_text="Número de página dentro del PDF, empezando por 1",
    )
    pagina_hasta = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
        verbose_name="Página hasta",
        help_text="Vacío = una sola página",
    )

    # A dónde lleva el botón flotante del visor (fase 107). Nace para el libro
    # de 1º, que se da con Blink: el recorte enseña la página y el botón abre
    # ese mismo apartado en la plataforma, donde están los audios y los
    # ejercicios. Vacío = sin botón.
    url_externa = models.URLField(
        max_length=500,
        blank=True,
        verbose_name="Enlace externo",
        help_text="Abre este apartado en su plataforma (p. ej. Blink Learning). Vacío = sin botón",
    )

    # La página 10 del libro casi nunca es la 10 del PDF: los métodos llevan
    # preliminares sin numerar. Se guarda SIEMPRE el índice del PDF (que es lo
    # único con lo que se puede renderizar) y este desfase traduce al número
    # impreso de cara al usuario. Retrofitarlo después obligaría a revisar a mano
    # cada recorte ya creado, así que entra desde el primer día.
    pagina_offset_impresa = models.SmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Desfase de numeración",
        help_text=(
            "Cuánto hay que restar al índice del PDF para obtener el número "
            "impreso. Si la página 14 del PDF es la 10 del libro, pon 4."
        ),
    )

    # Rectángulo NORMALIZADO (0..1) sobre la página, no en puntos PostScript.
    # En puntos habría que reinterpretarlo cada vez que cambia la escala o el DPI
    # del render; normalizado vale igual en el canvas del móvil, en el del portátil
    # y en una futura miniatura a 300 ppp.
    #
    # Una franja horizontal —el caso normal en partituras, donde el sistema ocupa
    # todo el ancho— es simplemente x0=0, x1=1. Un solo camino de código para las
    # dos cosas, en vez de un campo "tipo" que haya que mirar en todas partes.
    rect_x0 = models.FloatField(null=True, blank=True, verbose_name="Recorte — izquierda")
    rect_y0 = models.FloatField(null=True, blank=True, verbose_name="Recorte — arriba")
    rect_x1 = models.FloatField(null=True, blank=True, verbose_name="Recorte — derecha")
    rect_y1 = models.FloatField(null=True, blank=True, verbose_name="Recorte — abajo")

    tags = TaggableManager(
        blank=True,
        help_text="Etiquetas propias del recorte. No las hereda del PDF.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    panels = [
        FieldPanel("documento"),
        FieldPanel("nombre"),
        MultiFieldPanel(
            [
                FieldPanel("pagina_desde"),
                FieldPanel("pagina_hasta"),
                FieldPanel("pagina_offset_impresa"),
            ],
            heading="Páginas",
        ),
        MultiFieldPanel(
            [
                FieldPanel("rect_x0"),
                FieldPanel("rect_y0"),
                FieldPanel("rect_x1"),
                FieldPanel("rect_y1"),
            ],
            heading="Rectángulo (0 a 1, opcional)",
            classname="collapsed",
        ),
        FieldPanel("tags"),
    ]

    class Meta:
        ordering = ["documento", "pagina_desde", "nombre"]
        verbose_name = "Recorte"
        verbose_name_plural = "Recortes"
        indexes = [models.Index(fields=["documento", "pagina_desde"])]

    def __str__(self):
        # En el admin conviven recortes de muchos libros y los nombres se repiten
        # ("Ejercicio 1" sale en todos los métodos), así que la etiqueta lleva el
        # documento. El título limpio para la biblioteca es `title`, más abajo.
        return f"{self.nombre} · {self.documento} ({self.etiqueta_de_paginas})"

    def clean(self):
        """Las formas de guardar un recorte imposible.

        Se validan aquí y no solo en el formulario porque el recorte también se
        crea por API y desde la pantalla de recorte, y ninguno de los dos pasa por
        el `ModelForm` del admin.
        """
        errores = {}

        if self.pagina_hasta is not None and self.pagina_hasta < self.pagina_desde:
            errores["pagina_hasta"] = (
                "La página final no puede ser anterior a la inicial."
            )

        esquinas = (self.rect_x0, self.rect_y0, self.rect_x1, self.rect_y1)
        nombres = ("rect_x0", "rect_y0", "rect_x1", "rect_y1")
        puestas = [c for c in esquinas if c is not None]
        if puestas and len(puestas) != 4:
            errores["rect_x0"] = (
                "El rectángulo va entero o no va: hacen falta las cuatro esquinas."
            )
        elif puestas:
            for campo, valor in zip(nombres, esquinas):
                if not 0.0 <= valor <= 1.0:
                    errores[campo] = "Debe estar entre 0 y 1 (coordenada normalizada)."
            if self.rect_x1 <= self.rect_x0:
                errores["rect_x1"] = "La derecha debe ser mayor que la izquierda."
            if self.rect_y1 <= self.rect_y0:
                errores["rect_y1"] = (
                    "El borde inferior debe ser mayor que el superior."
                )

        if errores:
            raise ValidationError(errores)

    # === FAT MODEL ===

    @property
    def title(self):
        """El nombre limpio, sin el documento ni las páginas.

        Existe porque los tres modelos que guardan contenido genérico resuelven el
        título con el mismo duck-typing —`hasattr(obj, "title")`, luego `"name"`,
        luego `str(obj)`— en `my_library/models.py`, `clases/models.py` y
        `programacion/models.py`. Con esta propiedad los tres aciertan sin que haya
        que añadirles una rama.
        """
        return self.nombre

    @property
    def rango_paginas(self):
        """`(desde, hasta)` en índices del PDF. `hasta` nunca es None aquí."""
        return (self.pagina_desde, self.pagina_hasta or self.pagina_desde)

    @property
    def numero_de_paginas(self):
        desde, hasta = self.rango_paginas
        return hasta - desde + 1

    @property
    def tiene_rect(self):
        return self.rect_x0 is not None

    @property
    def rect(self):
        """`(x0, y0, x1, y1)` normalizado, o None si el recorte es de página entera."""
        if not self.tiene_rect:
            return None
        return (self.rect_x0, self.rect_y0, self.rect_x1, self.rect_y1)

    def pagina_impresa(self, indice_pdf):
        """El número que el alumno ve escrito en el papel, o None si no se sabe."""
        if self.pagina_offset_impresa is None:
            return None
        return indice_pdf - self.pagina_offset_impresa

    @property
    def etiqueta_de_paginas(self):
        """`p. 13` o `pp. 10-13`, con los números impresos si los conocemos."""
        desde, hasta = self.rango_paginas
        impresa_desde = self.pagina_impresa(desde)
        if impresa_desde is not None:
            desde, hasta = impresa_desde, self.pagina_impresa(hasta)
        return f"p. {desde}" if desde == hasta else f"pp. {desde}-{hasta}"

    def get_icon(self):
        return "✂️"

    def get_content_type_name(self):
        return "Recorte de PDF"

    @property
    def se_sirve_cortado(self):
        return DocumentoRestringido.esta_restringido(self.documento_id)

    def get_pdf_url(self):
        """De dónde saca el visor el PDF de este recorte.

        Un documento restringido no se sirve entero: se entrega un PDF cortado
        al rango del recorte. Uno normal se sirve tal cual, que es más barato
        (no hay que cortar nada) y permite que el navegador lo cachee.
        """
        if self.se_sirve_cortado:
            return reverse("musica:pdf_del_recorte", args=[self.pk])
        return self.documento.url

    def get_viewer_url(self):
        """Dónde se abre este recorte para verlo.

        **Un recorte no tiene página propia**, así que `{% pageurl %}` no sirve.
        Sin esto, en el índice de un libro los capítulos-recorte quedaban como
        texto muerto: se veía el nombre y el rango, y no se podía pulsar.

        Va al visor genérico de contenido, que monta un `LibraryItem` **sin
        guardarlo** solo para resolver qué visor toca. Es una vista previa: abrir
        un capítulo para mirarlo no debe meterlo en la cola de estudio de nadie.
        """
        from django.contrib.contenttypes.models import ContentType

        tipo = ContentType.objects.get_for_model(self)
        return reverse("my_library:view_content_object", args=[tipo.pk, self.pk])

    @property
    def rango_para_el_visor(self):
        """El rango EN EL FICHERO QUE VA A RECIBIR EL VISOR, que no siempre es
        el mismo que `rango_paginas`.

        Cuando el PDF se sirve cortado, lo que llega empieza en su página 1: el
        recorte de las páginas 10-13 viaja como un PDF de cuatro páginas. Pedirle
        al visor la página 10 de ese fichero lo dejaría en la última, enseñando
        el trozo equivocado sin dar ningún error.

        Es el mismo error de fondo que el desfase de numeración impresa: hay tres
        sistemas de numeración en juego (el papel, el PDF original y lo que se
        entrega) y confundirlos no revienta, solo miente.
        """
        desde, hasta = self.rango_paginas
        if self.se_sirve_cortado:
            return (1, hasta - desde + 1)
        return (desde, hasta)


class DocumentoRestringido(models.Model):
    """Un PDF que solo se puede ver a través de sus recortes.

    **Para qué.** Subir un método comercial entero al servidor del centro y
    servirlo por una URL directa es distribuirlo. Reproducir en clase las cuatro
    páginas que se trabajan no es lo mismo. Esta tabla es lo que hace que esa
    diferencia sea real y no una promesa: con el documento marcado, la vista de
    Wagtail deja de entregarlo y el visor pide un PDF cortado al rango.

    **Tabla aparte y no un campo en `Document`.** Sustituir el modelo de
    documentos de Wagtail es una migración de las que dan miedo y afecta a los
    138 PDF que ya hay. Esto se puede poner y quitar sin tocar nada de eso.

    **Se marca por documento y no globalmente** porque las dos clases de
    material conviven: los apuntes propios y los de dominio público se sirven
    enteros, y solo lo comercial pasa por el recorte.
    """

    documento = models.OneToOneField(
        "wagtaildocs.Document",
        on_delete=models.CASCADE,
        related_name="restriccion",
        verbose_name="Documento",
    )
    solo_por_recorte = models.BooleanField(
        default=True,
        verbose_name="Solo por recorte",
        help_text="Marcado: el PDF completo deja de servirse por su URL.",
    )
    # Fase 107. Un recorte es, por defecto, contenido publicado: lo abre
    # cualquiera que tenga su dirección. Para un libro de texto del que cada
    # alumno tiene su ejemplar no basta: con esto marcado, sus recortes solo se
    # entregan al profesorado y al alumnado de un grupo que tenga el recorte en
    # uno de sus libros o en una de sus clases.
    solo_alumnado = models.BooleanField(
        default=False,
        verbose_name="Solo para el alumnado que lo trabaja",
        help_text="Marcado: los recortes piden sesión, y solo los abre el profesorado y el alumnado de un grupo que los tenga.",
    )
    motivo = models.CharField(
        max_length=200,
        blank=True,
        verbose_name="Motivo",
        help_text="Para acordarse dentro de un año. ej: método comercial con licencia de aula",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Documento restringido"
        verbose_name_plural = "Documentos restringidos"

    def __str__(self):
        return f"{self.documento} · solo por recorte"

    @classmethod
    def esta_restringido(cls, documento_id):
        if not documento_id:
            return False
        return cls.objects.filter(
            documento_id=documento_id, solo_por_recorte=True
        ).exists()


@lru_cache(maxsize=1)
def _hay_unaccent():
    """¿Está disponible la extensión `unaccent` en esta base de datos?

    Crearla (migración `cms/0035`) exige superusuario de base de datos. Si un
    despliegue no lo tiene, el buscador del índice musical vuelve a distinguir
    tildes en vez de reventar la portada con un `FieldError`. Se cachea por
    proceso: habilitar la extensión más tarde pide reiniciar los contenedores.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_extension WHERE extname = 'unaccent'")
            return cursor.fetchone() is not None
    except Exception:
        return False


def q_texto(campo, texto):
    """`Q` que ignora mayúsculas y —si la base lo permite— también tildes.

    Sin `unaccent`, buscar "armonia" no encontraba "Armonía": `icontains` en
    Postgres respeta los acentos, así que media biblioteca era invisible salvo
    que se escribiera el acento exacto.
    """
    lookup = "unaccent__icontains" if _hay_unaccent() else "icontains"
    return models.Q(**{f"{campo}__{lookup}": texto})


# Vocabulario del filtro por tipo de contenido del índice musical. El `slug` es
# lo que viaja en `?types=`, así que es API pública: no se renombra sin romper
# los enlaces que la gente haya guardado.
TIPOS_DE_CONTENIDO = [
    {"slug": "partitura", "label": "Partituras", "icon": "🎼"},
    {"slug": "dictado", "label": "Dictados", "icon": "🎧"},
    {"slug": "articulo", "label": "Artículos", "icon": "📝"},
    {"slug": "libro", "label": "Libros", "icon": "📖"},
    {"slug": "test", "label": "Tests", "icon": "🧠"},
]


@register_snippet
# Pages de Music Pills
# -----------------------------------------------------------------------------


class MusicLibraryIndexPage(Page):
    """Página principal de la biblioteca musical - MUSIC PILLS"""

    intro = RichTextField(
        blank=True, help_text="Texto de introducción para la biblioteca musical"
    )

    content_panels = Page.content_panels + [
        FieldPanel("intro"),
    ]

    # Permitir ScorePage, SetlistPage, RecursoPage, LibroPage, TestPage y DictadoPage como hijos
    subpage_types = [
        "musica.LibroPage",
        "musica.ScorePage",
        "musica.SetlistPage",
        "musica.RecursoPage",
        "musica.TestPage",
        "musica.DictadoPage",
        "musica.LibroDeEstudioPage",
    ]

    def get_template(self, request, *args, **kwargs):
        return "musica/music_library_index_page.html"

    class Meta:
        verbose_name = "Biblioteca Musical"
        verbose_name_plural = "Bibliotecas Musicales"

    def get_context(self, request):
        context = super().get_context(request)
        # Obtener todas las páginas de partituras que son hijas de esta página
        # Obtener parámetros de filtrado
        tag_names = (
            request.GET.get("tags", "").split(",") if request.GET.get("tags") else []
        )
        category_names = (
            request.GET.get("categories", "").split(",")
            if request.GET.get("categories")
            else []
        )
        search_query = request.GET.get("q", "").strip()

        # Filtro por tipo de contenido. Se aceptan las dos formas: `?types=a&types=b`
        # (lo que envían las casillas del formulario) y `?types=a,b` (enlaces
        # compartidos a mano). Los valores desconocidos se descartan en silencio.
        tipos_pedidos = []
        for valor in request.GET.getlist("types"):
            tipos_pedidos.extend(t.strip().lower() for t in valor.split(","))
        tipos_validos = {t["slug"] for t in TIPOS_DE_CONTENIDO}
        # `dict.fromkeys` deduplica conservando el orden: htmx puede mandar el
        # mismo valor dos veces (el elemento que dispara + el `hx-include`).
        selected_types = [
            t for t in dict.fromkeys(tipos_pedidos) if t in tipos_validos
        ]

        # Los contadores de cada pastilla se calculan ANTES de filtrar por tipo:
        # así "Artículos · 3" sigue diciendo cuántos artículos casan con el texto
        # aunque ahora mismo solo estén visibles los dictados.
        type_counts = {}

        def aplicar_tipo(qs, slug):
            type_counts[slug] = type_counts.get(slug, 0) + qs.count()
            if selected_types and slug not in selected_types:
                return qs.none()
            return qs

        # Limpiar nombres
        tag_names = [name.strip() for name in tag_names if name.strip()]
        category_names = [name.strip() for name in category_names if name.strip()]

        # Función auxiliar para filtrar por tags y categorías
        def filter_queryset(qs):
            # Filtrar por texto si existe — busca en título, intro, compositor
            # (solo ScorePage) y también en nombres de tags, de modo que
            # escribir "jazz" encuentre elementos etiquetados como "jazz".
            if search_query:
                search_filters = q_texto("title", search_query)

                if hasattr(qs.model, 'intro'):
                    search_filters |= q_texto("intro", search_query)

                if qs.model.__name__ == 'ScorePage':
                    search_filters |= q_texto("composer__name", search_query)

                # Buscar por nombre de etiqueta. Desde C37b el vocabulario es
                # `faceted_tags` (taggit); `MusicTag` ya no existe.
                if hasattr(qs.model, 'faceted_tags'):
                    search_filters |= q_texto("faceted_tags__name", search_query)

                qs = qs.filter(search_filters)

            for tag in tag_names:
                qs = qs.filter(faceted_tags__name__iexact=tag)
            for category in category_names:
                qs = qs.filter(categories__name__iexact=category)
            return qs.distinct()

        # Obtener todas las páginas de partituras que son hijas de esta página
        try:
            scores = (
                ScorePage.objects.child_of(self).live()
                .select_related("composer")
                .prefetch_related("faceted_tags", "categories")
                .order_by("-first_published_at")
            )
            scores = aplicar_tipo(filter_queryset(scores), "partitura")
            context["scores"] = scores
            # Forzar evaluación del queryset para capturar errores de DB aquí
            context["scores_count"] = scores.count()
        except (ProgrammingError, OperationalError):
            # Si la tabla ScorePage no existe aún, devolver lista vacía
            type_counts.setdefault("partitura", 0)
            context["scores"] = []
            context["scores_count"] = 0

        # Obtener todas las páginas de blog que son hijas de esta página
        try:
            blog_posts = (
                RecursoPage.objects.child_of(self).live()
                .prefetch_related("faceted_tags", "categories")
                .order_by("-first_published_at")
            )
            blog_posts = filter_visible_pages(blog_posts, request)
            blog_posts = aplicar_tipo(filter_queryset(blog_posts), "articulo")
            context["blog_posts"] = blog_posts
            context["blog_posts_count"] = blog_posts.count()
        except (ProgrammingError, OperationalError):
            # Si la tabla RecursoPage no existe aún, devolver lista vacía
            type_counts.setdefault("articulo", 0)
            context["blog_posts"] = []
            context["blog_posts_count"] = 0

        # Obtener los libros (LibroPage hijos) — actúan como contenedores
        # de capítulos dentro de la biblioteca musical. No tienen tags propios
        # así que solo se filtran por título / intro.
        try:
            book_indexes = (
                LibroPage.objects.child_of(self).live()
                .order_by("-first_published_at")
            )
            book_indexes = filter_visible_pages(book_indexes, request)
            if search_query:
                book_indexes = book_indexes.filter(
                    q_texto("title", search_query)
                    | q_texto("intro", search_query)
                )
            book_indexes = aplicar_tipo(book_indexes.distinct(), "libro")
            context["book_indexes"] = book_indexes
        except (ProgrammingError, OperationalError):
            type_counts.setdefault("libro", 0)
            context["book_indexes"] = []

        # Obtener todas las páginas de test que son hijas de esta página
        try:
            test_pages = (
                TestPage.objects.child_of(self).live()
                .prefetch_related("faceted_tags", "categories")
                .order_by("-first_published_at")
            )
            test_pages = aplicar_tipo(filter_queryset(test_pages), "test")
            context["test_pages"] = test_pages
            context["test_pages_count"] = test_pages.count()
        except (ProgrammingError, OperationalError):
            type_counts.setdefault("test", 0)
            context["test_pages"] = []
            context["test_pages_count"] = 0

        # Obtener todas las páginas de dictado que son hijas de esta página
        try:
            dictado_pages = (
                DictadoPage.objects.child_of(self).live()
                .prefetch_related("faceted_tags", "categories")
                .order_by("-first_published_at")
            )
            dictado_pages = aplicar_tipo(filter_queryset(dictado_pages), "dictado")
            context["dictado_pages"] = dictado_pages
            context["dictado_pages_count"] = dictado_pages.count()
        except (ProgrammingError, OperationalError):
            # Si la tabla DictadoPage no existe aún, devolver lista vacía
            type_counts.setdefault("dictado", 0)
            context["dictado_pages"] = []
            context["dictado_pages_count"] = 0

        # Combinar scores y dictados en una sola lista de contenido musical
        music_content = []
        for score in context["scores"]:
            music_content.append({"type": "score", "page": score})
        for dictado in context["dictado_pages"]:
            music_content.append({"type": "dictado", "page": dictado})
        
        # Ordenar por fecha de publicación
        music_content.sort(
            key=lambda item: (
                item["page"].first_published_at
                or item["page"].latest_revision_created_at
            ),
            reverse=True,
        )
        # Server-side pagination: limit to 6 unless filtered or show_all
        is_filtered = tag_names or category_names or search_query or selected_types
        show_all_music = is_filtered or request.GET.get("show_all_music")
        if not show_all_music and len(music_content) > 6:
            context["has_more_music"] = True
            context["music_content_total"] = len(music_content)
            music_content = music_content[:6]
        context["music_content"] = music_content
        context["music_content_count"] = len(music_content)

        # Añadir todos los tags y categorías para los filtros
        # Solo las etiquetas que de verdad cuelgan de alguna de estas páginas:
        # `MusicTag.objects.all()` listaba también las que no usaba nadie.
        context["all_tags"] = (
            Tag.objects.filter(
                # El prefijo de la relacion inversa lleva el app_label, asi que
                # partir `cms` los renombro todos: `cms_blogpagetag_items` paso a
                # ser `musica_recursopagetag_items`. Falla en tiempo de consulta,
                # no de importacion: lo destaparon los tests del filtrado.
                models.Q(musica_recursopagetag_items__isnull=False)
                | models.Q(musica_scorepagetag_items__isnull=False)
                | models.Q(musica_dictadopagetag_items__isnull=False)
                | models.Q(musica_testpagetag_items__isnull=False)
            )
            .distinct()
            .order_by("name")
        )
        context["all_categories"] = MusicCategory.objects.all().order_by("name")
        context["search_query"] = search_query
        context["selected_types"] = selected_types

        # Libros de estudio (LibroDeEstudioPage). Estaban permitidos como hijos
        # desde que se creo el tipo, pero nunca se anadieron aqui, asi que no
        # salian en el indice ni en su buscador (destapado 2026-08-29 buscando
        # "Luciernaga"). Mismo filtro de visibilidad que el resto.
        try:
            libros_estudio = (
                LibroDeEstudioPage.objects.child_of(self).live()
                .order_by("-first_published_at")
            )
            libros_estudio = filter_visible_pages(libros_estudio, request)
            if search_query:
                libros_estudio = libros_estudio.filter(
                    q_texto("title", search_query)
                    | q_texto("intro", search_query)
                )
            libros_estudio = aplicar_tipo(libros_estudio.distinct(), "libro")
            context["libros_estudio"] = libros_estudio
        except (ProgrammingError, OperationalError):
            type_counts.setdefault("libro", 0)
            context["libros_estudio"] = []

        # Combinar entradas tipo libro/blog/test para la sección editorial.
        # Los libros (LibroPage) van primero dentro de la sección.
        combined_entries = []
        for book in context["book_indexes"]:
            combined_entries.append({"type": "book", "page": book})
        for libro in context["libros_estudio"]:
            combined_entries.append({"type": "book", "page": libro})
        for post in context["blog_posts"]:
            combined_entries.append({"type": "blog", "page": post})
        for test in context["test_pages"]:
            combined_entries.append({"type": "test", "page": test})
        # All entries sorted by date (most recent first)
        combined_entries.sort(
            key=lambda item: (
                item["page"].first_published_at
                or item["page"].latest_revision_created_at
                or item["page"].last_published_at
            ),
            reverse=True,
        )
        # Server-side pagination for blog entries
        show_all_blog = is_filtered or request.GET.get("show_all_blog")
        if not show_all_blog and len(combined_entries) > 6:
            context["has_more_blog"] = True
            context["blog_entries_total"] = len(combined_entries)
            combined_entries = combined_entries[:6]
        context["blog_entries"] = combined_entries
        context["blog_entries_count"] = len(combined_entries)

        # Pastillas de tipo. Se montan aquí, al final, porque `libros_estudio`
        # sigue sumando al contador de "libro" después de la sección de música.
        # `types_query` es la forma con comas, para los enlaces normales
        # ("mostrar todo") que no pasan por el formulario.
        context["types_query"] = ",".join(selected_types)
        context["type_facets"] = [
            {
                "slug": tipo["slug"],
                "label": tipo["label"],
                "icon": tipo["icon"],
                "count": type_counts.get(tipo["slug"], 0),
                "selected": tipo["slug"] in selected_types,
            }
            for tipo in TIPOS_DE_CONTENIDO
        ]
        context["total_matches"] = sum(type_counts.values())

        return context


class ScorePageCategory(Orderable):
    """
    Through model para ordenar ScorePages dentro de cada categoría.
    Hereda 'sort_order' de Orderable automáticamente.
    """

    score_page = ParentalKey(
        "ScorePage",
        on_delete=models.CASCADE,
        related_name="score_categories",
    )
    category = models.ForeignKey(
        "MusicCategory",
        on_delete=models.CASCADE,
        related_name="category_scores",
    )

    class Meta:
        unique_together = ["score_page", "category"]
        ordering = ["sort_order"]  # Campo heredado de Orderable
        verbose_name = "Partitura"
        verbose_name_plural = "Partituras"

    panels = [
        FieldPanel("score_page"),
    ]

    def save(self, *args, **kwargs):
        """Asegurar que sort_order tenga un valor válido al crear"""
        if self.sort_order is None:
            # Obtener el máximo sort_order actual para esta categoría
            max_order = (
                ScorePageCategory.objects.filter(category=self.category)
                .aggregate(models.Max("sort_order"))["sort_order__max"]
            )
            self.sort_order = (max_order + 1) if max_order is not None else 0
        super().save(*args, **kwargs)


class ScorePage(Page):
    """Página individual de partitura con PDF y metadatos - MUSIC PILLS"""

    # Metadatos básicos
    composer = models.ForeignKey(
        "MusicComposer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text="Seleccionar o añadir un compositor",
    )
    categories = ParentalManyToManyField(
        "MusicCategory",
        through="ScorePageCategory",
        blank=True,
    )
    faceted_tags = ClusterTaggableManager(
        through="musica.ScorePageTag",
        blank=True,
        verbose_name="Etiquetas facetadas",
        help_text="Vocabulario facetado (faceta:valor). Convive con las etiquetas de arriba mientras dura la migración.",
    )

    # StreamField para contenido flexible
    content = StreamField(
        [
            ("pdf_score", PDFBlock()),
            ("metadata", MetadataBlock()),
            ("bookmarks", ListBlock(BookmarkBlock())),
            ("notes", RichTextBlock()),
            ("audio", AudioBlock()),
            ("image", ImageBlock()),
            ("url", URLCardBlock()),
            ("embed", EmbedBlock()),
        ],
        blank=True,
        use_json_field=True,
    )

    # Campos difficulty_level y rating eliminados - usar tags para clasificación de dificultad

    content_panels = Page.content_panels + [
        FieldPanel("composer"),
        FieldPanel("content"),
    ]

    promote_panels = Page.promote_panels + [
        FieldPanel("categories", widget=forms.CheckboxSelectMultiple),
        FieldPanel("faceted_tags", heading="Etiquetas facetadas"),
    ]

    # Solo permitir este tipo de página bajo MusicLibraryIndexPage
    parent_page_types = ["musica.MusicLibraryIndexPage", "musica.SetlistPage"]
    subpage_types = []  # No permitir hijos

    def get_template(self, request, *args, **kwargs):
        return "musica/score_page.html"

    class Meta:
        verbose_name = "Partitura"
        verbose_name_plural = "Partituras"

    def _parse_content(self):
        """Parse content StreamField once and cache by block type."""
        if not hasattr(self, '_content_cache'):
            cache = {'pdfs': [], 'bookmarks': [], 'metadata': None,
                     'audios': [], 'images': [], 'embeds': []}
            for block in self.content:
                if block.block_type == "pdf_score":
                    cache['pdfs'].append(block.value)
                elif block.block_type == "bookmarks":
                    cache['bookmarks'].extend(block.value)
                elif block.block_type == "metadata":
                    cache['metadata'] = block.value
                elif block.block_type == "audio":
                    cache['audios'].append(block.value)
                elif block.block_type == "image":
                    cache['images'].append(block.value)
                elif block.block_type == "embed":
                    cache['embeds'].append(block.value)
            self._content_cache = cache
        return self._content_cache

    def get_pdf_blocks(self):
        return self._parse_content()['pdfs']

    def get_bookmarks(self):
        return self._parse_content()['bookmarks']

    def get_metadata(self):
        return self._parse_content()['metadata']

    def get_audios(self):
        return self._parse_content()['audios']

    def get_images(self):
        return self._parse_content()['images']

    def get_embeds(self):
        return self._parse_content()['embeds']

    def get_embed_html_for_url(self, embed_url):
        if not embed_url:
            return ""

        if embed_url not in self.get_embeds():
            return ""

        try:
            embed = get_embed(embed_url)
        except (EmbedException, ValueError):
            return ""

        return getattr(embed, "html", "") or ""

    def get_all_tags(self):
        """
        Obtener unión de todas las tags de:
        1. Tags directas de la ScorePage (taggit facetado)
        2. Tags de PDFs en el StreamField
        3. Tags de audios en el StreamField
        4. Tags de imágenes en el StreamField

        Returns: Lista de objetos tag únicos (sin duplicados)
        """
        all_tags = []

        # 1. Tags directas de la página. Desde C37b son las facetadas; el
        # `MusicTag` plano ya no existe. Los PDFs, audios e imágenes de abajo
        # llevan taggit desde siempre y no cambian.
        all_tags.extend(self.faceted_tags.all())

        # 2. Tags de PDFs
        for pdf_block in self.get_pdf_blocks():
            if pdf_block.get("pdf_file") and hasattr(pdf_block["pdf_file"], "tags"):
                all_tags.extend(pdf_block["pdf_file"].tags.all())

        # 3. Tags de audios
        for audio_block in self.get_audios():
            if audio_block.get("audio_file") and hasattr(
                audio_block["audio_file"], "tags"
            ):
                all_tags.extend(audio_block["audio_file"].tags.all())

        # 4. Tags de imágenes
        for image_block in self.get_images():
            if image_block.get("image") and hasattr(image_block["image"], "tags"):
                all_tags.extend(image_block["image"].tags.all())

        # Deduplicar por nombre (case-insensitive)
        seen_names = set()
        unique_tags = []
        for tag in all_tags:
            tag_name_lower = tag.name.lower()
            if tag_name_lower not in seen_names:
                seen_names.add(tag_name_lower)
                unique_tags.append(tag)

        return unique_tags

    @property
    def all_tags(self):
        """Property para acceso desde templates: {{ page.all_tags }}"""
        return self.get_all_tags()


class SetlistPage(Page):
    """Página para organizar partituras en setlists - MUSIC PILLS"""

    description = RichTextField(blank=True, help_text="Descripción de este setlist")

    # StreamField para elementos del setlist
    setlist_items = StreamField(
        [
            (
                "score_reference",
                PageChooserBlock(
                    page_type="musica.ScorePage",
                    help_text="Seleccionar una partitura de tu biblioteca",
                ),
            ),
            ("notes", RichTextBlock(help_text="Notas para este elemento del setlist")),
            (
                "separator",
                StructBlock(
                    [
                        (
                            "title",
                            CharBlock(
                                max_length=100,
                                help_text="Título de sección (ej: 'Intermedio')",
                            ),
                        ),
                    ],
                    icon="horizontalrule",
                ),
            ),
        ],
        blank=True,
        use_json_field=True,
    )

    content_panels = Page.content_panels + [
        FieldPanel("description"),
        FieldPanel("setlist_items"),
    ]

    # Puede ser hijo de MusicLibraryIndexPage y puede contener ScorePages
    parent_page_types = ["musica.MusicLibraryIndexPage"]
    subpage_types = ["musica.ScorePage"]

    def get_template(self, request, *args, **kwargs):
        return "musica/setlist_page.html"

    class Meta:
        verbose_name = "Lista de Reproducción"
        verbose_name_plural = "Listas de Reproducción"

    def get_scores(self):
        """Obtener todas las referencias de partituras del setlist"""
        scores = []
        for block in self.setlist_items:
            if block.block_type == "score_reference":
                score_page = block.value
                if score_page and score_page.live:
                    scores.append(score_page)
        return scores


class LibroDeEstudioPage(Page):
    """Un libro que agrupa paginas que YA EXISTEN, sin moverlas del arbol.

    El problema que resuelve, y por que no vale un `LibroPage`: en Wagtail
    una pagina tiene UN padre, y su URL sale de ahi. Para juntar cuatro
    canciones de los 70 en un libro habria que moverlas, lo que les cambia la
    URL y, sobre todo, **las deja sin poder estar en ningun otro libro**. Una
    cancion pertenece a varios sitios a la vez ("los 70", "3 ESO", "acordes
    abiertos"), y el arbol no sabe expresar eso.

    Aqui el libro guarda REFERENCIAS. La pagina se queda donde vive, con su
    URL, y N libros la apuntan. Es el mismo patron que `SetlistPage` usa con
    las partituras, ampliado a cualquier pagina con material practicable.

    **El orden de los bloques ES el orden de estudio.** Arrastrar un capitulo
    en el editor cambia el orden en que su material sale en las sesiones, sin
    tocar nada mas.
    """

    intro = RichTextField(blank=True, help_text="De que va este libro")

    cover_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Portada",
    )

    @property
    def n_capitulos(self):
        """Los capitulos viven en el StreamField, no como paginas hijas, asi que
        `get_children` da 0 y la tarjeta del indice mentiria."""
        return len(self.capitulos)

    capitulos = StreamField(
        [
            (
                "pagina",
                PageChooserBlock(
                    page_type=["musica.RecursoPage", "musica.ScorePage", "musica.DictadoPage"],
                    help_text="Una pagina que ya existe. El orden manda.",
                ),
            ),
            # Un capítulo que es un trozo de un PDF, sin página propia.
            #
            # Esto es lo que permite montar *Piano Adventures* sin escanear: se
            # sube el PDF una vez, se marcan los trozos, y cada uno es un
            # capítulo. Un capítulo-página APORTA su material (imágenes, PDFs,
            # audios del cuerpo y los adjuntos); un capítulo-recorte ES el
            # material. Esa diferencia la resuelve `my_library.libros.material_de`.
            (
                "recorte",
                SnippetChooserBlock(
                    "musica.Recorte",
                    help_text="Un trozo con nombre de un PDF ya subido.",
                ),
            ),
        ],
        blank=True,
        use_json_field=True,
        verbose_name="Capitulos",
        help_text="Arrastra para ordenar: este es el orden en que saldra a estudiar.",
    )

    is_protected = models.BooleanField(
        default=False,
        verbose_name="Protegida",
        help_text="Requiere iniciar sesión para ver esta página.",
    )
    is_private = models.BooleanField(
        default=False,
        verbose_name="Privada",
        help_text="Solo el creador de la página puede verla.",
    )

    faceted_tags = ClusterTaggableManager(
        through="musica.LibroDeEstudioPageTag",
        blank=True,
        verbose_name="Etiquetas facetadas",
        help_text=(
            "Las heredan todos los elementos de la biblioteca que salen de este "
            "libro: etiquetar aquí «concepto:caged» vale por etiquetar cada capítulo."
        ),
    )

    content_panels = Page.content_panels + [
        FieldPanel("intro"),
        FieldPanel("cover_image"),
        FieldPanel("capitulos"),
        FieldPanel("faceted_tags", heading="Etiquetas facetadas"),
    ]

    settings_panels = Page.settings_panels + [
        MultiFieldPanel(
            [
                FieldPanel("is_protected"),
                FieldPanel("is_private"),
            ],
            heading="Visibilidad",
        ),
    ]

    # Las referencias siguen siendo lo que manda: el orden y el material salen de
    # `capitulos`, nunca de los hijos. Pero una cancion que solo existe para un
    # libro (el repertorio del coro) puede vivir DENTRO de el, y asi deja de salir
    # suelta en la pantalla principal, que solo lista hijas directas del indice
    # (decision del principal, 2026-12-11). Ojo: borrar el libro borra sus hijas.
    # Las mete `meter_capitulos_en_libro`.
    subpage_types = ["musica.RecursoPage"]

    class Meta:
        verbose_name = "Libro de estudio"
        verbose_name_plural = "Libros de estudio"

    def get_template(self, request, *args, **kwargs):
        # Dos pieles, como el resto del sitio: blogs.iesmartinabescos lleva la
        # del blog, apps.iesmartinabescos la de la aplicacion. Sin esto se
        # servia siempre la del blog, que es la que hereda la plantilla base.
        return "musica/libro_de_estudio_page.html"

    def get_context(self, request, *args, **kwargs):
        contexto = super().get_context(request, *args, **kwargs)
        capitulos = self.paginas_referenciadas()
        contexto["capitulos"] = capitulos
        # De qué PDF salió el libro, para poder volver al recortador sin buscarlo.
        # Se toma el del primer capítulo-recorte: un libro puede mezclar varios
        # documentos, pero el caso real es un método y su fichero.
        contexto["pdf_del_libro"] = next(
            (
                c.documento
                for c in capitulos
                if hasattr(c, "documento") and c.documento_id
            ),
            None,
        )
        self._anotar_vistazos(capitulos)
        contexto.update(self._estudio_de_los_recortes(request, capitulos))
        return contexto

    @staticmethod
    def _anotar_vistazos(capitulos):
        """Le cuelga a cada capítulo-recorte lo que hace falta para pintarlo
        en miniatura y en la ventana del vistazo (fase 152).

        Es lo mismo que le pasa Django al visor grande —`get_pdf_url` y
        `rango_para_el_visor`—, pero resuelto de una vez: preguntar recorte a
        recorte si su documento está restringido son dos consultas por fila, y
        un libro troceado pasa de sesenta.
        """
        from wagtail.documents import get_document_model

        recortes = [c for c in capitulos if hasattr(c, "rango_paginas")]
        if not recortes:
            return
        ids = {r.documento_id for r in recortes}
        documentos = get_document_model().objects.in_bulk(ids)
        restringidos = set(
            DocumentoRestringido.objects.filter(
                documento_id__in=ids, solo_por_recorte=True
            ).values_list("documento_id", flat=True)
        )
        for recorte in recortes:
            documento = documentos.get(recorte.documento_id)
            desde, hasta = recorte.rango_paginas
            if recorte.documento_id in restringidos:
                url = reverse("musica:pdf_del_recorte", args=[recorte.pk])
                desde, hasta = 1, hasta - desde + 1
            else:
                url = documento.url if documento is not None and documento.file else ""
            recorte.vistazo = {
                "pdf": url,
                "desde": desde,
                "hasta": hasta,
                "rect": ",".join(str(v) for v in recorte.rect) if recorte.rect else "",
            }

    def _estudio_de_los_recortes(self, request, capitulos):
        """Qué recortes salen a repasar, y para quién se está decidiendo (fase 152).

        Un visitante sin sesión ve las miniaturas y nada más. Con sesión, cada
        uno decide para sí; el profesorado puede además elegir uno de sus
        grupos que llevan este libro (`?para=<pk del libro del grupo>`).
        """
        from martina_bescos_app.users.permisos import es_profesor
        from my_library import libros

        user = getattr(request, "user", None)
        if self.pk is None or not getattr(user, "is_authenticated", False):
            return {"estudio": None}

        ambitos, group_book = [], None
        if es_profesor(user):
            from clases.models import GroupBook

            # Por la FK y no por `Group.objects`: así salen también las
            # plantillas de nivel, que es donde se decide para varios grupos.
            ambitos = list(
                GroupBook.objects.filter(libro_id=self.pk, group__teachers=user)
                .select_related("group")
                .order_by("group__es_plantilla", "group__name")
            )
            para = request.GET.get("para") or ""
            group_book = next((a for a in ambitos if str(a.pk) == para), None)

        encendidos, total = libros.anotar_estudio(user, self, capitulos, group_book)
        if not total:
            return {"estudio": None}
        return {
            "estudio": {
                "ambitos": ambitos,
                "group_book": group_book,
                "encendidos": encendidos,
                "total": total,
            }
        }

    def paginas_referenciadas(self):
        """Los capitulos del libro, en el orden de los bloques.

        Devuelve DOS clases de cosa, y ese es el punto: una `Page` referenciada,
        o un `Recorte` —un trozo con nombre de un PDF, que no tiene pagina
        propia—. Quien consume esto (`my_library.libros.capitulos_de`) no
        pregunta de que clase es: le pasa cada uno a `material_de`, que sabe que
        una pagina APORTA material y un recorte ES el material.

        El nombre se queda como estaba aunque ya no devuelva solo paginas:
        `capitulos_de` lo busca por `getattr` para decidir si un libro agrupa
        por referencia, asi que renombrarlo convertiria en libro-de-arbol a todo
        libro de estudio que ya existe, en silencio.

        Se saltan las que ya no existen o no estan publicadas: un libro con una
        referencia rota tiene que seguir funcionando, no reventar la sesion.
        Se saltan tambien los duplicados, porque referenciar dos veces lo mismo
        no anade material y si romperia el conteo de progreso.
        """
        capitulos, vistos = [], set()
        for bloque in self.capitulos:
            valor = bloque.value
            if valor is None:
                continue

            if bloque.block_type == "pagina":
                if not valor.live:
                    continue
                clave = ("pagina", valor.pk)
                capitulo = valor.specific
            elif bloque.block_type == "recorte":
                clave = ("recorte", valor.pk)
                capitulo = valor
            else:
                continue

            if clave in vistos:
                continue
            vistos.add(clave)
            capitulos.append(capitulo)
        return capitulos


class LibroPage(Page):
    """Un libro de la biblioteca musical: agrupa capítulos en orden de árbol.

    Antes era `BlogIndexPage` colgando de `MusicLibraryIndexPage`, y compartía
    modelo, formulario y espacio de plantillas con el blog de un departamento.
    `get_template()` miraba los ancestros para decidir si devolver la plantilla
    editorial o la de libro; `get_context()` miraba lo mismo para decidir si los
    hijos van por fecha o por orden de árbol. Las dos ramas se han ido con el
    modelo: aquí un libro es un libro.

    No lleva `moderator` ni `subject`: un libro no tiene departamento que lo
    apruebe. Dos de los doce libros los tenían puestos al migrar (los dos con
    Jesús de moderador y «Música» de asignatura, herencia de compartir modelo);
    se descartan a propósito, y queda dicho en el ISA.
    """

    intro = RichTextField(blank=True)
    cover_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Portada",
        help_text="Imagen de portada del libro.",
    )
    is_protected = models.BooleanField(
        default=False,
        verbose_name="Protegida",
        help_text="Requiere iniciar sesión para ver este libro y sus capítulos.",
    )
    is_private = models.BooleanField(
        default=False,
        verbose_name="Privada",
        help_text="Solo el creador puede verlo. Los capítulos heredan la restricción.",
    )

    faceted_tags = ClusterTaggableManager(
        through="musica.LibroPageTag",
        blank=True,
        verbose_name="Etiquetas facetadas",
        help_text=(
            "Las heredan todos los elementos de la biblioteca que salen de este "
            "libro: etiquetar aquí «concepto:caged» vale por etiquetar cada capítulo."
        ),
    )

    content_panels = Page.content_panels + [
        FieldPanel("intro"),
        FieldPanel("cover_image"),
        FieldPanel("faceted_tags", heading="Etiquetas facetadas"),
    ]

    settings_panels = Page.settings_panels + [
        MultiFieldPanel(
            [
                FieldPanel("is_protected"),
                FieldPanel("is_private"),
            ],
            heading="Visibilidad",
        ),
    ]

    parent_page_types = ["musica.MusicLibraryIndexPage", "musica.LibroPage"]
    subpage_types = [
        "musica.LibroPage",
        "musica.RecursoPage",
        "musica.SlidesConAudioPage",
        "musica.LibroDeEstudioPage",
        # Fichas de audición (fase 111): tests audiométricos y dictados.
        "musica.DictadoPage",
    ]

    def get_template(self, request, *args, **kwargs):
        return "musica/libro.html"

    def get_context(self, request):
        context = super().get_context(request)
        # Orden de árbol: un libro se lee del capítulo 1 al 12, no del más
        # reciente al más viejo. Antes esto era una rama dentro del modelo
        # compartido; ahora es simplemente cómo funciona un libro.
        #
        # Las fichas de audición (fase 111) son capítulos como los demás y van
        # en el mismo orden de árbol, mezcladas con ellos. `filter_visible_pages`
        # solo mira campos de la propia página: la ficha no tiene `is_private`,
        # y su visibilidad la decide el libro (`check_page_visibility` sube por
        # los ancestros al servirla).
        recursos = filter_visible_pages(
            RecursoPage.objects.child_of(self).live(), request
        ).values_list("pk", flat=True)
        fichas = list(DictadoPage.objects.child_of(self).live().values_list("pk", flat=True))
        capitulos = list(
            Page.objects.filter(pk__in=list(recursos) + fichas)
            .specific()
            .order_by("path")
        )
        context["tiene_fichas"] = bool(fichas)
        context["capitulos"] = capitulos
        context["blogpages"] = capitulos  # nombre heredado por las plantillas
        context["sublibros"] = list(
            filter_visible_pages(
                LibroPage.objects.child_of(self).live(), request
            ).specific()
        )
        # El botón «＋ Ficha de audición» (fase 111): el mismo permiso que
        # añadir una subpágina en el administrador. Sin `pk` es la vista previa
        # de un libro que se está creando, y no hay dónde colgarla (fase 138).
        user = getattr(request, "user", None)
        context["puede_anadir_ficha"] = bool(
            self.pk is not None
            and getattr(user, "is_authenticated", False)
            and self.permissions_for_user(user).can_add_subpage()
        )
        # La caja «Invitados» (fase 151), solo para el dueño del libro.
        from musica import invitados

        context["puede_invitar"] = invitados.puede_invitar(self, user)
        if context["puede_invitar"]:
            context["invitados"] = invitados.invitados_de(self)
        return context

    class Meta:
        verbose_name = "Libro de la biblioteca"
        verbose_name_plural = "Libros de la biblioteca"


class RecursoPage(AdjuntosMixin, Page):
    """Una canción, un capítulo de libro o un recurso suelto de la biblioteca.

    Es la única página con ficha musical del sistema. Antes era `BlogPage`, la
    misma clase que usaba un profesor de geografía para contar una salida al
    Moncayo, y por eso aquel formulario pedía tonalidad y BPM. Ahora los ocho
    campos musicales viven aquí y solo aquí.
    """

    date = models.DateField("Fecha de publicación")
    intro = models.CharField(max_length=250, help_text="Resumen del artículo")
    body = RichTextField(blank=True)
    # En qué lengua están la entradilla y el cuerpo de arriba (2026-09-15).
    # Se guarda en vez de suponerse: los 34 artículos que había estaban escritos
    # en inglés, y darlos por castellanos haría que el selector mintiera. El
    # comando `detectar_idioma_recursos` lo mide antes de escribir nada.
    idioma = models.CharField(
        max_length=5,
        choices=IDIOMAS_RECURSO,
        default="es",
        verbose_name="Lengua del texto",
        help_text="En qué lengua están la entradilla y el cuerpo de esta ficha.",
    )
    featured_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Imagen destacada del artículo",
    )
    is_featured = models.BooleanField(
        default=False,
        verbose_name="Destacado",
        help_text="Marcar para mostrar en la portada del blog",
    )
    is_protected = models.BooleanField(
        default=False,
        verbose_name="Protegida",
        help_text="Requiere iniciar sesión para ver esta página.",
    )
    is_private = models.BooleanField(
        default=False,
        verbose_name="Privada",
        help_text="Solo el creador de la página puede verla.",
    )

    attachments = adjuntos_field()

    # --- Metadatos musicales (2026-08-28) ---
    # BlogPage sustituye a ScorePage como único tipo de página de contenido.
    # Espejo de MetadataBlock, salvo `difficulty`: ese se clasifica con la
    # faceta de etiqueta `dificultad`, según la decisión ya tomada en ScorePage
    # ("Campos difficulty_level y rating eliminados - usar tags").
    # Todos opcionales: las BlogPage que no son canciones quedan intactas.
    artist = models.CharField(
        max_length=200,
        blank=True,
        verbose_name="Artista / compositor",
        help_text="Quién la firma. ej: Fito & Fitipaldis",
    )
    # Tonalidad como la guardan MusicXML 4.0 y el MIDI estándar: el número de
    # alteraciones en el círculo de quintas (negativo bemoles, positivo
    # sostenidos) más el modo por separado. MusicXML lo llama `fifths`; el SMF
    # lo llama `sf`/`mi` en el meta-evento FF 59. Es el mismo dato.
    # Guardarlo como texto ("Bm") impide ordenar, filtrar por armadura,
    # transportar o exportar a partitura sin volver a interpretar la cadena.
    key_fifths = models.SmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Armadura (quintas)",
        validators=[MinValueValidator(-7), MaxValueValidator(7)],
        help_text="-7 a 7. Negativo bemoles, positivo sostenidos. 0 = Do mayor / La menor.",
    )
    key_mode = models.CharField(
        max_length=12,
        blank=True,
        choices=[
            ("major", "Mayor"),
            ("minor", "Menor"),
            ("dorian", "Dórico"),
            ("phrygian", "Frigio"),
            ("lydian", "Lidio"),
            ("mixolydian", "Mixolidio"),
            ("aeolian", "Eólico"),
            ("locrian", "Locrio"),
        ],
        verbose_name="Modo",
        help_text="Valores de MusicXML. Los modales importan para el trabajo de improvisación.",
    )
    # Compás: dos enteros, como `beats` y `beat-type` en MusicXML y `nn`/`dd`
    # en el meta-evento FF 58. Nunca la cadena "4/4".
    time_signature_beats = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Compás — numerador",
        validators=[MinValueValidator(1), MaxValueValidator(64)],
        help_text="El número de arriba. ej: 4 en 4/4, 6 en 6/8",
    )
    time_signature_beat_type = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Compás — denominador",
        choices=[(1, "1"), (2, "2"), (4, "4"), (8, "8"), (16, "16"), (32, "32")],
        help_text="El número de abajo. Potencia de dos, como exige el estándar.",
    )
    # Tempo en pulsos por minuto, entero. MusicXML lo lleva en `<sound tempo>`
    # y el MIDI en microsegundos por negra: en los dos es un número, no texto.
    tempo_bpm = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Tempo (BPM)",
        validators=[MinValueValidator(20), MaxValueValidator(400)],
        help_text="Pulsos por minuto. ej: 151",
    )
    # Duración en segundos, no "3:24". ID3 la guarda en milisegundos (TLEN).
    duration_seconds = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Duración (segundos)",
        help_text="En segundos. La plantilla la pinta como m:ss.",
    )
    reference = models.CharField(
        max_length=200,
        blank=True,
        verbose_name="Referencia",
        help_text="Número de catálogo, opus, o versión de referencia. ej: vers. Halestorm",
    )
    # El id de Songsterr no viene dentro del .gp, asi que hay que guardarlo. Si
    # se deja vacio, la plantilla cae en una busqueda por artista y titulo.
    songsterr_url = models.URLField(
        blank=True,
        max_length=500,
        verbose_name="Tablatura en Songsterr",
        help_text=(
            "URL de la canción en Songsterr, para el botón sobre la tablatura. "
            "Si se deja vacío, el botón busca por artista y título."
        ),
    )
    # Letra con acordes en formato ChordPro: [Am]texto y directivas {start_of_verse}.
    # La transposición la hace ChordSheetJS en el navegador, no se guarda transpuesta.
    chordpro = models.TextField(
        blank=True,
        verbose_name="Letra con acordes (ChordPro)",
        help_text=(
            "Formato ChordPro: los acordes entre corchetes justo antes de la sílaba "
            "en la que caen, p. ej. [Am]On the street where you [F]live. "
            "Directivas admitidas: {start_of_verse}, {end_of_verse}, {start_of_chorus}, "
            "{end_of_chorus}, {comment: ...}. No hace falta poner {title} ni {artist}: "
            "esos ya salen de la ficha."
        ),
    )

    categories = ParentalManyToManyField("musica.MusicCategory", blank=True)
    faceted_tags = ClusterTaggableManager(
        through="musica.RecursoPageTag",
        blank=True,
        verbose_name="Etiquetas facetadas",
        help_text="Vocabulario facetado (faceta:valor).",
    )

    content_panels = Page.content_panels + [
        FieldPanel("date"),
        FieldPanel("intro"),
        FieldPanel("idioma"),
        FieldPanel("featured_image"),
        FieldPanel("is_featured"),
        FieldPanel("body"),
        InlinePanel(
            "traducciones",
            heading="La misma ficha en otra lengua",
            label="Traducción",
            help_text=(
                "Solo la prosa cambia de lengua. La ficha musical, los "
                "recursos y los adjuntos son los mismos para todas."
            ),
        ),
        FieldPanel("chordpro", heading="Letra con acordes (ChordPro)"),
        MultiFieldPanel(
            [
                FieldPanel("artist"),
                FieldPanel("key_fifths"),
                FieldPanel("key_mode"),
                FieldPanel("time_signature_beats"),
                FieldPanel("time_signature_beat_type"),
                FieldPanel("tempo_bpm"),
                FieldPanel("duration_seconds"),
                FieldPanel("reference"),
                FieldPanel("songsterr_url"),
            ],
            heading="Metadatos musicales",
            classname="collapsed",
        ),
        FieldPanel("attachments", heading="Adjuntos"),
    ]

    promote_panels = Page.promote_panels + [
        FieldPanel("categories", widget=forms.CheckboxSelectMultiple),
        FieldPanel("faceted_tags", heading="Etiquetas facetadas"),
    ]

    settings_panels = Page.settings_panels + [
        MultiFieldPanel(
            [
                FieldPanel("is_protected"),
                FieldPanel("is_private"),
            ],
            heading="Visibilidad",
        ),
    ]

    parent_page_types = [
        "musica.MusicLibraryIndexPage",
        "musica.LibroPage",
        "musica.SetlistPage",
        # Una cancion que solo existe para un libro de estudio vive dentro de el.
        "musica.LibroDeEstudioPage",
    ]
    subpage_types = []

    # El dato se guarda como manda el estándar; estas propiedades lo devuelven
    # a la forma en que un músico lo lee. La plantilla nunca calcula nada.

    # Círculo de quintas. El índice 7 es 0 alteraciones.
    _TONICAS_MAYOR = ["Cb", "Gb", "Db", "Ab", "Eb", "Bb", "F", "C",
                      "G", "D", "A", "E", "B", "F#", "C#"]
    _TONICAS_MENOR = ["Ab", "Eb", "Bb", "F", "C", "G", "D", "A",
                      "E", "B", "F#", "C#", "G#", "D#", "A#"]

    @property
    def key_display(self):
        """ej: Bm, D, G (mixolidio). Cadena vacía si no hay armadura."""
        if self.key_fifths is None:
            return ""
        i = self.key_fifths + 7
        if self.key_mode == "minor":
            return f"{self._TONICAS_MENOR[i]}m"
        if self.key_mode in ("", "major"):
            return self._TONICAS_MAYOR[i]
        # Modal: la tónica depende del modo, así que damos la armadura y el
        # nombre del modo en vez de inventar una tónica que podría no ser.
        return f"{self._TONICAS_MAYOR[i]} ({self.get_key_mode_display().lower()})"

    @property
    def time_signature_display(self):
        """ej: 4/4. Vacío si falta cualquiera de los dos números."""
        if not self.time_signature_beats or not self.time_signature_beat_type:
            return ""
        return f"{self.time_signature_beats}/{self.time_signature_beat_type}"

    @property
    def duration_display(self):
        """ej: 3:24."""
        if not self.duration_seconds:
            return ""
        minutos, segundos = divmod(self.duration_seconds, 60)
        return f"{minutos}:{segundos:02d}"

    @property
    def tiene_ficha_musical(self):
        return any([
            self.artist, self.key_display, self.time_signature_display,
            self.tempo_bpm, self.duration_display, self.reference,
        ])

    @property
    def songsterr_link(self):
        """URL para el botón que se superpone a la tablatura.

        El .gp no lleva dentro el id de Songsterr, asi que sin `songsterr_url`
        lo unico honesto es abrir su buscador con lo que si sabemos.
        Devuelve None cuando no hay ni URL ni titulo con el que buscar.
        """
        if self.songsterr_url:
            return {"url": self.songsterr_url, "exacto": True}

        from urllib.parse import urlencode

        patron = " ".join(p for p in [self.artist, self.title] if p).strip()
        if not patron:
            return None
        return {
            "url": "https://www.songsterr.com/?" + urlencode({"pattern": patron}),
            "exacto": False,
        }

    def obtener_letra_con_acordes(self):
        """El objeto al que apunta una sesión para enseñar la letra con acordes.

        `None` si la canción no tiene ChordPro. Se crea al pedirlo (botón de
        biblioteca, lista de elementos de una sesión) y no con una señal al
        guardar, para que no nazcan filas de canciones que nadie usa.

        También `None` sin `pk`: es la vista previa de una canción que se está
        creando, y la fila necesita la página guardada (fase 138).
        """
        if self.pk is None or not (self.chordpro or "").strip():
            return None
        letra, _ = LetraConAcordes.objects.get_or_create(page=self)
        return letra

    @cached_property
    def is_music_library_child(self):
        """Si esta ficha cuelga de la biblioteca musical.

        **Existía y se perdió al partir `cms` en la fase 25.** La plantilla
        siguió preguntando por ella, y Django resuelve un atributo que no
        existe como falso, sin error y sin aviso: durante meses se apagaron a
        la vez el índice lateral, los botones de biblioteca de los vídeos
        incrustados y el panel de anotaciones del profesorado. Nada falló; solo
        dejaron de aparecer.

        Se calcula por ascendencia en vez de devolver `True` a secas, que sería
        lo cómodo: `parent_page_types` lo garantiza hoy, pero una página se
        puede mover en el administrador, y entonces la respuesta cómoda mentiría.
        """
        return self.get_ancestors().type(MusicLibraryIndexPage).exists()

    # --- La misma ficha en dos lenguas (fase 33) ---
    # Lo que cambia con la lengua es la prosa; la ficha musical, los recursos y
    # los adjuntos son los mismos. Por eso una traducción es una fila hija y no
    # otra página.

    @cached_property
    def _textos(self):
        """`{lengua: {intro, body}}` — el texto base más cada traducción.

        El base gana si alguien guardó una traducción en la misma lengua: es un
        estado que la base de datos ya prohíbe, pero pintar dos veces la misma
        lengua sería peor que ignorarla.
        """
        textos = {self.idioma: {"intro": self.intro, "body": self.body}}
        for traduccion in self.traducciones.all():
            textos.setdefault(
                traduccion.idioma,
                {"intro": traduccion.intro, "body": traduccion.body},
            )
        return textos

    @property
    def idiomas_disponibles(self):
        """`[(código, nombre)]` en el orden fijo de `IDIOMAS_RECURSO`."""
        return [(c, n) for c, n in IDIOMAS_RECURSO if c in self._textos]

    def texto(self, idioma=None):
        """La prosa en la lengua pedida, o la base si esa lengua no está escrita.

        Nunca devuelve vacío y nunca levanta: una lengua que falta es un
        respaldo anunciado, no un 404.
        """
        pedido = idioma or self.idioma
        elegido = pedido if pedido in self._textos else self.idioma
        return {
            "idioma": elegido,
            "pedido": pedido,
            "intro": self._textos[elegido]["intro"],
            "body": self._textos[elegido]["body"],
            "es_respaldo": elegido != pedido,
        }

    def idioma_para(self, request):
        """Qué lengua sirve esta petición.

        Orden: lo que pide la URL, después la lengua en que el alumno da la
        materia, y por último la del texto base. El `Accept-Language` del
        navegador no entra: en un aula de Zaragoza todos dicen `es`, incluidos
        los de la bilingüe.
        """
        pedido = (request.GET.get("lang") or "").strip().lower()
        if pedido in dict(IDIOMAS_RECURSO):
            return pedido
        # Con una sola lengua escrita no hay nada que decidir, y así la página
        # de siempre no paga una consulta de más.
        if len(self._textos) == 1:
            return self.idioma
        # Import diferido: `musica` no depende de `clases` a nivel de módulo.
        from clases.models import idioma_del_alumno

        return idioma_del_alumno(getattr(request, "user", None)) or self.idioma

    def get_template(self, request, *args, **kwargs):
        return "musica/recurso.html"

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        texto = self.texto(self.idioma_para(request))
        # El aviso de respaldo solo tiene sentido si la lengua la pidió alguien.
        # Cuando sale del grupo, el alumno no ha pedido nada: decirle que «esto
        # no está en tu lengua» en los 147 artículos que hoy están en inglés
        # sería un cartel permanente que se aprende a no leer.
        texto["aviso"] = texto["es_respaldo"] and bool(request.GET.get("lang"))
        context["texto"] = texto
        context["idiomas_disponibles"] = self.idiomas_disponibles
        # Todas las versiones van a la página, no solo la activa: cambiar de
        # lengua es entonces sustituir un trozo de HTML que ya está, y no otra
        # petición. La plantilla pinta la activa y guarda las demás en
        # `<template>`, que el navegador no muestra ni ejecuta.
        context["versiones"] = [
            {
                "idioma": codigo,
                "nombre": nombre,
                "intro": self._textos[codigo]["intro"],
                "body": self._textos[codigo]["body"],
                "activo": codigo == texto["idioma"],
            }
            for codigo, nombre in self.idiomas_disponibles
        ]
        from_session = request.GET.get("from_session")
        if from_session:
            from_edit = request.GET.get("from") == "edit"
            if from_edit:
                context["back_url"] = reverse(
                    "clases:class_session_edit", args=[from_session]
                )
            else:
                context["back_url"] = reverse(
                    "clases:class_session_view", args=[from_session]
                )
        return context

    class Meta:
        verbose_name = "Recurso musical"
        verbose_name_plural = "Recursos musicales"


class RecursoTraduccion(Orderable):
    """La misma canción contada en otra lengua.

    Es una fila hija y no otra página a propósito (fase 33). Un artículo en
    castellano sobre Estopa no es la traducción del inglés —cambia el gancho y
    cambian las curiosidades—, pero la tonalidad, el videoclip, la partitura y
    los adjuntos sí son los mismos. Duplicar la página duplicaría también esas
    dos terceras partes que no cambian, y un minutaje mal puesto habría que
    corregirlo dos veces.
    """

    page = ParentalKey(
        "musica.RecursoPage",
        on_delete=models.CASCADE,
        related_name="traducciones",
    )
    idioma = models.CharField(
        max_length=5,
        choices=IDIOMAS_RECURSO,
        verbose_name="Lengua",
    )
    intro = models.CharField(
        max_length=250,
        verbose_name="Entradilla",
        help_text="Resumen del artículo en esta lengua. Es lo que se lee bajo el título.",
    )
    body = RichTextField(blank=True, verbose_name="Cuerpo")

    panels = [
        FieldPanel("idioma"),
        FieldPanel("intro"),
        FieldPanel("body"),
    ]

    class Meta(Orderable.Meta):
        verbose_name = "Traducción"
        verbose_name_plural = "Traducciones"
        constraints = [
            models.UniqueConstraint(
                fields=["page", "idioma"],
                name="musica_recurso_una_traduccion_por_lengua",
            )
        ]

    def __str__(self):
        return f"{self.page_id} · {self.get_idioma_display()}"


# =============================================================================
# MATERIAL QUE VIVE FUERA
# =============================================================================


class EnlaceExterno(models.Model):
    """Un enlace profundo a material con licencia que vive en otra plataforma.

    Nace para los dos libros de Blink Learning de 1º de ESO (2026-09-09). El
    centro tiene licencia de lectura, que **no** es licencia de copia: el
    material se queda en Blink y aquí solo vive el puntero. Por eso esto es un
    modelo de enlaces y no un importador.

    **Es material, no capítulo.** Se engancha a una `RecursoPage` igual que una
    imagen o un PDF, de modo que `my_library.libros.material_de` lo devuelva y
    todo el motor de libros —enumerar, ordenar, excluir, marcar visto— funcione
    sin enterarse de que el contenido está fuera. Ese era el requisito: llevar
    el MISMO seguimiento que con los libros propios.

    **No se puede incrustar en un iframe, y no es cosa nuestra.** Medido el
    2026-09-09: Blink no manda `X-Frame-Options` ni `CSP`, y el marco carga,
    pero su cookie de sesión no viaja en contexto de terceros (`SameSite`), así
    que la aplicación arranca sin autenticar y pinta en blanco. Embebido en una
    página del propio Blink se ve perfecto. La consecuencia de diseño es que el
    visor ABRE el enlace en una ventana con nombre fijo en vez de embeberlo.
    """

    BLINK = "blink"
    PROVEEDORES = [
        (BLINK, "Blink Learning"),
    ]

    source_page = models.ForeignKey(
        "wagtailcore.Page",
        on_delete=models.CASCADE,
        related_name="enlaces_externos",
        verbose_name="Capítulo",
    )
    titulo = models.CharField(max_length=200, verbose_name="Título")
    url = models.URLField(max_length=500, verbose_name="URL")
    proveedor = models.CharField(
        max_length=20,
        choices=PROVEEDORES,
        default=BLINK,
        verbose_name="Proveedor",
    )
    # El orden es explícito y no se deduce del pk: un libro se puede volver a
    # cosechar, y al reescribir sus filas el pk cambia pero el orden no debe.
    orden = models.PositiveIntegerField(default=0, verbose_name="Orden")

    class Meta:
        ordering = ["source_page", "orden", "pk"]
        # Un mismo capítulo no apunta dos veces al mismo sitio. Hace que volver
        # a cosechar sea idempotente de verdad y no solo "casi".
        unique_together = ["source_page", "url"]
        verbose_name = "Enlace externo"
        verbose_name_plural = "Enlaces externos"

    def __str__(self):
        return f"{self.titulo} ({self.get_proveedor_display()})"

    @property
    def title(self):
        """Alias de `titulo`.

        El motor de libros pide `.title` a cualquier medio (`describir`,
        `ClassSessionItem.get_content_title`). Darlo aquí evita tener que meter
        un caso especial en cada uno de esos sitios.
        """
        return self.titulo


class LetraConAcordes(models.Model):
    """La letra con acordes (ChordPro) de una canción, como material de sesión.

    Las sesiones de clase y las bibliotecas personales apuntan a objetos con
    clave primaria (`ClassSessionItem`, `LibraryItem`), y el ChordPro es un
    campo de texto de `RecursoPage`, así que no había nada a lo que apuntar.
    Esto es ese algo.

    **El texto NO se copia aquí.** El visor lee siempre `page.chordpro`, que
    sigue siendo la única fuente: corregir la letra en la canción la corrige
    en todas las sesiones que ya la tienen.
    """

    page = models.OneToOneField(
        "musica.RecursoPage",
        on_delete=models.CASCADE,
        related_name="letra_con_acordes",
        verbose_name="Canción",
    )
    # Fase 79: el tamaño con el que se abre la letra, el mismo para todos los
    # grupos (el tono sí va por grupo, en `TonoDeGrupo`). Vacío es el de siempre.
    tamano = models.PositiveSmallIntegerField(
        "Tamaño de letra (px)", null=True, blank=True,
    )

    # Fase 127: el 📋 Resumen escrito a mano por el profesorado, cuando el que
    # se calcula de la letra no es la forma que se quiere enseñar. Es de la
    # canción, como el tamaño: lo ve todo el que abre su resumen. Vacío, el
    # calculado. El formato lo lee `leerVariante` (static/js/src/resumen_acordes.js).
    resumen = models.TextField("Resumen escrito a mano", blank=True)
    # La huella del ChordPro cuando se guardó: si la letra cambia después, el
    # profesorado ve un aviso en el resumen.
    resumen_huella = models.CharField(max_length=40, blank=True)

    TAMANO_DEFECTO = 24
    TAMANO_MIN = 14
    TAMANO_MAX = 64
    RESUMEN_MAX = 4000

    class Meta:
        verbose_name = "Letra con acordes"
        verbose_name_plural = "Letras con acordes"

    def __str__(self):
        return f"Letra con acordes — {self.page.title}"

    @property
    def title(self):
        """Lo que el motor de libros y las sesiones piden a cualquier medio."""
        return str(self)

    @property
    def chordpro(self):
        return self.page.chordpro

    @property
    def tamano_inicial(self):
        return self.tamano or self.TAMANO_DEFECTO

    def guardar_tamano(self, valor):
        """Guarda el tamaño de letra. El de por defecto (o vacío) lo quita.

        Lanza `ValueError` si no es un número entre el mínimo y el máximo.
        """
        texto = str(valor).strip()
        try:
            tamano = int(texto) if texto else self.TAMANO_DEFECTO
        except ValueError:
            raise ValueError("El tamaño tiene que ser un número") from None
        if not self.TAMANO_MIN <= tamano <= self.TAMANO_MAX:
            raise ValueError(f"El tamaño va de {self.TAMANO_MIN} a {self.TAMANO_MAX}")
        self.tamano = None if tamano == self.TAMANO_DEFECTO else tamano
        self.save(update_fields=["tamano"])
        return self.tamano_inicial

    @staticmethod
    def huella_de(texto):
        import hashlib

        return hashlib.sha1((texto or "").encode("utf-8")).hexdigest()

    def guardar_resumen(self, texto):
        """Guarda el resumen escrito a mano (fase 127). Vacío lo quita.

        Se guarda con la huella de la letra de ese momento. Lanza `ValueError`
        si pasa de `RESUMEN_MAX` caracteres.
        """
        lineas = str(texto or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
        limpio = "\n".join(linea.rstrip() for linea in lineas).strip()
        if len(limpio) > self.RESUMEN_MAX:
            raise ValueError(f"El resumen no puede pasar de {self.RESUMEN_MAX} caracteres")
        self.resumen = limpio
        self.resumen_huella = self.huella_de(self.page.chordpro) if limpio else ""
        self.save(update_fields=["resumen", "resumen_huella"])
        return self.resumen

    @property
    def resumen_desfasado(self):
        """Si la letra ha cambiado desde que se guardó el resumen a mano."""
        return bool(self.resumen) and self.resumen_huella != self.huella_de(self.page.chordpro)


class EjercicioDeFicha(models.Model):
    """Un ejercicio de una ficha de audición, como material de sesión (fase 112).

    Un ejercicio es un bloque del StreamField de `DictadoPage`: tiene `id` de
    bloque pero no clave primaria, y las sesiones, los libros de grupo y las
    bibliotecas apuntan a `(content_type, object_id)`. Esto es la pk a la que
    apuntar, igual que `LetraConAcordes` para el ChordPro.

    **El ejercicio NO se copia aquí.** El visor lee siempre el bloque vivo de
    la ficha: regenerar un test o corregir un dictado en la ficha se ve en las
    clases que ya lo tienen. Si el bloque se borra, la fila se queda y el visor
    dice que ese ejercicio ya no está.
    """

    ficha = models.ForeignKey(
        "musica.DictadoPage",
        on_delete=models.CASCADE,
        related_name="ejercicios_sueltos",
        verbose_name="Ficha",
    )
    bloque_id = models.CharField("Bloque", max_length=64)

    class Meta:
        verbose_name = "Ejercicio de una ficha"
        verbose_name_plural = "Ejercicios de fichas"
        constraints = [
            models.UniqueConstraint(fields=["ficha", "bloque_id"], name="ejercicio_unico_por_ficha"),
        ]

    def bloque_y_numero(self):
        """`(bloque, numero)` del ejercicio en la ficha de hoy, o `(None, None)`."""
        for bloque, numero in self.ficha.ejercicios():
            if numero and bloque.id == self.bloque_id:
                return bloque, numero
        return None, None

    def describir(self):
        """(icono, título, tipo legible) para las listas de la sesión y del libro."""
        bloque, numero = self.bloque_y_numero()
        if bloque is None:
            return "🎧", f"{self.ficha.title} · ejercicio borrado", "Ejercicio de audición"
        valor = bloque.value
        if bloque.block_type == "patron_piano":
            from musica.services import patrones

            patron = patrones.nombre_del_patron(valor.get("patron"))
            tipo = f"Patrón de piano · {patron}" if patron else "Patrón de piano"
            return "🎹", f"{self.ficha.title} · {numero} · {patrones.titulo_de(valor)}", tipo
        if bloque.block_type == "patron_rasgueo":
            from musica.services import patrones

            patron = patrones.nombre_del_patron(valor.get("patron"), patrones.RASGUEO)
            tipo = f"Rasgueo de ukelele · {patron}" if patron else "Rasgueo de ukelele"
            nombre = patrones.titulo_de(valor, patrones.RASGUEO)
            return "🎸", f"{self.ficha.title} · {numero} · {nombre}", tipo
        if bloque.block_type == "partitura":
            from musica.services import partituras

            instrumento = valor.get("instrumento") if valor.get("instrumento") in partituras.NOMBRES else partituras.UKELELE
            return (
                partituras.ICONOS[instrumento],
                f"{self.ficha.title} · {numero} · {partituras.titulo_de(valor)}",
                partituras.NOMBRES[instrumento],
            )
        if bloque.block_type == "audiometrico":
            from musica.services.audicion import etiqueta_de_cents

            nombre = valor.get("titulo") or "¿Sube o baja?"
            try:
                tipo = f"Test audiométrico · {etiqueta_de_cents(float(valor.get('cents')))}"
            except (TypeError, ValueError):
                tipo = "Test audiométrico"
        elif bloque.block_type == "dictado_abc":
            ritmico = valor.get("tipo") == "ritmico"
            nombre = valor.get("titulo") or ("Dictado rítmico" if ritmico else "Dictado melódico")
            tipo = "Dictado rítmico" if ritmico else "Dictado melódico"
        else:
            nombre = valor.get("titulo") or "Dictado"
            tipo = "Dictado con imagen"
        return "🎧", f"{self.ficha.title} · {numero} · {nombre}", tipo

    @property
    def title(self):
        """Lo que el motor de libros y las sesiones piden a cualquier medio."""
        return self.describir()[1]

    def tipo_e_icono(self):
        """(tipo legible, icono) para las tarjetas de la biblioteca y de la sesión.

        Un patrón de piano (fase 114) no es un ejercicio de audición: lo dice
        el bloque, no el modelo, que es el mismo para todos los ejercicios.
        """
        bloque, _ = self.bloque_y_numero()
        if bloque is not None and bloque.block_type == "patron_piano":
            return "Patrón de piano", "🎹"
        if bloque is not None and bloque.block_type == "patron_rasgueo":
            return "Rasgueo de ukelele", "🎸"
        return "Ejercicio de audición", "🎧"

    def __str__(self):
        return self.title

    def get_url(self):
        """La ficha, con el ejercicio a la vista."""
        url = self.ficha.get_url()
        return f"{url}#ej-{self.bloque_id}" if url else None


class PatronDeCancion(models.Model):
    """Un patrón de una ficha, enlazado a una canción que lo usa (fase 132).

    Es el dato de los libros por progresiones, y vale en los dos sentidos: la
    ficha enseña debajo de cada patrón las canciones que lo usan, y el artículo
    de la canción enseña «Para tocarla» con sus patrones, escritos en su
    tonalidad. Un «fragmento» es esto: un patrón, una canción y el nombre de la
    sección, como texto, porque las secciones de una canción no tienen
    identificador guardado.
    """

    cancion = models.ForeignKey(
        "musica.RecursoPage",
        on_delete=models.CASCADE,
        related_name="patrones_enlazados",
        verbose_name="Canción",
    )
    ejercicio = models.ForeignKey(
        EjercicioDeFicha,
        on_delete=models.CASCADE,
        related_name="canciones_enlazadas",
        verbose_name="Patrón",
    )
    seccion = models.CharField("Sección", max_length=80, blank=True, help_text="Estribillo, estrofa, riff…")
    es_meta = models.BooleanField(
        "Canción de meta", default=False, help_text="La que el capítulo monta entera."
    )
    orden = models.PositiveSmallIntegerField(default=0)
    # Fase 153: por dónde se abre la canción desde la tarjeta del patrón. Se
    # guarda desde la propia capa («📌 Empezar aquí»), no se teclea.
    video_desde = models.PositiveIntegerField(
        "El vídeo empieza en (segundos)", null=True, blank=True
    )
    parrafo = models.PositiveSmallIntegerField(
        "Párrafo de la letra", null=True, blank=True, help_text="Empezando por 0."
    )

    class Meta:
        verbose_name = "Patrón de una canción"
        verbose_name_plural = "Patrones de canciones"
        ordering = ["orden", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["cancion", "ejercicio"], name="patron_unico_por_cancion"),
        ]

    def __str__(self):
        return f"{self.cancion.title} ← {self.ejercicio}"

    def transporte(self, semitonos=0):
        """El valor del patrón como se toca en la canción, o `None` si ya no está.

        La armadura y el tempo son los de la canción; el modo, el del patrón
        (`musica.services.patrones.en_la_cancion`). Con `semitonos` (fase 137),
        en el tono en que se está viendo la letra: el del grupo, o el que se
        haya puesto en el visor.
        """
        from musica.services import patrones

        bloque, _ = self.ejercicio.bloque_y_numero()
        if bloque is None or bloque.block_type not in patrones.TIPOS_ENLAZABLES:
            return None
        if bloque.block_type == patrones.PARTITURA:
            # Una partitura es música concreta: en la canción sale tal cual (fase 134).
            return dict(bloque.value)
        cancion = self.cancion
        quintas = patrones.quintas_transportadas(cancion.key_fifths, semitonos)
        return patrones.en_la_cancion(dict(bloque.value), quintas, cancion.tempo_bpm)


def _ruta_de_pista(instancia, nombre_original):
    """`pistas_practica/<uuid>.<ext>`: nginx cierra la carpeta entera (fase 82).

    El nombre aleatorio es una segunda capa, no la protección: la protección es
    que `/media/pistas_practica/` da 404 y el fichero solo sale por
    `musica:pista_audio`, que pide sesión.
    """
    import uuid
    from pathlib import Path

    extension = Path(nombre_original).suffix.lower()
    return f"pistas_practica/{uuid.uuid4().hex}{extension}"


class PistaDePractica(models.Model):
    """Una grabación para practicar una canción encima de su ChordPro (fase 82).

    El original o un backing track que sube el profesorado desde el visor. Suena
    en el tono que tiene la letra en pantalla, más lento si se quiere y en bucle,
    y salta a cada estrofa o estribillo por sus marcas de tiempo.

    **No es un documento de Wagtail a propósito.** Un documento sin restringir
    redirige a `/media/` (`musica.servido`) y nginx lo entrega a cualquiera con
    la URL. Estas grabaciones son material comercial: viven en una carpeta que
    nginx cierra, como las notas de voz de clase, y salen por una vista que
    pide sesión.

    También puede ser un MIDI (fase 85): entonces suena en el navegador con un
    banco de sonidos, y cada parte del arreglo se apaga, se sube o se deja sola.
    """

    EXTENSIONES_AUDIO = {".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".flac", ".webm"}
    # `.rmi` es un MIDI con su banco de sonidos dentro (RIFF «RMID»).
    EXTENSIONES_MIDI = {".mid", ".midi", ".rmi"}
    EXTENSIONES = EXTENSIONES_AUDIO | EXTENSIONES_MIDI
    TAMANO_MAXIMO = 40 * 1024 * 1024
    MAX_MARCAS = 300
    SEGUNDO_MAXIMO = 3600
    LIMITE_SEMITONOS = 11

    recurso = models.ForeignKey(
        "musica.RecursoPage",
        on_delete=models.CASCADE,
        related_name="pistas_de_practica",
        verbose_name="Canción",
    )
    nombre = models.CharField("Nombre", max_length=80, help_text="ej: Original, Backing track sin guitarra")
    archivo = models.FileField("Audio", upload_to=_ruta_de_pista, max_length=255)
    # Cuántos semitonos suena la grabación por ENCIMA del ChordPro tal como está
    # escrito. Una letra escrita en Sol para tocar con cejilla 2 y un disco en
    # La: +2. El reproductor transporta el audio `tono de la letra − semitonos`.
    semitonos = models.SmallIntegerField(
        "Desfase (semitonos)",
        default=0,
        validators=[MinValueValidator(-LIMITE_SEMITONOS), MaxValueValidator(LIMITE_SEMITONOS)],
    )
    # El segundo en que empieza cada párrafo de la letra, como `points[]` de
    # Songsterr pero por párrafo y no por compás: [{"p": 0, "t": 12.4, "ancla":
    # "I'm in love with"}, …]. El ancla deja reenganchar la marca si alguien
    # edita la letra y los párrafos cambian de número.
    marcas = models.JSONField("Marcas de sección", default=list, blank=True)
    orden = models.PositiveSmallIntegerField(default=0)
    subida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Pista de práctica"
        verbose_name_plural = "Pistas de práctica"
        ordering = ["orden", "pk"]

    def __str__(self):
        return f"{self.nombre} — {self.recurso.title}"

    @classmethod
    def validar_fichero(cls, fichero):
        """Lanza `ValueError` si el fichero no es un audio o un MIDI admitido, o es muy grande."""
        from pathlib import Path

        if fichero is None:
            raise ValueError("Falta el fichero de audio")
        extension = Path(fichero.name).suffix.lower()
        if extension not in cls.EXTENSIONES:
            raise ValueError("Solo audio o MIDI: " + ", ".join(sorted(e[1:] for e in cls.EXTENSIONES)))
        if fichero.size > cls.TAMANO_MAXIMO:
            raise ValueError(f"El audio pasa de {cls.TAMANO_MAXIMO // (1024 * 1024)} MB")
        # Un MIDI se mira por dentro: el navegador lo va a leer byte a byte, y
        # un audio renombrado a .mid acabaría en un error mudo al darle a ▶.
        if extension in cls.EXTENSIONES_MIDI:
            cabecera = fichero.read(12)
            fichero.seek(0)
            if not (cabecera[:4] == b"MThd" or (cabecera[:4] == b"RIFF" and cabecera[8:12] == b"RMID")):
                raise ValueError("Ese fichero no es un MIDI")

    @classmethod
    def limpiar_semitonos(cls, valor):
        try:
            semitonos = int(str(valor).strip() or 0)
        except ValueError:
            raise ValueError("El desfase tiene que ser un número entero") from None
        if not -cls.LIMITE_SEMITONOS <= semitonos <= cls.LIMITE_SEMITONOS:
            raise ValueError(f"El desfase va de −{cls.LIMITE_SEMITONOS} a {cls.LIMITE_SEMITONOS}")
        return semitonos

    @classmethod
    def limpiar_nombre(cls, valor):
        nombre = (valor or "").strip()[:80]
        if not nombre:
            raise ValueError("Ponle un nombre a la pista")
        return nombre

    @classmethod
    def limpiar_marcas(cls, valor):
        """Las marcas validadas y ordenadas por tiempo. `ValueError` si algo no cuadra."""
        if not isinstance(valor, list):
            raise ValueError("Las marcas tienen que ser una lista")
        if len(valor) > cls.MAX_MARCAS:
            raise ValueError(f"Como mucho {cls.MAX_MARCAS} marcas")
        limpias = {}
        for marca in valor:
            if not isinstance(marca, dict):
                raise ValueError("Cada marca es un objeto {p, t}")
            p, t = marca.get("p"), marca.get("t")
            if isinstance(p, bool) or not isinstance(p, int) or p < 0:
                raise ValueError("El párrafo de una marca es un entero desde 0")
            if isinstance(t, bool) or not isinstance(t, (int, float)) or not 0 <= t <= cls.SEGUNDO_MAXIMO:
                raise ValueError(f"El segundo de una marca va de 0 a {cls.SEGUNDO_MAXIMO}")
            ancla = marca.get("ancla", "")
            if not isinstance(ancla, str):
                raise ValueError("El ancla de una marca es texto")
            # Un párrafo, una marca: si llega dos veces, gana la última.
            limpias[p] = {"p": p, "t": round(float(t), 2), "ancla": ancla[:60]}
        return sorted(limpias.values(), key=lambda m: (m["t"], m["p"]))

    @classmethod
    def crear(cls, recurso, fichero, nombre, semitonos=0, usuario=None):
        cls.validar_fichero(fichero)
        pista = cls(
            recurso=recurso,
            nombre=cls.limpiar_nombre(nombre),
            semitonos=cls.limpiar_semitonos(semitonos),
            orden=recurso.pistas_de_practica.count(),
            subida_por=usuario if getattr(usuario, "is_authenticated", False) else None,
        )
        pista.archivo.save(fichero.name, fichero, save=False)
        pista.save()
        return pista

    def actualizar(self, datos):
        """Cambia lo que venga en `datos` (nombre, semitonos, marcas). `ValueError` si no vale."""
        campos = []
        if "nombre" in datos:
            self.nombre = self.limpiar_nombre(datos["nombre"])
            campos.append("nombre")
        if "semitonos" in datos:
            self.semitonos = self.limpiar_semitonos(datos["semitonos"])
            campos.append("semitonos")
        if "marcas" in datos:
            self.marcas = self.limpiar_marcas(datos["marcas"])
            campos.append("marcas")
        if campos:
            self.save(update_fields=campos + ["actualizada"])
        return self

    @property
    def tipo(self):
        """«midi» o «audio»: decide qué motor la toca en el visor."""
        from pathlib import Path

        return "midi" if Path(self.archivo.name).suffix.lower() in self.EXTENSIONES_MIDI else "audio"

    def a_json(self):
        """Lo que necesita el reproductor del visor."""
        return {
            "id": self.pk,
            "tipo": self.tipo,
            "nombre": self.nombre,
            "semitonos": self.semitonos,
            "marcas": self.marcas,
            "audio": reverse("musica:pista_audio", args=[self.pk]),
            "guardar": reverse("musica:pista_guardar", args=[self.pk]),
            "borrar": reverse("musica:pista_borrar", args=[self.pk]),
        }


@receiver(post_delete, sender=PistaDePractica)
def _borrar_fichero_de_pista(sender, instance, **kwargs):
    """El fichero se va con la fila, también cuando se borra la canción entera."""
    if instance.archivo:
        instance.archivo.delete(save=False)


# ── Invitados de un libro y vídeos de renglón (fase 151) ─────────────────────


class InvitadoDeLibro(models.Model):
    """Alguien a quien el dueño de un libro deja entrar en él.

    Un libro privado solo lo veía su dueño. Esto es la lista de invitados: quien
    está en ella ve el libro y sus capítulos (`cms.visibilidad`) y puede subir
    vídeos de renglón a sus canciones. No edita la letra ni nada más.

    Si la cuenta es de fuera del centro, la invitación es además su única
    llave: entra con correo y contraseña (`users.adapters`) y el candado de la
    app le deja pasar solo a las páginas de sus libros (`AppsAccessMiddleware`).
    """

    libro = models.ForeignKey(
        "musica.LibroPage", on_delete=models.CASCADE, related_name="invitados"
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="libros_invitado"
    )
    invitado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["libro", "usuario"], name="invitado_unico_por_libro")
        ]
        verbose_name = "Invitado de un libro"
        verbose_name_plural = "Invitados de libros"

    def __str__(self):
        return f"{self.usuario} → {self.libro}"


def _ruta_de_video(instancia, nombre_original):
    """`videos_renglon/<uuid>.<ext>`: nginx no entrega la carpeta (fase 151).

    Son vídeos de personas tocando, de libros que pueden ser privados: solo
    salen por `musica:video_ver`, que comprueba quién los pide.
    """
    import uuid
    from pathlib import Path

    return f"videos_renglon/{uuid.uuid4().hex}{Path(nombre_original).suffix.lower()}"


class VideoDeRenglon(models.Model):
    """Un vídeo corto colgado de un renglón de la letra con acordes (fase 151).

    «Así hago yo esta parte»: cada guitarra graba la suya, la etiqueta
    («Guitarra 1», «Guitarra 2») y luego se repasan filtrando por etiqueta.

    **El renglón se guarda por su texto, no por su número.** Corregir la letra
    mueve los números; el texto del renglón y cuál de sus repeticiones es (un
    estribillo sale varias veces) aguantan casi cualquier edición. El índice
    queda de respaldo para los renglones sin letra y para cuando el texto ya
    no aparece.

    El fichero subido se comprime por detrás (`musica.tasks`) y el original se
    borra al terminar. Mientras tanto se ve el original. También puede ser un
    enlace de YouTube, y entonces no hay fichero.
    """

    PENDIENTE, PROCESANDO, LISTO, FALLIDO = "pendiente", "procesando", "listo", "fallido"
    ESTADOS = [
        (PENDIENTE, "Pendiente de comprimir"),
        (PROCESANDO, "Comprimiendo"),
        (LISTO, "Listo"),
        (FALLIDO, "No se pudo comprimir"),
    ]
    EXTENSIONES = {".mp4", ".mov", ".m4v", ".webm", ".3gp", ".mkv"}
    TAMANO_MAXIMO = 300 * 1024 * 1024
    ETIQUETAS_BASE = ("Guitarra 1", "Guitarra 2")

    recurso = models.ForeignKey(
        "musica.RecursoPage", on_delete=models.CASCADE, related_name="videos_de_renglon"
    )
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="videos_de_renglon"
    )
    etiqueta = models.CharField("Etiqueta", max_length=40)
    nota = models.CharField("Nota", max_length=200, blank=True)

    renglon_texto = models.CharField(max_length=300, blank=True)
    renglon_ocurrencia = models.PositiveSmallIntegerField(default=0)
    renglon_indice = models.PositiveSmallIntegerField(default=0)

    archivo = models.FileField(upload_to=_ruta_de_video, max_length=255, blank=True)
    comprimido = models.FileField(upload_to=_ruta_de_video, max_length=255, blank=True)
    enlace = models.URLField("Enlace de YouTube", blank=True)

    estado = models.CharField(max_length=12, choices=ESTADOS, default=PENDIENTE)
    error = models.TextField(blank=True)
    bytes_original = models.PositiveBigIntegerField(default=0)
    bytes_comprimido = models.PositiveBigIntegerField(default=0)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["renglon_indice", "creado"]
        verbose_name = "Vídeo de renglón"
        verbose_name_plural = "Vídeos de renglón"

    def __str__(self):
        return f"{self.etiqueta} · {self.recurso} · renglón {self.renglon_indice}"

    @staticmethod
    def limpiar_etiqueta(texto):
        return " ".join(str(texto or "").split())[:40]

    @staticmethod
    def id_de_youtube(url):
        """El id de un vídeo de YouTube, o None si la URL no lo es."""
        import re

        m = re.search(
            r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/)|youtu\.be/)([\w-]{11})(?![\w-])",
            str(url or ""),
        )
        return m.group(1) if m else None

    @property
    def fichero(self):
        """Lo que se reproduce: el comprimido si ya está, y si no el original."""
        return self.comprimido or self.archivo or None

    def a_json(self, usuario=None, puede_gestionar=False):
        mio = usuario is not None and self.autor_id == getattr(usuario, "pk", None)
        return {
            "id": self.pk,
            "etiqueta": self.etiqueta,
            "nota": self.nota,
            "autor": (self.autor.name or self.autor.email.split("@")[0]) if self.autor else "",
            "texto": self.renglon_texto,
            "ocurrencia": self.renglon_ocurrencia,
            "indice": self.renglon_indice,
            "youtube": self.id_de_youtube(self.enlace),
            "ver": reverse("musica:video_ver", args=[self.pk]) if self.fichero else "",
            "estado": self.estado if not self.enlace else self.LISTO,
            "puede_borrar": bool(mio or puede_gestionar),
            "guardar": reverse("musica:video_guardar", args=[self.pk]),
            "borrar": reverse("musica:video_borrar", args=[self.pk]),
        }


@receiver(post_delete, sender=VideoDeRenglon)
def _borrar_ficheros_de_video(sender, instance, **kwargs):
    for campo in (instance.archivo, instance.comprimido):
        if campo:
            campo.delete(save=False)
