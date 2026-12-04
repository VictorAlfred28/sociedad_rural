"""
Extractor, normalizador y mapeo geográfico oficial para alertas del COE Corrientes.

Fuente oficial autorizada: https://coe.corrientes.gob.ar/alertas
Formato verificado: HTML semántico renderizado en servidor (sin JS requerido),
con identificador oficial único por alerta (`YYYY-NNNN-XX`) y ficha en `/a/{CODIGO}`.

Mapeo geográfico verificado Departamento COE -> Municipios de cobertura SRNC:
  - Capital    -> Capital, Riachuelo
  - San Cosme  -> San Cosme, Paso de la Patria, Santa Ana
  - Itatí      -> Itatí, Ramada Paso
  - Empedrado  -> El Sombrero
El resto de los departamentos provinciales se muestran en la sección COE pero NO
se asignan automáticamente a municipios SRNC ni disparan push cuando
`solo_push_zona_srnc = True`.
"""

import hashlib
import html as html_lib
import json
import logging
import os
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin

import requests

from core.config import COE_SOURCE_URL, TZ_ARGENTINA

logger = logging.getLogger(__name__)

# Mapeo estricto y verificado: clave normalizada (sin tildes, minúsculas) del
# Departamento oficial de Corrientes -> lista oficial de Municipios SRNC (tabla public.municipios).
DEPARTAMENTO_A_MUNICIPIOS_SRNC: Dict[str, List[str]] = {
    "capital": ["Capital", "Riachuelo"],
    "san cosme": ["San Cosme", "Paso de la Patria", "Santa Ana"],
    "itati": ["Itatí", "Ramada Paso"],
    "empedrado": ["El Sombrero"],
}

# Documentación estructurada del mapeo para exponer en panel admin y diagnósticos.
MAPEO_COBERTURA_SRNC_DOC: List[Dict[str, Any]] = [
    {"departamento_coe": "Capital", "municipios_srnc": ["Capital", "Riachuelo"]},
    {"departamento_coe": "San Cosme", "municipios_srnc": ["San Cosme", "Paso de la Patria", "Santa Ana"]},
    {"departamento_coe": "Itatí", "municipios_srnc": ["Itatí", "Ramada Paso"]},
    {"departamento_coe": "Empedrado", "municipios_srnc": ["El Sombrero"]},
]

NIVEL_META: Dict[str, Tuple[str, str]] = {
    "roja": ("Alerta Roja", "#ff0000"),
    "naranja": ("Alerta Naranja", "#f36d21"),
    "amarilla": ("Alerta Amarilla", "#faae05"),
    "verde": ("Alerta Verde", "#16a34a"),
    "informativa": ("Aviso Informativo", "#2563eb"),
}

_MESES_ES: Dict[str, int] = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}

_HTTP_HEADERS = {
    "User-Agent": "SRNC-COE-Integration/1.0 (+https://sociedadruraldelnorte.agentech.ar)",
    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-AR,es;q=0.9",
}


# Alias exactos conocidos para perfiles de socios -> clave normalizada de Municipio SRNC.
# Cero coincidencia por subcadena para evitar falsos positivos con otros municipios provinciales.
ALIAS_MUNICIPIO_SRNC: Dict[str, str] = {
    "corrientes": "capital",
    "corrientes capital": "capital",
    "ciudad de corrientes": "capital",
    "san juan de vera de las siete corrientes": "capital",
    "santa ana de los guacaras": "santa ana",
    "paso de la patria corrientes": "paso de la patria",
    "san cosme corrientes": "san cosme",
    "itati corrientes": "itati",
    "riachuelo corrientes": "riachuelo",
    "ramada paso corrientes": "ramada paso",
    "el sombrero corrientes": "el sombrero",
}


def normalizar_clave_geo(texto: str) -> str:
    """Normaliza un nombre geográfico (sin tildes, minúsculas, espacios colapsados)."""
    if not texto:
        return ""
    decomposed = unicodedata.normalize("NFD", str(texto))
    sin_tildes = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", sin_tildes).strip().lower()


def normalizar_municipio_srnc_usuario(texto: Optional[str]) -> str:
    """
    Normaliza el municipio cargado en el perfil de un socio resolviendo alias
    exactos conocidos de la cobertura SRNC (ej. 'Corrientes Capital' -> 'capital').
    Otros municipios (ej. 'Goya', 'Mercedes') se devuelven normalizados sin alteración.
    """
    clave = normalizar_clave_geo(texto or "")
    if not clave:
        return ""
    return ALIAS_MUNICIPIO_SRNC.get(clave, clave)


def _limpiar_html(fragmento: str) -> str:
    """Elimina tags HTML y decodifica entidades preservando texto legible."""
    if not fragmento:
        return ""
    sin_tags = re.sub(r"<[^>]+>", " ", fragmento)
    decodificado = html_lib.unescape(sin_tags)
    return re.sub(r"\s+", " ", decodificado).strip()


def normalizar_nivel(raw: str) -> Tuple[str, str, str]:
    """
    Convierte texto libre de nivel ('Alerta Roja', 'naranja', 'Amarilla', etc.)
    en tupla (nivel_slug, nivel_label, color_hex).
    """
    clave = normalizar_clave_geo(raw)
    if "roja" in clave or "rojo" in clave:
        slug = "roja"
    elif "naranja" in clave:
        slug = "naranja"
    elif "amarilla" in clave or "amarillo" in clave:
        slug = "amarilla"
    elif "verde" in clave:
        slug = "verde"
    else:
        slug = "informativa"
    label, color = NIVEL_META[slug]
    return slug, label, color


def mapear_departamentos_a_municipios_srnc(departamentos: List[str]) -> Tuple[List[str], bool]:
    """
    Mapea estrictamente por coincidencia exacta normalizada los departamentos informados
    por el COE hacia los municipios oficiales de cobertura SRNC.

    Nunca usa coincidencia parcial/substring (evita confundir 'San Cosme' con
    'San Martín' o 'San Miguel').
    """
    if not departamentos:
        return [], False

    municipios_encontrados: List[str] = []
    vistos = set()

    for depto in departamentos:
        clave = normalizar_clave_geo(depto)
        if not clave:
            continue
        municipios = DEPARTAMENTO_A_MUNICIPIOS_SRNC.get(clave)
        if municipios:
            for mun in municipios:
                if mun not in vistos:
                    vistos.add(mun)
                    municipios_encontrados.append(mun)

    municipios_encontrados.sort()
    return municipios_encontrados, len(municipios_encontrados) > 0


def parse_iso_o_datetime_ar(val: Optional[str]) -> Optional[datetime]:
    """Parsea ISO-8601 a datetime aware en TZ_ARGENTINA."""
    if not val:
        return None
    if isinstance(val, datetime):
        dt = val
        return dt.astimezone(TZ_ARGENTINA) if dt.tzinfo else TZ_ARGENTINA.localize(dt)
    raw = str(val).strip()
    if not raw:
        return None
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        return dt.astimezone(TZ_ARGENTINA) if dt.tzinfo else TZ_ARGENTINA.localize(dt)
    except ValueError:
        return None


def _resolver_anio_dia_mes(dia: int, mes: int, ref_ar: datetime) -> int:
    """Resuelve el año correcto para fechas sin año ('miércoles 2/12') evitando saltos dic/ene."""
    anio = ref_ar.year
    if ref_ar.month == 12 and mes == 1:
        anio += 1
    elif ref_ar.month == 1 and mes == 12:
        anio -= 1
    return anio


def parsear_fecha_tarjeta_coe(texto: str, ref_ar: Optional[datetime] = None) -> Optional[datetime]:
    """
    Parsea fechas de tarjetas activas COE:
      - 'miércoles 2/12 · 02:00 h'
      - 'martes 1/12 · 16:00 h'
      - '02/12/2026 · 06:00'
    """
    if not texto:
        return None
    ref = ref_ar or datetime.now(TZ_ARGENTINA)
    clean = _limpiar_html(texto)

    # Formato completo DD/MM/YYYY · HH:MM
    m_full = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})\D+(\d{1,2}):(\d{2})", clean)
    if m_full:
        d, mo, y, hh, mm = map(int, m_full.groups())
        try:
            return TZ_ARGENTINA.localize(datetime(y, mo, d, hh, mm))
        except ValueError:
            return None

    # Formato corto 'martes 1/12 · 16:00 h'
    m_short = re.search(r"(\d{1,2})/(\d{1,2})\D+(\d{1,2}):(\d{2})", clean)
    if m_short:
        d, mo, hh, mm = map(int, m_short.groups())
        y = _resolver_anio_dia_mes(d, mo, ref)
        try:
            return TZ_ARGENTINA.localize(datetime(y, mo, d, hh, mm))
        except ValueError:
            return None

    return None


def parsear_rango_fila_historica(fecha_ddmmyyyy: str, vigencia_hhmm: str) -> Tuple[Optional[datetime], Optional[datetime]]:
    """
    Parsea filas históricas del COE:
      fecha_ddmmyyyy = '01/12/2026'
      vigencia_hhmm  = '13:59 a 15:59' (soporta cruce de medianoche ej. '22:00 a 03:00')
    """
    m_fecha = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", fecha_ddmmyyyy or "")
    if not m_fecha:
        return None, None
    d, mo, y = map(int, m_fecha.groups())

    m_horas = re.search(r"(\d{1,2}):(\d{2})\s*a\s*(\d{1,2}):(\d{2})", vigencia_hhmm or "")
    if not m_horas:
        try:
            inicio = TZ_ARGENTINA.localize(datetime(y, mo, d, 0, 0))
            return inicio, TZ_ARGENTINA.localize(datetime(y, mo, d, 23, 59))
        except ValueError:
            return None, None

    h1, m1, h2, m2 = map(int, m_horas.groups())
    try:
        inicio = TZ_ARGENTINA.localize(datetime(y, mo, d, h1, m1))
        fin = TZ_ARGENTINA.localize(datetime(y, mo, d, h2, m2))
        if fin < inicio:
            fin = fin + timedelta(days=1)
        return inicio, fin
    except ValueError:
        return None, None


def calcular_estado_vigencia(
    inicio_at: Optional[datetime],
    fin_at: Optional[datetime],
    estado_fuente: Optional[str] = None,
    cancelada: bool = False,
    now_ar: Optional[datetime] = None,
) -> str:
    """
    Determina el estado de vigencia usando la hora oficial de Corrientes (TZ_ARGENTINA).
    Regla: nunca clasificar una alerta vencida como 'vigente'.
    """
    ahora = now_ar or datetime.now(TZ_ARGENTINA)
    fuente_norm = normalizar_clave_geo(estado_fuente or "")

    if cancelada or fuente_norm == "cancelada":
        return "cancelada"

    if fin_at is not None and ahora >= fin_at:
        return "finalizada"

    if inicio_at is not None and ahora < inicio_at:
        return "proxima"

    if inicio_at is not None and ahora >= inicio_at:
        return "vigente"

    if "todavia no" in fuente_norm or "proxima" in fuente_norm or "por empezar" in fuente_norm:
        return "proxima"
    if "finalizada" in fuente_norm or "anterior" in fuente_norm or "vencida" in fuente_norm:
        return "finalizada"
    if "en curso" in fuente_norm or "vigente" in fuente_norm:
        return "vigente"
    if "actualizada" in fuente_norm:
        return "actualizada"

    return "vigente"


def calcular_codigo_estable(
    codigo_oficial: Optional[str],
    nivel: str,
    fenomeno: str,
    departamentos: List[str],
    inicio_iso: Optional[str],
    fin_iso: Optional[str],
    url_oficial: Optional[str],
) -> str:
    """
    Retorna el identificador oficial del COE cuando existe (ej: '2026-0097-AT').
    Si no existe, genera una clave técnica determinística a partir de múltiples
    datos verificables (nunca solo el título).
    """
    if codigo_oficial and str(codigo_oficial).strip():
        return str(codigo_oficial).strip().upper()

    base = {
        "nivel": normalizar_clave_geo(nivel),
        "fenomeno": normalizar_clave_geo(fenomeno),
        "departamentos": sorted(normalizar_clave_geo(d) for d in (departamentos or []) if d),
        "inicio_at": inicio_iso or "",
        "fin_at": fin_iso or "",
        "url_oficial": (url_oficial or "").strip().lower(),
    }
    digest = hashlib.sha256(json.dumps(base, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    return f"COE-HASH-{digest.upper()}"


def calcular_hash_contenido(
    nivel: str,
    fenomeno: str,
    departamentos: List[str],
    inicio_iso: Optional[str],
    fin_iso: Optional[str],
    texto_oficial: Optional[str] = None,
    cancelada: bool = False,
) -> str:
    """
    Hash canónico SHA-256 sobre campos estructurales oficiales para detectar cambios
    reales y evitar falsas actualizaciones/notificaciones.

    Nota de endurecimiento: `texto_oficial` se excluye deliberadamente del hash para
    que un fallo transitorio al consultar `/a/{CODIGO}` no dispare una falsa v2 ni
    notificaciones Push duplicadas.
    """
    _ = texto_oficial  # conservado en la firma por compatibilidad; excluido del hash
    payload = {
        "nivel": normalizar_clave_geo(nivel),
        "fenomeno": normalizar_clave_geo(fenomeno),
        "departamentos": sorted(normalizar_clave_geo(d) for d in (departamentos or []) if d),
        "inicio_at": inicio_iso or "",
        "fin_at": fin_iso or "",
        "cancelada": bool(cancelada),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def parsear_html_listado_coe(
    html_text: str,
    base_url: str = "https://coe.corrientes.gob.ar",
    incluir_historicas: bool = True,
    max_historicas: int = 20,
    now_ar: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """
    Extrae alertas activas/próximas (`<a class="tarjeta">`) y opcionalmente
    alertas anteriores (`<a class="fila">`) desde el HTML oficial de coe.corrientes.gob.ar/alertas.
    """
    if not html_text or not isinstance(html_text, str):
        return []

    ref_ar = now_ar or datetime.now(TZ_ARGENTINA)
    alertas: List[Dict[str, Any]] = []
    codigos_vistos = set()

    # 1. Tarjetas activas / próximas
    tarjeta_pattern = re.compile(
        r'<a\s+[^>]*class="[^"]*\btarjeta\b[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
        re.I | re.S,
    )
    for match in tarjeta_pattern.finditer(html_text):
        href, inner = match.groups()
        codigo_m = re.search(r"/a/([A-Za-z0-9_-]+)", href)
        codigo_oficial = codigo_m.group(1).strip().upper() if codigo_m else None
        url_oficial = urljoin(base_url.rstrip("/") + "/", href.lstrip("/"))

        pastilla_m = re.search(r'<span[^>]*class="[^"]*\bpastilla\b[^"]*"[^>]*>(.*?)</span>', inner, re.I | re.S)
        estado_m = re.search(r'<span[^>]*class="[^"]*\b(?:proxima|vigente|finalizada|cancelada)\b[^"]*"[^>]*>(.*?)</span>', inner, re.I | re.S)
        fenomeno_m = re.search(r"<h3[^>]*>(.*?)</h3>", inner, re.I | re.S)
        donde_m = re.search(r'<p[^>]*class="[^"]*\bdonde\b[^"]*"[^>]*>(.*?)</p>', inner, re.I | re.S)

        nivel_raw = _limpiar_html(pastilla_m.group(1)) if pastilla_m else "Informativa"
        nivel, nivel_label, color_hex = normalizar_nivel(nivel_raw)
        estado_fuente_txt = _limpiar_html(estado_m.group(1)) if estado_m else "En curso"
        fenomeno = _limpiar_html(fenomeno_m.group(1)) if fenomeno_m else "Alerta meteorológica"
        donde_txt = _limpiar_html(donde_m.group(1)) if donde_m else ""
        departamentos = [d.strip() for d in donde_txt.split(",") if d.strip()]

        dd_matches = re.findall(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", inner, re.I | re.S)
        inicio_txt = ""
        fin_txt = ""
        for dt_label, dd_val in dd_matches:
            lbl = normalizar_clave_geo(_limpiar_html(dt_label))
            val = _limpiar_html(dd_val)
            if "empiez" in lbl or "empez" in lbl or "inici" in lbl:
                inicio_txt = val
            elif "termin" in lbl or "fin" in lbl or "hasta" in lbl:
                fin_txt = val

        inicio_dt = parsear_fecha_tarjeta_coe(inicio_txt, ref_ar=ref_ar)
        fin_dt = parsear_fecha_tarjeta_coe(fin_txt, ref_ar=ref_ar)
        if inicio_dt and fin_dt and fin_dt < inicio_dt:
            fin_dt = fin_dt + timedelta(days=1)

        vigencia_texto = " · ".join(
            part for part in (f"Inicio: {inicio_txt}" if inicio_txt else "", f"Fin: {fin_txt}" if fin_txt else "") if part
        )

        codigo = calcular_codigo_estable(
            codigo_oficial=codigo_oficial,
            nivel=nivel,
            fenomeno=fenomeno,
            departamentos=departamentos,
            inicio_iso=inicio_dt.isoformat() if inicio_dt else None,
            fin_iso=fin_dt.isoformat() if fin_dt else None,
            url_oficial=url_oficial,
        )
        if codigo in codigos_vistos:
            continue
        codigos_vistos.add(codigo)

        estado_vigencia = calcular_estado_vigencia(
            inicio_at=inicio_dt,
            fin_at=fin_dt,
            estado_fuente=estado_fuente_txt,
            now_ar=ref_ar,
        )
        alertas.append({
            "codigo_oficial": codigo,
            "institucion_emisora": "COE Corrientes",
            "nivel": nivel,
            "nivel_label": nivel_label,
            "color_hex": color_hex,
            "fenomeno": fenomeno,
            "titulo": f"{nivel_label} — {fenomeno}",
            "texto_oficial": None,
            "departamentos_afectados": departamentos,
            "emitida_at": None,
            "inicio_at": inicio_dt.isoformat() if inicio_dt else None,
            "fin_at": fin_dt.isoformat() if fin_dt else None,
            "vigencia_texto": vigencia_texto or None,
            "estado_vigencia": estado_vigencia,
            "es_historica": estado_vigencia == "finalizada",
            "url_oficial": url_oficial,
            "pieza_grafica_url": f"{url_oficial}?descargar" if codigo_oficial else None,
            "pieza_svg_url": f"{url_oficial}?descargar=svg" if codigo_oficial else None,
            "metadata": {"seccion_fuente": "vigentes", "estado_texto_fuente": estado_fuente_txt},
        })

    # 2. Filas históricas ('Anteriores') — SIEMPRE silenciosas
    if incluir_historicas and max_historicas > 0:
        fila_pattern = re.compile(
            r'<a\s+[^>]*class="[^"]*\bfila\b[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            re.I | re.S,
        )
        hist_count = 0
        for match in fila_pattern.finditer(html_text):
            if hist_count >= max_historicas:
                break
            href, inner = match.groups()
            codigo_m = re.search(r"/a/([A-Za-z0-9_-]+)", href)
            codigo_oficial = codigo_m.group(1).strip().upper() if codigo_m else None
            url_oficial = urljoin(base_url.rstrip("/") + "/", href.lstrip("/"))

            nivel_m = re.search(r'<span[^>]*class="[^"]*\bnivel\b[^"]*"[^>]*>(.*?)</span>', inner, re.I | re.S)
            fen_m = re.search(r"<b[^>]*>(.*?)</b>", inner, re.I | re.S)
            dept_m = re.search(r"<em[^>]*>(.*?)</em>", inner, re.I | re.S)
            cuando_m = re.search(r'<span[^>]*class="[^"]*\bcuando\b[^"]*"[^>]*>(.*?)</span>\s*$', inner, re.I | re.S)

            nivel_raw = _limpiar_html(nivel_m.group(1)) if nivel_m else "Informativa"
            nivel, nivel_label, color_hex = normalizar_nivel(nivel_raw)
            fenomeno = _limpiar_html(fen_m.group(1)) if fen_m else "Alerta meteorológica"
            donde_txt = _limpiar_html(dept_m.group(1)) if dept_m else ""
            departamentos = [d.strip() for d in donde_txt.split(",") if d.strip()]

            fecha_txt = ""
            vig_txt = ""
            if cuando_m:
                cuando_inner = cuando_m.group(1)
                f_m = re.search(r"<b[^>]*>(.*?)</b>", cuando_inner, re.I | re.S)
                v_m = re.search(r'<span[^>]*class="[^"]*\bvigencia\b[^"]*"[^>]*>(.*?)</span>', cuando_inner, re.I | re.S)
                fecha_txt = _limpiar_html(f_m.group(1)) if f_m else ""
                vig_txt = _limpiar_html(v_m.group(1)) if v_m else ""

            inicio_dt, fin_dt = parsear_rango_fila_historica(fecha_txt, vig_txt)
            codigo = calcular_codigo_estable(
                codigo_oficial=codigo_oficial,
                nivel=nivel,
                fenomeno=fenomeno,
                departamentos=departamentos,
                inicio_iso=inicio_dt.isoformat() if inicio_dt else None,
                fin_iso=fin_dt.isoformat() if fin_dt else None,
                url_oficial=url_oficial,
            )
            if codigo in codigos_vistos:
                continue
            codigos_vistos.add(codigo)

            alertas.append({
                "codigo_oficial": codigo,
                "institucion_emisora": "COE Corrientes",
                "nivel": nivel,
                "nivel_label": nivel_label,
                "color_hex": color_hex,
                "fenomeno": fenomeno,
                "titulo": f"{nivel_label} — {fenomeno}",
                "texto_oficial": None,
                "departamentos_afectados": departamentos,
                "emitida_at": None,
                "inicio_at": inicio_dt.isoformat() if inicio_dt else None,
                "fin_at": fin_dt.isoformat() if fin_dt else None,
                "vigencia_texto": f"{fecha_txt} · {vig_txt}".strip(" ·") or None,
                "estado_vigencia": "finalizada",
                "es_historica": True,
                "url_oficial": url_oficial,
                "pieza_grafica_url": f"{url_oficial}?descargar" if codigo_oficial else None,
                "pieza_svg_url": f"{url_oficial}?descargar=svg" if codigo_oficial else None,
                "metadata": {"seccion_fuente": "anteriores"},
            })
            hist_count += 1

    return alertas


def parsear_html_detalle_coe(html_text: str, now_ar: Optional[datetime] = None) -> Dict[str, Any]:
    """
    Extrae metadatos enriquecidos de la ficha individual `/a/{CODIGO}`:
    descripción oficial, fecha/hora de emisión y ventana exacta de vigencia.
    """
    if not html_text:
        return {}

    ref = now_ar or datetime.now(TZ_ARGENTINA)
    extra: Dict[str, Any] = {}

    desc_m = re.search(r'<meta\s+name="description"\s+content="([^"]+)"', html_text, re.I)
    if desc_m:
        extra["texto_oficial"] = html_lib.unescape(desc_m.group(1)).strip()

    # Emisión dentro de la pieza SVG: "1 de diciembre" y "Hora: 18:49 h"
    fecha_em_m = re.search(r">(\d{1,2})\s+de\s+([a-záéíóúñ]+)<", html_text, re.I)
    hora_em_m = re.search(r"Hora:\s*(\d{1,2}):(\d{2})", html_text, re.I)
    if fecha_em_m and hora_em_m:
        dia = int(fecha_em_m.group(1))
        mes_txt = normalizar_clave_geo(fecha_em_m.group(2))
        mes = _MESES_ES.get(mes_txt)
        hh, mm = int(hora_em_m.group(1)), int(hora_em_m.group(2))
        if mes:
            anio = _resolver_anio_dia_mes(dia, mes, ref)
            try:
                extra["emitida_at"] = TZ_ARGENTINA.localize(datetime(anio, mes, dia, hh, mm)).isoformat()
            except ValueError:
                pass

    # Vigencia exacta en encabezado: "Vigente hasta 02/12/2026 · 06:00"
    hasta_m = re.search(r"Vigente\s+hasta\s+(\d{1,2}/\d{1,2}/\d{4}\D+\d{1,2}:\d{2})", html_text, re.I)
    if hasta_m:
        fin_dt = parsear_fecha_tarjeta_coe(hasta_m.group(1), ref_ar=ref)
        if fin_dt:
            extra["fin_at"] = fin_dt.isoformat()

    inicia_m = re.search(r"INICIA:\s*(?:<[^>]+>)*\s*(\d{1,2}/\d{1,2}/\d{4}\D+\d{1,2}:\d{2})", html_text, re.I)
    if inicia_m:
        ini_dt = parsear_fecha_tarjeta_coe(inicia_m.group(1), ref_ar=ref)
        if ini_dt:
            extra["inicio_at"] = ini_dt.isoformat()

    return extra


def consultar_fuente_coe(
    source_url: Optional[str] = None,
    incluir_historicas: bool = True,
    max_historicas: int = 20,
    fetch_detalles: bool = True,
    timeout: int = 15,
) -> Dict[str, Any]:
    """
    Consulta la página oficial del COE Corrientes y retorna las alertas normalizadas.
    Bloquea cualquier consulta HTTP externa si COE_INTEGRATION_ENABLED != 'true'.
    Lanza RuntimeError descriptivo en caso de bloqueo, falla de conexión o HTTP != 200.
    """
    if os.getenv("COE_INTEGRATION_ENABLED", "false").strip().lower() != "true":
        raise RuntimeError(
            "Kill-switch COE_INTEGRATION_ENABLED=false: consulta HTTP externa al COE bloqueada."
        )

    url = (source_url or COE_SOURCE_URL).strip()
    try:
        resp = requests.get(url, headers=_HTTP_HEADERS, timeout=timeout)
        if resp.status_code != 200:
            raise RuntimeError(f"La fuente oficial COE respondió HTTP {resp.status_code}.")
    except requests.exceptions.Timeout:
        raise RuntimeError(f"Timeout ({timeout}s) consultando la fuente oficial del COE.")
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(f"Error de conexión con la fuente oficial del COE: {exc}")

    base_url = "https://coe.corrientes.gob.ar"
    now_ar = datetime.now(TZ_ARGENTINA)
    alertas = parsear_html_listado_coe(
        resp.text,
        base_url=base_url,
        incluir_historicas=incluir_historicas,
        max_historicas=max_historicas,
        now_ar=now_ar,
    )

    # Enriquecer solo alertas activas/próximas consultando su ficha /a/{CODIGO}
    if fetch_detalles:
        for alerta in alertas:
            if alerta.get("es_historica"):
                continue
            detail_url = alerta.get("url_oficial")
            if not detail_url:
                continue
            try:
                d_resp = requests.get(detail_url, headers=_HTTP_HEADERS, timeout=10)
                if d_resp.status_code == 200:
                    extra = parsear_html_detalle_coe(d_resp.text, now_ar=now_ar)
                    if extra.get("texto_oficial"):
                        alerta["texto_oficial"] = extra["texto_oficial"]
                    if extra.get("emitida_at"):
                        alerta["emitida_at"] = extra["emitida_at"]
                    if extra.get("inicio_at") and not alerta.get("inicio_at"):
                        alerta["inicio_at"] = extra["inicio_at"]
                    if extra.get("fin_at") and not alerta.get("fin_at"):
                        alerta["fin_at"] = extra["fin_at"]
            except Exception as d_err:
                logger.warning(f"[COE] No se pudo enriquecer detalle {detail_url}: {d_err}")

    return {
        "source_url": url,
        "consultado_at": now_ar.isoformat(),
        "total_detectadas": len(alertas),
        "alertas": alertas,
    }
