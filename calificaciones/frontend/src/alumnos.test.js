import { describe, expect, test } from 'bun:test';
import {
  alumnosVisibles, filtrarAlumnos, guardarOrden, leerOrden, nombreDe, ordenarAlumnos,
} from './alumnos.js';

let siguiente = 1;
function alumno(nombre_pila, apellidos, subgrupo = '') {
  const id = siguiente++;
  return { id, nombre: `${nombre_pila} ${apellidos}`.trim(), nombre_pila, apellidos, subgrupo };
}

const ana = alumno('Ana', 'Zapata Ruiz', 'F');
const alvaro = alumno('Álvaro', 'Muñoz Gil', 'H');
const bea = alumno('Beatriz', 'Muno Sanz', 'F');
const carlos = alumno('Carlos', 'Álvarez de la Fuente', 'H');
const maria = alumno('María José', 'Abad Ortiz', 'F');
// Uno sin nombre y apellidos por separado (pasa en 4-AC-BIL): solo `nombre`.
const suelto = { id: siguiente++, nombre: 'Lucía Torres Ramos', nombre_pila: '', apellidos: '', subgrupo: '' };
const TODOS = [ana, alvaro, bea, carlos, maria, suelto];

const ids = (lista) => lista.map((a) => a.id);

describe('ordenar (C899, C900)', () => {
  test('por apellidos, con tildes y eñes en su sitio', () => {
    expect(ordenarAlumnos(TODOS, 'apellidos').map((a) => nombreDe(a, 'apellidos'))).toEqual([
      'Abad Ortiz, María José',
      'Álvarez de la Fuente, Carlos',
      // «Lucía Torres Ramos» no tiene apellidos guardados: va por su nombre, en la L.
      'Lucía Torres Ramos',
      'Muno Sanz, Beatriz',
      'Muñoz Gil, Álvaro',
      'Zapata Ruiz, Ana',
    ]);
  });

  test('por nombre, con el nombre de pila delante', () => {
    expect(ordenarAlumnos(TODOS, 'nombre').map((a) => nombreDe(a, 'nombre'))).toEqual([
      'Álvaro Muñoz Gil',
      'Ana Zapata Ruiz',
      'Beatriz Muno Sanz',
      'Carlos Álvarez de la Fuente',
      'Lucía Torres Ramos',
      'María José Abad Ortiz',
    ]);
  });

  test('sin apellidos nunca sale «, »', () => {
    for (const orden of ['nombre', 'apellidos']) {
      for (const a of TODOS) expect(nombreDe(a, orden).startsWith(',')).toBe(false);
      expect(nombreDe(suelto, orden)).toBe('Lucía Torres Ramos');
    }
  });

  test('mismos apellidos: decide el nombre; mismo todo: el id, y el orden no depende de la entrada', () => {
    const p1 = alumno('Pablo', 'Gil Gil');
    const p2 = alumno('Andrés', 'Gil Gil');
    const p3 = alumno('Andrés', 'Gil Gil');
    const esperado = ids(ordenarAlumnos([p1, p2, p3], 'apellidos'));
    expect(esperado).toEqual([p2.id, p3.id, p1.id]);
    for (const entrada of [[p3, p2, p1], [p2, p1, p3], [p1, p3, p2]]) {
      expect(ids(ordenarAlumnos(entrada, 'apellidos'))).toEqual(esperado);
    }
  });

  test('no cambia la lista que recibe', () => {
    const copia = [...TODOS];
    ordenarAlumnos(TODOS, 'apellidos');
    expect(TODOS).toEqual(copia);
  });
});

describe('subgrupos (C905)', () => {
  test('«F» deja solo a los de la F, en el orden pedido', () => {
    expect(ids(alumnosVisibles(TODOS, { orden: 'apellidos', subgrupo: 'F' }))).toEqual([maria.id, bea.id, ana.id]);
    expect(ids(alumnosVisibles(TODOS, { orden: 'apellidos', subgrupo: 'H' }))).toEqual([carlos.id, alvaro.id]);
  });

  test('sin subgrupo, todos; y F más H más los que no tienen letra son el grupo entero', () => {
    expect(filtrarAlumnos(TODOS, '')).toHaveLength(TODOS.length);
    const sinLetra = TODOS.filter((a) => !a.subgrupo);
    expect(filtrarAlumnos(TODOS, 'F').length + filtrarAlumnos(TODOS, 'H').length + sinLetra.length).toBe(TODOS.length);
  });
});

describe('la elección del orden se recuerda (C899)', () => {
  function almacen(inicial = {}) {
    const datos = { ...inicial };
    return { getItem: (k) => datos[k] ?? null, setItem: (k, v) => { datos[k] = v; }, datos };
  }

  test('se guarda y se lee', () => {
    const a = almacen();
    expect(leerOrden(a)).toBe('nombre');
    guardarOrden('apellidos', a);
    expect(leerOrden(a)).toBe('apellidos');
  });

  test('un valor raro o un almacén que falla dan «nombre»', () => {
    expect(leerOrden(almacen({ 'calificaciones.orden': 'edad' }))).toBe('nombre');
    expect(leerOrden({ getItem: () => { throw new Error('bloqueado'); } })).toBe('nombre');
    expect(() => guardarOrden('apellidos', { setItem: () => { throw new Error('lleno'); } })).not.toThrow();
  });
});
