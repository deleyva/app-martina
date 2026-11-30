"""Fase 92 — La banda del grupo: la rejilla del curso y la banda de hoy. Los falsadores de C615 a C623.

Desde la fase 122 la banda va por canciones (C876 a C882): el turno lo da la
canción en pantalla, no las sesiones cerradas.
"""

import json
import random
from datetime import date
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from clases import banda as bandas
from clases.models import Asistencia
from clases.models import BandaDeGrupo
from clases.models import BandaVersion
from clases.models import CambioDeHoy
from clases.models import ClassSession
from clases.models import Enrollment
from clases.models import Group
from clases.models import ClassSessionItem
from clases.models import PaseDeLista
from clases.models import RepartoDeCancion
from clases.models import Subject
from martina_bescos_app.users.tests.factories import UserFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("_hosts")]

INICIO = date(2026, 9, 14)


@pytest.fixture
def _hosts(settings):
    settings.ALLOWED_HOSTS = ["*"]
    settings.APPS_CANDADO = False


def _grupo(nombre, profesor=None):
    asignatura, _ = Subject.objects.get_or_create(name="Música", defaults={"code": "MUS"})
    grupo = Group.objects.create(name=nombre, subject=asignatura, academic_year="2026-2027")
    if profesor:
        grupo.teachers.add(profesor)
    return grupo


def _matricular(grupo, n, prefijo="ALUMNO"):
    # Correo propio para cada uno: la fábrica hace get_or_create por correo, y si
    # Faker repite uno devuelve el mismo usuario y la matrícula sale duplicada.
    lista = [
        UserFactory(name=f"{prefijo} {i:02d} APELLIDO", email=f"{prefijo.lower()}-{grupo.pk}-{i}@example.test")
        for i in range(n)
    ]
    for a in lista:
        Enrollment.objects.create(user=a, group=grupo)
    return lista


@pytest.fixture
def profesor():
    return UserFactory(name="Profe")


@pytest.fixture
def grupo(profesor):
    return _grupo("1-G-BIL", profesor)


@pytest.fixture
def treinta(grupo):
    return _matricular(grupo, 30)


@pytest.fixture
def banda(grupo, treinta, profesor):
    return bandas.crear(grupo, autor=profesor, hoy=INICIO)


@pytest.fixture
def grupo4(profesor):
    return _grupo("4AG", profesor)


@pytest.fixture
def siete(grupo4):
    return _matricular(grupo4, 7, prefijo="CUARTO")


@pytest.fixture
def banda4(grupo4, siete, profesor):
    return bandas.crear(grupo4, autor=profesor, hoy=INICIO)


def _sesion(grupo, profesor, dia, aula="musica", cerrada=True):
    s = ClassSession.objects.create(teacher=profesor, group=grupo, date=INICIO + timedelta(days=dia), title=f"Día {dia}")
    PaseDeLista.objects.create(session=s, aula=aula)
    if cerrada:
        s.closed_at = timezone.now()
        s.save(update_fields=["closed_at"])
    return s


def _con_cancion(banda, turno, titulo):
    """Da al turno una canción nueva (una página) y devuelve la página."""
    pagina = _pagina(titulo)
    bandas.poner_cancion(banda, turno, pagina.pk)
    banda.refresh_from_db()
    return pagina


CHORDPRO = "{start_of_verse}\n[G]I found a [Em]love, for [C]me\n{end_of_verse}"


def _indice(titulo):
    from wagtail.models import Site

    from musica.models import MusicLibraryIndexPage

    indice = MusicLibraryIndexPage(title=titulo, slug=slugify(titulo))
    Site.objects.get(is_default_site=True).root_page.add_child(instance=indice)
    indice.save_revision().publish()
    return indice


def _recurso(indice, titulo, chordpro=CHORDPRO):
    """Una canción de verdad, con su letra y acordes."""
    from musica.models import RecursoPage

    pagina = RecursoPage(
        title=titulo, slug=slugify(titulo), date="2026-10-04", intro="x", body="<p>Cuerpo.</p>", chordpro=chordpro,
    )
    indice.add_child(instance=pagina)
    pagina.save_revision().publish()
    return pagina


def _clave(turno, alumno):
    for c, a in zip(turno["plazas"], turno["alumnos"]):
        if a == alumno:
            return c
    return None


# === C615 — puestos y valores por defecto ===


@pytest.mark.parametrize("nombre", ["1-G-BIL", "3-EG", "3 ESO T"])
def test_1_y_3_nacen_en_rotacion_con_seis_puestos(profesor, nombre):
    g = _grupo(nombre, profesor)
    b = bandas.crear(g, hoy=INICIO)
    assert b.modo == BandaDeGrupo.ROTACION
    assert b.puestos == ["bateria", "ukebajo", "teclado", "electrica", "guitalele", "espanola"]
    assert b.turnos == 16 and b.sesiones_por_turno == 2
    assert len(b.plan["turnos"]) == 16
    assert all(t["alumnos"] == [None] * 6 for t in b.plan["turnos"])


def test_4_nace_en_intercambio_con_siete_plazas(banda4):
    assert banda4.modo == BandaDeGrupo.INTERCAMBIO
    assert banda4.puestos == ["bateria", "bajo", "teclado", "teclado", "electrica", "espanola", "voz"]
    assert banda4.turnos == 15
    assert bandas.etiquetas_de_plazas(banda4.puestos)[2:4] == ["Teclado 1", "Teclado 2"]


def test_cada_puesto_dice_sus_filas_y_si_es_portatil():
    assert bandas.PUESTOS["bateria"].filas == ("SH", "CA", "BO")
    assert bandas.PUESTOS["ukebajo"].filas == ("BA",) and bandas.PUESTOS["ukebajo"].portatil
    assert not bandas.PUESTOS["teclado"].portatil
    assert {"ukebajo", "guitalele", "espanola", "cajon"} == {c for c, p in bandas.PUESTOS.items() if p.portatil}


# === C616 — la rotación es justa, de forma universal ===


def _comprobar_rotacion(plan, ids):
    turnos = plan["turnos"]
    total = dict.fromkeys(ids, 0)
    primeros = {a: [] for a in ids}
    for n, t in enumerate(turnos, start=1):
        dentro = [a for a in t["alumnos"] if a is not None]
        assert len(dentro) == len(t["plazas"]), f"turno {n} con huecos"
        assert len(set(dentro)) == len(dentro), f"turno {n}: alguien con dos plazas"
        fuera = [a for a in ids if a not in dentro]
        # Nadie repite banda hasta que todos han pasado: el más rodado de los
        # que entran no lleva más turnos que el menos rodado de los que no.
        assert max(total[a] for a in dentro) <= min(total[a] for a in fuera), f"turno {n}"
        if n > 1:
            for a in dentro:
                assert _clave(t, a) is None or _clave(t, a) != _clave(turnos[n - 2], a), f"turno {n}: repite seguido"
        for a in dentro:
            total[a] += 1
            primeros[a].append(_clave(t, a))
    assert max(total.values()) - min(total.values()) <= 1
    return primeros


def test_400_generaciones_de_rotacion_son_justas(banda, treinta):
    ids = [a.pk for a in treinta]
    distintos_en_los_tres_primeros = 0
    for semilla in range(400):
        plan = bandas.planificar(banda, azar=random.Random(semilla))
        primeros = _comprobar_rotacion(plan, ids)
        distintos_en_los_tres_primeros += sum(1 for v in primeros.values() if len(set(v[:3])) == 3)
    # Cada alumno pasa tres veces como mínimo, y cada vez con un instrumento nuevo.
    assert distintos_en_los_tres_primeros == 400 * 30


def test_la_rotacion_con_semilla_es_reproducible(banda):
    a = bandas.planificar(banda, azar=random.Random(7))
    b = bandas.planificar(banda, azar=random.Random(7))
    assert a == b


def test_un_bloqueo_se_respeta(banda, treinta):
    banda.alumnos = {str(treinta[0].pk): {"anillo": "rota", "puestos": [], "no": ["bateria"]}}
    banda.save()
    for semilla in range(50):
        plan = bandas.planificar(banda, azar=random.Random(semilla))
        assert all(_clave(t, treinta[0].pk) != "bateria" for t in plan["turnos"])


# === C617 y C879 — generar respeta lo fijado y lo tocado ===


def test_lo_fijado_no_se_mueve(banda, treinta, profesor):
    bandas.poner(banda, 1, 0, treinta[5].pk, autor=profesor)
    bandas.poner(banda, 5, 2, treinta[9].pk, autor=profesor)
    for semilla in range(20):
        bandas.generar(banda, autor=profesor, azar=random.Random(semilla))
        banda.refresh_from_db()
        t1, t5 = banda.plan["turnos"][0], banda.plan["turnos"][4]
        assert t1["alumnos"][0] == treinta[5].pk and 0 in t1["fijadas"]
        assert t5["alumnos"][2] == treinta[9].pk and 2 in t5["fijadas"]


def test_generar_no_mueve_los_turnos_tocados(banda, grupo, profesor):
    """Tocado: uno de antes de ir por canciones, o uno cuya canción ha salido en
    una sesión de hoy o anterior. Una canción preparada para otro día no protege."""
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    banda.refresh_from_db()
    banda.turnos_previos = 1
    banda.save(update_fields=["turnos_previos"])
    sonada, por_venir = _con_cancion(banda, 3, "Sonada"), _con_cancion(banda, 5, "Por venir")
    _item(_sesion(grupo, profesor, 0), grupo, sonada)
    manana = ClassSession.objects.create(
        teacher=profesor, group=grupo, date=timezone.localdate() + timedelta(days=1), title="Mañana"
    )
    _item(manana, grupo, por_venir)
    assert bandas.tocados(banda) == {1, 3}
    antes = [dict(x) for x in banda.plan["turnos"]]
    bandas.generar(banda, autor=profesor, azar=random.Random(99))
    banda.refresh_from_db()
    despues = banda.plan["turnos"]
    assert despues[0] == antes[0] and despues[2] == antes[2]
    otros = [i for i in range(16) if i not in (0, 2)]
    assert [despues[i]["alumnos"] for i in otros] != [antes[i]["alumnos"] for i in otros]
    assert despues[4]["cancion"]["titulo"] == "Por venir"  # se rehace, pero conserva su canción
    assert "sin mover los turnos 1, 3" in banda.versiones.first().motivo


def test_un_turno_tocado_se_cambia_a_mano_y_generar_lo_respeta(banda, grupo, profesor, treinta):
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    banda.refresh_from_db()
    banda.turnos_previos = 2
    banda.save(update_fields=["turnos_previos"])
    nuevo = next(a.pk for a in treinta if a.pk not in banda.plan["turnos"][0]["alumnos"])
    bandas.poner(banda, 1, 0, nuevo, autor=profesor)
    banda.refresh_from_db()
    assert banda.plan["turnos"][0]["alumnos"][0] == nuevo
    t1 = dict(banda.plan["turnos"][0])
    bandas.generar(banda, autor=profesor, azar=random.Random(2))
    banda.refresh_from_db()
    assert banda.plan["turnos"][0] == t1


def test_una_baja_sale_de_los_turnos_sin_tocar_y_no_de_los_tocados(banda, grupo, profesor):
    bandas.generar(banda, autor=profesor, azar=random.Random(3))
    banda.refresh_from_db()
    banda.turnos_previos = 1  # el turno 1 ya se tocó
    banda.save(update_fields=["turnos_previos"])
    t1 = banda.plan["turnos"][0]["alumnos"]
    baja = t1[0]
    Enrollment.objects.filter(user_id=baja, group=grupo).update(is_active=False)
    bandas.generar(banda, autor=profesor, azar=random.Random(4))
    banda.refresh_from_db()
    assert banda.plan["turnos"][0]["alumnos"][0] == baja
    assert all(baja not in t["alumnos"] for t in banda.plan["turnos"][1:])


def test_generar_deja_version_y_se_deshace(banda, profesor):
    bandas.generar(banda, autor=profesor, azar=random.Random(5))
    banda.refresh_from_db()
    assert banda.versiones.first().origen == BandaVersion.GENERAR
    vacia = banda.versiones.get(origen=BandaVersion.CONFIGURAR)
    bandas.restaurar(vacia, autor=profesor)
    banda.refresh_from_db()
    assert all(a is None for t in banda.plan["turnos"] for a in t["alumnos"])


# === C618 — la regla de intercambio (4º) ===


def test_200_cursos_de_intercambio_cambian_dos_y_el_mejor_cambio(banda4, siete):
    ids = {a.pk for a in siete}
    for semilla in range(200):
        plan = bandas.planificar(banda4, azar=random.Random(semilla))
        turnos = plan["turnos"]
        for n, t in enumerate(turnos, start=1):
            assert set(t["alumnos"]) == ids, f"turno {n}: alguien sin plaza"
            if n == 1:
                continue
            previo = turnos[n - 2]
            distintas = [i for i in range(7) if t["alumnos"][i] != previo["alumnos"][i]]
            assert len(distintas) == 2, f"semilla {semilla}, turno {n}: {distintas}"
            i, j = distintas
            assert t["plazas"][i] != t["plazas"][j]
            # El cambio elegido es el de más ganancia de todos los posibles.
            historial = bandas.Historial.hasta(plan, n)
            elegido = bandas.mejor_intercambio(previo["plazas"], previo["alumnos"], historial, azar=random.Random(0))

            def ganancia(a, b):
                h = historial.veces
                x, y = previo["alumnos"][a], previo["alumnos"][b]
                return int(previo["plazas"][b] not in h.get(x, {})) + int(previo["plazas"][a] not in h.get(y, {}))

            assert ganancia(i, j) == elegido[2]
            assert elegido[2] == max(
                ganancia(a, b) for a in range(7) for b in range(a + 1, 7) if previo["plazas"][a] != previo["plazas"][b]
            )


# === C877 — la B enseña el turno de la canción en pantalla ===


def test_la_b_ensena_el_turno_de_la_cancion_en_pantalla(banda, grupo, profesor):
    """El turno no avanza con las sesiones: va con la canción. Para repartos de
    canciones al azar y cualquier número de sesiones cerradas entre medias, la
    canción del turno k enseña el turno k."""
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    banda.refresh_from_db()
    paginas = [_pagina(f"Cancion {i}") for i in range(6)]
    azar = random.Random(0)
    dia = 0
    for vuelta in range(20):
        turnos = azar.sample(range(1, 17), len(paginas))
        for pagina, n in zip(paginas, turnos):
            bandas.poner_cancion(banda, n, pagina.pk, autor=profesor)
        banda.refresh_from_db()
        for _ in range(azar.randint(0, 4)):
            _sesion(grupo, profesor, dia, aula=azar.choice(["musica", "referencia"]))
            dia += 1
        hoy = _sesion(grupo, profesor, dia, cerrada=False)
        dia += 1
        for pagina, n in zip(paginas, turnos):
            d = bandas.banda_de_hoy(hoy, _item(hoy, grupo, pagina))
            assert (d["turno"], d["cancion"]) == (n, pagina.title), vuelta
            assert [f["titular"] for f in d["filas"]] == banda.plan["turnos"][n - 1]["alumnos"], vuelta


def test_la_letra_sin_pagina_de_origen_lleva_a_la_banda_de_su_cancion(banda, grupo, profesor):
    cancion = _recurso(_indice("Biblioteca"), "Perfect")
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    bandas.poner_cancion(banda, 4, cancion.pk)
    banda.refresh_from_db()
    hoy = _sesion(grupo, profesor, 0, cerrada=False)
    letra = _item(hoy, grupo, objeto=cancion.obtener_letra_con_acordes())
    assert letra.source_page_id is None
    assert bandas.banda_de_hoy(hoy, letra)["turno"] == 4
    # Y la canción cuenta como sonada: su turno ya no se regenera.
    assert bandas.tocados(banda) == {4}


# === C876 — una canción por turno y un turno por canción ===


def test_poner_una_cancion_en_otro_turno_la_quita_del_anterior(banda):
    zombie = _pagina("Zombie")
    assert bandas.poner_cancion(banda, 3, zombie.pk) is None
    assert bandas.poner_cancion(banda, 7, zombie.pk) == 3
    banda.refresh_from_db()
    con = [n for n, x in enumerate(banda.plan["turnos"], start=1) if x.get("cancion")]
    assert con == [7] and banda.plan["turnos"][6]["cancion"] == {"clave": f"p{zombie.pk}", "titulo": "Zombie"}
    bandas.poner_cancion(banda, 7, None)
    banda.refresh_from_db()
    assert not any(x.get("cancion") for x in banda.plan["turnos"])
    with pytest.raises(ValidationError):
        bandas.poner_cancion(banda, 99, zombie.pk)
    with pytest.raises(ValidationError):
        bandas.poner_cancion(banda, 2, 999999)


def test_validar_no_admite_una_cancion_en_dos_turnos_ni_una_clave_rara(banda):
    def con(*canciones):
        plan = json.loads(json.dumps(banda.plan))
        for n, cancion in canciones:
            plan["turnos"][n]["cancion"] = cancion
        return plan

    with pytest.raises(ValidationError):
        bandas.validar(con((0, {"clave": "p5", "titulo": "A"}), (1, {"clave": "p5", "titulo": "A"})), banda)
    for mala in ({"clave": "m3-4"}, {"clave": 5}, "p5", {"titulo": "sin clave"}, {"clave": "p0"}, {"clave": "p5 "}):
        with pytest.raises(ValidationError):
            bandas.validar(con((0, mala)), banda)
    limpio = bandas.validar(con((0, {"clave": "p5", "titulo": "A", "otra": 1})), banda)
    assert limpio["turnos"][0]["cancion"] == {"clave": "p5", "titulo": "A"}
    assert "cancion" not in limpio["turnos"][1]


def test_la_cancion_de_un_turno_se_pone_desde_la_rejilla(client, profesor, grupo, banda):
    zombie = _pagina("Zombie")
    client.force_login(profesor)
    url = reverse("clases:banda_cancion", args=[grupo.pk])
    assert client.post(url, {"turno": 3, "cancion": f"p{zombie.pk}"}).status_code == 302
    banda.refresh_from_db()
    assert banda.plan["turnos"][2]["cancion"] == {"clave": f"p{zombie.pk}", "titulo": "Zombie"}
    r = client.post(url, {"turno": 7, "cancion": f"p{zombie.pk}"}, follow=True)
    assert "Era la del turno 3" in r.content.decode()
    banda.refresh_from_db()
    assert "cancion" not in banda.plan["turnos"][2] and banda.plan["turnos"][6]["cancion"]["clave"] == f"p{zombie.pk}"
    client.post(url, {"turno": 7, "cancion": ""})
    banda.refresh_from_db()
    assert not any(x.get("cancion") for x in banda.plan["turnos"])
    for raro in (
        {"turno": 99, "cancion": f"p{zombie.pk}"},
        {"turno": 2, "cancion": "p999999"},
        {"turno": 2, "cancion": "zombie"},
        {"turno": "x", "cancion": f"p{zombie.pk}"},
    ):
        assert client.post(url, raro).status_code == 302
    banda.refresh_from_db()
    assert not any(x.get("cancion") for x in banda.plan["turnos"])
    otro = UserFactory()
    client.force_login(otro)
    assert client.post(url, {"turno": 2, "cancion": f"p{zombie.pk}"}).status_code in (302, 404)
    banda.refresh_from_db()
    assert not any(x.get("cancion") for x in banda.plan["turnos"])


def test_las_canciones_del_grupo_son_las_de_sus_libros_y_sus_sesiones(banda, grupo, profesor):
    from clases.models import GroupBook

    libro = _indice("Libro de canciones")
    con_letra, _sin_letra = _recurso(libro, "Con letra"), _recurso(libro, "Sin letra", chordpro="")
    GroupBook.objects.create(group=grupo, libro=libro, seccion="cancion")
    suelta = _recurso(_indice("Suelta"), "De una sesion")
    hoy = _sesion(grupo, profesor, 0, cerrada=False)
    _item(hoy, grupo, suelta)
    _item(hoy, grupo, con_letra)  # en libro y en sesión: una sola vez
    assert bandas.canciones_del_grupo(grupo) == [
        (f"p{con_letra.pk}", "Con letra"),
        (f"p{suelta.pk}", "De una sesion"),
    ]


# === C620 — la rejilla del curso ===


def test_la_rejilla_sin_banda_ofrece_crearla(client, profesor, grupo, treinta):
    client.force_login(profesor)
    r = client.get(reverse("clases:banda_rejilla", args=[grupo.pk]))
    assert r.status_code == 200
    assert b'id="crear-banda"' in r.content
    assert b"{#" not in r.content
    r = client.post(reverse("clases:banda_crear", args=[grupo.pk]))
    assert r.status_code == 302
    assert BandaDeGrupo.objects.filter(group=grupo).exists()


def test_la_rejilla_pinta_los_turnos_con_su_cancion(client, profesor, grupo, banda):
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    banda.turnos_previos = 1
    banda.save(update_fields=["turnos_previos"])
    _con_cancion(banda, 2, "Zombie")
    client.force_login(profesor)
    html = client.get(reverse("clases:banda_rejilla", args=[grupo.pk])).content.decode()
    assert "{#" not in html
    assert html.count('class="casilla') == 16 * 6
    assert html.count('name="cancion"') == 16
    assert reverse("clases:banda_cancion", args=[grupo.pk]) in html
    assert "Zombie" in html and "tocado</span>" in html
    assert 'id="turno-16"' in html
    for viejo in ("T1 · ahora", "Adelantar", 'name="sesiones_por_turno"', 'name="cuenta"', 'name="empieza"', "Turno ya jugado"):
        assert viejo not in html, viejo


def test_la_rejilla_cerrada_a_otro_profesor_y_al_alumnado(client, grupo, banda, treinta):
    otro = UserFactory()
    _grupo("3-EG", otro)
    client.force_login(otro)
    assert client.get(reverse("clases:banda_rejilla", args=[grupo.pk])).status_code == 404
    assert client.post(reverse("clases:banda_generar", args=[grupo.pk])).status_code == 404
    client.force_login(treinta[0])
    assert client.get(reverse("clases:banda_rejilla", args=[grupo.pk])).status_code == 302


def test_cambiar_una_casilla_la_fija_e_intercambia(client, profesor, grupo, banda):
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    banda.refresh_from_db()
    t3 = banda.plan["turnos"][2]["alumnos"]
    client.force_login(profesor)
    url = reverse("clases:banda_casilla", args=[grupo.pk])
    client.post(url, {"turno": 3, "plaza": 0, "alumno": t3[4]})
    banda.refresh_from_db()
    nuevo = banda.plan["turnos"][2]
    assert nuevo["alumnos"][0] == t3[4] and nuevo["alumnos"][4] == t3[0]
    assert {0, 4} <= set(nuevo["fijadas"])
    client.post(url, {"turno": 3, "plaza": 0, "accion": "soltar"})
    banda.refresh_from_db()
    assert 0 not in banda.plan["turnos"][2]["fijadas"]
    client.post(url, {"turno": 3, "plaza": 1, "alumno": ""})
    banda.refresh_from_db()
    assert banda.plan["turnos"][2]["alumnos"][1] is None
    assert banda.versiones.first().origen == BandaVersion.CASILLA


def test_un_turno_tocado_se_puede_cambiar_desde_la_rejilla(client, profesor, grupo, banda, treinta):
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    banda.turnos_previos = 1
    banda.save(update_fields=["turnos_previos"])
    banda.refresh_from_db()
    nuevo = next(a.pk for a in treinta if a.pk not in banda.plan["turnos"][0]["alumnos"])
    client.force_login(profesor)
    client.post(reverse("clases:banda_casilla", args=[grupo.pk]), {"turno": 1, "plaza": 0, "alumno": nuevo})
    banda.refresh_from_db()
    assert banda.plan["turnos"][0]["alumnos"][0] == nuevo


def test_configurar_cambia_las_plazas_de_lo_que_viene(client, profesor, grupo, banda):
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    _con_cancion(banda, 2, "Zombie")
    client.force_login(profesor)
    datos = {
        "modo": "rotacion", "turnos": 12, "plazas_bateria": 1, "plazas_ukebajo": 1, "plazas_teclado": 2,
        "plazas_electrica": 1, "plazas_espanola": 1,
    }
    r = client.post(reverse("clases:banda_configurar", args=[grupo.pk]), datos)
    assert r.status_code == 302
    banda.refresh_from_db()
    assert banda.turnos == 12 and len(banda.plan["turnos"]) == 12
    assert banda.plan["turnos"][0]["plazas"] == ["bateria", "ukebajo", "teclado", "teclado", "electrica", "espanola"]
    assert all(a is not None for a in banda.plan["turnos"][0]["alumnos"])  # se regeneró
    assert banda.plan["turnos"][1]["cancion"]["titulo"] == "Zombie"  # y la canción sigue en su turno
    assert banda.versiones.first().origen == BandaVersion.CONFIGURAR


def test_el_curso_no_puede_dejar_fuera_turnos_tocados_ni_con_cancion(banda, grupo, profesor):
    banda.turnos_previos = 3
    banda.save(update_fields=["turnos_previos"])
    with pytest.raises(ValidationError):
        bandas.configurar(banda, modo=banda.modo, puestos=banda.puestos, turnos=2)
    _con_cancion(banda, 8, "Zombie")
    with pytest.raises(ValidationError):
        bandas.configurar(banda, modo=banda.modo, puestos=banda.puestos, turnos=6)
    bandas.configurar(banda, modo=banda.modo, puestos=banda.puestos, turnos=8)
    banda.refresh_from_db()
    assert banda.turnos == 8 and banda.plan["turnos"][7]["cancion"]["titulo"] == "Zombie"


# === C621 — la hoja para la pared ===


def test_la_hoja_trae_reglas_tabla_y_la_lista_de_cada_uno(client, profesor, grupo, banda, treinta):
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    _con_cancion(banda, 1, "Zombie")
    client.force_login(profesor)
    r = client.get(reverse("clases:banda_hoja", args=[grupo.pk]))
    html = r.content.decode()
    assert r.status_code == 200
    assert "{#" not in html
    assert "Todos pasáis por la banda antes de que nadie repita" in html
    assert "size: A4 landscape" in html
    assert html.count("<tr>") == 1 + 16
    for a in treinta:
        assert bandas.nombre_de(a) in html
    assert "Tus turnos" in html
    assert "<small>Zombie</small>" in html and "Cada turno es una canción" in html
    assert "sesiones" not in html and "último día del turno" not in html


def test_la_hoja_de_4_dice_las_reglas_del_intercambio(client, profesor, grupo4, banda4):
    bandas.generar(banda4, autor=profesor, azar=random.Random(1))
    client.force_login(profesor)
    html = client.get(reverse("clases:banda_hoja", args=[grupo4.pk])).content.decode()
    assert "dos os cambiáis el instrumento" in html
    assert "Teclado 2" in html


# === C622 — la banda de hoy en la clase ===


def _hoy(client, sesion):
    return client.get(reverse("clases:banda_hoy", args=[sesion.pk])).json()


def test_sin_banda_lo_dice(client, profesor, grupo, treinta):
    s = _sesion(grupo, profesor, 0, cerrada=False)
    client.force_login(profesor)
    d = _hoy(client, s)
    assert d["hay_banda"] is False
    assert d["url_rejilla"] == reverse("clases:banda_rejilla", args=[grupo.pk])


def test_la_banda_de_hoy_dice_quien_toca_y_quien_ayuda(client, profesor, grupo, banda):
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    banda.refresh_from_db()
    pagina = _con_cancion(banda, 2, "Zombie")
    hoy = _sesion(grupo, profesor, 7, cerrada=False)
    item = _item(hoy, grupo, pagina)
    client.force_login(profesor)
    d = client.get(reverse("clases:banda_hoy", args=[hoy.pk]), {"item": item.pk}).json()
    assert (d["turno"], d["cancion"], d["sin_turno"]) == (2, "Zombie", False)
    t1, t2 = banda.plan["turnos"][0], banda.plan["turnos"][1]
    assert [f["titular"] for f in d["filas"]] == t2["alumnos"]
    assert [f["ayuda"] for f in d["filas"]] == t1["alumnos"]
    for viejo in ("relevo", "sesion", "cuenta", "fuera_del_plan"):
        assert viejo not in d


def test_sin_cancion_o_sin_turno_la_b_lo_dice_y_todos_van_a_las_columnas(client, profesor, grupo, banda, treinta):
    """C878: sin banda que enseñar, nadie toca, así que todos los presentes van a ukelele, xilófono o coros."""
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    hoy = _sesion(grupo, profesor, 0, cerrada=False)
    sin_turno = _item(hoy, grupo, _pagina("Sin turno"))
    suelto = _item(hoy, grupo)  # sin página: no es una canción
    _falta(hoy, treinta[0].pk)
    client.force_login(profesor)
    url = reverse("clases:banda_hoy", args=[hoy.pk])
    for item, cancion in ((sin_turno, "Sin turno"), (suelto, None), (None, None)):
        d = client.get(url, {"item": item.pk} if item else {}).json()
        assert (d["sin_turno"], d["turno"], d["filas"], d["cancion"]) == (True, None, [], cancion)
        assert sorted(a for c in _columnas(d).values() for a in c) == sorted(a.pk for a in treinta[1:])
    r = client.post(
        reverse("clases:banda_hoy_cambio", args=[hoy.pk]),
        json.dumps({"plaza": 0, "alumno": treinta[1].pk, "item": sin_turno.pk}), content_type="application/json",
    )
    assert r.status_code == 422 and not CambioDeHoy.objects.exists()


def test_el_panel_ya_no_habla_de_relevos_ni_sesiones():
    from pathlib import Path

    js = (Path(bandas.__file__).parent / "static" / "clases" / "banda_hoy.js").read_text()
    for viejo in ("relevo", "sesiones_por_turno", "fuera_del_plan", "entra_nombre"):
        assert viejo not in js, viejo
    assert "sin_turno" in js


def test_la_clase_trae_el_panel_y_la_tecla_b(client, profesor, grupo, banda):
    hoy = _sesion(grupo, profesor, 0, cerrada=False)
    client.force_login(profesor)
    html = client.get(reverse("clases:class_session_present", args=[hoy.pk])).content.decode()
    assert 'id="panel-banda"' in html and 'id="fab-banda"' in html
    assert "clases/banda_hoy.js" in html
    assert "e.key === 'b'" in html
    assert "{#" not in html


def test_sin_banda_la_clase_no_trae_el_boton(client, profesor, grupo, treinta):
    hoy = _sesion(grupo, profesor, 0, cerrada=False)
    client.force_login(profesor)
    html = client.get(reverse("clases:class_session_present", args=[hoy.pk])).content.decode()
    assert 'id="fab-banda"' not in html
    assert 'id="panel-banda"' in html  # la B lo abre y dice que no hay banda


def test_el_alumnado_no_ve_la_banda_del_profesor(client, profesor, grupo, banda, treinta):
    hoy = _sesion(grupo, profesor, 0, cerrada=False)
    client.force_login(treinta[0])
    html = client.get(reverse("clases:class_session_present", args=[hoy.pk])).content.decode()
    assert 'id="panel-banda"' not in html
    assert client.get(reverse("clases:banda_hoy", args=[hoy.pk])).status_code == 302


# === C623 — ausencias y sustitutos ===


def _falta(sesion, alumno_id):
    Asistencia.objects.create(session=sesion, alumno_id=alumno_id, estado=Asistencia.FALTA)


def _sesion_del_turno_2(banda, grupo, profesor):
    """Una clase abierta con la canción del turno 2 en pantalla: (sesión, elemento)."""
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    banda.refresh_from_db()
    pagina = _con_cancion(banda, 2, "Levitating")
    hoy = _sesion(grupo, profesor, 7, cerrada=False)
    return hoy, _item(hoy, grupo, pagina)


def test_el_sustituto_es_quien_tuvo_el_puesto_el_turno_anterior(banda, grupo, profesor):
    hoy, item = _sesion_del_turno_2(banda, grupo, profesor)
    t1, t2 = banda.plan["turnos"][0], banda.plan["turnos"][1]
    _falta(hoy, t2["alumnos"][0])
    d = bandas.banda_de_hoy(hoy, item)
    assert d["filas"][0]["falta"] is True
    assert d["filas"][0]["propuesto"] == t1["alumnos"][0]


def test_si_el_anterior_tambien_falta_entra_el_que_menos_banda_lleva(banda, grupo, profesor):
    hoy, item = _sesion_del_turno_2(banda, grupo, profesor)
    t1, t2 = banda.plan["turnos"][0], banda.plan["turnos"][1]
    _falta(hoy, t2["alumnos"][0])
    _falta(hoy, t1["alumnos"][0])
    d = bandas.banda_de_hoy(hoy, item)
    propuesto = d["filas"][0]["propuesto"]
    en_banda = {a for t in (t1, t2) for a in t["alumnos"]}
    assert propuesto is not None and propuesto not in en_banda  # nunca ha estado: cero turnos


def test_400_sorteos_nunca_proponen_a_un_ausente_ni_a_quien_ya_toca(banda, grupo, profesor, treinta):
    hoy, item = _sesion_del_turno_2(banda, grupo, profesor)
    ids = [a.pk for a in treinta]
    azar = random.Random(0)
    for _ in range(400):
        Asistencia.objects.filter(session=hoy).delete()
        faltan = set(azar.sample(ids, azar.randint(0, 20)))
        Asistencia.objects.bulk_create(
            [Asistencia(session=hoy, alumno_id=a, estado=Asistencia.FALTA) for a in faltan]
        )
        d = bandas.banda_de_hoy(hoy, item)
        tocan = {f["titular"] for f in d["filas"] if f["titular"] and not f["falta"]}
        propuestos = [f["propuesto"] for f in d["filas"] if f["propuesto"] is not None]
        assert not set(propuestos) & faltan
        assert not set(propuestos) & tocan
        assert len(propuestos) == len(set(propuestos))
        assert all(f["propuesto"] is None for f in d["filas"] if not f["falta"] and f["titular"])


def test_en_intercambio_lo_cubre_el_profesor(banda4, grupo4, profesor):
    bandas.generar(banda4, autor=profesor, azar=random.Random(1))
    banda4.refresh_from_db()
    pagina = _con_cancion(banda4, 1, "Cuarto")
    hoy = _sesion(grupo4, profesor, 0, cerrada=False)
    _falta(hoy, banda4.plan["turnos"][0]["alumnos"][1])
    fila = bandas.banda_de_hoy(hoy, _item(hoy, grupo4, pagina))["filas"][1]
    assert fila["lo_cubre_el_profesor"] is True and fila["propuesto"] is None


def test_aceptar_y_deshacer_el_sustituto(client, banda, grupo, profesor):
    hoy, item = _sesion_del_turno_2(banda, grupo, profesor)
    t2 = banda.plan["turnos"][1]
    _falta(hoy, t2["alumnos"][0])
    propuesto = bandas.banda_de_hoy(hoy, item)["filas"][0]["propuesto"]
    client.force_login(profesor)
    url = reverse("clases:banda_hoy_cambio", args=[hoy.pk])
    r = client.post(url, json.dumps({"plaza": 0, "alumno": propuesto, "item": item.pk}), content_type="application/json")
    assert r.status_code == 200, r.content
    assert r.json()["filas"][0]["cambio"] == propuesto
    cambio = CambioDeHoy.objects.get(session=hoy)
    assert (cambio.alumno_id, cambio.turno) == (propuesto, 2)
    r = client.post(url, json.dumps({"plaza": 0, "alumno": None, "item": item.pk}), content_type="application/json")
    assert r.json()["filas"][0]["cambio"] is None
    assert not CambioDeHoy.objects.filter(session=hoy).exists()


def test_no_se_pone_a_un_ausente_ni_a_quien_ya_toca(client, banda, grupo, profesor):
    hoy, item = _sesion_del_turno_2(banda, grupo, profesor)
    t2 = banda.plan["turnos"][1]
    ausente = next(a.pk for a in bandas.alumnado(grupo) if a.pk not in t2["alumnos"])
    _falta(hoy, ausente)
    client.force_login(profesor)
    url = reverse("clases:banda_hoy_cambio", args=[hoy.pk])
    r = client.post(url, json.dumps({"plaza": 0, "alumno": ausente, "item": item.pk}), content_type="application/json")
    assert r.status_code == 422
    r = client.post(url, json.dumps({"plaza": 0, "alumno": t2["alumnos"][1], "item": item.pk}), content_type="application/json")
    assert r.status_code == 422
    assert not CambioDeHoy.objects.exists()


# =============================================================================
# Fase 98 — tres anillos: fijos, rotantes y fuera (C652 a C658)
# =============================================================================


def _anillos(banda, **por_alumno):
    """`_anillos(banda, fijo={id: [...]}, fuera=[ids], no={id: [...]})` guarda `alumnos` sin pasar por la vista."""
    alumnos = {}
    for a, puestos in por_alumno.get("fijo", {}).items():
        alumnos[str(a)] = {"anillo": "fijo", "puestos": list(puestos), "no": []}
    for a in por_alumno.get("fuera", []):
        alumnos[str(a)] = {"anillo": "fuera", "puestos": [], "no": []}
    for a, puestos in por_alumno.get("no", {}).items():
        alumnos[str(a)] = {"anillo": "rota", "puestos": [], "no": list(puestos)}
    banda.alumnos = alumnos
    banda.save(update_fields=["alumnos"])
    return banda


def _claves_de(plan, alumno):
    return [_clave(t, alumno) for t in plan["turnos"]]


# === C652 — el campo y la migración ===


def test_el_modelo_tiene_alumnos_y_no_bloqueos(banda):
    assert banda.alumnos == {}
    assert not hasattr(banda, "bloqueos")


def test_la_migracion_copia_los_bloqueos_a_los_vetos():
    """`copiar_bloqueos` de la 0030 sobre bandas de mentira: solo ids numéricos con vetos, y guarda `alumnos`."""
    from importlib import import_module

    migracion = import_module("clases.migrations.0030_anillos_de_la_banda")

    class Banda:
        def __init__(self, bloqueos):
            self.bloqueos, self.alumnos, self.guardado = bloqueos, {}, None

        def save(self, update_fields=None):
            self.guardado = update_fields

    con, sin = Banda({"12": ["bateria", "voz"], "x": ["voz"], "13": []}), Banda({})

    class Objects:
        @staticmethod
        def exclude(**kw):
            return [b for b in (con, sin) if b.bloqueos != kw["bloqueos"]]

    class Apps:
        @staticmethod
        def get_model(app, nombre):
            return type("M", (), {"objects": Objects()})

    migracion.copiar_bloqueos(Apps(), None)
    assert con.alumnos == {"12": {"anillo": "rota", "puestos": [], "no": ["bateria", "voz"]}}
    assert con.guardado == ["alumnos"]
    assert sin.alumnos == {} and sin.guardado is None


# === C653 — fijos ===


def test_dos_fijos_se_turnan_y_uno_solo_toca_siempre(banda, treinta):
    eduardo, axel, carlos = (a.pk for a in treinta[:3])
    _anillos(banda, fijo={eduardo: ["bateria"], axel: ["bateria"], carlos: ["ukebajo"]})
    for semilla in range(100):
        plan = bandas.planificar(banda, azar=random.Random(semilla))
        e, a = _claves_de(plan, eduardo), _claves_de(plan, axel)
        assert e.count("bateria") == 8 and a.count("bateria") == 8, semilla
        assert all((x == "bateria") != (y == "bateria") for x, y in zip(e, a)), semilla
        assert e[0] == "bateria" and a[1] == "bateria"  # se alternan empezando por el primero de la lista
        assert all(x != y for x, y in zip(e[:-1], e[1:]) if x == "bateria" and y == "bateria") is True
        assert _claves_de(plan, carlos) == ["ukebajo"] * 16, semilla


def test_un_fijo_con_dos_opciones_toma_la_primera_libre(banda, treinta):
    natalia, pedro = treinta[0].pk, treinta[1].pk
    _anillos(banda, fijo={natalia: ["electrica", "espanola"]})
    for semilla in range(50):
        plan = bandas.planificar(banda, azar=random.Random(semilla))
        assert _claves_de(plan, natalia) == ["electrica"] * 16
    _anillos(banda, fijo={natalia: ["electrica", "espanola"], pedro: ["electrica"]})
    for semilla in range(50):
        plan = bandas.planificar(banda, azar=random.Random(semilla))
        n, p = _claves_de(plan, natalia), _claves_de(plan, pedro)
        assert n.count("electrica") == 8 and p.count("electrica") == 8, semilla
        # El turno que no tiene la eléctrica, Natalia toca la española.
        assert all(c == "espanola" for c in n if c != "electrica"), semilla


# === C654 — el fijo que descansa rota, y los vetos siguen ===


def test_el_fijo_que_descansa_rota_como_los_demas(banda, treinta):
    eduardo, axel = treinta[0].pk, treinta[1].pk
    _anillos(banda, fijo={eduardo: ["bateria"], axel: ["bateria"]})
    rota_alguna_vez = 0
    for semilla in range(100):
        plan = bandas.planificar(banda, azar=random.Random(semilla))
        otras = [c for c in _claves_de(plan, axel) if c not in (None, "bateria")]
        rota_alguna_vez += bool(otras)
        assert "bateria" not in otras
    assert rota_alguna_vez > 0


def test_un_veto_se_respeta_junto_a_los_fijos(banda, treinta):
    eduardo, lola = treinta[0].pk, treinta[1].pk
    _anillos(banda, fijo={eduardo: ["bateria"]}, no={lola: ["teclado", "electrica"]})
    for semilla in range(50):
        plan = bandas.planificar(banda, azar=random.Random(semilla))
        assert not {"teclado", "electrica"} & set(_claves_de(plan, lola)), semilla


def test_un_fijo_vetado_en_su_puesto_no_lo_toca(banda, treinta):
    # Caso raro, pero el validador lo permite por la vía del JSON: el veto gana.
    a = treinta[0].pk
    banda.alumnos = {str(a): {"anillo": "fijo", "puestos": ["bateria"], "no": ["bateria"]}}
    banda.save()
    assert bandas.preferencias(banda)[a]["no"] == ["bateria"]
    plan = bandas.planificar(banda, azar=random.Random(1))
    assert "bateria" not in _claves_de(plan, a)


# === C655 — fuera ===


def test_los_de_fuera_no_entran_en_el_reparto(banda, grupo, profesor, treinta):
    fuera = [a.pk for a in treinta[:12]]
    _anillos(banda, fuera=fuera)
    for semilla in range(100):
        plan = bandas.planificar(banda, azar=random.Random(semilla))
        assert not set(fuera) & {a for t in plan["turnos"] for a in t["alumnos"]}, semilla
        assert all(None not in t["alumnos"] for t in plan["turnos"])  # 18 bastan para 6 plazas
    # Tampoco al rehacer un turno al que se le ha vaciado una plaza.
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    banda.refresh_from_db()
    bandas.poner(banda, 1, 3, None, autor=profesor)
    banda.refresh_from_db()
    bandas.generar(banda, autor=profesor, azar=random.Random(2))
    banda.refresh_from_db()
    assert banda.plan["turnos"][0]["alumnos"][3] not in fuera
    # A mano sí: es decisión del profesor, y generar lo respeta.
    bandas.poner(banda, 2, 0, fuera[0], autor=profesor)
    banda.refresh_from_db()
    bandas.generar(banda, autor=profesor, azar=random.Random(3))
    banda.refresh_from_db()
    assert banda.plan["turnos"][1]["alumnos"][0] == fuera[0]


def test_en_intercambio_los_de_fuera_no_cuentan_como_sin_plaza(banda4, siete, profesor):
    _anillos(banda4, fuera=[siete[0].pk])
    bandas.generar(banda4, autor=profesor, azar=random.Random(1))
    banda4.refresh_from_db()
    datos = bandas.rejilla(banda4)
    assert datos["sin_plaza_en_intercambio"] == []
    assert all(siete[0].pk not in t["alumnos"] for t in banda4.plan["turnos"])


def test_el_sustituto_prefiere_a_un_rotante_antes_que_a_uno_de_fuera(banda, grupo, profesor, treinta):
    # 24 fuera y 6 rotantes: los 6 están en la banda cada turno. Si falta uno,
    # el primer candidato libre es el de fuera; y aun así, si hay un rotante
    # presente sin plaza, va él primero.
    fuera = [a.pk for a in treinta[:23]]
    _anillos(banda, fuera=fuera)
    hoy, item = _sesion_del_turno_2(banda, grupo, profesor)
    t2 = banda.plan["turnos"][1]
    rotantes = [a.pk for a in treinta[23:]]
    libre = next(a for a in rotantes if a not in t2["alumnos"])
    titular = t2["alumnos"][0]
    _falta(hoy, titular)
    _falta(hoy, banda.plan["turnos"][0]["alumnos"][0])  # el que «ayuda» también falta
    d = bandas.banda_de_hoy(hoy, item)
    assert d["filas"][0]["propuesto"] == libre
    assert [a["fuera"] for a in d["libres"]] == sorted(a["fuera"] for a in d["libres"])
    # Si el rotante libre también falta, entra uno de fuera.
    _falta(hoy, libre)
    d = bandas.banda_de_hoy(hoy, item)
    assert d["filas"][0]["propuesto"] in fuera


# === C656 — la justicia entre rotantes se mantiene ===


def test_la_rotacion_sigue_siendo_justa_con_fijos_y_fuera(banda, treinta):
    ids = [a.pk for a in treinta]
    fijos = {ids[0]: ["bateria"], ids[1]: ["bateria"], ids[2]: ["ukebajo"]}
    fuera = ids[3:7]
    _anillos(banda, fijo=fijos, fuera=fuera)
    bolsa = [a for a in ids if a not in fuera]
    for semilla in range(100):
        plan = bandas.planificar(banda, azar=random.Random(semilla))
        total = dict.fromkeys(bolsa, 0)
        for n, t in enumerate(plan["turnos"], start=1):
            dentro = [a for a in t["alumnos"] if a is not None]
            assert len(dentro) == 6 and len(set(dentro)) == 6, f"turno {n}"
            sembrados = {i for i, (c, a) in enumerate(zip(t["plazas"], t["alumnos"])) if a in fijos and c in fijos[a]}
            por_reparto = [a for i, a in enumerate(t["alumnos"]) if i not in sembrados]
            candidatos = [a for a in bolsa if a not in {t["alumnos"][i] for i in sembrados}]
            quedan = [a for a in candidatos if a not in por_reparto]
            assert max(total[a] for a in por_reparto) <= min(total[a] for a in quedan), f"semilla {semilla}, turno {n}"
            if n > 1:
                for a in por_reparto:  # los fijos en su puesto repiten por diseño
                    assert _clave(t, a) != _clave(plan["turnos"][n - 2], a), f"turno {n}: repite seguido"
            for a in dentro:
                total[a] += 1


def test_sin_preferencias_el_plan_es_el_de_siempre(banda):
    antes = bandas.planificar(banda, azar=random.Random(7))
    banda.alumnos = {}
    banda.save()
    assert bandas.planificar(banda, azar=random.Random(7)) == antes


# === C657 — la tabla de alumnos ===


def test_la_tabla_de_alumnos_se_guarda_y_regenera(client, profesor, grupo, banda, treinta):
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    banda.refresh_from_db()
    banda.turnos_previos = 1  # el turno 1 ya se tocó: no se mueve
    banda.save(update_fields=["turnos_previos"])
    t1 = dict(banda.plan["turnos"][0])
    client.force_login(profesor)
    html = client.get(reverse("clases:banda_rejilla", args=[grupo.pk])).content.decode()
    assert 'id="tabla-alumnos"' in html and html.count('name="anillo_') == 30 * 3  # rota, fijo, no entra
    assert "{#" not in html
    eduardo, axel, natalia, lola = (a.pk for a in treinta[:4])
    datos = {f"anillo_{a.pk}": "rota" for a in treinta}
    datos.update({
        f"anillo_{eduardo}": "fijo", f"puestos_{eduardo}": ["bateria"],
        f"anillo_{axel}": "fijo", f"puestos_{axel}": ["bateria"],
        f"anillo_{natalia}": "fijo", f"puestos_{natalia}": ["espanola", "electrica"], f"orden_{natalia}": "electrica,espanola",
        f"anillo_{lola}": "fuera",
        f"anillo_{treinta[4].pk}": "veto", f"puestos_{treinta[4].pk}": ["voz", "teclado"],
    })
    r = client.post(reverse("clases:banda_alumnos", args=[grupo.pk]), datos)
    assert r.status_code == 302
    banda.refresh_from_db()
    assert banda.alumnos[str(natalia)] == {"anillo": "fijo", "puestos": ["electrica", "espanola"], "no": []}
    assert banda.alumnos[str(lola)] == {"anillo": "fuera", "puestos": [], "no": []}
    assert banda.alumnos[str(treinta[4].pk)] == {"anillo": "rota", "puestos": [], "no": ["voz", "teclado"]}
    assert str(treinta[5].pk) not in banda.alumnos  # rota sin vetos no se guarda
    assert banda.versiones.first().motivo == "Preferencias cambiadas"
    assert banda.plan["turnos"][0] == t1
    for t in banda.plan["turnos"][1:]:
        assert lola not in t["alumnos"]
        assert _clave(t, natalia) == "electrica"
        assert ("bateria" == _clave(t, eduardo)) != ("bateria" == _clave(t, axel))
    html = client.get(reverse("clases:banda_rejilla", args=[grupo.pk])).content.decode()
    assert "🔒 " + bandas.nombre_de(treinta[2]) in html
    assert "3 puestos con fijos · 1 fuera" in html  # Natalia cuenta en las dos guitarras


def test_un_fijo_sin_plaza_de_su_puesto_avisa(client, profesor, grupo, banda, treinta):
    _anillos(banda, fijo={treinta[0].pk: ["cajon"]})
    client.force_login(profesor)
    html = client.get(reverse("clases:banda_rejilla", args=[grupo.pk])).content.decode()
    assert 'id="aviso-fijos-sin-plaza"' in html and bandas.nombre_de(treinta[0]) in html
    plan = bandas.planificar(banda, azar=random.Random(1))
    assert any(c is not None for c in _claves_de(plan, treinta[0].pk))  # rota como los demás


def test_la_tabla_rechaza_lo_que_no_cuadra(client, profesor, grupo, banda, treinta):
    client.force_login(profesor)
    url = reverse("clases:banda_alumnos", args=[grupo.pk])
    r = client.post(url, {f"anillo_{treinta[0].pk}": "fijo"}, follow=True)
    assert "sin ningún puesto" in r.content.decode()
    r = client.post(url, {"anillo_999999": "fuera"}, follow=True)
    assert "no está matriculado" in r.content.decode()
    with pytest.raises(ValidationError):
        bandas.validar_alumnos({str(treinta[0].pk): {"anillo": "fijo", "puestos": ["violin"]}}, banda)


# === C658 — la hoja de la pared ===


def test_la_hoja_dice_los_fijos_y_los_de_xilofono(client, profesor, grupo, banda, treinta):
    _anillos(banda, fijo={treinta[0].pk: ["bateria"], treinta[1].pk: ["bateria"]}, fuera=[treinta[2].pk])
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    client.force_login(profesor)
    html = client.get(reverse("clases:banda_hoja", args=[grupo.pk])).content.decode()
    assert "Los que rotan pasáis todos por la banda" in html
    assert f"🥁 Batería:</b> {bandas.nombre_de(treinta[0])}, {bandas.nombre_de(treinta[1])} (se turnan)." in html
    assert f"<b>No entran en la banda:</b> {bandas.nombre_de(treinta[2])}." in html
    assert f"<b>{bandas.nombre_de(treinta[2])}</b> xilófono" in html


# -----------------------------------------------------------------------------
# Fase 117 — los que no tienen puesto: ukelele, xilófono o coros (C844 a C849)
# -----------------------------------------------------------------------------


def _pagina(titulo):
    from django.conf import settings
    from wagtail.coreutils import get_supported_content_language_variant
    from wagtail.models import Locale
    from wagtail.models import Page

    # Con las migraciones, el idioma y la raíz ya existen; sin ellas, se crean.
    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    raiz = Page.get_first_root_node() or Page.add_root(title="Raíz", slug="raiz-de-prueba")
    return raiz.add_child(instance=Page(title=titulo, slug=titulo.lower().replace(" ", "-")))


def _item(sesion, grupo, pagina=None, objeto=None):
    from django.contrib.contenttypes.models import ContentType

    objeto = objeto or grupo
    return ClassSessionItem.objects.create(
        session=sesion, content_type=ContentType.objects.get_for_model(type(objeto)), object_id=objeto.pk, source_page=pagina
    )


def _columnas(d):
    return {c["papel"]: [a["id"] for a in c["alumnos"]] for c in d["resto"]["columnas"]}


# === C844 — la preferencia de cada alumno ===


def test_sin_apuntar_el_de_fuera_prefiere_xilofono_y_el_resto_ukelele(banda, treinta):
    _anillos(banda, fuera=[treinta[0].pk], fijo={treinta[1].pk: ["bateria"]})
    prefs = bandas.preferencias(banda)
    assert prefs[treinta[0].pk]["resto"] == "xilofono"
    assert prefs[treinta[1].pk]["resto"] == "ukelele"
    assert bandas.resto_de(prefs, treinta[5].pk) == "ukelele"  # sin entrada
    alumnos = {a["id"]: a["resto"] for a in bandas.rejilla(banda)["alumnos"]}
    assert alumnos[treinta[0].pk] == "xilofono" and alumnos[treinta[5].pk] == "ukelele"


def test_la_preferencia_solo_se_guarda_si_se_sale_de_lo_que_le_tocaria(banda, treinta):
    a, b, c, d = (str(x.pk) for x in treinta[:4])
    limpias = bandas.validar_alumnos({
        a: {"anillo": "rota", "resto": "xilofono"},
        b: {"anillo": "rota", "resto": "ukelele"},
        c: {"anillo": "fuera", "resto": "ukelele"},
        d: {"anillo": "fuera", "resto": "xilofono"},
    }, banda)
    assert limpias == {
        a: {"anillo": "rota", "puestos": [], "no": [], "resto": "xilofono"},
        c: {"anillo": "fuera", "puestos": [], "no": [], "resto": "ukelele"},
        d: {"anillo": "fuera", "puestos": [], "no": []},
    }


@pytest.mark.parametrize("raro", ["coros", "violin", 7])
def test_la_preferencia_solo_puede_ser_ukelele_o_xilofono(banda, treinta, raro):
    with pytest.raises(ValidationError):
        bandas.validar_alumnos({str(treinta[0].pk): {"anillo": "rota", "resto": raro}}, banda)


def test_cambiar_solo_ukelele_o_xilofono_no_mueve_ningun_turno(client, profesor, grupo, banda, treinta):
    _anillos(banda, fijo={treinta[0].pk: ["bateria"]}, no={treinta[1].pk: ["voz"]}, fuera=[treinta[2].pk])
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    banda.refresh_from_db()
    plan, versiones = json.dumps(banda.plan), banda.versiones.count()
    client.force_login(profesor)
    datos = {f"anillo_{a.pk}": "rota" for a in treinta}
    datos.update({f"resto_{a.pk}": "xilofono" for a in treinta[10:20]})
    datos.update({
        f"anillo_{treinta[0].pk}": "fijo", f"fijo_{treinta[0].pk}": "bateria",
        f"no_{treinta[1].pk}": "voz",
        f"anillo_{treinta[2].pk}": "fuera", f"resto_{treinta[2].pk}": "ukelele",
    })
    r = client.post(reverse("clases:banda_alumnos", args=[grupo.pk]), datos, follow=True)
    assert "Los turnos no se han movido" in r.content.decode()
    banda.refresh_from_db()
    assert json.dumps(banda.plan) == plan and banda.versiones.count() == versiones
    prefs = bandas.preferencias(banda)
    assert [prefs[a.pk]["resto"] for a in treinta[10:20]] == ["xilofono"] * 10
    assert prefs[treinta[2].pk] == {"anillo": "fuera", "puestos": [], "no": [], "resto": "ukelele"}
    assert prefs[treinta[0].pk]["puestos"] == ["bateria"] and prefs[treinta[1].pk]["no"] == ["voz"]


# === C848 — el formulario nuevo de la tabla ===


def test_la_tabla_nueva_guarda_fijos_en_orden_vetos_y_preferencia(client, profesor, grupo, banda, treinta):
    client.force_login(profesor)
    html = client.get(reverse("clases:banda_rejilla", args=[grupo.pk])).content.decode()
    assert "{#" not in html
    assert html.count('name="resto_') == 30 * 2 and html.count('class="ba-fijo"') == 30
    assert "Rota, pero nunca en" not in html and "Fuera (xilófono)" not in html
    natalia, lola, pedro, ana = (a.pk for a in treinta[:4])
    datos = {f"anillo_{a.pk}": "rota" for a in treinta}
    datos.update({
        # Lo que queda en la lista que no toca se ignora: no pierde nada al volver.
        f"anillo_{natalia}": "fijo", f"fijo_{natalia}": "electrica,espanola", f"no_{natalia}": "voz",
        f"anillo_{lola}": "fuera", f"fijo_{lola}": "bateria",
        f"no_{pedro}": "voz,teclado", f"fijo_{pedro}": "bateria", f"resto_{pedro}": "xilofono",
        f"resto_{ana}": "ukelele",
    })
    r = client.post(reverse("clases:banda_alumnos", args=[grupo.pk]), datos, follow=True)
    assert "Guardado" in r.content.decode()
    banda.refresh_from_db()
    assert banda.alumnos == {
        str(natalia): {"anillo": "fijo", "puestos": ["electrica", "espanola"], "no": []},
        str(lola): {"anillo": "fuera", "puestos": [], "no": []},
        str(pedro): {"anillo": "rota", "puestos": [], "no": ["voz", "teclado"], "resto": "xilofono"},
    }
    html = r.content.decode()
    assert f'name="fijo_{natalia}" value="electrica,espanola"' in html
    assert f'name="no_{pedro}" value="voz,teclado"' in html
    assert f'name="resto_{pedro}" value="xilofono" checked' in html


# === C845 — el reparto de una canción ===


def test_el_reparto_es_de_la_cancion_y_solo_guarda_las_excepciones(banda, grupo, profesor, treinta):
    hoy = _sesion(grupo, profesor, 0, cerrada=False)
    levitating, otra = _pagina("Levitating"), _pagina("Otra canción")
    letra, video, de_otra = _item(hoy, grupo, levitating), _item(hoy, grupo, levitating, objeto=profesor), _item(hoy, grupo, otra)
    ana, luis = treinta[0].pk, treinta[1].pk
    bandas.apuntar_resto(hoy, letra, ana, "coros")
    bandas.apuntar_resto(hoy, letra, luis, "xilofono")
    fila = RepartoDeCancion.objects.get(banda=banda)
    assert (fila.clave, fila.titulo) == (f"p{levitating.pk}", "Levitating")
    assert fila.reparto == {str(ana): "coros", str(luis): "xilofono"}
    # La letra y el vídeo de la misma página comparten reparto; la otra canción, no.
    assert ana in _columnas(bandas.banda_de_hoy(hoy, video))["coros"]
    assert ana in _columnas(bandas.banda_de_hoy(hoy, de_otra))["ukelele"]
    assert ana in _columnas(bandas.banda_de_hoy(hoy))["ukelele"]  # sin canción, lo que prefiere
    # Apuntarlo en lo que ya prefiere quita la excepción; sin excepciones, no queda fila.
    bandas.apuntar_resto(hoy, video, ana, "ukelele")
    assert RepartoDeCancion.objects.get(banda=banda).reparto == {str(luis): "xilofono"}
    bandas.apuntar_resto(hoy, letra, luis, None)
    assert not RepartoDeCancion.objects.exists()
    # «Como prefieren» las quita todas.
    bandas.apuntar_resto(hoy, letra, ana, "coros")
    bandas.apuntar_resto(hoy, letra, None, None)
    assert not RepartoDeCancion.objects.exists()


def test_un_medio_suelto_sin_pagina_tiene_su_propio_reparto(banda, grupo, profesor, treinta):
    hoy = _sesion(grupo, profesor, 0, cerrada=False)
    suelto = _item(hoy, grupo)
    bandas.apuntar_resto(hoy, suelto, treinta[0].pk, "coros")
    assert RepartoDeCancion.objects.get(banda=banda).clave == f"m{suelto.content_type_id}-{grupo.pk}"
    assert treinta[0].pk in _columnas(bandas.banda_de_hoy(hoy, suelto))["coros"]


def test_el_reparto_rechaza_lo_que_no_cuadra(banda, grupo, grupo4, profesor, treinta, siete):
    hoy, otro_dia = _sesion(grupo, profesor, 0, cerrada=False), _sesion(grupo, profesor, 1, cerrada=False)
    item, ajeno = _item(hoy, grupo), _item(otro_dia, grupo)
    for alumno, papel, elemento in (
        (treinta[0].pk, "bateria", item),  # no es un papel
        (siete[0].pk, "coros", item),  # no es del grupo
        (treinta[0].pk, "coros", ajeno),  # el elemento es de otra sesión
        (treinta[0].pk, "coros", None),  # sin canción no se apunta
        (None, "coros", item),  # falta el alumno
        (True, "coros", item),
    ):
        with pytest.raises(ValidationError):
            bandas.apuntar_resto(hoy, elemento, alumno, papel)
    assert not RepartoDeCancion.objects.exists()


# === C846 — los demás, en la banda de hoy ===


def test_200_sorteos_cada_presente_sale_una_vez_y_ningun_ausente(banda, grupo, profesor, treinta):
    hoy, item = _sesion_del_turno_2(banda, grupo, profesor)
    ids = [a.pk for a in treinta]
    turno = banda.plan["turnos"][1]
    for semilla in range(200):
        azar = random.Random(semilla)
        Asistencia.objects.filter(session=hoy).delete()
        CambioDeHoy.objects.filter(session=hoy).delete()
        RepartoDeCancion.objects.all().delete()
        banda.alumnos = {
            str(a): {"anillo": azar.choice(["rota", "rota", "fuera"]), "puestos": [], "no": [], "resto": azar.choice(bandas.PREFERIBLES)}
            for a in azar.sample(ids, 12)
        }
        banda.save(update_fields=["alumnos"])
        faltan = set(azar.sample(ids, azar.randint(0, 8)))
        for a in faltan:
            _falta(hoy, a)
        # Excepciones de la canción para cualquiera, también para quien toca o falta.
        for a in azar.sample(ids, 10):
            bandas.apuntar_resto(hoy, item, a, azar.choice(list(bandas.PAPELES)))
        # Y algún sustituto aceptado en las plazas de los que faltan.
        d = bandas.banda_de_hoy(hoy, item)
        for f in d["filas"]:
            if f["propuesto"] and azar.random() < 0.5:
                bandas.cambiar_hoy(hoy, f["plaza"], f["propuesto"], item)
        d = bandas.banda_de_hoy(hoy, item)
        tocan = [f["cambio"] or f["titular"] for f in d["filas"] if f["cambio"] or (f["titular"] and not f["falta"])]
        columnas = _columnas(d)
        en_columnas = [a for c in columnas.values() for a in c]
        assert sorted(tocan + en_columnas) == sorted(set(ids) - faltan), semilla
        assert not faltan & set(en_columnas), semilla
        # Cada uno, en lo apuntado para la canción o, si no, en lo que prefiere.
        prefs = bandas.preferencias(banda)
        apuntado = (RepartoDeCancion.objects.filter(banda=banda).first() or RepartoDeCancion()).reparto
        for papel, alumnos in columnas.items():
            for a in alumnos:
                assert papel == apuntado.get(str(a), bandas.resto_de(prefs, a)), semilla
        assert d["resto"]["cambiados"] == sum(1 for a in en_columnas if str(a) in apuntado), semilla
        assert sorted(a["id"] for a in d["libres"]) == sorted(en_columnas), semilla
        assert turno == banda.plan["turnos"][1]


def test_en_intercambio_no_queda_nadie_para_las_columnas(banda4, grupo4, profesor, siete):
    bandas.generar(banda4, autor=profesor, azar=random.Random(1))
    banda4.refresh_from_db()
    pagina = _con_cancion(banda4, 1, "Cuarto")
    hoy = _sesion(grupo4, profesor, 0, cerrada=False)
    d = bandas.banda_de_hoy(hoy, _item(hoy, grupo4, pagina))
    assert all(not c["alumnos"] for c in d["resto"]["columnas"])


# === C847 — el panel de la clase habla con la vista ===


def test_el_panel_trae_los_demas_y_guarda_el_cambio(client, profesor, grupo, banda, treinta):
    hoy, item = _sesion_del_turno_2(banda, grupo, profesor)
    client.force_login(profesor)
    url = reverse("clases:banda_hoy", args=[hoy.pk])
    d = client.get(url, {"item": item.pk}).json()
    assert d["resto"]["cancion"] == "Levitating" and d["resto"]["item"] == item.pk
    assert [c["papel"] for c in d["resto"]["columnas"]] == ["ukelele", "xilofono", "coros"]
    libre = _columnas(d)["ukelele"][0]
    assert len(_columnas(d)["ukelele"]) == 30 - 6
    r = client.post(
        reverse("clases:banda_hoy_resto", args=[hoy.pk]),
        json.dumps({"item": item.pk, "alumno": libre, "papel": "coros"}), content_type="application/json",
    )
    assert r.status_code == 200 and _columnas(r.json())["coros"] == [libre] and r.json()["resto"]["cambiados"] == 1
    # Sigue ahí al volver a abrir, y en otra sesión con la misma canción.
    assert _columnas(client.get(url, {"item": item.pk}).json())["coros"] == [libre]
    # Sin elemento, o con uno que no es de la sesión: se ve lo que prefieren y no se apunta.
    for raro in ("", "abc", "999999"):
        d = client.get(url, {"item": raro}).json()
        assert d["resto"]["item"] is None and _columnas(d)["coros"] == []
    r = client.post(
        reverse("clases:banda_hoy_resto", args=[hoy.pk]),
        json.dumps({"item": 999999, "alumno": libre, "papel": "xilofono"}), content_type="application/json",
    )
    assert r.status_code == 422
    # Aceptar un sustituto conserva la canción en la respuesta.
    r = client.post(
        reverse("clases:banda_hoy_cambio", args=[hoy.pk]),
        json.dumps({"plaza": 0, "alumno": libre, "item": item.pk}), content_type="application/json",
    )
    assert r.json()["resto"]["cancion"] == "Levitating" and libre not in [a for c in _columnas(r.json()).values() for a in c]


def test_los_sustitutos_son_de_su_cancion(banda, grupo, profesor):
    """C880: una clase con dos canciones tiene dos bandas, y cada una sus cambios."""
    hoy, levitating = _sesion_del_turno_2(banda, grupo, profesor)
    zombie = _item(hoy, grupo, _con_cancion(banda, 5, "Zombie"))
    _falta(hoy, banda.plan["turnos"][1]["alumnos"][0])
    propuesto = bandas.banda_de_hoy(hoy, levitating)["filas"][0]["propuesto"]
    bandas.cambiar_hoy(hoy, 0, propuesto, levitating)
    assert bandas.banda_de_hoy(hoy, levitating)["filas"][0]["cambio"] == propuesto
    assert all(f["cambio"] is None for f in bandas.banda_de_hoy(hoy, zombie)["filas"])
    assert CambioDeHoy.objects.get(session=hoy).turno == 2
    with pytest.raises(ValidationError):
        bandas.cambiar_hoy(hoy, 0, propuesto, None)  # sin canción no hay banda


def test_un_titular_de_baja_cuenta_como_falta(banda, grupo, profesor):
    hoy, item = _sesion_del_turno_2(banda, grupo, profesor)
    t1, t2 = banda.plan["turnos"][0], banda.plan["turnos"][1]
    baja = t2["alumnos"][0]
    Enrollment.objects.filter(user_id=baja, group=grupo).update(is_active=False)
    fila = bandas.banda_de_hoy(hoy, item)["filas"][0]
    assert fila["falta"] is True
    assert fila["propuesto"] is not None and fila["propuesto"] != baja
    # Si el que «ayuda» es el que se ha ido, tampoco se le propone.
    Enrollment.objects.filter(user_id=t1["alumnos"][0], group=grupo).update(is_active=False)
    assert bandas.banda_de_hoy(hoy, item)["filas"][0]["propuesto"] not in (None, baja, t1["alumnos"][0])


def test_la_migracion_calcula_los_turnos_previos_con_la_regla_de_antes(banda, grupo, profesor):
    """C882: lo que la regla de las sesiones daba por empezado queda como tocado."""
    from importlib import import_module

    from django.apps import apps

    migracion = import_module("clases.migrations.0033_banda_por_canciones")

    def previos(**campos):
        BandaDeGrupo.objects.filter(pk=banda.pk).update(**campos)
        migracion.calcular_turnos_previos(apps, None)
        banda.refresh_from_db()
        return banda.turnos_previos

    assert previos() == 0
    for dia in range(3):  # el turno 1 entero y la primera sesión del 2
        _sesion(grupo, profesor, dia)
    _sesion(grupo, profesor, 3, aula="referencia")  # en otra aula: no cuenta
    _sesion(grupo, profesor, 4, cerrada=False)  # abierta: no cuenta
    _sesion(grupo, profesor, -3)  # antes del inicio: no cuenta
    assert previos() == 2  # el 2 había empezado
    assert previos(cuenta="todas") == 2  # 4 sesiones: el 3 sin empezar
    assert previos(cuenta="todas", ajuste=1) == 3
    assert previos(cuenta="musica", ajuste=-3) == 0
    assert previos(cuenta="todas", ajuste=100) == 16  # nunca más que los turnos del plan


def test_el_alumnado_no_apunta_el_reparto(client, profesor, grupo, banda, treinta):
    hoy = _sesion(grupo, profesor, 0, cerrada=False)
    item = _item(hoy, grupo)
    client.force_login(treinta[0])
    r = client.post(
        reverse("clases:banda_hoy_resto", args=[hoy.pk]),
        json.dumps({"item": item.pk, "alumno": treinta[0].pk, "papel": "coros"}), content_type="application/json",
    )
    assert r.status_code == 302 and not RepartoDeCancion.objects.exists()


def test_la_clase_trae_las_columnas_de_los_demas(client, profesor, grupo, banda):
    hoy = _sesion(grupo, profesor, 0, cerrada=False)
    client.force_login(profesor)
    html = client.get(reverse("clases:class_session_present", args=[hoy.pk])).content.decode()
    assert 'id="banda-columnas"' in html and reverse("clases:banda_hoy_resto", args=[hoy.pk]) in html


# === C849 — la hoja de la pared ===


def test_la_hoja_dice_que_toca_cada_uno_sin_puesto(client, profesor, grupo, banda, treinta):
    fuera_uke, fuera_xilo, rota_xilo = treinta[0], treinta[1], treinta[2]
    banda.alumnos = {
        str(fuera_uke.pk): {"anillo": "fuera", "puestos": [], "no": [], "resto": "ukelele"},
        str(fuera_xilo.pk): {"anillo": "fuera", "puestos": [], "no": []},
        str(rota_xilo.pk): {"anillo": "rota", "puestos": [], "no": [], "resto": "xilofono"},
    }
    banda.save(update_fields=["alumnos"])
    bandas.generar(banda, autor=profesor, azar=random.Random(1))
    client.force_login(profesor)
    html = client.get(reverse("clases:banda_hoja", args=[grupo.pk])).content.decode()
    assert "{#" not in html
    assert f"<b>{bandas.nombre_de(fuera_uke)}</b> ukelele" in html
    assert f"<b>{bandas.nombre_de(fuera_xilo)}</b> xilófono" in html
    assert f"<b>🎵 Xilófono:</b> {bandas.nombre_de(fuera_xilo)}, {bandas.nombre_de(rota_xilo)}." in html
    assert "<b>🪕 Ukelele:</b> " + bandas.nombre_de(fuera_uke) in html
    assert "los demás, ukelele, xilófono o coros" in html


# === Fase 126 — cubrir los puestos de la banda desde la B (C913 a C915) ===


def _cambio(client, hoy, cuerpo):
    return client.post(reverse("clases:banda_hoy_cambio", args=[hoy.pk]), json.dumps(cuerpo), content_type="application/json")


def test_una_plaza_vacia_cubierta_desde_la_b_queda_en_la_cancion(client, banda4, grupo4, siete, profesor):
    pagina = _con_cancion(banda4, 3, "Levitating")
    assert all(a is None for a in banda4.plan["turnos"][2]["alumnos"])
    hoy = _sesion(grupo4, profesor, 0, cerrada=False)
    item = _item(hoy, grupo4, pagina)
    ana = siete[0].pk
    versiones = BandaVersion.objects.filter(banda=banda4).count()

    client.force_login(profesor)
    r = _cambio(client, hoy, {"plaza": 0, "alumno": ana, "item": item.pk, "en_la_cancion": True})
    assert r.status_code == 200, r.content
    fila = r.json()["filas"][0]
    assert (fila["titular"], fila["cambio"]) == (ana, None)
    assert ana not in _columnas(r.json())["ukelele"] + _columnas(r.json())["xilofono"] + _columnas(r.json())["coros"]

    banda4.refresh_from_db()
    t3 = banda4.plan["turnos"][2]
    assert t3["alumnos"][0] == ana and 0 in t3["fijadas"]
    assert BandaVersion.objects.filter(banda=banda4).count() == versiones + 1
    assert not CambioDeHoy.objects.exists()

    # Otra clase, otro día, con la misma canción: sigue ahí.
    otra = _sesion(grupo4, profesor, 7, cerrada=False)
    assert bandas.banda_de_hoy(otra, _item(otra, grupo4, pagina))["filas"][0]["titular"] == ana


def test_fijar_borra_el_sustituto_de_hoy_de_esa_plaza(banda4, grupo4, siete, profesor):
    pagina = _con_cancion(banda4, 3, "Levitating")
    hoy = _sesion(grupo4, profesor, 0, cerrada=False)
    item = _item(hoy, grupo4, pagina)
    bandas.cambiar_hoy(hoy, 0, siete[1].pk, item)
    bandas.fijar_en_la_cancion(hoy, 0, siete[2].pk, item, autor=profesor)
    assert not CambioDeHoy.objects.filter(session=hoy).exists()
    fila = bandas.banda_de_hoy(hoy, item)["filas"][0]
    assert (fila["titular"], fila["cambio"]) == (siete[2].pk, None)


def test_una_plaza_con_titular_se_cubre_solo_para_hoy(client, banda4, grupo4, siete, profesor):
    bandas.generar(banda4, autor=profesor, azar=random.Random(1))
    pagina = _con_cancion(banda4, 1, "Cuarto")
    hoy = _sesion(grupo4, profesor, 0, cerrada=False)
    item = _item(hoy, grupo4, pagina)
    t1 = banda4.plan["turnos"][0]
    _falta(hoy, t1["alumnos"][1])
    libre = _matricular(grupo4, 1, prefijo="NUEVO")[0].pk  # siete alumnos y siete plazas: todos tocan
    plan_antes = json.dumps(banda4.plan, sort_keys=True)

    client.force_login(profesor)
    # Fijar en la canción una plaza con titular: no, aunque el titular falte.
    r = _cambio(client, hoy, {"plaza": 1, "alumno": libre, "item": item.pk, "en_la_cancion": True})
    assert r.status_code == 422 and "titular" in r.json()["errores"][0]
    # Cubrirla para hoy, sí; y el plan no se mueve.
    r = _cambio(client, hoy, {"plaza": 1, "alumno": libre, "item": item.pk})
    assert r.status_code == 200 and r.json()["filas"][1]["cambio"] == libre
    banda4.refresh_from_db()
    assert json.dumps(banda4.plan, sort_keys=True) == plan_antes


def test_fijar_en_la_cancion_rechaza_lo_que_no_puede_ser(banda4, grupo4, siete, profesor):
    pagina = _con_cancion(banda4, 3, "Levitating")
    hoy = _sesion(grupo4, profesor, 0, cerrada=False)
    item = _item(hoy, grupo4, pagina)
    _falta(hoy, siete[0].pk)
    bandas.cambiar_hoy(hoy, 1, siete[1].pk, item)  # siete[1] cubre hoy la plaza 1
    ajeno = UserFactory()
    for alumno, texto in [
        (siete[0].pk, "falta"),
        (siete[1].pk, "ya toca"),
        (ajeno.pk, "matriculado"),
        (True, "id"),
    ]:
        with pytest.raises(ValidationError) as e:
            bandas.fijar_en_la_cancion(hoy, 2, alumno, item)
        assert texto in e.value.messages[0]
    with pytest.raises(ValidationError):
        bandas.fijar_en_la_cancion(hoy, 99, siete[2].pk, item)
    with pytest.raises(ValidationError):
        bandas.fijar_en_la_cancion(hoy, 2, siete[2].pk, None)  # sin canción en pantalla
    banda4.refresh_from_db()
    assert all(a is None for a in banda4.plan["turnos"][2]["alumnos"])


def test_dejar_vacia_en_la_cancion_quita_al_titular(banda4, grupo4, siete, profesor):
    pagina = _con_cancion(banda4, 3, "Levitating")
    hoy = _sesion(grupo4, profesor, 0, cerrada=False)
    item = _item(hoy, grupo4, pagina)
    bandas.fijar_en_la_cancion(hoy, 4, siete[3].pk, item)
    bandas.fijar_en_la_cancion(hoy, 4, None, item)
    banda4.refresh_from_db()
    assert banda4.plan["turnos"][2]["alumnos"][4] is None
    assert 4 not in banda4.plan["turnos"][2]["fijadas"]


def test_otro_profesor_no_fija_en_la_banda_ajena(client, banda4, grupo4, siete, profesor):
    pagina = _con_cancion(banda4, 3, "Levitating")
    hoy = _sesion(grupo4, profesor, 0, cerrada=False)
    item = _item(hoy, grupo4, pagina)
    otro = UserFactory(name="Otro profe")
    _grupo("4-OTRO", otro)
    client.force_login(otro)
    r = _cambio(client, hoy, {"plaza": 0, "alumno": siete[0].pk, "item": item.pk, "en_la_cancion": True})
    assert r.status_code == 404
    banda4.refresh_from_db()
    assert banda4.plan["turnos"][2]["alumnos"][0] is None


def test_el_panel_hace_destino_las_filas_y_cubre_plazas_vacias():
    """El JS: con un nombre elegido, las filas son destino; «lo cubres tú» lleva «elegir…»."""
    from pathlib import Path

    js = (Path(__file__).parent / "static" / "clases" / "banda_hoy.js").read_text(encoding="utf-8")
    assert "tr.classList.add('destino')" in js
    assert "enviar(f.plaza, alumnoElegido, !f.titular)" in js
    assert "boton('elegir…', 'otro', function () { elegir(f); })" in js
    assert "en_la_cancion: !!enLaCancion" in js
