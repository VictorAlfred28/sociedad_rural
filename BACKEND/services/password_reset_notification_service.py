"""
Servicio modular de notificaciones automáticas para restablecimiento de contraseña.

Soporta Socios, Comercios, Instituciones y Administradores enviando avisos
independientes (fail-safe) por:
  1. Correo electrónico HTML (Resend / SMTP vía `email_service`).
  2. WhatsApp automático (Evolution API vía `whatsapp_service`).

Regla de seguridad: NUNCA guarda la contraseña provisoria en logs ni en `auditoria_logs`.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

from core.database import supabase
from services.audit_service import registrar_auditoria
from services.email_service import _html_reset_password, enviar_email_html
from services.whatsapp_service import enviar_whatsapp

logger = logging.getLogger(__name__)


def obtener_destinatario_reset_password(user_id: str) -> dict:
    """
    Recupera datos de contacto del usuario (email, teléfono/whatsapp, nombre y rol).
    Para cuentas INSTITUCION sin teléfono en `profiles`, intenta fallback en `instituciones`.
    """
    info = {
        "id": str(user_id),
        "nombre": "Usuario",
        "email": None,
        "telefono_contacto": None,
        "rol": None,
    }
    try:
        res = (
            supabase.table("profiles")
            .select("id, nombre_apellido, email, telefono, whatsapp, rol")
            .eq("id", str(user_id))
            .execute()
        )
        if not res.data:
            return info

        p = res.data[0]
        info["nombre"] = (p.get("nombre_apellido") or "Usuario").strip()
        info["email"] = (p.get("email") or "").strip() or None
        info["rol"] = (p.get("rol") or "").strip().upper() or None
        info["telefono_contacto"] = (
            (p.get("whatsapp") or "").strip()
            or (p.get("telefono") or "").strip()
            or None
        )

        # Fallback de teléfono para INSTITUCION si no está cargado en profiles
        if info["rol"] == "INSTITUCION" and not info["telefono_contacto"]:
            try:
                inst_res = (
                    supabase.table("instituciones")
                    .select("denominacion, whatsapp, telefono")
                    .eq("id", str(user_id))
                    .execute()
                )
                if inst_res.data:
                    inst = inst_res.data[0]
                    if inst.get("denominacion") and info["nombre"] == "Usuario":
                        info["nombre"] = inst["denominacion"].strip()
                    info["telefono_contacto"] = (
                        (inst.get("whatsapp") or "").strip()
                        or (inst.get("telefono") or "").strip()
                        or None
                    )
            except Exception:
                pass
    except Exception as e:
        logger.warning(f"[RESET_NOTIF] No se pudo cargar contacto de {user_id}: {type(e).__name__}")

    return info


def _construir_mensaje_whatsapp_reset(nombre: str, temporary_password: str, login_url: str) -> str:
    return (
        f"Hola {nombre} 👋\n\n"
        f"Desde la administración de *Sociedad Rural Del Norte De Corrientes* restablecimos tu contraseña de acceso.\n\n"
        f"🔑 *Contraseña provisoria:* `{temporary_password}`\n"
        f"🌐 *Ingresá aquí:* {login_url}\n\n"
        f"⚠️ Al iniciar sesión, la app te pedirá crear una contraseña personal nueva.\n"
        f"Si no solicitaste este cambio, comunicate de inmediato con la administración."
    )


def enviar_aviso_reset_password(
    user_id: str,
    temporary_password: str,
    origen: str = "gestion_usuarios",
    actor_id: Optional[str] = None,
    actor_email: Optional[str] = None,
    destinatario_precargado: Optional[dict] = None,
) -> dict:
    """
    Despacha avisos automáticos por Email HTML y WhatsApp (fail-safe independiente).
    Diseñado para ejecutarse en `BackgroundTasks` sin demorar la respuesta al admin.
    """
    contacto = destinatario_precargado or obtener_destinatario_reset_password(user_id)
    nombre = contacto.get("nombre") or "Usuario"
    email = contacto.get("email")
    telefono = contacto.get("telefono_contacto")

    frontend_url = os.getenv("FRONTEND_URL", "https://sociedadruraldelnorte.agentech.ar").rstrip("/")
    login_url = f"{frontend_url}/login"

    email_enviado = False
    whatsapp_enviado = False

    # 1. Correo electrónico HTML (independiente)
    if email:
        try:
            html_body = _html_reset_password(
                nombre=nombre,
                temporary_password=temporary_password,
                login_url=login_url,
            )
            email_enviado = bool(
                enviar_email_html(
                    destinatario=email,
                    asunto="Restablecimiento de contraseña — Sociedad Rural Del Norte De Corrientes",
                    html_body=html_body,
                )
            )
        except Exception as e:
            logger.error(f"[RESET_NOTIF] Error enviando email a {user_id}: {type(e).__name__}")

    # 2. WhatsApp vía Evolution API (independiente)
    if telefono:
        try:
            mensaje_wa = _construir_mensaje_whatsapp_reset(
                nombre=nombre,
                temporary_password=temporary_password,
                login_url=login_url,
            )
            whatsapp_enviado = bool(enviar_whatsapp(telefono, mensaje_wa))
        except Exception as e:
            logger.error(f"[RESET_NOTIF] Error enviando WhatsApp a {user_id}: {type(e).__name__}")

    # 3. Trazabilidad en auditoría (SIN guardar la contraseña)
    try:
        registrar_auditoria(
            usuario_id=actor_id,
            email_usuario=actor_email or "Sistema",
            rol_usuario="ADMIN",
            accion="NOTIFICACION_RESET_PASSWORD",
            tabla="profiles",
            registro_id=str(user_id),
            datos_anteriores=None,
            datos_nuevos={
                "origen": origen,
                "rol_destino": contacto.get("rol"),
                "tiene_email": bool(email),
                "email_enviado": email_enviado,
                "tiene_telefono": bool(telefono),
                "whatsapp_enviado": whatsapp_enviado,
            },
            modulo="Notificaciones Seguridad",
        )
    except Exception as audit_err:
        logger.warning(f"[RESET_NOTIF] No se pudo auditar envío para {user_id}: {type(audit_err).__name__}")

    return {
        "tiene_email": bool(email),
        "email_enviado": email_enviado,
        "tiene_telefono": bool(telefono),
        "whatsapp_enviado": whatsapp_enviado,
    }
