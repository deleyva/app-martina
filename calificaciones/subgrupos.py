"""Los subgrupos de un grupo mixto: en «3-FH», quién es de la F y quién de la H (fase 125).

La letra vive en la matrícula (`Enrollment.subgrupo`). Aquí está lo que la
rodea:

- **Las letras posibles salen del nombre del grupo.** «3-FH» → F y H,
  «3-EG-BIL» → E y G. Un grupo de una sola letra («1-G-BIL») no se parte.
- **La propuesta por foto.** Nadie en la app sabe de qué unidad viene cada
  alumno, pero las fotos de carné salen de los listados de secretaría, una
  unidad por página y en orden alfabético (3.º ESO: C→p3, E→p6, F→p7, G→p8,
  H→p9, leído en la base el 2026-11-30). Así que en un grupo con N letras
  cuyas fotos caen en exactamente N páginas, la página más baja es la primera
  letra. Si no cuadra, no se propone nada. **Es una propuesta**: la pantalla
  la enseña y solo se guarda con el «Guardar» del profesor.
"""

from __future__ import annotations

import re

from django.db import transaction

from clases.models import Enrollment

from .models import FotoAlumno

_PAGINA = re.compile(r"^(?P<pdf>.*), p\. (?P<pagina>\d+)$")
# Palabras que van en el nombre de un grupo y no son letras de unidades.
_NO_SON_UNIDADES = {"ESO", "BACH", "BIL", "FP", "PAI", "DIV", "DIVER", "PMAR"}


def letras_del_nombre(nombre: str) -> list[str]:
    """Las unidades que junta un grupo, leídas de su nombre: el bloque de letras tras el curso.

    «3-FH», «3º FH», «3º ESO FH» y «4-AC-BIL» valen; lo que viene después
    («BIL») no son unidades. Una sola letra no es un grupo mixto.
    """
    trozos = [t for t in re.split(r"[-\s]+", (nombre or "").strip()) if t]
    if not trozos or not re.fullmatch(r"\d+º?", trozos[0]):
        return []
    resto = [t for t in trozos[1:] if t != "ESO"]
    if not resto:
        return []
    bloque = resto[0]
    if not re.fullmatch(r"[A-Z]{2,4}", bloque) or bloque in _NO_SON_UNIDADES:
        return []
    letras = list(dict.fromkeys(bloque))
    return letras if len(letras) >= 2 else []


def _matriculas(group):
    return Enrollment.objects.filter(group=group, is_active=True)


def en_uso(group) -> list[str]:
    """Las letras que tiene puestas alguien del grupo, en orden."""
    return sorted(set(_matriculas(group).exclude(subgrupo="").values_list("subgrupo", flat=True)))


def posibles(group) -> list[str]:
    """Las letras que se pueden elegir: las del nombre y las que ya estén puestas."""
    return sorted(set(letras_del_nombre(group.name)) | set(en_uso(group)))


def propuesta_por_foto(group, alumnos) -> dict[int, str]:
    """`{alumno_id: letra}` según la página de su foto, o vacío si no cuadra."""
    letras = posibles(group)
    if len(letras) < 2:
        return {}
    paginas: dict[int, tuple[str, int]] = {}
    for foto in FotoAlumno.objects.filter(alumno__in=alumnos):
        m = _PAGINA.match(foto.origen or "")
        if m:
            paginas[foto.alumno_id] = (m.group("pdf"), int(m.group("pagina")))
    distintas = sorted(set(paginas.values()))
    if len(distintas) != len(letras):
        return {}
    letra_de = dict(zip(distintas, letras))
    return {alumno_id: letra_de[pagina] for alumno_id, pagina in paginas.items()}


@transaction.atomic
def guardar(group, asignaciones: dict[int, str]) -> int:
    """Pone la letra de cada alumno. `""` la quita. `ValueError` si alguna no es posible.

    Solo toca matrículas activas de ese grupo: un id de fuera se ignora, no
    se crea nada. Devuelve cuántas cambiaron.
    """
    validas = set(posibles(group))
    for letra in asignaciones.values():
        if letra and letra not in validas:
            raise ValueError(f"«{letra}» no es un subgrupo de {group.name}")
    cambiadas = 0
    for matricula in _matriculas(group).filter(user_id__in=list(asignaciones)).select_for_update():
        letra = asignaciones[matricula.user_id]
        if matricula.subgrupo != letra:
            matricula.subgrupo = letra
            matricula.save(update_fields=["subgrupo"])
            cambiadas += 1
    return cambiadas
