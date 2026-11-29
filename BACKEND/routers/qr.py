import os
import json
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import pytz
from fastapi import APIRouter, HTTPException, Request, status

from core.config import ENABLE_DYNAMIC_QR, ESTADOS_ACTIVOS, ESTADOS_BLOQUEANTES, MSG_TITULAR_RESTRINGIDO
from core.database import supabase
from core.rate_limit import limiter
from schemas.soporte import QRTokenValidarRequest

logger = logging.getLogger(__name__)
router = APIRouter(tags=["QR"])


# ── ENDPOINTS PARA QR DINÁMICO ────────────────────────────────────────────────


@router.post("/api/qr/generar")
def generar_qr(request: Request):
    """
    Genera un token QR dinámico con un tiempo de vida de 60 segundos.
    """
    if not ENABLE_DYNAMIC_QR:
        raise HTTPException(status_code=403, detail="Dynamic QR is disabled.")

    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token no proporcionado")

    token = auth_header.split(" ")[1]

    try:
        user_response = supabase.auth.get_user(token)
        if not user_response or not user_response.user:
            raise HTTPException(status_code=401, detail="Usuario no autenticado")
    except Exception:
        raise HTTPException(status_code=401, detail="Token inválido o expirado.")

    user_id = user_response.user.id
    new_token_str = str(uuid4())
    expires_at = (datetime.now(pytz.utc) + timedelta(seconds=60)).isoformat()

    try:
        supabase.table("qr_tokens").insert(
            {
                "user_id": user_id,
                "token": new_token_str,
                "expires_at": expires_at,
                "used": False,
            }
        ).execute()
    except Exception as e:
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )

    return {"token": new_token_str, "expires_at": expires_at}


@router.post("/api/qr/validar")
async def validar_qr_dinamico(request: Request):
    """
    Verifica un token QR dinámico escaneado por el Comercio.
    [LOGGING TEMPORAL DE AUDITORÍA AÑADIDO]
    """
    logger.info("--- INICIO AUDITORIA QR ---")
    
    # 1. Log headers y raw body
    headers = dict(request.headers)
    logger.info(f"[QR AUDIT] Headers recibidos: {headers}")
    
    try:
        raw_body = await request.body()
        logger.info(f"[QR AUDIT] Raw body recibido: {raw_body.decode('utf-8')}")
    except Exception as e:
        logger.error(f"[QR AUDIT] Error leyendo raw body: {e}")
        raise HTTPException(status_code=400, detail="No se pudo leer el body")
        
    # 2. Parse manual para auditar fallos
    try:
        json_data = await request.json()
        logger.info(f"[QR AUDIT] JSON parseado: {json_data}")
        token = json_data.get("token")
        
        # --- LOGS DEFENSIVOS INICIO ---
        print(f"[QR BACKEND] PAYLOAD RECIBIDO JSON: {json_data}")
        print(f"[QR BACKEND] TOKEN EXTRACTED: {token}")
        print(f"[QR BACKEND] LENGTH: {len(str(token)) if token else 0}")
        print(f"[QR BACKEND] REPR: {repr(token)}")
        if isinstance(token, str):
            print(f"[QR BACKEND] BYTES: {list(token.encode('utf-8'))}")
        # --- LOGS DEFENSIVOS FIN ---

        if not token:
            logger.error("[QR AUDIT] Falta el campo 'token' en el JSON")
            raise HTTPException(status_code=400, detail="Falta el token")
    except Exception as e:
        if isinstance(e, HTTPException): raise e
        logger.error(f"[QR AUDIT] Error parseando JSON: {e}")
        raise HTTPException(status_code=400, detail="JSON inválido")

    if not ENABLE_DYNAMIC_QR:
        raise HTTPException(status_code=403, detail="Dynamic QR is disabled.")

    try:
        # 3. Buscamos el token
        logger.info(f"[QR AUDIT] Buscando token en BD: {token}")
        result = (
            supabase.table("qr_tokens").select("*").eq("token", token).execute()
        )
        if not result.data:
            logger.warning("[QR AUDIT] Token NO encontrado en BD (retorna 404)")
            raise HTTPException(
                status_code=404, detail="El código QR es inválido o no existe."
            )

        qr_data = result.data[0]

        # 2. Verificamos si fue usado
        if qr_data.get("used"):
            raise HTTPException(
                status_code=400,
                detail="Este código QR ya fue utilizado. Pida al socio que genere uno nuevo.",
            )

        # 3. Verificamos expiración
        expires_at_str = qr_data.get("expires_at")
        expires_at_dt = datetime.fromisoformat(expires_at_str)
        if datetime.now(pytz.utc) > expires_at_dt:
            raise HTTPException(
                status_code=400,
                detail="Este código QR ha expirado. Pida al socio que genere uno nuevo.",
            )

        # 4. Marcamos como usado
        supabase.table("qr_tokens").update({"used": True}).eq(
            "id", qr_data["id"]
        ).execute()

        # 5. Pasamos a validar al socio
        socio_id = qr_data["user_id"]

        res = (
            supabase.table("profiles")
            .select(
                "id, nombre_apellido, dni, rol, estado, estado_financiero, municipio, numero_socio, titular_id, tipo_vinculo, perfiles_titulares:profiles!titular_id(nombre_apellido, estado)"
            )
            .eq("id", socio_id)
            .execute()
        )

        if not res.data:
            raise HTTPException(status_code=404, detail="Usuario no encontrado.")

        perfil = res.data[0]

        # Roles válidos para presentar pasaporte QR.
        # Se aceptan todos los tipos de socio registrados en el sistema.
        ROLES_VALIDOS_QR = {"SOCIO", "COMERCIO", "PROFESIONAL", "FAMILIAR", "ESTUDIANTE"}
        rol_perfil = str(perfil.get("rol") or "").strip().upper()
        
        if rol_perfil not in ROLES_VALIDOS_QR:
            logger.error(f"[QR AUDIT] Rol rechazado: '{rol_perfil}' no está en {ROLES_VALIDOS_QR}")
            raise HTTPException(
                status_code=400,
                detail=f"El código QR no pertenece a un Socio válido (Rol detectado: '{rol_perfil}').",
            )

        es_activo = perfil["estado"] == "APROBADO"
        mensaje = (
            "✅ Socio Activo. Apto para recibir beneficios."
            if es_activo
            else f"❌ Usuario inactivo o estado pendiente ({perfil['estado']})."
        )
        
        # FASE 6: Autoridad Parcial de estado_financiero en QR (controlada por Feature Flag)
        ENABLE_NEW_QR_BLOCKING = os.environ.get("ENABLE_NEW_QR_BLOCKING", "false").lower() == "true"
        
        if ENABLE_NEW_QR_BLOCKING and perfil.get("estado_financiero"):
            if perfil["estado_financiero"] == "EN_MORA":
                es_activo = False
                mensaje = "❌ Carnet Suspendido por Mora (>40 días)."
            elif perfil["estado_financiero"] == "VENCIDO":
                mensaje = "✅ Socio Activo (Periodo de gracia - Cuota Vencida)."
            elif perfil["estado_financiero"] == "ACTIVO" and perfil["estado"] == "APROBADO":
                es_activo = True
                mensaje = "✅ Socio Activo. Apto para recibir beneficios."

        titular = perfil.get("perfiles_titulares")
        if titular:
            titular_valido = titular.get("estado") == "APROBADO"
            if not titular_valido:
                es_activo = False
                mensaje = f"❌ El titular de este usuario ({titular.get('nombre_apellido')}) está en estado {titular.get('estado')}."

        return {"valido": es_activo, "mensaje": mensaje, "socio": perfil}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# ── ENDPOINT PARA VALIDAR CARNET DE SOCIO DESDE QR ────────────────────────────
@router.get("/api/valida-socio/{socio_id}")
@limiter.limit("60/minute")
def valida_socio(socio_id: str, request: Request):
    if ENABLE_DYNAMIC_QR:
        raise HTTPException(
            status_code=400,
            detail="Los códigos QR estáticos ya no están activos por seguridad. Por favor solicite al socio generar un nuevo QR Dinámico desde su app.",
        )
    """
    Recibe el ID del socio (codificado en el QR) y devuelve su estado de validación.
    Los Comercios llamarán a este endpoint cuando escaneen el Carnet del Socio.
    """
    try:
        # Buscamos al perfil y opcionalmente a su titular
        result = (
            supabase.table("profiles")
            .select(
                "id, nombre_apellido, dni, rol, estado, municipio, titular_id, tipo_vinculo, perfiles_titulares:profiles!titular_id(nombre_apellido, estado)"
            )
            .eq("id", socio_id)
            .execute()
        )

        if not result.data:
            raise HTTPException(
                status_code=404,
                detail="El código QR no pertenece a un usuario registrado válido.",
            )

        perfil = result.data[0]

        # Titular o empleado?
        if perfil["rol"] not in ["SOCIO", "COMERCIO"]:
            raise HTTPException(
                status_code=400,
                detail="El código QR no pertenece a un Socio o Comercio válido.",
            )

        es_activo = perfil["estado"] == "APROBADO"
        mensaje = (
            "✅ Socio Activo. Apto para recibir beneficios."
            if es_activo
            else f"❌ Usuario inactivo o estado pendiente ({perfil['estado']})."
        )

        titular = perfil.get("perfiles_titulares")
        if titular:
            titular_valido = titular.get("estado") == "APROBADO"
            if not titular_valido:
                es_activo = False
                mensaje = f"❌ El titular de este usuario ({titular.get('nombre_apellido')}) está en estado {titular.get('estado')}."
            else:
                vinculo = perfil.get("tipo_vinculo", "Adherente").capitalize()
                mensaje = (
                    f"✅ {vinculo} Activo. Titular: {titular.get('nombre_apellido')}."
                )

        return {
            "valido": es_activo,
            "socio": {
                "id": perfil["id"],
                "nombre_apellido": perfil["nombre_apellido"],
                "dni": perfil["dni"],
                "estado": perfil["estado"],
                "municipio": perfil["municipio"],
                "rol": perfil["rol"],
                "tipo_vinculo": perfil.get("tipo_vinculo"),
                "titular_id": perfil.get("titular_id"),
            },
            "mensaje": mensaje,
        }

    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail="Error interno del servidor")
