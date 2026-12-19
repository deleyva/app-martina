# ruff: noqa: E501
from .base import *  # noqa: F403
from .base import DATABASES
from .base import INSTALLED_APPS
from .base import REDIS_URL
from .base import env

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#secret-key
SECRET_KEY = env("DJANGO_SECRET_KEY")
# https://docs.djangoproject.com/en/dev/ref/settings/#allowed-hosts
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["app.iesmartinabescos.es"])

# DATABASES
# ------------------------------------------------------------------------------
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)

# CACHES
# ------------------------------------------------------------------------------
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            # Mimicking memcache behavior.
            # https://github.com/jazzband/django-redis#memcached-exceptions-behavior
            "IGNORE_EXCEPTIONS": True,
        },
    },
}

# SECURITY
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-proxy-ssl-header
# Le dice a Django que confíe en la cabecera X-Forwarded-Proto que envía Nginx
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# Permite que Django lea el host real reenviado por Nginx
USE_X_FORWARDED_HOST = True
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-ssl-redirect
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
# https://docs.djangoproject.com/en/dev/ref/settings/#session-cookie-secure
SESSION_COOKIE_SECURE = True
# https://docs.djangoproject.com/en/dev/ref/settings/#session-cookie-name
SESSION_COOKIE_NAME = "__Secure-sessionid"
# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-cookie-secure
CSRF_COOKIE_SECURE = True
# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-cookie-name
CSRF_COOKIE_NAME = "__Secure-csrftoken"
CSRF_TRUSTED_ORIGINS = [
    "https://apps.iesmartinabescos.es",
    "https://*.apps.iesmartinabescos.es",
    "https://test-apps.iesmartinabescos.es",
    "https://*.test-apps.iesmartinabescos.es",
    "https://blogs.iesmartinabescos.es",
    "https://*.blogs.iesmartinabescos.es",
]
# https://docs.djangoproject.com/en/dev/topics/security/#ssl-https
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-seconds
# TODO: set this to 60 seconds first and then to 518400 once you prove the former works
SECURE_HSTS_SECONDS = 60
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-include-subdomains
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool(
    "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS",
    default=True,
)
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-preload
SECURE_HSTS_PRELOAD = env.bool("DJANGO_SECURE_HSTS_PRELOAD", default=True)
# https://docs.djangoproject.com/en/dev/ref/middleware/#x-content-type-options-nosniff
SECURE_CONTENT_TYPE_NOSNIFF = env.bool(
    "DJANGO_SECURE_CONTENT_TYPE_NOSNIFF",
    default=True,
)

# STATIC & MEDIA
# ------------------------
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

#: Los vídeos de renglón los entrega nginx por `X-Accel-Redirect`
#: (`musica.videos.video_ver`, `compose/production/nginx/default.conf`).
VIDEOS_POR_NGINX = True

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#default-from-email
DEFAULT_FROM_EMAIL = env(
    "DJANGO_DEFAULT_FROM_EMAIL",
    default="Martina Bescós App <app.gestion.admin@iesmartinabescos.es>",
)
# https://docs.djangoproject.com/en/dev/ref/settings/#server-email
SERVER_EMAIL = env("DJANGO_SERVER_EMAIL", default=DEFAULT_FROM_EMAIL)
# https://docs.djangoproject.com/en/dev/ref/settings/#email-subject-prefix
EMAIL_SUBJECT_PREFIX = env(
    "DJANGO_EMAIL_SUBJECT_PREFIX",
    default="[Martina Bescós App]",
)

# Gmail SMTP setup
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_HOST_USER = env(
    "DJANGO_EMAIL_HOST_USER", default="app.gestion.admin@iesmartinabescos.es"
)
EMAIL_HOST_PASSWORD = env("DJANGO_EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = True

# Secondary email configuration
SECONDARY_EMAIL = env("DJANGO_SECONDARY_EMAIL", default="jlopez@iesmartinabescos.es")
SECONDARY_EMAIL_PASSWORD = env("DJANGO_SECONDARY_EMAIL_PASSWORD", default="")

# ADMIN
# ------------------------------------------------------------------------------
# Django Admin URL regex.
ADMIN_URL = env("DJANGO_ADMIN_URL")

# django-anymail
# ------------------------------------------------------------------------------
INSTALLED_APPS += ["anymail"]

# django-allauth
# ------------------------------------------------------------------------------
ACCOUNT_EMAIL_VERIFICATION = (
    "optional"  # Cambiado de "none" a "optional" para permitir verificación
)

# LOGGING
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#logging
# See https://docs.djangoproject.com/en/dev/topics/logging for
# more details on how to customize your logging configuration.
# A sample logging configuration. The only tangible logging
# performed by this configuration is to send an email to
# the site admins on every HTTP 500 error when DEBUG=False.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"require_debug_false": {"()": "django.utils.log.RequireDebugFalse"}},
    "formatters": {
        "verbose": {
            "format": "%(levelname)s %(asctime)s %(module)s %(process)d %(thread)d %(message)s",
        },
    },
    "handlers": {
        "mail_admins": {
            "level": "ERROR",
            "filters": ["require_debug_false"],
            "class": "django.utils.log.AdminEmailHandler",
        },
        "console": {
            "level": "DEBUG",
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {"level": "INFO", "handlers": ["console"]},
    "loggers": {
        "django.request": {
            "handlers": ["mail_admins"],
            "level": "ERROR",
            "propagate": True,
        },
        # Un `Host` que no está en ALLOWED_HOSTS no es un fallo del sitio: es
        # un escáner probando `www1.example.com`, y Django ya contesta 400. Se
        # queda en la consola y no propaga, para que no llegue un correo por
        # cada barrido (el 27-09 fueron cinco en una tarde).
        "django.security.DisallowedHost": {
            "level": "ERROR",
            "handlers": ["console"],
            "propagate": False,
        },
        "allauth": {
            "level": "DEBUG",
            "handlers": ["console"],
            "propagate": False,
        },
    },
}


# Your stuff...
# ------------------------------------------------------------------------------

# Social Authentication
# ------------------------------------------------------------------------------
# Asegurarse de que el protocolo es HTTPS
ACCOUNT_DEFAULT_HTTP_PROTOCOL = "https"

# Asegurarse de que el ID del sitio es correcto
# Nota: verifica que este ID coincida con el configurado en la base de datos para staging
SITE_ID = env.int("DJANGO_SITE_ID", default=1)

# OAuth Debug - En caso de problemas
OAUTH_DEBUG = True  # Para obtener más información de depuración

# Wagtail
# Sin barra final: las plantillas de aviso de Wagtail concatenan
# `{{ base_url }}{% url ... %}`, asi que la barra producia
# `https://.../` + `/cms/pages/866/edit/` = `//cms/...`, que no casa con
# ninguna ruta y caia en el 404 del front. Apunta a blogs porque quien
# recibe estos avisos son las moderadoras de los blogs; el admin de
# Wagtail es el mismo en los dos dominios.
WAGTAILADMIN_BASE_URL = "https://blogs.iesmartinabescos.es"
