// El editor del texto de las fichas (fase 143): lo que no necesita navegador.
import { expect, test } from "bun:test";

import { ATAJO_ENCABEZADO_1, ATAJO_ENCABEZADO_2, normalizarEnlace } from "./editor_texto.js";

test("un enlace sin protocolo se entiende como https", () => {
  expect(normalizarEnlace("apps.iesmartinabescos.es/x")).toBe("https://apps.iesmartinabescos.es/x");
  expect(normalizarEnlace("  https://a.org  ")).toBe("https://a.org");
  expect(normalizarEnlace("http://a.org")).toBe("http://a.org");
  expect(normalizarEnlace("mailto:alguien@a.org")).toBe("mailto:alguien@a.org");
});

test("javascript: y los demás protocolos no son enlaces", () => {
  expect(normalizarEnlace("javascript:alert(1)")).toBe("");
  expect(normalizarEnlace("JavaScript:alert(1)")).toBe("");
  expect(normalizarEnlace("data:text/html,x")).toBe("");
  expect(normalizarEnlace("   ")).toBe("");
});

test("# da Encabezado 1 y ## Encabezado 2, como en Obsidian", () => {
  expect(ATAJO_ENCABEZADO_1.test("# ")).toBe(true);
  expect(ATAJO_ENCABEZADO_1.test("## ")).toBe(false);
  expect(ATAJO_ENCABEZADO_2.test("## ")).toBe(true);
  expect(ATAJO_ENCABEZADO_2.test("### ")).toBe(false);
});
