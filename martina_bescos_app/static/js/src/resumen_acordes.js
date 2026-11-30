// Resumen de la canción (fase 123): la forma entera en una pantalla.
//
// Una fila por sección con sus acordes escritos por vueltas («Am Em Dm Am
// ×4»). Si una sección repite los acordes de otra anterior de su familia
// (Estrofa 2 tras Estrofa 1, el segundo Estribillo), sale solo su nombre.
// Se puede ver en acordes o en grados, coloreados por función tonal.
//
// Lee el ChordPro como texto y no la canción de ChordSheetJS: el repertorio
// marca las secciones de dos maneras, con entornos (`{start_of_verse: Estrofa
// 1}`) y con comentarios sueltos (`{comment: Intro}`), y la segunda
// ChordSheetJS no la entiende como sección. Todo aquí es puro, sin DOM, para
// probarlo con bun (`resumen_acordes.test.js`).

// Nombre de cada entorno cuando no trae etiqueta.
const DEFECTO = { verse: "Estrofa", chorus: "Estribillo", bridge: "Puente", part: "Parte" };
// Entornos cuyo contenido no son acordes de la canción: los patrones de
// batería de la fase 75, tablaturas, rejillas y partituras.
const SIN_ACORDES = new Set(["ritmo", "tab", "grid", "abc", "ly", "svg", "textblock"]);
const ABREVIADOS = { sov: "verse", soc: "chorus", sob: "bridge", sot: "tab", sog: "grid" };
const CIERRES = new Set(["eov", "eoc", "eob", "eot", "eog"]);
const COMENTARIOS = new Set(["comment", "c", "comment_italic", "ci", "comment_box", "cb", "highlight"]);

// Un comentario abre sección si es corto y nombra una. «Cifrado en La menor…»
// o «Compás de tres…» son notas y no la abren. `\b` es ASCII en JavaScript:
// todas las palabras de la lista acaban en letra sin tilde.
const NOMBRE_DE_SECCION = /\b(intro|introducci[oó]n|outro|final|coda|interludio|instrumental|solo|riff|puente|bridge|estribillo|chorus|verse|estrofa|preestribillo|break|vamp)\b/i;

function esNombreDeSeccion(texto) {
  return !!texto && texto.length <= 40 && texto.split(/\s+/).length <= 5 && NOMBRE_DE_SECCION.test(texto);
}

const DIRECTIVA = /^\s*\{\s*([A-Za-z_][\w-]*)(?:\s*:\s*|\s+)?(.*?)\s*\}\s*$/;

// El valor de una directiva: «Estrofa 1» o, en ChordPro 6, label="Estrofa 1".
function valorDe(crudo) {
  const v = (crudo || "").trim();
  const m = /^label\s*=\s*"([^"]*)"/.exec(v);
  return m ? m[1].trim() : v;
}

// Acordes de una línea de letra. Los corchetes que no empiezan por nota
// (N.C., anotaciones `[*rit.]`) no son acordes.
function acordesDe(linea) {
  const out = [];
  for (const m of linea.matchAll(/\[([^\]]*)\]/g)) {
    const t = m[1].trim();
    if (/^[A-G]/.test(t)) out.push(t);
  }
  return out;
}

// Clase de altura (0 = Do) y modo de un nombre de acorde o de tonalidad.
const NOTAS = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
const ALTERACION = { "#": 1, "♯": 1, b: -1, "♭": -1 };
const ACORDE = /^([A-G])([#b♯♭]?)(.*?)(?:\/([A-G])([#b♯♭]?))?$/;

function altura(letra, alteracion) {
  return (NOTAS[letra] + (ALTERACION[alteracion] || 0) + 12) % 12;
}

export function tonicaDe(nombre) {
  const m = ACORDE.exec((nombre || "").trim());
  if (!m) return null;
  return { altura: altura(m[1], m[2]), menor: /^(m(?!aj)|min|-)/.test(m[3]) };
}

// Las secciones de la canción, en orden, cada una con sus acordes tal cual.
//   { tonica: {altura, menor} | null, secciones: [{ nombre, acordes, lineas }] }
// `nombre` es null para acordes que no caen en ninguna sección. `lineas` dice
// dónde empieza cada línea de la letra (posiciones en `acordes`): las líneas
// son las frases, y el resumen no las parte por la mitad.
export function leerSecciones(texto) {
  const secciones = [];
  let entorno = null;   // { tipo, seccion }; seccion null en ritmo, tab…
  let suelta = null;    // la que abrió un comentario, fuera de entornos
  let ultimoEstribillo = null;
  let clave = null;
  let primero = null;
  const nueva = (nombre, acordes = [], lineas = []) => {
    const s = { nombre, acordes: [...acordes], lineas: [...lineas] };
    secciones.push(s);
    return s;
  };
  for (const linea of (texto || "").split(/\r?\n/)) {
    const d = DIRECTIVA.exec(linea);
    if (d) {
      const nombre = d[1].toLowerCase();
      const valor = valorDe(d[2]);
      const inicio = /^start_of_(.+)$/.exec(nombre);
      const tipo = inicio ? inicio[1] : ABREVIADOS[nombre];
      if (nombre === "key" || nombre === "k") {
        if (!clave && valor) clave = valor;
      } else if (tipo) {
        suelta = null;
        entorno = SIN_ACORDES.has(tipo)
          ? { tipo, seccion: null }
          : { tipo, seccion: nueva(valor || DEFECTO[tipo] || tipo.charAt(0).toUpperCase() + tipo.slice(1)) };
      } else if (/^end_of_/.test(nombre) || CIERRES.has(nombre)) {
        if (entorno && entorno.tipo === "chorus" && entorno.seccion) ultimoEstribillo = entorno.seccion;
        entorno = null;
      } else if (nombre === "chorus" && !entorno) {
        // `{chorus}`: «otra vez el estribillo», sin volver a escribirlo.
        suelta = null;
        if (ultimoEstribillo) nueva(valor || ultimoEstribillo.nombre, ultimoEstribillo.acordes, ultimoEstribillo.lineas);
      } else if (COMENTARIOS.has(nombre) && !entorno && esNombreDeSeccion(valor)) {
        suelta = nueva(valor);
      }
      continue;
    }
    if (entorno && !entorno.seccion) continue;
    const acordes = acordesDe(linea);
    if (!acordes.length) continue;
    if (!primero) primero = acordes[0];
    let destino = entorno ? entorno.seccion : suelta;
    if (!destino) destino = suelta = nueva(null);
    destino.lineas.push(destino.acordes.length);
    destino.acordes.push(...acordes);
  }
  // La tonalidad: la de {key} si se entiende; si no, el primer acorde, que
  // es la misma regla con la que `chordpro.js` elige la grafía al transportar.
  const tonica = tonicaDe(clave) || tonicaDe(primero);
  return { tonica, secciones: secciones.filter((s) => s.acordes.length) };
}

// Familia de una sección: su nombre sin números ni ordinales. «Estrofa 2» y
// «PRIMERA ESTROFA» son de la familia «estrofa».
export function familia(nombre) {
  return (nombre || "")
    .normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/\b(primer[oa]?|segund[oa]|tercer[oa]?|cuart[oa]|quint[oa]|sext[oa]|ultim[oa])\b/g, " ")
    .replace(/\d+\s*[ºª.]?/g, " ")
    .replace(/[^a-z]+/g, " ")
    .trim();
}

// La secuencia de acordes escrita por vueltas: [{ acordes, veces }]. En cada
// punto se toma el patrón que más acordes cubre repitiéndose seguido (a
// igualdad, el más corto). Un solo acorde repetido solo cuenta como vuelta si
// es la sección entera: «Am Am» a caballo entre dos líneas es un acorde que
// sigue sonando, no una vuelta, y partir por ahí rompía «Am Em Dm Am Am Em».
//
// Con `lineas` (dónde empieza cada línea de la letra), las líneas son frases,
// y una vuelta repetida tiene que respetarlas: o empieza al principio de una
// línea, o cabe entera en una, o todas sus repeticiones caen igual en la
// frase (Blinding Lights: la letra entra un acorde antes del bucle, y entra
// así en cada vuelta). Sin esta regla, en «Al cantar» salía «F C G ×2» con
// el F de «momentos» y el «C G» de «convertir en»: los mismos acordes
// seguidos por casualidad, cada vez en un sitio distinto de la frase. Lo que
// no se repite se escribe por frases (ver `partir`).
export function vueltas(secuencia, lineas) {
  const s = secuencia || [];
  const inicios = lineas ? new Set(lineas) : null;
  const lineaDe = (p) => {
    let n = 0;
    for (const i of inicios) if (i <= p && i > n) n = i;
    return n;
  };
  // Dónde corta la letra dentro de cada repetición. Mismo fraseo = algún
  // corte, y el mismo en todas; sin ningún corte no hay nada que lo pruebe
  // («C G ×2» a caballo de dos líneas en «Al cantar» es otra casualidad).
  const fraseo = (desde, p) => {
    const cortes = [];
    for (let j = 1; j < p; j++) if (inicios.has(desde + j)) cortes.push(j);
    return cortes.join();
  };
  const mismoFraseo = (i, p, k) => {
    const primero = fraseo(i, p);
    if (!primero) return false;
    for (let r = 1; r < k; r++) if (fraseo(i + r * p, p) !== primero) return false;
    return true;
  };
  const alineada = (i, p, k) => !inicios || i === 0 || inicios.has(i) ||
    lineaDe(i) === lineaDe(i + p * k - 1) || mismoFraseo(i, p, k);
  const iguales = (a, b, p) => {
    for (let j = 0; j < p; j++) if (s[a + j] !== s[b + j]) return false;
    return true;
  };
  const out = [];
  let suelto = [];
  let desde = 0;
  const soltar = () => {
    for (const trozo of partir(suelto, desde, inicios)) out.push({ acordes: trozo, veces: 1 });
    suelto = [];
  };
  let i = 0;
  while (i < s.length) {
    let mejorP = 0;
    let mejorK = 1;
    for (let p = 1; i + 2 * p <= s.length; p++) {
      let k = 1;
      while (i + (k + 1) * p <= s.length && iguales(i, i + k * p, p)) k++;
      if (p === 1 && !(i === 0 && k === s.length)) continue;
      if (k >= 2 && p * k > mejorP * mejorK && alineada(i, p, k)) { mejorP = p; mejorK = k; }
    }
    if (!mejorP) {
      if (!suelto.length) desde = i;
      suelto.push(s[i]);
      i++;
      continue;
    }
    soltar();
    out.push({ acordes: s.slice(i, i + mejorP), veces: mejorK });
    i += mejorP * mejorK;
  }
  soltar();
  return out;
}

// Un tramo sin repetición, partido en frases por las líneas de la letra.
// Cada frase junta líneas hasta tener al menos FRASE acordes, y una cola más
// corta va con la frase anterior: «D Bm» o «Cmaj7 G · Em D · Cmaj7 G» no se
// parten, la Estrofa 1 de «Al cantar» sale en sus cuatro frases.
const FRASE = 4;

function partir(acordes, desde, inicios) {
  if (!acordes.length) return [];
  if (!inicios) return [acordes];
  const trozos = [];
  let actual = [];
  acordes.forEach((a, j) => {
    if (j > 0 && inicios.has(desde + j) && colapsar(actual).length >= FRASE) {
      trozos.push(actual);
      actual = [];
    }
    actual.push(a);
  });
  if (trozos.length && colapsar(actual).length < FRASE) trozos[trozos.length - 1].push(...actual);
  else trozos.push(actual);
  return trozos;
}

export function expandir(lista) {
  const out = [];
  for (const v of lista) for (let k = 0; k < v.veces; k++) out.push(...v.acordes);
  return out;
}

// Un acorde escrito dos veces seguidas es un acorde que sigue sonando: las
// letras cifradas compás a compás («[G] | [G] | [Em] | [Em]») lo repiten.
export function colapsar(secuencia) {
  return secuencia.filter((x, i) => i === 0 || x !== secuencia[i - 1]);
}

const fichas = (lista) => lista.reduce((n, v) => n + v.acordes.length, 0);

// La forma que se enseña: las vueltas sin acordes repetidos seguidos dentro
// de cada una. Se prueban dos maneras y gana la que menos acordes escribe (a
// igualdad, la primera): vueltas sobre la secuencia tal cual y plegadas
// después («G G Em Em C D G G» ×2 → «G Em C D G ×2»), o vueltas sobre la
// secuencia ya plegada, que encuentra la vuelta cuando la letra la escribe
// irregular. Lo único que se pierde es cuánto dura cada acorde:
// `colapsar(expandir(forma(s, lineas)))` es siempre `colapsar(s)`.
// Al plegar, una línea que empieza con el acorde que ya sonaba empieza en
// ese acorde (Sweet Home Alabama: «…F C [D]» y la línea siguiente «[D] Cadd9
// G»: la vuelta es «D Cadd9 G»).
export function forma(secuencia, lineas) {
  const cruda = vueltas(secuencia, lineas).map((v) => ({ acordes: colapsar(v.acordes), veces: v.veces }));
  const inicios = lineas ? new Set(lineas) : null;
  const plegada = [];
  const lineasPlegadas = inicios ? [] : undefined;
  secuencia.forEach((x, i) => {
    const sigue = i > 0 && x === secuencia[i - 1];
    if (inicios && inicios.has(i)) {
      const donde = sigue ? plegada.length - 1 : plegada.length;
      if (lineasPlegadas[lineasPlegadas.length - 1] !== donde) lineasPlegadas.push(donde);
    }
    if (!sigue) plegada.push(x);
  });
  const porPlegada = vueltas(plegada, lineasPlegadas);
  return fichas(porPlegada) < fichas(cruda) ? porPlegada : cruda;
}

const mismaLista = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
const mismasVueltas = (a, b) =>
  a.length === b.length && a.every((v, i) => v.veces === b[i].veces && mismaLista(v.acordes, b[i].acordes));

// Una vuelta en bucle: «Am Em Dm Am» y «Am Em Dm» suenan igual repetidas,
// porque el Am del final es el del principio de la siguiente.
function enBucle(acordes) {
  const c = colapsar(acordes);
  while (c.length > 1 && c[c.length - 1] === c[0]) c.pop();
  return c;
}

// Cada sección con sus vueltas y si repite otra anterior de su familia:
//   { nombre, vueltas, repite, veces }
// Repite si escribe lo mismo, o si las dos son una sola vuelta que suena
// igual en bucle. `veces` solo cuando cambia el número de vueltas (el primer
// Estribillo de Levitating tiene una instrumental más). Para comparar se usa
// la forma sin las líneas: la Estrofa 2 puede cortar la letra por otro sitio
// y repetir igual la Estrofa 1. Las líneas solo deciden cómo se escribe.
export function resumir(secciones) {
  const vistas = [];
  return secciones.map((s) => {
    const v = forma(s.acordes, s.lineas);
    const c = forma(s.acordes);
    const fam = familia(s.nombre);
    const previas = vistas.filter((x) => x.familia === fam);
    vistas.push({ familia: fam, vueltas: c });
    if (previas.some((x) => mismasVueltas(x.vueltas, c))) return { nombre: s.nombre, vueltas: v, repite: true, veces: null };
    const igual = c.length === 1 && previas.find((x) => x.vueltas.length === 1 &&
      mismaLista(enBucle(x.vueltas[0].acordes), enBucle(c[0].acordes)));
    if (igual) return { nombre: s.nombre, vueltas: v, repite: true, veces: igual.vueltas[0].veces === c[0].veces ? null : c[0].veces };
    return { nombre: s.nombre, vueltas: v, repite: false, veces: null };
  });
}

// Filas para pintar: las repeticiones seguidas van juntas en una.
//   { seccion } | { repeticiones: [seccion, …] }
export function filas(resumen) {
  const out = [];
  for (const s of resumen) {
    const ultima = out[out.length - 1];
    if (s.repite && ultima && ultima.repeticiones) ultima.repeticiones.push(s);
    else if (s.repite) out.push({ repeticiones: [s] });
    else out.push({ seccion: s });
  }
  return out;
}

// ── La variante escrita a mano (fase 127) ──
// Lo que el profesorado guarda cuando la forma calculada no es la que quiere
// enseñar. Una fila por línea:
//   Estrofa 1: C G Am F · C G F C ×2     una sección; vueltas con «·» o «|»
//   Estrofa 2 · Estribillo (3 vueltas)   sin «:», una fila de repetición
// Los acordes van en el tono original: se transportan y se pasan a grados al
// pintarlos, como los calculados. Leer nunca falla: lo que no se entiende se
// pinta tal cual, y la vista previa del editor es la que lo enseña.
const SIN_NOMBRE = "sin nombre";
const REPITE = "↻";
// «×2», «x2» o «x 2», suelto al final de la vuelta (no pegado a un acorde).
const VECES_DE_VUELTA = /(?:^|\s)[×xX]\s*(\d+)\s*$/;
const VUELTAS_DE_REPETICION = /\s*\((\d+)\s*vueltas?\)\s*$/i;

const nombreLeido = (texto) => {
  const n = texto.trim();
  return n.toLowerCase() === SIN_NOMBRE ? "" : n;
};

function vueltaEscrita(trozo) {
  const m = VECES_DE_VUELTA.exec(trozo);
  const acordes = (m ? trozo.slice(0, m.index) : trozo).split(/\s+/).filter(Boolean);
  return { acordes, veces: m ? Math.max(1, parseInt(m[1], 10)) : 1 };
}

// El texto de la variante → las filas que pinta `resumenHtml`, con la misma
// forma que da `filas(resumir(…))`. Cada línea es una fila, tal como se
// escribió: dos repeticiones en dos líneas no se juntan.
export function leerVariante(texto) {
  const out = [];
  for (const cruda of String(texto || "").split(/\r?\n/)) {
    const linea = cruda.trim();
    if (!linea) continue;
    // El nombre va hasta el último «:», que ningún acorde lleva: así un nombre
    // con dos puntos («Puente: suave») sigue siendo nombre.
    const dosPuntos = linea.lastIndexOf(":");
    if (linea.startsWith(REPITE) || dosPuntos < 0) {
      const nombres = linea.replace(REPITE, "").split(/[·|]/).map((t) => t.trim()).filter(Boolean);
      if (!nombres.length) continue;
      out.push({
        repeticiones: nombres.map((t) => {
          const m = VUELTAS_DE_REPETICION.exec(t);
          return { nombre: nombreLeido(m ? t.slice(0, m.index) : t), vueltas: [], repite: true, veces: m ? parseInt(m[1], 10) : null };
        }),
      });
      continue;
    }
    const vueltas = linea.slice(dosPuntos + 1).split(/[·|]/).map(vueltaEscrita).filter((v) => v.acordes.length);
    out.push({ seccion: { nombre: nombreLeido(linea.slice(0, dosPuntos)), vueltas, repite: false, veces: null } });
  }
  return out;
}

// Las filas → el texto que se edita. Lo inverso de `leerVariante`: el editor
// se abre con el resumen que se está viendo.
export function escribirVariante(lista) {
  const nombre = (n) => n || SIN_NOMBRE;
  return lista.map((f) => {
    if (f.repeticiones) {
      const texto = f.repeticiones.map((s) =>
        nombre(s.nombre) + (s.veces ? ` (${s.veces} vuelta${s.veces === 1 ? "" : "s"})` : "")).join(" · ");
      // Un nombre con «:» se leería como sección: se marca la fila.
      return f.repeticiones.some((s) => (s.nombre || "").includes(":")) ? `${REPITE} ${texto}` : texto;
    }
    const s = f.seccion;
    return nombre(s.nombre) + ": " + s.vueltas.map((v) => v.acordes.join(" ") + (v.veces > 1 ? " ×" + v.veces : "")).join(" · ");
  }).join("\n");
}

// El texto del resumen calculado de una letra: con lo que se abre el editor
// cuando la canción aún no tiene variante.
export function resumenEscrito(secciones) {
  return escribirVariante(filas(resumir(secciones)));
}

// ── Grados y funciones ──
// Convención de la app (`musica/patrones_piano.json`): mayor I ii iii IV V vi
// vii°, menor natural i ii° III iv v VI VII. Para cada intervalo desde la
// tónica: [grado (0 = I), alteración del número romano].
const ROMANOS = ["I", "II", "III", "IV", "V", "VI", "VII"];
const EN_MAYOR = [[0, ""], [1, "♭"], [1, ""], [2, "♭"], [2, ""], [3, ""], [3, "♯"], [4, ""], [5, "♭"], [5, ""], [6, "♭"], [6, ""]];
const EN_MENOR = [[0, ""], [1, "♭"], [1, ""], [2, ""], [2, "♯"], [3, ""], [3, "♯"], [4, ""], [5, ""], [5, "♯"], [6, ""], [6, "♯"]];
// Función de cada intervalo: T tónica, S subdominante, D dominante; null si
// no tiene una clara (♭III y ♯IV en mayor; ♯III, ♯IV y ♯VI en menor).
const FUNCION_MAYOR = ["T", "S", "S", null, "T", "S", null, "D", "S", "T", "S", "D"];
const FUNCION_MENOR = ["T", "S", "S", "T", null, "S", null, "D", "S", null, "D", "D"];
const NOMBRES_FUNCION = { T: "Tónica", S: "Subdominante", D: "Dominante" };

// Calidad del acorde a partir de lo que sigue a la nota: devuelve la marca
// que va detrás del número romano, si va en minúscula y lo que queda.
function calidad(resto) {
  let m;
  if ((m = /^(?:m7b5|m7♭5|min7b5|ø7?)/.exec(resto))) return { menor: true, marca: "ø7", resto: resto.slice(m[0].length), tipo: "semi" };
  if ((m = /^(?:dim7|°7|o7)/.exec(resto))) return { menor: true, marca: "°7", resto: resto.slice(m[0].length), tipo: "dim7" };
  if ((m = /^(?:dim|°|o(?![a-z]))/.exec(resto))) return { menor: true, marca: "°", resto: resto.slice(m[0].length), tipo: "dim" };
  if ((m = /^(?:aug|\+)/.exec(resto))) return { menor: false, marca: "+", resto: resto.slice(m[0].length), tipo: "aum" };
  if ((m = /^(?:min|m(?!aj)|-)/.exec(resto))) return { menor: true, marca: "", resto: resto.slice(m[0].length), tipo: "menor" };
  return { menor: false, marca: "", resto, tipo: "mayor" };
}

const CIFRA_BAJO = ["1", "♭2", "2", "♭3", "3", "4", "♯4", "5", "♭6", "6", "♭7", "7"];

// El grado de un acorde respecto a la tónica: { texto, funcion }. Con bajo,
// la inversión en cifrado (⁶, ⁶₄; con séptima ⁶₅, ⁴₃, ⁴₂); si el bajo no es
// del acorde, el grado de la escala que suena abajo («I/♭7»).
export function grado(acorde, tonica) {
  const m = ACORDE.exec((acorde || "").trim());
  if (!m || !tonica || tonica.altura === null || tonica.altura === undefined) return { texto: acorde, funcion: null };
  const raiz = altura(m[1], m[2]);
  const intervalo = (raiz - tonica.altura + 12) % 12;
  const [indice, alteracion] = (tonica.menor ? EN_MENOR : EN_MAYOR)[intervalo];
  const funcion = (tonica.menor ? FUNCION_MENOR : FUNCION_MAYOR)[intervalo];
  const q = calidad(m[3]);
  const romano = q.menor ? ROMANOS[indice].toLowerCase() : ROMANOS[indice];
  let resto = q.resto;
  let marca = q.marca;
  let figura = "";
  if (m[4]) {
    const bajo = altura(m[4], m[5]);
    const desdeRaiz = (bajo - raiz + 12) % 12;
    const septima = q.tipo === "dim7" || q.tipo === "semi" || /(^|[^d\d])(7|9|11|13)/.test(resto);
    const tercera = q.menor ? 3 : 4;
    const quinta = q.tipo === "dim" || q.tipo === "dim7" || q.tipo === "semi" ? 6 : q.tipo === "aum" ? 8 : 7;
    const intervaloSeptima = q.tipo === "dim7" ? 9 : /maj|M7|Δ/.test(resto) ? 11 : 10;
    const quitarSeptima = () => {
      resto = resto.replace(/maj7|M7|Δ7?|7/, "");
      marca = marca.replace("7", "");
    };
    if (desdeRaiz === tercera) { figura = septima ? "⁶₅" : "⁶"; if (septima) quitarSeptima(); }
    else if (desdeRaiz === quinta) { figura = septima ? "⁴₃" : "⁶₄"; if (septima) quitarSeptima(); }
    else if (septima && desdeRaiz === intervaloSeptima) { figura = "⁴₂"; quitarSeptima(); }
    else figura = "/" + CIFRA_BAJO[(bajo - tonica.altura + 12) % 12];
  }
  return { texto: alteracion + romano + marca + resto + figura, funcion };
}

// ── HTML ──
function escapar(texto) {
  return String(texto)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

// El resumen pintado. `vista` es "acordes" o "funciones"; `nombrar` lleva
// cada acorde al tono que se ve (en la vista de acordes). Con `variante` (el
// texto guardado por el profesorado, fase 127) se pintan sus filas en vez de
// las calculadas; la tónica sigue siendo la de la letra.
export function resumenHtml(datos, { vista = "acordes", nombrar = (a) => a, variante = "" } = {}) {
  const { tonica, secciones } = datos;
  const escrita = String(variante || "").trim() ? leerVariante(variante) : null;
  if (escrita ? !escrita.length : !secciones.length) return '<p class="crs-vacio">Esta canción no tiene acordes.</p>';
  const lista = escrita || filas(resumir(secciones));
  const acorde = (a) => {
    if (vista === "funciones") {
      const g = grado(a, tonica);
      const clase = g.funcion ? " crs-" + g.funcion : "";
      const titulo = g.funcion ? NOMBRES_FUNCION[g.funcion] + " · " + nombrar(a) : nombrar(a);
      return `<b class="crs-ac${clase}" title="${escapar(titulo)}">${escapar(g.texto)}</b>`;
    }
    return `<b class="crs-ac">${escapar(nombrar(a))}</b>`;
  };
  // Acordes que la letra no pone en ninguna sección: se dice, para que quien
  // edita sepa qué le falta.
  const nombre = (s) => (s.nombre ? escapar(s.nombre) : '<i class="crs-sin">sin nombre</i>');
  // El ancho de la columna de nombres, por el más largo (con tope: los largos
  // parten línea).
  const largo = Math.max(4, ...lista.filter((f) => f.seccion).map((f) => (f.seccion.nombre || "sin nombre").length));
  const ancho = Math.min(12, largo * 0.62 + 0.6).toFixed(1);
  const cuerpo = lista.map((f) => {
    if (f.repeticiones) {
      const nombres = f.repeticiones.map((s) =>
        nombre(s) + (s.veces ? ` <small>${s.veces} vuelta${s.veces === 1 ? "" : "s"}</small>` : "")).join(" · ");
      return `<div class="crs-fila crs-repite"><span class="crs-nombres">${nombres}</span></div>`;
    }
    const s = f.seccion;
    const vs = s.vueltas.map((v) =>
      `<span class="crs-vuelta">${v.acordes.map(acorde).join(" ")}${v.veces > 1 ? ` <span class="crs-veces">×${v.veces}</span>` : ""}</span>`);
    return `<div class="crs-fila"><span class="crs-nombre">${nombre(s)}</span><span class="crs-acordes">${vs.join('<span class="crs-sep"> · </span>')}</span></div>`;
  }).join("");
  return `<div class="crs-filas" style="--crs-nombre:${ancho}em">${cuerpo}</div>`;
}
