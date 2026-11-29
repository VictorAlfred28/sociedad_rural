from typing import Optional, List
from pydantic import BaseModel


class SubirComprobanteRequest(BaseModel):
    mes: int
    anio: int


class AprobarPagoRequest(BaseModel):
    pago_id: str


class RechazarPagoRequest(BaseModel):
    pago_id: str
    motivo: str


class PagoActionRequest(BaseModel):
    pago_id: str
    motivo: Optional[str] = None


class CuotaUpdate(BaseModel):
    rol: str
    monto: float

class CuotasUpdateRequest(BaseModel):
    cuotas: list[CuotaUpdate]


class TestWhatsAppRequest(BaseModel):
    numero: str  # ej: 3794330172
    mensaje: Optional[str] = None
