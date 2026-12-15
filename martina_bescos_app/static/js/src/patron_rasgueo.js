// Rasgueos de ukelele de las fichas (fase 132, 2026-12-04).
//
// Un rasgueo es un ejercicio de ficha gemelo del patrón de piano: guarda la
// progresión en grados, el patrón (un compás de flechas), la tonalidad y el
// tempo. Del servidor llega ya resuelto lo que pide saber armonía:
//
//   { grados: ["I","IV"], gu: "v . v ^ . ^ v ^", compas: "4/4", tonalidad: "C",
//     tempo: 96, acordes: { C: ["C","F"], G: ["G","C"], … } }
//
// Aquí se pinta con lo que ya había: los diagramas de `diagramas_acordes.js` y
// la rejilla de `ritmos.js` (voz GU). El sonido sale del diagrama: cada
// posición de la base de acordes trae las notas de sus cuatro cuerdas, así que
// lo que suena es lo que se ve.

import { parsearRitmo, svgRitmo, ponerEstilos, GEOMETRIA } from "./ritmos.js";
import { cargarBase, diagrama, analizar, posicionDeBase } from "./diagramas_acordes.js";

// El texto que entiende la rejilla, a partir de lo que guarda el catálogo.
export function textoDeRitmo(datos) {
  return `compás: ${datos.compas || "4/4"}\ntempo: ${datos.tempo || 80}\nGU: ${datos.gu || ""}`;
}

// Las frecuencias de las cuerdas que suenan en una posición de la base
// (sol-do-mi-la, de la cuarta a la primera). `midi` viene en la propia base.
export function frecuenciasDe(pos) {
  if (!pos || !Array.isArray(pos.midi)) return [];
  return pos.midi.map((m) => 440 * 2 ** ((m - 69) / 12));
}

// Los acordes de la progresión en una tonalidad, y los distintos, en orden de
// aparición: son los diagramas que hay que saber.
export function acordesEn(datos, tonalidad) {
  const lista = (datos.acordes && datos.acordes[tonalidad]) || [];
  return { lista, distintos: [...new Set(lista)] };
}

// Qué paso y qué compás tocan en el paso n-ésimo desde que se empezó.
export function dondeEsta(n, pasos, compases) {
  return { paso: n % pasos, compas: compases ? Math.floor(n / pasos) % compases : 0 };
}

// --- Sonido ------------------------------------------------------------------

let audio = null;
function contexto() {
  if (!audio) audio = new (window.AudioContext || window.webkitAudioContext)();
  if (audio.state === "suspended") audio.resume();
  return audio;
}

let ruido = null;
function apagado(ctx, t, volumen) {
  if (!ruido) {
    ruido = ctx.createBuffer(1, Math.floor(ctx.sampleRate * 0.08), ctx.sampleRate);
    const d = ruido.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  }
  const s = ctx.createBufferSource();
  s.buffer = ruido;
  const filtro = ctx.createBiquadFilter();
  filtro.type = "bandpass";
  filtro.frequency.value = 1800;
  const g = ctx.createGain();
  g.gain.setValueAtTime(volumen, t);
  g.gain.exponentialRampToValueAtTime(0.001, t + 0.06);
  s.connect(filtro).connect(g).connect(ctx.destination);
  s.start(t);
  s.stop(t + 0.08);
}

// Un rasgueo: las cuerdas una detrás de otra, de la cuarta a la primera hacia
// abajo y al revés hacia arriba.
function rasguear(ctx, t, frecuencias, haciaArriba, volumen) {
  const orden = haciaArriba ? [...frecuencias].reverse() : frecuencias;
  orden.forEach((f, i) => {
    const t0 = t + i * 0.012;
    const o = ctx.createOscillator();
    o.type = "triangle";
    o.frequency.setValueAtTime(f, t0);
    const g = ctx.createGain();
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(volumen, t0 + 0.004);
    g.gain.exponentialRampToValueAtTime(0.001, t0 + 0.45);
    o.connect(g).connect(ctx.destination);
    o.start(t0);
    o.stop(t0 + 0.5);
  });
}

// Uno solo sonando en toda la página.
let sonando = null;
function parar() {
  if (!sonando) return;
  clearInterval(sonando.reloj);
  sonando.alParar();
  sonando = null;
}

// --- Montaje -----------------------------------------------------------------

const CSS = `
.fa-rasgueo .cpd-tira { display: flex; flex-wrap: wrap; gap: 10px 16px; margin: .5rem 0 .75rem; }
.fa-rasgueo .cpd { margin: 0; text-align: center; font-weight: 700; font-size: 13px; }
.fa-rasgueo .cpd figcaption { margin-bottom: 2px; }
.fa-rasgueo .cpd-dedo { fill: var(--color-base-100, #fff); }
.fa-rasgueo .cpd-sin span { display: block; font-weight: 400; font-size: 11px; opacity: .6; padding-top: 1.5em; }
.fa-pr-compases { display: flex; flex-wrap: wrap; gap: .4rem; margin-bottom: .75rem; }
.fa-pr-compas { min-width: 4.2rem; border: 1px solid rgba(127,127,127,.45); border-radius: .5rem; padding: .3rem .6rem; text-align: center; }
.fa-pr-compas b { display: block; font-size: 1.3rem; line-height: 1.2; }
.fa-pr-compas span { font-size: .8rem; opacity: .7; }
.fa-pr-compas.fa-actual { background: #2563eb; border-color: #2563eb; color: #fff; }
.fa-clase .fa-pr-compas b { font-size: 2.2rem; }
.fa-clase .fa-pr-compas span { font-size: 1.1rem; }
.fa-clase .fa-rasgueo .rt-svg { font-size: 1.35em; }
/* A pantalla completa (fase 147): el diagrama, los compases y las flechas se
   reparten el alto de la pantalla de clase (cqh: centésimas de su alto). */
.fa-pantalla .fa-rasgueo .cpd-tira { justify-content: center; gap: 1.5cqh 4cqw; margin: 1cqh 0 0; }
.fa-pantalla .fa-rasgueo .cpd { font-size: clamp(1.1rem, 4.5cqh, 3rem); line-height: 1.1; }
.fa-pantalla .fa-rasgueo .cpd svg { display: block; margin: 0 auto; width: auto; height: clamp(5.75rem, min(24cqh, 34cqw), 24rem); }
/* El proyector es negro y el punto, blanco: el número del dedo va en negro. */
.fa-con-botones .fa-rasgueo .cpd-dedo { fill: #000; }
.fa-pantalla .fa-pr-compases { display: grid; grid-template-columns: repeat(var(--pr-columnas, 4), minmax(0, 1fr)); gap: 1cqh 1cqw; margin: 2cqh 0; }
.fa-pantalla .fa-pr-compas { min-width: 0; padding: .6cqh .4rem; }
.fa-pantalla .fa-pr-compas b { font-size: clamp(1.6rem, min(7.5cqh, 8cqw), 5rem); line-height: 1.1; }
.fa-pantalla .fa-pr-compas span { font-size: clamp(.9rem, 2.6cqh, 1.6rem); }
.fa-pantalla .fa-rasgueo .rt-rejilla { display: flex; justify-content: center; }
.fa-pantalla .fa-rasgueo .rt-svg { flex: none; width: min(100%, calc(clamp(6rem, 29cqh, 26rem) * var(--pr-proporcion, 4))) !important; height: auto; }
`;
function estilos() {
  ponerEstilos();
  if (document.getElementById("pr-estilos")) return;
  const st = document.createElement("style");
  st.id = "pr-estilos";
  st.textContent = CSS;
  document.head.appendChild(st);
}

function escapar(t) {
  return String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

// El dibujo de ritmos sin su columna de la izquierda, con un margen para que la
// primera raya se vea entera.
export function recortarEtiqueta(viewBox, margen = 4) {
  const [x, y, ancho, alto] = viewBox.split(" ").map(Number);
  const izquierda = GEOMETRIA.ETIQUETA - margen;
  return [x + izquierda, y, ancho - izquierda + margen, alto];
}

// Los compases en clase: en una fila hasta ocho; de ahí en adelante, de cuatro en
// cuatro, como se escribe un blues.
export function columnas(n) {
  return n > 8 ? 4 : Math.max(1, n);
}

function montarRasgueo(el) {
  if (el.dataset.prMontado) return;
  el.dataset.prMontado = "1";
  let datos;
  try { datos = JSON.parse(el.dataset.patronRasgueo); } catch (e) { return; }
  estilos();

  const q = (s) => el.querySelector(s);
  const tira = q("[data-pr-diagramas]");
  const cajaCompases = q("[data-pr-compases]");
  const rejilla = q("[data-pr-rejilla]");
  const estado = q("[data-pr-estado]");
  const btnTocar = q("[data-pr-tocar]");
  const btnParar = q("[data-pr-parar]");
  const selTonalidad = q("[data-pr-tonalidad]");
  const inpTempo = q("[data-pr-tempo]");

  const patron = parsearRitmo(textoDeRitmo(datos));
  if (patron.errores.length) {
    rejilla.innerHTML = `<div class="rt-error">Este rasgueo no se puede dibujar:\n${patron.errores.map(escapar).join("\n")}</div>`;
    if (btnTocar) btnTocar.disabled = true;
    return;
  }
  rejilla.innerHTML = svgRitmo(patron);
  const cursor = rejilla.querySelector(".rt-cursor");
  // En clase sobra la columna «GU · Guitarra / ukelele»: hay una sola voz, y sin
  // ella las flechas salen el doble de grandes.
  const pantalla = el.closest(".fa-pantalla");
  if (pantalla) {
    const svg = rejilla.querySelector("svg");
    const v = recortarEtiqueta(svg.getAttribute("viewBox"));
    svg.setAttribute("viewBox", v.join(" "));
    el.style.setProperty("--pr-proporcion", (v[2] / v[3]).toFixed(4));
    el.style.setProperty("--pr-columnas", columnas(datos.grados.length));
  }

  let tonalidad = (selTonalidad && selTonalidad.value) || datos.tonalidad;
  let indice = null;       // la base de acordes, cuando llegue
  let frecuencias = [];    // por compás

  function pintar() {
    const { lista, distintos } = acordesEn(datos, tonalidad);
    cajaCompases.innerHTML = lista
      .map((a, i) => `<div class="fa-pr-compas" data-pr-compas="${i}"><b>${escapar(a)}</b><span>${escapar(datos.grados[i] || "")}</span></div>`)
      .join("");
    tira.innerHTML = distintos.map((a) => diagrama(a, "ukelele", indice, null)).join("");
    frecuencias = lista.map((a) => {
      const analizado = analizar(a);
      return frecuenciasDe(indice && analizado ? posicionDeBase(indice, analizado) : null);
    });
  }
  pintar();
  cargarBase(el.dataset.dbUkelele).then((i) => { indice = i; pintar(); }).catch(() => {
    if (estado) estado.textContent = "No se han podido cargar los diagramas.";
  });

  function marcar(compas) {
    cajaCompases.querySelectorAll(".fa-actual").forEach((c) => c.classList.remove("fa-actual"));
    if (compas === null) return;
    const caja = cajaCompases.querySelector(`[data-pr-compas="${compas}"]`);
    if (caja) caja.classList.add("fa-actual");
  }

  function tocar() {
    parar();
    const ctx = contexto();
    const compases = datos.grados.length || 1;
    const tempo = () => Math.max(40, Math.min(200, parseInt(inpTempo && inpTempo.value, 10) || datos.tempo));
    const e = { n: 0, siguiente: ctx.currentTime + 0.1, cola: [] };
    e.alParar = () => {
      cursor.setAttribute("opacity", "0");
      marcar(null);
      if (estado) estado.textContent = "";
      if (btnTocar) btnTocar.hidden = false;
      if (btnParar) btnParar.hidden = true;
    };
    e.reloj = setInterval(() => {
      if (!el.isConnected) { parar(); return; }
      while (e.siguiente < ctx.currentTime + 0.12) {
        const d = dondeEsta(e.n, patron.pasos, compases);
        const g = patron.voces[0].golpes[d.paso];
        const f = frecuencias[d.compas] || [];
        if (g === 1 || g === 2) apagado(ctx, e.siguiente, 0.25);
        else if (g && f.length) rasguear(ctx, e.siguiente, f, g === 5, g === 4 ? 0.2 : 0.12);
        e.cola.push({ ...d, t: e.siguiente });
        e.n += 1;
        e.siguiente += 60 / tempo() / patron.porPulso;
      }
      while (e.cola.length > 1 && e.cola[1].t <= ctx.currentTime) e.cola.shift();
      const ahora = e.cola[0];
      if (ahora && ahora.t <= ctx.currentTime) {
        cursor.setAttribute("x", GEOMETRIA.ETIQUETA + ahora.paso * GEOMETRIA.CELDA);
        cursor.setAttribute("opacity", "0.35");
        marcar(ahora.compas);
        const { lista } = acordesEn(datos, tonalidad);
        if (estado) estado.textContent = `Compás ${ahora.compas + 1} de ${compases}${lista[ahora.compas] ? " · " + lista[ahora.compas] : ""}`;
      }
    }, 25);
    sonando = e;
    if (btnTocar) btnTocar.hidden = true;
    if (btnParar) btnParar.hidden = false;
  }

  if (btnTocar) btnTocar.addEventListener("click", tocar);
  if (btnParar) btnParar.addEventListener("click", parar);
  if (selTonalidad) {
    selTonalidad.addEventListener("change", () => {
      tonalidad = selTonalidad.value;
      pintar();
    });
  }
}

export function montar(raiz) {
  (raiz || document).querySelectorAll("[data-patron-rasgueo]").forEach(montarRasgueo);
}

if (typeof window !== "undefined") {
  window.PatronRasgueo = { montar, textoDeRitmo, frecuenciasDe, acordesEn, dondeEsta };
}
