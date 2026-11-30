"""Fase 125 — comentarios de cada evaluación y subgrupos de un grupo mixto.

Los falsadores de C901, C902, C903, C904, C906 y C907.
"""

import json

import pytest
from django.core.files.base import ContentFile
from django.urls import reverse

from calificaciones import estado, subgrupos
from calificaciones.models import ComentarioEvaluacion, FotoAlumno, Nota, NotaManual
from clases.models import Enrollment, Group
from martina_bescos_app.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _crear(client, group, alumno, trimestre=1, texto="Muy constante", **extra):
    return client.post(
        reverse("calificaciones:comentario_crear", args=[group.pk]),
        {"alumno": alumno.pk, "trimestre": trimestre, "texto": texto, **extra},
    )


def _editar(client, group, comentario_id, datos):
    return client.post(reverse("calificaciones:comentario_editar", args=[group.pk, comentario_id]), datos)


# ----- C906, C907: comentarios de evaluación -------------------------------------


def test_comentario_nace_fuera_del_informe_y_vuelve_en_el_bloque(client, profesor, group, alumnos, plan):
    client.force_login(profesor)
    r = _crear(client, group, alumnos[0])
    assert r.status_code == 200
    datos = r.json()
    assert datos["comentario"]["en_informe"] is False
    assert datos["comentario"]["autor"] == "Profe A"
    lista = datos["alumno"]["trimestres"]["1"]["comentarios"]
    assert [(c["texto"], c["en_informe"]) for c in lista] == [("Muy constante", False)]
    assert ComentarioEvaluacion.objects.get().autor == profesor


def test_comentario_puede_nacer_dentro_del_informe(client, profesor, group, alumnos, plan):
    client.force_login(profesor)
    r = _crear(client, group, alumnos[0], en_informe="1")
    assert r.json()["comentario"]["en_informe"] is True


def test_marcar_desmarcar_y_borrar(client, profesor, group, alumnos, plan):
    client.force_login(profesor)
    cid = _crear(client, group, alumnos[0]).json()["comentario"]["id"]

    r = _editar(client, group, cid, {"en_informe": "1"})
    assert r.json()["alumno"]["trimestres"]["1"]["comentarios"][0]["en_informe"] is True
    assert ComentarioEvaluacion.objects.get(pk=cid).en_informe is True

    r = _editar(client, group, cid, {"en_informe": "0"})
    assert r.json()["alumno"]["trimestres"]["1"]["comentarios"][0]["en_informe"] is False

    r = _editar(client, group, cid, {"borrar": "1"})
    assert r.status_code == 200
    assert r.json()["alumno"]["trimestres"]["1"]["comentarios"] == []
    assert not ComentarioEvaluacion.objects.exists()


def test_el_comentario_es_de_su_evaluacion(client, profesor, group, alumnos, plan):
    """La 2.ª evaluación no tiene plan en la fixture: los comentarios existen igual."""
    client.force_login(profesor)
    _crear(client, group, alumnos[0], trimestre=1, texto="De la primera")
    _crear(client, group, alumnos[0], trimestre=2, texto="De la segunda")
    _crear(client, group, alumnos[0], trimestre=2, texto="Otra de la segunda")
    bloque = estado.bloque_alumno(group, alumnos[0])
    assert [c["texto"] for c in bloque["trimestres"]["1"]["comentarios"]] == ["De la primera"]
    assert [c["texto"] for c in bloque["trimestres"]["2"]["comentarios"]] == ["De la segunda", "Otra de la segunda"]
    assert bloque["trimestres"]["3"]["comentarios"] == []
    # Y el de un alumno no se le pega a otro.
    assert estado.bloque_alumno(group, alumnos[1])["trimestres"]["1"]["comentarios"] == []


@pytest.mark.parametrize(
    ("campos", "codigo"),
    [
        ({"texto": "   "}, 400),
        ({"trimestre": 4}, 400),
        ({"trimestre": "x"}, 400),
    ],
)
def test_comentario_mal_formado(client, profesor, group, alumnos, plan, campos, codigo):
    client.force_login(profesor)
    datos = {"alumno": alumnos[0].pk, "trimestre": 1, "texto": "Hola", **campos}
    r = client.post(reverse("calificaciones:comentario_crear", args=[group.pk]), datos)
    assert r.status_code == codigo
    assert not ComentarioEvaluacion.objects.exists()


def test_editar_sin_nada_que_cambiar_da_400(client, profesor, group, alumnos, plan):
    client.force_login(profesor)
    cid = _crear(client, group, alumnos[0]).json()["comentario"]["id"]
    assert _editar(client, group, cid, {}).status_code == 400


def test_otro_profesor_no_toca_los_comentarios(client, profesor, otro_profesor, group, otro_group, alumnos, plan):
    client.force_login(profesor)
    cid = _crear(client, group, alumnos[0]).json()["comentario"]["id"]

    client.force_login(otro_profesor)
    assert _crear(client, group, alumnos[0]).status_code == 404
    assert _editar(client, group, cid, {"borrar": "1"}).status_code == 404
    # Ni pasando por su propio grupo: el comentario no es de ese grupo.
    assert _editar(client, otro_group, cid, {"borrar": "1"}).status_code == 404
    assert _editar(client, otro_group, cid, {"en_informe": "1"}).status_code == 404
    c = ComentarioEvaluacion.objects.get(pk=cid)
    assert c.en_informe is False


def test_un_alumno_de_otro_grupo_no_recibe_comentarios(client, profesor, group, otro_group, alumnos, plan):
    client.force_login(profesor)
    ajeno = UserFactory()
    Enrollment.objects.create(user=ajeno, group=otro_group)
    assert _crear(client, group, ajeno).status_code == 404


def test_comentar_no_toca_notas_ni_calificaciones(client, profesor, group, alumnos, plan):
    client.force_login(profesor)
    NotaManual.objects.create(group=group, alumno=alumnos[0], ambito="1", calificacion="NT")
    notas_antes = list(Nota.objects.values_list("pk", "valor"))
    cid = _crear(client, group, alumnos[0]).json()["comentario"]["id"]
    _editar(client, group, cid, {"en_informe": "1"})
    _editar(client, group, cid, {"borrar": "1"})
    assert list(Nota.objects.values_list("pk", "valor")) == notas_antes
    assert NotaManual.objects.get().calificacion == "NT"


# ----- C902: las letras posibles salen del nombre ---------------------------------


@pytest.mark.parametrize(
    ("nombre", "letras"),
    [
        ("3-FH", ["F", "H"]),
        ("3-EG-BIL", ["E", "G"]),
        ("4-AC-BIL", ["A", "C"]),
        ("3º FH", ["F", "H"]),
        ("3º ESO FH", ["F", "H"]),
        ("1-G-BIL", []),
        ("3º ESO T", []),
        ("3-ESO", []),
        ("2-BACH", []),
        ("Carmen", []),
        ("Raúl", []),
        ("", []),
    ],
)
def test_letras_del_nombre(nombre, letras):
    assert subgrupos.letras_del_nombre(nombre) == letras


# ----- C901, C903, C904: subgrupos ------------------------------------------------


@pytest.fixture
def mixto(db, subject, profesor):
    group = Group.objects.create(name="3-FH", subject=subject, academic_year="2026-2027")
    group.teachers.add(profesor)
    alumnos = [UserFactory(name=f"Mixto {n}") for n in range(5)]
    for a in alumnos:
        Enrollment.objects.create(user=a, group=group)
    return group, alumnos


def _foto(alumno, pagina, pdf="LISTADO_ALUMNADO_FOTO_3ºESO.pdf"):
    foto = FotoAlumno(alumno=alumno, origen=f"{pdf}, p. {pagina}")
    foto.imagen.save("f.jpg", ContentFile(b"jpg"), save=False)
    foto.save()


def test_estado_lleva_subgrupo_y_letras(client, profesor, mixto):
    group, alumnos = mixto
    Enrollment.objects.filter(group=group, user=alumnos[0]).update(subgrupo="H")
    client.force_login(profesor)
    datos = client.get(reverse("calificaciones:estado", args=[group.pk])).json()
    assert datos["grupo"]["subgrupos"] == {"posibles": ["F", "H"], "en_uso": ["H"]}
    por_id = {a["id"]: a for a in datos["alumnos"]}
    assert por_id[alumnos[0].pk]["subgrupo"] == "H"
    assert por_id[alumnos[1].pk]["subgrupo"] == ""


def test_estado_lleva_nombre_y_apellidos_por_separado(client, profesor, group, plan):
    alumno = UserFactory(name="Ana Pérez Gil", first_name="Ana", last_name="Pérez Gil")
    Enrollment.objects.create(user=alumno, group=group)
    client.force_login(profesor)
    datos = client.get(reverse("calificaciones:estado", args=[group.pk])).json()
    fila = next(a for a in datos["alumnos"] if a["id"] == alumno.pk)
    assert (fila["nombre"], fila["nombre_pila"], fila["apellidos"]) == ("Ana Pérez Gil", "Ana", "Pérez Gil")


def test_la_propuesta_sigue_el_orden_de_las_paginas(mixto):
    group, alumnos = mixto
    _foto(alumnos[0], 7)
    _foto(alumnos[1], 9)
    _foto(alumnos[2], 7)
    _foto(alumnos[3], 9)
    # alumnos[4] no tiene foto: no se le propone nada.
    assert subgrupos.propuesta_por_foto(group, alumnos) == {
        alumnos[0].pk: "F",
        alumnos[1].pk: "H",
        alumnos[2].pk: "F",
        alumnos[3].pk: "H",
    }


def test_sin_cuadrar_las_paginas_no_se_propone_nada(mixto):
    group, alumnos = mixto
    _foto(alumnos[0], 7)
    _foto(alumnos[1], 8)
    _foto(alumnos[2], 9)  # tres páginas para dos letras
    assert subgrupos.propuesta_por_foto(group, alumnos) == {}


def test_una_sola_pagina_no_es_propuesta(mixto):
    group, alumnos = mixto
    _foto(alumnos[0], 7)
    _foto(alumnos[1], 7)
    assert subgrupos.propuesta_por_foto(group, alumnos) == {}


def test_un_grupo_sin_letras_no_propone(group, alumnos):
    _foto(alumnos[0], 3)
    _foto(alumnos[1], 4)
    assert subgrupos.propuesta_por_foto(group, alumnos) == {}


def test_leer_subgrupos_no_escribe_la_propuesta(client, profesor, mixto):
    group, alumnos = mixto
    _foto(alumnos[0], 7)
    _foto(alumnos[1], 9)
    client.force_login(profesor)
    r = client.get(reverse("calificaciones:subgrupos", args=[group.pk]))
    assert r.json() == {
        "posibles": ["F", "H"],
        "propuesta": {str(alumnos[0].pk): "F", str(alumnos[1].pk): "H"},
    }
    assert set(Enrollment.objects.filter(group=group).values_list("subgrupo", flat=True)) == {""}


def _guardar(client, group, asignaciones):
    return client.post(
        reverse("calificaciones:subgrupos", args=[group.pk]),
        json.dumps({"asignaciones": asignaciones}),
        content_type="application/json",
    )


def test_guardar_subgrupos(client, profesor, mixto):
    group, alumnos = mixto
    client.force_login(profesor)
    r = _guardar(client, group, {str(alumnos[0].pk): "F", str(alumnos[1].pk): "H"})
    assert r.json() == {"ok": True, "cambiadas": 2}
    letras = dict(Enrollment.objects.filter(group=group).values_list("user_id", "subgrupo"))
    assert letras[alumnos[0].pk] == "F" and letras[alumnos[1].pk] == "H" and letras[alumnos[2].pk] == ""
    # Quitar una letra es mandarla vacía.
    assert _guardar(client, group, {str(alumnos[0].pk): ""}).json()["cambiadas"] == 1
    assert Enrollment.objects.get(group=group, user=alumnos[0]).subgrupo == ""


def test_una_letra_que_no_es_del_grupo_no_se_guarda(client, profesor, mixto):
    group, alumnos = mixto
    client.force_login(profesor)
    r = _guardar(client, group, {str(alumnos[0].pk): "F", str(alumnos[1].pk): "Z"})
    assert r.status_code == 400
    assert set(Enrollment.objects.filter(group=group).values_list("subgrupo", flat=True)) == {""}


def test_guardar_solo_toca_matriculas_activas_de_ese_grupo(client, profesor, mixto, group):
    mixto_group, alumnos = mixto
    # alumnos[0] también está en otro grupo del profesor; esa matrícula no se toca.
    Enrollment.objects.create(user=alumnos[0], group=group)
    Enrollment.objects.filter(group=mixto_group, user=alumnos[4]).update(is_active=False)
    ajeno = UserFactory()
    client.force_login(profesor)
    r = _guardar(client, mixto_group, {str(alumnos[0].pk): "F", str(alumnos[4].pk): "H", str(ajeno.pk): "F"})
    assert r.json()["cambiadas"] == 1
    assert Enrollment.objects.get(group=group, user=alumnos[0]).subgrupo == ""
    assert Enrollment.objects.get(group=mixto_group, user=alumnos[4]).subgrupo == ""
    assert not Enrollment.objects.filter(user=ajeno).exists()


def test_otro_profesor_no_ve_ni_guarda_subgrupos(client, otro_profesor, otro_group, mixto):
    group, alumnos = mixto
    client.force_login(otro_profesor)
    assert client.get(reverse("calificaciones:subgrupos", args=[group.pk])).status_code == 404
    assert _guardar(client, group, {str(alumnos[0].pk): "F"}).status_code == 404
    assert Enrollment.objects.get(group=group, user=alumnos[0]).subgrupo == ""


def test_peticion_mal_formada(client, profesor, mixto):
    group, _ = mixto
    client.force_login(profesor)
    r = client.post(reverse("calificaciones:subgrupos", args=[group.pk]), "no es json", content_type="application/json")
    assert r.status_code == 400
