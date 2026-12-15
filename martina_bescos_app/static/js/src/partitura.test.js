// Partituras de las fichas (fase 134).
import { describe, expect, test } from "bun:test";

import { ESCALA_MAXIMA, ESCALA_MINIMA, ajustesDe, escalaQueLlena, velocidad } from "./partitura.js";

const at = {
  ScrollMode: { Off: 0 },
  LayoutMode: { Page: 0 },
  StaveProfile: { Score: 2, ScoreTab: 1 },
};

test("el ukelele sale con tablatura y el piano solo con pentagramas", () => {
  expect(ajustesDe({ instrumento: "ukelele" }, at).display.staveProfile).toBe(at.StaveProfile.ScoreTab);
  expect(ajustesDe({ instrumento: "piano" }, at).display.staveProfile).toBe(at.StaveProfile.Score);
});

test("el texto se le da a mano, y suena con el banco que ya sirve la app", () => {
  const a = ajustesDe({ instrumento: "piano" }, at, { fuentes: "/f/", banco: "/b.sf2" });
  expect(a.core).toEqual({ tex: false, fontDirectory: "/f/" });
  expect(a.player.soundFont).toBe("/b.sf2");
  expect(a.player.enablePlayer).toBe(true);
  // No arrastra la página al terminar de dibujar.
  expect(a.player.scrollMode).toBe(at.ScrollMode.Off);
});

test("en clase se ve más grande, y con el tema oscuro, clara", () => {
  expect(ajustesDe({}, at, { grande: true }).display.scale).toBeGreaterThan(ajustesDe({}, at).display.scale);
  expect(ajustesDe({}, at, { oscuro: true }).display.resources.mainGlyphColor).toBe("#e5e7eb");
  expect(ajustesDe({}, at).display.resources.mainGlyphColor).toBe("#000000");
});

test("la velocidad lleva la partitura al tempo pedido, dentro de lo que se puede tocar", () => {
  expect(velocidad("80", 80)).toBe(1);
  expect(velocidad("120", 80)).toBe(1.5);
  expect(velocidad("", 90)).toBe(1);
  expect(velocidad("10", 80)).toBe(0.5);
  expect(velocidad("999", 100)).toBe(2);
  expect(velocidad("80", 0)).toBe(1);
});

// --- Transporte (fase 135) ---------------------------------------------------
import { aCuerpo, armaduraDe, avisoDe, octavasQueFaltan, recolocar, semitonosEntre, tonalidades, transportarModelo } from "./partitura.js";

// La afinación como la da alphaTab: de la primera cuerda a la cuarta. Su
// cuerda 1 es la cuarta de la tablatura (sol), y la 4, la primera (la).
const UKE = [69, 64, 60, 67];

test("las doce tonalidades, en el modo de la partitura", () => {
  const mayores = tonalidades();
  expect(mayores.length).toBe(12);
  expect(mayores.find((t) => t.quintas === 0).nombre).toBe("Do mayor");
  expect(mayores.find((t) => t.quintas === 1).nombre).toBe("Sol mayor");
  expect(mayores.find((t) => t.quintas === -3).nombre).toBe("Mi♭ mayor");
  expect(tonalidades(true).find((t) => t.quintas === 0).nombre).toBe("La menor");
  expect(tonalidades(true).find((t) => t.quintas === 2).nombre).toBe("Si menor");
});

test("de una armadura a otra por el camino más corto", () => {
  expect(semitonosEntre(0, 1)).toBe(-5); // de Do a Sol, una cuarta abajo
  expect(semitonosEntre(1, 0)).toBe(5);
  expect(semitonosEntre(1, 3)).toBe(2); // de Sol a La
  expect(semitonosEntre(1, -1)).toBe(-2); // de Sol a Fa
  expect(semitonosEntre(0, 6)).toBe(6);
  expect(semitonosEntre(2, 2)).toBe(0);
  for (let a = -5; a <= 6; a++) for (let b = -5; b <= 6; b++) {
    const s = semitonosEntre(a, b);
    expect(s).toBeGreaterThanOrEqual(-5);
    expect(s).toBeLessThanOrEqual(6);
    // Ida y vuelta se anulan, salvo el tritono, que es el mismo por los dos lados.
    expect((s + semitonosEntre(b, a) + 24) % 12).toBe(0);
  }
});

test("una nota suelta va a la posición más baja", () => {
  // El sol es el del traste 3 de la segunda, no la cuarta al aire: una línea no salta a la cuerda reentrante.
  expect(recolocar([67], UKE)).toEqual([{ string: 3, fret: 3 }]);
  expect(recolocar([68], UKE)).toEqual([{ string: 3, fret: 4 }]);
  expect(recolocar([69], UKE)).toEqual([{ string: 4, fret: 0 }]); // la: primera al aire
  // En una guitarra no hay cuerda reentrante: nada cambia.
  expect(recolocar([40], [64, 59, 55, 50, 45, 40])).toEqual([{ string: 1, fret: 0 }]);
  expect(recolocar([60], UKE)).toEqual([{ string: 2, fret: 0 }]); // do: tercera al aire
  expect(recolocar([66], UKE)).toEqual([{ string: 3, fret: 2 }]); // fa sostenido: segunda, traste 2
  expect(recolocar([72], UKE)).toEqual([{ string: 4, fret: 3 }]); // do agudo: primera, traste 3
  expect(recolocar([59], UKE)).toBe(null); // por debajo del do no hay nada
  expect(recolocar([], UKE)).toEqual([]);
});

test("un acorde da una cuerda a cada nota y suena lo mismo", () => {
  const alAire = (s) => UKE[UKE.length - s];
  for (const acorde of [[67, 60, 64, 72], [69, 62, 66, 69], [65, 60, 69], [60, 64]]) {
    const pos = recolocar(acorde, UKE);
    expect(new Set(pos.map((p) => p.string)).size).toBe(acorde.length);
    expect(pos.map((p) => alAire(p.string) + p.fret)).toEqual(acorde);
  }
  // Do mayor al aire sale como se toca: 0 0 0 3.
  expect(recolocar([67, 60, 64, 72], UKE).map((p) => p.fret)).toEqual([0, 0, 0, 3]);
  // Dos notas que solo caben en la misma cuerda, o cinco notas: no cabe.
  expect(recolocar([60, 61], UKE)).toBe(null);
  expect(recolocar([60, 64, 67, 69, 72], UKE)).toBe(null);
});

test("lo que baja del do sube las octavas que hagan falta", () => {
  expect(octavasQueFaltan(60, UKE)).toBe(0);
  expect(octavasQueFaltan(59, UKE)).toBe(1);
  expect(octavasQueFaltan(48, UKE)).toBe(1);
  expect(octavasQueFaltan(47, UKE)).toBe(2);
});

function partitura(afinacion, golpes) {
  const compas = { keySignature: 1, keySignatureType: 0, voices: [{ beats: golpes.map((notes) => ({ notes })) }] };
  return { masterBars: [{}], tracks: [{ staves: [{ tuning: afinacion, bars: [compas] }] }] };
}

test("el bajo de Stand by Me, de Sol a La, recalcula los trastes", () => {
  // sol (4ª al aire), re (3ª traste 2), fa sostenido (2ª traste 2), y un silencio.
  const s = partitura(UKE, [[{ string: 1, fret: 0 }], [], [{ string: 2, fret: 2 }], [{ string: 3, fret: 2 }]]);
  expect(armaduraDe(s)).toEqual({ quintas: 1, menor: false });
  const informe = transportarModelo(s, semitonosEntre(1, 3), 3);
  const notas = s.tracks[0].staves[0].bars[0].voices[0].beats.map((b) => b.notes[0]);
  // la (1ª al aire), mi (2ª al aire) y sol sostenido (2ª traste 4, no la 4ª traste 1).
  expect(notas).toEqual([{ string: 4, fret: 0 }, undefined, { string: 3, fret: 0 }, { string: 3, fret: 4 }]);
  expect(informe).toEqual({ octavas: 0, trasteMaximo: 4, fuera: 0 });
  expect(s.tracks[0].staves[0].bars[0].keySignature).toBe(3);
  expect(avisoDe(informe)).toBe("");
});

test("si baja del do, sube una octava entera y lo dice", () => {
  const s = partitura(UKE, [[{ string: 1, fret: 0 }], [{ string: 2, fret: 0 }]]); // sol y do
  const informe = transportarModelo(s, -2, -1); // a Fa: el do bajaría a si bemol
  const notas = s.tracks[0].staves[0].bars[0].voices[0].beats.map((b) => b.notes[0]);
  expect(notas).toEqual([{ string: 4, fret: 8 }, { string: 4, fret: 1 }]); // fa agudo y si bemol
  expect(informe).toEqual({ octavas: 1, trasteMaximo: 8, fuera: 0 });
  expect(avisoDe(informe)).toContain("una octava más arriba");
  expect(avisoDe(informe)).toContain("traste 8");
});

test("el piano solo suma semitonos y cruza de octava", () => {
  const s = partitura([], [[{ octave: 3, tone: 7 }], [{ octave: 3, tone: 0 }, { octave: 3, tone: 11 }]]);
  const informe = transportarModelo(s, -4, -3);
  const notas = s.tracks[0].staves[0].bars[0].voices[0].beats.flatMap((b) => b.notes);
  expect(notas).toEqual([{ octave: 3, tone: 3 }, { octave: 2, tone: 8 }, { octave: 3, tone: 7 }]);
  expect(informe).toEqual({ octavas: 0, trasteMaximo: 0, fuera: 0 });
});

test("sin mover nada, un acorde se queda donde estaba; y los avisos se dicen en plural", () => {
  const s = partitura(UKE, [[{ string: 2, fret: 0 }, { string: 3, fret: 0 }, { string: 1, fret: 0 }, { string: 4, fret: 0 }]]);
  const informe = transportarModelo(s, 0, 1);
  expect(informe).toEqual({ octavas: 0, trasteMaximo: 0, fuera: 0 });
  expect(avisoDe({ octavas: 0, trasteMaximo: 3, fuera: 2 })).toBe("2 acordes no caben en este tono y se quedan como estaban.");
});

test("lo que exporta alphaTab vuelve a ser un texto de persona: ukelele", () => {
  const exportado = [
    '\\track "" {', "  volume 15", "  balance 8", "  instrument acousticguitarnylon", "}",
    "  \\staff {", "    score", "    tabs", "  }",
    "    \\tuning (A4 E4 C4 G4)", "    \\displaytranspose 0", "    \\ts (4 4)", "    \\tempo 120",
    "    \\accidentals auto", "    \\clef g2", "    \\ottava regular", "    \\simile none", "    \\ks a",
    "      0.1.4{dy f instrument acousticguitarnylon}", "      r.8", "      0.1.8", "      r.4", "      0.2.8", "      4.2.8",
    "    |", "      0.1.4", "      r.8", "      (0.1 0.2).2{dy p}", "",
  ].join("\n");
  expect(aCuerpo(exportado)).toBe("\\ks a 0.1.4 r.8 0.1.8 r.4 0.2.8 4.2.8 |\n0.1.4 r.8 (0.1 0.2).2{dy p}");
});

test("y piano, con sus dos pentagramas", () => {
  const exportado = [
    '\\track "" {', "  instrument acousticgrandpiano", "}",
    "  \\staff {", "    score", "  }", "    \\ts (4 4)", "    \\tempo 80", "    \\clef g2", "    \\ks g",
    "      (G3 B3 D4).4{dy f instrument acousticgrandpiano}", "      (G3 B3 D4).4",
    "  \\staff {", "    score", "  }", "    \\clef f4", "    \\ks g", "      G2.2{dy f}", "      D3.2",
  ].join("\n");
  expect(aCuerpo(exportado)).toBe(
    "\\staff{score}\n\\clef g2 \\ks g (G3 B3 D4).4 (G3 B3 D4).4\n\\staff{score}\n\\clef f4 \\ks g G2.2 D3.2",
  );
  // Un piano de una sola mano conserva su pentagrama si se le pide.
  const una = exportado.split("\n").slice(0, 12).join("\n");
  expect(aCuerpo(una, { pentagramas: true }).startsWith("\\staff{score}\n")).toBe(true);
  expect(aCuerpo(una).startsWith("\\ks g")).toBe(true);
});

// --- Edición en vivo (fase 136) ----------------------------------------------
import { texDe } from "./partitura.js";

test("lo escrito en el editor se pinta con la cabecera del servidor, salvo que traiga la suya", () => {
  const cab = "\\tempo 96 \\instrument 24 \\tuning A4 E4 C4 G4 \\displaytranspose 0";
  expect(texDe(cab, "  \\ks G 3.2.4 |  ")).toBe(cab + "\n.\n\\ks G 3.2.4 |");
  expect(texDe(cab, "\\tempo 60 . 0.1.1")).toBe("\\tempo 60 . 0.1.1");
  expect(texDe(cab, "\\title \"x\" . 0.1.1")).toBe("\\title \"x\" . 0.1.1");
  expect(texDe("", "0.1.1")).toBe("0.1.1");
});

import { falloDe } from "./partitura.js";

test("el fallo se dice en la línea que ve quien escribe", () => {
  const aviso = { code: 400, message: "The dots can be removed.", severity: 0, start: { line: 2, col: 1 } };
  const fallo = { code: 202, message: "Unexpected 'LParen' token.", severity: 2, start: { line: 3, col: 14 } };
  const error = { message: "Error parsing alphaTex", inner: { lexerDiagnostics: [], parserDiagnostics: [aviso, fallo], semanticDiagnostics: [] } };
  expect(falloDe(error, 2)).toBe("línea 1, columna 14: Unexpected 'LParen' token.");
  expect(falloDe(error, 0)).toBe("línea 3, columna 14: Unexpected 'LParen' token.");
  // Sin diagnósticos, el mensaje tal cual.
  expect(falloDe(new Error("otra cosa"), 2)).toBe("otra cosa");
  expect(falloDe({ message: "x", inner: { parserDiagnostics: [aviso] } })).toBe("x");
});

describe("a pantalla completa (fase 147)", () => {
  const hueco = { ancho: 1100, alto: 500 };
  test("una línea crece hasta el primer borde que toca", () => {
    expect(escalaQueLlena(1.5, { lineas: 1, ancho: 650, alto: 290 }, hueco)).toBeCloseTo(1.5 * (1100 / 650) * 0.96, 1);
    expect(escalaQueLlena(1.5, { lineas: 1, ancho: 300, alto: 290 }, hueco)).toBeCloseTo(1.5 * (500 / 290) * 0.96, 1);
  });
  test("con varias líneas el alto va con el cuadrado, y una larga no se encoge", () => {
    expect(escalaQueLlena(1.5, { lineas: 2, ancho: 1000, alto: 300 }, hueco)).toBeCloseTo(1.5 * Math.sqrt(500 / 300) * 0.96, 1);
    expect(escalaQueLlena(1.5, { lineas: 3, ancho: 1000, alto: 800 }, hueco)).toBe(ESCALA_MINIMA);
  });
  test("ni microscópica ni descomunal", () => {
    expect(escalaQueLlena(1.5, { lineas: 4, ancho: 1000, alto: 9000 }, hueco)).toBe(ESCALA_MINIMA);
    expect(escalaQueLlena(1.5, { lineas: 1, ancho: 50, alto: 50 }, hueco)).toBe(ESCALA_MAXIMA);
  });
});
