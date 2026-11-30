import logging
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile, status

from core.rate_limit import limiter
from core.security import get_current_admin, get_current_user
from schemas.institucion_contenido import (
    EliminarMediaRequest,
    InstitucionContactoUpdateDTO,
    InstitucionInfoUpdateDTO,
    ModeracionPublicacionDTO,
    PublicacionInstitucionCreateDTO,
    PublicacionInstitucionUpdateDTO,
)
from services.institucion_contenido_service import (
    actualizar_contacto_institucion,
    actualizar_informacion_institucion,
    actualizar_publicacion_institucion,
    admin_eliminar_publicacion,
    admin_listar_publicaciones,
    admin_moderar_publicacion,
    crear_publicacion_institucion,
    eliminar_publicacion_institucion,
    listar_feed_publico_instituciones,
    listar_publicaciones_propias,
    listar_publicaciones_publicas_institucion,
    obtener_perfil_completo_propio,
    obtener_perfil_publico_institucion,
    obtener_publicacion_publica_institucion,
)
from services.institucion_media_service import (
    eliminar_imagenes_storage,
    subir_imagen_institucion,
    validar_propiedad_urls_media,
)
from services.institucion_service import obtener_institucion_aprobada

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Instituciones - Perfil y Contenidos"])


# ─── PANEL PRIVADO DE LA INSTITUCIÓN AUTENTICADA ─────────────────────────────

@router.get("/api/mi-institucion/perfil")
def get_mi_institucion_perfil(current_user=Depends(get_current_user)):
    """Retorna la información completa de las 5 pestañas, cupo y límites de carga."""
    return obtener_perfil_completo_propio(current_user.id)


@router.put("/api/mi-institucion/informacion")
def put_mi_institucion_informacion(
    req: InstitucionInfoUpdateDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Actualiza la pestaña Información de la institución autenticada."""
    return actualizar_informacion_institucion(
        user_id=current_user.id,
        dto=req,
        request=request,
        background_tasks=background_tasks,
        actor_email=current_user.email,
    )


@router.put("/api/mi-institucion/contacto")
def put_mi_institucion_contacto(
    req: InstitucionContactoUpdateDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Actualiza la pestaña Contacto de la institución autenticada."""
    return actualizar_contacto_institucion(
        user_id=current_user.id,
        dto=req,
        request=request,
        background_tasks=background_tasks,
        actor_email=current_user.email,
    )


@router.post("/api/mi-institucion/media", status_code=status.HTTP_201_CREATED)
@limiter.limit("30/minute")
async def upload_mi_institucion_media(
    request: Request,
    file: UploadFile = File(...),
    carpeta: str = Form("actividad"),
    current_user=Depends(get_current_user),
):
    """
    Sube, valida (magic bytes reales + máx 5 MB) y optimiza una imagen
    al bucket 'instituciones-media' dentro de la carpeta privada {institucion_id}/{carpeta}/.
    """
    obtener_institucion_aprobada(current_user.id)
    return await subir_imagen_institucion(
        institucion_id=current_user.id,
        file=file,
        carpeta=carpeta,
    )


@router.delete("/api/mi-institucion/media")
def delete_mi_institucion_media(
    req: EliminarMediaRequest,
    current_user=Depends(get_current_user),
):
    """Elimina una imagen propia de la institución en Storage (previene archivos huérfanos)."""
    obtener_institucion_aprobada(current_user.id)
    validar_propiedad_urls_media([req.url], current_user.id)
    eliminados = eliminar_imagenes_storage([req.url], institucion_id_owner=current_user.id)
    return {"status": "success", "eliminados": eliminados}


@router.get("/api/mi-institucion/publicaciones")
def get_mis_publicaciones(
    tipo: Optional[str] = None,
    estado: Optional[str] = None,
    current_user=Depends(get_current_user),
):
    """Lista las publicaciones propias (actividades, servicios, novedades) de la institución."""
    publicaciones = listar_publicaciones_propias(current_user.id, tipo=tipo, estado=estado)
    return {"publicaciones": publicaciones}


@router.post("/api/mi-institucion/publicaciones", status_code=status.HTTP_201_CREATED)
def post_mi_publicacion(
    req: PublicacionInstitucionCreateDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Crea una actividad, servicio o novedad asociada automáticamente a la institución autenticada."""
    return crear_publicacion_institucion(
        user_id=current_user.id,
        dto=req,
        request=request,
        background_tasks=background_tasks,
        actor_email=current_user.email,
    )


@router.put("/api/mi-institucion/publicaciones/{pub_id}")
def put_mi_publicacion(
    pub_id: str,
    req: PublicacionInstitucionUpdateDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Edita una publicación propia de la institución."""
    return actualizar_publicacion_institucion(
        user_id=current_user.id,
        pub_id=pub_id,
        dto=req,
        request=request,
        background_tasks=background_tasks,
        actor_email=current_user.email,
    )


@router.delete("/api/mi-institucion/publicaciones/{pub_id}")
def delete_mi_publicacion(
    pub_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Elimina una publicación propia y sus imágenes asociadas."""
    return eliminar_publicacion_institucion(
        user_id=current_user.id,
        pub_id=pub_id,
        request=request,
        background_tasks=background_tasks,
        actor_email=current_user.email,
    )


# ─── FEED PÚBLICO Y PERFIL INSTITUCIONAL PARA SOCIOS ─────────────────────────

@router.get("/api/instituciones/publicaciones")
@limiter.limit("60/minute")
def get_feed_publicaciones_instituciones(
    request: Request,
    tipo: Optional[str] = None,
    municipio: Optional[str] = None,
    limit: int = 100,
):
    """
    Retorna el feed público de actividades, servicios o novedades publicadas
    por instituciones aprobadas y activas (sin borradores ni ocultos).
    """
    publicaciones = listar_feed_publico_instituciones(
        tipo=tipo,
        municipio=municipio,
        limit=limit,
    )
    return {"publicaciones": publicaciones}


@router.get("/api/instituciones/publicaciones/{pub_id}")
@limiter.limit("60/minute")
def get_publicacion_publica_detalle(pub_id: str, request: Request):
    """Retorna el detalle público de una publicación institucional específica por ID."""
    return obtener_publicacion_publica_institucion(pub_id)


@router.get("/api/instituciones/{institucion_id}/perfil")
@limiter.limit("60/minute")
def get_institucion_perfil_publico(institucion_id: str, request: Request):
    """Retorna el perfil público completo (5 pestañas) de una institución aprobada."""
    return obtener_perfil_publico_institucion(institucion_id)


@router.get("/api/instituciones/{institucion_id}/publicaciones")
@limiter.limit("60/minute")
def get_institucion_publicaciones_publicas(
    institucion_id: str,
    request: Request,
    tipo: Optional[str] = None,
):
    """Retorna publicaciones publicadas de una institución (actividades, servicios o novedades)."""
    return {"publicaciones": listar_publicaciones_publicas_institucion(institucion_id, tipo=tipo)}


# ─── MODERACIÓN ADMINISTRATIVA ───────────────────────────────────────────────

@router.get("/api/admin/instituciones/publicaciones")
def get_admin_instituciones_publicaciones(
    institucion_id: Optional[str] = None,
    tipo: Optional[str] = None,
    estado: Optional[str] = None,
    admin_user=Depends(get_current_admin),
):
    """[ADMIN] Consulta todas las actividades, servicios y novedades publicadas por las instituciones."""
    return {"publicaciones": admin_listar_publicaciones(institucion_id=institucion_id, tipo=tipo, estado=estado)}


@router.patch("/api/admin/instituciones/publicaciones/{pub_id}/moderacion")
def patch_admin_moderar_publicacion(
    pub_id: str,
    req: ModeracionPublicacionDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """[ADMIN] Oculta o rehabilita una publicación institucional inapropiada."""
    return admin_moderar_publicacion(
        pub_id=pub_id,
        dto=req,
        admin_user=admin_user,
        request=request,
        background_tasks=background_tasks,
    )


@router.delete("/api/admin/instituciones/publicaciones/{pub_id}")
def delete_admin_institucion_publicacion(
    pub_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """[ADMIN] Retira definitivamente una publicación institucional y limpia sus imágenes."""
    return admin_eliminar_publicacion(
        pub_id=pub_id,
        admin_user=admin_user,
        request=request,
        background_tasks=background_tasks,
    )
