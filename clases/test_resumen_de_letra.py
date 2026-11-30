"""El 📋 Resumen escrito a mano de una canción (fase 127).

Lo guarda el profesorado y es de la canción, como el tamaño de letra (fase
79): lo ve todo el que abre su resumen. El formato lo lee el JS
(`static/js/src/resumen_acordes.js`, `leerVariante`); aquí se prueba que se
guarda, quién puede, el aviso de letra cambiada y lo que lleva la plantilla.
"""

import pytest
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from wagtail.models import Site

from clases.models import Enrollment, Group, Subject
from martina_bescos_app.users.tests.factories import UserFactory
from musica.models import LetraConAcordes, MusicLibraryIndexPage, RecursoPage

CHORDPRO = "{start_of_verse: Estrofa}\n[G]I found a [Em]love, for [C]me\n{end_of_verse}"
VARIANTE = 'Estrofa: G Em C ×2\nEstribillo · "Final" <b>'

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("_hosts")]


@pytest.fixture
def _hosts(settings):
    settings.ALLOWED_HOSTS = ["*"]


@pytest.fixture
def letra():
    sitio = Site.objects.get(is_default_site=True)
    biblioteca = MusicLibraryIndexPage(title="Biblioteca", slug="biblio-resumen")
    sitio.root_page.add_child(instance=biblioteca)
    biblioteca.save_revision().publish()
    cancion = RecursoPage(
        title="Perfect", slug="perfect-resumen", date="2026-11-30",
        intro="x", body="<p>Cuerpo.</p>", chordpro=CHORDPRO,
    )
    biblioteca.add_child(instance=cancion)
    cancion.save_revision().publish()
    return cancion.obtener_letra_con_acordes()


@pytest.fixture
def profesor():
    asignatura, _ = Subject.objects.get_or_create(name="Música", defaults={"code": "MUS"})
    grupo = Group.objects.create(name="1-G-BIL", subject=asignatura, academic_year="2026-2027")
    profe = UserFactory(name="Profe")
    grupo.teachers.add(profe)
    return profe


@pytest.fixture
def alumna(profesor):
    alumna = UserFactory(name="Alumna")
    Enrollment.objects.create(user=alumna, group=Group.objects.get(name="1-G-BIL"))
    return alumna


def _visor(client, usuario, letra):
    client.force_login(usuario)
    tipo = ContentType.objects.get_for_model(letra)
    return client.get(reverse("my_library:view_content_object", args=[tipo.pk, letra.pk])).content.decode()


def _panel(html):
    """El marcado del panel del resumen, hasta su cuerpo (el JS no cuenta)."""
    inicio = html.index('<div class="cpv-resumen"')
    return html[inicio:html.index('<div class="crs-cuerpo"', inicio)]


# C921 · guardar y quitar ------------------------------------------------------


def test_guardar_limpia_y_vacio_quita(letra):
    assert letra.guardar_resumen("  Estrofa: G Em C   \r\n\r\nFinal: G  \r\n") == "Estrofa: G Em C\n\nFinal: G"
    letra.refresh_from_db()
    assert letra.resumen == "Estrofa: G Em C\n\nFinal: G"
    assert letra.resumen_huella == LetraConAcordes.huella_de(CHORDPRO)
    assert letra.guardar_resumen(" \n ") == ""
    letra.refresh_from_db()
    assert letra.resumen == "" and letra.resumen_huella == ""
    with pytest.raises(ValueError):
        letra.guardar_resumen("C " * 2001)
    letra.refresh_from_db()
    assert letra.resumen == "", "lo que no cabe no se guarda"


# C922 · el aviso de letra cambiada --------------------------------------------


def test_desfasado_cuando_cambia_la_letra(letra):
    assert not letra.resumen_desfasado, "sin variante no hay nada que avisar"
    letra.guardar_resumen(VARIANTE)
    assert not letra.resumen_desfasado
    pagina = letra.page
    pagina.chordpro = CHORDPRO + "\n{comment: Final}\n[G]"
    pagina.save()
    letra = LetraConAcordes.objects.get(pk=letra.pk)
    assert letra.resumen_desfasado
    letra.guardar_resumen(letra.resumen)
    assert not letra.resumen_desfasado, "volver a guardar la pone al día"


# C920 · solo el profesorado ---------------------------------------------------


def test_la_vista_solo_deja_al_profesorado(client, letra, profesor, alumna):
    url = reverse("clases:resumen_de_letra_guardar", args=[letra.pk])
    assert client.post(url, {"resumen": VARIANTE}).status_code == 302, "sin sesión, al login"

    client.force_login(alumna)
    assert client.post(url, {"resumen": VARIANTE}).status_code == 302
    letra.refresh_from_db()
    assert letra.resumen == "", "el alumnado no guarda"

    client.force_login(profesor)
    assert client.get(url).status_code == 405
    r = client.post(url, {"resumen": VARIANTE})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "resumen": VARIANTE, "desfasado": False}
    assert client.post(url, {"resumen": "C " * 2001}).status_code == 400
    letra.refresh_from_db()
    assert letra.resumen == VARIANTE

    client.force_login(alumna)
    assert client.post(url, {"resumen": ""}).status_code == 302
    letra.refresh_from_db()
    assert letra.resumen == VARIANTE, "ni la borra"

    client.force_login(profesor)
    assert client.post(url, {"resumen": ""}).json()["resumen"] == ""
    letra.refresh_from_db()
    assert letra.resumen == ""


# C919 · C920 · C922 · C923 · lo que lleva el visor ----------------------------


def test_el_visor_lleva_la_variante_para_todos_y_el_lapiz_solo_al_profesorado(client, letra, profesor, alumna):
    letra.guardar_resumen(VARIANTE)
    escapada = 'Estrofa: G Em C ×2\nEstribillo · &quot;Final&quot; &lt;b&gt;'

    html = _visor(client, profesor, letra)
    panel = _panel(html)
    assert f'data-resumen-variante="{escapada}"' in panel
    assert reverse("clases:resumen_de_letra_guardar", args=[letra.pk]) in panel
    assert "data-resumen-editar" in panel and "✎ Editar</button>" in panel
    assert "data-resumen-editado" in panel and "data-resumen-aviso" in panel
    assert "data-resumen-desfasado" not in panel
    # El tono se lee ahora antes del visor: la barra lo sigue teniendo.
    assert 'data-tono-grupo="0"' in html and "Guardar tamaño</button>" in html
    # La letra sigue saliendo de su json_script, el único del visor.
    inicio = html.index('<div class="cpv" data-chordpro-visor>')
    visor = html[inicio:html.index('<div class="cpv-barra"', inicio)]
    assert visor.count('type="application/json"') == 1 and 'id="cpv-fuente"' in visor

    panel = _panel(_visor(client, alumna, letra))
    assert f'data-resumen-variante="{escapada}"' in panel, "el alumnado ve la variante"
    assert "data-resumen-url" not in panel and "data-resumen-editar" not in panel
    assert "data-resumen-aviso" not in panel and "data-resumen-editado" not in panel


def test_el_aviso_de_letra_cambiada_solo_al_profesorado(client, letra, profesor, alumna):
    letra.guardar_resumen(VARIANTE)
    pagina = letra.page
    pagina.chordpro = CHORDPRO + "\n[C]"
    pagina.save()
    assert "data-resumen-desfasado" in _panel(_visor(client, profesor, letra))
    assert "data-resumen-desfasado" not in _panel(_visor(client, alumna, letra))
