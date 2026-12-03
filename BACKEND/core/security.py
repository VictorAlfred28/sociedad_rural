import logging
from typing import Iterable, Optional
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.config import EMAILS_EXCLUIDOS_MORA, ROOT_ADMIN_USER_ID
from core.database import supabase, supabase_anon

logger = logging.getLogger(__name__)

security = HTTPBearer()


def is_root_admin(user_id: Optional[str], profile: Optional[dict] = None) -> bool:
    """
    Identifica de forma inequívoca al Administrador Raíz mediante UUID estable
    y/o columna protegida `profiles.es_admin_raiz` en PostgreSQL.
    Nunca depende únicamente del correo electrónico.
    """
    if profile and profile.get("es_admin_raiz") is True:
        return True
    uid = str(user_id or "").strip().lower()
    if uid and ROOT_ADMIN_USER_ID and uid == ROOT_ADMIN_USER_ID:
        return True
    return False


def get_user_role_names(user_id: str) -> list[str]:
    """Obtiene los nombres de roles asignados al usuario en `user_roles`."""
    try:
        roles_res = (
            supabase.table("user_roles")
            .select("roles(nombre)")
            .eq("user_id", str(user_id))
            .execute()
        )
        role_names: list[str] = []
        for item in roles_res.data or []:
            role_obj = item.get("roles")
            if isinstance(role_obj, dict) and role_obj.get("nombre"):
                role_names.append(str(role_obj["nombre"]))
            elif isinstance(role_obj, list):
                for sub in role_obj:
                    if isinstance(sub, dict) and sub.get("nombre"):
                        role_names.append(str(sub["nombre"]))
        return role_names
    except Exception as e:
        logger.warning(f"[AUTH] Error leyendo user_roles para {user_id}: {e}")
        return []


def _tiene_obligacion_socio_separada(user_id: str, profile: Optional[dict] = None) -> bool:
    """
    Determina si un administrador secundario tiene una obligación explícita de socio
    separada (por ejemplo, numero_socio asignado o suscripción activa de socio).
    """
    if profile and profile.get("numero_socio"):
        return True
    try:
        sus_res = (
            supabase.table("suscripciones")
            .select("id")
            .eq("socio_id", str(user_id))
            .limit(1)
            .execute()
        )
        if sus_res.data:
            return True
    except Exception:
        pass
    return False


def is_exempt_from_billing_restrictions(
    user_id: Optional[str],
    profile: Optional[dict] = None,
    user_roles: Optional[Iterable[str]] = None,
) -> bool:
    """
    Determina si una cuenta está exenta de reglas automáticas de mora, cobranza y
    suspensión comercial destinadas a socios:
    - Administrador Raíz (es_admin_raiz=TRUE / ROOT_ADMIN_USER_ID): exención incondicional.
    - SUPERADMIN / ADMINISTRADOR / profiles.rol == 'ADMIN': exentos de mora comercial
      cuando no poseen obligaciones de socio separadas.
    - Emails en EMAILS_EXCLUIDOS_MORA: compatibilidad heredada.
    """
    if is_root_admin(user_id, profile):
        return True

    email_norm = str((profile or {}).get("email") or "").strip().lower()
    if email_norm and email_norm in EMAILS_EXCLUIDOS_MORA:
        return True

    rol_perfil = str((profile or {}).get("rol") or "").strip().upper()
    roles_set = (
        {str(r).strip().upper() for r in user_roles if r}
        if user_roles is not None
        else (
            {r.upper() for r in get_user_role_names(str(user_id))}
            if user_id and rol_perfil != "ADMIN"
            else set()
        )
    )

    es_cuenta_administrativa = (
        rol_perfil == "ADMIN"
        or "SUPERADMIN" in roles_set
        or "ADMINISTRADOR" in roles_set
    )
    if es_cuenta_administrativa and user_id:
        return not _tiene_obligacion_socio_separada(str(user_id), profile)

    return False


def get_current_superadmin(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    token = credentials.credentials
    try:
        user_res = supabase.auth.get_user(token)
        if not user_res or not user_res.user:
            raise HTTPException(status_code=401, detail="Token inválido")

        profile_res = (
            supabase.table("profiles")
            .select("rol, estado, es_admin_raiz")
            .eq("id", user_res.user.id)
            .execute()
        )
        profile = profile_res.data[0] if profile_res.data else {}
        es_raiz = is_root_admin(user_res.user.id, profile)
        user_roles = get_user_role_names(user_res.user.id)

        if not es_raiz and "SUPERADMIN" not in user_roles:
            raise HTTPException(status_code=403, detail="Requiere rol de SUPERADMIN")

        # Un SUPERADMIN no raíz suspendido por decisión administrativa legítima queda bloqueado
        if not es_raiz and profile.get("estado") in {"SUSPENDIDO", "RECHAZADO"}:
            raise HTTPException(status_code=403, detail=f"CUENTA_{profile.get('estado')}")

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
            .select("rol, estado, es_admin_raiz")
            .eq("id", user_res.user.id)
            .execute()
        )
        profile = profile_res.data[0] if profile_res.data else {}
        es_raiz = is_root_admin(user_res.user.id, profile)
        user_roles = get_user_role_names(user_res.user.id)

        has_admin_role = (
            es_raiz
            or "SUPERADMIN" in user_roles
            or "ADMINISTRADOR" in user_roles
            or profile.get("rol") == "ADMIN"
        )

        if not has_admin_role:
            raise HTTPException(status_code=403, detail="Requiere rol de Administrador")

        # Administradores secundarios suspendidos/rechazados por seguridad quedan bloqueados
        if not es_raiz and profile.get("estado") in {"SUSPENDIDO", "RECHAZADO"}:
            raise HTTPException(status_code=403, detail=f"CUENTA_{profile.get('estado')}")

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
            .select("rol, estado, es_admin_raiz")
            .eq("id", user_res.user.id)
            .execute()
        )
        profile = profile_res.data[0] if profile_res.data else {}
        es_raiz = is_root_admin(user_res.user.id, profile)
        user_roles = get_user_role_names(user_res.user.id)

        has_admin_role = (
            es_raiz
            or "SUPERADMIN" in user_roles
            or "ADMINISTRADOR" in user_roles
            or profile.get("rol") == "ADMIN"
        )

        if not has_admin_role:
            return None

        if not es_raiz and profile.get("estado") in {"SUSPENDIDO", "RECHAZADO"}:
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
