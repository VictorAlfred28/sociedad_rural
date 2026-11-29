import json
import logging
from datetime import datetime
from typing import Optional
import pytz
import firebase_admin
from firebase_admin import messaging

from core.database import supabase

logger = logging.getLogger(__name__)


def enviar_notificacion_push_inapp(
    usuario_id: str,
    titulo: str,
    mensaje: str,
    link_url: Optional[str] = None,
    evento_id: Optional[str] = None,
    tipo: Optional[str] = None,
):
    """
    Función utilitaria (interna) para enviar una notificación In-App y Push (vía FCM) a un usuario.
    Incluye soporte para sonido y limpieza de tokens de Firebase inválidos.
    """
    try:
        notif_data = {
            "usuario_id": usuario_id,
            "titulo": titulo,
            "mensaje": mensaje,
            "link_url": link_url,
            "leido": False,
            "fecha": datetime.now(
                pytz.timezone("America/Argentina/Buenos_Aires")
            ).isoformat(),
        }
        if tipo:
            notif_data["tipo"] = tipo
        if evento_id:
            notif_data["evento_id"] = evento_id

        if evento_id:
            exists = (
                supabase.table("notificaciones")
                .select("id")
                .eq("usuario_id", usuario_id)
                .eq("evento_id", evento_id)
                .limit(1)
                .execute()
            )
            if exists.data:
                logger.info({
                    "event": "push_inapp_skipped_duplicate",
                    "usuario_id": usuario_id,
                    "evento_id": evento_id,
                })
                return

        supabase.table("notificaciones").insert(notif_data).execute()

        try:
            profile_res = (
                supabase.table("profiles")
                .select("sonido_notificaciones_habilitado")
                .eq("id", usuario_id)
                .execute()
            )
            sound_enabled = (
                profile_res.data[0]["sonido_notificaciones_habilitado"]
                if profile_res.data
                else True
            )
        except Exception as e:
            logger.error(f"Error obteniendo preferencia de sonido: {e}")
            sound_enabled = True

        tokens_res = (
            supabase.table("push_tokens")
            .select("token")
            .eq("usuario_id", usuario_id)
            .execute()
        )
        push_tokens = [t["token"] for t in tokens_res.data] if tokens_res.data else []

        if push_tokens:
            try:
                firebase_admin.get_app()

                data_payload = {
                    "link_url": link_url or "/",
                    "sound_enabled": "true" if sound_enabled else "false",
                    "sound_file": "notification.mp3",
                }
                if evento_id:
                    data_payload["evento_id"] = str(evento_id)

                push_message = messaging.MulticastMessage(
                    notification=messaging.Notification(
                        title=titulo,
                        body=mensaje,
                    ),
                    data=data_payload,
                    android=messaging.AndroidConfig(
                        priority="high",
                        notification=(
                            messaging.AndroidNotification(
                                sound="notification" if sound_enabled else None,
                                channel_id="high_importance_channel",
                            )
                            if sound_enabled
                            else None
                        ),
                    ),
                    apns=messaging.APNSConfig(
                        payload=(
                            messaging.APNSPayload(
                                aps=messaging.Aps(
                                    sound="notification.mp3" if sound_enabled else None,
                                    badge=1,
                                )
                            )
                            if sound_enabled
                            else None
                        )
                    ),
                    tokens=push_tokens,
                )
                response = messaging.send_each_for_multicast(push_message)

                tokens_invalidos = []
                for idx, res in enumerate(response.responses):
                    if not res.success:
                        error_code = getattr(res.exception, "code", None)
                        if error_code in [
                            "registration-token-not-registered",
                            "invalid-argument",
                            "invalid-registration-token",
                        ]:
                            tokens_invalidos.append(push_tokens[idx])

                if tokens_invalidos:
                    supabase.table("push_tokens").delete().in_("token", tokens_invalidos).execute()

                logger.info({
                    "event": "push_notification_sent",
                    "success": response.success_count,
                    "failure": response.failure_count,
                    "tokens_limpiados": len(tokens_invalidos),
                    "usuario_id": usuario_id,
                })

            except ValueError:
                logger.info(json.dumps({
                    "event": "push_skipped_firebase_not_init",
                    "usuario_id": usuario_id,
                }))
            except Exception as e:
                logger.error(json.dumps({
                    "event": "push_notification_error",
                    "usuario_id": usuario_id,
                    "error": str(e),
                }))

    except Exception as e:
        logger.error(json.dumps({
            "event": "enviar_notificacion_general_error",
            "usuario_id": usuario_id,
            "error": str(e),
        }))


def enviar_push_segmentado(
    titulo: str,
    mensaje: str,
    link_url: Optional[str] = None,
    municipio: Optional[str] = None,
    tipo_socio: Optional[str] = None,
) -> dict:
    """
    Envía notificaciones push segmentadas por municipio y/o tipo_socio.
    Filtra siempre por estado=APROBADO. Sin filtros = todos los aprobados.
    """
    try:
        query = supabase.table("profiles").select("id").eq("estado", "APROBADO")
        if municipio:
            query = query.eq("municipio", municipio)
        if tipo_socio:
            query = query.eq("tipo_socio", tipo_socio)

        users_res = query.execute()
        usuarios = users_res.data or []

        logger.info({
            "event": "push_segmentado_dispatch",
            "total_users": len(usuarios),
            "filtros": {"municipio": municipio, "tipo_socio": tipo_socio},
        })

        for u in usuarios:
            enviar_notificacion_push_inapp(
                usuario_id=u["id"],
                titulo=titulo,
                mensaje=mensaje,
                link_url=link_url or "/",
            )

        return {"ok": True, "total_enviados": len(usuarios)}
    except Exception as e:
        logger.error({
            "event": "push_segmentado_error",
            "error": str(e),
        })
        return {"ok": False, "error": str(e)}


def notificar_admins_nuevo_registro(nombre: str, tipo_usuario: str):
    """Inserta una notificación para todos los administradores ante un nuevo registro."""
    try:
        admins = supabase.table("profiles").select("id").eq("rol", "ADMIN").execute()
        if not admins.data:
            return

        titulo = f"Nuevo Registro: {tipo_usuario.capitalize()}"
        mensaje = f"Se ha registrado un nuevo {tipo_usuario.lower()}: {nombre}. Requiere revisión para aprobación."

        for admin in admins.data:
            enviar_notificacion_push_inapp(
                usuario_id=admin["id"],
                titulo=titulo,
                mensaje=mensaje,
                link_url="/admin",
                tipo="admin",
            )
    except Exception as e:
        logger.error(f"Error notificando admins: {e}")
