import os
import logging
import firebase_admin
from firebase_admin import credentials
from supabase import create_client, Client, ClientOptions

from core.config import SUPABASE_URL, SUPABASE_SERVICE_KEY, SUPABASE_ANON_KEY

logger = logging.getLogger(__name__)

if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
    raise ValueError(
        "Faltan variables de entorno SUPABASE_URL o SUPABASE_SERVICE_ROLE_KEY"
    )

if not SUPABASE_ANON_KEY:
    raise ValueError(
        "Falta variable de entorno SUPABASE_ANON_KEY. Esto es requerido para autenticación de usuarios (login)."
    )

# Inicializar cliente Supabase con ClientOptions
opts = ClientOptions(auto_refresh_token=False, persist_session=False)
supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY, options=opts)

# Cliente singleton con ANON_KEY para autenticación de usuarios (login)
# Evita crear un nuevo client en cada request de login (memory leak)
supabase_anon: Client = create_client(SUPABASE_URL, SUPABASE_ANON_KEY, options=opts)


# --- INICIALIZAR FIREBASE ADMIN ---
def get_formatted_private_key() -> str:
    raw_key = os.environ.get("FIREBASE_PRIVATE_KEY", "")
    if not raw_key:
        return ""
    if raw_key.startswith('"') and raw_key.endswith('"'):
        raw_key = raw_key[1:-1]

    formatted_key = raw_key.replace("\\n", "\n")

    if "-----BEGIN PRIVATE KEY-----" in formatted_key:
        try:
            key_body = formatted_key.split("-----BEGIN PRIVATE KEY-----")[1].split(
                "-----END PRIVATE KEY-----"
            )[0]
            clean_body = (
                key_body.replace(" ", "")
                .replace("\\n", "")
                .replace("\n", "")
                .replace("\r", "")
            )
            chunks = [clean_body[i : i + 64] for i in range(0, len(clean_body), 64)]
            formatted_key = (
                "-----BEGIN PRIVATE KEY-----\n"
                + "\n".join(chunks)
                + "\n-----END PRIVATE KEY-----\n"
            )
        except Exception:
            pass

    return formatted_key


def init_firebase() -> None:
    """Inicializa Firebase Admin si existen credenciales válidas en el entorno."""
    try:
        firebase_admin.get_app()
        return
    except ValueError:
        pass

    firebase_cred_json = {
        "type": os.environ.get("FIREBASE_TYPE", "service_account"),
        "project_id": os.environ.get("FIREBASE_PROJECT_ID"),
        "private_key_id": os.environ.get("FIREBASE_PRIVATE_KEY_ID"),
        "private_key": get_formatted_private_key(),
        "client_email": os.environ.get("FIREBASE_CLIENT_EMAIL"),
        "client_id": os.environ.get("FIREBASE_CLIENT_ID"),
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
        "client_x509_cert_url": (
            f"https://www.googleapis.com/robot/v1/metadata/x509/"
            f"{os.environ.get('FIREBASE_CLIENT_EMAIL', '').replace('@', '%40')}"
        ),
        "universe_domain": "googleapis.com",
    }
    if firebase_cred_json.get("project_id") and firebase_cred_json.get("private_key"):
        try:
            cred = credentials.Certificate(firebase_cred_json)
            firebase_admin.initialize_app(cred)
            logger.info("Firebase Admin configurado correctamente.")
        except Exception as e:
            logger.info(f"Warning: Firebase Admin no pudo inicializarse: {e}")
    else:
        logger.info(
            "Warning: Faltan credenciales de Firebase en el entorno, Push Notifications deshabilitadas."
        )


init_firebase()
