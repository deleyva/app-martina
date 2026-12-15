// Rasgueos de ukelele (fase 132): el catálogo se lee con el analizador de la
// rejilla, y lo que suena son las notas del diagrama.
import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { GEOMETRIA, parsearRitmo } from "./ritmos.js";
import { analizar, indexar, posicionDeBase } from "./diagramas_acordes.js";
import { acordesEn, columnas, dondeEsta, frecuenciasDe, recortarEtiqueta, textoDeRitmo } from "./patron_rasgueo.js";

const RAIZ = join(import.meta.dir, "..", "..", "..", "..");
const catalogo = JSON.parse(readFileSync(join(RAIZ, "musica", "patrones_rasgueo.json"), "utf8"));
const base = indexar(JSON.parse(readFileSync(join(RAIZ, "martina_bescos_app", "static", "vendor", "chords-db", "ukulele.json"), "utf8")));

test("cada rasgueo del catálogo se lee sin errores y llena su compás", () => {
  expect(catalogo.patrones.length).toBeGreaterThanOrEqual(5);
  const ids = new Set();
  for (const p of catalogo.patrones) {
    expect(ids.has(p.id)).toBe(false);
    ids.add(p.id);
    const patron = parsearRitmo(textoDeRitmo({ compas: p.compas, tempo: 80, gu: p.gu }));
    expect(patron.errores).toEqual([]);
    expect(patron.voces.map((v) => v.voz)).toEqual(["GU"]);
    expect([4, 8, 16]).toContain(patron.pasos);
    // Un rasgueo sin ningún golpe no es un rasgueo.
    expect(patron.voces[0].golpes.some((g) => g > 0)).toBe(true);
  }
});

test("el analizador ve fallar un rasgueo roto", () => {
  expect(parsearRitmo(textoDeRitmo({ compas: "4/4", gu: "v v v" })).errores.length).toBeGreaterThan(0);
  expect(parsearRitmo(textoDeRitmo({ compas: "4/4", gu: "v q v v" })).errores.length).toBeGreaterThan(0);
});

const hz = (m) => 440 * 2 ** ((m - 69) / 12);

test("lo que suena son las notas del diagrama: Do y Fa en el ukelele", () => {
  const dom = posicionDeBase(base, analizar("C"));
  expect(dom.frets).toEqual([0, 0, 0, 3]);
  // sol4, do4, mi4 y do5
  expect(frecuenciasDe(dom).map((f) => Math.round(f))).toEqual([392, 262, 330, 523]);
  const fa = posicionDeBase(base, analizar("F"));
  expect(fa.frets).toEqual([2, 0, 1, 0]);
  // la4, do4, fa4 y la4
  expect(frecuenciasDe(fa)).toEqual([69, 60, 65, 69].map(hz));
});

test("los acordes que escribe el servidor tienen diagrama de ukelele", () => {
  for (const nombre of ["C", "Am", "F", "G", "Bb", "F#m", "Em", "Bm", "Dm", "Eb", "Bdim", "C#m", "Ab"]) {
    const pos = posicionDeBase(base, analizar(nombre));
    expect(pos, nombre).toBeTruthy();
    expect(frecuenciasDe(pos).length, nombre).toBe(4);
  }
});

test("sin posición no suena nada, y no se rompe", () => {
  expect(frecuenciasDe(null)).toEqual([]);
  expect(frecuenciasDe({ frets: [0, 0, 0, 3] })).toEqual([]);
});

test("los acordes de una tonalidad y los diagramas que hay que saber", () => {
  const datos = { acordes: { C: ["C", "F", "C", "G"], G: ["G", "C", "G", "D"] } };
  expect(acordesEn(datos, "C")).toEqual({ lista: ["C", "F", "C", "G"], distintos: ["C", "F", "G"] });
  expect(acordesEn(datos, "G").distintos).toEqual(["G", "C", "D"]);
  expect(acordesEn(datos, "Z")).toEqual({ lista: [], distintos: [] });
});

test("el compás avanza cada vez que se acaba la rejilla y vuelve al primero", () => {
  expect(dondeEsta(0, 8, 2)).toEqual({ paso: 0, compas: 0 });
  expect(dondeEsta(7, 8, 2)).toEqual({ paso: 7, compas: 0 });
  expect(dondeEsta(8, 8, 2)).toEqual({ paso: 0, compas: 1 });
  expect(dondeEsta(16, 8, 2)).toEqual({ paso: 0, compas: 0 });
  expect(dondeEsta(5, 4, 0)).toEqual({ paso: 1, compas: 0 });
});

describe("a pantalla completa (fase 147)", () => {
  test("sin la columna de la etiqueta, las flechas ocupan casi todo el dibujo", () => {
    const entero = `0 0 ${GEOMETRIA.ETIQUETA + 4 * GEOMETRIA.CELDA} 80`;
    const [x, y, ancho, alto] = recortarEtiqueta(entero);
    expect([y, alto]).toEqual([0, 80]);
    // Entran las dos rayas de los extremos, la primera y la última.
    expect(x).toBeLessThan(GEOMETRIA.ETIQUETA);
    expect(x + ancho).toBeGreaterThan(GEOMETRIA.ETIQUETA + 4 * GEOMETRIA.CELDA);
    expect((4 * GEOMETRIA.CELDA) / ancho).toBeGreaterThan(0.95);
  });

  test("los compases van en una fila hasta ocho, y un blues de doce, de cuatro en cuatro", () => {
    expect([1, 2, 4, 8, 12, 0].map(columnas)).toEqual([1, 2, 4, 8, 4, 1]);
  });
});
