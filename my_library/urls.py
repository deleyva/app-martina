from django.urls import path
from django.views.generic import RedirectView
from . import views

app_name = "my_library"

urlpatterns = [
    # La puerta de la biblioteca es «empezar a estudiar»: es el flujo que el
    # principal usa (2026-10-01). La lista completa sigue en `todo/` con su
    # nombre de siempre, así que «Mi biblioteca» no cambia de destino. Salir
    # del visor de estudio, en cambio, vuelve a «empezar» con la misma
    # selección (2026-10-01, ver `views._url_de_vuelta`).
    path(
        "",
        RedirectView.as_view(pattern_name="my_library:session_start", query_string=True),
        name="inicio",
    ),
    path("todo/", views.my_library_index, name="index"),
    path("add/", views.add_to_library, name="add"),
    path("remove/<int:pk>/", views.remove_from_library, name="remove"),
    path("remove-by-content/", views.remove_by_content, name="remove_by_content"),
    path("view/<int:pk>/", views.view_library_item, name="view_item"),
    path(
        "view-content/<int:content_type_id>/<int:object_id>/",
        views.view_content_object,
        name="view_content_object",
    ),
    path("proficiency/<int:pk>/", views.update_proficiency, name="update_proficiency"),
    path("update-title/<int:pk>/", views.update_item_title, name="update_title"),
    path("update-tags/<int:pk>/", views.update_item_tags, name="update_tags"),
    path("suggest-tags/", views.suggest_tags, name="suggest_tags"),
    # El alumnado del diálogo de bibliotecas, servido al abrirlo y no antes.
    path("selector-alumnado/", views.students_picker, name="students_picker"),
    path("empezar/", views.session_start, name="session_start"),
    path("empezar/recuento/", views.session_count, name="session_count"),
    path("empezar/lanzar/", views.session_launch, name="session_launch"),
    path("study/", views.study_session_view, name="study_session"),
    path("study-item/<int:pk>/", views.study_item_content, name="study_item_content"),
    path("mark-viewed/<int:pk>/", views.mark_viewed, name="mark_viewed"),
    path("log-review/<int:pk>/", views.log_review, name="log_review"),
    path("anular-repaso/<int:pk>/", views.anular_repaso, name="anular_repaso"),
    path("notes/<int:pk>/", views.update_notes, name="update_notes"),
    path("descartar/<int:pk>/", views.descartar_item, name="descartar_item"),
    path("recuperar/<int:pk>/", views.recuperar_item, name="recuperar_item"),
    path("favorito/<int:pk>/", views.marcar_favorito, name="marcar_favorito"),
    path("contexto/<int:pk>/", views.contexto_item, name="contexto_item"),
    path("objetivo/<int:page_id>/", views.alternar_objetivo, name="alternar_objetivo"),
    path(
        "libro/<int:page_id>/recorte/<int:recorte_id>/estudio/",
        views.alternar_recorte_del_libro,
        name="alternar_recorte_del_libro",
    ),
    path("secciones/<int:pk>/crear/", views.crear_seccion, name="crear_seccion"),
    path("secciones/<int:pk>/borrar/", views.borrar_seccion, name="borrar_seccion"),
    path("shared-note/<int:pk>/", views.update_shared_note, name="update_shared_note"),
    path("manage-tags/", views.manage_tags, name="manage_tags"),
    path("merge-tags/", views.merge_tags, name="merge_tags"),
]
