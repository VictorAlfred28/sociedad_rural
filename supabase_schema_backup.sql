-- =============================================================================
-- SOCIEDAD RURAL DEL NORTE DE CORRIENTES — ESQUEMA COMPLETO DE BASE DE DATOS
-- =============================================================================
-- Generado desde producción (Supabase PostgreSQL 17 / data_socrural)
-- Fecha: 2026-11-29
--
-- ALCANCE:
--   * SOLO ESTRUCTURA (DDL) — SIN DATOS DE USUARIOS NI REGISTROS DE PRODUCCIÓN.
--   * Incluye: Extensiones, ENUMs, 25 tablas + 5 particiones de auditoría,
--     constraints (PK, UNIQUE, CHECK, FK), índices, 13 funciones, 9 triggers,
--     Row Level Security (RLS), políticas de acceso y 9 buckets de Storage.
--   * Excluye tablas obsoletas/backup temporales (localidades, *_backup_20260507).
--
-- CÓMO USAR EN UN NUEVO PROYECTO DE SUPABASE:
--   1. Creá el nuevo proyecto en Supabase.
--   2. Abrí SQL Editor -> New query.
--   3. Pegá y ejecutá este script completo (es idempotente).
--   4. Luego cargá las tablas de referencia iniciales si corresponde
--      (roles, municipios, configuracion_cuotas) y tu usuario admin inicial.
-- =============================================================================

-- =============================================================================
-- 1. EXTENSIONES
-- =============================================================================
CREATE EXTENSION IF NOT EXISTS "uuid-ossp" WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS "pgcrypto" WITH SCHEMA extensions;

SET search_path TO public, extensions;

-- =============================================================================
-- 2. TIPOS PERSONALIZADOS (ENUMS)
-- =============================================================================
DO $$ BEGIN
  CREATE TYPE public.approval_status AS ENUM ('PENDIENTE', 'APROBADO', 'RECHAZADO', 'SUSPENDIDO');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
  CREATE TYPE public.evento_estado AS ENUM ('borrador', 'publicado', 'cancelado', 'finalizado');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
  CREATE TYPE public.family_relationship AS ENUM ('CONYUGE', 'HIJO', 'OTRO');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
  CREATE TYPE public.user_role AS ENUM ('ADMIN', 'SOCIO', 'COMERCIO', 'CAMARA');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
  CREATE TYPE public.user_status AS ENUM ('PENDIENTE', 'APROBADO', 'RECHAZADO', 'SUSPENDIDO', 'RESTRINGIDO');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

-- =============================================================================
-- 3. TABLAS Y PARTICIONES
-- =============================================================================
CREATE TABLE IF NOT EXISTS public.activity_log (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  socio_id uuid,
  tipo_evento character varying(100) NOT NULL,
  descripcion text,
  usuario_id uuid,
  fecha timestamp with time zone DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.auditoria_logs (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  usuario_id uuid,
  email_usuario character varying(255),
  rol_usuario character varying(50),
  accion character varying(50) NOT NULL,
  tabla_afectada character varying(100) NOT NULL,
  registro_id character varying(255),
  datos_anteriores jsonb,
  datos_nuevos jsonb,
  modulo character varying(100),
  ip_address text,
  user_agent text,
  fecha timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
) PARTITION BY RANGE (fecha);

-- Particiones anuales de auditoria_logs (agregar años futuros según necesidad)
CREATE TABLE IF NOT EXISTS public.auditoria_logs_2024 PARTITION OF public.auditoria_logs FOR VALUES FROM ('2024-01-01 00:00:00+00') TO ('2025-01-01 00:00:00+00');
CREATE TABLE IF NOT EXISTS public.auditoria_logs_2025 PARTITION OF public.auditoria_logs FOR VALUES FROM ('2025-01-01 00:00:00+00') TO ('2026-01-01 00:00:00+00');
CREATE TABLE IF NOT EXISTS public.auditoria_logs_2026 PARTITION OF public.auditoria_logs FOR VALUES FROM ('2026-01-01 00:00:00+00') TO ('2027-01-01 00:00:00+00');
CREATE TABLE IF NOT EXISTS public.auditoria_logs_2027 PARTITION OF public.auditoria_logs FOR VALUES FROM ('2027-01-01 00:00:00+00') TO ('2028-01-01 00:00:00+00');
CREATE TABLE IF NOT EXISTS public.auditoria_logs_2028 PARTITION OF public.auditoria_logs FOR VALUES FROM ('2028-01-01 00:00:00+00') TO ('2029-01-01 00:00:00+00');

CREATE TABLE IF NOT EXISTS public.chat_history (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  user_id uuid,
  role text,
  content text NOT NULL,
  metadata jsonb,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now())
);

CREATE TABLE IF NOT EXISTS public.comercio_solicitudes (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  user_id uuid NOT NULL,
  nombre text NOT NULL,
  rubro text NOT NULL,
  direccion text NOT NULL,
  telefono text,
  email text,
  descripcion text,
  logo_url text,
  instagram_url text,
  facebook_url text,
  estado text DEFAULT 'PENDIENTE'::text,
  created_at timestamp with time zone DEFAULT now(),
  updated_at timestamp with time zone DEFAULT now(),
  organizacion_id uuid
);

CREATE TABLE IF NOT EXISTS public.comercios (
  id uuid NOT NULL,
  nombre_comercio text NOT NULL,
  cuit text NOT NULL,
  rubro text,
  direccion text,
  municipio text,
  responsable_dni text,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  user_id uuid,
  estado text DEFAULT 'ACTIVO'::text,
  logo_url text,
  instagram_url text,
  facebook_url text,
  telefono text,
  email text,
  descripcion text,
  organizacion_id uuid,
  barrio text
);
COMMENT ON COLUMN public.comercios.barrio IS 'Barrio o localidad del comercio dentro del municipio.';

CREATE TABLE IF NOT EXISTS public.configuracion_cuotas (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  rol text NOT NULL,
  monto numeric DEFAULT 0 NOT NULL,
  ultima_actualizacion timestamp with time zone DEFAULT now(),
  descuento_empleado_pct numeric(5,2) DEFAULT NULL::numeric
);
COMMENT ON COLUMN public.configuracion_cuotas.descuento_empleado_pct IS '[DEPRECATED 2026-05-18] Ya no se usa para calcular la cuota de empleado comercial. El monto es ahora un valor directo configurable desde panel admin, igual que SOCIO, PROFESIONAL, ESTUDIANTE. Preservada para auditoría histórica. No eliminar hasta 2026-08-18.';

CREATE TABLE IF NOT EXISTS public.cron_execution_history (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  cron_name text NOT NULL,
  started_at timestamp with time zone DEFAULT now(),
  finished_at timestamp with time zone,
  status text NOT NULL,
  duration double precision,
  source text NOT NULL,
  duplicated_detected boolean DEFAULT false,
  errors text,
  created_at timestamp with time zone DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.empleados_comercios (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  perfil_id uuid NOT NULL,
  comercio_id uuid NOT NULL,
  activo boolean DEFAULT true,
  fecha_ingreso date DEFAULT CURRENT_DATE,
  created_at timestamp with time zone DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.eventos_sociales (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  external_id text NOT NULL,
  titulo text NOT NULL,
  descripcion_limpia text,
  lugar text DEFAULT 'A definir'::text,
  fecha_evento date,
  hora_evento time without time zone,
  imagen_url text,
  metadata jsonb,
  status text DEFAULT 'borrador'::text,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  updated_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  fuente text DEFAULT 'sociedad_rural'::text NOT NULL,
  municipio_id uuid,
  descripcion text,
  fecha date,
  hora time without time zone,
  municipio text,
  tipo text,
  link_instagram text,
  link_facebook text,
  link_whatsapp text,
  link_externo text,
  estado text DEFAULT 'borrador'::text,
  destacado boolean DEFAULT false,
  publico boolean DEFAULT true,
  slug text,
  tipo_origen text
);
COMMENT ON COLUMN public.eventos_sociales.descripcion_limpia IS '[DEPRECATED] Usar columna descripcion. Sin datos en producción. Pendiente DROP en Fase 3.';
COMMENT ON COLUMN public.eventos_sociales.fecha_evento IS '[DEPRECATED] Usar columna fecha. Datos reales están en fecha (2/2 registros). fecha_evento está vacío (0/2). Pendiente DROP en Fase 3.';
COMMENT ON COLUMN public.eventos_sociales.hora_evento IS '[DEPRECATED] Usar columna hora. Datos reales en hora, hora_evento vacío. Pendiente DROP en Fase 3.';
COMMENT ON COLUMN public.eventos_sociales.status IS '[DEPRECATED] Usar columna estado. Misma semántica (default borrador). Pendiente DROP en Fase 3.';

CREATE TABLE IF NOT EXISTS public.familiares (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  titular_id uuid NOT NULL,
  nombre_apellido text NOT NULL,
  dni text NOT NULL,
  parentesco public.family_relationship NOT NULL,
  fecha_nacimiento date,
  created_at timestamp with time zone DEFAULT now(),
  updated_at timestamp with time zone DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.favoritos (
  id uuid DEFAULT uuid_generate_v4() NOT NULL,
  usuario_id uuid,
  promocion_id uuid,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now())
);

CREATE TABLE IF NOT EXISTS public.municipios (
  id uuid DEFAULT uuid_generate_v4() NOT NULL,
  nombre text NOT NULL,
  provincia text NOT NULL,
  descripcion text,
  imagen_principal text,
  activo boolean DEFAULT true,
  latitud double precision,
  longitud double precision,
  fecha_creacion timestamp with time zone DEFAULT timezone('utc'::text, now()),
  fecha_actualizacion timestamp with time zone DEFAULT timezone('utc'::text, now()),
  instagram_handle text,
  instagram_user_id text
);
COMMENT ON TABLE public.municipios IS 'FUENTE OFICIAL de localidades del sistema. Provincia Corrientes: Capital, El Sombrero, Itatí, Paso de la Patria, San Cosme, Santa Ana, Ramada Paso, Riachuelo. FK activa desde eventos_sociales.municipio_id. API: GET /api/municipios.';
COMMENT ON COLUMN public.municipios.latitud IS 'Coordenadas geográficas (opcional para futuro SIG)';
COMMENT ON COLUMN public.municipios.longitud IS 'Coordenadas geográficas (opcional para futuro SIG)';

CREATE TABLE IF NOT EXISTS public.notificaciones (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  usuario_id uuid,
  tipo character varying(50),
  mensaje text,
  estado_envio character varying(50) DEFAULT 'PENDIENTE'::character varying,
  fecha timestamp with time zone DEFAULT now(),
  titulo character varying,
  leido boolean DEFAULT false,
  link_url text,
  metadata jsonb,
  is_admin_destined boolean DEFAULT false,
  estado character varying(50) DEFAULT 'PENDIENTE'::character varying,
  resolved_at timestamp with time zone,
  evento_id uuid,
  archivado_at timestamp with time zone,
  deleted_at timestamp with time zone,
  deleted_by uuid,
  admin_resolvio_id uuid,
  origen_soporte text,
  whatsapp_redirected boolean DEFAULT false,
  canal_preferido text,
  dispositivo text,
  version_app text
);

CREATE TABLE IF NOT EXISTS public.pagos_cuotas (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  socio_id uuid,
  monto numeric NOT NULL,
  fecha_vencimiento date NOT NULL,
  estado_pago text DEFAULT 'PENDIENTE'::text,
  created_at timestamp with time zone DEFAULT now(),
  comprobante_url text,
  fecha_envio_comprobante timestamp with time zone,
  fecha_validacion timestamp with time zone,
  admin_validador_id uuid
);

CREATE TABLE IF NOT EXISTS public.payment_reminder_logs (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  user_id uuid NOT NULL,
  canal text NOT NULL,
  resultado text NOT NULL,
  mensaje text,
  motivo_omision text,
  created_at timestamp with time zone DEFAULT now() NOT NULL,
  tipo_reminder text DEFAULT 'MORA_40'::text
);
COMMENT ON TABLE public.payment_reminder_logs IS 'Log de recordatorios de pago enviados. Cooldown de 7 días por canal por usuario. Creado 2026-05-09.';

CREATE TABLE IF NOT EXISTS public.profesionales (
  id uuid NOT NULL,
  matricula text NOT NULL,
  titulo text NOT NULL,
  created_at timestamp with time zone DEFAULT now(),
  updated_at timestamp with time zone DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.profiles (
  id uuid NOT NULL,
  nombre_apellido text NOT NULL,
  dni text,
  email text NOT NULL,
  telefono text,
  rol public.user_role DEFAULT 'SOCIO'::user_role NOT NULL,
  estado public.user_status DEFAULT 'PENDIENTE'::user_status NOT NULL,
  password_changed boolean DEFAULT false,
  municipio text,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  updated_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  es_profesional boolean DEFAULT false,
  rubro text,
  cuit text,
  estado_aprobacion public.approval_status DEFAULT 'PENDIENTE'::approval_status,
  foto_url text,
  titular_id uuid,
  tipo_vinculo character varying(50),
  direccion text,
  motivo text,
  username character varying(255),
  provincia text,
  sonido_notificaciones_habilitado boolean DEFAULT true NOT NULL,
  barrio text,
  numero_socio text,
  es_estudiante boolean DEFAULT false,
  constancia_estudiante_url text,
  membership_type text DEFAULT 'INDIVIDUAL'::text,
  family_members_count integer DEFAULT 1,
  must_change_password boolean DEFAULT false,
  user_type text DEFAULT 'SOCIO'::text,
  email_verificado boolean DEFAULT false,
  email_verificacion_token text,
  email_verificacion_expira timestamp with time zone,
  tipo_socio text,
  estado_financiero text,
  gracia_extendida_hasta timestamp with time zone,
  registration_source text DEFAULT 'public'::text NOT NULL,
  es_empleado_comercial boolean DEFAULT false NOT NULL,
  empleado_comercio_id uuid,
  fecha_vinculacion_comercio timestamp with time zone,
  activo_empleado boolean DEFAULT true NOT NULL
);
COMMENT ON COLUMN public.profiles.password_changed IS '[DEPRECATED] Semántica inversa y redundante. Usar exclusivamente must_change_password. Será eliminada en la FASE 5.';
COMMENT ON COLUMN public.profiles.estado_aprobacion IS '[DEPRECATED] Usar columna estado. Esta columna será eliminada en la FASE 5.';
COMMENT ON COLUMN public.profiles.sonido_notificaciones_habilitado IS 'Preferencia de sonido para notificaciones push del usuario';
COMMENT ON COLUMN public.profiles.barrio IS 'Barrio o localidad secundaria del socio';
COMMENT ON COLUMN public.profiles.user_type IS '[WARNING] Usado para diferenciar Titular (SOCIO) de Dependiente (FAMILIAR). Existe solapamiento semántico con la columna rol. No eliminar hasta refactor de frontend.';
COMMENT ON COLUMN public.profiles.email_verificado IS 'True si el usuario hizo clic en el enlace de verificación de correo.';
COMMENT ON COLUMN public.profiles.email_verificacion_token IS 'Token único URL-safe para verificar el correo. Se invalida al usarse o al reenviar.';
COMMENT ON COLUMN public.profiles.email_verificacion_expira IS 'Expiración del token de verificación (48 hs desde el registro o el último reenvío).';
COMMENT ON COLUMN public.profiles.registration_source IS 'Origen del registro: "public" = alta desde web/app pública (sin descuento profesional temporal), "admin" = alta manual desde panel admin/superadmin (permite arancel profesional).';
COMMENT ON COLUMN public.profiles.es_empleado_comercial IS 'TRUE si el socio es empleado de un comercio adherido (cuota especial con descuento proporcional).';
COMMENT ON COLUMN public.profiles.empleado_comercio_id IS 'UUID del perfil del comercio adherido que dio de alta a este empleado.';
COMMENT ON COLUMN public.profiles.fecha_vinculacion_comercio IS 'Timestamp de cuando el comercio vinculó a este empleado.';
COMMENT ON COLUMN public.profiles.activo_empleado IS 'FALSE = empleado desactivado por el comercio (pierde beneficio de cuota). Soft delete para auditoría.';

CREATE TABLE IF NOT EXISTS public.promociones (
  id uuid DEFAULT uuid_generate_v4() NOT NULL,
  comercio_id uuid NOT NULL,
  titulo text NOT NULL,
  descripcion text,
  fecha_inicio date,
  fecha_fin date,
  activo boolean DEFAULT true,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  tipo text,
  imagen_url text,
  updated_at timestamp with time zone DEFAULT now(),
  es_exclusiva_profesionales boolean DEFAULT false,
  instagram_url text,
  facebook_url text,
  organizacion_id uuid,
  valor_descuento numeric(10,2) DEFAULT 0,
  tipo_descuento text DEFAULT 'porcentaje'::text,
  descuento_porcentaje_backup numeric,
  subtitulo text,
  descripcion_corta text,
  precio_lista numeric,
  precio_final numeric,
  porcentaje_descuento numeric,
  monto_descuento numeric,
  whatsapp text,
  direccion text,
  localidad text,
  ubicacion text,
  categoria text,
  destacada boolean DEFAULT false,
  imagenes_secundarias jsonb
);

CREATE TABLE IF NOT EXISTS public.promociones_analytics (
  id uuid DEFAULT uuid_generate_v4() NOT NULL,
  promocion_id uuid,
  comercio_id uuid,
  tipo_evento character varying(50) NOT NULL,
  usuario_id uuid,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now())
);

CREATE TABLE IF NOT EXISTS public.push_tokens (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  usuario_id uuid,
  token text NOT NULL,
  plataforma text DEFAULT 'web'::text,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now())
);

CREATE TABLE IF NOT EXISTS public.qr_tokens (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  user_id uuid NOT NULL,
  token text NOT NULL,
  expires_at timestamp with time zone NOT NULL,
  used boolean DEFAULT false NOT NULL,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now())
);

CREATE TABLE IF NOT EXISTS public.roles (
  id uuid DEFAULT uuid_generate_v4() NOT NULL,
  nombre character varying(50) NOT NULL,
  descripcion text,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now())
);

CREATE TABLE IF NOT EXISTS public.suscripciones (
  id uuid DEFAULT uuid_generate_v4() NOT NULL,
  socio_id uuid NOT NULL,
  estado_pago text DEFAULT 'PENDIENTE'::text NOT NULL,
  vencimiento date,
  mercado_pago_id text,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  mes integer,
  anio integer,
  comprobante_url text
);

CREATE TABLE IF NOT EXISTS public.user_roles (
  user_id uuid NOT NULL,
  role_id uuid NOT NULL,
  assigned_at timestamp with time zone DEFAULT timezone('utc'::text, now())
);

CREATE TABLE IF NOT EXISTS public.webhook_logs (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  endpoint character varying,
  source character varying,
  status character varying,
  external_id character varying,
  payload_resumen jsonb,
  error_message text
);

-- =============================================================================
-- 4. CONSTRAINTS (PRIMARY KEYS, UNIQUE, CHECK Y FOREIGN KEYS)
-- =============================================================================

-- 4.1 Primary Keys
DO $$ BEGIN
  ALTER TABLE public.activity_log ADD CONSTRAINT activity_log_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.auditoria_logs ADD CONSTRAINT auditoria_logs_pkey1 PRIMARY KEY (id, fecha);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.chat_history ADD CONSTRAINT chat_history_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.comercio_solicitudes ADD CONSTRAINT comercio_solicitudes_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.comercios ADD CONSTRAINT comercios_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.configuracion_cuotas ADD CONSTRAINT configuracion_cuotas_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.cron_execution_history ADD CONSTRAINT cron_execution_history_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.empleados_comercios ADD CONSTRAINT empleados_comercios_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.eventos_sociales ADD CONSTRAINT eventos_sociales_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.familiares ADD CONSTRAINT familiares_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.favoritos ADD CONSTRAINT favoritos_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.municipios ADD CONSTRAINT municipios_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.notificaciones ADD CONSTRAINT notificaciones_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.pagos_cuotas ADD CONSTRAINT pagos_cuotas_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.payment_reminder_logs ADD CONSTRAINT payment_reminder_logs_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.profesionales ADD CONSTRAINT profesionales_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.profiles ADD CONSTRAINT profiles_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.promociones ADD CONSTRAINT promociones_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.promociones_analytics ADD CONSTRAINT promociones_analytics_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.push_tokens ADD CONSTRAINT push_tokens_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.qr_tokens ADD CONSTRAINT qr_tokens_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.roles ADD CONSTRAINT roles_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.suscripciones ADD CONSTRAINT suscripciones_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.user_roles ADD CONSTRAINT user_roles_pkey PRIMARY KEY (user_id, role_id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.webhook_logs ADD CONSTRAINT webhook_logs_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;

-- 4.2 Unique Constraints
DO $$ BEGIN
  ALTER TABLE public.comercio_solicitudes ADD CONSTRAINT comercio_solicitudes_user_id_key UNIQUE (user_id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.comercios ADD CONSTRAINT comercios_cuit_key UNIQUE (cuit);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.configuracion_cuotas ADD CONSTRAINT configuracion_cuotas_rol_key UNIQUE (rol);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.empleados_comercios ADD CONSTRAINT empleados_comercios_perfil_id_comercio_id_key UNIQUE (perfil_id, comercio_id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.eventos_sociales ADD CONSTRAINT eventos_sociales_external_id_key UNIQUE (external_id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.eventos_sociales ADD CONSTRAINT eventos_sociales_slug_key UNIQUE (slug);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.familiares ADD CONSTRAINT familiares_dni_key UNIQUE (dni);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.favoritos ADD CONSTRAINT favoritos_usuario_id_promocion_id_key UNIQUE (usuario_id, promocion_id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.municipios ADD CONSTRAINT municipios_nombre_key UNIQUE (nombre);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.pagos_cuotas ADD CONSTRAINT unique_socio_vencimiento UNIQUE (socio_id, fecha_vencimiento);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.profiles ADD CONSTRAINT profiles_cuit_key UNIQUE (cuit);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.profiles ADD CONSTRAINT profiles_dni_key UNIQUE (dni);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.profiles ADD CONSTRAINT profiles_email_key UNIQUE (email);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.profiles ADD CONSTRAINT profiles_username_key UNIQUE (username);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.push_tokens ADD CONSTRAINT push_tokens_token_key UNIQUE (token);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.qr_tokens ADD CONSTRAINT qr_tokens_token_key UNIQUE (token);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.roles ADD CONSTRAINT roles_nombre_key UNIQUE (nombre);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;

-- 4.3 Check Constraints
DO $$ BEGIN
  ALTER TABLE public.chat_history ADD CONSTRAINT chat_history_role_check CHECK (role = ANY (ARRAY['system'::text, 'user'::text, 'assistant'::text]));
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.pagos_cuotas ADD CONSTRAINT pagos_cuotas_estado_pago_check CHECK (estado_pago = ANY (ARRAY['PENDIENTE'::text, 'PENDIENTE_VALIDACION'::text, 'PAGADO'::text, 'RECHAZADO'::text]));
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.payment_reminder_logs ADD CONSTRAINT payment_reminder_logs_canal_check CHECK (canal = ANY (ARRAY['whatsapp'::text, 'push'::text, 'inapp'::text]));
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.payment_reminder_logs ADD CONSTRAINT payment_reminder_logs_resultado_check CHECK (resultado = ANY (ARRAY['enviado'::text, 'fallido'::text, 'omitido'::text]));
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.profiles ADD CONSTRAINT profiles_registration_source_check CHECK (registration_source = ANY (ARRAY['public'::text, 'admin'::text]));
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.promociones ADD CONSTRAINT check_tipo_descuento_valid CHECK (tipo_descuento = ANY (ARRAY['porcentaje'::text, 'fijo'::text]));
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.promociones ADD CONSTRAINT check_valor_descuento_valid CHECK (valor_descuento >= 0::numeric);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.promociones ADD CONSTRAINT promociones_tipo_check CHECK (tipo = ANY (ARRAY['promocion'::text, 'descuento'::text, 'beneficio'::text]));
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.promociones ADD CONSTRAINT promociones_tipo_descuento_check CHECK (tipo_descuento = ANY (ARRAY['porcentaje'::text, 'fijo'::text]));
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;

-- 4.4 Foreign Keys
DO $$ BEGIN
  ALTER TABLE public.activity_log ADD CONSTRAINT activity_log_socio_id_fkey FOREIGN KEY (socio_id) REFERENCES profiles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.activity_log ADD CONSTRAINT activity_log_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES profiles(id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.chat_history ADD CONSTRAINT chat_history_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.comercio_solicitudes ADD CONSTRAINT comercio_solicitudes_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.comercios ADD CONSTRAINT comercios_id_fkey FOREIGN KEY (id) REFERENCES profiles(id) ON UPDATE CASCADE ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.comercios ADD CONSTRAINT comercios_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.empleados_comercios ADD CONSTRAINT empleados_comercios_comercio_id_fkey FOREIGN KEY (comercio_id) REFERENCES profiles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.empleados_comercios ADD CONSTRAINT empleados_comercios_perfil_id_fkey FOREIGN KEY (perfil_id) REFERENCES profiles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.eventos_sociales ADD CONSTRAINT eventos_sociales_municipio_id_fkey FOREIGN KEY (municipio_id) REFERENCES municipios(id) ON DELETE SET NULL;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.familiares ADD CONSTRAINT familiares_titular_id_fkey FOREIGN KEY (titular_id) REFERENCES profiles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.favoritos ADD CONSTRAINT favoritos_promocion_id_fkey FOREIGN KEY (promocion_id) REFERENCES promociones(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.favoritos ADD CONSTRAINT favoritos_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES auth.users(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.notificaciones ADD CONSTRAINT notificaciones_socio_id_fkey FOREIGN KEY (usuario_id) REFERENCES profiles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.pagos_cuotas ADD CONSTRAINT pagos_cuotas_admin_validador_id_fkey FOREIGN KEY (admin_validador_id) REFERENCES profiles(id);
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.pagos_cuotas ADD CONSTRAINT pagos_cuotas_socio_id_fkey FOREIGN KEY (socio_id) REFERENCES profiles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.payment_reminder_logs ADD CONSTRAINT payment_reminder_logs_user_id_fkey FOREIGN KEY (user_id) REFERENCES profiles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.profesionales ADD CONSTRAINT profesionales_id_fkey FOREIGN KEY (id) REFERENCES profiles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.profiles ADD CONSTRAINT profiles_empleado_comercio_id_fkey FOREIGN KEY (empleado_comercio_id) REFERENCES profiles(id) ON DELETE SET NULL;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.profiles ADD CONSTRAINT profiles_id_fkey FOREIGN KEY (id) REFERENCES auth.users(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.profiles ADD CONSTRAINT profiles_titular_id_fkey FOREIGN KEY (titular_id) REFERENCES profiles(id) ON UPDATE CASCADE ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.promociones ADD CONSTRAINT promociones_comercio_id_fkey FOREIGN KEY (comercio_id) REFERENCES comercios(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.promociones_analytics ADD CONSTRAINT promociones_analytics_comercio_id_fkey FOREIGN KEY (comercio_id) REFERENCES auth.users(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.promociones_analytics ADD CONSTRAINT promociones_analytics_promocion_id_fkey FOREIGN KEY (promocion_id) REFERENCES promociones(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.promociones_analytics ADD CONSTRAINT promociones_analytics_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES auth.users(id) ON DELETE SET NULL;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.push_tokens ADD CONSTRAINT push_tokens_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES profiles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.qr_tokens ADD CONSTRAINT qr_tokens_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.suscripciones ADD CONSTRAINT suscripciones_socio_id_fkey FOREIGN KEY (socio_id) REFERENCES profiles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.user_roles ADD CONSTRAINT user_roles_role_id_fkey FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;
DO $$ BEGIN
  ALTER TABLE public.user_roles ADD CONSTRAINT user_roles_user_id_fkey FOREIGN KEY (user_id) REFERENCES profiles(id) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object OR invalid_table_definition THEN NULL;
END $$;

-- =============================================================================
-- 5. ÍNDICES
-- =============================================================================
CREATE INDEX IF NOT EXISTS idx_activity_log_socio_fecha ON public.activity_log USING btree (socio_id, fecha DESC);
CREATE INDEX IF NOT EXISTS idx_activity_log_socio_id ON public.activity_log USING btree (socio_id);
CREATE INDEX IF NOT EXISTS idx_activity_log_usuario_id ON public.activity_log USING btree (usuario_id);
CREATE INDEX IF NOT EXISTS idx_auditoria_logs_accion ON public.auditoria_logs USING btree (accion);
CREATE INDEX IF NOT EXISTS idx_auditoria_logs_fecha ON public.auditoria_logs USING btree (fecha DESC);
CREATE INDEX IF NOT EXISTS idx_auditoria_logs_modulo ON public.auditoria_logs USING btree (modulo);
CREATE INDEX IF NOT EXISTS idx_auditoria_logs_tabla ON public.auditoria_logs USING btree (tabla_afectada);
CREATE INDEX IF NOT EXISTS idx_auditoria_logs_usuario ON public.auditoria_logs USING btree (usuario_id);
CREATE INDEX IF NOT EXISTS idx_auditoria_usuario ON public.auditoria_logs USING btree (usuario_id, modulo);
CREATE INDEX IF NOT EXISTS idx_chat_history_created_at ON public.chat_history USING btree (created_at);
CREATE INDEX IF NOT EXISTS idx_chat_history_user_created ON public.chat_history USING btree (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_chat_history_user_id ON public.chat_history USING btree (user_id);
CREATE INDEX IF NOT EXISTS idx_comercios_estado ON public.comercios USING btree (estado) WHERE (estado = 'ACTIVO'::text);
CREATE INDEX IF NOT EXISTS idx_comercios_municipio ON public.comercios USING btree (municipio);
CREATE INDEX IF NOT EXISTS idx_comercios_user_id ON public.comercios USING btree (user_id);
CREATE INDEX IF NOT EXISTS idx_empleados_comercio_id ON public.empleados_comercios USING btree (comercio_id);
CREATE INDEX IF NOT EXISTS idx_eventos_municipio_id ON public.eventos_sociales USING btree (municipio_id);
CREATE INDEX IF NOT EXISTS idx_familiares_titular_id ON public.familiares USING btree (titular_id);
CREATE INDEX IF NOT EXISTS idx_municipios_activo ON public.municipios USING btree (activo);
CREATE INDEX IF NOT EXISTS idx_municipios_provincia ON public.municipios USING btree (provincia);
CREATE INDEX IF NOT EXISTS idx_notificaciones_archivado_at ON public.notificaciones USING btree (archivado_at);
CREATE INDEX IF NOT EXISTS idx_notificaciones_deleted_at ON public.notificaciones USING btree (deleted_at);
CREATE INDEX IF NOT EXISTS idx_notificaciones_estado ON public.notificaciones USING btree (estado);
CREATE INDEX IF NOT EXISTS idx_notificaciones_estado_deleted ON public.notificaciones USING btree (estado, deleted_at);
CREATE INDEX IF NOT EXISTS idx_notificaciones_fecha ON public.notificaciones USING btree (fecha DESC);
CREATE INDEX IF NOT EXISTS idx_notificaciones_leido ON public.notificaciones USING btree (usuario_id, leido) WHERE (leido = false);
CREATE INDEX IF NOT EXISTS idx_notificaciones_usuario ON public.notificaciones USING btree (usuario_id);
CREATE INDEX IF NOT EXISTS idx_notificaciones_usuario_leido ON public.notificaciones USING btree (usuario_id, leido);
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_notif_evento ON public.notificaciones USING btree (usuario_id, evento_id) WHERE (evento_id IS NOT NULL);
CREATE INDEX IF NOT EXISTS idx_pagos_admin_validador_id ON public.pagos_cuotas USING btree (admin_validador_id);
CREATE INDEX IF NOT EXISTS idx_pagos_cuotas_estado_pago ON public.pagos_cuotas USING btree (estado_pago);
CREATE INDEX IF NOT EXISTS idx_pagos_cuotas_fecha_vencimiento ON public.pagos_cuotas USING btree (fecha_vencimiento);
CREATE INDEX IF NOT EXISTS idx_pagos_cuotas_socio_estado ON public.pagos_cuotas USING btree (socio_id, estado_pago);
CREATE INDEX IF NOT EXISTS idx_pagos_socio_estado ON public.pagos_cuotas USING btree (socio_id, estado_pago);
CREATE INDEX IF NOT EXISTS idx_reminder_logs_user_canal_date ON public.payment_reminder_logs USING btree (user_id, canal, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_profiles_dni ON public.profiles USING btree (dni);
CREATE INDEX IF NOT EXISTS idx_profiles_email_token ON public.profiles USING btree (email_verificacion_token) WHERE (email_verificacion_token IS NOT NULL);
CREATE INDEX IF NOT EXISTS idx_profiles_empleado_comercio_id ON public.profiles USING btree (empleado_comercio_id) WHERE (empleado_comercio_id IS NOT NULL);
CREATE INDEX IF NOT EXISTS idx_profiles_es_empleado_comercial ON public.profiles USING btree (es_empleado_comercial) WHERE (es_empleado_comercial = true);
CREATE INDEX IF NOT EXISTS idx_profiles_estado ON public.profiles USING btree (estado);
CREATE UNIQUE INDEX IF NOT EXISTS idx_profiles_numero_socio_unique ON public.profiles USING btree (numero_socio) WHERE (numero_socio IS NOT NULL);
CREATE INDEX IF NOT EXISTS idx_profiles_registration_source ON public.profiles USING btree (registration_source);
CREATE INDEX IF NOT EXISTS idx_profiles_rol ON public.profiles USING btree (rol);
CREATE INDEX IF NOT EXISTS idx_profiles_rol_estado ON public.profiles USING btree (rol, estado);
CREATE INDEX IF NOT EXISTS idx_profiles_titular_id ON public.profiles USING btree (titular_id);
CREATE INDEX IF NOT EXISTS idx_promociones_activo ON public.promociones USING btree (activo) WHERE (activo = true);
CREATE INDEX IF NOT EXISTS idx_promociones_activo_comercio ON public.promociones USING btree (comercio_id, activo);
CREATE INDEX IF NOT EXISTS idx_promociones_comercio_activo ON public.promociones USING btree (comercio_id, activo);
CREATE INDEX IF NOT EXISTS idx_promociones_comercio_id ON public.promociones USING btree (comercio_id);
CREATE INDEX IF NOT EXISTS idx_promociones_created_at ON public.promociones USING btree (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_promociones_destacada ON public.promociones USING btree (destacada) WHERE (destacada = true);
CREATE INDEX IF NOT EXISTS idx_promociones_fecha_fin ON public.promociones USING btree (fecha_fin);
CREATE INDEX IF NOT EXISTS idx_promociones_tipo ON public.promociones USING btree (tipo);
CREATE INDEX IF NOT EXISTS idx_prom_analytics_comercio ON public.promociones_analytics USING btree (comercio_id);
CREATE INDEX IF NOT EXISTS idx_prom_analytics_created ON public.promociones_analytics USING btree (created_at);
CREATE INDEX IF NOT EXISTS idx_prom_analytics_promocion ON public.promociones_analytics USING btree (promocion_id);
CREATE INDEX IF NOT EXISTS idx_prom_analytics_tipo ON public.promociones_analytics USING btree (tipo_evento);
CREATE INDEX IF NOT EXISTS idx_push_tokens_usuario_id ON public.push_tokens USING btree (usuario_id);
CREATE INDEX IF NOT EXISTS idx_qr_tokens_user_used ON public.qr_tokens USING btree (user_id, used, expires_at);
CREATE INDEX IF NOT EXISTS idx_suscripciones_socio_id ON public.suscripciones USING btree (socio_id);
CREATE INDEX IF NOT EXISTS idx_user_roles_role_id ON public.user_roles USING btree (role_id);

-- =============================================================================
-- 6. FUNCIONES Y PROCEDIMIENTOS
-- =============================================================================
CREATE OR REPLACE FUNCTION public.fn_asignar_numero_socio()
RETURNS trigger
LANGUAGE plpgsql
SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  siguiente_numero INTEGER;
BEGIN
  -- Solo actuar si:
  -- 1. El estado cambió A 'APROBADO'
  -- 2. El rol es 'SOCIO'
  -- 3. Aún no tiene numero_socio asignado
  IF NEW.estado = 'APROBADO'
     AND NEW.rol = 'SOCIO'
     AND NEW.numero_socio IS NULL
     AND (OLD.estado IS DISTINCT FROM 'APROBADO' OR OLD.numero_socio IS NULL)
  THEN
    -- Advisory lock para serializar asignaciones concurrentes
    PERFORM pg_advisory_xact_lock(987654321);

    SELECT COALESCE(MAX(CAST(numero_socio AS INTEGER)), 0) + 1
      INTO siguiente_numero
      FROM public.profiles
     WHERE numero_socio IS NOT NULL
       AND numero_socio ~ '^\d+$';

    NEW.numero_socio := LPAD(siguiente_numero::TEXT, 4, '0');
  END IF;

  RETURN NEW;
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_update_eventos_timestamp()
RETURNS trigger
LANGUAGE plpgsql
SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
    NEW.fecha_actualizacion = timezone('utc', now());
    RETURN NEW;
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_update_municipios_timestamp()
RETURNS trigger
LANGUAGE plpgsql
SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
    NEW.fecha_actualizacion = timezone('utc', now());
    RETURN NEW;
END;
$function$;

CREATE OR REPLACE FUNCTION public.get_auth_orga_id()
RETURNS uuid
LANGUAGE plpgsql
STABLE
SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  RETURN (current_setting('request.jwt.claims', true)::jsonb ->> 'organizacion_id')::UUID;
END;
$function$;

CREATE OR REPLACE FUNCTION public.get_auth_rol()
RETURNS text
LANGUAGE plpgsql
STABLE
SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  RETURN current_setting('request.jwt.claims', true)::jsonb ->> 'rol';
END;
$function$;

CREATE OR REPLACE FUNCTION public.get_user_id_by_email(p_email text)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public', 'auth'
AS $function$
BEGIN
  -- Solo permitimos buscar si el que llama es service_role o si es una llamada interna segura
  -- En Supabase, el backend suele usar service_role.
  RETURN (SELECT id FROM auth.users WHERE email = p_email LIMIT 1);
END;
$function$;

CREATE OR REPLACE FUNCTION public.is_admin()
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  RETURN EXISTS (
    SELECT 1 FROM public.profiles
    WHERE id = auth.uid() AND rol = 'ADMIN'
  );
END;
$function$;

CREATE OR REPLACE FUNCTION public.is_admin_or_superadmin()
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  RETURN EXISTS (
    SELECT 1 FROM public.profiles WHERE id = auth.uid() AND rol = 'ADMIN'
  ) OR EXISTS (
    SELECT 1 FROM public.user_roles ur JOIN public.roles r ON r.id = ur.role_id
    WHERE ur.user_id = auth.uid() AND r.nombre IN ('ADMINISTRADOR', 'SUPERADMIN')
  );
END;
$function$;

CREATE OR REPLACE FUNCTION public.prevent_auditoria_modify()
RETURNS trigger
LANGUAGE plpgsql
SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
    RAISE EXCEPTION 'Seguridad Forense: NO SE PUEDE BORRAR NI ALTERAR EL LOG DE AUDITORIA UNA VEZ ESCRITO';
END;
$function$;

CREATE OR REPLACE FUNCTION public.purge_auditoria_logs(dias_corte integer)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
    eliminados integer;
BEGIN
    -- Deshabilitar temporalmente el trigger de prevención
    ALTER TABLE public.auditoria_logs DISABLE TRIGGER trg_prevent_auditoria_delete;

    -- Eliminar los registros antiguos
    WITH deleted AS (
        DELETE FROM public.auditoria_logs
        WHERE fecha < (now() - (dias_corte || ' days')::interval)
        RETURNING id
    )
    SELECT count(*) INTO eliminados FROM deleted;

    -- Rehabilitar el trigger
    ALTER TABLE public.auditoria_logs ENABLE TRIGGER trg_prevent_auditoria_delete;

    RETURN eliminados;
END;
$function$;

CREATE OR REPLACE FUNCTION public.update_membership_info()
RETURNS trigger
LANGUAGE plpgsql
SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  IF TG_OP = 'INSERT' OR TG_OP = 'UPDATE' THEN
    UPDATE public.profiles
    SET family_members_count = (SELECT count(*) FROM public.familiares WHERE titular_id = NEW.titular_id) + 1,
        membership_type = CASE WHEN (SELECT count(*) FROM public.familiares WHERE titular_id = NEW.titular_id) > 0 THEN 'FAMILIAR' ELSE 'INDIVIDUAL' END
    WHERE id = NEW.titular_id;
  ELSIF TG_OP = 'DELETE' THEN
    UPDATE public.profiles
    SET family_members_count = (SELECT count(*) FROM public.familiares WHERE titular_id = OLD.titular_id) + 1,
        membership_type = CASE WHEN (SELECT count(*) FROM public.familiares WHERE titular_id = OLD.titular_id) > 0 THEN 'FAMILIAR' ELSE 'INDIVIDUAL' END
    WHERE id = OLD.titular_id;
  END IF;
  RETURN NULL;
END;
$function$;

CREATE OR REPLACE FUNCTION public.update_modified_column()
RETURNS trigger
LANGUAGE plpgsql
SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$function$;

CREATE OR REPLACE FUNCTION public.update_updated_at_column()
RETURNS trigger
LANGUAGE plpgsql
SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
   NEW.updated_at = NOW();
   RETURN NEW;
END;
$function$;

-- =============================================================================
-- 7. TRIGGERS
-- =============================================================================
-- Nota: los triggers en public.auditoria_logs se propagan automáticamente a sus particiones.
DROP TRIGGER IF EXISTS trg_prevent_auditoria_delete ON public.auditoria_logs;
CREATE TRIGGER trg_prevent_auditoria_delete BEFORE DELETE ON public.auditoria_logs FOR EACH ROW EXECUTE FUNCTION public.prevent_auditoria_modify();
DROP TRIGGER IF EXISTS trg_prevent_auditoria_update ON public.auditoria_logs;
CREATE TRIGGER trg_prevent_auditoria_update BEFORE UPDATE ON public.auditoria_logs FOR EACH ROW EXECUTE FUNCTION public.prevent_auditoria_modify();
DROP TRIGGER IF EXISTS tr_eventos_sociales_updated_at ON public.eventos_sociales;
CREATE TRIGGER tr_eventos_sociales_updated_at BEFORE UPDATE ON public.eventos_sociales FOR EACH ROW EXECUTE FUNCTION public.update_modified_column();
DROP TRIGGER IF EXISTS tr_familiares_updated_at ON public.familiares;
CREATE TRIGGER tr_familiares_updated_at BEFORE UPDATE ON public.familiares FOR EACH ROW EXECUTE FUNCTION public.update_modified_column();
DROP TRIGGER IF EXISTS update_membership_trigger ON public.familiares;
CREATE TRIGGER update_membership_trigger AFTER INSERT OR DELETE OR UPDATE ON public.familiares FOR EACH ROW EXECUTE FUNCTION public.update_membership_info();
DROP TRIGGER IF EXISTS trg_municipios_updated_at ON public.municipios;
CREATE TRIGGER trg_municipios_updated_at BEFORE UPDATE ON public.municipios FOR EACH ROW EXECUTE FUNCTION public.fn_update_municipios_timestamp();
DROP TRIGGER IF EXISTS tr_profiles_updated_at ON public.profiles;
CREATE TRIGGER tr_profiles_updated_at BEFORE UPDATE ON public.profiles FOR EACH ROW EXECUTE FUNCTION public.update_modified_column();
DROP TRIGGER IF EXISTS trg_asignar_numero_socio ON public.profiles;
CREATE TRIGGER trg_asignar_numero_socio BEFORE UPDATE ON public.profiles FOR EACH ROW EXECUTE FUNCTION public.fn_asignar_numero_socio();
DROP TRIGGER IF EXISTS update_profiles_modtime ON public.profiles;
CREATE TRIGGER update_profiles_modtime BEFORE UPDATE ON public.profiles FOR EACH ROW EXECUTE FUNCTION public.update_updated_at_column();

-- =============================================================================
-- 8. ROW LEVEL SECURITY (RLS) Y POLÍTICAS EN ESQUEMA PUBLIC
-- =============================================================================
ALTER TABLE public.activity_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.auditoria_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.auditoria_logs_2024 ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.auditoria_logs_2025 ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.auditoria_logs_2026 ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.auditoria_logs_2027 ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.auditoria_logs_2028 ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.comercio_solicitudes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.comercios ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.configuracion_cuotas ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cron_execution_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.empleados_comercios ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.eventos_sociales ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.familiares ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.favoritos ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.municipios ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notificaciones ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pagos_cuotas ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.payment_reminder_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.profesionales ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.promociones ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.promociones_analytics ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.push_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.qr_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.suscripciones ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.webhook_logs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Admins view activity_log" ON public.activity_log;
CREATE POLICY "Admins view activity_log" ON public.activity_log FOR ALL TO public
  USING (is_admin());
DROP POLICY IF EXISTS "Admins view auditoria_logs" ON public.auditoria_logs;
CREATE POLICY "Admins view auditoria_logs" ON public.auditoria_logs FOR ALL TO public
  USING (is_admin());
DROP POLICY IF EXISTS "Auditoria inalterable" ON public.auditoria_logs;
CREATE POLICY "Auditoria inalterable" ON public.auditoria_logs FOR INSERT TO public
  WITH CHECK (true);
DROP POLICY IF EXISTS "Bloquear insercion anonima o autenticada normal" ON public.auditoria_logs;
CREATE POLICY "Bloquear insercion anonima o autenticada normal" ON public.auditoria_logs FOR INSERT TO public
  WITH CHECK (false);
DROP POLICY IF EXISTS "La auditoria es inalterable" ON public.auditoria_logs;
CREATE POLICY "La auditoria es inalterable" ON public.auditoria_logs FOR UPDATE TO public
  USING (false);
DROP POLICY IF EXISTS "La auditoria es indeleble" ON public.auditoria_logs;
CREATE POLICY "La auditoria es indeleble" ON public.auditoria_logs FOR DELETE TO public
  USING (false);
DROP POLICY IF EXISTS "Los Administradores pueden ver toda la auditoria" ON public.auditoria_logs;
CREATE POLICY "Los Administradores pueden ver toda la auditoria" ON public.auditoria_logs FOR SELECT TO public
  USING ((EXISTS ( SELECT 1
   FROM profiles
  WHERE ((profiles.id = ( SELECT auth.uid() AS uid)) AND (profiles.rol = 'ADMIN'::user_role)))));
DROP POLICY IF EXISTS "Solo lectura auditoria" ON public.auditoria_logs;
CREATE POLICY "Solo lectura auditoria" ON public.auditoria_logs FOR SELECT TO public
  USING (true);
DROP POLICY IF EXISTS superadmin_full_access_auditoria ON public.auditoria_logs;
CREATE POLICY superadmin_full_access_auditoria ON public.auditoria_logs FOR ALL TO public
  USING ((get_auth_rol() = 'superadmin'::text));
DROP POLICY IF EXISTS "Deny all for public on audit 2024" ON public.auditoria_logs_2024;
CREATE POLICY "Deny all for public on audit 2024" ON public.auditoria_logs_2024 FOR ALL TO public
  USING (is_admin_or_superadmin());
DROP POLICY IF EXISTS "Deny all for public on audit 2025" ON public.auditoria_logs_2025;
CREATE POLICY "Deny all for public on audit 2025" ON public.auditoria_logs_2025 FOR ALL TO public
  USING (is_admin_or_superadmin());
DROP POLICY IF EXISTS "Deny all for public on audit 2026" ON public.auditoria_logs_2026;
CREATE POLICY "Deny all for public on audit 2026" ON public.auditoria_logs_2026 FOR ALL TO public
  USING (is_admin_or_superadmin());
DROP POLICY IF EXISTS "Deny all for public on audit 2027" ON public.auditoria_logs_2027;
CREATE POLICY "Deny all for public on audit 2027" ON public.auditoria_logs_2027 FOR ALL TO public
  USING (is_admin_or_superadmin());
DROP POLICY IF EXISTS "Deny all for public on audit 2028" ON public.auditoria_logs_2028;
CREATE POLICY "Deny all for public on audit 2028" ON public.auditoria_logs_2028 FOR ALL TO public
  USING (is_admin_or_superadmin());
DROP POLICY IF EXISTS "Usuarios pueden insertar su propio historial de chat" ON public.chat_history;
CREATE POLICY "Usuarios pueden insertar su propio historial de chat" ON public.chat_history FOR INSERT TO public
  WITH CHECK ((auth.uid() = user_id));
DROP POLICY IF EXISTS "Usuarios pueden ver su propio historial de chat" ON public.chat_history;
CREATE POLICY "Usuarios pueden ver su propio historial de chat" ON public.chat_history FOR SELECT TO public
  USING ((( SELECT auth.uid() AS uid) = user_id));
DROP POLICY IF EXISTS "Admins manage all solicitudes" ON public.comercio_solicitudes;
CREATE POLICY "Admins manage all solicitudes" ON public.comercio_solicitudes FOR ALL TO public
  USING (is_admin_or_superadmin())
  WITH CHECK (is_admin_or_superadmin());
DROP POLICY IF EXISTS "Owner manages own solicitud" ON public.comercio_solicitudes;
CREATE POLICY "Owner manages own solicitud" ON public.comercio_solicitudes FOR ALL TO public
  USING ((( SELECT auth.uid() AS uid) = user_id))
  WITH CHECK ((( SELECT auth.uid() AS uid) = user_id));
DROP POLICY IF EXISTS "Aislamiento de Camaras" ON public.comercios;
CREATE POLICY "Aislamiento de Camaras" ON public.comercios FOR SELECT TO public
  USING (((auth.uid() = id) OR (auth.uid() IN ( SELECT profiles.id
   FROM profiles
  WHERE (profiles.rol = 'ADMIN'::user_role))) OR (auth.uid() = ( SELECT profiles.titular_id
   FROM profiles
  WHERE (profiles.id = comercios.id)))));
DROP POLICY IF EXISTS "Camaras ven comercios de su municipio" ON public.comercios;
CREATE POLICY "Camaras ven comercios de su municipio" ON public.comercios FOR SELECT TO public
  USING ((EXISTS ( SELECT 1
   FROM profiles p1
  WHERE ((p1.id = ( SELECT auth.uid() AS uid)) AND (p1.rol = 'CAMARA'::user_role) AND (p1.municipio = comercios.municipio)))));
DROP POLICY IF EXISTS "Admins manage configuracion_cuotas" ON public.configuracion_cuotas;
CREATE POLICY "Admins manage configuracion_cuotas" ON public.configuracion_cuotas FOR ALL TO authenticated
  USING (is_admin_or_superadmin())
  WITH CHECK (is_admin_or_superadmin());
DROP POLICY IF EXISTS "Public read configuracion_cuotas" ON public.configuracion_cuotas;
CREATE POLICY "Public read configuracion_cuotas" ON public.configuracion_cuotas FOR SELECT TO public
  USING (true);
DROP POLICY IF EXISTS "Enable all access for service_role" ON public.cron_execution_history;
CREATE POLICY "Enable all access for service_role" ON public.cron_execution_history FOR ALL TO service_role
  USING (true)
  WITH CHECK (true);
DROP POLICY IF EXISTS "Enable read access for authenticated users" ON public.cron_execution_history;
CREATE POLICY "Enable read access for authenticated users" ON public.cron_execution_history FOR SELECT TO authenticated
  USING (true);
DROP POLICY IF EXISTS "Comercio manages own employees" ON public.empleados_comercios;
CREATE POLICY "Comercio manages own employees" ON public.empleados_comercios FOR ALL TO public
  USING (((( SELECT auth.uid() AS uid) = comercio_id) OR is_admin_or_superadmin()))
  WITH CHECK (((( SELECT auth.uid() AS uid) = comercio_id) OR is_admin_or_superadmin()));
DROP POLICY IF EXISTS "Employee can view own record" ON public.empleados_comercios;
CREATE POLICY "Employee can view own record" ON public.empleados_comercios FOR SELECT TO public
  USING ((( SELECT auth.uid() AS uid) = perfil_id));
DROP POLICY IF EXISTS "Admins manage eventos_sociales" ON public.eventos_sociales;
CREATE POLICY "Admins manage eventos_sociales" ON public.eventos_sociales FOR ALL TO public
  USING (is_admin());
DROP POLICY IF EXISTS "Permitir lectura de todos los eventos para admins" ON public.eventos_sociales;
CREATE POLICY "Permitir lectura de todos los eventos para admins" ON public.eventos_sociales FOR SELECT TO authenticated
  USING (true);
DROP POLICY IF EXISTS "Permitir lectura publica de eventos aprobados" ON public.eventos_sociales;
CREATE POLICY "Permitir lectura publica de eventos aprobados" ON public.eventos_sociales FOR SELECT TO public
  USING ((status = 'aprobado'::text));
DROP POLICY IF EXISTS "Public read eventos_sociales" ON public.eventos_sociales;
CREATE POLICY "Public read eventos_sociales" ON public.eventos_sociales FOR SELECT TO public
  USING (true);
DROP POLICY IF EXISTS "Users manage own familiares" ON public.familiares;
CREATE POLICY "Users manage own familiares" ON public.familiares FOR ALL TO public
  USING (((( SELECT auth.uid() AS uid) = titular_id) OR is_admin()));
DROP POLICY IF EXISTS "Los usuarios pueden eliminar sus propios favoritos" ON public.favoritos;
CREATE POLICY "Los usuarios pueden eliminar sus propios favoritos" ON public.favoritos FOR DELETE TO public
  USING ((auth.uid() = usuario_id));
DROP POLICY IF EXISTS "Los usuarios pueden insertar sus propios favoritos" ON public.favoritos;
CREATE POLICY "Los usuarios pueden insertar sus propios favoritos" ON public.favoritos FOR INSERT TO public
  WITH CHECK ((auth.uid() = usuario_id));
DROP POLICY IF EXISTS "Los usuarios pueden ver sus propios favoritos" ON public.favoritos;
CREATE POLICY "Los usuarios pueden ver sus propios favoritos" ON public.favoritos FOR SELECT TO public
  USING ((auth.uid() = usuario_id));
DROP POLICY IF EXISTS municipios_admin_write ON public.municipios;
CREATE POLICY municipios_admin_write ON public.municipios FOR ALL TO public
  USING ((EXISTS ( SELECT 1
   FROM profiles
  WHERE ((profiles.id = ( SELECT auth.uid() AS uid)) AND (profiles.rol = 'ADMIN'::user_role)))));
DROP POLICY IF EXISTS municipios_public_read ON public.municipios;
CREATE POLICY municipios_public_read ON public.municipios FOR SELECT TO public
  USING ((activo = true));
DROP POLICY IF EXISTS "Users can view their notifications" ON public.notificaciones;
CREATE POLICY "Users can view their notifications" ON public.notificaciones FOR SELECT TO public
  USING (((( SELECT auth.uid() AS uid) = usuario_id) OR ((is_admin_destined = true) AND (EXISTS ( SELECT 1
   FROM profiles p
  WHERE ((p.id = ( SELECT auth.uid() AS uid)) AND (p.rol = 'ADMIN'::user_role)))))));
DROP POLICY IF EXISTS "Admins can manage all payments" ON public.pagos_cuotas;
CREATE POLICY "Admins can manage all payments" ON public.pagos_cuotas FOR ALL TO public
  USING (is_admin());
DROP POLICY IF EXISTS "Users can view own payments" ON public.pagos_cuotas;
CREATE POLICY "Users can view own payments" ON public.pagos_cuotas FOR SELECT TO public
  USING ((( SELECT auth.uid() AS uid) = socio_id));
DROP POLICY IF EXISTS service_role_all ON public.payment_reminder_logs;
CREATE POLICY service_role_all ON public.payment_reminder_logs FOR ALL TO public
  USING ((( SELECT auth.role() AS role) = 'service_role'::text));
DROP POLICY IF EXISTS "Admins manage profesionales" ON public.profesionales;
CREATE POLICY "Admins manage profesionales" ON public.profesionales FOR ALL TO public
  USING (is_admin_or_superadmin())
  WITH CHECK (is_admin_or_superadmin());
DROP POLICY IF EXISTS "Profesional reads own record" ON public.profesionales;
CREATE POLICY "Profesional reads own record" ON public.profesionales FOR SELECT TO public
  USING (((( SELECT auth.uid() AS uid) = id) OR is_admin_or_superadmin()));
DROP POLICY IF EXISTS "Admins can view all profiles" ON public.profiles;
CREATE POLICY "Admins can view all profiles" ON public.profiles FOR ALL TO public
  USING (is_admin());
DROP POLICY IF EXISTS "Users can view own profile" ON public.profiles;
CREATE POLICY "Users can view own profile" ON public.profiles FOR SELECT TO public
  USING ((( SELECT auth.uid() AS uid) = id));
DROP POLICY IF EXISTS "Usuarios gestionan su propio perfil" ON public.profiles;
CREATE POLICY "Usuarios gestionan su propio perfil" ON public.profiles FOR UPDATE TO public
  USING ((( SELECT auth.uid() AS uid) = id));
DROP POLICY IF EXISTS "Comercios aprobados gestionan sus propias promos" ON public.promociones;
CREATE POLICY "Comercios aprobados gestionan sus propias promos" ON public.promociones FOR ALL TO public
  USING (((( SELECT auth.uid() AS uid) = comercio_id) AND (EXISTS ( SELECT 1
   FROM profiles
  WHERE ((profiles.id = ( SELECT auth.uid() AS uid)) AND (profiles.rol = 'COMERCIO'::user_role) AND (profiles.estado = 'APROBADO'::user_status))))));
DROP POLICY IF EXISTS "Promociones publicas para todos" ON public.promociones;
CREATE POLICY "Promociones publicas para todos" ON public.promociones FOR SELECT TO public
  USING ((activo = true));
DROP POLICY IF EXISTS "Comercios pueden ver sus analytics" ON public.promociones_analytics;
CREATE POLICY "Comercios pueden ver sus analytics" ON public.promociones_analytics FOR SELECT TO public
  USING ((auth.uid() = comercio_id));
DROP POLICY IF EXISTS "Public puede insertar analytics" ON public.promociones_analytics;
CREATE POLICY "Public puede insertar analytics" ON public.promociones_analytics FOR INSERT TO public
  WITH CHECK (true);
DROP POLICY IF EXISTS "Users manage own push_tokens" ON public.push_tokens;
CREATE POLICY "Users manage own push_tokens" ON public.push_tokens FOR ALL TO public
  USING (((auth.uid() = usuario_id) OR is_admin()));
DROP POLICY IF EXISTS push_tokens_owner_insert ON public.push_tokens;
CREATE POLICY push_tokens_owner_insert ON public.push_tokens FOR INSERT TO public
  WITH CHECK ((auth.uid() = usuario_id));
DROP POLICY IF EXISTS push_tokens_owner_select ON public.push_tokens;
CREATE POLICY push_tokens_owner_select ON public.push_tokens FOR SELECT TO public
  USING ((( SELECT auth.uid() AS uid) = usuario_id));
DROP POLICY IF EXISTS push_tokens_owner_update ON public.push_tokens;
CREATE POLICY push_tokens_owner_update ON public.push_tokens FOR UPDATE TO public
  USING ((( SELECT auth.uid() AS uid) = usuario_id));
DROP POLICY IF EXISTS "Owner manages own qr_tokens" ON public.qr_tokens;
CREATE POLICY "Owner manages own qr_tokens" ON public.qr_tokens FOR ALL TO public
  USING (((( SELECT auth.uid() AS uid) = user_id) OR (( SELECT auth.role() AS role) = 'service_role'::text)))
  WITH CHECK (((( SELECT auth.uid() AS uid) = user_id) OR (( SELECT auth.role() AS role) = 'service_role'::text)));
DROP POLICY IF EXISTS "Admins can manage roles" ON public.roles;
CREATE POLICY "Admins can manage roles" ON public.roles FOR ALL TO public
  USING (is_admin());
DROP POLICY IF EXISTS "Anyone can read roles" ON public.roles;
CREATE POLICY "Anyone can read roles" ON public.roles FOR SELECT TO authenticated
  USING (true);
DROP POLICY IF EXISTS "Auth users can view roles" ON public.roles;
CREATE POLICY "Auth users can view roles" ON public.roles FOR SELECT TO authenticated
  USING (true);
DROP POLICY IF EXISTS "Admins manage suscripciones" ON public.suscripciones;
CREATE POLICY "Admins manage suscripciones" ON public.suscripciones FOR ALL TO public
  USING (is_admin_or_superadmin())
  WITH CHECK (is_admin_or_superadmin());
DROP POLICY IF EXISTS "Socio views own suscripciones" ON public.suscripciones;
CREATE POLICY "Socio views own suscripciones" ON public.suscripciones FOR SELECT TO public
  USING ((( SELECT auth.uid() AS uid) = socio_id));
DROP POLICY IF EXISTS "Admins can manage user_roles" ON public.user_roles;
CREATE POLICY "Admins can manage user_roles" ON public.user_roles FOR ALL TO public
  USING (is_admin());
DROP POLICY IF EXISTS "Anyone can read user roles" ON public.user_roles;
CREATE POLICY "Anyone can read user roles" ON public.user_roles FOR SELECT TO authenticated
  USING (true);
DROP POLICY IF EXISTS "Auth users can view user_roles" ON public.user_roles;
CREATE POLICY "Auth users can view user_roles" ON public.user_roles FOR SELECT TO authenticated
  USING (true);
DROP POLICY IF EXISTS "Superadmins can manage user roles" ON public.user_roles;
CREATE POLICY "Superadmins can manage user roles" ON public.user_roles FOR ALL TO public
  USING ((EXISTS ( SELECT 1
   FROM (user_roles ur
     JOIN roles r ON ((ur.role_id = r.id)))
  WHERE ((ur.user_id = ( SELECT auth.uid() AS uid)) AND ((r.nombre)::text = 'SUPERADMIN'::text)))));
DROP POLICY IF EXISTS "Admins view webhook_logs" ON public.webhook_logs;
CREATE POLICY "Admins view webhook_logs" ON public.webhook_logs FOR SELECT TO public
  USING (is_admin_or_superadmin());
DROP POLICY IF EXISTS "Service role manages webhook_logs" ON public.webhook_logs;
CREATE POLICY "Service role manages webhook_logs" ON public.webhook_logs FOR ALL TO public
  USING ((( SELECT auth.role() AS role) = 'service_role'::text))
  WITH CHECK ((( SELECT auth.role() AS role) = 'service_role'::text));

-- =============================================================================
-- 9. SUPABASE STORAGE (BUCKETS Y POLÍTICAS EN storage.objects)
-- =============================================================================
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('business-logos', 'business-logos', true, NULL, NULL)
ON CONFLICT (id) DO NOTHING;
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('certificados', 'certificados', true, NULL, NULL)
ON CONFLICT (id) DO NOTHING;
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('chat-images', 'chat-images', true, NULL, NULL)
ON CONFLICT (id) DO NOTHING;
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('comercios', 'comercios', true, NULL, NULL)
ON CONFLICT (id) DO NOTHING;
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('comprobantes-pagos', 'comprobantes-pagos', true, NULL, NULL)
ON CONFLICT (id) DO NOTHING;
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('constancias-estudiantes', 'constancias-estudiantes', true, NULL, NULL)
ON CONFLICT (id) DO NOTHING;
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('imagenes-eventos', 'imagenes-eventos', true, 10485760, ARRAY['image/jpeg', 'image/png', 'image/webp', 'image/gif']::text[])
ON CONFLICT (id) DO NOTHING;
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('perfiles', 'perfiles', true, NULL, NULL)
ON CONFLICT (id) DO NOTHING;
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('recibos', 'recibos', true, NULL, NULL)
ON CONFLICT (id) DO NOTHING;

DROP POLICY IF EXISTS "Auth Upload" ON storage.objects;
CREATE POLICY "Auth Upload" ON storage.objects FOR INSERT TO public
  WITH CHECK ((bucket_id = 'comercios'::text));
DROP POLICY IF EXISTS "Authenticated Delete Access" ON storage.objects;
CREATE POLICY "Authenticated Delete Access" ON storage.objects FOR DELETE TO authenticated
  USING ((bucket_id = 'perfiles'::text));
DROP POLICY IF EXISTS "Authenticated Delete business-logos" ON storage.objects;
CREATE POLICY "Authenticated Delete business-logos" ON storage.objects FOR DELETE TO authenticated
  USING ((bucket_id = 'business-logos'::text));
DROP POLICY IF EXISTS "Authenticated Update Access" ON storage.objects;
CREATE POLICY "Authenticated Update Access" ON storage.objects FOR UPDATE TO authenticated
  USING ((bucket_id = 'perfiles'::text));
DROP POLICY IF EXISTS "Authenticated Update business-logos" ON storage.objects;
CREATE POLICY "Authenticated Update business-logos" ON storage.objects FOR UPDATE TO authenticated
  USING ((bucket_id = 'business-logos'::text));
DROP POLICY IF EXISTS "Authenticated Upload Access" ON storage.objects;
CREATE POLICY "Authenticated Upload Access" ON storage.objects FOR INSERT TO authenticated
  WITH CHECK ((bucket_id = 'perfiles'::text));
DROP POLICY IF EXISTS "Authenticated Upload business-logos" ON storage.objects;
CREATE POLICY "Authenticated Upload business-logos" ON storage.objects FOR INSERT TO authenticated
  WITH CHECK ((bucket_id = 'business-logos'::text));
DROP POLICY IF EXISTS "Lectura publica imagenes-eventos" ON storage.objects;
CREATE POLICY "Lectura publica imagenes-eventos" ON storage.objects FOR SELECT TO public
  USING ((bucket_id = 'imagenes-eventos'::text));
DROP POLICY IF EXISTS "Public Access" ON storage.objects;
CREATE POLICY "Public Access" ON storage.objects FOR SELECT TO public
  USING ((bucket_id = 'comercios'::text));
DROP POLICY IF EXISTS "Public Read" ON storage.objects;
CREATE POLICY "Public Read" ON storage.objects FOR SELECT TO public
  USING ((bucket_id = 'certificados'::text));
DROP POLICY IF EXISTS "Public Read Access" ON storage.objects;
CREATE POLICY "Public Read Access" ON storage.objects FOR SELECT TO public
  USING ((bucket_id = 'perfiles'::text));
DROP POLICY IF EXISTS "Public Read Access business-logos" ON storage.objects;
CREATE POLICY "Public Read Access business-logos" ON storage.objects FOR SELECT TO public
  USING ((bucket_id = 'business-logos'::text));
DROP POLICY IF EXISTS "Public Upload" ON storage.objects;
CREATE POLICY "Public Upload" ON storage.objects FOR INSERT TO public
  WITH CHECK ((bucket_id = 'certificados'::text));
DROP POLICY IF EXISTS "Service role sube imagenes-eventos" ON storage.objects;
CREATE POLICY "Service role sube imagenes-eventos" ON storage.objects FOR INSERT TO public
  WITH CHECK ((bucket_id = 'imagenes-eventos'::text));

-- =============================================================================
-- 10. NOTAS POST-INSTALACIÓN (SIN DATOS INCLUIDOS)
-- =============================================================================
-- Este script recrea el 100% de la estructura sin copiar datos de usuarios.
-- Al levantar un proyecto nuevo en Supabase, recordá:
--   1. Poblar catálogos base si la app los requiere:
--        * public.roles (ej: ADMINISTRADOR, SUPERADMIN, etc.)
--        * public.municipios (podés usar BACKEND/seed_municipios.py)
--        * public.configuracion_cuotas (valores de cuotas vigentes)
--   2. Actualizar las variables de entorno del Backend y Frontend:
--        * SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_ANON_KEY
--        * VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY
--   3. Agregar futuras particiones anuales en public.auditoria_logs antes de 2029:
--        CREATE TABLE IF NOT EXISTS public.auditoria_logs_2029
--          PARTITION OF public.auditoria_logs
--          FOR VALUES FROM ('2029-01-01 00:00:00+00') TO ('2030-01-01 00:00:00+00');
-- =============================================================================
