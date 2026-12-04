import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  CoeAlerta,
  fetchCoeAlertasPublicas,
  fetchCoeEstado,
} from '../../services/coeApi';

const NIVEL_PRIORIDAD: Record<string, number> = {
  roja: 1,
  naranja: 2,
};

/**
 * Banner modular y aislado para Inicio (`HomeSocio`).
 * Solo se renderiza cuando existe al menos una alerta oficial COE vigente/próxima
 * de severidad ROJA o NARANJA que afecte la cobertura SRNC.
 * Fail-safe: ante desactivación, ausencia de alertas críticas o error de red,
 * retorna `null` sin alterar el layout de Inicio.
 */
export const CoeHomeBanner: React.FC = () => {
  const [alertasCriticas, setAlertasCriticas] = useState<CoeAlerta[]>([]);

  useEffect(() => {
    let mounted = true;

    const cargarCriticas = async () => {
      try {
        const estado = await fetchCoeEstado();
        if (!mounted || !estado?.enabled || !estado.vigentes_srnc_count) {
          return;
        }

        const resp = await fetchCoeAlertasPublicas({
          estado: 'vigentes',
          soloZonaSrnc: true,
        });
        if (!mounted) return;

        const criticas = (resp.alertas || [])
          .filter(
            (a) =>
              a.afecta_zona_srnc &&
              (a.nivel === 'roja' || a.nivel === 'naranja') &&
              a.estado_vigencia !== 'finalizada' &&
              a.estado_vigencia !== 'cancelada'
          )
          .sort(
            (a, b) =>
              (NIVEL_PRIORIDAD[a.nivel] ?? 9) - (NIVEL_PRIORIDAD[b.nivel] ?? 9)
          );

        setAlertasCriticas(criticas);
      } catch {
        // Fail-safe silencioso: nunca interrumpe la pantalla de Inicio
      }
    };

    cargarCriticas();
    return () => {
      mounted = false;
    };
  }, []);

  if (alertasCriticas.length === 0) {
    return null;
  }

  const principal = alertasCriticas[0];
  const esRoja = principal.nivel === 'roja';
  const extras = alertasCriticas.length - 1;
  const municipiosTxt = (principal.municipios_srnc_afectados || []).slice(0, 4).join(', ');

  return (
    <motion.div
      initial={{ opacity: 0, y: -8 }}
      animate={{ opacity: 1, y: 0 }}
      className="mb-4"
    >
      <div
        className={`rounded-[1.6rem] p-3.5 shadow-lg border backdrop-blur-md transition-all ${
          esRoja
            ? 'bg-gradient-to-r from-red-700/95 via-red-600/95 to-rose-700/95 border-red-300/40 text-white'
            : 'bg-gradient-to-r from-orange-600/95 via-amber-600/95 to-orange-700/95 border-amber-200/45 text-white'
        }`}
      >
        <Link
          to={`/alertas-coe/${encodeURIComponent(principal.codigo_oficial)}`}
          className="flex items-start gap-3 active:scale-[0.99] transition-transform"
        >
          <div className="shrink-0 mt-0.5 size-10 rounded-2xl bg-white/15 border border-white/25 flex items-center justify-center">
            <span className="material-symbols-outlined text-[22px] text-white animate-pulse">
              warning
            </span>
          </div>

          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[9px] font-black uppercase tracking-widest bg-white text-stone-900">
                {esRoja ? 'ALERTA ROJA COE' : 'ALERTA NARANJA COE'}
              </span>
              <span className="text-[10px] font-bold text-white/85 uppercase tracking-wider">
                Zona SRNC
              </span>
            </div>

            <p className="mt-1 text-[13px] font-black leading-snug tracking-tight text-white line-clamp-1">
              {principal.fenomeno || 'Alerta Meteorológica Oficial'}
            </p>

            {municipiosTxt && (
              <p className="mt-0.5 text-[11px] font-semibold text-white/90 line-clamp-1">
                {municipiosTxt}
                {(principal.municipios_srnc_afectados || []).length > 4 ? '...' : ''}
              </p>
            )}
          </div>

          <div className="shrink-0 self-center size-8 rounded-xl bg-white/15 flex items-center justify-center">
            <span className="material-symbols-outlined text-[18px] text-white">
              chevron_right
            </span>
          </div>
        </Link>

        {extras > 0 && (
          <div className="mt-2.5 pt-2 border-t border-white/20 flex items-center justify-between">
            <span className="text-[10px] font-bold text-white/85">
              +{extras} {extras === 1 ? 'alerta crítica adicional' : 'alertas críticas adicionales'} en cobertura SRNC
            </span>
            <Link
              to="/eventos?tab=coe"
              className="text-[10px] font-black uppercase tracking-wider px-2.5 py-1 rounded-full bg-white/20 hover:bg-white/30 text-white transition-colors"
            >
              Ver todas
            </Link>
          </div>
        )}
      </div>
    </motion.div>
  );
};

export default CoeHomeBanner;
