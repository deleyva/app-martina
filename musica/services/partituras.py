"""Partituras de las fichas (fase 134): un riff, un arpegio o un acompañamiento escrito nota a nota.

Un patrón del catálogo (`patrones.py`) es un molde que se aplica a cualquier
progresión. Esto es lo contrario: música concreta de una canción concreta, que
no se transporta ni se deduce de nada. Se escribe en alphaTex, el formato de
texto de alphaTab (el visor de Guitar Pro que la app ya lleva), y el navegador
lo pinta: pentagrama y tablatura para el ukelele, dos pentagramas para el piano.

Por qué alphaTex y no ABC, que es lo que usan los dictados: abcjs calcula la
tablatura él solo y no admite la afinación del ukelele, con la cuarta cuerda
más aguda que la tercera («C string lower than G string», medido el
2026-12-04). En alphaTex cada nota del ukelele dice su traste y su cuerda.

Quien escribe pone solo las notas; la cabecera (tempo, instrumento, afinación)
la pone `tex_completo`. Si el texto trae su propia cabecera, se respeta.
"""

UKELELE, PIANO = "ukelele", "piano"
INSTRUMENTOS = ((UKELELE, "Ukelele (pentagrama y tablatura)"), (PIANO, "Piano (dos pentagramas)"))
NOMBRES = {UKELELE: "Partitura de ukelele", PIANO: "Partitura de piano"}
ICONOS = {UKELELE: "🎸", PIANO: "🎹"}

TAMANO_MAXIMO = 8000
TEMPO_MINIMO, TEMPO_MAXIMO, TEMPO_POR_DEFECTO = 40, 200, 80

# Con qué empieza una partitura recién añadida: algo que ya se ve y suena, y
# que enseña la sintaxis. Ukelele: `traste.cuerda`, la cuerda 1 es la más aguda (la).
EJEMPLOS = {
    UKELELE: ":8 0.3 0.2 0.4 3.1 0.4 0.2 0.3 0.2 |\n(0.1 0.2 0.3 0.4).1",
    PIANO: "\\staff{score} \\clef G2\n:4 (C4 E4 G4) (C4 E4 G4) (C4 E4 G4) (C4 E4 G4) |\n\\staff{score} \\clef F4\nC3.2 G3.2 |",
}

# El General MIDI de cada uno (24 es la guitarra de nailon: alphaTab no trae ukelele).
# `\displaytranspose 0`: la guitarra se escribe una octava por encima de como
# suena y alphaTab lo aplica por el instrumento; el ukelele se escribe como suena.
# Sin eso, la cuerda de sol al aire salía encima del pentagrama (2026-12-04).
_CABECERAS = {
    UKELELE: "\\instrument 24 \\tuning A4 E4 C4 G4 \\displaytranspose 0",
    PIANO: "\\instrument piano",
}
_MARCAS_DE_CABECERA = ("\\tempo", "\\tuning", "\\instrument", "\\title")


class PartituraNoValida(ValueError):
    """Lo que se ha escrito no se puede guardar; el mensaje dice por qué."""


def _tempo(crudo, por_defecto):
    try:
        return max(TEMPO_MINIMO, min(TEMPO_MAXIMO, int(crudo)))
    except (TypeError, ValueError):
        return por_defecto


def valor_de_partitura(datos, anterior=None):
    """El valor de un bloque `partitura` a partir de un formulario.

    Sin `anterior` es una partitura nueva: sin texto, nace con el ejemplo de
    su instrumento. Al editar, un texto vacío no se guarda.
    """
    anterior = anterior or {}
    instrumento = (datos.get("instrumento") or anterior.get("instrumento") or UKELELE).strip()
    if instrumento not in NOMBRES:
        raise PartituraNoValida(f"No hay partituras de «{instrumento}»: solo de ukelele o de piano.")
    tex = (datos.get("tex") or "").replace("\r\n", "\n").strip()
    if not tex:
        if anterior:
            raise PartituraNoValida("La partitura está vacía.")
        tex = EJEMPLOS[instrumento]
    if len(tex) > TAMANO_MAXIMO:
        raise PartituraNoValida(f"La partitura pasa de {TAMANO_MAXIMO} caracteres.")
    return {
        "titulo": (datos.get("titulo", anterior.get("titulo", "")) or "").strip()[:120],
        "instrumento": instrumento,
        "tex": tex,
        "tempo": _tempo(datos.get("tempo"), _tempo(anterior.get("tempo"), TEMPO_POR_DEFECTO)),
    }


def trae_cabecera(tex):
    return any(marca in tex for marca in _MARCAS_DE_CABECERA)


def cabecera_de(valor):
    """La cabecera que pone el servidor, o "" si el texto trae la suya."""
    if trae_cabecera(valor.get("tex") or ""):
        return ""
    instrumento = valor.get("instrumento") if valor.get("instrumento") in _CABECERAS else UKELELE
    tempo = _tempo(valor.get("tempo"), TEMPO_POR_DEFECTO)
    return f"\\tempo {tempo} {_CABECERAS[instrumento]}"


def tex_completo(valor):
    """El alphaTex que se le da al navegador: cabecera más notas."""
    tex = (valor.get("tex") or "").strip()
    cabecera = cabecera_de(valor)
    return f"{cabecera}\n.\n{tex}" if cabecera else tex


def tempo_de(valor):
    """El tempo al que está escrita: el de su cabecera si la trae, o el del bloque.

    Una partitura guardada tras transportarla (fase 135) lleva la cabecera
    entera, y el reproductor calcula la velocidad contra el tempo escrito.
    """
    import re

    en_el_bloque = _tempo(valor.get("tempo"), TEMPO_POR_DEFECTO)
    tex = valor.get("tex") or ""
    if not trae_cabecera(tex):
        return en_el_bloque
    m = re.search(r"\\tempo\s+\(?\s*(\d+)", tex)
    return _tempo(m.group(1), en_el_bloque) if m else en_el_bloque


def para_el_navegador(valor):
    instrumento = valor.get("instrumento") if valor.get("instrumento") in NOMBRES else UKELELE
    return {
        "instrumento": instrumento,
        "tex": tex_completo(valor),
        "tempo": tempo_de(valor),
        # Para transportar (fase 135): el navegador vuelve a montar el texto
        # con la misma cabecera y enseña solo las notas.
        "cabecera": cabecera_de(valor),
        "cuerpo": (valor.get("tex") or "").strip(),
    }


def titulo_de(valor):
    instrumento = valor.get("instrumento") if valor.get("instrumento") in NOMBRES else UKELELE
    return valor.get("titulo") or NOMBRES[instrumento]
