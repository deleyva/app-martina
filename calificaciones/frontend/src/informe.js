// Lo que el informe dice de la nota de una evaluación (fase 120).
//
// El informe enseña la calificación que el profesor pone a mano (la columna
// «Obs.» del Registro), nunca la media calculada. Por eso estas funciones solo
// leen `manual` y `con_datos` del bloque: lo que no se lee no se puede colar.

import { estiloCualitativa } from './estilos.js';

const FRASES = {
  IN: 'El alumno/a presenta dificultades que requieren atención inmediata para completar las tareas y pruebas no calificadas.',
  SB: 'Demuestra un dominio excelente de las competencias musicales evaluadas, destacando en todas las áreas.',
};
const FRASE_RESTO =
  'Muestra un progreso adecuado, integrando los conocimientos teóricos con la práctica instrumental y el análisis auditivo.';

// La nota de la tarjeta y del párrafo de observaciones.
export function notaDelInforme(bloque) {
  const clave = bloque?.manual || '';
  const estilo = estiloCualitativa(clave);
  return {
    clave,
    puesta: clave !== '',
    estilo,
    frase: clave === '' ? '' : FRASES[clave] || FRASE_RESTO,
  };
}

// Una línea de «Progresión por evaluación».
export function progresionDelInforme(bloque) {
  const clave = bloque?.manual || '';
  if (clave !== '') return { estado: 'puesta', clave, estilo: estiloCualitativa(clave) };
  return { estado: bloque?.con_datos ? 'sin_calificar' : 'sin_datos', clave: '', estilo: estiloCualitativa('') };
}

// Los comentarios de la evaluación que van al informe (fase 125): solo los que
// el profesor marcó. Un comentario sin marcar es para él y no sale impreso.
export function comentariosDelInforme(bloque) {
  return (bloque?.comentarios || []).filter((c) => c.en_informe === true);
}
