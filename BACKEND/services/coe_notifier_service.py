"""
Servicio de notificaciones Push y pruebas controladas de WhatsApp para alertas COE.

Reglas estrictas de seguridad y aislamiento (endurecimiento Etapa 1):
  - Kill-switch absoluto: si `COE_INTEGRATION_ENABLED != 'true'`, bloquea CUALQUIER
    envío Push o WhatsApp (incluidos los endpoints de prueba).
  - Reutiliza `enviar_notificacion_push_inapp` (push_service.py) y `enviar_whatsapp`
    (whatsapp_service.py) SIN modificar dichos módulos ni sus flujos actuales.
  - Idempotencia atómica Push: reserva el registro con `estado_envio='reservado'`
    en `coe_notificaciones_log` ANTES de llamar a FCM (amparado por el índice único
    parcial `uq_coe_notif_push_socio_activo`), promoviendo a `'enviado'` si tiene éxito
    o marcando `'fallido'` ante excepción para permitir reintentos controlados.
  - WhatsApp Etapa 1: exige `whatsapp_modo='aprobacion_manual'`, número autorizado
    configurado, coincidencia exacta de dígitos normalizados con el destinatario y
    aprobación manual previa (`whatsapp_estado` en `aprobado_para_prueba` o `prueba_enviada`).
    NO existen envíos masivos automáticos a socios en esta etapa.
"""

import logging
import os
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from core.config import ESTADOS_ACTIVOS, TZ_ARGENTINA
from core.database import supabase
from services.coe_extractor_service import normalizar_clave_geo, normalizar_municipio_srnc_usuario
from services.push_service import enviar_notificacion_push_inapp
from services.whatsapp_service import enviar_whatsapp

logger = logging.getLogger(__name__)

_EMOJI_NIVEL = {
    "roja": "🔴",
    "naranja": "🟠",
    "amarilla": "🟡",
    "verde": "🟢",
    "informativa": "ℹ️",
}

ESTADOS_WHATSAPP_APROBADOS_PRUEBA = ("aprobado_para_prueba", "prueba_enviada")


def _env_coe_enabled() -> bool:
    return os.getenv("COE_INTEGRATION_ENABLED", "false").strip().lower() == "true"


def normalizar_digitos_telefono_ar(telefono: Optional[str]) -> str:
    """
    Normaliza un teléfono argentino a dígitos canónicos (`549` + 10 dígitos locales cuando aplica)
    para comparación exacta entre el número solicitado y el número autorizado.
    """
    digitos = "".join(ch for ch in (telefono or "") if ch.isdigit())
    if not digitos:
        return ""
    if digitos.startswith("00"):
        digitos = digitos[2:]
    if digitos.startswith("0") and len(digitos) == 11:
        digitos = digitos[1:]
    if len(digitos) == 10:
        return f"549{digitos}"
    if len(digitos) == 12 and digitos.startswith("15"):
        return f"549{digitos[2:]}"
    if len(digitos) == 12 and digitos.startswith("54") and not digitos.startswith("549"):
        return f"549{digitos[2:]}"
    return digitos


def resolver_numero_prueba_autorizado(config: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """
    Obtiene el número único autorizado para pruebas WhatsApp.
    Prioriza variable de entorno `COE_WHATSAPP_TEST_NUMBER`; si no existe, usa
    `coe_config.whatsapp_numero_prueba`.
    """
    env_num = (os.getenv("COE_WHATSAPP_TEST_NUMBER") or "").strip()
    if env_num:
        return env_num
    cfg_num = ((config or {}).get("whatsapp_numero_prueba") or "").strip()
    return cfg_num or None


def validar_prueba_whatsapp_autorizada(
    alerta: Dict[str, Any],
    config: Dict[str, Any],
    numero_destino: str,
) -> Tuple[bool, int, str, Optional[str]]:
    """
    Valida estrictamente todas las condiciones de seguridad antes de enviar un
    WhatsApp de prueba controlada.

    Retorna `(autorizado, http_status_si_rechaza, motivo, numero_autorizado_normalizado)`.
    """
    if not _env_coe_enabled():
        return (
            False,
            403,
            "Kill-switch activo (COE_INTEGRATION_ENABLED=false): envío WhatsApp bloqueado.",
            None,
        )

    if (config or {}).get("whatsapp_modo") != "aprobacion_manual":
        return (
            False,
            403,
            "El canal WhatsApp COE no está en modo 'aprobacion_manual'. Envío de prueba bloqueado.",
            None,
        )

    numero_autorizado = resolver_numero_prueba_autorizado(config)
    if not numero_autorizado:
        return (
            False,
            400,
            "No hay un número autorizado configurado para pruebas WhatsApp (coe_config o COE_WHATSAPP_TEST_NUMBER).",
            None,
        )

    norm_autorizado = normalizar_digitos_telefono_ar(numero_autorizado)
    norm_solicitado = normalizar_digitos_telefono_ar(numero_destino)
    if not norm_autorizado or not norm_solicitado or norm_solicitado != norm_autorizado:
        return (
            False,
            403,
            "Destinatario rechazado: el número destino no coincide exactamente con el número autorizado para pruebas.",
            None,
        )

    estado_wa = alerta.get("whatsapp_estado")
    if estado_wa not in ESTADOS_WHATSAPP_APROBADOS_PRUEBA:
        return (
            False,
            400,
            f"Aprobación manual obligatoria: la alerta está en estado '{estado_wa}'. Debe estar en 'aprobado_para_prueba' antes de enviar la prueba.",
            None,
        )

    return True, 200, "autorizado", norm_autorizado


def enmascarar_telefono(telefono: str) -> str:
    """Enmascara teléfono para logs auditables sin exponer datos personales."""
    digitos = "".join(ch for ch in (telefono or "") if ch.isdigit())
    if len(digitos) <= 4:
        return "***"
    return f"***{digitos[-4:]}"


def construir_mensaje_push(alerta: Dict[str, Any]) -> Tuple[str, str]:
    """Construye título y cuerpo concisos para notificación Push + In-App."""
    nivel = alerta.get("nivel", "informativa")
    emoji = _EMOJI_NIVEL.get(nivel, "⚠️")
    nivel_label = alerta.get("nivel_label") or f"Alerta {nivel.capitalize()}"
    fenomeno = alerta.get("fenomeno") or "Emergencia meteorológica"
    municipios_srnc = alerta.get("municipios_srnc_afectados") or []
    deptos = alerta.get("departamentos_afectados") or []

    titulo = f"{emoji} {nivel_label} COE — {fenomeno}"[:100]

    if municipios_srnc:
        zona_txt = f"Zona SRNC: {', '.join(municipios_srnc)}."
    elif deptos:
        zona_txt = f"Departamentos: {', '.join(deptos[:5])}" + ("..." if len(deptos) > 5 else ".")
    else:
        zona_txt = "Consultá el aviso oficial del COE Corrientes."

    vigencia = alerta.get("vigencia_texto")
    cuerpo = f"{zona_txt} {vigencia}".strip() if vigencia else zona_txt
    return titulo, cuerpo[:240]


def construir_preview_whatsapp(alerta: Dict[str, Any]) -> str:
    """Genera el texto oficial de vista previa para aprobación administrativa en WhatsApp."""
    nivel = alerta.get("nivel", "informativa")
    emoji = _EMOJI_NIVEL.get(nivel, "⚠️")
    nivel_label = (alerta.get("nivel_label") or f"Alerta {nivel.capitalize()}").upper()
    fenomeno = alerta.get("fenomeno") or "Alerta meteorológica"
    codigo = alerta.get("codigo_oficial") or ""
    deptos = alerta.get("departamentos_afectados") or []
    municipios_srnc = alerta.get("municipios_srnc_afectados") or []
    vigencia = alerta.get("vigencia_texto") or "Consultar vigencia en fuente oficial"
    url_oficial = alerta.get("url_oficial") or "https://coe.corrientes.gob.ar/alertas"

    lineas = [
        f"{emoji} *{nivel_label} — COE CORRIENTES*",
        f"*Fenómeno:* {fenomeno}",
    ]
    if codigo:
        lineas.append(f"*Reporte oficial:* {codigo}")
    if municipios_srnc:
        lineas.append(f"*Cobertura SRNC alcanzada:* {', '.join(municipios_srnc)}")
    if deptos:
        lineas.append(f"*Departamentos informados:* {', '.join(deptos)}")
    else:
        lineas.append("*Área:* Consultar detalle en el aviso oficial")
    lineas.append(f"*Vigencia:* {vigencia}")
    if alerta.get("texto_oficial"):
        lineas.append(f"\n{alerta['texto_oficial']}")
    lineas.append(
        "\nFuente oficial: Comando Operativo de Emergencias (COE) Corrientes.\n"
        f"Ver aviso completo: {url_oficial}\n\n"
        "_Difusión institucional — Sociedad Rural del Norte de Corrientes_"
    )
    return "\n".join(lineas)


def debe_enviar_push_automatico(
    alerta: Dict[str, Any],
    config: Dict[str, Any],
    es_nueva_o_actualizada: bool,
    modo_silencioso: bool = False,
    env_enabled: Optional[bool] = None,
) -> Tuple[bool, str]:
    """
    Evalúa todas las reglas de autorización antes de disparar un Push automático.
    """
    flag_env = env_enabled if env_enabled is not None else _env_coe_enabled()
    if not flag_env:
        return False, "feature_flag_env_desactivado"
    if not config.get("activo", False):
        return False, "integracion_coe_inactiva_en_config"
    if config.get("notificaciones_pausadas", False):
        return False, "notificaciones_pausadas"
    if modo_silencioso or alerta.get("es_historica") or alerta.get("importacion_silenciosa"):
        return False, "importacion_silenciosa_o_historica"
    if not es_nueva_o_actualizada:
        return False, "alerta_sin_cambios"
    if alerta.get("estado_procesamiento") != "publicada":
        return False, "alerta_no_publicada"
    if alerta.get("estado_vigencia") in ("finalizada", "cancelada"):
        return False, f"estado_vigencia_{alerta.get('estado_vigencia')}"

    nivel = alerta.get("nivel", "informativa")
    nivel_permitido = (
        (nivel == "roja" and bool(config.get("push_roja", True)))
        or (nivel == "naranja" and bool(config.get("push_naranja", True)))
        or (nivel == "amarilla" and bool(config.get("push_amarilla", False)))
    )
    if not nivel_permitido:
        return False, f"nivel_{nivel}_sin_push_habilitado"

    if config.get("solo_push_zona_srnc", True) and not alerta.get("afecta_zona_srnc", False):
        return False, "fuera_de_cobertura_srnc"

    return True, "autorizado"


def _ya_notificado_o_reservado_push(alerta_id: str, version: int, usuario_id: str) -> bool:
    """Verifica si ya existe un envío `'enviado'` o `'reservado'` para alerta + versión + usuario."""
    try:
        res = (
            supabase.table("coe_notificaciones_log")
            .select("id, estado_envio")
            .eq("alerta_id", alerta_id)
            .eq("version", version)
            .eq("canal", "push")
            .eq("usuario_id", usuario_id)
            .execute()
        )
        return any(r.get("estado_envio") in ("reservado", "enviado") for r in (res.data or []))
    except Exception as exc:
        logger.error(f"[COE-PUSH] Error verificando idempotencia push: {exc}")
        # Fail-closed ante error de lectura de idempotencia para evitar envíos duplicados
        return True


def _reservar_notificacion_push(
    alerta_id: str,
    codigo_oficial: str,
    version: int,
    usuario_id: str,
    municipio_match: Optional[str],
) -> Optional[str]:
    """
    Inserta una fila `'reservado'` ANTES de enviar el Push.
    Si otra corrida concurrente ya reservó o envió (índice único `uq_coe_notif_push_socio_activo`),
    retorna None y evita el doble envío.
    """
    if _ya_notificado_o_reservado_push(alerta_id, version, usuario_id):
        return None
    try:
        res = supabase.table("coe_notificaciones_log").insert({
            "alerta_id": alerta_id,
            "codigo_oficial": codigo_oficial,
            "version": int(version or 1),
            "canal": "push",
            "destinatario_tipo": "socio",
            "usuario_id": usuario_id,
            "municipio_match": municipio_match,
            "estado_envio": "reservado",
            "motivo": "reserva_previa_envio_push",
        }).execute()
        return res.data[0]["id"] if res.data else None
    except Exception as exc:
        err_l = str(exc).lower()
        if any(tok in err_l for tok in ("23505", "duplicate", "unique")):
            logger.info(f"[COE-PUSH] Colisión concurrente bloqueada por índice único para {codigo_oficial}/{usuario_id}")
            return None
        logger.error(f"[COE-PUSH] Error reservando notificación push (abortando envío por seguridad): {exc}")
        return None


def _actualizar_estado_reserva(reserva_id: str, estado_envio: str, motivo: str) -> None:
    try:
        supabase.table("coe_notificaciones_log").update({
            "estado_envio": estado_envio,
            "motivo": motivo[:300],
        }).eq("id", reserva_id).execute()
    except Exception as exc:
        logger.error(f"[COE-LOG] Error actualizando estado '{estado_envio}' en reserva {reserva_id}: {exc}")


def _registrar_log_notificacion(
    alerta_id: str,
    codigo_oficial: str,
    version: int,
    canal: str,
    destinatario_tipo: str,
    estado_envio: str,
    usuario_id: Optional[str] = None,
    telefono_enmascarado: Optional[str] = None,
    municipio_match: Optional[str] = None,
    motivo: Optional[str] = None,
    ejecutado_por: Optional[str] = None,
) -> None:
    try:
        supabase.table("coe_notificaciones_log").insert({
            "alerta_id": alerta_id,
            "codigo_oficial": codigo_oficial,
            "version": int(version or 1),
            "canal": canal,
            "destinatario_tipo": destinatario_tipo,
            "usuario_id": usuario_id,
            "telefono_enmascarado": telefono_enmascarado,
            "municipio_match": municipio_match,
            "estado_envio": estado_envio,
            "motivo": motivo,
            "ejecutado_por": ejecutado_por,
        }).execute()
    except Exception as exc:
        logger.error(f"[COE-LOG] No se pudo registrar log de notificación COE: {exc}")


def despachar_push_alerta(alerta: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Envía notificaciones push reutilizando `enviar_notificacion_push_inapp`,
    con kill-switch absoluto y reserva atómica previa en `coe_notificaciones_log`.
    """
    if not _env_coe_enabled() or not config.get("activo", False):
        return {"enviados": 0, "omitidos": 0, "fallidos": 0, "blocked": True}

    alerta_id = alerta["id"]
    codigo = alerta["codigo_oficial"]
    version = int(alerta.get("version") or 1)
    municipios_objetivo = alerta.get("municipios_srnc_afectados") or []
    claves_objetivo = {normalizar_clave_geo(m) for m in municipios_objetivo if m}

    try:
        # Alertas climáticas críticas alcanzan a perfiles en ESTADOS_ACTIVOS (APROBADO y RESTRINGIDO),
        # manteniendo excluidos a PENDIENTE, SUSPENDIDO y RECHAZADO.
        res_users = (
            supabase.table("profiles")
            .select("id, municipio, rol, estado")
            .in_("estado", list(ESTADOS_ACTIVOS))
            .execute()
        )
        usuarios = res_users.data or []
    except Exception as exc:
        logger.error(f"[COE-PUSH] Error consultando profiles: {exc}")
        return {"enviados": 0, "omitidos": 0, "fallidos": 1, "error": str(exc)}

    solo_srnc = bool(config.get("solo_push_zona_srnc", True))
    titulo, mensaje = construir_mensaje_push(alerta)
    link_url = f"/alertas-coe/{codigo}"

    enviados = 0
    omitidos = 0
    fallidos = 0

    for u in usuarios:
        uid = u.get("id")
        if not uid:
            continue

        mun_usuario = (u.get("municipio") or "").strip()
        if solo_srnc:
            clave_mun = normalizar_municipio_srnc_usuario(mun_usuario)
            if not clave_mun or clave_mun not in claves_objetivo:
                continue

        # 1. Reservar ANTES de enviar (protegido por índice único uq_coe_notif_push_socio_activo)
        reserva_id = _reservar_notificacion_push(
            alerta_id=alerta_id,
            codigo_oficial=codigo,
            version=version,
            usuario_id=uid,
            municipio_match=mun_usuario or None,
        )
        if not reserva_id:
            omitidos += 1
            continue

        # 2. Enviar Push y promover reserva a 'enviado' o marcar 'fallido' para permitir reintento
        try:
            enviar_notificacion_push_inapp(
                usuario_id=uid,
                titulo=titulo,
                mensaje=mensaje,
                link_url=link_url,
                tipo="alerta_coe",
            )
            _actualizar_estado_reserva(reserva_id, "enviado", "push_automatico_nivel_habilitado")
            enviados += 1
        except Exception as err:
            fallidos += 1
            _actualizar_estado_reserva(reserva_id, "fallido", str(err))

    if enviados > 0:
        try:
            supabase.table("coe_alertas").update({
                "push_enviado": True,
                "push_enviado_at": datetime.now(TZ_ARGENTINA).isoformat(),
            }).eq("id", alerta_id).execute()
        except Exception as upd_err:
            logger.error(f"[COE-PUSH] Error actualizando push_enviado en coe_alertas: {upd_err}")

    return {"enviados": enviados, "omitidos": omitidos, "fallidos": fallidos}


def enviar_push_prueba_admin(
    admin_user_id: str,
    alerta: Optional[Dict[str, Any]] = None,
    titulo_custom: Optional[str] = None,
    mensaje_custom: Optional[str] = None,
) -> Dict[str, Any]:
    """Envía una notificación Push de prueba ÚNICAMENTE al administrador autenticado (bloqueada si kill-switch=false)."""
    if not _env_coe_enabled():
        return {
            "ok": False,
            "blocked": True,
            "reason": "Kill-switch activo (COE_INTEGRATION_ENABLED=false): prueba Push bloqueada.",
        }

    if alerta:
        titulo_base, mensaje_base = construir_mensaje_push(alerta)
        titulo = titulo_custom or f"[PRUEBA] {titulo_base}"
        mensaje = mensaje_custom or mensaje_base
        link_url = f"/alertas-coe/{alerta['codigo_oficial']}"
    else:
        titulo = titulo_custom or "🔔 [PRUEBA] Alerta COE Corrientes"
        mensaje = mensaje_custom or "Prueba controlada de notificación Push del módulo COE (solo administrador)."
        link_url = "/eventos"

    enviar_notificacion_push_inapp(
        usuario_id=admin_user_id,
        titulo=titulo,
        mensaje=mensaje,
        link_url=link_url,
        tipo="alerta_coe_prueba",
    )

    if alerta and alerta.get("id"):
        _registrar_log_notificacion(
            alerta_id=alerta["id"],
            codigo_oficial=alerta["codigo_oficial"],
            version=int(alerta.get("version") or 1),
            canal="push",
            destinatario_tipo="admin_prueba",
            estado_envio="enviado",
            usuario_id=admin_user_id,
            motivo="prueba_controlada_admin",
            ejecutado_por=admin_user_id,
        )

    return {"ok": True, "titulo": titulo, "mensaje": mensaje, "destinatario": "admin_autenticado"}


def enviar_whatsapp_prueba_autorizada(
    alerta: Dict[str, Any],
    config: Dict[str, Any],
    numero_destino: str,
    admin_user_id: str,
    mensaje_personalizado: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Etapa 1 — WhatsApp controlado con doble validación estricta:
      - Kill-switch COE_INTEGRATION_ENABLED=true
      - whatsapp_modo == 'aprobacion_manual'
      - Número destino coincide exactamente (dígitos normalizados) con número autorizado
      - Alerta en estado 'aprobado_para_prueba' o 'prueba_enviada'
    """
    autorizado, status_code, motivo, numero_canonico = validar_prueba_whatsapp_autorizada(
        alerta=alerta,
        config=config,
        numero_destino=numero_destino,
    )
    if not autorizado or not numero_canonico:
        return {
            "ok": False,
            "blocked": True,
            "status_code": status_code,
            "reason": motivo,
            "codigo_oficial": alerta.get("codigo_oficial"),
        }

    texto = (mensaje_personalizado or "").strip() or alerta.get("whatsapp_preview") or construir_preview_whatsapp(alerta)
    prefijo = "🧪 *[PRUEBA CONTROLADA COE — SOLO DESTINATARIO AUTORIZADO]*\n\n"
    mensaje_final = texto if texto.startswith("🧪") else f"{prefijo}{texto}"

    resultado = enviar_whatsapp(numero_canonico, mensaje_final)
    enmascarado = enmascarar_telefono(numero_canonico)
    ok = bool(resultado)

    _registrar_log_notificacion(
        alerta_id=alerta["id"],
        codigo_oficial=alerta["codigo_oficial"],
        version=int(alerta.get("version") or 1),
        canal="whatsapp_prueba",
        destinatario_tipo="numero_prueba",
        estado_envio="enviado" if ok else "fallido",
        telefono_enmascarado=enmascarado,
        motivo="envio_prueba_controlada_admin" if ok else "fallo_evolution_api_o_sin_config",
        ejecutado_por=admin_user_id,
    )

    if ok:
        try:
            supabase.table("coe_alertas").update({
                "whatsapp_estado": "prueba_enviada",
                "whatsapp_aprobado_por": admin_user_id,
                "whatsapp_aprobado_at": datetime.now(TZ_ARGENTINA).isoformat(),
                "whatsapp_preview": texto,
            }).eq("id", alerta["id"]).execute()
        except Exception as exc:
            logger.error(f"[COE-WA] Error actualizando estado prueba WhatsApp: {exc}")

    return {
        "ok": ok,
        "status_code": 200 if ok else 502,
        "destino_enmascarado": enmascarado,
        "codigo_oficial": alerta["codigo_oficial"],
        "mensaje_preview": mensaje_final,
    }
