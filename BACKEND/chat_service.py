import os
import logging
from openai import OpenAI, AuthenticationError, RateLimitError, APIConnectionError, APIStatusError
from typing import List, Dict, Any, Optional

from services.sapucai_prompt_builder import build_system_prompt

logger = logging.getLogger(__name__)

# ── VALIDACIÓN DE API KEY AL INICIO ──────────────────────────────────────────
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    logger.critical(
        "[ChatService] OPENAI_API_KEY no configurada. "
        "El chatbot estará INACTIVO. Verificar variables de entorno."
    )

# Inicializar cliente solo si hay key
client = OpenAI(api_key=OPENAI_API_KEY, timeout=15.0) if OPENAI_API_KEY else None

# Prompt ensamblado modularmente (conocimiento institucional SRNC + asesoramiento técnico)
SYSTEM_PROMPT = build_system_prompt()


class ChatService:
    def __init__(self, model: str = "gpt-4o-mini"):
        self.model = model
        self._ready = client is not None
        if self._ready:
            logger.info(f"[ChatService] Iniciado con modelo '{self.model}'.")
        else:
            logger.warning("[ChatService] Servicio degradado: OPENAI_API_KEY no disponible.")

    def get_system_prompt(self, extra_context: Optional[str] = None) -> Dict[str, str]:
        content = build_system_prompt(extra_context=extra_context) if extra_context else SYSTEM_PROMPT
        return {"role": "system", "content": content.strip()}

    async def get_response(
        self,
        history: List[Dict[str, str]],
        user_message: str,
        image_url: Optional[str] = None
    ) -> str:
        """
        Genera una respuesta usando OpenAI considerando el historial.
        Lanza excepción en caso de error para que el endpoint HTTP retorne
        el código de estado correcto al frontend.
        """
        if not self._ready:
            logger.error("[ChatService] get_response llamado sin OPENAI_API_KEY configurada.")
            raise RuntimeError("El servicio de IA no está disponible. Contacte al administrador.")

        messages = [self.get_system_prompt()]

        # Check if there is an image in the current message or in history
        has_image_in_history = any(isinstance(m.get("metadata", {}), dict) and m.get("metadata", {}).get("image_url") for m in history)

        # Añadir historial (máximo 20 mensajes)
        for msg in history[-20:]:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            meta = msg.get("metadata", {})
            
            # OpenAI requires a specific format for images
            if isinstance(meta, dict) and meta.get("image_url"):
                messages.append({
                    "role": role,
                    "content": [
                        {"type": "text", "text": content},
                        {"type": "image_url", "image_url": {"url": meta["image_url"]}}
                    ]
                })
            else:
                messages.append({"role": role, "content": content})

        # Construir mensaje actual
        if image_url:
            # Mensaje multimodal: forzar gpt-4o para visión
            current_message = {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_message},
                    {"type": "image_url", "image_url": {"url": image_url}}
                ]
            }
            model_to_use = "gpt-4o"
        else:
            current_message = {"role": "user", "content": user_message}
            model_to_use = "gpt-4o" if has_image_in_history else self.model

        messages.append(current_message)

        logger.info(
            f"[ChatService] Enviando request → modelo={model_to_use}, "
            f"history_len={len(history)}, has_image={image_url is not None}"
        )

        try:
            response = client.chat.completions.create(
                model=model_to_use,
                messages=messages,
                temperature=0.5,
                max_tokens=1000
            )
            content = response.choices[0].message.content
            logger.info(
                f"[ChatService] Respuesta OK → tokens_usados={response.usage.total_tokens if response.usage else 'N/A'}"
            )
            return content

        except AuthenticationError as e:
            logger.error(f"[ChatService] AuthenticationError – API Key inválida o expirada: {e}")
            raise RuntimeError("Error de autenticación con OpenAI. Contacte al administrador.")

        except RateLimitError as e:
            logger.warning(f"[ChatService] RateLimitError – Límite de solicitudes excedido: {e}")
            raise RuntimeError("Se alcanzó el límite de solicitudes. Intente nuevamente en unos instantes.")

        except APIConnectionError as e:
            logger.error(f"[ChatService] APIConnectionError – Sin conexión a OpenAI: {e}")
            raise RuntimeError("No se pudo conectar con el servicio de IA. Verifique la conexión del servidor.")

        except APIStatusError as e:
            logger.error(f"[ChatService] APIStatusError {e.status_code} – {e.message}")
            raise RuntimeError(f"Error del servicio de IA (código {e.status_code}). Intente más tarde.")

        except Exception as e:
            logger.error(f"[ChatService] Error inesperado en OpenAI: {type(e).__name__}: {e}")
            raise RuntimeError("Error inesperado al procesar la consulta. Intente de nuevo.")


# Instancia global
chat_service = ChatService()
