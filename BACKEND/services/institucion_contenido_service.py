import logging
import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import BackgroundTasks, HTTPException, Request

from core.database import supabase
from core.validators import normalize_instagram_url, normalize_social_url
from schemas.institucion_contenido import (
    ESTADOS_MODERACION_ADMIN,
    MAX_IMAGE_SIZE_MB,
    MAX_IMAGES_PER_PUBLICACION,
    TIPOS_PUBLICACION_VALIDOS,
    InstitucionContactoUpdateDTO,
    InstitucionInfoUpdateDTO,
    ModeracionPublicacionDTO,
    PublicacionInstitucionCreateDTO,
    PublicacionInstitucionUpdateDTO,
)
from services.audit_service import registrar_auditoria
from services.institucion_media_service import (
    eliminar_imagenes_storage,
    validar_propiedad_urls_media,
)
from services.institucion_service import obtener_institucion_aprobada, obtener_resumen_cupo

logger = logging.getLogger(__name__)


def _validar_uuid(val: str, label: str = "ID") -> None:
    try:
        uuid.UUID(str(val))
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{label} inválido.")


def obtener_perfil_completo_propio(user_id: str) -> Dict[str, Any]:
    """Retorna el perfil institucional completo (5 pestañas) + cupo + límites de carga."""
    info = obtener_institucion_aprobada(user_id)
    cupo = obtener_resumen_cupo(user_id, info["cupo_maximo"])

    pubs_res = (
        supabase.table("institucion_publicaciones")
        .select("id, tipo, estado")
        .eq("institucion_id", user_id)
        .execute()
    )
    pubs = pubs_res.data or []
    conteos = {
        "actividad": sum(1 for p in pubs if p.get("tipo") == "actividad"),
        "servicio": sum(1 for p in pubs if p.get("tipo") == "servicio"),
        "novedad": sum(1 for p in pubs if p.get("tipo") == "novedad"),
        "borradores": sum(1 for p in pubs if p.get("estado") == "borrador"),
        "ocultos": sum(1 for p in pubs if p.get("estado") == "oculto"),
    }

    return {
        "institucion": info["institucion"],
        "perfil": info["perfil"],
        "cupo": cupo,
        "conteos": conteos,
        "limites_media": {
            "max_imagenes_por_publicacion": MAX_IMAGES_PER_PUBLICACION,
            "max_tamano_mb": MAX_IMAGE_SIZE_MB,
            "formatos_permitidos": ["image/jpeg", "image/png", "image/webp", "image/avif"],
        },
    }


def actualizar_informacion_institucion(
    user_id: str,
    dto: InstitucionInfoUpdateDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    actor_email: Optional[str] = None,
) -> Dict[str, Any]:
    """Actualiza la pestaña Información (sin duplicar registros) y limpia imágenes reemplazadas."""
    info = obtener_institucion_aprobada(user_id)
    inst_ant = info["institucion"] or {}
    update_data = dto.dict(exclude_unset=True)

    if not update_data:
        return {"message": "Sin cambios", "institucion": inst_ant}

    # Proteger columnas NOT NULL de public.instituciones ante valores vacíos enviados como None
    for not_null_col in ("denominacion", "domicilio_fisico", "presidente_nombre"):
        if not_null_col in update_data and not update_data[not_null_col]:
            update_data.pop(not_null_col, None)

    if not update_data:
        return {"message": "Sin cambios", "institucion": inst_ant}

    # Verificar que logo/portada nuevos pertenezcan a esta institución
    nuevas_urls = [u for u in (update_data.get("logo_url"), update_data.get("imagen_portada_url")) if u]
    if nuevas_urls:
        validar_propiedad_urls_media(nuevas_urls, user_id)

    res = supabase.table("instituciones").update(update_data).eq("id", user_id).execute()

    # Limpiar logo o portada antiguos en Storage si fueron reemplazados o quitados
    urls_a_limpiar: List[str] = []
    if "logo_url" in update_data and inst_ant.get("logo_url") and inst_ant.get("logo_url") != update_data.get("logo_url"):
        urls_a_limpiar.append(inst_ant["logo_url"])
    if (
        "imagen_portada_url" in update_data
        and inst_ant.get("imagen_portada_url")
        and inst_ant.get("imagen_portada_url") != update_data.get("imagen_portada_url")
    ):
        urls_a_limpiar.append(inst_ant["imagen_portada_url"])
    if urls_a_limpiar:
        eliminar_imagenes_storage(urls_a_limpiar, institucion_id_owner=user_id)

    # Sincronizar campos espejo en public.profiles
    profile_sync: Dict[str, Any] = {}
    if update_data.get("denominacion"):
        profile_sync["nombre_apellido"] = update_data["denominacion"]
    if update_data.get("tipo_institucion"):
        profile_sync["rubro"] = update_data["tipo_institucion"]
    if update_data.get("municipio"):
        profile_sync["municipio"] = update_data["municipio"]
    if "barrio" in update_data:
        profile_sync["barrio"] = update_data["barrio"]
    if update_data.get("provincia"):
        profile_sync["provincia"] = update_data["provincia"]
    if update_data.get("domicilio_fisico"):
        profile_sync["direccion"] = update_data["domicilio_fisico"]
    if "logo_url" in update_data:
        profile_sync["foto_url"] = update_data["logo_url"]
    if profile_sync:
        supabase.table("profiles").update(profile_sync).eq("id", user_id).execute()

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=user_id,
        email_usuario=actor_email,
        rol_usuario="INSTITUCION",
        accion="UPDATE_INFO",
        tabla="instituciones",
        registro_id=user_id,
        datos_anteriores={k: inst_ant.get(k) for k in update_data.keys()},
        datos_nuevos=update_data,
        modulo="Instituciones - Información",
        request=request,
    )

    return {
        "message": "Información institucional actualizada correctamente.",
        "institucion": res.data[0] if res.data else {**inst_ant, **update_data},
    }


def actualizar_contacto_institucion(
    user_id: str,
    dto: InstitucionContactoUpdateDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    actor_email: Optional[str] = None,
) -> Dict[str, Any]:
    """Actualiza la pestaña Contacto (sin duplicar registros)."""
    info = obtener_institucion_aprobada(user_id)
    inst_ant = info["institucion"] or {}
    update_data = dto.dict(exclude_unset=True)

    if not update_data:
        return {"message": "Sin cambios", "institucion": inst_ant}

    # Proteger columnas NOT NULL de public.instituciones si llegan vacías desde el formulario
    for not_null_col in ("telefono", "email", "domicilio_fisico"):
        if not_null_col in update_data and not update_data[not_null_col]:
            update_data.pop(not_null_col, None)

    if not update_data:
        return {"message": "Sin cambios", "institucion": inst_ant}

    try:
        if update_data.get("instagram_url"):
            update_data["instagram_url"] = normalize_instagram_url(update_data["instagram_url"])
        if update_data.get("facebook_url"):
            update_data["facebook_url"] = normalize_social_url(update_data["facebook_url"])
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    if update_data.get("sitio_web") and not update_data["sitio_web"].startswith(("http://", "https://")):
        update_data["sitio_web"] = f"https://{update_data['sitio_web']}"
    if update_data.get("email"):
        update_data["email"] = update_data["email"].lower().strip()

    res = supabase.table("instituciones").update(update_data).eq("id", user_id).execute()

    profile_sync: Dict[str, Any] = {}
    if update_data.get("telefono"):
        profile_sync["telefono"] = update_data["telefono"]
    if update_data.get("domicilio_fisico"):
        profile_sync["direccion"] = update_data["domicilio_fisico"]
    if update_data.get("municipio"):
        profile_sync["municipio"] = update_data["municipio"]
    if "barrio" in update_data:
        profile_sync["barrio"] = update_data["barrio"]
    if profile_sync:
        supabase.table("profiles").update(profile_sync).eq("id", user_id).execute()

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=user_id,
        email_usuario=actor_email,
        rol_usuario="INSTITUCION",
        accion="UPDATE_CONTACTO",
        tabla="instituciones",
        registro_id=user_id,
        datos_anteriores={k: inst_ant.get(k) for k in update_data.keys()},
        datos_nuevos=update_data,
        modulo="Instituciones - Contacto",
        request=request,
    )

    return {
        "message": "Datos de contacto actualizados correctamente.",
        "institucion": res.data[0] if res.data else {**inst_ant, **update_data},
    }


# ─── CRUD DE PUBLICACIONES (ACTIVIDADES / SERVICIOS / NOVEDADES) ─────────────

def listar_publicaciones_propias(
    user_id: str,
    tipo: Optional[str] = None,
    estado: Optional[str] = None,
) -> List[Dict[str, Any]]:
    obtener_institucion_aprobada(user_id)

    query = (
        supabase.table("institucion_publicaciones")
        .select("*")
        .eq("institucion_id", user_id)
        .order("created_at", desc=True)
    )
    if tipo:
        tipo_norm = tipo.strip().lower()
        if tipo_norm not in TIPOS_PUBLICACION_VALIDOS:
            raise HTTPException(status_code=400, detail="Tipo de publicación inválido.")
        query = query.eq("tipo", tipo_norm)
    if estado:
        est_norm = estado.strip().lower()
        if est_norm not in ESTADOS_MODERACION_ADMIN:
            raise HTTPException(status_code=400, detail="Estado de publicación inválido.")
        query = query.eq("estado", est_norm)

    res = query.execute()
    return res.data or []


def crear_publicacion_institucion(
    user_id: str,
    dto: PublicacionInstitucionCreateDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    actor_email: Optional[str] = None,
) -> Dict[str, Any]:
    """Crea una publicación asociada estrictamente a la institución autenticada (user_id)."""
    obtener_institucion_aprobada(user_id)
    validar_propiedad_urls_media(dto.imagenes, user_id)

    insert_data: Dict[str, Any] = {
        "institucion_id": user_id,  # Siempre forzado desde el JWT autenticado
        "tipo": dto.tipo,
        "titulo": dto.titulo,
        "descripcion": dto.descripcion,
        "fecha_evento": dto.fecha_evento.isoformat() if dto.fecha_evento else None,
        "horario": dto.horario,
        "lugar": dto.lugar,
        "info_adicional": dto.info_adicional,
        "imagenes": dto.imagenes,
        "estado": dto.estado,
    }

    res = supabase.table("institucion_publicaciones").insert(insert_data).execute()
    created = res.data[0] if res.data else insert_data

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=user_id,
        email_usuario=actor_email,
        rol_usuario="INSTITUCION",
        accion="CREATE",
        tabla="institucion_publicaciones",
        registro_id=str(created.get("id", "")),
        datos_anteriores=None,
        datos_nuevos={"tipo": dto.tipo, "titulo": dto.titulo, "estado": dto.estado},
        modulo=f"Instituciones - {dto.tipo.capitalize()}",
        request=request,
    )

    return {
        "message": "Publicación guardada como borrador." if dto.estado == "borrador" else "Publicación creada correctamente.",
        "publicacion": created,
    }


def actualizar_publicacion_institucion(
    user_id: str,
    pub_id: str,
    dto: PublicacionInstitucionUpdateDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    actor_email: Optional[str] = None,
) -> Dict[str, Any]:
    """Edita una publicación verificando propiedad estricta y limpiando fotos removidas."""
    _validar_uuid(pub_id, "ID de publicación")
    obtener_institucion_aprobada(user_id)

    existing_res = (
        supabase.table("institucion_publicaciones")
        .select("*")
        .eq("id", pub_id)
        .execute()
    )
    if not existing_res.data:
        raise HTTPException(status_code=404, detail="Publicación no encontrada.")

    existing = existing_res.data[0]
    if existing.get("institucion_id") != user_id:
        raise HTTPException(
            status_code=403,
            detail="No tenés permiso para modificar publicaciones de otra institución.",
        )

    update_data = dto.dict(exclude_unset=True)
    if not update_data:
        return {"message": "Sin cambios", "publicacion": existing}

    # Si un administrador ocultó esta publicación, la institución no puede volver a publicarla por su cuenta
    if existing.get("estado") == "oculto" and update_data.get("estado") == "publicado":
        raise HTTPException(
            status_code=403,
            detail="Esta publicación fue ocultada por moderación administrativa y solo un administrador puede rehabilitarla.",
        )

    if "fecha_evento" in update_data and update_data["fecha_evento"] is not None:
        update_data["fecha_evento"] = update_data["fecha_evento"].isoformat()

    removed_images: List[str] = []
    if "imagenes" in update_data and update_data["imagenes"] is not None:
        validar_propiedad_urls_media(update_data["imagenes"], user_id)
        old_imgs = existing.get("imagenes") or []
        new_set = set(update_data["imagenes"])
        removed_images = [u for u in old_imgs if u not in new_set]

    res = (
        supabase.table("institucion_publicaciones")
        .update(update_data)
        .eq("id", pub_id)
        .eq("institucion_id", user_id)
        .execute()
    )

    if removed_images:
        eliminar_imagenes_storage(removed_images, institucion_id_owner=user_id)

    updated = res.data[0] if res.data else {**existing, **update_data}

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=user_id,
        email_usuario=actor_email,
        rol_usuario="INSTITUCION",
        accion="UPDATE",
        tabla="institucion_publicaciones",
        registro_id=pub_id,
        datos_anteriores={"titulo": existing.get("titulo"), "estado": existing.get("estado")},
        datos_nuevos=update_data,
        modulo=f"Instituciones - {str(existing.get('tipo', 'contenido')).capitalize()}",
        request=request,
    )

    return {
        "message": "Publicación actualizada correctamente.",
        "publicacion": updated,
    }


def eliminar_publicacion_institucion(
    user_id: str,
    pub_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    actor_email: Optional[str] = None,
) -> Dict[str, Any]:
    """Elimina una publicación propia y remueve sus imágenes asociadas del Storage (sin huérfanos)."""
    _validar_uuid(pub_id, "ID de publicación")
    obtener_institucion_aprobada(user_id)

    existing_res = (
        supabase.table("institucion_publicaciones")
        .select("*")
        .eq("id", pub_id)
        .execute()
    )
    if not existing_res.data:
        raise HTTPException(status_code=404, detail="Publicación no encontrada.")

    existing = existing_res.data[0]
    if existing.get("institucion_id") != user_id:
        raise HTTPException(
            status_code=403,
            detail="No tenés permiso para eliminar publicaciones de otra institución.",
        )

    supabase.table("institucion_publicaciones").delete().eq("id", pub_id).eq("institucion_id", user_id).execute()

    old_imgs = existing.get("imagenes") or []
    if old_imgs:
        eliminar_imagenes_storage(old_imgs, institucion_id_owner=user_id)

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=user_id,
        email_usuario=actor_email,
        rol_usuario="INSTITUCION",
        accion="DELETE",
        tabla="institucion_publicaciones",
        registro_id=pub_id,
        datos_anteriores={"titulo": existing.get("titulo"), "tipo": existing.get("tipo")},
        datos_nuevos=None,
        modulo=f"Instituciones - {str(existing.get('tipo', 'contenido')).capitalize()}",
        request=request,
    )

    return {"status": "success", "message": "Publicación eliminada correctamente."}


# ─── VISTAS PÚBLICAS PARA SOCIOS ─────────────────────────────────────────────

def obtener_perfil_publico_institucion(institucion_id: str) -> Dict[str, Any]:
    """Retorna el perfil público completo (5 pestañas) de una institución aprobada."""
    _validar_uuid(institucion_id, "ID de institución")

    prof_res = (
        supabase.table("profiles")
        .select("id, estado, rol")
        .eq("id", institucion_id)
        .execute()
    )
    if not prof_res.data or prof_res.data[0].get("rol") != "INSTITUCION" or prof_res.data[0].get("estado") != "APROBADO":
        raise HTTPException(status_code=404, detail="Institución no encontrada o no habilitada.")

    inst_res = (
        supabase.table("instituciones")
        .select(
            "id, denominacion, cuit, tipo_institucion, personeria_juridica, "
            "domicilio_fisico, municipio, barrio, provincia, telefono, whatsapp, email, "
            "presidente_nombre, logo_url, imagen_portada_url, sitio_web, "
            "instagram_url, facebook_url, ubicacion_maps, descripcion, info_adicional"
        )
        .eq("id", institucion_id)
        .eq("estado", "ACTIVO")
        .execute()
    )
    if not inst_res.data:
        raise HTTPException(status_code=404, detail="Institución no encontrada.")

    pubs_res = (
        supabase.table("institucion_publicaciones")
        .select("*")
        .eq("institucion_id", institucion_id)
        .eq("estado", "publicado")
        .order("created_at", desc=True)
        .execute()
    )
    pubs = pubs_res.data or []

    return {
        "institucion": inst_res.data[0],
        "actividades": [p for p in pubs if p.get("tipo") == "actividad"],
        "servicios": [p for p in pubs if p.get("tipo") == "servicio"],
        "novedades": [p for p in pubs if p.get("tipo") == "novedad"],
    }


def _es_fecha_iso_valida(val: Any) -> Optional[str]:
    """Valida que el valor represente una fecha ISO YYYY-MM-DD válida."""
    if not val:
        return None
    raw = str(val).strip()[:10]
    try:
        parsed = date.fromisoformat(raw)
        return parsed.isoformat()
    except ValueError:
        return None


def _normalizar_texto_filtro(val: Optional[str]) -> str:
    if not val:
        return ""
    import unicodedata

    nfkd = unicodedata.normalize("NFKD", str(val).strip().lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _obtener_mapa_instituciones_activas() -> Dict[str, Dict[str, Any]]:
    """
    Retorna un diccionario {id: datos_publicos} únicamente con instituciones
    cuyo perfil esté APROBADO y cuyo registro institucional esté ACTIVO.
    """
    prof_res = (
        supabase.table("profiles")
        .select("id")
        .eq("rol", "INSTITUCION")
        .eq("estado", "APROBADO")
        .execute()
    )
    aprobados_ids = [p["id"] for p in (prof_res.data or []) if p.get("id")]
    if not aprobados_ids:
        return {}

    inst_res = (
        supabase.table("instituciones")
        .select(
            "id, denominacion, tipo_institucion, domicilio_fisico, municipio, "
            "provincia, telefono, whatsapp, email, logo_url, imagen_portada_url, "
            "sitio_web, instagram_url, facebook_url, ubicacion_maps"
        )
        .in_("id", aprobados_ids)
        .eq("estado", "ACTIVO")
        .execute()
    )
    return {inst["id"]: inst for inst in (inst_res.data or []) if inst.get("id")}


def _resumen_publico_institucion(inst: Dict[str, Any]) -> Dict[str, Any]:
    """Expone únicamente campos públicos seguros de la institución."""
    return {
        "id": inst.get("id"),
        "denominacion": inst.get("denominacion") or "Institución Adherida",
        "tipo_institucion": inst.get("tipo_institucion"),
        "municipio": inst.get("municipio"),
        "provincia": inst.get("provincia") or "Corrientes",
        "domicilio_fisico": inst.get("domicilio_fisico"),
        "logo_url": inst.get("logo_url"),
        "imagen_portada_url": inst.get("imagen_portada_url"),
        "telefono": inst.get("telefono"),
        "whatsapp": inst.get("whatsapp"),
        "instagram_url": inst.get("instagram_url"),
        "facebook_url": inst.get("facebook_url"),
        "sitio_web": inst.get("sitio_web"),
        "ubicacion_maps": inst.get("ubicacion_maps"),
    }


def _sanitizar_publicacion_publica(pub: Dict[str, Any], inst: Dict[str, Any]) -> Dict[str, Any]:
    """Retorna únicamente los campos públicos de una publicación (sin metadatos de moderación/admin)."""
    return {
        "id": pub.get("id"),
        "institucion_id": pub.get("institucion_id"),
        "tipo": pub.get("tipo"),
        "titulo": pub.get("titulo"),
        "descripcion": pub.get("descripcion"),
        "fecha_evento": pub.get("fecha_evento"),
        "horario": pub.get("horario"),
        "lugar": pub.get("lugar"),
        "info_adicional": pub.get("info_adicional"),
        "imagenes": pub.get("imagenes") or [],
        "estado": "publicado",
        "created_at": pub.get("created_at"),
        "updated_at": pub.get("updated_at"),
        "institucion": _resumen_publico_institucion(inst),
    }


def listar_publicaciones_publicas_institucion(
    institucion_id: str,
    tipo: Optional[str] = None,
) -> List[Dict[str, Any]]:
    _validar_uuid(institucion_id, "ID de institución")
    mapa_inst = _obtener_mapa_instituciones_activas()
    inst = mapa_inst.get(institucion_id)
    if not inst:
        raise HTTPException(status_code=404, detail="Institución no encontrada o no habilitada.")

    query = (
        supabase.table("institucion_publicaciones")
        .select("*")
        .eq("institucion_id", institucion_id)
        .eq("estado", "publicado")
        .order("created_at", desc=True)
    )
    if tipo:
        tipo_norm = tipo.strip().lower()
        if tipo_norm not in TIPOS_PUBLICACION_VALIDOS:
            raise HTTPException(status_code=400, detail="Tipo inválido.")
        query = query.eq("tipo", tipo_norm)
    res = query.execute()
    return [_sanitizar_publicacion_publica(p, inst) for p in (res.data or [])]


def listar_feed_publico_instituciones(
    tipo: Optional[str] = None,
    municipio: Optional[str] = None,
    solo_con_fecha: bool = False,
    fecha_desde: Optional[str] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """
    Consulta publicaciones públicas (estado='publicado') desde institucion_publicaciones
    pertenecientes exclusivamente a instituciones aprobadas y activas.
    Fuente única de verdad: no duplica registros en otras tablas.
    """
    mapa_inst = _obtener_mapa_instituciones_activas()
    if not mapa_inst:
        return []

    query = (
        supabase.table("institucion_publicaciones")
        .select("*")
        .in_("institucion_id", list(mapa_inst.keys()))
        .eq("estado", "publicado")
    )
    if tipo:
        tipo_norm = tipo.strip().lower()
        if tipo_norm not in TIPOS_PUBLICACION_VALIDOS:
            raise HTTPException(status_code=400, detail="Tipo de publicación inválido.")
        query = query.eq("tipo", tipo_norm)

    if solo_con_fecha:
        query = query.order("fecha_evento", desc=False)
    else:
        query = query.order("created_at", desc=True)

    safe_limit = max(1, min(int(limit or 100), 200))
    res = query.limit(safe_limit).execute()
    raw_pubs = res.data or []

    mun_norm = _normalizar_texto_filtro(municipio)
    fecha_desde_norm = _es_fecha_iso_valida(fecha_desde) if fecha_desde else None

    resultados: List[Dict[str, Any]] = []
    for pub in raw_pubs:
        if pub.get("estado") != "publicado":
            continue
        inst = mapa_inst.get(pub.get("institucion_id", ""))
        if not inst:
            continue

        fecha_valida = _es_fecha_iso_valida(pub.get("fecha_evento"))
        if solo_con_fecha and not fecha_valida:
            continue
        if fecha_desde_norm and fecha_valida and fecha_valida < fecha_desde_norm:
            continue

        if mun_norm:
            inst_mun = _normalizar_texto_filtro(inst.get("municipio"))
            pub_lugar = _normalizar_texto_filtro(pub.get("lugar"))
            if mun_norm not in inst_mun and mun_norm not in pub_lugar:
                continue

        resultados.append(_sanitizar_publicacion_publica(pub, inst))

    if solo_con_fecha:
        resultados.sort(key=lambda item: (item.get("fecha_evento") or "9999-12-31", item.get("horario") or ""))
    else:
        resultados.sort(
            key=lambda item: item.get("created_at") or item.get("fecha_evento") or "",
            reverse=True,
        )

    return resultados


def obtener_publicacion_publica_institucion(pub_id: str) -> Dict[str, Any]:
    """
    Retorna el detalle público de una publicación institucional (actividad, servicio o novedad).
    Bloquea borradores, contenido ocultado por moderación o instituciones no habilitadas.
    """
    _validar_uuid(pub_id, "ID de publicación")

    pub_res = (
        supabase.table("institucion_publicaciones")
        .select("*")
        .eq("id", pub_id)
        .execute()
    )
    if not pub_res.data:
        raise HTTPException(status_code=404, detail="Publicación no encontrada.")

    pub = pub_res.data[0]
    if pub.get("estado") != "publicado":
        raise HTTPException(status_code=404, detail="Publicación no disponible.")

    mapa_inst = _obtener_mapa_instituciones_activas()
    inst = mapa_inst.get(pub.get("institucion_id", ""))
    if not inst:
        raise HTTPException(status_code=404, detail="Institución no disponible.")

    return {"publicacion": _sanitizar_publicacion_publica(pub, inst)}


def proyectar_actividades_instituciones_para_agenda(
    municipio: Optional[str] = None,
    fecha_desde: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Proyecta en lectura las actividades publicadas con fecha válida desde
    public.institucion_publicaciones hacia el formato consumido por Agenda Rural.
    Conserva origen='institucion' y slug=None (no depende de eventos_sociales).
    """
    actividades = listar_feed_publico_instituciones(
        tipo="actividad",
        municipio=municipio,
        solo_con_fecha=True,
        fecha_desde=fecha_desde,
        limit=150,
    )
    proyectadas: List[Dict[str, Any]] = []
    for pub in actividades:
        inst = pub.get("institucion") or {}
        imgs = pub.get("imagenes") or []
        portada = imgs[0] if imgs else (inst.get("imagen_portada_url") or inst.get("logo_url"))
        lugar = pub.get("lugar") or inst.get("domicilio_fisico") or inst.get("municipio") or "A definir"

        proyectadas.append({
            "id": pub["id"],
            "publicacion_id": pub["id"],
            "origen": "institucion",
            "fuente": "institucion",
            "tipo": "Actividad Institucional",
            "titulo": pub["titulo"],
            "descripcion": pub["descripcion"],
            "fecha": pub["fecha_evento"],
            "fecha_evento": pub["fecha_evento"],
            "hora": pub.get("horario") or "",
            "horario": pub.get("horario") or "",
            "lugar": lugar,
            "municipio": inst.get("municipio"),
            "imagen_url": portada,
            "imagenes": imgs,
            "info_adicional": pub.get("info_adicional"),
            "slug": None,
            "estado": "publicado",
            "created_at": pub.get("created_at"),
            "link_whatsapp": inst.get("whatsapp") or inst.get("telefono"),
            "link_instagram": inst.get("instagram_url"),
            "link_facebook": inst.get("facebook_url"),
            "link_externo": inst.get("sitio_web"),
            "institucion": {
                "id": inst.get("id"),
                "denominacion": inst.get("denominacion"),
                "tipo_institucion": inst.get("tipo_institucion"),
                "municipio": inst.get("municipio"),
                "logo_url": inst.get("logo_url"),
            },
        })
    return proyectadas


# ─── MODERACIÓN ADMINISTRATIVA ───────────────────────────────────────────────

def admin_listar_publicaciones(
    institucion_id: Optional[str] = None,
    tipo: Optional[str] = None,
    estado: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Lista todas las publicaciones de todas las instituciones para moderación admin."""
    query = (
        supabase.table("institucion_publicaciones")
        .select("*, institucion:instituciones(id, denominacion, municipio, tipo_institucion, logo_url)")
        .order("created_at", desc=True)
    )
    if institucion_id:
        _validar_uuid(institucion_id, "ID de institución")
        query = query.eq("institucion_id", institucion_id)
    if tipo:
        tipo_norm = tipo.strip().lower()
        if tipo_norm not in TIPOS_PUBLICACION_VALIDOS:
            raise HTTPException(status_code=400, detail="Tipo inválido.")
        query = query.eq("tipo", tipo_norm)
    if estado:
        est_norm = estado.strip().lower()
        if est_norm not in ESTADOS_MODERACION_ADMIN:
            raise HTTPException(status_code=400, detail="Estado inválido.")
        query = query.eq("estado", est_norm)

    res = query.execute()
    return res.data or []


def admin_moderar_publicacion(
    pub_id: str,
    dto: ModeracionPublicacionDTO,
    admin_user: Any,
    request: Request,
    background_tasks: BackgroundTasks,
) -> Dict[str, Any]:
    """Permite a un administrador ocultar o rehabilitar una publicación institucional."""
    _validar_uuid(pub_id, "ID de publicación")
    existing_res = supabase.table("institucion_publicaciones").select("*").eq("id", pub_id).execute()
    if not existing_res.data:
        raise HTTPException(status_code=404, detail="Publicación no encontrada.")
    existing = existing_res.data[0]

    update_payload = {
        "estado": dto.estado,
        "motivo_moderacion": dto.motivo_moderacion if dto.estado == "oculto" else None,
        "moderado_por": admin_user.id,
        "moderado_at": datetime.now(timezone.utc).isoformat(),
    }
    res = supabase.table("institucion_publicaciones").update(update_payload).eq("id", pub_id).execute()

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=admin_user.id,
        email_usuario=admin_user.email,
        rol_usuario="ADMIN",
        accion="MODERAR_PUBLICACION",
        tabla="institucion_publicaciones",
        registro_id=pub_id,
        datos_anteriores={"estado": existing.get("estado")},
        datos_nuevos=update_payload,
        modulo="Moderación Instituciones",
        request=request,
    )

    return {
        "status": "success",
        "message": f"Publicación marcada como '{dto.estado}'.",
        "publicacion": res.data[0] if res.data else {**existing, **update_payload},
    }


def admin_eliminar_publicacion(
    pub_id: str,
    admin_user: Any,
    request: Request,
    background_tasks: BackgroundTasks,
) -> Dict[str, Any]:
    """Permite a un administrador retirar definitivamente una publicación y sus imágenes."""
    _validar_uuid(pub_id, "ID de publicación")
    existing_res = supabase.table("institucion_publicaciones").select("*").eq("id", pub_id).execute()
    if not existing_res.data:
        raise HTTPException(status_code=404, detail="Publicación no encontrada.")
    existing = existing_res.data[0]

    supabase.table("institucion_publicaciones").delete().eq("id", pub_id).execute()

    old_imgs = existing.get("imagenes") or []
    if old_imgs:
        eliminar_imagenes_storage(old_imgs, institucion_id_owner=None)

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=admin_user.id,
        email_usuario=admin_user.email,
        rol_usuario="ADMIN",
        accion="ADMIN_DELETE",
        tabla="institucion_publicaciones",
        registro_id=pub_id,
        datos_anteriores={"titulo": existing.get("titulo"), "institucion_id": existing.get("institucion_id")},
        datos_nuevos=None,
        modulo="Moderación Instituciones",
        request=request,
    )

    return {"status": "success", "message": "Publicación retirada correctamente por administración."}
