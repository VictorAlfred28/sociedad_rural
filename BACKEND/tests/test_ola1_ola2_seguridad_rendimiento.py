"""Pruebas unitarias de Ola 1 (Seguridad) y Ola 2 (Rendimiento) en el Backend FastAPI."""

from __future__ import annotations

import inspect
import logging
import os
import sys
import types
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("SUPABASE_URL", "https://dummy.supabase.co")
os.environ.setdefault(
    "SUPABASE_SERVICE_ROLE_KEY",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.dummy",
)
os.environ.setdefault(
    "SUPABASE_ANON_KEY",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiJ9.dummy",
)


def _ensure_optional_deps_importable():
    try:
        from supabase import create_client  # noqa: F401
    except ImportError:
        fake_sb = types.ModuleType("supabase")
        fake_sb.create_client = lambda *a, **kw: MagicMock()
        fake_sb.Client = MagicMock
        fake_sb.ClientOptions = lambda *a, **kw: MagicMock()
        sys.modules["supabase"] = fake_sb

    try:
        import firebase_admin  # noqa: F401
    except ImportError:
        fake_fb = types.ModuleType("firebase_admin")
        fake_fb.get_app = MagicMock(side_effect=ValueError("no app"))
        fake_fb.initialize_app = MagicMock()
        fake_fb.credentials = MagicMock()
        fake_fb.messaging = MagicMock()
        sys.modules["firebase_admin"] = fake_fb
        sys.modules["firebase_admin.credentials"] = fake_fb.credentials
        sys.modules["firebase_admin.messaging"] = fake_fb.messaging


_ensure_optional_deps_importable()

import main  # noqa: E402
from routers import chat, qr  # noqa: E402


def test_security_headers_present():
    fake_exec = MagicMock()
    fake_exec.data = []
    fake_table = MagicMock()
    fake_table.select.return_value.eq.return_value.order.return_value.execute.return_value = fake_exec

    client = TestClient(main.app)
    with patch("routers.ofertas.supabase.table", return_value=fake_table):
        res = client.get("/api/ofertas/publicas")
    assert res.status_code == 200
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"


def test_gzip_middleware_registered_and_compresses():
    middleware_classes = [m.cls.__name__ for m in main.app.user_middleware]
    assert "GZipMiddleware" in middleware_classes

    fake_exec = MagicMock()
    fake_exec.data = [
        {
            "id": f"of-{i}",
            "titulo": "Promoción agropecuaria de prueba " * 4,
            "descripcion": "Beneficio exclusivo para socios activos " * 4,
            "comercio": {"nombre_apellido": "Veterinaria Norte", "municipio": "Corrientes", "rubro": "Veterinaria", "rol": "COMERCIO"},
        }
        for i in range(15)
    ]
    fake_table = MagicMock()
    fake_table.select.return_value.eq.return_value.order.return_value.execute.return_value = fake_exec

    client = TestClient(main.app)
    with patch("routers.ofertas.supabase.table", return_value=fake_table):
        res = client.get("/api/ofertas/publicas", headers={"Accept-Encoding": "gzip"})
    assert res.status_code == 200
    assert res.headers.get("content-encoding") == "gzip"
    assert len(res.json()["ofertas"]) == 15


def test_qr_validar_does_not_leak_authorization_header(caplog):
    secret_jwt = "Bearer SUPER_SECRET_JWT_TOKEN_SHOULD_NOT_BE_LOGGED"
    fake_exec = MagicMock()
    fake_exec.data = []
    fake_query = MagicMock()
    fake_query.select.return_value.eq.return_value.execute.return_value = fake_exec

    client = TestClient(main.app)
    with caplog.at_level(logging.DEBUG), patch("routers.qr.supabase.table", return_value=fake_query):
        res = client.post(
            "/api/qr/validar",
            json={"token": "00000000-0000-0000-0000-000000000000"},
            headers={"Authorization": secret_jwt},
        )

    assert res.status_code == 404
    for record in caplog.records:
        assert "SUPER_SECRET_JWT_TOKEN_SHOULD_NOT_BE_LOGGED" not in record.getMessage()


def test_qr_validar_empty_token_returns_400():
    client = TestClient(main.app)
    res = client.post("/api/qr/validar", json={"token": "   "})
    assert res.status_code == 400
    assert "Falta el token" in res.json().get("detail", "")


def test_sync_handlers_do_not_block_event_loop():
    assert not inspect.iscoroutinefunction(qr.validar_qr_dinamico)
    assert not inspect.iscoroutinefunction(chat.create_chatbot_soporte_ticket)


def test_refresh_session_success_returns_rotated_tokens_and_profile():
    fake_auth_resp = MagicMock()
    fake_auth_resp.status_code = 200
    fake_auth_resp.ok = True
    fake_auth_resp.json.return_value = {
        "access_token": "new-jwt-access",
        "refresh_token": "new-rotated-refresh",
        "user": {"id": "socio-123"},
    }

    fake_profile_exec = MagicMock()
    fake_profile_exec.data = [
        {
            "id": "socio-123",
            "nombre_apellido": "Juan Perez",
            "rol": "SOCIO",
            "estado": "APROBADO",
            "es_admin_raiz": False,
        }
    ]
    fake_table = MagicMock()
    fake_table.select.return_value.eq.return_value.execute.return_value = fake_profile_exec

    client = TestClient(main.app)
    with (
        patch("routers.auth.requests.post", return_value=fake_auth_resp),
        patch("routers.auth.supabase.table", return_value=fake_table),
        patch("routers.auth.get_user_role_names", return_value=[]),
    ):
        res = client.post("/api/refresh", json={"refresh_token": "old-refresh-token"})

    assert res.status_code == 200
    body = res.json()
    assert body["token"] == "new-jwt-access"
    assert body["refresh_token"] == "new-rotated-refresh"
    assert body["socio"]["id"] == "socio-123"


def test_refresh_session_invalid_token_returns_401():
    fake_auth_resp = MagicMock()
    fake_auth_resp.status_code = 400
    fake_auth_resp.ok = False

    client = TestClient(main.app)
    with patch("routers.auth.requests.post", return_value=fake_auth_resp):
        res = client.post("/api/refresh", json={"refresh_token": "revoked-token"})

    assert res.status_code == 401
    assert res.json()["detail"] == "REFRESH_TOKEN_INVALIDO"


def test_refresh_session_network_error_returns_503_without_revoking():
    import requests as req_lib

    client = TestClient(main.app)
    with patch("routers.auth.requests.post", side_effect=req_lib.ConnectionError("offline")):
        res = client.post("/api/refresh", json={"refresh_token": "valid-token"})

    assert res.status_code == 503
    assert res.json()["detail"] == "AUTH_TEMPORALMENTE_NO_DISPONIBLE"


def test_refresh_session_suspended_user_returns_403():
    fake_auth_resp = MagicMock()
    fake_auth_resp.status_code = 200
    fake_auth_resp.ok = True
    fake_auth_resp.json.return_value = {
        "access_token": "jwt-1",
        "refresh_token": "ref-1",
        "user": {"id": "socio-susp"},
    }

    fake_profile_exec = MagicMock()
    fake_profile_exec.data = [
        {
            "id": "socio-susp",
            "nombre_apellido": "Socio Suspendido",
            "rol": "SOCIO",
            "estado": "SUSPENDIDO",
            "es_admin_raiz": False,
        }
    ]
    fake_table = MagicMock()
    fake_table.select.return_value.eq.return_value.execute.return_value = fake_profile_exec

    client = TestClient(main.app)
    with (
        patch("routers.auth.requests.post", return_value=fake_auth_resp),
        patch("routers.auth.supabase.table", return_value=fake_table),
        patch("routers.auth.get_user_role_names", return_value=[]),
    ):
        res = client.post("/api/refresh", json={"refresh_token": "valid-token"})

    assert res.status_code == 403
    assert res.json()["detail"] == "CUENTA_SUSPENDIDO"


def test_comercios_whatsapp_opt_in_only_exposes_enabled():
    fake_exec = MagicMock()
    fake_exec.data = [
        {
            "id": "c-1",
            "nombre_apellido": "Aceros Corrientes",
            "rubro": "comercio_general",
            "municipio": "Capital",
            "telefono": "3795007104",
            "email": "aceros@test.com",
            "whatsapp": "3795007104",
            "whatsapp_habilitado": True,
        },
        {
            "id": "c-2",
            "nombre_apellido": "El Aromito",
            "rubro": "otro",
            "municipio": "Capital",
            "telefono": "3795008986",
            "email": "aromito@test.com",
            "whatsapp": "3795008986",
            "whatsapp_habilitado": False,
        },
    ]
    fake_table = MagicMock()
    fake_table.select.return_value.eq.return_value.eq.return_value.order.return_value.execute.return_value = fake_exec

    client = TestClient(main.app)
    with patch("routers.comercios_empleados.supabase.table", return_value=fake_table):
        res = client.get("/api/comercios")

    assert res.status_code == 200
    comercios = res.json()["comercios"]
    assert comercios[0]["whatsapp_habilitado"] is True
    assert comercios[0]["whatsapp"] == "5493795007104"
    assert comercios[1]["whatsapp_habilitado"] is False
    assert comercios[1]["whatsapp"] is None


def test_ofertas_publicas_whatsapp_inheritance_and_opt_in():
    fake_exec = MagicMock()
    fake_exec.data = [
        {
            "id": "of-propio",
            "titulo": "Promo con WA propio",
            "whatsapp": "3794111111",
            "comercio": {
                "nombre_apellido": "Comercio A",
                "municipio": "Capital",
                "rubro": "otro",
                "rol": "COMERCIO",
                "telefono": "3794999999",
                "whatsapp": "3794999999",
                "whatsapp_habilitado": True,
            },
        },
        {
            "id": "of-heredado",
            "titulo": "Promo hereda WA comercio",
            "whatsapp": None,
            "comercio": {
                "nombre_apellido": "Comercio B",
                "municipio": "Capital",
                "rubro": "otro",
                "rol": "COMERCIO",
                "telefono": "3794222222",
                "whatsapp": "3794222222",
                "whatsapp_habilitado": True,
            },
        },
        {
            "id": "of-sin-wa",
            "titulo": "Promo comercio sin WA habilitado",
            "whatsapp": None,
            "comercio": {
                "nombre_apellido": "Comercio C",
                "municipio": "Capital",
                "rubro": "otro",
                "rol": "COMERCIO",
                "telefono": "3794333333",
                "whatsapp": "3794333333",
                "whatsapp_habilitado": False,
            },
        },
    ]
    fake_table = MagicMock()
    fake_table.select.return_value.eq.return_value.order.return_value.execute.return_value = fake_exec

    client = TestClient(main.app)
    with patch("routers.ofertas.supabase.table", return_value=fake_table):
        res = client.get("/api/ofertas/publicas")

    assert res.status_code == 200
    ofertas = {o["id"]: o for o in res.json()["ofertas"]}
    assert ofertas["of-propio"]["whatsapp"] == "5493794111111"
    assert ofertas["of-heredado"]["whatsapp"] == "5493794222222"
    assert ofertas["of-sin-wa"]["whatsapp"] is None
    assert ofertas["of-sin-wa"]["comercio"]["telefono"] == "3794333333"


def test_create_admin_already_been_registered_returns_400_not_500():
    from types import SimpleNamespace
    from core.security import get_current_superadmin

    fake_superadmin = SimpleNamespace(id="467290c0-3061-4bab-930b-791236a824f1", email="root@test.com")
    main.app.dependency_overrides[get_current_superadmin] = lambda: fake_superadmin
    try:
        def _fake_table(name):
            tbl = MagicMock()
            if name == "roles":
                tbl.select.return_value.execute.return_value = MagicMock(
                    data=[{"id": "r-adm", "nombre": "ADMINISTRADOR"}, {"id": "r-soc", "nombre": "SOCIO"}]
                )
            else:
                tbl.select.return_value.eq.return_value.execute.return_value = MagicMock(data=[])
            return tbl

        client = TestClient(main.app)
        with (
            patch("routers.admin_users.supabase.table", side_effect=_fake_table),
            patch(
                "routers.admin_users.supabase.auth.admin.create_user",
                side_effect=Exception("A user with this email address has already been registered"),
            ),
        ):
            res = client.post(
                "/api/admin/administradores",
                json={
                    "username": "nuevo_op",
                    "email": "repetido@test.com",
                    "password": "TempPassword123",
                    "nombre_apellido": "Admin Prueba",
                    "dni": "30111222",
                    "rol": "ADMINISTRADOR",
                },
            )
        assert res.status_code == 400
        assert "ya está registrado" in res.json()["detail"].lower()
    finally:
        main.app.dependency_overrides.pop(get_current_superadmin, None)


def test_create_admin_sets_email_verificado_true_and_handles_blank_dni():
    from types import SimpleNamespace
    from core.security import get_current_superadmin

    fake_superadmin = SimpleNamespace(id="467290c0-3061-4bab-930b-791236a824f1", email="root@test.com")
    main.app.dependency_overrides[get_current_superadmin] = lambda: fake_superadmin
    inserted_profile = {}
    try:
        def _fake_table(name):
            tbl = MagicMock()
            if name == "roles":
                tbl.select.return_value.execute.return_value = MagicMock(
                    data=[{"id": "r-adm", "nombre": "ADMINISTRADOR"}, {"id": "r-soc", "nombre": "SOCIO"}]
                )
            elif name == "profiles":
                tbl.select.return_value.eq.return_value.execute.return_value = MagicMock(data=[])

                def _capture_insert(data):
                    inserted_profile.update(data)
                    return MagicMock(execute=MagicMock(return_value=MagicMock(data=[data])))

                tbl.insert.side_effect = _capture_insert
            else:
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{}])
            return tbl

        fake_auth_res = SimpleNamespace(user=SimpleNamespace(id="new-admin-uuid"))
        client = TestClient(main.app)
        with (
            patch("routers.admin_users.supabase.table", side_effect=_fake_table),
            patch("routers.admin_users.supabase.auth.admin.create_user", return_value=fake_auth_res),
            patch("routers.admin_users.registrar_auditoria"),
        ):
            res = client.post(
                "/api/admin/administradores",
                json={
                    "username": "op_nuevo",
                    "email": "op_nuevo@test.com",
                    "password": "TempPassword123",
                    "nombre_apellido": "Operativo Nuevo",
                    "dni": "   ",
                    "rol": "ADMINISTRADOR",
                },
            )
        assert res.status_code == 200
        assert inserted_profile["email_verificado"] is True
        assert inserted_profile["dni"] is None
        assert inserted_profile["must_change_password"] is True
    finally:
        main.app.dependency_overrides.pop(get_current_superadmin, None)


def test_promote_existing_socio_to_administrador_success():
    from types import SimpleNamespace
    from core.security import get_current_superadmin

    fake_superadmin = SimpleNamespace(id="467290c0-3061-4bab-930b-791236a824f1", email="root@test.com")
    target_uuid = "11111111-2222-3333-4444-555555555555"
    main.app.dependency_overrides[get_current_superadmin] = lambda: fake_superadmin
    updated_payload = {}
    inserted_roles = []
    try:
        def _fake_table(name):
            tbl = MagicMock()
            if name == "roles":
                tbl.select.return_value.execute.return_value = MagicMock(
                    data=[{"id": "r-adm", "nombre": "ADMINISTRADOR"}, {"id": "r-soc", "nombre": "SOCIO"}]
                )
            elif name == "profiles":
                tbl.select.return_value.eq.return_value.execute.return_value = MagicMock(
                    data=[{
                        "id": target_uuid,
                        "nombre_apellido": "Socio Directivo",
                        "email": "directivo@test.com",
                        "dni": "28111222",
                        "rol": "SOCIO",
                        "estado": "APROBADO",
                        "es_admin_raiz": False,
                    }]
                )
                tbl.select.return_value.eq.return_value.neq.return_value.execute.return_value = MagicMock(data=[])

                def _cap_update(data):
                    updated_payload.update(data)
                    return MagicMock(eq=MagicMock(return_value=MagicMock(execute=MagicMock(return_value=MagicMock(data=[data])))))

                tbl.update.side_effect = _cap_update
            elif name == "user_roles":
                def _cap_role_insert(data):
                    inserted_roles.append(data)
                    return MagicMock(execute=MagicMock(return_value=MagicMock(data=[data])))

                tbl.insert.side_effect = _cap_role_insert
            return tbl

        client = TestClient(main.app)
        with (
            patch("routers.admin_users.supabase.table", side_effect=_fake_table),
            patch("routers.admin_users.get_user_role_names", return_value=["SOCIO"]),
            patch("routers.admin_users.is_root_admin", side_effect=lambda uid, prof=None: uid == fake_superadmin.id),
            patch("routers.admin_users.registrar_auditoria"),
        ):
            res = client.post(
                "/api/admin/administradores/promover",
                json={"user_id": target_uuid, "rol": "ADMINISTRADOR", "username": "directivo.admin"},
            )
        assert res.status_code == 200
        assert updated_payload["rol"] == "ADMIN"
        assert updated_payload["email_verificado"] is True
        assert updated_payload["username"] == "directivo.admin"
        assert any(r["role_id"] == "r-adm" for r in inserted_roles)
    finally:
        main.app.dependency_overrides.pop(get_current_superadmin, None)


def test_enviar_aviso_reset_password_envia_email_y_whatsapp_sin_auditar_clave():
    from services import password_reset_notification_service as svc

    audit_calls = []
    dest = {
        "id": "socio-999",
        "nombre": "María Gómez",
        "email": "maria@test.com",
        "telefono_contacto": "3794123456",
        "rol": "SOCIO",
    }
    with (
        patch.object(svc, "enviar_email_html", return_value=True) as mock_email,
        patch.object(svc, "enviar_whatsapp", return_value=True) as mock_wa,
        patch.object(svc, "registrar_auditoria", side_effect=lambda **kw: audit_calls.append(kw)),
    ):
        res = svc.enviar_aviso_reset_password(
            user_id="socio-999",
            temporary_password="SRNC2026!",
            origen="gestion_usuarios",
            actor_id="admin-1",
            actor_email="admin@test.com",
            destinatario_precargado=dest,
        )

    assert res["email_enviado"] is True
    assert res["whatsapp_enviado"] is True
    assert mock_email.call_count == 1
    assert "SRNC2026!" in mock_email.call_args.kwargs["html_body"]
    assert mock_wa.call_count == 1
    assert "SRNC2026!" in mock_wa.call_args.args[1]
    assert len(audit_calls) == 1
    # Regla de seguridad: nunca persistir la contraseña en auditoría
    assert "SRNC2026!" not in str(audit_calls[0]["datos_nuevos"])


def test_enviar_aviso_reset_password_failsafe_si_falla_whatsapp():
    from services import password_reset_notification_service as svc

    dest = {
        "id": "com-1",
        "nombre": "Aceros Corrientes",
        "email": "aceros@test.com",
        "telefono_contacto": "3795007104",
        "rol": "COMERCIO",
    }
    with (
        patch.object(svc, "enviar_email_html", return_value=True),
        patch.object(svc, "enviar_whatsapp", side_effect=RuntimeError("Evolution offline")),
        patch.object(svc, "registrar_auditoria"),
    ):
        res = svc.enviar_aviso_reset_password(
            user_id="com-1",
            temporary_password="SRNC2026!",
            destinatario_precargado=dest,
        )

    assert res["email_enviado"] is True
    assert res["whatsapp_enviado"] is False


def test_obtener_destinatario_reset_fallback_institucion():
    from services import password_reset_notification_service as svc

    def _fake_table(name):
        tbl = MagicMock()
        if name == "profiles":
            tbl.select.return_value.eq.return_value.execute.return_value = MagicMock(
                data=[{
                    "id": "inst-1",
                    "nombre_apellido": "COE Corrientes",
                    "email": "coe@corrientes.gob.ar",
                    "telefono": None,
                    "whatsapp": None,
                    "rol": "INSTITUCION",
                }]
            )
        elif name == "instituciones":
            tbl.select.return_value.eq.return_value.execute.return_value = MagicMock(
                data=[{
                    "denominacion": "COE Corrientes",
                    "whatsapp": "5493794000111",
                    "telefono": "3794000111",
                }]
            )
        return tbl

    with patch.object(svc.supabase, "table", side_effect=_fake_table):
        dest = svc.obtener_destinatario_reset_password("inst-1")

    assert dest["email"] == "coe@corrientes.gob.ar"
    assert dest["telefono_contacto"] == "5493794000111"
    assert dest["rol"] == "INSTITUCION"


def test_auth_token_cache_avoids_redundant_remote_calls_and_invalidates():
    import time
    from types import SimpleNamespace
    from fastapi.security import HTTPAuthorizationCredentials
    from core import security as sec

    sec.invalidate_auth_cache()
    fake_user = SimpleNamespace(id="user-cache-1", email="cache@test.com")
    fake_resp = SimpleNamespace(user=fake_user)
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="opaque-test-token-12345")

    with patch.object(sec.supabase_anon.auth, "get_user", return_value=fake_resp) as mock_get_user:
        u1 = sec.get_current_user(creds)
        u2 = sec.get_current_user(creds)
        assert u1.id == "user-cache-1"
        assert u2.id == "user-cache-1"
        assert mock_get_user.call_count == 1  # Segunda llamada atendida desde caché

        # Invalidación inmediata por cambio de estado/rol/clave
        sec.invalidate_auth_cache("user-cache-1")
        u3 = sec.get_current_user(creds)
        assert u3.id == "user-cache-1"
        assert mock_get_user.call_count == 2  # Revalidó inmediatamente tras invalidar

    sec.invalidate_auth_cache()


def test_local_hs256_jwt_verification_zero_remote_calls_and_rejects_expired():
    import time
    import pytest
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials
    from core import security as sec

    if sec.jwt is None:
        pytest.skip("PyJWT no instalado en este entorno local")

    secret = "test-super-secret-jwt-key-32-bytes-minimum"
    sec.invalidate_auth_cache()

    valid_token = sec.jwt.encode(
        {
            "sub": "local-jwt-user-42",
            "email": "socio@test.com",
            "aud": "authenticated",
            "role": "authenticated",
            "exp": int(time.time()) + 3600,
        },
        secret,
        algorithm="HS256",
    )
    expired_token = sec.jwt.encode(
        {
            "sub": "local-jwt-user-42",
            "aud": "authenticated",
            "exp": int(time.time()) - 60,
        },
        secret,
        algorithm="HS256",
    )
    forged_token = sec.jwt.encode(
        {
            "sub": "local-jwt-user-42",
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
        },
        "wrong-secret-key-at-least-32-bytes-long",
        algorithm="HS256",
    )

    with (
        patch.object(sec, "SUPABASE_JWT_SECRET", secret),
        patch.object(sec.supabase_anon.auth, "get_user") as mock_remote,
    ):
        user = sec.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=valid_token))
        assert user.id == "local-jwt-user-42"
        assert user.email == "socio@test.com"
        assert mock_remote.call_count == 0  # 100% local, cero viajes a Supabase Auth

        with pytest.raises(HTTPException) as exc_exp:
            sec.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=expired_token))
        assert exc_exp.value.status_code == 401

        with pytest.raises(HTTPException) as exc_forged:
            sec.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=forged_token))
        assert exc_forged.value.status_code == 401
        assert mock_remote.call_count == 0

    sec.invalidate_auth_cache()


def test_admin_context_cache_reduces_db_queries_and_evicts_on_invalidation():
    from types import SimpleNamespace
    from fastapi.security import HTTPAuthorizationCredentials
    from core import security as sec

    sec.invalidate_auth_cache()
    fake_admin = SimpleNamespace(id="admin-cache-99", email="admin99@test.com")
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="admin-token-99")

    fake_profile_exec = MagicMock(
        data=[{"rol": "ADMIN", "estado": "APROBADO", "es_admin_raiz": False}]
    )
    fake_table = MagicMock()
    fake_table.select.return_value.eq.return_value.execute.return_value = fake_profile_exec

    with (
        patch.object(sec.supabase.auth, "get_user", return_value=SimpleNamespace(user=fake_admin)) as mock_auth,
        patch.object(sec.supabase, "table", return_value=fake_table) as mock_tbl,
        patch.object(sec, "get_user_role_names", return_value=["ADMINISTRADOR"]) as mock_roles,
    ):
        a1 = sec.get_current_admin(creds)
        a2 = sec.get_current_admin(creds)
        assert a1.id == "admin-cache-99"
        assert a2.id == "admin-cache-99"
        assert mock_auth.call_count == 1
        assert mock_tbl.call_count == 1
        assert mock_roles.call_count == 1

        sec.invalidate_auth_cache("admin-cache-99")
        sec.get_current_admin(creds)
        assert mock_auth.call_count == 2
        assert mock_tbl.call_count == 2
        assert mock_roles.call_count == 2

    sec.invalidate_auth_cache()


def test_institucion_actualizar_contacto_normaliza_instagram_y_facebook():
    from fastapi import BackgroundTasks
    from schemas.institucion_contenido import InstitucionContactoUpdateDTO
    from services import institucion_contenido_service as svc

    dto = InstitucionContactoUpdateDTO(
        telefono="3794727475",
        email="sociedadruralnc@gmail.com",
        domicilio_fisico="Av. 25 de Mayo",
        instagram_url="https://www.instagram.com/sociedadruralnc?avpt=aXh0eG92cnNuNGVi&utm_source=qr",
        facebook_url="facebook.com/sociedadruralnc",
    )

    captured_updates = {}

    class _FakeUpdateChain:
        def __init__(self, table_name, payload):
            self.table_name = table_name
            self.payload = payload

        def eq(self, *_a, **_kw):
            return self

        def execute(self):
            captured_updates[self.table_name] = self.payload
            return MagicMock(data=[{"id": "inst-1", **self.payload}])

    class _FakeTable:
        def __init__(self, name):
            self.name = name

        def update(self, payload):
            return _FakeUpdateChain(self.name, payload)

    fake_sb = MagicMock()
    fake_sb.table.side_effect = lambda name: _FakeTable(name)

    fake_info = {"institucion": {"id": "inst-1", "telefono": "3794000000"}}
    bg = BackgroundTasks()
    fake_request = MagicMock()

    with (
        patch.object(svc, "obtener_institucion_aprobada", return_value=fake_info),
        patch.object(svc, "supabase", fake_sb),
    ):
        res = svc.actualizar_contacto_institucion(
            user_id="inst-1",
            dto=dto,
            request=fake_request,
            background_tasks=bg,
            actor_email="inst@test.com",
        )

    assert res["message"] == "Datos de contacto actualizados correctamente."
    inst_payload = captured_updates["instituciones"]
    assert inst_payload["instagram_url"] == "https://www.instagram.com/sociedadruralnc?avpt=aXh0eG92cnNuNGVi&utm_source=qr"
    assert inst_payload["facebook_url"] == "https://facebook.com/sociedadruralnc"


def test_institucion_actualizar_contacto_dominio_invalido_retorna_400():
    import pytest
    from fastapi import BackgroundTasks, HTTPException
    from schemas.institucion_contenido import InstitucionContactoUpdateDTO
    from services import institucion_contenido_service as svc

    dto = InstitucionContactoUpdateDTO(
        telefono="3794727475",
        instagram_url="https://sitio-no-permitido.xyz/perfil",
    )
    fake_info = {"institucion": {"id": "inst-1"}}

    with patch.object(svc, "obtener_institucion_aprobada", return_value=fake_info):
        with pytest.raises(HTTPException) as exc:
            svc.actualizar_contacto_institucion(
                user_id="inst-1",
                dto=dto,
                request=MagicMock(),
                background_tasks=BackgroundTasks(),
                actor_email="inst@test.com",
            )

    assert exc.value.status_code == 400
    assert "instagram.com" in exc.value.detail


def test_security_headers_middleware_es_asgi_puro_con_cors_externo():
    middleware_classes = [m.cls.__name__ for m in main.app.user_middleware]
    assert "BaseHTTPMiddleware" not in middleware_classes
    assert "SecurityHeadersMiddleware" in middleware_classes
    assert middleware_classes[0] == "CORSMiddleware"


def test_institucion_contacto_acepta_handle_instagram_y_protege_not_null():
    from fastapi import BackgroundTasks
    from schemas.institucion_contenido import InstitucionContactoUpdateDTO
    from services import institucion_contenido_service as svc

    # Enviar email vacío y domicilio vacío no debe fallar en Pydantic ni enviar None a columnas NOT NULL
    dto = InstitucionContactoUpdateDTO(
        telefono="3794727475",
        whatsapp="3794987654",
        email="   ",
        domicilio_fisico="",
        instagram_url="@sociedadruralnc",
    )

    captured_updates = {}

    class _FakeUpdateChain:
        def __init__(self, table_name, payload):
            self.table_name = table_name
            self.payload = payload

        def eq(self, *_a, **_kw):
            return self

        def execute(self):
            captured_updates[self.table_name] = self.payload
            return MagicMock(data=[{"id": "inst-1", "email": "sociedadruralnc@gmail.com", **self.payload}])

    class _FakeTable:
        def __init__(self, name):
            self.name = name

        def update(self, payload):
            return _FakeUpdateChain(self.name, payload)

    fake_sb = MagicMock()
    fake_sb.table.side_effect = lambda name: _FakeTable(name)
    fake_info = {"institucion": {"id": "inst-1", "email": "sociedadruralnc@gmail.com", "domicilio_fisico": "Av. 25 de Mayo"}}

    with (
        patch.object(svc, "obtener_institucion_aprobada", return_value=fake_info),
        patch.object(svc, "supabase", fake_sb),
    ):
        res = svc.actualizar_contacto_institucion(
            user_id="inst-1",
            dto=dto,
            request=MagicMock(),
            background_tasks=BackgroundTasks(),
            actor_email="inst@test.com",
        )

    assert res["message"] == "Datos de contacto actualizados correctamente."
    inst_payload = captured_updates["instituciones"]
    assert inst_payload["instagram_url"] == "https://instagram.com/sociedadruralnc"
    assert "email" not in inst_payload
    assert "domicilio_fisico" not in inst_payload


def test_normalize_instagram_url_rechaza_handle_invalido():
    import pytest
    from core.validators import normalize_instagram_url

    assert normalize_instagram_url("@sociedad_rural.nc") == "https://instagram.com/sociedad_rural.nc"
    with pytest.raises(ValueError):
        normalize_instagram_url("@usuario invalido")
    with pytest.raises(ValueError):
        normalize_instagram_url("@")


def test_admin_update_user_institucion_sincroniza_hacia_tabla_instituciones():
    from types import SimpleNamespace
    from fastapi import BackgroundTasks
    from routers import admin_users
    from schemas.users import UpdateUserRequest

    target_uuid = "11111111-2222-3333-4444-555555555555"
    captured = {}

    class _FakeChain:
        def __init__(self, table_name, op, payload=None):
            self.table_name = table_name
            self.op = op
            self.payload = payload

        def eq(self, *_a, **_kw):
            return self

        def execute(self):
            if self.op == "select":
                return MagicMock(
                    data=[
                        {
                            "id": target_uuid,
                            "rol": "INSTITUCION",
                            "estado": "APROBADO",
                            "es_admin_raiz": False,
                        }
                    ]
                )
            captured[self.table_name] = self.payload
            return MagicMock(data=[{"id": target_uuid, **(self.payload or {})}])

    class _FakeTable:
        def __init__(self, name):
            self.name = name

        def select(self, *_a, **_kw):
            return _FakeChain(self.name, "select")

        def update(self, payload):
            return _FakeChain(self.name, "update", payload)

    fake_sb = MagicMock()
    fake_sb.table.side_effect = lambda name: _FakeTable(name)

    req = UpdateUserRequest(
        nombre_apellido="Sociedad Rural del Norte",
        telefono="3794727475",
        municipio="San Luis del Palmar",
        rubro="Asociación Civil",
        email="contacto@srnc.org.ar",
    )
    fake_admin = SimpleNamespace(id="admin-1", email="admin@test.com")

    with (
        patch.object(admin_users, "supabase", fake_sb),
        patch.object(admin_users, "_validar_proteccion_jerarquica_admin"),
        patch.object(admin_users, "is_root_admin", return_value=False),
    ):
        res = admin_users.update_user_details(
            user_id=target_uuid,
            req=req,
            request=MagicMock(),
            background_tasks=BackgroundTasks(),
            admin_user=fake_admin,
        )

    assert res["message"] == "Usuario actualizado"
    assert "instituciones" in captured
    inst_sync = captured["instituciones"]
    assert inst_sync["denominacion"] == "Sociedad Rural del Norte"
    assert inst_sync["telefono"] == "3794727475"
    assert inst_sync["municipio"] == "San Luis del Palmar"
    assert inst_sync["tipo_institucion"] == "Asociación Civil"
    assert inst_sync["email"] == "contacto@srnc.org.ar"
    assert "instagram_url" not in inst_sync
    assert "logo_url" not in inst_sync


def test_admin_users_paginacion_busqueda_y_filtros():
    from types import SimpleNamespace
    from routers import admin_users

    calls = []

    class _FakeNot:
        def __init__(self, parent):
            self.parent = parent

        def is_(self, col, val):
            calls.append(("not.is_", col, val))
            return self.parent

    class _FakeQuery:
        def __init__(self):
            self.not_ = _FakeNot(self)

        def select(self, *args, **kwargs):
            calls.append(("select", args, kwargs))
            return self

        def eq(self, col, val):
            calls.append(("eq", col, val))
            return self

        def neq(self, col, val):
            calls.append(("neq", col, val))
            return self

        def or_(self, expr):
            calls.append(("or_", expr))
            return self

        def order(self, col, desc=False):
            calls.append(("order", col, desc))
            return self

        def range(self, start, end):
            calls.append(("range", start, end))
            return self

        def execute(self):
            return SimpleNamespace(
                data=[{"id": f"u-{i}", "nombre_apellido": f"Luciano {i}"} for i in range(30)],
                count=125,
            )

    fake_sb = MagicMock()
    fake_sb.table.return_value = _FakeQuery()
    fake_admin = SimpleNamespace(id="admin-1", email="admin@test.com")

    with patch.object(admin_users, "supabase", fake_sb):
        res = admin_users.get_all_users(
            limit=30,
            offset=30,
            search="  luciano,()%*\\  ",
            rol="SOCIO",
            estado="APROBADO",
            admin_user=fake_admin,
        )

    assert len(res["users"]) == 30
    assert res["total"] == 125
    assert res["limit"] == 30
    assert res["offset"] == 30
    assert res["has_more"] is True
    assert ("select", ("*",), {"count": "exact"}) in calls
    assert ("eq", "rol", "SOCIO") in calls
    assert ("not.is_", "es_profesional", "true") in calls
    assert ("eq", "estado", "APROBADO") in calls
    assert ("range", 30, 59) in calls
    or_exprs = [c[1] for c in calls if c[0] == "or_"]
    assert len(or_exprs) == 1
    assert "nombre_apellido.ilike.%luciano%" in or_exprs[0]
    assert "numero_socio.ilike.%luciano%" in or_exprs[0]
    assert "(" not in or_exprs[0] and ")" not in or_exprs[0]


def test_admin_users_filtro_profesional_y_no_admin():
    from types import SimpleNamespace
    from routers import admin_users

    def _run_with_role(rol_value):
        recorded = []

        class _FakeQuery:
            def select(self, *a, **kw):
                return self

            def eq(self, col, val):
                recorded.append(("eq", col, val))
                return self

            def neq(self, col, val):
                recorded.append(("neq", col, val))
                return self

            def order(self, *a, **kw):
                return self

            def range(self, *a, **kw):
                return self

            def execute(self):
                return SimpleNamespace(data=[{"id": "u-1"}], count=1)

        fake_sb = MagicMock()
        fake_sb.table.return_value = _FakeQuery()
        with patch.object(admin_users, "supabase", fake_sb):
            res = admin_users.get_all_users(
                limit=50,
                offset=0,
                search=None,
                rol=rol_value,
                estado=None,
                admin_user=SimpleNamespace(id="admin-1", email="admin@test.com"),
            )
        return res, recorded

    res_prof, rec_prof = _run_with_role("PROFESIONAL")
    assert ("eq", "es_profesional", True) in rec_prof
    assert res_prof["has_more"] is False

    res_noadm, rec_noadm = _run_with_role("NO_ADMIN")
    assert ("neq", "rol", "ADMIN") in rec_noadm
    assert res_noadm["total"] == 1


def test_image_optimizer_comprime_png_grande_a_webp_preservando_alpha():
    import io
    from PIL import Image
    from services.image_optimizer import optimizar_imagen_para_storage

    # Crear imagen RGBA grande (2200x1600) con patrón no trivial para simular foto/logo pesado
    img = Image.new("RGBA", (2200, 1600))
    px = img.load()
    for y in range(0, 1600, 4):
        for x in range(0, 2200, 4):
            px[x, y] = ((x * 7) % 256, (y * 11) % 256, ((x + y) * 3) % 256, 200)
    raw_buf = io.BytesIO()
    img.save(raw_buf, format="PNG")
    raw_bytes = raw_buf.getvalue()

    opt_bytes, ext, mime = optimizar_imagen_para_storage(
        raw_bytes,
        filename="logo_pesado.png",
        content_type="image/png",
        max_dim=640,
        quality=82,
    )

    assert ext == "webp"
    assert mime == "image/webp"
    assert len(opt_bytes) < len(raw_bytes)
    with Image.open(io.BytesIO(opt_bytes)) as out_img:
        assert max(out_img.size) <= 640
        assert out_img.mode == "RGBA"


def test_image_optimizer_respeta_pdf_y_fallback_corrupto():
    from services.image_optimizer import optimizar_imagen_para_storage

    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF"
    out_bytes, ext, mime = optimizar_imagen_para_storage(
        pdf_bytes,
        filename="constancia.pdf",
        content_type="application/pdf",
    )
    assert out_bytes == pdf_bytes
    assert ext == "pdf"
    assert mime == "application/pdf"

    broken_bytes = b"not-a-real-image-content"
    fb_bytes, fb_ext, fb_mime = optimizar_imagen_para_storage(
        broken_bytes,
        filename="corrupto.jpg",
        content_type="image/jpeg",
    )
    assert fb_bytes == broken_bytes
    assert fb_ext == "jpg"
    assert fb_mime == "image/jpeg"


def test_media_service_procesar_imagen_evento_sube_webp():
    import io
    from PIL import Image
    from services import media_service

    img = Image.new("RGB", (2000, 1500), color=(40, 110, 60))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    raw_jpg = buf.getvalue()

    fake_resp = MagicMock()
    fake_resp.content = raw_jpg
    fake_resp.headers = {"Content-Type": "image/jpeg"}
    fake_resp.raise_for_status = MagicMock()

    uploaded = {}

    class _FakeBucket:
        def upload(self, file, path, file_options):
            uploaded["bytes"] = file
            uploaded["path"] = path
            uploaded["options"] = file_options
            return {"Key": path}

        def get_public_url(self, path):
            return f"https://dummy.supabase.co/storage/v1/object/public/imagenes-eventos/{path}"

    fake_sb = MagicMock()
    fake_sb.storage.from_.return_value = _FakeBucket()

    with (
        patch.object(media_service.requests, "get", return_value=fake_resp),
        patch.object(media_service, "supabase", fake_sb),
    ):
        url = media_service.procesar_imagen_evento("https://ig.test/photo.jpg", "post123")

    assert url.endswith(".webp")
    assert uploaded["path"].endswith(".webp")
    assert uploaded["options"]["content-type"] == "image/webp"
    assert len(uploaded["bytes"]) < len(raw_jpg)


def test_dependiente_de_titular_admin_siempre_recibe_rol_socio():
    from types import SimpleNamespace
    from fastapi import BackgroundTasks
    from routers import perfil
    from schemas.users import AddDependienteRequest

    titular_id = "bb7a0402-a0bc-4a7c-88a5-4995816b2a68"
    dep_uuid = "e019751d-4440-4aea-a79e-ea0105819f74"
    inserted_profiles = []

    class _FakeChain:
        def __init__(self, op, cols=None, payload=None):
            self.op = op
            self.cols = cols
            self.payload = payload
            self.filters = []

        def eq(self, col, val):
            self.filters.append((col, val))
            return self

        def execute(self):
            if self.op == "insert":
                inserted_profiles.append(self.payload)
                return SimpleNamespace(data=[self.payload])
            # select titular
            if ("id", titular_id) in self.filters:
                return SimpleNamespace(data=[{"rol": "ADMIN", "municipio": "Capital", "rubro": None}])
            # select count familiares
            if ("titular_id", titular_id) in self.filters:
                return SimpleNamespace(data=[], count=0)
            # select check dni/email
            return SimpleNamespace(data=[])

    class _FakeTable:
        def select(self, *cols, **kw):
            return _FakeChain("select", cols=cols)

        def insert(self, payload):
            return _FakeChain("insert", payload=payload)

    fake_sb = MagicMock()
    fake_sb.table.return_value = _FakeTable()
    fake_sb.auth.admin.create_user.return_value = SimpleNamespace(user=SimpleNamespace(id=dep_uuid))

    req = AddDependienteRequest(
        nombre_apellido="Familiar De Admin",
        dni_cuit="30898508",
        email="familiar@test.com",
        telefono="3794123456",
        tipo_vinculo="Cónyuge",
    )
    fake_user = SimpleNamespace(id=titular_id, email="luciano@test.com")

    with patch.object(perfil, "supabase", fake_sb):
        res = perfil.agregar_dependiente(
            req=req,
            request=MagicMock(),
            background_tasks=BackgroundTasks(),
            current_user=fake_user,
        )

    assert len(inserted_profiles) == 1
    assert inserted_profiles[0]["rol"] == "SOCIO"
    assert inserted_profiles[0]["user_type"] == "FAMILIAR"
    assert res["dependiente"]["rol"] == "SOCIO"


def test_admin_secundario_puede_aprobar_dependiente_socio():
    from types import SimpleNamespace
    from fastapi import BackgroundTasks
    from routers import admin_users
    from schemas.users import UpdateUserStatusRequest

    actor_id = "bb7a0402-a0bc-4a7c-88a5-4995816b2a68"
    target_id = "e019751d-4440-4aea-a79e-ea0105819f74"
    updated_payloads = []

    class _FakeChain:
        def __init__(self, op, payload=None):
            self.op = op
            self.payload = payload

        def eq(self, *_a, **_kw):
            return self

        def execute(self):
            if self.op == "select":
                return SimpleNamespace(
                    data=[
                        {
                            "id": target_id,
                            "estado": "PENDIENTE",
                            "rol": "SOCIO",
                            "es_admin_raiz": False,
                        }
                    ]
                )
            updated_payloads.append(self.payload)
            return SimpleNamespace(
                data=[
                    {
                        "id": target_id,
                        "nombre_apellido": "Tuny Rodríguez",
                        "email": "tuny.ro@gmail.com",
                        "rol": "SOCIO",
                        "estado": "APROBADO",
                    }
                ]
            )

    class _FakeTable:
        def select(self, *_a, **_kw):
            return _FakeChain("select")

        def update(self, payload):
            return _FakeChain("update", payload=payload)

    fake_sb = MagicMock()
    fake_sb.table.return_value = _FakeTable()

    def _fake_roles(uid):
        return ["ADMINISTRADOR", "SOCIO"] if str(uid) == actor_id else []

    with (
        patch.object(admin_users, "supabase", fake_sb),
        patch.object(admin_users, "is_root_admin", return_value=False),
        patch.object(admin_users, "get_user_role_names", side_effect=_fake_roles),
        patch.object(admin_users, "invalidate_auth_cache"),
    ):
        res = admin_users.update_user_status(
            user_id=target_id,
            req=UpdateUserStatusRequest(estado="APROBADO"),
            request=MagicMock(),
            background_tasks=BackgroundTasks(),
            admin_user=SimpleNamespace(id=actor_id, email="luciano@test.com"),
        )

    assert res["message"] == "Estado actualizado a APROBADO"
    assert updated_payloads[0]["estado"] == "APROBADO"
    assert updated_payloads[0]["inscripcion_pagada"] is True


def test_coe_limpiar_datos_antiguos_aplica_retencion_30_90_90():
    from types import SimpleNamespace
    from services import coe_service

    executed = []

    class _FakeDeleteChain:
        def __init__(self, table_name):
            self.table_name = table_name
            self.ops = []

        def lt(self, col, val):
            self.ops.append(("lt", col, val))
            return self

        def is_(self, col, val):
            self.ops.append(("is_", col, val))
            return self

        def or_(self, expr):
            self.ops.append(("or_", expr))
            return self

        def execute(self):
            executed.append((self.table_name, list(self.ops)))
            if self.table_name == "coe_sync_logs":
                return SimpleNamespace(data=[{"id": "s1"}, {"id": "s2"}, {"id": "s3"}])
            if self.table_name == "coe_notificaciones_log":
                return SimpleNamespace(data=[{"id": "n1"}, {"id": "n2"}])
            return SimpleNamespace(data=[{"id": "a1"}])

    class _FakeTable:
        def __init__(self, name):
            self.name = name

        def delete(self):
            return _FakeDeleteChain(self.name)

    fake_sb = MagicMock()
    fake_sb.table.side_effect = lambda name: _FakeTable(name)

    with patch.object(coe_service, "supabase", fake_sb):
        res = coe_service.limpiar_datos_antiguos_coe()

    assert res["sync_logs_eliminados"] == 3
    assert res["notificaciones_log_eliminadas"] == 2
    assert res["alertas_eliminadas"] == 2
    assert res["retencion_dias"] == {"sync_logs": 30, "notificaciones_log": 90, "alertas": 90}
    assert len(executed) == 4
    assert executed[0][0] == "coe_sync_logs" and executed[0][1][0][1] == "started_at"
    assert executed[1][0] == "coe_notificaciones_log" and executed[1][1][0][1] == "created_at"
    assert executed[2][0] == "coe_alertas" and executed[2][1][0][1] == "fin_at"
    assert executed[3][0] == "coe_alertas" and ("is_", "fin_at", "null") in executed[3][1]


def test_coe_limpiar_datos_antiguos_aisla_errores_y_protege_minimo_30d():
    from types import SimpleNamespace
    from services import coe_service

    class _FakeDeleteChain:
        def __init__(self, table_name):
            self.table_name = table_name

        def lt(self, *_a, **_kw):
            return self

        def is_(self, *_a, **_kw):
            return self

        def or_(self, *_a, **_kw):
            return self

        def execute(self):
            if self.table_name == "coe_sync_logs":
                raise RuntimeError("fallo temporal en sync_logs")
            return SimpleNamespace(data=[{"id": "ok-1"}])

    class _FakeTable:
        def __init__(self, name):
            self.name = name

        def delete(self):
            return _FakeDeleteChain(self.name)

    fake_sb = MagicMock()
    fake_sb.table.side_effect = lambda name: _FakeTable(name)

    with patch.object(coe_service, "supabase", fake_sb):
        res = coe_service.limpiar_datos_antiguos_coe(dias_alertas=5)

    # Error en sync_logs no detuvo las demás limpiezas y dias_alertas se acotó a mínimo 30d
    assert res["sync_logs_eliminados"] == 0
    assert res["notificaciones_log_eliminadas"] == 1
    assert res["alertas_eliminadas"] == 2
    assert res["retencion_dias"]["alertas"] == 30






