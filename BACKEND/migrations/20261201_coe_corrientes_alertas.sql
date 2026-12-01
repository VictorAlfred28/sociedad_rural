-- Migración aditiva y reversible: Módulo de Alertas Oficiales COE Corrientes
-- Fecha: 2026-12-01
-- Regla: NO modifica ni altera ninguna tabla existente del sistema.
-- Rollback seguro: DROP TABLE IF EXISTS public.coe_sync_logs, public.coe_notificaciones_log, public.coe_alertas_versiones, public.coe_alertas, public.coe_config;

CREATE TABLE IF NOT EXISTS public.coe_config (
    id text PRIMARY KEY DEFAULT 'default',
    activo boolean NOT NULL DEFAULT false,
    push_roja boolean NOT NULL DEFAULT true,
    push_naranja boolean NOT NULL DEFAULT true,
    push_amarilla boolean NOT NULL DEFAULT false,
    notificaciones_pausadas boolean NOT NULL DEFAULT false,
    solo_push_zona_srnc boolean NOT NULL DEFAULT true,
    mostrar_pieza_grafica boolean NOT NULL DEFAULT false,
    whatsapp_modo text NOT NULL DEFAULT 'aprobacion_manual'
        CHECK (whatsapp_modo IN ('desactivado', 'aprobacion_manual')),
    whatsapp_numero_prueba text,
    fuente_url text NOT NULL DEFAULT 'https://coe.corrientes.gob.ar/alertas',
    institucion_id uuid REFERENCES public.instituciones(id) ON DELETE SET NULL,
    ultima_sincronizacion_at timestamptz,
    ultimo_estado_sync text,
    ultimo_error text,
    updated_by uuid,
    updated_at timestamptz NOT NULL DEFAULT timezone('utc'::text, now())
);

INSERT INTO public.coe_config (id)
VALUES ('default')
ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS public.coe_alertas (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    codigo_oficial text NOT NULL UNIQUE,
    institucion_emisora text NOT NULL DEFAULT 'COE Corrientes',
    nivel text NOT NULL CHECK (nivel IN ('roja', 'naranja', 'amarilla', 'verde', 'informativa')),
    nivel_label text NOT NULL,
    color_hex text,
    fenomeno text NOT NULL,
    titulo text NOT NULL,
    texto_oficial text,
    departamentos_afectados jsonb NOT NULL DEFAULT '[]'::jsonb,
    municipios_srnc_afectados jsonb NOT NULL DEFAULT '[]'::jsonb,
    afecta_zona_srnc boolean NOT NULL DEFAULT false,
    emitida_at timestamptz,
    inicio_at timestamptz,
    fin_at timestamptz,
    vigencia_texto text,
    estado_vigencia text NOT NULL DEFAULT 'vigente'
        CHECK (estado_vigencia IN ('proxima', 'vigente', 'finalizada', 'actualizada', 'cancelada')),
    estado_procesamiento text NOT NULL DEFAULT 'publicada'
        CHECK (estado_procesamiento IN ('importada', 'publicada', 'oculta', 'error')),
    es_historica boolean NOT NULL DEFAULT false,
    importacion_silenciosa boolean NOT NULL DEFAULT false,
    url_oficial text NOT NULL,
    pieza_grafica_url text,
    pieza_svg_url text,
    hash_contenido text NOT NULL,
    version integer NOT NULL DEFAULT 1,
    push_enviado boolean NOT NULL DEFAULT false,
    push_enviado_at timestamptz,
    whatsapp_estado text NOT NULL DEFAULT 'pendiente'
        CHECK (whatsapp_estado IN ('no_aplica', 'pendiente', 'aprobado_para_prueba', 'prueba_enviada', 'rechazado')),
    whatsapp_aprobado_por uuid,
    whatsapp_aprobado_at timestamptz,
    whatsapp_preview text,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    primera_consulta_at timestamptz NOT NULL DEFAULT timezone('utc'::text, now()),
    ultima_consulta_at timestamptz NOT NULL DEFAULT timezone('utc'::text, now()),
    created_at timestamptz NOT NULL DEFAULT timezone('utc'::text, now()),
    updated_at timestamptz NOT NULL DEFAULT timezone('utc'::text, now())
);

CREATE INDEX IF NOT EXISTS idx_coe_alertas_vigencia ON public.coe_alertas (estado_vigencia, inicio_at DESC);
CREATE INDEX IF NOT EXISTS idx_coe_alertas_nivel ON public.coe_alertas (nivel, afecta_zona_srnc);
CREATE INDEX IF NOT EXISTS idx_coe_alertas_procesamiento ON public.coe_alertas (estado_procesamiento, created_at DESC);

CREATE TABLE IF NOT EXISTS public.coe_alertas_versiones (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    alerta_id uuid NOT NULL REFERENCES public.coe_alertas(id) ON DELETE CASCADE,
    codigo_oficial text NOT NULL,
    version integer NOT NULL,
    hash_contenido text NOT NULL,
    snapshot jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT timezone('utc'::text, now()),
    UNIQUE (alerta_id, version)
);

CREATE INDEX IF NOT EXISTS idx_coe_versiones_codigo ON public.coe_alertas_versiones (codigo_oficial, version DESC);

CREATE TABLE IF NOT EXISTS public.coe_notificaciones_log (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    alerta_id uuid NOT NULL REFERENCES public.coe_alertas(id) ON DELETE CASCADE,
    codigo_oficial text NOT NULL,
    version integer NOT NULL DEFAULT 1,
    canal text NOT NULL CHECK (canal IN ('push', 'whatsapp_prueba', 'whatsapp')),
    destinatario_tipo text NOT NULL DEFAULT 'socio'
        CHECK (destinatario_tipo IN ('socio', 'admin_prueba', 'numero_prueba')),
    usuario_id uuid,
    telefono_enmascarado text,
    municipio_match text,
    estado_envio text NOT NULL CHECK (estado_envio IN ('enviado', 'omitido', 'fallido')),
    motivo text,
    ejecutado_por uuid,
    created_at timestamptz NOT NULL DEFAULT timezone('utc'::text, now())
);

CREATE INDEX IF NOT EXISTS idx_coe_notif_alerta_canal ON public.coe_notificaciones_log (alerta_id, version, canal);
CREATE UNIQUE INDEX IF NOT EXISTS uq_coe_notif_push_socio
    ON public.coe_notificaciones_log (alerta_id, version, canal, usuario_id)
    WHERE canal = 'push' AND usuario_id IS NOT NULL AND estado_envio = 'enviado';

CREATE TABLE IF NOT EXISTS public.coe_sync_logs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source text NOT NULL DEFAULT 'make',
    modo_silencioso boolean NOT NULL DEFAULT false,
    status text NOT NULL CHECK (status IN ('running', 'success', 'partial', 'error', 'skipped')),
    detectadas integer NOT NULL DEFAULT 0,
    importadas integer NOT NULL DEFAULT 0,
    actualizadas integer NOT NULL DEFAULT 0,
    duplicadas_omitidas integer NOT NULL DEFAULT 0,
    historicas_silenciosas integer NOT NULL DEFAULT 0,
    push_enviados integer NOT NULL DEFAULT 0,
    errores_count integer NOT NULL DEFAULT 0,
    error_detail text,
    duracion_ms integer,
    started_at timestamptz NOT NULL DEFAULT timezone('utc'::text, now()),
    finished_at timestamptz
);

CREATE INDEX IF NOT EXISTS idx_coe_sync_logs_started ON public.coe_sync_logs (started_at DESC);

ALTER TABLE public.coe_config ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.coe_alertas ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.coe_alertas_versiones ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.coe_notificaciones_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.coe_sync_logs ENABLE ROW LEVEL SECURITY;

COMMENT ON TABLE public.coe_config IS 'Configuración y feature flags del módulo de alertas oficiales COE Corrientes (desactivado por defecto).';
COMMENT ON TABLE public.coe_alertas IS 'Alertas meteorológicas y de emergencia oficiales importadas del COE Corrientes (coe.corrientes.gob.ar/alertas).';
COMMENT ON TABLE public.coe_alertas_versiones IS 'Historial inmutable de versiones cuando el COE actualiza una alerta existente.';
COMMENT ON TABLE public.coe_notificaciones_log IS 'Registro auditable e idempotente de envíos Push y pruebas WhatsApp de alertas COE.';
COMMENT ON TABLE public.coe_sync_logs IS 'Trazabilidad de sincronizaciones COE disparadas por Make o desde el panel administrativo.';
