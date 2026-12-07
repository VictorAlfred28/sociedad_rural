-- =============================================================================
-- MIGRACIÓN: CORREGIR HERENCIA DE ROL EN FAMILIARES Y TRIGGER DE PROTECCIÓN
-- Fecha: 2026-12-07
-- Descripción:
--   1. Permite que fn_protect_profiles_privileged_columns reconozca current_user
--      ('postgres'/'service_role'/'supabase_admin') manteniendo bloqueado al cliente.
--   2. Corrige familiares (user_type = 'FAMILIAR') que heredaron rol = 'ADMIN'
--      de un titular administrador, pasándolos a rol = 'SOCIO'.
-- =============================================================================

CREATE OR REPLACE FUNCTION public.fn_protect_profiles_privileged_columns()
RETURNS trigger
LANGUAGE plpgsql
SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
    v_role text := COALESCE(current_setting('role', true), '');
    v_jwt_role text := COALESCE(current_setting('request.jwt.claim.role', true), '');
    v_user text := current_user;
BEGIN
    IF v_user IN ('service_role', 'postgres', 'supabase_admin')
       OR v_role IN ('service_role', 'postgres', 'supabase_admin')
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
$function$;

UPDATE public.profiles
SET rol = 'SOCIO'
WHERE user_type = 'FAMILIAR'
  AND rol = 'ADMIN'
  AND COALESCE(es_admin_raiz, FALSE) = FALSE;
