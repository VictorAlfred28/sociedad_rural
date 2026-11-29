import logging
from typing import Any, Dict, Optional
from fastapi import Request

from core.database import supabase

logger = logging.getLogger(__name__)


def registrar_auditoria(
    usuario_id: Optional[str],
    email_usuario: Optional[str],
    rol_usuario: Optional[str],
    accion: str,
    tabla: str,
    registro_id: str,
    datos_anteriores: Optional[Dict[str, Any]],
    datos_nuevos: Optional[Dict[str, Any]],
    modulo: str,
    request: Request,
):
    """Registra un evento crítico en la tabla auditoria_logs."""
    try:
        ip = request.client.host if request.client else "unknown"
        user_agent = request.headers.get("user-agent", "unknown")

        log_data = {
            "usuario_id": usuario_id,
            "email_usuario": email_usuario,
            "rol_usuario": rol_usuario,
            "accion": accion,
            "tabla_afectada": tabla,
            "registro_id": registro_id,
            "datos_anteriores": datos_anteriores,
            "datos_nuevos": datos_nuevos,
            "modulo": modulo,
            "ip_address": ip,
            "user_agent": user_agent,
        }

        supabase.table("auditoria_logs").insert(log_data).execute()
    except Exception as e:
        logger.error(f"Error crítico en registro de auditoría: {str(e)}")
