import os
import re
import secrets
import logging
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from core.config import TZ_ARGENTINA, ESTADOS_ACTIVOS
from core.database import supabase
from core.rate_limit import limiter
from core.security import get_current_user, get_current_admin
from core.validators import normalize_whatsapp_number, sanitizar_y_validar_telefono
from services.audit_service import registrar_auditoria
from schemas.comercio import ComercioDTO
from schemas.profesional import ProfesionalDTO
from schemas.users import VincularEmpleadoRequest, AdminVincularEmpleadoRequest

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Comercios y Empleados"])


# 4.4 LISTADO DE MUNICIPIOS (DINÁMICO DESDE DB)
@router.get("/api/municipios")
@limiter.limit("60/minute")
def get_municipios(request: Request):
    """Retorna la lista de localidades/municipios activos desde la base de datos."""
    try:
        # Consultamos la tabla municipios filtrando por activo = true
        res = (
            supabase.table("municipios")
            .select("id, nombre")
            .eq("activo", True)
            .order("nombre")
            .execute()
        )
        return {"municipios": res.data or []}
    except Exception as e:
        logger.error(f"Error cargando municipios: {str(e)}")
        raise HTTPException(status_code=500, detail="Error interno al cargar municipios")


# ── ENDPOINT PÚBLICO: listar comercios adheridos ─────────────────────────────
@router.get("/api/comercios")
@limiter.limit("60/minute")
def listar_comercios(request: Request, rubro: Optional[str] = None, municipio: Optional[str] = None):
    """Retorna la lista de comercios aprobados, filtrable por rubro o municipio."""
    try:
        query = (
            supabase.table("profiles")
            .select("id, nombre_apellido, rubro, municipio, telefono, email, whatsapp, whatsapp_habilitado")
            .eq("rol", "COMERCIO")
            .eq("estado", "APROBADO")
            .order("nombre_apellido")
        )
        if rubro:
            query = query.eq("rubro", rubro)
        if municipio:
            query = query.eq("municipio", municipio)
        result = query.execute()
        comercios = []
        for item in result.data or []:
            wa_hab = bool(item.get("whatsapp_habilitado"))
            wa_num = normalize_whatsapp_number(item.get("whatsapp")) if wa_hab else None
            item["whatsapp_habilitado"] = wa_hab and bool(wa_num)
            item["whatsapp"] = wa_num
            comercios.append(item)
        return {"comercios": comercios}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.post("/api/admin/comercios", status_code=status.HTTP_201_CREATED)
def create_commerce(
    comercio: ComercioDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    auth_user=Depends(get_current_admin),
):
    comercio.telefono = sanitizar_y_validar_telefono(comercio.telefono)
    try:
        # Extraer rol y perfil del usuario autenticado
        profile_res = (
            supabase.table("profiles")
            .select("rol", "municipio")
            .eq("id", auth_user.id)
            .execute()
        )
        if not profile_res.data:
            raise HTTPException(status_code=403, detail="Perfil no encontrado")

        user_profile = profile_res.data[0]
        user_rol = user_profile["rol"]
        user_municipio = user_profile["municipio"]

        # Si es ADMIN, usa el municipio del request; fallback al municipio del admin si aplica
        titular_id = None
        final_municipio = comercio.municipio or user_municipio

        default_password = "SRNC2026!"

        auth_response = supabase.auth.admin.create_user(
            {
                "email": comercio.email,
                "password": default_password,
                "email_confirm": True,
            }
        )

        user_id = auth_response.user.id

        wa_habilitado = bool(comercio.whatsapp_habilitado)
        wa_numero = normalize_whatsapp_number(comercio.whatsapp)
        if wa_habilitado and not wa_numero and comercio.telefono:
            wa_numero = normalize_whatsapp_number(comercio.telefono)
        if not wa_numero:
            wa_habilitado = False

        profile_data = {
            "id": user_id,
            "nombre_apellido": comercio.nombre_comercio,
            "dni": comercio.cuit,
            "email": comercio.email,
            "telefono": comercio.telefono,
            "whatsapp": wa_numero,
            "whatsapp_habilitado": wa_habilitado,
            "rubro": comercio.rubro,
            "rol": "COMERCIO",
            "estado": "PENDIENTE",
            "municipio": final_municipio
            or user_municipio,  # Fallback al municipio del creador si no se define
            "password_changed": False,
            "email_verificado": True,
            "titular_id": titular_id,
        }

        supabase.table("profiles").insert(profile_data).execute()

        commerce_data = {
            "id": user_id,
            "nombre_comercio": comercio.nombre_comercio,
            "cuit": comercio.cuit,
            "rubro": comercio.rubro,
            "direccion": comercio.direccion,
            "telefono": comercio.telefono,
            "whatsapp": wa_numero,
            "whatsapp_habilitado": wa_habilitado,
        }
        supabase.table("comercios").insert(commerce_data).execute()

        # Auditoría
        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=auth_user.id if auth_user else None,
            email_usuario=auth_user.email if auth_user else "Sistema",
            rol_usuario=user_rol,
            accion="CREATE",
            tabla="profiles",
            registro_id=user_id,
            datos_anteriores=None,
            datos_nuevos=profile_data,
            modulo="Gestión Comercios",
            request=request,
        )

        return {
            "message": f"Comercio creado correctamente. Contraseña temporal: {default_password}",
            "comercio": profile_data,
        }

    except Exception as e:
        logger.error(f"[ADMIN] Error creando comercio: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Error interno del servidor",
        )

# 7.5 ENDPOINT ADMIN: CREAR PROFESIONAL
@router.post("/api/admin/profesionales", status_code=status.HTTP_201_CREATED)
def create_profesional(
    prof: ProfesionalDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    auth_user=Depends(get_current_admin),
):
    prof.telefono = sanitizar_y_validar_telefono(prof.telefono)
    try:
        # Extraer rol y perfil del usuario autenticado
        profile_res = (
            supabase.table("profiles")
            .select("rol", "municipio")
            .eq("id", auth_user.id)
            .execute()
        )
        if not profile_res.data:
            raise HTTPException(status_code=403, detail="Perfil no encontrado")

        user_profile = profile_res.data[0]
        user_rol = user_profile["rol"]
        user_municipio = user_profile["municipio"]

        # Si es ADMIN, usa el municipio del request; fallback al municipio del admin si aplica
        final_municipio = prof.municipio or user_municipio

        default_password = "SRNC2026!"

        auth_response = supabase.auth.admin.create_user(
            {
                "email": prof.email,
                "password": default_password,
                "email_confirm": True,
            }
        )

        user_id = auth_response.user.id

        profile_data = {
            "id": user_id,
            "nombre_apellido": prof.nombreApellido,
            "dni": prof.dni,
            "email": prof.email,
            "telefono": prof.telefono,
            "rubro": prof.profesion, # Usamos rubro para la profesion de forma genérica
            "rol": "SOCIO", # ES UN SOCIO SEGÚN LA REGLA
            "es_profesional": True, # LO MARCAMOS COMO PROFESIONAL
            "estado": "PENDIENTE",
            "municipio": final_municipio,
            "provincia": prof.provincia,
            "direccion": prof.domicilio,
            "password_changed": False,
            "email_verificado": True,
            # SEGURIDAD: Alta desde panel admin → aplica arancel profesional diferencial.
            "registration_source": "admin",
        }

        supabase.table("profiles").insert(profile_data).execute()

        # Insertar en tabla profesionales
        prof_data = {
            "id": user_id,
            "matricula": prof.nroMatricula,
            "titulo": prof.profesion,
        }
        supabase.table("profesionales").insert(prof_data).execute()

        # Auditoría
        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=auth_user.id if auth_user else None,
            email_usuario=auth_user.email if auth_user else "Sistema",
            rol_usuario=user_rol,
            accion="CREATE",
            tabla="profiles",
            registro_id=user_id,
            datos_anteriores=None,
            datos_nuevos=profile_data,
            modulo="Gestión Profesionales",
            request=request,
        )

        return {
            "message": f"Profesional creado correctamente. Contraseña temporal: {default_password}",
            "profesional": profile_data,
        }

    except Exception as e:
        # Rollback auth just in case
        try:
            if 'user_id' in locals():
                supabase.auth.admin.delete_user(user_id)
        except Exception as e:
            logger.error(f"Error: {e}")
            pass
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Error interno del servidor",
        )



# ── ENDPOINT PÚBLICO: Listar profesionales ────────────────────────────────────
@router.get("/api/profesionales")
def get_profesionales_publicos(municipio: Optional[str] = None):
    """
    Retorna lista de profesionales aprobados para visualización pública.
    Solo expone campos no sensibles. No requiere autenticación.
    """
    try:
        query = (
            supabase.table("profiles")
            .select("id, nombre_apellido, rubro, municipio, provincia, telefono, direccion")
            .eq("rol", "SOCIO")
            .eq("es_profesional", True)
            .eq("estado", "APROBADO")
            .order("nombre_apellido")
        )
        if municipio:
            query = query.eq("municipio", municipio)
        res = query.execute()
        profesionales_list = res.data or []

        if profesionales_list:
            ids = [p["id"] for p in profesionales_list if p.get("id")]
            if ids:
                prof_extra = (
                    supabase.table("profesionales")
                    .select("id, matricula")
                    .in_("id", ids)
                    .execute()
                )
                matricula_map = {
                    row["id"]: row.get("matricula")
                    for row in (prof_extra.data or [])
                }
                for p in profesionales_list:
                    p["matricula"] = matricula_map.get(p["id"])

        return {"profesionales": profesionales_list}
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail="Error interno del servidor"
        )


def _get_comercio_aprobado(current_user) -> dict:
    """Helper: verifica que el usuario actual sea un COMERCIO APROBADO.
    Lee el rol desde la tabla profiles (fuente de verdad) de forma defensiva,
    ya que el objeto current_user (Supabase Auth) no expone el atributo rol.
    Retorna el perfil completo o lanza 403."""
    try:
        perfil_res = supabase.table("profiles").select(
            "id, estado, nombre_apellido, rol, user_type"
        ).eq("id", current_user.id).execute()
    except Exception as e:
        logger.warning(f"[_get_comercio_aprobado] Error consultando perfil de {current_user.id}: {e}")
        raise HTTPException(
            status_code=403,
            detail="No se pudo verificar los permisos del comercio."
        )

    if not perfil_res.data:
        raise HTTPException(
            status_code=403,
            detail="Perfil de comercio no encontrado."
        )

    perfil = perfil_res.data[0]

    # Lectura defensiva del rol: soporta distintas variantes del modelo User
    rol_valor = (
        perfil.get("rol")
        or perfil.get("user_type")
        or ""
    )
    if str(rol_valor).upper() != "COMERCIO":
        logger.warning(
            f"[_get_comercio_aprobado] Usuario {current_user.id} intentó acceder "
            f"con rol='{rol_valor}' (no es COMERCIO)."
        )
        raise HTTPException(
            status_code=403,
            detail="Solo los comercios adheridos pueden gestionar empleados."
        )

    if perfil.get("estado") != "APROBADO":
        raise HTTPException(
            status_code=403,
            detail="El comercio debe estar aprobado para gestionar empleados."
        )

    return perfil


@router.get("/api/mi-negocio/empleados")
def listar_empleados_comercio(current_user=Depends(get_current_user)):
    """Lista todos los empleados vinculados al comercio actual."""
    _get_comercio_aprobado(current_user)
    try:
        res = supabase.table("profiles").select(
            "id, nombre_apellido, dni, email, telefono, estado, "
            "es_empleado_comercial, activo_empleado, fecha_vinculacion_comercio"
        ).eq("empleado_comercio_id", current_user.id).execute()
        return {"empleados": res.data or []}
    except Exception as e:
        logger.exception("[listar_empleados_comercio] Error:")
        raise HTTPException(status_code=500, detail="Error al obtener empleados")


@router.post("/api/mi-negocio/empleados")
def vincular_empleado_comercio(
    req: VincularEmpleadoRequest,
    current_user=Depends(get_current_user)
):
    """Vincula un empleado existente al comercio.
    Busca por DNI o email. Aplica todas las reglas de seguridad.
    """
    comercio = _get_comercio_aprobado(current_user)

    if not req.dni and not req.email:
        raise HTTPException(status_code=422, detail="Debe proveer DNI o email del empleado.")

    try:
        # Buscar empleado por DNI o email
        query = supabase.table("profiles").select(
            "id, nombre_apellido, dni, email, estado, empleado_comercio_id, es_empleado_comercial"
        )
        if req.dni:
            query = query.eq("dni", req.dni.strip())
        else:
            query = query.eq("email", req.email.strip().lower())

        empleado_res = query.execute()

        if not empleado_res.data:
            raise HTTPException(status_code=404, detail="No se encontró un socio con esos datos.")

        empleado = empleado_res.data[0]
        empleado_id = empleado["id"]

        # ── REGLAS DE SEGURIDAD ──────────────────────────────────────────────
        # 1. No autoasignación
        if empleado_id == current_user.id:
            raise HTTPException(status_code=400, detail="Un comercio no puede vincularse a sí mismo.")

        # 2. No doble vinculación (ya tiene otro comercio)
        if empleado.get("empleado_comercio_id") and empleado["empleado_comercio_id"] != current_user.id:
            raise HTTPException(
                status_code=409,
                detail="Este socio ya está vinculado a otro comercio. Debe ser desvinculado primero."
            )

        # 3. El empleado debe estar APROBADO
        if empleado.get("estado") not in ["APROBADO"]:
            raise HTTPException(
                status_code=400,
                detail=f"El socio tiene estado '{empleado.get('estado')}'. Solo socios APROBADOS pueden ser empleados comerciales."
            )
        # ─────────────────────────────────────────────────────────────────────

        # Vincular empleado al comercio
        supabase.table("profiles").update({
            "es_empleado_comercial": True,
            "empleado_comercio_id": current_user.id,
            "activo_empleado": True,
            "fecha_vinculacion_comercio": datetime.now(timezone.utc).isoformat(),
        }).eq("id", empleado_id).execute()

        logger.info(f"[vincular_empleado] Comercio {current_user.id} vinculó a empleado {empleado_id}")

        return {
            "status": "success",
            "mensaje": f"✅ {empleado['nombre_apellido']} vinculado como Empleado Comercial.",
            "empleado": {
                "id": empleado_id,
                "nombre_apellido": empleado["nombre_apellido"],
                "dni": empleado.get("dni"),
                "email": empleado.get("email"),
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("[vincular_empleado_comercio] Error:")
        raise HTTPException(status_code=500, detail="Error al vincular empleado")


@router.patch("/api/mi-negocio/empleados/{empleado_id}/estado")
def cambiar_estado_empleado(empleado_id: str, current_user=Depends(get_current_user)):
    """Activa o desactiva un empleado (soft toggle). Mantiene el vínculo para auditoría."""
    _get_comercio_aprobado(current_user)
    try:
        # Verificar que el empleado pertenece a este comercio
        emp_res = supabase.table("profiles").select("id, activo_empleado, nombre_apellido, empleado_comercio_id").eq("id", empleado_id).execute()
        if not emp_res.data:
            raise HTTPException(status_code=404, detail="Empleado no encontrado.")
        emp = emp_res.data[0]
        if emp.get("empleado_comercio_id") != current_user.id:
            raise HTTPException(status_code=403, detail="Este empleado no pertenece a tu comercio.")

        nuevo_estado = not emp.get("activo_empleado", True)
        supabase.table("profiles").update({
            "activo_empleado": nuevo_estado
        }).eq("id", empleado_id).execute()

        accion = "activado" if nuevo_estado else "desactivado"
        logger.info(f"[cambiar_estado_empleado] Empleado {empleado_id} {accion} por comercio {current_user.id}")
        return {"status": "success", "activo_empleado": nuevo_estado, "mensaje": f"Empleado {accion} correctamente."}
    except HTTPException:
        raise
    except Exception:
        logger.exception("[cambiar_estado_empleado] Error:")
        raise HTTPException(status_code=500, detail="Error al cambiar estado del empleado")


@router.delete("/api/mi-negocio/empleados/{empleado_id}")
def desvincular_empleado(empleado_id: str, current_user=Depends(get_current_user)):
    """Desvincula completamente a un empleado del comercio. Limpia todos los flags."""
    _get_comercio_aprobado(current_user)
    try:
        # Verificar propiedad del vínculo
        emp_res = supabase.table("profiles").select("id, nombre_apellido, empleado_comercio_id").eq("id", empleado_id).execute()
        if not emp_res.data:
            raise HTTPException(status_code=404, detail="Empleado no encontrado.")
        emp = emp_res.data[0]
        if emp.get("empleado_comercio_id") != current_user.id:
            raise HTTPException(status_code=403, detail="Este empleado no pertenece a tu comercio.")

        # Limpiar todos los flags de vínculo comercial
        supabase.table("profiles").update({
            "es_empleado_comercial": False,
            "empleado_comercio_id": None,
            "activo_empleado": True,
            "fecha_vinculacion_comercio": None,
        }).eq("id", empleado_id).execute()

        nombre = emp.get("nombre_apellido", empleado_id)
        logger.info(f"[desvincular_empleado] Empleado {empleado_id} desvinculado de comercio {current_user.id}")
        return {"status": "success", "mensaje": f"{nombre} desvinculado del comercio correctamente."}
    except HTTPException:
        raise
    except Exception:
        logger.exception("[desvincular_empleado] Error:")
        raise HTTPException(status_code=500, detail="Error al desvincular empleado")

# ─────────────────────────────────────────────────────────────────────────────
# ADMIN: VINCULACIÓN MANUAL DE EMPLEADOS COMERCIALES
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/api/admin/empleados/vincular")
def admin_vincular_empleado(
    req: AdminVincularEmpleadoRequest,
    current_user=Depends(get_current_admin),
):
    """
    [SUPERADMIN/ADMIN] Vincula manualmente un socio como Empleado Comercial a un comercio.
    Útil cuando el comercio no lo vinculó desde Mi Negocio, o para corregir vínculos erróneos.
    """
    try:
        # Validar que el empleado existe y está APROBADO
        emp_res = supabase.table("profiles").select(
            "id, nombre_apellido, estado, empleado_comercio_id, es_empleado_comercial"
        ).eq("id", req.empleado_id).execute()
        if not emp_res.data:
            raise HTTPException(status_code=404, detail="Empleado no encontrado.")
        empleado = emp_res.data[0]
        if empleado.get("estado") not in ["APROBADO", "RESTRINGIDO"]:
            raise HTTPException(status_code=400, detail=f"El socio tiene estado '{empleado.get('estado')}'. Solo APROBADO o RESTRINGIDO.")

        # Validar que el comercio existe y está APROBADO
        com_res = supabase.table("profiles").select(
            "id, nombre_apellido, estado, rol"
        ).eq("id", req.comercio_id).execute()
        if not com_res.data:
            raise HTTPException(status_code=404, detail="Comercio no encontrado.")
        comercio = com_res.data[0]
        if comercio.get("rol") != "COMERCIO":
            raise HTTPException(status_code=400, detail="El ID provisto no corresponde a un perfil COMERCIO.")
        if comercio.get("estado") != "APROBADO":
            raise HTTPException(status_code=400, detail=f"El comercio tiene estado '{comercio.get('estado')}'. Debe estar APROBADO.")

        # Verificar doble vínculo
        if empleado.get("empleado_comercio_id") and empleado["empleado_comercio_id"] != req.comercio_id:
            raise HTTPException(
                status_code=409,
                detail="Este socio ya está vinculado a otro comercio. Desvinculalo primero."
            )

        # Aplicar vínculo
        supabase.table("profiles").update({
            "es_empleado_comercial": True,
            "empleado_comercio_id": req.comercio_id,
            "activo_empleado": True,
            "fecha_vinculacion_comercio": datetime.now(timezone.utc).isoformat(),
        }).eq("id", req.empleado_id).execute()

        logger.info(
            f"[admin_vincular_empleado] Admin {current_user.id} vinculó "
            f"empleado {req.empleado_id} a comercio {req.comercio_id}"
        )
        return {
            "status": "success",
            "mensaje": f"✅ {empleado['nombre_apellido']} vinculado como Empleado Comercial de {comercio['nombre_apellido']}.",
        }
    except HTTPException:
        raise
    except Exception:
        logger.exception("[admin_vincular_empleado] Error:")
        raise HTTPException(status_code=500, detail="Error al vincular empleado")


@router.delete("/api/admin/empleados/{empleado_id}/desvincular")
def admin_desvincular_empleado(
    empleado_id: str,
    current_user=Depends(get_current_admin),
):
    """[SUPERADMIN/ADMIN] Desvincula manualmente un empleado de su comercio."""
    try:
        emp_res = supabase.table("profiles").select(
            "id, nombre_apellido, empleado_comercio_id"
        ).eq("id", empleado_id).execute()
        if not emp_res.data:
            raise HTTPException(status_code=404, detail="Empleado no encontrado.")
        empleado = emp_res.data[0]

        supabase.table("profiles").update({
            "es_empleado_comercial": False,
            "empleado_comercio_id": None,
            "activo_empleado": True,
            "fecha_vinculacion_comercio": None,
        }).eq("id", empleado_id).execute()

        logger.info(f"[admin_desvincular_empleado] Admin {current_user.id} desvinculó empleado {empleado_id}")
        return {"status": "success", "mensaje": f"{empleado['nombre_apellido']} desvinculado correctamente."}
    except HTTPException:
        raise
    except Exception:
        logger.exception("[admin_desvincular_empleado] Error:")
        raise HTTPException(status_code=500, detail="Error al desvincular empleado")


# ─────────────────────────────────────────────────────────────────────────────
# MÓDULO CRON: CONTROL DE MORA Y WHATSAPP AUTOMÁTICO
# ─────────────────────────────────────────────────────────────────────────────
