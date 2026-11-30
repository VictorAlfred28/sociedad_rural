"""Tests unitarios de Instituciones Etapa 2: CRUD contenidos, optimización media, límites y seguridad."""
import io
import os
import sys
import types
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from schemas.institucion_contenido import (
    MAX_IMAGE_SIZE_BYTES,
    MAX_IMAGES_PER_PUBLICACION,
    InstitucionContactoUpdateDTO,
    InstitucionInfoUpdateDTO,
    ModeracionPublicacionDTO,
    PublicacionInstitucionCreateDTO,
    PublicacionInstitucionUpdateDTO,
)


def _install_stubs():
    class _FakeLimiter:
        def __init__(self, **kw):
            pass

        def limit(self, *a, **kw):
            def dec(fn):
                return fn

            return dec

    for mod_name, attrs in [
        ("dotenv", {"load_dotenv": lambda *a, **kw: None}),
        ("pytz", {"timezone": lambda tz: MagicMock()}),
        (
            "requests",
            {
                "post": MagicMock(),
                "get": MagicMock(),
                "exceptions": types.SimpleNamespace(
                    Timeout=TimeoutError, ConnectionError=ConnectionError, RequestException=Exception
                ),
            },
        ),
        (
            "supabase",
            {"create_client": lambda *a, **kw: MagicMock(), "Client": object, "ClientOptions": lambda **kw: MagicMock()},
        ),
        (
            "firebase_admin",
            {
                "get_app": MagicMock(side_effect=ValueError("no app")),
                "initialize_app": MagicMock(),
                "credentials": types.SimpleNamespace(Certificate=MagicMock()),
                "messaging": MagicMock(),
            },
        ),
        ("firebase_admin.credentials", {"Certificate": MagicMock()}),
        ("firebase_admin.messaging", {"MulticastMessage": MagicMock()}),
        ("slowapi", {"Limiter": _FakeLimiter, "_rate_limit_exceeded_handler": MagicMock()}),
        ("slowapi.util", {"get_remote_address": MagicMock()}),
        ("slowapi.errors", {"RateLimitExceeded": Exception}),
    ]:
        need_stub = False
        try:
            loaded = __import__(mod_name, fromlist=["*"])
            if any(not hasattr(loaded, k) for k in attrs):
                need_stub = True
        except ImportError:
            need_stub = True
        if need_stub:
            m = types.ModuleType(mod_name)
            for k, v in attrs.items():
                setattr(m, k, v)
            sys.modules[mod_name] = m

    os.environ.setdefault("SUPABASE_URL", "https://dummy.supabase.co")
    os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "dummy-key")
    os.environ.setdefault("SUPABASE_ANON_KEY", "dummy-anon")


def _make_image_bytes(fmt: str = "PNG", size=(200, 150)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    mode = "RGBA" if fmt == "PNG" else "RGB"
    img = Image.new(mode, size, color=(34, 120, 60))
    img.save(buf, format=fmt)
    return buf.getvalue()


# ─── TESTS DE SCHEMAS Y LÍMITES ──────────────────────────────────────────────

def test_publicacion_creacion_valida_actividad_con_5_imagenes():
    imgs = [f"https://dummy.supabase.co/storage/v1/object/public/instituciones-media/inst-1/actividad/{i}.webp" for i in range(MAX_IMAGES_PER_PUBLICACION)]
    dto = PublicacionInstitucionCreateDTO(
        tipo="actividad",
        titulo="Jornada Ganadera 2026",
        descripcion="Capacitación abierta sobre manejo de pasturas.",
        fecha_evento="2026-12-10",
        horario="09:00 a 13:00 hs",
        lugar="Predio Ferial",
        imagenes=imgs,
        estado="publicado",
    )
    assert dto.tipo == "actividad"
    assert len(dto.imagenes) == 5


def test_publicacion_rechaza_mas_de_5_imagenes():
    imgs = [f"https://example.com/{i}.webp" for i in range(MAX_IMAGES_PER_PUBLICACION + 1)]
    with pytest.raises(ValidationError):
        PublicacionInstitucionCreateDTO(
            tipo="servicio",
            titulo="Asesoramiento Técnico",
            descripcion="Servicio para socios.",
            imagenes=imgs,
        )


def test_publicacion_institucion_no_puede_crear_como_oculto():
    with pytest.raises(ValidationError):
        PublicacionInstitucionCreateDTO(
            tipo="novedad",
            titulo="Comunicado",
            descripcion="Detalle del comunicado",
            estado="oculto",
        )


def test_publicacion_soporta_borrador_y_tipos_validos():
    for tipo in ("actividad", "servicio", "novedad"):
        dto = PublicacionInstitucionCreateDTO(
            tipo=tipo,
            titulo=f"Título {tipo}",
            descripcion="Descripción válida",
            estado="borrador",
        )
        assert dto.estado == "borrador"
        assert dto.tipo == tipo


def test_info_y_contacto_dtos_parciales():
    info = InstitucionInfoUpdateDTO(denominacion="  Asociación Rural  ", descripcion="Reseña institucional")
    assert info.dict(exclude_unset=True)["denominacion"] == "Asociación Rural"

    contacto = InstitucionContactoUpdateDTO(telefono="3794-123456", whatsapp="3794-654321")
    data = contacto.dict(exclude_unset=True)
    assert data["telefono"] == "3794123456"
    assert data["whatsapp"] == "3794654321"


# ─── TESTS DE VALIDACIÓN Y OPTIMIZACIÓN DE IMÁGENES ─────────────────────────

def test_media_acepta_y_optimiza_jpg_png_webp():
    _install_stubs()
    from services.institucion_media_service import validar_y_optimizar_imagen

    for fmt in ("JPEG", "PNG", "WEBP"):
        raw = _make_image_bytes(fmt=fmt, size=(2000, 1200))
        opt, ext, mime, w, h = validar_y_optimizar_imagen(raw, carpeta="actividad")
        assert len(opt) > 0
        assert ext in ("webp", "jpg", "png")
        assert mime in ("image/webp", "image/jpeg", "image/png")
        assert w <= 1600 and h <= 1600


def test_media_rechaza_archivo_falso_y_exceso_de_tamano():
    _install_stubs()
    from services.institucion_media_service import validar_y_optimizar_imagen

    # Texto plano disfrazado de imagen
    with pytest.raises(HTTPException) as exc1:
        validar_y_optimizar_imagen(b"<html><script>alert(1)</script></html>")
    assert exc1.value.status_code == 400

    # Exceso de 5 MB
    oversize = b"\xff\xd8\xff" + (b"\x00" * (MAX_IMAGE_SIZE_BYTES + 10))
    with pytest.raises(HTTPException) as exc2:
        validar_y_optimizar_imagen(oversize)
    assert exc2.value.status_code == 400


def test_media_bloquea_referencia_a_imagen_de_otra_institucion():
    _install_stubs()
    from services.institucion_media_service import validar_propiedad_urls_media

    url_ajena = "https://dummy.supabase.co/storage/v1/object/public/instituciones-media/otra-inst/actividad/abc.webp"
    with pytest.raises(HTTPException) as exc:
        validar_propiedad_urls_media([url_ajena], institucion_id="mi-inst")
    assert exc.value.status_code == 403


# ─── TESTS DE SEGURIDAD ANTI-IDOR Y MODERACIÓN ──────────────────────────────

def test_institucion_no_puede_editar_ni_eliminar_publicacion_ajena():
    _install_stubs()
    from services import institucion_contenido_service as svc

    pub_id = str(uuid.uuid4())
    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.execute.return_value = types.SimpleNamespace(
        data=[{"id": pub_id, "institucion_id": "inst-B", "tipo": "actividad", "estado": "publicado", "imagenes": []}]
    )

    with patch.object(svc, "obtener_institucion_aprobada", return_value={"perfil": {}, "institucion": {}, "cupo_maximo": 6}), \
         patch.object(svc, "supabase", mock_sb):
        with pytest.raises(HTTPException) as exc_upd:
            svc.actualizar_publicacion_institucion(
                user_id="inst-A",
                pub_id=pub_id,
                dto=PublicacionInstitucionUpdateDTO(titulo="Intento ajeno"),
                request=MagicMock(),
                background_tasks=BackgroundTasks(),
            )
        assert exc_upd.value.status_code == 403

        with pytest.raises(HTTPException) as exc_del:
            svc.eliminar_publicacion_institucion(
                user_id="inst-A",
                pub_id=pub_id,
                request=MagicMock(),
                background_tasks=BackgroundTasks(),
            )
        assert exc_del.value.status_code == 403


def test_institucion_no_puede_republicar_contenido_ocultado_por_admin():
    _install_stubs()
    from services import institucion_contenido_service as svc

    pub_id = str(uuid.uuid4())
    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.execute.return_value = types.SimpleNamespace(
        data=[{"id": pub_id, "institucion_id": "inst-A", "tipo": "novedad", "estado": "oculto", "imagenes": []}]
    )

    with patch.object(svc, "obtener_institucion_aprobada", return_value={"perfil": {}, "institucion": {}, "cupo_maximo": 6}), \
         patch.object(svc, "supabase", mock_sb):
        with pytest.raises(HTTPException) as exc:
            svc.actualizar_publicacion_institucion(
                user_id="inst-A",
                pub_id=pub_id,
                dto=PublicacionInstitucionUpdateDTO(estado="publicado"),
                request=MagicMock(),
                background_tasks=BackgroundTasks(),
            )
        assert exc.value.status_code == 403


def test_usuario_socio_no_puede_publicar_como_institucion():
    _install_stubs()
    from services import institucion_service

    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.execute.return_value = types.SimpleNamespace(
        data=[{"id": "socio-1", "rol": "SOCIO", "estado": "APROBADO"}]
    )

    with patch.object(institucion_service, "supabase", mock_sb):
        with pytest.raises(HTTPException) as exc:
            institucion_service.obtener_institucion_aprobada("socio-1")
        assert exc.value.status_code == 403


def test_endpoints_moderacion_admin_exigen_get_current_admin():
    _install_stubs()
    from core.security import get_current_admin
    from routers.instituciones_contenido import router

    admin_routes = [r for r in router.routes if getattr(r, "path", "").startswith("/api/admin/instituciones/publicaciones")]
    assert len(admin_routes) == 3
    for route in admin_routes:
        dep_calls = [d.call for d in route.dependant.dependencies]
        assert get_current_admin in dep_calls
