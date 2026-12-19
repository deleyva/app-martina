"""Quién es profesor, y a qué llega cada profesor.

**Por qué existe.** Hasta 2026-09-10 «ser profesor» en esta app era `is_staff`, y
`is_staff` es exactamente lo que abre el **admin de Django**. Es decir: no se
podía dar acceso de profesor a un compañero sin darle también el admin. Aquí se
separan las dos cosas.

Y hay una segunda mitad que no es opcional. Con un solo profesor, que una vista
no comprobara de quién es el grupo daba igual. Con varios, eso es una fuga: la
auditoría del 2026-09-10 encontró **doce vistas** que aceptaban un `group_id` o
un `student_id` de cualquiera. Los ayudantes de aquí abajo son la respuesta, y
están en un solo sitio para que la comprobación no se escriba de doce maneras.
"""

from django.http import Http404

# El grupo de permisos de Django que habilita a un profesor invitado. No usa
# `is_staff` a propósito: pertenecer aquí no da acceso al admin.
GRUPO_PROFESORADO = "Profesorado"


def es_profesor(user):
    """Si puede usar las pantallas de profesor.

    Tres caminos, y los tres cuentan:

    - `is_staff`, para que el administrador siga entrando como siempre.
    - Estar en el grupo de permisos «Profesorado», que es lo que concede una
      invitación de profesorado.
    - **Tener al menos un grupo donde figura como profesor.** Sin esto, los
      profesores que ya existen dejarían de entrar el día que se cambie el
      criterio, y eso convertiría una mejora en una caída.
    """
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_staff:
        return True
    if user.groups.filter(name=GRUPO_PROFESORADO).exists():
        return True
    # `Group.todos` y no `user.teaching_groups`: el gestor por defecto esconde
    # las plantillas de nivel, y tener una plantilla también es dar clase. Sin
    # esto, alguien cuyos grupos fueran todos plantillas dejaría de ser profesor
    # de golpe, y el sitio donde se notaría sería una redirección al login.
    from clases.models import Group

    return Group.todos.filter(teachers=user).exists()


def grupo_del_profesor(user, group_id, incluir_plantillas=False):
    """El grupo, si este profesor le da clase. Si no, 404.

    404 y no 403 a propósito: un 403 confirma que el grupo existe, y eso ya es
    información que un profesor no tiene por qué obtener de otro.

    El administrador (`is_staff`) pasa por encima: es quien tiene que poder
    mirar cualquier grupo cuando algo va mal.

    **Las plantillas de nivel quedan fuera salvo que se pidan.** Son grupos sin
    alumnos, y quince vistas llaman aquí esperando una clase de verdad: crear
    una sesión en una plantilla o invitar alumnado a ella no significa nada. Las
    tres pantallas de plantillas piden `incluir_plantillas=True`, a la vista.
    """
    from clases.models import Group

    gestor = Group.todos if incluir_plantillas else Group.objects
    grupo = gestor.filter(pk=group_id).first()
    if grupo is None:
        raise Http404("No existe ese grupo.")
    if user.is_staff or grupo.teachers.filter(pk=user.pk).exists():
        return grupo
    raise Http404("No das clase a ese grupo.")


def alumno_del_profesor(user, student):
    """Comprueba que ese alumno está en algún grupo de este profesor.

    Se mira por las DOS vías porque conviven: `Enrollment`, que es la actual, y
    `Student.group`, que es la heredada y sigue poblada. Comprobar solo una
    dejaría fuera a la mitad del alumnado según por dónde entrara.
    """
    from clases.models import Enrollment

    if user.is_staff:
        return student

    grupos = set(user.teaching_groups.values_list("pk", flat=True))
    if not grupos:
        raise Http404("No tienes alumnado a tu cargo.")

    if getattr(student, "group_id", None) in grupos:
        return student
    if student.user_id and Enrollment.objects.filter(
        user_id=student.user_id, group_id__in=grupos, is_active=True
    ).exists():
        return student

    raise Http404("Ese alumno no está en ninguno de tus grupos.")


def puede_usar_apps(user):
    """Si puede usar la app de música de `apps.`.

    **Por qué existe.** `apps.` aloja dos cosas que no tienen el mismo público:
    la app de música, que es del departamento de música y su alumnado, y
    `/incidencias/` y `/wifi/`, que son de todo el centro. Hasta 2026-10-06 la
    única barrera para entrar era tener correo del centro, así que cualquier
    profesor que iniciara sesión para poner una incidencia acababa en su perfil
    o en el índice musical. Lo vio Jesús en `/analytics/`: cinco profesores de
    otros departamentos con visitas a la app.

    Cuatro caminos:

    - Ser profesor (`es_profesor`), que ya incluye `is_staff`.
    - Estar matriculado en algún grupo (`Enrollment` activo).
    - Tener ficha de `Student`, la vía heredada, que sigue poblada.
    - `acceso_con_contrasena`: las cuentas de fuera del centro que el
      administrador da de alta a mano. Esa casilla ES la invitación a la app.
    """
    if not getattr(user, "is_authenticated", False):
        return False
    if es_profesor(user):
        return True
    if getattr(user, "acceso_con_contrasena", False):
        return True
    from clases.models import Enrollment, Student

    if Enrollment.objects.filter(user=user, is_active=True).exists():
        return True
    return Student.objects.filter(user=user).exists()


# ── Invitados de un libro (fase 151) ─────────────────────────────────────────


def libros_de_invitado(user):
    """Los libros a los que este usuario está invitado: `[(pk, path, url), ...]`.

    Se guarda en el propio objeto usuario, que vive lo que la petición: el
    candado, la visibilidad y la vista preguntan lo mismo varias veces.
    """
    if not getattr(user, "is_authenticated", False):
        return []
    guardado = getattr(user, "_libros_de_invitado", None)
    if guardado is None:
        from musica.models import InvitadoDeLibro

        guardado = []
        for invitacion in InvitadoDeLibro.objects.filter(usuario=user).select_related("libro"):
            libro = invitacion.libro
            # La ruta dentro del sitio, no `libro.url`: con dos sitios de
            # Wagtail esa trae el dominio delante y no casa con `request.path`.
            partes = libro.get_url_parts()
            guardado.append((libro.pk, libro.path, partes[2] if partes else ""))
        user._libros_de_invitado = guardado
    return guardado


def es_invitado_de(user, page):
    """¿Está invitado al libro de esta página, o es la página ese libro?"""
    ruta = getattr(page, "path", "") or ""
    return any(ruta.startswith(path) for _, path, _ in libros_de_invitado(user))
