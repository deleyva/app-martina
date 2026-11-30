// Qué alumnos se ven y en qué orden (fase 125).
//
// El servidor manda la lista entera del grupo. Aquí se ordena por nombre o por
// apellidos y se deja solo un subgrupo («F» de 3-FH) si se ha elegido. Todas
// las pestañas leen la misma lista ya hecha: así no puede pasar que el
// Registro filtre y Asistencia no.

export const CLAVE_ORDEN = 'calificaciones.orden';
export const ORDENES = ['nombre', 'apellidos'];

// La colación española: «Álvarez» va con las aes y «Muñoz» después de «Muno».
const colacion = new Intl.Collator('es', { sensitivity: 'base', numeric: true });

const conApellidos = (a) => Boolean(a.apellidos && a.nombre_pila);

// Cómo se lee el nombre en la lista. Con «apellidos», «Pérez Gil, Ana»; sin
// apellidos guardados, el nombre tal cual, nunca «, Ana».
export function nombreDe(alumno, orden) {
  if (orden === 'apellidos' && conApellidos(alumno)) return `${alumno.apellidos}, ${alumno.nombre_pila}`;
  return alumno.nombre;
}

function clave(alumno, orden) {
  if (orden === 'apellidos' && conApellidos(alumno)) return [alumno.apellidos, alumno.nombre_pila];
  return [alumno.nombre, ''];
}

export function ordenarAlumnos(alumnos, orden) {
  return [...alumnos].sort((x, y) => {
    const [a1, a2] = clave(x, orden);
    const [b1, b2] = clave(y, orden);
    return colacion.compare(a1, b1) || colacion.compare(a2, b2) || x.id - y.id;
  });
}

// `''` es «todos». Un subgrupo que ya nadie tiene deja la lista vacía: quien
// lo pide (App) lo vuelve a «todos» al ver que no está en uso.
export function filtrarAlumnos(alumnos, subgrupo) {
  return subgrupo ? alumnos.filter((a) => a.subgrupo === subgrupo) : alumnos;
}

export function alumnosVisibles(alumnos, { orden, subgrupo }) {
  return ordenarAlumnos(filtrarAlumnos(alumnos, subgrupo), orden);
}

export function leerOrden(almacen = globalThis.localStorage) {
  try {
    const guardado = almacen?.getItem(CLAVE_ORDEN);
    return ORDENES.includes(guardado) ? guardado : 'nombre';
  } catch {
    return 'nombre';
  }
}

export function guardarOrden(orden, almacen = globalThis.localStorage) {
  try { almacen?.setItem(CLAVE_ORDEN, orden); } catch { /* sin almacenamiento: dura lo que la pestaña */ }
}
