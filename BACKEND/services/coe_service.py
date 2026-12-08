"""
Servicio principal del módulo de Alertas Oficiales COE Corrientes.

Garantiza:
  - Feature flag `COE_INTEGRATION_ENABLED` desactivado por defecto.
  - Idempotencia por `codigo_oficial` (o clave técnica estable) + hash de contenido.
  - Versionado inmutable en `coe_alertas_versiones` ante actualizaciones reales.
  - Recálculo de vigencia en zona horaria de Corrientes (`TZ_ARGENTINA`) para no
    mostrar alertas vencidas como vigentes.
  - Importación silenciosa de alertas históricas y en primer arranque (bootstrap).
  - Trazabilidad completa en `coe_sync_logs` y `coe_notificaciones_log`.
"""

import logging
import os
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import BackgroundTasks, HTTPException, Request

from core.config import COE_SOURCE_URL, TZ_ARGENTINA
from core.database import supabase
from schemas.coe import (
    CoeAlertaImportPayload,
    CoeConfigUpdateDTO,
    CoeWhatsappRevisionDTO,
)
from services.audit_service import registrar_auditoria
from services.coe_extractor_service import (
    MAPEO_COBERTURA_SRNC_DOC,
    calcular_codigo_estable,
    calcular_estado_vigencia,
    calcular_hash_contenido,
    consultar_fuente_coe,
    mapear_departamentos_a_municipios_srnc,
    normalizar_clave_geo,
    normalizar_nivel,
    parse_iso_o_datetime_ar,
)
from services.coe_notifier_service import (
    construir_preview_whatsapp,
    debe_enviar_push_automatico,
    despachar_push_alerta,
    resolver_numero_prueba_autorizado,
)

logger = logging.getLogger(__name__)
_COE_SYNC_LOCK = threading.Lock()
_SYNC_LOCK_WINDOW_MINUTES = 5

_DEFAULT_CONFIG: Dict[str, Any] = {
    "id": "default",
    "activo": False,
    "push_roja": True,
    "push_naranja": True,
    "push_amarilla": False,
    "notificaciones_pausadas": False,
    "solo_push_zona_srnc": True,
    "mostrar_pieza_grafica": False,
    "whatsapp_modo": "aprobacion_manual",
    "whatsapp_numero_prueba": None,
    "fuente_url": COE_SOURCE_URL,
    "institucion_id": None,
    "ultima_sincronizacion_at": None,
    "ultimo_estado_sync": None,
    "ultimo_error": None,
}


def is_coe_env_enabled() -> bool:
    """Lee dinámicamente la variable de entorno COE_INTEGRATION_ENABLED (default false)."""
    return os.getenv("COE_INTEGRATION_ENABLED", "false").strip().lower() == "true"


def obtener_config_coe() -> Dict[str, Any]:
    """Obtiene la configuración persistida en `coe_config` + estado efectivo del feature flag."""
    env_enabled = is_coe_env_enabled()
    cfg = dict(_DEFAULT_CONFIG)
    try:
        res = supabase.table("coe_config").select("*").eq("id", "default").limit(1).execute()
        if res.data:
            cfg.update(res.data[0])
    except Exception as exc:
        logger.error(f"[COE] Error leyendo coe_config: {exc}")

    cfg["env_enabled"] = env_enabled
    cfg["efectivamente_activo"] = bool(env_enabled and cfg.get("activo", False))
    env_test_num = (os.getenv("COE_WHATSAPP_TEST_NUMBER") or "").strip()
    cfg["whatsapp_numero_desde_env"] = bool(env_test_num)
    cfg["whatsapp_numero_autorizado_efectivo"] = resolver_numero_prueba_autorizado(cfg)
    return cfg


def actualizar_config_coe(
    dto: CoeConfigUpdateDTO,
    admin_user: Any,
    request: Request,
    background_tasks: BackgroundTasks,
) -> Dict[str, Any]:
    """Actualiza configuración del módulo COE desde el panel administrativo con auditoría."""
    anterior = obtener_config_coe()
    update_data = dto.dict(exclude_unset=True)
    if not update_data:
        return {"message": "Sin cambios", "config": anterior}

    if "institucion_id" in update_data and update_data["institucion_id"]:
        try:
            uuid.UUID(str(update_data["institucion_id"]))
        except ValueError:
            raise HTTPException(status_code=400, detail="institucion_id inválido.")

    update_data["updated_by"] = str(admin_user.id)
    update_data["updated_at"] = datetime.now(TZ_ARGENTINA).isoformat()

    try:
        res = (
            supabase.table("coe_config")
            .upsert({"id": "default", **update_data}, on_conflict="id")
            .execute()
        )
    except Exception as exc:
        logger.error(f"[COE] Error actualizando coe_config: {exc}")
        raise HTTPException(status_code=500, detail="Error guardando configuración COE.")

    nueva_cfg = obtener_config_coe()
    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=admin_user.id,
        email_usuario=admin_user.email,
        rol_usuario="ADMIN",
        accion="UPDATE",
        tabla="coe_config",
        registro_id="default",
        datos_anteriores={k: anterior.get(k) for k in update_data.keys() if k in anterior},
        datos_nuevos=update_data,
        modulo="Alertas COE",
        request=request,
    )
    return {"message": "Configuración COE actualizada", "config": nueva_cfg, "updated": res.data[0] if res.data else None}


def _enriquecer_vigencia_en_lectura(alerta: Dict[str, Any], mostrar_pieza_grafica: bool, now_ar: Optional[datetime] = None) -> Dict[str, Any]:
    """
    Recalcula vigencia en memoria según hora de Corrientes para garantizar que nunca se
    muestre una alerta vencida como vigente, y oculta URLs de pieza gráfica si no está autorizada.
    """
    item = dict(alerta)
    inicio_dt = parse_iso_o_datetime_ar(item.get("inicio_at"))
    fin_dt = parse_iso_o_datetime_ar(item.get("fin_at"))
    estado_actual = item.get("estado_vigencia")

    if estado_actual != "cancelada":
        estado_recalc = calcular_estado_vigencia(
            inicio_at=inicio_dt,
            fin_at=fin_dt,
            estado_fuente=estado_actual,
            cancelada=False,
            now_ar=now_ar,
        )
        if estado_actual == "actualizada" and estado_recalc in ("vigente", "proxima"):
            item["estado_vigencia"] = "actualizada"
        else:
            item["estado_vigencia"] = estado_recalc

    item["pieza_grafica_autorizada"] = bool(mostrar_pieza_grafica)
    if not mostrar_pieza_grafica:
        item["pieza_grafica_url"] = None
        item["pieza_svg_url"] = None

    item["atribucion_oficial"] = "Fuente oficial: Comando Operativo de Emergencias (COE) — Gobierno de Corrientes"
    return item


def normalizar_payload_alerta(
    raw: Dict[str, Any],
    now_ar: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Valida, normaliza y enriquece una alerta (de HTML o del endpoint /importar)."""
    ahora = now_ar or datetime.now(TZ_ARGENTINA)
    nivel, nivel_label, color_hex = normalizar_nivel(raw.get("nivel", "informativa"))
    fenomeno = (raw.get("fenomeno") or "Alerta meteorológica").strip()

    raw_deptos = raw.get("departamentos_afectados") or []
    if isinstance(raw_deptos, str):
        departamentos = [d.strip() for d in raw_deptos.split(",") if d.strip()]
    else:
        departamentos = [str(d).strip() for d in raw_deptos if str(d).strip()]

    municipios_srnc, afecta_zona_srnc = mapear_departamentos_a_municipios_srnc(departamentos)

    emitida_dt = parse_iso_o_datetime_ar(raw.get("emitida_at"))
    inicio_dt = parse_iso_o_datetime_ar(raw.get("inicio_at"))
    fin_dt = parse_iso_o_datetime_ar(raw.get("fin_at"))

    url_oficial = (raw.get("url_oficial") or "").strip()
    codigo_raw = (raw.get("codigo_oficial") or "").strip()
    if not url_oficial:
        url_oficial = (
            f"https://coe.corrientes.gob.ar/a/{codigo_raw}"
            if codigo_raw
            else COE_SOURCE_URL
        )

    codigo = calcular_codigo_estable(
        codigo_oficial=codigo_raw or None,
        nivel=nivel,
        fenomeno=fenomeno,
        departamentos=departamentos,
        inicio_iso=inicio_dt.isoformat() if inicio_dt else None,
        fin_iso=fin_dt.isoformat() if fin_dt else None,
        url_oficial=url_oficial,
    )

    cancelada = bool(raw.get("cancelada")) or normalizar_clave_geo(raw.get("estado_vigencia") or "") == "cancelada"
    estado_vigencia = calcular_estado_vigencia(
        inicio_at=inicio_dt,
        fin_at=fin_dt,
        estado_fuente=raw.get("estado_vigencia"),
        cancelada=cancelada,
        now_ar=ahora,
    )
    es_historica = bool(raw.get("es_historica")) or estado_vigencia == "finalizada"
    titulo = (raw.get("titulo") or f"{nivel_label} — {fenomeno}").strip()[:240]
    texto_oficial = (raw.get("texto_oficial") or "").strip() or None

    hash_contenido = calcular_hash_contenido(
        nivel=nivel,
        fenomeno=fenomeno,
        departamentos=departamentos,
        inicio_iso=inicio_dt.isoformat() if inicio_dt else None,
        fin_iso=fin_dt.isoformat() if fin_dt else None,
        texto_oficial=texto_oficial,
        cancelada=cancelada,
    )

    alerta_norm = {
        "codigo_oficial": codigo,
        "institucion_emisora": (raw.get("institucion_emisora") or "COE Corrientes").strip(),
        "nivel": nivel,
        "nivel_label": nivel_label,
        "color_hex": raw.get("color_hex") or color_hex,
        "fenomeno": fenomeno,
        "titulo": titulo,
        "texto_oficial": texto_oficial,
        "departamentos_afectados": departamentos,
        "municipios_srnc_afectados": municipios_srnc,
        "afecta_zona_srnc": afecta_zona_srnc,
        "emitida_at": emitida_dt.isoformat() if emitida_dt else None,
        "inicio_at": inicio_dt.isoformat() if inicio_dt else None,
        "fin_at": fin_dt.isoformat() if fin_dt else None,
        "vigencia_texto": (raw.get("vigencia_texto") or "").strip() or None,
        "estado_vigencia": estado_vigencia,
        "estado_procesamiento": "publicada",
        "es_historica": es_historica,
        "url_oficial": url_oficial,
        "pieza_grafica_url": raw.get("pieza_grafica_url") or (f"{url_oficial}?descargar" if "/a/" in url_oficial else None),
        "pieza_svg_url": raw.get("pieza_svg_url") or (f"{url_oficial}?descargar=svg" if "/a/" in url_oficial else None),
        "hash_contenido": hash_contenido,
        "metadata": raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {},
    }
    alerta_norm["whatsapp_preview"] = construir_preview_whatsapp(alerta_norm)
    return alerta_norm


def _guardar_version(alerta_id: str, codigo_oficial: str, version: int, hash_contenido: str, snapshot: Dict[str, Any]) -> None:
    try:
        supabase.table("coe_alertas_versiones").insert({
            "alerta_id": alerta_id,
            "codigo_oficial": codigo_oficial,
            "version": version,
            "hash_contenido": hash_contenido,
            "snapshot": snapshot,
        }).execute()
    except Exception as exc:
        logger.warning(f"[COE] Error guardando versión {version} para {codigo_oficial}: {exc}")


def procesar_y_guardar_alerta(
    raw_alerta: Dict[str, Any],
    config: Dict[str, Any],
    modo_silencioso: bool = False,
    now_ar: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Pipeline idempotente por alerta:
      - Si no existe -> inserta versión 1.
      - Si existe con mismo hash -> actualiza solo `ultima_consulta_at` y vigencia sin notificar.
      - Si existe con hash distinto -> conserva historial en `coe_alertas_versiones`,
        incrementa versión y evalúa notificaciones si sigue vigente/próxima.
    """
    ahora = now_ar or datetime.now(TZ_ARGENTINA)
    ahora_iso = ahora.isoformat()
    norm = normalizar_payload_alerta(raw_alerta, now_ar=ahora)
    codigo = norm["codigo_oficial"]
    silencioso_efectivo = bool(modo_silencioso or raw_alerta.get("silencioso") or norm["es_historica"])

    existing_res = (
        supabase.table("coe_alertas")
        .select("*")
        .eq("codigo_oficial", codigo)
        .limit(1)
        .execute()
    )
    existing = existing_res.data[0] if existing_res.data else None

    if existing:
        if existing.get("hash_contenido") == norm["hash_contenido"]:
            # Sin cambios de contenido: solo refrescar última consulta y vigencia por paso del tiempo
            upd = {
                "ultima_consulta_at": ahora_iso,
                "updated_at": ahora_iso,
            }
            if existing.get("estado_vigencia") != "cancelada":
                if norm["estado_vigencia"] != existing.get("estado_vigencia"):
                    upd["estado_vigencia"] = norm["estado_vigencia"]
                    if norm["estado_vigencia"] == "finalizada":
                        upd["es_historica"] = True
            supabase.table("coe_alertas").update(upd).eq("id", existing["id"]).execute()
            return {
                "accion": "duplicada_omitida",
                "codigo_oficial": codigo,
                "alerta_id": existing["id"],
                "version": existing.get("version", 1),
                "push_enviados": 0,
                "motivo_push": "alerta_sin_cambios",
            }

        # Contenido actualizado por el COE -> crear nueva versión preservando la anterior
        nueva_version = int(existing.get("version") or 1) + 1
        nuevo_estado_vigencia = norm["estado_vigencia"]
        if nuevo_estado_vigencia in ("vigente", "proxima"):
            nuevo_estado_vigencia = "actualizada"

        update_payload = {
            **norm,
            "estado_vigencia": nuevo_estado_vigencia,
            "estado_procesamiento": existing.get("estado_procesamiento", "publicada"),
            "importacion_silenciosa": silencioso_efectivo,
            "version": nueva_version,
            "ultima_consulta_at": ahora_iso,
            "updated_at": ahora_iso,
        }
        if not norm["es_historica"] and nuevo_estado_vigencia not in ("finalizada", "cancelada"):
            update_payload["whatsapp_estado"] = "pendiente"

        upd_res = (
            supabase.table("coe_alertas")
            .update(update_payload)
            .eq("id", existing["id"])
            .execute()
        )
        alerta_guardada = upd_res.data[0] if upd_res.data else {**existing, **update_payload}
        _guardar_version(
            alerta_id=existing["id"],
            codigo_oficial=codigo,
            version=nueva_version,
            hash_contenido=norm["hash_contenido"],
            snapshot=norm,
        )

        autorizado_push, motivo_push = debe_enviar_push_automatico(
            alerta=alerta_guardada,
            config=config,
            es_nueva_o_actualizada=True,
            modo_silencioso=silencioso_efectivo,
            env_enabled=config.get("env_enabled"),
        )
        push_count = 0
        if autorizado_push:
            push_res = despachar_push_alerta(alerta_guardada, config)
            push_count = push_res.get("enviados", 0)

        return {
            "accion": "actualizada",
            "codigo_oficial": codigo,
            "alerta_id": existing["id"],
            "version": nueva_version,
            "push_enviados": push_count,
            "motivo_push": motivo_push,
        }

    # Alerta nueva
    insert_payload = {
        **norm,
        "importacion_silenciosa": silencioso_efectivo,
        "version": 1,
        "whatsapp_estado": "no_aplica" if (norm["es_historica"] or norm["estado_vigencia"] in ("finalizada", "cancelada")) else "pendiente",
        "primera_consulta_at": ahora_iso,
        "ultima_consulta_at": ahora_iso,
        "created_at": ahora_iso,
        "updated_at": ahora_iso,
    }
    ins_res = supabase.table("coe_alertas").insert(insert_payload).execute()
    alerta_creada = ins_res.data[0] if ins_res.data else insert_payload
    alerta_id = alerta_creada.get("id")

    if alerta_id:
        _guardar_version(
            alerta_id=alerta_id,
            codigo_oficial=codigo,
            version=1,
            hash_contenido=norm["hash_contenido"],
            snapshot=norm,
        )

    if norm["es_historica"]:
        return {
            "accion": "historica_silenciosa",
            "codigo_oficial": codigo,
            "alerta_id": alerta_id,
            "version": 1,
            "push_enviados": 0,
            "motivo_push": "importacion_silenciosa_o_historica",
        }

    autorizado_push, motivo_push = debe_enviar_push_automatico(
        alerta=alerta_creada,
        config=config,
        es_nueva_o_actualizada=True,
        modo_silencioso=silencioso_efectivo,
        env_enabled=config.get("env_enabled"),
    )
    push_count = 0
    if autorizado_push:
        push_res = despachar_push_alerta(alerta_creada, config)
        push_count = push_res.get("enviados", 0)

    return {
        "accion": "importada",
        "codigo_oficial": codigo,
        "alerta_id": alerta_id,
        "version": 1,
        "push_enviados": push_count,
        "motivo_push": motivo_push,
    }


def _iniciar_sync_log(source: str, modo_silencioso: bool) -> Optional[str]:
    try:
        res = supabase.table("coe_sync_logs").insert({
            "source": source,
            "modo_silencioso": bool(modo_silencioso),
            "status": "running",
        }).execute()
        return res.data[0]["id"] if res.data else None
    except Exception as exc:
        logger.error(f"[COE] Error creando coe_sync_logs: {exc}")
        return None


def _finalizar_sync_log(
    log_id: Optional[str],
    status_val: str,
    stats: Dict[str, int],
    duracion_ms: int,
    error_detail: Optional[str] = None,
) -> None:
    now_iso = datetime.now(TZ_ARGENTINA).isoformat()
    if log_id:
        try:
            supabase.table("coe_sync_logs").update({
                "status": status_val,
                "detectadas": stats.get("detectadas", 0),
                "importadas": stats.get("importadas", 0),
                "actualizadas": stats.get("actualizadas", 0),
                "duplicadas_omitidas": stats.get("duplicadas_omitidas", 0),
                "historicas_silenciosas": stats.get("historicas_silenciosas", 0),
                "push_enviados": stats.get("push_enviados", 0),
                "errores_count": stats.get("errores_count", 0),
                "error_detail": error_detail,
                "duracion_ms": duracion_ms,
                "finished_at": now_iso,
            }).eq("id", log_id).execute()
        except Exception as exc:
            logger.error(f"[COE] Error finalizando coe_sync_logs: {exc}")

    try:
        supabase.table("coe_config").upsert({
            "id": "default",
            "ultima_sincronizacion_at": now_iso,
            "ultimo_estado_sync": status_val,
            "ultimo_error": error_detail,
            "updated_at": now_iso,
        }, on_conflict="id").execute()
    except Exception as exc:
        logger.error(f"[COE] Error actualizando estado sync en coe_config: {exc}")


def _es_tabla_alertas_vacia() -> bool:
    try:
        res = supabase.table("coe_alertas").select("id").limit(1).execute()
        return not bool(res.data)
    except Exception:
        return False


def _hay_sync_en_curso_db(ventana_minutos: int = _SYNC_LOCK_WINDOW_MINUTES) -> bool:
    """Detecta si existe otra sincronización COE en estado 'running' dentro de la ventana activa."""
    try:
        corte = (datetime.now(TZ_ARGENTINA) - timedelta(minutes=ventana_minutos)).isoformat()
        res = (
            supabase.table("coe_sync_logs")
            .select("id, started_at, status")
            .eq("status", "running")
            .execute()
        )
        for row in (res.data or []):
            started = str(row.get("started_at") or "")
            if not started or started >= corte:
                return True
        return False
    except Exception as exc:
        logger.warning(f"[COE-LOCK] Error verificando coe_sync_logs running: {exc}")
        return False


def ejecutar_sincronizacion_coe(
    source: str = "make",
    silencioso: bool = False,
    incluir_historicas: bool = True,
    max_historicas: int = 20,
    fetch_detalles: bool = True,
    forzar_admin: bool = False,
) -> Dict[str, Any]:
    """
    Orquesta la sincronización completa contra `coe.corrientes.gob.ar/alertas`.
    Kill-switch absoluto: si `COE_INTEGRATION_ENABLED != 'true'`, bloquea SIEMPRE
    (incluyendo llamadas administrativas) sin hacer consultas HTTP ni escribir datos.
    Protegida además contra ejecuciones concurrentes (lock en memoria + verificación DB).
    """
    t0 = time.monotonic()
    config = obtener_config_coe()

    # 1. Kill-switch absoluto: nunca ejecuta HTTP/BD/Push cuando env_enabled=False
    if not config["env_enabled"]:
        return {
            "status": "blocked",
            "reason": "Kill-switch activo (COE_INTEGRATION_ENABLED=false): sincronización y consultas externas bloqueadas.",
            "env_enabled": False,
            "config_activo": config["activo"],
        }

    if not forzar_admin and not config["efectivamente_activo"]:
        return {
            "status": "skipped",
            "reason": "Integración COE desactivada en coe_config.",
            "env_enabled": config["env_enabled"],
            "config_activo": config["activo"],
        }

    # 2. Bloqueo anti-concurrencia (en proceso + verificación DB de ventana corta)
    if not _COE_SYNC_LOCK.acquire(blocking=False):
        return {
            "status": "skipped",
            "reason": "Sincronización COE ya en curso en este proceso (bloqueo anti-concurrencia).",
        }

    log_id: Optional[str] = None
    stats = {
        "detectadas": 0,
        "importadas": 0,
        "actualizadas": 0,
        "duplicadas_omitidas": 0,
        "historicas_silenciosas": 0,
        "push_enviados": 0,
        "errores_count": 0,
    }
    errores: List[str] = []

    try:
        if _hay_sync_en_curso_db():
            return {
                "status": "skipped",
                "reason": "Sincronización COE ya en curso en coe_sync_logs (bloqueo anti-concurrencia).",
            }

        es_bootstrap = _es_tabla_alertas_vacia()
        modo_silencioso_efectivo = bool(silencioso or es_bootstrap)
        log_id = _iniciar_sync_log(source=source, modo_silencioso=modo_silencioso_efectivo)

        consulta = consultar_fuente_coe(
            source_url=config.get("fuente_url") or COE_SOURCE_URL,
            incluir_historicas=incluir_historicas,
            max_historicas=max_historicas,
            fetch_detalles=fetch_detalles,
        )
        alertas_raw = consulta.get("alertas") or []
        stats["detectadas"] = len(alertas_raw)

        now_ar = datetime.now(TZ_ARGENTINA)
        for item in alertas_raw:
            try:
                r = procesar_y_guardar_alerta(
                    raw_alerta=item,
                    config=config,
                    modo_silencioso=modo_silencioso_efectivo,
                    now_ar=now_ar,
                )
                accion = r.get("accion")
                if accion == "importada":
                    stats["importadas"] += 1
                elif accion == "actualizada":
                    stats["actualizadas"] += 1
                elif accion == "duplicada_omitida":
                    stats["duplicadas_omitidas"] += 1
                elif accion == "historica_silenciosa":
                    stats["historicas_silenciosas"] += 1
                stats["push_enviados"] += int(r.get("push_enviados") or 0)
            except Exception as item_err:
                stats["errores_count"] += 1
                errores.append(f"{item.get('codigo_oficial', 'sin_codigo')}: {item_err}")
                logger.error(f"[COE-SYNC] Error procesando alerta: {item_err}")

        status_final = "partial" if stats["errores_count"] > 0 else "success"
        duracion_ms = int((time.monotonic() - t0) * 1000)
        err_str = "; ".join(errores[:5]) if errores else None
        _finalizar_sync_log(log_id, status_final, stats, duracion_ms, error_detail=err_str)

        return {
            "status": status_final,
            "bootstrap_silencioso": es_bootstrap,
            "modo_silencioso": modo_silencioso_efectivo,
            "duracion_ms": duracion_ms,
            **stats,
            "errores": errores[:10],
        }
    except Exception as exc:
        duracion_ms = int((time.monotonic() - t0) * 1000)
        stats["errores_count"] += 1
        _finalizar_sync_log(log_id, "error", stats, duracion_ms, error_detail=str(exc)[:500])
        logger.error(f"[COE-SYNC] Falla en sincronización COE: {exc}")
        raise HTTPException(status_code=502, detail=f"Error sincronizando fuente COE: {exc}")
    finally:
        _COE_SYNC_LOCK.release()


def importar_alertas_payload(
    alertas: List[CoeAlertaImportPayload],
    source: str = "make",
    silencioso: bool = False,
    forzar_admin: bool = False,
) -> Dict[str, Any]:
    """Importa una o varias alertas estructuradas (endpoint POST /api/v1/coe/alertas/importar)."""
    t0 = time.monotonic()
    config = obtener_config_coe()

    if not config["env_enabled"]:
        return {
            "status": "blocked",
            "reason": "Kill-switch activo (COE_INTEGRATION_ENABLED=false): importación bloqueada.",
            "env_enabled": False,
            "config_activo": config["activo"],
        }

    if not forzar_admin and not config["efectivamente_activo"]:
        return {
            "status": "skipped",
            "reason": "Integración COE desactivada en coe_config.",
            "env_enabled": config["env_enabled"],
            "config_activo": config["activo"],
        }

    log_id = _iniciar_sync_log(source=source, modo_silencioso=silencioso)
    stats = {
        "detectadas": len(alertas),
        "importadas": 0,
        "actualizadas": 0,
        "duplicadas_omitidas": 0,
        "historicas_silenciosas": 0,
        "push_enviados": 0,
        "errores_count": 0,
    }
    resultados: List[Dict[str, Any]] = []
    errores: List[str] = []
    now_ar = datetime.now(TZ_ARGENTINA)

    for payload in alertas:
        try:
            r = procesar_y_guardar_alerta(
                raw_alerta=payload.dict(),
                config=config,
                modo_silencioso=bool(silencioso or payload.silencioso),
                now_ar=now_ar,
            )
            resultados.append(r)
            accion = r.get("accion")
            if accion == "importada":
                stats["importadas"] += 1
            elif accion == "actualizada":
                stats["actualizadas"] += 1
            elif accion == "duplicada_omitida":
                stats["duplicadas_omitidas"] += 1
            elif accion == "historica_silenciosa":
                stats["historicas_silenciosas"] += 1
            stats["push_enviados"] += int(r.get("push_enviados") or 0)
        except Exception as exc:
            stats["errores_count"] += 1
            errores.append(str(exc))

    status_final = "partial" if stats["errores_count"] > 0 else "success"
    duracion_ms = int((time.monotonic() - t0) * 1000)
    _finalizar_sync_log(log_id, status_final, stats, duracion_ms, error_detail="; ".join(errores[:5]) or None)
    return {
        "status": status_final,
        "duracion_ms": duracion_ms,
        **stats,
        "resultados": resultados,
        "errores": errores[:10],
    }


def listar_alertas_publicas(
    municipio: Optional[str] = None,
    estado: Optional[str] = None,
    nivel: Optional[str] = None,
    solo_zona_srnc: bool = False,
    limit: int = 50,
    incluir_si_inactivo: bool = False,
) -> Dict[str, Any]:
    """
    Lista alertas COE para la sección 'COE / Alertas Oficiales' de la app.
    Muestra todas las alertas provinciales destacando cobertura SRNC; si el usuario
    filtra por un municipio SRNC específico, filtra por `municipios_srnc_afectados`.
    """
    config = obtener_config_coe()
    if not incluir_si_inactivo and not config["efectivamente_activo"]:
        return {
            "enabled": False,
            "mostrar_pieza_grafica": False,
            "ultima_sincronizacion_at": config.get("ultima_sincronizacion_at"),
            "alertas": [],
            "vigentes_count": 0,
            "vigentes_srnc_count": 0,
            "mapeo_cobertura_srnc": MAPEO_COBERTURA_SRNC_DOC,
        }

    res = (
        supabase.table("coe_alertas")
        .select("*")
        .eq("estado_procesamiento", "publicada")
        .order("inicio_at", desc=True)
        .limit(min(max(limit, 1), 150))
        .execute()
    )
    filas = res.data or []
    now_ar = datetime.now(TZ_ARGENTINA)
    mostrar_pieza = bool(config.get("mostrar_pieza_grafica", False))
    enriquecidas = [_enriquecer_vigencia_en_lectura(f, mostrar_pieza, now_ar=now_ar) for f in filas]

    # Filtrado opcional por municipio SRNC (exacto normalizado)
    if municipio and municipio.strip() and normalizar_clave_geo(municipio) != "otros":
        clave_mun = normalizar_clave_geo(municipio)
        enriquecidas = [
            a for a in enriquecidas
            if any(normalizar_clave_geo(m) == clave_mun for m in (a.get("municipios_srnc_afectados") or []))
        ]

    if solo_zona_srnc:
        enriquecidas = [a for a in enriquecidas if a.get("afecta_zona_srnc")]

    if nivel and nivel.strip():
        n_slug, _, _ = normalizar_nivel(nivel)
        enriquecidas = [a for a in enriquecidas if a.get("nivel") == n_slug]

    vigentes_activas = [a for a in enriquecidas if a.get("estado_vigencia") in ("vigente", "proxima", "actualizada")]
    vigentes_srnc = [a for a in vigentes_activas if a.get("afecta_zona_srnc")]

    if estado == "vigentes":
        enriquecidas = vigentes_activas
    elif estado == "finalizadas":
        enriquecidas = [a for a in enriquecidas if a.get("estado_vigencia") in ("finalizada", "cancelada")]

    # Orden de prioridad: activas SRNC primero, luego activas provinciales por severidad, luego finalizadas desc
    orden_nivel = {"roja": 0, "naranja": 1, "amarilla": 2, "verde": 3, "informativa": 4}
    enriquecidas.sort(
        key=lambda a: (
            0 if a.get("estado_vigencia") in ("vigente", "actualizada") else (1 if a.get("estado_vigencia") == "proxima" else 2),
            0 if a.get("afecta_zona_srnc") else 1,
            orden_nivel.get(a.get("nivel", "informativa"), 5),
            str(a.get("inicio_at") or ""),
        )
    )

    return {
        "enabled": True,
        "mostrar_pieza_grafica": mostrar_pieza,
        "ultima_sincronizacion_at": config.get("ultima_sincronizacion_at"),
        "vigentes_count": len(vigentes_activas),
        "vigentes_srnc_count": len(vigentes_srnc),
        "alertas": enriquecidas,
        "mapeo_cobertura_srnc": MAPEO_COBERTURA_SRNC_DOC,
    }


def obtener_alerta_publica_por_codigo(codigo_oficial: str, permitir_si_inactivo: bool = False) -> Dict[str, Any]:
    """Obtiene una alerta COE por su código oficial + historial de versiones."""
    config = obtener_config_coe()
    if not permitir_si_inactivo and not config["efectivamente_activo"]:
        raise HTTPException(status_code=404, detail="Módulo COE desactivado.")

    res = (
        supabase.table("coe_alertas")
        .select("*")
        .eq("codigo_oficial", codigo_oficial.strip().upper())
        .limit(1)
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="Alerta COE no encontrada.")

    alerta = res.data[0]
    if not permitir_si_inactivo and alerta.get("estado_procesamiento") != "publicada":
        raise HTTPException(status_code=404, detail="Alerta COE no disponible.")

    enriquecida = _enriquecer_vigencia_en_lectura(
        alerta,
        mostrar_pieza_grafica=bool(config.get("mostrar_pieza_grafica", False)),
    )

    ver_res = (
        supabase.table("coe_alertas_versiones")
        .select("version, hash_contenido, snapshot, created_at")
        .eq("alerta_id", alerta["id"])
        .order("version", desc=True)
        .execute()
    )

    return {
        "alerta": enriquecida,
        "versiones": ver_res.data or [],
        "mapeo_cobertura_srnc": MAPEO_COBERTURA_SRNC_DOC,
    }


def obtener_resumen_admin_coe() -> Dict[str, Any]:
    """Retorna panel completo de administración COE (config, alertas, logs, trazabilidad)."""
    config = obtener_config_coe()
    now_ar = datetime.now(TZ_ARGENTINA)

    alertas_res = (
        supabase.table("coe_alertas")
        .select("*")
        .order("created_at", desc=True)
        .limit(60)
        .execute()
    )
    alertas = [
        _enriquecer_vigencia_en_lectura(a, mostrar_pieza_grafica=True, now_ar=now_ar)
        for a in (alertas_res.data or [])
    ]

    sync_res = (
        supabase.table("coe_sync_logs")
        .select("*")
        .order("started_at", desc=True)
        .limit(25)
        .execute()
    )
    notif_res = (
        supabase.table("coe_notificaciones_log")
        .select("*")
        .order("created_at", desc=True)
        .limit(40)
        .execute()
    )

    vigentes = [a for a in alertas if a.get("estado_vigencia") in ("vigente", "proxima", "actualizada") and a.get("estado_procesamiento") == "publicada"]
    vigentes_srnc = [a for a in vigentes if a.get("afecta_zona_srnc")]

    return {
        "config": config,
        "stats": {
            "total_alertas": len(alertas),
            "publicadas": sum(1 for a in alertas if a.get("estado_procesamiento") == "publicada"),
            "vigentes": len(vigentes),
            "vigentes_zona_srnc": len(vigentes_srnc),
            "whatsapp_pendientes": sum(1 for a in alertas if a.get("whatsapp_estado") == "pendiente" and not a.get("es_historica")),
        },
        "alertas": alertas,
        "sync_logs": sync_res.data or [],
        "notificaciones_log": notif_res.data or [],
        "mapeo_cobertura_srnc": MAPEO_COBERTURA_SRNC_DOC,
    }


_MAPA_ACCION_WHATSAPP_ESTADO: Dict[str, str] = {
    "aprobar_para_prueba": "aprobado_para_prueba",
    "rechazar": "rechazado",
    "pendiente": "pendiente",
}


def revisar_whatsapp_alerta_admin(
    alerta_id: str,
    dto: CoeWhatsappRevisionDTO,
    admin_user: Any,
    request: Request,
    background_tasks: BackgroundTasks,
) -> Dict[str, Any]:
    """Aprueba para prueba, rechaza o vuelve a pendiente el texto WhatsApp de una alerta."""
    res = supabase.table("coe_alertas").select("*").eq("id", alerta_id).limit(1).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Alerta COE no encontrada.")
    alerta = res.data[0]

    nuevo_estado = _MAPA_ACCION_WHATSAPP_ESTADO.get(dto.accion)
    if not nuevo_estado:
        raise HTTPException(status_code=400, detail=f"Acción WhatsApp inválida: {dto.accion}")

    update_data: Dict[str, Any] = {
        "whatsapp_estado": nuevo_estado,
        "whatsapp_aprobado_por": str(admin_user.id),
        "whatsapp_aprobado_at": datetime.now(TZ_ARGENTINA).isoformat(),
        "updated_at": datetime.now(TZ_ARGENTINA).isoformat(),
    }
    if dto.mensaje_personalizado is not None:
        update_data["whatsapp_preview"] = dto.mensaje_personalizado.strip()

    try:
        upd = supabase.table("coe_alertas").update(update_data).eq("id", alerta_id).execute()
    except Exception as exc:
        logger.error(f"[COE-WA] Error actualizando estado WhatsApp de alerta {alerta_id}: {exc}")
        raise HTTPException(status_code=500, detail="Error actualizando revisión WhatsApp en base de datos.")

    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=admin_user.id,
        email_usuario=admin_user.email,
        rol_usuario="ADMIN",
        accion="UPDATE_WHATSAPP_COE",
        tabla="coe_alertas",
        registro_id=alerta_id,
        datos_anteriores={"whatsapp_estado": alerta.get("whatsapp_estado")},
        datos_nuevos={"whatsapp_estado": nuevo_estado},
        modulo="Alertas COE",
        request=request,
    )
    return {"message": f"Estado WhatsApp actualizado a '{nuevo_estado}'.", "alerta": upd.data[0] if upd.data else alerta}


def cambiar_visibilidad_alerta_admin(
    alerta_id: str,
    nuevo_estado: str,
    admin_user: Any,
    request: Request,
    background_tasks: BackgroundTasks,
) -> Dict[str, Any]:
    """Permite al administrador publicar u ocultar una alerta COE manualmente."""
    res = supabase.table("coe_alertas").select("*").eq("id", alerta_id).limit(1).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Alerta COE no encontrada.")
    alerta = res.data[0]

    upd = (
        supabase.table("coe_alertas")
        .update({
            "estado_procesamiento": nuevo_estado,
            "updated_at": datetime.now(TZ_ARGENTINA).isoformat(),
        })
        .eq("id", alerta_id)
        .execute()
    )
    background_tasks.add_task(
        registrar_auditoria,
        usuario_id=admin_user.id,
        email_usuario=admin_user.email,
        rol_usuario="ADMIN",
        accion="UPDATE_VISIBILIDAD_COE",
        tabla="coe_alertas",
        registro_id=alerta_id,
        datos_anteriores={"estado_procesamiento": alerta.get("estado_procesamiento")},
        datos_nuevos={"estado_procesamiento": nuevo_estado},
        modulo="Alertas COE",
        request=request,
    )
    return {"message": f"Alerta actualizada a '{nuevo_estado}'.", "alerta": upd.data[0] if upd.data else alerta}


def limpiar_datos_antiguos_coe(
    dias_sync_logs: Optional[int] = None,
    dias_notificaciones_log: Optional[int] = None,
    dias_alertas: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Depura automáticamente registros antiguos del módulo COE:
      - coe_sync_logs: > 30 días (default, configurable vía COE_RETENTION_SYNC_LOGS_DAYS)
      - coe_notificaciones_log: > 90 días (default, configurable vía COE_RETENTION_NOTIF_LOGS_DAYS)
      - coe_alertas (+ versiones por ON DELETE CASCADE): solo alertas vencidas/finalizadas u ocultas
        con más de 90 días (default, configurable vía COE_RETENTION_ALERTAS_DAYS).
        Nunca borra alertas vigentes ni recientes (< 90 días) para evitar re-importaciones.
    """
    ret_sync = max(1, int(dias_sync_logs if dias_sync_logs is not None else os.getenv("COE_RETENTION_SYNC_LOGS_DAYS", "30")))
    ret_notif = max(1, int(dias_notificaciones_log if dias_notificaciones_log is not None else os.getenv("COE_RETENTION_NOTIF_LOGS_DAYS", "90")))
    ret_alertas = max(30, int(dias_alertas if dias_alertas is not None else os.getenv("COE_RETENTION_ALERTAS_DAYS", "90")))

    now_ar = datetime.now(TZ_ARGENTINA)
    cutoff_sync = (now_ar - timedelta(days=ret_sync)).isoformat()
    cutoff_notif = (now_ar - timedelta(days=ret_notif)).isoformat()
    cutoff_alertas = (now_ar - timedelta(days=ret_alertas)).isoformat()

    sync_deleted = 0
    notif_deleted = 0
    alertas_deleted = 0

    # 1. Logs técnicos de sincronización (Make cada 15 min)
    try:
        res_sync = supabase.table("coe_sync_logs").delete().lt("started_at", cutoff_sync).execute()
        sync_deleted = len(res_sync.data or [])
    except Exception as exc:
        logger.error(f"[COE-CLEANUP] Error depurando coe_sync_logs: {exc}")

    # 2. Logs de notificaciones COE enviadas/omitidas
    try:
        res_notif = supabase.table("coe_notificaciones_log").delete().lt("created_at", cutoff_notif).execute()
        notif_deleted = len(res_notif.data or [])
    except Exception as exc:
        logger.error(f"[COE-CLEANUP] Error depurando coe_notificaciones_log: {exc}")

    # 3A. Alertas COE cuya fecha de fin expiró hace más de ret_alertas días (cascade borra versiones/logs hijos)
    try:
        res_a1 = supabase.table("coe_alertas").delete().lt("fin_at", cutoff_alertas).execute()
        alertas_deleted += len(res_a1.data or [])
    except Exception as exc:
        logger.error(f"[COE-CLEANUP] Error depurando coe_alertas por fin_at: {exc}")

    # 3B. Alertas COE sin fin_at pero ya finalizadas/canceladas u ocultas hace más de ret_alertas días
    try:
        res_a2 = (
            supabase.table("coe_alertas")
            .delete()
            .is_("fin_at", "null")
            .lt("updated_at", cutoff_alertas)
            .or_("estado_vigencia.in.(finalizada,cancelada),estado_procesamiento.eq.oculta")
            .execute()
        )
        alertas_deleted += len(res_a2.data or [])
    except Exception as exc:
        logger.error(f"[COE-CLEANUP] Error depurando coe_alertas sin fin_at: {exc}")

    logger.info(
        f"[COE-CLEANUP] Completado: sync_logs={sync_deleted} (>{ret_sync}d), "
        f"notif_logs={notif_deleted} (>{ret_notif}d), alertas={alertas_deleted} (>{ret_alertas}d)."
    )
    return {
        "sync_logs_eliminados": sync_deleted,
        "notificaciones_log_eliminadas": notif_deleted,
        "alertas_eliminadas": alertas_deleted,
        "retencion_dias": {
            "sync_logs": ret_sync,
            "notificaciones_log": ret_notif,
            "alertas": ret_alertas,
        },
    }
