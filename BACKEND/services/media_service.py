from typing import Optional
from uuid import uuid4
import requests

from core.database import supabase


def procesar_imagen_evento(media_url: str, post_id: str) -> Optional[str]:
    if not media_url:
        raise ValueError("media_url no puede ser nulo")

    r = requests.get(media_url, stream=True, timeout=10)
    r.raise_for_status()

    file_bytes = r.content
    filename = f"{post_id}_{uuid4().hex[:8]}.jpg"

    supabase.storage.from_("imagenes-eventos").upload(
        file=file_bytes, path=filename, file_options={"content-type": "image/jpeg"}
    )

    url_publica = supabase.storage.from_("imagenes-eventos").get_public_url(filename)
    return url_publica
