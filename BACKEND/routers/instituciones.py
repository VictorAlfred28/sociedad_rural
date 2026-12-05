import logging
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from core.database import supabase
from core.rate_limit import limiter
from core.security import get_current_admin, get_current_user
from core.validators import normalize_instagram_url, normalize_social_url
from schemas.institucion import (
    AdminInstitucionUpdateDTO,
    AdminVincularEmpleadoInstitucionRequest,
    AltaEmpleadoInstitucionRequest,
    InstitucionDTO,
    InstitucionUpdateDTO,
    VincularEmpleadoInstitucionRequest,
)
from services.audit_service import registrar_auditoria
from services.institucion_service import (
    DEFAULT_CUPO_EMPLEADOS,
    cambiar_estado_empleado_institucion,
    crear_institucion,
    dar_alta_empleado_institucion,
    desvincular_empleado_institucion,
    obtener_institucion_aprobada,
    obtener_resumen_cupo,
    vincular_empleado_existente,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Instituciones"])


# ─── ENDPOINTS PÚBLICOS Y AUTORREGISTRO ──────────────────────────────────────

@router.get("/api/instituciones")
@limiter.limit("60/minute")
def listar_instituciones_publicas(
    request: Request,
    municipio: Optional[str] = None,
    tipo_institucion: Optional[str] = None,
):
    """Retorna la lista de instituciones aprobadas y activas, filtrable por municipio o tipo."""
    try:
        # Obtenemos IDs de perfiles INSTITUCION aprobados
        prof_res = (
            supabase.table("profiles")
            .select("id")
            .eq("rol", "INSTITUCION")
            .eq("estado", "APROBADO")
            .execute()
        )
        aprobados_ids = [p["id"] for p in (prof_res.data or [])]
        if not aprobados_ids:
            return {"instituciones": []}

        query = (
            supabase.table("instituciones")
            .select(
                "id, denominacion, cuit, tipo_institucion, domicilio_fisico, "
                "municipio, barrio, provincia, telefono, email, presidente_nombre, "
                "logo_url, sitio_web, instagram_url, facebook_url, descripcion"
            )
            .in_("id", aprobados_ids)
            .eq("estado", "ACTIVO")
            .order("denominacion")
        )
        if municipio:
            query = query.eq("municipio", municipio)
        if tipo_institucion:
            query = query.eq("tipo_institucion", tipo_institucion)

        res = query.execute()
        return {"instituciones": res.data or []}
    except Exception as e:
        logger.error(f"[GET /api/instituciones] Error: {e}")
        raise HTTPException(status_code=500, detail="Error interno al cargar instituciones")


@router.post("/api/register/institucion", status_code=status.HTTP_403_FORBIDDEN)
@limiter.limit("10/minute")
def register_institucion(request: Request):
    """
    Endpoint bloqueado por seguridad: el alta de Instituciones está restringida
    exclusivamente a administradores autorizados (POST /api/admin/instituciones).
    """
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=(
            "El registro público de Instituciones está deshabilitado. "
            "Solo un administrador autorizado puede dar de alta una Institución desde el panel de administración."
        ),
    )


# ─── PANEL PROPIO DE LA INSTITUCIÓN (/mi-institucion) ────────────────────────

@router.get("/api/mi-institucion")
def get_mi_institucion(current_user=Depends(get_current_user)):
    """Retorna los datos completos de la institución autenticada junto con el resumen de cupo (X / 6)."""
    info = obtener_institucion_aprobada(current_user.id)
    cupo = obtener_resumen_cupo(current_user.id, info["cupo_maximo"])
    return {
        "institucion": info["institucion"],
        "perfil": info["perfil"],
        "cupo": cupo,
    }


@router.put("/api/mi-institucion")
def update_mi_institucion(
    req: InstitucionUpdateDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Actualiza datos de contacto, domicilio y autoridades de la institución autenticada."""
    info = obtener_institucion_aprobada(current_user.id)
    update_data = req.dict(exclude_unset=True)
    if not update_data:
        return {"message": "Sin cambios", "institucion": info["institucion"]}

    try:
        if "instagram_url" in update_data and update_data["instagram_url"]:
            update_data["instagram_url"] = normalize_instagram_url(update_data["instagram_url"])
        if "facebook_url" in update_data and update_data["facebook_url"]:
            update_data["facebook_url"] = normalize_social_url(update_data["facebook_url"])
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

    try:
        res = (
            supabase.table("instituciones")
            .update(update_data)
            .eq("id", current_user.id)
            .execute()
        )

        # Mantener sincronizados los campos espejo en public.profiles
        profile_sync = {}
        if "denominacion" in update_data and update_data["denominacion"]:
            profile_sync["nombre_apellido"] = update_data["denominacion"]
        if "telefono" in update_data and update_data["telefono"]:
            profile_sync["telefono"] = update_data["telefono"]
        if "domicilio_fisico" in update_data and update_data["domicilio_fisico"]:
            profile_sync["direccion"] = update_data["domicilio_fisico"]
        if "municipio" in update_data and update_data["municipio"]:
            profile_sync["municipio"] = update_data["municipio"]
        if "barrio" in update_data:
            profile_sync["barrio"] = update_data["barrio"]
        if "provincia" in update_data and update_data["provincia"]:
            profile_sync["provincia"] = update_data["provincia"]
        if "tipo_institucion" in update_data and update_data["tipo_institucion"]:
            profile_sync["rubro"] = update_data["tipo_institucion"]

        if profile_sync:
            supabase.table("profiles").update(profile_sync).eq("id", current_user.id).execute()

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=current_user.id,
            email_usuario=current_user.email,
            rol_usuario="INSTITUCION",
            accion="UPDATE",
            tabla="instituciones",
            registro_id=current_user.id,
            datos_anteriores=info["institucion"],
            datos_nuevos=update_data,
            modulo="Instituciones",
            request=request,
        )

        return {
            "message": "Datos institucionales actualizados correctamente.",
            "institucion": res.data[0] if res.data else info["institucion"],
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("[PUT /api/mi-institucion] Error:")
        raise HTTPException(status_code=500, detail="Error al actualizar los datos de la institución.")


@router.get("/api/mi-institucion/empleados")
def listar_empleados_institucion(current_user=Depends(get_current_user)):
    """Lista los socios-empleados vinculados a la institución junto con el estado de cupo (usados / 6)."""
    info = obtener_institucion_aprobada(current_user.id)
    try:
        res = (
            supabase.table("profiles")
            .select(
                "id, nombre_apellido, dni, email, telefono, estado, numero_socio, "
                "tipo_vinculo, es_empleado_institucion, activo_empleado_institucion, "
                "fecha_vinculacion_institucion"
            )
            .eq("empleado_institucion_id", current_user.id)
            .order("fecha_vinculacion_institucion", desc=True)
            .execute()
        )
        cupo = obtener_resumen_cupo(current_user.id, info["cupo_maximo"])
        return {
            "empleados": res.data or [],
            "cupo": cupo,
        }
    except Exception:
        logger.exception("[GET /api/mi-institucion/empleados] Error:")
        raise HTTPException(status_code=500, detail="Error al obtener los empleados de la institución.")


@router.post("/api/mi-institucion/empleados/alta", status_code=status.HTTP_201_CREATED)
def alta_empleado_institucion(
    req: AltaEmpleadoInstitucionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """
    Da de alta un empleado nuevo como SOCIO bajo el cupo de la Institución (máximo 6 activos).
    El perfil queda en estado PENDIENTE hasta aprobación por Admin.
    """
    info = obtener_institucion_aprobada(current_user.id)
    return dar_alta_empleado_institucion(
        institucion_id=current_user.id,
        inst_info=info,
        req=req,
        request=request,
        background_tasks=background_tasks,
        actor_email=current_user.email,
    )


@router.post("/api/mi-institucion/empleados/vincular")
def vincular_empleado_institucion(
    req: VincularEmpleadoInstitucionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Vincula un socio ya existente (por DNI o email) consumiendo 1 cupo de los 6 disponibles."""
    info = obtener_institucion_aprobada(current_user.id)
    return vincular_empleado_existente(
        institucion_id=current_user.id,
        cupo_maximo=info["cupo_maximo"],
        req=req,
        request=request,
        background_tasks=background_tasks,
        actor_id=current_user.id,
        actor_email=current_user.email,
        actor_rol="INSTITUCION",
    )


@router.patch("/api/mi-institucion/empleados/{empleado_id}/estado")
def toggle_estado_empleado_institucion(
    empleado_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Activa o desactiva un socio-empleado de la institución (soft toggle; desactivar libera cupo)."""
    info = obtener_institucion_aprobada(current_user.id)
    return cambiar_estado_empleado_institucion(
        institucion_id=current_user.id,
        cupo_maximo=info["cupo_maximo"],
        empleado_id=empleado_id,
        request=request,
        background_tasks=background_tasks,
        actor_email=current_user.email,
    )


@router.delete("/api/mi-institucion/empleados/{empleado_id}")
def delete_empleado_institucion(
    empleado_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Desvincula completamente al empleado de la institución y libera el cupo inmediatamente."""
    info = obtener_institucion_aprobada(current_user.id)
    return desvincular_empleado_institucion(
        institucion_id=current_user.id,
        cupo_maximo=info["cupo_maximo"],
        empleado_id=empleado_id,
        request=request,
        background_tasks=background_tasks,
        actor_id=current_user.id,
        actor_email=current_user.email,
        actor_rol="INSTITUCION",
    )


# ─── GESTIÓN ADMINISTRATIVA DE INSTITUCIONES (ADMIN / SUPERADMIN) ────────────

@router.post("/api/admin/instituciones", status_code=status.HTTP_201_CREATED)
def admin_create_institucion(
    institucion: InstitucionDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Alta manual de una Institución desde el Panel Admin ('Gestión Integral')."""
    return crear_institucion(
        dto=institucion,
        request=request,
        background_tasks=background_tasks,
        is_admin_creation=True,
        admin_user=admin_user,
    )


@router.get("/api/admin/instituciones")
def admin_list_instituciones(admin_user=Depends(get_current_admin)):
    """Lista todas las instituciones con su estado de perfil y cantidad de socios-empleados activos."""
    try:
        inst_res = supabase.table("instituciones").select("*").order("created_at", desc=True).execute()
        instituciones = inst_res.data or []
        if not instituciones:
            return {"instituciones": []}

        ids = [i["id"] for i in instituciones]
        prof_res = supabase.table("profiles").select("id, estado").in_("id", ids).execute()
        estados_map = {p["id"]: p.get("estado") for p in (prof_res.data or [])}

        emp_res = (
            supabase.table("profiles")
            .select("empleado_institucion_id")
            .in_("empleado_institucion_id", ids)
            .eq("activo_empleado_institucion", True)
            .execute()
        )
        conteo_map = {}
        for row in emp_res.data or []:
            iid = row.get("empleado_institucion_id")
            if iid:
                conteo_map[iid] = conteo_map.get(iid, 0) + 1

        for inst in instituciones:
            iid = inst["id"]
            inst["estado_perfil"] = estados_map.get(iid, "PENDIENTE")
            inst["empleados_activos"] = conteo_map.get(iid, 0)
            inst["cupo_empleados"] = inst.get("cupo_empleados", DEFAULT_CUPO_EMPLEADOS)

        return {"instituciones": instituciones}
    except Exception:
        logger.exception("[GET /api/admin/instituciones] Error:")
        raise HTTPException(status_code=500, detail="Error al listar instituciones.")


@router.put("/api/admin/instituciones/{institucion_id}")
def admin_update_institucion(
    institucion_id: str,
    req: AdminInstitucionUpdateDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Permite a un administrador editar datos de la institución o ajustar su cupo_empleados."""
    update_data = req.dict(exclude_unset=True)
    if not update_data:
        return {"message": "Sin cambios"}

    try:
        if "instagram_url" in update_data and update_data["instagram_url"]:
            update_data["instagram_url"] = normalize_instagram_url(update_data["instagram_url"])
        if "facebook_url" in update_data and update_data["facebook_url"]:
            update_data["facebook_url"] = normalize_social_url(update_data["facebook_url"])
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

    try:
        ant_res = supabase.table("instituciones").select("*").eq("id", institucion_id).execute()
        if not ant_res.data:
            raise HTTPException(status_code=404, detail="Institución no encontrada.")
        datos_ant = ant_res.data[0]

        res = supabase.table("instituciones").update(update_data).eq("id", institucion_id).execute()

        # Sincronizar campos básicos en profiles
        profile_sync = {}
        if "denominacion" in update_data and update_data["denominacion"]:
            profile_sync["nombre_apellido"] = update_data["denominacion"]
        if "telefono" in update_data and update_data["telefono"]:
            profile_sync["telefono"] = update_data["telefono"]
        if "domicilio_fisico" in update_data and update_data["domicilio_fisico"]:
            profile_sync["direccion"] = update_data["domicilio_fisico"]
        if "municipio" in update_data and update_data["municipio"]:
            profile_sync["municipio"] = update_data["municipio"]
        if "tipo_institucion" in update_data and update_data["tipo_institucion"]:
            profile_sync["rubro"] = update_data["tipo_institucion"]
        if profile_sync:
            supabase.table("profiles").update(profile_sync).eq("id", institucion_id).execute()

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="UPDATE",
            tabla="instituciones",
            registro_id=institucion_id,
            datos_anteriores=datos_ant,
            datos_nuevos=update_data,
            modulo="Instituciones",
            request=request,
        )

        return {"message": "Institución actualizada correctamente.", "institucion": res.data[0] if res.data else datos_ant}
    except HTTPException:
        raise
    except Exception:
        logger.exception("[PUT /api/admin/instituciones] Error:")
        raise HTTPException(status_code=500, detail="Error al actualizar la institución.")


@router.post("/api/admin/instituciones/empleados/vincular")
def admin_vincular_empleado_institucion(
    req: AdminVincularEmpleadoInstitucionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """[ADMIN] Vincula manualmente un socio existente a una institución aprobada respetando el cupo."""
    inst_res = supabase.table("instituciones").select("id, cupo_empleados").eq("id", req.institucion_id).execute()
    if not inst_res.data:
        raise HTTPException(status_code=404, detail="Institución no encontrada.")
    cupo_max = int(inst_res.data[0].get("cupo_empleados") or DEFAULT_CUPO_EMPLEADOS)

    prof_inst = supabase.table("profiles").select("estado, rol").eq("id", req.institucion_id).execute()
    if not prof_inst.data or prof_inst.data[0].get("rol") != "INSTITUCION":
        raise HTTPException(status_code=400, detail="El ID provisto no corresponde a una Institución.")
    if prof_inst.data[0].get("estado") != "APROBADO":
        raise HTTPException(status_code=400, detail="La institución debe estar APROBADA para vincular empleados.")

    emp_res = supabase.table("profiles").select("dni, email").eq("id", req.empleado_id).execute()
    if not emp_res.data:
        raise HTTPException(status_code=404, detail="Socio no encontrado.")

    emp_lookup = VincularEmpleadoInstitucionRequest(
        dni=emp_res.data[0].get("dni"),
        email=None if emp_res.data[0].get("dni") else emp_res.data[0].get("email"),
    )
    return vincular_empleado_existente(
        institucion_id=req.institucion_id,
        cupo_maximo=cupo_max,
        req=emp_lookup,
        request=request,
        background_tasks=background_tasks,
        actor_id=admin_user.id,
        actor_email=admin_user.email,
        actor_rol="ADMIN",
    )


@router.delete("/api/admin/instituciones/empleados/{empleado_id}/desvincular")
def admin_desvincular_empleado_institucion(
    empleado_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """[ADMIN] Desvincula manualmente un socio-empleado de su institución."""
    return desvincular_empleado_institucion(
        institucion_id=None,
        cupo_maximo=DEFAULT_CUPO_EMPLEADOS,
        empleado_id=empleado_id,
        request=request,
        background_tasks=background_tasks,
        actor_id=admin_user.id,
        actor_email=admin_user.email,
        actor_rol="ADMIN",
    )
