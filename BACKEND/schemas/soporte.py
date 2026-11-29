from typing import Optional
from pydantic import BaseModel


class ChatRequest(BaseModel):
    message: str
    image_url: Optional[str] = None
    mode: Optional[str] = "Básico"
    email: Optional[str] = None
    direccion: Optional[str] = None


class ChatbotSoporteRequest(BaseModel):
    dispositivo: Optional[str] = None
    version_app: Optional[str] = None


class UpdateSupportNoteRequest(BaseModel):
    nota: str


class QRTokenValidarRequest(BaseModel):
    token: str
