import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from core.database import supabase
from core.security import get_current_superadmin

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Auditoría"])


@router.get("/api/admin/auditoria")
def get_auditoria(
    request: Request,
    superadmin_user=Depends(get_current_superadmin),
    usuario_id: Optional[str] = None,
    accion: Optional[str] = None,
    tabla_afectada: Optional[str] = None,
    modulo: Optional[str] = None,
    limit: int = Query(default=50, le=100),
    offset: int = Query(default=0, ge=0),
):
    """
    Retorna los registros de auditoría. Exclusivo para el rol Administrador.
    """
    try:
        query = supabase.table("auditoria_logs").select("*").order("fecha", desc=True)

        if usuario_id:
            query = query.eq("usuario_id", usuario_id)
        if accion:
            query = query.eq("accion", accion)
        if tabla_afectada:
            query = query.eq("tabla_afectada", tabla_afectada)
        if modulo:
            query = query.eq("modulo", modulo)

        res = query.range(offset, offset + limit - 1).execute()
        return {"logs": res.data}
    except Exception:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.get("/api/admin/auditoria/stats")
def get_auditoria_stats(
    request: Request,
    superadmin_user=Depends(get_current_superadmin),
):
    """Retorna estadísticas de la tabla de auditoría: total, más antigua, más nueva."""
    try:
        total_res = supabase.table("auditoria_logs").select("id", count="exact").execute()
        total = total_res.count or 0

        oldest_res = supabase.table("auditoria_logs").select("fecha").order("fecha", desc=False).limit(1).execute()
        newest_res = supabase.table("auditoria_logs").select("fecha").order("fecha", desc=True).limit(1).execute()

        oldest = oldest_res.data[0]["fecha"] if oldest_res.data else None
        newest = newest_res.data[0]["fecha"] if newest_res.data else None

        return {
            "total": total,
            "mas_antigua": oldest,
            "mas_nueva": newest,
        }
    except Exception as e:
        logger.error(f"[AUDITORIA STATS] Error: {e}")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.delete("/api/admin/auditoria/purge")
def purge_auditoria(
    request: Request,
    superadmin_user=Depends(get_current_superadmin),
    dias: int = Query(
        default=90,
        ge=30,
        description="Eliminar registros anteriores a este número de días. Mínimo 30.",
    ),
):
    """
    [SUPERADMIN] Elimina registros de auditoría anteriores a N días.
    Mínimo permitido: 30 días (seguridad anti-purge accidental).
    Registra el purge como un evento de auditoría especial (autoauditoría).
    """
    try:
        fecha_corte = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()

        count_res = (
            supabase.table("auditoria_logs")
            .select("id", count="exact")
            .lt("fecha", fecha_corte)
            .execute()
        )
        a_eliminar = count_res.count or 0

        if a_eliminar == 0:
            return {
                "status": "ok",
                "eliminados": 0,
                "mensaje": f"No hay registros anteriores a {dias} días para eliminar.",
            }

        supabase.rpc("purge_auditoria_logs", {"dias_corte": dias}).execute()

        total_res = supabase.table("auditoria_logs").select("id", count="exact").execute()
        restantes = total_res.count or 0

        ip = request.client.host if request.client else "unknown"
        supabase.table("auditoria_logs").insert({
            "usuario_id": superadmin_user.id,
            "email_usuario": superadmin_user.email,
            "rol_usuario": "SUPERADMIN",
            "accion": "PURGE",
            "tabla_afectada": "auditoria_logs",
            "registro_id": "BULK",
            "datos_anteriores": None,
            "datos_nuevos": {
                "registros_eliminados": a_eliminar,
                "dias_corte": dias,
                "fecha_corte": fecha_corte,
            },
            "modulo": "Especial: Auditoría",
            "ip_address": ip,
            "user_agent": request.headers.get("user-agent", "unknown"),
        }).execute()

        logger.info(
            f"[AUDITORIA PURGE] Superadmin {superadmin_user.email} eliminó "
            f"{a_eliminar} registros anteriores a {dias} días. Restantes: {restantes}"
        )

        return {
            "status": "success",
            "eliminados": a_eliminar,
            "restantes": restantes,
            "dias_corte": dias,
            "mensaje": f"✅ Se eliminaron {a_eliminar} registros anteriores a {dias} días. Quedan {restantes} registros.",
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[AUDITORIA PURGE] Error: {e}")
        raise HTTPException(status_code=500, detail="Error al purgar auditoría")
