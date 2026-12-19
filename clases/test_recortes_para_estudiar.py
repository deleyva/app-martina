"""Fase 152 — Encender y apagar recortes para el estudio. C1077 a C1080.

Lo que se prueba es una distinción: «apagado» quiere decir que no sale a
repasar, NO que desaparezca. Por eso cada test de apagar mira también lo que
tiene que seguir igual —la propuesta de clase, el historial, el otro grupo—,
que es lo único capaz de refutar que apagar se ha convertido en excluir.

Vive en `clases` y no en `my_library` porque la mitad de los casos necesitan un
grupo con alumnado, y los ayudantes para montarlo están aquí.
"""

import pytest
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from clases import libros_de_grupo
from clases.models import Enrollment, GroupBookItem
from clases.test_libros_de_grupo import _asignar, _grupo, _matricular, _sesion
from my_library import libros
from my_library.models import LibraryItem, ReviewLog
from my_library.tests import _libro_de_recortes, _recorte


@pytest.fixture
def pdf(db):
    from wagtail.documents.models import Document

    return Document.objects.create(title="A World of Sounds")


@pytest.fixture
def libro(pdf):
    return _libro_de_recortes(
        "Libro de teoría",
        "libro-de-teoria",
        [
            ("recorte", _recorte(pdf, "Ejercicio 1", 1, 1)),
            ("recorte", _recorte(pdf, "Teoría: el pulso", 2, 2)),
            ("recorte", _recorte(pdf, "Ejercicio 2", 3, 3)),
        ],
    )


@pytest.fixture
def alumno(django_user_model):
    return django_user_model.objects.create_user(email="alumna@example.com", password="x")


@pytest.fixture
def profesor(django_user_model):
    return django_user_model.objects.create_user(email="profe@example.com", password="x")


def _recortes(libro):
    return libros.capitulos_de(libro)


def _nombres_de_la_cola(user, libro, cuantos=10):
    return [c[1].nombre for c in libros.candidatos_del_objetivo(user, libro, cuantos)]


# =============================================================================
# C1077 · Por usuario
# =============================================================================


def test_apagar_un_recorte_lo_saca_de_mi_cola_y_de_nada_mas(libro, alumno):
    _, teoria, _ = _recortes(libro)

    libros.fijar_estudio(alumno, libro, teoria, False)

    assert _nombres_de_la_cola(alumno, libro) == ["Ejercicio 1", "Ejercicio 2"]
    # Sigue siendo un capítulo del libro: apagar no lo quita de ningún sitio.
    assert [c.nombre for c in _recortes(libro)] == [
        "Ejercicio 1", "Teoría: el pulso", "Ejercicio 2",
    ]
    # Y lo que hay es una lápida, no un elemento vivo en la biblioteca.
    fila = LibraryItem.objects.get(user=alumno)
    assert fila.descartado and fila.orden == 1 and fila.libro_id == libro.pk


def test_encender_un_recorte_intacto_lo_devuelve_a_su_sitio(libro, alumno):
    """Borrar la lápida y no revivirla: revivida entraría hoy en la cola,
    saltándose el orden del libro."""
    _, teoria, _ = _recortes(libro)
    libros.fijar_estudio(alumno, libro, teoria, False)

    libros.fijar_estudio(alumno, libro, teoria, True)

    assert not LibraryItem.objects.filter(user=alumno).exists()
    assert _nombres_de_la_cola(alumno, libro) == [
        "Ejercicio 1", "Teoría: el pulso", "Ejercicio 2",
    ]


def test_apagar_y_encender_no_borra_repasos(libro, alumno):
    _, teoria, _ = _recortes(libro)
    item = libros.siguiente_del_objetivo(alumno, libro, cuantos=2)[1]
    assert item.content_object == teoria
    ReviewLog.log(item, proficiency_before=1, proficiency_after=3)

    libros.fijar_estudio(alumno, libro, teoria, False)
    item.refresh_from_db()
    assert item.descartado
    libros.fijar_estudio(alumno, libro, teoria, True)

    item.refresh_from_db()
    assert not item.descartado
    assert ReviewLog.objects.filter(item=item).count() == 1


def test_lo_que_apaga_uno_no_lo_nota_otro(libro, alumno, django_user_model):
    otra = django_user_model.objects.create_user(email="otra@example.com", password="x")
    libros.fijar_estudio(alumno, libro, _recortes(libro)[1], False)

    assert len(_nombres_de_la_cola(otra, libro)) == 3


def test_anotar_dice_lo_que_vale_para_cada_uno(libro, alumno):
    capitulos = _recortes(libro)
    assert libros.anotar_estudio(alumno, libro, capitulos) == (3, 3)

    libros.fijar_estudio(alumno, libro, capitulos[1], False)

    assert libros.anotar_estudio(alumno, libro, capitulos) == (2, 3)
    assert [c.para_estudiar for c in capitulos] == [True, False, True]
    assert not any(c.apagado_por_el_grupo for c in capitulos)


# =============================================================================
# C1078 · Por grupo
# =============================================================================


def _grupo_con(libro, alumno, nombre="1º ESO A"):
    grupo = _grupo(nombre)
    Enrollment.objects.create(user=alumno, group=grupo, is_active=True)
    return grupo, _asignar(grupo, libro)


def test_lo_apagado_en_el_grupo_no_sale_en_la_cola_del_alumnado(libro, alumno):
    _, group_book = _grupo_con(libro, alumno)
    teoria = _recortes(libro)[1]

    assert libros_de_grupo.fijar_para_estudiar(group_book, teoria, teoria, False)

    assert _nombres_de_la_cola(alumno, libro) == ["Ejercicio 1", "Ejercicio 2"]
    # Sin fila en su biblioteca: si mañana se enciende, vuelve a tocar.
    assert not LibraryItem.objects.filter(user=alumno).exists()


def test_lo_apagado_en_el_grupo_se_sigue_proponiendo_en_clase(libro, alumno):
    """El anti-claim de la fase: apagar para el estudio NO es excluir."""
    _, group_book = _grupo_con(libro, alumno)
    teoria = _recortes(libro)[1]
    libros_de_grupo.fijar_para_estudiar(group_book, teoria, teoria, False)

    propuestos = [f["titulo"] for f in libros_de_grupo.siguientes(group_book, cuantos=3)]

    assert propuestos == ["Ejercicio 1", "Teoría: el pulso", "Ejercicio 2"]
    assert GroupBookItem.objects.get(group_book=group_book).incluido is True


def test_lo_que_apaga_un_grupo_no_lo_nota_otro(libro, alumno, django_user_model):
    _, group_book = _grupo_con(libro, alumno)
    de_otro = django_user_model.objects.create_user(email="b@example.com", password="x")
    _grupo_con(libro, de_otro, nombre="1º ESO B")
    teoria = _recortes(libro)[1]
    libros_de_grupo.fijar_para_estudiar(group_book, teoria, teoria, False)

    assert len(_nombres_de_la_cola(de_otro, libro)) == 3


def test_una_matricula_inactiva_no_hereda_lo_del_grupo(libro, alumno):
    grupo, group_book = _grupo_con(libro, alumno)
    teoria = _recortes(libro)[1]
    libros_de_grupo.fijar_para_estudiar(group_book, teoria, teoria, False)
    Enrollment.objects.filter(user=alumno, group=grupo).update(is_active=False)

    assert len(_nombres_de_la_cola(alumno, libro)) == 3


def test_el_alumno_puede_encender_para_si_lo_que_apago_su_grupo(libro, alumno):
    _, group_book = _grupo_con(libro, alumno)
    capitulos = _recortes(libro)
    teoria = capitulos[1]
    libros_de_grupo.fijar_para_estudiar(group_book, teoria, teoria, False)
    libros.anotar_estudio(alumno, libro, capitulos)
    assert teoria.para_estudiar is False and teoria.apagado_por_el_grupo is True

    libros.fijar_estudio(alumno, libro, teoria, True)

    libros.anotar_estudio(alumno, libro, capitulos)
    assert teoria.para_estudiar is True and teoria.apagado_por_el_grupo is False
    assert LibraryItem.objects.filter(user=alumno, descartado=False).count() == 1
    # Y el grupo sigue diciendo lo suyo.
    assert GroupBookItem.objects.get(group_book=group_book).para_estudiar is False


def test_meter_el_libro_entero_respeta_lo_apagado_en_el_grupo(libro, alumno):
    _, group_book = _grupo_con(libro, alumno)
    teoria = _recortes(libro)[1]
    libros_de_grupo.fijar_para_estudiar(group_book, teoria, teoria, False)

    creados, _ = libros.meter_libro(alumno, libro)

    assert creados == 2


def test_la_casita_no_baja_lo_apagado_para_el_estudio(libro, alumno, profesor):
    grupo, group_book = _grupo_con(libro, alumno)
    primero = _recortes(libro)[0]
    libros_de_grupo.excepcion(group_book, primero, capitulo=primero, a_casa=True)
    libros_de_grupo.fijar_para_estudiar(group_book, primero, primero, False)

    libros_de_grupo.preparar_sesion(_sesion(grupo, profesor))

    assert not LibraryItem.objects.filter(user=alumno).exists()


def test_encender_lo_que_ya_estaba_encendido_no_escribe_filas(libro, alumno):
    _, group_book = _grupo_con(libro, alumno)
    teoria = _recortes(libro)[1]

    assert libros_de_grupo.fijar_para_estudiar(group_book, teoria, teoria, True) is False
    assert GroupBookItem.objects.count() == 0


# =============================================================================
# C1080 · La plantilla lo lleva a los grupos
# =============================================================================


def test_enviar_lleva_lo_apagado_y_el_aviso_lo_cuenta(libro, alumno):
    plantilla = _asignar(_grupo("Plantilla 1º"), libro)
    grupo, en_clase = _grupo_con(libro, alumno)
    capitulos = _recortes(libro)
    libros_de_grupo.fijar_para_estudiar(plantilla, capitulos[1], capitulos[1], False)
    # Un retoque propio del grupo que la plantilla no trae: se va a pisar.
    libros_de_grupo.fijar_para_estudiar(en_clase, capitulos[2], capitulos[2], False)

    assert libros_de_grupo.retoques_que_pisa(plantilla, en_clase) == 1
    libros_de_grupo.enviar(plantilla, [grupo])

    tipo = ContentType.objects.get_for_model(capitulos[0])
    apagados = set(
        en_clase.items.filter(content_type=tipo, para_estudiar=False).values_list(
            "object_id", flat=True
        )
    )
    assert apagados == {capitulos[1].pk}
    assert _nombres_de_la_cola(alumno, libro) == ["Ejercicio 1", "Ejercicio 2"]


# =============================================================================
# C1079 · La vista: quién decide qué
# =============================================================================


def _url(libro, recorte):
    return reverse("my_library:alternar_recorte_del_libro", args=[libro.pk, recorte.pk])


def test_la_vista_apaga_y_enciende_para_quien_la_llama(client, libro, alumno):
    teoria = _recortes(libro)[1]
    client.force_login(alumno)

    apagado = client.post(_url(libro, teoria), {"encendido": "0"})
    assert apagado.status_code == 200
    assert apagado.json() == {
        "encendido": False, "apagado_por_el_grupo": False, "encendidos": 2, "total": 3,
    }
    assert LibraryItem.objects.get(user=alumno).descartado

    encendido = client.post(_url(libro, teoria), {"encendido": "1"})
    assert encendido.json()["encendidos"] == 3
    assert not LibraryItem.objects.filter(user=alumno).exists()


def test_un_profesor_decide_por_su_grupo(client, libro, alumno, profesor):
    grupo, group_book = _grupo_con(libro, alumno)
    grupo.teachers.add(profesor)
    teoria = _recortes(libro)[1]
    client.force_login(profesor)

    respuesta = client.post(_url(libro, teoria), {"encendido": "0", "para": group_book.pk})

    assert respuesta.status_code == 200 and respuesta.json()["encendidos"] == 2
    assert GroupBookItem.objects.get(group_book=group_book).para_estudiar is False
    # Decidir por el grupo no toca la biblioteca del profesor.
    assert not LibraryItem.objects.filter(user=profesor).exists()


def test_un_alumno_no_decide_por_su_grupo(client, libro, alumno):
    _, group_book = _grupo_con(libro, alumno)
    client.force_login(alumno)

    respuesta = client.post(
        _url(libro, _recortes(libro)[1]), {"encendido": "0", "para": group_book.pk}
    )

    assert respuesta.status_code == 404
    assert GroupBookItem.objects.count() == 0
    assert LibraryItem.objects.count() == 0


def test_un_profesor_no_decide_por_el_grupo_de_otro(client, libro, alumno, profesor, django_user_model):
    grupo, group_book = _grupo_con(libro, alumno)
    grupo.teachers.add(profesor)
    intruso = django_user_model.objects.create_user(email="otro@example.com", password="x")
    _grupo("3º ESO").teachers.add(intruso)
    client.force_login(intruso)

    respuesta = client.post(
        _url(libro, _recortes(libro)[1]), {"encendido": "0", "para": group_book.pk}
    )

    assert respuesta.status_code == 404
    assert GroupBookItem.objects.count() == 0


def test_no_se_toca_un_recorte_que_no_es_de_ese_libro(client, libro, alumno, pdf):
    ajeno = _recorte(pdf, "De otro libro", 9, 9)
    client.force_login(alumno)

    assert client.post(_url(libro, ajeno), {"encendido": "0"}).status_code == 404
    assert LibraryItem.objects.count() == 0


def test_la_vista_no_admite_get_ni_visitantes(client, libro, alumno):
    teoria = _recortes(libro)[1]
    assert client.post(_url(libro, teoria), {"encendido": "0"}).status_code == 302
    client.force_login(alumno)
    assert client.get(_url(libro, teoria)).status_code == 405


# =============================================================================
# La página del libro
# =============================================================================


def test_la_pagina_pinta_miniatura_e_interruptor_de_cada_recorte(client, libro, alumno):
    libros.fijar_estudio(alumno, libro, _recortes(libro)[1], False)
    client.force_login(alumno)

    html = client.get(libro.url).content.decode()

    assert html.count('class="fila-recorte') == 3
    assert html.count('data-encendido="1"') == 2 and html.count('data-encendido="0"') == 1
    assert 'id="vistazo-recorte"' in html
    assert ">2</strong>" in html


def test_al_profesor_se_le_ofrecen_sus_grupos_y_ve_lo_del_grupo(client, libro, alumno, profesor):
    grupo, group_book = _grupo_con(libro, alumno)
    grupo.teachers.add(profesor)
    teoria = _recortes(libro)[1]
    libros_de_grupo.fijar_para_estudiar(group_book, teoria, teoria, False)
    client.force_login(profesor)

    para_el = client.get(libro.url).content.decode()
    para_el_grupo = client.get(libro.url, {"para": group_book.pk}).content.decode()

    assert f"?para={group_book.pk}" in para_el
    assert para_el.count('data-encendido="0"') == 0
    assert para_el_grupo.count('data-encendido="0"') == 1
    assert f'data-para="{group_book.pk}"' in para_el_grupo


def test_un_visitante_ve_las_miniaturas_sin_interruptores(client, libro):
    html = client.get(libro.url).content.decode()

    assert html.count('class="fila-recorte') == 3
    assert "js-estudio" not in html and "data-url-estudio" not in html
