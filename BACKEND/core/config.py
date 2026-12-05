import os
import pytz
from dotenv import load_dotenv

# Directorio raíz del backend (BACKEND/)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# =============================================================================
# ESTADOS DE CUENTA — FUENTE ÚNICA DE VERDAD
# =============================================================================
# Estados que permiten login y acceso al sistema (con posibles restricciones de features)
ESTADOS_ACTIVOS: frozenset = frozenset({"APROBADO", "RESTRINGIDO"})

# Estados que bloquean completamente el acceso de familiares vinculados al titular
# Si el titular tiene uno de estos estados, sus familiares no pueden operar.
ESTADOS_BLOQUEANTES: frozenset = frozenset({"RESTRINGIDO", "SUSPENDIDO", "RECHAZADO"})

# Todos los estados válidos del sistema (para validación en endpoints admin)
ESTADOS_VALIDOS: frozenset = frozenset({"PENDIENTE", "APROBADO", "RECHAZADO", "SUSPENDIDO", "RESTRINGIDO"})

# Mensaje estandarizado para el frontend cuando el titular está restringido
MSG_TITULAR_RESTRINGIDO = (
    "TITULAR_RESTRINGIDO: Tu cuenta está limitada porque el socio titular "
    "tiene restricciones en su cuenta. Comunicate con la administración."
)

# Usuarios excluidos permanentemente de recordatorios y mora
# Cargados desde variable de entorno: EMAILS_EXCLUIDOS_MORA="email1@x.com,email2@x.com"
_raw_excluidos = os.getenv("EMAILS_EXCLUIDOS_MORA", "")
EMAILS_EXCLUIDOS_MORA: frozenset = frozenset(
    e.strip().lower() for e in _raw_excluidos.split(",") if e.strip()
)

# Identificador UUID estable del Administrador Raíz (complementario a profiles.es_admin_raiz)
ROOT_ADMIN_USER_ID: str = os.getenv(
    "ROOT_ADMIN_USER_ID", "467290c0-3061-4bab-930b-791236a824f1"
).strip().lower()

# --- CONFIGURACIÓN DE OBSERVABILIDAD SEGURA ---
ENV = os.getenv("ENV", "production").lower()
IS_DEV = (ENV == "development")
DEBUG_AUTH = os.getenv("DEBUG_AUTH", "false").lower() == "true"

# --- FEATURE / MÓDULO QR DINÁMICO ---
ENABLE_DYNAMIC_QR = True

# --- FEATURE FLAG: INTEGRACIÓN COE CORRIENTES (DESACTIVADO POR DEFECTO) ---
COE_INTEGRATION_ENABLED = os.getenv("COE_INTEGRATION_ENABLED", "false").lower() == "true"
COE_SOURCE_URL = os.getenv("COE_SOURCE_URL", "https://coe.corrientes.gob.ar/alertas")

# --- ZONA HORARIA ARGENTINA ---
TZ_ARGENTINA = pytz.timezone("America/Argentina/Buenos_Aires")

# --- VARIABLES SUPABASE ---
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")
SUPABASE_JWT_SECRET = os.getenv("SUPABASE_JWT_SECRET", "").strip()

# --- CACHÉ DE AUTENTICACIÓN (TTL corto, invalidable en mutaciones de rol/estado) ---
AUTH_TOKEN_CACHE_TTL_SECONDS = int(os.getenv("AUTH_TOKEN_CACHE_TTL_SECONDS", "45"))
AUTH_ADMIN_CACHE_TTL_SECONDS = int(os.getenv("AUTH_ADMIN_CACHE_TTL_SECONDS", "30"))
