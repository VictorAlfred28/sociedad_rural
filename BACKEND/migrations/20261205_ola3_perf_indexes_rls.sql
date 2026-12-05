-- ============================================================================
-- MIGRACIÓN OLA 3 (BD): ÍNDICES FK FALTANTES + OPTIMIZACIÓN auth_rls_initplan
-- Fecha: 2026-12-05
-- Garantía: 100% aditiva / equivalente en permisos, sin cambios funcionales.
-- ============================================================================

-- 1. Crear los 4 índices de llaves foráneas detectados por Performance Advisor
CREATE INDEX IF NOT EXISTS idx_favoritos_promocion_id
    ON public.favoritos (promocion_id);

CREATE INDEX IF NOT EXISTS idx_promociones_analytics_usuario_id
    ON public.promociones_analytics (usuario_id);

CREATE INDEX IF NOT EXISTS idx_institucion_publicaciones_moderado_por
    ON public.institucion_publicaciones (moderado_por);

CREATE INDEX IF NOT EXISTS idx_coe_config_institucion_id
    ON public.coe_config (institucion_id);

-- 2. Optimizar las 8 políticas RLS `auth_rls_initplan` reemplazando auth.uid()
--    por (SELECT auth.uid()) para evaluación única por consulta (initPlan).

-- 2a. chat_history
DROP POLICY IF EXISTS "Usuarios pueden insertar su propio historial de chat" ON public.chat_history;
CREATE POLICY "Usuarios pueden insertar su propio historial de chat"
    ON public.chat_history
    FOR INSERT
    TO public
    WITH CHECK ((SELECT auth.uid()) = user_id);

-- 2b. comercios
DROP POLICY IF EXISTS "Aislamiento de Camaras" ON public.comercios;
CREATE POLICY "Aislamiento de Camaras"
    ON public.comercios
    FOR SELECT
    TO public
    USING (
        ((SELECT auth.uid()) = id)
        OR ((SELECT auth.uid()) IN (
            SELECT profiles.id FROM public.profiles WHERE profiles.rol = 'ADMIN'::user_role
        ))
        OR ((SELECT auth.uid()) = (
            SELECT profiles.titular_id FROM public.profiles WHERE profiles.id = comercios.id
        ))
    );

-- 2c. favoritos (3 políticas)
DROP POLICY IF EXISTS "Los usuarios pueden ver sus propios favoritos" ON public.favoritos;
CREATE POLICY "Los usuarios pueden ver sus propios favoritos"
    ON public.favoritos
    FOR SELECT
    TO public
    USING ((SELECT auth.uid()) = usuario_id);

DROP POLICY IF EXISTS "Los usuarios pueden insertar sus propios favoritos" ON public.favoritos;
CREATE POLICY "Los usuarios pueden insertar sus propios favoritos"
    ON public.favoritos
    FOR INSERT
    TO public
    WITH CHECK ((SELECT auth.uid()) = usuario_id);

DROP POLICY IF EXISTS "Los usuarios pueden eliminar sus propios favoritos" ON public.favoritos;
CREATE POLICY "Los usuarios pueden eliminar sus propios favoritos"
    ON public.favoritos
    FOR DELETE
    TO public
    USING ((SELECT auth.uid()) = usuario_id);

-- 2d. promociones_analytics
DROP POLICY IF EXISTS "Comercios pueden ver sus analytics" ON public.promociones_analytics;
CREATE POLICY "Comercios pueden ver sus analytics"
    ON public.promociones_analytics
    FOR SELECT
    TO public
    USING ((SELECT auth.uid()) = comercio_id);

-- 2e. push_tokens (2 políticas)
DROP POLICY IF EXISTS "Users manage own push_tokens" ON public.push_tokens;
CREATE POLICY "Users manage own push_tokens"
    ON public.push_tokens
    FOR ALL
    TO public
    USING (((SELECT auth.uid()) = usuario_id) OR public.is_admin());

DROP POLICY IF EXISTS "push_tokens_owner_insert" ON public.push_tokens;
CREATE POLICY "push_tokens_owner_insert"
    ON public.push_tokens
    FOR INSERT
    TO public
    WITH CHECK ((SELECT auth.uid()) = usuario_id);
