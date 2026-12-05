-- ============================================================================
-- MIGRACIÓN: COMUNICACIÓN POR WHATSAPP OPCIONAL PARA COMERCIOS (OPCIÓN B)
-- Fecha: 2026-12-05
-- - Agrega `whatsapp` (texto normalizado 549...) y `whatsapp_habilitado` (false
--   por defecto, opt-in seguro) en `public.profiles` y `public.comercios`.
-- - Aditivo 100% compatible hacia atrás; no altera registros existentes.
-- ============================================================================

ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS whatsapp TEXT,
    ADD COLUMN IF NOT EXISTS whatsapp_habilitado BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE public.comercios
    ADD COLUMN IF NOT EXISTS whatsapp TEXT,
    ADD COLUMN IF NOT EXISTS whatsapp_habilitado BOOLEAN NOT NULL DEFAULT FALSE;

COMMENT ON COLUMN public.profiles.whatsapp IS
    'Número de WhatsApp comercial normalizado (formato internacional AR 549XXXXXXXXXX). Opcional.';
COMMENT ON COLUMN public.profiles.whatsapp_habilitado IS
    'Indica si el comercio/entidad habilitó el botón de contacto directo por WhatsApp en la app (opt-in).';
