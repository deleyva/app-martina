import { describe, expect, test } from 'bun:test';
import { QUALITATIVE_OPTIONS } from './estilos.js';
import { notaDelInforme, progresionDelInforme } from './informe.js';

// Un bloque de trimestre como el que manda el servidor, con medias llamativas.
function bloque(manual, medias = {}, con_datos = true) {
  return {
    manual,
    motivo: '',
    con_datos,
    nota: '7.3',
    nota2: '7.31',
    cualitativa: 'NT',
    simple: '4.2',
    simple2: '4.19',
    simple_cualitativa: 'IN',
    ...medias,
  };
}

const MEDIAS = [
  {},
  { nota: '0.0', nota2: '0', cualitativa: 'IN', simple: '0.0', simple2: '0', simple_cualitativa: 'IN' },
  { nota: '10.0', nota2: '10', cualitativa: 'SB', simple: '10.0', simple2: '10', simple_cualitativa: 'SB' },
  { nota: '', nota2: '', cualitativa: '', simple: '', simple2: '', simple_cualitativa: '' },
];

describe('la nota del informe', () => {
  test('sale de la nota manual y no cambia con las medias', () => {
    for (const manual of QUALITATIVE_OPTIONS) {
      const base = JSON.stringify(notaDelInforme(bloque(manual)));
      const baseProgresion = JSON.stringify(progresionDelInforme(bloque(manual)));
      for (const medias of MEDIAS) {
        expect(JSON.stringify(notaDelInforme(bloque(manual, medias)))).toBe(base);
        expect(JSON.stringify(progresionDelInforme(bloque(manual, medias)))).toBe(baseProgresion);
      }
    }
  });

  test('ninguna cifra de las medias llega a la salida', () => {
    for (const manual of QUALITATIVE_OPTIONS) {
      const texto = JSON.stringify([notaDelInforme(bloque(manual)), progresionDelInforme(bloque(manual))]);
      for (const cifra of ['7.3', '7.31', '4.2', '4.19']) expect(texto).not.toContain(cifra);
    }
  });

  test('con nota manual enseña esa letra aunque la media diga otra cosa', () => {
    const n = notaDelInforme(bloque('SB', { cualitativa: 'IN', simple_cualitativa: 'IN' }));
    expect(n.puesta).toBe(true);
    expect(n.estilo.label).toBe('SB');
    expect(n.estilo.full).toBe('Sobresaliente');
  });

  test('sin nota manual no cae a la media', () => {
    const n = notaDelInforme(bloque(''));
    expect(n.puesta).toBe(false);
    expect(n.estilo.full).toBe('Sin nota');
    expect(n.frase).toBe('');
  });

  test('la frase depende de la letra', () => {
    expect(notaDelInforme(bloque('IN')).frase).toContain('dificultades');
    expect(notaDelInforme(bloque('SB')).frase).toContain('excelente');
    for (const letra of ['SU', 'BI', 'NT']) expect(notaDelInforme(bloque(letra)).frase).toContain('progreso adecuado');
  });
});

describe('la progresión por evaluación', () => {
  test('distingue puesta, sin calificar y sin datos', () => {
    expect(progresionDelInforme(bloque('NT')).estado).toBe('puesta');
    expect(progresionDelInforme(bloque('')).estado).toBe('sin_calificar');
    expect(progresionDelInforme(bloque('', {}, false)).estado).toBe('sin_datos');
    // Una nota puesta a mano en una evaluación sin instrumentos se enseña igual.
    expect(progresionDelInforme(bloque('BI', {}, false)).estado).toBe('puesta');
  });
});
