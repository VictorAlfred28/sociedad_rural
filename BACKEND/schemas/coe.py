"""
Esquemas Pydantic del módulo de alertas oficiales COE Corrientes.
"""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, validator


NIVELES_COE_VALIDOS = ("roja", "naranja", "amarilla", "verde", "informativa")
ESTADOS_VIGENCIA_VALIDOS = ("proxima", "vigente", "finalizada", "actualizada", "cancelada")
ESTADOS_PROCESAMIENTO_VALIDOS = ("importada", "publicada", "oculta", "error")


class CoeAlertaImportPayload(BaseModel):
    codigo_oficial: Optional[str] = Field(None, max_length=80)
    institucion_emisora: str = Field(default="COE Corrientes", max_length=120)
    nivel: str = Field(..., min_length=2, max_length=40)
    fenomeno: str = Field(..., min_length=2, max_length=200)
    titulo: Optional[str] = Field(None, max_length=240)
    texto_oficial: Optional[str] = Field(None, max_length=5000)
    departamentos_afectados: List[str] = Field(default_factory=list)
    emitida_at: Optional[str] = None
    inicio_at: Optional[str] = None
    fin_at: Optional[str] = None
    vigencia_texto: Optional[str] = Field(None, max_length=200)
    estado_vigencia: Optional[str] = None
    cancelada: bool = False
    es_historica: bool = False
    silencioso: bool = False
    url_oficial: Optional[str] = Field(None, max_length=500)
    pieza_grafica_url: Optional[str] = Field(None, max_length=500)
    pieza_svg_url: Optional[str] = Field(None, max_length=500)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @validator("departamentos_afectados", pre=True)
    def _normalizar_departamentos_lista(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [item.strip() for item in v.split(",") if item.strip()]
        if isinstance(v, list):
            return [str(item).strip() for item in v if str(item).strip()]
        return []


class CoeImportBatchRequest(BaseModel):
    source: str = Field(default="make", max_length=40)
    silencioso: bool = False
    alertas: List[CoeAlertaImportPayload] = Field(..., min_items=1, max_items=100)


class CoeSyncRequest(BaseModel):
    source: Literal["make", "admin_manual"] = "make"
    silencioso: bool = False
    incluir_historicas: bool = True
    max_historicas: int = Field(default=20, ge=0, le=100)
    fetch_detalles: bool = True


class CoeConfigUpdateDTO(BaseModel):
    activo: Optional[bool] = None
    push_roja: Optional[bool] = None
    push_naranja: Optional[bool] = None
    push_amarilla: Optional[bool] = None
    notificaciones_pausadas: Optional[bool] = None
    solo_push_zona_srnc: Optional[bool] = None
    mostrar_pieza_grafica: Optional[bool] = None
    whatsapp_modo: Optional[Literal["desactivado", "aprobacion_manual"]] = None
    whatsapp_numero_prueba: Optional[str] = Field(None, max_length=40)
    institucion_id: Optional[str] = None


class CoeAlertaVisibilidadDTO(BaseModel):
    estado_procesamiento: Literal["publicada", "oculta", "importada"]


class CoeWhatsappRevisionDTO(BaseModel):
    accion: Literal["aprobar_para_prueba", "rechazar", "pendiente"]
    mensaje_personalizado: Optional[str] = Field(None, max_length=2000)


class CoeWhatsappPruebaDTO(BaseModel):
    alerta_id: str = Field(..., min_length=10, max_length=80)
    numero_destino: str = Field(..., min_length=8, max_length=30)
    mensaje_personalizado: Optional[str] = Field(None, max_length=2000)


class CoePushPruebaDTO(BaseModel):
    alerta_id: Optional[str] = None
    titulo: Optional[str] = Field(None, max_length=120)
    mensaje: Optional[str] = Field(None, max_length=400)
