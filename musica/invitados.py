"""Invitar a alguien a un libro (fase 151).

Lo usa la caja «Invitados» de la página del libro, que solo ve su dueño. Con
el correo basta: si la persona no tiene cuenta se le crea una, sin acceso a
nada más que este libro, y se le manda un correo para que se ponga contraseña.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.crypto import get_random_string
from django.views.decorators.http import require_POST

from martina_bescos_app.users.adapters import es_correo_del_centro
from musica.models import InvitadoDeLibro, LibroPage


def puede_invitar(libro, user):
    """El dueño del libro y los superusuarios. Nadie más reparte llaves."""
    return bool(
        getattr(user, "is_authenticated", False)
        and libro.pk is not None
        and (user.is_superuser or libro.owner_id == user.pk)
    )


def invitados_de(libro):
    return [
        {"id": i.pk, "correo": i.usuario.email, "nombre": i.usuario.name}
        for i in libro.invitados.select_related("usuario").order_by("creado")
    ]


def _avisar(request, libro, usuario, nueva):
    enlace_libro = request.build_absolute_uri(libro.get_url(request))
    lineas = [
        f"{request.user.name or request.user.email} te ha invitado al libro «{libro.title}».",
        "",
        f"El libro: {enlace_libro}",
        "",
    ]
    if es_correo_del_centro(usuario.email):
        lineas.append("Entra con tu cuenta del centro, como siempre.")
    else:
        lineas += [
            "Se entra con este correo y una contraseña. Para ponértela (o cambiarla):",
            request.build_absolute_uri(reverse("account_reset_password")),
            "",
            "Tu cuenta solo abre ese libro. En cada canción puedes subir vídeos cortos",
            "de cómo tocas tu parte, desde la letra con acordes.",
        ]
    send_mail(
        f"Te han invitado a «{libro.title}»",
        "\n".join(lineas),
        settings.DEFAULT_FROM_EMAIL,
        [usuario.email],
        fail_silently=True,
    )


@require_POST
def invitar(request, libro_id):
    libro = get_object_or_404(LibroPage, pk=libro_id)
    if not puede_invitar(libro, request.user):
        return HttpResponseForbidden("Solo el dueño del libro puede invitar.")
    correo = (request.POST.get("correo") or "").strip().lower()
    try:
        validate_email(correo)
    except ValidationError:
        return JsonResponse({"error": "Ese correo no es válido."}, status=400)

    Usuario = get_user_model()
    usuario = Usuario.objects.filter(email__iexact=correo).first()
    nueva = usuario is None
    if nueva:
        # Contraseña al azar que nadie conoce: la cuenta existe y puede pedir
        # el correo de «poner contraseña», pero no se entra hasta hacerlo.
        usuario = Usuario.objects.create_user(email=correo, password=get_random_string(40))
        usuario.name = (request.POST.get("nombre") or "").strip()[:255]
        usuario.save(update_fields=["name"])
        from allauth.account.models import EmailAddress

        EmailAddress.objects.get_or_create(
            user=usuario, email=correo, defaults={"verified": True, "primary": True}
        )
    _, creada = InvitadoDeLibro.objects.get_or_create(
        libro=libro, usuario=usuario, defaults={"invitado_por": request.user}
    )
    if creada:
        _avisar(request, libro, usuario, nueva)
    return JsonResponse({"ok": True, "creada": creada, "invitados": invitados_de(libro)})


@require_POST
def quitar_invitado(request, pk):
    invitacion = get_object_or_404(InvitadoDeLibro.objects.select_related("libro"), pk=pk)
    libro = invitacion.libro
    if not puede_invitar(libro, request.user):
        return HttpResponseForbidden("Solo el dueño del libro puede quitar invitados.")
    invitacion.delete()
    return JsonResponse({"ok": True, "invitados": invitados_de(libro)})
