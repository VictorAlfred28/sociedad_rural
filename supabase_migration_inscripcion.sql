-- =============================================================================
-- MIGRACIÓN SQL: PAGO DE INSCRIPCIÓN POR ÚNICA VEZ ($5.000)
-- =============================================================================
-- Propósito:
--   1. Agregar columnas de control de inscripción en public.profiles:
--        - inscripcion_pagada (boolean, default false)
--        - comprobante_inscripcion_url (text)
--        - fecha_pago_inscripcion (timestamptz)
--   2. Marcar como inscripcion_pagada = true a los usuarios que YA estaban
--      APROBADOS históricamente (para que no se les cobre de forma retroactiva).
--   3. Agregar el concepto configurable 'INSCRIPCION' ($5000) en
--      public.configuracion_cuotas para poder ajustarlo desde Admin -> Cuotas.
--
-- Cómo ejecutar:
--   Supabase Dashboard -> SQL Editor -> Pegar todo -> Run.
--   100% seguro, no destructivo e idempotente.
-- =============================================================================

-- 1. Columnas de seguimiento de inscripción en public.profiles
ALTER TABLE public.profiles
  ADD COLUMN IF NOT EXISTS inscripcion_pagada boolean DEFAULT false NOT NULL,
  ADD COLUMN IF NOT EXISTS comprobante_inscripcion_url text,
  ADD COLUMN IF NOT EXISTS fecha_pago_inscripcion timestamp with time zone;

COMMENT ON COLUMN public.profiles.inscripcion_pagada IS 'TRUE una vez verificada/aprobada la inscripción por única vez del socio, comercio o institución.';
COMMENT ON COLUMN public.profiles.comprobante_inscripcion_url IS 'URL pública en Storage del comprobante de pago de la inscripción inicial.';
COMMENT ON COLUMN public.profiles.fecha_pago_inscripcion IS 'Fecha/hora en que se registró o aprobó el pago de inscripción.';

-- 2. Preservar cuentas históricas ya aprobadas (no cobrarles inscripción retroactiva)
UPDATE public.profiles
SET inscripcion_pagada = true
WHERE estado = 'APROBADO'::public.user_status
  AND inscripcion_pagada = false;

-- 3. Insertar arancel configurable 'INSCRIPCION' = $5000 en configuracion_cuotas
INSERT INTO public.configuracion_cuotas (rol, monto)
SELECT 'INSCRIPCION', 5000
WHERE NOT EXISTS (
  SELECT 1 FROM public.configuracion_cuotas WHERE UPPER(rol) = 'INSCRIPCION'
);

-- 4. Verificación rápida
SELECT rol, monto
FROM public.configuracion_cuotas
ORDER BY rol;

SELECT column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name = 'profiles'
  AND column_name IN ('inscripcion_pagada', 'comprobante_inscripcion_url', 'fecha_pago_inscripcion')
ORDER BY column_name;
