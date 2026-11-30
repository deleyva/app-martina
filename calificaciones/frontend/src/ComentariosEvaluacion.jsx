// Los comentarios de un alumno en una evaluación entera (fase 125).
//
// Es el «Comentario» del clip de una celda —el mismo botón pequeño, el mismo
// cuadro de texto—, pero de la evaluación y no de una prueba. Puede haber
// varios. Cada uno lleva su casilla «En el informe», que nace sin marcar: lo
// que se escribe para uno mismo no sale impreso por despiste.
//
// Lo usan el Registro (junto a «Obs.») y Asistencia (su columna). Guardar va
// por la cola del alumno, en App.

import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { MessageSquare, Trash2 } from 'lucide-react';

const ANCHO = 300;

function fechaCorta(iso) {
  const [fecha] = String(iso).split('T');
  const [, mes, dia] = fecha.split('-');
  return dia && mes ? `${dia}/${mes}` : '';
}

export default function ComentariosEvaluacion({ alumno, etiqueta, comentarios, onCrear, onInforme, onBorrar }) {
  const [abierto, setAbierto] = useState(false);
  const [estilo, setEstilo] = useState({});
  const [texto, setTexto] = useState('');
  const [alInforme, setAlInforme] = useState(false);
  const [borrando, setBorrando] = useState(null);
  const boton = useRef(null);
  const cuadro = useRef(null);
  const total = comentarios.length;
  const enInforme = comentarios.filter((c) => c.en_informe).length;

  useEffect(() => {
    if (!abierto) return undefined;
    const cerrar = (e) => {
      if (cuadro.current?.contains(e.target) || boton.current?.contains(e.target)) return;
      setAbierto(false);
    };
    const tecla = (e) => { if (e.key === 'Escape') setAbierto(false); };
    document.addEventListener('mousedown', cerrar);
    document.addEventListener('keydown', tecla);
    return () => {
      document.removeEventListener('mousedown', cerrar);
      document.removeEventListener('keydown', tecla);
    };
  }, [abierto]);

  const abrir = () => {
    if (abierto) { setAbierto(false); return; }
    const rect = boton.current.getBoundingClientRect();
    const alto = Math.min(420, 170 + total * 64);
    const haciaArriba = rect.bottom + alto > window.innerHeight && rect.top > alto;
    setEstilo({
      position: 'fixed',
      left: Math.max(8, Math.min(rect.right - ANCHO, window.innerWidth - ANCHO - 8)),
      ...(haciaArriba ? { bottom: window.innerHeight - rect.top + 4 } : { top: rect.bottom + 4 }),
      width: ANCHO,
      zIndex: 9999,
    });
    setBorrando(null);
    setAbierto(true);
  };

  const guardar = () => {
    const limpio = texto.trim();
    if (!limpio) return;
    onCrear(limpio, alInforme);
    setTexto('');
    setAlInforme(false);
  };

  const titulo = total
    ? `${total} comentario${total === 1 ? '' : 's'} de la evaluación${enInforme ? `, ${enInforme} en el informe` : ''}`
    : 'Comentario de la evaluación';

  return (
    <>
      <button
        ref={boton}
        type="button"
        onClick={(e) => { e.stopPropagation(); abrir(); }}
        tabIndex={-1}
        className={`relative flex-shrink-0 w-5 h-5 flex items-center justify-center rounded transition-all ${
          total
            ? 'bg-indigo-100 text-indigo-600 hover:bg-indigo-200'
            : 'text-slate-300 hover:text-slate-400 hover:bg-slate-100'
        }`}
        title={titulo}
        aria-label={titulo}
      >
        <MessageSquare size={10} strokeWidth={2.5} />
        {total > 0 && (
          <span className="absolute -top-1 -right-1 w-3 h-3 bg-indigo-600 text-white text-[7px] font-black rounded-full flex items-center justify-center leading-none">
            {total}
          </span>
        )}
      </button>

      {abierto && createPortal(
        <div
          ref={cuadro}
          style={estilo}
          onClick={(e) => e.stopPropagation()}
          className="bg-white rounded-xl shadow-xl border border-slate-200 p-2 animate-in text-left normal-case font-normal"
        >
          <div className="text-[9px] font-black text-slate-400 uppercase tracking-wider px-1 mb-1.5">
            {etiqueta} · {alumno.nombre}
          </div>

          {total > 0 && (
            <ul className="max-h-56 overflow-y-auto mb-2 space-y-1.5">
              {comentarios.map((c) => (
                <li key={c.id} className="bg-slate-50 border border-slate-100 rounded-lg p-2">
                  <p className="text-[11px] text-slate-700 whitespace-pre-wrap break-words">{c.texto}</p>
                  <div className="flex items-center justify-between gap-2 mt-1.5">
                    <label className={`flex items-center gap-1.5 text-[10px] font-bold cursor-pointer ${c.en_informe ? 'text-indigo-600' : 'text-slate-400'}`}>
                      <input
                        type="checkbox"
                        className="w-3.5 h-3.5 accent-indigo-600"
                        checked={c.en_informe}
                        disabled={c.pendiente}
                        onChange={(e) => onInforme(c.id, e.target.checked)}
                      />
                      En el informe
                    </label>
                    <span className="flex items-center gap-1.5 text-[9px] text-slate-300 font-bold">
                      {c.pendiente ? 'Guardando…' : fechaCorta(c.fecha)}
                      {!c.pendiente && (borrando === c.id ? (
                        <>
                          <button type="button" onClick={() => setBorrando(null)} className="px-1.5 py-0.5 rounded text-slate-500 hover:bg-slate-100">
                            No
                          </button>
                          <button type="button" onClick={() => { onBorrar(c.id); setBorrando(null); }} className="px-1.5 py-0.5 rounded text-white bg-red-500 hover:bg-red-600">
                            Borrar
                          </button>
                        </>
                      ) : (
                        <button type="button" onClick={() => setBorrando(c.id)} className="p-0.5 rounded text-slate-300 hover:text-red-500" title="Borrar este comentario">
                          <Trash2 size={11} />
                        </button>
                      ))}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}

          <textarea
            autoFocus
            className="w-full bg-slate-50 border border-slate-200 rounded-lg text-[11px] text-slate-700 p-2 outline-none focus:ring-1 focus:ring-indigo-500 resize-none"
            rows={3}
            placeholder="Escribe un comentario de la evaluación..."
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); guardar(); } }}
          />
          <div className="flex items-center justify-between gap-1 mt-1">
            <label className={`flex items-center gap-1.5 text-[10px] font-bold cursor-pointer ${alInforme ? 'text-indigo-600' : 'text-slate-400'}`}>
              <input
                type="checkbox"
                className="w-3.5 h-3.5 accent-indigo-600"
                checked={alInforme}
                onChange={(e) => setAlInforme(e.target.checked)}
              />
              En el informe
            </label>
            <div className="flex gap-1">
              <button
                type="button"
                onClick={() => setAbierto(false)}
                className="px-2 py-1 text-[10px] font-medium text-slate-500 hover:bg-slate-100 rounded"
              >
                Cerrar
              </button>
              <button
                type="button"
                onClick={guardar}
                disabled={!texto.trim()}
                className="px-2 py-1 text-[10px] font-bold text-white bg-indigo-600 hover:bg-indigo-700 rounded disabled:opacity-40"
              >
                Guardar
              </button>
            </div>
          </div>
        </div>,
        document.body,
      )}
    </>
  );
}
