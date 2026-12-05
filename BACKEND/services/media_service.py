from typing import Optional
from uuid import uuid4
import requests

from core.database import supabase
from services.image_optimizer import optimizar_imagen_para_storage


def procesar_imagen_evento(media_url: str, post_id: str) -> Optional[str]:
    if not media_url:
        raise ValueError("media_url no puede ser nulo")

    r = requests.get(media_url, stream=True, timeout=10)
    r.raise_for_status()

    raw_bytes = r.content
    raw_ct = r.headers.get("Content-Type", "image/jpeg").split(";")[0].strip()
    opt_bytes, ext, content_type = optimizar_imagen_para_storage(
        raw_bytes,
        filename=f"{post_id}.jpg",
        content_type=raw_ct,
        max_dim=1400,
        quality=80,
    )
    filename = f"{post_id}_{uuid4().hex[:8]}.{ext}"

    supabase.storage.from_("imagenes-eventos").upload(
        file=opt_bytes, path=filename, file_options={"content-type": content_type}
    )

    url_publica = supabase.storage.from_("imagenes-eventos").get_public_url(filename)
    return url_publica
