"""Quitar propuestas y votos, y ocultar encuestas (fase 121); ver lo propuesto y
quién vota en la página de la encuesta (fase 128)."""

import json
from datetime import timedelta
from importlib import import_module

import pytest
from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from martina_bescos_app.users.tests.factories import UserFactory
from songs_ranking.models import Song
from songs_ranking.models import SongProposal
from songs_ranking.models import Survey
from songs_ranking.models import Vote

pytestmark = pytest.mark.django_db

FASES = ["not_started", "proposal", "voting", "completed"]


def encuesta(creator, fase="proposal", **campos):
    """Una encuesta colocada en la fase que se pida."""
    ahora = timezone.now()
    dia = timedelta(days=1)
    fechas = {
        "not_started": (ahora + dia, ahora + 2 * dia, ahora + 3 * dia, ahora + 4 * dia),
        "proposal": (ahora - dia, ahora + dia, ahora + 2 * dia, ahora + 3 * dia),
        "voting": (ahora - 3 * dia, ahora - 2 * dia, ahora - dia, ahora + dia),
        "completed": (ahora - 4 * dia, ahora - 3 * dia, ahora - 2 * dia, ahora - dia),
    }[fase]
    campos.setdefault("title", f"Encuesta {fase}")
    survey = Survey.objects.create(
        creator=creator,
        proposal_phase_start=fechas[0],
        proposal_phase_end=fechas[1],
        voting_phase_start=fechas[2],
        voting_phase_end=fechas[3],
        **campos,
    )
    assert survey.current_phase == fase
    return survey


def cancion(n=1):
    return Song.objects.create(spotify_id=f"sp{n}", name=f"Canción {n}", artist="Artista")


@pytest.fixture
def profe():
    return UserFactory()


@pytest.fixture
def alumna():
    return UserFactory()


@pytest.fixture
def otro():
    return UserFactory()


def quitar(client, survey, proposal):
    return client.post(
        reverse("songs_ranking:remove_proposal", args=[survey.pk]), {"proposal_id": proposal.pk}
    )


# --- Quitar una propuesta ----------------------------------------------------


def test_quitar_una_propuesta_propia_en_fase_de_propuestas(client, profe, alumna):
    survey = encuesta(profe)
    propuesta = SongProposal.objects.create(survey=survey, song=cancion(), participant=alumna)
    client.force_login(alumna)

    respuesta = quitar(client, survey, propuesta)

    assert respuesta.status_code == 200
    assert respuesta.content == b""
    # Las cuentas nuevas viajan en un evento de HTMX: la suya y la de todos.
    assert json.loads(respuesta["HX-Trigger"]) == {"updateProposalCounter": {"mine": 0, "total": 0}}
    assert not SongProposal.objects.filter(pk=propuesta.pk).exists()


def cuentas(respuesta):
    return json.loads(respuesta["HX-Trigger"])["updateProposalCounter"]


def test_anadir_y_quitar_mandan_las_dos_cuentas(client, profe, alumna, otro):
    """«Total Proposals» cuenta las de todos: al añadir y al quitar tiene que
    cambiar, y no puede confundirse con las tuyas."""
    survey = encuesta(profe)
    SongProposal.objects.create(survey=survey, song=cancion(1), participant=otro)
    SongProposal.objects.create(survey=survey, song=cancion(2), participant=otro)
    client.force_login(alumna)
    anadir = reverse("songs_ranking:add_proposal", args=[survey.pk])

    respuesta = client.post(anadir, {"spotify_id": "sp50", "name": "Una", "artist": "Alguien"})
    assert respuesta.status_code == 200
    assert cuentas(respuesta) == {"mine": 1, "total": 3}

    respuesta = client.post(anadir, {"spotify_id": "sp51", "name": "Otra", "artist": "Alguien"})
    assert cuentas(respuesta) == {"mine": 2, "total": 4}

    propuesta = SongProposal.objects.get(survey=survey, participant=alumna, song__spotify_id="sp50")
    assert cuentas(quitar(client, survey, propuesta)) == {"mine": 1, "total": 3}


def test_tras_quitarla_se_puede_proponer_otra(client, profe, alumna):
    survey = encuesta(profe)
    propuestas = [
        SongProposal.objects.create(survey=survey, song=cancion(n), participant=alumna) for n in range(3)
    ]
    client.force_login(alumna)
    nueva = {"spotify_id": "sp99", "name": "Otra", "artist": "Alguien"}
    anadir = reverse("songs_ranking:add_proposal", args=[survey.pk])

    assert client.post(anadir, nueva).status_code == 400  # ya tiene tres
    assert quitar(client, survey, propuestas[0]).status_code == 200
    assert client.post(anadir, nueva).status_code == 200
    assert SongProposal.objects.filter(survey=survey, participant=alumna).count() == 3


def test_la_pagina_de_propuestas_trae_el_boton_de_quitar(client, profe, alumna):
    survey = encuesta(profe)
    propuesta = SongProposal.objects.create(survey=survey, song=cancion(), participant=alumna)
    client.force_login(alumna)

    html = client.get(reverse("songs_ranking:proposal_phase", args=[survey.pk])).content.decode()

    assert reverse("songs_ranking:remove_proposal", args=[survey.pk]) in html
    assert f'"proposal_id": "{propuesta.pk}"' in html


def test_nadie_quita_una_propuesta_ajena(client, profe, alumna, otro):
    survey = encuesta(profe)
    propuesta = SongProposal.objects.create(survey=survey, song=cancion(), participant=alumna)

    # Ni un compañero, ni quien administra la encuesta, ni un superusuario.
    for usuario in (otro, profe, UserFactory(is_superuser=True)):
        client.force_login(usuario)
        assert quitar(client, survey, propuesta).status_code == 404
    assert SongProposal.objects.filter(pk=propuesta.pk).exists()


def test_una_propuesta_de_otra_encuesta_no_se_quita_desde_esta(client, profe, alumna):
    survey, otra = encuesta(profe), encuesta(profe)
    propuesta = SongProposal.objects.create(survey=otra, song=cancion(), participant=alumna)
    client.force_login(alumna)

    assert quitar(client, survey, propuesta).status_code == 404
    assert SongProposal.objects.filter(pk=propuesta.pk).exists()


@pytest.mark.parametrize("fase", [f for f in FASES if f != "proposal"])
def test_fuera_de_la_fase_de_propuestas_no_se_quita(client, profe, alumna, fase):
    survey = encuesta(profe, fase)
    propuesta = SongProposal.objects.create(survey=survey, song=cancion(), participant=alumna)
    client.force_login(alumna)

    assert quitar(client, survey, propuesta).status_code == 400
    assert SongProposal.objects.filter(pk=propuesta.pk).exists()


def test_quitar_pide_sesion_y_post(client, profe, alumna):
    survey = encuesta(profe)
    propuesta = SongProposal.objects.create(survey=survey, song=cancion(), participant=alumna)

    assert quitar(client, survey, propuesta).status_code == 302  # al login
    client.force_login(alumna)
    assert client.get(reverse("songs_ranking:remove_proposal", args=[survey.pk])).status_code == 405
    assert SongProposal.objects.filter(pk=propuesta.pk).exists()


def test_al_quitar_la_ultima_propuesta_de_una_cancion_se_van_sus_votos(client, profe, alumna, otro):
    survey = encuesta(profe)
    suya, de_los_dos, ajena = cancion(1), cancion(2), cancion(3)
    propuesta = SongProposal.objects.create(survey=survey, song=suya, participant=alumna)
    compartida = SongProposal.objects.create(survey=survey, song=de_los_dos, participant=alumna)
    SongProposal.objects.create(survey=survey, song=de_los_dos, participant=otro)
    SongProposal.objects.create(survey=survey, song=ajena, participant=otro)
    # Votos que quedaron de una fase de votación anterior.
    for song in (suya, de_los_dos, ajena):
        Vote.objects.create(survey=survey, song=song, voter=profe)
    # La misma canción votada en otra encuesta no se toca.
    otra = encuesta(profe)
    SongProposal.objects.create(survey=otra, song=suya, participant=otro)
    Vote.objects.create(survey=otra, song=suya, voter=profe)
    client.force_login(alumna)

    assert quitar(client, survey, propuesta).status_code == 200
    assert quitar(client, survey, compartida).status_code == 200

    assert not Vote.objects.filter(survey=survey, song=suya).exists()
    assert Vote.objects.filter(survey=survey, song=de_los_dos).count() == 1
    assert Vote.objects.filter(survey=survey, song=ajena).count() == 1
    assert Vote.objects.filter(survey=otra, song=suya).count() == 1
    assert Song.objects.filter(pk=suya.pk).exists()


# --- Quitar un voto ----------------------------------------------------------


def test_quitar_un_voto_en_fase_de_votacion(client, profe, alumna, otro):
    survey = encuesta(profe, "voting")
    song = cancion()
    SongProposal.objects.create(survey=survey, song=song, participant=otro)
    client.force_login(alumna)
    datos = {"song_id": song.pk}

    assert client.post(reverse("songs_ranking:add_vote", args=[survey.pk]), datos).status_code == 200
    assert Vote.objects.filter(survey=survey, voter=alumna).count() == 1
    assert client.post(reverse("songs_ranking:remove_vote", args=[survey.pk]), datos).status_code == 200
    assert not Vote.objects.filter(survey=survey, voter=alumna).exists()


def test_la_pagina_de_votacion_trae_el_boton_de_quitar_el_voto(client, profe, alumna, otro):
    survey = encuesta(profe, "voting")
    song = cancion()
    SongProposal.objects.create(survey=survey, song=song, participant=otro)
    Vote.objects.create(survey=survey, song=song, voter=alumna)
    client.force_login(alumna)

    html = client.get(reverse("songs_ranking:voting_phase", args=[survey.pk])).content.decode()

    assert reverse("songs_ranking:remove_vote", args=[survey.pk]) in html


def test_la_pagina_de_votacion_no_llama_a_spotify(client, profe, alumna, otro, monkeypatch):
    """Con 80 canciones y una clase entera abriendo a la vez, una llamada por canción agota el cupo."""
    # Se cuentan las llamadas en vez de lanzar un error: el código que había
    # capturaba cualquier excepción, y un error aquí no habría delatado nada.
    llamadas = []

    def apuntar(url, *args, **kwargs):
        llamadas.append(url)
        raise ConnectionError("sin red en los tests")

    monkeypatch.setattr("songs_ranking.spotify_client.requests.get", apuntar)
    monkeypatch.setattr("songs_ranking.spotify_client.requests.post", apuntar)
    survey = encuesta(profe, "voting")
    song = cancion()
    assert not song.preview_url
    SongProposal.objects.create(survey=survey, song=song, participant=otro)
    client.force_login(alumna)

    respuesta = client.get(reverse("songs_ranking:voting_phase", args=[survey.pk]))

    assert respuesta.status_code == 200
    assert llamadas == []
    assert f'data-spotify-track="{song.spotify_id}"' in respuesta.content.decode()


@pytest.mark.parametrize("fase", [f for f in FASES if f != "voting"])
def test_fuera_de_la_fase_de_votacion_no_se_quita_el_voto(client, profe, alumna, fase):
    survey = encuesta(profe, fase)
    song = cancion()
    Vote.objects.create(survey=survey, song=song, voter=alumna)
    client.force_login(alumna)

    respuesta = client.post(reverse("songs_ranking:remove_vote", args=[survey.pk]), {"song_id": song.pk})

    assert respuesta.status_code == 400
    assert Vote.objects.filter(survey=survey, voter=alumna).count() == 1


# --- Encuestas ocultas -------------------------------------------------------

RUTAS_GET = ["survey_detail", "results", "proposal_phase", "voting_phase"]
RUTAS_POST = ["add_proposal", "remove_proposal", "add_vote", "remove_vote"]


def titulos(respuesta):
    return {s.title for s in respuesta.context["surveys"]}


def test_la_lista_no_ensena_las_ocultas_a_quien_no_las_administra(client, profe, alumna):
    visible = encuesta(profe, "completed", title="Visible")
    oculta = encuesta(profe, "completed", title="Escondida", hidden=True)
    lista = reverse("songs_ranking:survey_list")

    assert titulos(client.get(lista)) == {visible.title}  # sin sesión
    client.force_login(alumna)
    assert titulos(client.get(lista)) == {visible.title}
    client.force_login(profe)
    respuesta = client.get(lista)
    assert titulos(respuesta) == {visible.title, oculta.title}
    assert "Oculta: solo la ves tú" in respuesta.content.decode()
    client.force_login(UserFactory(is_superuser=True))
    assert titulos(client.get(lista)) == {visible.title, oculta.title}


def test_una_terminada_sin_ocultar_la_sigue_viendo_todo_el_mundo(client, profe, alumna):
    survey = encuesta(profe, "completed")
    client.force_login(alumna)

    assert titulos(client.get(reverse("songs_ranking:survey_list"))) == {survey.title}
    assert client.get(reverse("songs_ranking:results", args=[survey.pk])).status_code == 200


@pytest.mark.parametrize("fase", FASES)
def test_una_oculta_no_existe_para_los_demas_en_ninguna_ruta(client, profe, alumna, fase):
    survey = encuesta(profe, fase, hidden=True)
    song = cancion()
    propuesta = SongProposal.objects.create(survey=survey, song=song, participant=alumna)
    Vote.objects.create(survey=survey, song=song, voter=alumna)
    datos = {"song_id": song.pk, "proposal_id": propuesta.pk, "spotify_id": "x", "name": "x", "artist": "x"}

    # Sin sesión: las públicas dan 404; las demás mandan al login.
    for nombre in ("survey_detail", "results"):
        assert client.get(reverse(f"songs_ranking:{nombre}", args=[survey.pk])).status_code == 404

    client.force_login(alumna)
    for nombre in RUTAS_GET:
        assert client.get(reverse(f"songs_ranking:{nombre}", args=[survey.pk])).status_code == 404, nombre
    for nombre in RUTAS_POST:
        assert client.post(reverse(f"songs_ranking:{nombre}", args=[survey.pk]), datos).status_code == 404, nombre
    assert SongProposal.objects.filter(pk=propuesta.pk).exists()
    assert Vote.objects.filter(survey=survey).count() == 1

    client.force_login(profe)
    assert client.get(reverse("songs_ranking:survey_detail", args=[survey.pk])).status_code == 200
    assert client.get(reverse("songs_ranking:results", args=[survey.pk])).status_code == 200


def test_quien_la_administra_la_oculta_y_la_vuelve_a_mostrar(client, profe):
    survey = encuesta(profe, "completed")
    client.force_login(profe)
    alternar = reverse("songs_ranking:toggle_hidden", args=[survey.pk])

    html = client.get(reverse("songs_ranking:survey_list")).content.decode()
    assert alternar in html
    assert "Ocultar" in html

    assert client.post(alternar).status_code == 302
    survey.refresh_from_db()
    assert survey.hidden is True
    assert "Mostrar" in client.get(reverse("songs_ranking:survey_list")).content.decode()

    assert client.post(alternar).status_code == 302
    survey.refresh_from_db()
    assert survey.hidden is False


def test_un_superusuario_tambien_puede_ocultarla(client, profe):
    survey = encuesta(profe, "completed")
    client.force_login(UserFactory(is_superuser=True))

    client.post(reverse("songs_ranking:toggle_hidden", args=[survey.pk]))

    survey.refresh_from_db()
    assert survey.hidden is True


@pytest.mark.parametrize("oculta", [False, True])
def test_los_demas_no_ocultan_ni_muestran(client, profe, alumna, oculta):
    survey = encuesta(profe, "completed", hidden=oculta)
    alternar = reverse("songs_ranking:toggle_hidden", args=[survey.pk])

    assert client.post(alternar).status_code == 302  # sin sesión, al login
    client.force_login(alumna)
    assert client.post(alternar).status_code == 404
    assert alternar not in client.get(reverse("songs_ranking:survey_list")).content.decode()
    survey.refresh_from_db()
    assert survey.hidden is oculta


@pytest.mark.parametrize("fase", [f for f in FASES if f != "completed"])
def test_una_encuesta_sin_terminar_no_se_oculta(client, profe, fase):
    survey = encuesta(profe, fase)
    client.force_login(profe)
    alternar = reverse("songs_ranking:toggle_hidden", args=[survey.pk])

    assert alternar not in client.get(reverse("songs_ranking:survey_list")).content.decode()
    client.post(alternar)

    survey.refresh_from_db()
    assert survey.hidden is False


def test_visible_to_coincide_con_is_visible_to(profe, alumna):
    """Las dos formas de preguntar lo mismo no pueden discrepar."""
    encuestas = [encuesta(profe, fase, hidden=oculta) for fase in FASES for oculta in (False, True)]
    for usuario in (AnonymousUser(), alumna, profe, UserFactory(is_superuser=True)):
        vistas = set(Survey.visible_to(usuario).values_list("pk", flat=True))
        assert vistas == {s.pk for s in encuestas if s.is_visible_to(usuario)}


# --- La migración ------------------------------------------------------------


def test_la_migracion_oculta_las_terminadas_y_solo_esas(profe):
    from django.apps import apps

    por_fase = {fase: encuesta(profe, fase) for fase in FASES}
    migracion = import_module("songs_ranking.migrations.0002_survey_hidden")

    migracion.ocultar_las_terminadas(apps, None)

    for fase, survey in por_fase.items():
        survey.refresh_from_db()
        assert survey.hidden is (fase == "completed"), fase
    assert Survey.objects.count() == len(FASES)


# --- El reproductor de Spotify -----------------------------------------------


def test_ninguna_plantilla_carga_el_reproductor_de_spotify_sin_que_se_pulse():
    """Cada reproductor incrustado es una página de Spotify. Con 86 canciones y
    una clase votando a la vez desde la IP del centro, Spotify contestó 429
    (2026-12-04). Las plantillas solo pintan la tarjeta; el iframe lo pone
    `reproductor_js.html` al pulsarla."""
    import re
    from pathlib import Path

    plantillas = Path(__file__).parent / "templates"
    textos = {ruta.name: ruta.read_text() for ruta in plantillas.rglob("*.html")}

    for nombre, texto in textos.items():
        assert not re.search(r"<iframe[^>]*spotify", texto, re.S), nombre

    tarjeta = '{% include "songs_ranking/partials/reproductor.html"'
    usos = {
        nombre: texto.count(tarjeta)
        for nombre, texto in textos.items()
        if tarjeta in texto and nombre != "reproductor.html"  # su comentario de uso
    }
    assert usos == {"voting_phase.html": 1, "song_results.html": 1, "results.html": 2}

    # Quien pinta tarjetas lleva el script que las convierte en reproductor.
    # La búsqueda se incrusta en la pantalla de proponer, que es quien lo lleva.
    script = '{% include "songs_ranking/partials/reproductor_js.html" %}'
    for nombre in ("voting_phase.html", "results.html", "proposal_phase.html"):
        assert textos[nombre].count(script) == 1, nombre

    # Spotify redondea su reproductor a 12 px: con menos se ven esquinas (fase 121).
    assert "border-radius:12px" in textos["reproductor.html"]
    assert "borderRadius = '12px'" in textos["reproductor_js.html"]
    assert "border-radius:12px" in textos["reproductor_js.html"]


def test_la_votacion_no_carga_ningun_reproductor_al_abrirse(client, profe, alumna, otro):
    survey = encuesta(profe, "voting")
    for n in range(1, 31):
        SongProposal.objects.create(survey=survey, song=cancion(n), participant=otro)
    client.force_login(alumna)

    html = client.get(reverse("songs_ranking:voting_phase", args=[survey.pk])).content.decode()

    assert "<iframe" not in html
    assert html.count("data-spotify-track=") == 30
    assert html.count("open.spotify.com/embed/iframe-api") == 1


def test_los_resultados_no_cargan_ningun_reproductor_al_abrirse(client, profe, otro):
    survey = encuesta(profe, "completed")
    for n in range(1, 6):
        song = cancion(n)
        SongProposal.objects.create(survey=survey, song=song, participant=otro)
        Vote.objects.create(survey=survey, song=song, voter=otro)
    client.force_login(profe)

    html = client.get(reverse("songs_ranking:results", args=[survey.pk])).content.decode()

    assert "<iframe" not in html
    assert "data-spotify-track=" in html


# --- Lo propuesto, quién lo propuso y quién vota (fase 128) -----------------


def detalle(client, survey):
    return client.get(reverse("songs_ranking:survey_detail", args=[survey.pk]))


@pytest.mark.parametrize("gestor", ["creador", "superusuario"])
def test_quien_gestiona_ve_lo_propuesto_y_quien_lo_propuso(client, profe, gestor):
    survey = encuesta(profe, "proposal")
    ana = UserFactory(name="Ana Pérez")
    luis = UserFactory(name="", first_name="Luis", last_name="Gil")
    sin_nombre = UserFactory(name="", first_name="", last_name="", email="sinnombre@example.com")
    compartida = cancion(1)
    SongProposal.objects.create(survey=survey, song=compartida, participant=ana)
    SongProposal.objects.create(survey=survey, song=compartida, participant=luis)
    segunda = cancion(2)
    SongProposal.objects.create(survey=survey, song=segunda, participant=sin_nombre)
    # Un voto que sobrevivió a «Volver a fase de propuestas»: en propuestas no se enseña.
    Vote.objects.create(survey=survey, song=segunda, voter=ana)
    client.force_login(profe if gestor == "creador" else UserFactory(is_superuser=True))

    respuesta = detalle(client, survey)
    filas = respuesta.context["canciones"]

    # Una fila por canción, en el orden en que llegaron, con todos los que la propusieron.
    assert [f["song"].name for f in filas] == ["Canción 1", "Canción 2"]
    assert filas[0]["proponen"] == ["Ana Pérez", "Luis Gil"]
    assert filas[1]["proponen"] == ["sinnombre@example.com"]
    html = respuesta.content.decode()
    assert "Canciones propuestas" in html
    assert "Ana Pérez, Luis Gil" in html
    assert "2 canciones · 3 personas han propuesto" in " ".join(html.split())
    assert "Votada por" not in html


@pytest.mark.parametrize("fase", ["voting", "completed"])
def test_en_votacion_el_ranking_va_por_votos_con_quien_vota(client, profe, fase):
    survey = encuesta(profe, fase)
    proponente = UserFactory(name="Quien Propone")
    votantes = [UserFactory(name=f"Votante {n}") for n in range(3)]
    canciones = [cancion(n) for n in range(1, 5)]  # «Canción 1» … «Canción 4»
    for song in canciones:
        SongProposal.objects.create(survey=survey, song=song, participant=proponente)
    for votante in votantes:  # la 3, tres votos
        Vote.objects.create(survey=survey, song=canciones[2], voter=votante)
    Vote.objects.create(survey=survey, song=canciones[3], voter=votantes[0])  # la 4, uno
    Vote.objects.create(survey=survey, song=canciones[0], voter=votantes[1])  # la 1, uno
    client.force_login(profe)

    respuesta = detalle(client, survey)
    filas = respuesta.context["canciones"]

    # De más a menos votos; el empate, por título, y comparte puesto.
    assert [(f["puesto"], f["song"].name, len(f["votan"])) for f in filas] == [
        (1, "Canción 3", 3),
        (2, "Canción 1", 1),
        (2, "Canción 4", 1),
        (4, "Canción 2", 0),
    ]
    assert filas[0]["votan"] == ["Votante 0", "Votante 1", "Votante 2"]
    assert respuesta.context["personas_que_votan"] == 3
    html = " ".join(respuesta.content.decode().split())
    assert "Ranking de votos" in html
    assert "Votante 0, Votante 1, Votante 2" in html
    assert "nadie todavía" in html
    assert "3 personas han votado" in html
    assert "1 persona ha propuesto" in html


@pytest.mark.parametrize("fase", FASES)
def test_nadie_mas_ve_quien_propone_ni_quien_vota(client, profe, alumna, fase):
    survey = encuesta(profe, fase)
    song = cancion()
    SongProposal.objects.create(survey=survey, song=song, participant=UserFactory(name="Ana Proponente"))
    Vote.objects.create(survey=survey, song=song, voter=UserFactory(name="Beto Votante"))
    otro_profe = UserFactory()  # profesor que no la creó: no la gestiona

    for usuario in (None, alumna, otro_profe):
        client.logout()
        if usuario:
            client.force_login(usuario)
        respuesta = detalle(client, survey)

        assert respuesta.status_code == 200
        html = respuesta.content.decode()
        assert "Ana Proponente" not in html
        assert "Beto Votante" not in html
        assert "canciones-de-la-encuesta" not in html
        assert "canciones" not in respuesta.context


def test_las_consultas_no_crecen_con_las_canciones(client, profe):
    client.force_login(profe)
    # La primera petición del proceso guarda en caché el sitio y los content
    # types; sin calentar, la primera medida sale más alta sin que haya N+1.
    detalle(client, encuesta(profe, "voting", title="Calentar"))
    consultas = []
    for total in (2, 8):
        survey = encuesta(profe, "voting", title=f"Con {total}")
        for n in range(total):
            song = Song.objects.create(spotify_id=f"q{total}-{n}", name=f"C{n}", artist="A")
            SongProposal.objects.create(survey=survey, song=song, participant=UserFactory())
            Vote.objects.create(survey=survey, song=song, voter=UserFactory())
        with CaptureQueriesContext(connection) as capturadas:
            assert len(detalle(client, survey).context["canciones"]) == total
        consultas.append(len(capturadas.captured_queries))

    assert consultas[0] == consultas[1]


@pytest.mark.parametrize(
    ("name", "first_name", "last_name", "sale"),
    [
        ("Ana Pérez", "Ana", "Pérez García", "Ana Pérez"),  # nombre completo: manda
        ("igil", "Irene", "Gil Soto", "Irene Gil Soto"),  # una palabra: mejor nombre y apellidos
        ("igil", "", "", "igil"),  # sin nada mejor, la palabra
        ("", "Luis", "Gil", "Luis Gil"),
        ("", "", "", "correo@example.com"),
    ],
)
def test_nombre_de_una_persona(name, first_name, last_name, sale):
    from songs_ranking.views import nombre_de

    usuario = UserFactory(name=name, first_name=first_name, last_name=last_name, email="correo@example.com")
    assert nombre_de(usuario) == sale


# --- La lista en la pantalla de proponer, y al día sola (fase 129) ----------


def pantalla_de_proponer(client, survey):
    return client.get(reverse("songs_ranking:proposal_phase", args=[survey.pk]))


def lista(client, survey):
    return client.get(reverse("songs_ranking:canciones_de_la_encuesta", args=[survey.pk]))


def test_quien_gestiona_ve_la_lista_en_la_pantalla_de_proponer(client, profe):
    survey = encuesta(profe, "proposal")
    SongProposal.objects.create(survey=survey, song=cancion(1), participant=UserFactory(name="Ana Pérez"))
    SongProposal.objects.create(survey=survey, song=cancion(2), participant=profe)
    client.force_login(profe)

    respuesta = pantalla_de_proponer(client, survey)

    assert respuesta.status_code == 200
    assert [f["song"].name for f in respuesta.context["canciones"]] == ["Canción 1", "Canción 2"]
    html = respuesta.content.decode()
    assert 'id="canciones-de-la-encuesta"' in html
    assert "Ana Pérez" in html
    # Se refresca sola: al añadir o quitar una propuesta y cada 30 segundos.
    assert reverse("songs_ranking:canciones_de_la_encuesta", args=[survey.pk]) in html
    assert 'hx-trigger="updateProposalCounter from:body, every 30s"' in html
    assert "Votada por" not in html
    # Lo de siempre sigue ahí.
    assert "Search for Songs" in html
    assert 'id="all-proposals-counter"' in html


def test_un_alumno_no_ve_la_lista_en_la_pantalla_de_proponer(client, profe, alumna):
    survey = encuesta(profe, "proposal")
    SongProposal.objects.create(survey=survey, song=cancion(1), participant=UserFactory(name="Ana Pérez"))
    SongProposal.objects.create(survey=survey, song=cancion(2), participant=alumna)
    client.force_login(alumna)

    respuesta = pantalla_de_proponer(client, survey)

    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    assert "Ana Pérez" not in html
    assert "canciones-de-la-encuesta" not in html
    assert "canciones" not in respuesta.context
    assert "Canción 2" in html  # la suya sí, en «Your Proposals»


@pytest.mark.parametrize("fase", FASES)
def test_la_ruta_de_la_lista_solo_para_quien_gestiona(client, profe, alumna, fase):
    survey = encuesta(profe, fase)
    SongProposal.objects.create(survey=survey, song=cancion(), participant=UserFactory(name="Ana Pérez"))

    sin_sesion = lista(client, survey)
    assert sin_sesion.status_code == 302
    assert "login" in sin_sesion["Location"]
    for nadie in (alumna, UserFactory()):  # una alumna y un profesor que no la creó
        client.force_login(nadie)
        assert lista(client, survey).status_code == 404

    client.force_login(profe)
    respuesta = lista(client, survey)

    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    assert html.lstrip().startswith('<div class="card')  # solo la lista, sin la página
    assert "<html" not in html
    assert "Ana Pérez" in html


def test_la_lista_refrescada_trae_lo_que_acaba_de_llegar(client, profe):
    survey = encuesta(profe, "proposal")
    client.force_login(profe)
    assert "Todavía no hay canciones propuestas" in lista(client, survey).content.decode()

    SongProposal.objects.create(survey=survey, song=cancion(), participant=UserFactory(name="Recién Llegada"))

    html = " ".join(lista(client, survey).content.decode().split())
    assert "Recién Llegada" in html
    assert "1 canción · 1 persona ha propuesto" in html


# --- Votación: una tarjeta por canción ----------------------------------------


def tarjetas(html):
    import re

    return [int(n) for n in re.findall(r'class="card [^"]*" data-song-id="(\d+)"', html)]


def test_una_cancion_propuesta_por_dos_sale_una_sola_vez(client, profe, alumna, otro):
    survey = encuesta(profe, "voting")
    repetida, suelta = cancion(1), cancion(2)
    tercero = UserFactory()
    SongProposal.objects.create(survey=survey, song=repetida, participant=otro)
    SongProposal.objects.create(survey=survey, song=repetida, participant=tercero)
    SongProposal.objects.create(survey=survey, song=suelta, participant=otro)
    client.force_login(alumna)

    html = client.get(reverse("songs_ranking:voting_phase", args=[survey.pk])).content.decode()

    assert sorted(tarjetas(html)) == [repetida.pk, suelta.pk]


def test_no_sale_la_cancion_propia_aunque_la_proponga_tambien_otro(client, profe, alumna, otro):
    survey = encuesta(profe, "voting")
    compartida, ajena = cancion(1), cancion(2)
    SongProposal.objects.create(survey=survey, song=compartida, participant=alumna)
    SongProposal.objects.create(survey=survey, song=compartida, participant=otro)
    SongProposal.objects.create(survey=survey, song=ajena, participant=otro)
    client.force_login(alumna)

    html = client.get(reverse("songs_ranking:voting_phase", args=[survey.pk])).content.decode()

    assert tarjetas(html) == [ajena.pk]


def test_la_votacion_ordena_por_votos_y_no_mezcla_otras_encuestas(client, profe, alumna, otro):
    survey, otra_encuesta = encuesta(profe, "voting"), encuesta(profe, "voting", title="Otra")
    primera, votada, de_otra = cancion(1), cancion(2), cancion(3)
    tercero = UserFactory()
    SongProposal.objects.create(survey=survey, song=primera, participant=otro)
    SongProposal.objects.create(survey=survey, song=votada, participant=otro)
    SongProposal.objects.create(survey=survey, song=votada, participant=tercero)
    SongProposal.objects.create(survey=otra_encuesta, song=de_otra, participant=otro)
    Vote.objects.create(survey=survey, song=votada, voter=tercero)
    client.force_login(alumna)

    html = client.get(reverse("songs_ranking:voting_phase", args=[survey.pk])).content.decode()

    assert tarjetas(html) == [votada.pk, primera.pk]
