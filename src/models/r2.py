"""R2: réplica fuera de muestra en las regiones centro-sur (docs/analysis_plan.md §9, registrada el 07-12-2026).

Confirmatorias (familia Holm de 2), en las 4 regiones juntas (O'Higgins, Maule, Ñuble y Biobío; sin el Gran Santiago):
  H1.1 con la especificación de P1 (src.models.estimar_p1.prueba, t ∈ {2018, 2019, 2020}; p de permutación).
  H2.1 con la especificación de P2 (src.models.estimar_p2.h21).
Secundarias sin corrección: H1.1 y H2.1 por región, H1.1 exploratoria con t = 2021 y H2.2.
Antes de estimar se informa la potencia: barrios, barrio-años y ventas por región.
D1 de P3 (DV1) no se estima aquí: ver la nota del resultado.

Salida: data/staging/_reportes/r2_resultados.json   (no usa el prefijo resultados_ para no confundirse con P1–P3)
Uso: scripts/correr.sh --mem 5G src.models.r2
"""

from __future__ import annotations

import json

import polars as pl

from src.etl.common import GRAN_SANTIAGO, NOMBRE_ZONA, REPORTES, ZONAS
from src.models.estimar_p1 import panel, prueba
from src.models.estimar_p2 import h21, h22, ventas_base

REGIONES = {z: c for z, c in ZONAS.items() if z != "gran_santiago"}
TODAS = [c for cs in REGIONES.values() for c in cs]


def holm(p: dict[str, float], alfa: float = 0.05) -> dict[str, dict]:
    """Holm-Bonferroni: ordena de menor a mayor y compara p_(i) con α/(m − i + 1); se detiene en el primer no rechazo."""
    orden = sorted(p, key=lambda k: p[k])
    m, out, sigue = len(orden), {}, True
    for i, k in enumerate(orden):
        umbral = alfa / (m - i)
        rechaza = sigue and p[k] <= umbral
        sigue = rechaza
        out[k] = {"p": p[k], "umbral_holm": round(umbral, 4), "rechaza_H0": rechaza}
    return out


def _p1(d: pl.DataFrame) -> dict:
    # Orden fijo antes de permutar: si no, el p de permutación varía en la tercera cifra entre corridas.
    d = d.sort("cod_comuna", "barrio_id", "t")
    return prueba(d) if d["barrio_id"].n_unique() >= 4 else {"nota": "menos de 4 barrios: sin estimación", "barrios": d["barrio_id"].n_unique()}


def _p2(v: pl.DataFrame) -> dict:
    try:
        return h21(v)
    except Exception as e:  # pocas ventas AM o efectos fijos sin variación
        return {"nota": f"sin estimación ({type(e).__name__})", "ventas": v.height}


def main() -> None:
    d = panel()
    assert not d.filter(pl.col("cod_comuna").is_in(GRAN_SANTIAGO)).is_empty(), "panel vacío: falta correr el pipeline"
    d = d.filter(pl.col("cod_comuna").is_in(TODAS))
    v = ventas_base().filter(pl.col("cod_comuna").is_in(TODAS))
    potencia = {
        NOMBRE_ZONA[z]: {
            "barrios": d.filter(pl.col("cod_comuna").is_in(c))["barrio_id"].n_unique(),
            "barrio_anios_t_2018_2020": d.filter(pl.col("cod_comuna").is_in(c) & (pl.col("t") <= 2020)).height,
            "ventas_p2": v.filter(pl.col("cod_comuna").is_in(c)).height,
        }
        for z, c in REGIONES.items()
    }
    print(json.dumps({"potencia": potencia}, indent=2, ensure_ascii=False))
    conf = {"H1_1": _p1(d.filter(pl.col("t") <= 2020)), "H2_1": _p2(v)}
    # P1: p de permutación (inferencia principal); P2: especificación registrada (2018–2025)
    pv = {"H1_1": conf["H1_1"].get("p_permutacion"), "H2_1": conf["H2_1"].get("registrada_2018_2025", {}).get("p_valor")}
    res = {
        "registro": "docs/analysis_plan.md §9, R2 (07-12-2026)",
        "potencia_antes_de_estimar": potencia,
        "confirmatorias_4_regiones": conf,
        "holm": holm({k: x for k, x in pv.items() if x is not None}),
        "secundarias": {
            "H1_1_por_region": {NOMBRE_ZONA[z]: _p1(d.filter(pl.col("cod_comuna").is_in(c) & (pl.col("t") <= 2020))) for z, c in REGIONES.items()},
            "H2_1_por_region": {NOMBRE_ZONA[z]: _p2(v.filter(pl.col("cod_comuna").is_in(c))) for z, c in REGIONES.items()},
            "H1_1_exploratoria_t_2021": _p1(d.filter(pl.col("t") == 2021)),
            "H2_2": h22(v),
            "D1_P3": "No estimada: el panel de D1 (DV1) de las regiones no se construyó en esta fase (memoria del equipo); queda pendiente.",
        },
    }
    (REPORTES / "r2_resultados.json").write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    print(json.dumps(res, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
