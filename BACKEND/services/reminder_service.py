import os
import logging
from datetime import datetime, timedelta, date, timezone
from typing import Optional
from firebase_admin import messaging

from core.config import TZ_ARGENTINA, EMAILS_EXCLUIDOS_MORA
from core.database import supabase
from core.security import is_exempt_from_billing_restrictions
from services.whatsapp_service import enviar_whatsapp

logger = logging.getLogger(__name__)


def business_days_between(start_date, end_date) -> int:
    """Calcula días hábiles entre dos fechas (excluye sábados y domingos)."""
    if start_date > end_date:
        return 0
    days = (end_date - start_date).days
    business_days = 0
    for i in range(days + 1):
        day = start_date + timedelta(days=i)
        if day.weekday() < 5:  # 0=Lunes, 4=Viernes
            business_days += 1
    return max(0, business_days - 1)


# =============================================================================
# MÓDULO: RECORDATORIOS INTELIGENTES DE PAGO
# Sistema multichannel: WhatsApp + Push + In-App
# Lógica: socios con 40+ días registrados sin pago aprobado
# Anti-spam: cooldown configurable por canal (default 7 días)
# =============================================================================

# ── Constantes configurables ─────────────────────────────────────────────────
REMINDER_DIAS_DESDE_REGISTRO = 40      # días mínimos desde registro para recordar
REMINDER_COOLDOWN_DIAS = 7             # días de espera entre recordatorios del mismo canal
REMINDER_EXCLUIR_ESTADOS = frozenset({"SUSPENDIDO", "RECHAZADO"})  # no recordar a estos

# Link de pago institucional (frontend)
FRONTEND_URL = os.getenv("FRONTEND_URL", "https://sociedadruraldelnorte.agentech.ar")
PAYMENT_LINK = f"{FRONTEND_URL}/cuotas"


def _reminder_en_cooldown(user_id: str, canal: str, tipo_reminder: str = "MORA_40") -> bool:
    """
    Devuelve True si el usuario ya recibió un recordatorio por este canal y tipo
    dentro del período de cooldown (REMINDER_COOLDOWN_DIAS).
    Consulta la tabla payment_reminder_logs.
    """
    try:
        cutoff = (datetime.now(TZ_ARGENTINA) - timedelta(days=REMINDER_COOLDOWN_DIAS)).isoformat()
        res = (
            supabase.table("payment_reminder_logs")
            .select("id")
            .eq("user_id", user_id)
            .eq("canal", canal)
            .eq("tipo_reminder", tipo_reminder)
            .eq("resultado", "enviado")
            .gte("created_at", cutoff)
            .limit(1)
            .execute()
        )
        return bool(res.data)
    except Exception as e:
        logger.error(f"[REMINDER] Error verificando cooldown {user_id}/{canal}/{tipo_reminder}: {e}")
        return False  # ante la duda, no bloquear


def _registrar_log_reminder(
    user_id: str,
    canal: str,
    resultado: str,
    mensaje: str = "",
    motivo_omision: str = "",
    tipo_reminder: str = "MORA_40",
):
    """Persiste el resultado del intento de envío en payment_reminder_logs."""
    try:
        supabase.table("payment_reminder_logs").insert({
            "user_id": user_id,
            "canal": canal,
            "resultado": resultado,
            "tipo_reminder": tipo_reminder,
            "mensaje": mensaje[:1000] if mensaje else "",
            "motivo_omision": motivo_omision,
        }).execute()
    except Exception as e:
        logger.error(f"[REMINDER] Error guardando log {user_id}/{canal}: {e}")


def _detectar_socios_sin_pago() -> list[dict]:
    """
    Retorna lista de socios Y empleados comerciales activos que:
    - Tienen 40+ días (MORA_40) o exactamente 29 días (PRE_VENCIMIENTO_30) desde created_at
    - NO tienen ningún pago en estado APROBADO
    - NO tienen comprobante pendiente de revisión (REVISION)
    - NO están SUSPENDIDOS ni RECHAZADOS
    Incluye: rol=SOCIO + es_empleado_comercial=True y activo_empleado=True.
    """
    try:
        # Detectamos perfiles desde el día 29 en adelante para evaluar en memoria.
        fecha_limite = (
            datetime.now(TZ_ARGENTINA) - timedelta(days=29)
        ).isoformat()

        # Socios Y empleados comerciales activos registrados hace al menos 29 días
        perfiles_res = (
            supabase.table("profiles")
            .select(
                "id, nombre_apellido, telefono, email, estado, created_at, rol, "
                "es_empleado_comercial, activo_empleado, es_admin_raiz, numero_socio"
            )
            .in_("estado", ["APROBADO", "PENDIENTE"])
            .lt("created_at", fecha_limite)
            .execute()
        )
        # Filtrar: SOCIOs normales + EMPLEADOS COMERCIALES activos
        perfiles = [
            p for p in (perfiles_res.data or [])
            if p.get("rol") == "SOCIO"
            or (p.get("es_empleado_comercial") and p.get("activo_empleado", True))
        ]

        socios_sin_pago = []
        now_utc = datetime.now(timezone.utc)

        for p in perfiles:
            if is_exempt_from_billing_restrictions(p.get("id"), profile=p):
                continue
                
            uid = p["id"]

            # Excluir estados bloqueantes
            if p.get("estado") in REMINDER_EXCLUIR_ESTADOS:
                continue
                
            # Calcular días registrados exactos
            created_at_str = p.get("created_at")
            if not created_at_str:
                continue
                
            created_at_dt = datetime.fromisoformat(created_at_str.replace("Z", "+00:00"))
            dias_registrado = (now_utc - created_at_dt).days

            if dias_registrado >= REMINDER_DIAS_DESDE_REGISTRO:
                p["tipo_reminder"] = "MORA_40"
            elif dias_registrado == 29:
                p["tipo_reminder"] = "PRE_VENCIMIENTO_30"
            else:
                continue # Días entre 30 y 39 no reciben mensaje nuevo

            # Verificar si tiene algún pago confirmado (PAGADO en prod; APROBADO por compatibilidad)
            pago_aprobado = (
                supabase.table("pagos_cuotas")
                .select("id")
                .eq("socio_id", uid)
                .in_("estado_pago", ["PAGADO", "APROBADO"])
                .limit(1)
                .execute()
            )
            if pago_aprobado.data:
                continue  # ya pagó, no recordar

            # Verificar si tiene comprobante en revisión (no molestar mientras espera validación)
            en_revision = (
                supabase.table("pagos_cuotas")
                .select("id")
                .eq("socio_id", uid)
                .in_("estado_pago", ["PENDIENTE_VALIDACION", "REVISION"])
                .limit(1)
                .execute()
            )
            if en_revision.data:
                continue  # esperando aprobación, no molestar

            socios_sin_pago.append(p)

        return socios_sin_pago

    except Exception as e:
        logger.error(f"[REMINDER] Error detectando socios sin pago: {e}")
        return []


def _construir_mensaje_whatsapp(nombre: str, tipo_reminder: str = "MORA_40") -> str:
    """Genera el mensaje WhatsApp institucional, diferenciando PREVENTIVO y MORA."""
    nombre_corto = nombre.split()[0] if nombre else "Estimado/a socio/a"
    
    if tipo_reminder == "PRE_VENCIMIENTO_30":
        return (
            f"Hola {nombre_corto} 👋\n\n"
            f"Te recordamos que mañana se cumplirán 30 días desde tu registro como socio de *Sociedad Rural Del Norte De Corrientes*.\n\n"
            f"Actualmente tu cuota aún figura pendiente de pago.\n\n"
            f"Contás con un plazo adicional de 10 días para regularizarla y evitar restricciones o bloqueos preventivos de tu cuenta y beneficios.\n\n"
            f"📲 Podés realizar el pago desde aquí:\n"
            f"{PAYMENT_LINK}\n\n"
            f"Si ya abonaste o enviaste comprobante, podés ignorar este mensaje.\n\n"
            f"Muchas gracias 🤝\n"
            f"_Sociedad Rural Del Norte De Corrientes_"
        )
    else:
        return (
            f"Hola {nombre_corto} 👋\n\n"
            f"Te recordamos que tu cuota de socio de *Sociedad Rural Del Norte De Corrientes* "
            f"aún figura como pendiente.\n\n"
            f"Para mantener activos tus beneficios y el acceso completo al portal, "
            f"te pedimos que regularices tu pago.\n\n"
            f"📲 Podés abonar desde el portal:\n"
            f"{PAYMENT_LINK}\n\n"
            f"Si ya realizaste el pago, podés subir tu comprobante desde la misma sección "
            f"o ignorar este mensaje.\n\n"
            f"¡Muchas gracias! 🤝\n"
            f"_Sociedad Rural Del Norte De Corrientes_"
        )


def _procesar_recordatorio_socio(socio: dict) -> dict:
    """
    Procesa los 3 canales de recordatorio para un socio.
    Respeta cooldowns individuales por canal.
    Retorna dict con resultado por canal.
    """
    uid = socio["id"]
    nombre = socio.get("nombre_apellido", "Socio")
    telefono = socio.get("telefono", "")
    tipo_reminder = socio.get("tipo_reminder", "MORA_40")
    resultado = {"user_id": uid, "nombre": nombre, "whatsapp": "omitido", "push": "omitido", "inapp": "omitido"}

    # ── Canal 1: WhatsApp ───────────────────────────────────────────────
    if telefono and not _reminder_en_cooldown(uid, "whatsapp", tipo_reminder):
        try:
            mensaje_wa = _construir_mensaje_whatsapp(nombre, tipo_reminder)
            enviado_ok = enviar_whatsapp(telefono, mensaje_wa)
            if enviado_ok:
                _registrar_log_reminder(uid, "whatsapp", "enviado", mensaje_wa, tipo_reminder=tipo_reminder)
                resultado["whatsapp"] = "enviado"
            else:
                _registrar_log_reminder(uid, "whatsapp", "fallido", motivo_omision="fallo_evolution_api", tipo_reminder=tipo_reminder)
                resultado["whatsapp"] = "fallido"
        except Exception as e:
            _registrar_log_reminder(uid, "whatsapp", "fallido", motivo_omision=str(e), tipo_reminder=tipo_reminder)
            resultado["whatsapp"] = "fallido"
    elif not telefono:
        _registrar_log_reminder(uid, "whatsapp", "omitido", motivo_omision="sin_telefono", tipo_reminder=tipo_reminder)
    else:
        resultado["whatsapp"] = "cooldown"

    # ── Canal 2: Push Notification ──────────────────────────────────────
    if not _reminder_en_cooldown(uid, "push", tipo_reminder):
        try:
            # Usar función existente — crea in-app + FCM en un solo call
            # Pasamos tipo especial para que no duplique con el canal inapp
            tokens_res = (
                supabase.table("push_tokens")
                .select("token")
                .eq("usuario_id", uid)
                .execute()
            )
            push_tokens = [t["token"] for t in (tokens_res.data or [])]

            if push_tokens:
                import json as _json
                title_push = "💰 Tu cuota aún está pendiente" if tipo_reminder == "PRE_VENCIMIENTO_30" else "💰 Recordatorio de Pago"
                body_push = "Recordá regularizar tu cuota dentro del plazo disponible." if tipo_reminder == "PRE_VENCIMIENTO_30" else "Tu cuota aún figura pendiente. Ingresá para regularizarla."
                
                push_message = messaging.MulticastMessage(
                    notification=messaging.Notification(
                        title=title_push,
                        body=body_push,
                    ),
                    data={
                        "link_url": "/cuotas",
                        "tipo": "recordatorio_pago",
                        "sound_enabled": "true",
                    },
                    android=messaging.AndroidConfig(
                        priority="high",
                        notification=messaging.AndroidNotification(
                            sound="notification",
                            channel_id="high_importance_channel",
                        ),
                    ),
                    apns=messaging.APNSConfig(
                        payload=messaging.APNSPayload(
                            aps=messaging.Aps(sound="notification.mp3", badge=1)
                        )
                    ),
                    tokens=push_tokens,
                )
                resp_fcm = messaging.send_each_for_multicast(push_message)

                # Limpiar tokens inválidos
                invalidos = [
                    push_tokens[i]
                    for i, r in enumerate(resp_fcm.responses)
                    if not r.success
                    and getattr(r.exception, "code", None) in (
                        "registration-token-not-registered",
                        "invalid-argument",
                        "invalid-registration-token",
                    )
                ]
                if invalidos:
                    supabase.table("push_tokens").delete().in_("token", invalidos).execute()

                _registrar_log_reminder(uid, "push", "enviado", tipo_reminder=tipo_reminder)
                resultado["push"] = f"enviado ({resp_fcm.success_count}/{len(push_tokens)})"
            else:
                _registrar_log_reminder(uid, "push", "omitido", motivo_omision="sin_tokens_fcm", tipo_reminder=tipo_reminder)
                resultado["push"] = "sin_tokens"

        except ValueError:
            # Firebase no inicializado
            _registrar_log_reminder(uid, "push", "omitido", motivo_omision="firebase_no_init", tipo_reminder=tipo_reminder)
            resultado["push"] = "firebase_no_init"
        except Exception as e:
            _registrar_log_reminder(uid, "push", "fallido", motivo_omision=str(e), tipo_reminder=tipo_reminder)
            resultado["push"] = "fallido"
    else:
        resultado["push"] = "cooldown"

    # ── Canal 3: Notificación In-App ────────────────────────────────────
    if not _reminder_en_cooldown(uid, "inapp", tipo_reminder):
        try:
            msg_inapp = (
                "Mañana se cumplirán 30 días desde tu registro. Recordá regularizar tu cuota dentro del plazo disponible para evitar restricciones." 
                if tipo_reminder == "PRE_VENCIMIENTO_30" 
                else "Tu cuota de socio aún figura pendiente. Regularizá tu pago para mantener todos tus beneficios activos."
            )
            
            supabase.table("notificaciones").insert({
                "usuario_id": uid,
                "titulo": "💰 Recordatorio de Pago",
                "mensaje": msg_inapp,
                "link_url": "/cuotas",
                "leido": False,
                "tipo": "recordatorio_pago",
                "fecha": datetime.now(TZ_ARGENTINA).isoformat(),
                "metadata": {"payment_link": PAYMENT_LINK, "tipo_reminder": tipo_reminder},
            }).execute()
            _registrar_log_reminder(uid, "inapp", "enviado", tipo_reminder=tipo_reminder)
            resultado["inapp"] = "enviado"
        except Exception as e:
            _registrar_log_reminder(uid, "inapp", "fallido", motivo_omision=str(e), tipo_reminder=tipo_reminder)
            resultado["inapp"] = "fallido"
    else:
        resultado["inapp"] = "cooldown"

    return resultado
