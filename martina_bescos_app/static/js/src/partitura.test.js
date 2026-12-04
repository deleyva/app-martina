// Partituras de las fichas (fase 134).
import { expect, test } from "bun:test";

import { ajustesDe, velocidad } from "./partitura.js";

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
