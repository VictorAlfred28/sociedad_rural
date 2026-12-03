"""Matriz de pruebas T1–T10 para protección permanente del Administrador Raíz y restricciones normales a socios."""

from __future__ import annotations

import os
import sys
import types
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import BackgroundTasks, HTTPException

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("SUPABASE_URL", "https://dummy.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.dummy")
os.environ.setdefault("SUPABASE_ANON_KEY", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiJ9.dummy")


def _ensure_supabase_importable():
    try:
        from supabase import create_client  # noqa: F401
        return
    except ImportError:
        pass
    repo_root = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
    sys.modules.pop("supabase", None)
    clean_paths = [p for p in sys.path if os.path.abspath(p or ".") != repo_root]
    orig_path = list(sys.path)
    try:
        sys.path[:] = clean_paths
        from supabase import create_client  # noqa: F401
    except ImportError:
        fake_sb = types.ModuleType("supabase")
        fake_sb.create_client = lambda *a, **kw: MagicMock()
        fake_sb.Client = MagicMock
        fake_sb.ClientOptions = lambda *a, **kw: MagicMock()
        sys.modules["supabase"] = fake_sb
    finally:
        sys.path[:] = orig_path


_ensure_supabase_importable()

ROOT_UUID = "467290c0-3061-4bab-930b-791236a824f1"
SEC_ADMIN_UUID = "3844a63e-e053-4eb4-916f-1c89526a61e6"
OTHER_SUPERADMIN_UUID = str(uuid.uuid4())
SOCIO_UUID = str(uuid.uuid4())


class _FakeQuery:
    def __init__(self, table_name: str, db: dict[str, list[dict]]):
        self.table_name = table_name
        self.db = db
        self._filters: list = []
        self._op = "select"
        self._payload = None
        self._limit = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def upsert(self, payload, **_kwargs):
        self._op = "upsert"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def in_(self, col, vals):
        self._filters.append(("in", col, list(vals)))
        return self

    def gte(self, col, val):
        self._filters.append(("gte", col, val))
        return self

    def lt(self, col, val):
        self._filters.append(("lt", col, val))
        return self

    def like(self, col, val):
        self._filters.append(("like", col, val))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, n):
        self._limit = n
        return self

    def _matches(self, row: dict) -> bool:
        for op, col, val in self._filters:
            if "->>" in col:
                base, key = col.split("->>", 1)
                actual = (row.get(base) or {}).get(key)
            else:
                actual = row.get(col)
            if op == "eq" and actual != val:
                return False
            if op == "in" and actual not in val:
                return False
            if op == "like" and str(actual or "") != str(val):
                return False
            if op == "gte" and str(actual or "") < str(val):
                return False
            if op == "lt" and str(actual or "") >= str(val):
                return False
        return True

    def execute(self):
        rows = self.db.setdefault(self.table_name, [])
        if self._op == "select":
            matched = [r for r in rows if self._matches(r)]
            if self._limit is not None:
                matched = matched[: self._limit]
            return SimpleNamespace(data=matched)
        if self._op == "insert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            rows.extend(dict(it) for it in items)
            return SimpleNamespace(data=items)
        if self._op == "upsert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            rows.extend(dict(it) for it in items)
            return SimpleNamespace(data=items)
        if self._op == "update":
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return SimpleNamespace(data=updated)
        if self._op == "delete":
            kept = []
            deleted = []
            for r in rows:
                if self._matches(r):
                    deleted.append(r)
                else:
                    kept.append(r)
            self.db[self.table_name] = kept
            return SimpleNamespace(data=deleted)
        return SimpleNamespace(data=[])


class _FakeSupabase:
    def __init__(self, db: dict[str, list[dict]]):
        self.db = db
        self.auth = MagicMock()

    def table(self, name: str):
        return _FakeQuery(name, self.db)


def _base_db():
    hace_50_dias = (datetime.now(timezone.utc) - timedelta(days=50)).isoformat()
    return {
        "profiles": [
            {
                "id": ROOT_UUID,
                "email": "victoralfredo2498@gmail.com",
                "nombre_apellido": "Victor Admin Raiz",
                "telefono": "5493794000001",
                "rol": "ADMIN",
                "estado": "APROBADO",
                "es_admin_raiz": True,
                "email_verificado": True,
                "password_changed": True,
                "numero_socio": None,
                "created_at": hace_50_dias,
            },
            {
                "id": SEC_ADMIN_UUID,
                "email": "admin2@srnc.org",
                "nombre_apellido": "Admin Secundario",
                "telefono": "5493794000002",
                "rol": "ADMIN",
                "estado": "APROBADO",
                "es_admin_raiz": False,
                "email_verificado": True,
                "password_changed": True,
                "numero_socio": None,
                "created_at": hace_50_dias,
            },
            {
                "id": OTHER_SUPERADMIN_UUID,
                "email": "super2@srnc.org",
                "nombre_apellido": "Superadmin Secundario",
                "telefono": "5493794000003",
                "rol": "ADMIN",
                "estado": "APROBADO",
                "es_admin_raiz": False,
                "email_verificado": True,
                "password_changed": True,
                "numero_socio": None,
                "created_at": hace_50_dias,
            },
            {
                "id": SOCIO_UUID,
                "email": "socio@test.com",
                "nombre_apellido": "Juan Socio Comun",
                "telefono": "5493794000004",
                "rol": "SOCIO",
                "estado": "APROBADO",
                "es_admin_raiz": False,
                "email_verificado": True,
                "password_changed": True,
                "numero_socio": "0042",
                "created_at": hace_50_dias,
            },
        ],
        "user_roles": [
            {"user_id": ROOT_UUID, "roles": {"nombre": "SUPERADMIN"}},
            {"user_id": ROOT_UUID, "roles": {"nombre": "SOCIO"}},
            {"user_id": SEC_ADMIN_UUID, "roles": {"nombre": "ADMINISTRADOR"}},
            {"user_id": OTHER_SUPERADMIN_UUID, "roles": {"nombre": "SUPERADMIN"}},
        ],
        "suscripciones": [],
        "pagos_cuotas": [],
        "activity_log": [],
        "auditoria_logs": [],
        "notificaciones": [],
    }


def _fake_request():
    return SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"user-agent": "pytest", "X-Cron-Secret": "cron-sec", "X-API-Secret": "api-sec"},
    )


def test_t1_t2_t3_t4_t5_login_seguridad_y_restricciones():
    """
    T1: Admin Raíz con contraseña incorrecta -> 401.
    T2: Admin Raíz con contraseña válida -> 200 + es_admin_raiz=True + auditoría LOGIN_ADMIN.
    T3/T4: Socio común SUSPENDIDO / PENDIENTE / RECHAZADO -> 403 CUENTA_<ESTADO>.
    T5: Admin secundario SUSPENDIDO -> 403 CUENTA_SUSPENDIDO en login y en get_current_admin.
    """
    from core import security
    from routers import auth
    from schemas.auth import LoginRequest

    db = _base_db()
    fake_sb = _FakeSupabase(db)

    def _run_login(email: str, password: str, auth_uid: str | None, bad_pass: bool = False):
        auth_client = MagicMock()
        if bad_pass:
            auth_client.auth.sign_in_with_password.side_effect = Exception("Invalid login credentials")
        else:
            auth_client.auth.sign_in_with_password.return_value = SimpleNamespace(
                session=SimpleNamespace(access_token="jwt-real", refresh_token="ref-real"),
                user=SimpleNamespace(id=auth_uid, email=email),
            )
        bg = BackgroundTasks()
        with (
            patch.object(auth, "supabase", fake_sb),
            patch.object(auth, "supabase_anon", auth_client),
            patch.object(security, "supabase", fake_sb),
            patch.object(auth, "registrar_auditoria") as audit_mock,
        ):
            res = auth.login.__wrapped__(
                credentials=LoginRequest(identificador=email, password=password),
                request=_fake_request(),
                background_tasks=bg,
            )
            for t in bg.tasks:
                t.func(*t.args, **t.kwargs)
            return res, audit_mock

    # T1: Contraseña incorrecta del Admin Raíz -> 401
    with pytest.raises(HTTPException) as exc_t1:
        _run_login("victoralfredo2498@gmail.com", "wrong-pass", ROOT_UUID, bad_pass=True)
    assert exc_t1.value.status_code == 401

    # T2: Contraseña válida del Admin Raíz -> 200 + LOGIN_ADMIN
    res_t2, audit_t2 = _run_login("victoralfredo2498@gmail.com", "RealPass123!", ROOT_UUID)
    assert res_t2["message"] == "Login exitoso"
    assert res_t2["socio"]["es_admin_raiz"] is True
    assert "SUPERADMIN" in res_t2["socio"]["user_roles"]
    assert audit_t2.call_count == 1

    # T3/T4: Socio común en SUSPENDIDO / PENDIENTE / RECHAZADO -> 403
    socio_row = next(p for p in db["profiles"] if p["id"] == SOCIO_UUID)
    for estado_bloq in ("SUSPENDIDO", "PENDIENTE", "RECHAZADO"):
        socio_row["estado"] = estado_bloq
        with pytest.raises(HTTPException) as exc_socio:
            _run_login("socio@test.com", "SocioPass123!", SOCIO_UUID)
        assert exc_socio.value.status_code == 403
        assert exc_socio.value.detail == f"CUENTA_{estado_bloq}"

    # T5: Admin secundario suspendido legítimamente -> 403 en login y en get_current_admin
    sec_row = next(p for p in db["profiles"] if p["id"] == SEC_ADMIN_UUID)
    sec_row["estado"] = "SUSPENDIDO"
    with pytest.raises(HTTPException) as exc_t5_login:
        _run_login("admin2@srnc.org", "AdminPass123!", SEC_ADMIN_UUID)
    assert exc_t5_login.value.status_code == 403
    assert exc_t5_login.value.detail == "CUENTA_SUSPENDIDO"

    fake_sb.auth.get_user.return_value = SimpleNamespace(
        user=SimpleNamespace(id=SEC_ADMIN_UUID, email="admin2@srnc.org")
    )
    creds = SimpleNamespace(credentials="valid-jwt")
    with patch.object(security, "supabase", fake_sb):
        with pytest.raises(HTTPException) as exc_t5_dep:
            security.get_current_admin(creds)
        assert exc_t5_dep.value.status_code == 403
        assert exc_t5_dep.value.detail == "CUENTA_SUSPENDIDO"


def test_t6_t7_t8_mora_bloqueos_y_recordatorios_eximen_admins_pero_aplican_a_socios():
    """
    T6/T7: verificar_bloqueos, detectar_mora (auto y manual) y recordatorios omiten Admin Raíz y Admin secundario.
    T8: Socio común continúa siendo suspendido (10 días hábiles) y restringido (día 11).
    Además: un Admin secundario con obligación de socio explícita (numero_socio) NO queda exento.
    """
    from core import security
    from routers import crons_webhooks
    from services import financial_engine, financial_state_sync, reminder_service

    db = _base_db()
    # Cuotas vencidas hace > 20 días hábiles para todos los perfiles (simulación extrema)
    db["pagos_cuotas"] = [
        {"id": "c-root", "socio_id": ROOT_UUID, "fecha_vencimiento": "2026-05-10", "estado_pago": "VENCIDO", "monto": 5000},
        {"id": "c-sec", "socio_id": SEC_ADMIN_UUID, "fecha_vencimiento": "2026-05-10", "estado_pago": "VENCIDO", "monto": 5000},
        {"id": "c-socio", "socio_id": SOCIO_UUID, "fecha_vencimiento": "2026-05-10", "estado_pago": "VENCIDO", "monto": 10000},
    ]
    fake_sb = _FakeSupabase(db)

    with (
        patch.dict(os.environ, {"CRON_SECRET": "cron-sec", "API_SECRET_TOKEN": "api-sec"}),
        patch.object(security, "supabase", fake_sb),
        patch.object(crons_webhooks, "supabase", fake_sb),
        patch.object(reminder_service, "supabase", fake_sb),
        patch.object(crons_webhooks, "acquire_cron_lock", return_value="lock-1"),
        patch.object(crons_webhooks, "release_cron_lock"),
    ):
        # 1. verificar_bloqueos (10 días hábiles)
        res_bloq = crons_webhooks.cron_verificar_bloqueos(request=_fake_request())
        assert res_bloq["status"] == "success"
        assert res_bloq["socios_suspendidos"] == 1
        assert next(p for p in db["profiles"] if p["id"] == ROOT_UUID)["estado"] == "APROBADO"
        assert next(p for p in db["profiles"] if p["id"] == SEC_ADMIN_UUID)["estado"] == "APROBADO"
        assert next(p for p in db["profiles"] if p["id"] == SOCIO_UUID)["estado"] == "SUSPENDIDO"

        # 2. detectar_mora en modo MANUAL por admin (donde antes se colaban los ADMIN)
        next(p for p in db["profiles"] if p["id"] == SOCIO_UUID)["estado"] = "APROBADO"
        db["pagos_cuotas"] = []
        fake_now = datetime(2026, 12, 11, 8, 15, tzinfo=crons_webhooks.TZ_ARGENTINA)
        wa_mock = MagicMock(return_value=True)
        push_mock = MagicMock()
        with (
            patch.object(crons_webhooks, "calcular_cuota_dinamica_internal", return_value={"monto_total": 10000}),
            patch.object(crons_webhooks, "enviar_whatsapp", wa_mock),
            patch.object(crons_webhooks, "enviar_notificacion_push_inapp", push_mock),
            patch.object(crons_webhooks, "datetime") as mock_dt,
        ):
            mock_dt.now.return_value = fake_now
            mock_dt.strptime = datetime.strptime
            res_mora = crons_webhooks.detectar_mora(
                request=_fake_request(),
                background_tasks=MagicMock(),
                admin_user=SimpleNamespace(id=ROOT_UUID, email="victoralfredo2498@gmail.com"),
            )
            assert "Socios detectados en mora: 1" in res_mora["message"]
            assert next(p for p in db["profiles"] if p["id"] == ROOT_UUID)["estado"] == "APROBADO"
            assert next(p for p in db["profiles"] if p["id"] == SEC_ADMIN_UUID)["estado"] == "APROBADO"
            assert next(p for p in db["profiles"] if p["id"] == SOCIO_UUID)["estado"] == "RESTRINGIDO"
            assert wa_mock.call_count == 1
            assert push_mock.call_count == 1

        # 3. reminder_service._detectar_socios_sin_pago
        next(p for p in db["profiles"] if p["id"] == SOCIO_UUID)["estado"] = "APROBADO"
        detectados = reminder_service._detectar_socios_sin_pago()
        assert [d["id"] for d in detectados] == [SOCIO_UUID]

        # 4. financial_state_sync omite Admin Raíz y Admin secundario
        sync_res = financial_state_sync.sync_financial_states(fake_sb, financial_engine)
        assert sync_res["status"] == "success"
        assert next(p for p in db["profiles"] if p["id"] == ROOT_UUID).get("estado_financiero") is None

        # 5. Admin secundario con obligación de socio explícita (numero_socio) NO recibe exención comercial
        sec_con_socio = dict(next(p for p in db["profiles"] if p["id"] == SEC_ADMIN_UUID))
        sec_con_socio["numero_socio"] = "0099"
        assert security.is_exempt_from_billing_restrictions(SEC_ADMIN_UUID, profile=sec_con_socio) is False
        # Mientras que el Admin Raíz es exento incondicionalmente
        root_con_socio = dict(next(p for p in db["profiles"] if p["id"] == ROOT_UUID))
        root_con_socio["numero_socio"] = "0001"
        assert security.is_exempt_from_billing_restrictions(ROOT_UUID, profile=root_con_socio) is True


def test_t9_t10_proteccion_jerarquica_admin_raiz_y_gestion_legitima_admin_secundario():
    """
    T9: Admin secundario y Superadmin secundario NO pueden suspender, rechazar, degradar,
        eliminar ni resetear clave del Admin Raíz (403).
    T10: Admin Raíz SÍ puede suspender legítimamente a un Admin secundario (200).
    """
    from core import security
    from routers import admin_users
    from schemas.auth import ResetPasswordRequest
    from schemas.users import UpdateAdminRoleRequest, UpdateUserRequest, UpdateUserStatusRequest

    db = _base_db()
    fake_sb = _FakeSupabase(db)

    sec_admin_actor = SimpleNamespace(id=SEC_ADMIN_UUID, email="admin2@srnc.org")
    other_super_actor = SimpleNamespace(id=OTHER_SUPERADMIN_UUID, email="super2@srnc.org")
    root_actor = SimpleNamespace(id=ROOT_UUID, email="victoralfredo2498@gmail.com")

    with (
        patch.object(security, "supabase", fake_sb),
        patch.object(admin_users, "supabase", fake_sb),
        patch.object(admin_users, "registrar_auditoria"),
    ):
        # T9a: Admin secundario intenta suspender al Admin Raíz -> 403
        with pytest.raises(HTTPException) as exc1:
            admin_users.update_user_status(
                ROOT_UUID, UpdateUserStatusRequest(estado="SUSPENDIDO"),
                _fake_request(), BackgroundTasks(), admin_user=sec_admin_actor,
            )
        assert exc1.value.status_code == 403

        # T9b: Admin secundario intenta rechazar al Admin Raíz -> 403
        with pytest.raises(HTTPException) as exc2:
            admin_users.reject_user(
                ROOT_UUID, _fake_request(), BackgroundTasks(), admin_user=sec_admin_actor,
            )
        assert exc2.value.status_code == 403

        # T9c: Admin secundario intenta eliminar al Admin Raíz -> 403
        with pytest.raises(HTTPException) as exc3:
            admin_users.delete_user(
                ROOT_UUID, _fake_request(), BackgroundTasks(), admin_user=sec_admin_actor,
            )
        assert exc3.value.status_code == 403

        # T9d: Otro SUPERADMIN intenta degradar o eliminar al Admin Raíz -> 403
        with pytest.raises(HTTPException) as exc4:
            admin_users.update_administrador_role(
                ROOT_UUID, UpdateAdminRoleRequest(rol="ADMINISTRADOR"),
                _fake_request(), BackgroundTasks(), superadmin_user=other_super_actor,
            )
        assert exc4.value.status_code == 403

        with pytest.raises(HTTPException) as exc5:
            admin_users.delete_administrador(
                ROOT_UUID, _fake_request(), BackgroundTasks(), superadmin_user=other_super_actor,
            )
        assert exc5.value.status_code == 403

        # T9e: Admin secundario intenta resetear clave del Admin Raíz -> 403
        with pytest.raises(HTTPException) as exc6:
            admin_users.reset_user_password(
                ROOT_UUID, ResetPasswordRequest(new_password="NuevaPass123!"),
                _fake_request(), BackgroundTasks(), admin_user=sec_admin_actor,
            )
        assert exc6.value.status_code == 403

        # T9f: Admin Raíz incluso en auto-edición no puede degradarse, suspenderse ni quitar es_admin_raiz -> 403
        for payload_prohibido in (
            {"rol": "SOCIO"},
            {"estado": "SUSPENDIDO"},
            {"es_admin_raiz": False},
        ):
            req_prohibido = SimpleNamespace(
                telefono=None,
                dict=lambda exclude_unset=True, p=payload_prohibido: dict(p),
            )
            with pytest.raises(HTTPException) as exc7:
                admin_users.update_user_details(
                    ROOT_UUID, req_prohibido,
                    _fake_request(), BackgroundTasks(), admin_user=root_actor,
                )
            assert exc7.value.status_code == 403

        # T10: Admin Raíz SÍ puede suspender legítimamente a un Admin secundario -> 200
        res_t10 = admin_users.update_user_status(
            SEC_ADMIN_UUID, UpdateUserStatusRequest(estado="SUSPENDIDO"),
            _fake_request(), BackgroundTasks(), admin_user=root_actor,
        )
        assert res_t10["message"] == "Estado actualizado a SUSPENDIDO"
        assert next(p for p in db["profiles"] if p["id"] == SEC_ADMIN_UUID)["estado"] == "SUSPENDIDO"
