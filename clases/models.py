import uuid

from django.db import models
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.contrib.contenttypes.fields import GenericForeignKey
from django.urls import reverse
from django.utils import timezone

# El orden de la clase, y es fijo. Lo dictó Jesús el 2026-12-16 (fase 148).
# Primero, pensar: teoría, ritmo o melodía, dictado y reconocimiento (aquí van
# los tests de oído). Después, cantar y tocar: calentamiento, sensorialidad (los
# ordenamientos, que se cantan), instrumento, canciones.
#
# Vive aquí, a nivel de módulo, porque lo usan dos modelos que no pueden verse
# entre ellos: `ClassSessionItem` se define antes que `GroupBook`. Y vive en UN
# sitio porque el orden es una propiedad del sistema, no de cada asignación: si
# algún día cambia, cambia aquí y ya.
SECCIONES_CLASE = [
    ("teoria", "Teoría"),
    ("ritmo_melodia", "Ritmo o melodía"),
    ("dictado", "Dictado y reconocimiento"),
    ("calentamiento", "Calentamiento"),
    ("sensorialidad", "Sensorialidad"),
    ("instrumento", "Instrumento"),
    ("cancion", "Canciones"),
]

# =============================================================================
# ASIGNATURAS Y GESTIÓN DE GRUPOS
# =============================================================================


class Subject(models.Model):
    """Asignatura (Música, Matemáticas, Historia, etc.)"""

    name = models.CharField(
        max_length=100,
        verbose_name="Nombre de la asignatura",
        help_text="Ej: Música, Matemáticas, Historia",
    )
    code = models.CharField(
        max_length=20,
        unique=True,
        verbose_name="Código",
        help_text="Código corto único (ej: MUS, MAT, HIS)",
    )
    icon = models.CharField(
        max_length=50,
        blank=True,
        verbose_name="Icono",
        help_text="Emoji o clase de icono (ej: 🎵, 🔢, 📚)",
    )
    color = models.CharField(
        max_length=7,
        default="#3B82F6",
        verbose_name="Color",
        help_text="Color en formato hexadecimal (ej: #3B82F6)",
    )
    description = models.TextField(blank=True, verbose_name="Descripción")
    is_active = models.BooleanField(
        default=True,
        verbose_name="Activa",
        help_text="Si está activa, se puede usar para crear nuevos grupos",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Asignatura"
        verbose_name_plural = "Asignaturas"

    def __str__(self):
        if self.icon:
            return f"{self.icon} {self.name}"
        return self.name


class GrupoManager(models.Manager):
    """El gestor por defecto de `Group`: las plantillas no salen.

    Filtrar en el gestor por defecto es un arma cargada y Django avisa de ello,
    así que aquí queda dicho lo que hace: `Group.objects` son los grupos con
    alumnos, y `Group.todos` es todo, plantillas incluidas. Las pantallas de
    plantillas usan `todos` a propósito y a la vista.
    """

    def get_queryset(self):
        return super().get_queryset().filter(es_plantilla=False)


class Group(models.Model):
    """Grupo de estudiantes (ej: 1º ESO A, 2º Bachillerato B)"""

    name = models.CharField(max_length=50, verbose_name="Nombre del grupo")
    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name="groups",
        verbose_name="Asignatura",
        help_text="Asignatura que se imparte a este grupo",
    )
    academic_year = models.CharField(
        max_length=20,
        default="2024-2025",
        verbose_name="Curso académico",
        help_text="Ej: 2024-2025",
    )
    teachers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="teaching_groups",
        blank=True,
        verbose_name="Profesores",
        help_text="Profesores que imparten clase a este grupo",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    # Fuera del día a día, pero no borrado.
    #
    # **No se deduce del curso académico a propósito.** El caso que lo demuestra
    # es `familia-jesus`: es de 2024-2025 y se queda activo. Qué grupos estorban
    # hoy lo sabe el profesor, no el calendario.
    #
    # Las sesiones NO llevan su propio interruptor: una sesión pertenece a un
    # grupo, y no hay ningún caso en que quieras la sesión de un grupo archivado
    # en la lista diaria. Además cada curso es una fila distinta de `Group` —el
    # año forma parte de la clave única—, así que archivar por grupo ya separa
    # los años solo.
    archivado = models.BooleanField(
        default=False,
        verbose_name="Archivado",
        help_text="Fuera de las listas del día a día. No borra nada y se puede deshacer",
    )

    # Una plantilla de nivel: un grupo sin alumnos, que existe solo para montar
    # en él «lo que se da en tercero» y después mandarlo a los grupos de verdad.
    #
    # **Es un `Group` y no un modelo aparte** porque así el motor entero
    # —`GroupBook`, `GroupBookItem`, las dos pantallas de libros y elementos—
    # funciona sin tocar una línea. El precio es que una plantilla podría
    # colarse en cualquier pantalla que liste grupos, y de eso se encarga el
    # gestor de abajo.
    es_plantilla = models.BooleanField(
        default=False,
        verbose_name="Plantilla de nivel",
        help_text="No tiene alumnado ni sesiones. Se usa para preparar y enviar a los grupos",
    )

    # En qué lengua se da la materia en este grupo (2026-09-15, fase 33).
    #
    # **Va en el grupo y no se deduce del nombre.** Deducir «bilingüe» del
    # nombre del grupo convertiría la convención de nombres en esquema, y
    # renombrar un grupo le borraría la lengua en silencio — el mismo error que
    # ya se descartó con el nivel en la fase 32.
    idioma = models.CharField(
        max_length=5,
        choices=[("es", "Español"), ("en", "English")],
        default="es",
        verbose_name="Lengua de la materia",
        help_text="En la bilingüe, English: sus artículos se abren en inglés",
    )

    # El filtro va en el gestor por defecto, no en cada consulta, y la razón es
    # una medición: hay NUEVE sitios que preguntan por `teaching_groups` fuera
    # del embudo de `del_profesor` —la navegación, las evaluaciones, la
    # programación, las fichas de estudio—. Parchearlos uno a uno deja el
    # décimo sin parchear el día que alguien añada una pantalla.
    #
    # Django construye los gestores inversos (`user.teaching_groups`) a partir
    # del gestor por defecto, así que filtrar aquí filtra los nueve de golpe.
    # `base_manager_name` deja que las relaciones internas sigan resolviendo una
    # plantilla, que si no `group_book.group` reventaría en las suyas propias.
    objects = GrupoManager()
    todos = models.Manager()

    class Meta:
        db_table = "evaluations_group"  # Mantener tabla existente
        ordering = ["name", "subject"]
        unique_together = ["name", "subject", "academic_year"]
        base_manager_name = "todos"
        verbose_name = "Grupo"
        verbose_name_plural = "Grupos"

    @property
    def active_enrollment_count(self):
        return self.enrollments.filter(is_active=True).count()

    @staticmethod
    def del_profesor(user, incluir_archivados=False):
        """Los grupos de un profesor para el día a día.

        **Un solo sitio que decide.** Cuatro pantallas preguntan por los grupos
        —la lista de sesiones, el desplegable de libros, el panel de avance y el
        formulario de crear sesión— y si cada una filtra por su cuenta, el
        filtro se olvida en la quinta que añadamos.
        """
        grupos = user.teaching_groups.all()
        return grupos if incluir_archivados else grupos.filter(archivado=False)

    @property
    def curso(self):
        """El curso de ESO del grupo, sacado de su nombre: «3-FH» → 3, «4-AC-BIL» → 4.

        No hay campo de nivel en el grupo; los nombres del centro empiezan por
        el curso. Sin número delante, `None`.
        """
        import re

        m = re.match(r"\s*([1-4])\b|\s*([1-4])\D", self.name or "")
        return int(m.group(1) or m.group(2)) if m else None

    @property
    def instrumento_de_acordes(self):
        """Los diagramas que salen por defecto en las canciones con acordes.

        Ukelele en 1º, 2º y 3º; piano en 4º (decisión de Jesús, 2026-10-04).
        Sin curso conocido, ninguno: se elige a mano como antes.
        """
        curso = self.curso
        if curso is None:
            return ""
        return "piano" if curso == 4 else "ukelele"

    @staticmethod
    def matriculados_de(user, incluir_archivados=False):
        """Igual, para el alumnado: un grupo archivado desaparece también para ellos."""
        grupos = Group.objects.filter(
            enrollments__user=user, enrollments__is_active=True
        ).distinct()
        return grupos if incluir_archivados else grupos.filter(archivado=False)

    def matricular(self, user):
        """Mete a un usuario en este grupo y dice qué ha pasado.

        Devuelve `nueva`, `reactivada` o `ya_estaba`. Una matrícula dada de baja
        (`is_active=False`) se reactiva en vez de duplicarse: `unique_together`
        no dejaría crear otra, y la baja fue una decisión del profesor que la
        lista nueva del centro tiene derecho a deshacer.
        """
        matricula, creada = Enrollment.objects.get_or_create(user=user, group=self)
        if creada:
            return "nueva"
        if matricula.is_active:
            return "ya_estaba"
        matricula.is_active = True
        matricula.save(update_fields=["is_active"])
        return "reactivada"

    def __str__(self):
        return f"{self.name} - {self.subject.name} ({self.academic_year})"


def idioma_del_alumno(user):
    """La lengua en que este alumno da la materia, o `None` si no consta.

    `None` no es un fallo: un profesor, o alguien que llega sin estar
    matriculado, ve el texto en la lengua en que está escrito. La regla para
    quien está en varios grupos es «si alguno es en inglés, inglés», porque la
    bilingüe es la excepción y es la que manda sobre el resto.
    """
    if not getattr(user, "is_authenticated", False):
        return None
    idiomas = set(Group.matriculados_de(user).values_list("idioma", flat=True))
    if not idiomas:
        return None
    return "en" if "en" in idiomas else "es"


class Student(models.Model):
    """Estudiante pertenece a un grupo.

    DEPRECADO: Este modelo se mantiene por compatibilidad con datos existentes.
    Usa Enrollment para la relación User-Group many-to-many.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_profile",
        null=True,
        blank=True,
        verbose_name="Usuario",
    )
    group = models.ForeignKey(
        Group,
        on_delete=models.PROTECT,
        related_name="students",
        verbose_name="Grupo",
        help_text="Grupo al que pertenece el estudiante (DEPRECADO: usar Enrollment)",
    )

    class Meta:
        db_table = "evaluations_student"  # Mantener tabla existente
        ordering = ["user__name"]
        verbose_name = "Estudiante (Legacy)"
        verbose_name_plural = "Estudiantes (Legacy)"

    def __str__(self):
        return f"{self.user.name}" if self.user else f"Student {self.id}"


class Enrollment(models.Model):
    """Matrícula de un usuario en un grupo (relación many-to-many User-Group)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="enrollments",
        verbose_name="Usuario",
    )
    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="enrollments",
        verbose_name="Grupo",
    )
    enrolled_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Fecha de matrícula",
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Activo",
        help_text="Si está desactivado, el usuario no verá este grupo",
    )

    # Número de la tarjeta de respuesta de este alumno en este grupo (fase 76).
    # Es el id del marcador ArUco de la tarjeta impresa. Nulo hasta que se
    # imprime el juego del grupo; único dentro del grupo, no entre grupos: cada
    # grupo tiene su propio juego, que se entrega y se recoge en cada clase
    # (decisión de Jesús, 2026-10-26).
    tarjeta = models.PositiveSmallIntegerField(
        null=True, blank=True, verbose_name="Tarjeta de respuesta"
    )

    # La unidad de la que viene en un grupo mixto (fase 125): en «3-FH», «F» o
    # «H». Vacío = el grupo no se parte, o todavía no se ha dicho. Es de la
    # matrícula y no del alumno porque solo tiene sentido dentro de ese grupo.
    subgrupo = models.CharField(
        max_length=4,
        blank=True,
        default="",
        verbose_name="Subgrupo",
        help_text="La letra de su unidad en un grupo mixto (en 3-FH, F o H)",
    )

    class Meta:
        ordering = ["-enrolled_at"]
        unique_together = ["user", "group"]
        verbose_name = "Matrícula"
        verbose_name_plural = "Matrículas"
        indexes = [
            models.Index(fields=["user", "is_active"]),
            models.Index(fields=["group", "is_active"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["group", "tarjeta"],
                condition=models.Q(tarjeta__isnull=False),
                name="tarjeta_unica_por_grupo",
            )
        ]

    def __str__(self):
        return f"{self.user.name if hasattr(self.user, 'name') else self.user.email} → {self.group}"


class GroupInvitation(models.Model):
    """Enlace de invitación: para entrar en un grupo, o para ser profesor.

    Un solo modelo para los dos casos porque la maquinaria que importa es la
    misma —caducidad, tope de usos, contador, revocación— y duplicarla daría dos
    sitios donde arreglar la próxima fuga.
    """

    ALUMNADO = "alumnado"
    PROFESORADO = "profesorado"
    ROLES = [
        (ALUMNADO, "Alumnado — se matricula en el grupo"),
        (PROFESORADO, "Profesorado — puede usar la aplicación"),
    ]

    rol = models.CharField(
        max_length=12,
        choices=ROLES,
        default=ALUMNADO,
        verbose_name="Para quién",
    )

    # Sin grupo cuando la invitación es de profesorado y solo habilita el
    # acceso. Con grupo, además le hace profesor de ese grupo: sirve para
    # invitar a un compañero a dar clase contigo en uno concreto.
    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="invitations",
        verbose_name="Grupo",
        null=True,
        blank=True,
    )
    token = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
        verbose_name="Token de invitación",
        help_text="Identificador único del enlace de invitación",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_group_invitations",
        verbose_name="Creado por",
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Activa",
        help_text="Si está desactivada, el enlace deja de funcionar",
    )
    max_uses = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Número máximo de usos",
        help_text="Déjalo vacío para usos ilimitados",
    )
    uses = models.PositiveIntegerField(
        default=0,
        verbose_name="Usos realizados",
    )
    expires_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Expira el",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Creada el",
    )
    last_used_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Último uso",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Invitación a grupo"
        verbose_name_plural = "Invitaciones a grupos"

    def __str__(self):
        destino = self.group or "la aplicación"
        return f"Invitación de {self.get_rol_display()} a {destino} ({self.token})"

    def is_valid(self):
        """Comprobar si la invitación sigue siendo válida."""
        if not self.is_active:
            return False
        if self.expires_at and timezone.now() > self.expires_at:
            return False
        if self.max_uses is not None and self.uses >= self.max_uses:
            return False
        return True

    def get_join_path(self):
        """Path relativo que procesa esta invitación."""
        return reverse("clases:group_join_by_invitation", args=[str(self.token)])

    def accept_for_user(self, user):
        """Aceptar la invitación para un usuario autenticado.

        Retorna `(objeto, estado)`, con estado uno de:

        - `joined` — matriculado en el grupo
        - `already_in_group` — ya estaba matriculado
        - `habilitado` — ya puede usar la aplicación como profesor
        - `ya_era_profesor` — ya podía
        - `invalid` — la invitación no vale
        """

        if not self.is_valid():
            return None, "invalid"

        if self.rol == self.PROFESORADO:
            return self._habilitar_profesor(user)

        # Verificar si ya existe matrícula activa para este grupo
        existing = Enrollment.objects.filter(
            user=user, group=self.group, is_active=True
        ).first()

        if existing:
            return existing, "already_in_group"

        # Crear nueva matrícula
        enrollment = Enrollment.objects.create(user=user, group=self.group)

        self._anotar_uso()
        return enrollment, "joined"

    def _habilitar_profesor(self, user):
        """Mete al usuario en el grupo de permisos, y nada más.

        **No toca `is_staff`**, que es justo el punto: `is_staff` abre el admin de
        Django, y un profesor invitado no tiene por qué entrar ahí.

        Si la invitación lleva grupo, además le hace profesor de ese grupo. Sin
        grupo solo habilita el acceso, y él se crea los suyos.
        """
        from django.contrib.auth.models import Group as GrupoDePermisos

        from martina_bescos_app.users.permisos import GRUPO_PROFESORADO, es_profesor

        ya_podia = es_profesor(user)

        permisos, _ = GrupoDePermisos.objects.get_or_create(name=GRUPO_PROFESORADO)
        user.groups.add(permisos)
        if self.group_id:
            self.group.teachers.add(user)

        self._anotar_uso()
        return self.group, ("ya_era_profesor" if ya_podia else "habilitado")

    def _anotar_uso(self):
        self.uses += 1
        self.last_used_at = timezone.now()
        self.save(update_fields=["uses", "last_used_at"])


# =============================================================================
# SESIONES DE CLASE
# =============================================================================


class ClassSession(models.Model):
    """
    Sesión de clase para un grupo específico.
    Permite organizar contenido ordenable para una clase.
    """

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="class_sessions",
        verbose_name="Profesor",
    )
    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="class_sessions",
        verbose_name="Grupo",
    )
    date = models.DateField(verbose_name="Fecha de la sesión")
    title = models.CharField(max_length=200, verbose_name="Título")
    notes = models.TextField(
        blank=True, verbose_name="Notas", help_text="Notas generales sobre la sesión"
    )
    metadata = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Metadatos",
        help_text="Información adicional específica de la asignatura (JSON)",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # === Reflexión al cierre de la clase ===
    reflection = models.TextField(
        blank=True,
        verbose_name="Reflexión",
        help_text="Reflexión del profesor al finalizar la clase (cómo ha ido, qué quedó pendiente...)",
    )
    reflection_audio = models.FileField(
        upload_to="class_reflections/%Y/%m/",
        blank=True,
        null=True,
        verbose_name="Reflexión (audio)",
        help_text="Nota de voz grabada al finalizar la clase",
    )
    closed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Cerrada el",
        help_text="Momento en que el profesor dio la clase por finalizada",
    )

    class Meta:
        db_table = "evaluations_classsession"  # Mantener tabla existente
        ordering = ["-date", "-created_at"]
        verbose_name = "Sesión de Clase"
        verbose_name_plural = "Sesiones de Clase"
        indexes = [
            models.Index(fields=["teacher", "-date"]),
            models.Index(fields=["group", "-date"]),
        ]

    def __str__(self):
        return f"{self.title} - {self.group.name} ({self.date})"

    # === MÉTODOS FAT MODEL ===

    def get_items_ordered(self):
        """Obtener items de la sesión ordenados por order"""
        return self.items.all().order_by("order")

    def get_next_order(self):
        """Obtener el siguiente número de orden disponible"""
        last_item = self.items.order_by("-order").first()
        return (last_item.order + 1) if last_item else 0

    def reorder_items(self, item_ids):
        """
        Reordenar items según lista de IDs.
        item_ids: lista de IDs en el orden deseado
        """
        for index, item_id in enumerate(item_ids):
            self.items.filter(pk=item_id).update(order=index)

    # === Cierre / reflexión ===

    @property
    def is_closed(self):
        """La clase ha sido dada por finalizada por el profesor"""
        return self.closed_at is not None

    def close(self, reflection_text="", audio_file=None):
        """
        Cerrar la sesión guardando la reflexión del profesor.
        Idempotente: si ya estaba cerrada, actualiza la reflexión sin cambiar closed_at.
        """
        from django.utils import timezone

        if reflection_text:
            self.reflection = reflection_text
        if audio_file:
            self.reflection_audio = audio_file
        if not self.closed_at:
            self.closed_at = timezone.now()
        self.save(
            update_fields=["reflection", "reflection_audio", "closed_at", "updated_at"]
        )

    def anadir_nota(self, audio_file, item=None):
        """Guardar una nota de voz grabada en mitad de la clase, SIN cerrarla.

        No toca `reflection`: la nota espera en la lista de revisión hasta que
        el profesor acepta su transcripción (`SessionNote.aceptar`) o la
        descarta. La transcripción se encola al confirmar la transacción, para
        que la tarea nunca busque una fila que aún no existe.
        """
        from django.db import transaction

        nota = SessionNote.objects.create(
            session=self,
            audio=audio_file,
            item=item,
            item_titulo=(item.get_content_title() or "")[:255] if item else "",
        )

        def encolar():
            from clases.tasks import transcribir_nota

            transcribir_nota(nota.pk)

        transaction.on_commit(encolar)
        return nota

    def reopen(self):
        """Reabrir una sesión cerrada (mantiene la reflexión)"""
        self.closed_at = None
        self.save(update_fields=["closed_at", "updated_at"])


class ClassSessionItem(models.Model):
    """
    Elemento individual de una sesión de clase.
    Usa GenericForeignKey para apuntar a cualquier tipo de contenido.
    """

    session = models.ForeignKey(
        ClassSession,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="Sesión",
    )

    # Referencia genérica al contenido
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")

    # Página de origen (ScorePage o RecursoPage desde la que se añadió el elemento)
    source_page = models.ForeignKey(
        "wagtailcore.Page",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="session_items_from",
        verbose_name="Página de origen",
        help_text="Página desde la que se añadió este elemento",
    )

    # Orden y metadatos
    order = models.PositiveIntegerField(default=0, verbose_name="Orden")
    notes = models.TextField(
        blank=True,
        verbose_name="Notas",
        help_text="Notas específicas para este elemento en la sesión",
    )
    added_at = models.DateTimeField(auto_now_add=True)

    # De qué libro del grupo salió este elemento.
    #
    # **Que sea nullable es la pieza que hace todo lo demás posible.** Un
    # elemento que el profesor añade suelto para hoy lleva `group_book = None`:
    # entra en la clase, se ve, y no mueve la progresión de ningún libro. Es
    # justo lo que pidió el principal — "poder añadir algún ítem extra a una
    # clase sin tener que ensuciar los libros".
    group_book = models.ForeignKey(
        "clases.GroupBook",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="session_items",
        verbose_name="Libro del grupo",
    )

    # Se copia al preparar la sesión en vez de leerse de `group_book`, porque
    # los extras no tienen libro y aun así ocupan un sitio en el orden de la
    # clase. Vacío = extra suelto, va al final.
    seccion = models.CharField(
        max_length=20,
        blank=True,
        choices=SECCIONES_CLASE,
        verbose_name="Sección de la clase",
    )

    # Lo que pasó con este elemento EN ESTA CLASE.
    #
    # No duplica `GroupBookItem.estado`: responden a preguntas distintas. Este
    # dice "hoy llegamos a verlo"; aquel dice "el grupo ya no necesita que se lo
    # vuelvan a proponer". Un extra suelto solo puede tener el primero.
    visto = models.BooleanField(default=False, verbose_name="Visto en clase")

    # Si de verdad se trabajó en clase (fase 68). Tres valores: sin marcar,
    # tratado y saltado.
    #
    # **No es `visto`, y no se toca con él.** Al preparar se mete más material
    # del que da tiempo a dar, y lo que no se llega a ver se queda en la sesión
    # como si se hubiera dado. `visto` sigue diciendo «no me lo vuelvas a
    # proponer»; esto dice «hoy lo trabajamos» o «hoy me lo salté», y de aquí sale
    # el recuento que se ve al preparar la siguiente clase. Pedido de Jesús, que
    # quiso explícitamente que los dos estados no se mezclaran.
    #
    # Nulo = sin marcar, que no es lo mismo que saltado: lo que no se llegó ni a
    # abrir no se cuenta para nada.
    tratado = models.BooleanField(
        null=True,
        blank=True,
        default=None,
        verbose_name="Tratado en clase",
    )

    # Evaluable: con qué instrumento de calificación se evalúa en clase este
    # elemento (fase 62). Nulo = no se evalúa. Va en el elemento de la SESIÓN y
    # no en el del libro porque el instrumento es de un plan, y el plan es de un
    # trimestre: el mismo ejercicio en otro trimestre se evalúa con otro.
    # El peldaño que se PREVÉ trabajar hoy (fase 93): se copia al preparar,
    # como `seccion`, y es lo que la propuesta anuncia como «paso 3 de 5».
    # Vacío = el libro no tiene escalera o el elemento entró antes de tenerla.
    peldano = models.CharField(max_length=40, blank=True, verbose_name="Peldaño previsto")

    # Lo que el toque de «tratado» de ESTA clase añadió a los peldaños del
    # grupo (uno, o dos con «+2»). Existe para poder deshacerlo: desmarcar
    # tratado retira exactamente lo que ese toque puso y nada más.
    peldanos_anadidos = models.JSONField(default=list, blank=True)

    instrumento = models.ForeignKey(
        "calificaciones.Instrumento",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="elementos_de_clase",
        verbose_name="Evaluable con",
    )

    class Meta:
        db_table = "evaluations_classsessionitem"  # Mantener tabla existente
        ordering = ["order"]
        verbose_name = "Item de Sesión"
        verbose_name_plural = "Items de Sesión"
        indexes = [
            models.Index(fields=["session", "order"]),
        ]

    def __str__(self):
        return f"{self.get_content_title()} (orden {self.order})"

    # === MÉTODOS FAT MODEL ===

    def escalera_en_clase(self):
        """Dónde va el grupo con este elemento, para las plantillas; None sin escalera."""
        from clases import escaleras

        return escaleras.estado_de(self)

    def get_content_title(self):
        """Obtener título del contenido referenciado"""
        if hasattr(self.content_object, "title"):
            return self.content_object.title
        elif hasattr(self.content_object, "name"):
            return self.content_object.name
        return str(self.content_object)

    def _de_ejercicio(self, cual, defecto):
        """El tipo (0) o el icono (1) de un ejercicio de ficha; si no lo es, `defecto`."""
        if self.content_type.model != "ejerciciodeficha":
            return defecto
        objeto = self.content_object
        return objeto.tipo_e_icono()[cual] if objeto is not None else defecto

    def get_content_type_name(self):
        """Tipo de contenido legible"""
        model_name = self.content_type.model

        if model_name == "document" and hasattr(self.content_object, "file"):
            filename = self.content_object.file.name.lower()
            if filename.endswith((".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac")):
                return "Audio"
            elif filename.endswith(".pdf"):
                return "Documento PDF"
            elif filename.endswith((".gp", ".gp3", ".gp4", ".gp5", ".gpx")):
                return "Tablatura"
            else:
                return "Documento"

        mapping = {
            "scorepage": "Partitura",
            "image": "Imagen",
            "recursopage": "Artículo de Blog",
            "embed": "Contenido Incrustado",
            "enlaceexterno": "Enlace externo",
            "recorte": "Recorte de PDF",
            "letraconacordes": "Letra con acordes",
            # El tipo de un ejercicio lo dice su bloque: de audición o, desde
            # la fase 114, patrón de piano.
            "ejerciciodeficha": self._de_ejercicio(0, "Ejercicio de audición"),
            "pase": "Pase de preguntas",
        }
        return mapping.get(model_name, model_name.title())

    def get_icon(self):
        """Icono según tipo de contenido"""
        model_name = self.content_type.model

        if model_name == "document" and hasattr(self.content_object, "file"):
            filename = self.content_object.file.name.lower()
            if filename.endswith((".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac")):
                return "🎵"
            elif filename.endswith(".pdf"):
                return "📄"
            elif filename.endswith((".gp", ".gp3", ".gp4", ".gp5", ".gpx")):
                return "🎸"

        icons = {
            "scorepage": "🎼",
            "document": "📄",
            "image": "🖼️",
            "recursopage": "📝",
            "embed": "▶️",
            # Material con licencia que vive fuera (Blink Learning): el visor
            # lo abre en ventana con nombre, no lo incrusta.
            "enlaceexterno": "🔗",
            "recorte": "✂️",
            "letraconacordes": "🎤",
            "ejerciciodeficha": self._de_ejercicio(1, "🎧"),
            "pase": "❓",
        }
        return icons.get(model_name, "📁")

    def get_content_url(self):
        """Obtener URL del contenido si existe"""
        try:
            if hasattr(self.content_object, "get_url"):
                return self.content_object.get_url()
            elif hasattr(self.content_object, "url"):
                return self.content_object.url
            elif hasattr(self.content_object, "file"):
                # Wagtail Document
                return self.content_object.file.url
        except (AttributeError, ValueError):
            pass
        return None

    @property
    def songsterr_link(self):
        """Enlace a Songsterr de la página de la que salió este elemento.

        Un documento .gp no sabe nada de Songsterr: el id vive en la
        `RecursoPage`, y aquí llegamos a ella por `source_page`. Es la misma
        propiedad que `LibraryItem.songsterr_link`, y tiene que existir también
        aquí porque `study_item_content.html` se la pide al `item` sea cual sea
        su clase: sin esto la tablatura se pinta, pero con el botón vacío.
        """
        if not self.source_page_id:
            return None
        return getattr(self.source_page.specific, "songsterr_link", None)

    def get_related_scorepage(self):
        """
        Obtener ScorePage relacionado si este item es un Document, Image individual.
        """
        # Si ya es una ScorePage completa, retornar ella misma
        if self.content_type.model == "scorepage":
            return self.content_object

        # Si tenemos source_page guardada, usarla directamente
        if self.source_page_id:
            return self.source_page

        # Fallback: para documentos, imágenes, buscar en ScorePages
        if self.content_type.model in ["document", "image", "embed"]:
            from musica.models import ScorePage

            if not self.content_object or not hasattr(self.content_object, "pk"):
                return None

            def _get_block_value(block_value, key):
                value = getattr(block_value, key, None)
                if value:
                    return value
                try:
                    return block_value.get(key)
                except (AttributeError, TypeError):
                    return None

            # Importante: si el mismo Document/Image se reutiliza en varias ScorePages,
            # elegimos la ScorePage más reciente para evitar resultados no deterministas.
            scores = ScorePage.objects.live().order_by(
                "-last_published_at",
                "-first_published_at",
                "-pk",
            )
            for score in scores:
                for block in score.content:
                    try:
                        if block.block_type == "pdf_score":
                            pdf_file = _get_block_value(block.value, "pdf_file")
                            if (
                                pdf_file
                                and hasattr(pdf_file, "pk")
                                and pdf_file.pk == self.content_object.pk
                            ):
                                return score
                        elif block.block_type == "audio":
                            audio_file = _get_block_value(block.value, "audio_file")
                            if (
                                audio_file
                                and hasattr(audio_file, "pk")
                                and audio_file.pk == self.content_object.pk
                            ):
                                return score
                        elif block.block_type == "image":
                            image = _get_block_value(block.value, "image")
                            if (
                                image
                                and hasattr(image, "pk")
                                and image.pk == self.content_object.pk
                            ):
                                return score
                        elif block.block_type == "embed":
                            embed_val = _get_block_value(block.value, "url")
                            if (
                                embed_val
                                and hasattr(self.content_object, "url")
                                and embed_val == self.content_object.url
                            ):
                                return score
                    except (AttributeError, KeyError, TypeError):
                        continue

        return None

    def get_related_scorepage_media(self):
        """Obtener audios y embeds del contenido relacionado (ScorePage, RecursoPage, etc.)."""
        # Primero ver si el propio contenido tiene estos métodos
        if hasattr(self.content_object, "get_audios") or hasattr(self.content_object, "get_embeds"):
            return {
                "score": self.content_object,
                "audios": self.content_object.get_audios() if hasattr(self.content_object, "get_audios") else [],
                "embeds": self.content_object.get_embeds() if hasattr(self.content_object, "get_embeds") else [],
            }

        score = self.get_related_scorepage()
        if not score:
            return {
                "score": None,
                "audios": [],
                "embeds": [],
            }

        return {
            "score": score,
            "audios": score.get_audios() if hasattr(score, "get_audios") else [],
            "embeds": score.get_embeds() if hasattr(score, "get_embeds") else [],
        }

    @classmethod
    def add_to_session(cls, session, content_object, notes="", source_page_id=None):
        """Añadir elemento a la sesión.

        RESTRICCIÓN: No se permiten ScorePages completas en sesiones de clase.
        Solo se pueden añadir elementos individuales (PDFs, audios, imágenes) y BlogPages.
        """
        content_type = ContentType.objects.get_for_model(content_object)

        # Validación: rechazar ScorePages completas
        if content_type.model == "scorepage":
            raise ValueError(
                "No se pueden añadir ScorePages completas a sesiones de clase. "
                "Añade los elementos individuales (PDFs, audios, imágenes) en su lugar."
            )

        order = session.get_next_order()

        item = cls.objects.create(
            session=session,
            content_type=content_type,
            object_id=content_object.pk,
            order=order,
            notes=notes,
            source_page_id=source_page_id,
        )
        return item


# =============================================================================
# TARJETAS DE ESTUDIO
# =============================================================================


class StudyCardBatch(models.Model):
    """Un lote de tarjetas generado para impresión."""

    group = models.ForeignKey(
        "clases.Group",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="study_card_batches",
        verbose_name="Grupo",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="study_card_batches",
        verbose_name="Creado por",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    title = models.CharField(max_length=200, verbose_name="Título")
    notes = models.TextField(blank=True, verbose_name="Notas")
    pdf_file = models.FileField(
        upload_to="study_cards/batches/",
        null=True,
        blank=True,
        verbose_name="Archivo PDF",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Lote de Tarjetas"
        verbose_name_plural = "Lotes de Tarjetas"

    def __str__(self):
        return f"{self.title} ({self.created_at:%Y-%m-%d})"

    def get_items_count(self):
        return self.items.count()


class StudyCardItem(models.Model):
    """Una tarjeta individual dentro de un batch."""

    batch = models.ForeignKey(
        StudyCardBatch,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="Lote",
    )
    image = models.ForeignKey(
        "wagtailimages.Image",
        on_delete=models.CASCADE,
        verbose_name="Imagen",
    )
    source_page = models.ForeignKey(
        "wagtailcore.Page",
        on_delete=models.CASCADE,
        verbose_name="Página de origen",
    )
    code = models.CharField(max_length=20, verbose_name="Código")
    position = models.PositiveIntegerField(verbose_name="Posición")

    class Meta:
        ordering = ["position"]
        unique_together = ["batch", "code"]
        verbose_name = "Tarjeta"
        verbose_name_plural = "Tarjetas"
        indexes = [
            models.Index(fields=["code"]),
        ]

    def __str__(self):
        return f"{self.code} - {self.image.title}"


class StudyCardPickup(models.Model):
    """Registro de que un alumno cogió una tarjeta."""

    SOURCE_CHOICES = [
        ("manual", "Manual"),
        ("photo_ocr", "Photo OCR"),
    ]

    card_item = models.ForeignKey(
        StudyCardItem,
        on_delete=models.CASCADE,
        related_name="pickups",
        verbose_name="Tarjeta",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="study_card_pickups",
        verbose_name="Alumno",
    )
    picked_up_at = models.DateField(verbose_name="Fecha de recogida")
    source = models.CharField(
        max_length=20,
        choices=SOURCE_CHOICES,
        default="manual",
        verbose_name="Origen",
    )
    confidence = models.FloatField(
        null=True,
        blank=True,
        verbose_name="Confianza OCR",
        help_text="Confianza del reconocimiento OCR (0-1)",
    )

    class Meta:
        ordering = ["-picked_up_at"]
        unique_together = ["card_item", "student"]
        verbose_name = "Recogida de Tarjeta"
        verbose_name_plural = "Recogidas de Tarjetas"
        indexes = [
            models.Index(fields=["student", "-picked_up_at"]),
        ]

    def __str__(self):
        return f"{self.student} - {self.card_item.code} ({self.picked_up_at})"


class StudyCardLabel(models.Model):
    """Etiqueta descriptiva corta para una imagen imprimible en un capítulo."""

    image = models.ForeignKey(
        "wagtailimages.Image",
        on_delete=models.CASCADE,
        verbose_name="Imagen",
    )
    source_page = models.ForeignKey(
        "wagtailcore.Page",
        on_delete=models.CASCADE,
        verbose_name="Página de origen",
    )
    description = models.CharField(
        max_length=60,
        blank=True,
        verbose_name="Descripción",
        help_text="Texto corto que se imprime junto al código (máx. 60 car.)",
    )

    class Meta:
        unique_together = ["image", "source_page"]
        verbose_name = "Etiqueta de Tarjeta"
        verbose_name_plural = "Etiquetas de Tarjetas"

    def __str__(self):
        return f"{self.description} ({self.image.title})"


# =============================================================================
# LIBROS QUE DAN CLASE
#
# El motor de `my_library` (objetivo por libro + creación perezosa) aplicado a
# los grupos. `GroupBook` es a un grupo lo que `LibraryGoal` es a un usuario:
# guarda la INTENCIÓN de trabajar un libro, no su material.
# =============================================================================


class Escalera(models.Model):
    """Los pasos por los que un grupo trabaja un elemento (fase 93).

    La app sabía QUÉ había visto cada grupo, pero no HASTA DÓNDE lo había
    trabajado: una canción en un libro en curso era un único elemento con un
    único «visto» durante las semanas que dura. La escalera es la dimensión que
    faltaba: letra, patrón rítmico, progresión armónica… y, en una lectura
    rítmica, con tempo, con compás, otros modos, polirritmia.

    **Son datos, no código**, para que Jesús retoque un peldaño desde el admin
    sin desplegar nada. Las cuatro de fábrica las carga la migración de datos
    (`clases.escaleras.DE_FABRICA`).

    **El estado del grupo es el CONJUNTO de peldaños trabajados, no un
    número.** Objeción aceptada por Jesús: los modos rítmicos de Willems no se
    abandonan —quien ya hace polirritmia sigue leyendo con tempo—, así que un
    entero mentiría. El «siguiente» se deriva: el primero de la escalera que
    falta. Vale igual para las canciones, que son acumulativas.
    """

    nombre = models.CharField(max_length=80, unique=True, verbose_name="Nombre")
    # [{"clave": "tempo", "nombre": "Con tempo"}, …] en orden. La clave es
    # estable y es lo que se guarda en los grupos; el nombre se puede retocar.
    peldanos = models.JSONField(
        default=list,
        blank=True,
        verbose_name="Peldaños",
        help_text='Lista ordenada de {"clave": "...", "nombre": "..."}',
    )
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "Escalera de peldaños"
        verbose_name_plural = "Escaleras de peldaños"

    def __str__(self):
        return self.nombre

    @property
    def claves(self):
        return [p["clave"] for p in self.peldanos]

    @property
    def total(self):
        return len(self.peldanos)

    def nombre_de(self, clave):
        for p in self.peldanos:
            if p["clave"] == clave:
                return p["nombre"]
        return ""

    def indice(self, clave):
        """Posición 1-based del peldaño, o None si no es de esta escalera."""
        claves = self.claves
        return claves.index(clave) + 1 if clave in claves else None

    def siguientes(self, trabajados, cuantos=1):
        """Los primeros `cuantos` peldaños que faltan, en orden."""
        hechos = set(trabajados or [])
        return [c for c in self.claves if c not in hechos][:cuantos]

    def siguiente(self, trabajados):
        faltan = self.siguientes(trabajados, 1)
        return faltan[0] if faltan else None

    def hechos(self, trabajados):
        """Cuántos peldaños DE ESTA escalera están trabajados."""
        hechos = set(trabajados or [])
        return sum(1 for c in self.claves if c in hechos)

    def completa(self, trabajados):
        return self.total > 0 and self.hechos(trabajados) == self.total

    def dibujo(self, trabajados, previsto=None):
        """[{n, clave, nombre, hecho, previsto}] para pintar ■■■□□."""
        hechos = set(trabajados or [])
        return [
            {
                "n": n,
                "clave": p["clave"],
                "nombre": p["nombre"],
                "hecho": p["clave"] in hechos,
                "previsto": p["clave"] == previsto,
            }
            for n, p in enumerate(self.peldanos, start=1)
        ]


class GroupBook(models.Model):
    """Un libro asignado a un grupo, con su sitio en el orden de la clase.

    **La sección va aquí y no en cada elemento** (decisión del principal,
    2026-09-08). El orden de la clase es fijo —teoría, ritmo, dictado,
    calentamiento, sensorialidad, instrumento, canciones—, así que montar una sesión no es
    elegir libros sino elegir qué secciones se tocan hoy: el orden sale solo y
    no hay que recolocarlo nunca.

    **Es por GRUPO, no por profesor.** `Group.teachers` es M2M; con la
    selección atada al profesor, dos profesores del mismo grupo llevarían
    progresos distintos sobre el mismo libro y el alumnado recibiría dos veces
    lo que baje a sus bibliotecas.

    Sirven los DOS tipos de libro, y no por casualidad: los capítulos se piden
    a `my_library.libros.capitulos_de`, que distingue por capacidad y no por
    tipo. Un `LibroPage` con páginas hijas se recorre por el árbol; un
    `LibroDeEstudioPage` se recorre por sus referencias. El segundo es el que
    hace falta para las canciones, porque en Wagtail una página tiene un solo
    padre: agrupar por árbol obligaría a que cada canción viviera en un único
    libro para siempre.
    """

    # El orden de la clase vive en `SECCIONES_CLASE`, arriba del módulo. Aquí
    # solo se expone con el nombre corto para que se lea bien en el modelo.
    SECCIONES = SECCIONES_CLASE

    # Modo de avance. La distinción existe porque un método y una canción no se
    # estudian igual: el ejercicio 14 de un método se hace y se pasa al 15, pero
    # una canción se trabaja durante semanas. Con un solo comportamiento, o las
    # canciones desaparecen en la segunda sesión, o se deja de marcar nada por
    # miedo y el motor no avanza.
    SECUENCIAL = "secuencial"
    EN_CURSO = "en_curso"
    MODOS = [
        (SECUENCIAL, "Secuencial — avanza y no vuelve"),
        (EN_CURSO, "En curso — sigue activo hasta que lo cierres"),
    ]

    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="books",
        verbose_name="Grupo",
    )
    libro = models.ForeignKey(
        "wagtailcore.Page",
        on_delete=models.CASCADE,
        related_name="group_books",
        verbose_name="Libro",
    )
    seccion = models.CharField(
        max_length=20,
        choices=SECCIONES,
        verbose_name="Sección de la clase",
        help_text="En qué momento de la clase entra este libro",
    )
    modo = models.CharField(
        max_length=12,
        choices=MODOS,
        default=SECUENCIAL,
        verbose_name="Modo de avance",
    )
    activo = models.BooleanField(
        default=True,
        verbose_name="Activo",
        help_text="Un libro inactivo deja de proponer elementos, sin perder el avance",
    )
    # Por LIBRO del grupo, no por elemento (fase 93): el libro de «Lecturas
    # rítmicas» lleva la escalera rítmica y uno de canciones la de canción, sin
    # que la app tenga que adivinar el tipo de cada medio. Vacía = el libro se
    # comporta exactamente como antes.
    escalera = models.ForeignKey(
        "clases.Escalera",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="libros",
        verbose_name="Escalera de peldaños",
    )

    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Asignado por",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["group", "seccion", "created_at"]
        unique_together = ["group", "libro"]
        verbose_name = "Libro del grupo"
        verbose_name_plural = "Libros del grupo"
        indexes = [
            models.Index(fields=["group", "activo"]),
        ]

    def __str__(self):
        return f"{self.group.name} · {self.libro.title} ({self.get_seccion_display()})"

    @property
    def orden_de_seccion(self):
        """Posición de su sección en el orden fijo de la clase.

        Se calcula sobre `SECCIONES` en vez de guardarse, porque el orden de la
        clase es una propiedad del sistema y no de cada asignación: si un día
        cambia, cambia en un sitio.
        """
        claves = [clave for clave, _ in self.SECCIONES]
        return claves.index(self.seccion) if self.seccion in claves else len(claves)


class TonoDeGrupo(models.Model):
    """El tono en que un grupo canta una canción con acordes (fase 63).

    Es por GRUPO (decisión de Jesús, 2026-10-04): 1º y 4º no cantan en la misma
    tonalidad. Sin fila, la canción se ve en su tono original. El ChordPro no
    se toca: esto es solo cuántos semitonos se transporta al abrirla.
    """

    MAXIMO = 11

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="tonos")
    letra = models.ForeignKey(
        "musica.LetraConAcordes", on_delete=models.CASCADE, related_name="tonos_de_grupo"
    )
    semitonos = models.SmallIntegerField()
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ["group", "letra"]
        verbose_name = "Tono de una canción para un grupo"
        verbose_name_plural = "Tonos de canciones por grupo"

    def __str__(self):
        return f"{self.group.name} · {self.letra.page.title}: {self.semitonos:+d}"

    @staticmethod
    def de(group, letra) -> int:
        """Los semitonos guardados, o 0 (la original)."""
        if group is None or letra is None:
            return 0
        fila = TonoDeGrupo.objects.filter(group=group, letra=letra).only("semitonos").first()
        return fila.semitonos if fila else 0

    @staticmethod
    def guardar(group, letra, semitonos: int, user) -> int:
        """Guarda el tono del grupo; 0 borra la fila. Devuelve lo que queda."""
        semitonos = int(semitonos)
        if not -TonoDeGrupo.MAXIMO <= semitonos <= TonoDeGrupo.MAXIMO:
            raise ValueError(f"El tono va de -{TonoDeGrupo.MAXIMO} a +{TonoDeGrupo.MAXIMO} semitonos")
        if semitonos == 0:
            TonoDeGrupo.objects.filter(group=group, letra=letra).delete()
            return 0
        TonoDeGrupo.objects.update_or_create(
            group=group, letra=letra, defaults={"semitonos": semitonos, "updated_by": user}
        )
        return semitonos

    @staticmethod
    def grupo_para(user, explicito=None):
        """El grupo cuyo tono manda en este visor.

        El de la página si lo hay (la clase, la biblioteca del grupo). Si no, el
        del alumno cuando está matriculado en UN solo grupo; con varios no se
        adivina y sale la original.
        """
        if explicito is not None:
            return explicito
        if not getattr(user, "is_authenticated", False):
            return None
        grupos = list(Group.matriculados_de(user)[:2])
        return grupos[0] if len(grupos) == 1 else None


class LibroOcultoEnLectura(models.Model):
    """Un libro que un profesor no quiere ver en su lista de lectura.

    **Es por PROFESOR, al revés que `GroupBook`.** La lista de lectura es para
    que el profesor se prepare, no estado de la clase: que Jesús tenga
    controladas las lecturas rítmicas no dice nada de lo que necesita otro
    profesor del mismo grupo. Y por libro, no por asignación: ocultarlo una vez
    lo quita de todos sus grupos.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="libros_ocultos_en_lectura",
    )
    libro = models.ForeignKey(
        "wagtailcore.Page",
        on_delete=models.CASCADE,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ["user", "libro"]
        verbose_name = "Libro oculto en la lista de lectura"
        verbose_name_plural = "Libros ocultos en la lista de lectura"

    def __str__(self):
        return f"{self.user.email} · {self.libro.title}"


class GroupBookItem(models.Model):
    """Lo que el grupo ha hecho con UN elemento de un libro. Fila de excepción.

    **No es una copia del material, y esa es toda la idea.** Un libro recién
    asignado son CERO filas aquí: el material se enumera al vuelo desde la
    página con `my_library.libros.material_del_libro`, y el orden por defecto es
    el del libro. Solo nace fila cuando el profesor se sale de ese defecto:
    excluye un elemento, lo recoloca, lo da por visto o marca que baja a las
    bibliotecas del alumnado.

    El motivo está medido y es el mismo que llevó a la creación perezosa en
    `my_library`: *Ukulele Aerobics* tiene 283 medios practicables. Copiarlos
    por adelantado para cada grupo que estudie el libro llena la tabla de
    material que nadie ha mirado todavía, y obliga a resincronizar cada vez que
    se edita la página del libro.
    """

    PENDIENTE = "pendiente"
    VISTO = "visto"
    REPETIR = "repetir"
    ESTADOS = [
        (PENDIENTE, "Pendiente"),
        (VISTO, "Visto — no volver a proponerlo"),
        (REPETIR, "Visto, pero repetirlo"),
    ]

    group_book = models.ForeignKey(
        GroupBook,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="Libro del grupo",
    )

    # Referencia genérica al medio: Image, Document, Embed…
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")

    source_page = models.ForeignKey(
        "wagtailcore.Page",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="group_book_items_from",
        verbose_name="Capítulo de origen",
    )

    # Posición dentro del libro PARA ESTE GRUPO. `None` significa "donde diga el
    # libro": así, reordenar unos pocos elementos no obliga a escribir una fila
    # por cada uno de los que no se han tocado.
    orden = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Orden en el grupo",
        help_text="Vacío = el orden del libro",
    )

    incluido = models.BooleanField(
        default=True,
        verbose_name="Incluido",
        help_text="Desmarcado: no se propone nunca a este grupo",
    )

    # Si baja a las bibliotecas personales del alumnado cuando se da por visto.
    #
    # Existe porque bañarlas con TODO lo visto en clase las convierte en un
    # vertedero: son unas 5.400 filas por grupo y curso, y la mitad son
    # ejercicios de un solo uso (dictado, sensorialidad) que nadie va a repasar
    # en casa. Lo lee la fase C; en la A solo se guarda.
    a_casa = models.BooleanField(
        default=False,
        verbose_name="Baja a las bibliotecas del alumnado",
    )

    # Si este elemento entra en el ESTUDIO del alumnado del grupo (fase 152).
    #
    # No es `incluido`: apagar aquí no lo saca de las clases. Es para lo que
    # se lee una vez y ya está —la teoría de un libro troceado—, que en clase
    # hace falta y en la cola de repasos estorba. Apagado, el objetivo que un
    # alumno se ponga sobre el libro se lo salta y la casita no lo baja. Es
    # el defecto del grupo: cada alumno puede encenderlo para sí.
    para_estudiar = models.BooleanField(
        default=True,
        verbose_name="Entra en el estudio del alumnado",
        help_text="Desmarcado: se ve en clase, pero no sale a repasar",
    )

    # Hasta dónde ha llegado ESTE grupo con ESTE elemento (fase 93): las claves
    # de la escalera del libro que ya se han trabajado. Vive aquí porque esta
    # ya es la fila de «lo que el grupo ha hecho con un elemento». Cuando
    # están todos, el elemento pasa a visto.
    peldanos = models.JSONField(
        default=list,
        blank=True,
        verbose_name="Peldaños trabajados",
    )

    estado = models.CharField(
        max_length=12,
        choices=ESTADOS,
        default=PENDIENTE,
        verbose_name="Estado",
    )
    visto_en = models.ForeignKey(
        "clases.ClassSession",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="items_marcados",
        verbose_name="Visto en la sesión",
    )
    notes = models.TextField(blank=True, verbose_name="Notas")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["group_book", "orden"]
        unique_together = ["group_book", "content_type", "object_id"]
        verbose_name = "Elemento de libro del grupo"
        verbose_name_plural = "Elementos de libros del grupo"
        indexes = [
            models.Index(fields=["group_book", "estado"]),
            models.Index(fields=["content_type", "object_id"]),
        ]

    def __str__(self):
        return f"{self.group_book} · {self.content_type.model}#{self.object_id}"

    @property
    def propuesto(self):
        """Si el motor debe volver a ofrecer este elemento."""
        return self.incluido and self.estado != self.VISTO

    def siguiente_peldano(self):
        """La clave del siguiente peldaño que falta, o None sin escalera o al completar."""
        escalera = self.group_book.escalera
        return escalera.siguiente(self.peldanos) if escalera else None


class SessionNote(models.Model):
    """Una nota que el profesor toma DURANTE la clase, sin cerrarla.

    Antes el único sitio para apuntar algo de una clase era la reflexión, y
    solo aparecía al pulsar «Finalizar clase»: para entonces lo que había que
    apuntar de un alumno ya se había olvidado.

    **Por qué un modelo y no escribir directamente en `ClassSession`.** La
    sesión tiene un solo `reflection_audio`: tres notas de voz en una hora se
    pisarían. Aquí cada nota es una fila con su fichero, y `reflection` sigue
    siendo el texto consolidado que se lee al final (lo escribe
    `ClassSession.anadir_nota`). Cuando llegue la transcripción, rellenará la
    nota que toca, no un fichero suelto.
    """

    session = models.ForeignKey(
        ClassSession,
        on_delete=models.CASCADE,
        related_name="notas",
        verbose_name="Sesión",
    )
    PENDIENTE = "pendiente"
    TRANSCRITA = "transcrita"
    ERROR = "error"
    ESTADOS = [
        (PENDIENTE, "Transcribiendo"),
        (TRANSCRITA, "Transcrita"),
        (ERROR, "No se pudo transcribir"),
    ]

    estado = models.CharField(max_length=12, choices=ESTADOS, default=PENDIENTE)
    transcripcion = models.TextField(blank=True, verbose_name="Transcripción")
    # Debajo de `class_reflections/`, que nginx cierra con 404: estos audios
    # pueden nombrar a un alumno y solo salen por `class_session_note_audio`.
    audio = models.FileField(
        upload_to="class_reflections/notas/%Y/%m/",
        blank=True,
        null=True,
        verbose_name="Nota de voz",
    )
    # Qué había en pantalla. Nullable porque el elemento puede quitarse de la
    # sesión después; por eso el título se copia y no se lee del elemento.
    item = models.ForeignKey(
        "ClassSessionItem",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notas",
        verbose_name="Elemento en pantalla",
    )
    item_titulo = models.CharField(max_length=255, blank=True, verbose_name="Título del elemento")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Nota de clase"
        verbose_name_plural = "Notas de clase"

    def __str__(self):
        return f"Nota de {self.session} · {self.created_at:%H:%M}"

    def cabecera(self):
        """`[10:42 · Círculo de quintas]`: cuándo y sobre qué era la nota."""
        hora = timezone.localtime(self.created_at).strftime("%H:%M")
        return f"[{hora} · {self.item_titulo}]" if self.item_titulo else f"[{hora}]"

    def aceptar(self, texto):
        """Pasa el texto (ya corregido por el profesor) a la reflexión y borra
        la nota con su audio. Devuelve la línea añadida.

        La reflexión se relee de la base y se bloquea: el profesor puede estar
        aceptando desde dos pantallas, y la copia en memoria no sabe de lo que
        se aceptó en la otra. El fichero se borra al confirmar la transacción:
        si algo falla antes, el audio sigue ahí.
        """
        from django.db import transaction

        texto = (texto or "").strip()
        if not texto:
            raise ValueError("No se acepta una nota vacía; para quitarla, descártala.")
        linea = f"{self.cabecera()} {texto}"
        with transaction.atomic():
            sesion = ClassSession.objects.select_for_update().get(pk=self.session_id)
            actual = sesion.reflection or ""
            sesion.reflection = f"{actual.rstrip()}\n{linea}" if actual.strip() else linea
            sesion.save(update_fields=["reflection", "updated_at"])
            self._borrar()
        return linea

    def descartar(self):
        """Borra la nota y su audio sin tocar la reflexión."""
        from django.db import transaction

        with transaction.atomic():
            self._borrar()

    def _borrar(self):
        from django.db import transaction

        audio = self.audio
        nombre = audio.name if audio else ""
        self.delete()
        if nombre:
            almacen = audio.storage
            transaction.on_commit(lambda: almacen.delete(nombre))


# =============================================================================
# Plano de clase y pasar lista (fase 70)
# =============================================================================

AULAS = [
    ("referencia", "Su aula"),
    ("musica", "Aula de música"),
]


class PlanoDeClase(models.Model):
    """Dónde se sienta cada alumno de un grupo, en una de sus dos aulas.

    Dos planos por grupo y no uno: el mismo grupo se sienta distinto en su aula
    de referencia que cuando baja a la de música, y las mesas tampoco son las
    mismas. La disposición es un JSON (mesas, plazas, ocupantes y el punto de
    referencia) porque se lee y se escribe siempre entera: el editor la arrastra
    de una vez y la API la reescribe de una vez. La forma y sus reglas viven en
    `clases/plano.py`, que es lo único que debe escribirla.
    """

    group = models.ForeignKey(
        Group, on_delete=models.CASCADE, related_name="planos", verbose_name="Grupo"
    )
    aula = models.CharField(max_length=12, choices=AULAS, verbose_name="Aula")
    disposicion = models.JSONField(default=dict, blank=True, verbose_name="Disposición")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ["group", "aula"]
        verbose_name = "Plano de clase"
        verbose_name_plural = "Planos de clase"

    def __str__(self):
        return f"{self.group.name} · {self.get_aula_display()}"


class PlanoVersion(models.Model):
    """Cada guardado de un plano, con quién, desde dónde y por qué.

    Existe para que una recolocación hecha por la API nunca pase a ciegas: el
    profesor ve el motivo y la deshace restaurando la anterior, que es a su vez
    otra versión.
    """

    PANTALLA = "pantalla"
    API = "api"
    RESTAURAR = "restaurar"
    ORIGENES = [(PANTALLA, "Pantalla"), (API, "API"), (RESTAURAR, "Restaurada")]

    plano = models.ForeignKey(
        PlanoDeClase, on_delete=models.CASCADE, related_name="versiones"
    )
    disposicion = models.JSONField(default=dict)
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    origen = models.CharField(max_length=12, choices=ORIGENES, default=PANTALLA)
    motivo = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "Versión de plano"
        verbose_name_plural = "Versiones de plano"


class PaseDeLista(models.Model):
    """Si en esta sesión ya se pasó lista, y en qué aula.

    La sesión no lleva estos campos porque su tabla es heredada
    (`evaluations_classsession`) y porque «en qué aula estamos hoy» solo
    significa algo para quien pasa lista.
    """

    session = models.OneToOneField(
        ClassSession, on_delete=models.CASCADE, related_name="pase_de_lista"
    )
    aula = models.CharField(max_length=12, choices=AULAS, default="referencia")
    pasada_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Pase de lista"
        verbose_name_plural = "Pases de lista"


MATERIALES = [
    ("ukelele", "Ukelele"),
    ("libreta", "Libreta"),
]


class Asistencia(models.Model):
    """Lo que el profesor ha marcado de un alumno en una sesión.

    Sin fila, el alumno estuvo y lo trajo todo: la lista se pasa marcando las
    excepciones, que es como se pasa en clase.
    """

    PRESENTE = "presente"
    FALTA = "falta"
    RETRASO = "retraso"
    ESTADOS = [(PRESENTE, "Presente"), (FALTA, "Falta"), (RETRASO, "Retraso")]

    session = models.ForeignKey(
        ClassSession, on_delete=models.CASCADE, related_name="asistencias"
    )
    alumno = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="asistencias"
    )
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PRESENTE)
    hora_llegada = models.TimeField(null=True, blank=True)
    sin_material = models.JSONField(default=list, blank=True)
    nota = models.TextField(blank=True)
    # La nota es del profesor. Solo sale en el informe del alumno si él la
    # marca (fase 102); las faltas, los retrasos y el material salen siempre.
    nota_en_informe = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ["session", "alumno"]
        verbose_name = "Asistencia"
        verbose_name_plural = "Asistencias"

    @property
    def vacia(self):
        return self.estado == self.PRESENTE and not self.sin_material and not self.nota.strip()


# =============================================================================
# La banda del grupo (fase 92)
# =============================================================================


class BandaDeGrupo(models.Model):
    """Quién toca qué puesto de la banda en cada turno del curso, para un grupo.

    El plan entero es un JSON, como el plano de clase: se lee y se escribe de
    una vez y lo escribe solo `clases/banda.py`, que lo valida entero y deja
    versión en cada guardado. Su forma::

        {"turnos": [
            {"plazas": ["bateria", "ukebajo", ...],    # claves de banda.PUESTOS
             "alumnos": [12, null, ...],               # una casilla por plaza
             "fijadas": [0],                           # plazas puestas a mano
             "cancion": {"clave": "p345", "titulo": "Zombie"}},  # fase 122, opcional
        ]}

    **Desde la fase 122 la banda va por canciones.** Cada turno es de una
    canción y la B enseña el turno de la canción que está en pantalla. Ya no
    hay «turno vigente»: `sesiones_por_turno`, `empieza`, `cuenta` y
    `ajuste` se quedan en la base sin uso. Lo que se tocó contando sesiones,
    antes del cambio, lo guarda `turnos_previos`.
    """

    ROTACION = "rotacion"
    INTERCAMBIO = "intercambio"
    MODOS = [
        (ROTACION, "Rotación: entran y salen de la banda"),
        (INTERCAMBIO, "Intercambio: nadie sale, se cambian el puesto de dos en dos"),
    ]
    CUENTA_MUSICA = "musica"
    CUENTA_TODAS = "todas"
    CUENTAS = [
        (CUENTA_MUSICA, "Solo las sesiones en el aula de música"),
        (CUENTA_TODAS, "Todas las sesiones cerradas"),
    ]

    group = models.OneToOneField(
        Group, on_delete=models.CASCADE, related_name="banda", verbose_name="Grupo"
    )
    modo = models.CharField(max_length=12, choices=MODOS, default=ROTACION)
    puestos = models.JSONField(default=list, blank=True, verbose_name="Plazas de los turnos que vienen")
    sesiones_por_turno = models.PositiveSmallIntegerField(default=2)
    turnos = models.PositiveSmallIntegerField(default=16, verbose_name="Turnos del curso")
    empieza = models.DateField(verbose_name="Cuenta sesiones desde")
    cuenta = models.CharField(max_length=8, choices=CUENTAS, default=CUENTA_MUSICA)
    ajuste = models.SmallIntegerField(
        default=0, help_text="Sesiones sumadas o restadas a mano al recuento"
    )
    plan = models.JSONField(default=dict, blank=True)
    # Fase 122: los turnos que ya se habían tocado cuando la banda pasó a ir por
    # canciones (los primeros N). Generar no los mueve.
    turnos_previos = models.PositiveSmallIntegerField(
        default=0, verbose_name="Turnos tocados antes de ir por canciones"
    )
    # Fase 98: en qué anillo está cada alumno. Sin entrada, rota sin vetos.
    #   {"<id>": {"anillo": "rota" | "fijo" | "fuera",
    #             "puestos": ["electrica", "espanola"],   # fijo: por orden de preferencia
    #             "no": ["voz"],                           # vetos (antes, `bloqueos`)
    #             "resto": "ukelele" | "xilofono"}}        # fase 117: qué toca sin puesto
    alumnos = models.JSONField(
        default=dict,
        blank=True,
        help_text="Anillo de cada alumno (rota, fijo en unos puestos, o fuera) y sus vetos",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Banda de un grupo"
        verbose_name_plural = "Bandas de grupo"

    def __str__(self):
        return f"Banda de {self.group.name}"


class BandaVersion(models.Model):
    """Cada guardado del plan de una banda, con quién, desde dónde y por qué.

    Como `PlanoVersion`: generar el curso reescribe muchos turnos de golpe, y
    esto es lo que lo deja deshacer.
    """

    GENERAR = "generar"
    CASILLA = "casilla"
    CONFIGURAR = "configurar"
    RESTAURAR = "restaurar"
    ORIGENES = [
        (GENERAR, "Generada"),
        (CASILLA, "Cambio a mano"),
        (CONFIGURAR, "Configuración"),
        (RESTAURAR, "Restaurada"),
    ]

    banda = models.ForeignKey(BandaDeGrupo, on_delete=models.CASCADE, related_name="versiones")
    plan = models.JSONField(default=dict)
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    origen = models.CharField(max_length=12, choices=ORIGENES, default=CASILLA)
    motivo = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "Versión de banda"
        verbose_name_plural = "Versiones de banda"


class RepartoDeCancion(models.Model):
    """Qué hacen en UNA canción los que no tienen puesto en la banda (fase 117).

    Solo las excepciones: `{"<alumno>": "ukelele" | "xilofono" | "coros"}`. Quien
    no está aquí toca lo que prefiere (`BandaDeGrupo.alumnos[id]["resto"]`). No
    depende del turno: quien ese turno tiene puesto, sencillamente no se mira.
    Lo escribe solo `clases/banda.py`.

    `clave` es la canción: `p<id>` para la página de origen del elemento (así la
    partitura, la letra y el vídeo de una canción comparten reparto) o
    `m<tipo>-<id>` para un medio suelto sin página.
    """

    banda = models.ForeignKey(BandaDeGrupo, on_delete=models.CASCADE, related_name="repartos")
    clave = models.CharField(max_length=40)
    titulo = models.CharField(max_length=255, blank=True)
    reparto = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ["banda", "clave"]
        verbose_name = "Reparto de una canción"
        verbose_name_plural = "Repartos de canciones"

    def __str__(self):
        return f"{self.titulo or self.clave} · {self.banda}"


class CambioDeHoy(models.Model):
    """Quién toca hoy una plaza en lugar de su titular.

    Sin fila, toca el titular: es el mismo idioma que `Asistencia`. No cuenta
    para el reparto del curso; es una excepción del día.
    """

    session = models.ForeignKey(
        ClassSession, on_delete=models.CASCADE, related_name="cambios_de_banda"
    )
    # Fase 122: una clase con dos canciones tiene dos bandas. Vacío en los
    # cambios de antes, que ya no se enseñan.
    turno = models.PositiveSmallIntegerField(null=True, blank=True)
    plaza = models.PositiveSmallIntegerField()
    alumno = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ["session", "turno", "plaza"]
        verbose_name = "Cambio de banda de un día"
        verbose_name_plural = "Cambios de banda de un día"
