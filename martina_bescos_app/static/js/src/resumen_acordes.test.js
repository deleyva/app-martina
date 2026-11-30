import { describe, expect, test } from "bun:test";
import {
  colapsar,
  expandir,
  forma,
  familia,
  filas,
  grado,
  leerSecciones,
  resumenHtml,
  resumir,
  tonicaDe,
  vueltas,
} from "./resumen_acordes.js";

// Una canción con las dos formas de marcar secciones del repertorio, una nota
// que no es sección, un bloque de ritmo y una vuelta instrumental de más en
// el primer estribillo (como Levitating). Letra inventada.
const CANCION = `{title: Prueba}
{key: Am}
{comment: Cifrado en La menor con cejilla en el traste 2}

{start_of_ritmo: Ritmo base}
BO: x . x . x . x .
{end_of_ritmo}

{comment: Intro}
[Am] | [Em] | [Dm] | [Am] |

{start_of_verse: Estrofa 1}
[Am]la la la [Em]la
[Dm]la la [Am]la
[Am]la la la [Em]la
[Dm]la la [Am]la
{end_of_verse}

{start_of_verse: Preestribillo}
[Am]le le [Em]le
[Dm]le le [Am]le
{end_of_verse}

{start_of_chorus: Estribillo}
[Am]li [Em]li [Dm]li [Am]li
[Am]li [Em]li [Dm]li [Am]li
[Am] | [Em] | [Dm] | [Am] |
{end_of_chorus}

{start_of_verse: Estrofa 2}
[Am]la la la [Em]la
[Dm]la la [Am]la
[Am]la la la [Em]la
[Dm]la la [Am]la
{end_of_verse}

{start_of_verse: Preestribillo}
[Am]le le [Em]le
[Dm]le le [Am]le
{end_of_verse}

{start_of_chorus: Estribillo}
[Am]li [Em]li [Dm]li [Am]li
[Am]li [Em]li [Dm]li [Am]li
{end_of_chorus}

{start_of_verse: Preestribillo}
[Am]le le [Em]le
[Dm]le le [Am]le
[Am]le le [Em]le
{end_of_verse}

{comment: Final}
[F] [G] [Am]
`;

describe("leerSecciones", () => {
  test("lee entornos y comentarios de sección; las notas y el ritmo no cuentan", () => {
    const { tonica, secciones } = leerSecciones(CANCION);
    expect(tonica).toEqual({ altura: 9, menor: true });
    expect(secciones.map((s) => s.nombre)).toEqual([
      "Intro", "Estrofa 1", "Preestribillo", "Estribillo", "Estrofa 2",
      "Preestribillo", "Estribillo", "Preestribillo", "Final",
    ]);
    expect(secciones[0].acordes).toEqual(["Am", "Em", "Dm", "Am"]);
    expect(secciones[8].acordes).toEqual(["F", "G", "Am"]);
  });

  test("ningún acorde se pierde ni se inventa", () => {
    const { secciones } = leerSecciones(CANCION);
    const total = secciones.reduce((n, s) => n + s.acordes.length, 0);
    const enLaLetra = CANCION.split("\n").filter((l) => !l.startsWith("{"))
      .reduce((n, l) => n + (l.match(/\[[A-G][^\]]*\]/g) || []).length, 0);
    expect(total).toBe(enLaLetra);
  });

  test("entornos sin etiqueta, abreviados, label= y {chorus}", () => {
    const { secciones } = leerSecciones(`{sov}
[C]a [G]b
{eov}
{start_of_chorus}
[F]c [C]d
{end_of_chorus}
{start_of_bridge label="Puente largo"}
[Am]e
{end_of_bridge}
{chorus}
{start_of_tab}
[E]-----0---
{end_of_tab}`);
    expect(secciones.map((s) => [s.nombre, s.acordes])).toEqual([
      ["Estrofa", ["C", "G"]],
      ["Estribillo", ["F", "C"]],
      ["Puente largo", ["Am"]],
      ["Estribillo", ["F", "C"]],
    ]);
  });

  test("acordes fuera de toda sección: van a una sin nombre; N.C. y anotaciones no son acordes", () => {
    const { secciones, tonica } = leerSecciones(`[G]uno [N.C.]dos [*rit.]tres
{comment: Compás de tres: cuenta un-dos-tres}
[D]cuatro`);
    expect(secciones).toEqual([{ nombre: null, acordes: ["G", "D"] }]);
    expect(tonica).toEqual({ altura: 7, menor: false });
  });

  test("comentarios con nombre de sección sí, notas no", () => {
    const nombres = (t) => leerSecciones(t).secciones.map((s) => s.nombre);
    for (const c of ["Intro", "Post-Chorus 1", "Half Verse", "PRIMERA ESTROFA", "Solo", "Interludio", "General Riff"]) {
      expect(nombres(`{comment: ${c}}\n[C]x`)).toEqual([c]);
    }
    for (const c of ["Cifrado en Re mayor", "Chords used", "We gotta make a decision",
      "Instrumental. El riff no para; lo que cambia es la nota con la que arranca cada compás"]) {
      expect(nombres(`{comment: ${c}}\n[C]x`)).toEqual([null]);
    }
  });
});

describe("vueltas", () => {
  test("Estrofa de Levitating: una vuelta de cuatro, cuatro veces", () => {
    const s = "Am Em Dm Am Am Em Dm Am Am Em Dm Am Am Em Dm Am".split(" ");
    expect(vueltas(s)).toEqual([{ acordes: ["Am", "Em", "Dm", "Am"], veces: 4 }]);
  });

  test("un acorde que sigue sonando no parte la vuelta", () => {
    const s = "Am Em Dm Am Am Em".split(" ");
    expect(vueltas(s)).toEqual([{ acordes: s, veces: 1 }]);
  });

  test("un solo acorde repetido, si es toda la sección", () => {
    expect(vueltas(["E", "E", "E", "E"])).toEqual([{ acordes: ["E"], veces: 4 }]);
  });

  test("anacrusa y luego vueltas", () => {
    expect(vueltas("D G C G C G C".split(" "))).toEqual([
      { acordes: ["D"], veces: 1 },
      { acordes: ["G", "C"], veces: 3 },
    ]);
  });

  test("propiedad: desplegar las vueltas devuelve la secuencia, para cualquier secuencia", () => {
    let semilla = 7;
    const azar = (n) => { semilla = (semilla * 1103515245 + 12345) % 2147483648; return semilla % n; };
    const ALFABETO = ["C", "G", "Am", "F", "Dm", "E7"];
    for (let caso = 0; caso < 3000; caso++) {
      // Mitad al azar puro, mitad con patrones repetidos para que haya vueltas.
      const s = [];
      const largo = azar(40);
      while (s.length < largo) {
        const patron = Array.from({ length: 1 + azar(5) }, () => ALFABETO[azar(ALFABETO.length)]);
        const veces = caso % 2 ? 1 : 1 + azar(4);
        for (let k = 0; k < veces; k++) s.push(...patron);
      }
      const v = vueltas(s);
      expect(expandir(v)).toEqual(s);
      expect(v.every((x) => x.veces >= 1 && x.acordes.length >= 1)).toBe(true);
    }
  });
});

describe("forma", () => {
  test("cifrado compás a compás: el acorde que dura dos compases sale una vez", () => {
    const s = "G G Em Em C D G G G G Em Em C D G G".split(" ");
    expect(forma(s)).toEqual([{ acordes: ["G", "Em", "C", "D", "G"], veces: 2 }]);
  });

  test("Levitating no cambia: la vuelta acaba y empieza en Am", () => {
    const s = "Am Em Dm Am Am Em Dm Am Am Em Dm Am Am Em Dm Am".split(" ");
    expect(forma(s)).toEqual([{ acordes: ["Am", "Em", "Dm", "Am"], veces: 4 }]);
  });

  test("propiedad: la forma solo pierde cuánto dura cada acorde", () => {
    let semilla = 11;
    const azar = (n) => { semilla = (semilla * 1103515245 + 12345) % 2147483648; return semilla % n; };
    const ALFABETO = ["C", "G", "Am", "F"];
    for (let caso = 0; caso < 3000; caso++) {
      const s = [];
      const largo = azar(40);
      while (s.length < largo) {
        const patron = Array.from({ length: 1 + azar(5) }, () => ALFABETO[azar(ALFABETO.length)]);
        for (let k = 0, veces = 1 + azar(4); k < veces; k++) for (const a of patron) for (let d = 0, dur = 1 + azar(2); d < dur; d++) s.push(a);
      }
      expect(colapsar(expandir(forma(s)))).toEqual(colapsar(s));
    }
  });
});

describe("resumir y filas", () => {
  test("Estrofa 2 y el segundo Estribillo salen solo con su nombre; el preestribillo recortado lleva acordes", () => {
    const r = resumir(leerSecciones(CANCION).secciones);
    const ver = r.map((s) => [s.nombre, s.repite, s.veces]);
    expect(ver).toEqual([
      ["Intro", false, null],
      ["Estrofa 1", false, null],
      ["Preestribillo", false, null],
      ["Estribillo", false, null],
      ["Estrofa 2", true, null],
      ["Preestribillo", true, null],
      ["Estribillo", true, 2],
      ["Preestribillo", false, null],
      ["Final", false, null],
    ]);
    expect(r[3].vueltas).toEqual([{ acordes: ["Am", "Em", "Dm", "Am"], veces: 3 }]);
  });

  test("las repeticiones seguidas van en una fila", () => {
    const f = filas(resumir(leerSecciones(CANCION).secciones));
    expect(f.map((x) => (x.seccion ? x.seccion.nombre : x.repeticiones.map((s) => s.nombre).join(" · ")))).toEqual([
      "Intro", "Estrofa 1", "Preestribillo", "Estribillo", "Estrofa 2 · Preestribillo · Estribillo", "Preestribillo", "Final",
    ]);
  });

  test("la primera de cada familia lleva sus acordes aunque coincidan con otra familia", () => {
    const r = resumir([
      { nombre: "Intro", acordes: ["C", "G"] },
      { nombre: "Estrofa", acordes: ["C", "G"] },
    ]);
    expect(r.map((s) => s.repite)).toEqual([false, false]);
  });

  test("la misma vuelta en bucle, escrita con o sin el acorde final repetido, es una repetición", () => {
    const vuelta = (veces, cierre) => {
      const s = [];
      for (let k = 0; k < veces; k++) s.push("Am", "Em", "Dm", ...(cierre ? ["Am"] : []));
      return s;
    };
    const r = resumir([
      { nombre: "Post-Chorus", acordes: vuelta(4, true) },
      { nombre: "Post-Chorus", acordes: vuelta(4, false) },
      { nombre: "Post-Chorus", acordes: vuelta(2, false) },
      { nombre: "Post-Chorus", acordes: ["Am", "Em", "G"] },
    ]);
    expect(r.map((s) => [s.repite, s.veces])).toEqual([[false, null], [true, null], [true, 2], [false, null]]);
  });

  test("familias", () => {
    expect(familia("Estrofa 2")).toBe("estrofa");
    expect(familia("PRIMERA ESTROFA")).toBe("estrofa");
    expect(familia("Post-Chorus 1")).toBe("post chorus");
    expect(familia("Estribillo")).toBe(familia("Estribillo 3"));
    expect(familia("Preestribillo")).not.toBe(familia("Estribillo"));
  });
});

describe("grados", () => {
  const DO = tonicaDe("C");
  const LAm = tonicaDe("Am");
  const casos = [
    [DO, "C", "I", "T"], [DO, "Dm", "ii", "S"], [DO, "Em", "iii", "T"], [DO, "F", "IV", "S"],
    [DO, "G", "V", "D"], [DO, "Am", "vi", "T"], [DO, "Bdim", "vii°", "D"], [DO, "G7", "V7", "D"],
    [DO, "Bb", "♭VII", "S"], [DO, "Ab", "♭VI", "S"], [DO, "Fm", "iv", "S"], [DO, "D", "II", "S"],
    [DO, "Cmaj7", "Imaj7", "T"], [DO, "Dm7", "ii7", "S"], [DO, "Bm7b5", "viiø7", "D"], [DO, "Gsus4", "Vsus4", "D"],
    [DO, "Caug", "I+", "T"], [DO, "C/E", "I⁶", "T"], [DO, "C/G", "I⁶₄", "T"], [DO, "G7/B", "V⁶₅", "D"],
    [DO, "G7/D", "V⁴₃", "D"], [DO, "G7/F", "V⁴₂", "D"], [DO, "C/Bb", "I/♭7", "T"], [DO, "Cadd9", "Iadd9", "T"],
    [LAm, "Am", "i", "T"], [LAm, "Bdim", "ii°", "S"], [LAm, "C", "III", "T"], [LAm, "Dm", "iv", "S"],
    [LAm, "Em", "v", "D"], [LAm, "E7", "V7", "D"], [LAm, "F", "VI", "S"], [LAm, "G", "VII", "D"],
    [LAm, "G#dim", "♯vii°", "D"], [LAm, "D", "IV", "S"], [LAm, "Bb", "♭II", "S"],
  ];
  for (const [t, acorde, texto, funcion] of casos) {
    test(`${acorde} en ${t.menor ? "La menor" : "Do mayor"} es ${texto}`, () => {
      expect(grado(acorde, t)).toEqual({ texto, funcion });
    });
  }

  test("sin tonalidad, el acorde tal cual", () => {
    expect(grado("G", null)).toEqual({ texto: "G", funcion: null });
  });

  test("propiedad: transportar la tonalidad y el acorde a la vez no cambia el grado", () => {
    const SOST = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
    const BEM = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
    const SUFIJOS = ["", "m", "7", "m7", "maj7", "dim", "m7b5", "sus4", "aug", "add9", "6"];
    const mover = (nota, k, tabla) => tabla[(tonicaDe(nota).altura + k + 120) % 12];
    for (const menor of [false, true]) {
      for (let tonica = 0; tonica < 12; tonica++) {
        for (let raiz = 0; raiz < 12; raiz++) {
          for (const suf of SUFIJOS) {
            for (const bajo of [null, (raiz + 4) % 12, (raiz + 10) % 12]) {
              const acorde = SOST[raiz] + suf + (bajo === null ? "" : "/" + SOST[bajo]);
              const t = { altura: tonica, menor };
              const base = grado(acorde, t);
              for (let k = -11; k <= 11; k++) {
                const tabla = k % 2 ? BEM : SOST;
                const movido = mover(SOST[raiz], k, tabla) + suf + (bajo === null ? "" : "/" + mover(SOST[bajo], k, tabla));
                expect(grado(movido, { altura: (tonica + k + 120) % 12, menor })).toEqual(base);
              }
            }
          }
        }
      }
    }
  });
});

describe("resumenHtml", () => {
  test("escapa nombres y acordes", () => {
    const html = resumenHtml({ tonica: null, secciones: [{ nombre: "<img src=x onerror=alert(1)>", acordes: ["C<b>"] }] });
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img");
    expect(html).not.toContain("C<b>");
  });

  test("en funciones, grados con la clase de su función; en acordes, el tono que se ve", () => {
    const datos = leerSecciones(CANCION);
    const f = resumenHtml(datos, { vista: "funciones" });
    expect(f).toContain('<b class="crs-ac crs-T" title="Tónica · Am">i</b>');
    expect(f).toContain('<b class="crs-ac crs-D" title="Dominante · Em">v</b>');
    const a = resumenHtml(datos, { vista: "acordes", nombrar: (x) => x.replace("Am", "Bm") });
    expect(a).toContain('<b class="crs-ac">Bm</b>');
    expect(a).toContain('<span class="crs-veces">×2</span>');
    expect(a).toContain("Estrofa 2 · Preestribillo · Estribillo <small>2 vueltas</small>");
  });
});
