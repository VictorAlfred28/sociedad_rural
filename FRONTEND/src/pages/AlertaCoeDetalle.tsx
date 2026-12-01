import React, { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import BottomNav from '../components/BottomNav';
import { CoeAlerta, CoeAlertaVersion, fetchCoeAlertaDetalle } from '../services/coeApi';

function formatFechaCompletaAr(iso?: string | null): string {
  if (!iso) return 'No informado';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return 'No informado';
    return (
      d.toLocaleString('es-AR', {
        timeZone: 'America/Argentina/Buenos_Aires',
        weekday: 'short',
        day: '2-digit',
        month: '2-digit',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      }) + ' hs'
    );
  } catch {
    return 'No informado';
  }
}

export default function AlertaCoeDetalle() {
  const { codigo } = useParams<{ codigo: string }>();
  const navigate = useNavigate();
  const [alerta, setAlerta] = useState<CoeAlerta | null>(null);
  const [versiones, setVersiones] = useState<CoeAlertaVersion[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const load = async () => {
      if (!codigo) return;
      setLoading(true);
      setError('');
      try {
        const res = await fetchCoeAlertaDetalle(codigo);
        setAlerta(res.alerta);
        setVersiones(res.versiones || []);
      } catch (err: any) {
        setError(err?.message || 'No se pudo cargar la alerta oficial.');
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [codigo]);

  const badgeNivel =
    alerta?.nivel === 'roja'
      ? 'bg-red-600 text-white'
      : alerta?.nivel === 'naranja'
      ? 'bg-orange-500 text-white'
      : alerta?.nivel === 'amarilla'
      ? 'bg-amber-400 text-stone-900'
      : 'bg-sky-600 text-white';

  return (
    <div className="min-h-screen bg-[#f4eedd] dark:bg-stone-950 text-stone-900 dark:text-stone-100 max-w-md mx-auto flex flex-col">
      <header className="sticky top-0 z-40 flex items-center justify-between px-4 py-3.5 pt-safe-4 bg-white/90 dark:bg-stone-900/90 backdrop-blur-md border-b border-stone-200/70 dark:border-stone-800">
        <button
          type="button"
          onClick={() => navigate('/eventos?tab=coe')}
          className="size-10 rounded-full flex items-center justify-center hover:bg-stone-100 dark:hover:bg-stone-800"
          aria-label="Volver a Alertas COE"
        >
          <span className="material-symbols-outlined">arrow_back</span>
        </button>
        <div className="text-center">
          <p className="text-[10px] font-black uppercase tracking-widest text-amber-700 dark:text-amber-400">
            COE Corrientes
          </p>
          <h1 className="text-sm font-black uppercase tracking-tight">Alerta Oficial</h1>
        </div>
        <div className="w-10" />
      </header>

      <main
        className="flex-1 px-4 pt-5 space-y-4"
        style={{ paddingBottom: 'calc(6.5rem + env(safe-area-inset-bottom, 0px))' }}
      >
        {loading ? (
          <div className="py-20 flex flex-col items-center gap-3 text-stone-400">
            <span className="material-symbols-outlined text-4xl animate-spin text-amber-500">autorenew</span>
            <p className="text-xs font-bold uppercase tracking-widest">Cargando alerta oficial...</p>
          </div>
        ) : error || !alerta ? (
          <div className="rounded-3xl bg-white dark:bg-stone-900 p-6 text-center space-y-3 border border-stone-200 dark:border-stone-800">
            <span className="material-symbols-outlined text-4xl text-amber-500">error_outline</span>
            <p className="text-sm font-bold">{error || 'Alerta no encontrada'}</p>
            <button
              type="button"
              onClick={() => navigate('/eventos')}
              className="px-5 py-2.5 rounded-xl bg-emerald-700 text-white text-xs font-bold"
            >
              Volver a Agenda y Novedades
            </button>
          </div>
        ) : (
          <>
            <section className="rounded-3xl bg-white dark:bg-stone-900 border border-stone-200/80 dark:border-stone-800 p-5 space-y-4 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className={`px-3 py-1 rounded-full text-xs font-black uppercase ${badgeNivel}`}>
                  {alerta.nivel_label}
                </span>
                <span className="text-xs font-mono font-bold text-stone-400">
                  Reporte {alerta.codigo_oficial}
                </span>
              </div>

              <div>
                <h2 className="text-xl font-black leading-tight">{alerta.fenomeno}</h2>
                <p className="text-xs font-semibold text-stone-500 dark:text-stone-400 mt-1">
                  Estado actual: <span className="uppercase font-black text-stone-700 dark:text-stone-200">{alerta.estado_vigencia}</span>
                  {alerta.version > 1 ? ` · Versión ${alerta.version}` : ''}
                </p>
              </div>

              {alerta.afecta_zona_srnc && (
                <div className="rounded-2xl bg-emerald-50 dark:bg-emerald-900/30 border border-emerald-200 dark:border-emerald-800 p-3.5 space-y-1">
                  <p className="text-[11px] font-black uppercase tracking-wider text-emerald-800 dark:text-emerald-300 flex items-center gap-1.5">
                    <span className="material-symbols-outlined text-[16px]">verified</span>
                    Afecta cobertura Sociedad Rural del Norte
                  </p>
                  <p className="text-xs font-bold text-emerald-900 dark:text-emerald-100">
                    Municipios alcanzados: {alerta.municipios_srnc_afectados.join(', ')}
                  </p>
                </div>
              )}

              {/* Vigencia */}
              <div className="grid grid-cols-1 gap-2 rounded-2xl bg-stone-50 dark:bg-stone-800/60 p-3.5 text-xs">
                <div className="flex justify-between gap-2">
                  <span className="text-stone-500 font-semibold">Inicio:</span>
                  <span className="font-bold text-right">{formatFechaCompletaAr(alerta.inicio_at)}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-stone-500 font-semibold">Finalización:</span>
                  <span className="font-bold text-right">{formatFechaCompletaAr(alerta.fin_at)}</span>
                </div>
                {alerta.emitida_at && (
                  <div className="flex justify-between gap-2">
                    <span className="text-stone-500 font-semibold">Emisión COE:</span>
                    <span className="font-bold text-right">{formatFechaCompletaAr(alerta.emitida_at)}</span>
                  </div>
                )}
              </div>

              {/* Texto oficial */}
              {alerta.texto_oficial && (
                <div className="space-y-1">
                  <h3 className="text-[11px] font-black uppercase tracking-wider text-stone-500">
                    Aviso oficial
                  </h3>
                  <p className="text-sm leading-relaxed text-stone-700 dark:text-stone-200 whitespace-pre-line">
                    {alerta.texto_oficial}
                  </p>
                </div>
              )}

              {/* Departamentos */}
              <div className="space-y-1.5">
                <h3 className="text-[11px] font-black uppercase tracking-wider text-stone-500">
                  Departamentos afectados ({alerta.departamentos_afectados.length})
                </h3>
                {alerta.departamentos_afectados.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {alerta.departamentos_afectados.map((dep) => (
                      <span
                        key={dep}
                        className="px-2.5 py-1 rounded-lg bg-stone-100 dark:bg-stone-800 text-xs font-semibold text-stone-700 dark:text-stone-200"
                      >
                        {dep}
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-stone-500">
                    Sin departamentos específicos informados. Consultá la publicación original del COE.
                  </p>
                )}
              </div>

              {/* Pieza gráfica oficial: SOLO si la autorización está explícitamente habilitada */}
              {alerta.pieza_grafica_autorizada && alerta.pieza_grafica_url && (
                <div className="space-y-2 pt-2">
                  <h3 className="text-[11px] font-black uppercase tracking-wider text-stone-500">
                    Pieza gráfica oficial del COE
                  </h3>
                  <img
                    src={alerta.pieza_grafica_url}
                    alt={`Pieza oficial ${alerta.codigo_oficial} — COE Corrientes`}
                    className="w-full rounded-2xl border border-stone-200 dark:border-stone-700"
                    loading="lazy"
                  />
                </div>
              )}

              {/* Atribución y enlace obligatorio a la fuente original */}
              <div className="pt-3 border-t border-stone-200/70 dark:border-stone-800 space-y-3">
                <p className="text-[11px] text-stone-500 dark:text-stone-400">
                  {alerta.atribucion_oficial || 'Fuente oficial: Comando Operativo de Emergencias (COE) — Gobierno de Corrientes.'}
                </p>
                <a
                  href={alerta.url_oficial}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="w-full flex items-center justify-center gap-2 px-4 py-3 rounded-2xl bg-[#1f3b2c] text-white text-xs font-black uppercase tracking-wider hover:bg-emerald-800 transition-colors"
                >
                  <span>Ver publicación oficial en COE</span>
                  <span className="material-symbols-outlined text-[16px]">open_in_new</span>
                </a>
              </div>
            </section>

            {/* Historial de actualizaciones si hubo cambios */}
            {versiones.length > 1 && (
              <section className="rounded-3xl bg-white dark:bg-stone-900 border border-stone-200/80 dark:border-stone-800 p-4 space-y-2.5">
                <h3 className="text-xs font-black uppercase tracking-wider text-stone-500">
                  Historial de versiones ({versiones.length})
                </h3>
                <div className="space-y-2">
                  {versiones.map((v) => (
                    <div
                      key={v.version}
                      className="rounded-2xl bg-stone-50 dark:bg-stone-800/60 px-3 py-2 text-xs flex items-center justify-between"
                    >
                      <span className="font-bold">Versión {v.version}</span>
                      <span className="text-stone-500">{formatFechaCompletaAr(v.created_at)}</span>
                    </div>
                  ))}
                </div>
              </section>
            )}
          </>
        )}
      </main>

      <BottomNav />
    </div>
  );
}
