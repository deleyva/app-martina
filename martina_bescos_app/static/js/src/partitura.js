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

  api.tex(datos.tex);
}

export function montar(raiz) {
  (raiz || document).querySelectorAll("[data-partitura]").forEach(montarPartitura);
}

if (typeof window !== "undefined") {
  window.Partitura = { montar, ajustesDe, velocidad };
}
