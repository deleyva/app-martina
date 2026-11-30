// Hablar con Django. Todo lo que la pantalla sabe sale de aquí.

export const config = JSON.parse(document.getElementById('config').textContent);
const csrf = document.querySelector('[name=csrfmiddlewaretoken]')?.value || '';

// Con la sesión caducada Django redirige al login y `fetch` lo sigue: llega un
// 200 con HTML. Se reconoce porque la respuesta no es JSON.
export class SesionCaducada extends Error {
  constructor() {
    super('La sesión ha caducado');
    this.name = 'SesionCaducada';
  }
}

async function pedir(url, opciones = {}) {
  const respuesta = await fetch(url, {
    credentials: 'same-origin',
    ...opciones,
    headers: { 'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': csrf, ...(opciones.headers || {}) },
  });
  const tipo = respuesta.headers.get('content-type') || '';
  if (!tipo.includes('application/json')) {
    if (respuesta.redirected || respuesta.ok) throw new SesionCaducada();
    const error = new Error(respuesta.status === 404 ? 'No encontrado' : `Error ${respuesta.status}`);
    error.status = respuesta.status;
    throw error;
  }
  const datos = await respuesta.json();
  if (!respuesta.ok) {
    const error = new Error(datos.error || `Error ${respuesta.status}`);
    error.status = respuesta.status;
    throw error;
  }
  return datos;
}

function formulario(campos) {
  const datos = new FormData();
  // `append` con tres argumentos exige un Blob: un texto va con dos. Una lista
  // repite la clave, que es como Django lee varios valores.
  Object.entries(campos).forEach(([clave, valor]) => {
    if (valor instanceof Blob) datos.append(clave, valor, valor.name || 'archivo');
    else if (Array.isArray(valor)) valor.forEach((v) => datos.append(clave, v));
    else datos.append(clave, valor);
  });
  return datos;
}

const enviar = (url, campos) => pedir(url, { method: 'POST', body: formulario(campos) });

export const api = {
  estado: () => pedir(`${config.base}estado/`),
  historial: () => pedir(`${config.base}historial.json`),
  // Faltas, retrasos, material y notas de clase (fase 102).
  asistencia: () => pedir(`${config.base}asistencia.json`),
  // La marca se escribe por el mismo camino que al pasar lista en clase.
  notaEnInforme: (sesion, alumno, valor) =>
    pedir(`/clases/sessions/${sesion}/lista/marcar/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ alumno, nota_en_informe: valor }),
    }),
  // `celdas`: [[prueba, valor], …] de un mismo alumno. Van todas en una petición.
  guardarNotas: (alumno, celdas) =>
    enviar(`${config.base}nota/`, {
      alumno,
      prueba: celdas.map(([prueba]) => prueba),
      valor: celdas.map(([, valor]) => valor),
    }),
  guardarManual: (alumno, ambito, calificacion) =>
    enviar(`${config.base}nota-manual/`, { alumno, ambito, calificacion }),
  subirFichero: (prueba, alumno, tipo, archivo) =>
    enviar(`${config.base}evidencia/`, { prueba, alumno, tipo, archivo }),
  subirTexto: (prueba, alumno, texto) =>
    enviar(`${config.base}evidencia/`, {
      prueba,
      alumno,
      tipo: /^https?:\/\//.test(texto) ? 'enlace' : 'texto',
      texto,
    }),
  borrarEvidencia: (id) => enviar(`/calificaciones/evidencia/${id}/borrar/`, {}),
  evidencia: (id) => pedir(`/calificaciones/evidencia/${id}/estado/`),
  revertir: (id) => enviar(`/calificaciones/cambio/${id}/revertir/`, { grupo: config.grupo }),
  empezar: (trimestre, campos) => enviar(`${config.base}plan/adoptar/?t=${trimestre}`, campos),
  crearPrueba: (instrumento, nombre, fecha) =>
    enviar(`/calificaciones/instrumento/${instrumento}/prueba/`, fecha ? { nombre, fecha } : { nombre }),
  editarPrueba: (id, campos) => enviar(`/calificaciones/prueba/${id}/`, campos),
  // `paso`: -1 lo adelanta un puesto, 1 lo atrasa. El orden es del plan.
  moverInstrumento: (id, paso) => enviar(`/calificaciones/instrumento/${id}/mover/`, { paso }),
  // Comentarios de cada evaluación (fase 125). Los tres contestan con el bloque del alumno.
  crearComentario: (alumno, trimestre, texto, enInforme) =>
    enviar(`${config.base}comentario/`, { alumno, trimestre, texto, en_informe: enInforme ? '1' : '0' }),
  comentarioEnInforme: (id, valor) => enviar(`${config.base}comentario/${id}/`, { en_informe: valor ? '1' : '0' }),
  borrarComentario: (id) => enviar(`${config.base}comentario/${id}/`, { borrar: '1' }),
  // Subgrupos de un grupo mixto (fase 125): las letras posibles y lo que propone cada foto.
  subgrupos: () => pedir(`${config.base}subgrupos/`),
  guardarSubgrupos: (asignaciones) =>
    pedir(`${config.base}subgrupos/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ asignaciones }),
    }),
};

export const rutaGrupo = (id, trimestre) => `${config.ruta_grupo.replace('{id}', id)}?t=${trimestre}`;
export const rutaPlan = (id) => `/calificaciones/plan/${id}/`;
export const rutaExportar = (trimestre, por) => `${config.base}exportar/?t=${trimestre}&por=${por}`;
