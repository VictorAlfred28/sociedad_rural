-- =============================================================================
-- Migración: Protección permanente del Administrador Raíz y anulación auditada
--            de cuota histórica errónea
-- Fecha: 2026-12-03
-- UUID Administrador Raíz: 467290c0-3061-4bab-930b-791236a824f1
-- =============================================================================

-- 1. Ampliar CHECK de pagos_cuotas para soportar anulación lógica auditada ('ANULADO')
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
        'VENCIDO'::text,
        'ANULADO'::text
      ]
    )
  );

-- 2. Agregar columna es_admin_raiz con unicidad garantizada por PostgreSQL
ALTER TABLE public.profiles
  ADD COLUMN IF NOT EXISTS es_admin_raiz BOOLEAN NOT NULL DEFAULT FALSE;

CREATE UNIQUE INDEX IF NOT EXISTS uq_profiles_single_root_admin
  ON public.profiles (es_admin_raiz)
  WHERE es_admin_raiz = TRUE;

-- 3. Anulación lógica auditada de la cuota histórica errónea (2026-05-10)
--    Sin borrado físico; se conserva trazabilidad financiera completa.
UPDATE public.pagos_cuotas
   SET estado_pago = 'ANULADO'
 WHERE id = '66d91794-8f2b-44b5-bbaa-e9da40fdeb60'
   AND socio_id = '467290c0-3061-4bab-930b-791236a824f1'
   AND estado_pago <> 'ANULADO';

INSERT INTO public.auditoria_logs (
  usuario_id,
  email_usuario,
  rol_usuario,
  accion,
  tabla_afectada,
  registro_id,
  datos_anteriores,
  datos_nuevos,
  modulo
)
SELECT
  '467290c0-3061-4bab-930b-791236a824f1'::uuid,
  'sistema_migracion',
  'SYSTEM',
  'ANULAR_CUOTA_ADMIN_RAIZ',
  'pagos_cuotas',
  '66d91794-8f2b-44b5-bbaa-e9da40fdeb60',
  jsonb_build_object(
    'estado_pago', 'VENCIDO',
    'fecha_vencimiento', '2026-05-10',
    'monto', 5000
  ),
  jsonb_build_object(
    'estado_pago', 'ANULADO',
    'motivo', 'Cuota generada erróneamente por ejecución manual de detectar_mora (03/05/2026) sobre cuenta Administrador Raíz'
  ),
  'Seguridad / Administrador Raíz'
WHERE EXISTS (
  SELECT 1
    FROM public.pagos_cuotas
   WHERE id = '66d91794-8f2b-44b5-bbaa-e9da40fdeb60'
     AND estado_pago = 'ANULADO'
);

-- 4. Restaurar perfil del Administrador Raíz y marcar es_admin_raiz = TRUE
--    (antes de crear los triggers de inmutabilidad)
UPDATE public.profiles
   SET estado = 'APROBADO',
       rol = 'ADMIN',
       motivo = NULL,
       estado_financiero = NULL,
       es_admin_raiz = TRUE
 WHERE id = '467290c0-3061-4bab-930b-791236a824f1';

-- Garantizar que conserva rol SUPERADMIN en user_roles sin borrar otros registros
INSERT INTO public.user_roles (user_id, role_id)
SELECT
  '467290c0-3061-4bab-930b-791236a824f1'::uuid,
  r.id
FROM public.roles r
WHERE r.nombre = 'SUPERADMIN'
  AND NOT EXISTS (
    SELECT 1
      FROM public.user_roles ur
     WHERE ur.user_id = '467290c0-3061-4bab-930b-791236a824f1'::uuid
       AND ur.role_id = r.id
  );

INSERT INTO public.auditoria_logs (
  usuario_id,
  email_usuario,
  rol_usuario,
  accion,
  tabla_afectada,
  registro_id,
  datos_anteriores,
  datos_nuevos,
  modulo
)
VALUES (
  '467290c0-3061-4bab-930b-791236a824f1'::uuid,
  'sistema_migracion',
  'SYSTEM',
  'RESTAURAR_Y_PROTEGER_ADMIN_RAIZ',
  'profiles',
  '467290c0-3061-4bab-930b-791236a824f1',
  jsonb_build_object(
    'estado', 'SUSPENDIDO',
    'estado_financiero', 'VENCIDO',
    'es_admin_raiz', false
  ),
  jsonb_build_object(
    'estado', 'APROBADO',
    'rol', 'ADMIN',
    'motivo', NULL,
    'estado_financiero', NULL,
    'es_admin_raiz', true
  ),
  'Seguridad / Administrador Raíz'
);

-- 5. Actualizar función auxiliar is_admin_or_superadmin() para reconocer también es_admin_raiz
CREATE OR REPLACE FUNCTION public.is_admin_or_superadmin()
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  RETURN EXISTS (
    SELECT 1
      FROM public.profiles
     WHERE id = auth.uid()
       AND (rol = 'ADMIN' OR es_admin_raiz = TRUE)
  ) OR EXISTS (
    SELECT 1
      FROM public.user_roles ur
      JOIN public.roles r ON r.id = ur.role_id
     WHERE ur.user_id = auth.uid()
       AND r.nombre IN ('ADMINISTRADOR', 'SUPERADMIN')
  );
END;
$function$;

-- 6. Trigger 1: Protección inmutable del perfil Administrador Raíz
--    Permite procedimiento extraordinario SOLO con SET LOCAL app.root_admin_override = 'AUTHORIZED_MIGRATION'
--    en transacción directa de PostgreSQL, dejando siempre registro de auditoría.
CREATE OR REPLACE FUNCTION public.fn_protect_root_admin_profile()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  v_override boolean := (COALESCE(current_setting('app.root_admin_override', true), '') = 'AUTHORIZED_MIGRATION');
BEGIN
  -- Impedir asignar es_admin_raiz = TRUE en INSERT por procesos ordinarios
  IF TG_OP = 'INSERT' THEN
    IF COALESCE(NEW.es_admin_raiz, FALSE) = TRUE AND NOT v_override THEN
      RAISE EXCEPTION 'Operación denegada: no se puede asignar es_admin_raiz mediante procesos ordinarios.'
        USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
  END IF;

  -- Impedir borrado físico del Administrador Raíz
  IF TG_OP = 'DELETE' THEN
    IF OLD.es_admin_raiz = TRUE THEN
      IF NOT v_override THEN
        RAISE EXCEPTION 'Operación denegada: el Administrador Raíz no puede ser eliminado.'
          USING ERRCODE = '42501';
      END IF;
      INSERT INTO public.auditoria_logs (
        usuario_id, email_usuario, rol_usuario, accion, tabla_afectada,
        registro_id, datos_anteriores, datos_nuevos, modulo
      ) VALUES (
        OLD.id, 'break_glass_dba', 'SYSTEM', 'ROOT_ADMIN_BREAK_GLASS_DELETE',
        'profiles', OLD.id::text,
        jsonb_build_object('email', OLD.email, 'rol', OLD.rol, 'estado', OLD.estado, 'es_admin_raiz', OLD.es_admin_raiz),
        NULL, 'Seguridad / Break-Glass'
      );
    END IF;
    RETURN OLD;
  END IF;

  -- TG_OP = 'UPDATE'
  -- A. Bloquear cualquier alteración del flag es_admin_raiz sin override extraordinario
  IF NEW.es_admin_raiz IS DISTINCT FROM OLD.es_admin_raiz THEN
    IF NOT v_override THEN
      RAISE EXCEPTION 'Operación denegada: el atributo es_admin_raiz solo puede modificarse mediante procedimiento extraordinario auditado.'
        USING ERRCODE = '42501';
    END IF;
    INSERT INTO public.auditoria_logs (
      usuario_id, email_usuario, rol_usuario, accion, tabla_afectada,
      registro_id, datos_anteriores, datos_nuevos, modulo
    ) VALUES (
      OLD.id, 'break_glass_dba', 'SYSTEM', 'ROOT_ADMIN_BREAK_GLASS_FLAG_CHANGE',
      'profiles', OLD.id::text,
      jsonb_build_object('es_admin_raiz', OLD.es_admin_raiz, 'rol', OLD.rol, 'estado', OLD.estado),
      jsonb_build_object('es_admin_raiz', NEW.es_admin_raiz, 'rol', NEW.rol, 'estado', NEW.estado),
      'Seguridad / Break-Glass'
    );
  END IF;

  -- B. Si el registro es Administrador Raíz, impedir suspensión/restricción/degradación de rol
  IF OLD.es_admin_raiz = TRUE AND NOT v_override THEN
    IF NEW.estado IS DISTINCT FROM 'APROBADO' THEN
      RAISE EXCEPTION 'Operación denegada: el Administrador Raíz no puede ser suspendido, restringido ni rechazado (estado intentado: %).', NEW.estado
        USING ERRCODE = '42501';
    END IF;

    IF NEW.rol IS DISTINCT FROM 'ADMIN' THEN
      RAISE EXCEPTION 'Operación denegada: el Administrador Raíz no puede ser degradado de su rol ADMIN (rol intentado: %).', NEW.rol
        USING ERRCODE = '42501';
    END IF;
  END IF;

  RETURN NEW;
END;
$function$;

DROP TRIGGER IF EXISTS trg_protect_root_admin_profile ON public.profiles;
CREATE TRIGGER trg_protect_root_admin_profile
  BEFORE INSERT OR UPDATE OR DELETE ON public.profiles
  FOR EACH ROW
  EXECUTE FUNCTION public.fn_protect_root_admin_profile();

-- 7. Trigger 2: Protección del rol SUPERADMIN en user_roles para el Administrador Raíz
CREATE OR REPLACE FUNCTION public.fn_protect_root_admin_roles()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  v_override boolean := (COALESCE(current_setting('app.root_admin_override', true), '') = 'AUTHORIZED_MIGRATION');
  v_is_root boolean := FALSE;
  v_role_name text := NULL;
BEGIN
  SELECT COALESCE(p.es_admin_raiz, FALSE)
    INTO v_is_root
    FROM public.profiles p
   WHERE p.id = OLD.user_id;

  IF NOT v_is_root THEN
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
  END IF;

  SELECT r.nombre INTO v_role_name FROM public.roles r WHERE r.id = OLD.role_id;

  IF v_role_name = 'SUPERADMIN' THEN
    IF TG_OP = 'DELETE' OR (TG_OP = 'UPDATE' AND (NEW.role_id IS DISTINCT FROM OLD.role_id OR NEW.user_id IS DISTINCT FROM OLD.user_id)) THEN
      IF NOT v_override THEN
        RAISE EXCEPTION 'Operación denegada: no se puede revocar ni alterar el rol SUPERADMIN del Administrador Raíz.'
          USING ERRCODE = '42501';
      END IF;
      INSERT INTO public.auditoria_logs (
        usuario_id, email_usuario, rol_usuario, accion, tabla_afectada,
        registro_id, datos_anteriores, datos_nuevos, modulo
      ) VALUES (
        OLD.user_id, 'break_glass_dba', 'SYSTEM', 'ROOT_ADMIN_BREAK_GLASS_ROLE_CHANGE',
        'user_roles', OLD.user_id::text,
        jsonb_build_object('role_id', OLD.role_id, 'role_name', v_role_name),
        CASE WHEN TG_OP = 'DELETE' THEN NULL ELSE jsonb_build_object('role_id', NEW.role_id) END,
        'Seguridad / Break-Glass'
      );
    END IF;
  END IF;

  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END;
$function$;

DROP TRIGGER IF EXISTS trg_protect_root_admin_roles ON public.user_roles;
CREATE TRIGGER trg_protect_root_admin_roles
  BEFORE UPDATE OR DELETE ON public.user_roles
  FOR EACH ROW
  EXECUTE FUNCTION public.fn_protect_root_admin_roles();

-- 8. Trigger 3: Bloqueo de generación de cuotas/deudas sobre el Administrador Raíz
CREATE OR REPLACE FUNCTION public.fn_block_root_admin_billing()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  v_override boolean := (COALESCE(current_setting('app.root_admin_override', true), '') = 'AUTHORIZED_MIGRATION');
  v_is_root boolean := FALSE;
BEGIN
  IF v_override THEN
    RETURN NEW;
  END IF;

  SELECT COALESCE(p.es_admin_raiz, FALSE)
    INTO v_is_root
    FROM public.profiles p
   WHERE p.id = NEW.socio_id;

  IF v_is_root THEN
    RAISE EXCEPTION 'Operación denegada: no se pueden generar cuotas ni deudas comerciales al Administrador Raíz.'
      USING ERRCODE = '42501';
  END IF;

  RETURN NEW;
END;
$function$;

DROP TRIGGER IF EXISTS trg_block_root_admin_billing ON public.pagos_cuotas;
CREATE TRIGGER trg_block_root_admin_billing
  BEFORE INSERT ON public.pagos_cuotas
  FOR EACH ROW
  EXECUTE FUNCTION public.fn_block_root_admin_billing();
