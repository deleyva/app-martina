"""Evaluar en clase (fase 62): de un elemento de la sesión a una nota del registro.

Un elemento de la sesión se marca evaluable con un instrumento. En clase, el
profesor elige a un alumno (o uno al azar entre los que aún no tienen nota en
ese instrumento), puntúa una rúbrica de 1 a 3 y la nota cae en la columna del
instrumento, la misma que se ve y se edita en el registro.

**Una nota por alumno e instrumento** (decisión de Jesús, 2026-10-04). Crear
una columna por ejercicio llenaría el registro de huecos, y con «celda vacía =
0» cada hueco es un cero.
"""

from __future__ import annotations

import random
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.db import transaction

from .models import LETRAS, Instrumento, Nota, Plan, alumnos_del_grupo
from .plantillas import ESCALA

# Los cortes de la media de la rúbrica (1 = no lo consigue, 2 = con errores,
# 3 = lo consigue). Elegidos por Jesús el 2026-10-04 frente a uno más exigente y
# a uno lineal. Se escriben como fracciones (numerador, denominador) porque se
# comparan sin dividir: `media >= 5/2` es `2 * suma >= 5 * n`, y así una media
# de 2,4999… por redondeo no cae nunca en el tramo equivocado.
#
# NT+ (2026-11-02) corta en 2,75, a medio camino entre el NT y el SB, como los
# demás cortes van de medio en medio. Con tres apartados no se alcanza (3·3·2 es
# 2,67 y sigue siendo NT, la tabla que acordó Jesús); con cuatro, 3·3·3·2 lo da.
# El profesor siempre puede pulsar NT+ por encima de la propuesta.
#
# SB+ (2026-11-24) no tiene corte: la rúbrica llega como mucho a SB, y el SB+
# lo pone el profesor pulsándolo.
CORTES = [
    ("SB", 3, 1),
    ("NT+", 11, 4),
    ("NT", 5, 2),
    ("BI", 2, 1),
    ("SU", 3, 2),
]


def letra_de_rubrica(puntos) -> str:
    """SB · NT+ · NT · BI · SU · IN a partir de los puntos (cada uno 1, 2 o 3)."""
    puntos = list(puntos)
    if not puntos or any(p not in (1, 2, 3) for p in puntos):
        raise ValueError("Cada apartado se puntúa con 1, 2 o 3")
    suma, n = sum(puntos), len(puntos)
    for letra, numerador, denominador in CORTES:
        if suma * denominador >= numerador * n:
            return letra
    return "IN"


def valor_de_letra(instrumento: Instrumento, letra: str) -> Decimal:
    """El número con el que entra la letra en el cálculo, en la escala del instrumento.

    Si el instrumento califica con lista de opciones y tiene esa letra, manda su
    valor: así la nota se guarda exactamente igual que si se hubiera tecleado en
    el registro. Si no (escala numérica, u opciones de otra escala), el valor de
    la escala del curso: SB+ 10 · SB 9,5 · NT+ 8,5 · NT 8 · BI 6,5 · SU 5,5 · IN 4.
    """
    if letra not in LETRAS:
        raise ValueError(f"«{letra}» no es una calificación")
    if instrumento.escala == Instrumento.ESCALA_OPCIONES:
        for opcion in instrumento.opciones_normalizadas():
            if opcion["etiqueta"].strip().upper() == letra:
                return opcion["valor"]
        # Una lista de opciones sin esa letra (la A·B·C·D de antes): meter el
        # número a escondidas dejaría en el registro una nota que su escala no
        # admite. Mejor decirlo.
        etiquetas = ", ".join(o["etiqueta"] for o in instrumento.opciones_normalizadas())
        raise ValueError(f"«{instrumento.nombre}» califica con {etiquetas}, no con {letra}")
    return Decimal(str(next(o["valor"] for o in ESCALA if o["etiqueta"] == letra)))


# Cuándo empieza de verdad cada evaluación, por curso (clave: el año en que
# empieza el curso). Las dice Jesús. La que falte sale del calendario: la 2ª el
# 1 de enero y la 3ª el 1 de abril.
INICIO_EVALUACIONES = {
    2026: {2: date(2026, 12, 1)},  # dicho por Jesús el 2026-12-16 (fase 149)
}


def inicio_de_evaluaciones(curso: int) -> dict[int, date]:
    """El primer día de la 2ª y de la 3ª evaluación del curso que empieza en `curso`."""
    return {
        2: date(curso + 1, 1, 1),
        3: date(curso + 1, 4, 1),
        **INICIO_EVALUACIONES.get(curso, {}),
    }


def trimestre_de(fecha) -> int:
    """La evaluación a la que pertenece una fecha, según `inicio_de_evaluaciones`.

    Decide dos cosas: qué plan sale ARRIBA al marcar un elemento como evaluable
    (los demás siguen a un toque, y la nota cae siempre en el plan del
    instrumento elegido, no en el de la fecha) y en qué evaluación cuentan las
    faltas, los retrasos y el material de una sesión (`asistencia.resumen`).

    Hasta la fase 149 iba solo por el calendario, y en diciembre, con la 2ª ya
    empezada, ofrecía la 1ª: en 3º FH salió todo el mundo «con nota».
    """
    inicio = inicio_de_evaluaciones(fecha.year if fecha.month >= 9 else fecha.year - 1)
    # Una sesión trae `date`; si llega un `datetime`, se compara su día.
    dia = date(fecha.year, fecha.month, fecha.day)
    if dia >= inicio[3]:
        return 3
    return 2 if dia >= inicio[2] else 1


def instrumentos_del_grupo(group, fecha=None) -> list[dict]:
    """Los instrumentos con los que se puede marcar un elemento de este grupo.

    `[{trimestre, plan, instrumentos, actual}]`. El plan del trimestre de
    `fecha` (la de la sesión) va primero y marcado como `actual`; el resto,
    por trimestre. Antes iba el trimestre más alto primero, y en octubre eso
    ofrecía arriba los instrumentos de la 2ª evaluación (visto en el navegador,
    2026-10-04): un toque descuidado metía la nota en otro trimestre.
    """
    actual = trimestre_de(fecha) if fecha else None
    planes = (
        Plan.objects.filter(groups=group)
        .order_by("trimestre", "pk")
        .prefetch_related("instrumentos")
    )
    salida = [
        {
            "trimestre": p.trimestre,
            "plan": p,
            "instrumentos": list(p.instrumentos.all()),
            "actual": p.trimestre == actual,
        }
        for p in planes
    ]
    return sorted(salida, key=lambda p: not p["actual"])


def instrumento_del_grupo(group, instrumento_id) -> Instrumento | None:
    """El instrumento si es de un plan de este grupo; si no, `None`."""
    try:
        pk = int(instrumento_id)
    except (TypeError, ValueError):
        return None
    return Instrumento.objects.filter(pk=pk, plan__groups=group).select_related("plan").first()


def situacion(group, instrumento: Instrumento) -> dict:
    """Lo que necesita el panel de evaluar: el alumnado con su nota en esa columna."""
    prueba = instrumento.prueba_para_evaluar()
    alumnos = list(alumnos_del_grupo(group))
    notas = prueba.notas_de(alumnos) if prueba else {}
    return {
        "prueba": prueba,
        "alumnos": [
            {
                "alumno": a,
                "nota": notas.get(a.pk) if notas.get(a.pk) and notas[a.pk].valor is not None else None,
            }
            for a in alumnos
        ],
    }


def sin_nota(group, instrumento: Instrumento) -> list:
    """El alumnado que aún no tiene nota en la columna del instrumento."""
    return [f["alumno"] for f in situacion(group, instrumento)["alumnos"] if f["nota"] is None]


def al_azar(group, instrumento: Instrumento, excluir=(), azar=random):
    """Un alumno sin nota, que no esté en `excluir`. `None` si no queda ninguno.

    `excluir` es para volver a tirar cuando sale alguien que no está en clase:
    se le salta sin ponerle nada.
    """
    excluir = {int(e) for e in excluir}
    candidatos = [a for a in sin_nota(group, instrumento) if a.pk not in excluir]
    return azar.choice(candidatos) if candidatos else None


@transaction.atomic
def evaluar(
    *,
    group,
    instrumento: Instrumento,
    alumno,
    user,
    puntos=None,
    letra: str | None = None,
    comentario: str = "",
    elemento=None,
) -> Nota:
    """Escribe la nota de `alumno` en la columna del instrumento.

    Con `puntos`, la letra propuesta sale de la rúbrica; `letra` la sustituye si
    viene (es la que el profesor deja al final). Sin rúbrica, `letra` es
    obligatoria. Evaluar otra vez al mismo alumno sustituye la nota, y el
    cambio queda en el historial de `Nota.poner`.
    """
    prueba = instrumento.prueba_para_evaluar()
    if prueba is None:
        raise ValueError("Este instrumento no tiene ninguna columna activa en el registro")
    if not alumnos_del_grupo(group).filter(pk=alumno.pk).exists():
        raise ValueError("Ese alumno no es de este grupo")

    apartados = list(instrumento.rubrica or [])
    detalle = {}
    if puntos:
        puntos = [int(p) for p in puntos]
        if apartados and len(puntos) != len(apartados):
            raise ValueError("Falta puntuar algún apartado de la rúbrica")
        propuesta = letra_de_rubrica(puntos)
        detalle = {"apartados": apartados, "puntos": puntos, "propuesta": propuesta}
        letra = letra or propuesta
    if not letra:
        raise ValueError("Falta la calificación")
    letra = letra.strip().upper()
    if elemento is not None:
        detalle["elemento"] = elemento.get_content_title()
        detalle["sesion"] = elemento.session_id
    detalle["letra"] = letra

    nota = Nota.poner(prueba, alumno, valor_de_letra(instrumento, letra), user, comentario=comentario.strip())
    Nota.objects.filter(pk=nota.pk).update(rubrica=detalle)
    nota.rubrica = detalle
    return nota


# Eran 3 hasta el 2026-11-28; Jesús pidió poder evaluar hasta 5 a la vez. El
# panel de la clase (`evaluar_panel.html`, `MAXIMO`) lleva el mismo número.
MAXIMO_POR_GRUPO = 5


COMENTARIO_MAXIMO = 2000


@transaction.atomic
def guardar_grabacion(
    *, group, instrumento: Instrumento, alumnos, fichero, tipo: str, user, grabacion=None, comentario: str = ""
) -> list:
    """Una grabación de un grupo de 1 a 5 alumnos, como evidencia de cada uno.

    **Foto y comentario (2026-11-28, petición de Jesús).** `tipo` puede ser
    también `foto`: la misma foto para todo el grupo, un solo fichero, que pasa
    por la fotocopia (`procesar_foto`) una vez. `comentario` es un texto común:
    queda como evidencia de texto de cada alumno, con la misma `grabacion`, al
    lado de la foto o la grabación. Con `tipo="texto"` no hay fichero: solo el
    comentario.

    Evaluar en grupo (fase 62·1): se graba UNA vez mientras leen los tres, y la
    grabación queda en la ficha de cada uno, en la columna del instrumento.

    **Una sola copia del fichero** (fase 62·2, petición de Jesús: «no quiero
    tres copias de lo mismo»). Se guarda una vez y las evidencias del grupo
    comparten `grabacion` y fichero. `Evidencia.delete()` solo borra el fichero
    con la última que lo usa, y `comprimir_video` comprime una vez para todas.

    `grabacion` (fase 109, C757) es la clave que pone el navegador al parar.
    La franja reintenta sola las subidas que fallan, y si se cortó la red
    después de guardar, el reintento traería la misma grabación otra vez: con
    la misma clave y el mismo profesor se devuelven las evidencias que ya había.
    """
    import uuid

    from django.core.files.base import ContentFile

    from . import ficheros
    from .models import Evidencia

    if grabacion is not None:
        previas = list(Evidencia.objects.filter(grabacion=grabacion).order_by("pk"))
        if previas and all(e.created_by_id == user.pk for e in previas):
            return previas
        if previas:
            # La clave ya es de otro: no se mezclan grabaciones de dos personas.
            grabacion = None

    alumnos = list(alumnos)
    if not 1 <= len(alumnos) <= MAXIMO_POR_GRUPO:
        raise ValueError(f"Se graba a entre 1 y {MAXIMO_POR_GRUPO} alumnos a la vez")
    if len({a.pk for a in alumnos}) != len(alumnos):
        raise ValueError("Hay un alumno repetido")
    del_grupo = set(alumnos_del_grupo(group).filter(pk__in=[a.pk for a in alumnos]).values_list("pk", flat=True))
    if len(del_grupo) != len(alumnos):
        raise ValueError("Algún alumno no es de este grupo")
    if tipo not in (Evidencia.AUDIO, Evidencia.VIDEO, Evidencia.FOTO, Evidencia.TEXTO):
        raise ValueError("Solo se guarda audio, vídeo, foto o un comentario")
    comentario = (comentario or "").strip()[:COMENTARIO_MAXIMO]
    solo_texto = tipo == Evidencia.TEXTO
    if solo_texto and not comentario:
        raise ValueError("Falta el comentario")
    if not solo_texto:
        if fichero is None:
            raise ValueError("Falta el archivo")
        clase = ficheros.clasificar(tipo, fichero.name)
        if clase is None:
            raise ValueError(f"Ese fichero no es de tipo «{tipo}»")
    prueba = instrumento.prueba_para_evaluar()
    if prueba is None:
        raise ValueError("Este instrumento no tiene ninguna columna activa en el registro")

    grupo_id = grabacion or uuid.uuid4()
    creadas = []
    if not solo_texto:
        fichero.seek(0)
        contenido = fichero.read()
        # Una grabación vacía (el navegador no llegó a capturar nada) no es una
        # evidencia: guardarla dejaba en la ficha un audio de 0 bytes que no suena
        # (visto en el navegador, 2026-10-04).
        if not contenido:
            raise ValueError("La grabación ha llegado vacía")
        nombre = Path(fichero.name).name[:255]
    for alumno in [] if solo_texto else alumnos:
        evidencia = Evidencia(
            prueba=prueba,
            alumno=alumno,
            tipo=clase,
            nombre_original=nombre,
            tamano=len(contenido),
            tipo_mime=ficheros.tipo_de_contenido(clase, nombre) or "",
            estado=Evidencia.PENDIENTE if clase in (Evidencia.VIDEO, Evidencia.FOTO) else Evidencia.LISTO,
            grabacion=grupo_id,
            created_by=user,
        )
        if not creadas:
            # El fichero se escribe una vez, con la primera evidencia...
            evidencia.archivo.save(nombre, ContentFile(contenido), save=False)
        else:
            # ...y las demás apuntan al mismo, sin copiarlo.
            evidencia.archivo.name = creadas[0].archivo.name
        evidencia.save()
        creadas.append(evidencia)

    if not solo_texto and clase == Evidencia.VIDEO:
        from .tasks import comprimir_video

        # Una compresión para todo el grupo, tras confirmar: la tarea lee las
        # filas desde otro proceso.
        transaction.on_commit(lambda pk=creadas[0].pk: comprimir_video(pk))
    elif not solo_texto and clase == Evidencia.FOTO:
        from .tasks import procesar_foto

        # Una fotocopia para todo el grupo. `robust`: si Redis no contesta, la
        # foto ya está guardada y se sirve tal cual; `rescatar_fotos` la reencola.
        transaction.on_commit(lambda pk=creadas[0].pk: procesar_foto(pk), robust=True)

    # El comentario común, como evidencia de texto de cada uno: sin fichero.
    if comentario:
        for alumno in alumnos:
            creadas.append(
                Evidencia.objects.create(
                    prueba=prueba,
                    alumno=alumno,
                    tipo=Evidencia.TEXTO,
                    texto=comentario,
                    grabacion=grupo_id,
                    created_by=user,
                )
            )
    return creadas
