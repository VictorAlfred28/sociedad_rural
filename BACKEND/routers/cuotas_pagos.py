import os
import logging
from datetime import datetime, timedelta, timezone, date
from typing import Optional
from uuid import uuid4
import pytz
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile, status

from core.config import BASE_DIR, SUPABASE_URL, TZ_ARGENTINA, ESTADOS_ACTIVOS
from core.database import supabase
from core.security import get_current_user, get_current_admin, require_titular
from services.audit_service import registrar_auditoria
from services.image_optimizer import optimizar_imagen_para_storage
from services.push_service import enviar_notificacion_push_inapp
from services.whatsapp_service import enviar_whatsapp
from schemas.pagos import PagoActionRequest, CuotaUpdate, CuotasUpdateRequest

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Cuotas y Pagos"])


# ─── SISTEMA DE COBRANZA DIGITAL ─────────────────────────────────────────────
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
import tempfile


@router.get("/api/mis-pagos")
def get_mis_pagos(current_user=Depends(require_titular)):
    """Retorna los pagos del socio titular. Bloqueado para integrantes FAMILIAR."""
    try:
        pagos = (
            supabase.table("pagos_cuotas")
            .select("*")
            .eq("socio_id", current_user.id)
            .order("fecha_vencimiento", desc=True)
            .execute()
        )
        return {"pagos": pagos.data}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        logger.error(f"[GET /api/mis-pagos] Error inesperado: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.post("/api/pagos/subir-comprobante")
async def subir_comprobante(
    mes: int = Form(...),
    anio: int = Form(...),
    file: UploadFile = File(...),
    current_user=Depends(require_titular),
):
    """Sube comprobante de pago. Bloqueado para integrantes FAMILIAR."""
    try:
        if not file.filename:
            raise HTTPException(
                status_code=400, detail="El archivo no puede estar vacío."
            )

        # Guardar en storage (usamos un bucket "recibos" o "comprobantes-pagos")
        bucket_name = "comprobantes-pagos"

        # Subir archivo (si es imagen se comprime a WebP nítido; si es PDF se conserva intacto)
        raw_bytes = await file.read()
        file_bytes, file_ext, content_type = optimizar_imagen_para_storage(
            raw_bytes,
            filename=file.filename,
            content_type=file.content_type,
            max_dim=1600,
            quality=82,
        )
        filename = f"{current_user.id}_{anio}_{mes}_{uuid4().hex[:6]}.{file_ext}"

        try:
            supabase.storage.create_bucket(bucket_name, public=True)
        except Exception:
            pass  # Si ya existe, ignoramos.

        supabase.storage.from_(bucket_name).upload(
            file=file_bytes,
            path=filename,
            file_options={"content-type": content_type},
        )
        url_publica = supabase.storage.from_(bucket_name).get_public_url(filename)

        fecha_vto = f"{anio}-{mes:02d}-10"

        monto_cuota = 0
        try:
            calculo = calcular_cuota_dinamica_internal(current_user.id)
            monto_cuota = calculo["monto_total"]
        except Exception:
            pass

        supabase.table("pagos_cuotas").upsert(
            {
                "socio_id": current_user.id,
                "monto": monto_cuota,
                "fecha_vencimiento": fecha_vto,
                "estado_pago": "PENDIENTE_VALIDACION",
                "comprobante_url": url_publica,
                "fecha_envio_comprobante": datetime.now().isoformat(),
            },
            on_conflict="socio_id,fecha_vencimiento",
        ).execute()

        return {"status": "success", "url": url_publica}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        logger.error(f"[POST /api/pagos/subir-comprobante] Error inesperado: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.get("/api/admin/pagos/pendientes")
def get_pagos_pendientes(current_admin=Depends(get_current_admin)):
    try:
        # Hacemos join con profiles
        res = (
            supabase.table("pagos_cuotas")
            .select("*, profiles!inner(nombre_apellido, dni)")
            .eq("estado_pago", "PENDIENTE_VALIDACION")
            .order("fecha_envio_comprobante")
            .execute()
        )
        return {"pendientes": res.data}
    except Exception as e:
        logger.error(f"[GET /api/admin/pagos/pendientes] Error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.post("/api/admin/pagos/aprobar")
def validar_pago(
    req: PagoActionRequest,
    background_tasks: BackgroundTasks,
    current_admin=Depends(get_current_admin),
):
    pago_id = req.pago_id
    try:
        # Obtener datos del pago
        pago_res = (
            supabase.table("pagos_cuotas")
            .select("*, profiles!inner(nombre_apellido, dni, telefono)")
            .eq("id", pago_id)
            .execute()
        )
        if not pago_res.data:
            raise HTTPException(status_code=404, detail="Pago no encontrado")

        pago = pago_res.data[0]
        socio_profile = pago["profiles"]

        # Actualizar estado a PAGADO
        supabase.table("pagos_cuotas").update(
            {
                "estado_pago": "PAGADO",
                "fecha_validacion": datetime.now().isoformat(),
                "admin_validador_id": current_admin.id,
            }
        ).eq("id", pago_id).execute()

        # Update del perfil a APROBADO y borrar mora:
        supabase.table("profiles").update({"estado": "APROBADO", "motivo": None}).eq(
            "id", pago["socio_id"]
        ).execute()

        # Generar Recibo PDF
        pdf_bucket = "recibos"
        try:
            supabase.storage.create_bucket(pdf_bucket, public=True)
        except Exception:
            pass

        filename = f"recibo_{pago_id}.pdf"
        filepath = os.path.join(tempfile.gettempdir(), filename)

        c = canvas.Canvas(filepath, pagesize=A4)
        c.setFont("Helvetica-Bold", 20)
        c.drawString(50, 750, "SOCIEDAD RURAL DEL NORTE DE CORRIENTES")
        c.setFont("Helvetica", 14)
        c.drawString(50, 720, "RECIBO OFICIAL DE CUOTA SOCIAL")

        # Probar incluir logo
        logo_path = os.path.join(BASE_DIR, "logo.jpg")
        if os.path.exists(logo_path):
            try:
                c.drawImage(logo_path, 400, 710, width=100, height=100)
            except Exception:
                pass

        c.setFont("Helvetica", 12)
        c.drawString(50, 680, f"Recibo N°: {pago_id[-8:].upper()}")
        c.drawString(
            50, 660, f"Fecha de Pago: {datetime.now(TZ_ARGENTINA).strftime('%d/%m/%Y')}"
        )
        c.drawString(50, 640, "-" * 80)

        c.setFont("Helvetica", 14)
        c.drawString(50, 600, f"Señor/a: {socio_profile['nombre_apellido']}")
        c.drawString(50, 580, f"DNI/CUIT: {socio_profile['dni']}")
        c.drawString(50, 560, f"Concepto: Cuota Social {pago['fecha_vencimiento'][:7]}")
        c.setFont("Helvetica-Bold", 14)
        c.drawString(50, 530, f"Importe Abonado: ${pago['monto']}")
        c.drawString(50, 510, "Firma digital SRNC: Aprobado por tesorería.")

        c.save()

        with open(filepath, "rb") as f:
            pdf_bytes = f.read()

        supabase.storage.from_(pdf_bucket).upload(
            file=pdf_bytes,
            path=filename,
            file_options={"content-type": "application/pdf"},
        )
        pdf_url = supabase.storage.from_(pdf_bucket).get_public_url(filename)

        # Enviar WhatsApp al socio
        if socio_profile.get("telefono"):
            mensaje_wa = (
                f"¡Hola {socio_profile['nombre_apellido']}! 👋\n"
                f"Queriamos confirmarte que hemos recibido y validado el pago de tu Cuota Social ({pago['fecha_vencimiento'][:7]}).\n\n"
                f"Podés descargar tu Recibo Oficial directamente aquí: {pdf_url}\n\n"
                "Muchas gracias por estar al día. Sociedad Rural Del Norte De Corrientes."
            )
            background_tasks.add_task(
                enviar_whatsapp, socio_profile["telefono"], mensaje_wa
            )

        return {"status": "success", "pdf_url": pdf_url}
    except Exception as e:
        logger.exception("[/api/admin/pagos/aprobar] Error al validar pago:")
        raise HTTPException(status_code=500, detail="Error al procesar el pago.")


@router.post("/api/admin/pagos/rechazar")
def rechazar_pago(req: PagoActionRequest, current_admin=Depends(get_current_admin)):
    pago_id = req.pago_id
    motivo = req.motivo or "Sin motivo especificado"
    try:
        supabase.table("pagos_cuotas").update({
            "estado_pago": "RECHAZADO",
            "motivo_rechazo": motivo,
        }).eq("id", pago_id).execute()
        return {"status": "success", "motivo": motivo}
    except Exception as e:
        logger.error(f"[POST /api/admin/pagos/rechazar] Error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# ─────────────────────────────────────────────────────────────────────────────
# GESTIÓN DINÁMICA DE CUOTAS
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/api/cuotas/valores")
def get_cuotas_valores():
    try:
        response = supabase.table("configuracion_cuotas").select("*").execute()
        return {"cuotas": response.data}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")

@router.put("/api/admin/cuotas/valores")
def update_cuotas_valores(req: CuotasUpdateRequest, current_admin=Depends(get_current_admin)):
    try:
        for cuota in req.cuotas:
            res = supabase.table("configuracion_cuotas").select("id").eq("rol", cuota.rol).execute()
            if res.data:
                supabase.table("configuracion_cuotas").update({
                    "monto": cuota.monto, 
                    "ultima_actualizacion": "now()"
                }).eq("rol", cuota.rol).execute()
            else:
                supabase.table("configuracion_cuotas").insert({
                    "rol": cuota.rol,
                    "monto": cuota.monto,
                    "ultima_actualizacion": "now()"
                }).execute()
        return {"status": "success"}
    except Exception as e:
        logger.error(f"[PUT /api/admin/cuotas/valores] Error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error interno del servidor")

def calcular_cuota_dinamica_internal(user_id: str):
    # fetch user profile — incluye registration_source para validar arancel profesional
    profile_res = supabase.table("profiles").select(
        "rol, es_estudiante, es_profesional, registration_source, "
        "es_empleado_comercial, activo_empleado, empleado_comercio_id, "
        "es_empleado_institucion, activo_empleado_institucion, empleado_institucion_id, tipo_vinculo"
    ).eq("id", user_id).execute()
    if not profile_res.data:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")
    profile = profile_res.data[0]

    # Recalcular SIEMPRE consultando la tabla profiles (los dependientes están en profiles con titular_id)
    fam_res = supabase.table("profiles").select("id", count="exact").eq("titular_id", user_id).execute()
    familiares_count = fam_res.count if fam_res.count is not None else 0
    
    membership_type = "FAMILIAR" if familiares_count > 0 else "INDIVIDUAL"

    # SEGURIDAD: El descuento profesional SOLO aplica si el alta fue desde panel admin.
    # Registros públicos (registration_source='public' o None) abonan como socio común.
    # Esto evita manipulación via DevTools o requests manuales.
    registration_source = profile.get("registration_source", "public")
    descuento_profesional_habilitado = (registration_source == "admin")

    # Traer valores base
    cuotas_res = supabase.table("configuracion_cuotas").select("*").execute()
    cuotas_map = {str(c["rol"]).upper(): float(c["monto"]) for c in cuotas_res.data}
    
    comercio_nombre = None
    institucion_nombre = None
    descuento_pct_aplicado = 0
    
    # Priority logic — EMPLEADO COMERCIAL / EMPLEADO INSTITUCION tienen máxima prioridad para evitar
    # que sean clasificados como GRUPO FAMILIAR si tienen dependientes a su cargo.
    is_legacy_empleado = (
        profile.get("rol") == "COMERCIO"
        and profile.get("tipo_vinculo") in ["Empleado", "Encargado"]
    )
    
    if (profile.get("es_empleado_comercial") and profile.get("activo_empleado", True)) or is_legacy_empleado:
        # EMPLEADO COMERCIAL: arancel fijo configurable desde panel admin.
        # SEGURIDAD: validamos el vínculo comercio en el backend, nunca confiamos en el frontend.
        # IMPORTANTE: el flag es_empleado_comercial es la fuente de verdad principal.
        # Si el vínculo comercio no está activo, se mantiene el arancel de EMPLEADO COMERCIAL
        # (NO se hace fallback a SOCIO, para no castigar al empleado por un problema de configuración).
        comercio_id = profile.get("empleado_comercio_id")
        if comercio_id:
            try:
                comercio_res = supabase.table("profiles").select("estado, nombre_apellido").eq("id", comercio_id).execute()
                if comercio_res.data and comercio_res.data[0].get("estado") == "APROBADO":
                    comercio_nombre = comercio_res.data[0].get("nombre_apellido")
            except Exception:
                pass
        rol_efectivo = "EMPLEADO COMERCIAL"
        tipo_plan = "Empleado Comercial"
    elif profile.get("es_empleado_institucion") and profile.get("activo_empleado_institucion", True):
        # EMPLEADO INSTITUCION: arancel fijo configurable desde panel admin (Gestión de Aranceles).
        institucion_id = profile.get("empleado_institucion_id")
        if institucion_id:
            try:
                inst_res = supabase.table("profiles").select("estado, nombre_apellido").eq("id", institucion_id).execute()
                if inst_res.data and inst_res.data[0].get("estado") == "APROBADO":
                    institucion_nombre = inst_res.data[0].get("nombre_apellido")
            except Exception:
                pass
        rol_efectivo = "EMPLEADO INSTITUCION"
        tipo_plan = "Empleado Institución"
    elif membership_type == "FAMILIAR":
        rol_efectivo = "GRUPO FAMILIAR"
        tipo_plan = "Grupo Familiar"
    elif profile.get("es_profesional") and descuento_profesional_habilitado:
        # Solo aplica precio profesional si fue dado de alta desde el panel admin
        rol_efectivo = "PROFESIONAL"
        tipo_plan = "Socio Profesional"
    elif profile.get("es_estudiante"):
        rol_efectivo = "ESTUDIANTE"
        tipo_plan = "Estudiante"
    else:
        rol_efectivo = str(profile.get("rol", "SOCIO")).upper()
        tipo_plan = "Individual"
        
    monto_base = cuotas_map.get(rol_efectivo, 0)
    
    # Defaults in case not in DB yet (o rol sin monto configurado)
    # REGLA: cada rol tiene su default propio. El fallback final es SOCIO SOLO para rol=SOCIO.
    # COMERCIO, INSTITUCION y cualquier otro rol sin monto configurado NO heredan la cuota de SOCIO.
    if monto_base == 0:
        if rol_efectivo == "GRUPO FAMILIAR":
            monto_base = 20000
        elif rol_efectivo == "PROFESIONAL":
            monto_base = 7000
        elif rol_efectivo == "EMPLEADO COMERCIAL":
            monto_base = 8000  # Default $8000 monto fijo (configurable por admin en Gestión Aranceles)
        elif rol_efectivo == "EMPLEADO INSTITUCION":
            monto_base = 8000  # Default $8000 monto fijo (configurable por admin en Gestión Aranceles)
        elif rol_efectivo == "ESTUDIANTE":
            monto_base = 5000
        elif rol_efectivo == "SOCIO":
            monto_base = cuotas_map.get("SOCIO", 10000)
        else:
            # COMERCIO, INSTITUCION u otro rol sin cuota propia: sin obligación de pago mensual
            monto_base = 0

    # Estado de cuota
    estado_cuota = "Al Día"
    try:
        pagos_res = supabase.table("pagos_cuotas").select("estado_pago").eq("socio_id", user_id).in_("estado_pago", ["PENDIENTE", "VENCIDO"]).execute()
        if pagos_res.data:
            if any(p["estado_pago"] == "VENCIDO" for p in pagos_res.data):
                estado_cuota = "Deuda Pendiente"
            else:
                estado_cuota = "Pago Pendiente"
    except Exception:
        pass
    
    monto_total = monto_base
    monto_base_usado = monto_base

    detalle_res = {
        "base": monto_base_usado,
        "familiares": familiares_count,
        "cantidad": familiares_count + 1 if membership_type == "FAMILIAR" else 1,
        "tipo_plan": tipo_plan
    }
    
    if rol_efectivo == "EMPLEADO COMERCIAL":
        detalle_res["comercio_nombre"] = comercio_nombre
        detalle_res["origen"] = "EMPLEADO_COMERCIAL"
    elif rol_efectivo == "EMPLEADO INSTITUCION":
        detalle_res["institucion_nombre"] = institucion_nombre
        detalle_res["origen"] = "EMPLEADO_INSTITUCION"

    return {
        "monto": monto_total,
        "monto_total": monto_total, # For backward compatibility
        "tipo": rol_efectivo,
        "estado_cuota": estado_cuota,
        "detalle": detalle_res
    }

@router.get("/api/cuota/calcular")
def calcular_cuota_dinamica(current_user=Depends(require_titular)):
    """Calcula la cuota del socio titular. Bloqueado para integrantes FAMILIAR."""
    try:
        return calcular_cuota_dinamica_internal(current_user.id)
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e


# =============================================================================
# GESTIÓN DE EMPLEADOS COMERCIALES — Mi Negocio
# =============================================================================
# Endpoints para que comercios adheridos vinculen/gestionen sus empleados.
# Todos requieren JWT de un perfil con rol=COMERCIO y estado=APROBADO.
# El backend valida SIEMPRE la identidad y el vínculo real.
# =============================================================================
