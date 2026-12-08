"""API del plano de clase y de lo que pasa en las sesiones (fase 70).

Para que Illa recoloque al alumnado a partir de las notas que Jesús guarda en
su ordenador. Esas notas **no** pasan por aquí: el servidor solo sabe dónde se
sienta cada uno, la asistencia y lo que el propio profesor dejó en sus
sesiones (reflexión y notas de voz transcritas).

Clave en la cabecera `X-API-Key`. Solo se ven los grupos donde el dueño de la
clave es profesor (o todos, si es staff); el resto da 404, como en las
pantallas. Toda escritura pasa por `clases/plano.py`: misma validación que el
editor y una versión con motivo por cada cambio.
"""

from datetime import date

from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from ninja import Router
from ninja import Schema
from ninja.errors import HttpError

from api_keys.auth import DatabaseApiKey
from clases import plano as planos
from clases.models import AULAS
from clases.models import ClassSession
from clases.models import Group
from clases.models import PlanoVersion
from clases.models import SessionNote
from martina_bescos_app.users.permisos import grupo_del_profesor

router = Router(tags=["Clases"], auth=DatabaseApiKey())


class PlanoIn(Schema):
    disposicion: dict
    motivo: str


def _grupo(request, group_id):
    return grupo_del_profesor(request.user, group_id)


def _aula(aula):
    if aula not in planos.CLAVES_AULA:
        raise HttpError(404, f"Aula desconocida: {aula}. Valen: {', '.join(sorted(planos.CLAVES_AULA))}")
    return aula


def _plano_json(plano):
    return {
        "grupo": plano.group.name,
        "aula": plano.aula,
        "disposicion": plano.disposicion,
        "alumnado": planos.alumnado_json(plano.group),
        "sin_sitio": [u.pk for u in planos.sin_sitio(plano)],
        "versiones": planos.versiones_json(plano),
    }


def _sesiones(request, group, desde, hasta):
    """Solo las sesiones del dueño de la clave: reflexiones y notas son de quien da la clase."""
    qs = ClassSession.objects.filter(group=group, teacher=request.user).order_by("date", "pk")
    if desde:
        qs = qs.filter(date__gte=desde)
    if hasta:
        qs = qs.filter(date__lte=hasta)
    return qs


@router.get("/grupos")
def grupos(request):
    """Mis grupos sin archivar. Solo los míos aunque la clave sea de staff."""
    qs = Group.objects.filter(archivado=False, teachers=request.user)
    resultado = []
    for g in qs.order_by("name").distinct():
        con_plano = set(g.planos.exclude(disposicion={}).values_list("aula", flat=True))
        resultado.append({
            "id": g.pk,
            "nombre": g.name,
            "curso": g.academic_year,
            "alumnado": len(planos.alumnado(g)),
            "aulas": [{"clave": c, "nombre": n, "tiene_plano": c in con_plano} for c, n in AULAS],
        })
    return resultado


@router.get("/grupos/{group_id}/planos/{aula}")
def leer_plano(request, group_id: int, aula: str):
    return _plano_json(planos.plano_de(_grupo(request, group_id), _aula(aula)))


@router.put("/grupos/{group_id}/planos/{aula}")
def escribir_plano(request, group_id: int, aula: str, cuerpo: PlanoIn):
    """Reescribe el plano entero. El motivo es obligatorio: es lo que el profesor lee en el historial."""
    if not cuerpo.motivo.strip():
        raise HttpError(422, "Falta el motivo: es lo que verá el profesor en el historial")
    plano = planos.plano_de(_grupo(request, group_id), _aula(aula))
    try:
        planos.guardar(plano, cuerpo.disposicion, autor=request.user,
                       origen=PlanoVersion.API, motivo=cuerpo.motivo)
    except ValidationError as e:
        raise HttpError(422, " · ".join(e.messages)) from e
    return _plano_json(plano)


@router.post("/grupos/{group_id}/planos/{aula}/restaurar/{version_id}")
def restaurar_plano(request, group_id: int, aula: str, version_id: int):
    plano = planos.plano_de(_grupo(request, group_id), _aula(aula))
    version = get_object_or_404(PlanoVersion, pk=version_id, plano=plano)
    planos.restaurar(version, autor=request.user)
    plano.refresh_from_db()
    return _plano_json(plano)


@router.get("/grupos/{group_id}/asistencia")
def asistencia(request, group_id: int, desde: date | None = None, hasta: date | None = None):
    """Por sesión: aula, si se pasó lista y las marcas (solo las que hay: sin marca es presente)."""
    group = _grupo(request, group_id)
    resultado = []
    for s in _sesiones(request, group, desde, hasta).select_related("pase_de_lista").prefetch_related("asistencias__alumno"):
        pase = getattr(s, "pase_de_lista", None)
        resultado.append({
            "sesion": s.pk,
            "fecha": s.date.isoformat(),
            "titulo": s.title,
            "aula": pase.aula if pase else None,
            "lista_pasada": bool(pase and pase.pasada_at),
            "marcas": [
                {"alumno": a.alumno_id, "nombre": a.alumno.name or a.alumno.email, **planos.asistencia_json(a)}
                for a in s.asistencias.all()
            ],
        })
    return resultado


@router.get("/grupos/{group_id}/sesiones")
def sesiones(request, group_id: int, desde: date | None = None, hasta: date | None = None):
    """Lo que el profesor dejó dicho de cada clase: reflexión y notas de voz ya transcritas."""
    group = _grupo(request, group_id)
    resultado = []
    for s in _sesiones(request, group, desde, hasta).prefetch_related("notas"):
        resultado.append({
            "sesion": s.pk,
            "fecha": s.date.isoformat(),
            "titulo": s.title,
            "cerrada": s.closed_at is not None,
            "reflexion": s.reflection,
            "notas": [
                {"elemento": n.item_titulo, "transcripcion": n.transcripcion, "estado": n.estado}
                for n in s.notas.all()
                if n.transcripcion or n.estado != SessionNote.PENDIENTE
            ],
        })
    return resultado



# === Fase 140 — Montar clases desde fuera ===
#
# No hay un segundo camino para meter material en una clase: todo pasa por
# `libros_de_grupo.anadir_elementos`, el mismo que usa «Elegir del libro». Aquí
# solo se traduce JSON a esa llamada y se fija el orden.

# Lo que puede entrar suelto, sin libro. Es lo que el visor de la clase sabe
# pintar; un pase de preguntas no entra, porque nace dentro de su sesión.
TIPOS_DE_EXTRA = {
    "image", "document", "embed", "enlaceexterno", "recorte",
    "letraconacordes", "ejerciciodeficha", "recursopage",
}


class ElementoIn(Schema):
    clave: str
    nota: str = ""
    # Id del instrumento de calificación con el que se evalúa en clase (fase 62).
    evaluable: int | None = None


class ElementoCambios(Schema):
    nota: str | None = None
    # Id del instrumento; 0 lo deja como no evaluable.
    evaluable: int | None = None


class SesionIn(Schema):
    fecha: date
    titulo: str
    notas: str = ""
    elementos: list[ElementoIn | str] = []


class SesionCambios(Schema):
    fecha: date | None = None
    titulo: str | None = None
    notas: str | None = None


class ElementosIn(Schema):
    elementos: list[ElementoIn | str]


class OrdenIn(Schema):
    elementos: list[int]


def _estado(fila):
    item = fila["item"]
    if item is None:
        return "pendiente"
    return item.estado if item.incluido else "excluido"


def _fila_json(group_book, fila):
    capitulo, peldano = fila["capitulo"], fila.get("peldano")
    return {
        "clave": f"{group_book.pk}:{fila['tipo'].pk}:{fila['objeto'].pk}",
        "icono": fila["icono"],
        "titulo": fila["titulo"],
        "tipo": fila["tipo_legible"],
        "capitulo": getattr(capitulo, "title", None) if capitulo is not None else None,
        "capitulo_id": getattr(capitulo, "pk", None),
        "estado": _estado(fila),
        "peldano": (
            {"nombre": peldano["nombre"], "n": peldano["n"], "total": peldano["total"]}
            if peldano else None
        ),
        "en_clase": fila.get("en_clase") or {},
    }


def _filas(group_book, recuento):
    from clases import libros_de_grupo

    return libros_de_grupo.anotar_recuento(libros_de_grupo.enumerar(group_book), recuento)


def _pendiente(fila):
    return fila["item"] is None or fila["item"].propuesto


def _sesion(request, group, sesion_id, escribir=False):
    """La sesión, si es de este grupo y del dueño de la clave. Cerrada no se escribe."""
    session = get_object_or_404(ClassSession, pk=sesion_id, group=group, teacher=request.user)
    if escribir and session.is_closed:
        raise HttpError(409, "La sesión está cerrada: reábrela en la app antes de cambiarla")
    return session


def _sesion_json(session):
    from django.urls import reverse

    elementos = []
    for i in session.get_items_ordered().select_related("content_type", "source_page", "instrumento__plan"):
        if i.content_object is None:
            continue
        elementos.append({
            "id": i.pk,
            "orden": i.order,
            "clave": f"{i.group_book_id or 0}:{i.content_type_id}:{i.object_id}",
            "seccion": i.seccion,
            "icono": i.get_icon(),
            "titulo": i.get_content_title(),
            "tipo": i.get_content_type_name(),
            "capitulo": i.source_page.title if i.source_page_id else None,
            "peldano": i.peldano,
            "nota": i.notes,
            "evaluable": (
                {"id": i.instrumento_id, "nombre": i.instrumento.nombre, "trimestre": i.instrumento.plan.trimestre}
                if i.instrumento_id else None
            ),
            "visto": i.visto,
            "tratado": i.tratado,
        })
    return {
        "sesion": session.pk,
        "fecha": session.date.isoformat(),
        "titulo": session.title,
        "notas": session.notes,
        "cerrada": session.is_closed,
        "url": reverse("clases:class_session_view", args=[session.pk]),
        "elementos": elementos,
    }


def _clave(texto):
    try:
        libro, tipo, objeto = (int(x) for x in texto.split(":"))
    except ValueError as e:
        raise HttpError(422, f"Clave mal escrita: «{texto}». Es libro:tipo:objeto, con 0 de libro para un extra") from e
    return libro, tipo, objeto


def _extra(session, tipo_id, objeto_id):
    """Un elemento suelto, sin libro: entra en la clase y no mueve ningún libro."""
    from django.contrib.contenttypes.models import ContentType

    from clases.models import ClassSessionItem

    tipo = ContentType.objects.filter(pk=tipo_id).first()
    if tipo is None or tipo.model not in TIPOS_DE_EXTRA:
        return None
    objeto = tipo.model_class().objects.filter(pk=objeto_id).first()
    if objeto is None:
        return None
    # Un recurso o un ejercicio sabe de qué página sale; el resto va sin ella.
    pagina = objeto if tipo.model == "recursopage" else None
    for campo in ("source_page_id", "page_id", "ficha_id"):
        if pagina is None and getattr(objeto, campo, None):
            return ClassSessionItem.add_to_session(session, objeto, source_page_id=getattr(objeto, campo))
    return ClassSessionItem.add_to_session(session, objeto, source_page_id=getattr(pagina, "pk", None))


def _instrumento(group, instrumento_id):
    """El instrumento, si es de un plan de este grupo. Si no, 422: la nota caería en otro sitio."""
    from calificaciones import evaluar

    instrumento = evaluar.instrumento_del_grupo(group, instrumento_id)
    if instrumento is None:
        raise HttpError(422, f"El instrumento {instrumento_id} no es de un plan de este grupo")
    return instrumento


def _pedidos(group, elementos):
    """Los elementos pedidos, ya leídos: [(pedido, terna, instrumento)]. Lo mal escrito da 422 antes de crear nada."""
    pedidos = [ElementoIn(clave=e) if isinstance(e, str) else e for e in elementos]
    return [
        (p, _clave(p.clave), _instrumento(group, p.evaluable) if p.evaluable else None)
        for p in pedidos
    ]


def _anadir(session, leidos):
    """Mete los elementos pedidos y los deja, tras lo que ya hubiera, en el orden pedido.

    Devuelve las claves que no entraron, con el porqué.
    """
    from django.db import transaction

    from clases import libros_de_grupo

    pedidos = [p for p, _, _ in leidos]
    ternas = [t for _, t, _ in leidos]
    instrumentos = [i for _, _, i in leidos]
    antes = libros_de_grupo.ya_en_la_sesion(session)
    previos = list(session.get_items_ordered().values_list("pk", flat=True))

    with transaction.atomic():
        creados = {
            (i.content_type_id, i.object_id): i
            for i in libros_de_grupo.anadir_elementos(session, [t for t in ternas if t[0]])
        }
        for libro, tipo, objeto in ternas:
            if libro == 0 and (tipo, objeto) not in antes and (tipo, objeto) not in creados:
                item = _extra(session, tipo, objeto)
                if item is not None:
                    creados[(tipo, objeto)] = item

        orden, fuera = [], []
        for pedido, (_, tipo, objeto), instrumento in zip(pedidos, ternas, instrumentos):
            item = creados.get((tipo, objeto))
            if item is None:
                motivo = "ya estaba en la sesión" if (tipo, objeto) in antes else "no existe o no es de ese libro"
                fuera.append({"clave": pedido.clave, "motivo": motivo})
            elif item.pk not in orden:
                orden.append(item.pk)
                if pedido.nota.strip() or instrumento is not None:
                    item.notes = pedido.nota.strip()
                    item.instrumento = instrumento
                    item.save(update_fields=["notes", "instrumento"])
        session.reorder_items(previos + orden)
    return fuera


@router.get("/grupos/{group_id}/libros")
def libros(request, group_id: int, siguientes: int = 3):
    """Los libros vivos del grupo en el orden de la clase, con su avance y lo siguiente pendiente."""
    from clases import libros_de_grupo

    group = _grupo(request, group_id)
    recuento = libros_de_grupo.recuento_en_clase(group)
    resultado = []
    for gb in libros_de_grupo.libros_activos(group):
        filas = _filas(gb, recuento)
        pendientes = [f for f in filas if _pendiente(f)]
        resultado.append({
            "id": gb.pk,
            "libro": gb.libro.title,
            "seccion": gb.seccion,
            "modo": gb.modo,
            "escalera": gb.escalera.nombre if gb.escalera_id else None,
            "vistos": sum(1 for f in filas if _estado(f) == "visto"),
            "total": len(filas),
            "siguientes": [_fila_json(gb, f) for f in pendientes[:max(siguientes, 0)]],
        })
    return resultado


@router.get("/grupos/{group_id}/libros/{libro_id}/material")
def material(request, group_id: int, libro_id: int, pendientes: bool = False):
    """El libro entero como lo ve este grupo, en su orden. `pendientes=true` quita lo visto y lo excluido."""
    from clases import libros_de_grupo
    from clases.models import GroupBook

    group = _grupo(request, group_id)
    gb = get_object_or_404(GroupBook.objects.select_related("libro", "escalera"), pk=libro_id, group=group)
    filas = _filas(gb, libros_de_grupo.recuento_en_clase(group))
    if pendientes:
        filas = [f for f in filas if _pendiente(f)]
    return {"id": gb.pk, "libro": gb.libro.title, "seccion": gb.seccion,
            "elementos": [_fila_json(gb, f) for f in filas]}


@router.post("/grupos/{group_id}/sesiones")
def crear_sesion(request, group_id: int, cuerpo: SesionIn):
    """Crea la clase con sus elementos en el orden dado. Repetirla da 409 con la que ya existe."""
    group = _grupo(request, group_id)
    titulo = cuerpo.titulo.strip()
    if not titulo:
        raise HttpError(422, "Falta el título")
    if group.archivado:
        raise HttpError(409, f"«{group.name}» está archivado")
    repetida = ClassSession.objects.filter(
        group=group, teacher=request.user, date=cuerpo.fecha, title=titulo
    ).first()
    if repetida is not None:
        raise HttpError(409, f"Ya existe esa sesión: {repetida.pk}")
    # Se lee todo antes de crear nada: una clave mal escrita no deja una clase vacía.
    leidos = _pedidos(group, cuerpo.elementos)
    session = ClassSession.objects.create(
        teacher=request.user, group=group, date=cuerpo.fecha, title=titulo, notes=cuerpo.notas
    )
    fuera = _anadir(session, leidos)
    return {**_sesion_json(session), "no_anadidos": fuera}


@router.get("/grupos/{group_id}/sesiones/{sesion_id}")
def leer_sesion(request, group_id: int, sesion_id: int):
    """La clase con sus elementos en orden, y lo que pasó con cada uno."""
    return _sesion_json(_sesion(request, _grupo(request, group_id), sesion_id))


@router.patch("/grupos/{group_id}/sesiones/{sesion_id}")
def cambiar_sesion(request, group_id: int, sesion_id: int, cuerpo: SesionCambios):
    session = _sesion(request, _grupo(request, group_id), sesion_id, escribir=True)
    if cuerpo.titulo is not None:
        if not cuerpo.titulo.strip():
            raise HttpError(422, "El título no puede quedar vacío")
        session.title = cuerpo.titulo.strip()
    if cuerpo.fecha is not None:
        session.date = cuerpo.fecha
    if cuerpo.notas is not None:
        session.notes = cuerpo.notas
    session.save()
    return _sesion_json(session)


@router.post("/grupos/{group_id}/sesiones/{sesion_id}/elementos")
def anadir_a_la_sesion(request, group_id: int, sesion_id: int, cuerpo: ElementosIn):
    """Añade al final, en el orden dado. Lo que ya estaba no se repite."""
    group = _grupo(request, group_id)
    session = _sesion(request, group, sesion_id, escribir=True)
    fuera = _anadir(session, _pedidos(group, cuerpo.elementos))
    return {**_sesion_json(session), "no_anadidos": fuera}


@router.put("/grupos/{group_id}/sesiones/{sesion_id}/orden")
def ordenar_sesion(request, group_id: int, sesion_id: int, cuerpo: OrdenIn):
    """El orden de la clase, entero: los ids de todos sus elementos, sin faltar ni sobrar ninguno."""
    session = _sesion(request, _grupo(request, group_id), sesion_id, escribir=True)
    actuales = set(session.items.values_list("pk", flat=True))
    if len(cuerpo.elementos) != len(actuales) or set(cuerpo.elementos) != actuales:
        raise HttpError(422, "El orden tiene que llevar todos los elementos de la sesión, una vez cada uno")
    session.reorder_items(cuerpo.elementos)
    return _sesion_json(session)


@router.delete("/grupos/{group_id}/sesiones/{sesion_id}/elementos/{elemento_id}")
def quitar_de_la_sesion(request, group_id: int, sesion_id: int, elemento_id: int):
    """Quita un elemento que todavía no ha pasado por clase."""
    from clases.models import ClassSessionItem

    session = _sesion(request, _grupo(request, group_id), sesion_id, escribir=True)
    item = get_object_or_404(ClassSessionItem, pk=elemento_id, session=session)
    if item.visto or item.tratado is not None:
        raise HttpError(409, "Ese elemento ya está marcado en clase: quítalo desde la app si de verdad sobra")
    item.delete()
    return _sesion_json(session)


@router.patch("/grupos/{group_id}/sesiones/{sesion_id}/elementos/{elemento_id}")
def cambiar_elemento(request, group_id: int, sesion_id: int, elemento_id: int, cuerpo: ElementoCambios):
    """La nota del elemento y con qué instrumento se evalúa en clase (`evaluable: 0` lo quita)."""
    from clases.models import ClassSessionItem

    group = _grupo(request, group_id)
    session = _sesion(request, group, sesion_id, escribir=True)
    item = get_object_or_404(ClassSessionItem, pk=elemento_id, session=session)
    if cuerpo.nota is not None:
        item.notes = cuerpo.nota.strip()
    if cuerpo.evaluable is not None:
        item.instrumento = _instrumento(group, cuerpo.evaluable) if cuerpo.evaluable else None
    item.save(update_fields=["notes", "instrumento"])
    return _sesion_json(session)


@router.get("/grupos/{group_id}/instrumentos")
def instrumentos(request, group_id: int, fecha: date | None = None):
    """Los instrumentos de calificación del grupo, por plan; `actual` marca el trimestre de `fecha`."""
    from calificaciones import evaluar

    return [
        {
            "trimestre": p["trimestre"],
            "plan": p["plan"].nombre,
            "actual": p["actual"],
            "instrumentos": [
                {"id": i.pk, "nombre": i.nombre, "abreviatura": i.abreviatura} for i in p["instrumentos"]
            ],
        }
        for p in evaluar.instrumentos_del_grupo(_grupo(request, group_id), fecha)
    ]

