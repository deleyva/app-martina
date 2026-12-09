# ruff: noqa
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include
from django.urls import path
from django.views import defaults as default_views
from django.views.generic import RedirectView, TemplateView
from ninja import NinjaAPI, Router

from wagtail.admin import urls as wagtailadmin_urls
from wagtail import urls as wagtail_urls
from wagtail.documents import urls as wagtaildocs_urls
from wagtail.images import urls as wagtailimages_urls

# Crear una única instancia de NinjaAPI para toda la aplicación
api = NinjaAPI(title="Martina Bescós App API", version="1.0.0")

# Importar los routers de cada aplicación
from evaluations.api import router as evaluations_router
from api_keys.api import router as api_keys_router
from cms.api import router as cms_router
from musica.api import router as recortes_router
from musica.api_fichas import router as fichas_router
from incidencias.api import router as incidencias_router
from clases.api import router as clases_router
from calificaciones.api import router as calificaciones_router

# Registrar los routers en la API principal
api.add_router("/evaluations/", evaluations_router)
api.add_router("/keys/", api_keys_router)
api.add_router("/cms/", cms_router)
api.add_router("/recortes/", recortes_router)
api.add_router("/fichas/", fichas_router)
api.add_router("/incidencias/", incidencias_router)
api.add_router("/clases/", clases_router)
api.add_router("/calificaciones/", calificaciones_router)


@api.get("/add")
def add(request, a: int, b: int):
    return {"result": a + b}


from preguntas.views_pase import pase_en_curso

from .views import smart_home_view

urlpatterns = [
    path("", smart_home_view, name="home"),
    path(
        "about/",
        TemplateView.as_view(template_name="pages/about.html"),
        name="about",
    ),
    path(
        "robots.txt",
        TemplateView.as_view(template_name="robots.txt", content_type="text/plain"),
        name="robots_txt",
    ),
    # Django Admin, use {% url 'admin:index' %}
    path(settings.ADMIN_URL, admin.site.urls),
    # NinjaApi routes
    path("api/", api.urls),
    # User management
    path("users/", include("martina_bescos_app.users.urls", namespace="users")),
    path("accounts/", include("allauth.urls")),
    # Your stuff: custom urls includes go here
    path("clases/", include("clases.urls")),
    path("evaluations/", include("evaluations.urls", namespace="evaluations")),
    # API Keys management UI
    path("api-keys/", include("api_keys.urls", namespace="api_keys")),
    # Song Ranking app
    path("songs/", include("songs_ranking.urls", namespace="songs_ranking")),
    # django-sql-explorer
    path("explorer/", include("explorer.urls")),
    path("cms/login/", RedirectView.as_view(url="/accounts/login/?next=/cms/"), name="wagtail_login_redirect"),
    path("cms/", include(wagtailadmin_urls)),
    path("documents/", include(wagtaildocs_urls)),
    # Servido dinámico de imágenes.
    #
    # Sin esto, pedir una miniatura obliga a llamar a `get_rendition()` DENTRO
    # de la petición que pinta la lista: un libro de 283 elementos genera 283
    # ficheros antes de devolver una sola línea de HTML. Con esta ruta, la vista
    # solo firma una URL y la rendition se genera en la petición del <img>, que
    # con `loading="lazy"` solo ocurre para lo que el profesor llega a ver.
    #
    # La URL va firmada con la SECRET_KEY, así que nadie puede pedir
    # transformaciones arbitrarias de imágenes ajenas.
    path("images/", include(wagtailimages_urls)),
    # Analytics
    path("analytics/", include("analytics.urls")),
    # My Library - Biblioteca personal de usuario
    path("my-library/", include("my_library.urls", namespace="my_library")),
    # Incidencias informáticas
    path("incidencias/", include("incidencias.urls", namespace="incidencias")),
    # Altas de dispositivos en la WiFi del centro
    path("wifi/", include("wifi.urls", namespace="wifi")),
    # Programación didáctica - planes por trimestre, cobertura y recomendaciones
    path("programacion/", include("programacion.urls", namespace="programacion")),
    # Herramientas de autoría musical: la pantalla de recorte de PDF
    path("musica/", include("musica.urls", namespace="musica")),
    path("canciones/", include("repertorio.urls", namespace="repertorio")),
    # Calificaciones: criterios de evaluación × instrumentos, cuadro y modo clase
    path("calificaciones/", include("calificaciones.urls", namespace="calificaciones")),
    path("libreta/", include("libreta.urls", namespace="libreta")),
    path("preguntas/", include("preguntas.urls", namespace="preguntas")),
    # El pase de preguntas en curso, en una dirección corta que se puede guardar
    # en la pantalla de inicio del móvil (fase 105). Antes del catch-all de Wagtail.
    path("pase/", pase_en_curso, name="pase_en_curso"),
    # CMS custom views (filtros de partituras)
    path("", include("cms.urls")),
    # music-pills integrado en Wagtail CMS - accesible via /cms/ y páginas públicas
    # Wagtail Catch-All (must be last)
    path("", include(wagtail_urls)),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)


if settings.DEBUG:
    # This allows the error pages to be debugged during development, just visit
    # these url in browser to see how these error pages look like.
    urlpatterns += [
        path(
            "400/",
            default_views.bad_request,
            kwargs={"exception": Exception("Bad Request!")},
        ),
        path(
            "403/",
            default_views.permission_denied,
            kwargs={"exception": Exception("Permission Denied")},
        ),
        path(
            "404/",
            default_views.page_not_found,
            kwargs={"exception": Exception("Page not Found")},
        ),
        path("500/", default_views.server_error),
    ]
    if "debug_toolbar" in settings.INSTALLED_APPS:
        import debug_toolbar

        urlpatterns = [path("__debug__/", include(debug_toolbar.urls))] + urlpatterns
