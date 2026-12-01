"""
Router independiente para la integración institucional COE Corrientes.

Endpoints aislados:
  - Lectura pública/app (condicionada a COE_INTEGRATION_ENABLED + coe_config.activo):
      GET  /api/coe/estado
      GET  /api/coe/alertas
      GET  /api/coe/alertas/{codigo_oficial}
  - Integración Make (protegida por secreto de integración):
      POST /api/v1/coe/sync
      POST /api/v1/coe/alertas/importar
  - Panel Administrativo (reutiliza get_current_admin existente):
      GET   /api/admin/coe/resumen
      PUT   /api/admin/coe/config
      POST  /api/admin/coe/sync
      PATCH /api/admin/coe/alertas/{alerta_id}/estado
      POST  /api/admin/coe/alertas/{alerta_id}/whatsapp/revision
      POST  /api/admin/coe/test-whatsapp
      POST  /api/admin/coe/test-push
"""

import logging
import os
import secrets
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from core.database import supabase
from core.rate_limit import limiter
from core.security import get_current_admin
from schemas.coe import (
    CoeAlertaVisibilidadDTO,
    CoeConfigUpdateDTO,
    CoeImportBatchRequest,
    CoePushPruebaDTO,
    CoeSyncRequest,
    CoeWhatsappPruebaDTO,
    CoeWhatsappRevisionDTO,
)
from services.coe_notifier_service import (
    enviar_push_prueba_admin,
    enviar_whatsapp_prueba_autorizada,
    validar_prueba_whatsapp_autorizada,
)
from services.coe_service import (
    actualizar_config_coe,
    cambiar_visibilidad_alerta_admin,
    ejecutar_sincronizacion_coe,
    importar_alertas_payload,
    is_coe_env_enabled,
    listar_alertas_publicas,
    obtener_alerta_publica_por_codigo,
    obtener_config_coe,
    obtener_resumen_admin_coe,
    revisar_whatsapp_alerta_admin,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["COE Corrientes"])


def _validar_secreto_integracion_coe(request: Request) -> None:
    """
    Valida el secreto para endpoints disparados desde Make.
    Soporta (por orden de especificidad):
      - Header `X-COE-Secret` contra `COE_SYNC_SECRET`
      - Header `X-Cron-Secret` contra `CRON_SECRET`
      - Header `X-Webhook-Secret` / `X-Webhook-Token` contra `WEBHOOK_SECRET` / `WEBHOOK_SECRET_TOKEN`
    Rechaza siempre con 503 si no hay secretos configurados o 401 si no coincide.
    """
    pares = [
        (request.headers.get("X-COE-Secret"), os.getenv("COE_SYNC_SECRET")),
        (request.headers.get("X-Cron-Secret"), os.getenv("CRON_SECRET")),
        (request.headers.get("X-Webhook-Secret"), os.getenv("WEBHOOK_SECRET")),
        (request.headers.get("X-Webhook-Token"), os.getenv("WEBHOOK_SECRET_TOKEN")),
    ]
    algun_secreto_configurado = any(bool(env_val) for _, env_val in pares)
    if not algun_secreto_configurado:
        logger.critical("[COE] Ningún secreto de integración configurado en entorno.")
        raise HTTPException(status_code=503, detail="Integración COE sin secretos configurados.")

    autorizado = any(
        bool(hdr and env_val and secrets.compare_digest(hdr, env_val))
        for hdr, env_val in pares
    )
    if not autorizado:
        logger.warning("[COE] Intento no autorizado en endpoint de integración COE.")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


# ── LECTURA PARA LA APP ───────────────────────────────────────────────────────

@router.get("/api/coe/estado")
def get_coe_estado():
    """Retorna el estado del feature flag COE y contadores rápidos de alertas vigentes."""
    config = obtener_config_coe()
    if not config["efectivamente_activo"]:
        return {
            "enabled": False,
            "mostrar_pieza_grafica": False,
            "vigentes_count": 0,
            "vigentes_srnc_count": 0,
            "ultima_sincronizacion_at": config.get("ultima_sincronizacion_at"),
        }
    data = listar_alertas_publicas(estado="vigentes", limit=50)
    return {
        "enabled": True,
        "mostrar_pieza_grafica": data["mostrar_pieza_grafica"],
        "vigentes_count": data["vigentes_count"],
        "vigentes_srnc_count": data["vigentes_srnc_count"],
        "ultima_sincronizacion_at": data["ultima_sincronizacion_at"],
    }


@router.get("/api/coe/alertas")
def get_coe_alertas_publicas(
    municipio: Optional[str] = None,
    estado: Optional[str] = None,
    nivel: Optional[str] = None,
    solo_zona_srnc: bool = False,
    limit: int = 50,
):
    """Lista alertas oficiales del COE para la sección diferenciada en Agenda y Novedades."""
    return listar_alertas_publicas(
        municipio=municipio,
        estado=estado,
        nivel=nivel,
        solo_zona_srnc=solo_zona_srnc,
        limit=limit,
    )


@router.get("/api/coe/alertas/{codigo_oficial}")
def get_coe_alerta_detalle(codigo_oficial: str):
    """Consulta el detalle completo de una alerta COE por su código oficial."""
    return obtener_alerta_publica_por_codigo(codigo_oficial)


# ── INTEGRACIÓN MAKE (DISPARADOR ÚNICO CADA 15 MIN) ───────────────────────────

@router.post("/api/v1/coe/sync")
@limiter.limit("10/minute")
def trigger_coe_sync_make(
    request: Request,
    payload: Optional[CoeSyncRequest] = None,
):
    """
    Endpoint protegido disparado por Make cada 15 minutos.
    El backend consulta coe.corrientes.gob.ar/alertas, valida, detecta cambios,
    versiona e importa de forma idempotente.
    """
    _validar_secreto_integracion_coe(request)
    req = payload or CoeSyncRequest()
    return ejecutar_sincronizacion_coe(
        source=req.source,
        silencioso=req.silencioso,
        incluir_historicas=req.incluir_historicas,
        max_historicas=req.max_historicas,
        fetch_detalles=req.fetch_detalles,
        forzar_admin=False,
    )


@router.post("/api/v1/coe/alertas/importar")
@limiter.limit("20/minute")
def importar_coe_alertas_endpoint(
    payload: CoeImportBatchRequest,
    request: Request,
):
    """
    Endpoint protegido para importar alertas estructuradas (JSON) de forma idempotente.
    Compatible con Make o futura API oficial del COE.
    """
    _validar_secreto_integracion_coe(request)
    return importar_alertas_payload(
        alertas=payload.alertas,
        source=payload.source,
        silencioso=payload.silencioso,
        forzar_admin=False,
    )


# ── PANEL ADMINISTRATIVO (PRUEBAS CONTROLADAS Y CONFIGURACIÓN) ────────────────

@router.get("/api/admin/coe/resumen")
def admin_coe_resumen(admin_user=Depends(get_current_admin)):
    """Panel admin COE: configuración, alertas importadas, logs de sync y notificaciones."""
    return obtener_resumen_admin_coe()


@router.put("/api/admin/coe/config")
def admin_coe_update_config(
    dto: CoeConfigUpdateDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Actualiza las reglas configurables del módulo COE (niveles Push, pausa, pieza gráfica, etc.)."""
    return actualizar_config_coe(dto, admin_user, request, background_tasks)


@router.post("/api/admin/coe/sync")
def admin_coe_sync_manual(
    payload: Optional[CoeSyncRequest] = None,
    admin_user=Depends(get_current_admin),
):
    """
    Sincronización manual controlada desde el panel administrativo.
    Respeta el kill-switch absoluto COE_INTEGRATION_ENABLED=false.
    """
    if not is_coe_env_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Kill-switch activo (COE_INTEGRATION_ENABLED=false): sincronización y consultas externas bloqueadas.",
        )
    req = payload or CoeSyncRequest(source="admin_manual", silencioso=True)
    return ejecutar_sincronizacion_coe(
        source="admin_manual",
        silencioso=req.silencioso,
        incluir_historicas=req.incluir_historicas,
        max_historicas=req.max_historicas,
        fetch_detalles=req.fetch_detalles,
        forzar_admin=True,
    )


@router.patch("/api/admin/coe/alertas/{alerta_id}/estado")
def admin_coe_cambiar_visibilidad(
    alerta_id: str,
    dto: CoeAlertaVisibilidadDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Publica u oculta manualmente una alerta COE."""
    return cambiar_visibilidad_alerta_admin(
        alerta_id=alerta_id,
        nuevo_estado=dto.estado_procesamiento,
        admin_user=admin_user,
        request=request,
        background_tasks=background_tasks,
    )


@router.post("/api/admin/coe/alertas/{alerta_id}/whatsapp/revision")
def admin_coe_revisar_whatsapp(
    alerta_id: str,
    dto: CoeWhatsappRevisionDTO,
    request: Request,
    background_tasks: BackgroundTasks,
    admin_user=Depends(get_current_admin),
):
    """Revisa, edita la vista previa y aprueba para prueba (o rechaza) el mensaje WhatsApp."""
    return revisar_whatsapp_alerta_admin(
        alerta_id=alerta_id,
        dto=dto,
        admin_user=admin_user,
        request=request,
        background_tasks=background_tasks,
    )


@router.post("/api/admin/coe/test-whatsapp")
def admin_coe_test_whatsapp(
    dto: CoeWhatsappPruebaDTO,
    admin_user=Depends(get_current_admin),
):
    """
    Etapa 1 — Envío de prueba controlada por WhatsApp a un único número autorizado.
    Exige kill-switch habilitado, whatsapp_modo='aprobacion_manual', número autorizado
    exacto (dígitos normalizados) y aprobación manual previa en la alerta.
    NO realiza envíos masivos a socios.
    """
    if not is_coe_env_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Kill-switch activo (COE_INTEGRATION_ENABLED=false): prueba WhatsApp bloqueada.",
        )

    config = obtener_config_coe()
    res = supabase.table("coe_alertas").select("*").eq("id", dto.alerta_id).limit(1).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Alerta COE no encontrada.")

    alerta = res.data[0]
    autorizado, status_code, motivo, _ = validar_prueba_whatsapp_autorizada(
        alerta=alerta,
        config=config,
        numero_destino=dto.numero_destino,
    )
    if not autorizado:
        raise HTTPException(status_code=status_code, detail=motivo)

    result = enviar_whatsapp_prueba_autorizada(
        alerta=alerta,
        config=config,
        numero_destino=dto.numero_destino,
        admin_user_id=str(admin_user.id),
        mensaje_personalizado=dto.mensaje_personalizado,
    )
    if not result["ok"]:
        raise HTTPException(
            status_code=result.get("status_code", 502),
            detail=result.get("reason")
            or "No se pudo entregar el WhatsApp de prueba. Verificá Evolution API y el número autorizado.",
        )
    return {"message": f"WhatsApp de prueba enviado a {result['destino_enmascarado']}.", **result}


@router.post("/api/admin/coe/test-push")
def admin_coe_test_push(
    dto: Optional[CoePushPruebaDTO] = None,
    admin_user=Depends(get_current_admin),
):
    """Envía una notificación Push de prueba ÚNICAMENTE al administrador logueado (bloqueada si kill-switch=false)."""
    if not is_coe_env_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Kill-switch activo (COE_INTEGRATION_ENABLED=false): prueba Push bloqueada.",
        )
    alerta = None
    if dto and dto.alerta_id:
        res = supabase.table("coe_alertas").select("*").eq("id", dto.alerta_id).limit(1).execute()
        if res.data:
            alerta = res.data[0]
    result = enviar_push_prueba_admin(
        admin_user_id=str(admin_user.id),
        alerta=alerta,
        titulo_custom=dto.titulo if dto else None,
        mensaje_custom=dto.mensaje if dto else None,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=403, detail=result.get("reason", "Prueba Push bloqueada."))
    return result
