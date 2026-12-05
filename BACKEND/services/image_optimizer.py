"""
Servicio centralizado de optimización de imágenes a WebP antes de subir a Supabase Storage.
- Comprime JPG/PNG/WebP/etc. a WebP (preservando transparencia y orientación EXIF).
- Respeta intactos los archivos no-imagen (por ejemplo, comprobantes o constancias en PDF).
- Ante cualquier archivo no decodificable o ausencia de Pillow, hace fallback seguro al original.
"""

from __future__ import annotations

import io
import logging
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

_DEFAULT_MAX_DIM = 1400
_DEFAULT_WEBP_QUALITY = 80
_DEFAULT_JPEG_QUALITY = 84


def _infer_ext(filename: Optional[str], content_type: Optional[str]) -> str:
    if filename and "." in filename:
        ext = filename.rsplit(".", 1)[-1].strip().lower()
        if ext and len(ext) <= 5 and ext.isalnum():
            return ext
    ct = (content_type or "").lower()
    if "pdf" in ct:
        return "pdf"
    if "webp" in ct:
        return "webp"
    if "png" in ct:
        return "png"
    return "jpg"


def _es_pdf(content: bytes, filename: Optional[str], content_type: Optional[str]) -> bool:
    if content[:4] == b"%PDF":
        return True
    ct = (content_type or "").lower()
    if "pdf" in ct:
        return True
    if filename and filename.strip().lower().endswith(".pdf"):
        return True
    return False


def optimizar_imagen_para_storage(
    content: bytes,
    filename: Optional[str] = None,
    content_type: Optional[str] = None,
    *,
    max_dim: int = _DEFAULT_MAX_DIM,
    quality: int = _DEFAULT_WEBP_QUALITY,
) -> Tuple[bytes, str, str]:
    """
    Optimiza una imagen en memoria a WebP (con fallback seguro si es PDF o no es decodificable).
    Retorna: (bytes_finales, extension_sin_punto, mime_type)
    """
    orig_ext = _infer_ext(filename, content_type)
    orig_mime = content_type or (
        "application/pdf" if orig_ext == "pdf" else f"image/{'jpeg' if orig_ext in ('jpg', 'jpeg') else orig_ext}"
    )

    if not content:
        return content, orig_ext, orig_mime

    if _es_pdf(content, filename, content_type):
        return content, "pdf", "application/pdf"

    # Si el content_type existe y explícitamente no es imagen ni octet-stream, no tocar
    ct_lower = (content_type or "").lower()
    if ct_lower and not ct_lower.startswith("image/") and ct_lower != "application/octet-stream":
        return content, orig_ext, orig_mime

    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(content)) as img:
            # No re-codificar GIFs animados para no perder animación
            if getattr(img, "is_animated", False):
                return content, orig_ext, orig_mime

            img = ImageOps.exif_transpose(img)
            orig_w, orig_h = img.size
            resized = False
            if orig_w > max_dim or orig_h > max_dim:
                img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
                resized = True

            has_alpha = img.mode in ("RGBA", "LA") or (
                img.mode == "P" and "transparency" in img.info
            )

            out_buf = io.BytesIO()
            try:
                img_to_save = img.convert("RGBA") if has_alpha else img.convert("RGB")
                img_to_save.save(out_buf, format="WEBP", quality=quality, method=4)
                opt_bytes = out_buf.getvalue()
                # Si ya era WebP, no se redimensionó y el resultado no achicó, conservar el original
                if orig_ext == "webp" and not resized and len(opt_bytes) >= len(content):
                    return content, "webp", "image/webp"
                if len(opt_bytes) < len(content) or resized or orig_ext != "webp":
                    return opt_bytes, "webp", "image/webp"
                return content, orig_ext, orig_mime
            except Exception:
                # Fallback a JPEG/PNG si el codec WebP no estuviera disponible
                out_buf = io.BytesIO()
                if has_alpha:
                    img.convert("RGBA").save(out_buf, format="PNG", optimize=True)
                    fb_bytes = out_buf.getvalue()
                    if len(fb_bytes) < len(content) or resized:
                        return fb_bytes, "png", "image/png"
                else:
                    img.convert("RGB").save(
                        out_buf, format="JPEG", quality=_DEFAULT_JPEG_QUALITY, optimize=True
                    )
                    fb_bytes = out_buf.getvalue()
                    if len(fb_bytes) < len(content) or resized:
                        return fb_bytes, "jpg", "image/jpeg"
                return content, orig_ext, orig_mime
    except ImportError:
        return content, orig_ext, orig_mime
    except Exception as exc:
        logger.debug(f"[IMAGE_OPTIMIZER] Fallback sin optimizar ({filename}): {exc}")
        return content, orig_ext, orig_mime
