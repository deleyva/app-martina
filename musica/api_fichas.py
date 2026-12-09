"""API de las fichas (fase 144): lo mismo que la página, sin la página.

Todo lo que se hace en una ficha desde su página (crearla en un libro, añadir
un bloque en un hueco, editarlo, borrarlo, ordenar, el audio de un dictado,
regenerar un test) se hace también aquí, con la clave en `X-API-Key`.

- **Permiso:** el de Wagtail sobre la página, como en la página. Cada escritura
  guarda una revisión y la publica si el dueño de la clave puede publicar.
- **Lo que se lee es lo que se escribe:** un bloque es `{id, tipo, numero,
  valor}`; para añadir o editar se manda `{tipo, valor}` con el mismo `valor`.
  Editar es parcial: lo que no se manda se queda como estaba.
- **La validación es la de la página:** `valor` pasa por los mismos
  analizadores que los formularios (`musica/audicion.py`), y antes por la lista
  de campos de su tipo (`CAMPOS`), para que un campo mal escrito o de otro tipo
  dé 400 con el motivo y no un 500.
- **Las imágenes van por id**, subidas antes con `/api/cms/upload-image`.
"""

from typing import List
from typing import Optional

from django.shortcuts import get_object_or_404
from ninja import File
from ninja import Router
from ninja import Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile

from api_keys.auth import DatabaseApiKey
from musica import audicion as vistas
from musica.models import TIPOS_DE_ACOMPANAMIENTO
from musica.models import TIPOS_DE_EJERCICIO
from musica.models import DictadoPage
from musica.models import LibroPage
from musica.services import audicion
from musica.services import partituras
from musica.services import patrones
from musica.services import texto_de_ficha

router = Router(tags=["Fichas"], auth=DatabaseApiKey())

TIPOS = TIPOS_DE_EJERCICIO + TIPOS_DE_ACOMPANAMIENTO

# Los campos de `valor` que acepta cada tipo, con su tipo de dato. Son los de
# los formularios de la página; `audio` no está porque tiene su propia ruta.
CAMPOS = {
    "texto": {"texto": str},
    "imagen": {"imagen": int, "pie": str},
    "partitura": {"titulo": str, "instrumento": str, "tex": str, "tempo": int},
    "patron_piano": {
        "titulo": str, "progresion": str, "patron": str, "tonalidad": str, "tempo": int, "por_linea": int,
    },
    "patron_rasgueo": {"titulo": str, "progresion": str, "patron": str, "tonalidad": str, "tempo": int},
    "dictado_abc": {
        "titulo": str, "tipo": str, "abc": str, "tempo": int, "timbre": str,
        "repeticiones": int, "silencio": int, "cuenta_previa": bool,
    },
    "dictado_imagen": {"titulo": str, "imagen": int},
    # Un test audiométrico se genera: al crearlo se pide la distancia y cuántos;
    # después solo se le cambia el título (o se regenera).
    "audiometrico": {"titulo": str},
}
CAMPOS_AL_CREAR = {"audiometrico": {"titulo": str, "distancia": str, "cuantos": int}}
NOMBRE_DEL_DATO = {str: "texto", int: "un número entero", bool: "true o false"}
CON_AUDIO = ("dictado_abc", "dictado_imagen")


class FichaIn(Schema):
    titulo: str


class BloqueIn(Schema):
    tipo: str
    valor: dict = {}
    # `inicio`, el id del bloque tras el que va, o nada para ponerlo al final.
    despues_de: Optional[str] = None


class CambioIn(Schema):
    valor: dict


class OrdenIn(Schema):
    ids: List[str]


# --- Leer -----------------------------------------------------------------------


def _ficha(request, ficha_id, escribir=False):
    """La última versión de la ficha (borrador incluido), o 404/403/409."""
    ficha = get_object_or_404(DictadoPage, pk=ficha_id)
    if not vistas._puede_editar(ficha, request.user):
        raise HttpError(403, "No puedes editar esta ficha.")
    ficha = audicion.ficha_para_editar(ficha)
    if escribir and ficha.es_antigua:
        raise HttpError(
            409,
            "Es una ficha antigua, de audios y respuestas sueltos: se edita en el administrador.",
        )
    return ficha


def _ficha_json(request, ficha_id):
    pagina = DictadoPage.objects.get(pk=ficha_id)
    ficha = audicion.ficha_para_editar(pagina)
    crudos = ficha.content.raw_data
    bloques = []
    for (bloque, numero), crudo in zip(ficha.ejercicios(), crudos):
        bloques.append({"id": bloque.id, "tipo": bloque.block_type, "numero": numero, "valor": crudo["value"]})
    return {
        "id": pagina.pk,
        "titulo": ficha.title,
        "url": pagina.get_full_url(request),
        "libro": pagina.get_parent().pk,
        "publicada": pagina.live,
        "cambios_sin_publicar": pagina.has_unpublished_changes,
        "antigua": ficha.es_antigua,
        "bloques": bloques,
    }


@router.get("/libros/{libro_id}/fichas")
def fichas_del_libro(request, libro_id: int):
    """Las fichas de un libro, en su orden, y si el dueño de la clave puede editarlas."""
    libro = get_object_or_404(LibroPage, pk=libro_id)
    salida = []
    for pagina in libro.get_children().type(DictadoPage).specific().order_by("path"):
        salida.append({
            "id": pagina.pk,
            "titulo": pagina.title,
            "publicada": pagina.live,
            "bloques": len(pagina.content.raw_data),
            "editable": vistas._puede_editar(pagina, request.user),
        })
    return salida


@router.get("/{ficha_id}")
def leer_ficha(request, ficha_id: int):
    _ficha(request, ficha_id)
    return _ficha_json(request, ficha_id)


# --- Crear una ficha --------------------------------------------------------------


@router.post("/libros/{libro_id}/fichas", response={201: dict})
def crear_ficha(request, libro_id: int, datos: FichaIn):
    libro = get_object_or_404(LibroPage, pk=libro_id)
    if not libro.permissions_for_user(request.user).can_add_subpage():
        raise HttpError(403, "No puedes añadir fichas a este libro.")
    try:
        ficha, _ = audicion.crear_ficha(libro, datos.titulo, request.user)
    except ValueError as e:
        raise HttpError(400, str(e)) from e
    return 201, _ficha_json(request, ficha.pk)


# --- Bloques ------------------------------------------------------------------------


def _es_del_dato(valor, esperado):
    if esperado is bool:
        return type(valor) is bool
    if esperado is int:
        return isinstance(valor, int) and type(valor) is not bool
    return isinstance(valor, esperado)


def _comprobar_campos(tipo, valor, al_crear):
    if tipo not in TIPOS:
        raise HttpError(400, f"No hay bloques de tipo «{tipo}». Valen: {', '.join(TIPOS)}.")
    campos = (CAMPOS_AL_CREAR.get(tipo) if al_crear else None) or CAMPOS[tipo]
    for campo, dato in valor.items():
        if campo not in campos:
            raise HttpError(400, f"«{campo}» no es un campo de {tipo}. Valen: {', '.join(campos)}.")
        if not _es_del_dato(dato, campos[campo]):
            raise HttpError(400, f"«{campo}» tiene que ser {NOMBRE_DEL_DATO[campos[campo]]}.")


def _imagen_existe(imagen_id):
    from wagtail.images import get_image_model

    if not get_image_model().objects.filter(pk=imagen_id).exists():
        raise ValueError(f"No hay ninguna imagen {imagen_id}: súbela antes con /api/cms/upload-image.")


def _valor(tipo, enviado, anterior=None):
    """El valor a guardar, con la validación de la página, o 400 con su motivo.

    `anterior` es el valor que ya tenía el bloque: lo que no se manda se queda.
    """
    datos = {**(anterior or {}), **enviado}
    try:
        if tipo == "texto":
            return {"texto": texto_de_ficha.para_guardar(datos.get("texto"))}
        if tipo == "imagen":
            if datos.get("imagen") is None:
                raise ValueError("Falta la imagen: súbela con /api/cms/upload-image y manda su id.")
            _imagen_existe(datos["imagen"])
            return {"imagen": datos["imagen"], "pie": (datos.get("pie") or "").strip()[:200]}
        if tipo == "dictado_imagen":
            if datos.get("imagen") is not None:
                _imagen_existe(datos["imagen"])
            return {
                "titulo": (datos.get("titulo") or "")[:120],
                "imagen": datos.get("imagen"),
                "audio": (anterior or {}).get("audio"),
            }
        if tipo in (patrones.PIANO, patrones.RASGUEO):
            return patrones.valor_de_patron(datos, anterior, tipo=tipo)
        if tipo == "partitura":
            return partituras.valor_de_partitura(datos, anterior)
        if tipo == "dictado_abc":
            if len(datos.get("abc") or "") > vistas.TAMANO_MAXIMO_ABC:
                raise ValueError("El ABC es demasiado largo.")
            # En la página la casilla nace marcada: sin decir nada, con cuenta
            # previa. `_valor_dictado` solo la lee si viene el ABC (es la casilla
            # de un formulario); aquí vale lo que se mande, venga o no el ABC.
            valor = vistas._valor_dictado(datos, anterior)
            valor["cuenta_previa"] = datos.get("cuenta_previa", True)
            return valor
        if tipo == "audiometrico":
            return {**anterior, "titulo": (datos.get("titulo") or "")[:120]}
    except ValueError as e:
        raise HttpError(400, str(e)) from e
    raise HttpError(400, f"No hay bloques de tipo «{tipo}».")


def _tests(valor):
    """Los tests audiométricos que pide `valor`: `distancia` y, si acaso, `cuantos`."""
    clave = valor.get("distancia")
    if not clave:
        validas = ", ".join(k for k, _, _ in audicion.DISTANCIAS)
        raise HttpError(400, f"Falta la distancia. Valen: {validas}.")
    try:
        cents, _ = audicion.distancia(clave)
    except ValueError as e:
        raise HttpError(400, str(e)) from e
    cuantos = max(1, min(valor.get("cuantos", 1), audicion.MAX_TESTS_DE_GOLPE))
    tests = [audicion.generar_audiometrico(cents) for _ in range(cuantos)]
    for test in tests:
        test["titulo"] = (valor.get("titulo") or "")[:120]
    return tests


def _bloque(ficha, bloque_id):
    """`(tipo, valor)` de un bloque de la ficha, o 404."""
    try:
        return audicion.tipo_de(ficha, bloque_id), audicion.valor_crudo(ficha, bloque_id)
    except audicion.EjercicioNoEncontrado as e:
        raise HttpError(404, "Ese bloque no está en la ficha.") from e


def _guardar_y_responder(request, ficha, ficha_id, **extra):
    publicada = audicion.guardar(ficha, request.user)
    return {**extra, "publicada": publicada, "ficha": _ficha_json(request, ficha_id)}


@router.post("/{ficha_id}/bloques", response={201: dict})
def anadir_bloque(request, ficha_id: int, datos: BloqueIn):
    """Añade un bloque (o varios tests audiométricos) en el hueco de `despues_de`."""
    ficha = _ficha(request, ficha_id, escribir=True)
    _comprobar_campos(datos.tipo, datos.valor, al_crear=True)
    if datos.tipo == "audiometrico":
        valores = _tests(datos.valor)
    else:
        valores = [_valor(datos.tipo, datos.valor)]
    try:
        nuevos = audicion.anadir(ficha, datos.tipo, *valores, despues_de=datos.despues_de or None)
    except audicion.EjercicioNoEncontrado as e:
        raise HttpError(404, "El bloque tras el que iba no está en la ficha.") from e
    return 201, _guardar_y_responder(request, ficha, ficha_id, nuevos=nuevos)


@router.patch("/{ficha_id}/bloques/{bloque_id}")
def editar_bloque(request, ficha_id: int, bloque_id: str, datos: CambioIn):
    ficha = _ficha(request, ficha_id, escribir=True)
    tipo, anterior = _bloque(ficha, bloque_id)
    _comprobar_campos(tipo, datos.valor, al_crear=False)
    audicion.reemplazar(ficha, bloque_id, _valor(tipo, datos.valor, anterior))
    return _guardar_y_responder(request, ficha, ficha_id)


@router.delete("/{ficha_id}/bloques/{bloque_id}")
def borrar_bloque(request, ficha_id: int, bloque_id: str):
    ficha = _ficha(request, ficha_id, escribir=True)
    _bloque(ficha, bloque_id)
    audicion.borrar(ficha, bloque_id)
    return _guardar_y_responder(request, ficha, ficha_id)


@router.put("/{ficha_id}/orden")
def ordenar(request, ficha_id: int, datos: OrdenIn):
    ficha = _ficha(request, ficha_id, escribir=True)
    try:
        audicion.ordenar(ficha, datos.ids)
    except audicion.OrdenNoValido as e:
        raise HttpError(400, str(e)) from e
    return _guardar_y_responder(request, ficha, ficha_id)


# --- Audio de un dictado y regenerar un test -----------------------------------------


def _bloque_de(ficha, bloque_id, tipos, que):
    tipo, valor = _bloque(ficha, bloque_id)
    if tipo not in tipos:
        raise HttpError(400, f"Ese bloque es de tipo {tipo}: {que} solo en {' o '.join(tipos)}.")
    return valor


@router.post("/{ficha_id}/bloques/{bloque_id}/audio")
def subir_audio(request, ficha_id: int, bloque_id: str, archivo: UploadedFile = File(...)):
    """El audio de un dictado, en multipart con el campo `archivo`."""
    ficha = _ficha(request, ficha_id, escribir=True)
    valor = _bloque_de(ficha, bloque_id, CON_AUDIO, "el audio va")
    if archivo.size > vistas.TAMANO_MAXIMO_AUDIO:
        raise HttpError(400, "El audio pasa de 20 MB.")
    if vistas._extension(archivo.name) not in vistas.EXTENSIONES_AUDIO:
        raise HttpError(400, "Ese fichero no es un audio que se pueda reproducir.")
    documento = vistas._documento_de_audio(archivo, "", request.user)
    valor["audio"] = documento.pk
    audicion.reemplazar(ficha, bloque_id, valor)
    return _guardar_y_responder(request, ficha, ficha_id, audio=documento.pk)


@router.delete("/{ficha_id}/bloques/{bloque_id}/audio")
def quitar_audio(request, ficha_id: int, bloque_id: str):
    """Quita el audio del dictado. El documento se queda en la colección, como en la página."""
    ficha = _ficha(request, ficha_id, escribir=True)
    valor = _bloque_de(ficha, bloque_id, CON_AUDIO, "el audio va")
    valor["audio"] = None
    audicion.reemplazar(ficha, bloque_id, valor)
    return _guardar_y_responder(request, ficha, ficha_id)


@router.post("/{ficha_id}/bloques/{bloque_id}/regenerar")
def regenerar(request, ficha_id: int, bloque_id: str):
    """Pares nuevos para un test audiométrico, con su distancia y su título."""
    ficha = _ficha(request, ficha_id, escribir=True)
    _bloque_de(ficha, bloque_id, ("audiometrico",), "regenerar vale")
    audicion.regenerar(ficha, bloque_id)
    return _guardar_y_responder(request, ficha, ficha_id)
