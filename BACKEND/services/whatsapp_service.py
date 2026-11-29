import os
import time
import logging
from urllib.parse import quote
import requests

logger = logging.getLogger(__name__)


def enviar_whatsapp(telefono: str, mensaje: str):
    """
    Función utilitaria para enviar mensajes de WhatsApp vía Evolution API.
    Se recomienda usar números con formato internacional (ej: 549...).
    """
    try:
        url_base = os.getenv("EVOLUTION_API_URL")
        instance = os.getenv("INSTANCE_NAME")
        apikey = os.getenv("EVOLUTION_API_TOKEN")

        if not all([url_base, instance, apikey]):
            logger.info(
                "Configuración de WhatsApp incompleta. Verifique EVOLUTION_API_URL, INSTANCE_NAME y EVOLUTION_API_TOKEN."
            )
            return

        if url_base and not url_base.startswith(("http://", "https://")):
            url_base = f"https://{url_base}"

        url = f"{url_base}/message/sendText/{quote(instance)}"
        headers = {"Content-Type": "application/json", "apikey": apikey}

        numero_limpio = "".join(filter(str.isdigit, telefono))

        if len(numero_limpio) == 10:
            numero_limpio = f"549{numero_limpio}"
        elif len(numero_limpio) == 12 and numero_limpio.startswith("15"):
            numero_limpio = f"549{numero_limpio[2:]}"

        payload = {
            "number": numero_limpio,
            "text": mensaje,
            "delay": 1200,
            "linkPreview": True,
        }

        max_retries = 2
        timeout_sec = 3
        for attempt in range(1, max_retries + 1):
            try:
                response = requests.post(url, json=payload, headers=headers, timeout=timeout_sec)
                if response.status_code in [200, 201]:
                    logger.info(f"[WHATSAPP] Mensaje enviado exitosamente a {numero_limpio} (Intento {attempt})")
                    return True
                else:
                    logger.error(f"[WHATSAPP] Error API (Intento {attempt}/{max_retries}): {response.status_code} - {response.text}")
            except requests.exceptions.Timeout:
                logger.warning(f"[WHATSAPP] Timeout ({timeout_sec}s) para {numero_limpio}. (Intento {attempt}/{max_retries})")
            except requests.exceptions.ConnectionError:
                logger.error(f"[WHATSAPP] Error conexión a Evolution API. (Intento {attempt}/{max_retries})")
            except requests.exceptions.RequestException as req_err:
                logger.error(f"[WHATSAPP] Error request: {req_err}. (Intento {attempt}/{max_retries})")

            if attempt < max_retries:
                time.sleep(1)

        logger.error(f"[WHATSAPP] ❌ Falló el envío a {numero_limpio} de forma definitiva tras {max_retries} intentos.")
        return False

    except Exception as e:
        logger.error(f"Error crítico enviando WhatsApp: {str(e)}")
