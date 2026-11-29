import logging
from typing import Any

from core.config import IS_DEV, DEBUG_AUTH

logger = logging.getLogger(__name__)


def redact_sensitive_data(data: Any) -> Any:
    """Oculta información sensible para logs de producción."""
    if not data:
        return data
    if isinstance(data, dict):
        new_data = data.copy()
        for k, v in new_data.items():
            if k.lower() in ["password", "token", "refresh_token", "access_token", "email_verificacion_token", "secret"]:
                new_data[k] = "[REDACTED]"
            elif k.lower() == "email" and isinstance(v, str) and "@" in v:
                parts = v.split("@")
                new_data[k] = f"{parts[0][0]}***{parts[0][-1]}@{parts[1]}" if len(parts[0]) > 1 else f"***@{parts[1]}"
            elif k.lower() in ["dni", "cuit", "dni_cuit"] and isinstance(v, str) and len(v) >= 4:
                new_data[k] = f"****{v[-4:]}"
            elif isinstance(v, (dict, list)):
                new_data[k] = redact_sensitive_data(v)
        return new_data
    elif isinstance(data, list):
        return [redact_sensitive_data(i) for i in data]
    return data


def log_debug(message: str, data: Any = None):
    """Loguea solo si estamos en modo dev o debug_auth activo."""
    if IS_DEV or DEBUG_AUTH:
        if data is not None:
            logger.info(f"{message} | Data: {data}")
        else:
            logger.info(message)


def log_secure(message: str, data: Any = None):
    """Loguea información de forma segura (redactada) en cualquier entorno."""
    if data is not None:
        safe_data = redact_sensitive_data(data)
        logger.info(f"{message} | Data: {safe_data}")
    else:
        logger.info(message)
