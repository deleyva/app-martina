"""Canciones dentro de su libro de estudio (2026-12-11).

Lo que tiene que pasar: tras `meter_capitulos_en_libro`, las canciones del libro
dejan de salir en la pantalla principal, el libro sigue teniendo los mismos
capítulos en el mismo orden, y lo que no es del libro (o ya vivía en otro sitio)
no se toca.
"""
import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory
from wagtail.models import Locale, Page

from musica.models import LibroDeEstudioPage, LibroPage, MusicLibraryIndexPage, RecursoPage


def _publicar(padre, pagina):
    padre.add_child(instance=pagina)
    pagina.save_revision().publish()
    return pagina


@pytest.fixture
def arbol(db):
    from django.conf import settings

    if not Locale.objects.exists():
        Locale.objects.create(language_code=settings.LANGUAGE_CODE.split("-")[0])
    raiz = Page.objects.filter(depth=1).first() or Page.add_root(title="Root", slug="root")
    indice = MusicLibraryIndexPage(title="Índice", slug="indice-de-recursos-musicales", intro="")
    raiz.add_child(instance=indice)

    def cancion(padre, titulo):
        slug = titulo.lower().replace(" ", "-")
        return _publicar(padre, RecursoPage(title=titulo, slug=slug, date="2026-12-11", intro=titulo))

    otro_libro = _publicar(indice, LibroPage(title="Otro libro", slug="otro-libro"))
    gaudete = cancion(indice, "Gaudete")
    jamaica = cancion(indice, "Jamaica Farewell")
    viva = cancion(indice, "Viva la Vida")
    suelta = cancion(indice, "Cancion suelta")
    de_otro = cancion(otro_libro, "Ya en otro libro")

    libro = LibroDeEstudioPage(title="Canciones del coro", slug="canciones-del-coro")
    # El orden del libro no es el del árbol a propósito: el que manda es este.
    libro.capitulos = [("pagina", p) for p in (viva, gaudete, de_otro, jamaica)]
    _publicar(indice, libro)
    return {
        "indice": indice, "libro": libro, "otro_libro": otro_libro, "suelta": suelta,
        "de_otro": de_otro, "coro": [viva, gaudete, jamaica],
    }


def _pantalla_principal(indice):
    request = RequestFactory().get("/")
    request.user = AnonymousUser()
    contexto = MusicLibraryIndexPage.objects.get(pk=indice.pk).get_context(request)
    return {p.title for p in contexto["blog_posts"]}


def _padre(pagina):
    return Page.objects.get(pk=pagina.pk).get_parent().specific


def test_las_canciones_del_libro_pasan_a_vivir_dentro_de_el(arbol):
    call_command("meter_capitulos_en_libro", "canciones-del-coro")
    libro = arbol["libro"]
    for cancion in arbol["coro"]:
        assert _padre(cancion).pk == libro.pk, cancion.title
    # Entran en el orden del libro, no en el del árbol.
    hijas = [p.title for p in Page.objects.get(pk=libro.pk).get_children()]
    assert hijas == ["Viva la Vida", "Gaudete", "Jamaica Farewell"]


def test_dejan_de_salir_en_la_pantalla_principal(arbol):
    antes = _pantalla_principal(arbol["indice"])
    assert {"Viva la Vida", "Gaudete", "Jamaica Farewell", "Cancion suelta"} <= antes

    call_command("meter_capitulos_en_libro", "canciones-del-coro")

    despues = _pantalla_principal(arbol["indice"])
    assert not {"Viva la Vida", "Gaudete", "Jamaica Farewell"} & despues
    assert "Cancion suelta" in despues


def test_el_libro_conserva_sus_capitulos_y_su_orden(arbol):
    libro = LibroDeEstudioPage.objects.get(pk=arbol["libro"].pk)
    antes = [c.pk for c in libro.paginas_referenciadas()]

    call_command("meter_capitulos_en_libro", str(libro.pk))

    despues = [c.pk for c in LibroDeEstudioPage.objects.get(pk=libro.pk).paginas_referenciadas()]
    assert despues == antes
    assert len(despues) == 4


def test_no_toca_lo_que_no_cuelga_del_indice_ni_lo_que_no_es_del_libro(arbol):
    call_command("meter_capitulos_en_libro", "canciones-del-coro")
    assert _padre(arbol["de_otro"]).pk == arbol["otro_libro"].pk
    assert isinstance(_padre(arbol["suelta"]), MusicLibraryIndexPage)


def test_el_ensayo_no_mueve_nada_y_relanzar_no_hace_nada(arbol):
    call_command("meter_capitulos_en_libro", "canciones-del-coro", "--dry-run")
    for cancion in arbol["coro"]:
        assert isinstance(_padre(cancion), MusicLibraryIndexPage)

    call_command("meter_capitulos_en_libro", "canciones-del-coro")
    call_command("meter_capitulos_en_libro", "canciones-del-coro")
    assert Page.objects.get(pk=arbol["libro"].pk).get_children().count() == 3


def test_libro_inexistente_falla_claro(arbol):
    with pytest.raises(CommandError):
        call_command("meter_capitulos_en_libro", "no-existe")


def test_se_puede_crear_una_cancion_dentro_de_un_libro_de_estudio(arbol):
    assert RecursoPage.can_create_at(arbol["libro"])
