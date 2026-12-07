"""Tests unitarios del módulo Instituciones (schemas y validaciones de negocio)."""
import sys
from pathlib import Path
import pytest
from pydantic import ValidationError

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from schemas.institucion import (
    AltaEmpleadoInstitucionRequest,
    InstitucionDTO,
    InstitucionUpdateDTO,
)


def test_institucion_dto_valido_normaliza_cuit_y_telefono():
    dto = InstitucionDTO(
        denominacion="  Asociación Ganadera del Norte  ",
        cuit="30-71234567-8",
        domicilio_fisico="  Av. San Martín 1234  ",
        telefono="3794-123456",
        email="contacto@asocganadera.org.ar",
        presidente_nombre="  Juan Carlos Pérez  ",
        presidente_dni="25.123.456",
        presidente_telefono="3794-654321",
        municipio="San Cosme",
    )
    assert dto.denominacion == "Asociación Ganadera del Norte"
    assert dto.cuit == "30712345678"
    assert dto.telefono == "3794123456"
    assert dto.presidente_dni == "25123456"
    assert dto.presidente_telefono == "3794654321"
    assert dto.cupo_empleados == 6


def test_institucion_dto_rechaza_cuit_invalido():
    with pytest.raises(ValidationError):
        InstitucionDTO(
            denominacion="Cooperativa Rural",
            cuit="12345",
            domicilio_fisico="Calle 1",
            telefono="3794123456",
            email="coop@rural.org",
            presidente_nombre="María López",
            municipio="Itatí",
        )


def test_institucion_dto_rechaza_cupo_negativo():
    with pytest.raises(ValidationError):
        InstitucionDTO(
            denominacion="Cooperativa Rural",
            cuit="30712345678",
            domicilio_fisico="Calle 1",
            telefono="3794123456",
            email="coop@rural.org",
            presidente_nombre="María López",
            municipio="Itatí",
            cupo_empleados=-1,
        )


def test_alta_empleado_institucion_normaliza_dni_y_telefono():
    req = AltaEmpleadoInstitucionRequest(
        nombre_apellido="  Ana Gómez  ",
        dni_cuit="32.456.789",
        email="ana@institucion.org",
        telefono="3794-998877",
        cargo="Secretaria",
    )
    assert req.nombre_apellido == "Ana Gómez"
    assert req.dni_cuit == "32456789"
    assert req.telefono == "3794998877"
    assert req.cargo == "Secretaria"


def test_alta_empleado_institucion_permite_sin_email():
    req = AltaEmpleadoInstitucionRequest(
        nombre_apellido="Carlos Ruiz",
        dni_cuit="30111222",
    )
    assert req.email is None
    assert req.cargo == "Empleado Institución"


def test_institucion_update_dto_parcial():
    upd = InstitucionUpdateDTO(
        presidente_nombre="Nuevo Presidente",
        telefono="3794-555666",
    )
    data = upd.dict(exclude_unset=True)
    assert data == {
        "presidente_nombre": "Nuevo Presidente",
        "telefono": "3794555666",
    }


def test_cupo_estricto_6_empleados_rechaza_septimo():
    """Verifica que el servicio permite hasta 6 activos y bloquea el 7mo con HTTP 400."""
    import types
    from unittest.mock import MagicMock, patch
    from fastapi import HTTPException

    # Stubs mínimos si supabase/firebase no están instalados en el entorno de test local
    for mod_name, attrs in [
        ("dotenv", {"load_dotenv": lambda *a, **kw: None}),
        ("pytz", {"timezone": lambda tz: MagicMock()}),
        ("requests", {"post": MagicMock(), "get": MagicMock(), "exceptions": types.SimpleNamespace(Timeout=TimeoutError, ConnectionError=ConnectionError, RequestException=Exception)}),
        ("supabase", {"create_client": lambda *a, **kw: MagicMock(), "Client": object, "ClientOptions": lambda **kw: MagicMock()}),
        ("firebase_admin", {"get_app": MagicMock(side_effect=ValueError("no app")), "initialize_app": MagicMock(), "credentials": types.SimpleNamespace(Certificate=MagicMock()), "messaging": MagicMock()}),
        ("firebase_admin.credentials", {"Certificate": MagicMock()}),
        ("firebase_admin.messaging", {"MulticastMessage": MagicMock()}),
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

    import os
    os.environ.setdefault("SUPABASE_URL", "https://dummy.supabase.co")
    os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "dummy-key")
    os.environ.setdefault("SUPABASE_ANON_KEY", "dummy-anon")

    from services import institucion_service

    # Caso 1: 5 empleados activos -> hay 1 cupo disponible (permite el 6to)
    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.eq.return_value.execute.return_value = types.SimpleNamespace(count=5, data=[])
    with patch.object(institucion_service, "supabase", mock_sb):
        res = institucion_service._validar_cupo_disponible("inst-1", 6)
        assert res == {"usados": 5, "maximo": 6, "disponibles": 1}

    # Caso 2: 6 empleados activos -> cupo lleno (bloquea el 7mo con HTTP 400)
    mock_sb.table.return_value.select.return_value.eq.return_value.eq.return_value.execute.return_value = types.SimpleNamespace(count=6, data=[])
    with patch.object(institucion_service, "supabase", mock_sb):
        with pytest.raises(HTTPException) as exc_info:
            institucion_service._validar_cupo_disponible("inst-1", 6)
        assert exc_info.value.status_code == 400
        assert "6" in exc_info.value.detail


def _install_backend_stubs():
    import os
    import types
    from unittest.mock import MagicMock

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
        ("requests", {"post": MagicMock(), "get": MagicMock(), "exceptions": types.SimpleNamespace(Timeout=TimeoutError, ConnectionError=ConnectionError, RequestException=Exception)}),
        ("supabase", {"create_client": lambda *a, **kw: MagicMock(), "Client": object, "ClientOptions": lambda **kw: MagicMock()}),
        ("firebase_admin", {"get_app": MagicMock(side_effect=ValueError("no app")), "initialize_app": MagicMock(), "credentials": types.SimpleNamespace(Certificate=MagicMock()), "messaging": MagicMock()}),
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


def _make_request(path: str, body: bytes = b"{}", content_type: str = "application/json"):
    from starlette.requests import Request

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "headers": [(b"content-type", content_type.encode("utf-8"))],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }

    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.request", "body": b"", "more_body": False}

    return Request(scope, receive)


def test_public_register_institucion_bloqueado_403():
    """POST /api/register/institucion debe rechazar siempre con 403 Forbidden."""
    from fastapi import HTTPException

    _install_backend_stubs()
    from routers.instituciones import register_institucion

    req = _make_request("/api/register/institucion")
    with pytest.raises(HTTPException) as exc_info:
        register_institucion(request=req)
    assert exc_info.value.status_code == 403
    assert "administrador" in exc_info.value.detail.lower()


def test_servicio_crear_institucion_bloquea_sin_admin_403():
    """crear_institucion debe exigir is_admin_creation=True y admin_user válido."""
    from unittest.mock import MagicMock
    from fastapi import BackgroundTasks, HTTPException

    _install_backend_stubs()
    from services.institucion_service import crear_institucion

    dto = InstitucionDTO(
        denominacion="Asociación Test",
        cuit="30712345678",
        domicilio_fisico="Calle Falsa 123",
        telefono="3794123456",
        email="test@inst.org",
        presidente_nombre="Juan Pérez",
        municipio="San Cosme",
    )

    with pytest.raises(HTTPException) as exc1:
        crear_institucion(dto, MagicMock(), BackgroundTasks(), is_admin_creation=False, admin_user=None)
    assert exc1.value.status_code == 403

    with pytest.raises(HTTPException) as exc2:
        crear_institucion(dto, MagicMock(), BackgroundTasks(), is_admin_creation=True, admin_user=None)
    assert exc2.value.status_code == 403


def test_public_register_rechaza_rol_institucion_403():
    """POST /api/register debe rechazar con 403 si un usuario manipula el payload enviando rol=INSTITUCION."""
    import json
    from fastapi import BackgroundTasks, HTTPException

    _install_backend_stubs()
    from routers.auth import register

    payload = json.dumps({
        "nombre_apellido": "Usuario Malicioso",
        "dni_cuit": "30712345678",
        "email": "attacker@example.com",
        "telefono": "3794123456",
        "rol": "INSTITUCION",
        "password": "Password123!",
    }).encode("utf-8")
    req = _make_request("/api/register", body=payload)

    coro = register(request=req, background_tasks=BackgroundTasks())
    with pytest.raises(HTTPException) as exc_info:
        try:
            coro.send(None)
        finally:
            coro.close()
    assert exc_info.value.status_code == 403
    assert "institución" in exc_info.value.detail.lower()


def test_admin_instituciones_requiere_dependencia_admin():
    """POST /api/admin/instituciones debe requerir explícitamente get_current_admin."""
    _install_backend_stubs()
    from core.security import get_current_admin
    from routers.instituciones import router

    target = [
        r for r in router.routes
        if getattr(r, "path", None) == "/api/admin/instituciones" and "POST" in getattr(r, "methods", set())
    ]
    assert len(target) == 1
    dep_calls = [d.call for d in target[0].dependant.dependencies]
    assert get_current_admin in dep_calls


def test_institucion_dto_permite_cuit_opcional_o_vacio():
    """CUIT debe ser opcional: None o cadena vacía se normalizan a None; si se informa, sigue exigiendo 11 dígitos."""
    dto_none = InstitucionDTO(
        denominacion="Asociación Sin CUIT",
        domicilio_fisico="Av. 25 de Mayo",
        telefono="3794123456",
        email="sincuit@inst.org",
        presidente_nombre="Ana Gómez",
        municipio="San Luis del Palmar",
    )
    assert dto_none.cuit is None

    dto_blank = InstitucionDTO(
        denominacion="Asociación Vacío",
        cuit="   ",
        domicilio_fisico="Av. 25 de Mayo",
        telefono="3794123456",
        email="vacio@inst.org",
        presidente_nombre="Ana Gómez",
        municipio="San Luis del Palmar",
    )
    assert dto_blank.cuit is None


def test_crear_institucion_sin_cuit_inserta_null_y_omite_duplicado_cuit():
    """Alta admin sin CUIT debe guardar dni=None y cuit=None en profiles e instituciones sin consultar duplicado de CUIT."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from fastapi import BackgroundTasks

    _install_backend_stubs()
    from services import institucion_service as svc

    inserts = {}
    select_filters = []

    class _FakeChain:
        def __init__(self, table_name, op, payload=None):
            self.table_name = table_name
            self.op = op
            self.payload = payload

        def eq(self, col, val):
            select_filters.append((self.table_name, col, val))
            return self

        def execute(self):
            if self.op == "insert":
                inserts[self.table_name] = self.payload
                return SimpleNamespace(data=[self.payload])
            return SimpleNamespace(data=[])

    class _FakeTable:
        def __init__(self, name):
            self.name = name

        def select(self, *_a, **_kw):
            return _FakeChain(self.name, "select")

        def insert(self, payload):
            return _FakeChain(self.name, "insert", payload)

    fake_sb = MagicMock()
    fake_sb.table.side_effect = lambda name: _FakeTable(name)

    dto = InstitucionDTO(
        denominacion="Club Rural Sin CUIT",
        cuit="",
        domicilio_fisico="Ruta 5 Km 10",
        telefono="3794123456",
        email="club@inst.org",
        presidente_nombre="Carlos Ruiz",
        municipio="San Luis del Palmar",
    )
    fake_admin = SimpleNamespace(id="admin-1", email="admin@srnc.org")

    with (
        patch.object(svc, "supabase", fake_sb),
        patch.object(svc, "_crear_usuario_auth_con_limpieza", return_value="inst-uuid-1"),
    ):
        res = svc.crear_institucion(
            dto=dto,
            request=MagicMock(),
            background_tasks=BackgroundTasks(),
            is_admin_creation=True,
            admin_user=fake_admin,
        )

    assert res["user_id"] == "inst-uuid-1"
    assert inserts["profiles"]["dni"] is None
    assert inserts["profiles"]["cuit"] is None
    assert inserts["instituciones"]["cuit"] is None
    # Solo se consultó duplicado por email, nunca por dni/cuit cuando cuit es None
    assert all(col == "email" for _, col, _ in select_filters)



