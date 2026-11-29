import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import BackgroundTasks, HTTPException, Request, UploadFile

from core.config import SUPABASE_URL
from core.database import supabase
from services.audit_service import registrar_auditoria
from services.push_service import notificar_admins_nuevo_registro
from services.whatsapp_service import enviar_whatsapp

logger = logging.getLogger(__name__)

DEFAULT_MONTO_INSCRIPCION = 5000.0

INSCRIPCION_BANK_INFO = {
    "titular": "Sociedad Rural del Norte de Corrientes",
    "cbu": "0940024530011053490013",
    "alias": "LAPIZ.FLAUTA.INCA",
    "banco": "Banco de Corrientes",
}

ALLOWED_RECEIPT_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "pdf"}
MAX_RECEIPT_BYTES = 10 * 1024 * 1024  # 10 MB


def obtener_monto_inscripcion() -> float:
    """Obtiene el monto vigente de inscripción única desde configuracion_cuotas (default $5000)."""
    try:
        res = (
            supabase.table("configuracion_cuotas")
            .select("monto")
            .eq("rol", "INSCRIPCION")
            .limit(1)
            .execute()
        )
        if res.data and res.data[0].get("monto") is not None:
            return float(res.data[0]["monto"])
    except Exception as e:
        logger.warning(f"[INSCRIPCION] No se pudo leer monto desde configuracion_cuotas, usando default: {e}")
    return DEFAULT_MONTO_INSCRIPCION


def obtener_info_inscripcion() -> Dict[str, Any]:
    """Retorna el monto vigente y los datos bancarios para abonar la inscripción inicial."""
    monto = obtener_monto_inscripcion()
    return {
        "monto": monto,
        "es_pago_unico": True,
        **INSCRIPCION_BANK_INFO,
    }


def enviar_aviso_inscripcion_whatsapp(telefono: Optional[str], nombre: str, tipo_cuenta: str = "socio"):
    """Envía un mensaje de WhatsApp automático tras el registro con las instrucciones del pago de inscripción."""
    if not telefono or not str(telefono).strip():
        return
    monto = obtener_monto_inscripcion()
    monto_fmt = f"{int(monto):,}".replace(",", ".")
    mensaje = (
        f"¡Hola {nombre}! 👋\n\n"
        f"Recibimos tu solicitud de registro como *{tipo_cuenta}* en la *Sociedad Rural del Norte de Corrientes*.\n\n"
        f"💳 *Paso importante antes de la aprobación:*\n"
        f"Para que el administrador apruebe tu alta y formes parte de nuestros socios, debés abonar la *inscripción por única vez de ${monto_fmt}*.\n\n"
        f"🏦 *Datos para transferencia:*\n"
        f"• Alias: *{INSCRIPCION_BANK_INFO['alias']}*\n"
        f"• CBU: `{INSCRIPCION_BANK_INFO['cbu']}`\n"
        f"• Titular: {INSCRIPCION_BANK_INFO['titular']}\n\n"
        f"Podés subir el comprobante desde la pantalla de confirmación de registro o enviarlo por este medio junto con tu DNI/CUIT. ¡Muchas gracias!"
    )
    enviar_whatsapp(str(telefono).strip(), mensaje)


async def subir_comprobante_inscripcion(
    user_id: str,
    email: str,
    file: UploadFile,
    request: Request,
    background_tasks: BackgroundTasks,
) -> Dict[str, Any]:
    """
    Permite a un usuario recién registrado (estado PENDIENTE) adjuntar el comprobante
    de pago de su inscripción inicial ($5.000 por única vez) validando coincidencia
    de user_id + email sin requerir sesión activa.
    """
    try:
        uuid.UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Identificador de usuario inválido.")

    email_norm = (email or "").strip().lower()
    if not email_norm:
        raise HTTPException(status_code=400, detail="El correo electrónico es obligatorio para validar la solicitud.")

    prof_res = (
        supabase.table("profiles")
        .select("id, email, nombre_apellido, rol, estado, municipio")
        .eq("id", user_id)
        .execute()
    )
    if not prof_res.data:
        raise HTTPException(status_code=404, detail="Solicitud de registro no encontrada.")

    perfil = prof_res.data[0]
    if (perfil.get("email") or "").strip().lower() != email_norm:
        raise HTTPException(status_code=403, detail="Los datos no coinciden con la solicitud de registro.")

    if perfil.get("estado") != "PENDIENTE":
        raise HTTPException(
            status_code=400,
            detail="Esta cuenta ya fue procesada por administración y no requiere subir comprobante de inscripción.",
        )

    filename_orig = file.filename or "comprobante.jpg"
    ext = filename_orig.rsplit(".", 1)[-1].lower() if "." in filename_orig else "jpg"
    if ext not in ALLOWED_RECEIPT_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Formato no permitido. Adjuntá una imagen (JPG, PNG, WEBP) o archivo PDF.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    if len(content) > MAX_RECEIPT_BYTES:
        raise HTTPException(status_code=400, detail="El comprobante supera el tamaño máximo permitido (10 MB).")

    storage_path = f"inscripciones/{user_id}/{uuid.uuid4().hex}.{ext}"
    try:
        try:
            supabase.storage.get_bucket("comprobantes")
        except Exception:
            try:
                supabase.storage.create_bucket("comprobantes", options={"public": True})
            except Exception as b_err:
                logger.warning(f"[INSCRIPCION] No se pudo crear bucket comprobantes: {b_err}")

        supabase.storage.from_("comprobantes").upload(
            path=storage_path,
            file=content,
            file_options={"content-type": file.content_type or "application/octet-stream", "upsert": "true"},
        )
    except Exception as st_err:
        logger.error(f"[INSCRIPCION] Error subiendo comprobante a Storage: {st_err}")
        raise HTTPException(status_code=500, detail="No se pudo almacenar el comprobante. Intentá nuevamente.")

    public_url = f"{SUPABASE_URL}/storage/v1/object/public/comprobantes/{storage_path}"
    now_iso = datetime.now(timezone.utc).isoformat()

    try:
        supabase.table("profiles").update(
            {
                "comprobante_inscripcion_url": public_url,
                "fecha_pago_inscripcion": now_iso,
            }
        ).eq("id", user_id).execute()
    except Exception as db_err:
        logger.error(f"[INSCRIPCION] Error guardando URL de comprobante en profiles: {db_err}")
        raise HTTPException(
            status_code=500,
            detail="Error al vincular el comprobante a tu solicitud. Verificá que la migración SQL de inscripción fue ejecutada.",
        )

    background_tasks.add_task(
        notificar_admins_nuevo_registro,
        f"{perfil.get('nombre_apellido', email_norm)} (Comprobante de inscripción adjunto)",
        str(perfil.get("rol") or "SOCIO"),
        perfil.get("municipio") or "",
    )

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=user_id,
        email_usuario=email_norm,
        rol_usuario=str(perfil.get("rol") or "SOCIO"),
        accion="UPLOAD_COMPROBANTE_INSCRIPCION",
        tabla="profiles",
        registro_id=user_id,
        datos_anteriores=None,
        datos_nuevos={"comprobante_inscripcion_url": public_url},
        modulo="Inscripción",
        request=request,
    )

    return {
        "status": "success",
        "message": "Comprobante de inscripción recibido correctamente. El administrador verificará tu pago para aprobar tu cuenta.",
        "comprobante_url": public_url,
    }
