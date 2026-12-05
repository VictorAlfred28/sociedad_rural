import logging
import os

import requests
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from core.config import TZ_ARGENTINA
from core.database import supabase, supabase_anon  # Re-export compatibilidad tests/scripts
from core.rate_limit import limiter
from core.security import (  # Re-export compatibilidad tests/scripts
    get_current_admin,
    get_current_superadmin,
    get_current_user,
)
from routers.admin_users import router as admin_users_router
from routers.auditoria import router as auditoria_router
from routers.auth import router as auth_router
from routers.chat import router as chat_router
from routers.coe import router as coe_router
from routers.comercios_empleados import router as comercios_empleados_router
from routers.crons_webhooks import router as crons_webhooks_router
from routers.cuotas_pagos import router as cuotas_pagos_router
from routers.eventos import router as eventos_router
from routers.instituciones import router as instituciones_router
from routers.instituciones_contenido import router as instituciones_contenido_router
from routers.notificaciones import router as notificaciones_router
from routers.ofertas import router as ofertas_router
from routers.perfil import router as perfil_router
from routers.qr import router as qr_router
from routers.reportes import router as reportes_router
from services.audit_service import registrar_auditoria  # Re-export compatibilidad
from services.email_service import enviar_email_html  # Re-export compatibilidad
from services.whatsapp_service import enviar_whatsapp  # Re-export compatibilidad

logger = logging.getLogger(__name__)


# ─── SCHEDULER REDUNDANTE DE RESPALDO (APScheduler) ──────────────────────────
def trigger_local_cron(endpoint: str, method: str = "GET"):
    """
    Scheduler Redundante: Llama a los endpoints cron locales.
    Si Make.com ya lo ejecutó, el endpoint retornará skipped gracias al cron_manager lock.
    """
    secret = os.getenv("CRON_SECRET")
    url = f"http://127.0.0.1:8000{endpoint}"
    headers = {"X-Cron-Secret": secret}
    try:
        if method == "GET":
            res = requests.get(url, headers=headers, timeout=60)
        else:
            # detectar-mora usa X-API-Secret en vez de X-Cron-Secret
            headers = {"X-API-Secret": os.getenv("API_SECRET_TOKEN")}
            res = requests.post(url, headers=headers, timeout=60)
        logger.info(f"[REDUNDANT SCHEDULER] Llamada a {endpoint}: {res.status_code} - {res.text}")
    except requests.exceptions.Timeout:
        logger.error(f"[REDUNDANT SCHEDULER] Timeout llamando a {endpoint}")
    except requests.exceptions.ConnectionError:
        logger.error(f"[REDUNDANT SCHEDULER] Error de conexión llamando a {endpoint}")
    except requests.exceptions.RequestException as e:
        logger.error(f"[REDUNDANT SCHEDULER] Error HTTP llamando a {endpoint}: {e}")
    except Exception as e:
        logger.error(f"[REDUNDANT SCHEDULER] Error inesperado llamando a {endpoint}: {e}")


scheduler = BackgroundScheduler(timezone=TZ_ARGENTINA)

# Make.com corre a las 08:00 AM. Nosotros corremos a las 08:15 AM como respaldo.
scheduler.add_job(
    trigger_local_cron,
    CronTrigger(hour=8, minute=15, timezone=TZ_ARGENTINA),
    args=["/api/v1/cron/verificar-bloqueos"],
    id="backup_bloqueos",
    max_instances=1,
    replace_existing=True,
    misfire_grace_time=3600,
)
scheduler.add_job(
    trigger_local_cron,
    CronTrigger(hour=9, minute=15, timezone=TZ_ARGENTINA),
    args=["/api/v1/cron/recordatorios-pago"],
    id="backup_recordatorios",
    max_instances=1,
    replace_existing=True,
    misfire_grace_time=3600,
)
# Los del día 11 (Mora)
scheduler.add_job(
    trigger_local_cron,
    CronTrigger(day=11, hour=8, minute=15, timezone=TZ_ARGENTINA),
    args=["/api/cron/detectar-mora", "POST"],
    id="backup_detectar_mora",
    max_instances=1,
    replace_existing=True,
    misfire_grace_time=3600,
)
scheduler.add_job(
    trigger_local_cron,
    CronTrigger(day=11, hour=9, minute=15, timezone=TZ_ARGENTINA),
    args=["/api/v1/cron/notificar-mora"],
    id="backup_notificar_mora",
    max_instances=1,
    replace_existing=True,
    misfire_grace_time=3600,
)
scheduler.add_job(
    trigger_local_cron,
    CronTrigger(hour=0, minute=0, timezone=TZ_ARGENTINA),
    args=["/api/cron/limpiar-notificaciones", "POST"],
    id="cleanup_notificaciones",
    max_instances=1,
    replace_existing=True,
    misfire_grace_time=3600,
)


# ─── APLICACIÓN FASTAPI ──────────────────────────────────────────────────────
_is_production = os.getenv("ENVIRONMENT", "").strip().lower() == "production"
app = FastAPI(
    title="Sociedad Rural Del Norte De Corrientes API",
    docs_url=None if _is_production else "/docs",
    redoc_url=None if _is_production else "/redoc",
    openapi_url=None if _is_production else "/openapi.json",
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Compresión GZip para respuestas JSON >= 500 bytes (ahorra 70-85% en redes móviles)
app.add_middleware(GZipMiddleware, minimum_size=500)


class SecurityHeadersMiddleware:
    """Pure ASGI middleware para headers de seguridad sin BaseHTTPMiddleware (preserva CORS ante errores)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                existing = {k.lower() for k, _ in headers}
                for key, value in (
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"),
                ):
                    if key not in existing:
                        headers.append((key, value))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


app.add_middleware(SecurityHeadersMiddleware)


@app.on_event("startup")
def startup_scheduler():
    scheduler.start()
    logger.info(
        "[SCHEDULER] Iniciado. Motor de mora programado para el día 11 de cada mes a las 8:00 AM (AR)."
    )


@app.on_event("shutdown")
def shutdown_scheduler():
    scheduler.shutdown(wait=False)
    logger.info("[SCHEDULER] Apagado correctamente.")


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    if isinstance(exc, HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    logger.error(f"Global Exception [500]: {str(exc)}")
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Ha ocurrido un error interno en el servidor. Si el problema persiste, contacte a soporte."
        },
    )


# ─── CORS ESTRICTO PARA FRONTEND ─────────────────────────────────────────────
# Producción: https://sociedadruraldelnorte.agentech.ar
# Desarrollo local: localhost:3000 / localhost:5173
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost",
        "https://localhost",
        "capacitor://localhost",
        "https://sociedadruraldelnorte.agentech.ar",
        "https://backend.agentech.ar",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Accept",
        "X-Webhook-Token",
        "X-Webhook-Secret",
        "x-webhook-secret",
    ],
)


# ─── REGISTRO DE ROUTERS MODULARIZADOS ───────────────────────────────────────
app.include_router(auth_router)
app.include_router(admin_users_router)
app.include_router(perfil_router)
app.include_router(comercios_empleados_router)
app.include_router(instituciones_router)
app.include_router(instituciones_contenido_router)
app.include_router(ofertas_router)
app.include_router(eventos_router)
app.include_router(cuotas_pagos_router)
app.include_router(notificaciones_router)
app.include_router(crons_webhooks_router)
app.include_router(coe_router)
app.include_router(chat_router)
app.include_router(qr_router)
app.include_router(auditoria_router)
app.include_router(reportes_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
