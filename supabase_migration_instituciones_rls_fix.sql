-- =============================================================================
-- MIGRACIÓN SQL DE SEGURIDAD (RLS): RESTRICCIÓN DE ALTA EN public.instituciones
-- =============================================================================
-- Finalidad:
--   Reemplazar la política "Institucion manages own record" (que estaba como
--   FOR ALL TO authenticated) por políticas granulares de solo SELECT y UPDATE
--   verificando que el usuario ya posea rol = 'INSTITUCION'.
--
--   De este modo, incluso si un usuario autenticado común (SOCIO/COMERCIO)
--   intentara llamar directamente a la API REST de Supabase, NO podrá insertar
--   ni eliminar registros en public.instituciones. Solo los administradores
--   autorizados (is_admin_or_superadmin()) y el backend con service_role
--   pueden dar de alta nuevas Instituciones.
--
-- Seguridad:
--   - 100% no destructivo (no borra ni modifica datos existentes).
--   - 100% idempotente (puede ejecutarse más de una vez sin errores).
--   - Mantiene intacto el acceso de lectura/edición de las Instituciones
--     existentes sobre su propio registro.
-- =============================================================================

DROP POLICY IF EXISTS "Institucion manages own record" ON public.instituciones;
DROP POLICY IF EXISTS "Institucion reads own record" ON public.instituciones;
DROP POLICY IF EXISTS "Institucion updates own record" ON public.instituciones;

CREATE POLICY "Institucion reads own record"
  ON public.instituciones
  FOR SELECT
  TO authenticated
  USING (
    (SELECT auth.uid() AS uid) = id
    AND EXISTS (
      SELECT 1
      FROM public.profiles
      WHERE profiles.id = (SELECT auth.uid() AS uid)
        AND profiles.rol::text = 'INSTITUCION'
    )
  );

CREATE POLICY "Institucion updates own record"
  ON public.instituciones
  FOR UPDATE
  TO authenticated
  USING (
    (SELECT auth.uid() AS uid) = id
    AND EXISTS (
      SELECT 1
      FROM public.profiles
      WHERE profiles.id = (SELECT auth.uid() AS uid)
        AND profiles.rol::text = 'INSTITUCION'
    )
  )
  WITH CHECK (
    (SELECT auth.uid() AS uid) = id
    AND EXISTS (
      SELECT 1
      FROM public.profiles
      WHERE profiles.id = (SELECT auth.uid() AS uid)
        AND profiles.rol::text = 'INSTITUCION'
    )
  );

-- Verificación rápida de las políticas vigentes en public.instituciones
SELECT policyname, cmd, roles
FROM pg_policies
WHERE schemaname = 'public'
  AND tablename = 'instituciones'
ORDER BY policyname;
