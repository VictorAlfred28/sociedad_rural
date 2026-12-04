"""
Pruebas unitarias y de integración en entorno controlado para el módulo COE Corrientes.

Cubre los 15 escenarios obligatorios del SPEC técnico sin tocar datos reales ni
realizar envíos a socios:
  - Mapeo geográfico estricto Departamento COE -> Municipios SRNC (sin falsos positivos).
  - Parser HTML semántico de coe.corrientes.gob.ar/alertas y detalle /a/{CODIGO}.
  - Importación inicial, idempotencia ante duplicados, actualización con versionado.
  - Vigencia en TZ_ARGENTINA (próxima, vigente, finalizada, vencida, cancelada).
  - Alerta sin departamentos específicos.
  - Errores controlados de fuente, Supabase, secretos Make y Evolution API.
  - Feature flag COE_INTEGRATION_ENABLED=false por defecto.
  - Políticas Push por nivel (Roja/Naranja ON, Amarilla OFF) + cobertura SRNC.
  - Pieza gráfica oculta por defecto hasta autorización expresa.
  - WhatsApp Etapa 1 limitado a vista previa, aprobación manual y prueba a 1 número.
  - Verificación de cero jobs nuevos en APScheduler (Make como único disparador).
"""

import os
import sys
import types
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("SUPABASE_URL", "https://dummy.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.dummy")
os.environ.setdefault("SUPABASE_ANON_KEY", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiJ9.dummy")


def _ensure_supabase_importable():
    """Evita que la carpeta raíz `supabase/` sombree el paquete Python `supabase` en pytest."""
    try:
        from supabase import create_client  # noqa: F401
        return
    except ImportError:
        pass
    repo_root = str(BACKEND_DIR.parent)
    sys.modules.pop("supabase", None)
    clean_paths = [p for p in sys.path if os.path.abspath(p or ".") != os.path.abspath(repo_root)]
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


class _FakeQuery:
    def __init__(self, store, table_name):
        self._store = store
        self._table = table_name
        self._filters = []
        self._op = "select"
        self._payload = None
        self._limit = None
        self._order_col = None
        self._order_desc = False

    def select(self, *_a, **_kw):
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

    def upsert(self, payload, **_kw):
        self._op = "upsert"
        self._payload = payload
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def in_(self, col, vals):
        self._filters.append(("in", col, list(vals)))
        return self

    def order(self, col, desc=False):
        self._order_col = col
        self._order_desc = desc
        return self

    def limit(self, n):
        self._limit = n
        return self

    def _matches(self, row):
        for op, c, v in self._filters:
            if op == "eq" and row.get(c) != v:
                return False
            if op == "in" and row.get(c) not in v:
                return False
        return True

    def execute(self):
        rows = self._store.setdefault(self._table, [])
        if self._op == "select":
            res = [dict(r) for r in rows if self._matches(r)]
            if self._order_col:
                res.sort(key=lambda r: str(r.get(self._order_col) or ""), reverse=self._order_desc)
            if self._limit is not None:
                res = res[: self._limit]
            return types.SimpleNamespace(data=res)
        if self._op == "insert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for item in items:
                rec = dict(item)
                rec.setdefault("id", str(uuid.uuid4()))
                rows.append(rec)
                inserted.append(dict(rec))
            return types.SimpleNamespace(data=inserted)
        if self._op == "update":
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return types.SimpleNamespace(data=updated)
        if self._op == "upsert":
            rec = dict(self._payload)
            key_id = rec.get("id")
            for r in rows:
                if key_id is not None and r.get("id") == key_id:
                    r.update(rec)
                    return types.SimpleNamespace(data=[dict(r)])
            rec.setdefault("id", str(uuid.uuid4()))
            rows.append(rec)
            return types.SimpleNamespace(data=[dict(rec)])
        return types.SimpleNamespace(data=[])


class _FakeSupabase:
    def __init__(self, initial=None):
        self.store = initial if initial is not None else {}

    def table(self, name):
        return _FakeQuery(self.store, name)


SAMPLE_COE_HTML = """
<div class="contenido vigentes">
  <div class="tarjetas">
    <a class="tarjeta" href="/a/2026-0097-AT" style="--sev:#faae05">
      <div class="cab">
        <span class="pastilla">Alerta Amarilla</span>
        <span class="proxima">Todavía no empezó</span>
      </div>
      <h3>Tormentas</h3>
      <p class="donde">Berón de Astrada, Capital, Empedrado, Itatí, San Cosme, San Miguel</p>
      <dl class="ventana">
        <div><dt>Empieza</dt><dd>miércoles 2/12 · 02:00 h</dd></div>
        <div><dt>Termina</dt><dd>miércoles 2/12 · 06:00 h</dd></div>
      </dl>
    </a>
    <a class="tarjeta" href="/a/2026-0178-CP" style="--sev:#ff0000">
      <div class="cab">
        <span class="pastilla">Alerta Roja</span>
        <span class="vigente">En curso</span>
      </div>
      <h3>Tormentas</h3>
      <p class="donde">Ituzaingó, Santo Tomé</p>
      <dl class="ventana">
        <div><dt>Empezó</dt><dd>martes 1/12 · 16:00 h</dd></div>
        <div><dt>Termina</dt><dd>martes 1/12 · 19:00 h</dd></div>
      </dl>
    </a>
  </div>
</div>
<div class="contenido archivo">
  <div class="filas">
    <a class="fila" href="/a/2026-0177-CP">
      <span class="nivel">Roja</span>
      <span class="que">
        <b>Granizo · Lluvias intensas · Tormentas</b>
        <em>General Alvear, Paso de los Libres, San Martín, Santo Tomé</em>
      </span>
      <span class="cuando">
        <b>01/12/2026</b>
        <span class="vigencia">13:59 a 15:59</span>
      </span>
    </a>
  </div>
</div>
"""


def test_mapeo_geografico_estricto_sin_falsos_positivos():
    from services.coe_extractor_service import mapear_departamentos_a_municipios_srnc

    # 1. Los 4 departamentos de cobertura SRNC mapean exactamente a los 8 municipios
    muns_all, afecta_all = mapear_departamentos_a_municipios_srnc(["Capital", "San Cosme", "Itatí", "Empedrado"])
    assert afecta_all is True
    assert muns_all == [
        "Capital",
        "El Sombrero",
        "Itatí",
        "Paso de la Patria",
        "Ramada Paso",
        "Riachuelo",
        "San Cosme",
        "Santa Ana",
    ]

    # 2. Insensible a tildes y mayúsculas
    muns_it, afecta_it = mapear_departamentos_a_municipios_srnc(["ITATI"])
    assert afecta_it is True
    assert muns_it == ["Itatí", "Ramada Paso"]

    # 3. Departamentos fuera de cobertura (incluidos parecidos como San Martín / San Miguel / Santo Tomé) NO matchean
    muns_out, afecta_out = mapear_departamentos_a_municipios_srnc(
        ["San Martín", "San Miguel", "Santo Tomé", "Ituzaingó", "Goya", "Paso de los Libres"]
    )
    assert afecta_out is False
    assert muns_out == []

    # 4. Sin localidades específicas
    muns_empty, afecta_empty = mapear_departamentos_a_municipios_srnc([])
    assert afecta_empty is False
    assert muns_empty == []


def test_parser_html_coe_extrae_vigentes_y_historicas():
    from core.config import TZ_ARGENTINA
    from services.coe_extractor_service import parsear_html_listado_coe

    now_ref = TZ_ARGENTINA.localize(datetime(2026, 12, 1, 17, 30))
    alertas = parsear_html_listado_coe(SAMPLE_COE_HTML, incluir_historicas=True, max_historicas=10, now_ar=now_ref)
    assert len(alertas) == 3

    a_amarilla = next(a for a in alertas if a["codigo_oficial"] == "2026-0097-AT")
    assert a_amarilla["nivel"] == "amarilla"
    assert a_amarilla["estado_vigencia"] == "proxima"
    assert a_amarilla["es_historica"] is False
    assert a_amarilla["url_oficial"] == "https://coe.corrientes.gob.ar/a/2026-0097-AT"
    assert "San Cosme" in a_amarilla["departamentos_afectados"]

    a_roja = next(a for a in alertas if a["codigo_oficial"] == "2026-0178-CP")
    assert a_roja["nivel"] == "roja"
    assert a_roja["estado_vigencia"] == "vigente"

    a_hist = next(a for a in alertas if a["codigo_oficial"] == "2026-0177-CP")
    assert a_hist["es_historica"] is True
    assert a_hist["estado_vigencia"] == "finalizada"


def test_idempotencia_actualizacion_versionado_y_alerta_vencida():
    from core.config import TZ_ARGENTINA
    import services.coe_service as coe_srv
    import services.coe_notifier_service as coe_not

    now_ar = TZ_ARGENTINA.localize(datetime(2026, 12, 1, 17, 0))
    fake_sb = _FakeSupabase({
        "coe_config": [{
            "id": "default",
            "activo": True,
            "push_roja": True,
            "push_naranja": True,
            "push_amarilla": False,
            "notificaciones_pausadas": False,
            "solo_push_zona_srnc": True,
            "mostrar_pieza_grafica": False,
        }],
        "coe_alertas": [],
        "coe_alertas_versiones": [],
        "coe_notificaciones_log": [],
        "profiles": [
            {"id": "u-srnc-1", "municipio": "Paso de la Patria", "estado": "APROBADO", "rol": "SOCIO"},
            {"id": "u-otro-2", "municipio": "Goya", "estado": "APROBADO", "rol": "SOCIO"},
        ],
    })
    push_mock = MagicMock()
    config = {**fake_sb.store["coe_config"][0], "env_enabled": True, "efectivamente_activo": True}

    raw_naranja = {
        "codigo_oficial": "2026-0032-NT",
        "nivel": "Alerta Naranja",
        "fenomeno": "Tormentas",
        "departamentos_afectados": ["San Cosme", "Ituzaingó"],
        "inicio_at": (now_ar - timedelta(hours=1)).isoformat(),
        "fin_at": (now_ar + timedelta(hours=2)).isoformat(),
        "url_oficial": "https://coe.corrientes.gob.ar/a/2026-0032-NT",
    }

    with patch.dict(os.environ, {"COE_INTEGRATION_ENABLED": "true"}), \
         patch.object(coe_srv, "supabase", fake_sb), \
         patch.object(coe_not, "supabase", fake_sb), \
         patch.object(coe_not, "enviar_notificacion_push_inapp", push_mock):
        # 1. Primera importación -> inserta v1 y envía Push SOLO al socio de Paso de la Patria (Depto San Cosme)
        r1 = coe_srv.procesar_y_guardar_alerta(raw_naranja, config=config, modo_silencioso=False, now_ar=now_ar)
        assert r1["accion"] == "importada"
        assert r1["push_enviados"] == 1
        assert len(fake_sb.store["coe_alertas"]) == 1
        assert len(fake_sb.store["coe_alertas_versiones"]) == 1
        assert push_mock.call_count == 1
        assert push_mock.call_args.kwargs["usuario_id"] == "u-srnc-1"

        # 2. Importación repetida -> duplicada_omitida, 0 duplicados, 0 push extra
        r2 = coe_srv.procesar_y_guardar_alerta(raw_naranja, config=config, modo_silencioso=False, now_ar=now_ar)
        assert r2["accion"] == "duplicada_omitida"
        assert r2["push_enviados"] == 0
        assert len(fake_sb.store["coe_alertas"]) == 1
        assert push_mock.call_count == 1

        # 3. Actualización del COE (agrega Capital y extiende fin) -> v2 + guarda historial
        raw_actualizada = {
            **raw_naranja,
            "departamentos_afectados": ["San Cosme", "Capital"],
            "fin_at": (now_ar + timedelta(hours=4)).isoformat(),
        }
        r3 = coe_srv.procesar_y_guardar_alerta(raw_actualizada, config=config, modo_silencioso=False, now_ar=now_ar)
        assert r3["accion"] == "actualizada"
        assert r3["version"] == 2
        assert len(fake_sb.store["coe_alertas_versiones"]) == 2
        assert fake_sb.store["coe_alertas"][0]["estado_vigencia"] == "actualizada"

        # 4. Alerta vencida -> clasificada finalizada y NUNCA envía push
        raw_vencida = {
            "codigo_oficial": "2026-0001-CP",
            "nivel": "Alerta Roja",
            "fenomeno": "Tormentas",
            "departamentos_afectados": ["Capital"],
            "inicio_at": (now_ar - timedelta(hours=6)).isoformat(),
            "fin_at": (now_ar - timedelta(hours=2)).isoformat(),
        }
        r4 = coe_srv.procesar_y_guardar_alerta(raw_vencida, config=config, modo_silencioso=False, now_ar=now_ar)
        assert r4["accion"] == "historica_silenciosa"
        assert r4["push_enviados"] == 0

        # 5. Alerta sin departamentos específicos -> se guarda sin error y 0 push SRNC
        raw_sin_deptos = {
            "codigo_oficial": "2026-9999-AT",
            "nivel": "Alerta Roja",
            "fenomeno": "Vientos fuertes",
            "departamentos_afectados": [],
            "inicio_at": (now_ar - timedelta(minutes=30)).isoformat(),
            "fin_at": (now_ar + timedelta(hours=2)).isoformat(),
        }
        r5 = coe_srv.procesar_y_guardar_alerta(raw_sin_deptos, config=config, modo_silencioso=False, now_ar=now_ar)
        assert r5["accion"] == "importada"
        assert r5["push_enviados"] == 0
        assert r5["motivo_push"] == "fuera_de_cobertura_srnc"


def test_politicas_push_amarilla_off_y_feature_flag_desactivado():
    from services.coe_notifier_service import debe_enviar_push_automatico

    alerta_amarilla_srnc = {
        "nivel": "amarilla",
        "estado_procesamiento": "publicada",
        "estado_vigencia": "vigente",
        "afecta_zona_srnc": True,
        "es_historica": False,
    }
    alerta_roja_fuera = {
        "nivel": "roja",
        "estado_procesamiento": "publicada",
        "estado_vigencia": "vigente",
        "afecta_zona_srnc": False,
        "es_historica": False,
    }
    alerta_roja_srnc = {
        "nivel": "roja",
        "estado_procesamiento": "publicada",
        "estado_vigencia": "vigente",
        "afecta_zona_srnc": True,
        "es_historica": False,
    }
    cfg = {
        "activo": True,
        "push_roja": True,
        "push_naranja": True,
        "push_amarilla": False,
        "notificaciones_pausadas": False,
        "solo_push_zona_srnc": True,
    }

    # Feature flag env OFF bloquea todo
    ok, reason = debe_enviar_push_automatico(alerta_roja_srnc, cfg, True, env_enabled=False)
    assert ok is False and reason == "feature_flag_env_desactivado"

    # Amarilla desactivada por defecto
    ok, reason = debe_enviar_push_automatico(alerta_amarilla_srnc, cfg, True, env_enabled=True)
    assert ok is False and reason == "nivel_amarilla_sin_push_habilitado"

    # Roja fuera de zona SRNC bloqueada con solo_push_zona_srnc=True
    ok, reason = debe_enviar_push_automatico(alerta_roja_fuera, cfg, True, env_enabled=True)
    assert ok is False and reason == "fuera_de_cobertura_srnc"

    # Roja dentro de zona SRNC autorizada
    ok, reason = debe_enviar_push_automatico(alerta_roja_srnc, cfg, True, env_enabled=True)
    assert ok is True and reason == "autorizado"


def test_pieza_grafica_oculta_por_defecto_y_feature_flag_publico():
    import services.coe_service as coe_srv

    fake_sb = _FakeSupabase({
        "coe_config": [{"id": "default", "activo": True, "mostrar_pieza_grafica": False}],
        "coe_alertas": [{
            "id": "a-1",
            "codigo_oficial": "2026-0097-AT",
            "nivel": "amarilla",
            "nivel_label": "Alerta Amarilla",
            "fenomeno": "Tormentas",
            "departamentos_afectados": ["Capital"],
            "municipios_srnc_afectados": ["Capital", "Riachuelo"],
            "afecta_zona_srnc": True,
            "estado_vigencia": "vigente",
            "estado_procesamiento": "publicada",
            "url_oficial": "https://coe.corrientes.gob.ar/a/2026-0097-AT",
            "pieza_grafica_url": "https://coe.corrientes.gob.ar/a/2026-0097-AT?descargar",
            "pieza_svg_url": "https://coe.corrientes.gob.ar/a/2026-0097-AT?descargar=svg",
        }],
    })

    with patch.object(coe_srv, "supabase", fake_sb):
        # Con ENV en false (default) -> listado público vacío y enabled=False
        with patch.dict(os.environ, {"COE_INTEGRATION_ENABLED": "false"}):
            res_off = coe_srv.listar_alertas_publicas()
            assert res_off["enabled"] is False
            assert res_off["alertas"] == []

        # Con ENV en true y mostrar_pieza_grafica=False -> pieza oculta, url_oficial y atribución presentes
        with patch.dict(os.environ, {"COE_INTEGRATION_ENABLED": "true"}):
            res_on = coe_srv.listar_alertas_publicas()
            assert res_on["enabled"] is True
            assert len(res_on["alertas"]) == 1
            a = res_on["alertas"][0]
            assert a["pieza_grafica_autorizada"] is False
            assert a["pieza_grafica_url"] is None
            assert a["url_oficial"] == "https://coe.corrientes.gob.ar/a/2026-0097-AT"
            assert "COE" in a["atribucion_oficial"]


def test_whatsapp_prueba_controlada_y_errores_fuente_y_seguridad():
    from fastapi import HTTPException
    import services.coe_extractor_service as coe_ext
    import services.coe_notifier_service as coe_not
    import routers.coe as coe_router

    # 1. Error de conexión con fuente COE (con kill-switch habilitado en test)
    with patch.dict(os.environ, {"COE_INTEGRATION_ENABLED": "true"}), \
         patch.object(coe_ext.requests, "get", side_effect=requests.exceptions.Timeout("timeout")):
        with pytest.raises(RuntimeError, match="Timeout"):
            coe_ext.consultar_fuente_coe()

    # 2. Seguridad Make: rechaza sin secreto o con secreto inválido
    fake_req_bad = types.SimpleNamespace(headers={"X-COE-Secret": "invalido"})
    with patch.dict(os.environ, {"COE_SYNC_SECRET": "secreto-real"}, clear=False):
        with pytest.raises(HTTPException) as exc:
            coe_router._validar_secreto_integracion_coe(fake_req_bad)
        assert exc.value.status_code == 401

    # 3. Prueba WhatsApp Etapa 1: exige aprobación manual + número autorizado exacto, enmascara teléfono y maneja fallo Evolution API
    cfg_ok = {
        "whatsapp_modo": "aprobacion_manual",
        "whatsapp_numero_prueba": "+54 9 379 412-3456",
    }
    fake_sb = _FakeSupabase({
        "coe_alertas": [{
            "id": "a-1",
            "codigo_oficial": "2026-0032-NT",
            "nivel": "naranja",
            "fenomeno": "Tormentas",
            "version": 1,
            "whatsapp_estado": "aprobado_para_prueba",
        }],
        "coe_notificaciones_log": [],
    })
    with patch.dict(os.environ, {"COE_INTEGRATION_ENABLED": "true"}), \
         patch.object(coe_not, "supabase", fake_sb), \
         patch.object(coe_not, "enviar_whatsapp", return_value=True) as wa_ok:
        # Formato alternativo local que normaliza exactamente al número autorizado
        res_ok = coe_not.enviar_whatsapp_prueba_autorizada(
            alerta=fake_sb.store["coe_alertas"][0],
            config=cfg_ok,
            numero_destino="3794123456",
            admin_user_id="admin-1",
        )
        assert res_ok["ok"] is True
        assert res_ok["destino_enmascarado"] == "***3456"
        assert wa_ok.call_count == 1
        assert wa_ok.call_args.args[0] == "5493794123456"
        assert fake_sb.store["coe_notificaciones_log"][0]["canal"] == "whatsapp_prueba"
        assert fake_sb.store["coe_notificaciones_log"][0]["telefono_enmascarado"] == "***3456"

    with patch.dict(os.environ, {"COE_INTEGRATION_ENABLED": "true"}), \
         patch.object(coe_not, "supabase", fake_sb), \
         patch.object(coe_not, "enviar_whatsapp", return_value=False):
        res_fail = coe_not.enviar_whatsapp_prueba_autorizada(
            alerta=fake_sb.store["coe_alertas"][0],
            config=cfg_ok,
            numero_destino="5493794123456",
            admin_user_id="admin-1",
        )
        assert res_fail["ok"] is False
        assert fake_sb.store["coe_notificaciones_log"][-1]["estado_envio"] == "fallido"


def test_kill_switch_absoluto_bloquea_http_sync_import_push_y_whatsapp():
    from fastapi import HTTPException
    from schemas.coe import CoeAlertaImportPayload, CoeWhatsappPruebaDTO
    import routers.coe as coe_router
    import services.coe_extractor_service as coe_ext
    import services.coe_notifier_service as coe_not
    import services.coe_service as coe_srv

    fake_sb = _FakeSupabase({
        "coe_config": [{"id": "default", "activo": True, "whatsapp_modo": "aprobacion_manual", "whatsapp_numero_prueba": "5493794123456"}],
        "coe_alertas": [{"id": "alerta-uuid-0001", "codigo_oficial": "2026-0032-NT", "nivel": "roja", "fenomeno": "Tormentas", "version": 1, "whatsapp_estado": "aprobado_para_prueba"}],
        "coe_sync_logs": [],
        "coe_notificaciones_log": [],
    })
    admin_user = types.SimpleNamespace(id="admin-1", email="admin@srnc.ar")
    http_mock = MagicMock()
    push_mock = MagicMock()
    wa_mock = MagicMock()

    with patch.dict(os.environ, {"COE_INTEGRATION_ENABLED": "false"}), \
         patch.object(coe_srv, "supabase", fake_sb), \
         patch.object(coe_not, "supabase", fake_sb), \
         patch.object(coe_router, "supabase", fake_sb), \
         patch.object(coe_ext.requests, "get", http_mock), \
         patch.object(coe_not, "enviar_notificacion_push_inapp", push_mock), \
         patch.object(coe_not, "enviar_whatsapp", wa_mock):

        # 1. Consulta HTTP directa bloqueada antes de requests.get
        with pytest.raises(RuntimeError, match="Kill-switch"):
            coe_ext.consultar_fuente_coe()
        http_mock.assert_not_called()

        # 2. Sync e importación bloqueados incluso con forzar_admin=True
        res_sync = coe_srv.ejecutar_sincronizacion_coe(source="admin_manual", forzar_admin=True)
        assert res_sync["status"] == "blocked"
        res_imp = coe_srv.importar_alertas_payload(
            alertas=[CoeAlertaImportPayload(nivel="roja", fenomeno="Tormentas", departamentos_afectados=["Capital"])],
            forzar_admin=True,
        )
        assert res_imp["status"] == "blocked"

        # 3. Endpoints administrativos de sync y pruebas devuelven 403 sin ejecutar acciones
        with pytest.raises(HTTPException) as exc_sync:
            coe_router.admin_coe_sync_manual(payload=None, admin_user=admin_user)
        assert exc_sync.value.status_code == 403

        with pytest.raises(HTTPException) as exc_push:
            coe_router.admin_coe_test_push(dto=None, admin_user=admin_user)
        assert exc_push.value.status_code == 403

        with pytest.raises(HTTPException) as exc_wa:
            coe_router.admin_coe_test_whatsapp(
                dto=CoeWhatsappPruebaDTO(alerta_id="alerta-uuid-0001", numero_destino="5493794123456"),
                admin_user=admin_user,
            )
        assert exc_wa.value.status_code == 403

        # 4. Llamadas directas a funciones de notificación también bloqueadas
        assert coe_not.enviar_push_prueba_admin("admin-1")["blocked"] is True
        assert coe_not.enviar_whatsapp_prueba_autorizada(
            alerta=fake_sb.store["coe_alertas"][0],
            config=fake_sb.store["coe_config"][0],
            numero_destino="5493794123456",
            admin_user_id="admin-1",
        )["blocked"] is True

        http_mock.assert_not_called()
        push_mock.assert_not_called()
        wa_mock.assert_not_called()
        assert fake_sb.store["coe_sync_logs"] == []
        assert fake_sb.store["coe_notificaciones_log"] == []


def test_whatsapp_prueba_rechaza_numero_no_autorizado_y_sin_aprobacion_manual():
    from fastapi import HTTPException
    from schemas.coe import CoeWhatsappPruebaDTO
    import routers.coe as coe_router
    import services.coe_notifier_service as coe_not
    import services.coe_service as coe_srv

    admin_user = types.SimpleNamespace(id="admin-1", email="admin@srnc.ar")
    wa_mock = MagicMock(return_value=True)

    fake_sb = _FakeSupabase({
        "coe_config": [{
            "id": "default",
            "activo": True,
            "whatsapp_modo": "aprobacion_manual",
            "whatsapp_numero_prueba": "5493794111111",
        }],
        "coe_alertas": [
            {"id": "a-pendiente-01", "codigo_oficial": "2026-0100-NT", "nivel": "naranja", "fenomeno": "Tormentas", "version": 1, "whatsapp_estado": "pendiente"},
            {"id": "a-rechazada-02", "codigo_oficial": "2026-0101-NT", "nivel": "naranja", "fenomeno": "Tormentas", "version": 1, "whatsapp_estado": "rechazado"},
            {"id": "a-aprobada-03", "codigo_oficial": "2026-0102-NT", "nivel": "roja", "fenomeno": "Tormentas", "version": 1, "whatsapp_estado": "aprobado_para_prueba"},
        ],
        "coe_notificaciones_log": [],
    })

    with patch.dict(os.environ, {"COE_INTEGRATION_ENABLED": "true", "COE_WHATSAPP_TEST_NUMBER": ""}, clear=False), \
         patch.object(coe_srv, "supabase", fake_sb), \
         patch.object(coe_not, "supabase", fake_sb), \
         patch.object(coe_router, "supabase", fake_sb), \
         patch.object(coe_not, "enviar_whatsapp", wa_mock):

        # 1. Rechaza número distinto del autorizado incluso en alerta aprobada (403)
        with pytest.raises(HTTPException) as exc_num:
            coe_router.admin_coe_test_whatsapp(
                dto=CoeWhatsappPruebaDTO(alerta_id="a-aprobada-03", numero_destino="5493794999999"),
                admin_user=admin_user,
            )
        assert exc_num.value.status_code == 403

        # 2. Rechaza evadir aprobación manual en alerta pendiente (400)
        with pytest.raises(HTTPException) as exc_pend:
            coe_router.admin_coe_test_whatsapp(
                dto=CoeWhatsappPruebaDTO(alerta_id="a-pendiente-01", numero_destino="5493794111111"),
                admin_user=admin_user,
            )
        assert exc_pend.value.status_code == 400

        # 3. Rechaza alerta rechazada (400)
        with pytest.raises(HTTPException) as exc_rech:
            coe_router.admin_coe_test_whatsapp(
                dto=CoeWhatsappPruebaDTO(alerta_id="a-rechazada-02", numero_destino="5493794111111"),
                admin_user=admin_user,
            )
        assert exc_rech.value.status_code == 400

        # 4. Rechaza si whatsapp_modo='desactivado' (403)
        fake_sb.store["coe_config"][0]["whatsapp_modo"] = "desactivado"
        with pytest.raises(HTTPException) as exc_modo:
            coe_router.admin_coe_test_whatsapp(
                dto=CoeWhatsappPruebaDTO(alerta_id="a-aprobada-03", numero_destino="5493794111111"),
                admin_user=admin_user,
            )
        assert exc_modo.value.status_code == 403
        wa_mock.assert_not_called()

        # 5. Permite SOLO cuando whatsapp_modo='aprobacion_manual' + alerta aprobada + número exacto
        fake_sb.store["coe_config"][0]["whatsapp_modo"] = "aprobacion_manual"
        res_ok = coe_router.admin_coe_test_whatsapp(
            dto=CoeWhatsappPruebaDTO(alerta_id="a-aprobada-03", numero_destino="3794111111"),
            admin_user=admin_user,
        )
        assert res_ok["ok"] is True
        assert wa_mock.call_count == 1


def test_concurrencia_lock_sync_reserva_push_y_hash_sin_texto_oficial():
    from core.config import TZ_ARGENTINA
    import services.coe_extractor_service as coe_ext
    import services.coe_notifier_service as coe_not
    import services.coe_service as coe_srv

    # 1. texto_oficial NO altera el hash de notificación (evita falsas actualizaciones v2)
    h1 = coe_ext.calcular_hash_contenido(
        nivel="naranja",
        fenomeno="Tormentas",
        departamentos=["Capital", "San Cosme"],
        inicio_iso="2026-12-01T16:00:00-03:00",
        fin_iso="2026-12-01T19:00:00-03:00",
        texto_oficial=None,
    )
    h2 = coe_ext.calcular_hash_contenido(
        nivel="naranja",
        fenomeno="Tormentas",
        departamentos=["San Cosme", "Capital"],
        inicio_iso="2026-12-01T16:00:00-03:00",
        fin_iso="2026-12-01T19:00:00-03:00",
        texto_oficial="Texto oficial cargado posteriormente al recuperarse /a/CODIGO",
    )
    assert h1 == h2

    # 2. Lock anti-concurrencia en coe_sync_logs evita doble ejecución simultánea
    now_iso = datetime.now(TZ_ARGENTINA).isoformat()
    fake_sb_busy = _FakeSupabase({
        "coe_config": [{"id": "default", "activo": True}],
        "coe_sync_logs": [{"id": "run-1", "status": "running", "started_at": now_iso}],
        "coe_alertas": [],
    })
    fetch_mock = MagicMock()
    with patch.dict(os.environ, {"COE_INTEGRATION_ENABLED": "true"}), \
         patch.object(coe_srv, "supabase", fake_sb_busy), \
         patch.object(coe_srv, "consultar_fuente_coe", fetch_mock):
        res_skip = coe_srv.ejecutar_sincronizacion_coe(source="make")
        assert res_skip["status"] == "skipped"
        assert "concurrencia" in res_skip["reason"].lower()
        fetch_mock.assert_not_called()

    # 3. Reserva previa al envío Push: registra 'reservado' ANTES de llamar FCM y marca 'fallido' ante error permitiendo reintento
    estados_observados_al_enviar = []
    fake_sb_push = _FakeSupabase({
        "coe_alertas": [{"id": "a-1", "codigo_oficial": "2026-0500-NT", "nivel": "roja", "nivel_label": "Alerta Roja", "fenomeno": "Tormentas", "version": 1, "municipios_srnc_afectados": ["Capital"], "departamentos_afectados": ["Capital"]}],
        "coe_notificaciones_log": [],
        "profiles": [{"id": "socio-1", "municipio": "Capital", "estado": "APROBADO", "rol": "SOCIO"}],
    })

    def _fcm_ok(**_kw):
        # En el instante en que se llama a FCM, el registro YA debe existir en estado 'reservado'
        estados_observados_al_enviar.append(fake_sb_push.store["coe_notificaciones_log"][-1]["estado_envio"])

    cfg_push = {"activo": True, "solo_push_zona_srnc": True}
    with patch.dict(os.environ, {"COE_INTEGRATION_ENABLED": "true"}), \
         patch.object(coe_not, "supabase", fake_sb_push):
        # Intento 1: falla FCM -> pasa de 'reservado' a 'fallido'
        with patch.object(coe_not, "enviar_notificacion_push_inapp", side_effect=RuntimeError("FCM caído")):
            r_fail = coe_not.despachar_push_alerta(fake_sb_push.store["coe_alertas"][0], cfg_push)
            assert r_fail["fallidos"] == 1
            assert fake_sb_push.store["coe_notificaciones_log"][0]["estado_envio"] == "fallido"

        # Intento 2 (reintento controlado): como el anterior fue 'fallido', permite nueva reserva -> 'reservado' -> 'enviado'
        with patch.object(coe_not, "enviar_notificacion_push_inapp", side_effect=_fcm_ok):
            r_ok = coe_not.despachar_push_alerta(fake_sb_push.store["coe_alertas"][0], cfg_push)
            assert r_ok["enviados"] == 1
            assert estados_observados_al_enviar == ["reservado"]
            assert fake_sb_push.store["coe_notificaciones_log"][-1]["estado_envio"] == "enviado"

        # Intento 3 (duplicado): ahora que está 'enviado', omite sin volver a llamar FCM
        with patch.object(coe_not, "enviar_notificacion_push_inapp") as fcm_dup:
            r_dup = coe_not.despachar_push_alerta(fake_sb_push.store["coe_alertas"][0], cfg_push)
            assert r_dup["omitidos"] == 1
            fcm_dup.assert_not_called()


def test_revisar_whatsapp_mapea_acciones_a_estados_check_postgres():
    from fastapi import BackgroundTasks
    from schemas.coe import CoeWhatsappRevisionDTO
    import services.coe_service as coe_srv

    estados_check_pg = {"no_aplica", "pendiente", "aprobado_para_prueba", "prueba_enviada", "rechazado"}
    fake_sb = _FakeSupabase({
        "coe_alertas": [{
            "id": "alerta-uuid-check-1",
            "codigo_oficial": "2026-0095-AT",
            "whatsapp_estado": "pendiente",
            "whatsapp_preview": "texto original",
        }],
    })
    admin_user = types.SimpleNamespace(id="467290c0-3061-4bab-930b-791236a824f1", email="admin@srnc.ar")
    fake_req = types.SimpleNamespace(client=types.SimpleNamespace(host="127.0.0.1"), headers={})

    with patch.object(coe_srv, "supabase", fake_sb):
        res_ap = coe_srv.revisar_whatsapp_alerta_admin(
            alerta_id="alerta-uuid-check-1",
            dto=CoeWhatsappRevisionDTO(accion="aprobar_para_prueba", mensaje_personalizado="Texto revisado"),
            admin_user=admin_user,
            request=fake_req,
            background_tasks=BackgroundTasks(),
        )
        assert res_ap["alerta"]["whatsapp_estado"] == "aprobado_para_prueba"
        assert res_ap["alerta"]["whatsapp_estado"] in estados_check_pg
        assert res_ap["alerta"]["whatsapp_preview"] == "Texto revisado"

        res_rec = coe_srv.revisar_whatsapp_alerta_admin(
            alerta_id="alerta-uuid-check-1",
            dto=CoeWhatsappRevisionDTO(accion="rechazar"),
            admin_user=admin_user,
            request=fake_req,
            background_tasks=BackgroundTasks(),
        )
        assert res_rec["alerta"]["whatsapp_estado"] == "rechazado"
        assert res_rec["alerta"]["whatsapp_estado"] in estados_check_pg


def test_apscheduler_sin_jobs_coe_make_unico_disparador():
    import main

    job_ids = [j.id for j in main.scheduler.get_jobs()]
    assert not any("coe" in jid.lower() for jid in job_ids)
    assert len(job_ids) == 5


def test_alias_municipios_y_socios_restringidos_en_push_coe():
    """
    Verifica:
    1) Alias exactos de municipios SRNC ('Corrientes', 'Corrientes Capital', 'Santa Ana de los Guácaras')
       sin falsos positivos en otros municipios ('Goya', 'Corrientes Norte').
    2) Socios en estado RESTRINGIDO reciben alertas climáticas críticas COE junto con APROBADO,
       mientras SUSPENDIDO / PENDIENTE / RECHAZADO continúan excluidos.
    """
    from services.coe_extractor_service import normalizar_municipio_srnc_usuario
    import services.coe_notifier_service as coe_notif

    assert normalizar_municipio_srnc_usuario("Corrientes") == "capital"
    assert normalizar_municipio_srnc_usuario("Corrientes Capital") == "capital"
    assert normalizar_municipio_srnc_usuario("Ciudad de Corrientes") == "capital"
    assert normalizar_municipio_srnc_usuario("Santa Ana de los Guácaras") == "santa ana"
    assert normalizar_municipio_srnc_usuario("Goya") == "goya"
    assert normalizar_municipio_srnc_usuario("Corrientes Norte") == "corrientes norte"
    assert normalizar_municipio_srnc_usuario("") == ""

    fake_sb = _FakeSupabase({
        "profiles": [
            {"id": "u-aprobado-alias", "municipio": "Corrientes Capital", "rol": "SOCIO", "estado": "APROBADO"},
            {"id": "u-restringido", "municipio": "Santa Ana de los Guácaras", "rol": "SOCIO", "estado": "RESTRINGIDO"},
            {"id": "u-suspendido", "municipio": "Capital", "rol": "SOCIO", "estado": "SUSPENDIDO"},
            {"id": "u-pendiente", "municipio": "Capital", "rol": "SOCIO", "estado": "PENDIENTE"},
            {"id": "u-fuera-zona", "municipio": "Goya", "rol": "SOCIO", "estado": "APROBADO"},
        ],
        "coe_notificaciones_log": [],
    })
    alerta = {
        "id": "alerta-critica-1",
        "codigo_oficial": "2026-0999-CP",
        "version": 1,
        "nivel": "roja",
        "nivel_label": "Alerta Roja",
        "fenomeno": "Tormentas severas",
        "municipios_srnc_afectados": ["Capital", "Riachuelo", "Santa Ana"],
        "departamentos_afectados": ["Capital", "San Cosme"],
        "vigencia_texto": "Vigente hoy",
    }
    config = {"activo": True, "solo_push_zona_srnc": True}
    enviados_ids = []

    def _fake_push(usuario_id, **_kwargs):
        enviados_ids.append(usuario_id)

    with (
        patch.dict(os.environ, {"COE_INTEGRATION_ENABLED": "true"}),
        patch.object(coe_notif, "supabase", fake_sb),
        patch.object(coe_notif, "enviar_notificacion_push_inapp", side_effect=_fake_push),
    ):
        res = coe_notif.despachar_push_alerta(alerta, config)

    assert res["enviados"] == 2
    assert set(enviados_ids) == {"u-aprobado-alias", "u-restringido"}

