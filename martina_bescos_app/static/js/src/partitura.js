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
      scale: grande ? 1.5 : 1.1,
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
export function recolocar(alturas, afinacion) {
  const cuerdas = afinacion.map((_, i) => i + 1);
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
  if (!at || !lienzo) {
    if (estado) estado.textContent = "No se ha podido cargar el visor de partituras.";
    return;
  }
  const oscuro = document.documentElement.getAttribute("data-theme") === "dark";
  const api = new at.AlphaTabApi(lienzo, ajustesDe(datos, at, {
    fuentes: el.dataset.fuentes,
    banco: el.dataset.banco,
    oscuro,
    grande: !!el.closest(".fa-clase"),
  }));
  apis.add(api);
  let lista = false;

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
      if (enOriginal) { api.tex(datos.tex); return; }
      try {
        const r = transportarTex(at, datos.tex, quintas, api.settings);
        if (aviso) aviso.textContent = avisoDe(r.informe);
        if (guardar) {
          guardar.hidden = false;
          guardar.querySelector("[name=tex]").value = r.tex;
        }
        api.tex(r.tex);
      } catch (e) {
        if (aviso) aviso.textContent = "No se ha podido transportar: " + ((e && e.message) || e);
        selTono.value = String(original.quintas);
      }
    });
  }

  api.tex(datos.tex);
}

export function montar(raiz) {
  (raiz || document).querySelectorAll("[data-partitura]").forEach(montarPartitura);
}

if (typeof window !== "undefined") {
  window.Partitura = { montar, ajustesDe, velocidad, transportarTex, transportarModelo, recolocar };
}
