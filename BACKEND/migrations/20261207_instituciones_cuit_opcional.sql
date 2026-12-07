-- =============================================================================
-- MIGRACIÓN: CUIT OPCIONAL EN public.instituciones
-- Fecha: 2026-12-07
-- Descripción:
--   Permite que los administradores den de alta instituciones sin CUIT (NULL).
--   La restricción UNIQUE (instituciones_cuit_key) se conserva intacta:
--   en PostgreSQL admite múltiples valores NULL pero sigue bloqueando CUITs
--   duplicados cuando sí se informa uno.
-- =============================================================================

ALTER TABLE public.instituciones
    ALTER COLUMN cuit DROP NOT NULL;
