import logging
import os
import secrets
import traceback
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import BackgroundTasks, HTTPException, Request

from core.database import supabase
from core.logging_utils import log_secure
from core.validators import normalize_instagram_url, normalize_social_url
from schemas.institucion import (
    AltaEmpleadoInstitucionRequest,
    InstitucionDTO,
    VincularEmpleadoInstitucionRequest,
)
from services.audit_service import registrar_auditoria
from services.email_service import _html_verificacion, enviar_email_html
from services.inscripcion_service import enviar_aviso_inscripcion_whatsapp, obtener_monto_inscripcion
from services.push_service import notificar_admins_nuevo_registro

logger = logging.getLogger(__name__)

DEFAULT_CUPO_EMPLEADOS = 6
DEFAULT_TEMP_PASSWORD = "SRNC2026!"


def _enviar_email_verificacion_institucion_bg(destinatario: str, nombre: str, token: str):
    frontend_url = os.getenv("FRONTEND_URL", "https://sociedadruraldelnorte.agentech.ar")
    verify_url = f"{frontend_url}/verificar-email?token={token}"
    html = _html_verificacion(nombre=nombre, url=verify_url, monto_inscripcion=obtener_monto_inscripcion())
    enviar_email_html(
        destinatario=destinatario,
        asunto="Confirmá tu correo e inscripción — Sociedad Rural Del Norte De Corrientes",
        html_body=html,
    )


def obtener_institucion_aprobada(user_id: str) -> Dict[str, Any]:
    """
    Verifica que el usuario autenticado tenga rol INSTITUCION y estado APROBADO.
    Retorna el perfil combinado con los datos de public.instituciones (incluyendo cupo_empleados).
    """
    perfil_res = (
        supabase.table("profiles")
        .select("id, nombre_apellido, rol, estado, municipio, rubro, email, telefono, direccion")
        .eq("id", user_id)
        .execute()
    )
    if not perfil_res.data:
        raise HTTPException(status_code=403, detail="Perfil no encontrado.")

    perfil = perfil_res.data[0]
    if perfil.get("rol") != "INSTITUCION":
        raise HTTPException(
            status_code=403,
            detail="Solo cuentas con rol INSTITUCION pueden acceder a este módulo.",
        )
    if perfil.get("estado") != "APROBADO":
        raise HTTPException(
            status_code=403,
            detail="La institución debe estar aprobada por administración para gestionar empleados.",
        )

    inst_res = supabase.table("instituciones").select("*").eq("id", user_id).execute()
    inst_data = inst_res.data[0] if inst_res.data else {}
    cupo_max = inst_data.get("cupo_empleados")
    if cupo_max is None:
        cupo_max = DEFAULT_CUPO_EMPLEADOS

    return {
        "perfil": perfil,
        "institucion": inst_data,
        "cupo_maximo": int(cupo_max),
    }


def obtener_resumen_cupo(institucion_id: str, cupo_maximo: int = DEFAULT_CUPO_EMPLEADOS) -> Dict[str, int]:
    """Cuenta cuántos socios-empleados activos consumen cupo actualmente en la institución."""
    res = (
        supabase.table("profiles")
        .select("id", count="exact")
        .eq("empleado_institucion_id", institucion_id)
        .eq("activo_empleado_institucion", True)
        .execute()
    )
    usados = res.count if getattr(res, "count", None) is not None else len(res.data or [])
    disponibles = max(0, int(cupo_maximo) - int(usados))
    return {
        "usados": int(usados),
        "maximo": int(cupo_maximo),
        "disponibles": disponibles,
    }


def _validar_cupo_disponible(institucion_id: str, cupo_maximo: int) -> Dict[str, int]:
    resumen = obtener_resumen_cupo(institucion_id, cupo_maximo)
    if resumen["usados"] >= resumen["maximo"]:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Alcanzaste el límite máximo de {resumen['maximo']} socios-empleados activos "
                "para tu institución. Desactivá o desvinculá un empleado para liberar cupo."
            ),
        )
    return resumen


def _crear_usuario_auth_con_limpieza(email: str, password: str, metadata: Dict[str, Any]) -> str:
    """Crea un usuario en Supabase Auth; si detecta un huérfano sin perfil en public.profiles, lo limpia y reintenta."""
    try:
        auth_response = supabase.auth.admin.create_user(
            {
                "email": email,
                "password": password,
                "email_confirm": True,
                "user_metadata": metadata,
            }
        )
        return str(auth_response.user.id)
    except Exception as auth_err:
        err_str = str(auth_err).lower()
        if any(tok in err_str for tok in ("already been registered", "already registered", "already exists", "422")):
            check_p = supabase.table("profiles").select("id").eq("email", email).execute()
            if check_p.data:
                raise HTTPException(
                    status_code=400,
                    detail="Ya existe una cuenta registrada con este correo electrónico.",
                )
            try:
                user_lookup = supabase.rpc("get_user_id_by_email", {"p_email": email}).execute()
                existing_uid = user_lookup.data
                if existing_uid:
                    logger.info(f"[INSTITUCION] Limpiando usuario Auth huérfano: {existing_uid}")
                    supabase.auth.admin.delete_user(existing_uid)
                    auth_response = supabase.auth.admin.create_user(
                        {
                            "email": email,
                            "password": password,
                            "email_confirm": True,
                            "user_metadata": metadata,
                        }
                    )
                    return str(auth_response.user.id)
            except HTTPException:
                raise
            except Exception as clean_err:
                logger.error(f"[INSTITUCION] Error limpiando usuario huérfano: {clean_err}")
            raise HTTPException(
                status_code=400,
                detail="No se pudo crear la cuenta por un conflicto de correo existente. Contacte a soporte.",
            )
        logger.error(f"[INSTITUCION] Error en create_user Auth: {auth_err}")
        raise HTTPException(
            status_code=400,
            detail="Error al crear la cuenta en autenticación. Verifique los datos e intente nuevamente.",
        )


def crear_institucion(
    dto: InstitucionDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    is_admin_creation: bool = False,
    admin_user: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Crea una Institución en Auth + public.profiles + public.instituciones.
    Restringido exclusivamente a administradores autorizados (Panel Admin -> Gestión Integral).
    """
    if not is_admin_creation or admin_user is None:
        raise HTTPException(
            status_code=403,
            detail="Solo un administrador autorizado puede crear una cuenta de tipo Institución.",
        )

    if dto.password and dto.password.strip() and len(dto.password.strip()) < 6:
        raise HTTPException(
            status_code=400,
            detail="La contraseña inicial de la institución debe tener al menos 6 caracteres.",
        )

    email_norm = dto.email.lower().strip()
    cuit_norm = dto.cuit.strip() if dto.cuit and dto.cuit.strip() else None

    # 1. Validación previa de duplicados (email y CUIT si se informó)
    existing_email = supabase.table("profiles").select("id").eq("email", email_norm).execute()
    if existing_email.data:
        raise HTTPException(
            status_code=400,
            detail="Ya existe una cuenta registrada con este correo electrónico.",
        )

    if cuit_norm:
        existing_cuit_profile = supabase.table("profiles").select("id").eq("dni", cuit_norm).execute()
        existing_cuit_inst = supabase.table("instituciones").select("id").eq("cuit", cuit_norm).execute()
        if existing_cuit_profile.data or existing_cuit_inst.data:
            raise HTTPException(
                status_code=400,
                detail="El CUIT ingresado ya se encuentra registrado en el sistema.",
            )

    # Validar y normalizar redes sociales antes de crear el usuario en Auth
    try:
        instagram_url_norm = normalize_instagram_url(dto.instagram_url) if dto.instagram_url else None
        facebook_url_norm = normalize_social_url(dto.facebook_url) if dto.facebook_url else None
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

    # 2. Contraseña y reglas según origen (Admin vs Público)
    if is_admin_creation:
        user_password = dto.password.strip() if dto.password and dto.password.strip() else DEFAULT_TEMP_PASSWORD
        must_change_password = True
        password_changed = False
        email_verificado = True
        verif_token = None
        verif_expira = None
        registration_source = "admin"
        cupo_final = dto.cupo_empleados if dto.cupo_empleados is not None else DEFAULT_CUPO_EMPLEADOS
    else:
        user_password = dto.password.strip() if dto.password and dto.password.strip() else DEFAULT_TEMP_PASSWORD
        must_change_password = user_password == DEFAULT_TEMP_PASSWORD
        password_changed = not must_change_password
        email_verificado = False
        verif_token = secrets.token_urlsafe(32)
        verif_expira = (datetime.now(timezone.utc) + timedelta(hours=48)).isoformat()
        registration_source = "public"
        cupo_final = DEFAULT_CUPO_EMPLEADOS  # En autorregistro público siempre es 6

    # 3. Crear usuario en Supabase Auth
    user_id = _crear_usuario_auth_con_limpieza(
        email=email_norm,
        password=user_password,
        metadata={"rol": "INSTITUCION", "denominacion": dto.denominacion},
    )

    # 4. Armar payloads para profiles e instituciones
    profile_data = {
        "id": user_id,
        "nombre_apellido": dto.denominacion,
        "dni": cuit_norm,
        "cuit": cuit_norm,
        "email": email_norm,
        "telefono": dto.telefono,
        "rubro": dto.tipo_institucion or "Institución",
        "municipio": dto.municipio,
        "barrio": dto.barrio,
        "direccion": dto.domicilio_fisico,
        "provincia": dto.provincia or "Corrientes",
        "rol": "INSTITUCION",
        "estado": "PENDIENTE",
        "password_changed": password_changed,
        "must_change_password": must_change_password,
        "email_verificado": email_verificado,
        "email_verificacion_token": verif_token,
        "email_verificacion_expira": verif_expira,
        "registration_source": registration_source,
    }

    institucion_data = {
        "id": user_id,
        "user_id": user_id,
        "denominacion": dto.denominacion,
        "cuit": cuit_norm,
        "tipo_institucion": dto.tipo_institucion or "Asociación Civil",
        "personeria_juridica": dto.personeria_juridica,
        "domicilio_fisico": dto.domicilio_fisico,
        "municipio": dto.municipio,
        "barrio": dto.barrio,
        "provincia": dto.provincia or "Corrientes",
        "telefono": dto.telefono,
        "email": email_norm,
        "presidente_nombre": dto.presidente_nombre,
        "presidente_dni": dto.presidente_dni,
        "presidente_telefono": dto.presidente_telefono,
        "cupo_empleados": cupo_final,
        "sitio_web": dto.sitio_web,
        "instagram_url": instagram_url_norm,
        "facebook_url": facebook_url_norm,
        "descripcion": dto.descripcion,
        "estado": "ACTIVO",
    }

    # 5. Insertar en DB con rollback en Auth si falla
    try:
        log_secure("Insertando perfil de institución", profile_data)
        supabase.table("profiles").insert(profile_data).execute()
        log_secure("Insertando datos de institución", institucion_data)
        supabase.table("instituciones").insert(institucion_data).execute()
    except Exception as db_err:
        logger.error(
            f"[CREAR_INSTITUCION] Falló insert en DB: {type(db_err).__name__}: {db_err}\n"
            f"{traceback.format_exc()}"
        )
        try:
            supabase.table("profiles").delete().eq("id", user_id).execute()
        except Exception:
            pass
        try:
            supabase.auth.admin.delete_user(user_id)
        except Exception as rb_err:
            logger.error(f"[CREAR_INSTITUCION] Error en rollback Auth: {rb_err}")
        raise HTTPException(
            status_code=500,
            detail="Error al guardar la institución en la base de datos. Verifique que la migración SQL fue ejecutada.",
        )

    # 6. Tareas en segundo plano (verificación, notificación a admins, auditoría)
    if not is_admin_creation and verif_token:
        background_tasks.add_task(
            _enviar_email_verificacion_institucion_bg,
            email_norm,
            dto.denominacion,
            verif_token,
        )
        background_tasks.add_task(
            enviar_aviso_inscripcion_whatsapp,
            dto.telefono,
            dto.denominacion,
            "Institución",
        )

    background_tasks.add_task(
        notificar_admins_nuevo_registro,
        dto.denominacion,
        "INSTITUCION",
        dto.municipio,
    )

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=admin_user.id if admin_user else user_id,
        email_usuario=admin_user.email if admin_user else email_norm,
        rol_usuario="ADMIN" if is_admin_creation else "INSTITUCION",
        accion="CREATE",
        tabla="instituciones",
        registro_id=user_id,
        datos_anteriores=None,
        datos_nuevos={
            "denominacion": dto.denominacion,
            "cuit": cuit_norm,
            "municipio": dto.municipio,
            "presidente_nombre": dto.presidente_nombre,
            "cupo_empleados": cupo_final,
        },
        modulo="Instituciones",
        request=request,
    )

    return {
        "message": (
            "Institución creada exitosamente. Queda pendiente de aprobación."
            if is_admin_creation
            else "Solicitud de Institución recibida. Revisá tu correo para confirmar tu email."
        ),
        "user_id": user_id,
        "estado": "PENDIENTE",
        "cupo_empleados": cupo_final,
        "institucion": institucion_data,
        "require_email_verification": not is_admin_creation,
    }


def dar_alta_empleado_institucion(
    institucion_id: str,
    inst_info: Dict[str, Any],
    req: AltaEmpleadoInstitucionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    actor_email: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Da de alta un empleado nuevo como SOCIO perteneciente a la Institución.
    - Enforces estricto cupo máximo (default 6 activos).
    - Crea el perfil en estado PENDIENTE para aprobación por Admin.
    - Al aprobarse, recibe automáticamente su N° de Socio mediante fn_asignar_numero_socio.
    """
    cupo_max = inst_info["cupo_maximo"]
    perfil_inst = inst_info["perfil"]
    _validar_cupo_disponible(institucion_id, cupo_max)

    dni_norm = req.dni_cuit.strip()
    check_dni = supabase.table("profiles").select("id").eq("dni", dni_norm).execute()
    if check_dni.data:
        raise HTTPException(
            status_code=400,
            detail="El DNI/CUIT ya está registrado en el sistema. Si ya es socio, podés vincularlo desde 'Vincular socio existente'.",
        )

    user_email = (req.email if req.email else f"inst.{dni_norm}@sociedadrural.local").lower().strip()
    check_email = supabase.table("profiles").select("id").eq("email", user_email).execute()
    if check_email.data:
        raise HTTPException(
            status_code=400,
            detail="El correo electrónico ya está registrado en el sistema.",
        )

    user_id = _crear_usuario_auth_con_limpieza(
        email=user_email,
        password=DEFAULT_TEMP_PASSWORD,
        metadata={
            "rol": "SOCIO",
            "es_empleado_institucion": True,
            "empleado_institucion_id": institucion_id,
        },
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    cargo = req.cargo or "Empleado Institución"

    profile_data = {
        "id": user_id,
        "nombre_apellido": req.nombre_apellido,
        "dni": dni_norm,
        "email": user_email,
        "telefono": req.telefono,
        "rol": "SOCIO",
        "estado": "PENDIENTE",
        "municipio": perfil_inst.get("municipio"),
        "rubro": perfil_inst.get("rubro") or "Institución",
        "titular_id": institucion_id,
        "tipo_vinculo": cargo,
        "user_type": "SOCIO",
        "password_changed": False,
        "must_change_password": True,
        "email_verificado": True,
        "es_empleado_institucion": True,
        "empleado_institucion_id": institucion_id,
        "activo_empleado_institucion": True,
        "fecha_vinculacion_institucion": now_iso,
        "registration_source": "public",
    }

    try:
        supabase.table("profiles").insert(profile_data).execute()
    except Exception as insert_err:
        logger.error(f"[ALTA_EMPLEADO_INST] Error insertando profile: {insert_err}")
        try:
            supabase.auth.admin.delete_user(user_id)
        except Exception:
            pass
        raise HTTPException(
            status_code=500,
            detail="No se pudo registrar el socio-empleado en la base de datos.",
        )

    background_tasks.add_task(
        notificar_admins_nuevo_registro,
        f"{req.nombre_apellido} (Empleado de {perfil_inst.get('nombre_apellido', 'Institución')})",
        "SOCIO",
        perfil_inst.get("municipio") or "",
    )

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=institucion_id,
        email_usuario=actor_email or perfil_inst.get("email"),
        rol_usuario="INSTITUCION",
        accion="CREATE",
        tabla="profiles",
        registro_id=user_id,
        datos_anteriores=None,
        datos_nuevos={
            "nombre_apellido": req.nombre_apellido,
            "dni": dni_norm,
            "cargo": cargo,
            "empleado_institucion_id": institucion_id,
        },
        modulo="Instituciones - Empleados",
        request=request,
    )

    cupo_actualizado = obtener_resumen_cupo(institucion_id, cupo_max)

    return {
        "status": "success",
        "message": (
            f"Socio-empleado {req.nombre_apellido} dado de alta correctamente. "
            "Queda pendiente de aprobación por Administración. Contraseña inicial: SRNC2026!"
        ),
        "empleado": {
            "id": user_id,
            "nombre_apellido": req.nombre_apellido,
            "dni": dni_norm,
            "email": user_email,
            "telefono": req.telefono,
            "tipo_vinculo": cargo,
            "estado": "PENDIENTE",
            "activo_empleado_institucion": True,
            "fecha_vinculacion_institucion": now_iso,
        },
        "cupo": cupo_actualizado,
    }


def vincular_empleado_existente(
    institucion_id: str,
    cupo_maximo: int,
    req: VincularEmpleadoInstitucionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    actor_id: str,
    actor_email: Optional[str] = None,
    actor_rol: str = "INSTITUCION",
) -> Dict[str, Any]:
    """Vincula un socio ya existente (por DNI o email) como empleado de la Institución respetando el cupo."""
    if not req.dni and not req.email:
        raise HTTPException(status_code=422, detail="Debe proveer DNI o email del socio.")

    _validar_cupo_disponible(institucion_id, cupo_maximo)

    query = supabase.table("profiles").select(
        "id, nombre_apellido, dni, email, estado, rol, "
        "empleado_comercio_id, es_empleado_comercial, "
        "empleado_institucion_id, es_empleado_institucion, activo_empleado_institucion"
    )
    if req.dni:
        query = query.eq("dni", req.dni.strip())
    else:
        query = query.eq("email", req.email.strip().lower())

    emp_res = query.execute()
    if not emp_res.data:
        raise HTTPException(status_code=404, detail="No se encontró un socio registrado con esos datos.")

    empleado = emp_res.data[0]
    empleado_id = empleado["id"]

    # Reglas de seguridad
    if empleado_id == institucion_id:
        raise HTTPException(status_code=400, detail="Una institución no puede vincularse a sí misma.")

    if empleado.get("rol") not in ("SOCIO",):
        raise HTTPException(
            status_code=400,
            detail="Solo se pueden vincular perfiles con rol SOCIO.",
        )

    if empleado.get("empleado_institucion_id") and empleado["empleado_institucion_id"] != institucion_id:
        raise HTTPException(
            status_code=409,
            detail="Este socio ya está vinculado a otra institución. Debe ser desvinculado primero.",
        )

    if empleado.get("es_empleado_comercial") and empleado.get("empleado_comercio_id"):
        raise HTTPException(
            status_code=409,
            detail="Este socio ya está vinculado como empleado de un comercio. Debe desvincularse primero.",
        )

    if empleado.get("estado") not in ("APROBADO", "RESTRINGIDO"):
        raise HTTPException(
            status_code=400,
            detail=f"El socio tiene estado '{empleado.get('estado')}'. Solo socios APROBADOS pueden vincularse.",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    supabase.table("profiles").update(
        {
            "es_empleado_institucion": True,
            "empleado_institucion_id": institucion_id,
            "activo_empleado_institucion": True,
            "fecha_vinculacion_institucion": now_iso,
        }
    ).eq("id", empleado_id).execute()

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=actor_id,
        email_usuario=actor_email,
        rol_usuario=actor_rol,
        accion="UPDATE",
        tabla="profiles",
        registro_id=empleado_id,
        datos_anteriores={"empleado_institucion_id": empleado.get("empleado_institucion_id")},
        datos_nuevos={"empleado_institucion_id": institucion_id, "activo_empleado_institucion": True},
        modulo="Instituciones - Empleados",
        request=request,
    )

    return {
        "status": "success",
        "mensaje": f"{empleado['nombre_apellido']} vinculado correctamente como socio-empleado de la institución.",
        "empleado": {
            "id": empleado_id,
            "nombre_apellido": empleado["nombre_apellido"],
            "dni": empleado.get("dni"),
            "email": empleado.get("email"),
        },
        "cupo": obtener_resumen_cupo(institucion_id, cupo_maximo),
    }


def cambiar_estado_empleado_institucion(
    institucion_id: str,
    cupo_maximo: int,
    empleado_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    actor_email: Optional[str] = None,
) -> Dict[str, Any]:
    """Activa o desactiva un socio-empleado de la institución (soft toggle). Al reactivar valida el cupo."""
    emp_res = (
        supabase.table("profiles")
        .select("id, nombre_apellido, activo_empleado_institucion, empleado_institucion_id")
        .eq("id", empleado_id)
        .execute()
    )
    if not emp_res.data:
        raise HTTPException(status_code=404, detail="Empleado no encontrado.")

    emp = emp_res.data[0]
    if emp.get("empleado_institucion_id") != institucion_id:
        raise HTTPException(status_code=403, detail="Este empleado no pertenece a tu institución.")

    nuevo_estado = not emp.get("activo_empleado_institucion", True)
    if nuevo_estado:
        _validar_cupo_disponible(institucion_id, cupo_maximo)

    supabase.table("profiles").update({"activo_empleado_institucion": nuevo_estado}).eq("id", empleado_id).execute()

    accion_txt = "activado" if nuevo_estado else "desactivado"
    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=institucion_id,
        email_usuario=actor_email,
        rol_usuario="INSTITUCION",
        accion="UPDATE",
        tabla="profiles",
        registro_id=empleado_id,
        datos_anteriores={"activo_empleado_institucion": not nuevo_estado},
        datos_nuevos={"activo_empleado_institucion": nuevo_estado},
        modulo="Instituciones - Empleados",
        request=request,
    )

    return {
        "status": "success",
        "activo_empleado_institucion": nuevo_estado,
        "mensaje": f"Empleado {accion_txt} correctamente.",
        "cupo": obtener_resumen_cupo(institucion_id, cupo_maximo),
    }


def desvincular_empleado_institucion(
    institucion_id: Optional[str],
    cupo_maximo: int,
    empleado_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    actor_id: str,
    actor_email: Optional[str] = None,
    actor_rol: str = "INSTITUCION",
) -> Dict[str, Any]:
    """Desvincula completamente al empleado de su institución y libera el cupo inmediatamente."""
    emp_res = (
        supabase.table("profiles")
        .select("id, nombre_apellido, empleado_institucion_id")
        .eq("id", empleado_id)
        .execute()
    )
    if not emp_res.data:
        raise HTTPException(status_code=404, detail="Empleado no encontrado.")

    emp = emp_res.data[0]
    owner_inst_id = emp.get("empleado_institucion_id")
    if institucion_id is not None and owner_inst_id != institucion_id:
        raise HTTPException(status_code=403, detail="Este empleado no pertenece a tu institución.")

    supabase.table("profiles").update(
        {
            "es_empleado_institucion": False,
            "empleado_institucion_id": None,
            "activo_empleado_institucion": True,
            "fecha_vinculacion_institucion": None,
        }
    ).eq("id", empleado_id).execute()

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=actor_id,
        email_usuario=actor_email,
        rol_usuario=actor_rol,
        accion="UPDATE",
        tabla="profiles",
        registro_id=empleado_id,
        datos_anteriores={"empleado_institucion_id": owner_inst_id},
        datos_nuevos={"empleado_institucion_id": None, "es_empleado_institucion": False},
        modulo="Instituciones - Empleados",
        request=request,
    )

    resp: Dict[str, Any] = {
        "status": "success",
        "mensaje": f"{emp.get('nombre_apellido', empleado_id)} desvinculado de la institución correctamente.",
    }
    if institucion_id:
        resp["cupo"] = obtener_resumen_cupo(institucion_id, cupo_maximo)
    return resp
