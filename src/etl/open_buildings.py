"""Huellas de edificios de Google Open Buildings v3 en el Gran Santiago, agregadas por microbarrio y comparadas con el catastro.

Fuente: Google Open Buildings v3, celda S2 nivel 4 «967» (centro de Chile), licencia CC BY 4.0 / ODbL (a elección).
  https://sites.research.google/open-buildings/  · Archivo inmutable: data/raw/open_buildings/967_buildings_v3.csv.gz
  Columnas: latitude, longitude, area_in_meters, confidence, geometry (WKT), full_plus_code. Imágenes de ~2022–2023.

Pasos:
  1. Lectura en streaming (el archivo pesa ~1 GB comprimido): solo los edificios dentro del rectángulo de los
     microbarrios y con confianza ≥ 0,70 (el umbral que Google recomienda para precisión alta). Se guarda el centroide y el área.
  2. Cada centroide se asigna al polígono aproximado de su microbarrio (web/data/microbarrios.geojson).
  3. Comparación con el catastro 2022-1S por microbarrio: huella total vs. m² construidos de las casas sin copropiedad,
     solo en microbarrios de casas (≤ 20% de viviendas en copropiedad), donde la huella se compara con casas.

Validación (src.producto.proxies / docs/fuentes_y_proxies.md): ¿los microbarrios con más huella que catastro tuvieron
más aumentos de superficie registrados por el SII entre 2022-1S y 2026-2S?

Salidas:
  data/staging/open_buildings_gs.parquet     edificios (lat, lon, área, confianza, microbarrio_id)
  data/marts/huella_microbarrio.parquet      por microbarrio: huella, catastro, razón y resultado 2022→2026
Uso: scripts/correr.sh --mem 4G src.etl.open_buildings
Datos: © Google, Open Buildings, CC BY 4.0.
"""

from __future__ import annotations

import csv
import gzip
import io
import json

import numpy as np
import polars as pl
from shapely import STRtree, points
from shapely.geometry import shape

from src.etl.common import MARTS, RAW, ROOT, STAGING, Reporte

ARCHIVO = RAW / "open_buildings" / "967_buildings_v3.csv.gz"
CONF_MIN = 0.70
MAX_COPRO = 0.20


def microbarrios() -> tuple[list[str], list]:
    f = json.loads((ROOT / "web" / "data" / "microbarrios.geojson").read_text())["features"]
    return [x["properties"]["id"] for x in f], [shape(x["geometry"]) for x in f]


def leer(bbox: tuple[float, float, float, float], rep: Reporte, archivo=ARCHIVO) -> pl.DataFrame:
    x0, y0, x1, y1 = bbox
    lat, lon, area, conf = [], [], [], []
    with gzip.open(archivo, "rb") as g:
        r = csv.reader(io.TextIOWrapper(g, encoding="utf8"))
        cab = next(r)
        i_lat, i_lon, i_a, i_c = (cab.index(k) for k in ("latitude", "longitude", "area_in_meters", "confidence"))
        for fila in r:
            rep.entrada += 1
            la, lo = float(fila[i_lat]), float(fila[i_lon])
            if not (y0 <= la <= y1 and x0 <= lo <= x1):
                rep.descartes["fuera_del_gran_santiago"] += 1
                continue
            c = float(fila[i_c])
            if c < CONF_MIN:
                rep.descartes["confianza_menor_0_70"] += 1
                continue
            lat.append(la)
            lon.append(lo)
            area.append(float(fila[i_a]))
            conf.append(c)
    return pl.DataFrame({"lat": lat, "lon": lon, "area_m2": area, "confianza": conf})


def asignar(b: pl.DataFrame, ids: list[str], polis: list) -> pl.DataFrame:
    arbol = STRtree(polis)
    pts = points(b["lon"].to_numpy(), b["lat"].to_numpy())
    idx_p, idx_g = arbol.query(pts, predicate="within")
    mb = np.full(b.height, None, dtype=object)
    mb[idx_p] = np.array(ids, dtype=object)[idx_g]
    return b.with_columns(pl.Series("microbarrio_id", mb, dtype=pl.Utf8))


def comparar(b: pl.DataFrame) -> pl.DataFrame:
    hu = b.filter(pl.col("microbarrio_id").is_not_null()).group_by("microbarrio_id").agg(pl.len().alias("edificios"), pl.col("area_m2").sum().alias("huella_m2"))
    mz = pl.read_parquet(STAGING / "map_barrio.parquet", columns=["cod_comuna", "manzana", "microbarrio_id"])
    cols = ["rol_id", "cod_comuna", "manzana", "destino", "copropiedad", "sup_construida_total"]
    c22 = pl.read_parquet(STAGING / "avaluo_componentes_2022_1.parquet", columns=cols).join(mz, on=["cod_comuna", "manzana"])
    s26 = pl.read_parquet(STAGING / "avaluo_componentes_2026_2.parquet", columns=["rol_id", "sup_construida_total"]).rename({"sup_construida_total": "s26"})
    h = c22.filter(pl.col("destino") == "H").join(s26, on="rol_id", how="left")
    cat = h.group_by("microbarrio_id").agg(
        pl.col("cod_comuna").first(),
        pl.col("copropiedad").mean().alias("share_copro"),
        pl.col("sup_construida_total").filter(~pl.col("copropiedad")).sum().alias("catastro_casas_m2"),
        (~pl.col("copropiedad")).sum().alias("casas"),
        ((pl.col("s26") >= 1.1 * pl.col("sup_construida_total")) & (pl.col("s26") - pl.col("sup_construida_total") >= 10) & ~pl.col("copropiedad")).sum().alias("casas_ampliadas_2026"),
    )
    return cat.join(hu, on="microbarrio_id", how="left").with_columns(
        (pl.col("huella_m2") / pl.col("catastro_casas_m2")).alias("razon_huella_catastro"),
        (pl.col("casas_ampliadas_2026") / pl.col("casas")).alias("tasa_ampliacion"),
        (pl.col("share_copro") <= MAX_COPRO).alias("microbarrio_de_casas"),
    )


def validar(m: pl.DataFrame) -> dict:
    d = m.filter(pl.col("microbarrio_de_casas") & (pl.col("casas") >= 100) & (pl.col("razon_huella_catastro") > 0))
    d = d.with_columns(pl.col("razon_huella_catastro").log().alias("x"))
    d = d.with_columns([(pl.col(k) - pl.col(k).mean().over("cod_comuna")).alias(f"{k}_d") for k in ("x", "tasa_ampliacion")])
    x, y = d["x_d"].to_numpy(), d["tasa_ampliacion_d"].to_numpy()
    b = float((x @ y) / (x @ x))
    se = float(np.sqrt(((y - b * x) ** 2).sum() / (len(x) - 1) / (x @ x)))
    q = d.with_columns(pl.col("razon_huella_catastro").bin_quantiles(4, labels=["q1", "q2", "q3", "q4"]).alias("cuartil")).group_by("cuartil").agg(
        pl.col("razon_huella_catastro").median().round(2).alias("razon_mediana"), pl.col("tasa_ampliacion").mean().round(4).alias("tasa_ampliacion"), pl.len().alias("microbarrios")).sort("cuartil")
    return {"microbarrios": d.height, "pendiente_tasa_vs_log_razon": round(b, 4), "se": round(se, 4), "t": round(b / se, 1),
            "por_cuartil": {r["cuartil"]: {k: r[k] for k in ("razon_mediana", "tasa_ampliacion", "microbarrios")} for r in q.iter_rows(named=True)}}


def main() -> None:
    ids, polis = microbarrios()
    x0 = min(p.bounds[0] for p in polis); y0 = min(p.bounds[1] for p in polis)
    x1 = max(p.bounds[2] for p in polis); y1 = max(p.bounds[3] for p in polis)
    rep = Reporte("open_buildings_gs")
    b = leer((x0, y0, x1, y1), rep)
    b = asignar(b, ids, polis)
    rep.descartar("fuera_de_los_microbarrios", int(b["microbarrio_id"].null_count()))
    b.write_parquet(STAGING / "open_buildings_gs.parquet", compression="zstd")
    m = comparar(b)
    m.write_parquet(MARTS / "huella_microbarrio.parquet", compression="zstd")
    rep.notas["edificios_en_microbarrios"] = int(b["microbarrio_id"].is_not_null().sum())
    rep.notas["huella_total_km2"] = round(float(b["area_m2"].sum()) / 1e6, 1)
    rep.notas["validacion_ampliaciones_2022_2026"] = validar(m)
    rep.cerrar(int(b["microbarrio_id"].is_not_null().sum()))


if __name__ == "__main__":
    main()
