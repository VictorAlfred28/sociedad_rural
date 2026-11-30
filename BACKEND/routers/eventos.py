import os
import json
import secrets
import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4
import pytz
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from core.database import supabase
from core.security import get_current_admin
from core.validators import slugify
from services.audit_service import registrar_auditoria
from services.institucion_contenido_service import proyectar_actividades_instituciones_para_agenda
from services.media_service import procesar_imagen_evento
from services.push_service import enviar_notificacion_push_inapp
from schemas.eventos import (
    EventCreate,
    EventUpdate,
    WebhookEventoPayload,
    UpdateEventoSocialStatusRequest,
    EventoSocialUpdate,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Eventos"])


# ─────────────────────────────────────────────────────────────────
# 11. ENDPOINTS GESTIÓN DE EVENTOS INSTITUCIONALES
# ─────────────────────────────────────────────────────────────────
@router.get("/api/eventos")
def get_combined_eventos(
    municipio_id: Optional[str] = None,
    municipio: Optional[str] = None,
    tipo: Optional[str] = None,
    fecha_desde: Optional[str] = None,
    incluir_instituciones: bool = True,
):
    """
    Consulta la lista de eventos desde la tabla eventos_sociales y proyecta en lectura
    las actividades institucionales publicadas con fecha válida (sin duplicar registros).
    """
    try:
        resolved_municipio_id = municipio_id
        resolved_municipio_nombre = municipio
        if not resolved_municipio_id and municipio:
            # Intentar resolver el UUID real del municipio por nombre
            mun_res = supabase.table("municipios").select("id").ilike("nombre", municipio).execute()
            if mun_res.data:
                resolved_municipio_id = mun_res.data[0]["id"]
        elif resolved_municipio_id and not resolved_municipio_nombre:
            mun_name_res = supabase.table("municipios").select("nombre").eq("id", resolved_municipio_id).execute()
            if mun_name_res.data:
                resolved_municipio_nombre = mun_name_res.data[0].get("nombre")

        query = supabase.table("eventos_sociales").select("*").eq("estado", "publicado")
        
        if resolved_municipio_id:
            query = query.eq("municipio_id", resolved_municipio_id)
        elif municipio:
            query = query.ilike("lugar", f"%{municipio}%")
            
        if tipo:
            query = query.ilike("tipo", f"%{tipo}%")
            
        if fecha_desde:
            query = query.gte("fecha", fecha_desde)

        res = query.order("fecha", desc=False).execute()
        eventos = res.data or []

        # Normalizar fallback_ig y marcar origen explícito
        for ev in eventos:
            ev["origen"] = "sociedad_rural"
            ev_fuente = ev.get("fuente", "sociedad_rural")
            fallback_ig = (
                "https://www.instagram.com/sociedadruralnc?igsh=MTMwcWNzbHh6aHdyMg%3D%3D"
                if ev_fuente == "sociedad_rural"
                else None
            )
            if not ev.get("link_instagram") and ev.get("metadata"):
                ev["link_instagram"] = ev["metadata"].get("permalink") or fallback_ig
            elif not ev.get("link_instagram"):
                ev["link_instagram"] = fallback_ig

        # Proyección en lectura de actividades institucionales con fecha válida
        tipo_incluye_institucion = (
            not tipo
            or "actividad" in tipo.lower()
            or "instituc" in tipo.lower()
        )
        if incluir_instituciones and tipo_incluye_institucion:
            try:
                actividades_inst = proyectar_actividades_instituciones_para_agenda(
                    municipio=resolved_municipio_nombre,
                    fecha_desde=fecha_desde,
                )
                eventos.extend(actividades_inst)
                eventos.sort(
                    key=lambda item: (
                        str(item.get("fecha_evento") or item.get("fecha") or "9999-12-31")[:10],
                        str(item.get("hora") or item.get("horario") or ""),
                    )
                )
            except Exception as inst_err:
                logger.warning(f"No se pudieron proyectar actividades institucionales en /api/eventos: {inst_err}")

        return {"eventos": eventos}
    except Exception as e:
        logger.error(f"Error combinando eventos: {str(e)}")
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.get("/api/eventos/{slug}")
def get_evento_by_slug(slug: str):
    """
    Obtiene un evento específico por su slug desde la tabla unificada eventos_sociales.
    """
    try:
        res = supabase.table("eventos_sociales").select("*").eq("slug", slug).execute()
        if res.data:
            evento = res.data[0]
            if evento.get("estado") != "publicado":
                raise HTTPException(status_code=404, detail="Evento no disponible")
            return {"evento": evento}
            
        raise HTTPException(status_code=404, detail="Evento no encontrado")
        
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        logger.error(f"Error obteniendo evento por slug: {str(e)}")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.post("/api/admin/eventos", status_code=201)
def create_evento(
    evento: EventCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Crea un nuevo evento desde el Panel Administrador en eventos_sociales"""
    try:
        evento_data = evento.dict(exclude_unset=True)
        # Sanitizar URLs
        for key in ["link_instagram", "link_facebook", "link_externo"]:
            if evento_data.get(key):
                evento_data[key] = str(evento_data[key])
        
        # Generar slug
        evento_data["slug"] = f"{slugify(evento.titulo)}-{uuid4().hex[:6]}"
        evento_data["fuente"] = "admin"
        # external_id requerido NOT NULL — generar automático para eventos manuales
        evento_data["external_id"] = f"manual_{uuid4()}"
        # tipo_origen para métricas y filtrado futuro
        evento_data["tipo_origen"] = "manual"

        res = supabase.table("eventos_sociales").insert(evento_data).execute()

        if res.data:
            evento_creado = res.data[0]
            background_tasks.add_task(
                registrar_auditoria,
                usuario_id=admin_user.id,
                email_usuario=admin_user.email,
                rol_usuario="ADMIN",
                accion="CREATE",
                tabla="eventos_sociales",
                registro_id=evento_creado["id"],
                datos_anteriores=None,
                datos_nuevos=evento_data,
                modulo="Gestión Eventos",
                request=request,
            )
            return {"message": "Evento creado exitosamente", "evento": evento_creado}
        raise HTTPException(
            status_code=500, detail="Error desconocido al insertar evento"
        )
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.delete("/api/admin/eventos/{evento_id}")
def delete_evento(
    evento_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Elimina un evento desde el Panel Administrador"""
    try:
        evento_ant = supabase.table("eventos_sociales").select("*").eq("id", evento_id).execute()
        datos_anteriores = evento_ant.data[0] if evento_ant.data else None

        if not datos_anteriores:
            raise HTTPException(status_code=404, detail="Evento no encontrado")

        supabase.table("eventos_sociales").delete().eq("id", evento_id).execute()

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="DELETE",
            tabla="eventos_sociales",
            registro_id=evento_id,
            datos_anteriores=datos_anteriores,
            datos_nuevos=None,
            modulo="Gestión Eventos",
            request=request,
        )
        return {"message": "Evento eliminado correctamente"}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.put("/api/admin/eventos/{evento_id}")
def update_evento(
    evento_id: str,
    req: EventUpdate,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Actualiza un evento desde el Panel Administrador"""
    try:
        update_data = {k: v for k, v in req.dict(exclude_unset=True).items() if v is not None}
        if not update_data:
            return {"message": "Sin cambios"}

        # Sanitizar URLs
        for key in ["link_instagram", "link_facebook", "link_externo"]:
            if update_data.get(key):
                update_data[key] = str(update_data[key])
        
        # Generar nuevo slug solo si cambia el título
        if "titulo" in update_data:
            update_data["slug"] = f"{slugify(update_data['titulo'])}-{uuid4().hex[:6]}"

        evento_ant = supabase.table("eventos_sociales").select("*").eq("id", evento_id).execute()
        datos_anteriores = evento_ant.data[0] if evento_ant.data else None

        if not datos_anteriores:
            raise HTTPException(status_code=404, detail="Evento no encontrado")

        res = (
            supabase.table("eventos_sociales").update(update_data).eq("id", evento_id).execute()
        )

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="UPDATE",
            tabla="eventos_sociales",
            registro_id=evento_id,
            datos_anteriores=datos_anteriores,
            datos_nuevos=update_data,
            modulo="Gestión Eventos",
            request=request,
        )
        return {"message": "Evento actualizado correctamente", "evento": res.data[0]}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.post("/api/v1/importar-evento")
async def importar_evento(payload: WebhookEventoPayload, request: Request, background_tasks: BackgroundTasks):
    """
    Endpoint para recibir publicaciones de Make.com (Instagram/Facebook) estructuradas.
    """
    import json
    logger.info(f"==> Iniciando IMPORTAR EVENTO [external_id: {payload.external_id}]")
    
    # Validaciones obligatorias
    if not payload.external_id:
        raise HTTPException(status_code=400, detail="external_id es obligatorio")
    if not payload.titulo:
        raise HTTPException(status_code=400, detail="titulo es obligatorio")

    # Guardar LOG de recepción seguro (resumen sin payload completo)
    try:
        supabase.table("webhook_logs").insert({
            "endpoint": "/api/v1/importar-evento",
            "source": "instagram_make",
            "external_id": payload.external_id,
            "payload_resumen": {
                "titulo": payload.titulo,
                "fecha": payload.fecha,
                "lugar": payload.lugar
            },
            "status": "pending",
        }).execute()
    except Exception as e:
        logger.error(f"Error guardando webhook_log preliminar: {e}")

    # 1. Validar Token de seguridad o Webhook Secret
    token = request.headers.get("X-Webhook-Token")
    secret_header = request.headers.get("x-webhook-secret")
    webhook_secret = os.getenv("WEBHOOK_SECRET")
    secret_token = os.getenv("WEBHOOK_SECRET_TOKEN")

    if not webhook_secret and not secret_token:
        logger.critical("[WEBHOOK EVENTOS] Variables de entorno de seguridad no configuradas.")
        # Actualizar LOG
        supabase.table("webhook_logs").update({
            "status": "error", "error_message": "Webhook not configured"
        }).eq("external_id", payload.external_id).execute()
        raise HTTPException(status_code=503, detail="Webhook not configured")

    authorized = False
    if secret_header and webhook_secret and secrets.compare_digest(secret_header, webhook_secret):
        authorized = True
    elif token and secret_token and secrets.compare_digest(token, secret_token):
        authorized = True

    if not authorized:
        logger.warning(f"[WEBHOOK EVENTOS] Acceso denegado: secret/token inválido.")
        # Actualizar LOG
        supabase.table("webhook_logs").update({
            "status": "error", "error_message": "Unauthorized"
        }).eq("external_id", payload.external_id).execute()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")

    try:
        # FASE 2: Validar Municipio
        municipio_id_validado = None
        if payload.municipio:
            mun_res = (
                supabase.table("municipios")
                .select("id")
                .ilike("nombre", payload.municipio)
                .eq("activo", True)
                .limit(1)
                .execute()
            )
            if mun_res.data:
                municipio_id_validado = mun_res.data[0]["id"]

        # 3. Procesar Imagen de forma estricta
        logger.info(f"Procesando imagen para external_id {payload.external_id}")
        url_final_imagen = procesar_imagen_evento(payload.imagen_url, payload.external_id)

        # 4. Preparar datos
        hoy = datetime.now(pytz.timezone("America/Argentina/Buenos_Aires"))
        fecha_str = payload.fecha if payload.fecha else hoy.strftime("%Y-%m-%d")
        hora_str = payload.hora if payload.hora else hoy.strftime("%H:%M")
        
        titulo_corto = payload.titulo
        if len(titulo_corto) > 100:
            titulo_corto = titulo_corto[:97] + "..."

        remate_data = {
            "external_id": payload.external_id,
            "titulo": titulo_corto,
            "descripcion": payload.titulo, 
            "lugar": payload.lugar,
            "fecha": fecha_str,
            "hora": hora_str,
            "imagen_url": url_final_imagen,
            "metadata": payload.model_dump(),
            "estado": "publicado",
            "fuente": "sociedad_rural",
            "slug": payload.external_id
        }

        if municipio_id_validado:
            remate_data["municipio_id"] = municipio_id_validado

        # 5. Persistencia
        logger.info(f"Guardando en BD external_id {payload.external_id}")
        res = (
            supabase.table("eventos_sociales")
            .upsert(remate_data, on_conflict="external_id")
            .execute()
        )

        if res.data:
            evento_id = res.data[0].get("id")
            
            logger.info(json.dumps({
                "event": "importar_evento_success",
                "external_id": payload.external_id,
                "evento_id": evento_id
            }))

            # Actualizar LOG a success
            supabase.table("webhook_logs").update({
                "status": "success", "error_message": None
            }).eq("external_id", payload.external_id).execute()

            # DISPARAR PUSH AUTOMÁTICA
            # Solo usuarios aprobados — evita spam a cuentas pendientes/inactivas
            users_res = supabase.table("profiles").select("id").eq("estado", "APROBADO").execute()
            logger.info({
                "event": "push_dispatch_filtered",
                "total_users": len(users_res.data or []),
                "filter": "estado=APROBADO"
            })
            for u in (users_res.data or []):
                background_tasks.add_task(
                    enviar_notificacion_push_inapp,
                    usuario_id=u["id"],
                    titulo="Nuevo evento disponible",
                    mensaje=payload.titulo,
                    link_url=f"/eventos/{payload.external_id}",
                    evento_id=evento_id
                )

            return {
                "success": True,
                "message": "Evento importado correctamente",
                "id": evento_id,
                "external_id": payload.external_id,
            }

        return {"success": True, "message": "Actualizado sin cambios", "external_id": payload.external_id}

    except Exception as e:
        logger.error(json.dumps({
            "event": "importar_evento_error",
            "external_id": payload.external_id,
            "error": str(e)
        }))
        # Actualizar LOG a error
        supabase.table("webhook_logs").update({
            "status": "error", "error_message": str(e)
        }).eq("external_id", payload.external_id).execute()
        
        # Devolver 500 para Make retry
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# ── ENDPOINTS GESTIÓN DE EVENTOS DE REDES SOCIALES (ADMIN) ───────────────────
@router.get("/api/admin/eventos-sociales")
def get_all_social_eventos(
    limit: int = 50,
    offset: int = 0,
    fuente: Optional[str] = None,  # FASE 2: filtro por origen (sociedad_rural / municipio)
    admin_user=Depends(get_current_admin),
):
    """Retorna todos los eventos importados de redes sociales para gestión admin"""
    try:
        query = (
            supabase.table("eventos_sociales")
            .select("*")
            .order("created_at", desc=True)
        )
        # FASE 2: Filtro opcional por fuente
        if fuente:
            query = query.eq("fuente", fuente)
        response = query.range(offset, offset + limit - 1).execute()
        return {"eventos": response.data}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.put("/api/admin/eventos-sociales/{evento_id}/status")
def update_evento_social_status(
    evento_id: str,
    req: UpdateEventoSocialStatusRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Aprueba o rechaza un evento de redes sociales"""
    try:
        evento_ant = (
            supabase.table("eventos_sociales").select("*").eq("id", evento_id).execute()
        )
        datos_anteriores = evento_ant.data[0] if evento_ant.data else None

        if not datos_anteriores:
            raise HTTPException(status_code=404, detail="Evento no encontrado")

        res = (
            supabase.table("eventos_sociales")
            .update({"estado": req.status})
            .eq("id", evento_id)
            .execute()
        )

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="UPDATE_STATUS",
            tabla="eventos_sociales",
            registro_id=evento_id,
            datos_anteriores=datos_anteriores,
            datos_nuevos={"status": req.status},
            modulo="Gestión Eventos Sociales",
            request=request,
        )
        return {"message": f"Estado actualizado a {req.status}", "evento": res.data[0]}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.put("/api/admin/eventos-sociales/{evento_id}")
def update_evento_social(
    evento_id: str,
    req: EventoSocialUpdate,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Actualiza un evento de redes sociales desde el Panel Administrador"""
    try:
        update_data = {k: v for k, v in req.dict().items() if v is not None}
        if not update_data:
            return {"message": "Sin cambios"}

        evento_ant = (
            supabase.table("eventos_sociales").select("*").eq("id", evento_id).execute()
        )
        datos_anteriores = evento_ant.data[0] if evento_ant.data else None

        if not datos_anteriores:
            raise HTTPException(status_code=404, detail="Evento no encontrado")

        res = (
            supabase.table("eventos_sociales")
            .update(update_data)
            .eq("id", evento_id)
            .execute()
        )

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="UPDATE",
            tabla="eventos_sociales",
            registro_id=evento_id,
            datos_anteriores=datos_anteriores,
            datos_nuevos=update_data,
            modulo="Gestión Eventos Sociales",
            request=request,
        )
        return {"message": "Evento actualizado correctamente", "evento": res.data[0]}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.delete("/api/admin/eventos-sociales/{evento_id}")
def delete_evento_social(
    evento_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Elimina un evento de redes sociales"""
    try:
        evento_ant = (
            supabase.table("eventos_sociales").select("*").eq("id", evento_id).execute()
        )
        datos_anteriores = evento_ant.data[0] if evento_ant.data else None

        if not datos_anteriores:
            raise HTTPException(status_code=404, detail="Evento no encontrado")

        supabase.table("eventos_sociales").delete().eq("id", evento_id).execute()

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="DELETE",
            tabla="eventos_sociales",
            registro_id=evento_id,
            datos_anteriores=datos_anteriores,
            datos_nuevos=None,
            modulo="Gestión Eventos Sociales",
            request=request,
        )
        return {"message": "Evento eliminado correctamente"}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )
