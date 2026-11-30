import io
import logging
import uuid
from typing import Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException, UploadFile

from core.config import SUPABASE_URL
from core.database import supabase
from schemas.institucion_contenido import (
    CARPETAS_MEDIA_VALIDAS,
    MAX_IMAGE_SIZE_BYTES,
    MAX_IMAGE_SIZE_MB,
)

logger = logging.getLogger(__name__)

INSTITUCIONES_BUCKET = "instituciones-media"
MIN_IMAGE_DIM = 32
MAX_ORIGINAL_DIM = 10000
MAX_OPTIMIZED_DIM_DEFAULT = 1600
MAX_OPTIMIZED_DIM_LOGO = 640
WEBP_QUALITY = 82
JPEG_QUALITY = 84


def detectar_tipo_imagen_real(content: bytes) -> Optional[str]:
    """
    Valida el tipo REAL del archivo inspeccionando los magic bytes del encabezado
    (no confía únicamente en la extensión ni en el header Content-Type del cliente).
    Retorna: 'jpeg' | 'png' | 'webp' | 'avif' | None
    """
    if not content or len(content) < 12:
        return None
    if content[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if content[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp"
    # ISO BMFF / AVIF: bytes 4..8 == 'ftyp' y brand avif/avis
    if content[4:8] == b"ftyp" and content[8:12] in (b"avif", b"avis", b"mif1"):
        if b"avif" in content[:32] or b"avis" in content[:32]:
            return "avif"
    return None


def validar_y_optimizar_imagen(
    content: bytes,
    carpeta: str = "actividad",
) -> Tuple[bytes, str, str, int, int]:
    """
    Valida formato real, tamaño (<= 5MB) y dimensiones, auto-orienta EXIF,
    redimensiona sin distorsión y optimiza a WebP (o JPEG fallback).
    Retorna: (bytes_optimizados, extension, content_type, width, height)
    """
    if not content:
        raise HTTPException(status_code=400, detail="El archivo de imagen está vacío.")

    if len(content) > MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(
            status_code=400,
            detail=f"La imagen supera el tamaño máximo permitido de {MAX_IMAGE_SIZE_MB} MB.",
        )

    tipo_real = detectar_tipo_imagen_real(content)
    if not tipo_real:
        raise HTTPException(
            status_code=400,
            detail="Archivo inválido. Solo se admiten imágenes reales en formato JPG, PNG, WebP o AVIF.",
        )

    max_dim = MAX_OPTIMIZED_DIM_LOGO if carpeta == "logo" else MAX_OPTIMIZED_DIM_DEFAULT

    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(content)) as img:
            img.verify()

        with Image.open(io.BytesIO(content)) as img:
            img = ImageOps.exif_transpose(img)
            width, height = img.size

            if width < MIN_IMAGE_DIM or height < MIN_IMAGE_DIM:
                raise HTTPException(
                    status_code=400,
                    detail=f"La imagen es demasiado pequeña (mínimo {MIN_IMAGE_DIM}x{MIN_IMAGE_DIM} píxeles).",
                )
            if width > MAX_ORIGINAL_DIM or height > MAX_ORIGINAL_DIM:
                raise HTTPException(
                    status_code=400,
                    detail="Las dimensiones de la imagen superan el máximo soportado.",
                )

            # Redimensionar manteniendo proporción si excede max_dim
            if width > max_dim or height > max_dim:
                img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
                width, height = img.size

            has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)

            # Exportar a WebP optimizado (preserva transparencia en logos PNG y reduce peso)
            out_buf = io.BytesIO()
            try:
                img_to_save = img.convert("RGBA") if has_alpha else img.convert("RGB")
                img_to_save.save(out_buf, format="WEBP", quality=WEBP_QUALITY, method=4)
                optimized_bytes = out_buf.getvalue()
                return optimized_bytes, "webp", "image/webp", width, height
            except Exception:
                # Fallback a PNG (si tiene transparencia) o JPEG
                out_buf = io.BytesIO()
                if has_alpha:
                    img.convert("RGBA").save(out_buf, format="PNG", optimize=True)
                    return out_buf.getvalue(), "png", "image/png", width, height
                img.convert("RGB").save(out_buf, format="JPEG", quality=JPEG_QUALITY, optimize=True)
                return out_buf.getvalue(), "jpg", "image/jpeg", width, height

    except HTTPException:
        raise
    except ImportError:
        # Si Pillow no estuviera disponible en algún entorno de test, devolvemos el original ya validado por magic bytes
        ext_map = {"jpeg": ("jpg", "image/jpeg"), "png": ("png", "image/png"), "webp": ("webp", "image/webp"), "avif": ("avif", "image/avif")}
        ext, mime = ext_map[tipo_real]
        return content, ext, mime, 0, 0
    except Exception as e:
        if tipo_real == "avif":
            # Algunas builds de Pillow no traen codec AVIF; si los magic bytes son AVIF válidos, lo conservamos seguro
            return content, "avif", "image/avif", 0, 0
        logger.warning(f"[INST_MEDIA] Imagen corrupta o no decodificable: {e}")
        raise HTTPException(
            status_code=400,
            detail="No se pudo procesar la imagen. Verificá que el archivo no esté dañado.",
        )


def _asegurar_bucket_instituciones():
    try:
        supabase.storage.get_bucket(INSTITUCIONES_BUCKET)
    except Exception:
        try:
            supabase.storage.create_bucket(
                INSTITUCIONES_BUCKET,
                options={
                    "public": True,
                    "file_size_limit": MAX_IMAGE_SIZE_BYTES,
                    "allowed_mime_types": ["image/jpeg", "image/png", "image/webp", "image/avif"],
                },
            )
        except Exception as err:
            logger.warning(f"[INST_MEDIA] No se pudo verificar/crear bucket '{INSTITUCIONES_BUCKET}': {err}")


async def subir_imagen_institucion(
    institucion_id: str,
    file: UploadFile,
    carpeta: str = "actividad",
) -> Dict[str, object]:
    """Valida, optimiza y sube una imagen al bucket instituciones-media bajo {institucion_id}/{carpeta}/."""
    carpeta_norm = (carpeta or "actividad").strip().lower()
    if carpeta_norm not in CARPETAS_MEDIA_VALIDAS:
        raise HTTPException(
            status_code=400,
            detail=f"Carpeta de destino inválida. Permitidas: {', '.join(CARPETAS_MEDIA_VALIDAS)}.",
        )

    raw_bytes = await file.read()
    opt_bytes, ext, content_type, width, height = validar_y_optimizar_imagen(raw_bytes, carpeta=carpeta_norm)

    storage_path = f"{institucion_id}/{carpeta_norm}/{uuid.uuid4().hex}.{ext}"
    _asegurar_bucket_instituciones()

    try:
        supabase.storage.from_(INSTITUCIONES_BUCKET).upload(
            path=storage_path,
            file=opt_bytes,
            file_options={"content-type": content_type, "upsert": "false"},
        )
    except Exception as st_err:
        logger.error(f"[INST_MEDIA] Error subiendo a Storage ({storage_path}): {st_err}")
        raise HTTPException(
            status_code=500,
            detail="No se pudo guardar la imagen en el almacenamiento. Verificá que la migración SQL Etapa 2 fue ejecutada.",
        )

    public_url = f"{SUPABASE_URL}/storage/v1/object/public/{INSTITUCIONES_BUCKET}/{storage_path}"
    return {
        "url": public_url,
        "path": storage_path,
        "content_type": content_type,
        "size_bytes": len(opt_bytes),
        "original_bytes": len(raw_bytes),
        "width": width,
        "height": height,
    }


def extraer_storage_path(url: Optional[str]) -> Optional[str]:
    """Extrae la ruta interna relativa al bucket instituciones-media desde una URL pública."""
    if not url or not isinstance(url, str):
        return None
    marker = f"/storage/v1/object/public/{INSTITUCIONES_BUCKET}/"
    idx = url.find(marker)
    if idx == -1:
        return None
    path = url[idx + len(marker) :].split("?", 1)[0].strip("/")
    return path or None


def validar_propiedad_urls_media(urls: Iterable[str], institucion_id: str) -> None:
    """
    Si una URL apunta al bucket instituciones-media, exige que pertenezca
    estrictamente a la carpeta {institucion_id}/ para evitar manipulación cruzada.
    """
    prefix = f"{institucion_id}/"
    for url in urls or []:
        path = extraer_storage_path(url)
        if path is not None and not path.startswith(prefix):
            raise HTTPException(
                status_code=403,
                detail="No tenés permiso para referenciar imágenes pertenecientes a otra institución.",
            )


def eliminar_imagenes_storage(
    urls: Iterable[str],
    institucion_id_owner: Optional[str] = None,
) -> int:
    """
    Elimina archivos de Storage en instituciones-media para evitar archivos huérfanos.
    Si institucion_id_owner está definido, SOLO elimina rutas bajo {institucion_id_owner}/.
    """
    paths_to_delete: List[str] = []
    prefix = f"{institucion_id_owner}/" if institucion_id_owner else None

    for url in urls or []:
        path = extraer_storage_path(url)
        if not path:
            continue
        if prefix and not path.startswith(prefix):
            continue
        paths_to_delete.append(path)

    if not paths_to_delete:
        return 0

    try:
        supabase.storage.from_(INSTITUCIONES_BUCKET).remove(paths_to_delete)
        logger.info(f"[INST_MEDIA] Eliminados {len(paths_to_delete)} archivo(s) de {INSTITUCIONES_BUCKET}")
        return len(paths_to_delete)
    except Exception as err:
        logger.warning(f"[INST_MEDIA] No se pudieron eliminar archivos huérfanos {paths_to_delete}: {err}")
        return 0
