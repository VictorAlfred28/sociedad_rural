const API_URL = import.meta.env.VITE_API_URL || 'https://backend.agentech.ar';

export interface CoeMapeoCobertura {
  departamento_coe: string;
  municipios_srnc: string[];
}

export interface CoeAlerta {
  id: string;
  codigo_oficial: string;
  institucion_emisora: string;
  nivel: 'roja' | 'naranja' | 'amarilla' | 'verde' | 'informativa';
  nivel_label: string;
  color_hex?: string | null;
  fenomeno: string;
  titulo: string;
  texto_oficial?: string | null;
  departamentos_afectados: string[];
  municipios_srnc_afectados: string[];
  afecta_zona_srnc: boolean;
  emitida_at?: string | null;
  inicio_at?: string | null;
  fin_at?: string | null;
  vigencia_texto?: string | null;
  estado_vigencia: 'proxima' | 'vigente' | 'finalizada' | 'actualizada' | 'cancelada';
  estado_procesamiento: 'importada' | 'publicada' | 'oculta' | 'error';
  es_historica: boolean;
  importacion_silenciosa: boolean;
  url_oficial: string;
  pieza_grafica_url?: string | null;
  pieza_svg_url?: string | null;
  pieza_grafica_autorizada?: boolean;
  atribucion_oficial?: string;
  version: number;
  push_enviado: boolean;
  push_enviado_at?: string | null;
  whatsapp_estado: 'no_aplica' | 'pendiente' | 'aprobado_para_prueba' | 'prueba_enviada' | 'rechazado';
  whatsapp_preview?: string | null;
  ultima_consulta_at?: string | null;
  created_at?: string | null;
}

export interface CoeEstadoResponse {
  enabled: boolean;
  mostrar_pieza_grafica: boolean;
  vigentes_count: number;
  vigentes_srnc_count: number;
  ultima_sincronizacion_at?: string | null;
}

export interface CoeAlertasListResponse extends CoeEstadoResponse {
  alertas: CoeAlerta[];
  mapeo_cobertura_srnc: CoeMapeoCobertura[];
}

export interface CoeAlertaVersion {
  version: number;
  hash_contenido: string;
  snapshot: Record<string, any>;
  created_at: string;
}

export interface CoeAlertaDetalleResponse {
  alerta: CoeAlerta;
  versiones: CoeAlertaVersion[];
  mapeo_cobertura_srnc: CoeMapeoCobertura[];
}

export interface CoeConfig {
  id: string;
  activo: boolean;
  env_enabled: boolean;
  efectivamente_activo: boolean;
  push_roja: boolean;
  push_naranja: boolean;
  push_amarilla: boolean;
  notificaciones_pausadas: boolean;
  solo_push_zona_srnc: boolean;
  mostrar_pieza_grafica: boolean;
  whatsapp_modo: 'desactivado' | 'aprobacion_manual';
  whatsapp_numero_prueba?: string | null;
  whatsapp_numero_autorizado_efectivo?: string | null;
  whatsapp_numero_desde_env?: boolean;
  fuente_url: string;
  ultima_sincronizacion_at?: string | null;
  ultimo_estado_sync?: string | null;
  ultimo_error?: string | null;
}

export interface CoeSyncLog {
  id: string;
  source: string;
  modo_silencioso: boolean;
  status: string;
  detectadas: number;
  importadas: number;
  actualizadas: number;
  duplicadas_omitidas: number;
  historicas_silenciosas: number;
  push_enviados: number;
  errores_count: number;
  error_detail?: string | null;
  duracion_ms?: number | null;
  started_at: string;
  finished_at?: string | null;
}

export interface CoeNotifLog {
  id: string;
  codigo_oficial: string;
  version: number;
  canal: string;
  destinatario_tipo: string;
  telefono_enmascarado?: string | null;
  municipio_match?: string | null;
  estado_envio: string;
  motivo?: string | null;
  created_at: string;
}

export interface CoeAdminResumenResponse {
  config: CoeConfig;
  stats: {
    total_alertas: number;
    publicadas: number;
    vigentes: number;
    vigentes_zona_srnc: number;
    whatsapp_pendientes: number;
  };
  alertas: CoeAlerta[];
  sync_logs: CoeSyncLog[];
  notificaciones_log: CoeNotifLog[];
  mapeo_cobertura_srnc: CoeMapeoCobertura[];
}

async function parseJsonOrThrow<T>(resp: Response): Promise<T> {
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || data.message || `Error HTTP ${resp.status}`);
  }
  return data as T;
}

export async function fetchCoeEstado(): Promise<CoeEstadoResponse> {
  const resp = await fetch(`${API_URL}/api/coe/estado`);
  return parseJsonOrThrow<CoeEstadoResponse>(resp);
}

export async function fetchCoeAlertasPublicas(params?: {
  municipio?: string | null;
  estado?: 'vigentes' | 'finalizadas';
  nivel?: string;
  soloZonaSrnc?: boolean;
}): Promise<CoeAlertasListResponse> {
  const qs = new URLSearchParams();
  if (params?.municipio) qs.set('municipio', params.municipio);
  if (params?.estado) qs.set('estado', params.estado);
  if (params?.nivel) qs.set('nivel', params.nivel);
  if (params?.soloZonaSrnc) qs.set('solo_zona_srnc', 'true');
  const query = qs.toString() ? `?${qs.toString()}` : '';
  const resp = await fetch(`${API_URL}/api/coe/alertas${query}`);
  return parseJsonOrThrow<CoeAlertasListResponse>(resp);
}

export async function fetchCoeAlertaDetalle(codigoOficial: string): Promise<CoeAlertaDetalleResponse> {
  const resp = await fetch(`${API_URL}/api/coe/alertas/${encodeURIComponent(codigoOficial)}`);
  return parseJsonOrThrow<CoeAlertaDetalleResponse>(resp);
}

export async function fetchAdminCoeResumen(token: string): Promise<CoeAdminResumenResponse> {
  const resp = await fetch(`${API_URL}/api/admin/coe/resumen`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return parseJsonOrThrow<CoeAdminResumenResponse>(resp);
}

export async function updateAdminCoeConfig(
  token: string,
  body: Partial<Omit<CoeConfig, 'id' | 'env_enabled' | 'efectivamente_activo' | 'fuente_url'>>
) {
  const resp = await fetch(`${API_URL}/api/admin/coe/config`, {
    method: 'PUT',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body),
  });
  return parseJsonOrThrow<{ message: string; config: CoeConfig }>(resp);
}

export async function triggerAdminCoeSync(
  token: string,
  body: { silencioso: boolean; incluir_historicas?: boolean; max_historicas?: number }
) {
  const resp = await fetch(`${API_URL}/api/admin/coe/sync`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      source: 'admin_manual',
      silencioso: body.silencioso,
      incluir_historicas: body.incluir_historicas ?? true,
      max_historicas: body.max_historicas ?? 20,
      fetch_detalles: true,
    }),
  });
  return parseJsonOrThrow<Record<string, any>>(resp);
}

export async function updateAdminCoeAlertaEstado(
  token: string,
  alertaId: string,
  estadoProcesamiento: 'publicada' | 'oculta' | 'importada'
) {
  const resp = await fetch(`${API_URL}/api/admin/coe/alertas/${alertaId}/estado`, {
    method: 'PATCH',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ estado_procesamiento: estadoProcesamiento }),
  });
  return parseJsonOrThrow<{ message: string; alerta: CoeAlerta }>(resp);
}

export async function revisarAdminCoeWhatsapp(
  token: string,
  alertaId: string,
  body: { accion: 'aprobar_para_prueba' | 'rechazar' | 'pendiente'; mensaje_personalizado?: string }
) {
  const resp = await fetch(`${API_URL}/api/admin/coe/alertas/${alertaId}/whatsapp/revision`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body),
  });
  return parseJsonOrThrow<{ message: string; alerta: CoeAlerta }>(resp);
}

export async function sendAdminCoeTestWhatsapp(
  token: string,
  body: { alerta_id: string; numero_destino: string; mensaje_personalizado?: string }
) {
  const resp = await fetch(`${API_URL}/api/admin/coe/test-whatsapp`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body),
  });
  return parseJsonOrThrow<{ message: string; ok: boolean; destino_enmascarado: string }>(resp);
}

export async function sendAdminCoeTestPush(
  token: string,
  body?: { alerta_id?: string; titulo?: string; mensaje?: string }
) {
  const resp = await fetch(`${API_URL}/api/admin/coe/test-push`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body || {}),
  });
  return parseJsonOrThrow<{ ok: boolean; titulo: string; mensaje: string }>(resp);
}
