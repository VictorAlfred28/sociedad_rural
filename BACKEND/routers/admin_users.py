import logging
import os
import re
import traceback
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request

from core.config import ESTADOS_VALIDOS
from core.database import supabase
from core.logging_utils import log_debug, log_secure
from core.security import (
    get_current_admin,
    get_current_superadmin,
    get_user_role_names,
    invalidate_auth_cache,
    is_root_admin,
)
from core.validators import normalize_whatsapp_number, sanitizar_y_validar_telefono
from schemas.auth import ResetPasswordRequest
from schemas.users import (
    CreateAdminRequest,
    PromoteAdminRequest,
    UpdateAdminRoleRequest,
    UpdateGraciaRequest,
    UpdateUserRequest,
    UpdateUserStatusRequest,
)
from services.audit_service import registrar_auditoria
from services.email_service import _html_aprobacion, enviar_email_html
from services.inscripcion_service import enviar_bienvenida_aprobacion_whatsapp
from services.password_reset_notification_service import (
    enviar_aviso_reset_password,
    obtener_destinatario_reset_password,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Administración de Usuarios"])


def _validar_proteccion_jerarquica_admin(
    actor_id: str,
    target_id: str,
    target_profile: Optional[dict] = None,
    permitir_auto_edicion: bool = False,
) -> None:
    """
    Protección jerárquica administrativa:
    1. Nadie puede suspender, rechazar, degradar ni eliminar al Administrador Raíz.
    2. Solo el Administrador Raíz puede gestionar cuentas SUPERADMIN.
    3. Un ADMINISTRADOR secundario no puede gestionar cuentas de Administrador/SUPERADMIN.
    4. El Administrador Raíz (o SUPERADMIN) SÍ puede suspender/gestionar cuentas ADMINISTRADOR secundarias.
    """
    es_mismo_usuario = str(actor_id) == str(target_id)
    target_es_raiz = is_root_admin(target_id, target_profile)

    if target_es_raiz and not (permitir_auto_edicion and es_mismo_usuario):
        raise HTTPException(
            status_code=403,
            detail="El Administrador Raíz está protegido y no puede ser suspendido, rechazado, degradado ni eliminado.",
        )

    actor_es_raiz = is_root_admin(actor_id)
    actor_roles = get_user_role_names(actor_id)
    actor_es_superadmin = actor_es_raiz or ("SUPERADMIN" in actor_roles)

    target_roles = get_user_role_names(target_id)
    target_es_superadmin = target_es_raiz or ("SUPERADMIN" in target_roles)
    target_es_admin = (
        target_es_superadmin
        or ("ADMINISTRADOR" in target_roles)
        or ((target_profile or {}).get("rol") == "ADMIN")
    )

    if target_es_superadmin and not actor_es_raiz and not (permitir_auto_edicion and es_mismo_usuario):
        raise HTTPException(
            status_code=403,
            detail="Solo el Administrador Raíz puede modificar o gestionar cuentas SUPERADMIN.",
        )

    if target_es_admin and not actor_es_superadmin and not (permitir_auto_edicion and es_mismo_usuario):
        raise HTTPException(
            status_code=403,
            detail="Solo un SUPERADMIN o el Administrador Raíz puede gestionar cuentas de Administrador.",
        )


# ── GESTIÓN DE ADMINISTRADORES (SOLO SUPERADMIN) ─────────────────────────
@router.get("/api/admin/administradores")
def get_all_administradores(superadmin_user=Depends(get_current_superadmin)):
    try:
        # Obtenemos usuarios que tengan rol en user_roles con nombre 'SUPERADMIN' o 'ADMINISTRADOR'
        # Hacemos join directo usando la relación en supabase
        res = (
            supabase.table("user_roles")
            .select(
                "user_id, roles!inner(nombre), profiles!inner(id, username, email, nombre_apellido, dni, rol, estado, created_at)"
            )
            .in_("roles.nombre", ["SUPERADMIN", "ADMINISTRADOR"])
            .execute()
        )

        # Agrupar por usuario ya que pueden tener multipes roles en user_roles si algo fallo, pero solo nos importa mostrar uno o la lista
        users = {}
        for item in res.data or []:
            uid = item["user_id"]
            if uid not in users:
                users[uid] = item["profiles"]
                users[uid]["user_roles"] = []

            users[uid]["user_roles"].append(item["roles"]["nombre"])

        return {"administradores": list(users.values())}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.post("/api/admin/administradores")
def create_administrador(
    req: CreateAdminRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    superadmin_user=Depends(get_current_superadmin),
):
    try:
        rol_asignar = (req.rol or "").strip().upper()
        if rol_asignar not in ["SUPERADMIN", "ADMINISTRADOR"]:
            raise HTTPException(status_code=400, detail="Rol inválido")

        if rol_asignar == "SUPERADMIN" and not is_root_admin(superadmin_user.id):
            raise HTTPException(
                status_code=403,
                detail="Solo el Administrador Raíz puede crear cuentas SUPERADMIN.",
            )

        username_norm = (req.username or "").strip()
        email_norm = str(req.email).strip().lower()
        nombre_norm = (req.nombre_apellido or "").strip()
        dni_clean = (req.dni or "").strip().replace(".", "").replace("-", "")
        dni_norm = dni_clean if dni_clean else None
        password_raw = req.password or ""

        if not username_norm or not nombre_norm:
            raise HTTPException(
                status_code=400,
                detail="Nombre completo y nombre de usuario son obligatorios.",
            )

        if len(password_raw) < 6:
            raise HTTPException(
                status_code=400,
                detail="La contraseña temporal debe tener al menos 6 caracteres.",
            )

        # Get Role IDs
        roles_res = supabase.table("roles").select("*").execute()
        roles_map = {r["nombre"]: r["id"] for r in (roles_res.data or [])}
        if rol_asignar not in roles_map:
            raise HTTPException(
                status_code=500, detail="Rol no configurado en la base de datos."
            )

        # Validar Username único
        existing_user = (
            supabase.table("profiles")
            .select("id")
            .eq("username", username_norm)
            .execute()
        )
        if existing_user.data:
            raise HTTPException(
                status_code=400, detail="El nombre de usuario ya existe."
            )

        # Validar Email único en profiles antes de llamar a Auth
        existing_email = (
            supabase.table("profiles")
            .select("id")
            .eq("email", email_norm)
            .execute()
        )
        if existing_email.data:
            raise HTTPException(
                status_code=400,
                detail="El correo electrónico ya está registrado en el sistema. Si querés otorgar acceso de administrador a un usuario existente, usá 'Promover usuario existente'.",
            )

        # Validar DNI único en profiles (si fue informado)
        if dni_norm:
            existing_dni = (
                supabase.table("profiles")
                .select("id")
                .eq("dni", dni_norm)
                .execute()
            )
            if existing_dni.data:
                raise HTTPException(
                    status_code=400,
                    detail="El DNI ya está registrado en el sistema. Si la persona ya es socio, usá 'Promover usuario existente'.",
                )

        # 1. Crear en Auth
        try:
            auth_res = supabase.auth.admin.create_user(
                {"email": email_norm, "password": password_raw, "email_confirm": True}
            )
            user_id = auth_res.user.id
        except Exception as e:
            err_low = str(e).lower()
            logger.warning(f"[CREATE_ADMIN] Error en Supabase Auth para {email_norm}: {e}")
            if (
                "already been registered" in err_low
                or "already registered" in err_low
                or "already exists" in err_low
                or "email_exists" in err_low
            ):
                raise HTTPException(
                    status_code=400,
                    detail="El correo electrónico ya está registrado en el sistema. Si querés darle acceso de administrador a ese usuario, usá 'Promover usuario existente'.",
                )
            if "password" in err_low:
                raise HTTPException(
                    status_code=400,
                    detail="La contraseña temporal no cumple los requisitos mínimos de seguridad (mínimo 6 caracteres).",
                )
            raise HTTPException(
                status_code=500, detail="Error interno al crear credenciales de acceso."
            )

        # 2. Crear Perfil (email_verificado=True para permitir login inmediato)
        profile_data = {
            "id": user_id,
            "username": username_norm,
            "dni": dni_norm,
            "email": email_norm,
            "nombre_apellido": nombre_norm,
            "rol": "ADMIN",  # Rol base retrocompatible
            "estado": "APROBADO",
            "email_verificado": True,
            "password_changed": False,
            "must_change_password": True,
            "registration_source": "admin",
        }

        try:
            supabase.table("profiles").insert(profile_data).execute()
        except Exception as e:
            logger.error(f"[CREATE_ADMIN] Error insertando profile para {email_norm}: {e}")
            try:
                supabase.auth.admin.delete_user(user_id)
            except Exception:
                pass
            err_low = str(e).lower()
            if "profiles_dni_key" in err_low:
                raise HTTPException(
                    status_code=400,
                    detail="El DNI ya está registrado en el sistema. Usá 'Promover usuario existente'.",
                )
            if "profiles_email_key" in err_low:
                raise HTTPException(
                    status_code=400,
                    detail="El correo electrónico ya está registrado en el sistema.",
                )
            if "profiles_username_key" in err_low:
                raise HTTPException(
                    status_code=400, detail="El nombre de usuario ya existe."
                )
            raise HTTPException(
                status_code=500, detail="Error interno del servidor al crear el perfil."
            )

        # 3. Asignar Roles
        try:
            supabase.table("user_roles").insert(
                {"user_id": user_id, "role_id": roles_map[rol_asignar]}
            ).execute()
            if "SOCIO" in roles_map:
                supabase.table("user_roles").insert(
                    {"user_id": user_id, "role_id": roles_map["SOCIO"]}
                ).execute()
        except Exception as e:
            logger.error(f"[CREATE_ADMIN] Error asignando user_roles para {user_id}: {e}")

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=superadmin_user.id,
            email_usuario=superadmin_user.email,
            rol_usuario="SUPERADMIN",
            accion="CREATE_ADMIN",
            tabla="auth.users",
            registro_id=user_id,
            datos_anteriores=None,
            datos_nuevos=profile_data,
            modulo="Gestión de Administradores",
            request=request,
        )

        return {"message": "Administrador creado exitosamente", "user_id": user_id}
    except HTTPException as e:
        raise e
    except Exception as e:
        logger.error(f"[CREATE_ADMIN] Error inesperado: {e}")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.post("/api/admin/administradores/promover")
def promote_user_to_administrador(
    req: PromoteAdminRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    superadmin_user=Depends(get_current_superadmin),
):
    """
    Otorga permisos de Administrador Operativo (o SUPERADMIN, solo desde Admin Raíz)
    a un usuario/socio ya registrado, preservando su historial, número de socio y contraseña.
    """
    try:
        rol_asignar = (req.rol or "ADMINISTRADOR").strip().upper()
        if rol_asignar not in ["SUPERADMIN", "ADMINISTRADOR"]:
            raise HTTPException(status_code=400, detail="Rol inválido.")

        if rol_asignar == "SUPERADMIN" and not is_root_admin(superadmin_user.id):
            raise HTTPException(
                status_code=403,
                detail="Solo el Administrador Raíz puede otorgar el rol SUPERADMIN.",
            )

        target_profile = None
        if req.user_id:
            try:
                uuid.UUID(str(req.user_id))
            except ValueError:
                raise HTTPException(status_code=400, detail="ID de usuario inválido.")
            res = supabase.table("profiles").select("*").eq("id", str(req.user_id)).execute()
            target_profile = res.data[0] if res.data else None
        elif req.identificador and req.identificador.strip():
            ident = req.identificador.strip()
            if "@" in ident:
                res = supabase.table("profiles").select("*").eq("email", ident.lower()).execute()
                target_profile = res.data[0] if res.data else None
            else:
                dni_clean = ident.replace(".", "").replace("-", "")
                res = supabase.table("profiles").select("*").eq("dni", dni_clean).execute()
                target_profile = res.data[0] if res.data else None
        else:
            raise HTTPException(
                status_code=400,
                detail="Debés seleccionar un usuario o ingresar su correo electrónico / DNI.",
            )

        if not target_profile:
            raise HTTPException(
                status_code=404,
                detail="No se encontró ningún usuario registrado con esos datos.",
            )

        target_id = target_profile["id"]
        _validar_proteccion_jerarquica_admin(
            actor_id=superadmin_user.id,
            target_id=target_id,
            target_profile=target_profile,
        )

        if target_profile.get("estado") != "APROBADO":
            raise HTTPException(
                status_code=400,
                detail=f"Solo se puede promover a usuarios en estado APROBADO (estado actual: {target_profile.get('estado')}).",
            )

        existing_roles = get_user_role_names(target_id)
        if "SUPERADMIN" in existing_roles or "ADMINISTRADOR" in existing_roles:
            raise HTTPException(
                status_code=400,
                detail="Este usuario ya cuenta con permisos de administrador.",
            )

        roles_res = supabase.table("roles").select("*").execute()
        roles_map = {r["nombre"]: r["id"] for r in (roles_res.data or [])}
        if rol_asignar not in roles_map:
            raise HTTPException(
                status_code=500, detail="Rol no configurado en la base de datos."
            )

        profile_update: dict = {
            "rol": "ADMIN",
            "email_verificado": True,
        }
        username_norm = (req.username or "").strip()
        if username_norm and username_norm != target_profile.get("username"):
            dup_u = (
                supabase.table("profiles")
                .select("id")
                .eq("username", username_norm)
                .neq("id", target_id)
                .execute()
            )
            if dup_u.data:
                raise HTTPException(
                    status_code=400, detail="El nombre de usuario elegido ya existe."
                )
            profile_update["username"] = username_norm

        supabase.table("profiles").update(profile_update).eq("id", target_id).execute()

        # Insertar rol administrativo preservando rol SOCIO
        supabase.table("user_roles").insert(
            {"user_id": target_id, "role_id": roles_map[rol_asignar]}
        ).execute()
        if "SOCIO" in roles_map and "SOCIO" not in existing_roles:
            try:
                supabase.table("user_roles").insert(
                    {"user_id": target_id, "role_id": roles_map["SOCIO"]}
                ).execute()
            except Exception:
                pass

        invalidate_auth_cache(target_id)

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=superadmin_user.id,
            email_usuario=superadmin_user.email,
            rol_usuario="SUPERADMIN",
            accion="PROMOTE_ADMIN",
            tabla="profiles",
            registro_id=target_id,
            datos_anteriores={"rol": target_profile.get("rol"), "user_roles": existing_roles},
            datos_nuevos={"rol": "ADMIN", "rol_asignado": rol_asignar, **profile_update},
            modulo="Gestión de Administradores",
            request=request,
        )

        return {
            "message": f"Acceso de {rol_asignar} otorgado correctamente a {target_profile.get('nombre_apellido')}.",
            "user_id": target_id,
        }
    except HTTPException as e:
        raise e
    except Exception as e:
        logger.error(f"[PROMOTE_ADMIN] Error inesperado: {e}")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.put("/api/admin/administradores/{user_id}/role")
def update_administrador_role(
    user_id: str,
    req: UpdateAdminRoleRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    superadmin_user=Depends(get_current_superadmin),
):
    try:
        if user_id == superadmin_user.id and req.rol.upper() != "SUPERADMIN":
            raise HTTPException(
                status_code=400, detail="No puedes degradar tu propio rol de Superadmin"
            )

        target_prof_res = (
            supabase.table("profiles")
            .select("id, rol, estado, es_admin_raiz")
            .eq("id", user_id)
            .execute()
        )
        target_prof = target_prof_res.data[0] if target_prof_res.data else None
        _validar_proteccion_jerarquica_admin(
            actor_id=superadmin_user.id,
            target_id=user_id,
            target_profile=target_prof,
        )

        rol_asignar = req.rol.upper()
        if rol_asignar not in ["SUPERADMIN", "ADMINISTRADOR"]:
            raise HTTPException(status_code=400, detail="Rol inválido")

        # Get Role IDs
        roles_res = supabase.table("roles").select("*").execute()
        roles_map = {r["nombre"]: r["id"] for r in roles_res.data}
        target_role_id = roles_map.get(rol_asignar)
        if not target_role_id:
            raise HTTPException(
                status_code=500, detail="Rol no encontrado en la base de datos"
            )

        # Fetch current roles for audit and validation
        current_user_roles_res = (
            supabase.table("user_roles")
            .select("roles(nombre), role_id")
            .eq("user_id", user_id)
            .in_("roles.nombre", ["SUPERADMIN", "ADMINISTRADOR"])
            .execute()
        )
        current_admin_roles = [
            r["roles"]["nombre"] for r in current_user_roles_res.data if r.get("roles")
        ]
        current_admin_role_ids = [r["role_id"] for r in current_user_roles_res.data]

        if not current_admin_roles:
            raise HTTPException(
                status_code=404, detail="Usuario no es un administrador existente"
            )

        # Determine previous role for audit
        previous_role = (
            "ADMINISTRADOR" if "ADMINISTRADOR" in current_admin_roles else "SUPERADMIN"
        )

        # Remove existing admin roles
        for role_id_to_remove in current_admin_role_ids:
            supabase.table("user_roles").delete().eq("user_id", user_id).eq(
                "role_id", role_id_to_remove
            ).execute()

        # Assign new role
        supabase.table("user_roles").insert(
            {"user_id": user_id, "role_id": target_role_id}
        ).execute()
        invalidate_auth_cache(user_id)

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=superadmin_user.id,
            email_usuario=superadmin_user.email,
            rol_usuario="SUPERADMIN",
            accion="UPDATE_ADMIN_ROLE",
            tabla="user_roles",
            registro_id=user_id,
            datos_anteriores={"rol": previous_role},
            datos_nuevos={"rol": rol_asignar},
            modulo="Gestión de Administradores",
            request=request,
        )

        return {"message": f"Rol de administrador actualizado a {rol_asignar}"}
    except HTTPException as e:
        raise e
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.delete("/api/admin/administradores/{user_id}")
def delete_administrador(
    user_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    superadmin_user=Depends(get_current_superadmin),
):
    try:
        # Prevent self-deletion
        if user_id == superadmin_user.id:
            raise HTTPException(
                status_code=400, detail="No puede eliminarse a sí mismo"
            )

        # Fetch profile for audit
        prof_res = supabase.table("profiles").select("*").eq("id", user_id).execute()
        if not prof_res.data:
            raise HTTPException(status_code=404, detail="Administrador no encontrado")

        _validar_proteccion_jerarquica_admin(
            actor_id=superadmin_user.id,
            target_id=user_id,
            target_profile=prof_res.data[0],
        )

        # Delete from Auth (Cascade)
        supabase.auth.admin.delete_user(user_id)
        invalidate_auth_cache(user_id)

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=superadmin_user.id,
            email_usuario=superadmin_user.email,
            rol_usuario="SUPERADMIN",
            accion="DELETE_ADMIN",
            tabla="auth.users",
            registro_id=user_id,
            datos_anteriores=prof_res.data[0],
            datos_nuevos=None,
            modulo="Gestión de Administradores",
            request=request,
        )
        return {"message": "Administrador eliminado permanentemente"}
    except HTTPException as e:
        raise e
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# 5. ENDPOINT ADMIN: LISTAR PENDIENTES
@router.get("/api/admin/users/pending")
def get_pending_users(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin_user=Depends(get_current_admin),
):
    try:
        response = (
            supabase.table("profiles")
            .select("*", count="exact")
            .eq("estado", "PENDIENTE")
            .order("created_at", desc=True)
            .range(offset, offset + limit - 1)
            .execute()
        )
        users_data = response.data or []
        total = response.count if response.count is not None else len(users_data)
        return {
            "users": users_data,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": (offset + len(users_data)) < total,
        }
    except Exception:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# 6. ENDPOINTS ADMIN: APROBAR / RECHAZAR USUARIO
@router.post("/api/admin/users/{user_id}/approve")
def approve_user(
    user_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    try:
        # Validar UUID para prevenir errores de base de datos
        try:
            uuid.UUID(user_id)
        except ValueError:
            raise HTTPException(
                status_code=400, detail="ID de usuario inválido (No es UUID)"
            )

        perfil_ant = (
            supabase.table("profiles").select("estado").eq("id", user_id).execute()
        )
        estado_anterior = perfil_ant.data[0].get("estado") if perfil_ant.data else None

        update_payload = {"estado": "APROBADO", "inscripcion_pagada": True}
        res = (
            supabase.table("profiles")
            .update(update_payload)
            .eq("id", user_id)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")

        # Recuperar email y nombre del usuario para el email de notificación
        usuario_aprobado = res.data[0] if res.data else {}

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="APPROVE",
            tabla="profiles",
            registro_id=user_id,
            datos_anteriores={"estado": estado_anterior or "PENDIENTE"},
            datos_nuevos={"estado": "APROBADO"},
            modulo="Gestión Usuarios",
            request=request,
        )

        # Email de aprobación (best-effort)
        if usuario_aprobado.get("email"):
            frontend_url = os.getenv("FRONTEND_URL", "https://sociedadruraldelnorte.agentech.ar")
            background_tasks.add_task(
                enviar_email_html,
                destinatario=usuario_aprobado["email"],
                asunto="¡Tu cuenta fue aprobada! — Sociedad Rural Del Norte De Corrientes",
                html_body=_html_aprobacion(
                    nombre=usuario_aprobado.get("nombre_apellido", ""),
                    login_url=f"{frontend_url}/login",
                ),
            )

        # WhatsApp de bienvenida (best-effort, solo en transición inicial PENDIENTE -> APROBADO)
        if estado_anterior == "PENDIENTE":
            background_tasks.add_task(
                enviar_bienvenida_aprobacion_whatsapp,
                usuario_id=user_id,
                telefono=usuario_aprobado.get("telefono"),
                nombre=usuario_aprobado.get("nombre_apellido", ""),
                rol=usuario_aprobado.get("rol"),
                es_empleado_comercial=bool(usuario_aprobado.get("es_empleado_comercial")),
            )

        return {"message": "Usuario aprobado correctamente"}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.post("/api/admin/users/{user_id}/reject")
def reject_user(
    user_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    try:
        # Validar UUID para prevenir errores de base de datos
        try:
            uuid.UUID(user_id)
        except ValueError:
            raise HTTPException(
                status_code=400, detail="ID de usuario inválido (No es UUID)"
            )

        perfil_ant = (
            supabase.table("profiles")
            .select("id, estado, rol, es_admin_raiz")
            .eq("id", user_id)
            .execute()
        )
        if perfil_ant.data:
            _validar_proteccion_jerarquica_admin(
                actor_id=admin_user.id,
                target_id=user_id,
                target_profile=perfil_ant.data[0],
            )

        res = (
            supabase.table("profiles")
            .update({"estado": "RECHAZADO"})
            .eq("id", user_id)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="REJECT",
            tabla="profiles",
            registro_id=user_id,
            datos_anteriores={"estado": "PENDIENTE"},
            datos_nuevos={"estado": "RECHAZADO"},
            modulo="Gestión Usuarios",
            request=request,
        )
        return {"message": "Usuario rechazado correctamente"}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# 6.B ENDPOINTS ADMIN OPTIMIZADOS (SPEC)


@router.get("/api/admin/users")
def get_all_users(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    search: Optional[str] = Query(default=None),
    rol: Optional[str] = Query(default=None),
    estado: Optional[str] = Query(default=None),
    admin_user=Depends(get_current_admin),
):
    """Retorna usuarios del sistema con paginación, búsqueda y filtros en servidor."""
    try:
        query = supabase.table("profiles").select("*", count="exact")

        rol_norm = (rol or "").strip().upper()
        if rol_norm and rol_norm != "TODOS":
            if rol_norm == "PROFESIONAL":
                query = query.eq("es_profesional", True)
            elif rol_norm == "SOCIO":
                query = query.eq("rol", "SOCIO").not_.is_("es_profesional", "true")
            elif rol_norm == "NO_ADMIN":
                query = query.neq("rol", "ADMIN")
            else:
                query = query.eq("rol", rol_norm)

        estado_norm = (estado or "").strip().upper()
        if estado_norm and estado_norm != "TODOS":
            query = query.eq("estado", estado_norm)

        if search and search.strip():
            q = re.sub(r"[,()%*\\]", "", search.strip())[:80]
            if q:
                query = query.or_(
                    f"nombre_apellido.ilike.%{q}%,"
                    f"email.ilike.%{q}%,"
                    f"dni.ilike.%{q}%,"
                    f"cuit.ilike.%{q}%,"
                    f"numero_socio.ilike.%{q}%"
                )

        response = (
            query.order("created_at", desc=True)
            .range(offset, offset + limit - 1)
            .execute()
        )
        users_data = response.data or []
        total = response.count if response.count is not None else len(users_data)
        return {
            "users": users_data,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": (offset + len(users_data)) < total,
        }
    except Exception:
        logger.exception("[GET /api/admin/users] Error:")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.put("/api/admin/users/{user_id}/status")
def update_user_status(
    user_id: str,
    req: UpdateUserStatusRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Suspende o reactiva un usuario"""
    try:
        # Validar UUID para prevenir errores de base de datos
        try:
            uuid.UUID(user_id)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="ID de usuario inválido formatualmente (No es UUID)",
            )

        perfil_ant = (
            supabase.table("profiles")
            .select("id, estado, rol, es_admin_raiz")
            .eq("id", user_id)
            .execute()
        )
        datos_anteriores = perfil_ant.data[0] if perfil_ant.data else None

        if datos_anteriores:
            _validar_proteccion_jerarquica_admin(
                actor_id=admin_user.id,
                target_id=user_id,
                target_profile=datos_anteriores,
            )

        status_update: dict = {"estado": req.estado}
        if req.estado == "APROBADO" and datos_anteriores and datos_anteriores.get("estado") == "PENDIENTE":
            status_update["inscripcion_pagada"] = True

        res = (
            supabase.table("profiles")
            .update(status_update)
            .eq("id", user_id)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="UPDATE",
            tabla="profiles",
            registro_id=user_id,
            datos_anteriores=datos_anteriores,
            datos_nuevos={"estado": req.estado},
            modulo="Gestión Usuarios",
            request=request,
        )

        # Enviar email y WhatsApp de bienvenida si pasa de PENDIENTE a APROBADO
        usuario_actualizado = res.data[0] if res.data else {}
        es_aprobacion_inicial = (
            req.estado == "APROBADO"
            and datos_anteriores
            and datos_anteriores.get("estado") == "PENDIENTE"
        )
        if es_aprobacion_inicial and usuario_actualizado.get("email"):
            frontend_url = os.getenv("FRONTEND_URL", "https://sociedadruraldelnorte.agentech.ar")
            background_tasks.add_task(
                enviar_email_html,
                destinatario=usuario_actualizado["email"],
                asunto="¡Tu cuenta fue aprobada! — Sociedad Rural Del Norte De Corrientes",
                html_body=_html_aprobacion(
                    nombre=usuario_actualizado.get("nombre_apellido", ""),
                    login_url=f"{frontend_url}/login",
                ),
            )

        if es_aprobacion_inicial:
            background_tasks.add_task(
                enviar_bienvenida_aprobacion_whatsapp,
                usuario_id=user_id,
                telefono=usuario_actualizado.get("telefono"),
                nombre=usuario_actualizado.get("nombre_apellido", ""),
                rol=usuario_actualizado.get("rol"),
                es_empleado_comercial=bool(usuario_actualizado.get("es_empleado_comercial")),
            )

        invalidate_auth_cache(user_id)
        return {"message": f"Estado actualizado a {req.estado}", "user": res.data[0]}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.put("/api/v1/admin/users/{user_id}/gracia")
def extender_gracia_usuario(
    user_id: str,
    req: UpdateGraciaRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """
    FASE 6: Endpoint para extender manualmente la gracia de un usuario en mora
    o rehabilitarlo temporalmente (Buffer Administrativo).
    """
    try:
        try:
            uuid.UUID(user_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="ID inválido")

        nueva_fecha = datetime.now() + timedelta(days=req.dias_gracia)
        
        perfil_ant = supabase.table("profiles").select("gracia_extendida_hasta").eq("id", user_id).execute()
        datos_anteriores = perfil_ant.data[0] if perfil_ant.data else None

        res = supabase.table("profiles").update({
            "gracia_extendida_hasta": nueva_fecha.isoformat()
        }).eq("id", user_id).execute()

        if not res.data:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="UPDATE",
            tabla="profiles",
            registro_id=user_id,
            datos_anteriores=datos_anteriores,
            datos_nuevos={"gracia_extendida_hasta": nueva_fecha.isoformat(), "motivo": req.motivo},
            modulo="Extensión Gracia",
            request=request,
        )

        return {"mensaje": f"Gracia extendida por {req.dias_gracia} días", "hasta": nueva_fecha.isoformat()}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/api/admin/users/{user_id}")
def update_user_details(
    user_id: str,
    req: UpdateUserRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Edita información básica del perfil desde el dashboard admin"""
    if req.telefono:
        req.telefono = sanitizar_y_validar_telefono(req.telefono)
    try:
        # Validar UUID para prevenir errores de base de datos
        try:
            uuid.UUID(user_id)
        except ValueError:
            raise HTTPException(
                status_code=400, detail="ID de usuario inválido (No es UUID)"
            )

        update_data = req.dict(exclude_unset=True)
        if not update_data:
            return {"message": "Sin cambios"}

        if "es_admin_raiz" in update_data:
            raise HTTPException(
                status_code=403,
                detail="El atributo es_admin_raiz no puede modificarse desde la API.",
            )

        perfil_ant = supabase.table("profiles").select("*").eq("id", user_id).execute()
        datos_anteriores = perfil_ant.data[0] if perfil_ant.data else None

        if datos_anteriores:
            _validar_proteccion_jerarquica_admin(
                actor_id=admin_user.id,
                target_id=user_id,
                target_profile=datos_anteriores,
                permitir_auto_edicion=True,
            )
            if is_root_admin(user_id, datos_anteriores):
                if "rol" in update_data and update_data["rol"] != "ADMIN":
                    raise HTTPException(
                        status_code=403,
                        detail="No se puede degradar el rol del Administrador Raíz.",
                    )
                if "estado" in update_data and update_data["estado"] != "APROBADO":
                    raise HTTPException(
                        status_code=403,
                        detail="No se puede suspender ni restringir al Administrador Raíz.",
                    )

        if "whatsapp" in update_data or "whatsapp_habilitado" in update_data:
            wa_hab = (
                bool(update_data["whatsapp_habilitado"])
                if "whatsapp_habilitado" in update_data
                else bool((datos_anteriores or {}).get("whatsapp_habilitado"))
            )
            wa_raw = (
                update_data.get("whatsapp")
                if "whatsapp" in update_data
                else (datos_anteriores or {}).get("whatsapp")
            )
            wa_num = normalize_whatsapp_number(wa_raw)
            if wa_hab and not wa_num:
                fallback_tel = update_data.get("telefono") or (datos_anteriores or {}).get("telefono")
                wa_num = normalize_whatsapp_number(fallback_tel)
            if wa_hab and not wa_num:
                raise HTTPException(
                    status_code=400,
                    detail="Ingresá un número de WhatsApp válido para habilitar el botón.",
                )
            update_data["whatsapp"] = wa_num
            update_data["whatsapp_habilitado"] = wa_hab

        res = supabase.table("profiles").update(update_data).eq("id", user_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")

        if (datos_anteriores or {}).get("rol") == "COMERCIO" and (
            "whatsapp" in update_data or "whatsapp_habilitado" in update_data or "telefono" in update_data
        ):
            comercio_sync = {
                k: update_data[k]
                for k in ("whatsapp", "whatsapp_habilitado", "telefono")
                if k in update_data
            }
            if comercio_sync:
                try:
                    supabase.table("comercios").update(comercio_sync).eq("id", user_id).execute()
                except Exception:
                    pass

        if (datos_anteriores or {}).get("rol") == "INSTITUCION":
            inst_sync = {}
            if update_data.get("nombre_apellido"):
                inst_sync["denominacion"] = update_data["nombre_apellido"]
            if update_data.get("telefono"):
                inst_sync["telefono"] = update_data["telefono"]
            if update_data.get("municipio"):
                inst_sync["municipio"] = update_data["municipio"]
            if update_data.get("rubro"):
                inst_sync["tipo_institucion"] = update_data["rubro"]
            if update_data.get("email"):
                inst_sync["email"] = update_data["email"].lower().strip()
            if "whatsapp" in update_data:
                inst_sync["whatsapp"] = update_data["whatsapp"]
            if inst_sync:
                try:
                    supabase.table("instituciones").update(inst_sync).eq("id", user_id).execute()
                except Exception:
                    pass

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="UPDATE",
            tabla="profiles",
            registro_id=user_id,
            datos_anteriores=datos_anteriores,
            datos_nuevos=update_data,
            modulo="Gestión Usuarios",
            request=request,
        )
        return {"message": "Usuario actualizado", "user": res.data[0]}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.delete("/api/admin/users/{user_id}")
def delete_user(
    user_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Elimina un usuario (y su perfil asociado) desde el dashboard admin"""
    try:
        # Validar UUID
        try:
            uuid.UUID(user_id)
        except ValueError:
            raise HTTPException(
                status_code=400, detail="ID de usuario inválido (No es UUID)"
            )

        if user_id == admin_user.id:
            raise HTTPException(
                status_code=400, detail="No puedes eliminar tu propia cuenta"
            )

        perfil_ant = supabase.table("profiles").select("*").eq("id", user_id).execute()
        datos_anteriores = perfil_ant.data[0] if perfil_ant.data else None

        if datos_anteriores:
            _validar_proteccion_jerarquica_admin(
                actor_id=admin_user.id,
                target_id=user_id,
                target_profile=datos_anteriores,
            )

        # Eliminar el usuario en Supabase Auth
        # Esto debería disparar la eliminación en cascada si la base de datos está configurada así.
        # Si no, de todas formas lo borramos de Auth para revocar acceso.
        supabase.auth.admin.delete_user(user_id)
        invalidate_auth_cache(user_id)

        # Intentamos borrar el profile explícitamente por si no hay On Delete Cascade.
        # Si falla porque no existe (ya se borró por cascada), lo ignoramos.
        try:
            supabase.table("profiles").delete().eq("id", user_id).execute()
        except Exception as e:
            logger.error(f"Error: {e}")
            pass

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="ADMIN",
            accion="DELETE",
            tabla="auth.users / profiles",
            registro_id=user_id,
            datos_anteriores=datos_anteriores,
            datos_nuevos=None,
            modulo="Gestión Usuarios",
            request=request,
        )
        return {"message": "Usuario eliminado correctamente"}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.post("/api/admin/users/{user_id}/reset-password")
def reset_user_password(
    user_id: str,
    req: ResetPasswordRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Restablece la contraseña de un usuario a un valor por defecto o especificado"""
    try:
        # Validar UUID
        try:
            uuid.UUID(user_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="ID de usuario inválido")

        target_profile = (
            supabase.table("profiles")
            .select("id, rol, estado, es_admin_raiz")
            .eq("id", user_id)
            .execute()
        )
        if target_profile.data:
            _validar_proteccion_jerarquica_admin(
                actor_id=admin_user.id,
                target_id=user_id,
                target_profile=target_profile.data[0],
                permitir_auto_edicion=True,
            )

        roles_res = (
            supabase.table("user_roles")
            .select("roles(nombre)")
            .eq("user_id", admin_user.id)
            .execute()
        )
        user_roles = (
            [r["roles"]["nombre"] for r in roles_res.data if r.get("roles")]
            if roles_res.data
            else []
        )
        is_superadmin = is_root_admin(admin_user.id) or ("SUPERADMIN" in user_roles)

        new_password = req.new_password if req.new_password else "SRNC2026!"

        # Validar longitud mínima de Supabase
        if len(new_password) < 6:
            raise HTTPException(
                status_code=400, detail="La contraseña debe tener al menos 6 caracteres"
            )

        # Actualizar en Auth
        supabase.auth.admin.update_user_by_id(
            user_id, {"password": new_password}
        )

        # Actualizar en profiles para forzar el cambio en el próximo acceso
        supabase.table("profiles").update(
            {"password_changed": False, "must_change_password": True}
        ).eq("id", user_id).execute()
        invalidate_auth_cache(user_id)

        destinatario = obtener_destinatario_reset_password(user_id)
        background_tasks.add_task(
            enviar_aviso_reset_password,
            user_id=user_id,
            temporary_password=new_password,
            origen="gestion_usuarios",
            actor_id=admin_user.id,
            actor_email=admin_user.email,
            destinatario_precargado=destinatario,
        )

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=admin_user.id,
            email_usuario=admin_user.email,
            rol_usuario="SUPERADMIN" if is_superadmin else "ADMIN",
            accion="UPDATE",
            tabla="auth.users (Password)",
            registro_id=user_id,
            datos_anteriores=None,
            datos_nuevos={"password_reset": True},
            modulo="Gestión Usuarios",
            request=request,
        )
        return {
            "message": "Contraseña restablecida correctamente. El usuario debe cambiarla en su próximo acceso.",
            "temporary_password": new_password,
            "notificacion_email_programada": bool(destinatario.get("email")),
            "notificacion_whatsapp_programada": bool(destinatario.get("telefono_contacto")),
        }
    except Exception as e:

        error_details = traceback.format_exc()
        logger.error(f"ERROR CRÍTICO RESET PASSWORD ({user_id}): {str(e)}")
        logger.error(error_details)
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.get("/api/admin/metrics/overview")
def get_metrics_overview(admin_user=Depends(get_current_admin)):
    """Endpoint para dashboard principal de KPIs"""
    try:
        # Queries optimizadas: COUNT en lugar de fetch de todos los perfiles
        socios_res = supabase.table("profiles").select("id", count="exact") \
            .eq("rol", "SOCIO").eq("estado", "APROBADO").execute()
        total_socios = socios_res.count if socios_res.count is not None else 0

        comercios_res = supabase.table("profiles").select("id", count="exact") \
            .eq("rol", "COMERCIO").eq("estado", "APROBADO").execute()
        total_comercios = comercios_res.count if comercios_res.count is not None else 0

        instituciones_res = supabase.table("profiles").select("id", count="exact") \
            .eq("rol", "INSTITUCION").eq("estado", "APROBADO").execute()
        total_instituciones = instituciones_res.count if instituciones_res.count is not None else 0

        pendientes_res = supabase.table("profiles").select("id", count="exact") \
            .eq("estado", "PENDIENTE").execute()
        total_pendientes = pendientes_res.count if pendientes_res.count is not None else 0

        # Conteo de validaciones de pago pendientes 2.0
        pagos_res = (
            supabase.table("pagos_cuotas")
            .select("id", count="exact")
            .eq("estado_pago", "PENDIENTE_VALIDACION")
            .execute()
        )
        validaciones_pendientes = pagos_res.count if pagos_res.count is not None else 0

        return {
            "metrics": {
                "total_socios": total_socios,
                "total_comercios": total_comercios,
                "total_instituciones": total_instituciones,
                "total_pendientes": total_pendientes,
                "validaciones_pendientes": validaciones_pendientes,
                "ingresos_mes": 0,  # TODO: Conectar con Stripe/MercadoPago luego
            }
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.get("/api/admin/users/{user_id}/activity")
def get_user_activity(user_id: str, admin_user=Depends(get_current_admin)):
    """Consulta el historial de actividades de un socio específico"""
    try:
        # Validar UUID
        try:
            uuid.UUID(user_id)
        except ValueError:
            return {"activity": []}  # Si es simulado o inválido, retornar vacío

        res = (
            supabase.table("activity_log")
            .select("*")
            .eq("socio_id", user_id)
            .order("fecha", desc=True)
            .execute()
        )
        return {"activity": res.data}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")

