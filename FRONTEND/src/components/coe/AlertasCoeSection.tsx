import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { CoeAlerta, fetchCoeAlertasPublicas } from '../../services/coeApi';

interface AlertasCoeSectionProps {
  filtroMunicipio: string | null;
  onClearMunicipio: () => void;
}

const NIVEL_STYLES: Record<string, { bg: string; badge: string; border: string; text: string }> = {
  roja: {
    bg: 'bg-red-500/10',
    badge: 'bg-red-600 text-white',
    border: 'border-red-500/40',
    text: 'text-red-700 dark:text-red-400',
  },
  naranja: {
    bg: 'bg-orange-500/10',
    badge: 'bg-orange-500 text-white',
    border: 'border-orange-500/40',
    text: 'text-orange-700 dark:text-orange-400',
  },
  amarilla: {
    bg: 'bg-amber-400/15',
    badge: 'bg-amber-400 text-stone-900',
    border: 'border-amber-400/50',
    text: 'text-amber-700 dark:text-amber-300',
  },
  verde: {
    bg: 'bg-emerald-500/10',
    badge: 'bg-emerald-600 text-white',
    border: 'border-emerald-500/40',
    text: 'text-emerald-700 dark:text-emerald-400',
  },
  informativa: {
    bg: 'bg-sky-500/10',
    badge: 'bg-sky-600 text-white',
    border: 'border-sky-500/40',
    text: 'text-sky-700 dark:text-sky-400',
  },
};

const ESTADO_LABELS: Record<string, { label: string; cls: string }> = {
  vigente: { label: 'En curso', cls: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300' },
  proxima: { label: 'Próxima', cls: 'bg-blue-100 text-blue-800 dark:bg-blue-900/50 dark:text-blue-300' },
  actualizada: { label: 'Actualizada', cls: 'bg-purple-100 text-purple-800 dark:bg-purple-900/50 dark:text-purple-300' },
  finalizada: { label: 'Finalizada', cls: 'bg-stone-200 text-stone-700 dark:bg-stone-700 dark:text-stone-300' },
  cancelada: { label: 'Cancelada', cls: 'bg-rose-100 text-rose-800 dark:bg-rose-900/50 dark:text-rose-300' },
};

function formatFechaAr(iso?: string | null): string {
  if (!iso) return '';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleString('es-AR', {
      timeZone: 'America/Argentina/Buenos_Aires',
      day: '2-digit',
      month: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }) + ' hs';
  } catch {
    return '';
  }
}

export const AlertasCoeSection: React.FC<AlertasCoeSectionProps> = ({
  filtroMunicipio,
  onClearMunicipio,
}) => {
  const [alertas, setAlertas] = useState<CoeAlerta[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [vistaEstado, setVistaEstado] = useState<'vigentes' | 'finalizadas'>('vigentes');
  const [soloZonaSrnc, setSoloZonaSrnc] = useState(false);
  const [ultimaSync, setUltimaSync] = useState<string | null>(null);

  const cargarAlertas = async () => {
    setLoading(true);
    setError('');
    try {
      const data = await fetchCoeAlertasPublicas({
        municipio: filtroMunicipio,
        estado: vistaEstado,
        soloZonaSrnc,
      });
      setAlertas(data.alertas || []);
      setUltimaSync(data.ultima_sincronizacion_at || null);
    } catch (err: any) {
      setError(err?.message || 'No se pudieron consultar las alertas del COE.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    cargarAlertas();
  }, [filtroMunicipio, vistaEstado, soloZonaSrnc]);

  return (
    <div className="space-y-4">
      {/* Encabezado institucional COE */}
      <div className="rounded-3xl bg-white/95 dark:bg-stone-900/95 border border-amber-500/30 p-4 shadow-sm space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="size-10 rounded-2xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-600 dark:text-amber-400 shrink-0">
              <span className="material-symbols-outlined text-[22px]">warning</span>
            </div>
            <div>
              <p className="text-[10px] font-black uppercase tracking-widest text-amber-700 dark:text-amber-400">
                Fuente Oficial · Organismo Provincial
              </p>
              <h2 className="text-sm font-black text-stone-900 dark:text-stone-100 leading-tight">
                COE Corrientes — Alertas Oficiales
              </h2>
            </div>
          </div>
          <a
            href="https://coe.corrientes.gob.ar/alertas"
            target="_blank"
            rel="noopener noreferrer"
            className="shrink-0 inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-stone-100 dark:bg-stone-800 text-[10px] font-bold text-stone-700 dark:text-stone-300 hover:bg-emerald-50 hover:text-emerald-700 transition-colors"
          >
            <span>Web COE</span>
            <span className="material-symbols-outlined text-[13px]">open_in_new</span>
          </a>
        </div>

        {/* Subfiltros Vigentes vs Finalizadas + Cobertura */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setVistaEstado('vigentes')}
            className={`px-3 py-1.5 rounded-full text-[11px] font-bold transition-colors ${
              vistaEstado === 'vigentes'
                ? 'bg-[#1f3b2c] text-white'
                : 'bg-stone-100 dark:bg-stone-800 text-stone-600 dark:text-stone-300'
            }`}
          >
            Vigentes y Próximas
          </button>
          <button
            type="button"
            onClick={() => setVistaEstado('finalizadas')}
            className={`px-3 py-1.5 rounded-full text-[11px] font-bold transition-colors ${
              vistaEstado === 'finalizadas'
                ? 'bg-[#1f3b2c] text-white'
                : 'bg-stone-100 dark:bg-stone-800 text-stone-600 dark:text-stone-300'
            }`}
          >
            Finalizadas
          </button>
          <button
            type="button"
            onClick={() => setSoloZonaSrnc((v) => !v)}
            className={`ml-auto px-3 py-1.5 rounded-full text-[11px] font-bold transition-colors inline-flex items-center gap-1 ${
              soloZonaSrnc
                ? 'bg-emerald-700 text-white'
                : 'bg-emerald-50 dark:bg-emerald-900/30 text-emerald-800 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800'
            }`}
          >
            <span className="material-symbols-outlined text-[13px]">verified</span>
            <span>{soloZonaSrnc ? 'Solo Zona SRNC' : 'Toda Corrientes'}</span>
          </button>
        </div>

        {ultimaSync && (
          <p className="text-[10px] text-stone-400 dark:text-stone-500">
            Última consulta oficial: {formatFechaAr(ultimaSync)}
          </p>
        )}
      </div>

      {/* Estados de carga / error / vacío / listado */}
      {loading ? (
        <div className="flex flex-col items-center justify-center py-16 gap-3 text-stone-400">
          <span className="material-symbols-outlined text-4xl animate-spin text-amber-500">autorenew</span>
          <p className="text-xs font-bold uppercase tracking-widest">Consultando alertas COE...</p>
        </div>
      ) : error ? (
        <div className="rounded-3xl bg-white dark:bg-stone-900 border border-stone-200 dark:border-stone-800 p-6 text-center space-y-3">
          <span className="material-symbols-outlined text-3xl text-amber-500">wifi_off</span>
          <p className="text-sm font-bold text-stone-700 dark:text-stone-300">{error}</p>
          <button
            type="button"
            onClick={cargarAlertas}
            className="px-4 py-2 rounded-xl bg-emerald-700 text-white text-xs font-bold uppercase tracking-wider"
          >
            Reintentar
          </button>
        </div>
      ) : alertas.length === 0 ? (
        <div className="rounded-3xl bg-white/90 dark:bg-stone-900/90 border border-stone-200/70 dark:border-stone-800 p-8 text-center space-y-3">
          <div className="size-14 mx-auto rounded-2xl bg-emerald-50 dark:bg-emerald-900/30 text-emerald-700 dark:text-emerald-400 flex items-center justify-center">
            <span className="material-symbols-outlined text-3xl">
              {vistaEstado === 'vigentes' ? 'verified_user' : 'history'}
            </span>
          </div>
          <p className="font-bold text-sm text-stone-800 dark:text-stone-200">
            {vistaEstado === 'vigentes'
              ? filtroMunicipio
                ? `No hay alertas vigentes del COE para ${filtroMunicipio}`
                : soloZonaSrnc
                ? 'No hay alertas vigentes en la zona de cobertura SRNC'
                : 'No hay alertas vigentes publicadas por el COE en este momento'
              : 'No hay alertas finalizadas registradas para este filtro'}
          </p>
          <div className="flex flex-wrap justify-center gap-2 pt-1">
            {filtroMunicipio && (
              <button
                type="button"
                onClick={onClearMunicipio}
                className="px-4 py-2 rounded-xl bg-emerald-700 text-white text-xs font-bold"
              >
                Ver todas las localidades
              </button>
            )}
            {soloZonaSrnc && (
              <button
                type="button"
                onClick={() => setSoloZonaSrnc(false)}
                className="px-4 py-2 rounded-xl bg-stone-200 dark:bg-stone-800 text-stone-700 dark:text-stone-200 text-xs font-bold"
              >
                Ver alertas de toda la provincia
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="space-y-3.5">
          {alertas.map((alerta) => {
            const style = NIVEL_STYLES[alerta.nivel] || NIVEL_STYLES.informativa;
            const est = ESTADO_LABELS[alerta.estado_vigencia] || ESTADO_LABELS.vigente;

            return (
              <article
                key={alerta.id}
                className={`rounded-3xl bg-white dark:bg-stone-900 border-2 ${
                  alerta.afecta_zona_srnc
                    ? 'border-emerald-600/60 dark:border-emerald-500/60 shadow-md'
                    : style.border
                } overflow-hidden transition-all`}
              >
                {/* Franja superior destacada si afecta zona SRNC */}
                {alerta.afecta_zona_srnc && (
                  <div className="px-4 py-1.5 bg-emerald-700 text-white flex items-center justify-between gap-2 text-[10px] font-black uppercase tracking-wider">
                    <span className="inline-flex items-center gap-1">
                      <span className="material-symbols-outlined text-[14px]">location_on</span>
                      Alcanza cobertura Sociedad Rural del Norte
                    </span>
                    <span className="truncate opacity-90">
                      {alerta.municipios_srnc_afectados.join(', ')}
                    </span>
                  </div>
                )}

                <div className="p-4 space-y-3">
                  {/* Badges Nivel + Estado + Código */}
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className={`px-2.5 py-1 rounded-full text-[11px] font-black uppercase tracking-wide ${style.badge}`}>
                        {alerta.nivel_label}
                      </span>
                      <span className={`px-2.5 py-1 rounded-full text-[10px] font-bold ${est.cls}`}>
                        {est.label}
                      </span>
                    </div>
                    <span className="text-[10px] font-mono font-bold text-stone-400">
                      {alerta.codigo_oficial}
                    </span>
                  </div>

                  {/* Fenómeno */}
                  <div>
                    <h3 className="text-base font-black text-stone-900 dark:text-stone-100 leading-snug">
                      {alerta.fenomeno}
                    </h3>
                    <p className="text-[11px] font-semibold text-stone-500 dark:text-stone-400 mt-0.5">
                      Emisor: {alerta.institucion_emisora}
                    </p>
                  </div>

                  {/* Vigencia */}
                  <div className={`rounded-2xl px-3 py-2 ${style.bg} text-xs text-stone-700 dark:text-stone-200 flex items-center gap-2`}>
                    <span className="material-symbols-outlined text-[16px] shrink-0">schedule</span>
                    <span className="font-semibold">
                      {alerta.inicio_at || alerta.fin_at
                        ? `${alerta.inicio_at ? `Inicio: ${formatFechaAr(alerta.inicio_at)}` : ''}${
                            alerta.inicio_at && alerta.fin_at ? ' · ' : ''
                          }${alerta.fin_at ? `Fin: ${formatFechaAr(alerta.fin_at)}` : ''}`
                        : alerta.vigencia_texto || 'Consultar vigencia en aviso oficial'}
                    </span>
                  </div>

                  {/* Departamentos afectados */}
                  <div className="text-xs text-stone-600 dark:text-stone-300 leading-relaxed">
                    <span className="font-bold text-stone-800 dark:text-stone-100">Departamentos: </span>
                    {alerta.departamentos_afectados && alerta.departamentos_afectados.length > 0
                      ? alerta.departamentos_afectados.join(', ')
                      : 'Sin departamentos específicos informados (ver aviso oficial).'}
                  </div>

                  {/* Acciones */}
                  <div className="flex items-center justify-between gap-2 pt-2 border-t border-stone-100 dark:border-stone-800">
                    <Link
                      to={`/alertas-coe/${encodeURIComponent(alerta.codigo_oficial)}`}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#1f3b2c] text-white text-xs font-bold hover:bg-emerald-800 transition-colors"
                    >
                      <span>Ver aviso completo</span>
                      <span className="material-symbols-outlined text-[15px]">arrow_forward</span>
                    </Link>
                    <a
                      href={alerta.url_oficial}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 px-3 py-2 rounded-xl bg-stone-100 dark:bg-stone-800 text-stone-700 dark:text-stone-300 text-xs font-bold hover:bg-stone-200 dark:hover:bg-stone-700 transition-colors"
                    >
                      <span>Fuente COE</span>
                      <span className="material-symbols-outlined text-[14px]">open_in_new</span>
                    </a>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      <p className="text-center text-[10px] text-stone-400 dark:text-stone-500 px-4">
        Información oficial provista por el Comando Operativo de Emergencias (COE) — Gobierno de Corrientes.
      </p>
    </div>
  );
};

export default AlertasCoeSection;
