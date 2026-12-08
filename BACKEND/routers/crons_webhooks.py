import os
import secrets
import logging
from datetime import datetime, timedelta, timezone, date
from typing import Optional
import pytz
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status

from core.config import TZ_ARGENTINA, ESTADOS_ACTIVOS, EMAILS_EXCLUIDOS_MORA
from core.database import supabase
from core.security import (
    get_current_admin,
    get_current_admin_optional,
    get_current_superadmin,
    is_exempt_from_billing_restrictions,
)
from services.cron_manager import acquire_cron_lock, release_cron_lock
from services.push_service import enviar_notificacion_push_inapp
from services.whatsapp_service import enviar_whatsapp
from services.reminder_service import (
    business_days_between,
    REMINDER_EXCLUIR_ESTADOS,
    _detectar_socios_sin_pago,
    _construir_mensaje_whatsapp,
    _procesar_recordatorio_socio,
    _registrar_log_reminder,
)
from routers.cuotas_pagos import calcular_cuota_dinamica_internal
from schemas.pagos import TestWhatsAppRequest

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Crons y Webhooks"])


@router.post("/api/cron/limpiar-notificaciones")
def cron_limpiar_notificaciones(request: Request):
    """
    Cron:
    - Archiva solicitudes resueltas > 30 días
    - Borrado lógico (oculta) solicitudes archivadas > 90 días
    """
    header_secret = request.headers.get("X-API-Secret")
    if header_secret != os.getenv("API_SECRET_TOKEN"):
        if request.headers.get("X-Cron-Secret") != os.getenv("CRON_SECRET"):
            raise HTTPException(status_code=401, detail="No autorizado")

    try:
        now = datetime.now()
        thirty_days_ago = (now - timedelta(days=30)).isoformat()
        ninety_days_ago = (now - timedelta(days=90)).isoformat()
        
        # 1. Archivar RESUELTOS > 30 días
        resueltos = supabase.table("notificaciones").select("id").eq("estado", "RESUELTO").lt("resolved_at", thirty_days_ago).execute()
        if resueltos.data:
            ids_to_archive = [n["id"] for n in resueltos.data]
            for id_notif in ids_to_archive:
                supabase.table("notificaciones").update({
                    "estado": "ARCHIVADO",
                    "archivado_at": now.isoformat()
                }).eq("id", id_notif).execute()
        
        # 2. Borrado lógico ARCHIVADOS > 90 días
        archivados = supabase.table("notificaciones").select("id").eq("estado", "ARCHIVADO").lt("archivado_at", ninety_days_ago).execute()
        if archivados.data:
            ids_to_delete = [n["id"] for n in archivados.data]
            for id_notif in ids_to_delete:
                supabase.table("notificaciones").update({
                    "deleted_at": now.isoformat(),
                    "deleted_by": None # Sistema
                }).eq("id", id_notif).execute()

        # 3. Limpieza automática de registros antiguos del módulo COE (30d sync logs / 90d notif logs / 90d alertas)
        coe_cleanup = None
        try:
            from services.coe_service import limpiar_datos_antiguos_coe

            coe_cleanup = limpiar_datos_antiguos_coe()
        except Exception as coe_err:
            logger.error(f"Error en limpieza automática COE dentro del cron diario: {coe_err}")

        return {
            "message": "Limpieza de notificaciones y COE ejecutada correctamente",
            "archivados": len(resueltos.data or []),
            "borrados": len(archivados.data or []),
            "coe_cleanup": coe_cleanup,
        }
    except Exception as e:
        logger.error(f"Error en cron_limpiar_notificaciones: {e}")
        raise HTTPException(status_code=500, detail="Error ejecutando limpieza")


# 12.5 AUTOMACIÓN: Detección de Mora (Cron)
@router.post("/api/cron/detectar-mora")
def detectar_mora(
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin_optional),
):
    """
    Motor de detección de mora.
    Ejecución automática compatible con Cron o manual por Admin.
    Requiere: token de admin válido O header X-API-Secret con el API_SECRET_TOKEN.
    """
    # Seguridad: requiere admin autenticado O API secret token válido
    api_token = request.headers.get("X-API-Secret")
    if not admin_user and api_token != os.getenv("API_SECRET_TOKEN"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Acceso no autorizado. Se requiere autenticación de admin o API secret válido."
        )

    hoy = datetime.now(TZ_ARGENTINA)

    # Si NO es admin, validar que sea después del día 10 (regla automática)
    if not admin_user and hoy.day < 10:
        return {"message": "Aún no es fecha de mora automática (esperar al día 11)"}
    cron_id = None
    if not admin_user:
        cron_id = acquire_cron_lock(supabase, "detectar_mora", "make.com")
        if not cron_id:
            return {"message": "Ejecución omitida. Ya se procesó hoy o hay un proceso en curso."}

    try:
        # 1. Buscar socios que NO tengan pago para el mes actual
        mes_actual = hoy.month
        anio_actual = hoy.year
        fecha_venci = f"{anio_actual}-{mes_actual:02d}-10"

        # Obtenemos todos los miembros aprobados/restringidos:
        # SOCIOs, COMERCIOs y EMPLEADOS COMERCIALES activos.
        query = (
            supabase.table("profiles")
            .select(
                "id, nombre_apellido, telefono, rol, email, "
                "es_empleado_comercial, activo_empleado, es_admin_raiz, numero_socio"
            )
            .in_("estado", list(ESTADOS_ACTIVOS))
        )

        socios_res = query.execute()
        todos = socios_res.data or []

        # Excluir siempre Administrador Raíz y cuentas administrativas exentas (auto o manual)
        todos = [
            s for s in todos
            if not is_exempt_from_billing_restrictions(s.get("id"), profile=s)
        ]

        if not admin_user:
            # Incluir SOCIOs y EMPLEADOS COMERCIALES activos.
            # Excluir COMERCIOs puros (no pagan cuota mensual propia).
            todos = [
                s for s in todos
                if s.get("rol") == "SOCIO"
                or (s.get("es_empleado_comercial") and s.get("activo_empleado", True))
            ]

        socios = [
            s for s in todos
            if str(s.get("email") or "").strip().lower() not in EMAILS_EXCLUIDOS_MORA
        ]

        # Definir rango del mes para la consulta de pagos (Ajuste 1)
        fecha_inicio_mes = f"{anio_actual}-{mes_actual:02d}-01"
        next_month = mes_actual + 1 if mes_actual < 12 else 1
        next_year = anio_actual if mes_actual < 12 else anio_actual + 1
        fecha_fin_mes = f"{next_year}-{next_month:02d}-01"

        # 1. Traer TODOS los pagos del mes en una sola query optimizada
        pagos_res = (
            supabase.table("pagos_cuotas")
            .select("socio_id")
            .gte("fecha_vencimiento", fecha_inicio_mes)
            .lt("fecha_vencimiento", fecha_fin_mes)
            .in_("estado_pago", ["PAGADO", "PENDIENTE_VALIDACION"])
            .execute()
        )

        # 2. Usar un Set en memoria (O(1) lookup) para socios al día
        socios_al_dia = {pago["socio_id"] for pago in pagos_res.data}

        # 3. Filtrar morosos
        morosos = [socio for socio in socios if socio["id"] not in socios_al_dia]
        detectados = len(morosos)

        if detectados > 0:
            # 4. Operaciones BULK divididas en chunks
            chunk_size = 100
            for i in range(0, detectados, chunk_size):
                chunk = morosos[i : i + chunk_size]
                chunk_ids = [m["id"] for m in chunk]

                try:
                    # A. Marcar como RESTRINGIDO en bloque
                    supabase.table("profiles").update(
                        {
                            "estado": "RESTRINGIDO",
                            "motivo": f"Mora automática cuota {mes_actual}/{anio_actual}",
                        }
                    ).in_("id", chunk_ids).execute()

                    # B. Upsert Deudas (Bulk). UNIQUE(socio_id, fecha_vencimiento) confirmado en DB (Ajuste 2)
                    deudas_bulk = []
                    for m in chunk:
                        socio_id = m["id"]
                        monto_cuota = 5000
                        try:
                            calculo = calcular_cuota_dinamica_internal(socio_id)
                            monto_cuota = calculo.get("monto_total", 5000)
                            logger.info(f"[MORA] Socio {socio_id} ({m.get('nombre_apellido', 'Sin Nombre')}) -> cuota dinámica calculada: ${monto_cuota}")
                        except Exception as e:
                            logger.error(
                                f"[MORA][CRITICAL_FALLBACK] ⚠️ Error calculando cuota para socio_id={socio_id} ({m.get('nombre_apellido', 'Sin Nombre')}). "
                                f"Aplicando fallback TEMPORAL de 5000 para evitar interrupción del cron masivo. Error: {str(e)}", 
                                exc_info=True
                            )
                            
                        deudas_bulk.append({
                            "socio_id": socio_id,
                            "monto": monto_cuota,
                            "fecha_vencimiento": fecha_venci,
                            "estado_pago": "PENDIENTE",
                        })

                    supabase.table("pagos_cuotas").upsert(
                        deudas_bulk, on_conflict="socio_id,fecha_vencimiento"
                    ).execute()

                    # C. Insertar Activity Logs en bloque
                    logs_bulk = [
                        {
                            "socio_id": m["id"],
                            "tipo_evento": "MORA_DETECTADA",
                            "descripcion": f"Detección automática de mora para cuota {mes_actual}/{anio_actual}",
                            "usuario_id": None,
                        } for m in chunk
                    ]
                    supabase.table("activity_log").insert(logs_bulk).execute()
                except Exception as e:
                    # Ajuste 3: Try/Catch por chunk para trazabilidad
                    logger.error(f"[DETECTAR MORA] Error procesando chunk de morosos (índices {i} a {i+chunk_size}): {str(e)}")
                    continue

            # 5. Notificaciones WhatsApp + Push/In-App (con anti-duplicado mensual compartido con notificar_mora)
            mes_actual_str = f"{anio_actual}-{mes_actual:02d}"
            for socio in morosos:
                socio_id = socio["id"]
                telefono = socio.get("telefono")

                # 5A. WhatsApp (evitar duplicado mensual entre detectar_mora y notificar_mora)
                if telefono:
                    try:
                        ya_wa = (
                            supabase.table("notificaciones")
                            .select("id")
                            .eq("usuario_id", socio_id)
                            .eq("tipo", "whatsapp_mora")
                            .like("metadata->>mes", mes_actual_str)
                            .limit(1)
                            .execute()
                        )
                        if not (ya_wa.data and len(ya_wa.data) > 0):
                            mensaje_wa = (
                                f"Hola {socio['nombre_apellido']}! 👋\n"
                                f"Detectamos un atraso en el pago de tu cuota de *Sociedad Rural Del Norte De Corrientes* ({mes_actual:02d}/{anio_actual}).\n\n"
                                "¿Deseás regularizar tu situación? Respondé *SÍ*, *ACEPTO* o *PAGAR* para enviarte el detalle de tu deuda y el link de pago."
                            )
                            if enviar_whatsapp(telefono, mensaje_wa):
                                supabase.table("notificaciones").insert({
                                    "usuario_id": socio_id,
                                    "tipo": "whatsapp_mora",
                                    "mensaje": mensaje_wa,
                                    "estado_envio": "enviado",
                                    "titulo": "Notificación Mora WhatsApp",
                                    "link_url": "/cuotas",
                                    "leido": False,
                                    "fecha": datetime.now(TZ_ARGENTINA).isoformat(),
                                    "metadata": {
                                        "mes": mes_actual_str,
                                        "origen": "detectar_mora",
                                        "telefono": telefono,
                                    },
                                }).execute()
                    except Exception as wa_err:
                        logger.error(f"[DETECTAR MORA] Error enviando/registrando WhatsApp para {socio_id}: {wa_err}")

                # 5B. Push + In-App (1 vez por mes)
                try:
                    ya_push = (
                        supabase.table("notificaciones")
                        .select("id")
                        .eq("usuario_id", socio_id)
                        .eq("tipo", "mora_mensual")
                        .gte("fecha", fecha_inicio_mes)
                        .limit(1)
                        .execute()
                    )
                    if not (ya_push.data and len(ya_push.data) > 0):
                        enviar_notificacion_push_inapp(
                            usuario_id=socio_id,
                            titulo="💰 Aviso de cuota pendiente",
                            mensaje=(
                                f"Tu cuota de {mes_actual:02d}/{anio_actual} figura vencida desde el día 10. "
                                "Regularizala desde la app para mantener tus beneficios activos."
                            ),
                            link_url="/cuotas",
                            tipo="mora_mensual",
                        )
                except Exception as push_err:
                    logger.error(f"[DETECTAR MORA] Error enviando Push/In-App para {socio_id}: {push_err}")

        if cron_id:
            release_cron_lock(supabase, cron_id, "SUCCESS")

        return {
            "message": f"Proceso completado. Socios detectados en mora: {detectados}"
        }

    except Exception as e:
        if cron_id:
            release_cron_lock(supabase, cron_id, "FAILED", str(e))
        logger.error(f"Error en detectar_mora: {str(e)}")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# 12.5b TEST: Endpoint de prueba directa WhatsApp (Solo Admin)
@router.post("/api/admin/test-whatsapp")
def test_whatsapp_directo(
    req: TestWhatsAppRequest, admin_user=Depends(get_current_admin)
):
    """
    Envía un mensaje de WhatsApp de prueba directa a un número específico.
    Permite verificar la conectividad con Evolution API independientemente del motor de mora.
    """
    try:
        mensaje = req.mensaje or (
            "🔔 *PRUEBA - SOCIEDAD RURAL DEL NORTE DE CORRIENTES*\n\n"
            "Este es un mensaje de prueba del sistema automático de notificaciones. "
            "Si recibiste este mensaje, la integración con WhatsApp está funcionando correctamente.\n\n"
            "_Sociedad Rural Del Norte De Corrientes_"
        )
        enviar_whatsapp(req.numero, mensaje)
        return {
            "message": f"Mensaje enviado al número {req.numero}. Verificá el celular."
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# ─────────────────────────────────────────────────────────────────────────────
# 14. WEBHOOK WHATSAPP (Chatbot de Consulta Automática)
@router.post("/api/whatsapp/webhook")
async def whatsapp_webhook(request: Request, background_tasks: BackgroundTasks):
    """
    Recibe eventos de Evolution API para responder consultas de socios de forma automática.
    """
    try:
        # LOG DE DEBUG SEGURO: trazabilidad sin exponer secrets ni tokens
        try:
            client_ip = request.client.host if request.client else "unknown"
            supabase.table("webhook_logs").insert({
                "endpoint": "/api/whatsapp/webhook",
                "source": "evolution_api",
                "status": "received",
                "payload_resumen": {"ip": client_ip}
            }).execute()
        except Exception as log_err:
            logger.error(f"[WEBHOOK] Error guardando log seguro: {log_err}")

        # 1. Validar Token de Seguridad obligatoriamente
        secret_header = request.headers.get("webhook-secret")
        env_secret = os.getenv("WEBHOOK_SECRET_TOKEN")

        if not env_secret:
            logger.critical("[WEBHOOK WA] WEBHOOK_SECRET_TOKEN no configurado en entorno.")
            raise HTTPException(status_code=503, detail="Webhook not configured")

        # Log inicial para debug
        logger.info("[WEBHOOK] Recibida petición WhatsApp.")

        if secret_header != env_secret:
            logger.warning("[WEBHOOK] Webhook secret mismatch. Acceso denegado.")
            raise HTTPException(status_code=401, detail="Webhook secret inválido")

        data = await request.json()
        event = data.get("event")

        # Solo procesamos la creación de nuevos mensajes
        if event != "messages.upsert":
            return {"status": "event-ignored"}

        message_data = data.get("data", {})
        key = message_data.get("key", {})

        if key.get("fromMe"):
            logger.info(
                "[WEBHOOK] Mensaje ignorado porque es 'fromMe' (del propio bot)."
            )
            return {"status": "self-message-ignored"}

        remote_jid = key.get("remoteJid", "")
        if not remote_jid.endswith("@s.whatsapp.net"):
            return {"status": "group-ignored"}

        numero_sender = remote_jid.split("@")[0]  # ej: 5493794330172

        # Extraer texto del mensaje (soporta texto simple y mensajes con respuesta)
        msg_obj = message_data.get("message", {})
        msg_text = ""
        if "conversation" in msg_obj:
            msg_text = msg_obj["conversation"]
        elif "extendedTextMessage" in msg_obj:
            msg_text = msg_obj["extendedTextMessage"].get("text", "")

        msg_text_upper = msg_text.strip().upper()
        logger.info(f"[WEBHOOK] De: {numero_sender} | Msg: {msg_text_upper}")

        # Palabras clave que activan el bot (petición de estado)
        keywords_estado = [
            "DEUDA",
            "ESTADO",
            "PAGOS",
            "VENCIMIENTO",
            "CUOTAS",
            "SALDO",
            "VENCIMIENTOS",
        ]

        # Palabras clave afirmativas (respuestas a la notificación de mora)
        keywords_afirmacion = [
            "SI",
            "SÍ",
            "ACEPTO",
            "PAGAR",
            "QUIERO PAGAR",
            "DALE",
            "OK",
            "OKAY",
            "PAGO",
        ]

        match_estado = any(kw in msg_text_upper for kw in keywords_estado)
        match_afirmacion = any(kw in msg_text_upper for kw in keywords_afirmacion)

        logger.info(
            f"[WEBHOOK] Match Estado: {match_estado} | Match Afirmación: {match_afirmacion}"
        )

        if match_estado or match_afirmacion:
            # Identificar al socio por los últimos 10 dígitos (formato Argentina)
            diez_digitos = "".join(filter(str.isdigit, numero_sender))[-10:]
            logger.info(f"[WEBHOOK] Buscando socio con últimos 10 dígitos: {diez_digitos}")

            res_user = (
                supabase.table("profiles")
                .select("id, nombre_apellido, estado")
                .ilike("telefono", f"%{diez_digitos}%")
                .execute()
            )

            if not res_user.data:
                logger.info(f"[WEBHOOK] Socio no encontrado para el número: {diez_digitos}")
                return {"status": "user-not-found"}

            socio = res_user.data[0]
            logger.info(
                f"[WEBHOOK] Socio encontrado: {socio['nombre_apellido']} (ID: {socio['id']})"
            )

            # Buscar cuotas impagas (PENDIENTE o VENCIDO)
            res_pagos = (
                supabase.table("pagos_cuotas")
                .select("monto, fecha_vencimiento")
                .eq("socio_id", socio["id"])
                .in_("estado_pago", ["PENDIENTE", "VENCIDO"])
                .order("fecha_vencimiento")
                .execute()
            )

            if not res_pagos.data:
                logger.info(f"[WEBHOOK] El socio {socio['nombre_apellido']} no tiene deudas.")
                msg_ok = f"¡Hola {socio['nombre_apellido']}! 👋 No registramos cuotas pendientes a tu nombre. Tu cuenta está al día. ¡Muchas gracias!"
                background_tasks.add_task(enviar_whatsapp, numero_sender, msg_ok)
            else:
                total = sum(float(p["monto"]) for p in res_pagos.data)
                logger.info(
                    f"[WEBHOOK] Deuda total calculada para {socio['nombre_apellido']}: ${total}"
                )
                detalle = ""
                for p in res_pagos.data:
                    # Formatear fecha YYYY-MM-DD a MM/YYYY
                    fv = p["fecha_vencimiento"].split("-")
                    detalle += f"• Cuota {fv[1]}/{fv[0]}: ${float(p['monto']):,.0f}\n"

                msg_deuda = (
                    f"Hola {socio['nombre_apellido']}! 👋\n\n"
                    f"Tu estado de cuenta actual registra:\n\n"
                    f"{detalle}\n"
                    f"*Total adeudado: ${total:,.0f}*\n\n"
                    "Podés abonar y subir tu comprobante de transferencia siguiendo este link:\n"
                    "https://sociedadruraldelnorte.agentech.ar/cuotas\n\n"
                    "_Muchas gracias! Sociedad Rural Del Norte De Corrientes._"
                )
                background_tasks.add_task(enviar_whatsapp, numero_sender, msg_deuda)

        return {"status": "success"}
    except Exception as e:
        logger.exception("[WEBHOOK WA] Error procesando webhook WhatsApp:")
        return {"status": "error"}


# ─────────────────────────────────────────────────────────────────────────────


@router.get("/api/v1/cron/verificar-bloqueos")
def cron_verificar_bloqueos(request: Request):
    """
    Se ejecuta diario. Verifica vencimientos y bloquea ('SUSPENDIDO') 
    si pasaron 10 días hábiles de mora.
    """
    cron_secret_header = request.headers.get("X-Cron-Secret")
    cron_secret_env = os.getenv("CRON_SECRET")

    if not cron_secret_env:
        logger.critical("[CRON] CRON_SECRET no configurado. Endpoint /api/v1/cron/verificar-bloqueos bloqueado.")
        raise HTTPException(status_code=503, detail="Cron not configured")

    if not cron_secret_header or not secrets.compare_digest(cron_secret_header, cron_secret_env):
        client_ip = request.client.host if request.client else "unknown"
        logger.warning(f"[CRON] Acceso no autorizado desde {client_ip} a /api/v1/cron/verificar-bloqueos")
        raise HTTPException(status_code=401, detail="Unauthorized")

    cron_id = acquire_cron_lock(supabase, "verificar_bloqueos", "make.com")
    if not cron_id:
        return {"status": "skipped", "reason": "Already processed today or running"}

    try:
        hoy = datetime.now(TZ_ARGENTINA).date()
        
        # Consultamos cuotas en mora (PENDIENTE o VENCIDO)
        cuotas_res = supabase.table("pagos_cuotas").select("id, socio_id, fecha_vencimiento, estado_pago").in_("estado_pago", ["PENDIENTE", "VENCIDO"]).execute()
        cuotas = cuotas_res.data or []
        
        marcados = 0
        bloqueos = 0
        
        for cuota in cuotas:
            v_str = cuota.get("fecha_vencimiento")
            if not v_str:
                continue
                
            try:
                vencimiento = datetime.strptime(v_str, "%Y-%m-%d").date()
            except ValueError:
                continue
                
            estado_actual = cuota.get("estado_pago", "").upper()
            
            # 1. Marcar como vencido si ya pasó la fecha de vencimiento
            if hoy > vencimiento and estado_actual != "VENCIDO":
                supabase.table("pagos_cuotas").update({"estado_pago": "VENCIDO"}).eq("id", cuota["id"]).execute()
                estado_actual = "VENCIDO"
                marcados += 1
                
            # 2. Control de Bloqueo Automático (10 días hábiles)
            if estado_actual == "VENCIDO":
                dias_habiles = business_days_between(vencimiento, hoy)
                if dias_habiles >= 10:
                    socio_id = cuota["socio_id"]
                    
                    perfil_res = (
                        supabase.table("profiles")
                        .select("id, estado, email, rol, es_admin_raiz, numero_socio")
                        .eq("id", socio_id)
                        .execute()
                    )
                    if perfil_res.data:
                        perfil = perfil_res.data[0]
                        if is_exempt_from_billing_restrictions(socio_id, profile=perfil):
                            continue  # Excluido: Administrador Raíz, admin exento o EMAILS_EXCLUIDOS_MORA
                        # Si no está suspendido ya, lo suspendemos
                        if perfil.get("estado") != "SUSPENDIDO":
                            supabase.table("profiles").update({
                                "estado": "SUSPENDIDO",
                                "motivo": f"Suspendido por mora de {dias_habiles} días hábiles (cuota {v_str})"
                            }).eq("id", socio_id).execute()
                            
                            # Loguear en auditoría
                            supabase.table("auditoria_logs").insert({
                                "usuario_id": socio_id,
                                "email_usuario": "sistema_cron",
                                "rol_usuario": "SYSTEM",
                                "accion": "bloqueo_por_mora",
                                "tabla_afectada": "profiles",
                                "registro_id": str(socio_id),
                                "datos_anteriores": {"estado": perfil.get("estado")},
                                "datos_nuevos": {"estado": "SUSPENDIDO", "motivo": "Mora >= 10 días hábiles"}
                            }).execute()
                            
                            bloqueos += 1
                            
        release_cron_lock(supabase, cron_id, "SUCCESS")
        return {"status": "success", "cuotas_vencidas_marcadas": marcados, "socios_suspendidos": bloqueos}
    except Exception as e:
        release_cron_lock(supabase, cron_id, "FAILED", str(e))
        logger.error(f"[CRON] Error verificar_bloqueos: {str(e)}")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.get("/api/v1/cron/notificar-mora")
def cron_notificar_mora(request: Request):
    """
    Se ejecuta el día 11 de cada mes.
    Notifica vía WhatsApp a los que tienen cuota vencida.
    Previene duplicados en el mismo mes usando la tabla 'notificaciones'.
    """
    cron_secret_header = request.headers.get("X-Cron-Secret")
    cron_secret_env = os.getenv("CRON_SECRET")

    if not cron_secret_env:
        logger.critical("[CRON] CRON_SECRET no configurado. Endpoint /api/v1/cron/notificar-mora bloqueado.")
        raise HTTPException(status_code=503, detail="Cron not configured")

    if not cron_secret_header or not secrets.compare_digest(cron_secret_header, cron_secret_env):
        client_ip = request.client.host if request.client else "unknown"
        logger.warning(f"[CRON] Acceso no autorizado desde {client_ip} a /api/v1/cron/notificar-mora")
        raise HTTPException(status_code=401, detail="Unauthorized")

    cron_id = acquire_cron_lock(supabase, "notificar_mora", "make.com")
    if not cron_id:
        return {"status": "skipped", "reason": "Already processed today or running"}

    try:
        hoy = datetime.now(TZ_ARGENTINA).date()
        mes_actual_str = f"{hoy.year}-{hoy.month:02d}"
        
        cuotas_res = supabase.table("pagos_cuotas").select("id, socio_id, fecha_vencimiento").eq("estado_pago", "VENCIDO").execute()
        cuotas = cuotas_res.data or []
        
        enviados = 0
        errores = 0
        
        for cuota in cuotas:
            socio_id = cuota["socio_id"]
            cuota_id = cuota["id"]
            
            # Verificación Anti-Duplicados: ¿Ya notificamos este mes por esta mora?
            notif_res = supabase.table("notificaciones").select("id").eq("usuario_id", socio_id).eq("tipo", "whatsapp_mora").like("metadata->>mes", mes_actual_str).execute()
            if notif_res.data and len(notif_res.data) > 0:
                continue  # Ya fue notificado
                
            perfil_res = (
                supabase.table("profiles")
                .select("id, nombre_apellido, telefono, estado, email, rol, es_admin_raiz, numero_socio")
                .eq("id", socio_id)
                .execute()
            )
            if not perfil_res.data:
                continue

            perfil = perfil_res.data[0]
            if is_exempt_from_billing_restrictions(socio_id, profile=perfil):
                continue
            if perfil.get("estado") in REMINDER_EXCLUIR_ESTADOS:
                continue
            telefono = perfil.get("telefono")
            
            if not telefono:
                continue
                
            # Extraer primer nombre
            nombre_completo = perfil.get("nombre_apellido", "Socio")
            nombre_corto = nombre_completo.split()[0] if nombre_completo else "Socio"
            
            mensaje = f"Hola {nombre_corto}, tu cuota se encuentra vencida desde el día 10. Regularizá tu pago para evitar la suspensión de tu carnet y beneficios."
            
            try:
                # Usa Evolution API internamente de forma síncrona
                enviado_ok = enviar_whatsapp(telefono, mensaje)
                if not enviado_ok:
                    errores += 1
                    continue

                # Registrar el log de la notificación para evitar doble envío futuro
                supabase.table("notificaciones").insert({
                    "usuario_id": socio_id,
                    "tipo": "whatsapp_mora",
                    "mensaje": mensaje,
                    "estado_envio": "enviado",
                    "titulo": "Notificación Mora WhatsApp",
                    "link_url": "/cuotas",
                    "leido": False,
                    "fecha": datetime.now(TZ_ARGENTINA).isoformat(),
                    "metadata": {"cuota_id": cuota_id, "mes": mes_actual_str, "origen": "notificar_mora", "telefono": telefono}
                }).execute()
                
                enviados += 1
            except Exception as w_err:
                logger.error(f"[CRON] Error WhatsApp a {telefono}: {str(w_err)}")
                errores += 1
        
        release_cron_lock(supabase, cron_id, "SUCCESS")
        return {"status": "success", "whatsapp_enviados": enviados, "errores": errores}
    except Exception as e:
        release_cron_lock(supabase, cron_id, "FAILED", str(e))
        logger.error(f"[CRON] Error notificar_mora: {str(e)}")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# ── CRON ENDPOINT ─────────────────────────────────────────────────────────────

@router.get("/api/v1/cron/recordatorios-pago")
def cron_recordatorios_pago(request: Request):
    """
    Cron diario (09:00 AM AR) — Detecta socios sin pago y envía recordatorios multichannel.

    Autenticación: Header X-Cron-Secret (mismo secreto que otros cron endpoints).
    Rate limit: protegido por el mismo CRON_SECRET.
    Canales: WhatsApp + Push Notification + In-App.
    Anti-spam: cooldown de 7 días por canal por usuario.
    Registra todo en payment_reminder_logs.

    Llamar desde Make.com / cron externo:
      GET /api/v1/cron/recordatorios-pago
      Header: X-Cron-Secret: {CRON_SECRET}
    """
    cron_secret_header = request.headers.get("X-Cron-Secret")
    cron_secret_env = os.getenv("CRON_SECRET")

    if not cron_secret_env:
        logger.critical("[REMINDER-CRON] CRON_SECRET no configurado. Endpoint bloqueado.")
        raise HTTPException(status_code=503, detail="Cron not configured")

    if not cron_secret_header or not secrets.compare_digest(cron_secret_header, cron_secret_env):
        client_ip = request.client.host if request.client else "unknown"
        logger.warning(f"[REMINDER-CRON] Acceso no autorizado desde {client_ip}")
        raise HTTPException(status_code=401, detail="Unauthorized")

    cron_id = acquire_cron_lock(supabase, "recordatorios_pago", "make.com")
    if not cron_id:
        return {"status": "skipped", "reason": "Already processed today or running"}

    logger.info("[REMINDER-CRON] Iniciando proceso de recordatorios de pago...")
    inicio = datetime.now(TZ_ARGENTINA)

    try:
        socios = _detectar_socios_sin_pago()
        logger.info(f"[REMINDER-CRON] {len(socios)} socios detectados sin pago.")

        resultados = []
        wa_enviados = 0
        push_enviados = 0
        inapp_enviados = 0

        for socio in socios:
            res = _procesar_recordatorio_socio(socio)
            resultados.append(res)
            if res["whatsapp"] == "enviado": wa_enviados += 1
            if "enviado" in str(res["push"]): push_enviados += 1
            if res["inapp"] == "enviado": inapp_enviados += 1

        duracion = (datetime.now(TZ_ARGENTINA) - inicio).total_seconds()

        logger.info(
            f"[REMINDER-CRON] Completado en {duracion:.1f}s — "
            f"WA:{wa_enviados} Push:{push_enviados} InApp:{inapp_enviados}"
        )

        release_cron_lock(supabase, cron_id, "SUCCESS")
        return {
            "status": "success",
            "socios_evaluados": len(socios),
            "whatsapp_enviados": wa_enviados,
            "push_enviados": push_enviados,
            "inapp_enviados": inapp_enviados,
            "duracion_segundos": round(duracion, 2),
            "detalle": resultados,
        }

    except Exception as e:
        release_cron_lock(supabase, cron_id, "FAILED", str(e))
        logger.error(f"[REMINDER-CRON] Error crítico: {str(e)}")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# ── ENDPOINT ADMIN: historial de recordatorios ────────────────────────────────

@router.get("/api/admin/recordatorios")
def admin_listar_recordatorios(
    request: Request,
    user_id: Optional[str] = None,
    canal: Optional[str] = None,
    resultado: Optional[str] = None,
    tipo_reminder: Optional[str] = None,
    limit: int = 100,
    current_user=Depends(get_current_admin),
):
    """
    Panel Admin: historial de recordatorios enviados.
    Filtros: user_id, canal (whatsapp/push/inapp), resultado (enviado/fallido/omitido).
    Requiere JWT de admin/superadmin.
    """
    try:
        query = (
            supabase.table("payment_reminder_logs")
            .select("*, profiles(nombre_apellido, email, telefono)")
            .order("created_at", desc=True)
            .limit(min(limit, 500))
        )
        if user_id:
            query = query.eq("user_id", user_id)
        if canal:
            query = query.eq("canal", canal)
        if resultado:
            query = query.eq("resultado", resultado)
        if tipo_reminder:
            query = query.eq("tipo_reminder", tipo_reminder)

        res = query.execute()
        return {"recordatorios": res.data or [], "total": len(res.data or [])}

    except Exception as e:
        logger.error(f"[REMINDER-ADMIN] Error listando recordatorios: {e}")
        raise HTTPException(status_code=500, detail="Error consultando recordatorios")


@router.get("/api/admin/recordatorios/metricas")
def admin_metricas_recordatorios(
    request: Request,
    current_user=Depends(get_current_admin),
):
    """
    Dashboard admin: métricas de cobranza y tasa de respuesta.
    Devuelve contadores agrupados por canal y resultado en últimos 30 días.
    """
    try:
        hace_30_dias = (datetime.now(TZ_ARGENTINA) - timedelta(days=30)).isoformat()

        res = (
            supabase.table("payment_reminder_logs")
            .select("canal, resultado")
            .gte("created_at", hace_30_dias)
            .execute()
        )
        logs = res.data or []

        metricas: dict = {}
        for log in logs:
            key = f"{log['canal']}.{log['resultado']}"
            metricas[key] = metricas.get(key, 0) + 1

        # Socios sin pago actuales
        socios_pendientes = len(_detectar_socios_sin_pago())

        return {
            "periodo_dias": 30,
            "socios_pendientes_actuales": socios_pendientes,
            "metricas_por_canal": metricas,
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.post("/api/admin/recordatorios/reenviar/{user_id}")
def admin_reenviar_recordatorio(
    user_id: str,
    request: Request,
    tipo_reminder: str = "MORA_40",
    current_user=Depends(get_current_superadmin),
):
    """
    Reenvío manual desde panel admin (solo SUPERADMIN).
    Ignora cooldown — fuerza el envío de los 3 canales.
    Registra en logs con resultado.
    """
    try:
        perfil_res = (
            supabase.table("profiles")
            .select("id, nombre_apellido, telefono, email, estado, rol, es_empleado_comercial, activo_empleado")
            .eq("id", user_id)
            .single()
            .execute()
        )
        if not perfil_res.data:
            raise HTTPException(status_code=404, detail="Socio no encontrado")

        perfil = perfil_res.data

        # Permitir SOCIO y EMPLEADO COMERCIAL activo. Rechazar otros roles.
        es_socio = perfil.get("rol") == "SOCIO"
        es_empleado = perfil.get("es_empleado_comercial") and perfil.get("activo_empleado", True)
        if not es_socio and not es_empleado:
            raise HTTPException(status_code=400, detail="Solo aplicable a socios y empleados comerciales activos")

        if perfil.get("estado") in REMINDER_EXCLUIR_ESTADOS:
            raise HTTPException(
                status_code=400,
                detail=f"No se puede recordar a un socio con estado {perfil.get('estado')}"
            )

        # Forzar envío ignorando cooldown (reenvío manual)
        resultado = {}

        # WhatsApp
        telefono = perfil.get("telefono", "")
        if telefono:
            try:
                msg = _construir_mensaje_whatsapp(perfil.get("nombre_apellido", "Socio"), tipo_reminder)
                if enviar_whatsapp(telefono, msg):
                    _registrar_log_reminder(user_id, "whatsapp", "enviado", msg, tipo_reminder=tipo_reminder)
                    resultado["whatsapp"] = "enviado"
                else:
                    _registrar_log_reminder(user_id, "whatsapp", "fallido", motivo_omision="fallo_evolution_api", tipo_reminder=tipo_reminder)
                    resultado["whatsapp"] = "fallido"
            except Exception as e:
                _registrar_log_reminder(user_id, "whatsapp", "fallido", motivo_omision=str(e), tipo_reminder=tipo_reminder)
                resultado["whatsapp"] = f"fallido: {str(e)}"
        else:
            resultado["whatsapp"] = "sin_telefono"

        # In-App (siempre disponible)
        try:
            msg_inapp = (
                "Mañana se cumplirán 30 días desde tu registro. Recordá regularizar tu cuota dentro del plazo disponible para evitar restricciones." 
                if tipo_reminder == "PRE_VENCIMIENTO_30" 
                else "La administración te recuerda que tu cuota sigue pendiente. Por favor regularizá tu situación para mantener tus beneficios activos."
            )
            supabase.table("notificaciones").insert({
                "usuario_id": user_id,
                "titulo": "💰 Recordatorio de Pago — Administración",
                "mensaje": msg_inapp,
                "link_url": "/cuotas",
                "leido": False,
                "tipo": "recordatorio_pago",
                "fecha": datetime.now(TZ_ARGENTINA).isoformat(),
                "metadata": {"tipo_reminder": tipo_reminder},
            }).execute()
            _registrar_log_reminder(user_id, "inapp", "enviado", tipo_reminder=tipo_reminder)
            resultado["inapp"] = "enviado"
        except Exception as e:
            resultado["inapp"] = f"fallido: {str(e)}"

        resultado["push"] = "procesado_via_inapp"

        return {"status": "ok", "resultado": resultado}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")
