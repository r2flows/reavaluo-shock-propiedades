"""Inferencias (proxies) para datos que no tienen fuente directa, cada una con su validación reproducible.

Regla (docs/fuentes_y_proxies.md): una inferencia entra a la ficha solo si su validación muestra poder predictivo.

1. potencial_construccion (VALIDADA): casa sin copropiedad cuyo coeficiente construido (m² construidos ÷ m² de
   terreno) es menor que la mitad de la mediana de su manzana (≥ 5 casas). Validación 2022-1S → 2026-2S: el rol se
   dio de baja (fusión, demolición, loteo) o amplió su superficie ≥ 10% mucho más que las casas en la mediana o sobre ella.
2. herencia_por_rebaja_am (NO VALIDADA, no se muestra): perder la rebaja del adulto mayor entre 2021-2S y 2022-1S
   no anticipa más transferencias en el F2890 (7,6% vs. 8,2% de quienes la mantienen); además, desde 2022 casi no hay
   transferencias sin monto. El reavalúo 2022 (tope de avalúo del beneficio) confunde la señal.
3. metro (INFORMATIVA): distancia del microbarrio a la estación más cercana (OpenStreetMap). Dentro de cada comuna no
   explica el precio por m² (elasticidad −0,003, e.e. 0,008, 1.973 microbarrios): se muestra como dato, no entra al valor.

Salidas:
  data/marts/potencial_construccion_2026_2.parquet   (rol_id, cod_comuna, coef, coef_manzana, n_manzana) solo marcados
  data/staging/_reportes/proxies.json                validaciones
Uso: scripts/correr.sh --mem 4G src.producto.proxies
"""

from __future__ import annotations

import datetime as dt
import json

import numpy as np
import polars as pl

from src.etl.common import MARTS, REPORTES, STAGING, Reporte

UMBRAL = 0.5
MIN_CASAS = 5


def coeficientes(comp: pl.DataFrame) -> pl.DataFrame:
    """Casas sin copropiedad: coeficiente construido y mediana de su manzana (manzanas con ≥ 5 casas)."""
    c = comp.filter(
        (pl.col("destino") == "H") & ~pl.col("copropiedad") & (pl.col("sup_terreno_m2") > 0) & (pl.col("sup_construida_total") > 0)
    ).with_columns((pl.col("sup_construida_total") / pl.col("sup_terreno_m2")).alias("coef"))
    return c.with_columns(
        pl.col("coef").median().over("cod_comuna", "manzana").alias("coef_manzana"),
        pl.len().over("cod_comuna", "manzana").alias("n_manzana"),
    ).filter(pl.col("n_manzana") >= MIN_CASAS)


def marcar(c: pl.DataFrame) -> pl.DataFrame:
    return c.filter(pl.col("coef") < UMBRAL * pl.col("coef_manzana"))


def validar_potencial() -> dict:
    cols = ["rol_id", "cod_comuna", "manzana", "destino", "copropiedad", "sup_terreno_m2", "sup_construida_total"]
    c = coeficientes(pl.read_parquet(STAGING / "avaluo_componentes_2022_1.parquet", columns=cols))
    s26 = pl.read_parquet(STAGING / "avaluo_componentes_2026_2.parquet", columns=["rol_id", "sup_construida_total"]).rename({"sup_construida_total": "s26"})
    c = c.join(s26, on="rol_id", how="left").with_columns(
        pl.col("s26").is_null().alias("baja"),
        ((pl.col("s26") >= 1.1 * pl.col("sup_construida_total")) & (pl.col("s26") - pl.col("sup_construida_total") >= 10)).fill_null(False).alias("amplia"),
    ).with_columns((pl.col("baja") | pl.col("amplia")).alias("cambia"), (pl.col("coef") < UMBRAL * pl.col("coef_manzana")).alias("marcada"))
    g = {("marcadas" if k else "resto"): {"casas": n, "baja": round(b, 4), "amplia": round(a, 4), "cambia": round(x, 4)}
         for k, n, b, a, x in c.group_by("marcada").agg(pl.len(), pl.col("baja").mean(), pl.col("amplia").mean(), pl.col("cambia").mean()).iter_rows()}
    g["veces_resto_cambia"] = round(g["marcadas"]["cambia"] / g["resto"]["cambia"], 1)
    return g


def validar_metro() -> dict:
    v = pl.read_parquet(MARTS / "fct_venta.parquet", columns=["microbarrio_id", "cod_comuna", "anio", "uf_m2", "outlier_precio", "primera_venta_obra_nueva", "copropiedad"])
    v = v.filter((pl.col("anio") >= 2023) & ~pl.col("outlier_precio") & ~pl.col("primera_venta_obra_nueva") & pl.col("uf_m2").is_not_null())
    g = v.group_by("microbarrio_id", "cod_comuna").agg(pl.col("uf_m2").median().log().alias("lp"), pl.len().alias("n"), pl.col("copropiedad").mean().alias("cop")).filter(pl.col("n") >= 20)
    d = g.join(pl.read_parquet(STAGING / "microbarrio_hitos.parquet").select("microbarrio_id", "metro_m"), on="microbarrio_id").filter(pl.col("metro_m") > 0)
    d = d.with_columns(pl.col("metro_m").log().alias("lm"))
    d = d.with_columns([(pl.col(k) - pl.col(k).mean().over("cod_comuna")).alias(f"{k}_d") for k in ("lp", "lm", "cop")])
    X, y = np.c_[d["lm_d"].to_numpy(), d["cop_d"].to_numpy()], d["lp_d"].to_numpy()
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    se = np.sqrt(np.diag(np.linalg.inv(X.T @ X)) * (y - X @ b).var())
    return {"microbarrios": d.height, "elasticidad_uf_m2_distancia_metro": round(float(b[0]), 4), "se": round(float(se[0]), 4)}


def validar_rebaja_am() -> dict:
    def reb(s: str) -> pl.DataFrame:
        return pl.read_parquet(STAGING / f"contribucion_{s}.parquet", columns=["rol_id", "rebaja_obs", "destino"]).rename({"rebaja_obs": f"r{s}"})

    a = reb("2021_2").join(reb("2022_1").drop("destino"), on="rol_id").filter(pl.col("r2021_2").is_in(["100%", "50%"]) & (pl.col("destino") == "H"))
    f = pl.scan_parquet(STAGING / "f2890.parquet").filter(pl.col("fecha_escritura").is_between(dt.date(2022, 7, 1), dt.date(2026, 11, 28))).select("rol_id").unique().collect()
    a = a.join(f.with_columns(pl.lit(True).alias("t")), on="rol_id", how="left").with_columns(pl.col("t").fill_null(False))
    g = a.with_columns(pl.when(pl.col("r2022_1").is_in(["100%", "50%"])).then(pl.lit("mantiene")).when(pl.col("r2022_1") == "ninguna").then(pl.lit("pierde")).otherwise(pl.lit("otro")).alias("g"))
    return {k: {"roles": n, "transferencia_2022_2026": round(t, 4)} for k, n, t in g.group_by("g").agg(pl.len(), pl.col("t").mean()).iter_rows()}


def main() -> None:
    rep = Reporte("proxies")
    cols = ["rol_id", "cod_comuna", "manzana", "destino", "copropiedad", "sup_terreno_m2", "sup_construida_total"]
    comp = pl.read_parquet(STAGING / "avaluo_componentes_2026_2.parquet", columns=cols)
    rep.entrada = comp.height
    c = coeficientes(comp)
    m = marcar(c)
    rep.descartar("no_es_casa_auditable_o_manzana_con_menos_de_5_casas", comp.height - c.height)
    rep.descartar("coeficiente_normal", c.height - m.height)
    m.select("rol_id", "cod_comuna", "coef", "coef_manzana", "n_manzana").write_parquet(MARTS / "potencial_construccion_2026_2.parquet", compression="zstd")
    val = {"potencial_construccion_2022_2026": validar_potencial(), "metro_vs_precio": validar_metro(), "rebaja_am_vs_transferencias": validar_rebaja_am()}
    rep.notas.update(val)
    (REPORTES / "proxies_validacion.json").write_text(json.dumps(val, indent=2, ensure_ascii=False))
    rep.cerrar(m.height)


if __name__ == "__main__":
    main()
