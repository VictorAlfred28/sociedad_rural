-- ============================================================================
-- MIGRACIÓN OLA 1: BLINDAJE DE SEGURIDAD (RLS, RPC, PROFILES Y STORAGE)
-- Fecha: 2026-12-04
-- Garantía: 100% compatible con Backend FastAPI (service_role) y Frontend actual.
--           Los buckets mantienen public = true para no romper URLs existentes.
-- ============================================================================

-- 1. Endurecer public.purge_auditoria_logs(integer)
--    - Fija search_path inmutable
--    - Verifica internamente que solo service_role o postgres puedan ejecutarla
--    - Revoca EXECUTE de PUBLIC, anon y authenticated
CREATE OR REPLACE FUNCTION public.purge_auditoria_logs(dias_corte integer)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    eliminados integer;
    v_role text := COALESCE(current_setting('role', true), '');
    v_jwt_role text := COALESCE(current_setting('request.jwt.claim.role', true), '');
BEGIN
    IF v_role NOT IN ('service_role', 'postgres', 'supabase_admin')
       AND v_jwt_role <> 'service_role' THEN
        RAISE EXCEPTION 'Operación restringida exclusivamente a service_role.'
            USING ERRCODE = '42501';
    END IF;

    IF dias_corte IS NULL OR dias_corte < 30 THEN
        RAISE EXCEPTION 'dias_corte debe ser un entero mayor o igual a 30.'
            USING ERRCODE = '22023';
    END IF;

    ALTER TABLE public.auditoria_logs DISABLE TRIGGER trg_prevent_auditoria_delete;

    BEGIN
        WITH deleted AS (
            DELETE FROM public.auditoria_logs
            WHERE fecha < (now() - (dias_corte || ' days')::interval)
            RETURNING id
        )
        SELECT count(*) INTO eliminados FROM deleted;
    EXCEPTION WHEN OTHERS THEN
        ALTER TABLE public.auditoria_logs ENABLE TRIGGER trg_prevent_auditoria_delete;
        RAISE;
    END;

    ALTER TABLE public.auditoria_logs ENABLE TRIGGER trg_prevent_auditoria_delete;

    RETURN eliminados;
END;
$function$;

REVOKE ALL ON FUNCTION public.purge_auditoria_logs(integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.purge_auditoria_logs(integer) TO service_role;

-- 2. Revocar EXECUTE público en funciones trigger de protección de Admin Raíz
REVOKE ALL ON FUNCTION public.fn_protect_root_admin_profile() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_protect_root_admin_roles() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_block_root_admin_billing() FROM PUBLIC, anon, authenticated;

-- 3. Cerrar políticas RLS abiertas al público o demasiado permisivas
-- 3a. auditoria_logs: eliminar lectura e inserción abiertas a public
DROP POLICY IF EXISTS "Solo lectura auditoria" ON public.auditoria_logs;
DROP POLICY IF EXISTS "Auditoria inalterable" ON public.auditoria_logs;

-- 3b. cron_execution_history: cerrar lectura para socios autenticados comunes
DROP POLICY IF EXISTS "Enable read access for authenticated users" ON public.cron_execution_history;

-- 3c. user_roles: eliminar enumeración global de administradores por socios
DROP POLICY IF EXISTS "Anyone can read user roles" ON public.user_roles;
DROP POLICY IF EXISTS "Auth users can view user_roles" ON public.user_roles;
DROP POLICY IF EXISTS "Users can view own user_roles" ON public.user_roles;
CREATE POLICY "Users can view own user_roles"
    ON public.user_roles
    FOR SELECT
    TO authenticated
    USING (user_id = (SELECT auth.uid()) OR public.is_admin_or_superadmin());

-- 3d. eventos_sociales: eliminar lectura abierta de borradores / no aprobados
DROP POLICY IF EXISTS "Public read eventos_sociales" ON public.eventos_sociales;
DROP POLICY IF EXISTS "Permitir lectura de todos los eventos para admins" ON public.eventos_sociales;

-- 4. Impedir auto-escalada de privilegios en public.profiles vía PostgREST
CREATE OR REPLACE FUNCTION public.fn_protect_profiles_privileged_columns()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    v_role text := COALESCE(current_setting('role', true), '');
    v_jwt_role text := COALESCE(current_setting('request.jwt.claim.role', true), '');
BEGIN
    IF v_role IN ('service_role', 'postgres', 'supabase_admin')
       OR v_jwt_role = 'service_role' THEN
        RETURN NEW;
    END IF;

    IF NEW.rol IS DISTINCT FROM OLD.rol
       OR NEW.estado IS DISTINCT FROM OLD.estado
       OR NEW.estado_aprobacion IS DISTINCT FROM OLD.estado_aprobacion
       OR NEW.estado_financiero IS DISTINCT FROM OLD.estado_financiero
       OR NEW.inscripcion_pagada IS DISTINCT FROM OLD.inscripcion_pagada
       OR NEW.fecha_pago_inscripcion IS DISTINCT FROM OLD.fecha_pago_inscripcion
       OR NEW.gracia_extendida_hasta IS DISTINCT FROM OLD.gracia_extendida_hasta
       OR NEW.numero_socio IS DISTINCT FROM OLD.numero_socio
       OR NEW.titular_id IS DISTINCT FROM OLD.titular_id
       OR NEW.user_type IS DISTINCT FROM OLD.user_type
       OR NEW.tipo_socio IS DISTINCT FROM OLD.tipo_socio
       OR NEW.membership_type IS DISTINCT FROM OLD.membership_type
       OR NEW.es_profesional IS DISTINCT FROM OLD.es_profesional
       OR NEW.es_empleado_comercial IS DISTINCT FROM OLD.es_empleado_comercial
       OR NEW.empleado_comercio_id IS DISTINCT FROM OLD.empleado_comercio_id
       OR NEW.activo_empleado IS DISTINCT FROM OLD.activo_empleado
       OR NEW.es_empleado_institucion IS DISTINCT FROM OLD.es_empleado_institucion
       OR NEW.empleado_institucion_id IS DISTINCT FROM OLD.empleado_institucion_id
       OR NEW.activo_empleado_institucion IS DISTINCT FROM OLD.activo_empleado_institucion
       OR NEW.email_verificado IS DISTINCT FROM OLD.email_verificado
       OR NEW.es_admin_raiz IS DISTINCT FROM OLD.es_admin_raiz THEN
        RAISE EXCEPTION 'No está permitido modificar columnas privilegiadas del perfil desde el cliente.'
            USING ERRCODE = '42501';
    END IF;

    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.fn_protect_profiles_privileged_columns() FROM PUBLIC, anon, authenticated;

DROP TRIGGER IF EXISTS trg_protect_profiles_privileged_columns ON public.profiles;
CREATE TRIGGER trg_protect_profiles_privileged_columns
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW
    EXECUTE FUNCTION public.fn_protect_profiles_privileged_columns();

-- 5. Cerrar políticas abiertas de escritura/borrado en storage.objects
--    (El backend sube/elimina exclusivamente con service_role; se preserva SELECT público.)
DROP POLICY IF EXISTS "Public Upload" ON storage.objects;
DROP POLICY IF EXISTS "Auth Upload" ON storage.objects;
DROP POLICY IF EXISTS "Service role sube imagenes-eventos" ON storage.objects;
DROP POLICY IF EXISTS "Authenticated Delete Access" ON storage.objects;
DROP POLICY IF EXISTS "Authenticated Update Access" ON storage.objects;
DROP POLICY IF EXISTS "Authenticated Upload Access" ON storage.objects;
DROP POLICY IF EXISTS "Authenticated Delete business-logos" ON storage.objects;
DROP POLICY IF EXISTS "Authenticated Update business-logos" ON storage.objects;
DROP POLICY IF EXISTS "Authenticated Upload business-logos" ON storage.objects;

-- 6. Fijar límites de tamaño (10 MB) y MIME permitidos en storage.buckets
--    (Mantiene public = true en Ola 1 para no afectar enlaces ya emitidos.)
UPDATE storage.buckets
SET
    file_size_limit = 10485760,
    allowed_mime_types = ARRAY['application/pdf']
WHERE id = 'recibos';

UPDATE storage.buckets
SET
    file_size_limit = 10485760,
    allowed_mime_types = ARRAY[
        'image/jpeg', 'image/jpg', 'image/png', 'image/webp',
        'image/heic', 'image/heif', 'application/pdf'
    ]
WHERE id IN ('comprobantes-pagos', 'constancias-estudiantes', 'certificados');

UPDATE storage.buckets
SET
    file_size_limit = 10485760,
    allowed_mime_types = ARRAY[
        'image/jpeg', 'image/jpg', 'image/png', 'image/webp',
        'image/gif', 'image/heic', 'image/heif'
    ]
WHERE id IN ('business-logos', 'comercios', 'perfiles', 'chat-images');
