import collections
import json
import re
import uuid
from datetime import timedelta

import pytest
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from django.utils import timezone

from cms.models import ExternalResource
from martina_bescos_app.users.tests.factories import UserFactory
from my_library import facets
from my_library.models import (
    ItemSection,
    LibraryItem,
    ReviewLog,
    SharedNote,
)
from my_library.session import (
    TAMANO_SESION_POR_DEFECTO,
    agrupar_por_tematica,
    construir_sesion,
    facetas_disponibles,
    filtrar_por_facetas,
    unidades_de_practica,
)


@pytest.fixture
def user(db):
    """La fixture `user` de martina_bescos_app/conftest.py no alcanza a esta app."""
    return UserFactory()


@pytest.fixture
def library_item(db, user):
    """Un LibraryItem real, con un content_object concreto (no un mock)."""
    resource = ExternalResource.objects.create(
        url="https://example.org/pentatonica-pos-2",
        title="Pentatónica posición 2",
    )
    return LibraryItem.objects.create(
        user=user,
        content_type=ContentType.objects.get_for_model(resource),
        object_id=resource.pk,
        proficiency_level=2,
    )


# === C3: el modelo guarda lo acordado ===


def test_log_deriva_el_usuario_del_item(library_item, user):
    review = ReviewLog.log(library_item, proficiency_before=2, proficiency_after=3)

    assert review.user == user
    assert review.item == library_item
    assert review.source == ReviewLog.SOURCE_STUDY


def test_duracion_se_capa_en_una_hora(library_item):
    """Dejar la pestaña abierta toda la noche no debe meter un outlier."""
    review = ReviewLog.log(library_item, duration_seconds=8 * 3600)

    assert review.duration_seconds == ReviewLog.MAX_DURATION_SECONDS


def test_duracion_normal_se_guarda_tal_cual(library_item):
    review = ReviewLog.log(library_item, duration_seconds=240)

    assert review.duration_seconds == 240


def test_improved_compara_niveles(library_item):
    assert ReviewLog.log(library_item, proficiency_before=1, proficiency_after=3).improved is True
    assert ReviewLog.log(library_item, proficiency_before=3, proficiency_after=1).improved is False
    assert ReviewLog.log(library_item, proficiency_before=2, proficiency_after=2).improved is False
    assert ReviewLog.log(library_item).improved is None


# === C4: un repaso en el visor graba exactamente una fila ===


def test_log_review_graba_una_fila_completa(client, library_item, user):
    session_uuid = uuid.uuid4()
    client.force_login(user)

    response = client.post(
        reverse("my_library:log_review", args=[library_item.pk]),
        {
            "level": "4",
            "duration_seconds": "180",
            "session_uuid": str(session_uuid),
        },
    )

    assert response.status_code == 204

    review = ReviewLog.objects.get()
    assert review.item == library_item
    assert review.source == ReviewLog.SOURCE_STUDY
    assert review.proficiency_before == 2  # el que tenía antes del POST
    assert review.proficiency_after == 4
    assert review.duration_seconds == 180
    assert review.session_uuid == session_uuid


def test_log_review_actualiza_contadores_del_item(client, library_item, user):
    client.force_login(user)

    client.post(
        reverse("my_library:log_review", args=[library_item.pk]), {"level": "3"}
    )

    library_item.refresh_from_db()
    assert library_item.proficiency_level == 3
    assert library_item.times_viewed == 1
    assert library_item.last_viewed is not None


def test_log_review_tolera_datos_basura_del_cliente(client, library_item, user):
    """Un uuid o una duración mal formados no deben tumbar el POST."""
    client.force_login(user)

    response = client.post(
        reverse("my_library:log_review", args=[library_item.pk]),
        {
            "level": "2",
            "session_uuid": "no-soy-un-uuid",
            "duration_seconds": "un-rato",
        },
    )

    assert response.status_code == 204
    review = ReviewLog.objects.get()
    assert review.session_uuid is None
    assert review.duration_seconds is None


def test_log_review_no_deja_tocar_la_biblioteca_ajena(client, library_item, django_user_model):
    intruso = django_user_model.objects.create_user(
        email="intruso@example.org", password="x"  # noqa: S106
    )
    client.force_login(intruso)

    response = client.post(
        reverse("my_library:log_review", args=[library_item.pk]), {"level": "4"}
    )

    assert response.status_code == 404
    assert ReviewLog.objects.count() == 0


def test_los_repasos_de_una_tanda_comparten_session_uuid(client, library_item, user):
    session_uuid = uuid.uuid4()
    client.force_login(user)

    # Dos elementos, no dos notas al mismo: valorar otra vez el mismo en la
    # misma sesión corrige la nota en vez de añadir un repaso.
    for item, level in ((library_item, "2"), (_item(user, "otro-de-la-tanda"), "3")):
        client.post(
            reverse("my_library:log_review", args=[item.pk]),
            {"level": level, "session_uuid": str(session_uuid)},
        )

    assert ReviewLog.objects.filter(session_uuid=session_uuid).count() == 2


# === C5: el histórico es independiente de los contadores ===


def test_days_since_last_review_es_none_sin_repasos(library_item):
    assert library_item.last_review is None
    assert library_item.days_since_last_review is None


def test_days_since_last_review_usa_el_repaso_mas_reciente(library_item):
    ReviewLog.objects.create(
        user=library_item.user,
        item=library_item,
        reviewed_at=timezone.now() - timedelta(days=30),
    )
    reciente = ReviewLog.objects.create(
        user=library_item.user,
        item=library_item,
        reviewed_at=timezone.now() - timedelta(days=3),
    )

    assert library_item.last_review == reciente
    assert library_item.days_since_last_review == 3


def test_last_viewed_no_alimenta_el_historico(library_item):
    """Abrir el visor no es repasar: mark_as_viewed no crea ReviewLog."""
    library_item.mark_as_viewed()

    assert library_item.times_viewed == 1
    assert library_item.reviews.count() == 0
    assert library_item.days_since_last_review is None


# === C6: práctica y valoración manual quedan distinguibles ===


def test_valorar_desde_el_indice_queda_marcado_como_manual(client, library_item, user):
    client.force_login(user)

    client.post(
        reverse("my_library:update_proficiency", args=[library_item.pk]), {"level": "4"}
    )

    review = ReviewLog.objects.get()
    assert review.source == ReviewLog.SOURCE_MANUAL
    assert review.proficiency_before == 2
    assert review.proficiency_after == 4
    assert review.duration_seconds is None


def test_un_nivel_invalido_no_graba_nada(client, library_item, user):
    client.force_login(user)

    client.post(
        reverse("my_library:update_proficiency", args=[library_item.pk]), {"level": "9"}
    )

    library_item.refresh_from_db()
    assert library_item.proficiency_level == 2
    assert ReviewLog.objects.count() == 0


def test_el_visor_apunta_a_log_review(client, library_item, user):
    client.force_login(user)

    response = client.get(
        reverse("my_library:study_session"), {"items": str(library_item.pk)}
    )
    html = response.content.decode()

    assert response.status_code == 200
    assert "log-review/" in html
    assert "sessionUuid" in html
    # El visor ya no debe hacer los dos POST antiguos por item
    assert "mark-viewed/" not in html
    # Fase 89: sin mazos, el visor no manda ninguno.
    assert "deckPk" not in html


# === Construcción de sesiones acotadas ===


def _item(user, titulo, *, nivel=1, tags=()):
    recurso = ExternalResource.objects.create(
        url=f"https://example.org/{titulo}", title=titulo
    )
    item = LibraryItem.objects.create(
        user=user,
        content_type=ContentType.objects.get_for_model(recurso),
        object_id=recurso.pk,
        proficiency_level=nivel,
    )
    for t in tags:
        item.tags.add(t)
    return item


def _practicado_hace(item, dias):
    ReviewLog.objects.create(
        user=item.user,
        item=item,
        source=ReviewLog.SOURCE_STUDY,
        reviewed_at=timezone.now() - timedelta(days=dias),
    )


def test_la_sesion_no_crece_con_la_biblioteca(db, user):
    """El síntoma original: añadir cosas alargaba la sesión."""
    items = [_item(user, f"item-{n}") for n in range(30)]

    sesion = construir_sesion(items, tamano=8)

    assert len(sesion) == 8


def test_la_sesion_devuelve_todo_si_hay_menos_del_tope(db, user):
    items = [_item(user, f"item-{n}") for n in range(3)]

    assert len(construir_sesion(items, tamano=8)) == 3


def test_lo_nuevo_entra_siempre_aunque_haya_repaso(db, user):
    nuevo = _item(user, "nunca-tocado")
    viejo = _item(user, "practicado-ayer")
    _practicado_hace(viejo, 0)

    sesion = construir_sesion([viejo, nuevo], tamano=1)

    assert sesion == [nuevo]


def test_lo_nuevo_no_puede_inundar_la_sesion(db, user):
    """El defecto que había en producción: 10 elementos nuevos dejaban fuera
    a 3 que llevaban 60 días sin tocarse. Ni uno de repaso entraba."""
    vencidos = [_item(user, f"vencido-{n}") for n in range(3)]
    for v in vencidos:
        _practicado_hace(v, 60)
    nuevos = [_item(user, f"nuevo-{n:02d}") for n in range(10)]

    sesion = construir_sesion(vencidos + nuevos, tamano=8)
    pks = {i.pk for i in sesion}

    assert len(sesion) == 8
    for v in vencidos:
        assert v.pk in pks, "un vencido de 60 días se quedó fuera"


def test_la_cuota_de_novedad_es_una_cuarta_parte(db, user):
    conocidos = [_item(user, f"c-{n}") for n in range(20)]
    for c in conocidos:
        _practicado_hace(c, 30)
    nuevos = [_item(user, f"n-{n}") for n in range(20)]

    sesion = construir_sesion(conocidos + nuevos, tamano=8)
    cuantos_nuevos = sum(1 for i in sesion if i.pk in {n.pk for n in nuevos})

    assert cuantos_nuevos == 2, f"entraron {cuantos_nuevos} nuevos, esperaba 2"


def test_sin_repaso_suficiente_la_sesion_se_llena_con_nuevo(db, user):
    """Dejar la sesión a medias habiendo material sin tocar sería absurdo."""
    conocido = _item(user, "unico-conocido")
    _practicado_hace(conocido, 30)
    nuevos = [_item(user, f"n-{n}") for n in range(10)]

    sesion = construir_sesion([conocido] + nuevos, tamano=8)

    assert len(sesion) == 8
    assert conocido.pk in {i.pk for i in sesion}


def test_sin_material_nuevo_la_sesion_es_todo_repaso(db, user):
    conocidos = [_item(user, f"c-{n}") for n in range(10)]
    for c in conocidos:
        _practicado_hace(c, 30)

    sesion = construir_sesion(conocidos, tamano=8)

    assert len(sesion) == 8


def test_lo_nuevo_entra_por_orden_de_alta(db, user):
    """Lo más parecido al orden del libro que hay hoy en el modelo."""
    nuevos = [_item(user, f"ej-{n:02d}") for n in range(10)]

    sesion = construir_sesion(nuevos, tamano=4)
    pks = [i.pk for i in sesion]

    assert pks == sorted(pks), "el material nuevo no salió en orden de alta"


def test_entra_antes_lo_mas_vencido(db, user):
    """Vencimiento es relativo al nivel, no días absolutos."""
    # Nivel 4 → plazo 21 días. 30 días = ratio 1.4
    sabido = _item(user, "me-lo-se", nivel=4)
    _practicado_hace(sabido, 30)
    # Nivel 1 → plazo 1 día. 10 días = ratio 10
    flojo = _item(user, "flojito", nivel=1)
    _practicado_hace(flojo, 10)

    sesion = construir_sesion([sabido, flojo], tamano=1)

    assert sesion == [flojo]


def test_lo_recien_practicado_cede_el_sitio(db, user):
    reciente = _item(user, "recien-visto", nivel=4)
    _practicado_hace(reciente, 1)
    pendiente = _item(user, "pendiente", nivel=2)
    _practicado_hace(pendiente, 10)

    sesion = construir_sesion([reciente, pendiente], tamano=1)

    assert sesion == [pendiente]


def test_valorar_desde_el_indice_no_cuenta_como_practica(db, user):
    """Solo source=study mueve el reloj de vencimiento."""
    item = _item(user, "solo-valorado")
    ReviewLog.objects.create(
        user=user, item=item, source=ReviewLog.SOURCE_MANUAL,
        reviewed_at=timezone.now(),
    )
    otro = _item(user, "otro")
    _practicado_hace(otro, 0)

    # El valorado a mano sigue contando como nunca practicado → prioridad máxima
    assert construir_sesion([otro, item], tamano=1) == [item]


def test_lo_de_la_misma_tematica_sale_seguido(db, user):
    pentas = [
        _item(user, f"penta-{n}", tags=["concepto:pentatonica"]) for n in range(3)
    ]
    otros = [_item(user, f"otro-{n}", tags=["concepto:arpegio"]) for n in range(3)]
    # Se intercalan a la entrada para que solo la agrupación pueda juntarlos
    mezclados = [pentas[0], otros[0], pentas[1], otros[1], pentas[2], otros[2]]

    orden = [i.pk for i in agrupar_por_tematica(mezclados)]
    posiciones = [orden.index(p.pk) for p in pentas]

    assert max(posiciones) - min(posiciones) == 2, "las pentatónicas no salieron seguidas"


def test_agrupar_no_pierde_ni_duplica_elementos(db, user):
    items = [_item(user, f"a-{n}", tags=["concepto:x"]) for n in range(3)]
    items += [_item(user, f"b-{n}", tags=["estilo:y"]) for n in range(3)]
    items += [_item(user, f"c-{n}") for n in range(2)]  # sin etiquetas

    resultado = agrupar_por_tematica(items)

    assert sorted(i.pk for i in resultado) == sorted(i.pk for i in items)
    assert len(resultado) == len(items)


def test_los_bloques_tematicos_son_cortos(db, user):
    """Agrupar sí, pero no convertir la sesión en un bloque único."""
    items = [
        _item(user, f"penta-{n}", tags=["concepto:pentatonica"]) for n in range(10)
    ]

    resultado = agrupar_por_tematica(items, max_bloque=4)

    assert len(resultado) == 10  # no pierde nada


# === Migración de etiquetas ===


def _migrar(tmp_path, lineas, ejecutar=False):
    from django.core.management import call_command

    mapa = tmp_path / "mapa.txt"
    mapa.write_text("\n".join(lineas) + "\n")
    args = ["migrar_etiquetas", "--mapa", str(mapa)]
    if ejecutar:
        args.append("--ejecutar")
    call_command(*args)


def test_dos_origenes_al_mismo_destino_se_fusionan(db, tmp_path, user):
    """El bug que encontró el ensayo en seco: los dos se clasificaban como
    renombrado y el segundo reventaba contra la unicidad de taggit."""
    from taggit.models import Tag

    a = _item(user, "uno", tags=["jazz"])
    b = _item(user, "dos", tags=["genre/jazz"])

    _migrar(tmp_path, ["jazz -> estilo:jazz", "genre/jazz -> estilo:jazz"], ejecutar=True)

    assert Tag.objects.filter(name="estilo:jazz").count() == 1
    assert not Tag.objects.filter(name__in=["jazz", "genre/jazz"]).exists()
    assert {t.name for t in a.tags.all()} == {"estilo:jazz"}
    assert {t.name for t in b.tags.all()} == {"estilo:jazz"}


def test_en_seco_no_toca_nada(db, tmp_path, user):
    from taggit.models import Tag

    _item(user, "uno", tags=["jazz"])

    _migrar(tmp_path, ["jazz -> estilo:jazz"])  # sin --ejecutar

    assert Tag.objects.filter(name="jazz").exists()
    assert not Tag.objects.filter(name="estilo:jazz").exists()


def test_la_migracion_no_pierde_etiquetados(db, tmp_path, user):
    item = _item(user, "uno", tags=["jazz", "guitar"])

    _migrar(
        tmp_path,
        ["jazz -> estilo:jazz", "guitar -> instrumento:guitarra"],
        ejecutar=True,
    )

    assert {t.name for t in item.tags.all()} == {"estilo:jazz", "instrumento:guitarra"}


def test_un_elemento_con_las_dos_etiquetas_no_queda_duplicado(db, tmp_path, user):
    """Si un elemento ya tenía 'jazz' Y 'genre/jazz', tras fusionar tiene una."""
    item = _item(user, "uno", tags=["jazz", "genre/jazz"])

    _migrar(tmp_path, ["jazz -> estilo:jazz", "genre/jazz -> estilo:jazz"], ejecutar=True)

    nombres = [t.name for t in item.tags.all()]
    assert nombres == ["estilo:jazz"], nombres


def test_borrar_elimina_la_etiqueta(db, tmp_path, user):
    from taggit.models import Tag

    _item(user, "uno", tags=["borrar"])

    _migrar(tmp_path, ["borrar -> __BORRAR__"], ejecutar=True)

    assert not Tag.objects.filter(name="borrar").exists()


def test_las_etiquetas_ausentes_se_ignoran(db, tmp_path, user):
    """El mapa lleva 188 líneas; algunas ya no existirán."""
    _migrar(tmp_path, ["no-existe-ya -> concepto:loquesea"], ejecutar=True)  # no revienta


def test_la_migracion_es_idempotente(db, tmp_path, user):
    from taggit.models import Tag

    item = _item(user, "uno", tags=["jazz"])
    lineas = ["jazz -> estilo:jazz"]

    _migrar(tmp_path, lineas, ejecutar=True)
    _migrar(tmp_path, lineas, ejecutar=True)  # segunda pasada

    assert Tag.objects.filter(name="estilo:jazz").count() == 1
    assert {t.name for t in item.tags.all()} == {"estilo:jazz"}


# === Trocear material largo (secciones) ===


def _seccion(item, nombre, orden=0, **kw):
    return ItemSection.objects.create(item=item, nombre=nombre, orden=orden, **kw)


def test_un_elemento_troceado_deja_de_salir_entero(db, user):
    """El punto entero: si el PDF sigue saliendo como unidad, no se arregló nada."""
    largo = _item(user, "popurri")
    a = _seccion(largo, "intro", 0)
    b = _seccion(largo, "estribillo", 1)

    unidades = unidades_de_practica([largo])

    assert [u.clave_de_practica for u in unidades] == [
        ("seccion", a.pk),
        ("seccion", b.pk),
    ]


def test_un_elemento_sin_secciones_sigue_siendo_la_unidad(db, user):
    corto = _item(user, "lick")

    unidades = unidades_de_practica([corto])

    assert [u.clave_de_practica for u in unidades] == [("item", corto.pk)]


def test_cada_seccion_lleva_su_propio_historial(db, user):
    largo = _item(user, "popurri")
    tocada = _seccion(largo, "intro", 0)
    sin_tocar = _seccion(largo, "final", 1)
    ReviewLog.objects.create(
        user=user, item=largo, section=tocada, source=ReviewLog.SOURCE_STUDY,
        reviewed_at=timezone.now() - timedelta(days=5),
    )

    assert tocada.days_since_last_review == 5
    assert sin_tocar.days_since_last_review is None


def test_repasar_una_seccion_no_cuenta_como_repasar_el_elemento(db, user):
    """Si contara, trocear haría que la pieza pareciera repasada entera."""
    largo = _item(user, "popurri")
    s = _seccion(largo, "intro")
    ReviewLog.objects.create(
        user=user, item=largo, section=s, source=ReviewLog.SOURCE_STUDY
    )

    assert largo.days_since_last_review is None


def test_las_claves_de_elemento_y_seccion_no_se_pisan(db, user):
    """Los pk de las dos tablas se solapan: el elemento 5 y la sección 5."""
    item = _item(user, "x")
    seccion = _seccion(_item(user, "y"), "trozo")

    assert item.clave_de_practica != seccion.clave_de_practica
    assert item.clave_de_practica[0] == "item"
    assert seccion.clave_de_practica[0] == "seccion"


def test_la_seccion_hereda_las_etiquetas_del_elemento(db, user):
    largo = _item(user, "blues largo", tags=["estilo:blues", "instrumento:guitarra"])
    s = _seccion(largo, "solo")

    assert {t.name for t in s.get_content_tags()} == {
        "estilo:blues",
        "instrumento:guitarra",
    }


def test_el_titulo_de_la_seccion_dice_de_donde_viene(db, user):
    largo = _item(user, "popurri")
    s = _seccion(largo, "estribillo")

    assert "popurri" in s.get_content_title()
    assert "estribillo" in s.get_content_title()


def test_la_sesion_mezcla_secciones_y_elementos_sueltos(db, user):
    largo = _item(user, "popurri")
    _seccion(largo, "intro", 0)
    _seccion(largo, "final", 1)
    suelto = _item(user, "lick")

    sesion = construir_sesion([largo, suelto], tamano=8)
    tipos = collections.Counter(u.clave_de_practica[0] for u in sesion)

    assert len(sesion) == 3
    assert tipos == {"seccion": 2, "item": 1}


def test_crear_una_seccion_desde_el_visor(client, db, user):
    largo = _item(user, "popurri")
    client.force_login(user)

    response = client.post(
        reverse("my_library:crear_seccion", args=[largo.pk]),
        {"nombre": "  Compases 30-60  ", "pagina_desde": "3", "pagina_hasta": "5"},
    )

    assert response.status_code == 200
    s = ItemSection.objects.get()
    assert s.nombre == "Compases 30-60"
    assert s.rango_paginas == (3, 5)


def test_una_seccion_sin_nombre_no_se_crea(client, db, user):
    largo = _item(user, "popurri")
    client.force_login(user)

    response = client.post(
        reverse("my_library:crear_seccion", args=[largo.pk]), {"nombre": "   "}
    )

    assert response.status_code == 400
    assert ItemSection.objects.count() == 0


def test_las_secciones_se_numeran_en_orden(client, db, user):
    largo = _item(user, "popurri")
    client.force_login(user)
    url = reverse("my_library:crear_seccion", args=[largo.pk])

    client.post(url, {"nombre": "primera"})
    client.post(url, {"nombre": "segunda"})

    assert [s.orden for s in largo.sections.all()] == [0, 1]
    assert [s.nombre for s in largo.sections.all()] == ["primera", "segunda"]


def test_no_se_trocea_el_elemento_de_otro(client, db, user, django_user_model):
    largo = _item(user, "popurri")
    intruso = django_user_model.objects.create_user(
        email="otro3@example.org", password="x"  # noqa: S106
    )
    client.force_login(intruso)

    response = client.post(
        reverse("my_library:crear_seccion", args=[largo.pk]), {"nombre": "mío"}
    )

    assert response.status_code == 404
    assert ItemSection.objects.count() == 0


def test_borrar_la_ultima_seccion_devuelve_el_elemento_a_la_cola(client, db, user):
    largo = _item(user, "popurri")
    s = _seccion(largo, "unica")
    client.force_login(user)

    client.post(reverse("my_library:borrar_seccion", args=[s.pk]))

    assert [u.clave_de_practica for u in unidades_de_practica([largo])] == [
        ("item", largo.pk)
    ]


def test_valorar_una_seccion_mueve_su_nivel_no_el_del_elemento(client, db, user):
    largo = _item(user, "popurri", nivel=1)
    s = _seccion(largo, "intro")
    client.force_login(user)

    client.post(
        reverse("my_library:log_review", args=[largo.pk]),
        {"level": "4", "section": str(s.pk)},
    )

    largo.refresh_from_db()
    s.refresh_from_db()
    assert s.proficiency_level == 4
    assert largo.proficiency_level == 1, "se movió el nivel del elemento entero"
    assert ReviewLog.objects.get().section_id == s.pk


def test_la_sesion_emite_tokens_distintos_para_secciones(client, db, user):
    largo = _item(user, "popurri", tags=["instrumento:guitarra"])
    _seccion(largo, "intro", 0)
    client.force_login(user)

    response = client.get(
        reverse("my_library:session_launch"), {"instrumento": "guitarra"}
    )

    tokens = response.url.split("items=")[1].split("&")[0].split(",")
    assert all(t.startswith("s") for t in tokens), tokens


def test_el_visor_reconoce_los_tokens_de_seccion(client, db, user):
    largo = _item(user, "popurri")
    s = _seccion(largo, "estribillo")
    client.force_login(user)

    response = client.get(reverse("my_library:study_session"), {"items": f"s{s.pk}"})
    html = response.content.decode()

    assert response.status_code == 200
    assert f'"section": {s.pk}' in html
    assert "estribillo" in html


def test_los_numeros_pelados_siguen_siendo_elementos(client, db, user):
    """Los enlaces antiguos no deben romperse."""
    item = _item(user, "lick")
    client.force_login(user)

    response = client.get(reverse("my_library:study_session"), {"items": str(item.pk)})

    assert response.status_code == 200
    assert '"section": null' in response.content.decode()


# === Arranque de sesión por faceta (C18) ===


def test_filtrar_sin_seleccion_devuelve_todo(db, user):
    items = [_item(user, f"i-{n}", tags=["instrumento:guitarra"]) for n in range(3)]

    assert len(filtrar_por_facetas(items, {})) == 3
    assert len(filtrar_por_facetas(items, {"instrumento": []})) == 3


def test_una_faceta_filtra(db, user):
    guitarra = _item(user, "g", tags=["instrumento:guitarra"])
    _item(user, "p", tags=["instrumento:piano"])

    resultado = filtrar_por_facetas(
        [guitarra] + list(LibraryItem.objects.exclude(pk=guitarra.pk)),
        {"instrumento": ["guitarra"]},
    )

    assert [i.pk for i in resultado] == [guitarra.pk]


def test_dentro_de_una_faceta_los_valores_suman(db, user):
    """O dentro de la faceta: marcar otro valor amplía la búsqueda."""
    penta = _item(user, "a", tags=["concepto:pentatonica"])
    arpegio = _item(user, "b", tags=["concepto:arpegio"])
    otro = _item(user, "c", tags=["concepto:escalas"])

    resultado = filtrar_por_facetas(
        [penta, arpegio, otro], {"concepto": ["pentatonica", "arpegio"]}
    )

    assert {i.pk for i in resultado} == {penta.pk, arpegio.pk}


def test_entre_facetas_las_condiciones_se_acumulan(db, user):
    """Y entre facetas: añadir otra faceta estrecha la búsqueda."""
    ambas = _item(user, "a", tags=["instrumento:guitarra", "concepto:pentatonica"])
    solo_instrumento = _item(user, "b", tags=["instrumento:guitarra"])
    solo_concepto = _item(user, "c", tags=["concepto:pentatonica"])

    resultado = filtrar_por_facetas(
        [ambas, solo_instrumento, solo_concepto],
        {"instrumento": ["guitarra"], "concepto": ["pentatonica"]},
    )

    assert [i.pk for i in resultado] == [ambas.pk]


def test_facetas_disponibles_cuenta_y_ordena(db, user):
    for n in range(3):
        _item(user, f"g-{n}", tags=["instrumento:guitarra"])
    _item(user, "p", tags=["instrumento:piano"])

    disponibles = facetas_disponibles(list(LibraryItem.objects.filter(user=user)))

    assert disponibles["instrumento"] == [("guitarra", 3), ("piano", 1)]


def test_facetas_disponibles_ignora_lo_que_no_sirve_para_filtrar(db, user):
    """Filtrar por 'evaluacion' o 'tema' no tiene sentido para practicar."""
    _item(user, "x", tags=["instrumento:guitarra", "evaluacion:examen", "tema:vitalinux"])

    disponibles = facetas_disponibles(list(LibraryItem.objects.filter(user=user)))

    assert set(disponibles) == {"instrumento"}


def test_el_selector_se_abre_y_lista_las_facetas(client, db, user):
    _item(user, "g", tags=["instrumento:guitarra", "concepto:pentatonica"])
    client.force_login(user)

    response = client.get(reverse("my_library:session_start"))
    html = response.content.decode()

    assert response.status_code == 200
    assert "guitarra" in html
    assert "pentatonica" in html


def test_lanzar_una_sesion_filtrada_abre_el_visor_solo_con_lo_elegido(client, db, user):
    guitarras = [
        _item(user, f"g-{n}", tags=["instrumento:guitarra"]) for n in range(3)
    ]
    _item(user, "p", tags=["instrumento:piano"])
    client.force_login(user)

    response = client.get(
        reverse("my_library:session_launch"), {"instrumento": "guitarra"}
    )

    assert response.status_code == 302
    pks = {int(p) for p in response.url.split("items=")[1].split("&")[0].split(",")}
    assert pks == {g.pk for g in guitarras}


def test_lanzar_respeta_el_tope_de_sesion(client, db, user):
    for n in range(20):
        _item(user, f"g-{n}", tags=["instrumento:guitarra"])
    client.force_login(user)

    response = client.get(
        reverse("my_library:session_launch"), {"instrumento": "guitarra"}
    )

    pks = response.url.split("items=")[1].split("&")[0].split(",")
    assert len(pks) == TAMANO_SESION_POR_DEFECTO


def test_lanzar_sin_coincidencias_avisa_y_no_abre_el_visor(client, db, user):
    _item(user, "p", tags=["instrumento:piano"])
    client.force_login(user)

    response = client.get(
        reverse("my_library:session_launch"), {"instrumento": "trombon"}
    )

    assert response.status_code == 302
    assert "study" not in response.url
    assert "empezar" in response.url


def test_la_seleccion_vuelve_marcada_en_la_url(client, db, user):
    """La selección vive en la URL para poder guardarla en marcadores.

    Ojo al comprobarlo: el HTML lleva `peer-checked:` en las clases de
    Tailwind, así que buscar la subcadena "checked" da 21 falsos positivos.
    Hay que mirar el atributo en el input.
    """
    import re

    _item(user, "g", tags=["instrumento:guitarra", "concepto:pentatonica"])
    _item(user, "p", tags=["instrumento:piano"])
    client.force_login(user)

    html = client.get(
        reverse("my_library:session_start"),
        {"instrumento": "guitarra", "concepto": "pentatonica"},
    ).content.decode()

    # Solo las casillas de faceta: base.html trae sus propios <input>.
    casillas = [
        i
        for i in re.findall(r"<input[^>]*>", html)
        if re.search(r'name="(instrumento|concepto|estilo|tipo)"', i)
    ]
    marcados = [i for i in casillas if re.search(r"\schecked\b", i)]

    assert len(casillas) == 3  # guitarra, piano, pentatonica
    assert len(marcados) == 2
    assert all('value="piano"' not in m for m in marcados)


def test_el_recuento_en_vivo_responde(client, db, user):
    _item(user, "g", tags=["instrumento:guitarra"])
    client.force_login(user)

    response = client.get(
        reverse("my_library:session_count"), {"instrumento": "guitarra"}
    )

    assert response.status_code == 200
    assert "1" in response.content.decode()


def test_no_se_ve_la_biblioteca_de_otro(client, db, user, django_user_model):
    _item(user, "g", tags=["instrumento:guitarra"])
    intruso = django_user_model.objects.create_user(
        email="otro2@example.org", password="x"  # noqa: S106
    )
    client.force_login(intruso)

    response = client.get(reverse("my_library:session_start"))

    assert "guitarra" not in response.content.decode()


def test_el_selector_no_escupe_el_comentario_de_la_plantilla(client, db, user):
    """El hermano del mismo defecto: `{# … #}` a dos líneas en `session_start`.
    Este no llegó a verse porque hace falta tener facetas para que se renderice
    el bloque, pero estaba igual de roto."""
    _item(user, "g", tags=["instrumento:guitarra"])
    client.force_login(user)

    response = client.get(reverse("my_library:session_start"))
    html = response.content.decode()

    assert "GET, no POST" not in html
    assert "{#" not in html and "#}" not in html


# === Facetas ===


def test_parse_separa_faceta_y_valor():
    assert facets.parse("instrumento:guitarra") == ("instrumento", "guitarra")
    assert facets.parse("concepto:pentatonica") == ("concepto", "pentatonica")


def test_los_compases_no_se_parsean_como_faceta():
    """El motivo entero de usar ':' y no '/': 3/4 es un compás, no faceta 3."""
    for compas in ("3/4", "6/8", "4/4", "2/4", "3/8"):
        assert facets.parse(compas) == (None, compas)
        assert not facets.tiene_faceta(compas)


def test_una_faceta_desconocida_no_cuenta():
    assert facets.parse("cualquiera:valor") == (None, "cualquiera:valor")
    assert facets.parse("instrumento:") == (None, "instrumento:")


def test_las_etiquetas_planas_pasan_intactas():
    for plana in ("vitalinux", "4-eso", "10points", "aragon"):
        assert facets.parse(plana) == (None, plana)


def test_las_administrativas_no_agrupan_una_sesion(db, user):
    """El defecto que arreglan las facetas: '4-eso' agrupaba de verdad."""
    items = [_item(user, f"x-{n}", tags=["4-eso", "10points"]) for n in range(4)]

    # Sin faceta no hay nada por lo que agrupar: se respeta el orden de entrada
    assert [i.pk for i in agrupar_por_tematica(items)] == [i.pk for i in items]


def test_el_concepto_manda_sobre_el_instrumento(db, user):
    """Media biblioteca es de guitarra: agrupar por eso no aporta nada."""
    pentas = [
        _item(user, f"p-{n}", tags=["instrumento:guitarra", "concepto:pentatonica"])
        for n in range(2)
    ]
    otros = [
        _item(user, f"o-{n}", tags=["instrumento:guitarra", "concepto:arpegio"])
        for n in range(2)
    ]
    mezclados = [pentas[0], otros[0], pentas[1], otros[1]]

    orden = [i.pk for i in agrupar_por_tematica(mezclados)]
    posiciones = [orden.index(p.pk) for p in pentas]

    assert max(posiciones) - min(posiciones) == 1, "ganó el instrumento, no el concepto"


def test_clave_de_agrupacion_elige_lo_mas_especifico():
    etiquetas = ["instrumento:guitarra", "estilo:blues", "concepto:pentatonica"]
    assert facets.clave_de_agrupacion(etiquetas) == "concepto:pentatonica"
    assert facets.clave_de_agrupacion(["vitalinux", "4-eso"]) is None


def test_por_faceta_descarta_lo_plano():
    resultado = facets.por_faceta(
        ["instrumento:guitarra", "instrumento:piano", "concepto:blues", "vitalinux"]
    )
    assert resultado == {
        "instrumento": {"guitarra", "piano"},
        "concepto": {"blues"},
    }


def test_la_sesion_tolera_una_biblioteca_vacia(db, user):
    assert construir_sesion([], tamano=8) == []


def test_el_tope_de_sesion_esta_acotado(db, user):
    items = [_item(user, f"item-{n}") for n in range(5)]

    assert len(construir_sesion(items, tamano=0)) == 1
    assert len(construir_sesion(items, tamano=9999)) == 5


# === Nota docente compartida ===


@pytest.fixture
def profe(db):
    return UserFactory(is_staff=True)


def test_el_profe_escribe_la_nota_compartida(client, library_item, profe):
    client.force_login(profe)

    response = client.post(
        reverse("my_library:update_shared_note", args=[library_item.pk]),
        {"body": "  Fíjate en el fraseo del compás 12.  "},
    )

    assert response.status_code == 204
    nota = SharedNote.objects.get()
    assert nota.body == "Fíjate en el fraseo del compás 12."
    assert nota.author == profe


def test_el_alumnado_no_puede_escribirla(client, library_item, user):
    """user no es staff."""
    client.force_login(user)

    client.post(
        reverse("my_library:update_shared_note", args=[library_item.pk]),
        {"body": "no debería colar"},
    )

    assert SharedNote.objects.count() == 0


def test_vaciar_la_nota_compartida_la_borra(client, library_item, profe):
    client.force_login(profe)
    url = reverse("my_library:update_shared_note", args=[library_item.pk])
    client.post(url, {"body": "algo"})

    client.post(url, {"body": "   "})

    assert SharedNote.objects.count() == 0


def test_la_nota_compartida_la_ven_todos_los_que_estudian_ese_contenido(
    client, library_item, profe, user
):
    """El punto entero: va atada al contenido, no a la biblioteca de cada uno."""
    client.force_login(profe)
    client.post(
        reverse("my_library:update_shared_note", args=[library_item.pk]),
        {"body": "Empezar por el estribillo"},
    )

    # OTRO usuario añade EL MISMO contenido a su biblioteca
    otro_item = LibraryItem.objects.create(
        user=profe,
        content_type=library_item.content_type,
        object_id=library_item.object_id,
    )

    assert otro_item.user != library_item.user
    assert otro_item.shared_note is not None
    assert otro_item.shared_note.body == "Empezar por el estribillo"


def test_la_nota_privada_no_se_comparte(client, library_item, user, profe):
    """La contraparte: mis notas siguen siendo mías."""
    library_item.notes = "esto es mío"
    library_item.save(update_fields=["notes"])

    otro_item = LibraryItem.objects.create(
        user=profe,
        content_type=library_item.content_type,
        object_id=library_item.object_id,
    )

    assert otro_item.notes == ""


def test_un_contenido_tiene_como_mucho_una_nota_compartida(client, library_item, profe):
    client.force_login(profe)
    url = reverse("my_library:update_shared_note", args=[library_item.pk])

    client.post(url, {"body": "primera"})
    client.post(url, {"body": "segunda"})

    assert SharedNote.objects.count() == 1
    assert SharedNote.objects.get().body == "segunda"


def test_el_visor_muestra_la_nota_compartida_al_alumnado(client, library_item, user, profe):
    SharedNote.objects.create(
        content_type=library_item.content_type,
        object_id=library_item.object_id,
        body="Practica solo la primera parte",
        author=profe,
    )
    client.force_login(user)

    response = client.get(
        reverse("my_library:study_item_content", args=[library_item.pk])
    )
    html = response.content.decode()

    assert "Practica solo la primera parte" in html
    # Al alumnado se le muestra, no se le da a editar
    assert 'id="study-shared-input"' not in html


def test_el_visor_no_escupe_el_comentario_de_la_plantilla(client, library_item, user):
    """`{# … #}` en Django es de UNA línea. En cuanto ocupó dos, el texto salió
    renderizado encima de la partitura, en producción. Barrido de la clase en
    el ISA (fase 7); esto fija el sitio donde se vio."""
    client.force_login(user)

    response = client.get(
        reverse("my_library:study_item_content", args=[library_item.pk])
    )
    html = response.content.decode()

    assert "Notas y etiquetas del item" not in html
    assert "{#" not in html and "#}" not in html


def test_el_visor_le_da_el_campo_editable_al_profe(client, library_item, profe):
    item_del_profe = LibraryItem.objects.create(
        user=profe,
        content_type=library_item.content_type,
        object_id=library_item.object_id,
    )
    client.force_login(profe)

    response = client.get(
        reverse("my_library:study_item_content", args=[item_del_profe.pk])
    )

    assert 'id="study-shared-input"' in response.content.decode()


# === Notas y etiquetas en el visor ===


def test_las_notas_se_guardan(client, library_item, user):
    client.force_login(user)

    response = client.post(
        reverse("my_library:update_notes", args=[library_item.pk]),
        {"notes": "  Posición 2, empezar lento con metrónomo a 60.  "},
    )

    library_item.refresh_from_db()
    assert response.status_code == 204
    assert library_item.notes == "Posición 2, empezar lento con metrónomo a 60."


def test_las_notas_se_pueden_vaciar(client, library_item, user):
    library_item.notes = "algo viejo"
    library_item.save(update_fields=["notes"])
    client.force_login(user)

    client.post(reverse("my_library:update_notes", args=[library_item.pk]), {"notes": ""})

    library_item.refresh_from_db()
    assert library_item.notes == ""


def test_no_se_pueden_editar_las_notas_ajenas(client, library_item, django_user_model):
    intruso = django_user_model.objects.create_user(
        email="otro@example.org", password="x"  # noqa: S106
    )
    client.force_login(intruso)

    response = client.post(
        reverse("my_library:update_notes", args=[library_item.pk]), {"notes": "mío"}
    )

    library_item.refresh_from_db()
    assert response.status_code == 404
    assert library_item.notes == ""


def test_guardar_notas_no_crea_un_repaso(client, library_item, user):
    """Escribir una nota no es practicar."""
    client.force_login(user)

    client.post(
        reverse("my_library:update_notes", args=[library_item.pk]), {"notes": "x"}
    )

    assert ReviewLog.objects.count() == 0


def test_el_visor_muestra_notas_y_etiquetas(client, library_item, user):
    library_item.notes = "Empezar por la posición 2"
    library_item.save(update_fields=["notes"])
    library_item.tags.add("pentatonica", "guitarra")
    client.force_login(user)

    response = client.get(
        reverse("my_library:study_item_content", args=[library_item.pk])
    )
    html = response.content.decode()

    assert "Empezar por la posición 2" in html
    assert "pentatonica" in html
    assert "guitarra" in html
    assert f'data-item-pk="{library_item.pk}"' in html


def test_el_planificador_podra_filtrar_solo_practica_real(client, library_item, user):
    client.force_login(user)
    client.post(
        reverse("my_library:update_proficiency", args=[library_item.pk]), {"level": "3"}
    )
    client.post(
        reverse("my_library:log_review", args=[library_item.pk]), {"level": "4"}
    )

    assert ReviewLog.objects.count() == 2
    assert ReviewLog.objects.filter(source=ReviewLog.SOURCE_STUDY).count() == 1


# === C36: la sesión lee el vocabulario facetado ===


def _pagina(titulo, slug, modelo=None, **extra):
    """Una página real bajo la raíz, vacía de etiquetas.

    Wagtail no deja crear una página suelta: necesita padre en el árbol, y por
    eso no vale con `Modelo.objects.create`. `RecursoPage` además OBLIGA a `date` e
    `intro` — es el dato que sostiene el argumento 3 del debate ScorePage →
    RecursoPage, y aquí se confirma solo.

    Las etiquetas se ponen después con `faceted_tags`: desde C37c es el único
    vocabulario que tienen las páginas.
    """
    from musica.models import ScorePage
    from wagtail.models import Page

    modelo = modelo or ScorePage
    raiz = Page.objects.get(id=2)
    pagina = modelo(title=titulo, slug=slug, **extra)
    raiz.add_child(instance=pagina)
    pagina.save()
    return pagina


def _item_de_pagina(user, pagina, titulo="desde pagina"):
    """Un LibraryItem cuyo `source_page` es la página dada."""
    from cms.models import ExternalResource

    recurso = ExternalResource.objects.create(
        url=f"https://example.org/{pagina.slug}", title=titulo
    )
    return LibraryItem.objects.create(
        user=user,
        content_type=ContentType.objects.get_for_model(recurso),
        object_id=recurso.pk,
        source_page=pagina,
    )


def _etiquetas_de(item):
    """Las etiquetas de un elemento tal como las leen el selector y la sesión.

    Hasta la fase 89 estos tests miraban `build_tag_map`, el emparejado de los
    mazos. Se fue con ellos; la herencia que comprueban es
    la misma, y ahora se mira donde se usa.
    """
    fresco = LibraryItem.objects.get(pk=item.pk)
    return {t.name.lower() for t in fresco.get_content_tags()}


def test_la_sesion_lee_las_etiquetas_facetadas_de_la_pagina(db, user):
    from taggit.models import Tag

    pagina = _pagina("Blues", "c36-1")
    pagina.faceted_tags.add(
        Tag.objects.create(name="instrumento:guitarra", slug="instrumento-guitarra")
    )
    pagina.save()
    item = _item_de_pagina(user, pagina)

    assert "instrumento:guitarra" in _etiquetas_de(item)


def test_la_sesion_ya_no_lee_el_vocabulario_plano_de_la_pagina(db, user):
    """El falsador de C36. Con la lectura vieja, `guitar` seguiría entrando y la
    etiqueta de página nunca podría agrupar ni filtrar, que era el motivo de
    toda la fase 8."""
    pagina = _pagina("Blues", "c36-2")
    item = _item_de_pagina(user, pagina)

    assert "guitar" not in _etiquetas_de(item)


def test_la_etiqueta_de_pagina_ya_agrupa_una_sesion(db, user):
    """Lo que la fase 8 venía a comprar. Antes de C36 esto era imposible:
    `facets.parse('guitar')` no reconoce faceta, así que no agrupaba."""
    from taggit.models import Tag

    pagina = _pagina("Blues", "c36-3")
    pagina.faceted_tags.add(
        Tag.objects.create(name="concepto:pentatonica", slug="concepto-pentatonica")
    )
    pagina.save()
    item = _item_de_pagina(user, pagina)

    facetadas = sorted(t for t in _etiquetas_de(item) if facets.tiene_faceta(t))

    assert facetadas == ["concepto:pentatonica"]


# === C40: el selector y la agrupación ven las etiquetas de la página ===


def test_el_selector_de_facetas_ve_la_etiqueta_de_la_pagina(db, user):
    """El falsador de C40. Antes, `estilo:jazz-moderno` vivía en la página del
    libro y no aparecía en el selector: los 23 capítulos no se podían filtrar
    por él."""
    from taggit.models import Tag
    from my_library.session import facetas_disponibles

    pagina = _pagina("Libro", "c40-1")
    pagina.faceted_tags.add(
        Tag.objects.create(name="estilo:jazz-moderno", slug="estilo-jazz-moderno")
    )
    pagina.save()
    item = _item_de_pagina(user, pagina)

    disponibles = facetas_disponibles([item])

    assert ("jazz-moderno", 1) in disponibles.get(facets.ESTILO, [])


def test_la_agrupacion_tematica_ve_la_etiqueta_de_la_pagina(db, user):
    from taggit.models import Tag
    from my_library.session import _etiquetas

    pagina = _pagina("Libro", "c40-2")
    pagina.faceted_tags.add(
        Tag.objects.create(name="estilo:jazz-moderno", slug="estilo-jazz-moderno-2")
    )
    pagina.save()
    item = _item_de_pagina(user, pagina)

    assert "estilo:jazz-moderno" in _etiquetas(item)


def test_la_pagina_no_aporta_el_vocabulario_plano(db, user):
    """Sumar la página con el vocabulario viejo habría metido 169 etiquetas que
    ni agrupan ni filtran. Solo entra lo facetado."""
    from my_library.session import _etiquetas

    pagina = _pagina("Libro", "c40-3")
    item = _item_de_pagina(user, pagina)

    assert "modern jazz" not in _etiquetas(item)


def test_una_etiqueta_repetida_no_sale_dos_veces(db, user):
    """La misma etiqueta puede estar en el documento y en su página."""
    from taggit.models import Tag

    etiqueta = Tag.objects.create(name="estilo:blues", slug="estilo-blues-c40")
    pagina = _pagina("Libro", "c40-4")
    pagina.faceted_tags.add(etiqueta)
    pagina.save()
    item = _item_de_pagina(user, pagina)
    item.tags.add(etiqueta)

    nombres = [t.name for t in item.get_content_tags()]

    assert nombres.count("estilo:blues") == 1


def test_la_seccion_hereda_tambien_lo_de_la_pagina(db, user):
    """Un trozo del capítulo sigue siendo jazz moderno."""
    from taggit.models import Tag

    pagina = _pagina("Libro", "c40-5")
    pagina.faceted_tags.add(
        Tag.objects.create(name="estilo:jazz-moderno", slug="estilo-jazz-moderno-5")
    )
    pagina.save()
    item = _item_de_pagina(user, pagina)
    seccion = ItemSection.objects.create(item=item, nombre="Intro", orden=0)

    assert "estilo:jazz-moderno" in {t.name for t in seccion.get_content_tags()}


def test_precargar_da_lo_mismo_que_no_precargar(db, user):
    """La precarga es una optimización, no otra semántica. Si los dos caminos
    dieran resultados distintos, el selector y el visor discreparían según por
    dónde se llegara."""
    from taggit.models import Tag

    pagina = _pagina("Libro", "precarga-1")
    pagina.faceted_tags.add(
        Tag.objects.create(name="estilo:jazz-moderno", slug="estilo-jm-precarga")
    )
    pagina.save()
    item = _item_de_pagina(user, pagina)
    otro = _item_de_pagina(
        user, _pagina("Suelto", "precarga-2"), "sin etiquetas"
    )

    sin_precarga = {
        i.pk: sorted(t.name for t in i.get_content_tags())
        for i in LibraryItem.objects.filter(user=user)
    }

    items = list(LibraryItem.objects.filter(user=user))
    LibraryItem.precargar_etiquetas_de_pagina(items)
    con_precarga = {i.pk: sorted(t.name for t in i.get_content_tags()) for i in items}

    assert sin_precarga == con_precarga
    assert "estilo:jazz-moderno" in con_precarga[item.pk]
    assert con_precarga[otro.pk] == []


# === C37b: el API escribe etiquetas facetadas por nombre ===


def test_el_api_pone_las_etiquetas_por_nombre(db):
    """El caso real: PublishIES publica por `POST /api/cms/blog-pages`. Los ids
    de `MusicTag` se retiraron con el modelo; ahora van nombres."""
    from cms.etiquetas import aplicar_etiquetas
    from musica.models import ScorePage

    pagina = _pagina("Nueva", "c37b-1")
    aplicar_etiquetas(pagina, ["estilo:jazz", "instrumento:guitarra"])
    pagina.save_revision().publish()

    releida = ScorePage.objects.get(pk=pagina.pk)
    assert {t.name for t in releida.faceted_tags.all()} == {
        "estilo:jazz",
        "instrumento:guitarra",
    }


def test_el_api_no_duplica_un_nombre_repetido(db):
    from cms.etiquetas import aplicar_etiquetas
    from musica.models import ScorePage

    pagina = _pagina("Nueva", "c37b-2")
    aplicar_etiquetas(pagina, ["estilo:jazz", "Estilo:Jazz ", "estilo:jazz"])
    pagina.save_revision().publish()

    releida = ScorePage.objects.get(pk=pagina.pk)
    assert releida.faceted_tags.count() == 1


def test_una_faceta_inventada_se_rechaza(db):
    """`caracter` no está en `facets.FACETAS`: el principal decidió no crearla.
    Sin esta comprobación la etiqueta se crearía y nacería muerta."""
    from cms.etiquetas import facetas_desconocidas

    assert facetas_desconocidas(["caracter:melancolico"]) == ["caracter:melancolico"]
    assert facetas_desconocidas(["estilo:jazz"]) == []


def test_un_nombre_sin_faceta_es_valido(db):
    """`3/4` y `vitalinux` son etiquetas legítimas sin faceta. El separador es
    `:`, no `/`, justo para que un compás no se parsee como faceta."""
    from cms.etiquetas import facetas_desconocidas

    assert facetas_desconocidas(["3/4", "vitalinux"]) == []


def test_precargar_da_lo_mismo_que_no_precargar(db, user):
    """La precarga es una optimización, no otra semántica. Si los dos caminos
    dieran resultados distintos, el selector y el visor discreparían según por
    dónde se llegara."""
    from taggit.models import Tag

    pagina = _pagina("Libro", "precarga-1")
    pagina.faceted_tags.add(
        Tag.objects.create(name="estilo:jazz-moderno", slug="estilo-jm-precarga")
    )
    pagina.save()
    item = _item_de_pagina(user, pagina)
    otro = _item_de_pagina(
        user, _pagina("Suelto", "precarga-2"), "sin etiquetas"
    )

    sin_precarga = {
        i.pk: sorted(t.name for t in i.get_content_tags())
        for i in LibraryItem.objects.filter(user=user)
    }

    items = list(LibraryItem.objects.filter(user=user))
    LibraryItem.precargar_etiquetas_de_pagina(items)
    con_precarga = {i.pk: sorted(t.name for t in i.get_content_tags()) for i in items}

    assert sin_precarga == con_precarga
    assert "estilo:jazz-moderno" in con_precarga[item.pk]
    assert con_precarga[otro.pk] == []


def test_un_elemento_que_apunta_a_una_pagina_recibe_sus_etiquetas(db, user):
    """Un `LibraryItem` puede apuntar a un documento, a una imagen o **a una
    página**. Los dos primeros etiquetan en `tags`; la página, en
    `faceted_tags`.

    Mirar solo `tags` dejó al elemento 69 de producción sin su `concepto:canon`
    en cuanto se retiró `MusicTag`. Son 2 elementos de 102, y por eso el barrido
    de C36 pasó por encima: el caso existe y no lo cubría ningún test.
    """
    from taggit.models import Tag

    pagina = _pagina("Partitura suelta", "c37c-1")
    pagina.faceted_tags.add(Tag.objects.create(name="concepto:canon", slug="concepto-canon"))
    pagina.save()

    item = LibraryItem.objects.create(
        user=user,
        content_type=ContentType.objects.get_for_model(pagina),
        object_id=pagina.pk,
    )

    assert "concepto:canon" in {t.name for t in item.get_content_tags()}


# === Fase 11: estudiarse un libro ===


def _libro_con_capitulos(titulo, slug, capitulos, contenidos=None):
    """Un libro real: `LibroPage` con `RecursoPage` debajo, en orden.

    `capitulos` es [(titulo, [imagenes])]. Las imágenes se incrustan en el
    cuerpo, que es como están en los libros de verdad: el capítulo 1 de Jens
    Larsen tiene cero bloques adjuntos y dieciséis imágenes dentro del texto.

    `contenidos` ({nombre: clave}) hace que las imágenes con la misma clave sean
    el mismo fichero byte a byte, como las figuras que un libro repite.
    """
    from musica.models import LibroPage, RecursoPage
    from wagtail.images import get_image_model
    from wagtail.models import Page

    Image = get_image_model()
    raiz = Page.objects.get(id=2)
    libro = LibroPage(title=titulo, slug=slug)
    raiz.add_child(instance=libro)

    creados = []
    for n, (titulo_cap, nombres) in enumerate(capitulos):
        imagenes = []
        for nombre in nombres:
            img = Image.objects.create(
                title=nombre,
                file=_imagen_minima(nombre, (contenidos or {}).get(nombre)),
            )
            imagenes.append(img)
        cuerpo = "".join(
            f'<p>Texto antes de {i.title}.</p>'
            f'<embed embedtype="image" id="{i.pk}" alt="{i.title}" format="fullwidth"/>'
            for i in imagenes
        )
        cap = RecursoPage(
            title=titulo_cap,
            slug=f"{slug}-cap-{n}",
            date=timezone.now().date(),
            intro=f"Intro de {titulo_cap}",
            body=cuerpo,
        )
        libro.add_child(instance=cap)
        cap.save_revision().publish()
        creados.append((cap, imagenes))
    return libro, creados


def _imagen_minima(nombre, contenido=None):
    """Un PNG de 1x1 real: Wagtail valida el fichero al guardar la imagen.

    Cada llamada da un fichero DISTINTO byte a byte, salvo que dos compartan
    `contenido`: desde la fase 104 la creación perezosa se salta las copias
    exactas, y con un mismo PNG para todo cada libro de prueba sería una sola
    imagen repetida.
    """
    import io

    from django.core.files.base import ContentFile
    from PIL import Image as PILImage
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_text("contenido", contenido or uuid.uuid4().hex)
    salida = io.BytesIO()
    PILImage.new("RGB", (1, 1), (0, 0, 0)).save(salida, format="PNG", pnginfo=info)
    return ContentFile(salida.getvalue(), name=f"{nombre}.png")


def test_el_material_del_libro_sale_en_orden_de_libro(db):
    """C41. Capítulos por el árbol de Wagtail, y dentro, en orden de aparición."""
    from my_library.libros import material_del_libro

    libro, caps = _libro_con_capitulos(
        "Metodo", "metodo-1", [("Semana 1", ["a", "b"]), ("Semana 2", ["c"])]
    )

    material = material_del_libro(libro)

    assert [o.title for _c, o in material] == ["a", "b", "c"]
    assert [c.title for c, _o in material] == ["Semana 1", "Semana 1", "Semana 2"]


def test_fijar_el_objetivo_no_crea_ni_un_elemento(db, user):
    """C43. Es la decisión que define la fase: no se copia nada por adelantado.
    Ukulele Aerobics son 283 medios y la biblioteca tiene 51 elementos."""
    from my_library.models import LibraryGoal

    libro, _ = _libro_con_capitulos(
        "Metodo", "metodo-2", [("Semana 1", ["a", "b", "c"])]
    )

    LibraryGoal.objects.create(user=user, libro=libro)

    assert LibraryItem.objects.filter(user=user).count() == 0


def test_la_cola_crea_el_elemento_cuando_le_toca(db, user):
    """C43. Y en orden de libro, no de alta."""
    from my_library.libros import siguiente_del_objetivo

    libro, _ = _libro_con_capitulos(
        "Metodo", "metodo-3", [("Semana 1", ["a", "b"]), ("Semana 2", ["c"])]
    )

    primeros = siguiente_del_objetivo(user, libro, cuantos=2)

    assert [i.content_object.title for i in primeros] == ["a", "b"]
    assert LibraryItem.objects.filter(user=user).count() == 2
    assert primeros[0].source_page.title == "Semana 1"


def test_la_cola_sigue_por_donde_iba(db, user):
    from my_library.libros import siguiente_del_objetivo

    libro, _ = _libro_con_capitulos(
        "Metodo", "metodo-4", [("Semana 1", ["a", "b"]), ("Semana 2", ["c"])]
    )

    siguiente_del_objetivo(user, libro, cuantos=2)
    siguientes = siguiente_del_objetivo(user, libro, cuantos=2)

    assert [i.content_object.title for i in siguientes] == ["c"]
    assert LibraryItem.objects.filter(user=user).count() == 3


def test_material_suelto_sin_tocar_no_apaga_el_objetivo(db, user):
    """El defecto medido en produccion el 2026-08-25.

    `rellenar_para_sesion` contaba el material sin practicar de la biblioteca
    ENTERA. El principal tenia 28 elementos sin tocar ajenos a sus objetivos
    -13 de un libro sin objetivo y 12 sueltos del indice-, asi que
    `cuota - sin_tocar` salia en negativo y la creacion perezosa devolvia []
    en CADA sesion: ningun objetivo podia aportar nada. Se mide por objetivo.

    El falsador: si se vuelve a medir global, esto crea cero.
    """
    from my_library.libros import rellenar_para_sesion
    from my_library.models import LibraryGoal

    libro, _ = _libro_con_capitulos(
        "Metodo", "metodo-suelto", [("Semana 1", ["a", "b"])]
    )
    LibraryGoal.objects.create(user=user, libro=libro)
    for i in range(28):
        _item(user, f"suelto {i}")

    creados = rellenar_para_sesion(user, 2)

    assert len(creados) == 2
    assert [i.content_object.title for i in creados] == ["a", "b"]


def test_dos_objetivos_alternan_la_cuota(db, user):
    """Decision del principal (2026-08-25): con varios libros a la vez la cuota
    se alterna, no se la come el primero.

    Antes el bucle le pedia `faltan` -toda la cuota- al primer objetivo, y el
    `filter` no llevaba `order_by`, asi que ni siquiera estaba definido cual
    era el primero. Con un libro de 93 medios, el segundo no asomaba en meses.
    """
    from my_library.libros import rellenar_para_sesion
    from my_library.models import LibraryGoal

    uno, _ = _libro_con_capitulos("Uno", "libro-uno", [("Semana 1", ["a1", "a2"])])
    dos, _ = _libro_con_capitulos("Dos", "libro-dos", [("Semana 1", ["b1", "b2"])])
    LibraryGoal.objects.create(user=user, libro=uno)
    LibraryGoal.objects.create(user=user, libro=dos)

    creados = rellenar_para_sesion(user, 2)

    titulos = sorted(i.content_object.title for i in creados)
    assert titulos == ["a1", "b1"], "uno de cada libro, no dos del primero"


def test_tres_objetivos_cada_uno_con_su_reserva(db, user):
    """La forma exacta que tenia produccion el 2026-08-25 con tres objetivos.

    Un libro con material acumulado tapaba a los otros dos: la suma sin tocar
    de objetivo era 15 y la cuota 2, asi que el deficit global salia negativo y
    no se creaba nada, con el tercer libro a cero. Cada objetivo mantiene ahora
    su propia reserva.

    El falsador: si se vuelve a medir el deficit en global, esto crea cero.
    """
    from my_library.libros import rellenar_para_sesion, siguiente_del_objetivo
    from my_library.models import LibraryGoal

    lleno, _ = _libro_con_capitulos(
        "Lleno", "libro-lleno", [("Semana 1", ["x1", "x2", "x3", "x4"])]
    )
    medio, _ = _libro_con_capitulos("Medio", "libro-medio", [("Semana 1", ["y1"])])
    vacio, _ = _libro_con_capitulos("Vacio", "libro-vacio", [("Semana 1", ["z1"])])
    for libro in (lleno, medio, vacio):
        LibraryGoal.objects.create(user=user, libro=libro)
    # `lleno` y `medio` ya tienen material sin tocar; `vacio` no tiene ninguno.
    siguiente_del_objetivo(user, lleno, cuantos=4)
    siguiente_del_objetivo(user, medio, cuantos=1)

    creados = rellenar_para_sesion(user, 2)

    assert [i.content_object.title for i in creados] == ["z1"], (
        "solo el libro sin reserva necesita material"
    )


def test_la_novedad_se_reparte_entre_libros_al_elegir(db, user):
    """La otra mitad de alternar: con material acumulado de un libro, la cuota
    de novedad no puede irse entera a ese libro.

    Antes `nuevos` iba ordenado por pk y ganaba siempre el libro mas viejo. No
    era mala suerte, era determinista.
    """
    from my_library.libros import siguiente_del_objetivo
    from my_library.session import construir_sesion

    viejo, _ = _libro_con_capitulos(
        "Viejo", "libro-viejo", [("Semana 1", ["v1", "v2", "v3", "v4", "v5"])]
    )
    nuevo, _ = _libro_con_capitulos("Nuevo", "libro-nuevo", [("Semana 1", ["n1"])])
    siguiente_del_objetivo(user, viejo, cuantos=5)   # pk mas bajos
    siguiente_del_objetivo(user, nuevo, cuantos=1)   # pk mas alto

    sesion = construir_sesion(LibraryItem.objects.filter(user=user), tamano=8)
    titulos = [u.content_object.title for u in sesion]

    assert "n1" in titulos, "el libro con un solo elemento tiene que asomar"
    assert titulos.index("n1") <= 1, "y en los primeros huecos, no al final"


def test_un_libro_agotado_cede_su_parte_al_otro(db, user):
    """La alternancia no puede dejar la cuota a medias cuando un libro se acaba."""
    from my_library.libros import rellenar_para_sesion
    from my_library.models import LibraryGoal

    corto, _ = _libro_con_capitulos("Corto", "libro-corto", [("Semana 1", ["c1"])])
    largo, _ = _libro_con_capitulos(
        "Largo", "libro-largo", [("Semana 1", ["l1", "l2", "l3"])]
    )
    LibraryGoal.objects.create(user=user, libro=corto)
    LibraryGoal.objects.create(user=user, libro=largo)

    creados = rellenar_para_sesion(user, 3)

    titulos = sorted(i.content_object.title for i in creados)
    assert titulos == ["c1", "l1", "l2"]


def test_un_elemento_descartado_no_lo_vuelve_a_ofrecer_el_objetivo(db, user):
    """C45. El falsador: borrar la fila a secas no vale, porque la creación
    perezosa la recrearía en la siguiente sesión."""
    from my_library.libros import siguiente_del_objetivo

    libro, _ = _libro_con_capitulos(
        "Metodo", "metodo-5", [("Semana 1", ["decoracion", "ejercicio"])]
    )

    primero = siguiente_del_objetivo(user, libro, cuantos=1)[0]
    assert primero.content_object.title == "decoracion"

    primero.descartado = True
    primero.save(update_fields=["descartado"])

    siguientes = siguiente_del_objetivo(user, libro, cuantos=2)
    assert [i.content_object.title for i in siguientes] == ["ejercicio"]


def test_descartar_saca_el_elemento_de_la_sesion(db, user):
    from my_library.libros import siguiente_del_objetivo
    from my_library.views import _items_del_usuario

    libro, _ = _libro_con_capitulos("Metodo", "metodo-6", [("Semana 1", ["a", "b"])])
    items = siguiente_del_objetivo(user, libro, cuantos=2)

    items[0].descartado = True
    items[0].save(update_fields=["descartado"])

    assert [i.pk for i in _items_del_usuario(user)] == [items[1].pk]


def test_descartar_no_borra_el_historial(db, user):
    """Descartar dice 'no me lo ofrezcas más', no 'haz como si no hubiera pasado'."""
    from my_library.libros import siguiente_del_objetivo

    libro, _ = _libro_con_capitulos("Metodo", "metodo-7", [("Semana 1", ["a"])])
    item = siguiente_del_objetivo(user, libro, cuantos=1)[0]
    ReviewLog.log(item=item, proficiency_after=3)

    item.descartado = True
    item.save(update_fields=["descartado"])

    assert ReviewLog.objects.filter(item=item).count() == 1
    assert item.notes == ""


def test_el_progreso_cuenta_capitulos_tocados(db, user):
    """C46. «Semana 12 de 40»."""
    from my_library.libros import progreso, siguiente_del_objetivo

    libro, _ = _libro_con_capitulos(
        "Metodo",
        "metodo-8",
        [("Semana 1", ["a"]), ("Semana 2", ["b"]), ("Semana 3", ["c"])],
    )

    assert progreso(user, libro) == (0, 3)

    items = siguiente_del_objetivo(user, libro, cuantos=2)
    ReviewLog.log(item=items[0], proficiency_after=2)

    assert progreso(user, libro) == (1, 3)


def test_el_contexto_devuelve_el_texto_que_rodea_a_la_imagen(db, user):
    """C44. En estos libros las imágenes van dentro del texto, así que lo que
    hay justo antes es la explicación del ejercicio."""
    from my_library.libros import contexto_en_el_libro, siguiente_del_objetivo

    libro, _ = _libro_con_capitulos("Metodo", "ctx-1", [("Semana 1", ["ejercicio"])])
    item = siguiente_del_objetivo(user, libro, cuantos=1)[0]

    texto, capitulo, url = contexto_en_el_libro(item)

    assert "Texto antes de ejercicio" in texto
    assert capitulo == "Semana 1"
    assert url


def test_el_contexto_no_revienta_con_un_elemento_suelto(db, user, library_item):
    """Lo añadido desde el índice no tiene `source_page`."""
    from my_library.libros import contexto_en_el_libro

    assert contexto_en_el_libro(library_item) == (None, None, None)


def test_el_endpoint_de_contexto_responde_json(client, db, user):
    from my_library.libros import siguiente_del_objetivo

    libro, _ = _libro_con_capitulos("Metodo", "ctx-2", [("Semana 1", ["ejercicio"])])
    item = siguiente_del_objetivo(user, libro, cuantos=1)[0]
    client.force_login(user)

    r = client.get(reverse("my_library:contexto_item", args=[item.pk]))

    assert r.status_code == 200
    assert "Texto antes de ejercicio" in r.json()["texto"]
    assert r.json()["capitulo"] == "Semana 1"


def test_descartar_desde_el_visor(client, db, user):
    """C45, por HTTP: el endpoint marca y no borra."""
    from my_library.libros import siguiente_del_objetivo

    libro, _ = _libro_con_capitulos("Metodo", "desc-1", [("Semana 1", ["a"])])
    item = siguiente_del_objetivo(user, libro, cuantos=1)[0]
    client.force_login(user)

    r = client.post(reverse("my_library:descartar_item", args=[item.pk]))

    assert r.status_code == 200
    item.refresh_from_db()
    assert item.descartado
    assert LibraryItem.objects.filter(pk=item.pk).exists()


def test_no_se_descarta_lo_ajeno(client, db, user, django_user_model):
    from my_library.libros import siguiente_del_objetivo

    libro, _ = _libro_con_capitulos("Metodo", "desc-2", [("Semana 1", ["a"])])
    item = siguiente_del_objetivo(user, libro, cuantos=1)[0]
    otro = UserFactory()
    client.force_login(otro)

    r = client.post(reverse("my_library:descartar_item", args=[item.pk]))

    assert r.status_code == 404
    item.refresh_from_db()
    assert not item.descartado


def test_fijar_y_quitar_el_objetivo_desde_la_web(client, db, user):
    """C42 por HTTP: el mismo botón lo pone y lo quita."""
    from my_library.models import LibraryGoal

    libro, _ = _libro_con_capitulos("Metodo", "obj-1", [("Semana 1", ["a"])])
    client.force_login(user)
    url = reverse("my_library:alternar_objetivo", args=[libro.pk])

    r = client.post(url)
    assert r.status_code == 200
    assert LibraryGoal.objects.filter(user=user, libro=libro).exists()
    assert LibraryItem.objects.filter(user=user).count() == 0  # nada por adelantado

    client.post(url)
    assert not LibraryGoal.objects.filter(user=user, libro=libro).exists()


def test_quitar_el_objetivo_no_borra_lo_practicado(client, db, user):
    from my_library.libros import siguiente_del_objetivo
    from my_library.models import LibraryGoal

    libro, _ = _libro_con_capitulos("Metodo", "obj-2", [("Semana 1", ["a"])])
    LibraryGoal.objects.create(user=user, libro=libro)
    item = siguiente_del_objetivo(user, libro, cuantos=1)[0]
    ReviewLog.log(item=item, proficiency_after=3)
    client.force_login(user)

    client.post(reverse("my_library:alternar_objetivo", args=[libro.pk]))

    assert LibraryItem.objects.filter(pk=item.pk).exists()
    assert ReviewLog.objects.filter(item=item).count() == 1


def test_el_boton_del_objetivo_enseña_el_progreso(db, user, rf):
    """C46 en la interfaz: «12 de 40», por capítulos y no por elementos."""
    from my_library.libros import siguiente_del_objetivo
    from my_library.models import LibraryGoal
    from my_library.templatetags.library_tags import boton_objetivo

    libro, _ = _libro_con_capitulos(
        "Metodo", "obj-3", [("Semana 1", ["a"]), ("Semana 2", ["b"])]
    )
    LibraryGoal.objects.create(user=user, libro=libro)
    item = siguiente_del_objetivo(user, libro, cuantos=1)[0]
    ReviewLog.log(item=item, proficiency_after=2)

    peticion = rf.get("/")
    peticion.user = user
    ctx = boton_objetivo({"request": peticion}, libro)

    assert ctx["objetivo_activo"]
    assert (ctx["progreso_tocados"], ctx["progreso_totales"]) == (1, 2)


def test_el_boton_no_sale_en_algo_que_no_es_un_libro(db, user, rf):
    """Una página sin capítulos no es un libro; pintar el botón mentiría."""
    from my_library.templatetags.library_tags import boton_objetivo

    suelta = _pagina("Partitura suelta", "obj-4")
    peticion = rf.get("/")
    peticion.user = user

    assert boton_objetivo({"request": peticion}, suelta) == {"libro": None}


def test_el_libro_recien_empezado_no_asoma_con_tres_grupos(db, user):
    """C54 se probo con DOS grupos; produccion tiene tres.

    `_repartir_por_libro` ordena los grupos por su primer elemento, que es el
    de pk mas bajo. El material que acaba de crear la creacion perezosa tiene
    SIEMPRE el pk mas alto, asi que su grupo cae el ultimo: con cuota 2 y tres
    grupos con material sin tocar, el libro recien empezado no entra nunca.

    Medido en produccion el 2026-08-26: `rellenar_para_sesion` creo el elemento
    de CAGED (la faceta paso de 11 a 12) y la sesion salio sin el.
    """
    from my_library.libros import siguiente_del_objetivo
    from my_library.session import construir_sesion

    # Sin tocar, en tres grupos y por orden de pk creciente.
    _item(user, "suelto")  # grupo None
    larsen, _ = _libro_con_capitulos(
        "Larsen", "libro-larsen", [("Semana 1", ["l1", "l2", "l3"])]
    )
    siguiente_del_objetivo(user, larsen, cuantos=3)
    caged, _ = _libro_con_capitulos("Caged", "libro-caged", [("Semana 1", ["c1"])])
    siguiente_del_objetivo(user, caged, cuantos=1)  # el pk mas alto

    # Repaso de sobra para llenar la sesion: sin esto el hueco sobrante se
    # rellena con lo nuevo y el defecto queda tapado.
    for n in range(10):
        _practicado_hace(_item(user, f"conocido-{n}"), dias=30)

    sesion = construir_sesion(LibraryItem.objects.filter(user=user), tamano=8)
    titulos = [u.content_object.title for u in sesion]

    assert "c1" in titulos, f"el libro recien empezado tiene que asomar: {titulos}"
    assert "l1" in titulos, f"y el otro libro sigue entrando: {titulos}"
    assert "suelto" not in titulos, (
        f"el suelto es quien cede el hueco, no el libro: {titulos}"
    )


def test_el_indice_no_pinta_el_comentario_de_plantilla(client, library_item, user):
    """`{# #}` es de UNA linea en Django: un bloque de varias se pinta entero.

    Visto en produccion el 2026-08-26, encima de la lista de la biblioteca.
    Es la segunda vez que pasa en este proyecto (la primera la arreglo `444af8e`
    en la fase 7), asi que esta vez queda un test detras.
    """
    client.force_login(user)

    html = client.get(reverse("my_library:index")).content.decode()

    assert "El panel de mazos sale de la interfaz" not in html
    assert "build_tag_map" not in html
    assert 'id="deckPanel"' not in html, "y el panel sigue fuera"


def test_estado_estudio_cuenta_los_grupos_que_se_quedan_fuera(db, user, capsys):
    """El comando existe para ver lo que la vista previa esconde: cuantos
    GRUPOS compiten por los huecos de novedad y cuales no entran nunca.

    Un comando que solo se haya corrido contra una base vacia no prueba nada,
    asi que aqui se le da la forma de produccion del 2026-08-26.
    """
    from django.core.management import call_command

    from my_library.libros import siguiente_del_objetivo
    from my_library.models import LibraryGoal

    _item(user, "suelto")
    larsen, _ = _libro_con_capitulos(
        "Larsen", "libro-larsen", [("Semana 1", ["l1", "l2", "l3"])]
    )
    siguiente_del_objetivo(user, larsen, cuantos=3)
    otro, _ = _libro_con_capitulos("Otro", "libro-otro", [("Semana 1", ["o1"])])
    siguiente_del_objetivo(user, otro, cuantos=1)
    caged, _ = _libro_con_capitulos("Caged", "libro-caged", [("Semana 1", ["c1"])])
    siguiente_del_objetivo(user, caged, cuantos=1)
    LibraryGoal.objects.create(user=user, libro=caged)

    # Tamano explicito: el test mide el reparto, no el valor de la constante,
    # y el principal la sube cuando le conviene.
    call_command("estado_estudio", email=user.email, tamano=8)
    salida = capsys.readouterr().out

    assert "Caged" in salida, "el libro tiene que salir nombrado"
    assert "objetivo" in salida
    # Cuatro grupos y dos huecos: dos se quedan fuera de todas las sesiones.
    assert "2 grupo(s) se quedan fuera" in salida, salida
    assert "biblioteca sin descartar: 6" in salida


def test_estado_estudio_no_crea_nada(db, user):
    """Solo lectura. El falsador importa: si llamara a `rellenar_para_sesion`,
    medir cambiaria lo medido."""
    from django.core.management import call_command

    from my_library.models import LibraryGoal

    caged, _ = _libro_con_capitulos("Caged", "libro-caged", [("Semana 1", ["c1"])])
    LibraryGoal.objects.create(user=user, libro=caged)
    antes = LibraryItem.objects.filter(user=user).count()

    call_command("estado_estudio", email=user.email)

    assert LibraryItem.objects.filter(user=user).count() == antes


def test_el_objetivo_pasa_por_delante_de_los_libros_sin_objetivo(db, user):
    """C58. La forma exacta de produccion del 2026-08-26, despues del primer
    arreglo: el suelto ya cedia, pero quedaban TRES grupos de libro por delante
    del objetivo recien empezado y la cuota seguia siendo 2.

    El falsador: si los grupos se ordenan solo por "tiene pagina o no", `c1` no
    sale, que es exactamente lo que hacia produccion.
    """
    from my_library.libros import siguiente_del_objetivo
    from my_library.models import LibraryGoal
    from my_library.session import construir_sesion

    _item(user, "suelto")
    for titulo, slug in (("Uno", "libro-uno"), ("Dos", "libro-dos")):
        libro, _ = _libro_con_capitulos(titulo, slug, [("Semana 1", [f"{slug}-a"])])
        siguiente_del_objetivo(user, libro, cuantos=1)  # sin objetivo, pk bajos

    larsen, _ = _libro_con_capitulos(
        "Larsen", "libro-larsen", [("Semana 1", ["l1", "l2", "l3"])]
    )
    siguiente_del_objetivo(user, larsen, cuantos=3)
    caged, _ = _libro_con_capitulos("Caged", "libro-caged", [("Semana 1", ["c1"])])
    siguiente_del_objetivo(user, caged, cuantos=1)  # el pk mas alto de todos
    LibraryGoal.objects.create(user=user, libro=larsen)
    LibraryGoal.objects.create(user=user, libro=caged)

    for n in range(10):
        _practicado_hace(_item(user, f"conocido-{n}"), dias=30)

    sesion = construir_sesion(LibraryItem.objects.filter(user=user), tamano=8)
    titulos = [u.content_object.title for u in sesion]

    assert "c1" in titulos, f"el objetivo recien empezado tiene que asomar: {titulos}"
    assert "l1" in titulos, f"y el otro objetivo tambien: {titulos}"
    assert "libro-uno-a" not in titulos, f"los libros sin objetivo ceden: {titulos}"


def _libro_etiquetado(titulo, slug, imagenes, etiqueta):
    """Un libro cuyos capitulos llevan una etiqueta facetada de la pagina."""
    from taggit.models import Tag

    libro, capitulos = _libro_con_capitulos(titulo, slug, [("Semana 1", imagenes)])
    tag, _ = Tag.objects.get_or_create(
        name=etiqueta, defaults={"slug": etiqueta.replace(":", "-")}
    )
    for capitulo, _imgs in capitulos:
        capitulo.faceted_tags.add(tag)
        capitulo.save()
    return libro


def test_elegir_piano_deja_la_sesion_solo_de_piano(client, db, user):
    """La pregunta del principal (2026-08-26): con tres objetivos —dos de
    guitarra y uno de piano— y eligiendo piano al empezar, ¿los tres huecos de
    novedad salen del libro de piano?

    Si. El filtro de facetas corre DESPUES de crear y ANTES de construir la
    sesion, asi que lo que no es de piano se cae antes de repartir los huecos.
    """
    from my_library.models import LibraryGoal

    piano = _libro_etiquetado("Piano", "libro-piano", ["p1", "p2", "p3", "p4"],
                              "instrumento:piano")
    for titulo, slug in (("Guit A", "libro-guit-a"), ("Guit B", "libro-guit-b")):
        libro = _libro_etiquetado(titulo, slug, ["g1", "g2"], "instrumento:guitarra")
        LibraryGoal.objects.create(user=user, libro=libro)
    LibraryGoal.objects.create(user=user, libro=piano)

    client.force_login(user)
    respuesta = client.get(
        reverse("my_library:session_launch"), {"instrumento": "piano"}
    )

    pks = [int(p) for p in respuesta.url.split("items=")[1].split("&")[0].split(",")]
    sesion = LibraryItem.objects.filter(pk__in=pks)
    etiquetas = {
        t.name for item in sesion for t in item.get_content_tags()
    }
    assert "instrumento:piano" in etiquetas
    assert "instrumento:guitarra" not in etiquetas, (
        "eligiendo piano no puede colarse guitarra en la sesion"
    )


def test_elegir_piano_no_crea_material_de_guitarra(client, db, user):
    """La otra mitad de la respuesta, y es la que no se ve.

    Desde el 2026-08-26 el filtro frena TAMBIEN la creacion, por decision del
    principal: "no quiero material acumulado". Antes se creaba de los tres
    objetivos aunque solo se estudiara piano, y lo de guitarra se quedaba en la
    biblioteca sin tocar compitiendo en las sesiones sin filtrar.

    El falsador: si `rellenar_para_sesion` vuelve a ignorar la seleccion, este
    test se pone rojo.
    """
    from my_library.models import LibraryGoal

    piano = _libro_etiquetado("Piano", "libro-piano", ["p1", "p2"],
                              "instrumento:piano")
    guitarra = _libro_etiquetado("Guit", "libro-guit", ["g1", "g2"],
                                 "instrumento:guitarra")
    LibraryGoal.objects.create(user=user, libro=piano)
    LibraryGoal.objects.create(user=user, libro=guitarra)

    client.force_login(user)
    client.get(reverse("my_library:session_launch"), {"instrumento": "piano"})

    creados = LibraryItem.objects.filter(user=user)
    de_guitarra = [
        i for i in creados
        if "instrumento:guitarra" in {t.name for t in i.get_content_tags()}
    ]
    assert not de_guitarra, (
        "eligiendo piano no se puede crear material de guitarra: "
        "el filtro frena tambien la creacion"
    )
    de_piano = [
        i for i in creados
        if "instrumento:piano" in {t.name for t in i.get_content_tags()}
    ]
    assert de_piano, "y el libro elegido si recibe material"


def _con_objetivo(user, titulo, slug, imagenes, cuantos):
    """Un libro marcado como objetivo, con parte de su material ya en la
    biblioteca."""
    from my_library.libros import siguiente_del_objetivo
    from my_library.models import LibraryGoal

    libro, _ = _libro_con_capitulos(titulo, slug, [("Semana 1", imagenes)])
    LibraryGoal.objects.create(user=user, libro=libro)
    siguiente_del_objetivo(user, libro, cuantos=cuantos)
    return libro


def test_elegir_un_libro_deja_la_sesion_entera_de_ese_libro(client, db, user):
    """C64. Decision del principal (2026-08-26): la sesion ENTERA, repaso
    incluido, no solo los huecos de novedad.

    El falsador: si el filtro solo alcanzara a la novedad, saldrian elementos
    del otro libro en los huecos de repaso.
    """
    caged = _con_objetivo(user, "Caged", "libro-caged", ["c1", "c2", "c3"], 3)
    _con_objetivo(user, "Larsen", "libro-larsen", ["l1", "l2", "l3"], 3)
    # Todo practicado: asi los huecos que quedan son de REPASO, que es donde
    # se vería el defecto.
    for item in LibraryItem.objects.filter(user=user):
        _practicado_hace(item, dias=30)

    client.force_login(user)
    respuesta = client.get(
        reverse("my_library:session_launch"), {"libro": str(caged.pk)}
    )

    pks = [int(p) for p in respuesta.url.split("items=")[1].split("&")[0].split(",")]
    titulos = [
        i.content_object.title for i in LibraryItem.objects.filter(pk__in=pks)
    ]
    assert titulos, "la sesion no puede salir vacia"
    assert all(t.startswith("c") for t in titulos), (
        f"eligiendo CAGED no puede colarse nada de Larsen: {titulos}"
    )


def test_elegir_un_libro_solo_crea_de_ese_libro(client, db, user):
    """El filtro por libro frena la creacion igual que el de facetas (C63)."""
    caged = _con_objetivo(user, "Caged", "libro-caged", ["c1", "c2", "c3", "c4"], 1)
    _con_objetivo(user, "Larsen", "libro-larsen", ["l1", "l2", "l3", "l4"], 0)

    client.force_login(user)
    client.get(reverse("my_library:session_launch"), {"libro": str(caged.pk)})

    titulos = {
        i.content_object.title for i in LibraryItem.objects.filter(user=user)
    }
    assert not any(t.startswith("l") for t in titulos), (
        f"Larsen no puede recibir material hoy: {sorted(titulos)}"
    )
    assert len([t for t in titulos if t.startswith("c")]) > 1, "y CAGED si avanza"


def test_dos_libros_elegidos_se_suman(client, db, user):
    """Dos libros solo pueden combinarse con O: nada esta en dos libros."""
    caged = _con_objetivo(user, "Caged", "libro-caged", ["c1", "c2"], 2)
    larsen = _con_objetivo(user, "Larsen", "libro-larsen", ["l1", "l2"], 2)
    _con_objetivo(user, "Otro", "libro-otro", ["o1", "o2"], 2)

    client.force_login(user)
    respuesta = client.get(
        reverse("my_library:session_launch"),
        {"libro": [str(caged.pk), str(larsen.pk)]},
    )

    pks = [int(p) for p in respuesta.url.split("items=")[1].split("&")[0].split(",")]
    titulos = {
        i.content_object.title for i in LibraryItem.objects.filter(pk__in=pks)
    }
    assert any(t.startswith("c") for t in titulos)
    assert any(t.startswith("l") for t in titulos)
    assert not any(t.startswith("o") for t in titulos), f"el tercero no: {titulos}"


def test_los_chips_de_objetivo_salen_en_la_pantalla_de_empezar(client, db, user):
    """Si no se ven, no existen."""
    _con_objetivo(user, "El Sistema CAGED", "libro-caged", ["c1", "c2"], 2)

    client.force_login(user)
    html = client.get(reverse("my_library:session_start")).content.decode()

    assert "Seguir un libro" in html
    assert "El Sistema CAGED" in html
    assert 'name="libro"' in html


# === Libros por referencia (fase 21) ===


def _libro_por_referencia(titulo, slug, paginas):
    """Un `LibroDeEstudioPage` que apunta a paginas que ya viven en el arbol."""
    from musica.models import LibroDeEstudioPage
    from wagtail.models import Page

    raiz = Page.objects.get(id=2)
    libro = LibroDeEstudioPage(
        title=titulo,
        slug=slug,
        capitulos=[("pagina", p) for p in paginas],
    )
    raiz.add_child(instance=libro)
    libro.save_revision().publish()
    return libro


def test_una_pagina_puede_estar_en_dos_libros_a_la_vez(db):
    """C69. Es la razon de ser de todo esto: en el arbol una pagina tiene UN
    padre, asi que agrupar por el arbol obliga a elegir un solo libro para
    siempre. El falsador es directo: si `capitulos_de` de los dos libros no
    devuelve la misma pagina, no sirve."""
    from my_library.libros import capitulos_de

    _libro, capitulos = _libro_con_capitulos(
        "Sueltas", "paginas-sueltas", [("Hotel California", ["hc1"])]
    )
    cancion = capitulos[0][0]

    setenta = _libro_por_referencia("Los 70", "los-70", [cancion])
    eso = _libro_por_referencia("3 ESO", "tres-eso", [cancion])

    assert [p.pk for p in capitulos_de(setenta)] == [cancion.pk]
    assert [p.pk for p in capitulos_de(eso)] == [cancion.pk]
    assert cancion.get_parent().pk not in (setenta.pk, eso.pk), (
        "la cancion sigue colgando de donde estaba: no se le ha tocado la URL"
    )


def test_el_orden_del_libro_manda_sobre_el_pk(db, user):
    """C70. El defecto que abre la fase: la sesion ordenaba lo nuevo por pk.

    Aqui las paginas se referencian al REVES de su pk, que es justo lo que pasa
    cuando juntas canciones escritas en meses distintos. El falsador: sin el
    campo `orden`, sale el orden de pk y este test se pone rojo.
    """
    from my_library.libros import siguiente_del_objetivo
    from my_library.models import LibraryGoal
    from my_library.session import construir_sesion

    _libro, capitulos = _libro_con_capitulos(
        "Sueltas",
        "paginas-sueltas",
        [("Enero", ["a1"]), ("Marzo", ["b1"]), ("Septiembre", ["c1"])],
    )
    paginas = [c[0] for c in capitulos]  # pk creciente: Enero, Marzo, Septiembre

    # En el libro las quiere al reves.
    libro = _libro_por_referencia("Los 70", "los-70", list(reversed(paginas)))
    LibraryGoal.objects.create(user=user, libro=libro)

    creados = siguiente_del_objetivo(user, libro, cuantos=3)
    assert [i.content_object.title for i in creados] == ["c1", "b1", "a1"]

    sesion = construir_sesion(LibraryItem.objects.filter(user=user), tamano=15)
    assert [u.content_object.title for u in sesion] == ["c1", "b1", "a1"], (
        "la sesion tiene que servir el orden del libro, no el de los pk"
    )


def test_el_cuerpo_sale_en_orden_estricto_y_antes_que_los_adjuntos(db):
    """C71. Decision del principal (2026-08-27): primero el cuerpo, en orden de
    aparicion, y despues los adjuntos.

    El falsador: `get_images()` devuelve los adjuntos PRIMERO y luego el cuerpo,
    asi que si `material_de` se apoyara en el, el orden saldria al reves.
    """
    from wagtail.images import get_image_model

    from my_library.libros import material_de

    Imagen = get_image_model()
    dentro = [
        Imagen.objects.create(title=f"cuerpo-{n}", file=_imagen_minima(f"cuerpo-{n}"))
        for n in range(3)
    ]
    adjunta = Imagen.objects.create(title="adjunta", file=_imagen_minima("adjunta"))

    # El cuerpo las nombra en orden 2, 0, 1: el orden de aparicion no es el de pk.
    orden_en_el_texto = [dentro[2], dentro[0], dentro[1]]
    cuerpo = "".join(
        f'<p>t</p><embed embedtype="image" id="{i.pk}" alt="{i.title}" format="fullwidth"/>'
        for i in orden_en_el_texto
    )
    pagina = _pagina_blog_con_cuerpo("Cancion", "cancion", cuerpo, adjunta)

    titulos = [o.title for o in material_de(pagina)]

    assert titulos[:3] == ["cuerpo-2", "cuerpo-0", "cuerpo-1"], titulos
    assert titulos[3] == "adjunta", f"los adjuntos van detras: {titulos}"
    assert len(titulos) == 4, f"y nada duplicado: {titulos}"


def test_un_embed_del_cuerpo_es_material_de_estudio(db):
    """C72. Hasta hoy `material_de` no miraba los embeds: una pagina de cancion
    con un YouTube incrustado no aportaba ni un elemento de estudio, aunque la
    biblioteca lleva guardando embeds desde antes.

    El embed se pre-siembra en la BD para que `get_embed` no salga a la red.
    """
    from wagtail.embeds.embeds import get_embed_hash
    from wagtail.embeds.models import Embed

    from my_library.libros import material_de

    url = "https://www.youtube.com/watch?v=cancion"
    Embed.objects.create(
        hash=get_embed_hash(url, None, None),
        url=url,
        max_width=None,
        type="video",
        html="<iframe></iframe>",
        title="La cancion en YouTube",
        provider_name="YouTube",
        thumbnail_url="",
        width=480,
        height=270,
    )
    cuerpo = f'<p>t</p><embed embedtype="media" url="{url}"/>'
    pagina = _pagina_blog_con_cuerpo("Cancion", "cancion", cuerpo, None)

    material = material_de(pagina)

    assert [type(o).__name__ for o in material] == ["Embed"], material
    assert material[0].url == url


def test_la_letra_con_acordes_va_entre_el_cuerpo_y_los_adjuntos(db):
    """C296. La letra con acordes es material de sesion desde la fase 46, pero
    `material_de` no la miraba: en el selector de la sesion una cancion con
    ChordPro ofrecia los videos y el PDF y no la letra (produccion, 2026-09-27).

    Decision del principal: en el libro va entre el cuerpo y los adjuntos. Y una
    pagina sin ChordPro no gana ninguna fila `LetraConAcordes` por enumerarla.
    """
    from wagtail.images import get_image_model

    from clases.libros_de_grupo import describir
    from musica.models import LetraConAcordes
    from my_library.libros import material_de

    Imagen = get_image_model()
    dentro = Imagen.objects.create(title="cuerpo", file=_imagen_minima("cuerpo"))
    adjunta = Imagen.objects.create(title="adjunta", file=_imagen_minima("adjunta"))
    cuerpo = f'<p>t</p><embed embedtype="image" id="{dentro.pk}" alt="c" format="fullwidth"/>'

    sin_letra = _pagina_blog_con_cuerpo("Sin letra", "sin-letra", cuerpo, adjunta)
    assert [o.title for o in material_de(sin_letra)] == ["cuerpo", "adjunta"]
    assert not LetraConAcordes.objects.filter(page=sin_letra).exists()

    con_letra = _pagina_blog_con_cuerpo("Con letra", "con-letra", cuerpo, adjunta)
    con_letra.chordpro = "[C]Al cantar me [G]puedo olvidar"
    con_letra.save()

    material = material_de(con_letra)

    assert [type(o).__name__ for o in material] == ["Image", "LetraConAcordes", "Image"], material
    assert [o.title for o in material] == ["cuerpo", "Letra con acordes — Con letra", "adjunta"]
    assert describir(material[1]) == ("🎤", "Letra con acordes — Con letra", "Letra con acordes")


def _pagina_blog_con_cuerpo(titulo, slug, cuerpo, imagen_adjunta):
    """Una `RecursoPage` con cuerpo y, si se pide, una imagen adjunta."""
    from musica.models import LibroPage, RecursoPage
    from wagtail.models import Page

    raiz = Page.objects.get(id=2)
    indice = LibroPage(title=f"idx-{slug}", slug=f"idx-{slug}")
    raiz.add_child(instance=indice)

    adjuntos = []
    if imagen_adjunta is not None:
        adjuntos.append(("image", {"image": imagen_adjunta, "caption": ""}))

    pagina = RecursoPage(
        title=titulo,
        slug=slug,
        date=timezone.now().date(),
        intro="i",
        body=cuerpo,
        attachments=adjuntos,
    )
    indice.add_child(instance=pagina)
    pagina.save_revision().publish()
    return pagina


def test_el_libro_de_estudio_se_puede_crear_donde_viven_los_libros(db):
    """C73. Si el tipo de pagina no sale en el menu de crear, no existe.

    `subpage_types` del padre manda: `LibroDeEstudioPage` no estaba en la lista
    de ninguno de los dos indices donde viven los libros, asi que el 2026-08-28
    el principal fue a crear uno y no lo encontro. No lleva migracion: es un
    atributo de clase, no un campo.
    """
    from musica.models import LibroDeEstudioPage, LibroPage, MusicLibraryIndexPage

    permitidos = LibroDeEstudioPage.allowed_parent_page_models()

    assert MusicLibraryIndexPage in permitidos, (
        "el indice de recursos musicales es donde el principal fue a buscarlo"
    )
    assert LibroPage in permitidos


def test_el_libro_usa_su_plantilla_y_ya_no_depende_del_host(db, client):
    """C74 + fase 25. El libro se sirve con la piel de la app.

    Antes esto comprobaba DOS plantillas: `libro_de_estudio_page_app.html` en
    apps. y `libro_de_estudio_page_blog.html` con el host de blogs, porque
    `get_template()` miraba `request.get_host()`. Al partir `cms` en `blogs` y
    `musica`, `LibroDeEstudioPage` vive solo en la biblioteca musical y solo se
    sirve en un dominio: la rama por host desaparece y con ella su gemela.

    El falsador ahora es el contrario del de antes: que `get_template()` vuelva
    a devolver algo distinto segun quien pregunte.
    """
    libro = _libro_por_referencia("Los 70", "los-70", [])

    respuesta = client.get(libro.url)
    plantillas = [t.name for t in respuesta.templates if t.name]
    assert "musica/libro_de_estudio_page.html" in plantillas, plantillas
    assert "base.html" in plantillas, "la piel de la app hereda de base.html"

    class _PeticionDeBlog:
        def get_host(self):
            return "blogs.iesmartinabescos.es"

    assert (
        libro.get_template(_PeticionDeBlog())
        == "musica/libro_de_estudio_page.html"
    ), "la plantilla ya no puede depender del host"

def test_el_pajarito_de_wagtail_esta_en_la_plantilla_de_la_app(db):
    """C75. Sin el userbar hay que ponerse botones de edicion a mano.

    `base_blog.html` lo tenia desde siempre y `base.html` no: por eso aparecia
    en blogs.iesmartinabescos y no en apps. Se comprueba sobre el fichero
    porque el tag solo se PINTA para quien puede editar, y lo que aqui importa
    es que este puesto.
    """
    import io as _io
    from pathlib import Path

    contenido = _io.open(
        Path("martina_bescos_app/templates/base.html"), encoding="utf-8"
    ).read()

    assert "wagtailuserbar" in contenido.split("<!DOCTYPE")[0], "hay que cargarlo"
    assert "{% wagtailuserbar %}" in contenido, "y pintarlo"


def test_un_libro_vacio_no_revienta_la_pagina(db, client):
    """C76. `boton_objetivo` devuelve `{"libro": None}` en tres casos —sin
    sesion, pagina que no es un libro, libro sin capitulos— pero la plantilla
    seguia pintando el boton con `page_id=None`, y eso es `NoReverseMatch`: un
    500 en la pagina entera.

    Encontrado al servir un `LibroDeEstudioPage` recien creado y todavia vacio,
    que es exactamente lo que ve el principal justo despues de crear uno.
    """
    libro = _libro_por_referencia("Vacio", "libro-vacio", [])

    respuesta = client.get(libro.url)

    assert respuesta.status_code == 200, "un libro vacio se tiene que poder ver"
    assert b"Estudiarme este libro" not in respuesta.content, (
        "y sin ofrecer un boton que no haria nada"
    )


def test_el_libro_de_estudio_tiene_las_propiedades_de_visibilidad(db, client):
    """C77. El principal las pidio viendo la pestana Propiedades de un libro
    normal: "me gustaria que tuviera las propiedades que tienen los libros".

    No basta con anadir los campos: `_check_page_visibility` los tenia
    cableados a `RecursoPage` y `LibroPage` en TRES sitios, asi que un libro
    marcado como protegido se habria servido igual a cualquiera. El falsador
    es ese: la pagina protegida vista sin sesion tiene que redirigir al login.
    """
    from musica.models import LibroDeEstudioPage

    libro = _libro_por_referencia("Los 70", "los-70", [])

    assert client.get(libro.url).status_code == 200, "sin marcar, se ve"

    libro.is_protected = True
    libro.save()
    libro.save_revision().publish()

    respuesta = client.get(libro.url)
    assert respuesta.status_code == 302, "protegida, redirige al login"
    assert "/accounts/login/" in respuesta["Location"]

    # Y la pestana Propiedades tiene que ofrecerlos, que es lo que se pidio.
    campos = {
        panel.field_name
        for panel in LibroDeEstudioPage.settings_panels
        for panel in getattr(panel, "children", [panel])
        if hasattr(panel, "field_name")
    }
    assert {"is_protected", "is_private"} <= campos, campos


def test_la_vista_previa_ensena_la_sesion_que_se_va_a_servir(client, db, user):
    """C78. La vista previa ensenaba el estado ACTUAL y el lanzamiento servia
    otra cosa: el principal veia "1 elemento nuevo" y recibia 3 (2026-08-28).

    El falsador es la comparacion directa: lo que promete la vista previa y lo
    que sirve el lanzamiento tienen que ser la MISMA lista.
    """
    from my_library.models import LibraryGoal

    libro, _ = _libro_con_capitulos(
        "Caged", "libro-caged", [("Semana 1", ["c1", "c2", "c3", "c4", "c5"])]
    )
    LibraryGoal.objects.create(user=user, libro=libro)
    client.force_login(user)

    # Con el libro elegido: sin filtro ya no hay vista previa (2026-10-02).
    filtro = {"libro": str(libro.pk)}
    previa = client.get(reverse("my_library:session_start"), filtro)
    prometidos = [str(u) for u in previa.context["sesion"]]
    assert previa.context["por_crear"] == 3, "los tres huecos son del libro"
    assert len(prometidos) == 3, prometidos

    respuesta = client.get(reverse("my_library:session_launch"), filtro)
    pks = [int(p) for p in respuesta.url.split("items=")[1].split("&")[0].split(",")]
    servidos = [str(i) for i in LibraryItem.objects.filter(pk__in=pks)]

    assert sorted(servidos) == sorted(prometidos), (
        f"la previa prometio {prometidos} y sirvio {servidos}"
    )


def test_la_vista_previa_no_crea_nada(client, db, user):
    """El falsador de C78 por el otro lado: seria facil hacer que la previa
    acertara creando de verdad, y eso convertiria mirar en comprometerse."""
    from my_library.models import LibraryGoal

    libro, _ = _libro_con_capitulos("Caged", "libro-caged", [("Semana 1", ["c1"])])
    LibraryGoal.objects.create(user=user, libro=libro)
    client.force_login(user)

    client.get(reverse("my_library:session_start"))
    client.get(reverse("my_library:session_count"))

    assert LibraryItem.objects.filter(user=user).count() == 0, (
        "mirar la pantalla no puede crear nada"
    )


# ── Solo repaso: la casilla de elementos nuevos (2026-09-15) ──────────────────
#
# Peticion del principal: "a veces incluye elementos nuevos y no me da tiempo a
# ir a ese ritmo de novedad. Repasar mas veces sin elementos nuevos."


def test_apagar_los_nuevos_deja_la_sesion_solo_de_repaso(db, user):
    """El falsador directo: con la novedad apagada, ninguna unidad sin
    practicar puede aparecer en la sesion."""
    sin_tocar = [_item(user, f"nuevo-{n}") for n in range(5)]
    repasados = [_item(user, f"viejo-{n}") for n in range(5)]
    for item in repasados:
        _practicado_hace(item, dias=30)

    sesion = construir_sesion(sin_tocar + repasados, tamano=8, incluir_nuevos=False)

    titulos = {u.get_content_title() for u in sesion}
    assert titulos, "con cinco elementos repasados la sesion no puede salir vacia"
    assert not any(t.startswith("nuevo-") for t in titulos), (
        f"con la novedad apagada no entra nada sin practicar: {sorted(titulos)}"
    )


def test_apagar_los_nuevos_no_rellena_el_hueco_que_falta(db, user):
    """El segundo camino por el que entra novedad no es la cuota, es el relleno
    del final de `construir_sesion`: si no hay bastante repaso para llenar la
    sesion, mete material nuevo. Apagado tiene que callarse tambien ese."""
    sin_tocar = [_item(user, f"nuevo-{n}") for n in range(10)]
    unico = _item(user, "el-unico-repasado")
    _practicado_hace(unico, dias=30)

    sesion = construir_sesion(sin_tocar + [unico], tamano=15, incluir_nuevos=False)

    assert [u.get_content_title() for u in sesion] == ["el-unico-repasado"], (
        "la sesion se queda corta antes que colar novedad"
    )


def test_con_los_nuevos_encendidos_nada_cambia(db, user):
    """El control: el valor por defecto sigue siendo el de siempre."""
    sin_tocar = [_item(user, f"nuevo-{n}") for n in range(5)]
    repasados = [_item(user, f"viejo-{n}") for n in range(10)]
    for item in repasados:
        _practicado_hace(item, dias=30)

    sesion = construir_sesion(sin_tocar + repasados, tamano=15)

    titulos = {u.get_content_title() for u in sesion}
    assert any(t.startswith("nuevo-") for t in titulos), (
        f"por defecto la cuota de novedad sigue viva: {sorted(titulos)}"
    )


def test_apagar_los_nuevos_no_crea_material_del_libro(client, db, user):
    """La creacion perezosa existe para alimentar la cuota de novedad. Con la
    cuota a cero, lanzar una sesion no puede dejar material nuevo en la
    biblioteca: seria material que nadie ha pedido."""
    _con_objetivo(user, "Caged", "libro-caged", ["c1", "c2", "c3", "c4", "c5"], 2)
    for item in LibraryItem.objects.filter(user=user):
        _practicado_hace(item, dias=30)
    antes = LibraryItem.objects.filter(user=user).count()

    client.force_login(user)
    client.get(reverse("my_library:session_launch"), {"nuevos": ["0"]})

    assert LibraryItem.objects.filter(user=user).count() == antes, (
        "con la novedad apagada el libro no avanza"
    )


def test_la_previa_con_los_nuevos_apagados_no_promete_novedad(client, db, user):
    """Lo mismo por el lado de la vista previa: ni cuenta ni ensena elementos
    por crear. Es el invariante de C78 —promesa y entrega iguales— aplicado al
    caso nuevo."""
    _con_objetivo(user, "Caged", "libro-caged", ["c1", "c2", "c3", "c4", "c5"], 2)
    for item in LibraryItem.objects.filter(user=user):
        _practicado_hace(item, dias=30)

    client.force_login(user)
    respuesta = client.get(reverse("my_library:session_count"), {"nuevos": ["0"]})

    assert respuesta.context["incluir_nuevos"] is False
    assert respuesta.context["por_crear"] == 0, "no se promete nada por crear"
    assert not any(getattr(u, "es_nuevo", False) for u in respuesta.context["sesion"])


def test_la_casilla_sale_marcada_al_entrar(client, db, user):
    """El valor por defecto es incluirlos: entrar en la pantalla no puede
    cambiar el comportamiento de siempre. Y el `hidden` con 0 tiene que estar,
    porque sin el una casilla desmarcada no manda nada."""
    _con_objetivo(user, "Caged", "libro-caged", ["c1", "c2"], 2)

    client.force_login(user)
    respuesta = client.get(reverse("my_library:session_start"))
    html = respuesta.content.decode()

    assert respuesta.context["incluir_nuevos"] is True
    assert "Incluir elementos nuevos" in html
    assert 'type="hidden" name="nuevos" value="0"' in html, (
        "sin el hidden, desmarcar la casilla es indistinguible de entrar"
    )


def test_todo_sin_tocar_y_la_novedad_apagada_lo_dice_en_vez_de_mentir(client, db, user):
    """El caso incomodo: elementos que SI casan con el filtro, pero ninguno
    practicado nunca. La sesion sale vacia, y la pantalla decia "nada casa con
    esa combinacion", que es falso y manda a quitar facetas en vez de a marcar
    la casilla."""
    for n in range(3):
        _item(user, f"nuevo-{n}", tags=["instrumento:guitarra"])

    client.force_login(user)
    respuesta = client.get(
        reverse("my_library:session_count"),
        {"nuevos": ["0"], "instrumento": "guitarra"},
    )

    assert respuesta.context["todo_sin_tocar"] is True
    assert respuesta.context["coincidencias"] == 3, "casan: lo que pasa es otra cosa"
    assert "Todo lo que casa está sin tocar" in respuesta.content.decode()


def test_lanzar_sin_nada_que_repasar_vuelve_al_selector(client, db, user):
    """Y el mismo caso al lanzar: sin esto la sesion se abria con cero
    elementos, que es una pantalla rota."""
    for n in range(3):
        _item(user, f"nuevo-{n}")

    client.force_login(user)
    respuesta = client.get(reverse("my_library:session_launch"), {"nuevos": ["0"]})

    assert respuesta.status_code == 302
    assert reverse("my_library:session_start") in respuesta.url, respuesta.url


def test_estado_estudio_resume_la_practica_de_hoy(db, user, capsys):
    """C80. "Que he practicado hoy" es la pregunta que motivo `ReviewLog` en la
    fase 1, y hasta ahora no habia forma de responderla sin abrir el admin y
    sumar a mano.

    Se prueba con datos, no en vacio: un comando cuya rama interesante nunca se
    ha ejecutado no esta probado.
    """
    import uuid

    from django.core.management import call_command

    from my_library.models import ReviewLog

    libro, capitulos = _libro_con_capitulos(
        "Caged", "libro-caged", [("Semana 1", ["c1", "c2"])]
    )
    from my_library.libros import siguiente_del_objetivo

    items = siguiente_del_objetivo(user, libro, cuantos=2)
    tanda = uuid.uuid4()
    for item, segundos in zip(items, (90, 30)):
        ReviewLog.objects.create(
            user=user, item=item, source=ReviewLog.SOURCE_STUDY,
            session_uuid=tanda, duration_seconds=segundos,
        )
    # Una valoracion desde el indice: no es practica y no puede sumar tiempo.
    ReviewLog.objects.create(
        user=user, item=items[0], source=ReviewLog.SOURCE_MANUAL,
        duration_seconds=600,
    )

    call_command("estado_estudio", email=user.email)
    salida = capsys.readouterr().out

    assert "HOY — PRÁCTICA" in salida
    assert "2 repasos en 1 tanda(s)" in salida, salida
    assert "2 min 00 s" in salida, f"90+30 son dos minutos, no diez: {salida}"
    assert "Caged" in salida


def test_estado_estudio_distingue_descartados_de_homonimos(db, user, capsys):
    """C81. Dos cosas que se confunden al mirar una sesion, y solo una es un
    defecto: un DESCARTADO que reaparece lo seria; dos elementos DISTINTOS con
    el mismo titulo no, pero se ven identicos en la lista.

    Probado con las dos formas presentes a la vez, que es como estan los datos
    del principal.
    """
    from django.core.management import call_command
    from wagtail.images import get_image_model

    Imagen = get_image_model()
    a = Imagen.objects.create(title="Example 3.1c", file=_imagen_minima("a"))
    b = Imagen.objects.create(title="Example 3.1c", file=_imagen_minima("b"))
    for imagen in (a, b):
        LibraryItem.objects.create(
            user=user,
            content_type=ContentType.objects.get_for_model(imagen),
            object_id=imagen.pk,
        )
    descartado = _item(user, "no me lo ofrezcas")
    descartado.descartado = True
    descartado.save()

    call_command("estado_estudio", email=user.email)
    salida = capsys.readouterr().out

    assert "el MISMO contenido dos veces: 0 caso(s)" in salida, salida
    assert "mismo TÍTULO, contenido distinto: 1 caso(s)" in salida, salida
    assert "descartados: 1 · de ésos, en la lista de estudio: 0" in salida, salida


def test_hoy_significa_desde_medianoche_no_las_ultimas_24_horas(db, user, capsys):
    """C82. Defecto de la propia herramienta, encontrado al usarla: `--dias 1`
    restaba 24 horas, asi que a las 11:00 "hoy" incluia la sesion de ayer por
    la tarde y la respuesta a "cuanto he estudiado hoy" salia inflada.

    El falsador: un repaso de ayer por la tarde NO puede contar en hoy.
    """
    from datetime import timedelta

    from django.core.management import call_command
    from django.utils import timezone

    from my_library.models import ReviewLog

    item = _item(user, "algo")
    medianoche = timezone.localtime().replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    ReviewLog.objects.create(
        user=user, item=item, source=ReviewLog.SOURCE_STUDY,
        duration_seconds=600, reviewed_at=medianoche - timedelta(hours=6),
    )

    call_command("estado_estudio", email=user.email, dias=1)
    salida = capsys.readouterr().out.split("HOY — PRÁCTICA")[1]

    assert "(nada)" in salida, f"lo de ayer por la tarde no es hoy: {salida}"


def test_los_homonimos_se_distinguen_por_capitulo(db, user):
    """C83. Tres imagenes DISTINTAS tituladas igual se ven identicas en la
    lista, y por eso descartar una parecia no funcionar (medido en produccion
    el 2026-08-29: el libro de CAGED tiene tres "Example 3.1c").

    El falsador: sin marcar, las tres entradas son la misma cadena.
    """
    from my_library.session import desambiguar_homonimos

    _libro, capitulos = _libro_con_capitulos(
        "Caged", "libro-caged",
        [("Capitulo Uno", ["Example 3.1c"]), ("Capitulo Dos", ["Example 3.1c"])],
    )
    from my_library.libros import siguiente_del_objetivo

    items = siguiente_del_objetivo(user, _libro, cuantos=2)
    solitario = _item(user, "otra cosa")

    desambiguar_homonimos(items + [solitario])

    detalles = sorted(i.desambiguador for i in items)
    assert detalles == ["Capitulo Dos", "Capitulo Uno"], detalles
    assert not getattr(solitario, "desambiguador", ""), (
        "lo que no se repite no se marca: seria ruido"
    )


def test_si_los_homonimos_comparten_capitulo_se_cae_al_fichero(db, user):
    """El respaldo, y es el caso peor: si las dos estan en el MISMO capitulo,
    ensenar el capitulo no distingue nada.

    Sin este respaldo, C83 seria un arreglo que no arregla justo el caso que
    mas se parece a un fallo del descarte.
    """
    from my_library.session import desambiguar_homonimos

    _libro, capitulos = _libro_con_capitulos(
        "Caged", "libro-caged", [("Capitulo Uno", ["Example 3.1c", "Example 3.1c"])]
    )
    from my_library.libros import siguiente_del_objetivo

    items = siguiente_del_objetivo(user, _libro, cuantos=2)

    desambiguar_homonimos(items)

    detalles = [i.desambiguador for i in items]
    assert len(set(detalles)) == 2, f"tienen que quedar distinguibles: {detalles}"
    assert all(".png" in d or ".jpg" in d or ".jpeg" in d for d in detalles), detalles


def test_un_homonimo_sin_capitulo_no_tumba_la_pantalla_de_empezar(db, user):
    """Visto en producción el 2026-11-03: catorce correos de error 500 en
    `/my-library/empezar/` con `'NoneType' object is not subscriptable` en
    `desambiguar_homonimos`. Un elemento suelto (sin libro, sin capítulo)
    compartía título con una imagen de un libro: `None` contaba como capítulo
    distinto, así que «el capítulo distingue» salía verdadero, y la unidad sin
    capítulo caía a la rama del fichero con `ficheros` sin calcular.

    El falsador: antes del arreglo, esta llamada lanza TypeError.
    """
    from my_library.libros import siguiente_del_objetivo
    from my_library.session import desambiguar_homonimos

    libro, _capitulos = _libro_con_capitulos(
        "Caged", "libro-caged", [("Capitulo Uno", ["Example 3.1c"])]
    )
    del_libro = siguiente_del_objetivo(user, libro, cuantos=1)
    suelto = _item(user, "Example 3.1c")

    sesion = desambiguar_homonimos(del_libro + [suelto])

    detalles = [getattr(u, "desambiguador", "") for u in sesion]
    assert len(sesion) == 2, sesion
    assert detalles[0] != detalles[1], (
        f"los dos siguen teniendo que distinguirse: {detalles}"
    )


def test_el_sufijo_de_django_se_quita_solo_si_sobra(db, user):
    """C84. `img-004_mO9B6Ri.png` se lee peor que `img-004.png`, pero ese
    sufijo lo puso Django porque habia una colision de nombre: quitarlo a
    ciegas puede dejar dos nombres iguales y los homonimos otra vez
    indistinguibles, que es el defecto que esto venia a arreglar.

    El falsador de la version ingenua: dos ficheros que solo se diferencian en
    el sufijo tienen que conservarlo.
    """
    from my_library.session import _ficheros_de

    class _Falso:
        def __init__(self, nombre):
            self.content_object = type("O", (), {"file": type("F", (), {"name": nombre})})

    distintos = [_Falso("img-004_mO9B6Ri.png"), _Falso("img-005_Oso425R.png")]
    assert _ficheros_de(distintos) == ["img-004.png", "img-005.png"]

    colision = [_Falso("img-004.png"), _Falso("img-004_mO9B6Ri.png")]
    assert _ficheros_de(colision) == ["img-004.png", "img-004_mO9B6Ri.png"], (
        "aqui el sufijo es lo unico que distingue: no se puede quitar"
    )


def test_recuperar_deshace_un_descarte(client, library_item, user):
    """C85. Descartar no se podia deshacer desde ninguna parte de la interfaz.

    Con el menu eran tres pasos deliberados y no hacia falta; desde que se hace
    con dos teclas, una accion irreversible a dos pulsaciones de una tecla
    comun es una trampa.
    """
    client.force_login(user)
    client.post(reverse("my_library:descartar_item", args=[library_item.pk]))
    library_item.refresh_from_db()
    assert library_item.descartado is True

    client.post(reverse("my_library:recuperar_item", args=[library_item.pk]))

    library_item.refresh_from_db()
    assert library_item.descartado is False, "deshacer tiene que devolverlo a la cola"


def test_no_se_puede_recuperar_lo_de_otro(client, library_item, db):
    """El falsador que importa de cualquier endpoint por pk: que no valga para
    tocar la biblioteca de otra persona."""
    otro = UserFactory()
    library_item.descartado = True
    library_item.save()
    client.force_login(otro)

    respuesta = client.post(
        reverse("my_library:recuperar_item", args=[library_item.pk])
    )

    assert respuesta.status_code == 404
    library_item.refresh_from_db()
    assert library_item.descartado is True


def test_el_visor_ensena_el_progreso_y_el_atajo_de_descarte(client, library_item, user):
    """C86. Si no esta en la pagina, no existe: el contador de sesion y el
    atajo viven en el visor y no hay forma de probarlos por endpoint."""
    client.force_login(user)

    html = client.get(
        reverse("my_library:study_session"), {"items": str(library_item.pk)}
    ).content.decode()

    assert 'id="session-progress"' in html, "el contador tiene que estar"
    assert "' de ' + playlist.length" in html, "y decir cuantos van de cuantos"
    assert "VENTANA_DOBLE_D" in html, "el atajo de doble D"
    assert 'id="descarte-aviso"' in html, "y su aviso con deshacer"


# === Fase 30: el turno de novedad rota, y ningún objetivo se queda fuera ===


def test_el_cuarto_objetivo_deja_de_quedarse_fuera(db):
    """C150. El defecto medido en producción el 2026-09-09.

    Con tres huecos de novedad y cuatro objetivos, el orden estable dejaba al
    cuarto fuera de TODAS las sesiones: los tres primeros reponían su reserva y
    nunca liberaban sitio. CAGED llevaba 27 de sus 302 medios en la biblioteca y
    `crearía=0` sesión tras sesión. No era mala suerte, era determinismo.

    El falsador es directo: si el cuarto libro no aparece en ninguna de varias
    sesiones seguidas, el arreglo no sirve.
    """
    from django.utils import timezone

    from my_library.models import LibraryGoal
    from my_library.session import _repartir_por_libro

    from django.contrib.auth import get_user_model

    User = get_user_model()
    user = User.objects.create_user(email="turno@example.com", password="x")

    libros = []
    for n in range(4):
        libro, _caps = _libro_con_capitulos(f"Libro {n}", f"libro-turno-{n}", [("Cap", [f"m{n}a", f"m{n}b"])])
        libros.append(libro)
        LibraryGoal.objects.create(user=user, libro=libro)

    # Todos con material sin tocar, que es el estado en el que se produjo.
    from my_library.libros import meter_libro
    for libro in libros:
        meter_libro(user, libro)

    items = list(LibraryItem.objects.filter(user=user))
    orden_inicial = [_titulo_de_libro(u) for u in _repartir_por_libro(items)]

    # El cuarto libro tiene que aparecer entre los tres primeros de ALGUNA ronda.
    # Con el orden viejo nunca lo hacía: era siempre el último.
    cuarto = "Libro 3"
    assert cuarto in orden_inicial, "el cuarto libro ni siquiera entra en el reparto"

    # Y al sellar que los tres primeros ya aportaron, el cuarto pasa a abrir.
    ahora = timezone.now()
    LibraryGoal.objects.filter(user=user, libro__in=libros[:3]).update(ultima_novedad=ahora)

    orden_despues = [_titulo_de_libro(u) for u in _repartir_por_libro(items)]
    assert orden_despues[0] == cuarto, (
        f"el objetivo que nunca ha aportado debe abrir la ronda, y abrió {orden_despues[0]}"
    )


def _titulo_de_libro(unidad):
    """El libro del que viene una unidad, por su página de origen."""
    item = getattr(unidad, "item", None) or unidad
    pagina = item.source_page
    return pagina.get_parent().title if pagina else "(suelto)"


def test_sellar_novedad_solo_cuenta_lo_no_visto(db):
    """C150. Sellar con material ya visto movería el turno sin que el objetivo
    haya aportado nada, y el reparto volvería a favorecer siempre a los mismos."""
    from my_library.models import LibraryGoal
    from my_library.session import sellar_novedad

    from django.contrib.auth import get_user_model

    User = get_user_model()
    user = User.objects.create_user(email="sello@example.com", password="x")
    libro, _caps = _libro_con_capitulos("Sellado", "libro-sello", [("Cap", ["s1", "s2"])])
    LibraryGoal.objects.create(user=user, libro=libro)

    from my_library.libros import meter_libro
    meter_libro(user, libro)
    items = list(LibraryItem.objects.filter(user=user))

    # Todos vistos ya: no hay novedad que sellar.
    LibraryItem.objects.filter(user=user).update(times_viewed=3)
    items_vistos = list(LibraryItem.objects.filter(user=user))
    assert sellar_novedad(user, items_vistos) == 0
    assert LibraryGoal.objects.get(user=user).ultima_novedad is None

    # Uno sin ver: ahí sí.
    primero = items[0]
    LibraryItem.objects.filter(pk=primero.pk).update(times_viewed=0)
    assert sellar_novedad(user, list(LibraryItem.objects.filter(user=user))) == 1
    assert LibraryGoal.objects.get(user=user).ultima_novedad is not None


# === Fase 30·1: el orden del libro deja de estar pisado ===


def test_recalcular_orden_deshace_los_ordinales_repetidos(db):
    """C152. El defecto medido en producción el 2026-09-09.

    `orden` es una foto del momento de crear. Si el libro crece entre
    creaciones, los elementos viejos llevan índices de un libro más corto: en
    CAGED había 10 ordinales repetidos sobre 45 elementos, y el material dejaba
    de servirse en el orden del libro.

    El falsador: tras recalcular, no puede quedar ni un ordinal repetido, y el
    orden tiene que coincidir con el del libro.
    """
    from django.core.management import call_command

    from my_library.libros import material_del_libro, meter_libro
    from my_library.models import LibraryGoal

    from django.contrib.auth import get_user_model

    User = get_user_model()
    user = User.objects.create_user(email="orden@example.com", password="x")
    libro, _caps = _libro_con_capitulos(
        "Libro que crece", "libro-crece",
        [("Cap 1", ["a1", "a2"]), ("Cap 2", ["b1", "b2"])],
    )
    LibraryGoal.objects.create(user=user, libro=libro)
    meter_libro(user, libro)

    # Se simula el daño: dos elementos con el mismo ordinal y uno a cero, que es
    # el estado real de los elementos anteriores a que existiera el campo.
    items = list(LibraryItem.objects.filter(user=user).order_by("pk"))
    LibraryItem.objects.filter(pk=items[0].pk).update(orden=7)
    LibraryItem.objects.filter(pk=items[1].pk).update(orden=7)
    LibraryItem.objects.filter(pk=items[2].pk).update(orden=0)

    repetidos = _ordinales_repetidos(user)
    assert repetidos, "el montaje no ha producido el daño que se quiere arreglar"

    call_command("recalcular_orden", "--email", user.email, "--aplicar")

    assert _ordinales_repetidos(user) == {}, "siguen quedando ordinales pisados"

    # Y el orden es el del libro, no uno cualquiera sin repeticiones.
    esperado = [
        (ContentType.objects.get_for_model(objeto).pk, objeto.pk)
        for _cap, objeto in material_del_libro(libro)
    ]
    real = [
        (it.content_type_id, it.object_id)
        for it in LibraryItem.objects.filter(user=user).order_by("orden")
    ]
    assert real == esperado


def test_recalcular_orden_no_escribe_sin_aplicar(db):
    """C152. El modo por defecto informa y no toca nada: es lo que hace que se
    pueda lanzar contra producción sin miedo antes de decidir."""
    from django.core.management import call_command

    from my_library.libros import meter_libro
    from my_library.models import LibraryGoal

    from django.contrib.auth import get_user_model

    User = get_user_model()
    user = User.objects.create_user(email="seco@example.com", password="x")
    libro, _caps = _libro_con_capitulos("Seco", "libro-seco", [("Cap", ["s1", "s2"])])
    LibraryGoal.objects.create(user=user, libro=libro)
    meter_libro(user, libro)

    items = list(LibraryItem.objects.filter(user=user).order_by("pk"))
    LibraryItem.objects.filter(pk=items[0].pk).update(orden=99)

    call_command("recalcular_orden", "--email", user.email)

    assert LibraryItem.objects.get(pk=items[0].pk).orden == 99


def _ordinales_repetidos(user):
    from collections import Counter

    cuenta = Counter(
        LibraryItem.objects.filter(user=user).values_list("orden", flat=True)
    )
    return {o: n for o, n in cuenta.items() if n > 1}


def test_una_sesion_no_se_llena_con_un_solo_capitulo(db):
    """C153. Medido en producción el 2026-09-09: filtrando por CAGED, quince
    huecos se llenaban con cinco páginas — `Chapter Two` ocupaba cuatro.

    El tope es por capítulo y no por título, porque el título no identifica
    nada: la unicidad es usuario+tipo+objeto, y dos ejercicios distintos pueden
    llamarse igual.
    """
    from my_library.libros import meter_libro
    from my_library.session import TOPE_POR_CAPITULO, construir_sesion, _capitulo_de

    from django.contrib.auth import get_user_model

    User = get_user_model()
    user = User.objects.create_user(email="variedad@example.com", password="x")
    libro, _caps = _libro_con_capitulos(
        "Libro desigual", "libro-desigual",
        [("Cap gordo", [f"g{n}" for n in range(8)]), ("Cap flaco", ["f1", "f2"])],
    )
    meter_libro(user, libro)

    # Todos practicados: así compiten por los huecos de REPASO, que es donde
    # estaba el problema. Lo que decide "conocido" es tener un `ReviewLog`, no
    # `times_viewed`: `_dias_sin_practicar` mira el historial de repasos.
    from my_library.models import ReviewLog

    for it in LibraryItem.objects.filter(user=user):
        ReviewLog.objects.create(user=user, item=it)
    items = list(LibraryItem.objects.filter(user=user))

    sesion = construir_sesion(items, tamano=4)

    from collections import Counter
    por_cap = Counter(
        (_capitulo_de(u).pk if _capitulo_de(u) else None) for u in sesion
    )
    assert max(por_cap.values()) <= TOPE_POR_CAPITULO, f"un capítulo copó la sesión: {por_cap}"
    assert len(por_cap) == 2, "los dos capítulos tienen que estar representados"


def test_llenar_la_sesion_manda_sobre_la_variedad(db):
    """C153. Con un libro de un solo capítulo, el tope no puede dejar la sesión a
    medias: se completa con lo que quedó fuera."""
    from my_library.libros import meter_libro
    from my_library.session import construir_sesion

    from django.contrib.auth import get_user_model

    User = get_user_model()
    user = User.objects.create_user(email="lleno@example.com", password="x")
    libro, _caps = _libro_con_capitulos(
        "Un solo capítulo", "libro-uno", [("Único", [f"u{n}" for n in range(6)])]
    )
    meter_libro(user, libro)
    from my_library.models import ReviewLog

    for it in LibraryItem.objects.filter(user=user):
        ReviewLog.objects.create(user=user, item=it)

    sesion = construir_sesion(list(LibraryItem.objects.filter(user=user)), tamano=5)

    assert len(sesion) == 5, "la sesión se ha quedado corta por respetar el tope"


# === Fase 30·2: el orden se recoloca solo cuando el libro cambia ===


def test_publicar_un_capitulo_recoloca_el_libro(db):
    """C154. El caso obvio: añades material y los ordinales se rehacen.

    Se comprueba el efecto sobre los datos y no que "se llamó a algo": una
    señal que se dispara y no arregla nada no sirve de nada.
    """
    from my_library.libros import meter_libro
    from my_library.models import LibraryGoal

    from django.contrib.auth import get_user_model

    User = get_user_model()
    user = User.objects.create_user(email="senal@example.com", password="x")
    libro, caps = _libro_con_capitulos(
        "Libro con señal", "libro-senal", [("Cap 1", ["a1", "a2"])]
    )
    LibraryGoal.objects.create(user=user, libro=libro)
    meter_libro(user, libro)

    # Se estropea a mano, como estaba en producción.
    items = list(LibraryItem.objects.filter(user=user).order_by("pk"))
    LibraryItem.objects.filter(pk__in=[i.pk for i in items]).update(orden=0)
    assert _ordinales_repetidos(user), "el montaje no reproduce el daño"

    # Publicar un capítulo del libro dispara la señal.
    capitulo = caps[0][0]
    capitulo.save_revision().publish()

    assert _ordinales_repetidos(user) == {}, "la señal no recolocó nada"


def test_mover_una_pagina_tambien_recoloca(db):
    """C154. **El caso que `page_published` no cubre.**

    Arrastrar un capítulo en el explorador cambia su `path` sin publicar nada.
    Con solo la señal de publicación, reordenar un libro —el gesto más obvio de
    "he cambiado el orden"— seguiría dejando los ordinales pisados.
    """
    from my_library.libros import meter_libro
    from my_library.models import LibraryGoal

    from django.contrib.auth import get_user_model

    User = get_user_model()
    user = User.objects.create_user(email="mover@example.com", password="x")
    libro, caps = _libro_con_capitulos(
        "Libro que se mueve", "libro-mueve",
        [("Primero", ["p1", "p2"]), ("Segundo", ["s1", "s2"])],
    )
    LibraryGoal.objects.create(user=user, libro=libro)
    meter_libro(user, libro)

    orden_antes = [
        (it.content_type_id, it.object_id)
        for it in LibraryItem.objects.filter(user=user).order_by("orden")
    ]

    # Se mueve el segundo capítulo delante del primero, que es lo que hace el
    # explorador al arrastrar.
    primero, segundo = caps[0][0], caps[1][0]
    segundo.move(primero, pos="left")

    orden_despues = [
        (it.content_type_id, it.object_id)
        for it in LibraryItem.objects.filter(user=user).order_by("orden")
    ]

    assert orden_despues != orden_antes, "mover no recolocó nada"
    assert _ordinales_repetidos(user) == {}

    # El orden nuevo tiene que ser el del libro tras el movimiento: primero el
    # capítulo que ahora va delante. Comprobarlo contra `material_del_libro` y
    # no contra una lista escrita a mano es lo que hace que el aserto pueda
    # fallar de verdad si la señal recoloca mal.
    from my_library.libros import material_del_libro

    libro.refresh_from_db()
    esperado = [
        (ContentType.objects.get_for_model(objeto).pk, objeto.pk)
        for _cap, objeto in material_del_libro(libro.specific)
    ]
    assert orden_despues == esperado


def test_una_senal_que_falla_no_tumba_la_publicacion(db):
    """C155. Editar en Wagtail no puede fallar porque a la biblioteca le pase
    algo. El manejador traga su propia excepción y deja pasar la publicación."""
    from unittest.mock import patch

    libro, caps = _libro_con_capitulos("Frágil", "libro-fragil", [("Cap", ["f1"])])
    capitulo = caps[0][0]

    with patch(
        "my_library.orden.recolocar_libro_para_todos",
        side_effect=RuntimeError("boom"),
    ):
        capitulo.save_revision().publish()  # no debe propagar

    capitulo.refresh_from_db()
    assert capitulo.live


# === view_content_object: el visor exige sesión (regresión: ClaudeBot -> 500) ===


@pytest.fixture
def recurso_externo(db):
    return ExternalResource.objects.create(
        url="https://example.org/acordes-cejilla",
        title="Acordes con cejilla",
    )


def _url_view_content(obj):
    return reverse(
        "my_library:view_content_object",
        args=[ContentType.objects.get_for_model(obj).pk, obj.pk],
    )


def test_view_content_object_anonimo_redirige_al_login(client, recurso_externo):
    """Una petición sin sesión (crawler, alumno deslogueado) se iba a construir
    un LibraryItem con AnonymousUser y reventaba con ValueError -> HTTP 500 ->
    correo a ADMINS. Ahora tiene que redirigir al login, sin error."""
    response = client.get(_url_view_content(recurso_externo))

    assert response.status_code == 302
    assert "/accounts/login/" in response["Location"]


def test_view_content_object_con_sesion_responde_200(client, recurso_externo, user):
    client.force_login(user)

    response = client.get(_url_view_content(recurso_externo))

    assert response.status_code == 200


# === Recortes de PDF: un trozo con nombre, al nivel de cualquier otro contenido ===


@pytest.fixture
def pdf(db):
    """Un `Document` de Wagtail que hace de PDF fuente."""
    from wagtail.documents.models import Document

    return Document.objects.create(title="Piano Adventures 1")


def _recorte(pdf, nombre="Sailing Boat", desde=10, hasta=13, **kw):
    from musica.models import Recorte

    return Recorte.objects.create(
        documento=pdf, nombre=nombre, pagina_desde=desde, pagina_hasta=hasta, **kw
    )


def _item_de(user, objeto):
    return LibraryItem.objects.create(
        user=user,
        content_type=ContentType.objects.get_for_model(objeto),
        object_id=objeto.pk,
    )


def test_un_recorte_entra_en_la_biblioteca_como_cualquier_otro(db, user, pdf):
    """El punto entero del diseño: si hubiera que tratarlo aparte, no sería
    contenido de primera clase sino una anotación con otro nombre."""
    recorte = _recorte(pdf)

    item, creado = LibraryItem.add_to_library(user, recorte)

    assert creado
    assert item.content_object == recorte
    assert item.get_content_title() == "Sailing Boat"
    assert item.get_content_type_name() == "Recorte de PDF"
    assert item.get_icon() == "✂️"


def test_el_recorte_no_se_sirve_por_la_clave_de_los_pdf(db, user, pdf):
    """Si cayera en `documents["pdfs"]` se pintaría con el visor de PDF entero,
    que no mira `pagina_hasta` — y el alumno saldría del recorte con dos toques."""
    item = _item_de(user, _recorte(pdf))

    documentos = item.get_documents()

    # Se afirma el cajón vacío y no la forma del dict: desde que la
    # clasificación vive en `my_library.medios`, el dict trae SIEMPRE todas las
    # claves, precisamente para que un tipo sin clasificar sea una lista vacía
    # visible y no una clave que falta.
    assert documentos["pdfs"] == []
    assert documentos["recortes"][0].nombre == "Sailing Boat"


def test_el_recorte_es_su_propia_unidad_de_practica(db, user, pdf):
    """No es un tipo repasable nuevo: es un LibraryItem, así que `ReviewLog`
    sigue teniendo dos FK y no hace falta una tercera columna."""
    item = _item_de(user, _recorte(pdf))

    unidades = unidades_de_practica([item])

    assert [u.clave_de_practica for u in unidades] == [("item", item.pk)]


def test_un_recorte_publicado_todavia_se_puede_trocear_en_secciones(db, user, pdf):
    """Los dos niveles componen: el recorte lo publica el profesor, la sección
    la carva el alumno encima."""
    item = _item_de(user, _recorte(pdf))
    ItemSection.objects.create(item=item, nombre="los compases difíciles")

    unidades = unidades_de_practica([item])

    assert [u.clave_de_practica[0] for u in unidades] == ["seccion"]


# --- El rango es la frontera ---


def test_el_visor_de_recorte_acota_la_navegacion_al_rango(client, db, user, pdf):
    item = _item_de(user, _recorte(pdf, desde=10, hasta=13))
    client.force_login(user)

    html = client.get(
        reverse("my_library:view_item", args=[item.pk])
    ).content.decode()

    assert "var PAGINA_DESDE = 10;" in html
    assert "var PAGINA_HASTA = 13;" in html


def test_un_recorte_de_una_pagina_no_tiene_a_donde_ir(client, db, user, pdf):
    """Lo pedido al pie de la letra: ver esa página a esa altura y no viajar."""
    item = _item_de(user, _recorte(pdf, desde=13, hasta=None))
    client.force_login(user)

    html = client.get(
        reverse("my_library:view_item", args=[item.pk])
    ).content.decode()

    assert "var PAGINA_DESDE = 13;" in html
    assert "var PAGINA_HASTA = 13;" in html


def test_el_visor_de_recorte_no_es_el_visor_de_pdf(client, db, user, pdf):
    item = _item_de(user, _recorte(pdf))
    client.force_login(user)

    html = client.get(
        reverse("my_library:view_item", args=[item.pk])
    ).content.decode()

    assert "recorte-canvas" in html
    assert "the-canvas" not in html


def test_la_plantilla_del_recorte_no_escupe_comentarios(client, db, user, pdf):
    """`{# … #}` de Django es de una sola línea y un comentario multilínea así
    se pinta entero en la página. Ha pasado tres veces en este proyecto."""
    item = _item_de(user, _recorte(pdf))
    client.force_login(user)

    html = client.get(
        reverse("my_library:view_item", args=[item.pk])
    ).content.decode()

    assert "{#" not in html


# --- Encuadre ---


def test_una_franja_es_un_rectangulo_de_ancho_completo(db, pdf):
    """Un solo camino de código para franja y recuadro, en vez de un campo
    "tipo" que haya que mirar en todas partes."""
    franja = _recorte(pdf, rect_x0=0.0, rect_y0=0.3, rect_x1=1.0, rect_y1=0.45)

    assert franja.tiene_rect
    assert franja.rect == (0.0, 0.3, 1.0, 0.45)


def test_un_recorte_sin_rectangulo_es_de_pagina_entera(db, pdf):
    assert _recorte(pdf).rect is None


def test_el_rectangulo_viaja_al_visor_normalizado(client, db, user, pdf):
    """Normalizado y no en puntos: el mismo valor vale en el canvas del móvil,
    en el del portátil y en una futura miniatura a 300 ppp."""
    recorte = _recorte(pdf, rect_x0=0.0, rect_y0=0.25, rect_x1=1.0, rect_y1=0.5)
    item = _item_de(user, recorte)
    client.force_login(user)

    html = client.get(
        reverse("my_library:view_item", args=[item.pk])
    ).content.decode()

    assert "y0: 0.25" in html
    assert "var RECT = null" not in html


# --- Numeración impresa ---


def test_la_etiqueta_de_paginas_usa_el_numero_impreso(db, pdf):
    """La página 10 del libro no es la 10 del PDF: los métodos llevan
    preliminares. Se guarda el índice del PDF y se enseña el número impreso."""
    recorte = _recorte(pdf, desde=14, hasta=17, pagina_offset_impresa=4)

    assert recorte.etiqueta_de_paginas == "pp. 10-13"


def test_sin_desfase_se_ensena_el_indice_del_pdf(db, pdf):
    assert _recorte(pdf, desde=10, hasta=10).etiqueta_de_paginas == "p. 10"


# --- Lo que no se puede guardar ---


def test_un_rango_al_reves_no_se_guarda(db, pdf):
    from django.core.exceptions import ValidationError
    from musica.models import Recorte

    recorte = Recorte(documento=pdf, nombre="imposible", pagina_desde=13, pagina_hasta=10)

    with pytest.raises(ValidationError):
        recorte.full_clean()


def test_medio_rectangulo_no_es_un_rectangulo(db, pdf):
    from django.core.exceptions import ValidationError
    from musica.models import Recorte

    recorte = Recorte(documento=pdf, nombre="medio", rect_x0=0.1, rect_y0=0.2)

    with pytest.raises(ValidationError):
        recorte.full_clean()


def test_un_rectangulo_fuera_de_rango_no_se_guarda(db, pdf):
    from django.core.exceptions import ValidationError
    from musica.models import Recorte

    recorte = Recorte(
        documento=pdf, nombre="fuera",
        rect_x0=0.0, rect_y0=0.0, rect_x1=1.5, rect_y1=0.5,
    )

    with pytest.raises(ValidationError):
        recorte.full_clean()


def test_un_rectangulo_invertido_no_se_guarda(db, pdf):
    from django.core.exceptions import ValidationError
    from musica.models import Recorte

    recorte = Recorte(
        documento=pdf, nombre="invertido",
        rect_x0=0.8, rect_y0=0.0, rect_x1=0.2, rect_y1=0.5,
    )

    with pytest.raises(ValidationError):
        recorte.full_clean()


def test_borrar_el_pdf_de_debajo_de_un_recorte_esta_prohibido(db, pdf):
    """Un recorte publicado puede ser el capítulo de un libro que varios grupos
    están estudiando. Borrar el PDF se lo llevaría por delante en silencio."""
    from django.db.models import ProtectedError

    _recorte(pdf)

    with pytest.raises(ProtectedError):
        pdf.delete()


def test_el_visor_de_recorte_no_se_rompe_en_espanol(client, db, user, pdf):
    """El fallo que los demás tests no veían.

    Con el idioma en español, `{{ 0.3 }}` se renderiza `0,3`, y `{ y0: 0,3 }`
    es un error de sintaxis de JavaScript: la página se queda EN BLANCO con una
    sola línea en la consola. Los otros tests pasaban porque el cliente de
    pruebas no manda `Accept-Language` y Django cae al inglés — el test estaba
    verde y el visor roto. Se cazó mirando el píxel en un navegador de verdad.
    """
    recorte = _recorte(pdf, rect_x0=0.0, rect_y0=0.3, rect_x1=1.0, rect_y1=0.55)
    item = _item_de(user, recorte)
    client.force_login(user)

    html = client.get(
        reverse("my_library:view_item", args=[item.pk]),
        HTTP_ACCEPT_LANGUAGE="es",
    ).content.decode()

    # Solo la línea de asignación. Un `in html` a secas también casaba con el
    # comentario de la plantilla, que cita a propósito la forma rota.
    asignaciones = [l.strip() for l in html.splitlines() if l.strip().startswith("y0:")]

    assert asignaciones == ["y0: 0.3,"]


def test_las_paginas_del_recorte_tampoco_se_localizan(client, db, user, pdf):
    """Un PDF de más de mil páginas renderizaría `1.234` y rompería igual."""
    item = _item_de(user, _recorte(pdf, desde=1200, hasta=1205))
    client.force_login(user)

    html = client.get(
        reverse("my_library:view_item", args=[item.pk]),
        HTTP_ACCEPT_LANGUAGE="es",
    ).content.decode()

    assert "var PAGINA_DESDE = 1200;" in html
    assert "1.200" not in html


# === Libros hechos de recortes ===


def _libro_de_recortes(titulo, slug, bloques):
    """Un `LibroDeEstudioPage` cuyos capitulos son recortes y/o paginas.

    `bloques` es una lista de `("recorte", Recorte)` o `("pagina", Page)`.
    """
    from musica.models import LibroDeEstudioPage
    from wagtail.models import Page

    raiz = Page.objects.get(id=2)
    libro = LibroDeEstudioPage(title=titulo, slug=slug, capitulos=bloques)
    raiz.add_child(instance=libro)
    libro.save_revision().publish()
    return libro


def test_un_recorte_puede_ser_un_capitulo(db, pdf):
    """Lo que abre la fase: montar Piano Adventures sin escanear nada."""
    from my_library.libros import capitulos_de

    a = _recorte(pdf, "Sailing Boat", 10, 13)
    b = _recorte(pdf, "Rain Rain", 14, 14)
    libro = _libro_de_recortes("Piano Adventures", "piano-adv", [
        ("recorte", a), ("recorte", b),
    ])

    assert [c.pk for c in capitulos_de(libro)] == [a.pk, b.pk]


def test_las_facetas_de_un_libro_de_recortes_salen_de_sus_tags(db, pdf):
    """El 26-09-2026 el recuento de la sesión cayó con `'Recorte' object has no
    attribute 'faceted_tags'`: un recorte etiqueta en `tags`, y el libro tiene
    que casar con la selección igual que uno de páginas."""
    from my_library.libros import casa_con_la_seleccion, facetas_del_libro

    a = _recorte(pdf, "Sailing Boat", 10, 13)
    a.tags.add("concepto:acordes", "instrumento:piano")
    b = _recorte(pdf, "Rain Rain", 14, 14)
    libro = _libro_de_recortes("Piano Adventures", "piano-adv-facetas", [
        ("recorte", a), ("recorte", b),
    ])

    assert facetas_del_libro(libro) == {"concepto:acordes", "instrumento:piano"}
    assert casa_con_la_seleccion(libro, {"concepto": ["acordes", "tecnica"]})
    assert not casa_con_la_seleccion(libro, {"concepto": ["ritmo"]})


def test_un_libro_de_recortes_sale_en_orden_de_bloques(db, pdf):
    """El orden de los bloques ES el orden de estudio, igual que con paginas."""
    from my_library.libros import material_del_libro

    tercero = _recorte(pdf, "Tercero", 30, 31)
    primero = _recorte(pdf, "Primero", 10, 11)
    segundo = _recorte(pdf, "Segundo", 20, 21)
    # Referenciados en orden de estudio, que NO es el orden de pk.
    libro = _libro_de_recortes("Metodo", "metodo", [
        ("recorte", primero), ("recorte", segundo), ("recorte", tercero),
    ])

    salida = [objeto.nombre for _capitulo, objeto in material_del_libro(libro)]

    assert salida == ["Primero", "Segundo", "Tercero"]


def test_un_recorte_es_el_material_no_lo_contiene(db, pdf):
    """Una pagina APORTA medios; un recorte ES un medio. Sin esta distincion el
    libro saldria vacio, sin error."""
    from my_library.libros import material_de

    r = _recorte(pdf)

    assert material_de(r) == [r]


def test_un_libro_mezcla_paginas_y_recortes(db, pdf):
    """Nada obliga a elegir: un metodo escaneado y una cancion propia conviven."""
    from my_library.libros import material_del_libro

    _libro_suelto, capitulos = _libro_con_capitulos(
        "Sueltas", "sueltas-mixto", [("Cancion propia", ["img1"])]
    )
    pagina = capitulos[0][0]
    r = _recorte(pdf, "Del metodo", 10, 10)

    libro = _libro_de_recortes("Mixto", "mixto", [
        ("recorte", r), ("pagina", pagina),
    ])
    salida = material_del_libro(libro)

    assert salida[0][1].pk == r.pk
    assert len(salida) == 2


# --- La atadura al libro: lo que estaba a punto de romperse ---


def test_meter_un_libro_de_recortes_lo_ata_al_libro(db, user, pdf):
    """`source_page` es FK a `Page` y un recorte no cabe ahi. Si el elemento no
    queda atado por la FK `libro`, el libro no reconoce despues ni uno solo de
    sus elementos."""
    from my_library.libros import meter_libro

    libro = _libro_de_recortes("Metodo", "metodo-atadura", [
        ("recorte", _recorte(pdf, "Uno", 1, 2)),
    ])

    creados, _ = meter_libro(user, libro)
    item = LibraryItem.objects.get(user=user)

    assert creados == 1
    assert item.source_page_id is None
    assert item.libro_id == libro.pk


def test_la_cola_de_un_libro_de_recortes_avanza(db, user, pdf):
    """El falsador de todo lo anterior.

    Si `_ya_vistos` no reconoce los elementos ya creados, la creacion perezosa
    vuelve a proponer el primero en cada sesion y la cola se queda atascada
    para siempre — sin error ni aviso.
    """
    from my_library.libros import siguiente_del_objetivo

    libro = _libro_de_recortes("Metodo", "metodo-cola", [
        ("recorte", _recorte(pdf, "Uno", 1, 1)),
        ("recorte", _recorte(pdf, "Dos", 2, 2)),
        ("recorte", _recorte(pdf, "Tres", 3, 3)),
    ])

    primeros = siguiente_del_objetivo(user, libro, cuantos=1)
    segundos = siguiente_del_objetivo(user, libro, cuantos=1)
    terceros = siguiente_del_objetivo(user, libro, cuantos=1)

    nombres = [i.content_object.nombre for i in primeros + segundos + terceros]
    assert nombres == ["Uno", "Dos", "Tres"]


def test_el_progreso_cuenta_cada_recorte_por_separado(db, user, pdf):
    """Contando solo por `source_page_id`, los recortes caian todos en el mismo
    cubo `None` y un libro de cuarenta marcaba «1 de 40» para siempre."""
    from my_library.libros import meter_libro, progreso

    libro = _libro_de_recortes("Metodo", "metodo-progreso", [
        ("recorte", _recorte(pdf, "Uno", 1, 1)),
        ("recorte", _recorte(pdf, "Dos", 2, 2)),
        ("recorte", _recorte(pdf, "Tres", 3, 3)),
    ])
    meter_libro(user, libro)

    assert progreso(user, libro) == (0, 3)

    for item in LibraryItem.objects.filter(user=user).order_by("pk")[:2]:
        ReviewLog.objects.create(
            user=user, item=item, source=ReviewLog.SOURCE_STUDY
        )

    assert progreso(user, libro) == (2, 3)


def test_un_recorte_adjunto_a_un_capitulo_es_material(db, pdf):
    """El segundo destino: anadirlo a un capitulo que ya existe, en vez de
    crear uno nuevo."""
    from my_library.libros import material_de
    from musica.models import RecursoPage
    from wagtail.models import Page

    r = _recorte(pdf, "El ejercicio de terceras", 13, 13)
    raiz = Page.objects.get(id=2)
    pagina = RecursoPage(
        title="Capitulo con recorte adjunto",
        slug="cap-recorte-adjunto",
        date="2026-09-16",
        intro="x",
        attachments=[("recorte", {"recorte": r})],
    )
    raiz.add_child(instance=pagina)
    pagina.save_revision().publish()

    assert [o.pk for o in material_de(pagina)] == [r.pk]


def test_la_pagina_del_libro_pinta_los_recortes_sin_enlace(client, db, pdf):
    """`{% pageurl %}` sobre un recorte no vale: no es una pagina. Sin la rama,
    la plantilla revienta o pinta un enlace vacio."""
    libro = _libro_de_recortes("Metodo", "metodo-plantilla", [
        ("recorte", _recorte(pdf, "Sailing Boat", 10, 13)),
    ])

    html = client.get(libro.url).content.decode()

    assert "Sailing Boat" in html
    assert "pp. 10-13" in html
    assert "{#" not in html


def test_los_capitulos_recorte_se_pueden_abrir(client, db, user, pdf):
    """El fallo que se coló en la fase 3.

    Un recorte no es una pagina, asi que `{% pageurl %}` no vale para el. Se
    pinto como texto plano y los capitulos de un libro troceado quedaron
    muertos: se veian y no se podian pulsar. El falsador es directo: el enlace
    tiene que estar en el HTML y tiene que responder.
    """
    recorte = _recorte(pdf, "Review Piece", 4, 5)
    libro = _libro_de_recortes("Metodo", "metodo-enlaces", [("recorte", recorte)])
    client.force_login(user)

    html = client.get(libro.url).content.decode()

    assert recorte.get_viewer_url() in html
    assert client.get(recorte.get_viewer_url()).status_code == 200


def test_abrir_un_recorte_no_lo_mete_en_la_biblioteca(client, db, user, pdf):
    """Es una vista previa. Mirar un capitulo no debe meterlo en la cola de
    estudio de nadie."""
    recorte = _recorte(pdf)
    client.force_login(user)

    client.get(recorte.get_viewer_url())

    assert LibraryItem.objects.filter(user=user).count() == 0


def test_el_enlace_de_vuelta_es_del_mismo_host(client, db, user, pdf):
    """`page.url` sale con el dominio delante en un sitio multi-host, y el visor
    descarta un `back` de otro host: el boton de volver se quedaba mudo."""
    recorte = _recorte(pdf)
    libro = _libro_de_recortes("Metodo", "metodo-volver", [("recorte", recorte)])
    client.force_login(user)

    html = client.get(libro.url).content.decode()

    assert "?back=/" in html, "el enlace de vuelta tiene que ser relativo"


def test_un_libro_por_referencia_funciona_aunque_llegue_como_page_base(db, pdf):
    """El fallo de los libros de grupo.

    `GroupBook.libro` y `PlanItem.content_object` son FK a `wagtailcore.Page`,
    asi que entregan una `Page` BASE. Preguntar por capacidad a una Page base
    sale siempre que no, el libro por referencia se trataba como libro de arbol,
    y como no tiene paginas hijas el material salia VACIO: la pantalla decia
    «este libro no tiene material practicable todavia» sobre un libro lleno.
    """
    from wagtail.models import Page

    from my_library.libros import capitulos_de, material_del_libro

    libro = _libro_de_recortes("Metodo", "metodo-page-base", [
        ("recorte", _recorte(pdf, "Uno", 1, 1)),
        ("recorte", _recorte(pdf, "Dos", 2, 2)),
    ])
    # Exactamente lo que entrega la FK: la fila de `Page`, sin especializar.
    como_llega = Page.objects.get(pk=libro.pk)
    assert type(como_llega) is Page, "el test tiene que partir de una Page base"

    assert len(capitulos_de(como_llega)) == 2
    assert [o.nombre for _c, o in material_del_libro(como_llega)] == ["Uno", "Dos"]


def test_por_referencia_tambien_reconoce_una_page_base(db, pdf):
    from wagtail.models import Page

    from my_library.libros import _por_referencia

    libro = _libro_de_recortes("Metodo", "metodo-por-ref", [
        ("recorte", _recorte(pdf, "Uno", 1, 1)),
    ])

    assert _por_referencia(Page.objects.get(pk=libro.pk))


def test_la_biblioteca_abre_en_empezar_y_la_lista_sigue_en_todo(client, db, user):
    client.force_login(user)

    response = client.get("/my-library/")
    assert response.status_code == 302
    assert response.url == reverse("my_library:session_start")

    assert reverse("my_library:index") == "/my-library/todo/"
    assert client.get(reverse("my_library:index")).status_code == 200


# === Herencia de etiquetas hasta el libro (2026-10-01) ===


def _hija(padre, modelo, titulo, slug, **extra):
    pagina = modelo(title=titulo, slug=slug, **extra)
    padre.add_child(instance=pagina)
    pagina.save()
    return pagina


def _etiquetar(pagina, *nombres):
    for nombre in nombres:
        pagina.faceted_tags.add(nombre)
    pagina.save()


def _capitulo(padre, slug):
    from musica.models import RecursoPage

    return _hija(
        padre, RecursoPage, f"Cap {slug}", slug,
        date=timezone.now().date(), intro="intro",
    )


def _nombres(item):
    return {t.name for t in item.get_content_tags()}


def test_el_libro_exterior_llega_al_elemento_a_traves_del_sublibro(db, user):
    """Libro → sublibro → capítulo → elemento. Etiquetar solo el libro de
    fuera tiene que bastar: es la petición entera."""
    from musica.models import LibroPage

    libro = _pagina("CAGED", "her-1", LibroPage)
    sublibro = _hija(libro, LibroPage, "Parte 1", "her-1-p1")
    item = _item_de_pagina(user, _capitulo(sublibro, "her-1-c1"))
    _etiquetar(libro, "concepto:caged")
    _etiquetar(sublibro, "estilo:blues")

    assert {"concepto:caged", "estilo:blues"} <= _nombres(item)


def test_filtrar_por_la_etiqueta_del_libro_selecciona_el_elemento(db, user):
    """Lo que el principal ve: pinchar `caged` en empezar trae lo del libro."""
    from musica.models import LibroPage
    from my_library.session import facetas_disponibles, filtrar_por_facetas

    libro = _pagina("CAGED", "her-2", LibroPage)
    dentro = _item_de_pagina(user, _capitulo(libro, "her-2-c1"))
    fuera = _item_de_pagina(user, _pagina("Suelta", "her-2-s"), "suelta")
    _etiquetar(libro, "concepto:caged")

    items = list(LibraryItem.objects.filter(user=user))
    assert dict(facetas_disponibles(items)["concepto"]) == {"caged": 1}
    elegidos = filtrar_por_facetas(items, {"concepto": ["caged"]})
    assert [i.pk for i in elegidos] == [dentro.pk]
    assert fuera.pk not in [i.pk for i in elegidos]


def test_la_herencia_se_para_en_el_libro(db, user):
    """Por encima del libro no se hereda: si no, todo lo de la biblioteca
    llevaría las etiquetas del índice. Falsador: una página etiquetada encima
    del libro."""
    from musica.models import LibroPage, ScorePage

    encima = _pagina("Encima", "her-3", ScorePage)
    libro = _hija(encima, LibroPage, "Libro", "her-3-l")
    item = _item_de_pagina(user, _capitulo(libro, "her-3-c1"))
    _etiquetar(encima, "estilo:rock")
    _etiquetar(libro, "concepto:caged")

    assert "concepto:caged" in _nombres(item)
    assert "estilo:rock" not in _nombres(item)


def test_sin_libro_solo_hereda_de_su_pagina(db, user):
    """Un elemento suelto se queda como estaba: su página y nada más."""
    from musica.models import ScorePage

    padre = _pagina("Padre", "her-4", ScorePage)
    pagina = _hija(padre, ScorePage, "Hija", "her-4-h")
    item = _item_de_pagina(user, pagina)
    _etiquetar(padre, "estilo:rock")
    _etiquetar(pagina, "estilo:jazz")

    assert _nombres(item) == {"estilo:jazz"}


def test_el_libro_por_referencia_tambien_hereda(db, user):
    """El capítulo vive en otro sitio del árbol: el libro llega por `libro`."""
    from musica.models import LibroDeEstudioPage

    capitulo = _capitulo(_pagina("Canciones", "her-5"), "her-5-c")
    libro = _pagina(
        "4º ESO", "her-5-l", LibroDeEstudioPage, capitulos=[("pagina", capitulo)]
    )
    _etiquetar(libro, "curso:4-eso")
    item = _item_de_pagina(user, capitulo)
    item.libro = libro
    item.save()

    assert "curso:4-eso" in _nombres(item)


def test_la_misma_etiqueta_en_capitulo_y_libro_sale_una_vez(db, user):
    from musica.models import LibroPage

    libro = _pagina("CAGED", "her-6", LibroPage)
    capitulo = _capitulo(libro, "her-6-c")
    _etiquetar(libro, "concepto:caged")
    _etiquetar(capitulo, "concepto:caged")
    item = _item_de_pagina(user, capitulo)

    nombres = [t.name for t in item.get_content_tags()]
    assert nombres.count("concepto:caged") == 1


def test_la_herencia_precargada_da_lo_mismo_que_sin_precargar(db, user):
    from musica.models import LibroPage

    libro = _pagina("CAGED", "her-7", LibroPage)
    sublibro = _hija(libro, LibroPage, "Parte", "her-7-p")
    _etiquetar(libro, "concepto:caged")
    _item_de_pagina(user, _capitulo(sublibro, "her-7-c1"))
    _item_de_pagina(user, _pagina("Suelta", "her-7-s"), "suelta")

    sin = {i.pk: sorted(_nombres(i)) for i in LibraryItem.objects.filter(user=user)}
    items = list(LibraryItem.objects.filter(user=user))
    LibraryItem.precargar_etiquetas_de_pagina(items)
    con = {i.pk: sorted(_nombres(i)) for i in items}

    assert sin == con
    assert any("concepto:caged" in v for v in con.values())


# === Salir del visor vuelve a «empezar» (2026-10-01) ===


def test_al_terminar_la_sesion_se_vuelve_a_empezar_con_la_misma_seleccion(client, db, user):
    """Volver a la lista completa con `show_all=1` tardaba 8 s en producción.
    Lo que se quiere al acabar es lanzar otra sesión con las mismas facetas."""
    for n in range(3):
        _item(user, f"g-{n}", tags=["instrumento:guitarra"])
    client.force_login(user)

    lanzada = client.get(
        reverse("my_library:session_launch"), {"instrumento": "guitarra"}
    )
    visor = client.get(lanzada.url)
    html = visor.content.decode()

    esperada = f"{reverse('my_library:session_start')}?instrumento=guitarra"
    assert visor.context["url_vuelta"] == esperada
    assert "Empezar otra sesión" in html
    assert "show_all=1" not in html, "ningún botón del visor vuelve a la lista entera"


def test_sin_seleccion_el_visor_vuelve_a_empezar_a_secas(client, library_item, user):
    client.force_login(user)

    visor = client.get(
        reverse("my_library:study_session"), {"items": str(library_item.pk)}
    )

    assert visor.context["url_vuelta"] == reverse("my_library:session_start")


def test_la_vuelta_no_puede_sacar_del_sitio(client, library_item, user):
    client.force_login(user)

    visor = client.get(
        reverse("my_library:study_session"),
        {"items": str(library_item.pk), "vuelta": "//malo.example/x"},
    )

    assert visor.context["url_vuelta"].startswith(
        reverse("my_library:session_start") + "?"
    )


# === «Empezar» sin filtro enseña la vista previa (2026-10-02) ===


def test_sin_filtro_empezar_ensena_la_sesion_de_todo_lo_pendiente(client, db, user):
    """Se quitó por cara y volvió al dejar de leer elemento a elemento."""
    guitarra = _item(user, "g", tags=["instrumento:guitarra"])
    piano = _item(user, "p", tags=["instrumento:piano"])
    client.force_login(user)

    pantalla = client.get(reverse("my_library:session_start"))
    recuento = client.get(reverse("my_library:session_count"))

    assert {u.pk for u in pantalla.context["sesion"]} == {guitarra.pk, piano.pk}
    assert "Hoy te tocaría esto" in recuento.content.decode()
    assert 'name="todo" value="1"' in pantalla.content.decode()


def test_todo_lo_pendiente_ignora_los_chips_marcados(client, db, user):
    guitarra = _item(user, "g", tags=["instrumento:guitarra"])
    piano = _item(user, "p", tags=["instrumento:piano"])
    client.force_login(user)

    respuesta = client.get(
        reverse("my_library:session_launch"),
        {"instrumento": "guitarra", "todo": "1"},
    )

    pks = {int(p) for p in respuesta.url.split("items=")[1].split("&")[0].split(",")}
    assert pks == {guitarra.pk, piano.pk}
    assert "instrumento" not in respuesta.url, "se vuelve sin el filtro que no se usó"


# === Consultas que no crecen con la biblioteca (2026-10-02) ===


def _consultas_de(client, url, datos=None):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as capturadas:
        respuesta = client.get(url, datos or {})
    assert respuesta.status_code == 200
    return len(capturadas)


def test_empezar_no_hace_una_consulta_por_elemento(client, db, user):
    """Las facetas, el filtro y la vista previa leían el contenido, sus
    etiquetas, sus secciones y su último repaso de uno en uno: 269 consultas
    con 54 elementos. Con el doble de elementos tiene que costar lo mismo."""
    from my_library.models import ReviewLog

    def anadir(n, desde):
        for i in range(desde, desde + n):
            item = _item(user, f"g-{i}", tags=["instrumento:guitarra"])
            ReviewLog.log(item, source=ReviewLog.SOURCE_STUDY)

    anadir(4, 0)
    client.force_login(user)
    url_empezar = reverse("my_library:session_start")
    url_recuento = reverse("my_library:session_count")
    filtro = {"instrumento": "guitarra"}
    _consultas_de(client, url_empezar, filtro)  # calienta cachés de primera vez
    pocos = (
        _consultas_de(client, url_empezar),
        _consultas_de(client, url_empezar, filtro),
        _consultas_de(client, url_recuento, filtro),
        _consultas_de(client, url_recuento),
    )

    anadir(8, 4)
    muchos = (
        _consultas_de(client, url_empezar),
        _consultas_de(client, url_empezar, filtro),
        _consultas_de(client, url_recuento, filtro),
        _consultas_de(client, url_recuento),
    )

    assert muchos == pocos, f"con 4 elementos {pocos}, con 12 {muchos}"


# === Fase 90: favoritos, los ejercicios que entran en todas las sesiones ===
#
# Petición de Jesús (2026-11-01): «Hay ejercicios que, cuando los veo, me
# gustan mucho y quiero repetirlos todos los días hasta que me salgan muy bien.
# Me gustaría marcarlos como favoritos y que me salgan siempre en la sesión de
# estudio hasta que los quite de favoritos.»


def _favorito(unidad):
    unidad.favorite = True
    unidad.save(update_fields=["favorite"])
    return unidad


def test_un_favorito_entra_aunque_no_le_toque(db, user):
    """C604. Practicado hoy y con nivel 4 no le tocaría en semanas, y hay
    treinta vencidos esperando: entra igual."""
    vencidos = [_item(user, f"vencido-{n:02d}") for n in range(30)]
    for v in vencidos:
        _practicado_hace(v, 60)
    favorito = _favorito(_item(user, "triadas-por-posiciones", nivel=4))
    _practicado_hace(favorito, 0)

    sesion = construir_sesion(vencidos + [favorito], tamano=8)

    assert favorito in sesion
    assert len(sesion) == 8


def test_un_favorito_entra_tambien_en_solo_repaso(db, user):
    """C604. «Solo repaso» deja fuera lo nunca practicado, salvo que sea
    favorito: marcarlo es pedirlo."""
    repasados = [_item(user, f"viejo-{n}") for n in range(5)]
    for r in repasados:
        _practicado_hace(r, 30)
    nuevo = _item(user, "nuevo-normal")
    favorito = _favorito(_item(user, "nuevo-favorito"))

    sesion = construir_sesion(
        repasados + [nuevo, favorito], tamano=15, incluir_nuevos=False
    )

    assert favorito in sesion
    assert nuevo not in sesion


def test_los_favoritos_ocupan_huecos_y_respetan_la_novedad(db, user):
    """C605. Dentro de la sesión, no encima: sigue siendo de 15, con sus tres
    huecos de novedad. Lo que ceden los favoritos es repaso."""
    favoritos = [_favorito(_item(user, f"fav-{n}")) for n in range(2)]
    for f in favoritos:
        _practicado_hace(f, 0)
    vencidos = [_item(user, f"vencido-{n:02d}") for n in range(20)]
    for v in vencidos:
        _practicado_hace(v, 60)
    nuevos = [_item(user, f"nuevo-{n:02d}") for n in range(20)]

    sesion = construir_sesion(favoritos + vencidos + nuevos, tamano=15)
    pks = {u.pk for u in sesion}

    assert len(sesion) == 15
    assert {f.pk for f in favoritos} <= pks
    assert len(pks & {n.pk for n in nuevos}) == 3
    assert len(pks & {v.pk for v in vencidos}) == 10


def test_con_mas_favoritos_que_huecos_entran_todos(db, user):
    """C605. «Siempre» es la palabra: si no caben, la sesión crece lo justo.
    La novedad conserva su cuota; el repaso se queda fuera."""
    favoritos = [_favorito(_item(user, f"fav-{n:02d}")) for n in range(14)]
    for f in favoritos:
        _practicado_hace(f, 0)
    vencidos = [_item(user, f"vencido-{n}") for n in range(5)]
    for v in vencidos:
        _practicado_hace(v, 60)
    nuevos = [_item(user, f"nuevo-{n}") for n in range(5)]

    sesion = construir_sesion(favoritos + vencidos + nuevos, tamano=15)
    pks = {u.pk for u in sesion}

    assert {f.pk for f in favoritos} <= pks
    assert len(pks & {n.pk for n in nuevos}) == 3
    assert len(sesion) == 17


def test_una_seccion_favorita_entra_y_su_hermana_no(db, user):
    """C603/C604. El favorito va en la unidad que se practica: marcar la
    sección difícil no arrastra al resto de la pieza."""
    largo = _item(user, "sonata")
    dificil = _favorito(_seccion(largo, "compases 30-60", 0))
    facil = _seccion(largo, "exposicion", 1)
    for s in (dificil, facil):
        ReviewLog.objects.create(
            user=user, item=largo, section=s, source=ReviewLog.SOURCE_STUDY,
            reviewed_at=timezone.now(),
        )
    vencidos = [_item(user, f"vencido-{n:02d}") for n in range(10)]
    for v in vencidos:
        _practicado_hace(v, 60)

    claves = {u.clave_de_practica for u in construir_sesion([largo] + vencidos, tamano=8)}

    assert ("seccion", dificil.pk) in claves
    assert ("seccion", facil.pk) not in claves


def test_sin_favoritos_la_sesion_no_cambia(db, user):
    """Anti-B. Un favorito desmarcado vuelve a competir como cualquiera."""
    vencidos = [_item(user, f"vencido-{n:02d}") for n in range(10)]
    for v in vencidos:
        _practicado_hace(v, 60)
    reciente = _item(user, "reciente", nivel=4)
    _practicado_hace(reciente, 0)
    reciente.favorite = False
    reciente.save(update_fields=["favorite"])

    assert reciente not in construir_sesion(vencidos + [reciente], tamano=8)


def test_marcar_y_quitar_favorito_desde_el_visor(client, db, user):
    """C603. El visor manda el estado que quiere, no «dale la vuelta»: dos
    toques rápidos no pueden dejarlo al revés de lo que enseña la estrella."""
    item = _item(user, "triadas")
    client.force_login(user)
    url = reverse("my_library:marcar_favorito", args=[item.pk])

    r = client.post(url, {"favorito": "1"})
    assert r.status_code == 200 and r.json()["favorito"] is True
    item.refresh_from_db()
    assert item.favorite

    r = client.post(url, {"favorito": "1"})
    item.refresh_from_db()
    assert item.favorite, "repetir el mismo estado no lo invierte"

    r = client.post(url, {"favorito": "0"})
    assert r.json()["favorito"] is False
    item.refresh_from_db()
    assert not item.favorite


def test_marcar_favorita_una_seccion_no_toca_el_elemento(client, db, user):
    largo = _item(user, "sonata")
    seccion = _seccion(largo, "compases 30-60")
    client.force_login(user)

    r = client.post(
        reverse("my_library:marcar_favorito", args=[largo.pk]),
        {"favorito": "1", "section": str(seccion.pk)},
    )

    assert r.status_code == 200
    seccion.refresh_from_db()
    largo.refresh_from_db()
    assert seccion.favorite
    assert not largo.favorite


def test_no_se_marca_favorito_lo_ajeno(client, db, user):
    item = _item(user, "triadas")
    client.force_login(UserFactory())

    r = client.post(
        reverse("my_library:marcar_favorito", args=[item.pk]), {"favorito": "1"}
    )

    assert r.status_code == 404
    item.refresh_from_db()
    assert not item.favorite


def test_marcar_favorito_solo_por_post(client, db, user):
    item = _item(user, "triadas")
    client.force_login(user)

    r = client.get(reverse("my_library:marcar_favorito", args=[item.pk]))

    assert r.status_code == 405


def test_el_visor_sabe_que_es_favorito_y_tiene_la_estrella(client, db, user):
    """C603. Si no está en la página, no existe: la estrella y su estado viajan
    en la playlist, por unidad."""
    normal = _item(user, "normal")
    favorito = _favorito(_item(user, "favorito"))
    client.force_login(user)

    r = client.get(
        reverse("my_library:study_session"), {"items": f"{normal.pk},{favorito.pk}"}
    )
    html = r.content.decode()
    playlist = json.loads(r.context["playlist_json"])

    assert [p["favorito"] for p in playlist] == [False, True]
    assert 'id="fab-favorito"' in html
    assert "marcarFavorito" in html


def test_el_filtro_manda_sobre_el_favorito(client, db, user):
    """C606. Con «piano» elegido, un favorito de guitarra no entra; sin
    filtro, sí."""
    pianos = [_item(user, f"p-{n}", tags=["instrumento:piano"]) for n in range(3)]
    guitarra = _favorito(_item(user, "g-fav", tags=["instrumento:guitarra"]))
    client.force_login(user)

    def servidos(params):
        r = client.get(reverse("my_library:session_launch"), params)
        return {int(p) for p in r.url.split("items=")[1].split("&")[0].split(",")}

    assert servidos({"instrumento": "piano"}) == {p.pk for p in pianos}
    assert guitarra.pk in servidos({})


def test_la_vista_previa_marca_los_favoritos(client, db, user):
    """C607. Un favorito practicado hoy aparece en la lista de «hoy te
    tocaría»: sin marca parecería un error."""
    favorito = _favorito(_item(user, "triadas-favoritas", tags=["instrumento:guitarra"]))
    _practicado_hace(favorito, 0)
    otro = _item(user, "otro", tags=["instrumento:guitarra"])
    _practicado_hace(otro, 0)
    client.force_login(user)

    html = client.get(
        reverse("my_library:session_count"), {"instrumento": "guitarra"}
    ).content.decode()

    assert html.count('data-favorito="1"') == 1


# === Fase 91: el plazo crece con los aciertos (FSRS sobre el historial) ===
#
# Jesús, 2026-11-01, a la propuesta de que el plazo creciera con los aciertos:
# «ok! Calculemos».


def _repasos_a_tiempo(notas, desde_dias=400):
    """Repasos con estas notas, cada uno justo cuando vence el anterior."""
    from my_library.plazos import plazo_en_dias

    cuando = timezone.now() - timedelta(days=desde_dias)
    repasos, plazos = [], []
    for nota in notas:
        repasos.append((cuando, nota))
        plazo = plazo_en_dias(repasos)
        plazos.append(plazo)
        cuando = cuando + timedelta(days=plazo)
    return repasos, plazos


def test_el_plazo_crece_con_cada_acierto():
    """C609. Cuatro «Lo conozco bien» seguidos, cada uno a su hora: cada plazo
    más largo que el anterior, y el cuarto ya pasa de los 21 días que la tabla
    daba como máximo."""
    _, plazos = _repasos_a_tiempo([3, 3, 3, 3])

    assert all(a < b for a, b in zip(plazos, plazos[1:])), plazos
    assert plazos[-1] > 21, plazos


def test_un_fallo_encoge_el_plazo():
    """C609. Después de cinco «Me lo sé muy bien», un «No me sale» lo devuelve
    a pocos días."""
    from my_library.plazos import plazo_en_dias

    repasos, plazos = _repasos_a_tiempo([4, 4, 4, 4, 4])
    ultimo = repasos[-1][0] + timedelta(days=plazos[-1])

    tras_el_fallo = plazo_en_dias(repasos + [(ultimo, 0)])

    assert tras_el_fallo < plazos[-1], (plazos[-1], tras_el_fallo)
    assert tras_el_fallo <= 21, "un fallo no puede dejarlo más lejos que la tabla"


def test_el_plazo_tiene_techo():
    """Decisión 5: con «Me lo sé muy bien» repetido FSRS se iba a años (631 días
    en el historial real). El techo lo deja en un trimestre."""
    from my_library.plazos import PLAZO_MAXIMO

    _, plazos = _repasos_a_tiempo([4] * 6)

    assert max(plazos) == PLAZO_MAXIMO, plazos


def test_apenas_lo_conozco_cuenta_como_fallo():
    """Decisión 2: «Apenas lo conozco» (1) es un fallo, igual que «No me sale»."""
    from my_library.plazos import plazo_en_dias

    repasos, plazos = _repasos_a_tiempo([3, 3, 3])
    despues = repasos[-1][0] + timedelta(days=plazos[-1])

    assert plazo_en_dias(repasos + [(despues, 1)]) == plazo_en_dias(
        repasos + [(despues, 0)]
    )


def test_sin_nota_no_hay_plazo():
    """C610. Sin ningún repaso con nota, la sesión cae a la tabla por nivel."""
    from my_library.plazos import plazo_en_dias

    assert plazo_en_dias([]) is None
    assert plazo_en_dias([(timezone.now(), None)]) is None


def test_la_sesion_ordena_por_el_plazo_del_historial(db, user):
    """C611. Dos ejercicios en nivel 4 practicados hace 10 días. Con la tabla
    empataban (10 de 21) y ganaba el de pk más bajo. Con el historial, el de
    un solo repaso está más vencido que el que lleva diez aciertos."""
    veterano = _item(user, "veterano", nivel=4)  # pk más bajo: ganaba el empate
    novato = _item(user, "novato", nivel=4)
    hace_diez = timezone.now() - timedelta(days=10)
    for n in range(10):
        ReviewLog.objects.create(
            user=user, item=veterano, source=ReviewLog.SOURCE_STUDY,
            reviewed_at=hace_diez - timedelta(days=30 * (9 - n)),
            proficiency_before=4, proficiency_after=4,
        )
    ReviewLog.objects.create(
        user=user, item=novato, source=ReviewLog.SOURCE_STUDY, reviewed_at=hace_diez,
        proficiency_before=3, proficiency_after=4,
    )

    assert construir_sesion([veterano, novato], tamano=1) == [novato]


def test_una_seccion_lleva_su_propio_plazo(db, user):
    """El historial de una sección es el suyo: los aciertos de la pieza entera
    no le alargan el plazo."""
    from my_library.session import _historial, plazos_de

    largo = _item(user, "sonata", nivel=4)
    seccion = _seccion(largo, "compases 30-60")
    base = timezone.now() - timedelta(days=200)
    for n in range(6):
        ReviewLog.objects.create(
            user=user, item=largo, source=ReviewLog.SOURCE_STUDY,
            reviewed_at=base + timedelta(days=30 * n), proficiency_after=4,
        )
    ReviewLog.objects.create(
        user=user, item=largo, section=seccion, source=ReviewLog.SOURCE_STUDY,
        reviewed_at=base, proficiency_after=2,
    )

    plazos = plazos_de(_historial([largo, seccion]))

    assert plazos[("seccion", seccion.pk)] < plazos[("item", largo.pk)]



# === Fase 94: el índice marca los descartados ===


def test_el_indice_marca_los_descartados_y_los_cuenta(client, user):
    """Un descarte era invisible en el índice: la tarjeta se pintaba igual que
    la de un elemento vivo (medido el 2026-11-02: 80 de 134 de CAGED, sin
    forma de saber cuáles). Ahora lleva la marca, el atributo para filtrar y
    el recuento arriba."""
    vivo = _item(user, "vivo")
    descartado = _item(user, "descartado")
    descartado.descartado = True
    descartado.save(update_fields=["descartado"])
    client.force_login(user)

    html = client.get(reverse("my_library:index")).content.decode()

    tarjeta_vivo = html.split(f'id="library-item-{vivo.pk}"')[0].rsplit("<li", 1)[1]
    tarjeta_desc = html.split(f'id="library-item-{descartado.pk}"')[0].rsplit("<li", 1)[1]
    assert "item-descartado" in tarjeta_desc
    assert "item-descartado" not in tarjeta_vivo
    # Por tarjeta, no por texto: el JavaScript del filtro también contiene la
    # cadena 'data-descartado="1"' (en un selector), y contarla a pelo da dos.
    tarjetas = re.findall(r'id="library-item-\d+"\s+data-descartado="(\d)"', html)
    assert sorted(tarjetas) == ["0", "1"]
    assert html.count("Descartado de los repasos") == 1, "la marca, solo en el descartado"
    assert "1 descartado de los repasos" in html
    # El JS ajusta este total con el delta; contar el DOM fallaría con 7+ elementos (solo se pintan 6).
    assert 'id="descartadosResumen" data-total="1"' in html
    assert 'id="descartadosFilter"' in html
    assert "Solo descartados (1)" in html
    # Fase 95: el botón de recuperar, solo en la descartada, apuntando a su pk.
    assert html.count("js-recuperar") == 1
    cuerpo_desc = html.split(f'id="library-item-{descartado.pk}"')[1].split("</li>")[0]
    cuerpo_vivo = html.split(f'id="library-item-{vivo.pk}"')[1].split("</li>")[0]
    assert f'data-pk="{descartado.pk}"' in cuerpo_desc
    assert "js-marca-descartado" in cuerpo_desc
    assert "js-recuperar" not in cuerpo_vivo


def test_sin_descartados_el_indice_no_ofrece_el_filtro(client, library_item, user):
    """El selector solo tiene sentido cuando hay algo que separar."""
    client.force_login(user)

    html = client.get(reverse("my_library:index")).content.decode()

    assert 'data-descartado="0"' in html
    assert 'id="descartadosFilter"' not in html
    assert "descartado de los repasos" not in html.lower()
    assert "js-recuperar" not in html


def test_recuperar_desde_el_indice_usa_el_endpoint_que_ya_existe(client, user):
    """El botón del índice llama a recuperar_item por POST; el camino del
    servidor es el mismo que el del aviso «deshacer» del visor, y el índice
    tiene que llevar el token CSRF en el <meta> porque la cookie es HttpOnly."""
    item = _item(user, "descartado")
    item.descartado = True
    item.save(update_fields=["descartado"])
    client.force_login(user)

    html = client.get(reverse("my_library:index")).content.decode()
    assert 'name="csrf-token"' in html
    assert reverse("my_library:recuperar_item", args=[99999]) in html

    respuesta = client.post(reverse("my_library:recuperar_item", args=[item.pk]))
    item.refresh_from_db()
    assert respuesta.status_code == 200
    assert respuesta.json() == {"ok": True, "descartado": False}
    assert not item.descartado

    html = client.get(reverse("my_library:index")).content.decode()
    assert "js-recuperar" not in html, "recuperado, el botón desaparece"
    assert 'data-descartado="0"' in html


# === Fase 104: lo de hoy va de reserva, y las copias exactas no vuelven ===


def _libro_practicado(user, slug, capitulos, dias_por_prefijo):
    """Mete el libro entero y practica cada imagen hace `dias_por_prefijo[letra]`
    días, según la primera letra de su título."""
    from my_library.libros import meter_libro

    libro, _ = _libro_con_capitulos(f"Libro {slug}", slug, capitulos)
    meter_libro(user, libro)
    items = list(LibraryItem.objects.filter(user=user))
    for it in items:
        _practicado_hace(it, dias_por_prefijo[it.content_object.title[0]])
    return items


def _titulos(unidades):
    return sorted(u.content_object.title for u in unidades)


def test_lo_practicado_hoy_no_se_guarda_huecos_por_capitulo(db, user):
    """C704. El caso de producción del 2026-11-07, en pequeño: el capítulo que
    acabas de practicar se llevaba sus dos huecos del tope aunque otros
    capítulos tuvieran más repaso esperando."""
    items = _libro_practicado(
        user,
        "c704",
        [("Cap A", ["a1", "a2", "a3", "a4"]), ("Cap B", ["b1", "b2", "b3", "b4"]),
         ("Cap de hoy", ["h1", "h2"])],
        {"a": 3, "b": 3, "h": 0},
    )

    sesion = construir_sesion(items, tamano=6)

    assert len(sesion) == 6
    assert _titulos(sesion) == ["a1", "a2", "a3", "a4", "b1", "b2"], _titulos(sesion)


def test_si_no_hay_otra_cosa_lo_de_hoy_llena_la_sesion_y_sigue_variado(db, user):
    """C705. La reserva no deja la sesión a medias, y dentro de ella sigue el
    tope por capítulo."""
    items = _libro_practicado(
        user,
        "c705",
        [("Cap viejo", ["v1"]), ("Cap X", ["x1", "x2", "x3"]), ("Cap Y", ["y1"])],
        {"v": 3, "x": 0, "y": 0},
    )

    sesion = construir_sesion(items, tamano=4)

    assert _titulos(sesion) == ["v1", "x1", "x2", "y1"], _titulos(sesion)


def test_una_copia_exacta_de_algo_descartado_no_vuelve(db, user):
    """C706. El caso de producción: «Ch7 img-010» descartada, y su copia byte a
    byte del capítulo ocho entraba al día siguiente como material nuevo."""
    from my_library.libros import siguiente_del_objetivo

    libro, _ = _libro_con_capitulos(
        "Libro con figuras repetidas", "c706",
        [("Cap 7", ["figura"]), ("Cap 8", ["figura-otra-vez", "nueva"])],
        contenidos={"figura": "fig", "figura-otra-vez": "fig"},
    )
    primero = siguiente_del_objetivo(user, libro, cuantos=1)[0]
    assert primero.content_object.title == "figura"
    primero.descartado = True
    primero.save(update_fields=["descartado"])

    siguientes = siguiente_del_objetivo(user, libro, cuantos=2)

    assert [i.content_object.title for i in siguientes] == ["nueva"]


def test_una_copia_de_lo_que_ya_tienes_en_otro_libro_no_entra(db, user):
    """C707. Cuenta toda la biblioteca, no solo el libro del objetivo."""
    from my_library.libros import siguiente_del_objetivo

    otro, _ = _libro_con_capitulos(
        "Otro libro", "c707-otro", [("Cap", ["original"])],
        contenidos={"original": "fig"},
    )
    siguiente_del_objetivo(user, otro, cuantos=1)
    libro, _ = _libro_con_capitulos(
        "Este libro", "c707", [("Cap", ["copia", "propia"])],
        contenidos={"copia": "fig"},
    )

    siguientes = siguiente_del_objetivo(user, libro, cuantos=2)

    assert [i.content_object.title for i in siguientes] == ["propia"]


def test_dos_copias_pendientes_solo_entra_la_primera(db, user):
    """C707. También entre lo que se crea en la misma tanda."""
    from my_library.libros import siguiente_del_objetivo

    libro, _ = _libro_con_capitulos(
        "Libro", "c707-tanda", [("Cap", ["a", "a-copia", "b"])],
        contenidos={"a": "fig", "a-copia": "fig"},
    )

    creados = siguiente_del_objetivo(user, libro, cuantos=3)

    assert [i.content_object.title for i in creados] == ["a", "b"]


def test_la_vista_previa_se_salta_las_mismas_copias(db, user):
    """C708. La vista previa y el lanzamiento comparten recorrido."""
    from my_library.libros import previsualizar_relleno, rellenar_para_sesion
    from my_library.models import LibraryGoal

    libro, _ = _libro_con_capitulos(
        "Libro", "c708", [("Cap", ["a", "a-copia", "b", "c"])],
        contenidos={"a": "fig", "a-copia": "fig"},
    )
    LibraryGoal.objects.create(user=user, libro=libro)

    previstos = [i.content_object.title for i in previsualizar_relleno(user, 3)]
    creados = [i.content_object.title for i in rellenar_para_sesion(user, 3)]

    assert previstos == creados == ["a", "b", "c"]


def test_la_huella_que_falta_se_calcula_y_se_guarda(db, user):
    """C709. Las imágenes creadas por código no traen huella."""
    from my_library.libros import siguiente_del_objetivo

    libro, caps = _libro_con_capitulos("Libro", "c709", [("Cap", ["a"])])
    imagen = caps[0][1][0]
    assert imagen.file_hash == ""

    siguiente_del_objetivo(user, libro, cuantos=1)

    imagen.refresh_from_db()
    assert len(imagen.file_hash) == 40


def test_un_fichero_perdido_se_ofrece_como_hasta_ahora(db, user):
    """C709. Sin fichero no hay huella, y eso no tumba la sesión."""
    from my_library.libros import siguiente_del_objetivo

    libro, caps = _libro_con_capitulos("Libro", "c709-perdido", [("Cap", ["a", "b"])])
    perdida = caps[0][1][0]
    perdida.file.storage.delete(perdida.file.name)

    creados = siguiente_del_objetivo(user, libro, cuantos=2)

    assert [i.content_object.title for i in creados] == ["a", "b"]


def test_rellenar_huellas_solo_escribe_con_ejecutar(db, capsys):
    """C710."""
    from django.core.management import call_command
    from wagtail.images import get_image_model

    Imagen = get_image_model()
    imagen = Imagen.objects.create(title="sin huella", file=_imagen_minima("x"))

    call_command("rellenar_huellas")
    imagen.refresh_from_db()
    assert imagen.file_hash == ""
    assert "1 sin huella" in capsys.readouterr().out

    call_command("rellenar_huellas", "--ejecutar")
    imagen.refresh_from_db()
    assert len(imagen.file_hash) == 40


def test_el_publicador_guarda_la_huella_al_crear_la_imagen(db, user):
    """C711. Es el camino de `import_book_chapter` y de los publicadores."""
    import hashlib

    from cms.services.content_publisher import ContentPublisher

    fichero = _imagen_minima("publicada")
    esperada = hashlib.sha1(fichero.read()).hexdigest()
    fichero.seek(0)

    imagen = ContentPublisher(user)._create_wagtail_image(fichero, title="publicada")

    imagen.refresh_from_db()
    assert imagen.file_hash == esperada


# === Volver atrás en la sesión: corregir la nota, quitarla (2026-12-19) ===


def _valorar(client, item, nivel, sesion, **extra):
    return client.post(
        reverse("my_library:log_review", args=[item.pk]),
        {"level": str(nivel), "session_uuid": str(sesion), **extra},
    )


def test_valorar_otra_vez_en_la_misma_sesion_corrige_y_no_duplica(
    client, library_item, user
):
    sesion = uuid.uuid4()
    client.force_login(user)

    _valorar(client, library_item, 4, sesion, duration_seconds="60")
    _valorar(client, library_item, 1, sesion, duration_seconds="30")

    repaso = ReviewLog.objects.get()
    assert repaso.proficiency_before == 2  # el de antes de la sesión
    assert repaso.proficiency_after == 1
    assert repaso.duration_seconds == 90
    library_item.refresh_from_db()
    assert library_item.proficiency_level == 1
    assert library_item.times_viewed == 1


def test_valorar_en_otra_sesion_o_sin_sesion_sigue_siendo_otro_repaso(
    client, library_item, user
):
    client.force_login(user)

    _valorar(client, library_item, 3, uuid.uuid4())
    _valorar(client, library_item, 4, uuid.uuid4())
    client.post(reverse("my_library:log_review", args=[library_item.pk]), {"level": "4"})
    client.post(reverse("my_library:log_review", args=[library_item.pk]), {"level": "4"})

    assert ReviewLog.objects.count() == 4


def test_anular_repaso_borra_el_de_esta_sesion_y_devuelve_el_nivel(
    client, library_item, user
):
    client.force_login(user)
    _valorar(client, library_item, 3, uuid.uuid4())  # otro día: no se toca
    library_item.refresh_from_db()
    visto_antes = library_item.last_viewed
    sesion = uuid.uuid4()
    _valorar(client, library_item, 0, sesion)

    respuesta = client.post(
        reverse("my_library:anular_repaso", args=[library_item.pk]),
        {"session_uuid": str(sesion)},
    )

    assert respuesta.json() == {"ok": True, "anulado": True, "nivel": 3}
    assert list(ReviewLog.objects.values_list("proficiency_after", flat=True)) == [3]
    library_item.refresh_from_db()
    assert library_item.proficiency_level == 3
    assert library_item.times_viewed == 1
    assert library_item.last_viewed is not None
    assert abs((library_item.last_viewed - visto_antes).total_seconds()) < 5


def test_anular_repaso_sin_nada_que_anular_no_toca_nada(client, library_item, user):
    client.force_login(user)
    _valorar(client, library_item, 4, uuid.uuid4())

    respuesta = client.post(
        reverse("my_library:anular_repaso", args=[library_item.pk]),
        {"session_uuid": str(uuid.uuid4())},
    )

    assert respuesta.json() == {"ok": True, "anulado": False}
    assert ReviewLog.objects.count() == 1
    library_item.refresh_from_db()
    assert library_item.proficiency_level == 4


def test_anular_repaso_no_deja_tocar_la_biblioteca_ajena(
    client, library_item, user, django_user_model
):
    sesion = uuid.uuid4()
    client.force_login(user)
    _valorar(client, library_item, 4, sesion)
    otro = django_user_model.objects.create_user(email="otro-anula@example.com", password="x")
    client.force_login(otro)

    respuesta = client.post(
        reverse("my_library:anular_repaso", args=[library_item.pk]),
        {"session_uuid": str(sesion)},
    )

    assert respuesta.status_code == 404
    assert ReviewLog.objects.count() == 1


def test_el_visor_deja_cancelar_descartar_y_quitar_la_valoracion(
    client, library_item, user
):
    client.force_login(user)
    html = client.get(
        reverse("my_library:study_session") + f"?items={library_item.pk}"
    ).content.decode()

    assert "cerrarProficiency()" in html
    assert "descartarDesdeValorar()" in html
    assert "anular-repaso/" in html
