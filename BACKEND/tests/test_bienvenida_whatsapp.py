"""Tests unitarios para WhatsApp automático de bienvenida al aprobar cuentas."""

from __future__ import annotations

import os
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import BackgroundTasks

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


def _ensure_supabase_importable():
    repo_root = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
    sys.path = [p for p in sys.path if os.path.abspath(p or ".") != repo_root]
    if "supabase" in sys.modules and not hasattr(sys.modules["supabase"], "create_client"):
        del sys.modules["supabase"]


_ensure_supabase_importable()


class _FakeQuery:
    def __init__(self, table_name: str, db: dict[str, list[dict]]):
        self.table_name = table_name
        self.db = db
        self._filters: list = []
        self._op = "select"
        self._payload = None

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

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def _matches(self, row: dict) -> bool:
        for op, col, val in self._filters:
            if op == "eq" and row.get(col) != val:
                return False
        return True

    def execute(self):
        rows = self.db.setdefault(self.table_name, [])
        if self._op == "select":
            return SimpleNamespace(data=[r for r in rows if self._matches(r)])
        if self._op == "insert":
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
        return SimpleNamespace(data=[])


class _FakeSupabase:
    def __init__(self, db: dict[str, list[dict]]):
        self.db = db

    def table(self, name: str):
        return _FakeQuery(name, self.db)


def test_bienvenida_roles_habilitados_y_deduplicacion():
    """SOCIO, COMERCIO y EMPLEADO COMERCIAL reciben bienvenida única; ADMIN/INSTITUCION no."""
    from services import inscripcion_service

    db = {"auditoria_logs": []}
    fake_sb = _FakeSupabase(db)
    enviados: list[tuple[str, str]] = []

    def _fake_wa(tel, msg):
        enviados.append((tel, msg))
        return True

    with (
        patch.object(inscripcion_service, "supabase", fake_sb),
        patch.object(inscripcion_service, "enviar_whatsapp", side_effect=_fake_wa),
    ):
        assert inscripcion_service.enviar_bienvenida_aprobacion_whatsapp(
            "u-socio", "5493794111111", "Juan Pérez", "SOCIO"
        ) is True
        # Segundo intento al mismo socio: deduplicado
        assert inscripcion_service.enviar_bienvenida_aprobacion_whatsapp(
            "u-socio", "5493794111111", "Juan Pérez", "SOCIO"
        ) is False

        assert inscripcion_service.enviar_bienvenida_aprobacion_whatsapp(
            "u-comercio", "5493794222222", "Veterinaria Norte", "COMERCIO"
        ) is True
        assert inscripcion_service.enviar_bienvenida_aprobacion_whatsapp(
            "u-emp", "5493794333333", "María López", "SOCIO", es_empleado_comercial=True
        ) is True
        # Roles excluidos
        assert inscripcion_service.enviar_bienvenida_aprobacion_whatsapp(
            "u-admin", "5493794444444", "Admin", "ADMIN"
        ) is False
        assert inscripcion_service.enviar_bienvenida_aprobacion_whatsapp(
            "u-inst", "5493794555555", "Institucion", "INSTITUCION"
        ) is False
        # Sin teléfono
        assert inscripcion_service.enviar_bienvenida_aprobacion_whatsapp(
            "u-sintel", "", "Sin Tel", "SOCIO"
        ) is False

    assert len(enviados) == 3
    assert "cuenta de socio ya fue *aprobada*" in enviados[0][1]
    assert "Comercio Adherido" in enviados[1][1]
    assert "empleado comercial" in enviados[2][1]
    assert len(db["auditoria_logs"]) == 3
    assert all(r["accion"] == "WHATSAPP_BIENVENIDA" for r in db["auditoria_logs"])


def test_approve_user_envia_email_y_whatsapp_solo_en_pendiente_a_aprobado():
    """approve_user dispara email y WhatsApp si venía de PENDIENTE, pero NO si ya estaba RESTRINGIDO."""
    from routers import admin_users
    from schemas.users import UpdateUserStatusRequest

    uid_nuevo = str(uuid.uuid4())
    uid_reactivado = str(uuid.uuid4())

    db = {
        "profiles": [
            {
                "id": uid_nuevo,
                "nombre_apellido": "Pedro Nuevo",
                "email": "pedro@test.com",
                "telefono": "5493794666666",
                "rol": "SOCIO",
                "estado": "PENDIENTE",
                "es_empleado_comercial": False,
            },
            {
                "id": uid_reactivado,
                "nombre_apellido": "Rosa Reactivada",
                "email": "rosa@test.com",
                "telefono": "5493794777777",
                "rol": "SOCIO",
                "estado": "SUSPENDIDO",
                "es_empleado_comercial": False,
            },
        ],
        "auditoria_logs": [],
    }

    fake_req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"user-agent": "pytest"},
    )
    fake_admin = SimpleNamespace(id="admin-1", email="admin@test.com")

    wa_mock = MagicMock(return_value=True)
    email_mock = MagicMock(return_value=True)
    audit_mock = MagicMock()

    with (
        patch.object(admin_users, "supabase", _FakeSupabase(db)),
        patch.object(admin_users, "enviar_bienvenida_aprobacion_whatsapp", wa_mock),
        patch.object(admin_users, "enviar_email_html", email_mock),
        patch.object(admin_users, "registrar_auditoria", audit_mock),
    ):
        bg1 = BackgroundTasks()
        res1 = admin_users.approve_user(uid_nuevo, fake_req, bg1, admin_user=fake_admin)
        assert res1["message"] == "Usuario aprobado correctamente"
        for t in bg1.tasks:
            t.func(*t.args, **t.kwargs)

        assert email_mock.call_count == 1
        assert wa_mock.call_count == 1

        # Reactivación desde SUSPENDIDO -> APROBADO vía update_user_status NO debe mandar bienvenida
        bg2 = BackgroundTasks()
        res2 = admin_users.update_user_status(
            uid_reactivado,
            UpdateUserStatusRequest(estado="APROBADO"),
            fake_req,
            bg2,
            admin_user=fake_admin,
        )
        assert res2["message"] == "Estado actualizado a APROBADO"
        for t in bg2.tasks:
            t.func(*t.args, **t.kwargs)

        assert email_mock.call_count == 1
        assert wa_mock.call_count == 1
