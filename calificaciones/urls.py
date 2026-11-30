from django.urls import path

from . import views

app_name = "calificaciones"

urlpatterns = [
    path("", views.index, name="index"),
    # La pantalla de un grupo (?t=1|2|3) y lo que lee
    path("grupo/<int:group_id>/", views.registro, name="registro"),
    path("grupo/<int:group_id>/estado/", views.estado_json, name="estado"),
    path("grupo/<int:group_id>/historial.json", views.historial_json, name="historial_json"),
    path("grupo/<int:group_id>/asistencia.json", views.asistencia_json, name="asistencia_json"),
    path("grupo/<int:group_id>/plan/adoptar/", views.plan_adoptar, name="plan_adoptar"),
    path("grupo/<int:group_id>/nota/", views.nota_guardar, name="nota_guardar"),
    path("grupo/<int:group_id>/nota-manual/", views.nota_manual_guardar, name="nota_manual_guardar"),
    path("grupo/<int:group_id>/evidencia/", views.evidencia_subir, name="evidencia_subir"),
    path("grupo/<int:group_id>/exportar/", views.exportar, name="exportar"),
    path("grupo/<int:group_id>/foto/<int:alumno_id>/", views.foto_alumno, name="foto_alumno"),
    # Comentarios de cada evaluación y subgrupos de un grupo mixto (fase 125)
    path("grupo/<int:group_id>/comentario/", views.comentario_crear, name="comentario_crear"),
    path("grupo/<int:group_id>/comentario/<int:pk>/", views.comentario_editar, name="comentario_editar"),
    path("grupo/<int:group_id>/subgrupos/", views.subgrupos_json, name="subgrupos"),
    # El plan: instrumentos, reparto y pruebas
    path("plan/<int:plan_id>/", views.plan, name="plan"),
    path("plan/<int:plan_id>/reparto/", views.reparto_guardar, name="reparto_guardar"),
    path("plan/<int:plan_id>/ajustes/", views.plan_ajustes, name="plan_ajustes"),
    path("plan/<int:plan_id>/instrumento/", views.instrumento_crear, name="instrumento_crear"),
    path("instrumento/<int:pk>/", views.instrumento_editar, name="instrumento_editar"),
    path("instrumento/<int:pk>/mover/", views.instrumento_mover, name="instrumento_mover"),
    path("instrumento/<int:instrumento_id>/prueba/", views.prueba_crear, name="prueba_crear"),
    path("prueba/<int:pk>/", views.prueba_editar, name="prueba_editar"),
    # Evidencias e historial
    path("evidencia/<int:pk>/", views.evidencia_ver, name="evidencia_ver"),
    path("evidencia/<int:pk>/estado/", views.evidencia_estado, name="evidencia_estado"),
    path("evidencia/<int:pk>/borrar/", views.evidencia_borrar, name="evidencia_borrar"),
    path("cambio/<int:pk>/revertir/", views.cambio_revertir, name="cambio_revertir"),
]
