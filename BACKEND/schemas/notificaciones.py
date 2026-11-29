from typing import Optional
from pydantic import BaseModel


class PreferenciaSonidoRequest(BaseModel):
    sonido_habilitado: bool


class PushSegmentadoRequest(BaseModel):
    titulo: str
    mensaje: str
    link_url: Optional[str] = None
    municipio: Optional[str] = None
    tipo_socio: Optional[str] = None


class PushTokenRequest(BaseModel):
    token: str
    plataforma: Optional[str] = "android"  # 'android' | 'web' | 'ios'
