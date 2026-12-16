"""Fase 140 — La puerta para montar clases desde fuera. Falsadores de C975 a C981.

Los libros son los de `my_library.tests`, como en `test_libros_de_grupo`: contra
libros de mentira pasaría los tests y fallaría con los reales.
"""

import json
from datetime import date

import pytest
from django.contrib.contenttypes.models import ContentType

from api_keys.models import APIKey
from clases import libros_de_grupo
from clases.models import ClassSession, ClassSessionItem, Group, GroupBook, GroupBookItem, Subject
from my_library.tests import _libro_con_capitulos

MANANA = "2026-12-09"


@pytest.fixture
def profesor(django_user_model):
    return django_user_model.objects.create_user(email="profe@example.com", password="x")


@pytest.fixture
def clave(profesor):
    return str(APIKey.objects.create(user=profesor, name="illa").key)


def _grupo_de(profesor, nombre="3-FH"):
    asignatura, _ = Subject.objects.get_or_create(name="Música", defaults={"code": "MUS"})
    grupo = Group.objects.create(name=nombre, subject=asignatura, academic_year="2026-2027")
    if profesor is not None:
        grupo.teachers.add(profesor)
    return grupo


@pytest.fixture
def grupo(profesor):
    return _grupo_de(profesor)


@pytest.fixture
def libros(grupo):
    """Teoría con dos capítulos (a1 a2 | b1) y canciones con uno (c1 c2)."""
    teoria, _ = _libro_con_capitulos("Historia", "historia-140", [("Edad Media", ["a1", "a2"]), ("Ars Nova", ["b1"])])
    canciones, _ = _libro_con_capitulos("Canciones", "canciones-140", [("Perfect", ["c1", "c2"])])
    return (
        GroupBook.objects.create(group=grupo, libro=teoria, seccion="teoria"),
        GroupBook.objects.create(group=grupo, libro=canciones, seccion="cancion", modo=GroupBook.EN_CURSO),
    )


def _api(client, metodo, ruta, clave, cuerpo=None):
    kw = {"data": json.dumps(cuerpo)} if cuerpo is not None else {}
    return getattr(client, metodo)(
        "/api/clases" + ruta, HTTP_X_API_KEY=clave, content_type="application/json", **kw
    )


def _claves(client, grupo, clave, libro):
    r = _api(client, "get", f"/grupos/{grupo.pk}/libros/{libro.pk}/material", clave)
    assert r.status_code == 200, r.content
    return {e["titulo"]: e["clave"] for e in r.json()["elementos"]}


def _crear(client, grupo, clave, elementos, titulo="Miércoles a sexta"):
    return _api(client, "post", f"/grupos/{grupo.pk}/sesiones", clave,
                {"fecha": MANANA, "titulo": titulo, "elementos": elementos})


# === C975, C976 — Leer los libros ===


def test_libros_en_el_orden_de_la_clase_con_lo_siguiente(client, grupo, libros, clave):
    teoria, _ = libros
    primera = libros_de_grupo.enumerar(teoria)[0]
    libros_de_grupo.excepcion(teoria, primera["objeto"], primera["capitulo"], estado=GroupBookItem.VISTO)
    r = _api(client, "get", f"/grupos/{grupo.pk}/libros?siguientes=1", clave)
    assert r.status_code == 200, r.content
    datos = r.json()
    assert [(d["libro"], d["seccion"], d["vistos"], d["total"]) for d in datos] == [
        ("Historia", "teoria", 1, 3), ("Canciones", "cancion", 0, 2),
    ]
    assert [s["titulo"] for s in datos[0]["siguientes"]] == ["a2"]
    assert datos[0]["siguientes"][0]["capitulo"] == "Edad Media"
    assert datos[0]["siguientes"][0]["clave"].startswith(f"{teoria.pk}:")


def test_material_entero_con_estado_y_solo_pendientes(client, grupo, libros, clave):
    teoria, _ = libros
    primera = libros_de_grupo.enumerar(teoria)[0]
    libros_de_grupo.excepcion(teoria, primera["objeto"], primera["capitulo"], estado=GroupBookItem.VISTO)
    todo = _api(client, "get", f"/grupos/{grupo.pk}/libros/{teoria.pk}/material", clave).json()
    assert [(e["titulo"], e["estado"]) for e in todo["elementos"]] == [
        ("a1", "visto"), ("a2", "pendiente"), ("b1", "pendiente"),
    ]
    resto = _api(client, "get", f"/grupos/{grupo.pk}/libros/{teoria.pk}/material?pendientes=true", clave).json()
    assert [e["titulo"] for e in resto["elementos"]] == ["a2", "b1"]


# === C977, C978, C979 — Crear y leer la sesión ===


def test_crea_la_sesion_en_el_orden_pedido_con_libro_seccion_y_nota(client, grupo, libros, clave, profesor):
    teoria, canciones = libros
    t, c = _claves(client, grupo, clave, teoria), _claves(client, grupo, clave, canciones)
    # Orden «descarga»: la canción antes que la teoría, al revés que el de la clase.
    r = _crear(client, grupo, clave, [{"clave": c["c1"], "nota": "Ukelele ya, estribillo"}, t["b1"], t["a1"]])
    assert r.status_code == 200, r.content
    datos = r.json()
    assert datos["no_anadidos"] == []
    assert [(e["titulo"], e["seccion"], e["nota"]) for e in datos["elementos"]] == [
        ("c1", "cancion", "Ukelele ya, estribillo"), ("b1", "teoria", ""), ("a1", "teoria", ""),
    ]
    sesion = ClassSession.objects.get()
    assert (sesion.teacher, sesion.group, sesion.date, sesion.title) == (profesor, grupo, date(2026, 12, 9), "Miércoles a sexta")
    items = list(sesion.get_items_ordered())
    assert [i.order for i in items] == [0, 1, 2]
    assert [i.group_book for i in items] == [canciones, teoria, teoria]
    assert [i.source_page.title for i in items] == ["Perfect", "Ars Nova", "Edad Media"]
    # Anti-C: añadir no configura el libro ni marca nada.
    assert not GroupBookItem.objects.exists()
    assert not any(i.visto or i.tratado for i in items)

    leida = _api(client, "get", f"/grupos/{grupo.pk}/sesiones/{sesion.pk}", clave).json()
    assert [e["titulo"] for e in leida["elementos"]] == ["c1", "b1", "a1"]
    assert leida["elementos"][0]["visto"] is False and leida["elementos"][0]["tratado"] is None
    assert leida["url"].endswith(f"/sessions/{sesion.pk}/view/")


def test_repetir_la_misma_sesion_da_409_y_no_crea_otra(client, grupo, libros, clave):
    t = _claves(client, grupo, clave, libros[0])
    assert _crear(client, grupo, clave, [t["a1"]]).status_code == 200
    r = _crear(client, grupo, clave, [t["a1"]])
    assert r.status_code == 409
    assert str(ClassSession.objects.get().pk) in r.json()["detail"]


def test_una_clave_mal_escrita_no_deja_una_clase_vacia(client, grupo, libros, clave):
    assert _crear(client, grupo, clave, ["esto-no-es"]).status_code == 422
    assert not ClassSession.objects.exists()


def test_lo_que_no_es_del_libro_se_dice_y_no_entra(client, grupo, libros, clave):
    teoria, _ = libros
    t = _claves(client, grupo, clave, teoria)
    falsa = f"{teoria.pk}:{t['a1'].split(':')[1]}:999999"
    datos = _crear(client, grupo, clave, [t["a1"], falsa]).json()
    assert [e["titulo"] for e in datos["elementos"]] == ["a1"]
    assert datos["no_anadidos"] == [{"clave": falsa, "motivo": "no existe o no es de ese libro"}]


def test_un_extra_suelto_entra_sin_libro(client, grupo, libros, clave):
    t = _claves(client, grupo, clave, libros[0])
    _, tipo, objeto = t["a1"].split(":")
    datos = _crear(client, grupo, clave, [f"0:{tipo}:{objeto}"]).json()
    assert [e["clave"] for e in datos["elementos"]] == [f"0:{tipo}:{objeto}"]
    item = ClassSessionItem.objects.get()
    assert item.group_book is None and item.seccion == ""


def test_una_pagina_entera_de_partitura_no_entra_como_extra(client, grupo, clave):
    tipo = ContentType.objects.get(app_label="musica", model="scorepage")
    datos = _crear(client, grupo, clave, [f"0:{tipo.pk}:1"]).json()
    assert datos["elementos"] == [] and len(datos["no_anadidos"]) == 1


# === C980 — Añadir, reordenar, quitar ===


@pytest.fixture
def sesion(client, grupo, libros, clave):
    t = _claves(client, grupo, clave, libros[0])
    return _crear(client, grupo, clave, [t["a1"], t["a2"]]).json()


def test_anadir_va_al_final_y_no_repite(client, grupo, libros, clave, sesion):
    t, c = _claves(client, grupo, clave, libros[0]), _claves(client, grupo, clave, libros[1])
    r = _api(client, "post", f"/grupos/{grupo.pk}/sesiones/{sesion['sesion']}/elementos", clave,
             {"elementos": [c["c2"], t["a1"]]})
    assert r.status_code == 200, r.content
    assert [e["titulo"] for e in r.json()["elementos"]] == ["a1", "a2", "c2"]
    assert r.json()["no_anadidos"] == [{"clave": t["a1"], "motivo": "ya estaba en la sesión"}]


def test_reordenar_y_rechazar_un_orden_incompleto(client, grupo, clave, sesion):
    ruta = f"/grupos/{grupo.pk}/sesiones/{sesion['sesion']}/orden"
    ids = [e["id"] for e in sesion["elementos"]]
    r = _api(client, "put", ruta, clave, {"elementos": ids[::-1]})
    assert [e["titulo"] for e in r.json()["elementos"]] == ["a2", "a1"]
    for malo in ([ids[0]], ids + [999999], [ids[0], ids[0]]):
        assert _api(client, "put", ruta, clave, {"elementos": malo}).status_code == 422
    leida = _api(client, "get", f"/grupos/{grupo.pk}/sesiones/{sesion['sesion']}", clave).json()
    assert [e["titulo"] for e in leida["elementos"]] == ["a2", "a1"]


def test_quitar_solo_lo_que_no_ha_pasado_por_clase(client, grupo, clave, sesion):
    uno, otro = (e["id"] for e in sesion["elementos"])
    ClassSessionItem.objects.filter(pk=otro).update(tratado=False)
    base = f"/grupos/{grupo.pk}/sesiones/{sesion['sesion']}/elementos"
    assert _api(client, "delete", f"{base}/{otro}", clave).status_code == 409
    r = _api(client, "delete", f"{base}/{uno}", clave)
    assert [e["id"] for e in r.json()["elementos"]] == [otro]


def test_cambiar_titulo_fecha_y_notas(client, grupo, clave, sesion):
    ruta = f"/grupos/{grupo.pk}/sesiones/{sesion['sesion']}"
    r = _api(client, "patch", ruta, clave, {"titulo": "Otra", "notas": "Orden descarga"})
    assert (r.json()["titulo"], r.json()["notas"], r.json()["fecha"]) == ("Otra", "Orden descarga", MANANA)
    assert _api(client, "patch", ruta, clave, {"titulo": " "}).status_code == 422


def test_una_sesion_cerrada_no_se_escribe(client, grupo, libros, clave, sesion):
    ClassSession.objects.get(pk=sesion["sesion"]).close("Bien")
    base = f"/grupos/{grupo.pk}/sesiones/{sesion['sesion']}"
    ids = [e["id"] for e in sesion["elementos"]]
    assert _api(client, "patch", base, clave, {"titulo": "X"}).status_code == 409
    assert _api(client, "put", f"{base}/orden", clave, {"elementos": ids[::-1]}).status_code == 409
    assert _api(client, "post", f"{base}/elementos", clave, {"elementos": []}).status_code == 409
    assert _api(client, "delete", f"{base}/elementos/{ids[0]}", clave).status_code == 409
    assert _api(client, "get", base, clave).status_code == 200


# === C981 — Permisos ===


def test_grupo_ajeno_y_sesion_de_otro_dan_404(client, grupo, libros, clave, sesion, django_user_model):
    ajeno = _grupo_de(None, "4-AC")
    assert _api(client, "get", f"/grupos/{ajeno.pk}/libros", clave).status_code == 404
    assert _crear(client, ajeno, clave, []).status_code == 404
    # Otro profesor del MISMO grupo no ve ni toca mi sesión.
    otro = django_user_model.objects.create_user(email="otro@example.com", password="x")
    grupo.teachers.add(otro)
    su_clave = str(APIKey.objects.create(user=otro, name="otro").key)
    base = f"/grupos/{grupo.pk}/sesiones/{sesion['sesion']}"
    assert _api(client, "get", base, su_clave).status_code == 404
    assert _api(client, "patch", base, su_clave, {"titulo": "X"}).status_code == 404
    # Y un libro de otro grupo no cuela material en mi clase.
    libro_ajeno = GroupBook.objects.create(group=ajeno, libro=libros[0].libro, seccion="teoria")
    _, tipo, objeto = sesion["elementos"][0]["clave"].split(":")
    r = _crear(client, grupo, clave, [f"{libro_ajeno.pk}:{tipo}:{objeto}"], titulo="Con libro ajeno")
    assert r.json()["elementos"] == []


def test_sin_clave_da_401(client, grupo):
    assert client.get(f"/api/clases/grupos/{grupo.pk}/libros").status_code == 401
    assert client.post(f"/api/clases/grupos/{grupo.pk}/sesiones", data="{}", content_type="application/json").status_code == 401


# === Fase 141 — Evaluable desde la API ===


@pytest.fixture
def lectura_ritmica(grupo):
    """Un plan del 2º trimestre para el grupo, con su instrumento de lectura rítmica."""
    from calificaciones.models import Instrumento, MarcoEvaluacion, Plan

    marco = MarcoEvaluacion.objects.create(
        subject=grupo.subject, nivel="3º ESO", academic_year="2026-2027", peso_trimestres={"1": 20, "2": 30, "3": 50}
    )
    plan = Plan.objects.create(marco=marco, trimestre=2, nombre="2ª evaluación")
    plan.groups.add(grupo)
    return Instrumento.objects.create(plan=plan, nombre="Lectura rítmica", abreviatura="L.rít")


def test_instrumentos_del_grupo_con_el_trimestre_de_la_fecha(client, grupo, clave, lectura_ritmica):
    r = _api(client, "get", f"/grupos/{grupo.pk}/instrumentos?fecha=2027-01-12", clave)
    assert r.status_code == 200, r.content
    assert r.json() == [{
        "trimestre": 2, "plan": "2ª evaluación", "actual": True,
        "instrumentos": [{"id": lectura_ritmica.pk, "nombre": "Lectura rítmica", "abreviatura": "L.rít"}],
    }]
    # En 2026 la 2ª evaluación empieza el 1 de diciembre (fase 149).
    for fecha, actual in (("2026-11-30", False), ("2026-12-01", True)):
        assert _api(client, "get", f"/grupos/{grupo.pk}/instrumentos?fecha={fecha}", clave).json()[0]["actual"] is actual


def test_un_elemento_entra_ya_evaluable(client, grupo, libros, clave, lectura_ritmica):
    t = _claves(client, grupo, clave, libros[0])
    datos = _crear(client, grupo, clave, [{"clave": t["a1"], "evaluable": lectura_ritmica.pk}, t["a2"]]).json()
    assert [e["evaluable"] for e in datos["elementos"]] == [
        {"id": lectura_ritmica.pk, "nombre": "Lectura rítmica", "trimestre": 2}, None,
    ]
    assert ClassSessionItem.objects.get(pk=datos["elementos"][0]["id"]).instrumento == lectura_ritmica


def test_un_instrumento_de_otro_grupo_da_422_y_no_crea_la_clase(client, grupo, libros, clave, lectura_ritmica):
    from calificaciones.models import Instrumento, Plan

    ajeno = Instrumento.objects.create(
        plan=Plan.objects.create(marco=lectura_ritmica.plan.marco, trimestre=2, nombre="De otro"), nombre="Lectura"
    )
    t = _claves(client, grupo, clave, libros[0])
    assert _crear(client, grupo, clave, [{"clave": t["a1"], "evaluable": ajeno.pk}]).status_code == 422
    assert not ClassSession.objects.exists()


def test_marcar_y_desmarcar_evaluable_y_cambiar_la_nota(client, grupo, clave, sesion, lectura_ritmica):
    uno = sesion["elementos"][0]["id"]
    ruta = f"/grupos/{grupo.pk}/sesiones/{sesion['sesion']}/elementos/{uno}"
    r = _api(client, "patch", ruta, clave, {"evaluable": lectura_ritmica.pk})
    assert r.status_code == 200, r.content
    assert r.json()["elementos"][0]["evaluable"]["id"] == lectura_ritmica.pk
    # Cambiar solo la nota no toca lo evaluable.
    r = _api(client, "patch", ruta, clave, {"nota": "Con metrónomo"})
    assert (r.json()["elementos"][0]["nota"], r.json()["elementos"][0]["evaluable"]["id"]) == ("Con metrónomo", lectura_ritmica.pk)
    r = _api(client, "patch", ruta, clave, {"evaluable": 0})
    assert r.json()["elementos"][0]["evaluable"] is None
    assert _api(client, "patch", ruta, clave, {"evaluable": 999999}).status_code == 422
