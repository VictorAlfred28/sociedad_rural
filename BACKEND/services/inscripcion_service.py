import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import BackgroundTasks, HTTPException, Request, UploadFile

from core.config import SUPABASE_URL
from core.database import supabase
from services.audit_service import registrar_auditoria
from services.image_optimizer import optimizar_imagen_para_storage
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


ROLES_BIENVENIDA_WHATSAPP = frozenset({"SOCIO", "COMERCIO", "EMPLEADO COMERCIAL", "EMPLEADO_COMERCIAL"})


def resolver_tipo_bienvenida(rol: Optional[str], es_empleado_comercial: bool = False) -> Optional[str]:
    """
    Determina si el perfil corresponde a uno de los 3 tipos habilitados para
    recibir WhatsApp de bienvenida: SOCIO, COMERCIO o EMPLEADO_COMERCIAL.
    Retorna None para otros roles (ADMIN, SUPERADMIN, INSTITUCION, etc.).
    """
    rol_norm = str(rol or "").strip().upper()
    if es_empleado_comercial or rol_norm in {"EMPLEADO COMERCIAL", "EMPLEADO_COMERCIAL"}:
        return "EMPLEADO_COMERCIAL"
    if rol_norm == "COMERCIO":
        return "COMERCIO"
    if rol_norm == "SOCIO":
        return "SOCIO"
    return None


def construir_mensaje_bienvenida_whatsapp(
    nombre: str,
    tipo_bienvenida: str,
    login_url: str,
) -> str:
    """Construye el mensaje institucional de bienvenida por WhatsApp según el rol aprobado."""
    nombre_limpio = (nombre or "").strip() or "Socio/a"

    if tipo_bienvenida == "COMERCIO":
        return (
            f"¡Hola {nombre_limpio}! 👋\n\n"
            f"🎉 *¡Bienvenido/a oficialmente como Comercio Adherido de la Sociedad Rural del Norte de Corrientes!*\n\n"
            f"Confirmamos que tu cuenta de comercio ya fue *aprobada*. A partir de ahora podés ingresar al portal y a la app para acceder a:\n"
            f"• Publicación y gestión de tus beneficios y ofertas para socios\n"
            f"• Escáner QR para validar socios activos\n"
            f"• Gestión de tus empleados comerciales adheridos\n"
            f"• Agenda de eventos, Alertas Oficiales COE y asistente SapucAI\n\n"
            f"📲 Ingresá desde aquí:\n"
            f"{login_url}\n\n"
            f"¡Gracias por sumarte! 🤝\n"
            f"_Sociedad Rural del Norte de Corrientes_"
        )

    if tipo_bienvenida == "EMPLEADO_COMERCIAL":
        return (
            f"¡Hola {nombre_limpio}! 👋\n\n"
            f"🎉 *¡Bienvenido/a oficialmente a la Sociedad Rural del Norte de Corrientes!*\n\n"
            f"Confirmamos que recibimos tu inscripción y tu cuenta de *empleado comercial* ya fue *aprobada*. A partir de ahora podés ingresar al portal y a la app para acceder a:\n"
            f"• Tu carnet digital y código QR de socio\n"
            f"• Beneficios y descuentos en comercios adheridos\n"
            f"• Agenda de eventos y Alertas Oficiales COE\n"
            f"• Asistente institucional SapucAI\n\n"
            f"📲 Ingresá desde aquí:\n"
            f"{login_url}\n\n"
            f"¡Gracias por sumarte! 🤝\n"
            f"_Sociedad Rural del Norte de Corrientes_"
        )

    # Default: SOCIO
    return (
        f"¡Hola {nombre_limpio}! 👋\n\n"
        f"🎉 *¡Bienvenido/a oficialmente a la Sociedad Rural del Norte de Corrientes!*\n\n"
        f"Confirmamos que recibimos tu inscripción y tu cuenta de socio ya fue *aprobada*. A partir de ahora podés ingresar al portal y a la app para acceder a:\n"
        f"• Tu carnet digital y código QR de socio\n"
        f"• Beneficios y descuentos en comercios adheridos\n"
        f"• Agenda de eventos y Alertas Oficiales COE\n"
        f"• Asistente institucional SapucAI\n\n"
        f"📲 Ingresá desde aquí:\n"
        f"{login_url}\n\n"
        f"¡Gracias por sumarte! 🤝\n"
        f"_Sociedad Rural del Norte de Corrientes_"
    )


def enviar_bienvenida_aprobacion_whatsapp(
    usuario_id: str,
    telefono: Optional[str],
    nombre: str,
    rol: Optional[str],
    es_empleado_comercial: bool = False,
) -> bool:
    """
    Envía el WhatsApp automático de bienvenida tras la aprobación inicial (PENDIENTE -> APROBADO).
    Best-effort: nunca lanza excepciones para no bloquear la aprobación administrativa.
    Deduplica usando auditoria_logs (accion='WHATSAPP_BIENVENIDA') para garantizar máximo 1 envío.
    """
    try:
        tipo_bienvenida = resolver_tipo_bienvenida(rol, es_empleado_comercial=es_empleado_comercial)
        if not tipo_bienvenida:
            return False

        telefono_limpio = str(telefono or "").strip()
        if not telefono_limpio:
            logger.info(f"[BIENVENIDA WA] Usuario {usuario_id} sin teléfono cargado; omitido.")
            return False

        # Anti-duplicado: verificar si ya se envió una bienvenida exitosa previamente
        try:
            prev = (
                supabase.table("auditoria_logs")
                .select("id, datos_nuevos")
                .eq("accion", "WHATSAPP_BIENVENIDA")
                .eq("registro_id", str(usuario_id))
                .execute()
            )
            ya_enviada = any(
                isinstance(row.get("datos_nuevos"), dict)
                and row["datos_nuevos"].get("estado_envio") == "enviado"
                for row in (prev.data or [])
            )
            if ya_enviada:
                logger.info(f"[BIENVENIDA WA] Bienvenida ya enviada previamente a {usuario_id}; omitido.")
                return False
        except Exception as dup_err:
            logger.warning(f"[BIENVENIDA WA] No se pudo verificar duplicado para {usuario_id}: {dup_err}")

        frontend_url = os.getenv("FRONTEND_URL", "https://sociedadruraldelnorte.agentech.ar").rstrip("/")
        login_url = f"{frontend_url}/login"
        mensaje = construir_mensaje_bienvenida_whatsapp(nombre, tipo_bienvenida, login_url)

        enviado_ok = bool(enviar_whatsapp(telefono_limpio, mensaje))
        estado_envio = "enviado" if enviado_ok else "fallido"

        try:
            supabase.table("auditoria_logs").insert({
                "usuario_id": str(usuario_id),
                "email_usuario": "sistema_bienvenida",
                "rol_usuario": "SYSTEM",
                "accion": "WHATSAPP_BIENVENIDA",
                "tabla_afectada": "profiles",
                "registro_id": str(usuario_id),
                "datos_anteriores": None,
                "datos_nuevos": {
                    "canal": "whatsapp",
                    "tipo_bienvenida": tipo_bienvenida,
                    "estado_envio": estado_envio,
                },
                "modulo": "Bienvenida",
            }).execute()
        except Exception as log_err:
            logger.warning(f"[BIENVENIDA WA] No se pudo registrar auditoría para {usuario_id}: {log_err}")

        return enviado_ok
    except Exception as e:
        logger.error(f"[BIENVENIDA WA] Error inesperado enviando bienvenida a {usuario_id}: {e}")
        return False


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

    opt_content, opt_ext, opt_mime = optimizar_imagen_para_storage(
        content,
        filename=filename_orig,
        content_type=file.content_type,
        max_dim=1600,
        quality=82,
    )
    storage_path = f"inscripciones/{user_id}/{uuid.uuid4().hex}.{opt_ext}"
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
            file=opt_content,
            file_options={"content-type": opt_mime or "application/octet-stream", "upsert": "true"},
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
