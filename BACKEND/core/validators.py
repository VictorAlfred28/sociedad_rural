import re
import unicodedata
from urllib.parse import urlparse, urlunparse

# Dominios permitidos para links de Instagram y Facebook
_SOCIAL_URL_WHITELIST = {
    # Instagram
    "instagram.com", "www.instagram.com", "m.instagram.com",
    # Facebook
    "facebook.com", "www.facebook.com", "m.facebook.com", "fb.com", "www.fb.com",
    "fb.me", "www.fb.me",
    # WhatsApp (también usado como link_externo o instagram_url en algunos flujos)
    "wa.me", "www.wa.me", "api.whatsapp.com", "chat.whatsapp.com",
}


def normalize_social_url(v):
    """Normaliza y valida URLs de redes sociales (nivel producción)."""
    if v is None:
        return None
    if not isinstance(v, str):
        return v

    v = v.strip().strip('\t\n\r')
    if not v:
        return None

    if not re.match(r'^https?://', v, re.IGNORECASE):
        v = 'https://' + v

    try:
        parsed = urlparse(v)
    except Exception:
        raise ValueError("Ingresá una URL válida (ej: instagram.com/tutienda)")

    if parsed.scheme.lower() not in ('http', 'https'):
        raise ValueError("La URL debe comenzar con http:// o https://")

    netloc = parsed.netloc or ''
    if '@' in netloc:
        netloc = netloc.split('@')[-1]
    hostname = netloc.split(':')[0].lower().strip()

    if not hostname:
        raise ValueError("Ingresá una URL con dominio válido (ej: instagram.com/tutienda)")

    labels = hostname.split('.')
    if len(labels) < 2:
        raise ValueError("El dominio no es válido. Usá un link completo (ej: instagram.com/tutienda)")
    tld = labels[-1]
    if len(tld) < 2 or not re.match(r'^[a-z]+$', tld):
        raise ValueError("El dominio no es válido. Usá un link completo (ej: instagram.com/tutienda)")
    if not all(re.match(r'^[\w\-]+$', label) for label in labels if label):
        raise ValueError("El dominio contiene caracteres inválidos")

    if hostname not in _SOCIAL_URL_WHITELIST:
        allowed = "instagram.com, facebook.com o wa.me"
        raise ValueError(
            f"Solo se permiten links de {allowed}. "
            f"El dominio '{hostname}' no está habilitado."
        )

    normalized = urlunparse((
        'https',
        hostname + ((':' + netloc.split(':')[1]) if ':' in netloc else ''),
        parsed.path,
        parsed.params,
        parsed.query,
        parsed.fragment,
    ))
    return normalized


def normalize_instagram_url(v):
    """Normaliza URLs o @usuarios de Instagram (ej: '@sociedadruralnc' -> 'https://instagram.com/sociedadruralnc')."""
    if v is None:
        return None
    if not isinstance(v, str):
        return v

    raw = v.strip().strip('\t\n\r')
    if not raw:
        return None

    if raw.startswith('@'):
        handle = raw[1:].strip().strip('/')
        if not handle or not re.match(r'^[A-Za-z0-9._]{1,30}$', handle):
            raise ValueError(
                "Usuario de Instagram inválido. Ingresá @usuario válido o el enlace completo (ej: https://instagram.com/tuinstitucion)."
            )
        raw = f"https://instagram.com/{handle}"

    return normalize_social_url(raw)


def normalize_whatsapp_url(v):
    """Normaliza URLs o números de WhatsApp."""
    if v is None:
        return None
    if not isinstance(v, str):
        return v

    v = v.strip().strip('\t\n\r')
    if not v:
        return None

    numero_raw = re.sub(r'[\s\-\(\)\+]', '', v)
    if numero_raw.isdigit():
        if len(numero_raw) == 10:
            numero_raw = '549' + numero_raw
        elif len(numero_raw) == 11 and numero_raw.startswith('0'):
            numero_raw = '549' + numero_raw[1:]
        return f'https://wa.me/{numero_raw}'

    if not re.match(r'^https?://', v, re.IGNORECASE):
        v = 'https://' + v

    try:
        parsed = urlparse(v)
    except Exception:
        raise ValueError("Ingresá un número de WhatsApp o link wa.me válido")

    hostname = (parsed.netloc or '').split(':')[0].lower().strip()
    if '@' in hostname:
        hostname = hostname.split('@')[-1]

    wa_domains = {'wa.me', 'www.wa.me', 'api.whatsapp.com', 'chat.whatsapp.com', 'whatsapp.com', 'www.whatsapp.com'}
    if hostname not in wa_domains:
        raise ValueError(
            f"Solo se permiten links de WhatsApp (wa.me). "
            f"El dominio '{hostname}' no está habilitado para este campo."
        )

    return v


def normalize_whatsapp_number(v):
    """Limpia el número de WhatsApp guardando solo dígitos."""
    if v is None:
        return None
    if not isinstance(v, str):
        return v
    v = v.strip()
    if not v:
        return None
    numero_raw = re.sub(r'\D', '', v)
    if not numero_raw:
        return None
    if len(numero_raw) == 10:
        return '549' + numero_raw
    if len(numero_raw) == 11 and numero_raw.startswith('0'):
        return '549' + numero_raw[1:]
    if len(numero_raw) == 12 and numero_raw.startswith('54') and not numero_raw.startswith('549'):
        return '549' + numero_raw[2:]
    return numero_raw


def sanitizar_y_validar_telefono(telefono: str) -> str:
    if not telefono:
        return telefono
    t_limpio = re.sub(r'[\s\-]', '', str(telefono))

    if not t_limpio:
        raise ValueError("El teléfono solo puede contener números")

    if not t_limpio.isdigit():
        raise ValueError("El teléfono solo puede contener números")

    if len(t_limpio) < 8 or len(t_limpio) > 15:
        raise ValueError("Ingresá un número de teléfono válido (entre 8 y 15 dígitos)")
    return t_limpio


def slugify(value: str) -> str:
    value = unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode('ascii')
    value = re.sub(r'[^\w\s-]', '', value.lower())
    return re.sub(r'[-\s]+', '-', value).strip('-_')
