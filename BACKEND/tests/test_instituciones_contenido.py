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


# ─── PROYECCIÓN AGENDA RURAL, FEED PÚBLICO Y DETALLE (VISIBILIDAD SOCIOS) ────


class _FakeQuery:
    def __init__(self, rows):
        self._rows = list(rows)

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, col, val):
        self._rows = [r for r in self._rows if r.get(col) == val]
        return self

    def in_(self, col, vals):
        val_set = set(vals)
        self._rows = [r for r in self._rows if r.get(col) in val_set]
        return self

    def ilike(self, col, pattern):
        needle = pattern.replace("%", "").lower()
        self._rows = [r for r in self._rows if needle in str(r.get(col, "")).lower()]
        return self

    def gte(self, col, val):
        self._rows = [r for r in self._rows if str(r.get(col, "")) >= str(val)]
        return self

    def order(self, col, desc=False):
        self._rows.sort(key=lambda r: str(r.get(col) or ""), reverse=desc)
        return self

    def limit(self, n):
        self._rows = self._rows[:n]
        return self

    def execute(self):
        return types.SimpleNamespace(data=list(self._rows))


class _FakeSupabaseDB:
    def __init__(self, tables):
        self._tables = tables
        self.writes = []

    def table(self, name):
        return _FakeQuery(self._tables.get(name, []))


def _build_visibility_fixture():
    inst_ok = str(uuid.uuid4())
    inst_pendiente = str(uuid.uuid4())
    inst_inactiva = str(uuid.uuid4())

    pub_act_ok = str(uuid.uuid4())
    pub_act_sin_fecha = str(uuid.uuid4())
    pub_act_borrador = str(uuid.uuid4())
    pub_act_oculta = str(uuid.uuid4())
    pub_act_pend = str(uuid.uuid4())
    pub_novedad_ok = str(uuid.uuid4())
    pub_servicio_ok = str(uuid.uuid4())

    tables = {
        "profiles": [
            {"id": inst_ok, "rol": "INSTITUCION", "estado": "APROBADO"},
            {"id": inst_pendiente, "rol": "INSTITUCION", "estado": "PENDIENTE"},
            {"id": inst_inactiva, "rol": "INSTITUCION", "estado": "APROBADO"},
        ],
        "instituciones": [
            {
                "id": inst_ok,
                "denominacion": "Cooperativa Agrícola del Norte",
                "tipo_institucion": "Cooperativa",
                "domicilio_fisico": "Ruta 12 Km 1050",
                "municipio": "Itatí",
                "provincia": "Corrientes",
                "telefono": "3794112233",
                "whatsapp": "3794112233",
                "email": "coop@norte.org",
                "logo_url": "https://cdn.example/logo.webp",
                "imagen_portada_url": "https://cdn.example/portada.webp",
                "estado": "ACTIVO",
            },
            {
                "id": inst_pendiente,
                "denominacion": "Entidad Pendiente",
                "municipio": "Itatí",
                "estado": "ACTIVO",
            },
            {
                "id": inst_inactiva,
                "denominacion": "Entidad Inactiva",
                "municipio": "Itatí",
                "estado": "INACTIVO",
            },
        ],
        "institucion_publicaciones": [
            {
                "id": pub_act_ok,
                "institucion_id": inst_ok,
                "tipo": "actividad",
                "titulo": "Jornada de Sanidad Bovina",
                "descripcion": "Capacitación abierta para productores.",
                "fecha_evento": "2026-12-15",
                "horario": "09:00",
                "lugar": "Predio Cooperativa Itatí",
                "imagenes": ["https://cdn.example/foto1.webp"],
                "estado": "publicado",
                "motivo_moderacion": None,
                "moderado_por": "admin-secret",
                "created_at": "2026-11-30T10:00:00Z",
            },
            {
                "id": pub_act_sin_fecha,
                "institucion_id": inst_ok,
                "tipo": "actividad",
                "titulo": "Actividad sin fecha definida",
                "descripcion": "No debe aparecer en Agenda Rural.",
                "fecha_evento": None,
                "horario": None,
                "lugar": "Sede",
                "imagenes": [],
                "estado": "publicado",
                "created_at": "2026-11-29T10:00:00Z",
            },
            {
                "id": pub_act_borrador,
                "institucion_id": inst_ok,
                "tipo": "actividad",
                "titulo": "Borrador privado",
                "descripcion": "No debe exponerse.",
                "fecha_evento": "2026-12-20",
                "imagenes": [],
                "estado": "borrador",
                "created_at": "2026-11-28T10:00:00Z",
            },
            {
                "id": pub_act_oculta,
                "institucion_id": inst_ok,
                "tipo": "actividad",
                "titulo": "Actividad ocultada por admin",
                "descripcion": "Moderada.",
                "fecha_evento": "2026-12-22",
                "imagenes": [],
                "estado": "oculto",
                "motivo_moderacion": "Contenido fuera de norma",
                "created_at": "2026-11-27T10:00:00Z",
            },
            {
                "id": pub_act_pend,
                "institucion_id": inst_pendiente,
                "tipo": "actividad",
                "titulo": "Actividad de institución no aprobada",
                "descripcion": "Debe filtrarse.",
                "fecha_evento": "2026-12-18",
                "imagenes": [],
                "estado": "publicado",
                "created_at": "2026-11-26T10:00:00Z",
            },
            {
                "id": pub_novedad_ok,
                "institucion_id": inst_ok,
                "tipo": "novedad",
                "titulo": "Convocatoria a Asamblea General",
                "descripcion": "Se convoca a todos los socios de la región.",
                "fecha_evento": "2026-12-10",
                "imagenes": ["https://cdn.example/nov1.webp"],
                "estado": "publicado",
                "created_at": "2026-11-30T15:00:00Z",
            },
            {
                "id": pub_servicio_ok,
                "institucion_id": inst_ok,
                "tipo": "servicio",
                "titulo": "Asesoramiento Veterinario Gratuito",
                "descripcion": "Atención semanal en sede.",
                "fecha_evento": None,
                "imagenes": [],
                "estado": "publicado",
                "created_at": "2026-11-25T10:00:00Z",
            },
        ],
        "eventos_sociales": [
            {
                "id": "ev-sr-1",
                "titulo": "Gran Remate Anual",
                "descripcion": "Remate oficial Sociedad Rural.",
                "lugar": "Predio Ferial Itatí",
                "fecha": "2026-12-12",
                "hora": "14:00",
                "tipo": "Remate",
                "slug": "gran-remate-anual-abc123",
                "fuente": "admin",
                "estado": "publicado",
            }
        ],
        "municipios": [{"id": "mun-1", "nombre": "Itatí"}],
    }
    return tables, {
        "inst_ok": inst_ok,
        "pub_act_ok": pub_act_ok,
        "pub_act_sin_fecha": pub_act_sin_fecha,
        "pub_act_borrador": pub_act_borrador,
        "pub_act_oculta": pub_act_oculta,
        "pub_novedad_ok": pub_novedad_ok,
        "pub_servicio_ok": pub_servicio_ok,
    }


def test_proyeccion_agenda_rural_filtra_fecha_estado_y_institucion_aprobada():
    _install_stubs()
    from services import institucion_contenido_service as svc

    tables, ids = _build_visibility_fixture()
    fake_db = _FakeSupabaseDB(tables)

    with patch.object(svc, "supabase", fake_db):
        items = svc.proyectar_actividades_instituciones_para_agenda()

    assert len(items) == 1
    ev = items[0]
    assert ev["id"] == ids["pub_act_ok"]
    assert ev["origen"] == "institucion"
    assert ev["fuente"] == "institucion"
    assert ev["slug"] is None
    assert ev["fecha"] == "2026-12-15"
    assert ev["institucion"]["id"] == ids["inst_ok"]
    assert ev["institucion"]["denominacion"] == "Cooperativa Agrícola del Norte"
    assert "moderado_por" not in ev

    # Filtro por localidad (insensible a acentos/mayúsculas)
    with patch.object(svc, "supabase", fake_db):
        assert len(svc.proyectar_actividades_instituciones_para_agenda(municipio="itati")) == 1
        assert len(svc.proyectar_actividades_instituciones_para_agenda(municipio="Goya")) == 0


def test_feed_publico_novedades_y_servicios_no_expone_borradores_ni_ocultos():
    _install_stubs()
    from services import institucion_contenido_service as svc

    tables, ids = _build_visibility_fixture()
    fake_db = _FakeSupabaseDB(tables)

    with patch.object(svc, "supabase", fake_db):
        novedades = svc.listar_feed_publico_instituciones(tipo="novedad")
        servicios = svc.listar_feed_publico_instituciones(tipo="servicio")
        todas = svc.listar_feed_publico_instituciones()

    assert [n["id"] for n in novedades] == [ids["pub_novedad_ok"]]
    assert [s["id"] for s in servicios] == [ids["pub_servicio_ok"]]
    # Solo las 4 publicaciones 'publicado' de inst_ok (jamás borrador, oculto ni inst_pendiente)
    ids_todas = {p["id"] for p in todas}
    assert ids["pub_act_borrador"] not in ids_todas
    assert ids["pub_act_oculta"] not in ids_todas
    assert all("moderado_por" not in p and "motivo_moderacion" not in p for p in todas)


def test_detalle_publicacion_publica_bloquea_borrador_y_oculto():
    _install_stubs()
    from services import institucion_contenido_service as svc

    tables, ids = _build_visibility_fixture()
    fake_db = _FakeSupabaseDB(tables)

    with patch.object(svc, "supabase", fake_db):
        res = svc.obtener_publicacion_publica_institucion(ids["pub_act_ok"])
        assert res["publicacion"]["titulo"] == "Jornada de Sanidad Bovina"
        assert res["publicacion"]["institucion"]["id"] == ids["inst_ok"]
        assert "moderado_por" not in res["publicacion"]

        with pytest.raises(HTTPException) as exc_b:
            svc.obtener_publicacion_publica_institucion(ids["pub_act_borrador"])
        assert exc_b.value.status_code == 404

        with pytest.raises(HTTPException) as exc_o:
            svc.obtener_publicacion_publica_institucion(ids["pub_act_oculta"])
        assert exc_o.value.status_code == 404


def test_get_eventos_combina_sociedad_rural_e_instituciones_sin_duplicar():
    _install_stubs()
    from routers import eventos as eventos_router
    from services import institucion_contenido_service as svc

    tables, ids = _build_visibility_fixture()
    fake_db = _FakeSupabaseDB(tables)

    with patch.object(eventos_router, "supabase", fake_db), \
         patch.object(svc, "supabase", fake_db):
        res = eventos_router.get_combined_eventos()

    eventos = res["eventos"]
    assert len(eventos) == 2
    # Ordenados por fecha: 2026-12-12 (SR) primero, 2026-12-15 (Institución) después
    assert eventos[0]["id"] == "ev-sr-1"
    assert eventos[0]["origen"] == "sociedad_rural"
    assert eventos[0]["fuente"] == "admin"

    assert eventos[1]["id"] == ids["pub_act_ok"]
    assert eventos[1]["origen"] == "institucion"
    assert eventos[1]["fuente"] == "institucion"
    assert eventos[1]["slug"] is None

    # Confirmar que eventos_sociales no fue modificada (cero duplicación)
    assert len(tables["eventos_sociales"]) == 1
