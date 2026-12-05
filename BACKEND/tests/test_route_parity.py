"""
Test de paridad de rutas y contrato HTTP de BACKEND/main.py.

Garantiza que durante la modularización en core/, services/, schemas/ y routers/:
  1. Todas las 111 rutas originales (path + método HTTP) siguen registradas exactamente igual.
  2. No aparecen imports circulares al cargar `main`.
  3. Se preservan los re-exports críticos (`app`, `supabase`, `enviar_whatsapp`).

Puede ejecutarse incluso sin conexión real a Supabase usando variables dummy o mocks.
"""
import os
import sys
import ast
import re
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Snapshot exacto de los 111 endpoints del monolito original (BACKEND/main.py)
EXPECTED_ROUTES = sorted([
    ("GET", "/api/check-email"),
    ("POST", "/api/register"),
    ("POST", "/api/register/comercio"),
    ("POST", "/api/login"),
    ("POST", "/api/refresh"),
    ("GET", "/api/verificar-email"),
    ("POST", "/api/reenviar-verificacion"),
    ("GET", "/api/municipios"),
    ("GET", "/api/comercios"),
    ("POST", "/api/qr/generar"),
    ("POST", "/api/qr/validar"),
    ("POST", "/api/chat/upload-image"),
    ("POST", "/api/chat"),
    ("POST", "/api/chatbot/soporte"),
    ("GET", "/api/valida-socio/{socio_id}"),
    ("POST", "/api/change-password"),
    ("GET", "/api/admin/administradores"),
    ("POST", "/api/admin/administradores"),
    ("POST", "/api/admin/administradores/promover"),
    ("PUT", "/api/admin/administradores/{user_id}/role"),
    ("DELETE", "/api/admin/administradores/{user_id}"),
    ("GET", "/api/admin/users/pending"),
    ("POST", "/api/admin/users/{user_id}/approve"),
    ("POST", "/api/admin/users/{user_id}/reject"),
    ("GET", "/api/admin/users"),
    ("PUT", "/api/admin/users/{user_id}/status"),
    ("PUT", "/api/v1/admin/users/{user_id}/gracia"),
    ("PUT", "/api/admin/users/{user_id}"),
    ("DELETE", "/api/admin/users/{user_id}"),
    ("POST", "/api/admin/users/{user_id}/reset-password"),
    ("GET", "/api/admin/metrics/overview"),
    ("POST", "/api/admin/comercios"),
    ("POST", "/api/admin/profesionales"),
    ("GET", "/api/profesionales"),
    ("GET", "/api/ofertas/publicas"),
    ("GET", "/api/ofertas/publicas/{oferta_id}"),
    ("PUT", "/api/perfil"),
    ("POST", "/api/perfil/cambiar-password"),
    ("GET", "/api/mis-dependientes"),
    ("POST", "/api/agregar-dependiente"),
    ("PUT", "/api/dependientes/{dependiente_id}"),
    ("DELETE", "/api/dependientes/{dependiente_id}"),
    ("POST", "/api/perfil/foto"),
    ("POST", "/api/ofertas/foto"),
    ("POST", "/api/notificar-olvido-password"),
    ("GET", "/api/admin/notificaciones-soporte"),
    ("PUT", "/api/admin/notificaciones-soporte/{notif_id}/resolver"),
    ("PUT", "/api/admin/notificaciones-soporte/{notif_id}/archivar"),
    ("DELETE", "/api/admin/notificaciones-soporte/{notif_id}"),
    ("POST", "/api/cron/limpiar-notificaciones"),
    ("POST", "/api/admin/notificaciones-soporte/{notif_id}/reset-password"),
    ("PUT", "/api/admin/notificaciones-soporte/{notif_id}/nota"),
    ("GET", "/api/admin/auditoria"),
    ("GET", "/api/admin/auditoria/stats"),
    ("DELETE", "/api/admin/auditoria/purge"),
    ("GET", "/api/eventos"),
    ("GET", "/api/eventos/{slug}"),
    ("POST", "/api/admin/eventos"),
    ("DELETE", "/api/admin/eventos/{evento_id}"),
    ("PUT", "/api/admin/eventos/{evento_id}"),
    ("POST", "/api/v1/importar-evento"),
    ("GET", "/api/admin/eventos-sociales"),
    ("PUT", "/api/admin/eventos-sociales/{evento_id}/status"),
    ("PUT", "/api/admin/eventos-sociales/{evento_id}"),
    ("DELETE", "/api/admin/eventos-sociales/{evento_id}"),
    ("GET", "/api/notificaciones"),
    ("PUT", "/api/notificaciones/marcar-leidas"),
    ("PUT", "/api/notificaciones/{notif_id}/leer"),
    ("DELETE", "/api/notificaciones/{notif_id}"),
    ("PUT", "/api/preferencias/sonido"),
    ("POST", "/api/admin/push-segmentado"),
    ("POST", "/api/notificaciones/test"),
    ("GET", "/api/v1/perfil/estado-financiero"),
    ("POST", "/api/cron/detectar-mora"),
    ("POST", "/api/admin/test-whatsapp"),
    ("GET", "/api/admin/users/{user_id}/activity"),
    ("GET", "/api/admin/reports/socios/excel"),
    ("GET", "/api/admin/reports/contabilidad/csv"),
    ("GET", "/api/admin/reports/socios/pdf"),
    ("POST", "/api/whatsapp/webhook"),
    ("GET", "/api/mis-pagos"),
    ("POST", "/api/pagos/subir-comprobante"),
    ("GET", "/api/admin/pagos/pendientes"),
    ("POST", "/api/admin/pagos/aprobar"),
    ("POST", "/api/admin/pagos/rechazar"),
    ("GET", "/api/cuotas/valores"),
    ("PUT", "/api/admin/cuotas/valores"),
    ("GET", "/api/cuota/calcular"),
    ("GET", "/api/mi-negocio/empleados"),
    ("POST", "/api/mi-negocio/empleados"),
    ("PATCH", "/api/mi-negocio/empleados/{empleado_id}/estado"),
    ("DELETE", "/api/mi-negocio/empleados/{empleado_id}"),
    ("POST", "/api/admin/empleados/vincular"),
    ("DELETE", "/api/admin/empleados/{empleado_id}/desvincular"),
    ("GET", "/api/v1/cron/verificar-bloqueos"),
    ("GET", "/api/v1/cron/notificar-mora"),
    ("GET", "/api/v1/cron/recordatorios-pago"),
    ("GET", "/api/admin/recordatorios"),
    ("GET", "/api/admin/recordatorios/metricas"),
    ("POST", "/api/admin/recordatorios/reenviar/{user_id}"),
    ("POST", "/api/push-tokens"),
    ("POST", "/api/push/register-token"),
    ("DELETE", "/api/push-tokens"),
    ("GET", "/api/ofertas"),
    ("POST", "/api/ofertas"),
    ("PATCH", "/api/ofertas/{oferta_id}"),
    ("PUT", "/api/ofertas/{oferta_id}"),
    ("DELETE", "/api/ofertas/{oferta_id}"),
    # Nota: POST /api/ofertas/foto estaba duplicado en el monolito (L4234 activo vs L8395 muerto); se conserva el handler activo.
    ("POST", "/api/ofertas/{oferta_id}/analytics"),
    ("GET", "/api/ofertas/analytics/mis-metricas"),
    ("POST", "/api/ofertas/{oferta_id}/favoritos"),
    ("GET", "/api/ofertas/favoritos/lista"),
    # Módulo Instituciones (14 rutas)
    ("GET", "/api/instituciones"),
    ("POST", "/api/register/institucion"),
    ("GET", "/api/mi-institucion"),
    ("PUT", "/api/mi-institucion"),
    ("GET", "/api/mi-institucion/empleados"),
    ("POST", "/api/mi-institucion/empleados/alta"),
    ("POST", "/api/mi-institucion/empleados/vincular"),
    ("PATCH", "/api/mi-institucion/empleados/{empleado_id}/estado"),
    ("DELETE", "/api/mi-institucion/empleados/{empleado_id}"),
    ("POST", "/api/admin/instituciones"),
    ("GET", "/api/admin/instituciones"),
    ("PUT", "/api/admin/instituciones/{institucion_id}"),
    ("POST", "/api/admin/instituciones/empleados/vincular"),
    ("DELETE", "/api/admin/instituciones/empleados/{empleado_id}/desvincular"),
    # Módulo Inscripción inicial ($5.000 pago único)
    ("GET", "/api/inscripcion/info"),
    ("POST", "/api/inscripcion/comprobante"),
    # Módulo Instituciones Etapa 2 — Perfil 5 pestañas, Contenidos, Media y Moderación (14 rutas)
    ("GET", "/api/mi-institucion/perfil"),
    ("PUT", "/api/mi-institucion/informacion"),
    ("PUT", "/api/mi-institucion/contacto"),
    ("POST", "/api/mi-institucion/media"),
    ("DELETE", "/api/mi-institucion/media"),
    ("GET", "/api/mi-institucion/publicaciones"),
    ("POST", "/api/mi-institucion/publicaciones"),
    ("PUT", "/api/mi-institucion/publicaciones/{pub_id}"),
    ("DELETE", "/api/mi-institucion/publicaciones/{pub_id}"),
    ("GET", "/api/instituciones/publicaciones"),
    ("GET", "/api/instituciones/publicaciones/{pub_id}"),
    ("GET", "/api/instituciones/{institucion_id}/perfil"),
    ("GET", "/api/instituciones/{institucion_id}/publicaciones"),
    ("GET", "/api/admin/instituciones/publicaciones"),
    ("PATCH", "/api/admin/instituciones/publicaciones/{pub_id}/moderacion"),
    ("DELETE", "/api/admin/instituciones/publicaciones/{pub_id}"),
    # Módulo independiente COE Corrientes
    ("GET", "/api/coe/estado"),
    ("GET", "/api/coe/alertas"),
    ("GET", "/api/coe/alertas/{codigo_oficial}"),
    ("POST", "/api/v1/coe/sync"),
    ("POST", "/api/v1/coe/alertas/importar"),
    ("GET", "/api/admin/coe/resumen"),
    ("PUT", "/api/admin/coe/config"),
    ("POST", "/api/admin/coe/sync"),
    ("PATCH", "/api/admin/coe/alertas/{alerta_id}/estado"),
    ("POST", "/api/admin/coe/alertas/{alerta_id}/whatsapp/revision"),
    ("POST", "/api/admin/coe/test-whatsapp"),
    ("POST", "/api/admin/coe/test-push"),
])


def _collect_routes_from_ast():
    """
    Recolecta rutas declaradas con @app.<method> o @router.<method> en main.py y routers/*.py.
    Funciona incluso en entornos sin dependencias externas (supabase, firebase_admin).
    """
    found = []
    files = [BACKEND_DIR / "main.py"]
    routers_dir = BACKEND_DIR / "routers"
    if routers_dir.exists():
        files.extend(sorted(routers_dir.glob("*.py")))

    for path in files:
        if path.name == "__init__.py":
            continue
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        prefix = ""
        # Detectar APIRouter(prefix="...") si existiera
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "APIRouter":
                for kw in node.keywords:
                    if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        prefix = kw.value.value.rstrip("/")

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in node.decorator_list:
                    if (
                        isinstance(dec, ast.Call)
                        and isinstance(dec.func, ast.Attribute)
                        and isinstance(dec.func.value, ast.Name)
                        and dec.func.value.id in ("app", "router")
                        and dec.func.attr in ("get", "post", "put", "patch", "delete")
                        and dec.args
                        and isinstance(dec.args[0], ast.Constant)
                        and isinstance(dec.args[0].value, str)
                    ):
                        route_path = prefix + dec.args[0].value
                        found.append((dec.func.attr.upper(), route_path))
    return sorted(found)


def test_all_python_modules_compile():
    """Todos los módulos de BACKEND/ (main, core, services, schemas, routers) deben compilar sin errores de sintaxis."""
    targets = [BACKEND_DIR / "main.py"]
    for sub in ("core", "services", "schemas", "routers"):
        d = BACKEND_DIR / sub
        if d.exists():
            targets.extend(sorted(d.glob("*.py")))

    for f in targets:
        source = f.read_text(encoding="utf-8")
        ast.parse(source, filename=str(f))


def test_route_parity_static_ast():
    """Paridad exacta de los 111 endpoints en main.py + routers/*.py."""
    actual = _collect_routes_from_ast()
    assert actual == EXPECTED_ROUTES, (
        f"Desviación en rutas!\n"
        f"Faltantes: {sorted(set(EXPECTED_ROUTES) - set(actual))}\n"
        f"Extras: {sorted(set(actual) - set(EXPECTED_ROUTES))}\n"
        f"Total esperado={len(EXPECTED_ROUTES)}, actual={len(actual)}"
    )


def test_runtime_route_parity_if_deps_installed():
    """Si FastAPI y Supabase están instalados en el entorno, valida la carga real de `main.app`."""
    try:
        import fastapi  # noqa: F401
        from supabase import create_client  # noqa: F401
        import slowapi  # noqa: F401
    except ImportError:
        return  # Entorno sin dependencias de runtime instaladas; cubierto por AST parity

    os.environ.setdefault("SUPABASE_URL", "https://dummy.supabase.co")
    os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.dummy")
    os.environ.setdefault("SUPABASE_ANON_KEY", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiJ9.dummy")

    import main
    assert hasattr(main, "app")
    assert hasattr(main, "supabase")
    assert hasattr(main, "enviar_whatsapp")

    runtime_routes = set()
    for route in main.app.routes:
        if hasattr(route, "methods") and hasattr(route, "path") and route.path.startswith("/api"):
            for m in route.methods:
                if m in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                    runtime_routes.add((m, route.path))

    expected_set = set(EXPECTED_ROUTES)
    assert runtime_routes == expected_set, (
        f"Desviación en runtime!\n"
        f"Faltantes: {sorted(expected_set - runtime_routes)}\n"
        f"Extras: {sorted(runtime_routes - expected_set)}"
    )
