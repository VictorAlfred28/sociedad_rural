import logging
from typing import Optional
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.database import supabase, supabase_anon

logger = logging.getLogger(__name__)

security = HTTPBearer()


def get_current_superadmin(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    token = credentials.credentials
    try:
        user_res = supabase.auth.get_user(token)
        if not user_res or not user_res.user:
            raise HTTPException(status_code=401, detail="Token inválido")

        roles_res = (
            supabase.table("user_roles")
            .select("roles(nombre)")
            .eq("user_id", user_res.user.id)
            .execute()
        )
        user_roles = (
            [r["roles"]["nombre"] for r in roles_res.data if r.get("roles")]
            if roles_res.data
            else []
        )

        if "SUPERADMIN" not in user_roles:
            raise HTTPException(status_code=403, detail="Requiere rol de SUPERADMIN")

        return user_res.user
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        logger.error(f"[AUTH] Error verificando permisos SUPERADMIN: {str(e)}")
        raise HTTPException(status_code=401, detail="No autorizado")


def get_current_admin(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        user_res = supabase.auth.get_user(token)
        if not user_res or not user_res.user:
            raise HTTPException(status_code=401, detail="Token inválido")

        profile_res = (
            supabase.table("profiles")
            .select("rol")
            .eq("id", user_res.user.id)
            .execute()
        )
        roles_res = (
            supabase.table("user_roles")
            .select("roles(nombre)")
            .eq("user_id", user_res.user.id)
            .execute()
        )
        user_roles = (
            [r["roles"]["nombre"] for r in roles_res.data if r.get("roles")]
            if roles_res.data
            else []
        )

        has_admin_role = (
            "SUPERADMIN" in user_roles
            or "ADMINISTRADOR" in user_roles
            or (profile_res.data and profile_res.data[0].get("rol") == "ADMIN")
        )

        if not has_admin_role:
            raise HTTPException(status_code=403, detail="Requiere rol de Administrador")

        return user_res.user
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        err_msg = str(e).lower()
        if "expired" in err_msg or "token expired" in err_msg:
            raise HTTPException(
                status_code=401,
                detail="Token expirado. Por favor inicia sesión nuevamente.",
            )
        logger.error(f"Error verificando permisos de admin: {str(e)}")
        raise HTTPException(
            status_code=401, detail="Error verificando permisos de administrador."
        )


async def get_current_admin_optional(request: Request):
    """
    Versión opcional del middleware de admin.
    Si hay token válido de admin, lo retorna. Si no, retorna None sin fallar.
    Útil para endpoints mixtos (públicos/cron vs admin manual).
    """
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return None

    token = auth_header.split(" ")[1]
    try:
        user_res = supabase.auth.get_user(token)
        if not user_res or not user_res.user:
            return None

        profile_res = (
            supabase.table("profiles")
            .select("rol")
            .eq("id", user_res.user.id)
            .execute()
        )
        roles_res = (
            supabase.table("user_roles")
            .select("roles(nombre)")
            .eq("user_id", user_res.user.id)
            .execute()
        )
        user_roles = (
            [r["roles"]["nombre"] for r in roles_res.data if r.get("roles")]
            if roles_res.data
            else []
        )

        has_admin_role = (
            "SUPERADMIN" in user_roles
            or "ADMINISTRADOR" in user_roles
            or (profile_res.data and profile_res.data[0].get("rol") == "ADMIN")
        )

        if not has_admin_role:
            return None

        return user_res.user
    except Exception:
        return None


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        user_res = supabase_anon.auth.get_user(token)
        if not user_res or not user_res.user:
            raise HTTPException(status_code=401, detail="Token inválido")
        return user_res.user
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        err_msg = str(e).lower()
        if "expired" in err_msg or "token expired" in err_msg:
            raise HTTPException(
                status_code=401,
                detail="Token expirado. Por favor inicia sesión nuevamente.",
            )
        if "invalid" in err_msg or "malformed" in err_msg:
            raise HTTPException(status_code=401, detail="Token inválido o malformado.")
        logger.error(f"Error verificando usuario: {str(e)}")
        raise HTTPException(status_code=401, detail="Error verificando credenciales.")


def get_profile_with_titular(user_id: str) -> dict:
    """
    Retorna el perfil del usuario.
    Si el usuario es FAMILIAR, incluye también el perfil de su titular bajo la
    clave 'titular_perfil'. Usado internamente para validar propagación de estado.
    """
    res = (
        supabase.table("profiles")
        .select(
            "id, nombre_apellido, estado, rol, user_type, titular_id, tipo_vinculo, "
            "es_empleado_comercial, es_empleado_institucion, "
            "perfiles_titulares:profiles!titular_id(id, nombre_apellido, estado)"
        )
        .eq("id", user_id)
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")
    return res.data[0]


def require_titular(current_user=Depends(get_current_user)):
    """
    Dependencia que bloquea el acceso a endpoints financieros para integrantes
    familiares (user_type == 'FAMILIAR').
    Solo el socio titular puede ejecutar pagos.
    """
    perfil = get_profile_with_titular(current_user.id)
    if perfil.get("user_type") == "FAMILIAR":
        is_empleado = (
            perfil.get("tipo_vinculo") in ["Empleado", "Encargado", "Empleado Institución"]
            or perfil.get("es_empleado_comercial")
            or perfil.get("es_empleado_institucion")
        )
        if not is_empleado:
            raise HTTPException(
                status_code=403,
                detail="Los integrantes de grupo familiar no pueden realizar pagos. "
                       "El socio titular es el único habilitado para gestionar cuotas.",
            )
    return current_user


def _get_user_from_bearer(authorization: Optional[str]) -> Optional[str]:
    """
    Extrae y valida el JWT Bearer, retorna el user_id (sub) si es válido.
    Usa el cliente service_role de Supabase para verificar sin depender del anon key.
    Retorna None si el token es inválido o expirado.
    """
    if not authorization or not authorization.startswith("Bearer "):
        return None
    jwt_token = authorization.split(" ", 1)[1].strip()
    try:
        user_resp = supabase.auth.get_user(jwt_token)
        if user_resp and user_resp.user:
            return str(user_resp.user.id)
    except Exception as e:
        logger.warning(f"[PUSH_TOKEN] JWT inválido o expirado: {e}")
    return None
