from typing import Optional
from pydantic import BaseModel, validator

from core.validators import normalize_social_url, normalize_whatsapp_url


class EventCreate(BaseModel):
    titulo: str
    descripcion: str
    lugar: str
    fecha: str
    hora: str
    tipo: str
    imagen_url: Optional[str] = None
    municipio_id: str
    link_instagram: Optional[str] = None
    link_facebook: Optional[str] = None
    link_whatsapp: Optional[str] = None
    link_externo: Optional[str] = None
    estado: Optional[str] = "borrador"
    destacado: Optional[bool] = False
    publico: Optional[bool] = True

    _normalize_instagram = validator("link_instagram", pre=True, always=True, allow_reuse=True)(normalize_social_url)
    _normalize_facebook = validator("link_facebook", pre=True, always=True, allow_reuse=True)(normalize_social_url)
    _normalize_externo = validator("link_externo", pre=True, always=True, allow_reuse=True)(normalize_social_url)
    _normalize_whatsapp = validator("link_whatsapp", pre=True, always=True, allow_reuse=True)(normalize_whatsapp_url)


class EventUpdate(BaseModel):
    titulo: Optional[str] = None
    descripcion: Optional[str] = None
    lugar: Optional[str] = None
    fecha: Optional[str] = None
    hora: Optional[str] = None
    tipo: Optional[str] = None
    imagen_url: Optional[str] = None
    municipio_id: Optional[str] = None
    link_instagram: Optional[str] = None
    link_facebook: Optional[str] = None
    link_whatsapp: Optional[str] = None
    link_externo: Optional[str] = None
    estado: Optional[str] = None
    destacado: Optional[bool] = None
    publico: Optional[bool] = None

    _normalize_instagram = validator("link_instagram", pre=True, always=True, allow_reuse=True)(normalize_social_url)
    _normalize_facebook = validator("link_facebook", pre=True, always=True, allow_reuse=True)(normalize_social_url)
    _normalize_externo = validator("link_externo", pre=True, always=True, allow_reuse=True)(normalize_social_url)
    _normalize_whatsapp = validator("link_whatsapp", pre=True, always=True, allow_reuse=True)(normalize_whatsapp_url)



class WebhookEventoPayload(BaseModel):
    external_id: str
    titulo: str
    fecha: Optional[str] = None
    hora: Optional[str] = None
    lugar: Optional[str] = "A confirmar"
    municipio: Optional[str] = None
    imagen_url: str


class UpdateEventoSocialStatusRequest(BaseModel):
    status: str  # "borrador" | "publicado" | "cancelado"


class EventoSocialUpdate(BaseModel):
    titulo: Optional[str] = None
    descripcion: Optional[str] = None
    lugar: Optional[str] = None
    fecha: Optional[str] = None
    hora: Optional[str] = None
    imagen_url: Optional[str] = None
