-- Migración aditiva de endurecimiento de seguridad y concurrencia COE Corrientes
-- Fecha: 2026-12-01
-- Regla: Exclusivamente sobre tablas coe_*. No modifica ninguna tabla existente del sistema.

-- 1. Defensa en profundidad: revocar privilegios explícitos a anon y authenticated en las 5 tablas coe_*
REVOKE ALL ON TABLE
    public.coe_config,
    public.coe_alertas,
    public.coe_alertas_versiones,
    public.coe_notificaciones_log,
    public.coe_sync_logs
FROM anon, authenticated;

-- 2. Permitir estado 'reservado' en coe_notificaciones_log para reserva atómica previa al envío Push
--    Sin eliminar ni debilitar el índice único existente uq_coe_notif_push_socio
ALTER TABLE public.coe_notificaciones_log
    DROP CONSTRAINT IF EXISTS coe_notificaciones_log_estado_envio_check;

ALTER TABLE public.coe_notificaciones_log
    ADD CONSTRAINT coe_notificaciones_log_estado_envio_check
    CHECK (estado_envio IN ('reservado', 'enviado', 'omitido', 'fallido'));

-- 3. Índice único parcial aditivo que bloquea duplicados concurrentes tanto en 'reservado' como en 'enviado'
--    (permite reintentos controlados cuando un intento previo terminó en 'fallido')
CREATE UNIQUE INDEX IF NOT EXISTS uq_coe_notif_push_socio_activo
    ON public.coe_notificaciones_log (alerta_id, version, canal, usuario_id)
    WHERE canal = 'push' AND usuario_id IS NOT NULL AND estado_envio IN ('reservado', 'enviado');
