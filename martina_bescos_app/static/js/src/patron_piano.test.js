import { describe, expect, test } from "bun:test";
import { CANAL_CLAQUETA, CLAQUETA, VEL_MELODIA, aMidi } from "./dictado.js";
import {
  CANAL_DERECHA,
  CANAL_IZQUIERDA,
  CORCHEAS_POR_COMPAS,
  DOMINANTE,
  INTENSIDAD,
  MAX_VUELTAS,
  MINUTOS_DE_BUCLE,
  MODOS,
  PATRONES,
  aPantallaCompleta,
  anchoMinimo,
  REGISTRO,
  TONALIDADES,
  ESCALAS,
  OTTAVA,
  abc,
  bajo,
  bajoOttava,
  dedosDeLaEscala,
  digitacionDeEscala,
  escalas,
  escribirAbc,
  esNegra,
  cifrado,
  compasQueSuena,
  compases,
  defectoDelPatron,
  disposicion,
  nombreDeNota,
  nota,
  octavasDeLaIzquierda,
  patron,
  planPatron,
  quinta,
  sufijoDe,
  tonalidad,
  voces,
} from "./patron_piano.js";

// El mismo abcjs que sirve la página.
const ABCJS = require("../../vendor/abcjs/abcjs-basic-min.js");

const SEMITONOS = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
const midiDe = (n) => 12 * (n.octava + 1) + SEMITONOS[n.letra] + n.alter;
const nombres = (ns) => ns.map(nombreDeNota).join(" ");
const PROGRESIONES = [[1, 5, 5, 1], [1, 4, 5, 1], [1, 6, 4, 5], [1, 5, 6, 4], [1, 2, 3, 4, 5, 6, 7, 1]];
// Las 24: las doce mayores y sus relativas menores (fase 115).
const todas = TONALIDADES.map((x) => tonalidad(x.id));
const mayores = todas.filter((t) => t.modo === "mayor");
const menores = todas.filter((t) => t.modo === "menor");

describe("el catálogo", () => {
  test("ningún patrón tiene defecto: cada mano llena el compás con figuras que se escriben", () => {
    expect(PATRONES.length).toBeGreaterThanOrEqual(3);
    for (const p of PATRONES) expect(defectoDelPatron(p)).toBe("");
    expect(new Set(PATRONES.map((p) => p.id)).size).toBe(PATRONES.length);
    for (const p of PATRONES) expect(p.nombre.length).toBeGreaterThan(3);
  });

  test("el falsador falla cuando debe: compás corto, figura rara y mano que no sabe", () => {
    expect(defectoDelPatron({ id: "x", derecha: [["acorde", 4]], izquierda: [["bajo", 8]] })).toContain("suma 4");
    expect(defectoDelPatron({ id: "x", derecha: [["acorde", 5], ["acorde", 3]], izquierda: [["bajo", 8]] })).toContain("5 corcheas");
    expect(defectoDelPatron({ id: "x", derecha: [["bajo", 8]], izquierda: [["bajo", 8]] })).toContain("no sabe tocar «bajo»");
    expect(defectoDelPatron({ id: "x", derecha: [["acorde", 8]] })).toContain("le falta la mano izquierda");
  });

  test("doce tonalidades mayores y sus doce relativas menores, sin repetir ninguna", () => {
    expect(TONALIDADES.length).toBe(24);
    expect(new Set(TONALIDADES.map((t) => t.id)).size).toBe(24);
    for (const grupo of [mayores, menores]) {
      expect(grupo.length).toBe(12);
      expect(new Set(grupo.map((t) => t.semitono)).size).toBe(12);
    }
    // Cada menor ocupa en su grupo el sitio de su relativa mayor, y su tónica
    // está una tercera menor por debajo: la de Re mayor es Si menor.
    mayores.forEach((M, i) => expect([M.id, (M.semitono + 9) % 12]).toEqual([M.id, menores[i].semitono]));
    expect([tonalidad("D").nombre, menores[mayores.findIndex((M) => M.id === "D")].nombre]).toEqual(["Re mayor", "Si menor"]);
    // Primero las mayores: el desplegable no las mezcla.
    expect(todas.map((t) => t.modo).join(" ")).toBe([...Array(12).fill("mayor"), ...Array(12).fill("menor")].join(" "));
    expect(() => tonalidad("H")).toThrow("Tonalidad desconocida");
    expect(() => patron("vals")).toThrow("Patrón desconocido");
  });
});

describe("las notas", () => {
  test("letra, alteración y octava dan siempre el MIDI de la nota, en las veinticuatro tonalidades", () => {
    for (const t of todas) {
      for (let paso = -21; paso <= 21; paso++) {
        const n = nota(t, paso);
        expect(midiDe(n)).toBe(n.midi);
        expect(Math.abs(n.alter)).toBeLessThanOrEqual(1);
      }
      // Una escala: las siete letras, una vez cada una.
      const escala = [0, 1, 2, 3, 4, 5, 6].map((p) => nota(t, p));
      expect(new Set(escala.map((n) => n.letra)).size).toBe(7);
    }
  });

  test("cada tonalidad lleva las alteraciones de su armadura y ninguna más", () => {
    const esperado = {
      ...{ C: 0, G: 1, F: -1, D: 2, Bb: -2, A: 3, Eb: -3, E: 4, Ab: -4, B: 5, Db: -5, "F#": 6 },
      // Las menores, con la armadura de su relativa: Si menor, los dos sostenidos de Re mayor.
      ...{ Am: 0, Em: 1, Dm: -1, Bm: 2, Gm: -2, "F#m": 3, Cm: -3, "C#m": 4, Fm: -4, "G#m": 5, Bbm: -5, "D#m": 6 },
    };
    expect(Object.keys(esperado).length).toBe(todas.length);
    for (const t of todas) {
      const alteraciones = [0, 1, 2, 3, 4, 5, 6].map((p) => nota(t, p).alter);
      const suma = alteraciones.reduce((a, b) => a + b, 0);
      expect([t.id, suma]).toEqual([t.id, esperado[t.id]]);
      // Sostenidos o bemoles, nunca mezclados.
      expect(alteraciones.some((a) => a > 0) && alteraciones.some((a) => a < 0)).toBe(false);
    }
  });

  test("I–V en do mayor: do4 mi4 sol4 y, sin mover la mano, si3 re4 sol4", () => {
    const v = voces(tonalidad("C"), [1, 5, 5, 1]);
    expect(v.map(nombres)).toEqual(["C4 E4 G4", "B3 D4 G4", "B3 D4 G4", "C4 E4 G4"]);
  });

  test("I–IV–V–I en do: la subdominante en segunda inversión y la dominante en primera", () => {
    const v = voces(tonalidad("C"), [1, 4, 5, 1]);
    expect(v.map(nombres)).toEqual(["C4 E4 G4", "C4 F4 A4", "B3 D4 G4", "C4 E4 G4"]);
  });

  test("en sol y en si bemol, las notas se escriben con su alteración", () => {
    expect(voces(tonalidad("G"), [1, 5]).map(nombres)).toEqual(["G4 B4 D5", "F#4 A4 D5"]);
    expect(voces(tonalidad("Bb"), [1, 4]).map(nombres)).toEqual(["Bb4 D5 F5", "Bb4 Eb5 G5"]);
    expect(voces(tonalidad("F#"), [1, 5]).map(nombres)).toEqual(["F#4 A#4 C#5", "E#4 G#4 C#5"]);
  });

  test("la primera tríada cabe en el pentagrama de sol: fundamental entre do4 y si4, empiece en el grado que empiece", () => {
    for (const t of todas) {
      for (let g = 1; g <= 7; g++) {
        const [primera] = voces(t, [g]);
        expect(primera[0].letra).toBe(nota(t, g - 1).letra);
        expect(primera[0].midi).toBeGreaterThanOrEqual(60);
        expect(primera[0].midi).toBeLessThanOrEqual(71);
      }
    }
    // Una progresión que empieza en la dominante: sol4, no sol3 con tres líneas adicionales.
    expect(voces(tonalidad("C"), [5, 1]).map(nombres)).toEqual(["G4 B4 D5", "G4 C5 E5"]);
  });

  test("entre dos acordes seguidos la mano se mueve poco, en cualquier tonalidad", () => {
    for (const t of todas) {
      for (const grados of PROGRESIONES) {
        const v = voces(t, grados);
        expect(v.length).toBe(grados.length);
        for (let i = 1; i < v.length; i++) {
          const movimiento = v[i].reduce((s, n, j) => s + Math.abs(n.midi - v[i - 1][j].midi), 0);
          expect(movimiento).toBeLessThanOrEqual(8);
        }
        for (const triada of v) {
          expect(triada[0].midi).toBeGreaterThanOrEqual(57);
          expect(triada[2].midi).toBeLessThanOrEqual(84);
          expect(triada[0].midi < triada[1].midi && triada[1].midi < triada[2].midi).toBe(true);
        }
      }
    }
  });

  test("el bajo es la fundamental entre fa2 y mi3, y su quinta es la del acorde", () => {
    for (const t of todas) {
      for (let g = 1; g <= 7; g++) {
        const b = bajo(t, g);
        expect(b.midi).toBeGreaterThanOrEqual(41);
        expect(b.midi).toBeLessThanOrEqual(52);
        expect(b.letra).toBe(nota(t, g - 1).letra);
        const q = quinta(t, b);
        expect(q.midi).toBeGreaterThanOrEqual(41);
        expect(q.midi).toBeLessThanOrEqual(52);
        expect(q.letra).toBe(nota(t, g - 1 + 4).letra);
      }
    }
    expect(nombreDeNota(bajo(tonalidad("C"), 1))).toBe("C3");
    expect(nombreDeNota(quinta(tonalidad("C"), bajo(tonalidad("C"), 1)))).toBe("G2");
    // En fa, la quinta por debajo sería do2: va por encima.
    expect(nombreDeNota(quinta(tonalidad("F"), bajo(tonalidad("F"), 1)))).toBe("C3");
  });

  test("un grado que no existe no se inventa", () => {
    expect(() => voces(tonalidad("C"), [1, 8])).toThrow("Grado desconocido");
    expect(() => voces(tonalidad("C"), [0])).toThrow("Grado desconocido");
  });
});

describe("el modo menor", () => {
  // El tipo de una tríada, medido en sus notas: la tercera y la quinta sobre la fundamental.
  const tipoPorNotas = (t, g) => {
    const [f, tercera, quinta] = [0, 2, 4].map((d) => nota(t, g - 1 + d).midi);
    return { "4,7": "mayor", "3,7": "menor", "3,6": "disminuida" }[[tercera - f, quinta - f].join(",")] || "otra";
  };
  const tipoPorRomano = (romano) => ({ "": "mayor", m: "menor", dim: "disminuida" })[sufijoDe(romano)];

  test("cada grado se escribe como la tríada que sale de sus notas, en los dos modos y en las 24 tonalidades", () => {
    expect(MODOS.mayor.grados).toEqual(["I", "ii", "iii", "IV", "V", "vi", "vii°"]);
    expect(MODOS.menor.grados).toEqual(["i", "ii°", "III", "iv", "v", "VI", "VII"]);
    for (const modo of Object.values(MODOS)) {
      expect(modo.escala.length).toBe(7);
      expect(modo.escala[0]).toBe(0);
      expect(modo.grados.length).toBe(7);
    }
    for (const t of todas) {
      for (let g = 1; g <= 7; g++) {
        expect([t.id, g, tipoPorRomano(t.romanos[g - 1])]).toEqual([t.id, g, tipoPorNotas(t, g)]);
        expect(cifrado(t, g).romano).toBe(MODOS[t.modo].grados[g - 1]);
      }
    }
  });

  test("el falsador distingue: el quinto grado de si menor es menor, y «V» diría mayor", () => {
    const si = tonalidad("Bm");
    expect(tipoPorNotas(si, 5)).toBe("menor");
    expect(tipoPorNotas(si, 2)).toBe("disminuida");
    expect(tipoPorNotas(si, 3)).toBe("mayor");
    expect([tipoPorRomano("V"), tipoPorRomano("v"), tipoPorRomano("ii°")]).toEqual(["mayor", "menor", "disminuida"]);
    expect(() => tonalidad("Bm") && MODOS.dorico.escala).toThrow();
  });

  test("Levitating: I–V–IV–I en si menor son Bm, F♯m, Em y Bm, con el bajo en si2, fa♯2, mi3 y si2", () => {
    const si = tonalidad("Bm");
    expect([1, 5, 4, 1].map((g) => cifrado(si, g).texto)).toEqual(["Bm", "F#m", "Em", "Bm"]);
    expect([1, 5, 4, 1].map((g) => cifrado(si, g).romano)).toEqual(["i", "v", "iv", "i"]);
    expect(voces(si, [1, 5, 4, 1]).map(nombres)).toEqual(["B4 D5 F#5", "A4 C#5 F#5", "G4 B4 E5", "F#4 B4 D5"]);
    expect([1, 5, 4, 1].map((g) => nombreDeNota(bajo(si, g)))).toEqual(["B2", "F#2", "E3", "B2"]);
    expect(abc(si, [1, 5, 4, 1], patron("bajo-acorde"))).toBe(
      [
        "X:1",
        "M:4/4",
        "L:1/8",
        "%%stretchlast 1",
        "%%score {1 2}",
        "V:1 clef=treble",
        "V:2 clef=bass",
        "K:Bm",
        '[V:1] "Bm"z2 [Bdf]2 z2 [Bdf]2 | "F#m"z2 [Acf]2 z2 [Acf]2 | "Em"z2 [GBe]2 z2 [GBe]2 | "Bm"z2 [FBd]2 z2 [FBd]2 |]',
        '[V:2] "_i"B,,2 z2 F,,2 z2 | "_v"F,,2 z2 C,2 z2 | "_iv"E,2 z2 B,,2 z2 | "_i"B,,2 z2 F,,2 z2 |]',
        "",
      ].join("\n"),
    );
    // abcjs le pone a Si menor la armadura de dos sostenidos: fa y do.
    const armadura = ABCJS.parseOnly(abc(si, [1, 5, 4, 1], patron("redondas")))[0].lines[0].staff[0].key;
    expect(armadura.accidentals.map((a) => a.acc + ":" + a.note).sort()).toEqual(["sharp:c", "sharp:f"]);
  });

  test("en la menor, la misma progresión no lleva ni una alteración", () => {
    const la = tonalidad("Am");
    expect(voces(la, [1, 5, 4, 1]).map(nombres)).toEqual(["A4 C5 E5", "G4 B4 E5", "F4 A4 D5", "E4 A4 C5"]);
    expect([1, 5, 4, 1].map((g) => cifrado(la, g).texto)).toEqual(["Am", "Em", "Dm", "Am"]);
    const notas = compases(la, [1, 2, 3, 4, 5, 6, 7, 1], patron("alberti")).flatMap((c) => [...c.derecha, ...c.izquierda]).flatMap((e) => e.notas);
    expect(notas.length).toBeGreaterThan(60);
    expect(notas.every((n) => n.alter === 0)).toBe(true);
    expect(abc(la, [1, 5, 4, 1], patron("redondas"))).toContain("\nK:Am\n");
  });

  test("una menor y su relativa mayor dan las mismas notas: el i de si menor es el vi de re mayor", () => {
    // El grado g de la menor es el g+5 de su relativa: i→vi, ii°→vii°, III→I, iv→ii, v→iii, VI→IV y VII→V.
    const enLaMayor = (g) => ((g + 4) % 7) + 1;
    expect([1, 2, 3, 4, 5, 6, 7].map(enLaMayor)).toEqual([6, 7, 1, 2, 3, 4, 5]);
    const sonidos = (t, grados, p) =>
      compases(t, grados, p).map((c) => [c.cifrado.texto, [...c.derecha, ...c.izquierda].map((e) => e.dur + ":" + nombres(e.notas)).join(" ")]);
    let pares = 0;
    mayores.forEach((M, i) => {
      for (const grados of PROGRESIONES) {
        for (const p of PATRONES) {
          expect([menores[i].id, sonidos(menores[i], grados, p)]).toEqual([menores[i].id, sonidos(M, grados.map(enLaMayor), p)]);
          pares++;
        }
      }
    });
    expect(pares).toBe(12 * PROGRESIONES.length * PATRONES.length);
  });
});

describe("lo mayor no cambia con el modo menor", () => {
  // La huella se midió con el código de la fase 114, antes de tocarlo. Si
  // falla, algo ha cambiado en lo que ya había: el test de más arriba con el
  // ABC de I–V–V–I escrito entero dice el qué.
  test("las doce tonalidades mayores dan el mismo ABC y las mismas notas que en la fase 114", () => {
    const { createHash } = require("node:crypto");
    const DOCE = ["C", "G", "F", "D", "Bb", "A", "Eb", "E", "Ab", "B", "Db", "F#"];
    const CINCO = ["redondas", "blancas", "bajo-acorde", "negras", "alberti"].map(patron);
    const escrito = createHash("sha256");
    const sonado = createHash("sha256");
    let combinaciones = 0;
    for (const id of DOCE) {
      for (const p of CINCO) {
        for (const g of [[1, 5, 5, 1], [1, 6, 4, 5, 2, 3, 7, 1]]) {
          const t = tonalidad(id);
          escrito.update(abc(t, g, p) + abc(t, g, p, { porLinea: 2 }));
          sonado.update(
            JSON.stringify(
              compases(t, g, p).map((c) =>
                [c.cifrado.texto, c.cifrado.romano, c.derecha, c.izquierda].map((x) =>
                  Array.isArray(x) ? x.map((e) => [e.dur, e.notas.map((k) => k.midi + nombreDeNota(k))]) : x,
                ),
              ),
            ),
          );
          combinaciones++;
        }
      }
    }
    expect(combinaciones).toBe(120);
    expect(escrito.digest("hex")).toBe("332ca2c192fdedd700ed26fea6db5a159a26402f120b346907787556b4d42510");
    expect(sonado.digest("hex")).toBe("e378d7757a62dd983b5c28cbce7f48e43b0b7c814f32db27b54003a11803ff78");
  });
});

describe("los compases", () => {
  test("cada mano llena su compás, en todos los patrones", () => {
    for (const p of PATRONES) {
      const cs = compases(tonalidad("C"), [1, 5, 5, 1], p);
      expect(cs.length).toBe(4);
      for (const c of cs) {
        for (const mano of ["derecha", "izquierda"]) {
          expect(c[mano].reduce((s, e) => s + e.dur, 0)).toBe(CORCHEAS_POR_COMPAS);
        }
      }
    }
  });

  test("el bajo Alberti recorre la tríada de la izquierda: grave, agudo, medio, agudo", () => {
    const [c] = compases(tonalidad("C"), [1], patron("alberti"));
    expect(c.izquierda.slice(0, 4).map((e) => nombres(e.notas))).toEqual(["C3", "G3", "E3", "G3"]);
    expect(nombres(c.derecha[0].notas)).toBe("C4 E4 G4");
  });

  test("la tríada de la izquierda no baja de fa2 y no salta de octava entre dos acordes", () => {
    // En do va una octava por debajo de la derecha; en sol, dos (una sola la dejaría sobre el do central).
    expect(octavasDeLaIzquierda(voces(tonalidad("C"), [1, 5, 5, 1]))).toBe(1);
    expect(octavasDeLaIzquierda(voces(tonalidad("G"), [1, 5, 5, 1]))).toBe(2);
    const enSol = compases(tonalidad("G"), [1, 5], patron("alberti"));
    expect(enSol[0].izquierda.slice(0, 4).map((e) => nombres(e.notas))).toEqual(["G2", "D3", "B2", "D3"]);
    expect(enSol[1].izquierda.slice(0, 4).map((e) => nombres(e.notas))).toEqual(["F#2", "D3", "A2", "D3"]);
    for (const t of todas) {
      for (const grados of PROGRESIONES) {
        const cs = compases(t, grados, patron("alberti"));
        const graves = cs.map((c) => c.izquierda[0].notas[0].midi);
        expect(Math.min(...graves)).toBeGreaterThanOrEqual(41);
        // La misma distancia a la derecha en todos los compases.
        const distancias = new Set(cs.map((c) => c.derecha[0].notas[0].midi - c.izquierda[0].notas[0].midi));
        expect([t.id, [...distancias]]).toEqual([t.id, [12 * octavasDeLaIzquierda(voces(t, grados))]]);
      }
    }
  });

  test("un patrón mal escrito no llega a la partitura", () => {
    const roto = { id: "roto", derecha: [["acorde", 4]], izquierda: [["bajo", 8]] };
    expect(() => compases(tonalidad("C"), [1], roto)).toThrow("suma 4");
  });
});

describe("el ABC", () => {
  test("I–V–V–I con bajo y acorde en do: dos pentagramas, cifrado encima y grados debajo", () => {
    expect(abc(tonalidad("C"), [1, 5, 5, 1], patron("bajo-acorde"))).toBe(
      [
        "X:1",
        "M:4/4",
        "L:1/8",
        "%%stretchlast 1",
        "%%score {1 2}",
        "V:1 clef=treble",
        "V:2 clef=bass",
        "K:C",
        '[V:1] "C"z2 [CEG]2 z2 [CEG]2 | "G"z2 [B,DG]2 z2 [B,DG]2 | "G"z2 [B,DG]2 z2 [B,DG]2 | "C"z2 [CEG]2 z2 [CEG]2 |]',
        '[V:2] "_I"C,2 z2 G,,2 z2 | "_V"G,,2 z2 D,2 z2 | "_V"G,,2 z2 D,2 z2 | "_I"C,2 z2 G,,2 z2 |]',
        "",
      ].join("\n"),
    );
  });

  test("en el móvil, dos compases por línea: cuatro compases son dos sistemas", () => {
    const texto = abc(tonalidad("C"), [1, 5, 5, 1], patron("blancas"), { porLinea: 2 });
    const lineas = texto.split("\n").filter((l) => l.startsWith("[V:"));
    expect(lineas.length).toBe(4);
    expect(lineas[0].endsWith(" |")).toBe(true);
    expect(lineas[2].endsWith(" |]")).toBe(true);
    const tune = ABCJS.parseOnly(texto)[0];
    const sistemas = tune.lines.filter((l) => l.staff);
    expect(sistemas.length).toBe(2);
    for (const s of sistemas) expect(s.staff.length).toBe(2);
  });

  test("las corcheas del Alberti van barradas de cuatro en cuatro", () => {
    const texto = abc(tonalidad("C"), [1], patron("alberti"));
    expect(texto).toContain('[V:2] "_I"C,G,E,G, C,G,E,G, |]');
  });

  test("abcjs lee cada patrón en cada tonalidad sin avisos, y entiende las mismas notas", () => {
    let leidos = 0;
    for (const t of todas) {
      for (const p of PATRONES) {
        for (const grados of [[1, 5, 5, 1], [1, 6, 4, 5, 2, 3, 7, 1]]) {
          const texto = abc(t, grados, p, { porLinea: 4 });
          const tune = ABCJS.parseOnly(texto)[0];
          expect([t.id, p.id, tune.warnings || []]).toEqual([t.id, p.id, []]);
          const sistemas = tune.lines.filter((l) => l.staff);
          expect(sistemas.length).toBe(Math.ceil(grados.length / 4));
          for (const s of sistemas) expect(s.staff.length).toBe(2);

          // Lo que abcjs entiende (con la armadura puesta) son las mismas
          // notas, en el mismo sitio, que salieron del generador.
          // (`chordsOff`: sin él, abcjs añade su propio acompañamiento a
          // partir del cifrado, y no es eso lo que se compara.)
          const sonidos = tune.setUpAudio({ chordsOff: true }).tracks.flat().filter((e) => e.cmd === "note");
          const final = Math.max(...sonidos.map((n) => n.start + n.duration));
          expect(Math.round(final / tune.getBarLength())).toBe(grados.length);
          // En semicorcheas (fase 130). Lo que va bajo 8va está escrito una
          // octava más abajo, y eso es lo que lee abcjs.
          const deAbcjs = sonidos.map((n) => Math.round(n.start * 16) + ":" + n.pitch).sort();
          const nuestras = [];
          compases(t, grados, p).forEach((c, i) => {
            for (const mano of ["derecha", "izquierda"]) {
              let o = 0;
              const ottava = bajoOttava(c[mano]);
              c[mano].forEach((e, k) => {
                for (const n of e.notas) nuestras.push((i * 8 + o) * 2 + ":" + (n.midi - (ottava[k] ? 12 : 0)));
                o += e.dur;
              });
            }
          });
          expect(deAbcjs).toEqual(nuestras.sort());
          leidos++;
        }
      }
    }
    expect(leidos).toBe(24 * PATRONES.length * 2);
  });
});

describe("el sonido", () => {
  const cs = compases(tonalidad("C"), [1, 5, 5, 1], patron("bajo-acorde"));
  const plan = planPatron(cs, { tempo: 80, claqueta: CLAQUETA, canalClaqueta: CANAL_CLAQUETA });

  test("a negra 80 un compás dura 3 s; primero, un compás de cuenta solo de claqueta", () => {
    expect(plan.segPorCompas).toBeCloseTo(3, 9);
    expect(plan.inicio).toBeCloseTo(3, 9);
    expect(plan.vuelta).toBeCloseTo(12, 9);
    const cuenta = plan.eventos.filter((e) => e.t < plan.inicio - 1e-9);
    expect(cuenta.length).toBe(4);
    expect(cuenta.every((e) => e.canal === CANAL_CLAQUETA)).toBe(true);
    expect(cuenta[0].nota).toBe(CLAQUETA.primera);
    expect(cuenta.slice(1).every((e) => e.nota === CLAQUETA.resto)).toBe(true);
  });

  test("el bucle va escrito: cada vuelta empieza justo donde acaba la anterior, sin hueco", () => {
    expect(plan.vueltas).toBe(Math.ceil((MINUTOS_DE_BUCLE * 60) / 12));
    const musica = plan.eventos.filter((e) => e.canal !== CANAL_CLAQUETA);
    const deLaVuelta = (v) =>
      musica
        .filter((e) => e.t >= plan.inicio + v * plan.vuelta - 1e-9 && e.t < plan.inicio + (v + 1) * plan.vuelta - 1e-9)
        .map((e) => [Math.round((e.t - plan.inicio - v * plan.vuelta) * 1000), e.canal, e.nota].join(":"));
    const primera = deLaVuelta(0);
    expect(primera.length).toBe(4 * (6 + 2));
    expect(primera[0].startsWith("0:")).toBe(true);
    for (const v of [1, 2, plan.vueltas - 1]) expect(deLaVuelta(v)).toEqual(primera);
    expect(deLaVuelta(plan.vueltas)).toEqual([]);
    // Ninguna nota pasa del final de su vuelta: la siguiente entra limpia.
    for (const e of musica) {
      const v = Math.floor((e.t - plan.inicio + 1e-9) / plan.vuelta);
      expect(e.t + e.dur).toBeLessThan(plan.inicio + (v + 1) * plan.vuelta);
    }
  });

  test("no pasa de MAX_VUELTAS ni de unos cinco minutos, y se puede pedir una sola vuelta", () => {
    const rapido = planPatron(compases(tonalidad("C"), [1], patron("redondas")), { tempo: 200 });
    expect(rapido.vueltas).toBe(MAX_VUELTAS);
    expect(plan.duracion).toBeLessThan(MINUTOS_DE_BUCLE * 60 + 20);
    expect(planPatron(cs, { tempo: 80, vueltas: 1 }).vueltas).toBe(1);
  });

  test("cada mano va por su canal, con una intensidad que el banco tiene", () => {
    const derecha = plan.eventos.filter((e) => e.canal === CANAL_DERECHA);
    const izquierda = plan.eventos.filter((e) => e.canal === CANAL_IZQUIERDA);
    expect(derecha.length).toBe(plan.vueltas * 4 * 6);
    expect(izquierda.length).toBe(plan.vueltas * 4 * 2);
    expect(Math.min(...derecha.map((e) => e.nota))).toBeGreaterThanOrEqual(57);
    expect(Math.max(...izquierda.map((e) => e.nota))).toBeLessThanOrEqual(52);
    for (const e of [...derecha, ...izquierda]) {
      expect(e.vel).toBeGreaterThanOrEqual(VEL_MELODIA.min);
      expect(e.vel).toBeLessThanOrEqual(VEL_MELODIA.max);
      expect(e.dur).toBeGreaterThan(0.04);
    }
  });

  test("sin claqueta que pasar, el plan solo lleva las manos", () => {
    const mudo = planPatron(cs, { tempo: 80, vueltas: 1 });
    expect(mudo.eventos.every((e) => e.canal === CANAL_DERECHA || e.canal === CANAL_IZQUIERDA)).toBe(true);
  });

  test("qué compás suena en cada momento: la cuenta, el primero y la segunda vuelta", () => {
    expect(compasQueSuena(plan, 0)).toBe(-1);
    expect(compasQueSuena(plan, 2.99)).toBe(-1);
    expect(compasQueSuena(plan, 3)).toBe(0);
    expect(compasQueSuena(plan, 5.99)).toBe(0);
    expect(compasQueSuena(plan, 6)).toBe(1);
    expect(compasQueSuena(plan, 14.9)).toBe(3);
    expect(compasQueSuena(plan, 15)).toBe(0);
  });

  test("el MIDI pone el piano en los dos canales de las manos", () => {
    const corto = planPatron(cs, { tempo: 80, vueltas: 1, claqueta: CLAQUETA, canalClaqueta: CANAL_CLAQUETA });
    const bytes = aMidi(corto, { programa: 0, canales: [CANAL_DERECHA, CANAL_IZQUIERDA] });
    expect(String.fromCharCode(...bytes.slice(0, 4))).toBe("MThd");
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join(" ");
    // Cambio de programa (Cn) y volumen (Bn 07 64) en el canal 0 y en el 1.
    expect(hex).toContain("c0 00 00 b0 07 64 00 c1 00 00 b1 07 64");
    const encendidos = (canal) => bytes.reduce((n, b, i) => n + (b === (0x90 | canal) && bytes[i + 2] > 0 && bytes[i + 1] < 128 ? 1 : 0), 0);
    expect(encendidos(CANAL_DERECHA)).toBeGreaterThanOrEqual(4 * 6);
    expect(encendidos(CANAL_IZQUIERDA)).toBeGreaterThanOrEqual(4 * 2);
  });
});

describe("el banco de las fichas lleva el piano de los patrones", () => {
  const { readFileSync } = require("node:fs");
  const { SoundBankLoader } = require("spessasynth_core");
  const cargar = (ruta) => {
    const bytes = readFileSync(ruta);
    const banco = SoundBankLoader.fromArrayBuffer(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength));
    return banco.presets.find((x) => !x.isGMGSDrum && x.bankMSB === 0 && x.program === 0);
  };
  // Cuánto se transporta la muestra que suena en una tecla: 0 si es la suya.
  const transporte = (piano, tecla, vel) =>
    Math.max(...piano.getVoiceParameters(tecla, vel).map((v) => Math.abs(v.sample.originalKey - tecla)));
  const piano = cargar(require("node:path").join(__dirname, "../../vendor/musescore/MuseScore_General_fichas.sf3"));

  test("el registro que se pide al banco es el que puede tocar un patrón", () => {
    // Hasta do7 desde la fase 130, por las escalas de dos octavas.
    expect(REGISTRO).toEqual({ min: 41, max: 96 });
    let grave = 127;
    let aguda = 0;
    for (const t of todas) {
      for (const p of PATRONES) {
        for (const grados of PROGRESIONES) {
          for (const c of compases(t, grados, p)) {
            for (const e of [...c.derecha, ...c.izquierda]) {
              for (const n of e.notas) {
                grave = Math.min(grave, n.midi);
                aguda = Math.max(aguda, n.midi);
              }
            }
          }
        }
      }
    }
    expect(grave).toBeGreaterThanOrEqual(REGISTRO.min);
    expect(aguda).toBeLessThanOrEqual(REGISTRO.max);
  });

  test("cada tecla de ese registro suena con una muestra suya, a dos semitonos como mucho", () => {
    const lejanas = [];
    for (let tecla = REGISTRO.min; tecla <= REGISTRO.max; tecla++) {
      for (const vel of [INTENSIDAD.derecha, INTENSIDAD.izquierda]) {
        expect(piano.getVoiceParameters(tecla, vel).length).toBeGreaterThan(0);
        const d = transporte(piano, tecla, vel);
        if (d > 2) lejanas.push(tecla + ":" + d);
      }
    }
    expect(lejanas).toEqual([]);
  });
});

describe("la disposición", () => {

  test("en un móvil, dos compases por línea a su tamaño; con sitio, cuatro", () => {
    expect(disposicion(350)).toEqual({ porLinea: 2, staffwidth: 320 });
    expect(disposicion(559).porLinea).toBe(2);
    expect(disposicion(560).porLinea).toBe(4);
    expect(disposicion(1600)).toEqual({ porLinea: 4, staffwidth: 740 });
    expect(disposicion(120).staffwidth).toBe(280);
  });
});

// --- Fase 130: escalas de dos octavas sobre la armonía -------------------------------

const ESCALADOS = PATRONES.filter((p) => p.escalas);
const deLaEscala = (c) => c.derecha.filter((e) => e.escala);
const grado0 = (n) => ((n.paso % 7) + 7) % 7;

describe("las escalas (fase 130)", () => {
  test("los dos patrones de escalas están en el catálogo, sin defecto, y llenan el compás", () => {
    expect(ESCALADOS.map((p) => [p.id, p.escalas])).toEqual([["escalas-bajan-suben", "mitad"], ["escalas-ola", "alterna"]]);
    for (const p of ESCALADOS) {
      expect(defectoDelPatron(p)).toBe("");
      for (const c of compases(tonalidad("C"), [1, 5, 5, 1], p)) {
        // Un silencio de semicorchea y quince semicorcheas; la izquierda, el acorde en redonda.
        expect(c.derecha.map((e) => e.dur)).toEqual(Array(16).fill(0.5));
        expect(c.derecha[0].notas).toEqual([]);
        expect(deLaEscala(c).length).toBe(15);
        expect(c.izquierda.map((e) => [e.notas.length, e.dur])).toEqual([[3, 8]]);
      }
    }
  });

  test("el falsador falla cuando debe: escala sin rumbo, de media semicorchea o en la izquierda", () => {
    const base = { id: "x", escalas: "mitad", derecha: [["silencio", 0.5], ["escala", 7.5]], izquierda: [["acorde", 8]] };
    expect(defectoDelPatron(base)).toBe("");
    expect(defectoDelPatron({ ...base, escalas: undefined })).toContain("hacia dónde");
    expect(defectoDelPatron({ ...base, derecha: [["silencio", 0.25], ["escala", 7.75]] })).toContain("una sola figura");
    expect(defectoDelPatron({ ...base, derecha: [["escala", 7.75], ["silencio", 0.25]] })).toContain("semicorcheas enteras");
    expect(defectoDelPatron({ ...base, izquierda: [["escala", 8]] })).toContain("no sabe tocar «escala»");
  });

  test("como el Czerny: I V I IV V I en do bajan desde do6, si5 y do6, y suben desde fa4, sol4 y mi4", () => {
    const cs = compases(tonalidad("C"), [1, 5, 1, 4, 5, 1], patron("escalas-bajan-suben"));
    expect(cs.map((c) => (c.escala.rumbo < 0 ? "↓" : "↑") + nombreDeNota(c.escala.salida))).toEqual(["↓C6", "↓B5", "↓C6", "↑F4", "↑G4", "↑E4"]);
    expect(nombres(deLaEscala(cs[0]).map((e) => e.notas[0]))).toBe("C6 B5 A5 G5 F5 E5 D5 C5 B4 A4 G4 F4 E4 D4 C4");
    expect(nombres(cs[3].izquierda[0].notas)).toBe("C3 F3 A3");
  });

  test("en ola, cada escala sale de la nota del acorde más cercana a donde acabó la anterior", () => {
    const cs = compases(tonalidad("C"), [1, 5, 1, 4], patron("escalas-ola"));
    expect(cs.map((c) => (c.escala.rumbo < 0 ? "↓" : "↑") + nombreDeNota(c.escala.salida))).toEqual(["↓C6", "↑B3", "↓C6", "↑A3"]);
  });

  test("en las 24 tonalidades: quince notas seguidas de la escala, desde una nota del acorde, con su rumbo y en su registro", () => {
    let vistas = 0;
    for (const t of todas) {
      const escala = new Set([0, 1, 2, 3, 4, 5, 6].map((g) => ((nota(t, g).midi % 12) + 12) % 12));
      for (const p of ESCALADOS) {
        for (const grados of PROGRESIONES) {
          const cs = compases(t, grados, p);
          cs.forEach((c, i) => {
            const ns = deLaEscala(c).map((e) => e.notas[0]);
            const rumbo = p.escalas === "alterna" ? (i % 2 ? 1 : -1) : i < Math.ceil(grados.length / 2) ? -1 : 1;
            expect([t.id, p.id, i, c.escala.rumbo]).toEqual([t.id, p.id, i, rumbo]);
            // Seguidas: cada nota es el grado siguiente (o el anterior) de la escala.
            for (let k = 1; k < ns.length; k++) expect(ns[k].paso - ns[k - 1].paso).toBe(rumbo);
            for (const n of ns) expect(escala.has(((n.midi % 12) + 12) % 12)).toBe(true);
            // Dos octavas justas.
            expect(Math.abs(ns[14].midi - ns[0].midi)).toBe(24);
            // La salida es una nota del acorde del compás.
            expect([0, 2, 4]).toContain((((grado0(ns[0]) - (c.grado - 1)) % 7) + 7) % 7);
            for (const n of ns) {
              expect(n.midi).toBeGreaterThanOrEqual(ESCALAS.min);
              expect(n.midi).toBeLessThanOrEqual(ESCALAS.max);
            }
            vistas++;
          });
          // Dos compases seguidos con el mismo rumbo no salen de la misma nota (sonarían iguales).
          for (let i = 1; i < cs.length; i++) {
            if (cs[i].escala.rumbo === cs[i - 1].escala.rumbo) expect(cs[i].escala.salida.midi).not.toBe(cs[i - 1].escala.salida.midi);
          }
        }
      }
    }
    expect(vistas).toBe(24 * 2 * PROGRESIONES.reduce((s, g) => s + g.length, 0));
  });
});

// Lo que tiene que cumplir la digitación de una escala, o la lista de lo que no cumple.
function defectosDeDigitacion(ns, dedos, rumbo) {
  const mal = [];
  dedos.forEach((d, k) => {
    if (!(d >= 1 && d <= 5)) mal.push(`${k}: dedo ${d}`);
    if (d === 1 && esNegra(ns[k])) mal.push(`${k}: pulgar en ${nombreDeNota(ns[k])}`);
  });
  const u = dedos.length - 1;
  if (rumbo < 0 && dedos[0] === 1) mal.push("empieza bajando con el pulgar");
  if (rumbo > 0 && dedos[u] === 1) mal.push("acaba subiendo con el pulgar");
  // La mano avanza: subiendo, cada dedo es el siguiente o el pulgar que pasa por
  // debajo; bajando, el anterior, o tras el pulgar un dedo que pasa por encima.
  for (let k = 1; k <= u; k++) {
    const [a, b] = [dedos[k - 1], dedos[k]];
    const vale = rumbo > 0 ? b === a + 1 || b === 1 : b === a - 1 || (a === 1 && [3, 4].includes(b)) || (a === 1 && b === 2 && k === u);
    if (!vale) mal.push(`${k}: ${a}→${b}`);
  }
  return mal;
}

describe("la digitación de las escalas (fase 130)", () => {
  // Dónde cae el cuarto dedo de la derecha: «Placement of 4-th finger», tabla de
  // https://www.cs.miami.edu/home/burt/music/finger-charts.html (leída el
  // 2026-12-03; da do, re, mi, sol y la «en todos los modos», con el cuarto en
  // el séptimo grado). No trae fa♯ mayor ni las menores de fa♯, do♯, sol♯ y re♯.
  const CUARTO = {
    C: "B", G: "F#", D: "C#", A: "G#", E: "D#", B: "A#", F: "Bb", Bb: "Bb", Eb: "Bb", Ab: "Bb", Db: "Bb",
    Am: "G", Em: "D", Dm: "C", Gm: "F", Cm: "Bb", Bm: "A", Fm: "Bb", Bbm: "Bb",
  };

  test("el cuarto dedo cae donde dice la tabla en las 19 tonalidades que trae, y el pulgar nunca en una negra", () => {
    for (const t of todas) {
      const d = digitacionDeEscala(t);
      const ns = [0, 1, 2, 3, 4, 5, 6].map((g) => nota(t, g));
      expect(d.slice().sort()).toEqual([1, 1, 2, 2, 3, 3, 4]);
      for (let g = 0; g < 7; g++) if (d[g] === 1) expect([t.id, esNegra(ns[g])]).toEqual([t.id, false]);
      if (CUARTO[t.id]) expect([t.id, nombreDeNota(ns[d.indexOf(4)]).replace(/\d+$/, "")]).toEqual([t.id, CUARTO[t.id]]);
    }
    expect(Object.keys(CUARTO).length).toBe(19);
  });

  test("do mayor sube 1 2 3 1 2 3 4; si bemol mayor, desde si bemol, 2 1 2 3 1 2 3 4", () => {
    const enDo = digitacionDeEscala(tonalidad("C"));
    expect(enDo).toEqual([1, 2, 3, 1, 2, 3, 4]);
    const t = tonalidad("Bb");
    const ns = Array.from({ length: 8 }, (_, k) => nota(t, k));
    expect(dedosDeLaEscala(t, ns, 1).dedos).toEqual([2, 1, 2, 3, 1, 2, 3, 4]);
    // Bajando, acaba igual: …3 2 1 2.
    expect(dedosDeLaEscala(t, ns.slice().reverse(), -1).dedos).toEqual([4, 3, 2, 1, 3, 2, 1, 2]);
  });

  test("ninguna escala de ningún patrón, en ninguna tonalidad, tiene una digitación imposible", () => {
    for (const t of todas) {
      for (const p of ESCALADOS) {
        for (const grados of PROGRESIONES) {
          for (const c of compases(t, grados, p)) {
            const es = deLaEscala(c);
            const mal = defectosDeDigitacion(es.map((e) => e.notas[0]), es.map((e) => e.dedo), c.escala.rumbo);
            expect([t.id, p.id, mal]).toEqual([t.id, p.id, []]);
          }
        }
      }
    }
  });

  test("el falsador falla cuando debe: pulgar en negra, empezar bajando con él y un dedo que salta", () => {
    const t = tonalidad("G");
    const ns = Array.from({ length: 8 }, (_, k) => nota(t, 7 - k)); // de sol5 a sol4, bajando
    const buena = dedosDeLaEscala(t, ns, -1).dedos;
    expect(defectosDeDigitacion(ns, buena, -1)).toEqual([]);
    expect(defectosDeDigitacion(ns, [4, 1, 3, 2, 1, 3, 2, 1], -1).join()).toContain("pulgar en F#5");
    expect(defectosDeDigitacion(ns, [1, ...buena.slice(1)], -1).join()).toContain("empieza bajando");
    expect(defectosDeDigitacion(ns, [5, 4, 3, 2, 1, 3, 1, 1], -1).length).toBeGreaterThan(0);
  });

  test("en los pasos del pulgar se escribe la primera nota y, en cada paso, el pulgar y su vecino", () => {
    const [c] = compases(tonalidad("C"), [1], patron("escalas-bajan-suben"));
    const vistas = deLaEscala(c).map((e) => (e.pulgar ? nombreDeNota(e.notas[0]) + ":" + e.dedo : "")).filter(Boolean);
    expect(vistas).toEqual(["C6:5", "F5:1", "E5:3", "C5:1", "B4:4", "F4:1", "E4:3"]);
  });
});

describe("la 8va y la digitación en el ABC (fase 130)", () => {
  test("8va solo en los tramos por encima del la5 que pasan del mi6, enteros y dentro del compás", () => {
    let tramos = 0;
    for (const t of todas) {
      for (const p of ESCALADOS) {
        for (const grados of PROGRESIONES) {
          for (const c of compases(t, grados, p)) {
            const marcas = bajoOttava(c.derecha);
            const altas = c.derecha.map((e) => !!e.escala && e.notas[0].midi > OTTAVA.desde);
            // Cada tramo marcado son notas altas seguidas, tres o más, sin altas pegadas fuera.
            for (let i = 0; i < marcas.length; ) {
              if (!altas[i]) {
                expect(marcas[i]).toBe(false);
                i++;
                continue;
              }
              let j = i;
              while (altas[j]) j++;
              const pasa = c.derecha.slice(i, j).some((e) => e.notas[0].midi > OTTAVA.siPasaDe);
              for (let k = i; k < j; k++) expect(marcas[k]).toBe(pasa);
              if (pasa) tramos++;
              i = j;
            }
            // Lo que no va bajo 8va no pasa de tres líneas adicionales (mi6 como mucho),
            // y bajo 8va cada tramo, escrito una octava más abajo, tampoco.
            c.derecha.forEach((e, k) => {
              if (e.escala) expect(e.notas[0].midi - (marcas[k] ? 12 : 0)).toBeLessThanOrEqual(OTTAVA.siPasaDe);
            });
          }
        }
      }
    }
    expect(tramos).toBeGreaterThan(50);
    // Los acordes de los otros patrones nunca van bajo 8va.
    for (const p of PATRONES.filter((x) => !x.escalas)) {
      for (const c of compases(tonalidad("B"), [1, 2, 3, 4, 5, 6, 7, 1], p)) expect(bajoOttava(c.derecha).some(Boolean)).toBe(false);
    }
  });

  test("cada tramo de 8va lleva su rótulo, y sus extremos señalan la primera y la última nota escritas", () => {
    for (const t of todas) {
      const { texto, ottavas } = escribirAbc(t, [1, 5, 1, 4, 5, 1], patron("escalas-bajan-suben"), { porLinea: 3, digitacion: "completa" });
      expect(texto.split('"^8va"').length - 1).toBe(ottavas.length);
      for (const r of ottavas) {
        expect(texto[r.ini]).toMatch(/[A-Ga-g]/);
        expect(texto[r.fin]).toMatch(/[A-Ga-g]/);
        expect(r.fin).toBeGreaterThan(r.ini);
        // El rótulo va pegado a la primera nota (con su dedo entre medias).
        expect(texto.slice(0, r.ini)).toMatch(/"\^8va"!\d!$/);
      }
    }
  });

  test("la digitación, en los pasos del pulgar, completa o sin ella; abcjs lo lee sin avisos en las 24", () => {
    for (const t of todas) {
      for (const p of ESCALADOS) {
        const grados = [1, 6, 4, 5, 2, 3, 7, 1];
        const cs = compases(t, grados, p);
        const enPulgar = cs.reduce((s, c) => s + deLaEscala(c).filter((e) => e.pulgar).length, 0);
        const cuenta = { pulgar: enPulgar, completa: 15 * grados.length, sin: 0 };
        for (const digitacion of ["pulgar", "completa", "sin"]) {
          const texto = abc(t, grados, p, { porLinea: 3, digitacion });
          expect([t.id, digitacion, (texto.match(/![1-5]!/g) || []).length]).toEqual([t.id, digitacion, cuenta[digitacion]]);
          const tune = ABCJS.parseOnly(texto)[0];
          expect([t.id, p.id, digitacion, tune.warnings || []]).toEqual([t.id, p.id, digitacion, []]);
          expect(tune.lines.filter((l) => l.staff).length).toBe(Math.ceil(grados.length / 3));
        }
      }
    }
  });

  test("las semicorcheas van barradas por tiempos: el silencio y tres, y luego de cuatro en cuatro", () => {
    const texto = abc(tonalidad("C"), [1], patron("escalas-bajan-suben"), { digitacion: "sin" });
    expect(texto).toContain('[V:1] "C"z/ c\'/b/a/ g/f/e/d/ c/B/A/G/ F/E/D/C/ |]');
  });
});

describe("el sonido de las escalas (fase 130)", () => {
  test("lo escrito bajo 8va suena a su altura: el plan lleva las notas reales, en semicorcheas", () => {
    const t = tonalidad("E");
    const cs = compases(t, [1, 5, 1, 4, 5, 1], patron("escalas-bajan-suben"));
    const plan = planPatron(cs, { tempo: 80 });
    const derecha = plan.eventos.filter((e) => e.canal === CANAL_DERECHA);
    // 15 notas por compás y vuelta; la más aguda, la real (por encima del do6), no la escrita.
    expect(derecha.length).toBe(15 * cs.length * plan.vueltas);
    const masAguda = Math.max(...derecha.map((e) => e.nota));
    const escritas = cs.flatMap((c) => deLaEscala(c).map((e) => e.notas[0].midi));
    expect(masAguda).toBe(Math.max(...escritas));
    expect(masAguda).toBeGreaterThan(84);
    // Una semicorchea a negra 80 son 0,1875 s.
    const primeras = derecha.slice(0, 2).map((e) => e.t);
    expect(primeras[1] - primeras[0]).toBeCloseTo(0.1875, 5);
  });
});

describe("los compases por línea (fase 130)", () => {
  test("mandan los de la ficha o los del patrón; en un móvil, dos como mucho", () => {
    expect(disposicion(1600, 3).porLinea).toBe(3);
    expect(disposicion(1600, 1).porLinea).toBe(1);
    expect(disposicion(1600, 0).porLinea).toBe(4);
    expect(disposicion(350, 3).porLinea).toBe(2);
    expect(disposicion(350, 1).porLinea).toBe(1);
    expect(patron("escalas-bajan-suben").porLinea).toBe(3);
    // Las semicorcheas, en un móvil, de una en una.
    expect(disposicion(350, 3, patron("escalas-ola").porLineaMovil).porLinea).toBe(1);
    expect(disposicion(1600, 3, patron("escalas-ola").porLineaMovil).porLinea).toBe(3);
    expect(disposicion(350, 0, patron("alberti").porLineaMovil).porLinea).toBe(2);
  });
});

describe("la última línea (fase 130)", () => {
  test("se estira solo si está completa o es la única", () => {
    const p = patron("escalas-ola");
    const cabeza = (grados, porLinea) => abc(tonalidad("Eb"), grados, p, { porLinea }).includes("%%stretchlast 1");
    expect(cabeza([1, 5, 1, 4, 5, 1], 3)).toBe(true); // 3 + 3
    expect(cabeza([1, 5, 1, 4], 3)).toBe(false); // 3 + 1: el cuarto no ocupa todo el ancho
    expect(cabeza([1, 5], 4)).toBe(true); // una sola línea
    expect(cabeza([1, 5, 5, 1], 4)).toBe(true);
    // abcjs lo lee igual sin la directiva.
    expect(ABCJS.parseOnly(abc(tonalidad("Eb"), [1, 5, 1, 4], p, { porLinea: 3 }))[0].warnings || []).toEqual([]);
  });
});

// --- Fase 138: el V mayor de una menor ---------------------------------------------

test("el V mayor de una menor lleva la sensible, escrita con su alteración", () => {
  const V = DOMINANTE;
  const cs = compases(tonalidad("Am"), [1, 7, 6, V], patron("negras"));
  expect(cs.map((c) => c.cifrado.texto)).toEqual(["Am", "G", "F", "E"]);
  expect(cs[3].cifrado.romano).toBe("V");
  expect(cs[3].derecha[0].notas.map((n) => n.midi % 12).sort((a, b) => a - b)).toEqual([4, 8, 11]);
  // La sensible solo en su compás: el VII del segundo sigue siendo sol natural.
  expect(cs[1].derecha[0].notas.some((n) => n.escrita)).toBe(false);
  expect(abc(tonalidad("Am"), [1, 7, 6, V], patron("negras"))).toContain("[E^GB]");
  expect(abc(tonalidad("Dm"), [1, V], patron("redondas"))).toContain('"A"[^CEA]8');
  // Con bemol en la armadura la sensible es un becuadro; con sostenido, un doble sostenido.
  expect(abc(tonalidad("Cm"), [1, V], patron("redondas"))).toMatch(/"G"\[[^\]]*=B/);
  expect(abc(tonalidad("G#m"), [1, V], patron("redondas"))).toContain("^^F");
  for (const t of TONALIDADES.filter((x) => x.modo === "menor")) {
    for (const p of PATRONES) {
      const tocados = compases(tonalidad(t.id), [1, 4, V, 1, 6, V], p);
      const raiz = tocados[2].cifrado.raiz.midi % 12;
      for (const c of [tocados[2], tocados[5]]) {
        const acorde = c.derecha.filter((e) => !e.escala).flatMap((e) => e.notas);
        for (const n of acorde) expect([0, 4, 7]).toContain((n.midi - raiz + 120) % 12);
      }
    }
  }
  // En una mayor es su quinto, sin más.
  expect(compases(tonalidad("C"), [1, V], patron("negras"))[1].cifrado.texto).toBe("G");
});

describe("a pantalla completa (fase 147)", () => {
  // Un dibujo de mentira: cada línea mide 180 de alto y el ancho es el pedido.
  const medidor = (n) => (porLinea, staffwidth) => ({ ancho: staffwidth + 16, alto: 180 * Math.ceil(n / porLinea) });
  const antes = (hueco, n) => Math.min(hueco.ancho / 756, hueco.alto / (180 * Math.ceil(n / 4)));

  test("cuatro redondas en un proyector: una línea, y las notas bastante más grandes que con el ancho fijo", () => {
    const hueco = { ancho: 1100, alto: 500 };
    const r = aPantallaCompleta(hueco, { compases: 4, toques: 1 }, medidor(4));
    expect(r.porLinea).toBe(4);
    expect(r.escala).toBeGreaterThan(antes(hueco, 4) * 1.5);
  });

  test("lo elegido cabe siempre en el hueco, a lo ancho y a lo alto", () => {
    for (const hueco of [{ ancho: 1100, alto: 500 }, { ancho: 1700, alto: 800 }, { ancho: 700, alto: 900 }, { ancho: 340, alto: 560 }])
      for (const n of [1, 2, 3, 4, 6, 8, 12])
        for (const toques of [1, 4, 8, 16]) {
          const r = aPantallaCompleta(hueco, { compases: n, toques }, medidor(n));
          const caja = medidor(n)(r.porLinea, r.staffwidth);
          expect(caja.ancho * r.escala).toBeLessThanOrEqual(hueco.ancho + 1e-6);
          expect(caja.alto * r.escala).toBeLessThanOrEqual(hueco.alto + 1e-6);
          expect(r.staffwidth).toBeGreaterThanOrEqual(anchoMinimo(Math.min(r.porLinea, n), toques));
        }
  });

  test("en un móvil reparte los compases en más líneas", () => {
    expect(aPantallaCompleta({ ancho: 340, alto: 560 }, { compases: 4, toques: 4 }, medidor(4)).porLinea).toBeLessThan(4);
  });

  test("manda el reparto que pide la ficha", () => {
    expect(aPantallaCompleta({ ancho: 1100, alto: 500 }, { compases: 6, toques: 16, fijo: 3 }, medidor(6)).porLinea).toBe(3);
  });
});
