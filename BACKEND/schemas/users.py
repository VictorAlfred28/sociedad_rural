from typing import Optional
from pydantic import BaseModel, EmailStr, validator

from core.config import ESTADOS_VALIDOS
from core.validators import normalize_whatsapp_number, sanitizar_y_validar_telefono


class UpdateProfileRequest(BaseModel):
    nombre_apellido: Optional[str] = None
    telefono: Optional[str] = None
    municipio: Optional[str] = None
    rubro: Optional[str] = None
    email: Optional[str] = None
    direccion: Optional[str] = None
    barrio: Optional[str] = None  # Barrio editable
    whatsapp: Optional[str] = None
    whatsapp_habilitado: Optional[bool] = None

    _validar_telefono = validator("telefono", pre=True, always=True, allow_reuse=True)(sanitizar_y_validar_telefono)
    _normalize_whatsapp = validator("whatsapp", pre=True, always=True, allow_reuse=True)(normalize_whatsapp_number)


class AddDependienteRequest(BaseModel):
    nombre_apellido: str
    dni_cuit: str
    tipo_vinculo: str
    email: Optional[EmailStr] = None
    telefono: Optional[str] = None
    password: Optional[str] = None

    @validator("nombre_apellido", "dni_cuit", "tipo_vinculo", "telefono", "email", pre=True)
    def trim_strings(cls, v):
        if isinstance(v, str):
            return v.strip()
        return v

    @validator("dni_cuit")
    def validate_dni_cuit(cls, v):
        # Eliminar guiones o puntos por las dudas
        v = v.replace(".", "").replace("-", "")
        if not v.isdigit():
            raise ValueError("El DNI/CUIT debe contener solo números")
        if len(v) < 7 or len(v) > 11:
            raise ValueError("El DNI/CUIT debe tener entre 7 y 11 dígitos")
        return v

    _validar_telefono = validator("telefono", pre=True, always=True, allow_reuse=True)(sanitizar_y_validar_telefono)


class UpdateDependienteRequest(BaseModel):
    nombre_apellido: Optional[str] = None
    dni_cuit: Optional[str] = None
    email: Optional[str] = None
    telefono: Optional[str] = None
    tipo_vinculo: Optional[str] = None

    @validator("nombre_apellido", "dni_cuit", "tipo_vinculo", "telefono", "email", pre=True)
    def trim_strings(cls, v):
        if isinstance(v, str):
            return v.strip()
        return v

    @validator("dni_cuit")
    def validate_dni_cuit(cls, v):
        if v is None: return None
        v = v.replace(".", "").replace("-", "")
        if not v.isdigit():
            raise ValueError("El DNI/CUIT debe contener solo números")
        if len(v) < 7 or len(v) > 11:
            raise ValueError("El DNI/CUIT debe tener entre 7 y 11 dígitos")
        return v


class VincularEmpleadoRequest(BaseModel):
    """Busca al empleado por DNI o email. Uno de los dos es obligatorio."""
    dni: Optional[str] = None
    email: Optional[str] = None


class AdminVincularEmpleadoRequest(BaseModel):
    empleado_id: str
    comercio_id: str  # ID del perfil COMERCIO


class CreateAdminRequest(BaseModel):
    username: str
    email: EmailStr
    password: str
    nombre_apellido: str
    dni: Optional[str] = None
    rol: str


class PromoteAdminRequest(BaseModel):
    user_id: Optional[str] = None
    identificador: Optional[str] = None  # Email o DNI de un socio/usuario ya registrado
    rol: str = "ADMINISTRADOR"
    username: Optional[str] = None


class UpdateAdminRoleRequest(BaseModel):
    rol: str


class UpdateUserStatusRequest(BaseModel):
    estado: str  # Valores válidos definidos en ESTADOS_VALIDOS

    @validator("estado")
    def validate_estado(cls, v):
        if v not in ESTADOS_VALIDOS:
            raise ValueError(f"Estado inválido: {v}. Valores permitidos: {', '.join(sorted(ESTADOS_VALIDOS))}")
        return v


class UpdateGraciaRequest(BaseModel):
    dias_gracia: int
    motivo: str = "Extensión manual administrativa"


class UpdateUserRequest(BaseModel):
    nombre_apellido: Optional[str] = None
    telefono: Optional[str] = None
    municipio: Optional[str] = None
    rubro: Optional[str] = None
    email: Optional[str] = None
    whatsapp: Optional[str] = None
    whatsapp_habilitado: Optional[bool] = None

    _normalize_whatsapp = validator("whatsapp", pre=True, always=True, allow_reuse=True)(normalize_whatsapp_number)
