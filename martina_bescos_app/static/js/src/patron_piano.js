// Fichas (fases 114 y 115): un patrón de acompañamiento de piano sobre una progresión.
//
// Lo que se guarda son unos pocos datos: la progresión en GRADOS ([1, 5, 5, 1]),
// el patrón (un identificador del catálogo), la tonalidad, el tempo y, desde la
// fase 130, los compases por línea. De ahí sale todo lo demás, aquí (también,
// en los patrones de escalas, la digitación y la 8va):
//
// 1. **Las notas.** La primera tríada va en estado fundamental, con la
//    fundamental entre do4 y si4; cada acorde siguiente, en la inversión que
//    menos mueve la mano. Los registros se eligen para leerse dentro del
//    pentagrama: la derecha en el de sol, la izquierda en el de fa.
// 2. **La partitura.** Un ABC a dos pentagramas, con el cifrado encima y los
//    grados debajo, que pinta abcjs (static/vendor/abcjs/).
// 3. **El sonido.** Un plan de notas por mano que `Dictado.aMidi` convierte en
//    MIDI y toca el motor de las fichas (static/js/motor_midi.js), cada mano en
//    su canal para poder apagar una.
//
// Nada de lo que hay hasta «La página» sabe de abcjs ni del navegador: el día
// que la partitura la pinte otro, cambia `abc()` y lo guardado sigue valiendo.
// Transportar es cambiar un dato, no una función del pintor.
//
// El modo lo dice la tonalidad (fase 115): «Bm» es Si menor, y sus grados son
// los de la escala menor natural (i ii° III iv v VI VII). La progresión sigue
// siendo [1, 5, 4, 1]: qué acorde es cada grado sale de la escala.
//
// El catálogo (patrones, tonalidades y modos) es musica/patrones_piano.json, el mismo
// fichero que lee el servidor. Las funciones puras se prueban con bun:test.

import CATALOGO from "../../../../musica/patrones_piano.json";

export const TONALIDADES = CATALOGO.tonalidades;
export const PATRONES = CATALOGO.patrones;

// En corcheas: semicorchea (fase 130), corchea, negra, negra con puntillo,
// blanca, blanca con puntillo y redonda. Son las que se escriben con una sola
// figura.
export const SEMICORCHEA = 0.5;
export const DURACIONES = [SEMICORCHEA, 1, 2, 3, 4, 6, 8];
export const CORCHEAS_POR_COMPAS = 8;
// Hacia dónde van las escalas de un patrón de figuración (fase 130): «mitad»,
// la primera mitad de la progresión baja y la segunda sube (como el Czerny
// Op. 299 nº 1); «alterna», bajan y suben una sí y otra no.
export const RUMBOS = ["mitad", "alterna"];

const LETRAS = ["C", "D", "E", "F", "G", "A", "B"];
const SEMITONOS = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };

// Qué acorde es cada grado lo dice el modo: su escala (los semitonos de las
// siete notas) y cómo se escribe cada tríada. Las dos tablas vienen del
// catálogo, que es el fichero con el que el servidor valida lo que se teclea.
export const MODOS = CATALOGO.modos;
export const ROMANOS = MODOS.mayor.grados;

// El cifrado sale de cómo se escribe el grado: «m» si va en minúscula y «dim»
// si lleva círculo. Un test comprueba que las notas dicen lo mismo.
export function sufijoDe(romano) {
  if (romano.endsWith("°")) return "dim";
  return romano === romano.toUpperCase() ? "" : "m";
}

// La derecha: la primera tríada, con la fundamental entre do4 y si4, que es
// donde cabe en el pentagrama de sol; las demás, entre la3 y do6.
const PRIMERA = { min: 60, max: 71 };
const DERECHA = { min: 57, max: 84 };
// La izquierda: el bajo y su quinta, entre fa2 y mi3 (sin líneas adicionales por
// debajo del pentagrama de fa), y su tríada sin bajar de fa2.
const BAJO = { min: 41, max: 52 };
// Las escalas de la figuración (fase 130): dos octavas entre la3 y do7. La
// primera que baja sale de la fundamental más cercana a do6, y la primera que
// sube, de la más cercana a do4 (de ahí salen las del Czerny).
export const ESCALAS = { min: 57, max: 96, bajan: 84, suben: 60 };
// Todo lo que puede sonar en un patrón: de fa2 a do7. Lo lee
// scripts/recortar_banco.ts para que el banco de las fichas lleve el piano con
// muestra propia en ese registro entero; si se ensancha aquí, hay que rehacer
// el banco, y patron_piano.test.js lo dice.
export const REGISTRO = { min: BAJO.min, max: Math.max(DERECHA.max, ESCALAS.max) };

export const CANAL_DERECHA = 0;
export const CANAL_IZQUIERDA = 1;
// Dentro de VEL_MELODIA de dictado.js (60-105): el banco de las fichas solo
// lleva esa capa del piano. La izquierda, un poco más presente que el acorde.
export const INTENSIDAD = { derecha: 74, izquierda: 86 };

// Como en los dictados: cada nota suena un poco menos de lo escrito, para que
// dos iguales seguidas se oigan como dos.
const ARTICULACION = 0.92;
const HUECO_MINIMO = 0.04;

// El bucle no lo hace el reproductor saltando atrás (el salto se oye): el MIDI
// lleva las vueltas escritas una detrás de otra, hasta unos cinco minutos.
export const MINUTOS_DE_BUCLE = 5;
export const MAX_VUELTAS = 64;

// El V mayor de una tonalidad menor (fase 138): entre los grados va como «V».
// En su compás la escala es la armónica, con la sensible, que se escribe con su
// alteración porque no está en la armadura.
export const DOMINANTE = "V";
const ARMONICA = [0, 2, 3, 5, 7, 8, 11];
const numero = (g) => (g === DOMINANTE ? 5 : g);
const laDe = (t, g) => (g === DOMINANTE && t.armonica ? t.armonica : t);

export function tonalidad(id) {
  const t = TONALIDADES.find((x) => x.id === id);
  if (!t) throw new Error("Tonalidad desconocida: " + id);
  const modo = MODOS[t.modo];
  if (!modo) throw new Error("Modo desconocido: " + t.modo);
  const semitono = (SEMITONOS[t.letra] + t.alt + 12) % 12;
  // La tónica de referencia, entre do4 y si4.
  const octava = 4;
  const natural = {
    ...t,
    semitono,
    octava,
    midi: 12 * (octava + 1) + semitono,
    indice: LETRAS.indexOf(t.letra),
    escala: modo.escala,
    romanos: modo.grados,
  };
  if (t.modo === "menor") {
    natural.armonica = { ...natural, escala: ARMONICA, romanos: modo.grados.map((r, i) => (i === 4 ? DOMINANTE : r)), natural };
  }
  return natural;
}

export function patron(id) {
  const p = PATRONES.find((x) => x.id === id);
  if (!p) throw new Error("Patrón desconocido: " + id);
  return p;
}

// `paso` es la distancia diatónica a la tónica de referencia: 0 la tónica, 7 su
// octava, -1 la nota de la escala que tiene debajo.
export function nota(t, paso) {
  const grado = ((paso % 7) + 7) % 7;
  const octavas = Math.floor(paso / 7);
  const L = t.indice + grado;
  const letra = LETRAS[L % 7];
  let alter = ((t.semitono + t.escala[grado]) % 12) - SEMITONOS[letra];
  if (alter > 6) alter -= 12;
  if (alter < -6) alter += 12;
  return {
    paso,
    letra,
    alter,
    octava: t.octava + octavas + Math.floor(L / 7),
    midi: t.midi + t.escala[grado] + 12 * octavas,
    ...(t.natural && t.escala[grado] !== t.natural.escala[grado] ? { escrita: true } : {}),
  };
}

// «C4», «Bb3», «F#4»: para los tests y para leer un fallo.
export function nombreDeNota(n) {
  return n.letra + (n.alter === 1 ? "#" : n.alter === -1 ? "b" : "") + n.octava;
}

// Las tres posiciones de la tríada de un grado, en cinco octavas.
function posiciones(grado) {
  const r = grado - 1;
  const salida = [];
  for (let k = -2; k <= 2; k++) {
    const b = r + 7 * k;
    salida.push([b, b + 2, b + 4], [b + 2, b + 4, b + 7], [b + 4, b + 7, b + 9]);
  }
  return salida;
}

// La mano derecha: una tríada por grado, cada una lo más cerca posible de la
// anterior (a igual distancia, la de la nota aguda más baja).
export function voces(t, grados) {
  let anterior = null;
  return grados.map((grado) => {
    const g = numero(grado);
    if (!Number.isInteger(g) || g < 1 || g > 7) throw new Error("Grado desconocido: " + grado);
    const tg = laDe(t, grado);
    const candidatas = posiciones(g)
      .map((pasos) => pasos.map((p) => nota(tg, p)))
      .filter((ns) => ns[0].midi >= DERECHA.min && ns[2].midi <= DERECHA.max);
    let mejor;
    if (!anterior) {
      mejor = candidatas.find(
        (ns) => (((ns[0].paso - (g - 1)) % 7) + 7) % 7 === 0 && ns[0].midi >= PRIMERA.min && ns[0].midi <= PRIMERA.max,
      );
    } else {
      const previa = anterior;
      const distancia = (ns) => ns.reduce((suma, n, i) => suma + Math.abs(n.midi - previa[i].midi), 0);
      mejor = candidatas.sort((a, b) => distancia(a) - distancia(b) || a[2].midi - b[2].midi)[0];
    }
    anterior = mejor;
    return mejor;
  });
}

export function bajo(t, grado) {
  for (let k = -4; k <= 1; k++) {
    const n = nota(t, grado - 1 + 7 * k);
    if (n.midi >= BAJO.min && n.midi <= BAJO.max) return n;
  }
  throw new Error("Sin bajo para el grado " + grado);
}

// La quinta del acorde: por debajo del bajo si no baja de fa2; si no, encima.
export function quinta(t, b) {
  const debajo = nota(t, b.paso - 3);
  return debajo.midi >= BAJO.min ? debajo : nota(t, b.paso + 4);
}

// Cuántas octavas por debajo de la derecha va la tríada de la izquierda: dos si
// así no baja de fa2; si no, una. Es la misma para toda la progresión: si cada
// acorde eligiera la suya, la mano saltaría de octava entre dos acordes vecinos.
export function octavasDeLaIzquierda(derechas) {
  const masGrave = Math.min(...derechas.map((ns) => ns[0].midi));
  return masGrave - 24 >= BAJO.min ? 2 : 1;
}

export function cifrado(t, grado) {
  const raiz = nota(t, grado - 1);
  const alteracion = raiz.alter === 1 ? "#" : raiz.alter === -1 ? "b" : "";
  const romano = t.romanos[grado - 1];
  return { raiz, romano, texto: raiz.letra + alteracion + sufijoDe(romano) };
}

// Por qué un patrón no se puede escribir, o "" si está bien.
export function defectoDelPatron(p) {
  const propios = { derecha: ["escala"], izquierda: ["bajo", "quinta"] };
  for (const mano of ["derecha", "izquierda"]) {
    const sucesos = p[mano];
    if (!Array.isArray(sucesos) || !sucesos.length) return `A «${p.id}» le falta la mano ${mano}.`;
    const valen = ["acorde", "grave", "medio", "agudo", "silencio", ...propios[mano]];
    let suma = 0;
    for (const [que, dur] of sucesos) {
      if (!valen.includes(que)) return `En «${p.id}», la mano ${mano} no sabe tocar «${que}».`;
      if (que === "escala") {
        if (!RUMBOS.includes(p.escalas)) return `«${p.id}» lleva escalas y no dice hacia dónde van: «escalas» tiene que ser ${RUMBOS.join(" o ")}.`;
        if (!(dur >= 1 && Number.isInteger(dur / SEMICORCHEA))) return `En «${p.id}», una escala de ${dur} corcheas no son semicorcheas enteras.`;
      } else if (!DURACIONES.includes(dur)) return `En «${p.id}», ${dur} corcheas no se escriben con una sola figura.`;
      suma += dur;
    }
    if (suma !== CORCHEAS_POR_COMPAS) return `En «${p.id}», la mano ${mano} suma ${suma} corcheas y el compás tiene ${CORCHEAS_POR_COMPAS}.`;
  }
  return "";
}

// --- La digitación de las escalas (fase 130) -------------------------------------

const NEGRAS = new Set([1, 3, 6, 8, 10]);
export const esNegra = (n) => NEGRAS.has(((n.midi % 12) + 12) % 12);

// El dedo de la derecha en cada grado de la escala (0 la tónica), subiendo.
// La mano va en dos grupos, 1 2 3 y 1 2 3 4: basta con decir dónde empieza el
// de tres. Las reglas de escuela:
// - el pulgar nunca pisa una tecla negra;
// - con la tónica blanca, el pulgar va en la tónica y en el cuarto grado
//   (do, sol, re, la, mi y si mayores, y sus menores), si así no cae en una negra;
// - si no, el pulgar va justo detrás de una negra y el cuarto dedo, en una negra
//   (fa mayor, las de bemoles, fa♯ mayor y las menores de sostenidos).
export function digitacionDeEscala(t) {
  const negra = [0, 1, 2, 3, 4, 5, 6].map((g) => esNegra(nota(t, g)));
  const dedos = (q) => {
    const d = Array(7);
    for (let k = 0; k < 3; k++) d[(q + k) % 7] = k + 1;
    for (let k = 0; k < 4; k++) d[(q + 3 + k) % 7] = k + 1;
    return d;
  };
  const sinPulgarEnNegra = (q) => !negra[q] && !negra[(q + 3) % 7];
  if (sinPulgarEnNegra(0)) return dedos(0);
  let mejor = null;
  let puntos = -1;
  for (let q = 0; q < 7; q++) {
    if (!sinPulgarEnNegra(q)) continue;
    const d = dedos(q);
    const trasNegra = [q, (q + 3) % 7].filter((i) => negra[(i + 6) % 7]).length;
    const cuartoEnNegra = negra[d.indexOf(4)] ? 1 : 0;
    const p = trasNegra * 2 + cuartoEnNegra;
    if (p > puntos) {
      mejor = d;
      puntos = p;
    }
  }
  if (!mejor) throw new Error("Sin digitación para la escala de " + t.id);
  return mejor;
}

// Los dedos de una escala ya escrita. Con los de la escala, salvo en los
// extremos: no se empieza bajando ni se acaba subiendo con el pulgar, y ahí va
// el dedo de la nota vecina más uno; y si el pulgar pasa justo después de la
// primera nota (o justo antes de la última, bajando), esa nota va con el 2,
// como si bemol mayor: 2 1 2 3 1 2 3 4. `vistos` dice cuáles se escriben
// cuando solo van los pasos del pulgar: la primera nota, y el pulgar y su
// vecino en cada paso.
export function dedosDeLaEscala(t, notas, rumbo) {
  const tabla = digitacionDeEscala(t);
  const dedos = notas.map((n) => tabla[((n.paso % 7) + 7) % 7]);
  const u = dedos.length - 1;
  if (rumbo < 0 && dedos[0] === 1) dedos[0] = dedos[1] + 1;
  if (rumbo > 0 && dedos[u] === 1) dedos[u] = dedos[u - 1] + 1;
  if (rumbo > 0 && dedos[1] === 1) dedos[0] = 2;
  if (rumbo < 0 && dedos[u - 1] === 1) dedos[u] = 2;
  const vistos = dedos.map((_, k) => k === 0);
  for (let k = 1; k <= u; k++) {
    const pulgar = rumbo > 0 ? k : k - 1;
    if (dedos[pulgar] === 1) vistos[k - 1] = vistos[k] = true;
  }
  return { dedos, vistos };
}

// --- Las escalas de la figuración (fase 130) ----------------------------------------

// `cuantas` notas seguidas de la escala desde `salida`, hacia arriba (1) o abajo (-1).
function carrera(t, salida, rumbo, cuantas) {
  return Array.from({ length: cuantas }, (_, k) => nota(t, salida.paso + rumbo * k));
}

// Una escala por compás. Cada una sale de una nota del acorde de su compás: la
// más cercana a la salida de la anterior que iba hacia el mismo sitio (con
// «mitad»), o al final de la anterior (con «alterna», que así sube desde donde
// acabó de bajar), sin repetir esa nota; la primera de cada rumbo, de la
// fundamental más cercana a do6 (si baja) o a do4 (si sube). A igual distancia,
// la más cercana a ese do: así no se va subiendo o bajando de compás en compás.
export function escalas(t, grados, p, cuantas) {
  const rumbos = grados.map((_, i) =>
    p.escalas === "alterna" ? (i % 2 ? 1 : -1) : i < Math.ceil(grados.length / 2) ? -1 : 1,
  );
  const salidas = { "-1": null, 1: null };
  let anterior = null;
  return grados.map((grado, i) => {
    const g = numero(grado);
    const tg = laDe(t, grado);
    const rumbo = rumbos[i];
    const centro = rumbo < 0 ? ESCALAS.bajan : ESCALAS.suben;
    const candidatas = [];
    for (let k = -3; k <= 4; k++) {
      for (const x of [0, 2, 4]) {
        const salida = nota(tg, g - 1 + x + 7 * k);
        const notas = carrera(tg, salida, rumbo, cuantas);
        if (notas.every((n) => n.midi >= ESCALAS.min && n.midi <= ESCALAS.max)) candidatas.push({ salida, notas, fundamental: x === 0 });
      }
    }
    const ref = p.escalas === "alterna" ? (anterior ? anterior.notas[anterior.notas.length - 1].midi : null) : salidas[rumbo];
    const cerca = (m) => (a, b) => Math.abs(a.salida.midi - m) - Math.abs(b.salida.midi - m);
    const elegida =
      ref === null
        ? candidatas.filter((c) => c.fundamental).sort(cerca(centro))[0]
        : candidatas.filter((c) => c.salida.midi !== ref).sort((a, b) => cerca(ref)(a, b) || cerca(centro)(a, b))[0];
    if (!elegida) throw new Error(`Sin escala para el grado ${g} en ${t.id}`);
    salidas[rumbo] = elegida.salida.midi;
    anterior = { rumbo, ...elegida, ...dedosDeLaEscala(t, elegida.notas, rumbo) };
    return anterior;
  });
}

// Un compás por grado: lo que toca cada mano, ya con sus notas.
export function compases(t, grados, p) {
  const defecto = defectoDelPatron(p);
  if (defecto) throw new Error(defecto);
  const derechas = voces(t, grados);
  const octavas = octavasDeLaIzquierda(derechas);
  const deEscala = p.derecha.find(([que]) => que === "escala");
  const figuracion = deEscala ? escalas(t, grados, p, deEscala[1] / SEMICORCHEA) : null;
  return grados.map((grado, i) => {
    const g = numero(grado);
    const tg = laDe(t, grado);
    const derecha = derechas[i];
    // La tríada de la izquierda: la misma, una o dos octavas más abajo.
    const izquierda = derecha.map((n) => nota(tg, n.paso - 7 * octavas));
    const b = bajo(tg, g);
    const mano = (sucesos, triada, propios) =>
      sucesos.flatMap(([que, dur]) => {
        if (que === "escala") {
          const e = figuracion[i];
          return e.notas.map((n, k) => ({ notas: [n], dur: SEMICORCHEA, escala: true, dedo: e.dedos[k], pulgar: e.vistos[k] }));
        }
        const toca = { acorde: triada, grave: [triada[0]], medio: [triada[1]], agudo: [triada[2]], silencio: [], ...propios };
        return [{ notas: toca[que], dur }];
      });
    return {
      grado,
      cifrado: cifrado(tg, g),
      ...(figuracion ? { escala: { rumbo: figuracion[i].rumbo, salida: figuracion[i].salida } } : {}),
      derecha: mano(p.derecha, derecha, {}),
      izquierda: mano(p.izquierda, izquierda, { bajo: [b], quinta: [quinta(tg, b)] }),
    };
  });
}

// --- ABC ----------------------------------------------------------------------

// Sin alteraciones escritas: son notas de la escala y las pone la armadura.
// Salvo la sensible del V mayor en menor, que no está en ella.
const ALTERACION = { "-1": "_", 0: "=", 1: "^", 2: "^^" };
function notaAbc(n) {
  return (n.escrita ? ALTERACION[n.alter] || "" : "") + (n.octava >= 5 ? n.letra.toLowerCase() + "'".repeat(n.octava - 5) : n.letra + ",".repeat(4 - n.octava));
}

// La 8va (fase 130): un tramo de notas seguidas por encima del la5, dentro del
// compás, se escribe una octava más abajo, bajo «8va», si alguna pasa del mi6
// (más de tres líneas adicionales); si no, con sus líneas adicionales.
// *Conjetura:* bastaban tres notas seguidas por encima del la5. *Refutada por*
// la primera captura en mi bemol: una 8va de cuatro notas al empezar el compás,
// y la quinta, la♭5, ya fuera, de modo que la escala parecía saltar una octava.
export const OTTAVA = { desde: 81, siPasaDe: 88 };

// Qué sucesos de una mano van bajo 8va. Solo las notas de las escalas: los
// acordes de los otros patrones no llegan tan arriba y se escriben como siempre.
export function bajoOttava(sucesos) {
  const alta = (e) => e && e.escala && e.notas[0].midi > OTTAVA.desde;
  const marcas = sucesos.map(() => false);
  for (let i = 0; i < sucesos.length; ) {
    if (!alta(sucesos[i])) {
      i++;
      continue;
    }
    let j = i;
    while (alta(sucesos[j])) j++;
    if (sucesos.slice(i, j).some((e) => e.notas[0].midi > OTTAVA.siPasaDe)) for (let k = i; k < j; k++) marcas[k] = true;
    i = j;
  }
  return marcas;
}

// Qué dedos se escriben: «pulgar», los pasos del pulgar; «completa», todos;
// «sin», ninguno (para que los escriban los alumnos).
export const DIGITACIONES = ["pulgar", "completa", "sin"];

// Las corcheas seguidas de una misma mitad del compás van pegadas: abcjs las
// une con una barra. Las semicorcheas, las de un mismo tiempo.
// Devuelve el texto y, de cada tramo de 8va, dónde empiezan en él su primera y
// su última nota (para dibujar la línea encima: abcjs no la tiene).
function manoAbc(sucesos, antes, digitacion = "pulgar") {
  let o = 0;
  let previo = null;
  let texto = antes;
  const ottava = bajoOttava(sucesos);
  const tramos = [];
  let abierto = null;
  sucesos.forEach((e, i) => {
    const juntas = previo && previo.notas.length && e.notas.length;
    const pegada =
      juntas &&
      ((previo.dur === 1 && e.dur === 1 && Math.floor(previo.o / 4) === Math.floor(o / 4)) ||
        (previo.dur === SEMICORCHEA && e.dur === SEMICORCHEA && Math.floor(previo.o / 2) === Math.floor(o / 2)));
    const figura = e.dur === 1 ? "" : e.dur === SEMICORCHEA ? "/" : String(e.dur);
    const escrita = (n) => notaAbc(ottava[i] ? { ...n, octava: n.octava - 1 } : n);
    const que = !e.notas.length ? "z" : e.notas.length > 1 ? "[" + e.notas.map(escrita).join("") + "]" : escrita(e.notas[0]);
    texto += previo && !pegada ? " " : "";
    if (ottava[i] && !abierto) texto += '"^8va"';
    if (e.dedo && (digitacion === "completa" || (digitacion === "pulgar" && e.pulgar))) texto += `!${e.dedo}!`;
    if (ottava[i]) {
      if (!abierto) tramos.push((abierto = { ini: texto.length, fin: texto.length }));
      abierto.fin = texto.length;
    } else abierto = null;
    texto += que + figura;
    previo = { ...e, o };
    o += e.dur;
  });
  return { texto, tramos };
}

// `porLinea`: compases por sistema. En el móvil, dos; con sitio, cuatro.
// El tempo no va escrito en la partitura: lo dice (y lo cambia) el mando de
// «Negra =», y dos cifras distintas a la vista serían una de más.
// `ottavas`: de cada tramo de 8va, dónde empiezan en el texto su primera nota y
// su última.
export function escribirAbc(t, grados, p, { porLinea = 4, digitacion = "pulgar" } = {}) {
  const cs = compases(t, grados, p);
  // `%%stretchlast`: sin él, abcjs deja sin estirar el último sistema, y un
  // patrón de redondas ocupa medio ancho al lado de uno de corcheas. Pero solo
  // si el último sistema está completo o es el único (fase 130): con tres por
  // línea y cuatro compases, el cuarto, solo, ocupaba todo el ancho.
  const enLaUltima = cs.length - porLinea * Math.floor((cs.length - 1) / porLinea);
  const estirar = enLaUltima === porLinea || cs.length <= porLinea;
  const cabecera = ["X:1", "M:4/4", "L:1/8", ...(estirar ? ["%%stretchlast 1"] : []), "%%score {1 2}", "V:1 clef=treble", "V:2 clef=bass", `K:${t.id}`];
  let texto = cabecera.join("\n") + "\n";
  const ottavas = [];
  for (let i = 0; i < cs.length; i += porLinea) {
    const tramo = cs.slice(i, i + porLinea);
    const final = i + porLinea >= cs.length ? " |]" : " |";
    texto += "[V:1] ";
    tramo.forEach((c, k) => {
      if (k) texto += " | ";
      const m = manoAbc(c.derecha, `"${c.cifrado.texto}"`, digitacion);
      for (const r of m.tramos) ottavas.push({ ini: texto.length + r.ini, fin: texto.length + r.fin });
      texto += m.texto;
    });
    texto += final + "\n";
    texto += "[V:2] " + tramo.map((c) => manoAbc(c.izquierda, `"_${c.cifrado.romano}"`).texto).join(" | ") + final + "\n";
  }
  return { texto, ottavas };
}

export function abc(t, grados, p, opciones = {}) {
  return escribirAbc(t, grados, p, opciones).texto;
}

// --- El sonido ------------------------------------------------------------------

// El plan, en segundos: un compás de cuenta (solo claqueta) y la progresión
// tantas vueltas como quepan en MINUTOS_DE_BUCLE, sin hueco entre una y otra.
// `claqueta` es la CLAQUETA de dictado.js y `canalClaqueta` su canal.
export function planPatron(cs, { tempo = 80, vueltas = 0, claqueta, canalClaqueta = 9 } = {}) {
  const segPorCorchea = 60 / tempo / 2;
  const segPorCompas = segPorCorchea * CORCHEAS_POR_COMPAS;
  const vuelta = cs.length * segPorCompas;
  const n = vueltas || Math.max(1, Math.min(MAX_VUELTAS, Math.ceil((MINUTOS_DE_BUCLE * 60) / vuelta)));
  const eventos = [];

  function golpes(inicio) {
    if (!claqueta) return;
    for (let pulso = 0; pulso < 4; pulso++) {
      eventos.push({
        t: inicio + pulso * 2 * segPorCorchea,
        dur: 0.1,
        canal: canalClaqueta,
        nota: pulso === 0 ? claqueta.primera : claqueta.resto,
        vel: pulso === 0 ? claqueta.velPrimera : claqueta.velResto,
      });
    }
  }

  golpes(0);
  const inicio = segPorCompas;
  for (let v = 0; v < n; v++) {
    cs.forEach((c, i) => {
      const t0 = inicio + v * vuelta + i * segPorCompas;
      golpes(t0);
      for (const [mano, canal] of [["derecha", CANAL_DERECHA], ["izquierda", CANAL_IZQUIERDA]]) {
        let o = 0;
        for (const e of c[mano]) {
          const dur = e.dur * segPorCorchea;
          for (const nt of e.notas) {
            eventos.push({
              t: t0 + o * segPorCorchea,
              dur: Math.max(0.05, Math.min(dur * ARTICULACION, dur - HUECO_MINIMO)),
              canal,
              nota: nt.midi,
              vel: INTENSIDAD[mano],
            });
          }
          o += e.dur;
        }
      }
    });
  }
  eventos.sort((a, b) => a.t - b.t);
  return { eventos, inicio, vuelta, vueltas: n, segPorCompas, compases: cs.length, duracion: inicio + n * vuelta + 0.5 };
}

// En qué compás de la progresión cae el segundo `t` del plan: -1 en la cuenta.
export function compasQueSuena(plan, t) {
  if (t < plan.inicio) return -1;
  return Math.floor((t - plan.inicio) / plan.segPorCompas + 1e-6) % plan.compases;
}

// --- La página ------------------------------------------------------------------

// Por debajo de este ancho, dos compases por línea.
const ANCHO_DE_CUATRO = 560;
const ANCHO_MAXIMO = 740;

// `preferido`: los compases por línea que dice la ficha o, si no dice nada, el
// patrón (fase 130); en un móvil nunca pasan de `enElMovil`: dos, o uno en
// los patrones de semicorcheas, que a dos por línea no se leen.
export function disposicion(ancho, preferido = 0, enElMovil = 2) {
  return {
    porLinea: Math.min(ancho < ANCHO_DE_CUATRO ? enElMovil : 4, preferido || 4),
    // De 20 en 20: que arrastrar el borde de la ventana no repinte a cada píxel.
    staffwidth: Math.max(280, Math.min(ANCHO_MAXIMO, Math.floor((ancho - 24) / 20) * 20)),
  };
}

// A pantalla completa (fase 147): en el proyector no manda el ancho, mandan las
// notas. De cada reparto en líneas se busca el ancho de pentagrama que llena a
// la vez el ancho y el alto del hueco, y se queda el que las deja más grandes.
const ANCHO_DE_CABEZA = 90;   // clave, armadura y compás, al principio de la línea
const ANCHO_DE_COMPAS = 75;   // un compás de una redonda con su cifrado encima
const ANCHO_DE_TOQUE = 14;    // lo que pide cada nota seguida para no amontonarse
const ANCHO_DE_CLASE = 1400;

export function anchoMinimo(porLinea, toques) {
  return ANCHO_DE_CABEZA + porLinea * Math.max(ANCHO_DE_COMPAS, toques * ANCHO_DE_TOQUE);
}

// `hueco` es { ancho, alto } en píxeles; `medir(porLinea, staffwidth)` dice lo
// que ocupa así el dibujo, { ancho, alto }, en unidades de abcjs. `fijo`: los
// compases por línea que pide la ficha, si los pide.
export function aPantallaCompleta(hueco, { compases: n, toques, fijo = 0 }, medir) {
  const repartos = fijo ? [fijo] : [4, 3, 2, 1].filter((x) => x === 4 || (x < n && n % x === 0));
  let mejor = null;
  for (const porLinea of repartos) {
    const minimo = anchoMinimo(Math.min(porLinea, n), toques);
    const primera = medir(porLinea, Math.max(minimo, ANCHO_MAXIMO));
    const justo = Math.round((primera.alto * hueco.ancho) / hueco.alto);
    const staffwidth = Math.max(minimo, Math.min(ANCHO_DE_CLASE, justo));
    const caja = medir(porLinea, staffwidth);
    const escala = Math.min(hueco.ancho / caja.ancho, hueco.alto / caja.alto);
    // Menos líneas, si la ganancia es poca: se lee mejor de un tirón.
    if (!mejor || escala > mejor.escala * 1.08) mejor = { porLinea, staffwidth, escala };
  }
  return mejor;
}

// La línea de la 8va (fase 130), que abcjs no dibuja: desde el final del rótulo
// «8va» hasta la última nota del tramo, discontinua y con su gancho. `tramos`
// dice dónde empiezan en el texto del ABC la primera y la última nota de cada
// uno, y abcjs dice de cada nota en qué caracteres estaba.
export function dibujarOttavas(tune, tramos, svg) {
  if (!tramos.length || !svg) return 0;
  const notas = [];
  for (const linea of tune.lines || [])
    for (const st of linea.staff || []) for (const voz of st.voices || []) for (const e of voz) if (e.el_type === "note" && e.abselem) notas.push(e);
  const laNota = (pos) => notas.find((e) => e.startChar <= pos && pos < e.endChar);
  const caja = (e) => {
    const bs = e.abselem.elemset.filter((n) => n && n.getBBox).map((n) => n.getBBox()).filter((b) => b.width > 0);
    return bs.length ? { x1: Math.min(...bs.map((b) => b.x)), x2: Math.max(...bs.map((b) => b.x + b.width)) } : null;
  };
  const rotulos = [...svg.querySelectorAll("text")].filter((x) => x.textContent.trim() === "8va").map((x) => ({ bb: x.getBBox() }));
  const ns = "http://www.w3.org/2000/svg";
  let hechas = 0;
  for (const tr of tramos) {
    const a = laNota(tr.ini);
    const b = laNota(tr.fin);
    const ca = a && caja(a);
    const cb = b && caja(b);
    if (!ca || !cb) continue;
    // El rótulo de este tramo es el que tiene más cerca su primera nota.
    const r = rotulos.slice().sort((p, q) => Math.abs(p.bb.x - ca.x1) - Math.abs(q.bb.x - ca.x1))[0];
    if (!r) continue;
    const y = r.bb.y + r.bb.height * 0.6;
    const x0 = r.bb.x + r.bb.width + 3;
    const linea = document.createElementNS(ns, "path");
    linea.setAttribute("class", "pp-ottava");
    linea.setAttribute("d", `M${x0},${y} L${Math.max(cb.x2, x0 + 6)},${y} l0,6`);
    linea.setAttribute("stroke", "currentColor");
    linea.setAttribute("fill", "none");
    linea.setAttribute("stroke-width", "0.8");
    linea.setAttribute("stroke-dasharray", "4 3");
    svg.appendChild(linea);
    hechas++;
  }
  return hechas;
}

function montarPatron(el) {
  if (el.dataset.montado) return;
  el.dataset.montado = "1";
  const D = window.Dictado;
  let datos;
  try {
    datos = JSON.parse(el.dataset.patronPiano || "{}");
  } catch (e) {
    console.error("[patrón de piano] datos ilegibles", e);
    return;
  }
  const destino = el.querySelector("[data-pp-partitura]");
  const estado = el.querySelector("[data-pp-estado]");
  const selTonalidad = el.querySelector("[data-pp-tonalidad]");
  const btnTocar = el.querySelector("[data-pp-tocar]");
  const btnParar = el.querySelector("[data-pp-parar]");
  const chkBucle = el.querySelector("[data-pp-bucle]");
  const chkClaqueta = el.querySelector("[data-pp-claqueta]");
  const selManos = el.querySelector("[data-pp-manos]");
  const inpTempo = el.querySelector("[data-pp-tempo]");
  const selDigitacion = el.querySelector("[data-pp-digitacion]");
  const urls = D.urlsDe(el);
  const decir = (texto) => { if (estado) estado.textContent = texto; };

  let idTonalidad = datos.tonalidad;
  let plan = null;
  let cargado = false;
  let enMarcha = false;
  let preparando = false; // un segundo clic en «Tocar» mientras se prepara no hace nada
  let pintado = "";
  let marcado = -2;

  function losCompases() {
    return compases(tonalidad(idTonalidad), datos.grados, patron(datos.patron));
  }

  // Lo que queda libre en la pantalla de clase (`.fa-pantalla`) para la
  // partitura: desde donde empieza su caja hasta el pie reservado a los botones.
  // null fuera de la clase, y también en un móvil: ahí meterlo todo en una
  // pantalla deja las notas diminutas, y es mejor deslizar.
  function hueco() {
    const pantalla = el.closest(".fa-pantalla");
    const caja = destino && destino.parentElement;
    if (!pantalla || !caja) return null;
    const px = (nodo, cual) => parseFloat(getComputedStyle(nodo)[cual]) || 0;
    const arriba = caja.getBoundingClientRect().top - pantalla.getBoundingClientRect().top + pantalla.scrollTop;
    const alto = pantalla.clientHeight - arriba - px(pantalla, "paddingBottom") - px(caja, "paddingTop") - px(caja, "paddingBottom");
    const ancho = el.clientWidth - px(caja, "paddingLeft") - px(caja, "paddingRight");
    return alto > 120 && el.clientWidth >= ANCHO_DE_CUATRO ? { ancho: Math.floor(ancho), alto: Math.floor(alto) } : null;
  }

  const OPCIONES = { responsive: "resize", add_classes: true, paddingtop: 0, paddingbottom: 0 };
  const DE_CLASE = { paddingleft: 8, paddingright: 8 };

  // Se mide pintando fuera de la vista, con las mismas opciones que el dibujo.
  function repartoDeClase(ABCJS, libre, p, digitacion) {
    const cs = losCompases();
    const toques = Math.max(...cs.map((c) => Math.max(c.derecha.length, c.izquierda.length)));
    const taller = document.createElement("div");
    taller.style.cssText = "position:absolute;left:-9999px;top:0;width:1400px;visibility:hidden";
    document.body.appendChild(taller);
    try {
      return aPantallaCompleta(libre, { compases: cs.length, toques, fijo: datos.porLinea }, (porLinea, staffwidth) => {
        const { texto } = escribirAbc(tonalidad(idTonalidad), datos.grados, p, { porLinea, digitacion });
        ABCJS.renderAbc(taller, texto, { ...OPCIONES, ...DE_CLASE, staffwidth });
        const v = taller.querySelector("svg").viewBox.baseVal;
        return { ancho: v.width, alto: v.height };
      });
    } finally {
      taller.remove();
    }
  }

  // En el proyector el patrón entero tiene que caber en la pantalla. Aquí solo
  // se dice la proporción de lo pintado; el tope de ancho lo pone la hoja de
  // estilos de la ficha con ella y con el alto de la ventana, así que no hay
  // que volver a medir cuando cambia la pantalla. abcjs guarda la proporción.
  function encajar() {
    const svg = destino && destino.querySelector("svg");
    const caja = svg && svg.viewBox ? svg.viewBox.baseVal : null;
    if (caja && caja.width && caja.height) el.style.setProperty("--pp-proporcion", (caja.width / caja.height).toFixed(4));
  }

  function pintar() {
    if (!destino) return;
    if (!destino.clientWidth) return; // escondido (otra diapositiva): se pinta al aparecer
    // El ancho del ejercicio, no el de la partitura: en clase esta puede ir
    // estrechada para caber, y decidir con ella haría repintar en bucle.
    let p;
    try {
      p = patron(datos.patron);
    } catch (e) {
      return decir("No se puede escribir este patrón: " + e.message);
    }
    const libre = hueco();
    let d = disposicion(el.clientWidth, datos.porLinea || p.porLinea, p.porLineaMovil);
    const digitacion = selDigitacion ? selDigitacion.value : "pulgar";
    const clave = [idTonalidad, d.porLinea, d.staffwidth, digitacion, libre ? libre.ancho + "x" + libre.alto : ""].join("|");
    if (clave === pintado) return;
    D.cargarScript(urls.abcjs, "ABCJS").then((ABCJS) => {
      try {
        if (libre) {
          d = repartoDeClase(ABCJS, libre, p, digitacion);
          el.style.setProperty("--pp-alto", libre.alto + "px");
        } else el.style.removeProperty("--pp-alto");
        const { texto, ottavas } = escribirAbc(tonalidad(idTonalidad), datos.grados, p, { porLinea: d.porLinea, digitacion });
        const [tune] = ABCJS.renderAbc(destino, texto, { ...OPCIONES, ...(libre ? DE_CLASE : {}), staffwidth: d.staffwidth });
        dibujarOttavas(tune, ottavas, destino.querySelector("svg"));
        pintado = clave;
        marcado = -2;
        encajar();
      } catch (e) {
        console.error("[patrón de piano]", e);
        decir("No se puede escribir este patrón: " + e.message);
      }
    }, () => decir("No se pudo cargar la partitura."));
  }

  function marcar(compas) {
    if (compas === marcado || !destino) return;
    marcado = compas;
    destino.querySelectorAll(".pp-suena").forEach((x) => x.classList.remove("pp-suena"));
    // Solo lo que se toca y su cifrado: la clave, el compás y el tempo llevan
    // también la clase del primer compás, y no son de él.
    if (compas >= 0) {
      const mm = ".abcjs-mm" + compas;
      const que = [".abcjs-note", ".abcjs-rest", ".abcjs-chord", ".abcjs-annotation"].map((c) => c + mm).join(", ");
      destino.querySelectorAll(que).forEach((x) => x.classList.add("pp-suena"));
    }
  }

  function mezcla(m) {
    const manos = selManos ? selManos.value : "";
    m.mezclar(new Map([
      [CANAL_DERECHA, { mudo: manos === "izquierda", ganancia: 1 }],
      [CANAL_IZQUIERDA, { mudo: manos === "derecha", ganancia: 1 }],
      [D.CANAL_CLAQUETA, { mudo: !!(chkClaqueta && !chkClaqueta.checked), ganancia: 1 }],
    ]));
  }

  // El tempo no rehace el MIDI: es la velocidad a la que lo lee el motor.
  function velocidad() {
    const pedido = inpTempo ? Number(inpTempo.value) : 0;
    if (!pedido || pedido < 30 || pedido > 240) return 1;
    return pedido / datos.tempo;
  }

  function alAvanzar(t) {
    if (!plan) return;
    const finDeLaPrimera = plan.inicio + plan.vuelta;
    if (chkBucle && !chkBucle.checked && t >= finDeLaPrimera) return parar("");
    if (t >= plan.duracion - 0.3) return parar("Terminado.");
    const compas = compasQueSuena(plan, t);
    marcar(compas);
    decir(compas < 0 ? "Cuenta…" : "Compás " + (compas + 1) + " de " + plan.compases);
  }

  async function tocar() {
    if (preparando) return;
    preparando = true;
    try {
      decir("Preparando…");
      if (!plan) plan = planPatron(losCompases(), { tempo: datos.tempo, claqueta: D.CLAQUETA, canalClaqueta: D.CANAL_CLAQUETA });
      const m = await D.elMotor(urls);
      D.tomarTurno(api);
      const ctx = D.contexto();
      if (ctx.state === "suspended") await ctx.resume();
      if (!cargado || m.__de !== el) {
        await m.cargar(D.aMidi(plan, { programa: 0, canales: [CANAL_DERECHA, CANAL_IZQUIERDA] }));
        m.__de = el;
        cargado = true;
      }
      mezcla(m);
      m.setUpdateInterval(0.1, alAvanzar);
      m.schedule({ rate: velocidad(), input: 0, active: true });
      enMarcha = true;
      if (btnParar) btnParar.hidden = false;
    } catch (e) {
      console.error("[patrón de piano]", e);
      decir("No se pudo tocar: " + e.message);
    } finally {
      preparando = false;
    }
  }

  // Al parar se devuelve el motor como estaba: es el mismo de los dictados, y
  // se quedaría con esta velocidad y con la claqueta o una mano apagadas.
  function parar(texto) {
    const m = D.motor();
    if (m && m.__de === el) {
      m.schedule({ active: false, rate: 1 });
      m.setUpdateInterval(1, () => {});
      m.mezclar(new Map([CANAL_DERECHA, CANAL_IZQUIERDA, D.CANAL_CLAQUETA].map((c) => [c, { mudo: false, ganancia: 1 }])));
    }
    enMarcha = false;
    D.soltarTurno(api);
    if (btnParar) btnParar.hidden = true;
    marcar(-1);
    decir(texto || "");
  }

  function conElMotorEnMarcha(hacer) {
    const m = D.motor();
    if (enMarcha && m && m.__de === el) hacer(m);
  }

  const api = { parar, plan: () => plan, tonalidad: () => idTonalidad };
  el.__patronPiano = api;

  if (selTonalidad) {
    selTonalidad.value = idTonalidad;
    selTonalidad.addEventListener("change", () => {
      if (enMarcha) parar("");
      idTonalidad = selTonalidad.value;
      plan = null;
      cargado = false;
      pintar();
    });
  }
  // La digitación solo se ofrece si el patrón la lleva.
  if (selDigitacion) {
    let conDedos = false;
    try {
      conDedos = patron(datos.patron).derecha.some(([que]) => que === "escala");
    } catch (e) {}
    const campo = selDigitacion.closest("[data-pp-campo-digitacion]") || selDigitacion;
    campo.hidden = !conDedos;
    selDigitacion.addEventListener("change", pintar);
  }
  if (btnTocar) btnTocar.addEventListener("click", tocar);
  if (btnParar) btnParar.addEventListener("click", () => parar(""));
  if (selManos) selManos.addEventListener("change", () => conElMotorEnMarcha(mezcla));
  if (chkClaqueta) chkClaqueta.addEventListener("change", () => conElMotorEnMarcha(mezcla));
  if (inpTempo) inpTempo.addEventListener("change", () => conElMotorEnMarcha((m) => m.schedule({ rate: velocidad() })));

  if (destino && typeof ResizeObserver !== "undefined") {
    let reloj = null;
    const vigia = new ResizeObserver(() => {
      clearTimeout(reloj);
      reloj = setTimeout(pintar, 150);
    });
    vigia.observe(destino);
    // En clase manda también el alto: girar la tableta o salir de pantalla completa.
    const pantalla = el.closest(".fa-pantalla");
    if (pantalla) vigia.observe(pantalla);
  }
  pintar();
}

export function montar(raiz) {
  (raiz || document).querySelectorAll("[data-patron-piano]").forEach(montarPatron);
}

if (typeof window !== "undefined") {
  window.PatronPiano = { montar, tonalidad, patron, compases, abc, escribirAbc, dibujarOttavas, planPatron, compasQueSuena, disposicion, aPantallaCompleta, nombreDeNota, TONALIDADES, PATRONES, MODOS };
}
