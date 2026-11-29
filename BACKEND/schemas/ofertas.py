from typing import Optional, List
from pydantic import BaseModel, validator

from core.validators import normalize_social_url, normalize_whatsapp_number


class OfertaRequest(BaseModel):
    titulo: str
    subtitulo: Optional[str] = None
    descripcion_corta: Optional[str] = None
    descripcion: Optional[str] = None
    tipo: str  # 'promocion' | 'descuento' | 'beneficio'
    precio_lista: Optional[float] = None
    precio_final: Optional[float] = None
    porcentaje_descuento: Optional[float] = None
    monto_descuento: Optional[float] = None
    valor_descuento: Optional[float] = None
    tipo_descuento: Optional[str] = None
    whatsapp: Optional[str] = None
    direccion: Optional[str] = None
    localidad: Optional[str] = None
    ubicacion: Optional[str] = None
    categoria: Optional[str] = None
    destacada: Optional[bool] = False
    imagenes_secundarias: Optional[list] = None
    imagen_url: Optional[str] = None
    fecha_fin: Optional[str] = None
    instagram_url: Optional[str] = None
    facebook_url: Optional[str] = None

    _normalize_instagram = validator("instagram_url", pre=True, always=True, allow_reuse=True)(normalize_social_url)
    _normalize_facebook = validator("facebook_url", pre=True, always=True, allow_reuse=True)(normalize_social_url)


class OfertaUpdateRequest(BaseModel):
    activo: Optional[bool] = None
    titulo: Optional[str] = None
    subtitulo: Optional[str] = None
    descripcion_corta: Optional[str] = None
    descripcion: Optional[str] = None
    precio_lista: Optional[float] = None
    precio_final: Optional[float] = None
    porcentaje_descuento: Optional[float] = None
    monto_descuento: Optional[float] = None
    valor_descuento: Optional[float] = None
    tipo_descuento: Optional[str] = None
    whatsapp: Optional[str] = None
    direccion: Optional[str] = None
    localidad: Optional[str] = None
    ubicacion: Optional[str] = None
    categoria: Optional[str] = None
    destacada: Optional[bool] = None
    imagenes_secundarias: Optional[list] = None
    imagen_url: Optional[str] = None
    fecha_fin: Optional[str] = None
    instagram_url: Optional[str] = None
    facebook_url: Optional[str] = None

    _normalize_instagram = validator("instagram_url", pre=True, always=True, allow_reuse=True)(normalize_social_url)
    _normalize_facebook = validator("facebook_url", pre=True, always=True, allow_reuse=True)(normalize_social_url)
    _normalize_whatsapp = validator("whatsapp", pre=True, always=True, allow_reuse=True)(normalize_whatsapp_number)



# ── ENDPOINTS OFERTAS ─────────────────────────────────────────────────────────


# ── ENDPOINT PÚBLICO: ver ofertas por municipio (para socios) ─────────────────


class OfertaCreate(BaseModel):
    titulo: str
    subtitulo: Optional[str] = None
    descripcion_corta: Optional[str] = None
    descripcion: Optional[str] = None
    tipo: str
    precio_lista: Optional[float] = None
    precio_final: Optional[float] = None
    porcentaje_descuento: Optional[float] = None
    monto_descuento: Optional[float] = None
    valor_descuento: Optional[float] = None  # campo canónico
    tipo_descuento: Optional[str] = None     # 'porcentaje' | 'fijo'
    whatsapp: Optional[str] = None
    direccion: Optional[str] = None
    localidad: Optional[str] = None
    ubicacion: Optional[str] = None
    categoria: Optional[str] = None
    destacada: Optional[bool] = False
    imagenes_secundarias: Optional[list] = None
    fecha_fin: Optional[str] = None
    imagen_url: Optional[str] = None
    instagram_url: Optional[str] = None
    facebook_url: Optional[str] = None

    _normalize_urls = validator("instagram_url", "facebook_url", pre=True, always=True, allow_reuse=True)(normalize_social_url)
    _normalize_whatsapp = validator("whatsapp", pre=True, always=True, allow_reuse=True)(normalize_whatsapp_number)

class OfertaUpdateActivo(BaseModel):
    activo: bool

class OfertaUpdate(BaseModel):
    titulo: Optional[str] = None
    subtitulo: Optional[str] = None
    descripcion_corta: Optional[str] = None
    descripcion: Optional[str] = None
    tipo: Optional[str] = None
    precio_lista: Optional[float] = None
    precio_final: Optional[float] = None
    porcentaje_descuento: Optional[float] = None
    monto_descuento: Optional[float] = None
    valor_descuento: Optional[float] = None
    tipo_descuento: Optional[str] = None
    whatsapp: Optional[str] = None
    direccion: Optional[str] = None
    localidad: Optional[str] = None
    ubicacion: Optional[str] = None
    categoria: Optional[str] = None
    destacada: Optional[bool] = None
    imagenes_secundarias: Optional[list] = None
    fecha_fin: Optional[str] = None
    imagen_url: Optional[str] = None
    instagram_url: Optional[str] = None
    facebook_url: Optional[str] = None
    activo: Optional[bool] = None

    _normalize_urls = validator("instagram_url", "facebook_url", pre=True, always=True, allow_reuse=True)(normalize_social_url)
    _normalize_whatsapp = validator("whatsapp", pre=True, always=True, allow_reuse=True)(normalize_whatsapp_number)


class AnalyticsEvent(BaseModel):
    tipo_evento: str
    comercio_id: str

# ── Rate limiting suave para analytics (in-memory, anti-spam) ──────────────────
# Estructura: { "ip:promo_id:tipo_evento": last_timestamp }
_analytics_rate_limit: dict = {}
_ANALYTICS_COOLDOWN_SECONDS = 30  # Mismo evento del mismo IP por la misma promo: 30s cooldown
