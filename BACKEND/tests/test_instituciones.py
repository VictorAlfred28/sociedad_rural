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

