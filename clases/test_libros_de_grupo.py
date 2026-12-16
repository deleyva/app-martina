"""Fase 28 — Libros que dan clase. Los falsadores de C124 a C129.

Las afirmaciones que importan son universales, no de ejemplo: C125 se comprueba
contando TODAS las filas de `GroupBookItem` y no mirando una, y C126 se
comprueba con dos grupos sobre el mismo libro, que es el único montaje capaz de
refutarla.

Los ayudantes de construcción de libros son los de `my_library.tests`, a
propósito: si el motor de grupos se probara contra libros de mentira, pasaría
los tests y fallaría con los libros reales.
"""

import pytest

from clases import libros_de_grupo
from clases.models import (
    ClassSession,
    ClassSessionItem,
    Group,
    GroupBook,
    GroupBookItem,
    Subject,
)
from my_library.tests import _libro_con_capitulos, _libro_por_referencia


# =============================================================================
# Montaje
# =============================================================================


def _grupo(nombre="1º ESO A"):
    asignatura, _ = Subject.objects.get_or_create(
        name="Música", defaults={"code": "MUS"}
    )
    return Group.objects.create(
        name=nombre, subject=asignatura, academic_year="2026-2027"
    )


def _asignar(grupo, libro, seccion="teoria", modo=GroupBook.SECUENCIAL):
    return GroupBook.objects.create(
        group=grupo, libro=libro, seccion=seccion, modo=modo
    )


def _sesion(grupo, profesor):
    from django.utils import timezone

    return ClassSession.objects.create(
        teacher=profesor,
        group=grupo,
        date=timezone.now().date(),
        title="Clase de prueba",
    )


@pytest.fixture
def profesor(django_user_model):
    return django_user_model.objects.create_user(
        email="profe@example.com", password="x", is_staff=True
    )


# =============================================================================
# C124 · Los dos tipos de libro valen
# =============================================================================


def test_libro_por_arbol_se_enumera(db):
    """C124. Un `LibroPage` con páginas hijas."""
    libro, _ = _libro_con_capitulos(
        "Método por árbol", "metodo-arbol", [("Capítulo 1", ["a1", "a2"])]
    )
    group_book = _asignar(_grupo(), libro)

    filas = libros_de_grupo.enumerar(group_book)

    assert [f["titulo"] for f in filas] == ["a1", "a2"]


def test_libro_por_referencia_se_enumera(db):
    """C124. Un `LibroDeEstudioPage` que apunta a páginas de otro sitio del árbol.

    Es el tipo que hace falta para las canciones: en Wagtail una página tiene un
    solo padre, así que agrupar por el árbol obligaría a que cada canción
    viviera en un único libro para siempre.
    """
    _indice, capitulos = _libro_con_capitulos(
        "Sueltas", "sueltas-ref", [("Hotel California", ["hc1", "hc2"])]
    )
    pagina = capitulos[0][0]
    libro = _libro_por_referencia("Canciones de 3º", "canciones-3", [pagina])
    group_book = _asignar(_grupo(), libro, seccion="cancion")

    filas = libros_de_grupo.enumerar(group_book)

    assert [f["titulo"] for f in filas] == ["hc1", "hc2"]


# =============================================================================
# C125 · Fila de excepción, no copia
# =============================================================================


def test_asignar_y_enumerar_no_crea_ni_una_fila(db):
    """C125. El invariante entero del diseño, y se comprueba contando TODAS.

    Si esto falla, el sistema ha vuelto a copiar el material por adelantado, que
    es exactamente lo que hace inviable un libro de 283 medios por cada grupo.
    """
    libro, _ = _libro_con_capitulos(
        "Grande", "grande", [("Cap 1", ["m1", "m2", "m3"]), ("Cap 2", ["m4", "m5"])]
    )
    group_book = _asignar(_grupo(), libro)

    filas = libros_de_grupo.enumerar(group_book)

    assert len(filas) == 5
    assert GroupBookItem.objects.count() == 0


def test_solo_nace_fila_al_tocar_algo(db):
    """C125. Y nace UNA, no una por elemento del libro."""
    libro, _ = _libro_con_capitulos("Libro", "libro-toque", [("Cap", ["m1", "m2", "m3"])])
    group_book = _asignar(_grupo(), libro)

    fila = libros_de_grupo.enumerar(group_book)[1]
    libros_de_grupo.excepcion(group_book, fila["objeto"], incluido=False)

    assert GroupBookItem.objects.count() == 1
    assert GroupBookItem.objects.get().incluido is False


# =============================================================================
# C126 · Lo que toca un grupo no toca a otro
# =============================================================================


def test_dos_grupos_sobre_el_mismo_libro_no_se_pisan(db):
    """C126. El único montaje capaz de refutar la afirmación.

    Un solo grupo pasaría el test aunque el estado estuviera guardado en el
    libro y fuera global, que es justo el fallo que se quiere descartar.
    """
    libro, _ = _libro_con_capitulos("Compartido", "compartido", [("Cap", ["m1", "m2"])])
    grupo_a, grupo_b = _grupo("1º ESO A"), _grupo("1º ESO B")
    gb_a, gb_b = _asignar(grupo_a, libro), _asignar(grupo_b, libro)

    # A excluye el primero.
    primero = libros_de_grupo.enumerar(gb_a)[0]
    libros_de_grupo.excepcion(gb_a, primero["objeto"], incluido=False)

    siguiente_a = libros_de_grupo.siguientes(gb_a)[0]
    siguiente_b = libros_de_grupo.siguientes(gb_b)[0]

    assert siguiente_a["titulo"] == "m2"
    assert siguiente_b["titulo"] == "m1"


def test_recolocar_solo_afecta_a_su_grupo(db):
    """C126. El orden también es del grupo, no del libro."""
    libro, _ = _libro_con_capitulos("Orden", "orden", [("Cap", ["m1", "m2", "m3"])])
    grupo_a, grupo_b = _grupo("2º ESO A"), _grupo("2º ESO B")
    gb_a, gb_b = _asignar(grupo_a, libro), _asignar(grupo_b, libro)

    claves = [(f["tipo"].pk, f["objeto"].pk) for f in libros_de_grupo.enumerar(gb_a)]
    claves.reverse()
    libros_de_grupo.recolocar(gb_a, claves)

    assert [f["titulo"] for f in libros_de_grupo.enumerar(gb_a)] == ["m3", "m2", "m1"]
    assert [f["titulo"] for f in libros_de_grupo.enumerar(gb_b)] == ["m1", "m2", "m3"]


# =============================================================================
# C127 · Preparar la sesión, en el orden de la clase
# =============================================================================


def test_preparar_respeta_el_orden_de_la_clase(db, profesor):
    """C127. El orden sale de la sección, no del orden en que se asignaron.

    Se asignan a propósito al revés del orden de la clase: si el sistema
    ordenara por fecha de asignación o alfabéticamente, este test lo caza.
    """
    grupo = _grupo()
    grupo.teachers.add(profesor)

    canciones, _ = _libro_con_capitulos("Canciones", "canciones", [("C", ["cancion1"])])
    teoria, _ = _libro_con_capitulos("Teoría", "teoria", [("T", ["teoria1"])])
    ritmo, _ = _libro_con_capitulos("Ritmo", "ritmo", [("R", ["ritmo1"])])

    _asignar(grupo, canciones, seccion="cancion", modo=GroupBook.EN_CURSO)
    _asignar(grupo, ritmo, seccion="ritmo_melodia")
    _asignar(grupo, teoria, seccion="teoria")

    sesion = _sesion(grupo, profesor)
    creados = libros_de_grupo.preparar_sesion(sesion)

    assert [i.seccion for i in creados] == ["teoria", "ritmo_melodia", "cancion"]
    assert [i.order for i in creados] == [0, 1, 2]


def test_el_calentamiento_va_antes_que_los_ordenamientos(profesor):
    """Fase 148: primero se calienta la voz y luego se cantan los ordenamientos.

    Los ordenamientos se asignan ANTES a propósito: con los dos en la misma
    sección mandaba la fecha de asignación, y salían delante.
    """
    grupo = _grupo()
    grupo.teachers.add(profesor)
    for titulo, seccion in [
        ("Ordenamientos", "sensorialidad"),
        ("Oido", "dictado"),
        ("Voz", "calentamiento"),
        ("Ukelele", "instrumento"),
        ("Lecturas", "ritmo_melodia"),
    ]:
        libro, _ = _libro_con_capitulos(titulo, titulo.lower(), [("C", [titulo.lower() + "1"])])
        _asignar(grupo, libro, seccion=seccion)

    assert [gb.libro.title for gb in libros_de_grupo.libros_activos(grupo)] == [
        "Lecturas", "Oido", "Voz", "Ordenamientos", "Ukelele",
    ]


def test_preparar_dos_veces_avanza_pero_nunca_repite(db, profesor):
    """C127. El invariante es que un elemento no entre dos veces en la clase.

    La segunda pulsación NO es una no-operación: ofrece el siguiente. Se decidió
    así al arreglar la vista previa, que antes enseñaba lo que ya estaba en la
    sesión y luego el botón no lo añadía —o sea, prometía un trabajo que no
    hacía. Ahora la previa descuenta lo puesto, y lo que enseña es lo que entra.
    """
    grupo = _grupo()
    grupo.teachers.add(profesor)
    libro, _ = _libro_con_capitulos("Libro", "libro-dup", [("Cap", ["m1", "m2"])])
    _asignar(grupo, libro)

    sesion = _sesion(grupo, profesor)
    primeros = libros_de_grupo.preparar_sesion(sesion)
    segundos = libros_de_grupo.preparar_sesion(sesion)

    assert [i.content_object.title for i in primeros] == ["m1"]
    assert [i.content_object.title for i in segundos] == ["m2"]

    # El invariante de verdad: ni un elemento repetido en la sesión.
    claves = [(i.content_type_id, i.object_id) for i in sesion.items.all()]
    assert len(claves) == len(set(claves)) == 2


def test_preparar_no_ofrece_lo_que_ya_esta_en_la_clase(db, profesor):
    """C127. Con el libro agotado, la tercera pulsación ya no añade nada."""
    grupo = _grupo()
    grupo.teachers.add(profesor)
    libro, _ = _libro_con_capitulos("Libro", "libro-fin", [("Cap", ["m1"])])
    _asignar(grupo, libro)

    sesion = _sesion(grupo, profesor)
    libros_de_grupo.preparar_sesion(sesion)

    assert libros_de_grupo.preparar_sesion(sesion) == []
    assert sesion.items.count() == 1


def test_la_vista_previa_dice_lo_mismo_que_la_preparacion(db, profesor):
    """C127. Si divergen, la vista previa miente y deja de servir para nada."""
    grupo = _grupo()
    grupo.teachers.add(profesor)
    libro, _ = _libro_con_capitulos("Libro", "libro-prev", [("Cap", ["m1", "m2"])])
    _asignar(grupo, libro)

    previa = libros_de_grupo.previsualizar_sesion(grupo)
    creados = libros_de_grupo.preparar_sesion(_sesion(grupo, profesor))

    assert [f["objeto"].pk for f in previa] == [i.object_id for i in creados]


def test_un_libro_inactivo_no_propone(db, profesor):
    """C127. Desactivar es cómo se para un libro sin perder su avance."""
    grupo = _grupo()
    grupo.teachers.add(profesor)
    libro, _ = _libro_con_capitulos("Libro", "libro-off", [("Cap", ["m1"])])
    group_book = _asignar(grupo, libro)
    group_book.activo = False
    group_book.save()

    assert libros_de_grupo.preparar_sesion(_sesion(grupo, profesor)) == []


# =============================================================================
# C128 · El modo «en curso» no se agota al marcar visto
# =============================================================================


def test_en_curso_sigue_proponiendo_despues_de_marcar_visto(db, profesor):
    """C128. La razón de que existan dos modos.

    Una canción se trabaja durante semanas: si marcar un elemento visto la
    sacara de la clase, o desaparecería en la segunda sesión o se dejaría de
    marcar nada por miedo, y entonces el motor no avanza.
    """
    grupo = _grupo()
    grupo.teachers.add(profesor)
    libro, _ = _libro_con_capitulos(
        "Canción", "cancion-larga", [("Estrofa", ["parte1", "parte2", "parte3"])]
    )
    _asignar(grupo, libro, seccion="cancion", modo=GroupBook.EN_CURSO)

    primera = _sesion(grupo, profesor)
    item = libros_de_grupo.preparar_sesion(primera)[0]
    libros_de_grupo.marcar_visto(item)

    segunda = libros_de_grupo.preparar_sesion(_sesion(grupo, profesor))

    assert len(segunda) == 1
    assert segunda[0].content_object.title == "parte2"


def test_marcar_visto_es_reversible(db, profesor):
    """C128. En clase se dan toques por error; sin vuelta atrás se deja de marcar."""
    grupo = _grupo()
    grupo.teachers.add(profesor)
    libro, _ = _libro_con_capitulos("Libro", "libro-undo", [("Cap", ["m1", "m2"])])
    group_book = _asignar(grupo, libro)

    item = libros_de_grupo.preparar_sesion(_sesion(grupo, profesor))[0]
    libros_de_grupo.marcar_visto(item)
    assert libros_de_grupo.siguientes(group_book)[0]["titulo"] == "m2"

    libros_de_grupo.marcar_visto(item, visto=False)
    assert libros_de_grupo.siguientes(group_book)[0]["titulo"] == "m1"


# =============================================================================
# C129 · Los extras no ensucian los libros
# =============================================================================


def test_un_extra_no_mueve_la_progresion(db, profesor):
    """C129. «Poder añadir algún ítem extra a una clase sin ensuciar los libros»."""
    grupo = _grupo()
    grupo.teachers.add(profesor)
    libro, _ = _libro_con_capitulos("Libro", "libro-extra", [("Cap", ["m1", "m2"])])
    group_book = _asignar(grupo, libro)

    otro, capitulos = _libro_con_capitulos("Suelto", "suelto", [("Cap", ["extra1"])])
    imagen = capitulos[0][1][0]

    sesion = _sesion(grupo, profesor)
    from django.contrib.contenttypes.models import ContentType

    extra = ClassSessionItem.objects.create(
        session=sesion,
        content_type=ContentType.objects.get_for_model(imagen),
        object_id=imagen.pk,
        order=0,
    )
    libros_de_grupo.marcar_visto(extra)

    assert extra.group_book_id is None
    assert GroupBookItem.objects.count() == 0
    assert libros_de_grupo.siguientes(group_book)[0]["titulo"] == "m1"


# =============================================================================
# C137-C140 · El bañado a las bibliotecas del alumnado
# =============================================================================


def _matricular(grupo, django_user_model, cuantos=2):
    from clases.models import Enrollment

    alumnos = []
    for n in range(cuantos):
        alumno = django_user_model.objects.create_user(
            email=f"alumno{n}-{grupo.pk}@example.com", password="x"
        )
        Enrollment.objects.create(user=alumno, group=grupo, is_active=True)
        alumnos.append(alumno)
    return alumnos


def _montar_clase(grupo, profesor, a_casa):
    """Un libro de un elemento, puesto en una sesión, con `a_casa` a lo que se pida."""
    libro, _ = _libro_con_capitulos(
        f"Libro {a_casa}-{grupo.pk}", f"libro-casa-{a_casa}-{grupo.pk}", [("Cap", ["m1"])]
    )
    group_book = _asignar(grupo, libro, seccion="instrumento")
    fila = libros_de_grupo.enumerar(group_book)[0]
    libros_de_grupo.excepcion(
        group_book, fila["objeto"], capitulo=fila["capitulo"], a_casa=a_casa
    )
    sesion = _sesion(grupo, profesor)
    return group_book, libros_de_grupo.preparar_sesion(sesion)[0]


def test_lo_marcado_para_casa_baja_a_cada_alumno(db, profesor, django_user_model):
    """C137. Lo marcado para casa baja a cada alumno del grupo."""
    from my_library.models import LibraryItem

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    _, item = _montar_clase(grupo, profesor, a_casa=True)

    libros_de_grupo.marcar_visto(item)

    assert LibraryItem.objects.filter(user__in=alumnos).count() == 2


def test_lo_no_marcado_no_baja(db, profesor, django_user_model):
    """C137. Y es la mitad del argumento: sin esto, la biblioteca del alumnado se
    llena de dictados y ejercicios sensoriales de un solo uso."""
    from my_library.models import LibraryItem

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    _, item = _montar_clase(grupo, profesor, a_casa=False)

    libros_de_grupo.marcar_visto(item)

    assert LibraryItem.objects.filter(user__in=alumnos).count() == 0


def test_marcar_visto_dos_veces_no_duplica_en_la_biblioteca(db, profesor, django_user_model):
    """C138. La unicidad es (usuario, tipo, objeto), y aquí se comprueba que de
    verdad no duplica y no solo que no revienta: un elemento repetido saldría dos
    veces en la cola de estudio del alumno."""
    from my_library.models import LibraryItem

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    _, item = _montar_clase(grupo, profesor, a_casa=True)

    libros_de_grupo.marcar_visto(item)
    libros_de_grupo.bajar_a_las_bibliotecas(
        item, GroupBookItem.objects.get(a_casa=True)
    )

    assert LibraryItem.objects.filter(user__in=alumnos).count() == 2


def test_deshacer_retira_lo_intacto(db, profesor, django_user_model):
    """C139. Una casita mal puesta mete el elemento en treinta bibliotecas;
    quitarla justo después tiene que limpiarlo. (Desde el 2026-09-26 lo que
    manda a casa es la casita, así que es la casita lo que se deshace.)"""
    from my_library.models import LibraryItem

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    _, item = _montar_clase(grupo, profesor, a_casa=True)
    assert LibraryItem.objects.filter(user__in=alumnos).count() == 2

    libros_de_grupo.marcar_a_casa(item, False)

    assert LibraryItem.objects.filter(user__in=alumnos).count() == 0


def test_deshacer_respeta_lo_que_el_alumno_ya_practico(db, profesor, django_user_model):
    """C140. El límite del deshacer, y no es un detalle: `ReviewLog` cuelga del
    `LibraryItem` en cascada, así que llevarse uno ya practicado destruiría el
    historial de ese alumno. Se borra lo intacto y se respeta lo demás."""
    from my_library.models import LibraryItem, ReviewLog

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    _, item = _montar_clase(grupo, profesor, a_casa=True)

    # Un alumno lo practica; el otro no lo ha abierto.
    practicado = LibraryItem.objects.get(user=alumnos[0])
    ReviewLog.objects.create(user=alumnos[0], item=practicado)

    libros_de_grupo.marcar_a_casa(item, False)

    assert LibraryItem.objects.filter(user=alumnos[0]).count() == 1
    assert LibraryItem.objects.filter(user=alumnos[1]).count() == 0
    assert ReviewLog.objects.filter(item=practicado).exists()


def test_un_extra_suelto_nunca_baja(db, profesor, django_user_model):
    """C141. Sin libro no hay `a_casa`, así que un extra añadido a mano se ve en
    clase y no llega a ninguna biblioteca."""
    from django.contrib.contenttypes.models import ContentType
    from my_library.models import LibraryItem

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    _otro, capitulos = _libro_con_capitulos("Suelto", "suelto-casa", [("Cap", ["extra1"])])
    imagen = capitulos[0][1][0]

    sesion = _sesion(grupo, profesor)
    extra = ClassSessionItem.objects.create(
        session=sesion,
        content_type=ContentType.objects.get_for_model(imagen),
        object_id=imagen.pk,
        order=0,
    )
    libros_de_grupo.marcar_visto(extra)

    assert LibraryItem.objects.filter(user__in=alumnos).count() == 0


# =============================================================================
# C142 · El panel de avance
# =============================================================================


def test_el_panel_dice_que_toca_en_cada_grupo(db, profesor):
    """C142. La pregunta al preparar una clase no es cuánto llevas sino qué toca."""
    grupo = _grupo()
    grupo.teachers.add(profesor)
    libro, _ = _libro_con_capitulos("Método", "metodo-panel", [("Cap", ["m1", "m2"])])
    group_book = _asignar(grupo, libro, seccion="ritmo_melodia")

    fila = libros_de_grupo.enumerar(group_book)[0]
    libros_de_grupo.excepcion(
        group_book, fila["objeto"], capitulo=fila["capitulo"],
        estado=GroupBookItem.VISTO,
    )

    panel = libros_de_grupo.panel_de_progreso(profesor)

    assert len(panel) == 1
    libros = panel[0]["libros"]
    assert libros[0]["vistos"] == 1
    assert libros[0]["total"] == 2
    assert libros[0]["siguiente"]["titulo"] == "m2"


def test_el_panel_avisa_de_un_libro_terminado(db, profesor):
    """C142. Sin siguiente, el panel tiene que decirlo en vez de callarse."""
    grupo = _grupo()
    grupo.teachers.add(profesor)
    libro, _ = _libro_con_capitulos("Corto", "corto-panel", [("Cap", ["unico"])])
    group_book = _asignar(grupo, libro)

    fila = libros_de_grupo.enumerar(group_book)[0]
    libros_de_grupo.excepcion(
        group_book, fila["objeto"], capitulo=fila["capitulo"],
        estado=GroupBookItem.VISTO,
    )

    panel = libros_de_grupo.panel_de_progreso(profesor)

    assert panel[0]["libros"][0]["siguiente"] is None


# =============================================================================
# C143 · Marcar «a casa» en mitad de la clase
# =============================================================================


def test_marcar_a_casa_con_el_elemento_ya_visto_baja_en_ese_momento(
    db, profesor, django_user_model
):
    """C143. La razón de ser del botón en el visor.

    Sin esto, marcar la casita después de haberlo dado por visto no haría nada
    hasta desmarcar y volver a marcar el visto, que es justo la fricción que el
    botón existe para quitar.
    """
    from my_library.models import LibraryItem

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    _, item = _montar_clase(grupo, profesor, a_casa=False)

    libros_de_grupo.marcar_visto(item)
    assert LibraryItem.objects.filter(user__in=alumnos).count() == 0

    libros_de_grupo.marcar_a_casa(item, True)

    assert LibraryItem.objects.filter(user__in=alumnos).count() == 2


def test_desmarcar_a_casa_con_el_elemento_ya_visto_lo_retira(
    db, profesor, django_user_model
):
    """C143. Y en el otro sentido, que es donde estaba el defecto: al desmarcar,
    `a_casa` ya vale False, así que si la retirada se lo preguntara al modelo no
    retiraría nunca nada."""
    from my_library.models import LibraryItem

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    _, item = _montar_clase(grupo, profesor, a_casa=True)

    libros_de_grupo.marcar_visto(item)
    assert LibraryItem.objects.filter(user__in=alumnos).count() == 2

    libros_de_grupo.marcar_a_casa(item, False)

    assert LibraryItem.objects.filter(user__in=alumnos).count() == 0


def test_marcar_a_casa_en_clase_baja_ya_sin_esperar_al_visto(db, profesor, django_user_model):
    """C276. «Vemos una partitura en clase, no la he marcado como vista, pero
    quiero que empiece a estudiársela en casa» (Jesús, 2026-09-26). Antes la
    casita sola no mandaba nada hasta darlo por visto."""
    from my_library.models import LibraryItem

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    _, item = _montar_clase(grupo, profesor, a_casa=False)

    libros_de_grupo.marcar_a_casa(item, True)

    assert LibraryItem.objects.filter(user__in=alumnos).count() == 2
    assert not item.visto


def test_poner_en_clase_algo_con_casita_lo_baja_ya(db, profesor, django_user_model):
    """C276. La otra mitad de la regla: marcado en el libro y luego puesto en
    una clase. `_montar_clase` marca la casita ANTES de preparar la sesión."""
    from my_library.models import LibraryItem

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    _montar_clase(grupo, profesor, a_casa=True)

    assert LibraryItem.objects.filter(user__in=alumnos).count() == 2


def test_quitar_el_visto_no_retira_lo_que_tiene_casita(db, profesor, django_user_model):
    """C276. La casita ya no depende del visto: quitar el visto no se lo lleva."""
    from my_library.models import LibraryItem

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    _, item = _montar_clase(grupo, profesor, a_casa=True)

    libros_de_grupo.marcar_visto(item)
    libros_de_grupo.marcar_visto(item, visto=False)

    assert LibraryItem.objects.filter(user__in=alumnos).count() == 2


def test_casita_desde_el_libro_baja_solo_si_ya_esta_en_una_clase(db, profesor, django_user_model):
    """C276. Fuera de clase (página del libro o preparar), la casita baja el
    elemento solo si ya está en alguna clase del grupo; si no, espera a que se
    ponga en una."""
    from my_library.models import LibraryItem

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumnos = _matricular(grupo, django_user_model)
    libro, _ = _libro_con_capitulos("Libro sync", f"libro-sync-{grupo.pk}", [("Cap", ["m1"])])
    group_book = _asignar(grupo, libro, seccion="instrumento")
    fila = libros_de_grupo.enumerar(group_book)[0]

    gbi, _ = libros_de_grupo.excepcion(group_book, fila["objeto"], capitulo=fila["capitulo"], a_casa=True)
    assert libros_de_grupo.sincronizar_a_casa(gbi) == 0
    assert LibraryItem.objects.filter(user__in=alumnos).count() == 0

    libros_de_grupo.preparar_sesion(_sesion(grupo, profesor))
    assert LibraryItem.objects.filter(user__in=alumnos).count() == 2

    gbi, _ = libros_de_grupo.excepcion(group_book, fila["objeto"], capitulo=fila["capitulo"], a_casa=False)
    libros_de_grupo.sincronizar_a_casa(gbi)
    assert LibraryItem.objects.filter(user__in=alumnos).count() == 0


def test_un_extra_suelto_no_admite_casita(db, profesor):
    """C143. Sin libro no hay dónde apuntar la decisión, y el visor lo dice en
    vez de fingir que se ha guardado."""
    from django.contrib.contenttypes.models import ContentType

    grupo = _grupo()
    grupo.teachers.add(profesor)
    _otro, capitulos = _libro_con_capitulos("Suelto", "suelto-casita", [("Cap", ["x1"])])
    imagen = capitulos[0][1][0]

    extra = ClassSessionItem.objects.create(
        session=_sesion(grupo, profesor),
        content_type=ContentType.objects.get_for_model(imagen),
        object_id=imagen.pk,
        order=0,
    )

    assert libros_de_grupo.marcar_a_casa(extra, True) is None
    assert GroupBookItem.objects.count() == 0


# =============================================================================
# C145 · Archivar grupos
# =============================================================================


def test_un_grupo_archivado_sale_del_dia_a_dia(db, profesor):
    """C145. Y se comprueba en las CUATRO puertas, no en una.

    El riesgo real de este cambio no es que el filtro esté mal, sino que se
    olvide en una de las pantallas y el grupo archivado siga asomando por ahí.
    """
    vivo = _grupo("1-G-BIL")
    viejo = _grupo("4AG")
    for g in (vivo, viejo):
        g.teachers.add(profesor)
    viejo.archivado = True
    viejo.save()

    from clases.models import Group

    activos = list(Group.del_profesor(profesor))
    assert activos == [vivo]

    # El panel de avance es la cuarta puerta y va por su propio camino.
    panel = libros_de_grupo.panel_de_progreso(profesor)
    assert [p["group"].name for p in panel] == ["1-G-BIL"]


def test_archivar_no_borra_nada(db, profesor):
    """C145. Ni sesiones, ni libros, ni el avance. Es lo que hace que archivar
    no dé miedo y no tenga que pedir confirmación."""
    grupo = _grupo()
    grupo.teachers.add(profesor)
    libro, _ = _libro_con_capitulos("Método", "metodo-arch", [("Cap", ["m1", "m2"])])
    group_book = _asignar(grupo, libro)
    sesion = _sesion(grupo, profesor)
    libros_de_grupo.preparar_sesion(sesion)

    grupo.archivado = True
    grupo.save()

    assert ClassSession.objects.filter(group=grupo).count() == 1
    assert sesion.items.count() == 1
    assert GroupBook.objects.filter(group=grupo).count() == 1
    # Y al volver, todo sigue donde estaba.
    grupo.archivado = False
    grupo.save()
    assert libros_de_grupo.panel_de_progreso(profesor)[0]["libros"][0]["group_book"] == group_book


def test_el_alumnado_tampoco_ve_un_grupo_archivado(db, profesor, django_user_model):
    """C145. Misma regla para ellos: un grupo de hace dos cursos no debe seguir
    apareciéndoles en la lista."""
    from clases.models import Group

    grupo = _grupo()
    grupo.teachers.add(profesor)
    alumno = _matricular(grupo, django_user_model, cuantos=1)[0]

    assert list(Group.matriculados_de(alumno)) == [grupo]

    grupo.archivado = True
    grupo.save()

    assert list(Group.matriculados_de(alumno)) == []
    assert list(Group.matriculados_de(alumno, incluir_archivados=True)) == [grupo]


def test_no_se_puede_crear_una_sesion_en_un_grupo_archivado(db, profesor, client):
    """C145. Esconderlo del selector no basta: un formulario guardado o un POST a
    mano crearía una clase en un curso cerrado que nadie volvería a ver."""
    from django.urls import reverse

    grupo = _grupo()
    grupo.teachers.add(profesor)
    grupo.archivado = True
    grupo.save()

    client.force_login(profesor)
    respuesta = client.post(
        reverse("clases:class_session_create"),
        {"group": grupo.pk, "date": "2026-09-09", "title": "No debería existir"},
    )

    assert respuesta.status_code == 302
    assert ClassSession.objects.filter(group=grupo).count() == 0


# =============================================================================
# C161 · Marcado en bloque
# =============================================================================


def _libro_de_dos_capitulos(grupo):
    libro, caps = _libro_con_capitulos(
        f"Lecturas {grupo.pk}", f"lecturas-{grupo.pk}",
        [("Cap 1", ["a1", "a2", "a3"]), ("Cap 2", ["b1", "b2"])],
    )
    return _asignar(grupo, libro, seccion="ritmo_melodia"), caps


def test_apagar_un_capitulo_no_toca_el_otro(db):
    """C161. Un 3.º que se salta el primer capítulo entero."""
    grupo = _grupo()
    gb, caps = _libro_de_dos_capitulos(grupo)

    cambiados = libros_de_grupo.marcar_en_bloque(gb, "capitulo_off", caps[0][0].pk)

    assert cambiados == 3
    encendidos = [f["titulo"] for f in libros_de_grupo.enumerar(gb)
                  if f["item"] is None or f["item"].incluido]
    assert encendidos == ["b1", "b2"]


def test_empezar_desde_aqui_apaga_lo_anterior_y_enciende_el_resto(db):
    """C161. El gesto que resuelve «este grupo arranca por la mitad», en un clic.

    No es solo apagar hacia atrás: también **enciende** lo que viene después, por
    si venía apagado de una decisión anterior. Si solo apagara, marcar el inicio
    dos veces dejaría el libro en un estado que depende del orden de los clics.
    """
    grupo = _grupo()
    gb, _caps = _libro_de_dos_capitulos(grupo)

    # Se apaga todo primero, para que «encender el resto» tenga algo que hacer.
    libros_de_grupo.marcar_en_bloque(gb, "todo_off")
    filas = libros_de_grupo.enumerar(gb)
    tercero = filas[2]

    libros_de_grupo.marcar_en_bloque(
        gb, "desde_aqui", (tercero["tipo"].pk, tercero["objeto"].pk)
    )

    encendidos = [f["titulo"] for f in libros_de_grupo.enumerar(gb)
                  if f["item"] is None or f["item"].incluido]
    assert encendidos == ["a3", "b1", "b2"]


def test_el_marcado_en_bloque_no_escribe_filas_de_mas(db):
    """C161. El invariante de la fase A sigue en pie: solo hay fila si hace falta.

    Apagar un capítulo de un libro recién asignado escribe las filas de ESE
    capítulo y ni una más. Si escribiera todas, un libro de 302 medios pasaría a
    302 filas por grupo en cuanto tocaras un capítulo.
    """
    grupo = _grupo()
    gb, caps = _libro_de_dos_capitulos(grupo)
    assert GroupBookItem.objects.count() == 0

    libros_de_grupo.marcar_en_bloque(gb, "capitulo_off", caps[0][0].pk)

    assert GroupBookItem.objects.count() == 3


def test_repetir_la_misma_accion_no_cambia_nada(db):
    """C161. El contador dice la verdad: la segunda vez no hay nada que cambiar."""
    grupo = _grupo()
    gb, caps = _libro_de_dos_capitulos(grupo)

    primera = libros_de_grupo.marcar_en_bloque(gb, "capitulo_off", caps[0][0].pk)
    segunda = libros_de_grupo.marcar_en_bloque(gb, "capitulo_off", caps[0][0].pk)

    assert primera == 3
    assert segunda == 0


def test_lo_apagado_en_bloque_no_se_propone(db):
    """C161. Y lo que importa de verdad: que el motor lo respete."""
    grupo = _grupo()
    gb, caps = _libro_de_dos_capitulos(grupo)

    libros_de_grupo.marcar_en_bloque(gb, "capitulo_off", caps[0][0].pk)

    assert libros_de_grupo.siguientes(gb)[0]["titulo"] == "b1"


# =============================================================================
# C175 · El momento y el modo se corrigen sin perder el avance
# =============================================================================
#
# La vista aceptaba `seccion` y `modo` desde el primer día, pero la pantalla no
# los ofrecía: una vez asignado un libro, la única forma de corregirlo era
# quitarlo y volverlo a asignar — y eso se lleva su avance por delante. Los
# tests van por HTTP porque el agujero estaba en la puerta, no en el modelo.


def _profesor_con_libro(django_user_model, seccion="teoria", modo=GroupBook.SECUENCIAL):
    profe = django_user_model.objects.create_user(
        email="corrige@example.com", password="x", is_staff=True
    )
    grupo = _grupo("3-C-BIL")
    grupo.teachers.add(profe)
    libro, _ = _libro_con_capitulos(
        "Lecturas rítmicas", "lecturas-corrige", [("Cap 1", ["m1", "m2", "m3"])]
    )
    return profe, _asignar(grupo, libro, seccion=seccion, modo=modo)


def test_cambiar_el_modo_por_http(db, client, django_user_model):
    profe, group_book = _profesor_con_libro(django_user_model)
    client.force_login(profe)

    from django.urls import reverse

    respuesta = client.post(
        reverse("clases:group_book_update", args=[group_book.pk]),
        {"modo": GroupBook.EN_CURSO},
    )

    group_book.refresh_from_db()
    assert respuesta.status_code == 302
    assert group_book.modo == GroupBook.EN_CURSO


def test_cambiar_la_seccion_por_http(db, client, django_user_model):
    profe, group_book = _profesor_con_libro(django_user_model, seccion="teoria")
    client.force_login(profe)

    from django.urls import reverse

    client.post(
        reverse("clases:group_book_update", args=[group_book.pk]),
        {"seccion": "cancion"},
    )

    group_book.refresh_from_db()
    assert group_book.seccion == "cancion"


def test_corregir_el_modo_no_se_lleva_el_avance(db, client, django_user_model):
    """El falsador de por qué esto no se arregla quitando y volviendo a asignar:
    quitar borra las filas de excepción, y con ellas lo que ya estaba visto."""
    profe, group_book = _profesor_con_libro(django_user_model)
    primera = libros_de_grupo.enumerar(group_book)[0]
    libros_de_grupo.excepcion(group_book, primera["objeto"], estado="visto")
    vistos_antes, total_antes = libros_de_grupo.progreso(group_book)
    assert vistos_antes == 1

    client.force_login(profe)
    from django.urls import reverse

    client.post(
        reverse("clases:group_book_update", args=[group_book.pk]),
        {"modo": GroupBook.EN_CURSO, "seccion": "cancion"},
    )

    group_book.refresh_from_db()
    assert (vistos_antes, total_antes) == libros_de_grupo.progreso(group_book)


def test_un_profesor_no_corrige_el_libro_de_otro(db, client, django_user_model):
    """Ensanchar lo que se puede editar ensancha lo que se puede editar *de
    otro*. Este es el falsador de que no."""
    _profe, group_book = _profesor_con_libro(django_user_model)
    intruso = django_user_model.objects.create_user(email="intruso@x.es", password="x")
    grupo_propio = _grupo("otro")
    grupo_propio.teachers.add(intruso)
    client.force_login(intruso)

    from django.urls import reverse

    respuesta = client.post(
        reverse("clases:group_book_update", args=[group_book.pk]),
        {"modo": GroupBook.EN_CURSO},
    )

    group_book.refresh_from_db()
    assert respuesta.status_code == 404
    assert group_book.modo == GroupBook.SECUENCIAL


# === Libros hechos de recortes asignados a un grupo ===


def test_un_libro_de_recortes_asignado_a_un_grupo_trae_su_material(db):
    """El fallo que se vio al asignar: la pantalla decia «este libro no tiene
    material practicable todavia» sobre un libro con dos capitulos.

    La causa es que `GroupBook.libro` es una FK a `wagtailcore.Page` y entrega
    una Page BASE, a la que preguntar por capacidad sale siempre que no. Se
    recargaba la fila desde la base para que el test parta del mismo objeto que
    tiene la vista, no del que uno crea a mano.
    """
    from django.core.files.uploadedfile import SimpleUploadedFile
    from wagtail.documents.models import Document
    from wagtail.models import Collection

    from musica.models import Recorte
    from my_library.tests import _libro_de_recortes

    if not Collection.objects.exists():
        Collection.add_root(name="Root")
    doc = Document.objects.create(
        title="Metodo", file=SimpleUploadedFile("m.pdf", b"%PDF-1.4 falso")
    )
    libro = _libro_de_recortes("Metodo de grupo", "metodo-grupo", [
        ("recorte", Recorte.objects.create(documento=doc, nombre="Uno", pagina_desde=1)),
        ("recorte", Recorte.objects.create(documento=doc, nombre="Dos", pagina_desde=2)),
    ])
    grupo = _grupo()
    group_book = _asignar(grupo, libro)
    group_book = GroupBook.objects.get(pk=group_book.pk)

    filas = libros_de_grupo.enumerar(group_book)

    assert [f["titulo"] for f in filas] == ["Uno", "Dos"]
    assert all(f["icono"] == "✂️" for f in filas)



# =============================================================================
# Fase 37 · Elegir a mano dentro de cada capítulo (C200-C204)
# =============================================================================


def _claves_de(group_book, titulos):
    """Las claves `(libro, tipo, objeto)` de unos elementos, por su título."""
    por_titulo = {f["titulo"]: f for f in libros_de_grupo.enumerar(group_book)}
    return [
        (group_book.pk, por_titulo[t]["tipo"].pk, por_titulo[t]["objeto"].pk)
        for t in titulos
    ]


def test_se_anade_exactamente_lo_elegido(db, profesor):
    """C200. Lo elegido entra, y lo no elegido se queda fuera.

    El falsador de la casilla por elemento: antes la casilla apagaba la sección
    entera, así que quitar una imagen se llevaba por delante su libro.
    """
    libro, _ = _libro_con_capitulos(
        "Armonía", "armonia", [("Capítulo 1", ["a1", "a2", "a3"])]
    )
    group_book = _asignar(_grupo(), libro)
    sesion = _sesion(group_book.group, profesor)

    libros_de_grupo.anadir_elementos(sesion, _claves_de(group_book, ["a1", "a3"]))

    assert [i.content_object.title for i in sesion.items.order_by("order")] == ["a1", "a3"]


def test_lo_elegido_a_mano_entra_con_su_libro_y_su_capitulo(db, profesor):
    """C202. Sin libro, capítulo y sección, dar por visto no avanzaría el libro."""
    libro, _ = _libro_con_capitulos("Ritmo", "ritmo", [("Capítulo 1", ["r1", "r2"])])
    group_book = _asignar(_grupo(), libro, seccion="ritmo")
    sesion = _sesion(group_book.group, profesor)

    (item,) = libros_de_grupo.anadir_elementos(sesion, _claves_de(group_book, ["r2"]))

    assert item.group_book == group_book
    assert item.seccion == "ritmo"
    assert item.source_page is not None
    assert item.source_page.title == "Capítulo 1"

    # Y la prueba de que sirve para lo que se pidió: darlo por visto avanza el
    # libro, igual que si hubiera entrado por la propuesta automática.
    libros_de_grupo.marcar_visto(item)
    fila = GroupBookItem.objects.get(group_book=group_book, object_id=item.object_id)
    assert fila.estado == GroupBookItem.VISTO


def test_elegir_a_mano_no_configura_el_libro(db, profesor):
    """Anti-claim. Añadir a una clase no es tocar el libro del grupo."""
    libro, _ = _libro_con_capitulos("Canciones", "canciones", [("Capítulo 1", ["c1", "c2"])])
    group_book = _asignar(_grupo(), libro, seccion="cancion")
    sesion = _sesion(group_book.group, profesor)

    libros_de_grupo.anadir_elementos(sesion, _claves_de(group_book, ["c2"]))

    assert GroupBookItem.objects.filter(group_book=group_book).count() == 0


def test_lo_ya_puesto_no_se_duplica(db, profesor):
    """C203. Ni dentro del mismo envío ni entre dos envíos seguidos."""
    libro, _ = _libro_con_capitulos("Teoría", "teoria", [("Capítulo 1", ["t1", "t2"])])
    group_book = _asignar(_grupo(), libro)
    sesion = _sesion(group_book.group, profesor)
    claves = _claves_de(group_book, ["t1"])

    libros_de_grupo.anadir_elementos(sesion, claves + claves)
    libros_de_grupo.anadir_elementos(sesion, claves)

    assert sesion.items.count() == 1


def test_un_libro_de_otro_grupo_se_ignora(db, profesor):
    """Las claves vienen de un formulario, y un formulario es del navegador."""
    libro, _ = _libro_con_capitulos("Ajeno", "ajeno", [("Capítulo 1", ["x1"])])
    ajeno = _asignar(_grupo("Otro grupo"), libro)
    mio = _asignar(_grupo("Mi grupo"), libro)
    sesion = _sesion(mio.group, profesor)

    libros_de_grupo.anadir_elementos(sesion, _claves_de(ajeno, ["x1"]))

    assert sesion.items.count() == 0


def test_lo_elegido_se_pone_detras_de_lo_que_ya_habia(db, profesor):
    """El orden del formulario es el orden de la clase."""
    libro, _ = _libro_con_capitulos("Orden", "orden", [("Capítulo 1", ["o1", "o2", "o3"])])
    group_book = _asignar(_grupo(), libro)
    sesion = _sesion(group_book.group, profesor)

    libros_de_grupo.anadir_elementos(sesion, _claves_de(group_book, ["o3"]))
    libros_de_grupo.anadir_elementos(sesion, _claves_de(group_book, ["o1"]))

    puestos = list(sesion.items.order_by("order"))
    assert [i.content_object.title for i in puestos] == ["o3", "o1"]
    assert puestos[0].order < puestos[1].order


def test_por_capitulos_agrupa_sin_perder_nada(db):
    """El desplegable se pinta de aquí: si pierde un elemento, no se puede elegir."""
    libro, _ = _libro_con_capitulos(
        "Dos capítulos",
        "dos-capitulos",
        [("Capítulo 1", ["a1", "a2"]), ("Capítulo 2", ["b1"])],
    )
    group_book = _asignar(_grupo(), libro)

    bloques = libros_de_grupo.por_capitulos(group_book)

    assert [b["capitulo"].title for b in bloques] == ["Capítulo 1", "Capítulo 2"]
    assert [len(b["filas"]) for b in bloques] == [2, 1]
    assert sum(len(b["filas"]) for b in bloques) == len(libros_de_grupo.enumerar(group_book))


# =============================================================================
# C277 · Copiar los libros de un grupo a otro
# =============================================================================


def test_copiar_libros_de_grupo_copia_configuracion_y_no_avance(db, profesor):
    """C277. Raúl recibe los libros de Carmen con sus secciones, modos y
    elementos elegidos, pero sin lo que Carmen ya ha visto."""
    from django.core.management import call_command

    origen, destino = _grupo("Carmen"), _grupo("Raúl")
    libro, _ = _libro_con_capitulos("Copia", f"copia-{origen.pk}", [("Cap", ["m1", "m2"])])
    otro, _ = _libro_con_capitulos("Ya", f"ya-{origen.pk}", [("Cap", ["x1"])])
    gb = _asignar(origen, libro, seccion="ritmo_melodia")
    gb.modo = GroupBook.EN_CURSO
    gb.save()
    _asignar(origen, otro, seccion="teoria")
    ya_destino = _asignar(destino, otro, seccion="canciones")
    f1, f2 = libros_de_grupo.enumerar(gb)[:2]
    libros_de_grupo.excepcion(gb, f1["objeto"], capitulo=f1["capitulo"], incluido=False)
    libros_de_grupo.excepcion(gb, f2["objeto"], capitulo=f2["capitulo"], a_casa=True,
                              estado=GroupBookItem.VISTO)

    call_command("copiar_libros_de_grupo", "--de", origen.pk, "--a", destino.pk)
    assert destino.books.count() == 1  # ensayo: no escribe

    call_command("copiar_libros_de_grupo", "--de", origen.pk, "--a", destino.pk, "--aplicar")
    copia = destino.books.get(libro=libro)
    assert (copia.seccion, copia.modo) == ("ritmo_melodia", GroupBook.EN_CURSO)
    filas = {f.object_id: f for f in copia.items.all()}
    assert filas[f1["objeto"].pk].incluido is False
    assert filas[f2["objeto"].pk].a_casa is True
    assert filas[f2["objeto"].pk].estado == GroupBookItem.PENDIENTE
    # El que ya tenía, intacto.
    ya_destino.refresh_from_db()
    assert ya_destino.seccion == "canciones"
    assert destino.books.count() == 2
