import React, { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { useAuth } from '../../context/AuthContext';
import {
  CoeAdminResumenResponse,
  CoeAlerta,
  fetchAdminCoeResumen,
  revisarAdminCoeWhatsapp,
  sendAdminCoeTestPush,
  sendAdminCoeTestWhatsapp,
  triggerAdminCoeSync,
  updateAdminCoeAlertaEstado,
  updateAdminCoeConfig,
} from '../../services/coeApi';

function fmtDate(iso?: string | null): string {
  if (!iso) return '—';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '—';
    return d.toLocaleString('es-AR', {
      timeZone: 'America/Argentina/Buenos_Aires',
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return '—';
  }
}

export default function GestionCoe() {
  const { token } = useAuth();
  const [data, setData] = useState<CoeAdminResumenResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [savingConfig, setSavingConfig] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [testingPush, setTestingPush] = useState(false);
  const [numeroPrueba, setNumeroPrueba] = useState('');
  const [selectedWaAlerta, setSelectedWaAlerta] = useState<CoeAlerta | null>(null);
  const [waPreviewDraft, setWaPreviewDraft] = useState('');
  const [sendingWaTest, setSendingWaTest] = useState(false);
  const [activeSubTab, setActiveSubTab] = useState<'alertas' | 'sync' | 'notificaciones' | 'mapeo'>('alertas');

  const cargar = async () => {
    if (!token) return;
    setLoading(true);
    try {
      const res = await fetchAdminCoeResumen(token);
      setData(res);
      setNumeroPrueba(res.config.whatsapp_numero_prueba || '');
    } catch (err: any) {
      toast.error(err?.message || 'Error cargando panel COE');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    cargar();
  }, [token]);

  const handleToggleConfig = async (patch: Record<string, any>) => {
    if (!token) return;
    setSavingConfig(true);
    try {
      await updateAdminCoeConfig(token, patch);
      toast.success('Configuración COE actualizada');
      await cargar();
    } catch (err: any) {
      toast.error(err?.message || 'Error actualizando configuración');
    } finally {
      setSavingConfig(false);
    }
  };

  const handleSync = async (silencioso: boolean) => {
    if (!token) return;
    setSyncing(true);
    try {
      const res = await triggerAdminCoeSync(token, { silencioso, incluir_historicas: true, max_historicas: 20 });
      toast.success(
        `Sync ${res.status}: ${res.importadas || 0} nuevas, ${res.actualizadas || 0} actualizadas, ${res.duplicadas_omitidas || 0} omitidas`
      );
      await cargar();
    } catch (err: any) {
      toast.error(err?.message || 'Error sincronizando fuente COE');
    } finally {
      setSyncing(false);
    }
  };

  const handleTestPush = async (alertaId?: string) => {
    if (!token) return;
    setTestingPush(true);
    try {
      await sendAdminCoeTestPush(token, alertaId ? { alerta_id: alertaId } : {});
      toast.success('Push de prueba enviado únicamente a tu usuario admin');
      await cargar();
    } catch (err: any) {
      toast.error(err?.message || 'Error enviando Push de prueba');
    } finally {
      setTestingPush(false);
    }
  };

  const handleVisibilidad = async (alerta: CoeAlerta) => {
    if (!token) return;
    const nuevo = alerta.estado_procesamiento === 'publicada' ? 'oculta' : 'publicada';
    try {
      await updateAdminCoeAlertaEstado(token, alerta.id, nuevo);
      toast.success(`Alerta marcada como ${nuevo}`);
      await cargar();
    } catch (err: any) {
      toast.error(err?.message || 'Error cambiando visibilidad');
    }
  };

  const handleOpenWaModal = (alerta: CoeAlerta) => {
    setSelectedWaAlerta(alerta);
    setWaPreviewDraft(alerta.whatsapp_preview || '');
  };

  const handleRevisarWa = async (accion: 'aprobar_para_prueba' | 'rechazar') => {
    if (!token || !selectedWaAlerta) return;
    try {
      const res = await revisarAdminCoeWhatsapp(token, selectedWaAlerta.id, {
        accion,
        mensaje_personalizado: waPreviewDraft,
      });
      toast.success(accion === 'aprobar_para_prueba' ? 'Vista previa aprobada para prueba controlada' : 'Envío WhatsApp rechazado');
      await cargar();
      if (accion === 'rechazar') {
        setSelectedWaAlerta(null);
      } else if (res.alerta) {
        setSelectedWaAlerta(res.alerta);
      } else {
        setSelectedWaAlerta((prev) => (prev ? { ...prev, whatsapp_estado: 'aprobado_para_prueba', whatsapp_preview: waPreviewDraft } : null));
      }
    } catch (err: any) {
      toast.error(err?.message || 'Error registrando revisión WhatsApp');
    }
  };

  const handleEnviarWaPrueba = async () => {
    if (!token || !selectedWaAlerta) return;
    const numeroAutorizado = (data?.config.whatsapp_numero_autorizado_efectivo || data?.config.whatsapp_numero_prueba || '').trim();
    if (!numeroAutorizado) {
      toast.error('Configurá y guardá primero un número autorizado para pruebas en Reglas y Switches');
      return;
    }
    if (!['aprobado_para_prueba', 'prueba_enviada'].includes(selectedWaAlerta.whatsapp_estado)) {
      toast.error('Debés aprobar manualmente el texto antes de enviar la prueba');
      return;
    }
    setSendingWaTest(true);
    try {
      const res = await sendAdminCoeTestWhatsapp(token, {
        alerta_id: selectedWaAlerta.id,
        numero_destino: numeroAutorizado,
        mensaje_personalizado: waPreviewDraft,
      });
      toast.success(res.message || 'WhatsApp de prueba enviado');
      await cargar();
      setSelectedWaAlerta((prev) => (prev ? { ...prev, whatsapp_estado: 'prueba_enviada' } : null));
    } catch (err: any) {
      toast.error(err?.message || 'Error enviando WhatsApp de prueba');
    } finally {
      setSendingWaTest(false);
    }
  };

  if (loading && !data) {
    return (
      <div className="flex items-center justify-center py-20 text-slate-400 gap-3">
        <span className="material-symbols-outlined animate-spin text-admin-accent">autorenew</span>
        <span className="text-sm font-semibold">Cargando módulo COE Corrientes...</span>
      </div>
    );
  }

  const cfg = data?.config;
  const numeroAutorizadoEfectivo = (cfg?.whatsapp_numero_autorizado_efectivo || cfg?.whatsapp_numero_prueba || '').trim();
  const waAlertaAprobada = Boolean(
    selectedWaAlerta && ['aprobado_para_prueba', 'prueba_enviada'].includes(selectedWaAlerta.whatsapp_estado)
  );
  const puedeEnviarWaPrueba = Boolean(
    cfg?.env_enabled &&
      cfg?.whatsapp_modo === 'aprobacion_manual' &&
      numeroAutorizadoEfectivo &&
      waAlertaAprobada &&
      !sendingWaTest
  );

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      {/* Encabezado y estado del Feature Flag */}
      <div className="rounded-2xl bg-admin-card border border-admin-border p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <span className="material-symbols-outlined text-amber-400">warning</span>
              <h2 className="text-lg font-bold text-admin-text">Integración COE Corrientes — Panel de Control</h2>
            </div>
            <p className="text-xs text-slate-400 mt-1">
              Fuente oficial:{' '}
              <a
                href={cfg?.fuente_url || 'https://coe.corrientes.gob.ar/alertas'}
                target="_blank"
                rel="noopener noreferrer"
                className="text-admin-accent underline"
              >
                {cfg?.fuente_url || 'https://coe.corrientes.gob.ar/alertas'}
              </a>
              {' · '}Disparador externo: Make (cada 15 min)
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`px-3 py-1 rounded-full text-xs font-bold border ${
                cfg?.env_enabled
                  ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                  : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
              }`}
            >
              ENV COE_INTEGRATION_ENABLED: {cfg?.env_enabled ? 'TRUE' : 'FALSE'}
            </span>
            <span
              className={`px-3 py-1 rounded-full text-xs font-bold border ${
                cfg?.efectivamente_activo
                  ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                  : 'bg-slate-700/60 text-slate-300 border-slate-600'
              }`}
            >
              Estado efectivo: {cfg?.efectivamente_activo ? 'ACTIVO' : 'APAGADO (SEGURO)'}
            </span>
          </div>
        </div>

        {!cfg?.env_enabled && (
          <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-3.5 text-xs text-amber-200 leading-relaxed">
            <strong>Kill-switch absoluto activo:</strong> La variable de entorno <code>COE_INTEGRATION_ENABLED</code> está en{' '}
            <code>false</code>. Toda consulta HTTP externa al COE, sincronización, importación, Push y envío WhatsApp (incluidos
            los botones de prueba) permanecen bloqueados y la sección COE permanece oculta para los socios hasta que autorices
            activar <code>COE_INTEGRATION_ENABLED=true</code> en Coolify.
          </div>
        )}

        {/* Métricas rápidas */}
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          {[
            { label: 'Alertas registradas', val: data?.stats.total_alertas ?? 0 },
            { label: 'Publicadas', val: data?.stats.publicadas ?? 0 },
            { label: 'Vigentes (Provincia)', val: data?.stats.vigentes ?? 0 },
            { label: 'Vigentes Zona SRNC', val: data?.stats.vigentes_zona_srnc ?? 0 },
            { label: 'Última sync', val: fmtDate(cfg?.ultima_sincronizacion_at) },
          ].map((m) => (
            <div key={m.label} className="rounded-xl bg-admin-bg/70 border border-admin-border p-3">
              <p className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">{m.label}</p>
              <p className="text-base font-bold text-admin-text mt-1 truncate">{m.val}</p>
            </div>
          ))}
        </div>

        {/* Acciones de sincronización y prueba Push */}
        <div className="flex flex-wrap items-center gap-3 pt-1">
          <button
            type="button"
            disabled={syncing || !cfg?.env_enabled}
            onClick={() => handleSync(true)}
            title={!cfg?.env_enabled ? 'Bloqueado por kill-switch COE_INTEGRATION_ENABLED=false' : undefined}
            className="px-4 py-2.5 rounded-xl bg-admin-accent text-slate-950 font-bold text-xs flex items-center gap-2 hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <span className={`material-symbols-outlined text-[16px] ${syncing ? 'animate-spin' : ''}`}>sync</span>
            <span>{syncing ? 'Sincronizando...' : 'Sincronizar ahora (Silencioso)'}</span>
          </button>

          <button
            type="button"
            disabled={testingPush || !cfg?.env_enabled}
            onClick={() => handleTestPush()}
            title={!cfg?.env_enabled ? 'Bloqueado por kill-switch COE_INTEGRATION_ENABLED=false' : undefined}
            className="px-4 py-2.5 rounded-xl bg-sky-500/15 border border-sky-500/30 text-sky-300 font-bold text-xs flex items-center gap-2 hover:bg-sky-500/25 disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <span className="material-symbols-outlined text-[16px]">notifications_active</span>
            <span>{testingPush ? 'Enviando...' : 'Probar Push (Solo a mi admin)'}</span>
          </button>

          <button
            type="button"
            onClick={cargar}
            className="px-3.5 py-2.5 rounded-xl bg-admin-bg border border-admin-border text-slate-300 font-bold text-xs flex items-center gap-1.5 hover:border-admin-accent/40"
          >
            <span className="material-symbols-outlined text-[16px]">refresh</span>
            <span>Actualizar</span>
          </button>
        </div>
      </div>

      {/* Configuración configurable */}
      {cfg && (
        <div className="rounded-2xl bg-admin-card border border-admin-border p-5 space-y-4">
          <h3 className="text-sm font-bold text-admin-text uppercase tracking-wider">Reglas y Switches de Control</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {[
              { key: 'activo', label: 'Integración activa en BD', desc: 'Requiere además COE_INTEGRATION_ENABLED=true' },
              { key: 'notificaciones_pausadas', label: 'Pausar todas las notificaciones', desc: 'Mantiene publicación sin disparar Push' },
              { key: 'solo_push_zona_srnc', label: 'Push solo cobertura SRNC', desc: 'Capital, San Cosme, Itatí y Empedrado' },
              { key: 'push_roja', label: 'Push automático: Alerta Roja', desc: 'Activado por defecto' },
              { key: 'push_naranja', label: 'Push automático: Alerta Naranja', desc: 'Activado por defecto' },
              { key: 'push_amarilla', label: 'Push automático: Alerta Amarilla', desc: 'Desactivado por defecto (solo app)' },
              {
                key: 'mostrar_pieza_grafica',
                label: 'Reproducir pieza gráfica COE',
                desc: 'Activar solo con autorización expresa de reproducción',
              },
            ].map((item) => {
              const checked = Boolean((cfg as any)[item.key]);
              return (
                <label
                  key={item.key}
                  className="flex items-start justify-between gap-3 rounded-xl bg-admin-bg/60 border border-admin-border p-3.5 cursor-pointer hover:border-admin-accent/40"
                >
                  <div>
                    <p className="text-xs font-bold text-admin-text">{item.label}</p>
                    <p className="text-[11px] text-slate-400 mt-0.5">{item.desc}</p>
                  </div>
                  <input
                    type="checkbox"
                    disabled={savingConfig}
                    checked={checked}
                    onChange={(e) => handleToggleConfig({ [item.key]: e.target.checked })}
                    className="mt-1 size-4 accent-emerald-500"
                  />
                </label>
              );
            })}
          </div>

          {/* Número autorizado para pruebas WhatsApp Etapa 1 */}
          <div className="rounded-xl bg-admin-bg/60 border border-admin-border p-4 flex flex-wrap items-end gap-3">
            <div className="flex-1 min-w-[220px]">
              <label className="block text-xs font-bold text-admin-text mb-1">
                Número autorizado para pruebas WhatsApp (Etapa 1 — sin envíos masivos a socios)
              </label>
              <input
                type="text"
                value={numeroPrueba}
                onChange={(e) => setNumeroPrueba(e.target.value)}
                placeholder="Ej: 5493794000000"
                className="w-full px-3 py-2 rounded-lg bg-admin-card border border-admin-border text-sm text-admin-text"
              />
            </div>
            <button
              type="button"
              disabled={savingConfig}
              onClick={() => handleToggleConfig({ whatsapp_numero_prueba: numeroPrueba.trim() || null })}
              className="px-4 py-2 rounded-lg bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700 disabled:opacity-50"
            >
              Guardar número de prueba
            </button>
          </div>
        </div>
      )}

      {/* Sub-pestañas de gestión */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: 'alertas', label: `Alertas (${data?.alertas.length ?? 0})` },
          { id: 'sync', label: `Logs Sync (${data?.sync_logs.length ?? 0})` },
          { id: 'notificaciones', label: `Logs Notificaciones (${data?.notificaciones_log.length ?? 0})` },
          { id: 'mapeo', label: 'Mapeo Geográfico SRNC' },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setActiveSubTab(t.id as any)}
            className={`px-4 py-2 rounded-xl text-xs font-bold border transition-colors ${
              activeSubTab === t.id
                ? 'bg-admin-accent/15 border-admin-accent text-admin-accent'
                : 'bg-admin-card border-admin-border text-slate-400 hover:text-admin-text'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* TAB ALERTAS */}
      {activeSubTab === 'alertas' && (
        <div className="rounded-2xl bg-admin-card border border-admin-border overflow-hidden">
          {!data?.alertas.length ? (
            <div className="p-8 text-center text-sm text-slate-400">
              Todavía no hay alertas importadas. Usá <strong>Sincronizar ahora (Silencioso)</strong> para realizar una carga inicial de prueba.
            </div>
          ) : (
            <div className="divide-y divide-admin-border">
              {data.alertas.map((a) => (
                <div key={a.id} className="p-4 flex flex-col md:flex-row md:items-center justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-black uppercase ${
                          a.nivel === 'roja'
                            ? 'bg-red-600 text-white'
                            : a.nivel === 'naranja'
                            ? 'bg-orange-500 text-white'
                            : 'bg-amber-400 text-stone-900'
                        }`}
                      >
                        {a.nivel_label}
                      </span>
                      <span className="text-xs font-mono text-slate-400">{a.codigo_oficial} (v{a.version})</span>
                      <span className="px-2 py-0.5 rounded bg-slate-800 text-[10px] font-bold uppercase text-slate-300">
                        {a.estado_vigencia}
                      </span>
                      {a.afecta_zona_srnc && (
                        <span className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[10px] font-bold">
                          SRNC: {a.municipios_srnc_afectados.join(', ')}
                        </span>
                      )}
                      {a.estado_procesamiento === 'oculta' && (
                        <span className="px-2 py-0.5 rounded bg-rose-500/20 text-rose-300 text-[10px] font-bold">
                          OCULTA
                        </span>
                      )}
                    </div>
                    <p className="text-sm font-bold text-admin-text">{a.fenomeno}</p>
                    <p className="text-xs text-slate-400">
                      {a.departamentos_afectados.length > 0
                        ? a.departamentos_afectados.join(', ')
                        : 'Sin departamentos específicos'}
                    </p>
                    <p className="text-[11px] text-slate-500">
                      Inicio: {fmtDate(a.inicio_at)} · Fin: {fmtDate(a.fin_at)} · WA: {a.whatsapp_estado}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleOpenWaModal(a)}
                      className="px-3 py-1.5 rounded-lg bg-emerald-600/20 border border-emerald-500/30 text-emerald-300 text-xs font-bold hover:bg-emerald-600/30"
                    >
                      WhatsApp (Vista previa / Prueba)
                    </button>
                    <button
                      type="button"
                      disabled={!cfg?.env_enabled}
                      onClick={() => handleTestPush(a.id)}
                      title={!cfg?.env_enabled ? 'Bloqueado por kill-switch COE_INTEGRATION_ENABLED=false' : undefined}
                      className="px-3 py-1.5 rounded-lg bg-sky-500/15 border border-sky-500/30 text-sky-300 text-xs font-bold hover:bg-sky-500/25 disabled:opacity-40 disabled:cursor-not-allowed"
                    >
                      Push Prueba
                    </button>
                    <button
                      type="button"
                      onClick={() => handleVisibilidad(a)}
                      className="px-3 py-1.5 rounded-lg bg-slate-700/60 border border-slate-600 text-slate-200 text-xs font-bold hover:bg-slate-700"
                    >
                      {a.estado_procesamiento === 'publicada' ? 'Ocultar' : 'Publicar'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB SYNC LOGS */}
      {activeSubTab === 'sync' && (
        <div className="rounded-2xl bg-admin-card border border-admin-border overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-admin-bg/80 text-slate-400 uppercase text-[10px]">
              <tr>
                <th className="p-3">Fecha</th>
                <th className="p-3">Origen</th>
                <th className="p-3">Estado</th>
                <th className="p-3">Detectadas</th>
                <th className="p-3">Nuevas / Act. / Dup.</th>
                <th className="p-3">Push</th>
                <th className="p-3">Error</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-admin-border text-slate-300">
              {(data?.sync_logs || []).map((log) => (
                <tr key={log.id}>
                  <td className="p-3 whitespace-nowrap">{fmtDate(log.started_at)}</td>
                  <td className="p-3">{log.source}{log.modo_silencioso ? ' (silencioso)' : ''}</td>
                  <td className="p-3 font-bold uppercase">{log.status}</td>
                  <td className="p-3">{log.detectadas}</td>
                  <td className="p-3">{log.importadas} / {log.actualizadas} / {log.duplicadas_omitidas}</td>
                  <td className="p-3">{log.push_enviados}</td>
                  <td className="p-3 text-rose-300 max-w-xs truncate">{log.error_detail || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* TAB NOTIFICACIONES LOG */}
      {activeSubTab === 'notificaciones' && (
        <div className="rounded-2xl bg-admin-card border border-admin-border overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-admin-bg/80 text-slate-400 uppercase text-[10px]">
              <tr>
                <th className="p-3">Fecha</th>
                <th className="p-3">Código</th>
                <th className="p-3">Canal</th>
                <th className="p-3">Tipo</th>
                <th className="p-3">Destino / Municipio</th>
                <th className="p-3">Estado</th>
                <th className="p-3">Motivo</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-admin-border text-slate-300">
              {(data?.notificaciones_log || []).map((n) => (
                <tr key={n.id}>
                  <td className="p-3 whitespace-nowrap">{fmtDate(n.created_at)}</td>
                  <td className="p-3 font-mono">{n.codigo_oficial} (v{n.version})</td>
                  <td className="p-3 uppercase font-bold">{n.canal}</td>
                  <td className="p-3">{n.destinatario_tipo}</td>
                  <td className="p-3">{n.municipio_match || n.telefono_enmascarado || '—'}</td>
                  <td className="p-3 font-bold uppercase">{n.estado_envio}</td>
                  <td className="p-3 text-slate-400">{n.motivo || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* TAB MAPEO GEOGRÁFICO VERIFICADO */}
      {activeSubTab === 'mapeo' && (
        <div className="rounded-2xl bg-admin-card border border-admin-border p-5 space-y-3">
          <h3 className="text-sm font-bold text-admin-text">Mapeo verificado Departamento COE → Municipios SRNC</h3>
          <p className="text-xs text-slate-400">
            Coincidencia exacta normalizada (sin subcadenas). El resto de los departamentos provinciales se visualizan en la
            app pero no disparan Push cuando está activo &quot;Push solo cobertura SRNC&quot;.
          </p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {(data?.mapeo_cobertura_srnc || []).map((m) => (
              <div key={m.departamento_coe} className="rounded-xl bg-admin-bg/70 border border-admin-border p-3.5">
                <p className="text-xs font-black text-admin-accent uppercase">Depto. {m.departamento_coe}</p>
                <p className="text-xs text-slate-200 mt-1">Municipios SRNC: {m.municipios_srnc.join(', ')}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* MODAL WHATSAPP ETAPA 1 (VISTA PREVIA, APROBACIÓN MANUAL Y PRUEBA A 1 NÚMERO) */}
      {selectedWaAlerta && (
        <div className="fixed inset-0 z-[110] bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-xl rounded-2xl bg-admin-card border border-admin-border shadow-2xl overflow-hidden flex flex-col max-h-[90dvh]">
            <div className="p-4 border-b border-admin-border flex items-center justify-between">
              <div>
                <h4 className="text-sm font-bold text-admin-text">
                  Revisión WhatsApp (Etapa 1 Controlada) — {selectedWaAlerta.codigo_oficial}
                </h4>
                <p className="text-[11px] text-amber-300">
                  Sin envío masivo a socios. Solo vista previa, aprobación manual y prueba a 1 número autorizado.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedWaAlerta(null)}
                className="text-slate-400 hover:text-white"
              >
                <span className="material-symbols-outlined">close</span>
              </button>
            </div>

            <div className="p-4 space-y-3 overflow-y-auto flex-1">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-admin-bg/80 border border-admin-border px-3 py-2 text-xs">
                <span className="text-slate-400 font-semibold">Estado de aprobación manual:</span>
                <span
                  className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold uppercase ${
                    waAlertaAprobada
                      ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30'
                      : selectedWaAlerta.whatsapp_estado === 'rechazado'
                      ? 'bg-rose-500/20 text-rose-300 border border-rose-500/30'
                      : 'bg-amber-500/20 text-amber-200 border border-amber-500/30'
                  }`}
                >
                  {selectedWaAlerta.whatsapp_estado}
                </span>
              </div>

              <label className="block text-xs font-bold text-slate-300">Vista previa del mensaje oficial</label>
              <textarea
                rows={10}
                value={waPreviewDraft}
                onChange={(e) => setWaPreviewDraft(e.target.value)}
                className="w-full rounded-xl bg-admin-bg border border-admin-border p-3 text-xs text-slate-100 font-mono leading-relaxed"
              />
              <div>
                <label className="block text-xs font-bold text-slate-300 mb-1">
                  Número destino autorizado (solo lectura{cfg?.whatsapp_numero_desde_env ? ' · definido por ENV' : ' · configurado en Reglas'})
                </label>
                <input
                  type="text"
                  readOnly
                  value={numeroAutorizadoEfectivo || 'Sin número autorizado configurado'}
                  className="w-full rounded-xl bg-admin-bg/60 border border-admin-border px-3 py-2 text-sm text-slate-300 cursor-not-allowed select-all"
                />
                {!waAlertaAprobada && (
                  <p className="text-[11px] text-amber-300 mt-1.5">
                    Debés presionar <strong>Aprobar texto</strong> antes de habilitar el envío de prueba al número autorizado.
                  </p>
                )}
                {!cfg?.env_enabled && (
                  <p className="text-[11px] text-rose-300 mt-1">
                    Envío bloqueado mientras <code>COE_INTEGRATION_ENABLED=false</code>.
                  </p>
                )}
              </div>
            </div>

            <div className="p-4 border-t border-admin-border flex flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => handleRevisarWa('rechazar')}
                className="px-3.5 py-2 rounded-xl bg-rose-500/15 border border-rose-500/30 text-rose-300 text-xs font-bold"
              >
                Rechazar
              </button>
              <button
                type="button"
                onClick={() => handleRevisarWa('aprobar_para_prueba')}
                className="px-3.5 py-2 rounded-xl bg-amber-500/20 border border-amber-500/40 text-amber-200 text-xs font-bold"
              >
                Aprobar texto
              </button>
              <button
                type="button"
                disabled={!puedeEnviarWaPrueba}
                onClick={handleEnviarWaPrueba}
                title={
                  !cfg?.env_enabled
                    ? 'Bloqueado por kill-switch COE_INTEGRATION_ENABLED=false'
                    : !waAlertaAprobada
                    ? 'Requiere aprobación manual previa (Aprobar texto)'
                    : !numeroAutorizadoEfectivo
                    ? 'Falta configurar el número autorizado'
                    : undefined
                }
                className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                {sendingWaTest ? 'Enviando prueba...' : 'Enviar prueba a número autorizado'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
