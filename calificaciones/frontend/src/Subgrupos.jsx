// Poner a cada alumno de un grupo mixto su letra: en 3-FH, F o H (fase 125).
//
// A quien no tiene letra se le propone la que dice la página de su foto de
// secretaría (una unidad por página). Es solo una propuesta: se ve marcada y
// no se guarda nada hasta pulsar «Guardar».

import { useEffect, useMemo, useState } from 'react';
import { Users, X } from 'lucide-react';
import { api } from './api.js';
import { nombreDe, ordenarAlumnos } from './alumnos.js';

export default function Subgrupos({ datos, orden, onCerrar, onGuardado, onError }) {
  const [posibles, setPosibles] = useState(null);
  const [elegidas, setElegidas] = useState({});
  const [propuestas, setPropuestas] = useState(new Set());
  const [guardando, setGuardando] = useState(false);
  const alumnos = useMemo(() => ordenarAlumnos(datos.alumnos, orden), [datos.alumnos, orden]);

  useEffect(() => {
    let vivo = true;
    api.subgrupos().then((r) => {
      if (!vivo) return;
      const iniciales = {};
      const propuestasNuevas = new Set();
      datos.alumnos.forEach((a) => {
        const propuesta = r.propuesta[String(a.id)];
        if (a.subgrupo) iniciales[a.id] = a.subgrupo;
        else if (propuesta) { iniciales[a.id] = propuesta; propuestasNuevas.add(a.id); }
        else iniciales[a.id] = '';
      });
      setPosibles(r.posibles);
      setElegidas(iniciales);
      setPropuestas(propuestasNuevas);
    }).catch((e) => { onError(e); onCerrar(); });
    return () => { vivo = false; };
    // Una sola vez, al abrir: si la pantalla relee el grupo mientras tanto
    // (volver a la pestaña), lo que se lleva elegido no se pierde.
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const tecla = (e) => { if (e.key === 'Escape') onCerrar(); };
    document.addEventListener('keydown', tecla);
    return () => document.removeEventListener('keydown', tecla);
  }, [onCerrar]);

  const elegir = (id, letra) => {
    setElegidas((previo) => ({ ...previo, [id]: letra }));
    setPropuestas((previo) => {
      const siguiente = new Set(previo);
      siguiente.delete(id);
      return siguiente;
    });
  };

  const guardar = () => {
    setGuardando(true);
    api.guardarSubgrupos(elegidas)
      .then(() => onGuardado())
      .catch((e) => { setGuardando(false); onError(e); });
  };

  const cuenta = (letra) => Object.values(elegidas).filter((l) => l === letra).length;

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-4" onClick={onCerrar}>
      <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" />
      <div
        className="relative bg-white rounded-2xl shadow-2xl border border-slate-200 w-full max-w-md max-h-[85vh] flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-100">
          <h3 className="text-sm font-black text-slate-800 flex items-center gap-2">
            <Users size={14} className="text-indigo-600" />
            Subgrupos de {datos.grupo.nombre}
          </h3>
          <button type="button" onClick={onCerrar} className="text-slate-300 hover:text-slate-500" title="Cerrar">
            <X size={16} />
          </button>
        </div>

        {posibles === null ? (
          <div className="p-8 text-center text-xs text-slate-400">Cargando…</div>
        ) : (
          <>
            <div className="px-5 py-3 border-b border-slate-100 space-y-1.5">
              <p className="text-[11px] text-slate-500">
                {posibles.map((l) => `${l}: ${cuenta(l)}`).join(' · ')} · sin letra: {cuenta('')}
              </p>
              {propuestas.size > 0 && (
                <p className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5">
                  {propuestas.size === 1 ? 'La letra marcada como «propuesta» sale' : `Las ${propuestas.size} letras marcadas como «propuesta» salen`} de
                  la página de su foto en el listado de secretaría. Revísalas: no se guarda nada hasta que pulses Guardar.
                </p>
              )}
            </div>
            <ul className="overflow-y-auto flex-1 px-3 py-2">
              {alumnos.map((a) => (
                <li key={a.id} className="flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg hover:bg-slate-50">
                  <span className="text-xs font-bold text-slate-700 truncate flex items-center gap-1.5">
                    {nombreDe(a, orden)}
                    {propuestas.has(a.id) && (
                      <span className="px-1.5 py-0.5 rounded-full text-[8px] font-black uppercase bg-amber-50 text-amber-600 border border-amber-200">
                        propuesta
                      </span>
                    )}
                  </span>
                  <span className="flex bg-slate-100 p-0.5 rounded-lg gap-0.5 flex-shrink-0">
                    {['', ...posibles].map((letra) => (
                      <button
                        key={letra || 'ninguna'}
                        type="button"
                        onClick={() => elegir(a.id, letra)}
                        className={`min-w-[1.75rem] px-2 py-1 rounded-md text-[10px] font-black transition-all ${
                          elegidas[a.id] === letra
                            ? (letra ? 'bg-indigo-600 text-white shadow-sm' : 'bg-white text-slate-500 shadow-sm')
                            : 'text-slate-400 hover:text-slate-600'
                        }`}
                        title={letra ? `Es de la ${letra}` : 'Sin letra'}
                      >
                        {letra || '—'}
                      </button>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
            <div className="flex justify-end gap-2 px-5 py-3 border-t border-slate-100">
              <button
                type="button"
                onClick={onCerrar}
                className="px-3 py-1.5 text-xs font-bold text-slate-500 hover:bg-slate-100 rounded-xl"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={guardar}
                disabled={guardando}
                className="px-3 py-1.5 text-xs font-bold text-white bg-indigo-600 hover:bg-indigo-700 rounded-xl disabled:opacity-50"
              >
                {guardando ? 'Guardando…' : 'Guardar'}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
