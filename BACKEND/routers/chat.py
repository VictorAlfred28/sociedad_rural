import logging
from typing import Any, Optional
from uuid import uuid4
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile

from core.config import SUPABASE_URL
from core.database import supabase
from core.rate_limit import limiter
from core.security import get_current_user
from schemas.soporte import ChatRequest, ChatbotSoporteRequest
from services.image_optimizer import optimizar_imagen_para_storage

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Chat"])


# ── ENDPOINT CHATBOT ESPECIALIZADO ──────────────────────────────────────────
from chat_service import chat_service
import asyncio


async def delete_chat_image(path: str):
    """Borra una imagen del storage después de ser procesada por la IA"""
    try:
        # Esperar unos segundos para asegurar que OpenAI terminó de descargarla
        await asyncio.sleep(10)
        supabase.storage.from_("chat-images").remove([path])
        logger.info(f"Imagen temporal borrada: {path}")
    except Exception as e:
        logger.error(f"Error borrando imagen temporal {path}: {e}")


@router.post("/api/chat/upload-image")
async def upload_chat_image(
    file: UploadFile = File(...), current_user=Depends(get_current_user)
):
    """Sube una imagen temporal para que la IA la analice"""
    try:
        raw_content = await file.read()
        file_content, file_ext, content_type = optimizar_imagen_para_storage(
            raw_content,
            filename=file.filename,
            content_type=file.content_type,
            max_dim=1200,
            quality=80,
        )
        # Ruta temporal con prefijo 'temp_'
        path = f"temp_{current_user.id}_{uuid4().hex}.{file_ext}"

        supabase.storage.from_("chat-images").upload(
            path=path,
            file=file_content,
            file_options={"content-type": content_type, "upsert": "true"},
        )

        # URL Pública (asumiendo que el bucket es público para que OpenAI la vea)
        image_url = f"{SUPABASE_URL}/storage/v1/object/public/chat-images/{path}"

        return {"image_url": image_url, "path": path}
    except Exception as e:
        logger.error(f"Error en endpoint upload_chat_image: {str(e)}")
        logger.error(f"Error subiendo imagen a Supabase Storage: {str(e)}")
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.post("/api/chat")
async def chat_with_assistant(
    data: ChatRequest,
    background_tasks: BackgroundTasks,
    user: Any = Depends(get_current_user),
):
    """
    Endpoint para chatear con el asistente virtual especializado.
    Mantiene historial por usuario en la base de datos.
    """
    user_id = user.id

    try:
        # 1. Recuperar historial previo (últimos 20 mensajes)
        history_res = (
            supabase.table("chat_history")
            .select("role, content, metadata")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .limit(20)
            .execute()
        )

        # Invertir para que estén en orden cronológico
        history = history_res.data[::-1] if history_res.data else []

        # 2. Obtener respuesta de la IA (puede lanzar RuntimeError con mensaje descriptivo)
        try:
            assistant_response = await chat_service.get_response(
                history=history, user_message=data.message, image_url=data.image_url
            )
        except RuntimeError as ia_err:
            # Error conocido del servicio de IA – retornar 503 con mensaje legible
            logger.warning(f"[/api/chat] Error de servicio IA para user {user_id}: {ia_err}")
            raise HTTPException(status_code=503, detail=str(ia_err))

        # 3. Guardar en historial (Mensaje del Usuario)
        supabase.table("chat_history").insert(
            {
                "user_id": user_id,
                "role": "user",
                "content": data.message,
                "metadata": {
                    "mode": data.mode,
                    "has_image": data.image_url is not None,
                    "image_url": data.image_url,
                },
            }
        ).execute()

        # 4. Guardar en historial (Respuesta del Asistente)
        supabase.table("chat_history").insert(
            {"user_id": user_id, "role": "assistant", "content": assistant_response}
        ).execute()

        # 5. Si hay imagen, NO programar su borrado automático para permitir diagnóstico guiado
        # if data.image_url and "chat-images" in data.image_url:
        #     path_coords = data.image_url.split("/")[-1]
        #     background_tasks.add_task(delete_chat_image, path_coords)

        logger.info(f"[/api/chat] Respuesta enviada al usuario {user_id}")
        return {"response": assistant_response, "history_count": len(history) + 2}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[/api/chat] Error inesperado para user {user_id}: {type(e).__name__}: {e}")
        raise HTTPException(
            status_code=500, detail="Error interno procesando la solicitud de chat."
        )


@router.post("/api/chatbot/soporte")
@limiter.limit("2/minute")
def create_chatbot_soporte_ticket(
    request: Request,
    data: ChatbotSoporteRequest,
    current_user=Depends(get_current_user)
):
    """Crea un ticket de soporte iniciado desde el Chatbot"""
    try:
        supabase.table("notificaciones").insert({
            "usuario_id": current_user.id,
            "tipo": "SOPORTE_TECNICO",
            "mensaje": "Solicitud de soporte técnico iniciada desde SapucAI",
            "estado": "PENDIENTE",
            "origen_soporte": "chatbot",
            "dispositivo": data.dispositivo,
            "version_app": data.version_app,
            "whatsapp_redirected": False
        }).execute()
        
        return {"success": True, "message": "Ticket creado exitosamente."}
    except Exception as e:
        logger.error(f"Error creando ticket chatbot soporte para {current_user.id}: {e}")
        raise HTTPException(status_code=500, detail="Error interno al crear el ticket.")
