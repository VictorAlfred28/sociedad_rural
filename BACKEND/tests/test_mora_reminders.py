"""Tests de regresión para mora mensual (día 11), recordatorios de pago y anti-duplicado."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


def _ensure_supabase_importable():
    """Evita colisión con la carpeta ./supabase en la raíz del repo."""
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
                    updated.append(r)
            return SimpleNamespace(data=updated)
        return SimpleNamespace(data=[])


class _FakeSupabase:
    def __init__(self, db: dict[str, list[dict]]):
        self.db = db

    def table(self, name: str):
        return _FakeQuery(name, self.db)


def test_detectar_socios_sin_pago_omite_pagado_y_pendiente_validacion():
    """Un socio con cuota PAGADO o PENDIENTE_VALIDACION NO debe recibir recordatorios."""
    from services import reminder_service

    hace_45_dias = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
    db = {
        "profiles": [
            {
                "id": "socio-pagado",
                "nombre_apellido": "Juan Pagado",
                "telefono": "5493794111111",
                "email": "pagado@test.com",
                "estado": "APROBADO",
                "created_at": hace_45_dias,
                "rol": "SOCIO",
            },
            {
                "id": "socio-revision",
                "nombre_apellido": "Ana Revision",
                "telefono": "5493794222222",
                "email": "revision@test.com",
                "estado": "APROBADO",
                "created_at": hace_45_dias,
                "rol": "SOCIO",
            },
            {
                "id": "socio-moroso",
                "nombre_apellido": "Carlos Moroso",
                "telefono": "5493794333333",
                "email": "moroso@test.com",
                "estado": "APROBADO",
                "created_at": hace_45_dias,
                "rol": "SOCIO",
            },
        ],
        "pagos_cuotas": [
            {"id": "p1", "socio_id": "socio-pagado", "estado_pago": "PAGADO"},
            {"id": "p2", "socio_id": "socio-revision", "estado_pago": "PENDIENTE_VALIDACION"},
            {"id": "p3", "socio_id": "socio-moroso", "estado_pago": "PENDIENTE"},
        ],
    }

    with patch.object(reminder_service, "supabase", _FakeSupabase(db)):
        detectados = reminder_service._detectar_socios_sin_pago()

    ids = [s["id"] for s in detectados]
    assert ids == ["socio-moroso"]
    assert detectados[0]["tipo_reminder"] == "MORA_40"


def test_procesar_recordatorio_marca_fallido_si_whatsapp_devuelve_false():
    """Si enviar_whatsapp retorna False, payment_reminder_logs debe registrar 'fallido'."""
    from services import reminder_service

    db = {"payment_reminder_logs": [], "push_tokens": [], "notificaciones": []}
    socio = {
        "id": "socio-1",
        "nombre_apellido": "Carlos Moroso",
        "telefono": "5493794333333",
        "tipo_reminder": "MORA_40",
    }

    with (
        patch.object(reminder_service, "supabase", _FakeSupabase(db)),
        patch.object(reminder_service, "enviar_whatsapp", return_value=False),
    ):
        res = reminder_service._procesar_recordatorio_socio(socio)

    assert res["whatsapp"] == "fallido"
    wa_logs = [l for l in db["payment_reminder_logs"] if l["canal"] == "whatsapp"]
    assert len(wa_logs) == 1
    assert wa_logs[0]["resultado"] == "fallido"
    assert wa_logs[0]["motivo_omision"] == "fallo_evolution_api"


def test_dia_11_detectar_mora_y_notificar_mora_no_duplican_whatsapp():
    """detectar_mora (08:15) envía 1 WA + 1 Push/In-App y notificar_mora (09:15) NO duplica WA."""
    from routers import crons_webhooks

    fake_now = datetime(2026, 12, 11, 8, 15, tzinfo=crons_webhooks.TZ_ARGENTINA)
    db = {
        "profiles": [
            {
                "id": "socio-1",
                "nombre_apellido": "Lucia Gomez",
                "telefono": "5493794555555",
                "rol": "SOCIO",
                "email": "lucia@test.com",
                "estado": "APROBADO",
                "es_empleado_comercial": False,
                "activo_empleado": False,
            }
        ],
        "pagos_cuotas": [],
        "activity_log": [],
        "notificaciones": [],
    }
    fake_sb = _FakeSupabase(db)

    fake_request_detectar = SimpleNamespace(
        headers={"X-API-Secret": "test-api-secret"},
        client=SimpleNamespace(host="127.0.0.1"),
    )
    fake_request_notificar = SimpleNamespace(
        headers={"X-Cron-Secret": "test-cron-secret"},
        client=SimpleNamespace(host="127.0.0.1"),
    )

    wa_mock = MagicMock(return_value=True)
    push_mock = MagicMock()

    with (
        patch.dict(os.environ, {"API_SECRET_TOKEN": "test-api-secret", "CRON_SECRET": "test-cron-secret"}),
        patch.object(crons_webhooks, "supabase", fake_sb),
        patch.object(crons_webhooks, "acquire_cron_lock", return_value="lock-1"),
        patch.object(crons_webhooks, "release_cron_lock"),
        patch.object(crons_webhooks, "calcular_cuota_dinamica_internal", return_value={"monto_total": 10000}),
        patch.object(crons_webhooks, "enviar_whatsapp", wa_mock),
        patch.object(crons_webhooks, "enviar_notificacion_push_inapp", push_mock),
        patch.object(crons_webhooks, "datetime") as mock_dt,
    ):
        mock_dt.now.return_value = fake_now
        mock_dt.strptime = datetime.strptime

        res_detectar = crons_webhooks.detectar_mora(
            request=fake_request_detectar,
            background_tasks=MagicMock(),
            admin_user=None,
        )
        assert "Socios detectados en mora: 1" in res_detectar["message"]
        assert wa_mock.call_count == 1
        assert push_mock.call_count == 1

        # Simulamos que la cuota pasa a VENCIDO antes de las 09:15 AM
        db["pagos_cuotas"][0]["id"] = "cuota-1"
        db["pagos_cuotas"][0]["estado_pago"] = "VENCIDO"

        res_notificar = crons_webhooks.cron_notificar_mora(request=fake_request_notificar)
        assert res_notificar["status"] == "success"
        assert res_notificar["whatsapp_enviados"] == 0
        # Total de WhatsApps enviados en todo el día 11: exactamente 1
        assert wa_mock.call_count == 1
