-- =============================================================================
-- Migración: Habilitar estado 'VENCIDO' en pagos_cuotas.estado_pago
-- Fecha: 2026-12-02
-- Motivo:
--   El cron diario /api/v1/cron/verificar-bloqueos (y las vistas de cuotas /
--   perfil / financial_state_sync) marcan cuotas impagas pasadas de fecha como
--   'VENCIDO', pero el constraint pagos_cuotas_estado_pago_check solo permitía
--   ('PENDIENTE', 'PENDIENTE_VALIDACION', 'PAGADO', 'RECHAZADO'), causando
--   fallos diarios (SQLSTATE 23514).
-- =============================================================================

ALTER TABLE public.pagos_cuotas
  DROP CONSTRAINT IF EXISTS pagos_cuotas_estado_pago_check;

ALTER TABLE public.pagos_cuotas
  ADD CONSTRAINT pagos_cuotas_estado_pago_check
  CHECK (
    estado_pago = ANY (
      ARRAY[
        'PENDIENTE'::text,
        'PENDIENTE_VALIDACION'::text,
        'PAGADO'::text,
        'RECHAZADO'::text,
        'VENCIDO'::text
      ]
    )
  );
