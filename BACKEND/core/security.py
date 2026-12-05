import base64
import hashlib
import json
import logging
import threading
import time
from types import SimpleNamespace
from typing import Any, Iterable, Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.config import (
    AUTH_ADMIN_CACHE_TTL_SECONDS,
    AUTH_TOKEN_CACHE_TTL_SECONDS,
    EMAILS_EXCLUIDOS_MORA,
    ROOT_ADMIN_USER_ID,
    SUPABASE_JWT_SECRET,
    SUPABASE_URL,
)
from core.database import supabase, supabase_anon

try:
    import jwt  # PyJWT
    from jwt import PyJWKClient
except ImportError:
    jwt = None
    PyJWKClient = None

logger = logging.getLogger(__name__)

security = HTTPBearer()

# ─── CACHÉ EN MEMORIA THREAD-SAFE (TTL CORTO + INVALIDACIÓN INMEDIATA) ────────
_CACHE_LOCK = threading.Lock()
_MAX_TOKEN_CACHE = 500
_MAX_ADMIN_CACHE = 200
# key: sha256(token) -> (user_obj, expires_monotonic, user_id)
_TOKEN_CACHE: dict[str, tuple[Any, float, str]] = {}
# key: user_id -> (profile_dict, role_names_list, expires_monotonic)
_ADMIN_CTX_CACHE: dict[str, tuple[dict, list[str], float]] = {}

_JWKS_LOCK = threading.Lock()
_JWKS_CLIENT: Optional[Any] = None


def _get_jwks_client():
    """Cliente JWKS singleton con caché de 6 h para tokens asimétricos (ES256/RS256)."""
    global _JWKS_CLIENT
    if not PyJWKClient or not SUPABASE_URL:
        return None
    if _JWKS_CLIENT is None:
        with _JWKS_LOCK:
            if _JWKS_CLIENT is None:
                jwks_url = f"{SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
                _JWKS_CLIENT = PyJWKClient(jwks_url, cache_keys=True, lifespan=21600)
    return _JWKS_CLIENT


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", errors="ignore")).hexdigest()


def _extract_unverified_exp(token: str) -> Optional[float]:
    """Lee el claim `exp` del payload JWT sin validar firma (solo para acotar TTL)."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        b64 = parts[1]
        padding = "=" * (-len(b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(b64 + padding).decode("utf-8"))
        exp = payload.get("exp")
        return float(exp) if exp is not None else None
    except Exception:
        return None


def invalidate_auth_cache(user_id: Optional[str] = None) -> None:
    """
    Invalida inmediatamente el caché de roles/perfil y tokens verificados.
    Llamar siempre tras suspender, cambiar rol, eliminar o resetear contraseña de un usuario.
    Si `user_id` es None, limpia todo el caché (útil en tests).
    """
    with _CACHE_LOCK:
        if user_id is None:
            _TOKEN_CACHE.clear()
            _ADMIN_CTX_CACHE.clear()
            return
        uid = str(user_id)
        _ADMIN_CTX_CACHE.pop(uid, None)
        stale_keys = [k for k, (_, _, cached_uid) in _TOKEN_CACHE.items() if cached_uid == uid]
        for k in stale_keys:
            _TOKEN_CACHE.pop(k, None)


def _get_cached_token_user(token: str) -> Optional[Any]:
    if AUTH_TOKEN_CACHE_TTL_SECONDS <= 0:
        return None
    key = _hash_token(token)
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _TOKEN_CACHE.get(key)
        if not entry:
            return None
        user_obj, exp_mono, _ = entry
        if now >= exp_mono:
            _TOKEN_CACHE.pop(key, None)
            return None
        return user_obj


def _store_cached_token_user(token: str, user_obj: Any) -> None:
    ttl = AUTH_TOKEN_CACHE_TTL_SECONDS
    if ttl <= 0 or not user_obj or not getattr(user_obj, "id", None):
        return

    # Nunca cachear más allá de la expiración real del JWT
    jwt_exp = _extract_unverified_exp(token)
    if jwt_exp is not None:
        remaining = jwt_exp - time.time()
        if remaining <= 1:
            return
        ttl = min(ttl, remaining)

    key = _hash_token(token)
    exp_mono = time.monotonic() + ttl
    uid = str(user_obj.id)
    with _CACHE_LOCK:
        if len(_TOKEN_CACHE) >= _MAX_TOKEN_CACHE:
            now = time.monotonic()
            expired = [k for k, (_, em, _) in _TOKEN_CACHE.items() if now >= em]
            for k in expired:
                _TOKEN_CACHE.pop(k, None)
            if len(_TOKEN_CACHE) >= _MAX_TOKEN_CACHE:
                # Evict oldest entry (insertion-ordered dict)
                _TOKEN_CACHE.pop(next(iter(_TOKEN_CACHE)), None)
        _TOKEN_CACHE[key] = (user_obj, exp_mono, uid)


def _verify_jwt_locally(token: str) -> Optional[Any]:
    """
    Verifica criptográficamente el JWT de Supabase localmente (sin viaje HTTP a Auth):
    - HS256: cuando `SUPABASE_JWT_SECRET` está configurado en el entorno.
    - ES256 / RS256: vía JWKS público de Supabase con caché de claves.
    Retorna `None` si no se puede verificar localmente (para caer al fallback remoto).
    Lanza `HTTPException(401)` de inmediato si el token está expirado o tiene firma inválida.
    """
    if jwt is None or token.count(".") != 2:
        return None

    try:
        header = jwt.get_unverified_header(token)
    except Exception:
        return None

    alg = str(header.get("alg") or "").upper()
    payload = None

    try:
        if alg == "HS256":
            if not SUPABASE_JWT_SECRET:
                return None
            payload = jwt.decode(
                token,
                SUPABASE_JWT_SECRET,
                algorithms=["HS256"],
                audience="authenticated",
                leeway=10,
            )
        elif alg in ("ES256", "RS256"):
            jwks_client = _get_jwks_client()
            if not jwks_client:
                return None
            signing_key = jwks_client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                audience="authenticated",
                leeway=10,
            )
        else:
            return None
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=401,
            detail="Token expirado. Por favor inicia sesión nuevamente.",
        )
    except jwt.InvalidTokenError as err:
        # Si falló por clave JWKS rotada o error de red en JWKS, permitir fallback seguro
        if alg in ("ES256", "RS256") and "unable to find a signing key" in str(err).lower():
            return None
        raise HTTPException(status_code=401, detail="Token inválido o malformado.")
    except Exception as err:
        # Error temporal consultando JWKS: caer al fallback remoto sin romper nada
        logger.debug(f"[AUTH] Fallback a validación remota tras aviso JWKS: {type(err).__name__}")
        return None

    sub = payload.get("sub") if isinstance(payload, dict) else None
    if not sub:
        return None

    return SimpleNamespace(
        id=str(sub),
        email=payload.get("email"),
        role=payload.get("role", "authenticated"),
        aud=payload.get("aud", "authenticated"),
        app_metadata=payload.get("app_metadata") or {},
        user_metadata=payload.get("user_metadata") or {},
    )


def _resolve_authenticated_user(token: str, use_anon_client: bool = False) -> Any:
    """
    Resuelve el usuario autenticado con triple nivel:
    1. Caché en memoria (TTL corto acotado por `exp`) -> ~0,05 ms.
    2. Verificación criptográfica local JWT (HS256/JWKS) -> ~0,3 ms.
    3. Fallback remoto `supabase.auth.get_user(token)` -> compatible 100% sin env extras.
    """
    cached = _get_cached_token_user(token)
    if cached is not None:
        return cached

    local_user = _verify_jwt_locally(token)
    if local_user is not None:
        _store_cached_token_user(token, local_user)
        return local_user

    client = supabase_anon if use_anon_client else supabase
    user_res = client.auth.get_user(token)
    if not user_res or not user_res.user:
        raise HTTPException(status_code=401, detail="Token inválido")

    _store_cached_token_user(token, user_res.user)
    return user_res.user


def _get_admin_profile_and_roles(user_id: str) -> tuple[dict, list[str]]:
    """
    Obtiene `(profile, user_roles)` con caché de TTL corto (30 s) e invalidación
    inmediata en cambios de rol o estado, evitando 2 consultas PostgREST en cada request admin.
    """
    uid = str(user_id)
    now = time.monotonic()
    if AUTH_ADMIN_CACHE_TTL_SECONDS > 0:
        with _CACHE_LOCK:
            entry = _ADMIN_CTX_CACHE.get(uid)
            if entry and now < entry[2]:
                return entry[0], entry[1]
            if entry:
                _ADMIN_CTX_CACHE.pop(uid, None)

    profile_res = (
        supabase.table("profiles")
        .select("rol, estado, es_admin_raiz")
        .eq("id", uid)
        .execute()
    )
    profile = profile_res.data[0] if profile_res.data else {}
    user_roles = get_user_role_names(uid)

    if AUTH_ADMIN_CACHE_TTL_SECONDS > 0:
        with _CACHE_LOCK:
            if len(_ADMIN_CTX_CACHE) >= _MAX_ADMIN_CACHE:
                _ADMIN_CTX_CACHE.pop(next(iter(_ADMIN_CTX_CACHE)), None)
            _ADMIN_CTX_CACHE[uid] = (profile, user_roles, now + AUTH_ADMIN_CACHE_TTL_SECONDS)

    return profile, user_roles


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
        user = _resolve_authenticated_user(token, use_anon_client=False)
        profile, user_roles = _get_admin_profile_and_roles(user.id)
        es_raiz = is_root_admin(user.id, profile)

        if not es_raiz and "SUPERADMIN" not in user_roles:
            raise HTTPException(status_code=403, detail="Requiere rol de SUPERADMIN")

        # Un SUPERADMIN no raíz suspendido por decisión administrativa legítima queda bloqueado
        if not es_raiz and profile.get("estado") in {"SUSPENDIDO", "RECHAZADO"}:
            raise HTTPException(status_code=403, detail=f"CUENTA_{profile.get('estado')}")

        return user
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        logger.error(f"[AUTH] Error verificando permisos SUPERADMIN: {str(e)}")
        raise HTTPException(status_code=401, detail="No autorizado")


def get_current_admin(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        user = _resolve_authenticated_user(token, use_anon_client=False)
        profile, user_roles = _get_admin_profile_and_roles(user.id)
        es_raiz = is_root_admin(user.id, profile)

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

        return user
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
        user = _resolve_authenticated_user(token, use_anon_client=False)
        profile, user_roles = _get_admin_profile_and_roles(user.id)
        es_raiz = is_root_admin(user.id, profile)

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

        return user
    except Exception:
        return None


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        return _resolve_authenticated_user(token, use_anon_client=True)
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
    Usa el mismo motor acelerado (caché + JWT local + fallback remoto).
    Retorna None si el token es inválido o expirado.
    """
    if not authorization or not authorization.startswith("Bearer "):
        return None
    jwt_token = authorization.split(" ", 1)[1].strip()
    if not jwt_token:
        return None
    try:
        user = _resolve_authenticated_user(jwt_token, use_anon_client=False)
        if user and getattr(user, "id", None):
            return str(user.id)
    except Exception as e:
        logger.warning(f"[AUTH] JWT inválido o expirado en Bearer: {e}")
    return None
