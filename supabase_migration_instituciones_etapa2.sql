-- =============================================================================
-- MIGRACIÓN SQL: INSTITUCIONES ETAPA 2 — PERFIL INSTITUCIONAL, CONTENIDOS Y STORAGE
-- =============================================================================
-- Finalidad:
--   1. Agregar columnas de perfil ampliado y contacto en public.instituciones:
--        - imagen_portada_url (imagen de presentación / portada)
--        - whatsapp (contacto directo por WhatsApp)
--        - ubicacion_maps (enlace o ubicación geográfica)
--        - info_adicional (información general relevante, horarios, etc.)
--   2. Crear la tabla public.institucion_publicaciones para gestionar:
--        - Actividades (jornadas, capacitaciones, reuniones, charlas, eventos)
--        - Servicios (asesoramiento, asistencia técnica, programas, prestaciones)
--        - Novedades (comunicados, noticias, anuncios, convocatorias)
--      con estados ('borrador', 'publicado', 'oculto'), moderación administrativa
--      y restricción DB de hasta 5 imágenes por publicación.
--   3. Configurar políticas RLS estrictas por propietario (anti-IDOR) y admins.
--   4. Crear bucket dedicado 'instituciones-media' en Supabase Storage (límite
--      5 MB, formatos JPG/PNG/WebP/AVIF) con políticas de aislamiento por carpeta
--      {institucion_id}/...
--
-- Seguridad:
--   - 100% aditivo, no destructivo e idempotente (no borra ni altera datos previos).
--   - Ejecutar en Supabase Dashboard -> SQL Editor -> Run.
-- =============================================================================


-- -----------------------------------------------------------------------------
-- 1. AMPLIAR COLUMNAS DE PERFIL Y CONTACTO EN public.instituciones
-- -----------------------------------------------------------------------------
ALTER TABLE public.instituciones
  ADD COLUMN IF NOT EXISTS imagen_portada_url text,
  ADD COLUMN IF NOT EXISTS whatsapp text,
  ADD COLUMN IF NOT EXISTS ubicacion_maps text,
  ADD COLUMN IF NOT EXISTS info_adicional text;

COMMENT ON COLUMN public.instituciones.imagen_portada_url IS 'URL pública de la imagen de presentación/portada de la institución.';
COMMENT ON COLUMN public.instituciones.whatsapp IS 'Número de WhatsApp institucional para contacto directo.';
COMMENT ON COLUMN public.instituciones.ubicacion_maps IS 'Enlace de Google Maps o referencia de ubicación física.';
COMMENT ON COLUMN public.instituciones.info_adicional IS 'Información general relevante (horarios de atención, reseña, etc.).';


-- -----------------------------------------------------------------------------
-- 2. CREAR TABLA public.institucion_publicaciones (Actividades / Servicios / Novedades)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.institucion_publicaciones (
  id uuid DEFAULT gen_random_uuid() NOT NULL,
  institucion_id uuid NOT NULL,
  tipo text NOT NULL,
  titulo text NOT NULL,
  descripcion text NOT NULL,
  fecha_evento date,
  horario text,
  lugar text,
  info_adicional text,
  imagenes jsonb DEFAULT '[]'::jsonb NOT NULL,
  estado text DEFAULT 'publicado'::text NOT NULL,
  motivo_moderacion text,
  moderado_por uuid,
  moderado_at timestamp with time zone,
  created_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  updated_at timestamp with time zone DEFAULT timezone('utc'::text, now()) NOT NULL,
  CONSTRAINT institucion_publicaciones_pkey PRIMARY KEY (id),
  CONSTRAINT institucion_publicaciones_institucion_fkey
    FOREIGN KEY (institucion_id) REFERENCES public.instituciones(id) ON DELETE CASCADE,
  CONSTRAINT institucion_publicaciones_moderado_por_fkey
    FOREIGN KEY (moderado_por) REFERENCES public.profiles(id) ON DELETE SET NULL,
  CONSTRAINT institucion_publicaciones_tipo_check
    CHECK (tipo = ANY (ARRAY['actividad'::text, 'servicio'::text, 'novedad'::text])),
  CONSTRAINT institucion_publicaciones_estado_check
    CHECK (estado = ANY (ARRAY['borrador'::text, 'publicado'::text, 'oculto'::text])),
  CONSTRAINT institucion_publicaciones_imagenes_check
    CHECK (jsonb_typeof(imagenes) = 'array' AND jsonb_array_length(imagenes) <= 5)
);

COMMENT ON TABLE public.institucion_publicaciones IS 'Publicaciones propias de cada Institución adherida: actividades, servicios y novedades. Máximo 5 imágenes por publicación.';

CREATE INDEX IF NOT EXISTS idx_inst_pub_inst_tipo_estado
  ON public.institucion_publicaciones USING btree (institucion_id, tipo, estado);

CREATE INDEX IF NOT EXISTS idx_inst_pub_estado_created
  ON public.institucion_publicaciones USING btree (estado, created_at DESC);

DROP TRIGGER IF EXISTS update_inst_pub_updated_at ON public.institucion_publicaciones;
CREATE TRIGGER update_inst_pub_updated_at
  BEFORE UPDATE ON public.institucion_publicaciones
  FOR EACH ROW
  EXECUTE FUNCTION public.update_updated_at_column();


-- -----------------------------------------------------------------------------
-- 3. POLÍTICAS RLS EN public.institucion_publicaciones
-- -----------------------------------------------------------------------------
ALTER TABLE public.institucion_publicaciones ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Public read published institucion_publicaciones" ON public.institucion_publicaciones;
CREATE POLICY "Public read published institucion_publicaciones"
  ON public.institucion_publicaciones
  FOR SELECT
  TO public
  USING (estado = 'publicado'::text);

DROP POLICY IF EXISTS "Institucion reads own publicaciones" ON public.institucion_publicaciones;
CREATE POLICY "Institucion reads own publicaciones"
  ON public.institucion_publicaciones
  FOR SELECT
  TO authenticated
  USING (
    (SELECT auth.uid() AS uid) = institucion_id
    AND EXISTS (
      SELECT 1 FROM public.profiles
      WHERE profiles.id = (SELECT auth.uid() AS uid)
        AND profiles.rol::text = 'INSTITUCION'
    )
  );

DROP POLICY IF EXISTS "Institucion inserts own publicaciones" ON public.institucion_publicaciones;
CREATE POLICY "Institucion inserts own publicaciones"
  ON public.institucion_publicaciones
  FOR INSERT
  TO authenticated
  WITH CHECK (
    (SELECT auth.uid() AS uid) = institucion_id
    AND estado IN ('borrador'::text, 'publicado'::text)
    AND EXISTS (
      SELECT 1 FROM public.profiles
      WHERE profiles.id = (SELECT auth.uid() AS uid)
        AND profiles.rol::text = 'INSTITUCION'
        AND profiles.estado = 'APROBADO'::public.user_status
    )
  );

DROP POLICY IF EXISTS "Institucion updates own publicaciones" ON public.institucion_publicaciones;
CREATE POLICY "Institucion updates own publicaciones"
  ON public.institucion_publicaciones
  FOR UPDATE
  TO authenticated
  USING (
    (SELECT auth.uid() AS uid) = institucion_id
    AND EXISTS (
      SELECT 1 FROM public.profiles
      WHERE profiles.id = (SELECT auth.uid() AS uid)
        AND profiles.rol::text = 'INSTITUCION'
        AND profiles.estado = 'APROBADO'::public.user_status
    )
  )
  WITH CHECK (
    (SELECT auth.uid() AS uid) = institucion_id
    AND EXISTS (
      SELECT 1 FROM public.profiles
      WHERE profiles.id = (SELECT auth.uid() AS uid)
        AND profiles.rol::text = 'INSTITUCION'
        AND profiles.estado = 'APROBADO'::public.user_status
    )
  );

DROP POLICY IF EXISTS "Institucion deletes own publicaciones" ON public.institucion_publicaciones;
CREATE POLICY "Institucion deletes own publicaciones"
  ON public.institucion_publicaciones
  FOR DELETE
  TO authenticated
  USING (
    (SELECT auth.uid() AS uid) = institucion_id
    AND EXISTS (
      SELECT 1 FROM public.profiles
      WHERE profiles.id = (SELECT auth.uid() AS uid)
        AND profiles.rol::text = 'INSTITUCION'
    )
  );

DROP POLICY IF EXISTS "Admins manage all institucion_publicaciones" ON public.institucion_publicaciones;
CREATE POLICY "Admins manage all institucion_publicaciones"
  ON public.institucion_publicaciones
  FOR ALL
  TO public
  USING (public.is_admin_or_superadmin())
  WITH CHECK (public.is_admin_or_superadmin());


-- -----------------------------------------------------------------------------
-- 4. BUCKET DEDICADO EN SUPABASE STORAGE: 'instituciones-media'
-- -----------------------------------------------------------------------------
-- Justificación: separa los activos institucionales (logos, portadas y galerías
-- de actividades/servicios/novedades) de los buckets de comercios y comprobantes,
-- aplicando aislamiento por prefijo de carpeta {institucion_id}/ y límites de 5 MB.
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
  'instituciones-media',
  'instituciones-media',
  true,
  5242880,
  ARRAY['image/jpeg', 'image/png', 'image/webp', 'image/avif']
)
ON CONFLICT (id) DO UPDATE SET
  public = true,
  file_size_limit = 5242880,
  allowed_mime_types = ARRAY['image/jpeg', 'image/png', 'image/webp', 'image/avif'];

DROP POLICY IF EXISTS "Public read instituciones-media" ON storage.objects;
CREATE POLICY "Public read instituciones-media"
  ON storage.objects
  FOR SELECT
  TO public
  USING (bucket_id = 'instituciones-media');

DROP POLICY IF EXISTS "Institucion uploads own media" ON storage.objects;
CREATE POLICY "Institucion uploads own media"
  ON storage.objects
  FOR INSERT
  TO authenticated
  WITH CHECK (
    bucket_id = 'instituciones-media'
    AND (storage.foldername(name))[1] = (SELECT auth.uid()::text)
    AND EXISTS (
      SELECT 1 FROM public.profiles
      WHERE profiles.id = (SELECT auth.uid() AS uid)
        AND profiles.rol::text = 'INSTITUCION'
        AND profiles.estado = 'APROBADO'::public.user_status
    )
  );

DROP POLICY IF EXISTS "Institucion deletes own media" ON storage.objects;
CREATE POLICY "Institucion deletes own media"
  ON storage.objects
  FOR DELETE
  TO authenticated
  USING (
    bucket_id = 'instituciones-media'
    AND (storage.foldername(name))[1] = (SELECT auth.uid()::text)
  );

DROP POLICY IF EXISTS "Admins manage instituciones-media" ON storage.objects;
CREATE POLICY "Admins manage instituciones-media"
  ON storage.objects
  FOR ALL
  TO authenticated
  USING (bucket_id = 'instituciones-media' AND public.is_admin_or_superadmin())
  WITH CHECK (bucket_id = 'instituciones-media' AND public.is_admin_or_superadmin());


-- -----------------------------------------------------------------------------
-- 5. VERIFICACIÓN RÁPIDA
-- -----------------------------------------------------------------------------
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name = 'institucion_publicaciones'
ORDER BY ordinal_position;

SELECT id, name, public, file_size_limit, allowed_mime_types
FROM storage.buckets
WHERE id = 'instituciones-media';
