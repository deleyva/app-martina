// La pantalla de calificaciones. Es la de `notas` (la SPA del curso pasado),
// copiada: el mismo marcado y las mismas clases. Lo que cambia es de dónde
// salen los datos —de Django— y que aquí no se calcula ninguna nota.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle, ArrowLeft, Award, BookOpen, CheckCircle, ClipboardList, Clock, FileText,
  HelpCircle, History, Layers, Music, Save, Users,
} from 'lucide-react';
import { api, config, rutaGrupo, SesionCaducada } from './api.js';
import { alumnosVisibles, guardarOrden, leerOrden } from './alumnos.js';
import { crearCola } from './cola.js';
import { TERMS, TERM_FONDO, TERM_LABELS } from './estilos.js';
import Registro from './Registro.jsx';
import Empezar from './Empezar.jsx';
import Historial from './Historial.jsx';
import Info from './Info.jsx';
import Informes from './Informes.jsx';
import Asistencia from './Asistencia.jsx';
import Final from './Final.jsx';
import Subgrupos from './Subgrupos.jsx';

// Cómo se distingue en la cola una calificación puesta a mano de una celda.
const MANUAL = 'manual:';
// Y un comentario de evaluación (fase 125): `comentario:nuevo:<n>`,
// `comentario:informe:<id>` o `comentario:borrar:<id>`.
const COMENTARIO = 'comentario:';
const esDe = (prefijo) => ([clave]) => String(clave).startsWith(prefijo);

const PESTANAS = [
  { id: 'registro', label: 'REGISTRO', icon: FileText },
  { id: 'informes', label: 'INFORMES', icon: BookOpen },
  { id: 'asistencia', label: 'ASISTENCIA', icon: ClipboardList },
  { id: 'historial', label: 'HISTORIAL', icon: History },
  { id: 'final', label: 'FINAL', icon: Award },
  { id: 'info', label: 'INFO', icon: HelpCircle },
];

function pestanaInicial() {
  const hash = window.location.hash.replace('#', '');
  return PESTANAS.some((p) => p.id === hash) ? hash : 'registro';
}

export default function App() {
  const [datos, setDatos] = useState(null);
  const [error, setError] = useState(null);
  const [caducada, setCaducada] = useState(false);
  const [pestana, setPestana] = useState(pestanaInicial);
  const [trimestre, setTrimestre] = useState(String(config.trimestre || 1));
  const [modo, setModo] = useState('lomloe');
  const [alumnoElegido, setAlumnoElegido] = useState(null);
  const [estadoGuardado, setEstadoGuardado] = useState('saved');
  const [subiendo, setSubiendo] = useState(0);
  const [avisos, setAvisos] = useState(config.avisos || []);
  const [cambios, setCambios] = useState([]);
  const [asistencia, setAsistencia] = useState(null);
  const [guardandoAsistencia, setGuardandoAsistencia] = useState(false);
  // Fase 125: el orden de la lista (se recuerda en este navegador) y el
  // subgrupo que se mira (`''` = todos; no se recuerda, para no esconder a
  // nadie al volver otro día).
  const [orden, setOrden] = useState(leerOrden);
  const [subgrupo, setSubgrupo] = useState('');
  const [editandoSubgrupos, setEditandoSubgrupos] = useState(false);
  const nuevos = useRef(0);

  const atender = useCallback((e) => {
    if (e instanceof SesionCaducada) setCaducada(true);
    else setError(e.message || 'Error');
  }, []);

  const cargar = useCallback(() => api.estado().then(setDatos).catch(atender), [atender]);

  useEffect(() => { cargar(); }, [cargar]);

  // El aviso de «ya puedes poner notas» se quita solo.
  useEffect(() => {
    if (avisos.length === 0) return undefined;
    const id = setTimeout(() => setAvisos([]), 6000);
    return () => clearTimeout(id);
  }, [avisos]);

  const ponerAlumno = useCallback((bloque) => {
    setDatos((previo) => previo && {
      ...previo,
      alumnos: previo.alumnos.map((a) => (a.id === bloque.id ? bloque : a)),
    });
  }, []);

  // ── Guardar notas ──
  const colaRef = useRef(null);
  if (colaRef.current === null) {
    colaRef.current = crearCola({
      // Todo lo de un alumno va por la misma cola, también la calificación
      // puesta a mano: si fueran por caminos distintos, el bloque de cifras de
      // una respuesta podría pisar al de otra más nueva.
      enviar: async (alumno, lote) => {
        const notas = lote.filter((celda) => !esDe(MANUAL)(celda) && !esDe(COMENTARIO)(celda));
        const manuales = lote.filter(esDe(MANUAL));
        const comentarios = lote.filter(esDe(COMENTARIO));
        let respuesta = null;
        if (notas.length) respuesta = await api.guardarNotas(alumno, notas);
        for (const [clave, calificacion] of manuales) {
          respuesta = await api.guardarManual(alumno, clave.slice(MANUAL.length), calificacion);
        }
        for (const [clave, valor] of comentarios) {
          const [, que, id] = clave.split(':');
          if (que === 'nuevo') {
            respuesta = await api.crearComentario(alumno, valor.trimestre, valor.texto, valor.en_informe);
          } else if (que === 'informe') {
            respuesta = await api.comentarioEnInforme(id, valor);
          } else if (que === 'borrar') {
            respuesta = await api.borrarComentario(id);
          }
        }
        return respuesta;
      },
      alRecibir: (alumno, respuesta, quedan) => {
        setError(null);
        // Si ese alumno tiene todavía algo por mandar, este bloque ya es viejo.
        if (!quedan) ponerAlumno(respuesta.alumno);
      },
      alFallar: (alumno, celdas, e) => {
        if (e instanceof SesionCaducada) { setCaducada(true); return; }
        // Un comentario se pinta antes de que conteste el servidor. Si dice
        // que no (un 4xx no se reintenta), se vuelve a lo que hay guardado.
        if (e.status && e.status < 500 && celdas.some(esDe(COMENTARIO))) cargar();
        setError(e.status ? e.message : 'No se ha podido guardar. Lo escrito sigue aqui y se enviara con el siguiente cambio.');
      },
      alCambiar: setEstadoGuardado,
    });
  }
  const cola = colaRef.current;

  const guardarNota = useCallback((alumno, prueba, valor, opciones) => {
    cola.poner(alumno, prueba, valor, opciones);
  }, [cola]);

  const guardarManual = useCallback((alumno, ambito, calificacion) => {
    // Se pinta ya, como en `notas`; el servidor lo confirma al contestar.
    setDatos((previo) => previo && {
      ...previo,
      alumnos: previo.alumnos.map((a) => {
        if (a.id !== alumno) return a;
        if (ambito === 'curso') return { ...a, curso: { ...a.curso, manual: calificacion } };
        return {
          ...a,
          trimestres: { ...a.trimestres, [ambito]: { ...a.trimestres[ambito], manual: calificacion } },
        };
      }),
    });
    cola.poner(alumno, `${MANUAL}${ambito}`, calificacion, { yaMismo: true });
  }, [cola]);

  // ── Comentarios de evaluación (fase 125) ──
  // Por la misma cola que las notas del alumno: si fueran por otro camino, el
  // bloque de una nota guardada antes podría llegar después y borrar de la
  // pantalla el comentario recién escrito. Se pintan ya; el servidor confirma.
  const cambiarComentarios = useCallback((alumno, trimestre, cambiar) => {
    setDatos((previo) => previo && {
      ...previo,
      alumnos: previo.alumnos.map((a) => (a.id !== alumno ? a : {
        ...a,
        trimestres: {
          ...a.trimestres,
          [trimestre]: { ...a.trimestres[trimestre], comentarios: cambiar(a.trimestres[trimestre].comentarios || []) },
        },
      })),
    });
  }, []);

  const comentar = useMemo(() => ({
    crear: (alumno, trimestre, texto, enInforme) => {
      nuevos.current += 1;
      const n = nuevos.current;
      cambiarComentarios(alumno, trimestre, (lista) => [
        ...lista,
        { id: `nuevo-${n}`, texto, en_informe: enInforme, fecha: new Date().toISOString(), autor: '', pendiente: true },
      ]);
      cola.poner(alumno, `${COMENTARIO}nuevo:${n}`, { trimestre, texto, en_informe: enInforme }, { yaMismo: true });
    },
    enInforme: (alumno, trimestre, id, valor) => {
      cambiarComentarios(alumno, trimestre, (lista) => lista.map((c) => (c.id === id ? { ...c, en_informe: valor } : c)));
      cola.poner(alumno, `${COMENTARIO}informe:${id}`, valor, { yaMismo: true });
    },
    borrar: (alumno, trimestre, id) => {
      cambiarComentarios(alumno, trimestre, (lista) => lista.filter((c) => c.id !== id));
      cola.poner(alumno, `${COMENTARIO}borrar:${id}`, true, { yaMismo: true });
    },
  }), [cola, cambiarComentarios]);

  // ── Orden y subgrupos (fase 125) ──
  const cambiarOrden = useCallback((nuevo) => {
    setOrden(nuevo);
    guardarOrden(nuevo);
  }, []);
  const cerrarSubgrupos = useCallback(() => setEditandoSubgrupos(false), []);
  const subgruposGuardados = useCallback(() => {
    setEditandoSubgrupos(false);
    cargar();
  }, [cargar]);

  // ── Evidencias ──
  const conSubida = useCallback(async (promesa) => {
    setSubiendo((n) => n + 1);
    try {
      const r = await promesa;
      setDatos((previo) => previo && { ...previo, evidencias: [r.evidencia, ...previo.evidencias] });
      return { success: true };
    } catch (e) {
      atender(e);
      return { success: false };
    } finally {
      setSubiendo((n) => n - 1);
    }
  }, [atender]);

  const subirEvidencia = useCallback(
    (alumno, prueba, archivo, tipo) => conSubida(api.subirFichero(prueba, alumno, tipo, archivo)),
    [conSubida],
  );
  const anadirComentario = useCallback(
    (alumno, prueba, texto) => conSubida(api.subirTexto(prueba, alumno, texto)),
    [conSubida],
  );
  const borrarEvidencia = useCallback((id) => {
    api.borrarEvidencia(id)
      .then(() => setDatos((previo) => previo && {
        ...previo,
        evidencias: previo.evidencias.filter((e) => e.id !== id),
      }))
      .catch(atender);
  }, [atender]);

  const evidenciasDe = useCallback(
    (alumno, prueba) => (datos ? datos.evidencias.filter((e) => e.alumno === alumno && e.prueba === prueba) : []),
    [datos],
  );

  // Lo que Huey aún procesa (la fotocopia de una foto, la compresión de un
  // vídeo) se pregunta cada 3 s hasta que acaba, sin releer el grupo entero.
  // Con tope de 3 minutos: una tarea perdida no deja la pantalla preguntando.
  const pendientes = datos
    ? datos.evidencias.filter((e) => e.estado === 'pendiente' || e.estado === 'procesando').map((e) => e.id).join(',')
    : '';
  useEffect(() => {
    if (!pendientes) return undefined;
    let vueltas = 0;
    const reloj = setInterval(() => {
      vueltas += 1;
      if (vueltas > 60) { clearInterval(reloj); return; }
      Promise.all(pendientes.split(',').map((id) => api.evidencia(id).catch(() => null))).then((frescas) => {
        const porId = new Map(frescas.filter(Boolean).map((e) => [e.id, e]));
        setDatos((previo) => {
          // Sin cambios, el mismo objeto: no se repinta el registro entero cada 3 s.
          const cambia = previo?.evidencias.some((e) => {
            const fresca = porId.get(e.id);
            return fresca && (fresca.estado !== e.estado || fresca.url !== e.url);
          });
          if (!cambia) return previo;
          return { ...previo, evidencias: previo.evidencias.map((e) => porId.get(e.id) || e) };
        });
      });
    }, 3000);
    return () => clearInterval(reloj);
  }, [pendientes]);

  // ── Historial ──
  const cargarHistorial = useCallback(
    () => api.historial().then((r) => setCambios(r.cambios)).catch(atender),
    [atender],
  );
  useEffect(() => {
    if (pestana === 'historial') { cola.vaciarTodo(); cargarHistorial(); }
  }, [pestana, cargarHistorial, cola]);

  const revertir = useCallback((id) => {
    api.revertir(id)
      .then((r) => { ponerAlumno(r.alumno); return cargarHistorial(); })
      .catch(atender);
  }, [ponerAlumno, cargarHistorial, atender]);

  // ── Asistencia (fase 102): la pestaña y el bloque del informe leen lo mismo ──
  const cargarAsistencia = useCallback(
    () => api.asistencia().then(setAsistencia).catch(atender),
    [atender],
  );
  useEffect(() => {
    if (pestana === 'asistencia' || pestana === 'informes') cargarAsistencia();
  }, [pestana, cargarAsistencia]);

  const notaEnInforme = useCallback((sesion, alumnoId, valor) => {
    setGuardandoAsistencia(true);
    api.notaEnInforme(sesion, alumnoId, valor)
      .then(cargarAsistencia)
      .catch(atender)
      .finally(() => setGuardandoAsistencia(false));
  }, [cargarAsistencia, atender]);

  const verInforme = useCallback((alumnoId) => {
    setAlumnoElegido(alumnoId);
    setPestana('informes');
  }, []);

  // ── Pestañas, y no perder lo que está a medias ──
  useEffect(() => {
    window.history.replaceState(null, '', `?t=${trimestre}#${pestana}`);
  }, [pestana, trimestre]);

  const ocupado = estadoGuardado === 'unsaved' || estadoGuardado === 'saving' || subiendo > 0;
  useEffect(() => {
    if (!ocupado) return undefined;
    const avisar = (e) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', avisar);
    return () => window.removeEventListener('beforeunload', avisar);
  }, [ocupado]);

  // Al volver a la pestaña (otro dispositivo puede haber escrito), se relee.
  useEffect(() => {
    const alVolver = () => {
      if (document.visibilityState === 'visible' && !cola.hayAlgo()) cargar();
    };
    document.addEventListener('visibilitychange', alVolver);
    return () => document.removeEventListener('visibilitychange', alVolver);
  }, [cargar, cola]);

  // Lo que ven todas las pestañas: la lista ya ordenada y, si se ha elegido
  // un subgrupo que alguien tiene, solo ese subgrupo.
  const enUso = datos?.grupo.subgrupos?.en_uso || [];
  const posibles = datos?.grupo.subgrupos?.posibles || [];
  const subgrupoActivo = enUso.includes(subgrupo) ? subgrupo : '';
  const vista = useMemo(
    () => datos && { ...datos, alumnos: alumnosVisibles(datos.alumnos, { orden, subgrupo: subgrupoActivo }) },
    [datos, orden, subgrupoActivo],
  );

  const bloque = datos?.trimestres[trimestre];
  const alumnos = vista?.alumnos || [];
  const alumno = useMemo(
    () => alumnos.find((a) => a.id === alumnoElegido) || alumnos[0],
    [alumnos, alumnoElegido],
  );

  if (!datos) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center">
        {caducada ? <SesionCaducadaAviso /> : (
          <div className="text-slate-400 text-sm font-bold animate-pulse">
            {error ? `No se han podido cargar los datos: ${error}` : 'Cargando datos...'}
          </div>
        )}
      </div>
    );
  }

  const indicador = subiendo > 0 && estadoGuardado === 'saved' ? 'saving' : estadoGuardado;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 font-sans print:bg-white">
      {/* ── NAV ── */}
      <nav className="bg-white border-b border-slate-200 sticky top-0 z-50 shadow-sm print:hidden">
        <div className="max-w-[1400px] mx-auto px-4 h-14 flex justify-between items-center gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <a
              href={config.inicio}
              className="text-slate-300 hover:text-slate-500 transition-colors flex-shrink-0"
              title="Volver a Calificaciones"
            >
              <ArrowLeft size={16} />
            </a>
            <div className="bg-indigo-600 p-1.5 rounded-lg flex-shrink-0">
              <Music className="text-white" size={18} />
            </div>
            <span className="font-bold text-base truncate">{datos.grupo.nombre}</span>
            <SaveIndicator status={indicador} />
          </div>
          <div className="flex bg-slate-100 p-0.5 rounded-xl gap-0.5 overflow-x-auto">
            {PESTANAS.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setPestana(tab.id)}
                className={`px-3 py-1.5 rounded-lg text-[10px] font-bold transition-all flex items-center gap-1.5 ${
                  pestana === tab.id
                    ? 'bg-white shadow text-indigo-600'
                    : 'text-slate-400 hover:text-slate-600'
                }`}
              >
                <tab.icon size={12} />
                {tab.label}
              </button>
            ))}
          </div>
        </div>
      </nav>

      <main className="max-w-[1400px] mx-auto p-4 sm:p-6">
        {caducada && <div className="mb-4"><SesionCaducadaAviso /></div>}
        {error && (
          <div className="mb-4 bg-red-50 border border-red-200 text-red-700 text-xs font-bold px-4 py-2.5 rounded-xl flex items-center justify-between print:hidden">
            <span className="flex items-center gap-2"><AlertCircle size={14} /> {error}</span>
            <button onClick={() => setError(null)} className="text-red-400 hover:text-red-600">Cerrar</button>
          </div>
        )}
        {avisos.map((aviso) => (
          <div key={aviso} className="mb-4 bg-green-50 border border-green-200 text-green-700 text-xs font-bold px-4 py-2.5 rounded-xl flex items-center gap-2 print:hidden">
            <CheckCircle size={14} /> {aviso}
          </div>
        ))}

        {/* ── CONTROLS BAR ── */}
        {pestana !== 'historial' && pestana !== 'info' && (
          <div className="mb-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 print:hidden">
            <div className="flex flex-wrap items-center gap-2">
              {/* Group selector */}
              <div className="flex items-center gap-1.5 bg-white px-3 py-1.5 rounded-xl border border-slate-200 shadow-sm">
                <Layers size={14} className="text-slate-400" />
                <select
                  className="bg-transparent text-xs font-bold outline-none cursor-pointer text-indigo-600"
                  value={datos.grupo.id}
                  onChange={(e) => { window.location.href = rutaGrupo(e.target.value, trimestre); }}
                >
                  {datos.grupos.map((g) => (
                    <option key={g.id} value={g.id}>{g.nombre}</option>
                  ))}
                </select>
              </div>

              {/* Term selector */}
              <div className="flex bg-white p-0.5 rounded-xl border border-slate-200 shadow-sm">
                {TERMS.map((term) => {
                  const isActive = trimestre === term;
                  return (
                    <button
                      key={term}
                      onClick={() => setTrimestre(term)}
                      className={`px-3 py-1.5 rounded-lg text-[10px] font-black uppercase tracking-wide transition-all ${
                        isActive ? 'text-white shadow-sm' : 'text-slate-400 hover:text-slate-600'
                      }`}
                      style={isActive ? { backgroundColor: TERM_FONDO[term] } : {}}
                    >
                      {TERM_LABELS[term]}
                    </button>
                  );
                })}
              </div>

              {/* Orden de la lista (fase 125) */}
              <div className="flex bg-white p-0.5 rounded-xl border border-slate-200 shadow-sm">
                {[['nombre', 'Nombre'], ['apellidos', 'Apellidos']].map(([clave, texto]) => (
                  <button
                    key={clave}
                    onClick={() => cambiarOrden(clave)}
                    className={`px-2.5 py-1.5 rounded-lg text-[10px] font-black uppercase tracking-wide transition-all ${
                      orden === clave ? 'bg-slate-800 text-white shadow-sm' : 'text-slate-400 hover:text-slate-600'
                    }`}
                    title={`Ordenar por ${texto.toLowerCase()}`}
                  >
                    {texto}
                  </button>
                ))}
              </div>

              {/* Subgrupos de un grupo mixto: 3-FH por F o por H (fase 125) */}
              {(enUso.length > 0 || posibles.length > 1) && (
                <div className="flex items-center bg-white p-0.5 rounded-xl border border-slate-200 shadow-sm">
                  {enUso.length > 0 && ['', ...enUso].map((letra) => (
                    <button
                      key={letra || 'todos'}
                      onClick={() => setSubgrupo(letra)}
                      className={`px-2.5 py-1.5 rounded-lg text-[10px] font-black uppercase tracking-wide transition-all ${
                        subgrupoActivo === letra ? 'bg-indigo-600 text-white shadow-sm' : 'text-slate-400 hover:text-slate-600'
                      }`}
                      title={letra ? `Solo los de la ${letra}` : 'Todo el grupo'}
                    >
                      {letra || 'Todos'}
                    </button>
                  ))}
                  <button
                    onClick={() => setEditandoSubgrupos(true)}
                    className="px-2 py-1.5 rounded-lg text-[10px] font-black uppercase tracking-wide text-slate-400 hover:text-indigo-600 flex items-center gap-1"
                    title="Decir de qué subgrupo es cada uno"
                  >
                    <Users size={12} />
                    {enUso.length === 0 && 'Subgrupos'}
                  </button>
                </div>
              )}
            </div>

            {/* View mode toggle */}
            {pestana === 'registro' && bloque.plan && (
              <div className="flex items-center gap-1 bg-slate-200/50 p-0.5 rounded-xl">
                <button
                  onClick={() => setModo('simple')}
                  className={`px-3 py-1.5 rounded-lg text-[10px] font-black uppercase tracking-widest transition-all ${
                    modo === 'simple' ? 'bg-slate-900 text-white' : 'text-slate-500'
                  }`}
                >
                  Media Simple
                </button>
                <button
                  onClick={() => setModo('lomloe')}
                  className={`px-3 py-1.5 rounded-lg text-[10px] font-black uppercase tracking-widest transition-all ${
                    modo === 'lomloe' ? 'bg-indigo-600 text-white' : 'text-slate-500'
                  }`}
                >
                  LOMLOE
                </button>
              </div>
            )}
          </div>
        )}

        {pestana === 'registro' && (bloque.plan ? (
          <Registro
            datos={vista}
            trimestre={trimestre}
            modo={modo}
            orden={orden}
            comentar={comentar}
            onNota={guardarNota}
            onSalirDeCelda={(id) => cola.vaciar(id)}
            onManual={guardarManual}
            onSubir={subirEvidencia}
            onBorrar={borrarEvidencia}
            onComentar={anadirComentario}
            evidenciasDe={evidenciasDe}
            onRecargar={cargar}
            onError={atender}
          />
        ) : (
          <Empezar trimestre={trimestre} opciones={bloque.empezar} grupo={datos.grupo} onHecho={cargar} onError={atender} />
        ))}

        {pestana === 'informes' && alumno && (
          <Informes
            datos={vista}
            alumno={alumno}
            orden={orden}
            trimestre={trimestre}
            onElegir={setAlumnoElegido}
            asistencia={asistencia}
          />
        )}

        {pestana === 'asistencia' && (
          <Asistencia
            datos={vista}
            orden={orden}
            comentar={comentar}
            asistencia={asistencia}
            trimestre={trimestre}
            guardando={guardandoAsistencia}
            onNotaEnInforme={notaEnInforme}
            onVerInforme={verInforme}
          />
        )}

        {pestana === 'historial' && (
          <Historial cambios={cambios} onRevertir={revertir} />
        )}

        {pestana === 'final' && (
          <Final datos={vista} orden={orden} modo={modo} trimestre={trimestre} onManual={guardarManual} />
        )}

        {pestana === 'info' && <Info datos={datos} />}
      </main>

      {editandoSubgrupos && (
        <Subgrupos
          datos={datos}
          orden={orden}
          onCerrar={cerrarSubgrupos}
          onGuardado={subgruposGuardados}
          onError={atender}
        />
      )}

      <footer className="max-w-[1400px] mx-auto px-4 py-8 text-center print:hidden">
        <p className="text-slate-300 text-[10px] font-black uppercase tracking-[0.3em]">
          {datos.grupo.materia}  {datos.grupo.nombre}  {datos.grupo.curso}
        </p>
      </footer>
    </div>
  );
}

function SesionCaducadaAviso() {
  return (
    <div className="bg-amber-50 border border-amber-200 text-amber-700 text-xs font-bold px-4 py-2.5 rounded-xl flex items-center gap-2">
      <AlertCircle size={14} />
      La sesión ha caducado y lo último que has escrito no se ha guardado.
      <a href={window.location.href} className="underline">Volver a entrar</a>
    </div>
  );
}

function SaveIndicator({ status }) {
  if (status === 'saved') {
    return (
      <span className="flex items-center gap-1 text-[9px] font-bold text-green-500 bg-green-50 px-2 py-0.5 rounded-full flex-shrink-0">
        <CheckCircle size={10} /> Guardado
      </span>
    );
  }
  if (status === 'saving') {
    return (
      <span className="flex items-center gap-1 text-[9px] font-bold text-amber-500 bg-amber-50 px-2 py-0.5 rounded-full animate-pulse flex-shrink-0">
        <Save size={10} /> Guardando...
      </span>
    );
  }
  if (status === 'unsaved') {
    return (
      <span className="flex items-center gap-1 text-[9px] font-bold text-slate-400 bg-slate-100 px-2 py-0.5 rounded-full flex-shrink-0">
        <Clock size={10} /> Sin guardar
      </span>
    );
  }
  return (
    <span className="flex items-center gap-1 text-[9px] font-bold text-red-500 bg-red-50 px-2 py-0.5 rounded-full flex-shrink-0">
      <AlertCircle size={10} /> Error
    </span>
  );
}
