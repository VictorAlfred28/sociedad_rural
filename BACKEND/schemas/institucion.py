import re
from typing import Optional

from pydantic import BaseModel, EmailStr, validator

from core.validators import sanitizar_y_validar_telefono


TIPOS_INSTITUCION_VALIDOS = (
    "Asociación Civil",
    "Cooperativa",
    "Fundación",
    "Club / Entidad Deportiva",
    "Sindicato / Gremio",
    "Entidad Educativa",
    "Organismo Público / Ente",
    "Cámara / Federación",
    "Otra",
)


def _limpiar_digitos(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    return re.sub(r"\D", "", str(v))


class InstitucionDTO(BaseModel):
    denominacion: str
    cuit: Optional[str] = None
    domicilio_fisico: str
    telefono: str
    email: EmailStr
    presidente_nombre: str
    municipio: str
    tipo_institucion: Optional[str] = "Asociación Civil"
    personeria_juridica: Optional[str] = None
    barrio: Optional[str] = None
    provincia: Optional[str] = "Corrientes"
    presidente_dni: Optional[str] = None
    presidente_telefono: Optional[str] = None
    cupo_empleados: Optional[int] = 6
    sitio_web: Optional[str] = None
    instagram_url: Optional[str] = None
    facebook_url: Optional[str] = None
    descripcion: Optional[str] = None
    password: Optional[str] = None

    @validator("denominacion", "domicilio_fisico", "presidente_nombre", "municipio", pre=True)
    def trim_required(cls, v):
        if isinstance(v, str):
            v = v.strip()
        if not v:
            raise ValueError("Este campo es obligatorio")
        return v

    @validator("cuit", pre=True)
    def validar_cuit(cls, v):
        if v is None or str(v).strip() == "":
            return None
        digitos = _limpiar_digitos(v)
        if not digitos or len(digitos) != 11:
            raise ValueError("El CUIT de la institución debe tener exactamente 11 dígitos numéricos")
        return digitos

    @validator("presidente_dni", pre=True)
    def validar_presidente_dni(cls, v):
        if v is None or str(v).strip() == "":
            return None
        digitos = _limpiar_digitos(v)
        if not digitos or len(digitos) < 7 or len(digitos) > 11:
            raise ValueError("El DNI del presidente debe tener entre 7 y 11 dígitos")
        return digitos

    @validator("cupo_empleados")
    def validar_cupo(cls, v):
        if v is None:
            return 6
        if v < 0 or v > 100:
            raise ValueError("El cupo de empleados debe estar entre 0 y 100")
        return v

    _validar_telefono = validator("telefono", pre=True, always=True, allow_reuse=True)(sanitizar_y_validar_telefono)
    _validar_pres_tel = validator("presidente_telefono", pre=True, always=True, allow_reuse=True)(
        sanitizar_y_validar_telefono
    )


class InstitucionUpdateDTO(BaseModel):
    denominacion: Optional[str] = None
    tipo_institucion: Optional[str] = None
    personeria_juridica: Optional[str] = None
    domicilio_fisico: Optional[str] = None
    municipio: Optional[str] = None
    barrio: Optional[str] = None
    provincia: Optional[str] = None
    telefono: Optional[str] = None
    presidente_nombre: Optional[str] = None
    presidente_dni: Optional[str] = None
    presidente_telefono: Optional[str] = None
    sitio_web: Optional[str] = None
    instagram_url: Optional[str] = None
    facebook_url: Optional[str] = None
    descripcion: Optional[str] = None

    @validator("presidente_dni", pre=True)
    def validar_presidente_dni(cls, v):
        if v is None or str(v).strip() == "":
            return None
        digitos = _limpiar_digitos(v)
        if not digitos or len(digitos) < 7 or len(digitos) > 11:
            raise ValueError("El DNI del presidente debe tener entre 7 y 11 dígitos")
        return digitos

    _validar_telefono = validator("telefono", pre=True, always=True, allow_reuse=True)(sanitizar_y_validar_telefono)
    _validar_pres_tel = validator("presidente_telefono", pre=True, always=True, allow_reuse=True)(
        sanitizar_y_validar_telefono
    )


class AdminInstitucionUpdateDTO(InstitucionUpdateDTO):
    cupo_empleados: Optional[int] = None
    estado: Optional[str] = None

    @validator("cupo_empleados")
    def validar_cupo(cls, v):
        if v is not None and (v < 0 or v > 100):
            raise ValueError("El cupo de empleados debe estar entre 0 y 100")
        return v


class AltaEmpleadoInstitucionRequest(BaseModel):
    nombre_apellido: str
    dni_cuit: str
    email: Optional[EmailStr] = None
    telefono: Optional[str] = None
    cargo: Optional[str] = "Empleado Institución"

    @validator("nombre_apellido", "dni_cuit", "cargo", "telefono", "email", pre=True)
    def trim_strings(cls, v):
        if isinstance(v, str):
            val = v.strip()
            return val if val else None
        return v

    @validator("dni_cuit")
    def validate_dni_cuit(cls, v):
        if not v:
            raise ValueError("El DNI/CUIT es obligatorio")
        digitos = _limpiar_digitos(v)
        if not digitos or len(digitos) < 7 or len(digitos) > 11:
            raise ValueError("El DNI/CUIT debe tener entre 7 y 11 dígitos")
        return digitos

    _validar_telefono = validator("telefono", pre=True, always=True, allow_reuse=True)(sanitizar_y_validar_telefono)


class VincularEmpleadoInstitucionRequest(BaseModel):
    dni: Optional[str] = None
    email: Optional[str] = None


class AdminVincularEmpleadoInstitucionRequest(BaseModel):
    empleado_id: str
    institucion_id: str
