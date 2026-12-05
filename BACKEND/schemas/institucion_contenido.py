import re
from datetime import date
from typing import List, Optional

from pydantic import BaseModel, EmailStr, validator

from core.validators import sanitizar_y_validar_telefono

# ─── LÍMITES CENTRALIZADOS DE CONTENIDO E IMÁGENES ──────────────────────────
MAX_IMAGES_PER_PUBLICACION = 5
MAX_IMAGE_SIZE_MB = 5
MAX_IMAGE_SIZE_BYTES = MAX_IMAGE_SIZE_MB * 1024 * 1024

TIPOS_PUBLICACION_VALIDOS = ("actividad", "servicio", "novedad")
ESTADOS_PUBLICACION_INSTITUCION = ("borrador", "publicado")
ESTADOS_MODERACION_ADMIN = ("borrador", "publicado", "oculto")
CARPETAS_MEDIA_VALIDAS = ("logo", "portada", "actividad", "servicio", "novedad")


def _limpiar_texto_opcional(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip()
    return s if s else None


class InstitucionInfoUpdateDTO(BaseModel):
    """Pestaña 1 — Información institucional (edición, sin crear duplicados)."""

    denominacion: Optional[str] = None
    tipo_institucion: Optional[str] = None
    descripcion: Optional[str] = None
    municipio: Optional[str] = None
    barrio: Optional[str] = None
    provincia: Optional[str] = None
    domicilio_fisico: Optional[str] = None
    personeria_juridica: Optional[str] = None
    presidente_nombre: Optional[str] = None
    presidente_dni: Optional[str] = None
    presidente_telefono: Optional[str] = None
    info_adicional: Optional[str] = None
    logo_url: Optional[str] = None
    imagen_portada_url: Optional[str] = None

    @validator("denominacion", pre=True)
    def validar_denominacion(cls, v):
        if v is None:
            return None
        s = str(v).strip()
        if not s:
            raise ValueError("El nombre de la institución no puede quedar vacío.")
        return s

    @validator("presidente_dni", pre=True)
    def validar_presidente_dni(cls, v):
        if v is None or str(v).strip() == "":
            return None
        digitos = re.sub(r"\D", "", str(v))
        if len(digitos) < 7 or len(digitos) > 11:
            raise ValueError("El DNI del presidente debe tener entre 7 y 11 dígitos.")
        return digitos

    _validar_pres_tel = validator("presidente_telefono", pre=True, always=True, allow_reuse=True)(
        sanitizar_y_validar_telefono
    )


class InstitucionContactoUpdateDTO(BaseModel):
    """Pestaña 5 — Contacto institucional (edición, sin crear duplicados)."""

    telefono: Optional[str] = None
    whatsapp: Optional[str] = None
    email: Optional[EmailStr] = None
    domicilio_fisico: Optional[str] = None
    municipio: Optional[str] = None
    barrio: Optional[str] = None
    sitio_web: Optional[str] = None
    instagram_url: Optional[str] = None
    facebook_url: Optional[str] = None
    ubicacion_maps: Optional[str] = None

    @validator("email", "sitio_web", "instagram_url", "facebook_url", "ubicacion_maps", "domicilio_fisico", "barrio", pre=True)
    def trim_optionals(cls, v):
        return _limpiar_texto_opcional(v)

    @validator("whatsapp", pre=True)
    def validar_whatsapp(cls, v):
        if v is None or str(v).strip() == "":
            return None
        return sanitizar_y_validar_telefono(v)

    _validar_telefono = validator("telefono", pre=True, always=True, allow_reuse=True)(sanitizar_y_validar_telefono)


class PublicacionInstitucionCreateDTO(BaseModel):
    """Creación de publicación institucional (actividad, servicio o novedad)."""

    tipo: str
    titulo: str
    descripcion: str
    fecha_evento: Optional[date] = None
    horario: Optional[str] = None
    lugar: Optional[str] = None
    info_adicional: Optional[str] = None
    imagenes: List[str] = []
    estado: str = "publicado"

    @validator("tipo", pre=True)
    def validar_tipo(cls, v):
        val = str(v or "").strip().lower()
        if val not in TIPOS_PUBLICACION_VALIDOS:
            raise ValueError(f"Tipo inválido. Valores permitidos: {', '.join(TIPOS_PUBLICACION_VALIDOS)}.")
        return val

    @validator("titulo", "descripcion", pre=True)
    def validar_obligatorios(cls, v):
        s = str(v or "").strip()
        if not s:
            raise ValueError("Este campo es obligatorio.")
        return s

    @validator("titulo")
    def validar_largo_titulo(cls, v):
        if len(v) > 180:
            raise ValueError("El título no puede superar los 180 caracteres.")
        return v

    @validator("horario", "lugar", "info_adicional", pre=True)
    def trim_opcionales(cls, v):
        return _limpiar_texto_opcional(v)

    @validator("fecha_evento", pre=True)
    def parse_empty_date(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return v

    @validator("imagenes")
    def validar_imagenes(cls, v):
        limpias = [str(u).strip() for u in (v or []) if str(u).strip()]
        if len(limpias) > MAX_IMAGES_PER_PUBLICACION:
            raise ValueError(f"Se permiten como máximo {MAX_IMAGES_PER_PUBLICACION} imágenes por publicación.")
        for url in limpias:
            if not (url.startswith("https://") or url.startswith("http://")):
                raise ValueError("Cada imagen debe tener una URL válida.")
        return limpias

    @validator("estado", pre=True)
    def validar_estado(cls, v):
        val = str(v or "publicado").strip().lower()
        if val not in ESTADOS_PUBLICACION_INSTITUCION:
            raise ValueError("Estado inválido. Una institución solo puede guardar como 'borrador' o 'publicado'.")
        return val


class PublicacionInstitucionUpdateDTO(BaseModel):
    """Actualización parcial de una publicación propia de la institución."""

    titulo: Optional[str] = None
    descripcion: Optional[str] = None
    fecha_evento: Optional[date] = None
    horario: Optional[str] = None
    lugar: Optional[str] = None
    info_adicional: Optional[str] = None
    imagenes: Optional[List[str]] = None
    estado: Optional[str] = None

    @validator("titulo", "descripcion", pre=True)
    def validar_no_vacios(cls, v):
        if v is None:
            return None
        s = str(v).strip()
        if not s:
            raise ValueError("Este campo no puede quedar vacío.")
        return s

    @validator("horario", "lugar", "info_adicional", pre=True)
    def trim_opcionales(cls, v):
        return _limpiar_texto_opcional(v)

    @validator("fecha_evento", pre=True)
    def parse_empty_date(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return v

    @validator("imagenes")
    def validar_imagenes(cls, v):
        if v is None:
            return None
        limpias = [str(u).strip() for u in v if str(u).strip()]
        if len(limpias) > MAX_IMAGES_PER_PUBLICACION:
            raise ValueError(f"Se permiten como máximo {MAX_IMAGES_PER_PUBLICACION} imágenes por publicación.")
        for url in limpias:
            if not (url.startswith("https://") or url.startswith("http://")):
                raise ValueError("Cada imagen debe tener una URL válida.")
        return limpias

    @validator("estado", pre=True)
    def validar_estado(cls, v):
        if v is None:
            return None
        val = str(v).strip().lower()
        if val not in ESTADOS_PUBLICACION_INSTITUCION:
            raise ValueError("Estado inválido. Solo se permite 'borrador' o 'publicado'.")
        return val


class ModeracionPublicacionDTO(BaseModel):
    """Moderación administrativa independiente de permisos de edición de la institución."""

    estado: str
    motivo_moderacion: Optional[str] = None

    @validator("estado", pre=True)
    def validar_estado(cls, v):
        val = str(v or "").strip().lower()
        if val not in ESTADOS_MODERACION_ADMIN:
            raise ValueError(f"Estado de moderación inválido. Permitidos: {', '.join(ESTADOS_MODERACION_ADMIN)}.")
        return val


class EliminarMediaRequest(BaseModel):
    url: str
