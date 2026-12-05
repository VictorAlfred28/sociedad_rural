import os
import secrets
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
import pytz
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status

from core.config import TZ_ARGENTINA
from core.database import supabase
from core.rate_limit import limiter
from core.security import get_current_user, get_current_admin, _get_user_from_bearer, invalidate_auth_cache, is_root_admin
from services.audit_service import registrar_auditoria
from services.password_reset_notification_service import (
    enviar_aviso_reset_password,
    obtener_destinatario_reset_password,
)
from services.push_service import enviar_notificacion_push_inapp, enviar_push_segmentado
from schemas.auth import ForgotPasswordRequest, ResetPasswordRequest
from schemas.soporte import UpdateSupportNoteRequest
from schemas.notificaciones import PreferenciaSonidoRequest, PushSegmentadoRequest, PushTokenRequest

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Notificaciones"])


@router.post("/api/notificar-olvido-password")
@limiter.limit("3/minute")
def notificar_olvido_password(
    req: ForgotPasswordRequest, request: Request, background_tasks: BackgroundTasks
):
    """
    Registra una solicitud de recuperación de contraseña y notifica a todos los administradores.
    """
    try:
        identificador = req.identificador.strip()

        # 1. Buscar el perfil del usuario que solicita
        profile_res = None
        if "@" in identificador:
            profile_res = (
                supabase.table("profiles")
                .select("id, email, nombre_apellido, dni")
                .eq("email", identificador)
                .execute()
            )
        else:
            profile_res = (
                supabase.table("profiles")
                .select("id, email, nombre_apellido, dni")
                .eq("dni", identificador)
                .execute()
            )

        if not profile_res.data:
            # Por seguridad, mensaje genérico
            return {
                "message": "Si el usuario existe, el administrador ha sido notificado."
            }

        perfil = profile_res.data[0]

        # 2. Registrar la solicitud en notificaciones
        notif_data = {
            "usuario_id": perfil["id"],
            "tipo": "OLVIDO_PASSWORD",
            "titulo": "Recuperación de Contraseña",
            "mensaje": f"El usuario {perfil['nombre_apellido']} (DNI: {perfil['dni']}) solicita restablecer su contraseña.",
            "estado": "PENDIENTE",
            "metadata": {"email": perfil["email"]},
        }

        supabase.table("notificaciones").insert(notif_data).execute()

        # 3. Notificar a todos los administradores (In-App y Push)
        # Buscamos todos los perfiles con rol ADMIN
        admins_res = (
            supabase.table("profiles").select("id").eq("rol", "ADMIN").execute()
        )
        if admins_res.data:
            for admin in admins_res.data:
                background_tasks.add_task(
                    enviar_notificacion_push_inapp,
                    usuario_id=admin["id"],
                    titulo="Solicitud de Soporte 🔑",
                    mensaje=f"{perfil['nombre_apellido']} olvidó su contraseña.",
                    link_url="/admin",  # O una sección específica si la creamos
                )

        return {
            "message": "Solicitud enviada correctamente. Un administrador procesará tu pedido a la brevedad."
        }

    except Exception as e:
        logger.error(f"Error en notificar_olvido_password: {str(e)}")
        raise HTTPException(
            status_code=500, detail="No pudimos procesar tu solicitud en este momento. Intenta nuevamente o contacta a un administrador."
        )


@router.get("/api/admin/notificaciones-soporte")
def get_support_notifications(tab: Optional[str] = "pendientes", admin_user=Depends(get_current_admin)):
    """Retorna las notificaciones de soporte para el administrador, filtradas por estado"""
    try:
        estado_filter = "PENDIENTE"
        if tab == "resueltos":
            estado_filter = "RESUELTO"
        elif tab == "archivados":
            estado_filter = "ARCHIVADO"

        # 1. Query principal sin join (siempre funciona, independiente de FK config en PostgREST)
        query = supabase.table("notificaciones").select("*").in_("tipo", ["admin", "OLVIDO_PASSWORD"]).eq("estado", estado_filter).is_("deleted_at", "null")
        res = query.order("fecha", desc=True).execute()
        notificaciones = res.data or []

        if not notificaciones:
            return {"notificaciones": []}

        # 2. Enriquecer con datos de profiles en memoria (evita dependencia de FK en PostgREST)
        user_ids = list({n["usuario_id"] for n in notificaciones if n.get("usuario_id")})
        profiles_map: dict = {}

        if user_ids:
            try:
                prof_res = (
                    supabase.table("profiles")
                    .select("id, nombre_apellido, dni, email, rol")
                    .in_("id", user_ids)
                    .execute()
                )
                profiles_map = {p["id"]: p for p in (prof_res.data or [])}
            except Exception as prof_err:
                logger.warning(f"[notificaciones-soporte] No se pudo enriquecer con profiles: {prof_err}")

        # 3. Combinar resultados
        for n in notificaciones:
            uid = n.get("usuario_id")
            n["profiles"] = profiles_map.get(uid) if uid else None

        return {"notificaciones": notificaciones}

    except Exception as e:
        logger.error({
            "event": "admin_notifications_error",
            "error": str(e)
        })
        return {"notificaciones": []}



@router.put("/api/admin/notificaciones-soporte/{notif_id}/resolver")
def resolve_support_notification(notif_id: str, admin_user=Depends(get_current_admin)):
    """Marca una notificación de soporte como resuelta"""
    try:
        supabase.table("notificaciones").update(
            {
                "estado": "RESUELTO", 
                "resolved_at": datetime.now().isoformat(),
                "admin_resolvio_id": admin_user.id
            }
        ).eq("id", notif_id).execute()
        return {"message": "Solicitud marcada como resuelta"}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")

@router.put("/api/admin/notificaciones-soporte/{notif_id}/archivar")
def archivar_support_notification(notif_id: str, admin_user=Depends(get_current_admin)):
    """Marca una notificación de soporte como archivada"""
    try:
        supabase.table("notificaciones").update(
            {
                "estado": "ARCHIVADO", 
                "archivado_at": datetime.now().isoformat()
            }
        ).eq("id", notif_id).execute()
        return {"message": "Solicitud archivada"}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")

@router.delete("/api/admin/notificaciones-soporte/{notif_id}")
def delete_support_notification(notif_id: str, admin_user=Depends(get_current_admin)):
    """Realiza un borrado lógico de una notificación de soporte"""
    try:
        supabase.table("notificaciones").update(
            {
                "deleted_at": datetime.now().isoformat(),
                "deleted_by": admin_user.id
            }
        ).eq("id", notif_id).execute()
        return {"message": "Solicitud eliminada correctamente"}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.post("/api/admin/notificaciones-soporte/{notif_id}/reset-password")
def admin_reset_password(
    notif_id: str,
    req: ResetPasswordRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """
    Permite a un administrador resetear la contraseña de un usuario que lo solicitó.
    1. Obtiene el usuario_id desde la notificación.
    2. Actualiza la contraseña en Supabase Auth.
    3. Marca la notificación como RESUELTO.
    4. Registra en auditoría.
    """
    try:
        # 1. Obtener la notificación
        notif_res = (
            supabase.table("notificaciones")
            .select("*")
            .eq("id", notif_id)
            .execute()
        )
        if not notif_res.data:
            raise HTTPException(status_code=404, detail="Notificación no encontrada")

        notif = notif_res.data[0]
        user_id = notif.get("usuario_id")

        if not user_id:
            raise HTTPException(
                status_code=400,
                detail="La notificación no tiene un usuario_id asociado",
            )

        # Protección del Administrador Raíz también vía Centro de Soporte
        target_prof_res = (
            supabase.table("profiles")
            .select("id, email, rol, estado, es_admin_raiz")
            .eq("id", user_id)
            .execute()
        )
        target_prof = target_prof_res.data[0] if target_prof_res.data else None
        if is_root_admin(user_id, target_prof) and str(admin_user.id) != str(user_id):
            raise HTTPException(
                status_code=403,
                detail="El Administrador Raíz está protegido y su contraseña no puede ser restablecida por otro usuario.",
            )

        new_password = req.new_password if req.new_password else "SRNC2026!"
        if len(new_password) < 6:
            raise HTTPException(
                status_code=400,
                detail="La contraseña debe tener al menos 6 caracteres.",
            )

        # 2. Actualizar contraseña en Auth (usando admin privilegios)
        try:
            supabase.auth.admin.update_user_by_id(
                user_id, {"password": new_password, "email_confirm": True}
            )

            # Forzar cambio obligatorio de contraseña en el próximo ingreso
            supabase.table("profiles").update(
                {"password_changed": False, "must_change_password": True}
            ).eq("id", user_id).execute()
            invalidate_auth_cache(user_id)

        except Exception as auth_err:
            raise HTTPException(
                status_code=400,
                detail=f"Error actualizando contraseña en Auth: {str(auth_err)}",
            )

        # 3. Resolver notificación
        supabase.table("notificaciones").update(
            {"estado": "RESUELTO", "resolved_at": datetime.now().isoformat()}
        ).eq("id", notif_id).execute()

        # 4. Programar avisos automáticos por Email HTML y WhatsApp
        destinatario = obtener_destinatario_reset_password(user_id)
        background_tasks.add_task(
            enviar_aviso_reset_password,
            user_id=user_id,
            temporary_password=new_password,
            origen="centro_soporte",
            actor_id=admin_user.id,
            actor_email=admin_user.email,
            destinatario_precargado=destinatario,
        )

        # 5. Auditoría
        user_email = (target_prof or {}).get("email") or destinatario.get("email") or "unknown"

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="RESET_PASSWORD_ADMIN",
            tabla="auth.users",
            registro_id=user_id,
            datos_anteriores={"notif_id": notif_id},
            datos_nuevos={
                "user_email": user_email,
                "status": "Password Reseteado por Admin",
            },
            modulo="Soporte",
            request=request,
        )

        return {
            "message": "Contraseña actualizada exitosamente y solicitud resuelta.",
            "temporary_password": new_password,
            "notificacion_email_programada": bool(destinatario.get("email")),
            "notificacion_whatsapp_programada": bool(destinatario.get("telefono_contacto")),
        }

    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.put("/api/admin/notificaciones-soporte/{notif_id}/nota")
def update_support_note(
    notif_id: str, req: UpdateSupportNoteRequest, admin_user=Depends(get_current_admin)
):
    """Actualiza la nota interna en el metadata de una notificación"""
    try:
        # Recuperar metadata actual
        notif_res = (
            supabase.table("notificaciones")
            .select("metadata")
            .eq("id", notif_id)
            .execute()
        )
        if not notif_res.data:
            raise HTTPException(status_code=404, detail="Notificación no encontrada")

        metadata = notif_res.data[0].get("metadata") or {}
        metadata["nota"] = req.nota

        supabase.table("notificaciones").update({"metadata": metadata}).eq(
            "id", notif_id
        ).execute()
        return {"message": "Nota actualizada correctamente"}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# ── ENDPOINTS DE NOTIFICACIONES Y FCM ───────────────────────────────────────
# NOTA: El registro completo de push tokens (con deduplicación, reasignación y
# límite de dispositivos) está implementado al final del archivo en /api/push-tokens.


@router.get("/api/notificaciones")
def get_user_notifications(limit: int = 50, current_user=Depends(get_current_user)):
    """Obtiene las notificaciones in-app del usuario conectado"""
    try:
        response = (
            supabase.table("notificaciones")
            .select("*")
            .eq("usuario_id", current_user.id)
            .order("fecha", desc=True)
            .limit(limit)
            .execute()
        )

        # Conteo de no leídas
        no_leidas = sum(1 for n in response.data if not n.get("leido", True))

        return {"notificaciones": response.data, "no_leidas": no_leidas}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.put("/api/notificaciones/marcar-leidas")
def mark_notifications_read(current_user=Depends(get_current_user)):
    """Marca todas las notificaciones del usuario como leídas (o saca la bolita roja)"""
    try:
        supabase.table("notificaciones").update({"leido": True}).eq(
            "usuario_id", current_user.id
        ).eq("leido", False).execute()

        return {"message": "Notificaciones marcadas como leídas"}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.put("/api/notificaciones/{notif_id}/leer")
def mark_notification_read(notif_id: str, current_user=Depends(get_current_user)):
    try:
        supabase.table("notificaciones").update({"leido": True}).eq(
            "id", notif_id
        ).eq("usuario_id", current_user.id).execute()
        return {"message": "OK"}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.delete("/api/notificaciones/{notif_id}")
def delete_notification(notif_id: str, current_user=Depends(get_current_user)):
    try:
        supabase.table("notificaciones").delete().eq(
            "id", notif_id
        ).eq("usuario_id", current_user.id).execute()
        return {"message": "OK"}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.put("/api/preferencias/sonido")
def update_sound_preference(
    req: PreferenciaSonidoRequest, current_user=Depends(get_current_user)
):
    """Actualiza la preferencia de sonido para notificaciones del usuario"""
    try:
        # Actualizar en la tabla profiles
        supabase.table("profiles").update(
            {"sonido_notificaciones_habilitado": req.sonido_habilitado}
        ).eq("id", current_user.id).execute()

        return {
            "message": "Preferencia de sonido actualizada",
            "sonido_habilitado": req.sonido_habilitado,
        }
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


# (Helpers push/in-app migrados a services/push_service.py)

@router.post("/api/admin/push-segmentado", status_code=200)
def admin_push_segmentado(
    req: PushSegmentadoRequest,
    admin_user=Depends(get_current_admin),
):
    """
    Envía un push segmentado desde el panel admin.
    Filtros opcionales: municipio, tipo_socio.
    Sin filtros: todos los socios APROBADOS.
    """
    result = enviar_push_segmentado(
        titulo=req.titulo,
        mensaje=req.mensaje,
        link_url=req.link_url,
        municipio=req.municipio,
        tipo_socio=req.tipo_socio,
    )
    if not result["ok"]:
        raise HTTPException(status_code=500, detail=result.get("error", "Error desconocido"))
    return result


@router.post("/api/notificaciones/test")
def test_send_notification(current_user=Depends(get_current_admin)):
    """Endpoint de QA: Manda una notificación in-app y push al propio admin logueado"""
    enviar_notificacion_push_inapp(
        usuario_id=current_user.id,
        titulo="Notificación de Prueba 🚀",
        mensaje="Si ves esto, las notificaciones in-app y Push están funcionando correctamente en tu dispositivo.",
        link_url="/",
    )
    return {"message": "Notificación disparada."}


# ─────────────────────────────────────────────────────────────────────────────
# ── PUSH TOKENS: Registro de tokens FCM (Android / Web) ──────────────────────
# ─────────────────────────────────────────────────────────────────────────────

def _register_push_token(user_id: str, token_value: str, plataforma: str) -> dict:
    """
    Lógica de negocio para registrar/actualizar un token FCM.
    - Upsert por token (conflict en columna token): evita duplicados absolutos.
    - Si el token ya existe para otro user, lo reasigna (device cambió de cuenta).
    - Actualiza created_at (last_used) para mantenerlo vivo.
    - Limpieza automática de tokens viejos (> 30 días).
    - Limita a 5 dispositivos por usuario.
    """
    plataforma = (plataforma or "android").lower()
    if plataforma not in ("android", "web", "ios"):
        plataforma = "android"

    # 0. Limpieza automática global (tokens inactivos por > 30 días)
    try:
        thirty_days_ago = (datetime.utcnow() - timedelta(days=30)).isoformat()
        supabase.table("push_tokens").delete().lt("created_at", thirty_days_ago).execute()
    except Exception as e:
        logger.error({
            "event": "push_token_cleanup_error",
            "error": str(e)
        })

    # 1 y 2. UPSERT por token para evitar duplicaciones
    upsert_res = (
        supabase.table("push_tokens")
        .upsert(
            {
                "usuario_id": user_id,
                "token": token_value,
                "plataforma": plataforma,
                "created_at": datetime.utcnow().isoformat()
            },
            on_conflict="token"
        )
        .execute()
    )
    new_id = upsert_res.data[0]["id"] if upsert_res.data else None

    logger.info({
        "event": "push_token_upsert",
        "user_id": user_id,
        "status": "ok"
    })

    # 3. Cap de dispositivos: máx 5 por usuario (FIFO — elimina el más antiguo)
    all_tokens = (
        supabase.table("push_tokens")
        .select("id, created_at")
        .eq("usuario_id", user_id)
        .order("created_at", desc=False)
        .execute()
    )
    if all_tokens.data and len(all_tokens.data) > 5:
        oldest_ids = [r["id"] for r in all_tokens.data[: len(all_tokens.data) - 5]]
        supabase.table("push_tokens").delete().in_("id", oldest_ids).execute()
        logger.info({
            "event": "push_token_rotation",
            "user_id": user_id,
            "deleted_count": len(oldest_ids)
        })

    return {"status": "registered", "token_id": new_id}


@router.post("/api/push-tokens", status_code=200)
@limiter.limit("30/minute")
def register_push_token(
    payload: PushTokenRequest,
    request: Request,
):
    """
    Registra un token FCM. Requiere JWT válido en Authorization header.
    Llamado desde el frontend (web y Android vía Capacitor).
    """
    authorization = request.headers.get("Authorization")
    user_id = _get_user_from_bearer(authorization)

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de sesión inválido o ausente.",
        )

    if not payload.token or len(payload.token) < 20:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Token FCM inválido.",
        )

    try:
        result = _register_push_token(user_id, payload.token, payload.plataforma or "android")
        return {"ok": True, **result}
    except Exception as e:
        logger.error(f"[PUSH_TOKEN] Error inesperado: {e}")
        raise HTTPException(status_code=500, detail="Error al registrar token push.")


@router.post("/api/push/register-token", status_code=200)
@limiter.limit("30/minute")
def register_push_token_alias(
    payload: PushTokenRequest,
    request: Request,
):
    """
    Alias de /api/push-tokens para compatibilidad con CapacitorUI.tsx.
    Misma lógica — delega internamente.
    """
    authorization = request.headers.get("Authorization")
    user_id = _get_user_from_bearer(authorization)

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de sesión inválido o ausente.",
        )

    if not payload.token or len(payload.token) < 20:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Token FCM inválido.",
        )

    try:
        result = _register_push_token(user_id, payload.token, payload.plataforma or "android")
        return {"ok": True, **result}
    except Exception as e:
        logger.error(f"[PUSH_TOKEN] Error inesperado (alias): {e}")
        raise HTTPException(status_code=500, detail="Error al registrar token push.")


@router.delete("/api/push-tokens", status_code=200)
@limiter.limit("10/minute")
def unregister_push_token(
    payload: PushTokenRequest,
    request: Request,
):
    """
    Elimina un token FCM (logout / desactivar notificaciones).
    Requiere JWT válido.
    """
    authorization = request.headers.get("Authorization")
    user_id = _get_user_from_bearer(authorization)

    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No autorizado.")

    try:
        supabase.table("push_tokens").delete().eq("token", payload.token).eq("usuario_id", user_id).execute()
        logger.info(f"[PUSH_TOKEN] Token eliminado para user {user_id}.")
        return {"ok": True, "status": "deleted"}
    except Exception as e:
        logger.error(f"[PUSH_TOKEN] Error al eliminar token: {e}")
        raise HTTPException(status_code=500, detail="Error al eliminar token push.")


# ─────────────────────────────────────────────────────────────────────────────
# RUTAS PARA OFERTAS / PROMOCIONES (PANEL COMERCIO)
# ─────────────────────────────────────────────────────────────────────────────
