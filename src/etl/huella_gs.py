"""Huella de las filas del Gran Santiago en staging, marts y resultados, para comprobar que no cambian (Fase 10).

Por cada Parquet con columna cod_comuna: filas del Gran Santiago, columnas en orden alfabético (sin las columnas nuevas
que agregue la Fase 10, como «zona»), hash por fila y suma de hashes (no depende del orden de las filas).
Los JSON de resultados (data/marts/*.json, docs/resultados/…) se comparan por su hash de contenido.

Uso:
  scripts/correr.sh --mem 4G src.etl.huella_gs guardar   → privado/huella_gs.json
  scripts/correr.sh --mem 4G src.etl.huella_gs comparar  → lista las tablas que cambiaron
"""

from __future__ import annotations

import hashlib
import json
import sys

import polars as pl

from .common import GRAN_SANTIAGO, MARTS, REPORTES, ROOT, STAGING

SALIDA = ROOT / "privado" / "huella_gs.json"  # (07-12-2026: la primera versión, sin redondeo, quedó en huella_gs_v0.json)
NUEVAS = {"zona"}  # columnas agregadas por la Fase 10, que no existían antes


def _parquets() -> list:
    return sorted([*STAGING.glob("*.parquet"), *(STAGING / "catastro").glob("*.parquet"), *MARTS.glob("*.parquet")])


def huella_tabla(ruta) -> dict | None:
    lf = pl.scan_parquet(ruta)
    cols = sorted(c for c in lf.collect_schema().names() if c not in NUEVAS)
    if "cod_comuna" not in cols:
        return None
    d = lf.filter(pl.col("cod_comuna").is_in(GRAN_SANTIAGO)).select(cols).collect()
    # Decimales redondeados a 6 cifras: el orden de las filas mueve los flotantes en ~1e-15 (sumas en otro orden),
    # lo que no es un cambio de resultado.
    d = d.with_columns([pl.col(c).round(6) for c, t in d.schema.items() if t in (pl.Float32, pl.Float64)])
    return {"filas": d.height, "hash": int(d.hash_rows(seed=7).cast(pl.UInt64).sum() % (1 << 61)) if d.height else 0}


def huella_json() -> dict:
    out = {}
    for p in sorted([*MARTS.glob("*.json"), *REPORTES.glob("resultados_*.json")]):
        out[str(p.relative_to(ROOT))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def calcular() -> dict:
    tablas = {}
    for p in _parquets():
        h = huella_tabla(p)
        if h is not None:
            tablas[str(p.relative_to(ROOT))] = h
            print(f"  {p.name}: {h['filas']:,} filas del Gran Santiago")
    return {"tablas": tablas, "json": huella_json()}


def main(argv: list[str]) -> None:
    modo = argv[0] if argv else "comparar"
    if len(argv) > 1:  # archivo alternativo: guardar/comparar contra privado/<nombre>.json
        globals()["SALIDA"] = ROOT / "privado" / f"{argv[1]}.json"
    if modo == "guardar":
        SALIDA.parent.mkdir(parents=True, exist_ok=True)
        SALIDA.write_text(json.dumps(calcular(), indent=1))
        print(f"[huella_gs] guardada en {SALIDA}")
        return
    antes, ahora = json.loads(SALIDA.read_text()), calcular()
    cambios = [k for k, v in antes["tablas"].items() if ahora["tablas"].get(k) != v]
    cambios += [k for k, v in antes["json"].items() if ahora["json"].get(k) != v]
    print("[huella_gs] Gran Santiago sin cambios" if not cambios else "[huella_gs] CAMBIARON:\n  " + "\n  ".join(cambios))
    sys.exit(1 if cambios else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
