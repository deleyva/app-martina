// Partituras de las fichas (fase 134, 2026-12-04): un riff, un arpegio o un
// acompañamiento escrito nota a nota.
//
// Del servidor llega `{ instrumento, tex, tempo }`, con el alphaTex ya completo
// (`musica/services/partituras.py`). Lo pinta y lo toca alphaTab, el visor de
// Guitar Pro que la app ya lleva (`window.alphaTab`, lo carga la ficha antes
// que este fichero): pentagrama y tablatura para el ukelele, dos pentagramas
// para el piano.

const COLORES = {
  claro: { mainGlyphColor: "#000000", secondaryGlyphColor: "#00000064", scoreInfoColor: "#000000",
           staffLineColor: "#a5a5a5", barSeparatorColor: "#222211", barNumberColor: "#c80000" },
  oscuro: { mainGlyphColor: "#e5e7eb", secondaryGlyphColor: "#e5e7eb80", scoreInfoColor: "#e5e7eb",
            staffLineColor: "#6b7280", barSeparatorColor: "#9ca3af", barNumberColor: "#f87171" },
};

// Los ajustes de alphaTab para una partitura. `at` es el módulo (window.alphaTab).
export function ajustesDe(datos, at, { fuentes, banco, oscuro = false, grande = false } = {}) {
  return {
    core: { tex: false, fontDirectory: fuentes },
    player: {
      enablePlayer: true,
      enableCursor: true,
      enableUserInteraction: true,
      scrollMode: at.ScrollMode.Off,
      soundFont: banco,
    },
    display: {
      layoutMode: at.LayoutMode.Page,
      // El ukelele, con su tablatura debajo; el piano, solo pentagramas.
      staveProfile: datos.instrumento === "piano" ? at.StaveProfile.Score : at.StaveProfile.ScoreTab,
      scale: grande ? ESCALA_MINIMA : 1.1,
      resources: COLORES[oscuro ? "oscuro" : "claro"],
    },
    notation: {
      elements: { scoreTitle: false, scoreSubTitle: false, scoreArtist: false, scoreAlbum: false,
                  scoreWords: false, scoreMusic: false, scoreCopyright: false },
    },
  };
}

// La velocidad de reproducción que hace sonar la partitura al tempo pedido.
export function velocidad(pedido, escrito) {
  const p = Math.max(40, Math.min(200, parseInt(pedido, 10) || escrito));
  return escrito > 0 ? p / escrito : 1;
}

// A pantalla completa (fase 147): la escala siguiente para que el dibujo llene
// el hueco sin salirse. Con una sola línea crecen a la vez el ancho y el alto;
// con varias, al crecer se reparten en más líneas y el alto va con el cuadrado.
// Solo agranda: una partitura larga se queda como siempre y se desliza, que es
// mejor que encogerla para que quepa.
export const ESCALA_MINIMA = 1.5;
export const ESCALA_MAXIMA = 4;
export function escalaQueLlena(escala, dibujo, hueco) {
  const alto = hueco.alto / dibujo.alto;
  const factor = dibujo.lineas > 1 ? Math.sqrt(alto) : Math.min(alto, hueco.ancho / dibujo.ancho);
  return Math.max(ESCALA_MINIMA, Math.min(ESCALA_MAXIMA, Math.round(escala * factor * 0.96 * 100) / 100));
}

// --- Transporte (fase 135) ---------------------------------------------------
//
// El piano se transporta sumando semitonos. El ukelele no: su afinación es la
// que es, así que cada nota necesita un traste y una cuerda nuevos, y lo que
// baja del do de la tercera cuerda no existe. Por eso aquí se recalcula la
// digitación (la posición más baja posible) y se dice lo que no encaja.
//
// alphaTab numera las cuerdas al revés que la tablatura: su cuerda `s` es
// `afinacion[afinacion.length - s]`.

const MAYORES = ["Re♭", "La♭", "Mi♭", "Si♭", "Fa", "Do", "Sol", "Re", "La", "Mi", "Si", "Fa♯"];
const MENORES = ["Si♭", "Fa", "Do", "Sol", "Re", "La", "Mi", "Si", "Fa♯", "Do♯", "Sol♯", "Re♯"];

// Las doce tonalidades que se ofrecen, por quintas (de −5 a +6), en el modo de la partitura.
export function tonalidades(menor = false) {
  return (menor ? MENORES : MAYORES).map((n, i) => ({ quintas: i - 5, nombre: `${n} ${menor ? "menor" : "mayor"}` }));
}

// Los semitonos que hay de una armadura a otra, por el camino más corto (de −5 a +6).
export function semitonosEntre(quintasDe, quintasA) {
  const s = ((((quintasA - quintasDe) * 7) % 12) + 12) % 12;
  return s > 6 ? s - 12 : s;
}

function permutaciones(lista) {
  if (lista.length <= 1) return [lista];
  return lista.flatMap((x, i) => permutaciones([...lista.slice(0, i), ...lista.slice(i + 1)]).map((p) => [x, ...p]));
}

// Dónde se tocan las notas de un mismo golpe: [{ string, fret }] en el orden
// de `alturas`, con la posición más baja posible y una cuerda para cada nota.
// `null` si no caben (más notas que cuerdas, o alguna por debajo de todas).
//
// Una nota suelta no va a la cuerda reentrante (el sol agudo de la cuarta del
// ukelele) si cabe en las otras: una línea se toca seguida por las tres
// cuerdas que suben, y el sol es el del traste 3 de la segunda, no la cuarta
// al aire (petición de Jesús, 2026-12-04). Los acordes usan las cuatro.
export function recolocar(alturas, afinacion) {
  if (alturas.length === 1 && afinacion.length > 1 && afinacion[afinacion.length - 1] > afinacion[afinacion.length - 2]) {
    const sinReentrante = recolocarEn(alturas, afinacion, afinacion.map((_, i) => i + 1).slice(1));
    if (sinReentrante) return sinReentrante;
  }
  return recolocarEn(alturas, afinacion, afinacion.map((_, i) => i + 1));
}

function recolocarEn(alturas, afinacion, cuerdas) {
  if (!alturas.length || alturas.length > cuerdas.length) return alturas.length ? null : [];
  const alAire = (s) => afinacion[afinacion.length - s];
  let mejor = null;
  const elegir = (cs) => {
    const trastes = alturas.map((a, i) => a - alAire(cs[i]));
    if (trastes.some((t) => t < 0)) return;
    const coste = [Math.max(...trastes), trastes.reduce((x, y) => x + y, 0)];
    if (!mejor || coste[0] < mejor.coste[0] || (coste[0] === mejor.coste[0] && coste[1] < mejor.coste[1])) {
      mejor = { coste, pos: trastes.map((t, i) => ({ string: cs[i], fret: t })) };
    }
  };
  const vistas = new Set();
  for (const p of permutaciones(cuerdas)) {
    const cs = p.slice(0, alturas.length);
    const clave = cs.join();
    if (vistas.has(clave)) continue;
    vistas.add(clave);
    elegir(cs);
  }
  return mejor && mejor.pos;
}

// Cuántas octavas hay que subir para que la nota más grave exista en el instrumento.
export function octavasQueFaltan(masGrave, afinacion) {
  const suelo = Math.min(...afinacion);
  return masGrave >= suelo ? 0 : Math.ceil((suelo - masGrave) / 12);
}

function golpesDe(pentagrama) {
  return pentagrama.bars.flatMap((c) => c.voices.flatMap((v) => v.beats));
}

// Transporta el modelo de alphaTab en el sitio y devuelve qué ha pasado:
// { octavas, trasteMaximo, fuera }. `fuera` son los golpes que no caben.
export function transportarModelo(score, semitonos, quintas) {
  const informe = { octavas: 0, trasteMaximo: 0, fuera: 0 };
  for (const mb of score.masterBars || []) if ("keySignature" in mb) mb.keySignature = quintas;
  for (const pista of score.tracks) {
    for (const pentagrama of pista.staves) {
      if (pentagrama.isPercussion) continue;
      for (const c of pentagrama.bars) if ("keySignature" in c) c.keySignature = quintas;
      const afinacion = pentagrama.tuning || [];
      const golpes = golpesDe(pentagrama);
      if (!afinacion.length) {
        for (const g of golpes) for (const n of g.notes) {
          const v = n.octave * 12 + n.tone + semitonos;
          n.octave = Math.floor(v / 12);
          n.tone = ((v % 12) + 12) % 12;
        }
        continue;
      }
      const alAire = (s) => afinacion[afinacion.length - s];
      const altura = (n) => alAire(n.string) + n.fret + semitonos;
      const todas = golpes.flatMap((g) => g.notes.map(altura));
      if (!todas.length) continue;
      const sube = 12 * octavasQueFaltan(Math.min(...todas), afinacion);
      informe.octavas = Math.max(informe.octavas, sube / 12);
      for (const g of golpes) {
        if (!g.notes.length) continue;
        const pos = recolocar(g.notes.map((n) => altura(n) + sube), afinacion);
        if (!pos) { informe.fuera += 1; continue; }
        g.notes.forEach((n, i) => { n.string = pos[i].string; n.fret = pos[i].fret; });
        informe.trasteMaximo = Math.max(informe.trasteMaximo, ...pos.map((p) => p.fret));
      }
    }
  }
  return informe;
}

// Lo que se le dice a quien transporta, o "" si no hay nada que avisar.
export function avisoDe(informe) {
  const avisos = [];
  if (informe.octavas) avisos.push("En este tono baja más de lo que da el ukelele: va una octava más arriba.");
  if (informe.fuera) avisos.push(`${informe.fuera} ${informe.fuera === 1 ? "acorde no cabe" : "acordes no caben"} en este tono y se quedan como estaban.`);
  if (informe.trasteMaximo > 5) avisos.push(`La digitación llega al traste ${informe.trasteMaximo}.`);
  return avisos.join(" ");
}

// Lo que escribe el exportador de alphaTab, dejado como lo escribiría una
// persona: sin la cabecera que pone el servidor, un compás por línea y sin los
// valores por defecto. Es el texto que se enseña para retocar y el que se guarda.
const DE_SOBRA = [/^\\tuning\b/i, /^\\displaytranspose\b/i, /^\\accidentals auto$/i, /^\\ottava regular$/i,
                  /^\\simile none$/i, /^\\ts \(4 4\)$/i];
export function aCuerpo(exportado, { pentagramas = false } = {}) {
  const lineas = exportado.split("\n").map((l) => l.trim()).filter(Boolean);
  const variosPentagramas = lineas.filter((l) => /^\\staff\b/.test(l)).length > 1;
  const salida = [];
  let compas = [];
  let tempoVisto = false;
  const cerrar = (barra) => {
    if (compas.length || barra) salida.push([...compas, ...(barra ? ["|"] : [])].join(" "));
    compas = [];
  };
  for (let i = 0; i < lineas.length; i++) {
    const l = lineas[i];
    if (/^\\track\b/.test(l)) { while (i < lineas.length && lineas[i] !== "}") i++; continue; }
    if (/^\\staff\b/.test(l)) {
      const dentro = [];
      while (++i < lineas.length && lineas[i] !== "}") dentro.push(lineas[i]);
      cerrar(false);
      if (pentagramas || variosPentagramas) salida.push(`\\staff{${dentro.join(" ")}}`);
      continue;
    }
    if (/^\\tempo\b/i.test(l) && !tempoVisto) { tempoVisto = true; continue; }
    if (DE_SOBRA.some((r) => r.test(l))) continue;
    // La clave de sol es la que sale sola; en el piano se deja, que distingue las manos.
    if (!(pentagramas || variosPentagramas) && /^\\clef g2$/i.test(l)) continue;
    if (l === "|") { cerrar(true); continue; }
    // La dinámica y el instrumento que el exportador pone en la primera nota.
    compas.push(l.replace(/\{dy f( instrument \w+)?\}/, "").replace(/ instrument \w+\}/, "}"));
  }
  cerrar(false);
  return salida.join("\n");
}

// El alphaTex entero de lo que hay escrito en el editor: con la cabecera del
// servidor delante, salvo que el texto traiga la suya (las mismas marcas que
// mira `partituras.trae_cabecera`).
const MARCAS_DE_CABECERA = ["\\tempo", "\\tuning", "\\instrument", "\\title"];
export function texDe(cabecera, texto) {
  const t = (texto || "").trim();
  if (!cabecera || MARCAS_DE_CABECERA.some((m) => t.includes(m))) return t;
  return cabecera + "\n.\n" + t;
}

// Dónde está el fallo de un alphaTex que no se entiende, contado en las líneas
// que ve quien escribe (la cabecera del servidor ocupa las primeras). alphaTab
// lo guarda en el error de dentro; solo cuentan los de gravedad 2.
export function falloDe(error, lineasDeCabecera = 0) {
  const dentro = (error && (error.inner || error.innerError || error.cause)) || error || {};
  const lista = (d) => (!d ? [] : Array.isArray(d) ? d : d.items || Array.from(d));
  const fallos = ["lexerDiagnostics", "parserDiagnostics", "semanticDiagnostics"]
    .flatMap((k) => lista(dentro[k]))
    .filter((d) => d && d.severity === 2 && d.start);
  if (!fallos.length) return (error && error.message) || String(error);
  const f = fallos[0];
  const linea = Math.max(1, f.start.line - lineasDeCabecera);
  return `línea ${linea}, columna ${f.start.col}: ${f.message}`;
}

// La armadura con la que está escrita: { quintas, menor }.
export function armaduraDe(score) {
  const c = score.tracks[0] && score.tracks[0].staves[0] && score.tracks[0].staves[0].bars[0];
  const de = c && "keySignature" in c ? c : (score.masterBars || [])[0] || {};
  return { quintas: de.keySignature || 0, menor: de.keySignatureType === 1 };
}

// El alphaTex de `tex` llevado a otra armadura. `at` es el módulo.
export function transportarTex(at, tex, quintas, ajustes) {
  const lector = new at.importer.AlphaTexImporter();
  lector.initFromString(tex, ajustes);
  const score = lector.readScore();
  const informe = transportarModelo(score, semitonosEntre(armaduraDe(score).quintas, quintas), quintas);
  return { tex: new at.exporter.AlphaTexExporter().exportToString(score, ajustes), informe };
}

const apis = new Set();

function montarPartitura(el) {
  if (el.dataset.ptMontado) return;
  el.dataset.ptMontado = "1";
  const at = window.alphaTab;
  let datos;
  try { datos = JSON.parse(el.dataset.partitura); } catch (e) { return; }
  const q = (s) => el.querySelector(s);
  const lienzo = q("[data-pt-lienzo]");
  const estado = q("[data-pt-estado]");
  const btnTocar = q("[data-pt-tocar]");
  const btnParar = q("[data-pt-parar]");
  const inpTempo = q("[data-pt-tempo]");
  const bucle = q("[data-pt-bucle]");
  const selTono = q("[data-pt-tonalidad]");
  const aviso = q("[data-pt-aviso]");
  const guardar = q("[data-pt-guardar]");
  const editor = q(".fa-editar textarea[name=tex]");
  if (!at || !lienzo) {
    if (estado) estado.textContent = "No se ha podido cargar el visor de partituras.";
    return;
  }
  // La caja de la partitura es blanca con los dos temas (`.fa-partitura`):
  // la tinta va siempre en oscuro, o con el tema oscuro no se lee.
  const api = new at.AlphaTabApi(lienzo, ajustesDe(datos, at, {
    fuentes: el.dataset.fuentes,
    banco: el.dataset.banco,
    grande: !!el.closest(".fa-clase"),
  }));
  apis.add(api);
  let lista = false;

  // En clase, tan grande como quepa. Se pinta, se mide y se vuelve a pintar:
  // como mucho cuatro veces, y solo cuando cambia la partitura o la pantalla.
  const pantalla = el.closest(".fa-pantalla");
  if (pantalla) {
    let para = "";
    let intentos = 0;
    api.scoreLoaded.on(() => { para = ""; });
    api.postRenderFinished.on(() => {
      const px = (nodo, cual) => parseFloat(getComputedStyle(nodo)[cual]) || 0;
      const arriba = lienzo.getBoundingClientRect().top - pantalla.getBoundingClientRect().top + pantalla.scrollTop;
      const hueco = {
        ancho: lienzo.clientWidth,
        alto: pantalla.clientHeight - arriba - px(pantalla, "paddingBottom") - px(el, "paddingBottom"),
      };
      const cajas = (api.boundsLookup && api.boundsLookup.staffSystems) || [];
      // En un móvil, como siempre: mejor deslizar que leer diminuto.
      if (hueco.alto < 120 || hueco.ancho < 560 || !cajas.length) return;
      const clave = hueco.ancho + "x" + Math.round(hueco.alto);
      if (clave !== para) { para = clave; intentos = 0; }
      const dibujo = {
        lineas: cajas.length,
        ancho: Math.max(...cajas.map((s) => s.visualBounds.x + s.visualBounds.w)),
        alto: lienzo.scrollHeight,
      };
      const escala = api.settings.display.scale;
      const seSale = dibujo.alto > hueco.alto || dibujo.ancho > hueco.ancho;
      if (intentos >= 4 || (intentos > 0 && !seSale)) return;
      intentos += 1;
      const nueva = escalaQueLlena(escala, dibujo, hueco);
      if (Math.abs(nueva - escala) < 0.03) return;
      api.settings.display.scale = nueva;
      api.updateSettings();
      api.render();
    });
  }

  api.error.on((e) => {
    // Un alphaTex mal escrito: se dice aquí, donde lo ve quien lo escribió.
    if (estado) estado.textContent = "Esta partitura no se puede dibujar: " + ((e && e.message) || e);
    el.classList.add("fa-pt-rota");
  });
  api.playerReady.on(() => { lista = true; if (btnTocar) btnTocar.disabled = false; });
  api.playerStateChanged.on((e) => {
    const sonando = e.state === 1;
    if (btnTocar) btnTocar.hidden = sonando;
    if (btnParar) btnParar.hidden = !sonando;
  });

  if (btnTocar) {
    btnTocar.disabled = true;
    btnTocar.addEventListener("click", () => {
      if (!lista) return;
      // Una sola sonando en toda la página.
      apis.forEach((otra) => { if (otra !== api) otra.stop(); });
      api.playbackSpeed = velocidad(inpTempo && inpTempo.value, datos.tempo);
      api.isLooping = !!(bucle && bucle.checked);
      api.play();
    });
  }
  if (btnParar) btnParar.addEventListener("click", () => api.stop());
  if (inpTempo) inpTempo.addEventListener("change", () => { api.playbackSpeed = velocidad(inpTempo.value, datos.tempo); });
  if (bucle) bucle.addEventListener("change", () => { api.isLooping = bucle.checked; });

  // Transporte: lo que elige quien mira no se guarda. Quien edita puede
  // dejarlo escrito con «Guardar en este tono».
  let original = null;
  api.scoreLoaded.on((score) => {
    if (original || !selTono) return;
    original = armaduraDe(score);
    selTono.innerHTML = tonalidades(original.menor)
      .map((t) => `<option value="${t.quintas}" ${t.quintas === original.quintas ? "selected" : ""}>${t.nombre}</option>`)
      .join("");
    selTono.disabled = false;
  });
  if (selTono) {
    selTono.addEventListener("change", () => {
      api.stop();
      const quintas = parseInt(selTono.value, 10);
      const enOriginal = !original || quintas === original.quintas;
      if (aviso) aviso.textContent = "";
      if (guardar) guardar.hidden = true;
      if (enOriginal) {
        if (editor) editor.value = datos.cuerpo;
        api.tex(datos.tex);
        return;
      }
      try {
        const r = transportarTex(at, datos.tex, quintas, api.settings);
        // Con la cabecera del servidor, el texto vuelve a ser solo las notas.
        const cuerpo = datos.cabecera ? aCuerpo(r.tex, { pentagramas: datos.instrumento === "piano" }) : r.tex;
        if (aviso) aviso.textContent = avisoDe(r.informe);
        if (guardar) {
          guardar.hidden = false;
          guardar.querySelector("[name=tex]").value = cuerpo;
        }
        // El texto de «Editar la partitura» sigue al tono que se ve: ahí se
        // retoca la digitación, y solo queda fijo al guardar.
        if (editor) editor.value = cuerpo;
        api.tex(datos.cabecera ? datos.cabecera + "\n.\n" + cuerpo : cuerpo);
      } catch (e) {
        if (aviso) aviso.textContent = "No se ha podido transportar: " + ((e && e.message) || e);
        selTono.value = String(original.quintas);
      }
    });
  }

  // Fase 136: la partitura se va dibujando mientras se escribe. El texto se
  // lee antes de pintarlo: si a medias no se entiende, se dice debajo y se
  // queda a la vista el último dibujo bueno.
  if (editor) {
    const nota = document.createElement("div");
    nota.className = "fa-aviso-suave";
    nota.setAttribute("aria-live", "polite");
    nota.dataset.ptEdicion = "";
    editor.insertAdjacentElement("afterend", nota);
    let espera = null;
    const pintar = () => {
      const tex = texDe(datos.cabecera, editor.value);
      if (!editor.value.trim()) { nota.textContent = ""; return; }
      try {
        const lector = new at.importer.AlphaTexImporter();
        lector.initFromString(tex, api.settings);
        lector.readScore();
      } catch (e) {
        nota.textContent = "Así todavía no se puede dibujar. En la " + falloDe(e, tex === editor.value.trim() ? 0 : 2);
        return;
      }
      nota.textContent = "";
      el.classList.remove("fa-pt-rota");
      if (estado) estado.textContent = "";
      api.stop();
      api.tex(tex);
    };
    editor.addEventListener("input", () => {
      clearTimeout(espera);
      espera = setTimeout(pintar, 350);
    });
  }

  api.tex(datos.tex);
}

export function montar(raiz) {
  (raiz || document).querySelectorAll("[data-partitura]").forEach(montarPartitura);
}

if (typeof window !== "undefined") {
  window.Partitura = { montar, ajustesDe, velocidad, escalaQueLlena, transportarTex, transportarModelo, recolocar, aCuerpo, texDe };
}
