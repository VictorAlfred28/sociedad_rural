-- =============================================================================
-- MIGRACIÓN SQL: MÓDULO INSTITUCIONES (Sociedad Rural del Norte de Corrientes)
-- =============================================================================
-- Propósito:
--   1. Agregar el rol 'INSTITUCION' al ENUM public.user_role.
--   2. Crear la tabla public.instituciones (1:1 con public.profiles) con cupo
--      configurable de socios-empleados (default = 6).
--   3. Agregar columnas dedicadas en public.profiles para socios-empleados de
--      instituciones (sin interferir con empleados de comercios).
--   4. Habilitar a Instituciones aprobadas para publicar promociones/beneficios
--      en public.promociones (FK a profiles + política RLS).
--   5. Configurar índices, triggers, RLS y arancel inicial 'EMPLEADO INSTITUCION'
--      en public.configuracion_cuotas (editable desde Panel Admin).
--
-- Cómo ejecutar:
--   Abrir Supabase Dashboard -> SQL Editor -> Pegar este archivo completo -> Run.
--   Es 100% idempotente (puede volver a ejecutarse sin romper datos existentes).
--   NOTA: No envolver en BEGIN/COMMIT porque ALTER TYPE ... ADD VALUE requiere
--   auto-commit antes de usarse en las políticas RLS del mismo script.
-- =============================================================================


-- -----------------------------------------------------------------------------
-- 1. AMPLIAR ENUM public.user_role CON 'INSTITUCION'
-- -----------------------------------------------------------------------------
ALTER TYPE public.user_role ADD VALUE IF NOT EXISTS 'INSTITUCION';


-- -----------------------------------------------------------------------------
-- 2. CREAR TABLA public.instituciones
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.instituciones (
  id uuid NOT NULL,
  user_id uuid,
  denominacion text NOT NULL,
  cuit text NOT NULL,
  tipo_institucion text,
  personeria_juridica text,
  domicilio_fisico text NOT NULL,
  municipio text,
  barrio text,
  provincia text DEFAULT 'Corrientes'::text,
  telefono text NOT NULL,
  email text NOT NULL,
  presidente_nombre text NOT NULL,
  presidente_dni text,
  presidente_telefono text,
  cupo_empleados integer DEFAULT 6 NOT NULL,
  logo_url text,
  sitio_web text,
  instagram_url text,
  facebook_url text,
  descripcion text,
  estado text DEFAULT 'ACTIVO'::text,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  updated_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  CONSTRAINT instituciones_pkey PRIMARY KEY (id),
  CONSTRAINT instituciones_cuit_key UNIQUE (cuit),
  CONSTRAINT instituciones_cupo_empleados_check CHECK (cupo_empleados >= 0),
  CONSTRAINT instituciones_id_fkey FOREIGN KEY (id) REFERENCES public.profiles(id) ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT instituciones_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE
);

COMMENT ON TABLE public.instituciones IS 'Instituciones adheridas (Asociaciones Civiles, Cooperativas, Fundaciones, Clubes, Entidades). Cada institución puede dar de alta hasta cupo_empleados (default 6) socios-empleados y publicar promociones/beneficios.';
COMMENT ON COLUMN public.instituciones.cupo_empleados IS 'Cantidad máxima de socios-empleados activos permitidos para esta institución (por defecto 6).';
COMMENT ON COLUMN public.instituciones.presidente_nombre IS 'Nombre y apellido del presidente o autoridad máxima de la institución.';

CREATE INDEX IF NOT EXISTS idx_instituciones_estado
  ON public.instituciones USING btree (estado) WHERE (estado = 'ACTIVO'::text);
CREATE INDEX IF NOT EXISTS idx_instituciones_municipio
  ON public.instituciones USING btree (municipio);
CREATE INDEX IF NOT EXISTS idx_instituciones_user_id
  ON public.instituciones USING btree (user_id);

-- Trigger de updated_at (reutiliza la función existente public.update_updated_at_column)
DROP TRIGGER IF EXISTS update_instituciones_updated_at ON public.instituciones;
CREATE TRIGGER update_instituciones_updated_at
  BEFORE UPDATE ON public.instituciones
  FOR EACH ROW
  EXECUTE FUNCTION public.update_updated_at_column();


-- -----------------------------------------------------------------------------
-- 3. COLUMNAS DE VÍNCULO EMPLEADO-INSTITUCIÓN EN public.profiles
-- -----------------------------------------------------------------------------
ALTER TABLE public.profiles
  ADD COLUMN IF NOT EXISTS es_empleado_institucion boolean DEFAULT false NOT NULL,
  ADD COLUMN IF NOT EXISTS empleado_institucion_id uuid,
  ADD COLUMN IF NOT EXISTS fecha_vinculacion_institucion timestamp with time zone,
  ADD COLUMN IF NOT EXISTS activo_empleado_institucion boolean DEFAULT true NOT NULL;

COMMENT ON COLUMN public.profiles.es_empleado_institucion IS 'TRUE si el socio fue dado de alta o vinculado como empleado de una Institución adherida.';
COMMENT ON COLUMN public.profiles.empleado_institucion_id IS 'UUID del perfil de la Institución (rol=INSTITUCION) a la que pertenece este socio-empleado.';
COMMENT ON COLUMN public.profiles.fecha_vinculacion_institucion IS 'Fecha y hora en que la institución vinculó o dio de alta a este socio-empleado.';
COMMENT ON COLUMN public.profiles.activo_empleado_institucion IS 'FALSE = empleado desactivado por la institución (libera cupo y pierde arancel especial). Soft delete para auditoría.';

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'profiles_empleado_institucion_id_fkey'
  ) THEN
    ALTER TABLE public.profiles
      ADD CONSTRAINT profiles_empleado_institucion_id_fkey
      FOREIGN KEY (empleado_institucion_id)
      REFERENCES public.profiles(id)
      ON DELETE SET NULL;
  END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_profiles_empleado_institucion_id
  ON public.profiles USING btree (empleado_institucion_id)
  WHERE (empleado_institucion_id IS NOT NULL);


-- -----------------------------------------------------------------------------
-- 4. HABILITAR PROMOCIONES/BENEFICIOS PARA INSTITUCIONES EN public.promociones
-- -----------------------------------------------------------------------------
-- Actualmente promociones.comercio_id referencia comercios(id), pero todo
-- comercios.id es también un profiles.id. Cambiar el FK a profiles(id) mantiene
-- 100% de integridad para comercios existentes y habilita a instituciones.
ALTER TABLE public.promociones
  DROP CONSTRAINT IF EXISTS promociones_comercio_id_fkey;

ALTER TABLE public.promociones
  ADD CONSTRAINT promociones_comercio_id_fkey
  FOREIGN KEY (comercio_id)
  REFERENCES public.profiles(id)
  ON DELETE CASCADE;

-- Actualizar política RLS para que tanto COMERCIO como INSTITUCION aprobados gestionen sus promos
-- Se compara como ::text para permitir ejecutar ALTER TYPE y CREATE POLICY en un mismo envío en Supabase SQL Editor sin error 55P04.
DROP POLICY IF EXISTS "Comercios aprobados gestionan sus propias promos" ON public.promociones;
CREATE POLICY "Comercios aprobados gestionan sus propias promos"
  ON public.promociones
  FOR ALL
  TO public
  USING (
    ((SELECT auth.uid() AS uid) = comercio_id)
    AND EXISTS (
      SELECT 1
      FROM public.profiles
      WHERE profiles.id = (SELECT auth.uid() AS uid)
        AND profiles.rol::text IN ('COMERCIO', 'INSTITUCION')
        AND profiles.estado = 'APROBADO'::public.user_status
    )
  );


-- -----------------------------------------------------------------------------
-- 5. SEGURIDAD RLS PARA public.instituciones
-- -----------------------------------------------------------------------------
ALTER TABLE public.instituciones ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Public read active instituciones" ON public.instituciones;
CREATE POLICY "Public read active instituciones"
  ON public.instituciones
  FOR SELECT
  TO public
  USING (estado = 'ACTIVO'::text);

DROP POLICY IF EXISTS "Institucion manages own record" ON public.instituciones;
CREATE POLICY "Institucion manages own record"
  ON public.instituciones
  FOR ALL
  TO authenticated
  USING ((SELECT auth.uid() AS uid) = id)
  WITH CHECK ((SELECT auth.uid() AS uid) = id);

DROP POLICY IF EXISTS "Admins manage instituciones" ON public.instituciones;
CREATE POLICY "Admins manage instituciones"
  ON public.instituciones
  FOR ALL
  TO public
  USING (public.is_admin_or_superadmin())
  WITH CHECK (public.is_admin_or_superadmin());


-- -----------------------------------------------------------------------------
-- 6. ARANCEL CONFIGURABLE EN public.configuracion_cuotas
-- -----------------------------------------------------------------------------
-- Valor inicial editable desde Panel Admin -> Gestión de Cuotas / Aranceles.
-- La Institución en sí misma no tiene cuota mensual obligatoria ($0); sus hasta
-- 6 socios-empleados abonan la tarifa configurable 'EMPLEADO INSTITUCION'.
INSERT INTO public.configuracion_cuotas (rol, monto)
SELECT 'EMPLEADO INSTITUCION', 8000
WHERE NOT EXISTS (
  SELECT 1 FROM public.configuracion_cuotas WHERE UPPER(rol) = 'EMPLEADO INSTITUCION'
);


-- -----------------------------------------------------------------------------
-- 7. VERIFICACIÓN RÁPIDA (Debe retornar filas confirmando la migración)
-- -----------------------------------------------------------------------------
SELECT enumlabel AS roles_disponibles
FROM pg_enum
WHERE enumtypid = 'public.user_role'::regtype
ORDER BY enumsortorder;

SELECT column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name = 'instituciones'
ORDER BY ordinal_position;

SELECT rol, monto
FROM public.configuracion_cuotas
ORDER BY rol;
