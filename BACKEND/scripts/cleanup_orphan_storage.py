"""
Script de mantenimiento seguro para auditar y limpiar archivos huérfanos en Supabase Storage.

Reglas de seguridad:
  1. Por defecto corre en modo --dry-run (NO borra nada, solo informa).
  2. Solo considera candidatos a borrar si:
     - NO están referenciados en ninguna tabla pública de la base de datos.
     - Tienen más de --min-age-hours horas de antigüedad (default: 24h) para no interferir con subidas en curso.
  3. Usa la API oficial de Supabase Storage (`storage.from_(bucket).remove(...)`), nunca DELETE SQL directo.

Uso:
  python scripts/cleanup_orphan_storage.py                 # Simulación (dry-run)
  python scripts/cleanup_orphan_storage.py --execute       # Elimina huérfanas > 24h
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Set, Tuple

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from core.database import supabase  # noqa: E402

BUCKETS_A_AUDITAR = (
    "imagenes-eventos",
    "business-logos",
    "constancias-estudiantes",
    "perfiles",
    "chat-images",
    "instituciones-media",
    "comprobantes-pagos",
    "comprobantes",
)

# (tabla, columnas escalares, columnas jsonb array)
TABLAS_REFERENCIAS: Tuple[Tuple[str, Tuple[str, ...], Tuple[str, ...]], ...] = (
    ("comercios", ("logo_url",), ()),
    ("comercio_solicitudes", ("logo_url",), ()),
    ("profiles", ("foto_url", "constancia_estudiante_url", "comprobante_inscripcion_url"), ()),
    ("instituciones", ("logo_url", "imagen_portada_url"), ()),
    ("promociones", ("imagen_url",), ("imagenes_secundarias",)),
    ("eventos_sociales", ("imagen_url",), ()),
    ("institucion_publicaciones", (), ("imagenes",)),
    ("municipios", ("imagen_principal",), ()),
    ("pagos_cuotas", ("comprobante_url",), ()),
    ("suscripciones", ("comprobante_url",), ()),
    ("coe_alertas", ("pieza_grafica_url", "pieza_svg_url"), ()),
)


def recolectar_urls_referenciadas() -> Set[str]:
    urls: Set[str] = set()
    for tabla, scalar_cols, array_cols in TABLAS_REFERENCIAS:
        cols = ",".join(scalar_cols + array_cols)
        offset = 0
        page_size = 1000
        try:
            while True:
                res = supabase.table(tabla).select(cols).range(offset, offset + page_size - 1).execute()
                rows = res.data or []
                for row in rows:
                    for col in scalar_cols:
                        val = row.get(col)
                        if isinstance(val, str) and val.strip():
                            urls.add(val.strip())
                    for col in array_cols:
                        arr = row.get(col)
                        if isinstance(arr, list):
                            for item in arr:
                                if isinstance(item, str) and item.strip():
                                    urls.add(item.strip())
                if len(rows) < page_size:
                    break
                offset += page_size
        except Exception as err:
            print(f"[WARN] No se pudo leer {tabla}: {err}")
    return urls


def listar_objetos_bucket(bucket: str, prefix: str = "") -> List[Dict]:
    objetos: List[Dict] = []
    offset = 0
    page_size = 100
    while True:
        try:
            items = supabase.storage.from_(bucket).list(
                path=prefix,
                options={"limit": page_size, "offset": offset},
            )
        except Exception:
            break
        if not items:
            break
        for item in items:
            name = item.get("name")
            if not name or name == ".emptyFolderPlaceholder":
                continue
            full_path = f"{prefix}/{name}" if prefix else name
            if item.get("id") is None:
                # Subcarpeta: recorrer recursivamente
                objetos.extend(listar_objetos_bucket(bucket, full_path))
            else:
                objetos.append(
                    {
                        "path": full_path,
                        "size": int((item.get("metadata") or {}).get("size") or 0),
                        "created_at": item.get("created_at") or "",
                    }
                )
        if len(items) < page_size:
            break
        offset += page_size
    return objetos


def _parse_iso(ts: str) -> datetime:
    if not ts:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        return datetime.now(timezone.utc)


def main():
    parser = argparse.ArgumentParser(description="Audita y limpia archivos huérfanos de Supabase Storage.")
    parser.add_argument("--execute", action="store_true", help="Ejecuta la eliminación real (sin este flag es dry-run).")
    parser.add_argument("--min-age-hours", type=int, default=24, help="Antigüedad mínima en horas (default: 24).")
    args = parser.parse_args()

    cutoff = datetime.now(timezone.utc) - timedelta(hours=args.min_age_hours)
    urls_ref = recolectar_urls_referenciadas()
    print(f"URLs referenciadas encontradas en DB: {len(urls_ref)}")
    print(f"Modo: {'EJECUCIÓN REAL' if args.execute else 'DRY-RUN (simulación)'} | Antigüedad mínima: {args.min_age_hours}h\n")

    total_orphans = 0
    total_bytes = 0

    for bucket in BUCKETS_A_AUDITAR:
        objetos = listar_objetos_bucket(bucket)
        if not objetos:
            continue
        orphans = []
        for obj in objetos:
            path = obj["path"]
            is_referenced = any(path in u for u in urls_ref)
            if is_referenced:
                continue
            if _parse_iso(obj["created_at"]) >= cutoff:
                continue
            orphans.append(obj)

        bucket_bytes = sum(o["size"] for o in orphans)
        total_orphans += len(orphans)
        total_bytes += bucket_bytes
        print(f"- {bucket:25s}: {len(orphans):3d} huérfanos ({bucket_bytes / 1048576:.2f} MB) de {len(objetos)} totales")

        if args.execute and orphans:
            paths = [o["path"] for o in orphans]
            for i in range(0, len(paths), 50):
                batch = paths[i : i + 50]
                supabase.storage.from_(bucket).remove(batch)

    print(f"\nTotal {'eliminado' if args.execute else 'recuperable'}: {total_orphans} archivos ({total_bytes / 1048576:.2f} MB)")


if __name__ == "__main__":
    main()
