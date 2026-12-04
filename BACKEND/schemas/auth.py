from typing import Optional
from pydantic import BaseModel, EmailStr, validator

from core.validators import sanitizar_y_validar_telefono


class RegisterRequest(BaseModel):
    nombre_apellido: str
    dni_cuit: str
    email: EmailStr
    telefono: str
    rol: Optional[str] = "SOCIO"
    municipio: Optional[str] = None
    provincia: Optional[str] = None  # Provincia del socio/comercio
    rubro: Optional[str] = None
    direccion: Optional[str] = None
    barrio: Optional[str] = None  # Barrio/localidad de residencia
    es_profesional: Optional[bool] = False
    password: Optional[str] = None
    isStudent: Optional[bool] = False
    studentCertificate: Optional[str] = None

    _validar_telefono = validator("telefono", pre=True, always=True, allow_reuse=True)(sanitizar_y_validar_telefono)


class LoginRequest(BaseModel):
    identificador: str
    password: str


class ForgotPasswordRequest(BaseModel):
    identificador: str
    mensaje: Optional[str] = None


class ResetPasswordRequest(BaseModel):
    new_password: Optional[str] = "SRNC2026!"


class ChangePasswordRequest(BaseModel):
    new_password: str


class RefreshSessionRequest(BaseModel):
    refresh_token: str
