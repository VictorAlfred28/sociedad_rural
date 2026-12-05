import os
import time
import uuid
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import uuid4
import pytz
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile, status

from core.config import SUPABASE_URL, TZ_ARGENTINA
from core.database import supabase
from core.rate_limit import limiter
from core.security import get_current_user, _get_user_from_bearer
from services.image_optimizer import optimizar_imagen_para_storage
from services.push_service import enviar_notificacion_push_inapp, enviar_push_segmentado
from schemas.ofertas import (
    OfertaRequest,
    OfertaUpdateRequest,
    OfertaCreate,
    OfertaUpdateActivo,
    OfertaUpdate,
    AnalyticsEvent,
)

from core.validators import normalize_whatsapp_number
router = APIRouter(tags=["Ofertas"])


logger = logging.getLogger(__name__)


def _resolver_whatsapp_efectivo(oferta_whatsapp, comercio_data: dict) -> Optional[str]:
    """
    Regla de prioridad WhatsApp en ofertas:
    1. Número propio de la oferta (`promociones.whatsapp`) si existe.
    2. Herencia del comercio (`profiles.whatsapp`) solo si `whatsapp_habilitado` es True.
    3. None si ninguno tiene WhatsApp habilitado.
    """
    wa_oferta = normalize_whatsapp_number(oferta_whatsapp)
    if wa_oferta:
        return wa_oferta
    if comercio_data and comercio_data.get("whatsapp_habilitado"):
        return normalize_whatsapp_number(comercio_data.get("whatsapp"))
    return None


@router.get("/api/ofertas/publicas")
def get_ofertas_publicas(municipio: Optional[str] = None):
    """
    Retorna promociones/ofertas activas de comercios e instituciones aprobadas.
    Tabla real: 'promociones' (con FK a 'profiles' para soportar COMERCIO e INSTITUCION).
    """
    try:
        query = (
            supabase.table("promociones")
            .select(
                "id, titulo, descripcion, tipo, whatsapp, "
                "valor_descuento, tipo_descuento, imagen_url, "
                "instagram_url, facebook_url, fecha_inicio, fecha_fin, "
                "activo, es_exclusiva_profesionales, created_at, "
                "comercio:profiles(id, nombre_apellido, municipio, rubro, rol, telefono, whatsapp, whatsapp_habilitado)"
            )
            .eq("activo", True)
            .order("created_at", desc=True)
        )

        res = query.execute()
        ofertas = res.data or []

        # Aplanar la relación anidada para compatibilidad con el frontend
        result = []
        for o in ofertas:
            comercio_data = o.pop("comercio", {}) or {}
            nombre = comercio_data.get("nombre_apellido") or ""
            if isinstance(nombre, dict):
                nombre = nombre.get("nombre_apellido", "")
            mun = comercio_data.get("municipio") or ""
            if isinstance(mun, dict):
                mun = mun.get("municipio", "")
            rub = comercio_data.get("rubro") or ""
            if isinstance(rub, dict):
                rub = rub.get("rubro", "")

            wa_efectivo = _resolver_whatsapp_efectivo(o.get("whatsapp"), comercio_data)
            o["whatsapp"] = wa_efectivo
            o["comercio"] = {
                "nombre_apellido": nombre,
                "municipio":       mun,
                "rubro":           rub,
                "rol":             comercio_data.get("rol", "COMERCIO"),
                "telefono":        comercio_data.get("telefono"),
                "whatsapp":        normalize_whatsapp_number(comercio_data.get("whatsapp")) if comercio_data.get("whatsapp_habilitado") else None,
                "whatsapp_habilitado": bool(comercio_data.get("whatsapp_habilitado")),
            }
            result.append(o)

        if municipio:
            result = [
                o for o in result
                if o["comercio"].get("municipio") == municipio
            ]

        return {"ofertas": result}

    except Exception as e:
        logger.exception(f"[/api/ofertas/publicas] Error inesperado:")
        raise HTTPException(status_code=500, detail="Error al obtener ofertas.")

@router.get("/api/ofertas/publicas/{oferta_id}")
def get_oferta_publica(oferta_id: str):
    if oferta_id == "undefined" or not oferta_id:
        raise HTTPException(status_code=400, detail="ID de oferta inválido.")
    try:
        query = (
            supabase.table("promociones")
            .select(
                "id, titulo, subtitulo, descripcion_corta, descripcion, tipo, "
                "precio_lista, precio_final, porcentaje_descuento, monto_descuento, "
                "whatsapp, direccion, localidad, ubicacion, categoria, destacada, imagenes_secundarias, "
                "valor_descuento, tipo_descuento, imagen_url, "
                "instagram_url, facebook_url, fecha_inicio, fecha_fin, "
                "activo, es_exclusiva_profesionales, created_at, "
                "comercio:profiles(id, nombre_apellido, municipio, rubro, rol, telefono, whatsapp, whatsapp_habilitado)"
            )
            .eq("id", oferta_id)
            .eq("activo", True)
        )

        res = query.execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Oferta no encontrada.")

        oferta = res.data[0]

        comercio_data = oferta.pop("comercio", {}) or {}
        nombre = comercio_data.get("nombre_apellido") or ""
        if isinstance(nombre, dict):
            nombre = nombre.get("nombre_apellido", "")
        mun = comercio_data.get("municipio") or ""
        if isinstance(mun, dict):
            mun = mun.get("municipio", "")
        rub = comercio_data.get("rubro") or ""
        if isinstance(rub, dict):
            rub = rub.get("rubro", "")

        wa_efectivo = _resolver_whatsapp_efectivo(oferta.get("whatsapp"), comercio_data)
        oferta["whatsapp"] = wa_efectivo
        oferta["comercio"] = {
            "nombre_apellido": nombre,
            "municipio":       mun,
            "rubro":           rub,
            "rol":             comercio_data.get("rol", "COMERCIO"),
            "telefono":        comercio_data.get("telefono"),
            "whatsapp":        normalize_whatsapp_number(comercio_data.get("whatsapp")) if comercio_data.get("whatsapp_habilitado") else None,
            "whatsapp_habilitado": bool(comercio_data.get("whatsapp_habilitado")),
        }

        return {"oferta": oferta}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"[/api/ofertas/publicas/{oferta_id}] Error inesperado:")
        raise HTTPException(status_code=500, detail="Error al obtener la oferta.")


@router.post("/api/ofertas/foto")
async def upload_oferta_foto(
    file: UploadFile = File(...), current_user=Depends(get_current_user)
):
    """
    Sube una foto de oferta al bucket 'ofertas'.
    """
    try:
        raw_content = await file.read()
        file_content, file_ext, content_type = optimizar_imagen_para_storage(
            raw_content,
            filename=file.filename,
            content_type=file.content_type,
            max_dim=1200,
            quality=82,
        )
        # Usamos UUID para evitar colisiones si el mismo comercio sube varias ofertas
        filename = f"{current_user.id}/{uuid4().hex}.{file_ext}"

        # Subir a Supabase Storage (bucket 'business-logos')
        logger.info(f"Uploading offer image. Bucket: business-logos, Path: {filename}")
        try:
            # Asegurarse de que el bucket existe antes de subir
            try:
                supabase.storage.get_bucket("business-logos")
            except Exception:
                logger.info("Bucket 'business-logos' not found, attempting to create...")
                try:
                    supabase.storage.create_bucket(
                        "business-logos", options={"public": True}
                    )
                    logger.info("Bucket 'business-logos' created successfully.")
                except Exception as create_err:
                    logger.error(f"Critical error: Could not create bucket: {create_err}")

            res_storage = supabase.storage.from_("business-logos").upload(
                path=filename,
                file=file_content,
                file_options={"content-type": content_type, "upsert": "true"},
            )
            logger.info(f"Offer image upload result: {res_storage}")
        except Exception as storage_err:
            logger.info(
                f"Error en Storage (asegurese que el bucket 'business-logos' sea publico): {storage_err}"
            )
            raise storage_err

        public_url = (
            f"{SUPABASE_URL}/storage/v1/object/public/business-logos/{filename}"
        )

        return {"message": "Imagen de oferta subida", "imagen_url": public_url}

    except Exception as e:
        logger.error(f"Error en endpoint /api/ofertas/foto: {str(e)}")
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.get("/api/ofertas")
def get_ofertas(request: Request):
    authorization = request.headers.get("Authorization")
    user_id = _get_user_from_bearer(authorization)
    if not user_id:
        raise HTTPException(status_code=401, detail="No autorizado.")

    try:
        res = supabase.table("promociones").select("*").eq("comercio_id", user_id).order("created_at", desc=True).execute()
        return {"ofertas": res.data or []}
    except Exception as e:
        logger.error(f"[OFERTAS] Error al obtener ofertas: {e}")
        raise HTTPException(status_code=500, detail="Error al cargar las ofertas.")

@router.post("/api/ofertas")
def create_oferta(oferta: OfertaCreate, request: Request, background_tasks: BackgroundTasks):
    authorization = request.headers.get("Authorization")
    user_id = _get_user_from_bearer(authorization)
    if not user_id:
        raise HTTPException(status_code=401, detail="No autorizado.")

    # Verificar que el usuario sea un COMERCIO aprobado (las instituciones usan su propio módulo de contenidos)
    emisor_nombre = None
    comercio_check = supabase.table("comercios").select("id, nombre_comercio").eq("id", user_id).execute()
    if comercio_check.data:
        emisor_nombre = comercio_check.data[0].get("nombre_comercio", "Un comercio")
    else:
        perfil_check = (
            supabase.table("profiles")
            .select("rol, estado, nombre_apellido")
            .eq("id", user_id)
            .execute()
        )
        if perfil_check.data and perfil_check.data[0].get("rol") == "COMERCIO" and perfil_check.data[0].get("estado") == "APROBADO":
            emisor_nombre = perfil_check.data[0].get("nombre_apellido", "Un comercio adherido")

    if not emisor_nombre:
        raise HTTPException(
            status_code=403,
            detail="Solo los comercios aprobados pueden crear promociones, descuentos y beneficios.",
        )

    try:
        data_insert = {
            "comercio_id": user_id,
            "titulo": oferta.titulo,
            "subtitulo": oferta.subtitulo,
            "descripcion_corta": oferta.descripcion_corta,
            "descripcion": oferta.descripcion,
            "tipo": oferta.tipo,
            "precio_lista": oferta.precio_lista,
            "precio_final": oferta.precio_final,
            "porcentaje_descuento": oferta.porcentaje_descuento,
            "monto_descuento": oferta.monto_descuento,
            "valor_descuento": oferta.valor_descuento or 0.0,
            "tipo_descuento": oferta.tipo_descuento or "porcentaje",
            "whatsapp": oferta.whatsapp,
            "direccion": oferta.direccion,
            "localidad": oferta.localidad,
            "ubicacion": oferta.ubicacion,
            "categoria": oferta.categoria,
            "destacada": oferta.destacada or False,
            "imagenes_secundarias": oferta.imagenes_secundarias,
            "fecha_fin": oferta.fecha_fin,
            "imagen_url": oferta.imagen_url,
            "instagram_url": oferta.instagram_url,
            "facebook_url": oferta.facebook_url,
            "activo": True
        }
        res = supabase.table("promociones").insert(data_insert).execute()
        
        # Enviar notificación push a todos los socios aprobados en segundo plano
        background_tasks.add_task(
            enviar_push_segmentado,
            titulo=f"¡Nueva oferta en {emisor_nombre}!",
            mensaje=f"{oferta.titulo}",
            link_url="/promociones",
            municipio=None,
            tipo_socio=None
        )
        
        return res.data[0]
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[OFERTAS] Error al crear oferta: {e}")
        raise HTTPException(status_code=500, detail="Error al crear la oferta.")

@router.patch("/api/ofertas/{oferta_id}")
def update_oferta_status(oferta_id: str, update_data: OfertaUpdateActivo, request: Request):
    authorization = request.headers.get("Authorization")
    user_id = _get_user_from_bearer(authorization)
    if not user_id:
        raise HTTPException(status_code=401, detail="No autorizado.")

    try:
        # Verificar que la oferta pertenezca al comercio
        check = supabase.table("promociones").select("comercio_id").eq("id", oferta_id).execute()
        if not check.data or check.data[0]["comercio_id"] != user_id:
            raise HTTPException(status_code=403, detail="No tienes permiso para modificar esta oferta.")

        res = supabase.table("promociones").update({"activo": update_data.activo}).eq("id", oferta_id).execute()
        return res.data[0]
    except Exception as e:
        logger.error(f"[OFERTAS] Error al actualizar oferta: {e}")
        raise HTTPException(status_code=500, detail="Error al actualizar la oferta.")

@router.put("/api/ofertas/{oferta_id}")
def update_oferta(oferta_id: str, update_data: OfertaUpdate, request: Request):
    authorization = request.headers.get("Authorization")
    user_id = _get_user_from_bearer(authorization)
    if not user_id:
        raise HTTPException(status_code=401, detail="No autorizado.")

    try:
        # Verificar que la oferta pertenezca al comercio
        check = supabase.table("promociones").select("comercio_id").eq("id", oferta_id).execute()
        if not check.data or check.data[0]["comercio_id"] != user_id:
            raise HTTPException(status_code=403, detail="No tienes permiso para modificar esta oferta.")

        # Filtrar valores None del payload
        update_dict = {k: v for k, v in update_data.dict(exclude_unset=True).items() if v is not None}
        if not update_dict:
            return {"message": "No hay datos para actualizar"}

        res = supabase.table("promociones").update(update_dict).eq("id", oferta_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Oferta no encontrada.")
        return res.data[0]
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[OFERTAS] Error al actualizar oferta: {e}")
        raise HTTPException(status_code=500, detail="Error al actualizar la oferta.")

@router.delete("/api/ofertas/{oferta_id}")
def delete_oferta(oferta_id: str, request: Request):
    authorization = request.headers.get("Authorization")
    user_id = _get_user_from_bearer(authorization)
    if not user_id:
        raise HTTPException(status_code=401, detail="No autorizado.")

    try:
        check = supabase.table("promociones").select("comercio_id").eq("id", oferta_id).execute()
        if not check.data or check.data[0]["comercio_id"] != user_id:
            raise HTTPException(status_code=403, detail="No tienes permiso para eliminar esta oferta.")

        supabase.table("promociones").delete().eq("id", oferta_id).execute()
        return {"message": "Oferta eliminada correctamente."}
    except Exception as e:
        logger.error(f"[OFERTAS] Error al eliminar oferta: {e}")
        raise HTTPException(status_code=500, detail="Error al eliminar la oferta.")

_analytics_rate_limit: dict = {}
_ANALYTICS_COOLDOWN_SECONDS = 30  # Mismo evento del mismo IP por la misma promo: 30s cooldown


def _analytics_allowed(ip: str, promo_id: str, tipo_evento: str) -> bool:
    import time
    # Clicks (whatsapp, instagram, maps, share) tienen cooldown corto
    # Views tienen cooldown largo (5 min) para evitar spam de recargas
    cooldown = 300 if tipo_evento == "view" else _ANALYTICS_COOLDOWN_SECONDS
    key = f"{ip}:{promo_id}:{tipo_evento}"
    now = time.time()
    last = _analytics_rate_limit.get(key, 0)
    if now - last < cooldown:
        return False
    _analytics_rate_limit[key] = now
    # Limpieza periódica para no crecer indefinidamente (cada 1000 keys)
    if len(_analytics_rate_limit) > 1000:
        cutoff = now - 600
        keys_to_delete = [k for k, v in _analytics_rate_limit.items() if v < cutoff]
        for k in keys_to_delete:
            del _analytics_rate_limit[k]
    return True

@router.post("/api/ofertas/{oferta_id}/analytics")
def registrar_oferta_analytics(oferta_id: str, payload: AnalyticsEvent, request: Request):
    user_id = _get_user_from_bearer(request.headers.get("Authorization"))
    client_ip = request.client.host if request.client else "unknown"

    # Rate limiting anti-spam
    if not _analytics_allowed(client_ip, oferta_id, payload.tipo_evento):
        return {"ok": True, "rate_limited": True}

    # Validar tipo_evento permitido
    ALLOWED_EVENTS = {"view", "whatsapp_click", "instagram_click", "maps_click", "share", "share_whatsapp", "share_facebook", "favorito"}
    if payload.tipo_evento not in ALLOWED_EVENTS:
        return {"ok": False, "error": "invalid_event"}

    try:
        supabase.table("promociones_analytics").insert({
            "promocion_id": oferta_id,
            "comercio_id": payload.comercio_id,
            "tipo_evento": payload.tipo_evento,
            "usuario_id": user_id
        }).execute()
        return {"ok": True}
    except Exception as e:
        logger.warning(f"[ANALYTICS] Error registrando evento (non-critical): {e}")
        return {"ok": False}


@router.get("/api/ofertas/analytics/mis-metricas")
def mis_metricas_comercio(request: Request):
    """
    Panel simple de analytics para el comercio autenticado.
    Devuelve métricas agregadas por promoción (últimos 30 días).
    """
    user_id = _get_user_from_bearer(request.headers.get("Authorization"))
    if not user_id:
        raise HTTPException(status_code=401, detail="No autorizado")

    try:
        # Buscar comercio_id del usuario
        comercio_res = supabase.table("comercios").select("id").eq("id", user_id).execute()
        if not comercio_res.data:
            # Intentar también por user_id (algunos comercios usan ese campo)
            comercio_res = supabase.table("comercios").select("id").eq("user_id", user_id).execute()
        if not comercio_res.data:
            return {"metricas": [], "totales": {}}

        comercio_id = comercio_res.data[0]["id"]

        # Obtener analytics de los últimos 30 días
        desde = (datetime.utcnow() - timedelta(days=30)).isoformat()

        analytics_res = supabase.table("promociones_analytics")\
            .select("promocion_id, tipo_evento")\
            .eq("comercio_id", comercio_id)\
            .gte("created_at", desde)\
            .execute()

        # Obtener nombres de promociones del comercio
        promos_res = supabase.table("promociones")\
            .select("id, titulo, imagen_url, activo")\
            .eq("comercio_id", comercio_id)\
            .execute()

        promos_map = {p["id"]: p for p in (promos_res.data or [])}

        # Agregar métricas por promoción
        from collections import defaultdict
        metricas_por_promo: dict = defaultdict(lambda: {
            "vistas": 0, "whatsapp_clicks": 0, "instagram_clicks": 0,
            "maps_clicks": 0, "shares": 0, "favoritos": 0
        })

        totales = {"vistas": 0, "whatsapp_clicks": 0, "instagram_clicks": 0,
                   "maps_clicks": 0, "shares": 0, "favoritos": 0}

        event_map = {
            "view": "vistas",
            "whatsapp_click": "whatsapp_clicks",
            "instagram_click": "instagram_clicks",
            "maps_click": "maps_clicks",
            "share": "shares",
            "share_whatsapp": "shares",
            "share_facebook": "shares",
            "favorito": "favoritos"
        }

        for row in (analytics_res.data or []):
            promo_id = row["promocion_id"]
            key = event_map.get(row["tipo_evento"])
            if key:
                metricas_por_promo[promo_id][key] += 1
                totales[key] += 1

        # Construir respuesta con info de promoción
        metricas_list = []
        for promo_id, stats in metricas_por_promo.items():
            promo = promos_map.get(promo_id, {})
            total_interacciones = sum(stats.values())
            metricas_list.append({
                "promocion_id": promo_id,
                "titulo": promo.get("titulo", "Promoción"),
                "imagen_url": promo.get("imagen_url"),
                "activo": promo.get("activo", True),
                "total_interacciones": total_interacciones,
                **stats
            })

        # Ordenar por total de interacciones desc
        metricas_list.sort(key=lambda x: x["total_interacciones"], reverse=True)

        return {"metricas": metricas_list, "totales": totales, "dias": 30}

    except Exception as e:
        logger.error(f"[ANALYTICS] Error en mis-metricas: {e}")
        return {"metricas": [], "totales": {}}


@router.post("/api/ofertas/{oferta_id}/favoritos")
def toggle_favorito(oferta_id: str, request: Request):
    user_id = _get_user_from_bearer(request.headers.get("Authorization"))
    if not user_id:
        raise HTTPException(status_code=401, detail="Debes iniciar sesión para agregar a favoritos.")
    try:
        check = supabase.table("favoritos").select("id").eq("usuario_id", user_id).eq("promocion_id", oferta_id).execute()
        if check.data:
            supabase.table("favoritos").delete().eq("id", check.data[0]["id"]).execute()
            return {"es_favorito": False}
        else:
            supabase.table("favoritos").insert({"usuario_id": user_id, "promocion_id": oferta_id}).execute()
            return {"es_favorito": True}
    except Exception as e:
        logger.error(f"[FAVORITOS] Error: {e}")
        raise HTTPException(status_code=500, detail="Error al gestionar favorito")

@router.get("/api/ofertas/favoritos/lista")
def mis_favoritos(request: Request):
    user_id = _get_user_from_bearer(request.headers.get("Authorization"))
    if not user_id:
        raise HTTPException(status_code=401, detail="No autorizado")
    try:
        res = supabase.table("favoritos").select("promocion_id").eq("usuario_id", user_id).execute()
        return {"favoritos": [f["promocion_id"] for f in res.data or []]}
    except Exception:
        return {"favoritos": []}
