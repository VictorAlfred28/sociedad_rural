from pydantic import BaseModel, EmailStr, validator
from typing import Optional
import re

from core.validators import normalize_whatsapp_number


class ComercioDTO(BaseModel):
    nombre_comercio: str
    cuit: str
    email: EmailStr
    telefono: str
    rubro: str
    direccion: str
    municipio: str
    barrio: Optional[str] = None      # Barrio/localidad de comercio
    provincia: Optional[str] = "Corrientes"
    password: Optional[str] = None
    whatsapp: Optional[str] = None
    whatsapp_habilitado: Optional[bool] = False

    _normalize_whatsapp = validator("whatsapp", pre=True, always=True, allow_reuse=True)(normalize_whatsapp_number)

    @validator("telefono", pre=True, always=True)
    def validar_telefono(cls, v):
        if not v:
            return v
        t_limpio = re.sub(r'[\s\-]', '', str(v))
        if not t_limpio:
            raise ValueError("El teléfono solo puede contener números")
        if not t_limpio.isdigit():
            raise ValueError("El teléfono solo puede contener números")
        if len(t_limpio) < 8 or len(t_limpio) > 15:
            raise ValueError("Ingresá un número de teléfono válido (entre 8 y 15 dígitos)")
        return t_limpio
