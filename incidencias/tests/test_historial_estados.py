# ruff: noqa: E501, PLR2004
"""Fase 145: cada cambio de estado deja dicho quién lo hizo.

Lo que importa es que NINGÚN camino cambie el estado sin apuntar a la persona:
el botón de la ficha, el arrastre del panel, la API, unir, derivar y el
administrador. Y que se vea en la ficha y en la API.
"""

import json
from types import SimpleNamespace

import pytest
from django.contrib import admin
from django.test import Client
from django.test import RequestFactory
from django.urls import reverse

from api_keys.models import APIKey
from incidencias.admin import IncidenciaAdmin
from incidencias.models import HistorialEstado
from incidencias.models import Incidencia
from incidencias.services import acciones

from .factories import IncidenciaFactory
from .factories import ServicioFactory
from .factories import TecnicoFactory
from .factories import UserFactory

API = "/api/incidencias/"


@pytest.fixture
def susana(db):
    return TecnicoFactory(user__email="sgonzalez@iesmartinabescos.es", nombre_display="Susana")


@pytest.fixture
def susana_web(susana):
    c = Client()
    c.force_login(susana.user)
    return c


@pytest.fixture
def clave_susana(susana):
    return APIKey.objects.create(name="skill", user=susana.user)


def _api_post(client, path, clave, datos):
    return client.post(f"{API}{path}", data=json.dumps(datos), content_type="application/json", HTTP_X_API_KEY=str(clave.key))


def _unico_cambio(inc):
    cambios = list(HistorialEstado.objects.filter(incidencia=inc))
    assert len(cambios) == 1, cambios
    return cambios[0]


# --- C1040: la acción apunta de cuál a cuál, quién y cuándo -------------------


@pytest.mark.django_db
def test_cambiar_estado_apunta_anterior_nuevo_y_quien(susana):
    inc = IncidenciaFactory(estado="en_progreso")
    assert acciones.cambiar_estado(inc, "resuelta", por=susana) is True
    c = _unico_cambio(inc)
    assert (c.anterior, c.nuevo, c.por) == ("en_progreso", "resuelta", susana)
    assert c.created_at is not None


@pytest.mark.django_db
def test_el_mismo_estado_no_deja_fila(susana):
    inc = IncidenciaFactory(estado="resuelta")
    assert acciones.cambiar_estado(inc, "resuelta", por=susana) is False
    assert not HistorialEstado.objects.filter(incidencia=inc).exists()


@pytest.mark.django_db
def test_sin_decir_quien_no_se_puede_cambiar():
    """`por` es obligatorio: un camino nuevo que lo olvide falla, no apunta un cambio sin autor."""
    inc = IncidenciaFactory(estado="pendiente")
    with pytest.raises(TypeError):
        acciones.cambiar_estado(inc, "resuelta")
    inc.refresh_from_db()
    assert inc.estado == "pendiente"


# --- C1041: los seis caminos apuntan a quien actúa ----------------------------


@pytest.mark.django_db
def test_boton_de_la_ficha(susana, susana_web):
    inc = IncidenciaFactory(estado="pendiente")
    susana_web.post(reverse("incidencias:panel_estado", args=[inc.pk]), {"estado": "resuelta"})
    c = _unico_cambio(inc)
    assert (c.anterior, c.nuevo, c.por) == ("pendiente", "resuelta", susana)


@pytest.mark.django_db
def test_arrastre_del_panel(susana, susana_web):
    inc = IncidenciaFactory(estado="pendiente")
    r = susana_web.post(reverse("incidencias:panel_estado_api", args=[inc.pk]), data=json.dumps({"estado": "en_progreso"}), content_type="application/json")
    assert r.status_code == 200
    c = _unico_cambio(inc)
    assert (c.anterior, c.nuevo, c.por) == ("pendiente", "en_progreso", susana)


@pytest.mark.django_db
def test_api_estado_apunta_al_dueno_de_la_clave(client, susana, clave_susana):
    inc = IncidenciaFactory(estado="en_progreso")
    assert _api_post(client, f"{inc.id}/estado", clave_susana, {"estado": "resuelta"}).status_code == 200
    c = _unico_cambio(inc)
    assert (c.anterior, c.nuevo, c.por) == ("en_progreso", "resuelta", susana)


@pytest.mark.django_db
def test_unir_desde_la_web(susana, susana_web):
    origen, destino = IncidenciaFactory(estado="pendiente"), IncidenciaFactory(estado="en_progreso")
    susana_web.post(reverse("incidencias:unir", args=[origen.pk]), {"destino": str(destino.pk)})
    c = _unico_cambio(origen)
    assert (c.anterior, c.nuevo, c.por) == ("pendiente", "resuelta", susana)
    assert not HistorialEstado.objects.filter(incidencia=destino).exists()


@pytest.mark.django_db
def test_unir_por_api(client, susana, clave_susana):
    origen, destino = IncidenciaFactory(estado="en_progreso"), IncidenciaFactory()
    assert _api_post(client, f"{origen.id}/unir", clave_susana, {"destino": destino.id}).status_code == 200
    c = _unico_cambio(origen)
    assert (c.anterior, c.nuevo, c.por) == ("en_progreso", "resuelta", susana)


@pytest.mark.django_db
def test_derivar_desde_la_web(susana, susana_web):
    inc = IncidenciaFactory(estado="pendiente")
    susana_web.post(reverse("incidencias:derivar", args=[inc.pk]), {"servicio": ServicioFactory().pk})
    c = _unico_cambio(inc)
    assert (c.anterior, c.nuevo, c.por) == ("pendiente", "en_progreso", susana)


@pytest.mark.django_db
def test_derivar_por_api(client, susana, clave_susana):
    inc = IncidenciaFactory(estado="pendiente")
    assert _api_post(client, f"{inc.id}/derivar", clave_susana, {"servicio": ServicioFactory().slug}).status_code in (200, 201)
    c = _unico_cambio(inc)
    assert (c.anterior, c.nuevo, c.por) == ("pendiente", "en_progreso", susana)


def _guardar_en_admin(user, inc, estado_nuevo):
    anterior = inc.estado
    inc.estado = estado_nuevo
    request = RequestFactory().post("/admin/")
    request.user = user
    form = SimpleNamespace(initial={"estado": anterior}, changed_data=["estado"])
    IncidenciaAdmin(Incidencia, admin.site).save_model(request, inc, form, change=True)


@pytest.mark.django_db
def test_administrador_apunta_a_quien_guarda(susana):
    inc = IncidenciaFactory(estado="pendiente")
    _guardar_en_admin(susana.user, inc, "resuelta")
    c = _unico_cambio(inc)
    assert (c.anterior, c.nuevo, c.por) == ("pendiente", "resuelta", susana)


@pytest.mark.django_db
def test_administrador_sin_perfil_de_tecnico_apunta_nadie():
    inc = IncidenciaFactory(estado="pendiente")
    _guardar_en_admin(UserFactory(is_superuser=True, is_staff=True), inc, "en_progreso")
    c = _unico_cambio(inc)
    assert (c.anterior, c.nuevo, c.por) == ("pendiente", "en_progreso", None)


@pytest.mark.django_db
def test_administrador_sin_cambiar_el_estado_no_deja_fila(susana):
    inc = IncidenciaFactory(estado="pendiente")
    request = RequestFactory().post("/admin/")
    request.user = susana.user
    form = SimpleNamespace(initial={"estado": "pendiente"}, changed_data=["titulo"])
    IncidenciaAdmin(Incidencia, admin.site).save_model(request, inc, form, change=True)
    assert not HistorialEstado.objects.filter(incidencia=inc).exists()


# --- C1042: se ve en la ficha, con las asignaciones -----------------------------


@pytest.mark.django_db
def test_la_ficha_ensena_quien_cambio_el_estado_junto_a_las_asignaciones(susana, susana_web):
    inc = IncidenciaFactory(estado="pendiente")
    acciones.asignar(inc, susana, susana)
    acciones.cambiar_estado(inc, "resuelta", por=susana)
    html = susana_web.get(reverse("incidencias:detalle", args=[inc.pk])).content.decode()
    assert "📋 Historial" in html
    assert "Estado: Pendiente → Resuelta" in html
    assert "— por Susana" in html
    # Lo último primero: el cambio de estado va antes que la asignación.
    assert html.index("Estado: Pendiente → Resuelta") < html.index("Asignada a Susana")


# --- C1043: y en la API ---------------------------------------------------------


@pytest.mark.django_db
def test_la_api_devuelve_el_historial_de_estados(client, susana, clave_susana):
    inc = IncidenciaFactory(estado="pendiente")
    acciones.cambiar_estado(inc, "en_progreso", por=susana)
    acciones.cambiar_estado(inc, "resuelta", por=None)
    d = client.get(f"{API}{inc.id}", HTTP_X_API_KEY=str(clave_susana.key)).json()
    assert [(h["anterior"], h["nuevo"], h["por"]) for h in d["historial_estados"]] == [
        ("en_progreso", "resuelta", None),
        ("pendiente", "en_progreso", "Susana"),
    ]
    assert all(h["created_at"] for h in d["historial_estados"])
