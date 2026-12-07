"""Oportunidades (etapa 1): probabilidad de redesarrollo y ampliación por predio, validada fuera de muestra por comunas.

Especificación fijada ANTES de estimar en docs/oportunidades.md (§1–§5). Resultados y cambios en su §6.

Entrenamiento: variables del catastro 2022-1S → resultado en 2026-2S (baja del rol = redesarrollo; +10% y +10 m²
construidos = ampliación). Predicción: mismas variables en 2026-2S (horizonte 2026–2030, supuesto de estabilidad).
Modelos: regresión logística estandarizada (una por resultado y una combinada). Validación: GroupKFold por comuna
(6 grupos) contra la regla base (coeficiente < 0,5 × mediana de la manzana). Niveles por múltiplos de la tasa base.

Salidas:
  data/marts/oportunidades_2026_2.parquet        por rol (NO se publica: listado limitado)
  data/marts/oportunidades_comuna.parquet        agregados (publicables)
  data/marts/oportunidades_microbarrio.parquet   agregados (publicables)
  data/staging/_reportes/oportunidades.json
Uso: scripts/correr.sh --mem 5G src.producto.oportunidades
"""

from __future__ import annotations

import json

import numpy as np
import polars as pl
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import StandardScaler

from src.etl.common import MARTS, NOMBRE_ZONA, REPORTES, STAGING, ZONAS, Reporte

MIN_CASAS = 5
UMBRAL_REGLA = 0.5
NIVELES = (("A", 4.0), ("B", 2.5), ("C", 1.5))
MATERIALES = ("B", "C", "E")
# Desviación registrada (docs/oportunidades.md §6, 29-11-2026): se excluye tendencia_comuna. Sus valores 2022–2025
# (−29% a +20%) quedan fuera del rango de entrenamiento 2018–2021 (−3% a +41%) e inflaban todas las probabilidades 2026.
NUM = ["l_coef_rel", "l_terreno", "l_terreno_rel", "l_construida", "antiguedad", "share_bajo_manzana", "share_copro_manzana"]
CAT = [f"mat_{m}" for m in MATERIALES] + [f"cal_{c}" for c in "12345"]
VARS = NUM + CAT
ETIQUETAS = {  # (frase si el valor es alto, frase si es bajo): la razón sigue el signo de la contribución
    "l_coef_rel": ("construye más que sus vecinas de manzana", "construye mucho menos que sus vecinas de manzana"),
    "l_terreno": ("terreno grande", "terreno pequeño"),
    "l_terreno_rel": ("terreno más grande que los de su manzana", "terreno más chico que los de su manzana"),
    "l_construida": ("mucha superficie construida", "poca superficie construida"),
    "antiguedad": ("construcción antigua", "construcción reciente"),
    "share_bajo_manzana": ("muchas casas de la manzana con poco construido", "pocas casas de la manzana con poco construido"),
    "share_copro_manzana": ("la manzana ya se está densificando (edificios o condominios)", "manzana sin edificios ni condominios"),
}


# Fase 10: cada zona se estima y valida por separado (las regiones no mueven el modelo del Gran Santiago).
FILTRO: list[int] | None = None


def _f(df: pl.DataFrame) -> pl.DataFrame:
    return df if FILTRO is None else df.filter(pl.col("cod_comuna").is_in(FILTRO))


def tendencia_comuna(anio_fin: int) -> pl.DataFrame:
    s = pl.read_parquet(MARTS / "indice_spar_barrio.parquet", columns=["cod_comuna", "anio", "spar_log_comuna"]).unique(["cod_comuna", "anio"])
    a = s.filter(pl.col("anio") == anio_fin).select("cod_comuna", pl.col("spar_log_comuna").alias("f"))
    b = s.filter(pl.col("anio") == anio_fin - 3).select("cod_comuna", pl.col("spar_log_comuna").alias("i"))
    return a.join(b, on="cod_comuna").select("cod_comuna", (pl.col("f") - pl.col("i")).alias("tendencia_comuna"))


def variables(comp: pl.DataFrame, anio_t: int, tend: pl.DataFrame) -> pl.DataFrame:
    """comp: avaluo_componentes de un semestre. Devuelve el universo de casas con sus variables en t."""
    h = comp.filter(pl.col("destino") == "H")
    copro = h.group_by("cod_comuna", "manzana").agg(pl.col("copropiedad").mean().alias("share_copro_manzana"))
    c = h.filter(~pl.col("copropiedad") & (pl.col("sup_terreno_m2") > 0) & (pl.col("sup_construida_total") > 0)).with_columns(
        (pl.col("sup_construida_total") / pl.col("sup_terreno_m2")).alias("coef"))
    g = ["cod_comuna", "manzana"]
    c = c.with_columns(
        pl.col("coef").median().over(g).alias("coef_manzana"),
        pl.col("sup_terreno_m2").median().over(g).alias("terreno_manzana"),
        pl.len().over(g).alias("n_manzana"),
    ).filter(pl.col("n_manzana") >= MIN_CASAS).with_columns(
        (pl.col("coef") < UMBRAL_REGLA * pl.col("coef_manzana")).alias("regla"),
    ).with_columns(
        ((pl.col("regla").cast(pl.Int32).sum().over(g) - pl.col("regla").cast(pl.Int32)) / (pl.col("n_manzana") - 1)).alias("share_bajo_manzana"),
    ).join(copro, on=g, how="left").join(tend, on="cod_comuna", how="left")
    mat = pl.col("clase_calidad_principal").fill_null("").str.slice(0, 1)
    cal = pl.col("clase_calidad_principal").fill_null("").str.slice(-1)
    return c.with_columns(
        (pl.col("coef") / pl.col("coef_manzana")).log().alias("l_coef_rel"),
        pl.col("sup_terreno_m2").cast(pl.Float64).log().alias("l_terreno"),
        (pl.col("sup_terreno_m2") / pl.col("terreno_manzana")).log().alias("l_terreno_rel"),
        pl.col("sup_construida_total").cast(pl.Float64).log().alias("l_construida"),
        pl.when(pl.col("anio_construccion_max") > 1800).then(anio_t - pl.col("anio_construccion_max")).otherwise(None).cast(pl.Float64).alias("antiguedad"),
        *[(mat == m).cast(pl.Float64).alias(f"mat_{m}") for m in MATERIALES],
        *[(cal == k).cast(pl.Float64).alias(f"cal_{k}") for k in "12345"],
    ).with_columns(
        pl.col("antiguedad").fill_null(pl.col("antiguedad").median()),
        pl.col("tendencia_comuna").fill_null(0.0),
        pl.col("share_copro_manzana").fill_null(0.0),
    )


def resultados(c22: pl.DataFrame, comp26: pl.DataFrame) -> pl.DataFrame:
    s26 = comp26.select("rol_id", pl.col("sup_construida_total").alias("s26"))
    return c22.join(s26, on="rol_id", how="left").with_columns(
        pl.col("s26").is_null().cast(pl.Int8).alias("y_baja"),
        ((pl.col("s26") >= 1.1 * pl.col("sup_construida_total")) & (pl.col("s26") - pl.col("sup_construida_total") >= 10)).fill_null(False).cast(pl.Int8).alias("y_amplia"),
    ).with_columns((pl.col("y_baja") | pl.col("y_amplia")).cast(pl.Int8).alias("y_cambio"))


def _modelo() -> tuple[StandardScaler, LogisticRegression]:
    return StandardScaler(), LogisticRegression(max_iter=500, C=1.0)


def validar(d: pl.DataFrame, y: str, n_grupos: int = 6) -> dict:
    X, Y, R = d.select(VARS).to_numpy(), d[y].to_numpy(), d["regla"].to_numpy().astype(float)
    grupos = d["cod_comuna"].to_numpy()
    oof = np.zeros(len(Y))
    por_grupo = []
    for tr, te in GroupKFold(n_splits=n_grupos).split(X, Y, grupos):
        sc, m = _modelo()
        m.fit(sc.fit_transform(X[tr]), Y[tr])
        p = m.predict_proba(sc.transform(X[te]))[:, 1]
        oof[te] = p
        k = int(R[te].sum())
        top = np.argsort(-p)[:k] if k else np.array([], dtype=int)
        por_grupo.append({
            "comunas": int(len(np.unique(grupos[te]))), "n": int(len(te)), "tasa": round(float(Y[te].mean()), 4),
            "ap_modelo": round(float(average_precision_score(Y[te], p)), 4), "ap_regla": round(float(average_precision_score(Y[te], R[te])), 4),
            "auc_modelo": round(float(roc_auc_score(Y[te], p)), 4), "auc_regla": round(float(roc_auc_score(Y[te], R[te])), 4),
            "k": k, "prec_topk_modelo": round(float(Y[te][top].mean()), 4) if k else None, "prec_regla": round(float(Y[te][R[te] == 1].mean()), 4) if k else None,
        })
    gana = sum(1 for g in por_grupo if g["k"] and g["ap_modelo"] > g["ap_regla"] and g["prec_topk_modelo"] > g["prec_regla"])
    dec = pl.DataFrame({"p": oof, "y": Y}).with_columns(pl.col("p").rank("ordinal").truediv(len(Y)).mul(10).ceil().clip(1, 10).alias("d"))
    cal = dec.group_by("d").agg(pl.col("p").mean(), pl.col("y").mean()).sort("d")
    base = float(Y.mean())
    niv = pl.DataFrame({"p": oof, "y": Y}).with_columns(nivel(pl.col("p"), base).fill_null("—").alias("n"))
    por_nivel = {k: {"predios": n, "tasa_observada": round(t, 4), "veces_base": round(t / base, 1)}
                 for k, n, t in niv.group_by("n").agg(pl.len(), pl.col("y").mean()).sort("n").iter_rows()}
    return {
        "resultado": y, "tasa_base": round(base, 4), "grupos_que_gana": gana, "de": n_grupos, "por_nivel_fuera_de_muestra": por_nivel,
        "ap_modelo_oof": round(float(average_precision_score(Y, oof)), 4), "ap_regla": round(float(average_precision_score(Y, R)), 4),
        "auc_modelo_oof": round(float(roc_auc_score(Y, oof)), 4), "brier": round(float(brier_score_loss(Y, oof)), 5),
        "error_calibracion_decil_pp": round(float((cal["p"] - cal["y"]).abs().mean() * 100), 3),
        "calibracion_por_decil": [[round(a, 4), round(b, 4)] for a, b in zip(cal["p"], cal["y"])],
        "por_grupo": por_grupo,
    }


def oof(d: pl.DataFrame, y: str, n_grupos: int = 6) -> np.ndarray:
    """Predicciones fuera de muestra por grupos de comunas (las mismas particiones que validar)."""
    X, Y, grupos = d.select(VARS).to_numpy(), d[y].to_numpy(), d["cod_comuna"].to_numpy()
    out = np.zeros(len(Y))
    for tr, te in GroupKFold(n_splits=n_grupos).split(X, Y, grupos):
        sc, m = _modelo()
        m.fit(sc.fit_transform(X[tr]), Y[tr])
        out[te] = m.predict_proba(sc.transform(X[te]))[:, 1]
    return out


class Calibrador:
    """Recalibración de Platt sobre las predicciones fuera de muestra (desviación §6.5): la cola alta sobreestimaba
    (predicho 25%+ → observado 24%; 15–25% → 12%). Se prefirió Platt a la isotónica porque esta deja saltos en
    tramos de pocos casos (llegaba a 50% con una decena de predios)."""

    def __init__(self, p: np.ndarray, y: np.ndarray):
        self.m = LogisticRegression(C=1e6, max_iter=500).fit(self._x(p), y)

    @staticmethod
    def _x(p: np.ndarray) -> np.ndarray:
        q = np.clip(p, 1e-6, 1 - 1e-6)
        return np.log(q / (1 - q)).reshape(-1, 1)

    def predict(self, p: np.ndarray) -> np.ndarray:
        return self.m.predict_proba(self._x(p))[:, 1]


def calibrador(d: pl.DataFrame, y: str) -> Calibrador:
    return Calibrador(oof(d, y), d[y].to_numpy())


def ajustar(d: pl.DataFrame, y: str) -> tuple[StandardScaler, LogisticRegression]:
    sc, m = _modelo()
    m.fit(sc.fit_transform(d.select(VARS).to_numpy()), d[y].to_numpy())
    return sc, m


def razones(d: pl.DataFrame, sc: StandardScaler, m: LogisticRegression, n: int = 3) -> list[str]:
    """Hasta n frases por predio: variables numéricas con mayor contribución positiva (coef × valor estandarizado)."""
    Z = sc.transform(d.select(VARS).to_numpy())
    contrib = Z[:, : len(NUM)] * m.coef_[0][: len(NUM)]
    orden = np.argsort(-contrib, axis=1)[:, :n]
    out = []
    for i in range(len(d)):
        out.append(" · ".join(ETIQUETAS[NUM[j]][0 if Z[i, j] > 0 else 1] for j in orden[i] if contrib[i, j] > 0.15))
    return out


def nivel(p: pl.Expr, base: float) -> pl.Expr:
    e = pl.when(p >= NIVELES[0][1] * base).then(pl.lit("A"))
    for k, f in NIVELES[1:]:
        e = e.when(p >= f * base).then(pl.lit(k))
    return e.otherwise(None)


def una_zona(rep: Reporte) -> tuple[pl.DataFrame, pl.DataFrame]:
    cols = ["rol_id", "cod_comuna", "manzana", "destino", "copropiedad", "sup_terreno_m2", "sup_construida_total", "anio_construccion_max", "clase_calidad_principal"]
    c22 = _f(pl.read_parquet(STAGING / "avaluo_componentes_2022_1.parquet", columns=cols))
    c26 = _f(pl.read_parquet(STAGING / "avaluo_componentes_2026_2.parquet", columns=cols))
    if c26.is_empty() or c22.is_empty():
        return pl.DataFrame(), pl.DataFrame()
    ent = resultados(variables(c22, 2022, tendencia_comuna(2021)), c26)
    val = {y: validar(ent, y) for y in ("y_cambio", "y_baja", "y_amplia")}
    v = val["y_cambio"]
    acepta = v["grupos_que_gana"] >= 5
    calibrado = v["error_calibracion_decil_pp"] <= 1.0
    rep.notas["validacion"] = val
    rep.notas["acepta_modelo"] = acepta
    rep.notas["calibracion_ok"] = calibrado

    pred = variables(c26, 2026, tendencia_comuna(2025))
    rep.entrada += c26.height
    rep.descartar("fuera_del_universo (no casa sin copropiedad o manzana < 5 casas)", c26.height - pred.height)
    bases = {y: float(ent[y].mean()) for y in val}
    if acepta:
        for y in val:
            sc, m = ajustar(ent, y)
            p = m.predict_proba(sc.transform(pred.select(VARS).to_numpy()))[:, 1]
            if y == "y_cambio":
                p = calibrador(ent, y).predict(p)  # probabilidad que se muestra y define el nivel
            pred = pred.with_columns(pl.Series(f"p_{y[2:]}", p))
            if y == "y_cambio":
                pred = pred.with_columns(pl.Series("razones", razones(pred, sc, m)))
    else:  # §3.3: regla base con su tasa histórica
        for y in val:
            t = ent.group_by("regla").agg(pl.col(y).mean()).to_dict(as_series=False)
            tasa = dict(zip(t["regla"], t[y]))
            pred = pred.with_columns(pl.col("regla").replace_strict(tasa, return_dtype=pl.Float64).alias(f"p_{y[2:]}"))
        pred = pred.with_columns(pl.when(pl.col("regla")).then(pl.lit(ETIQUETAS["l_coef_rel"][1])).otherwise(pl.lit("")).alias("razones"))
    pred = pred.with_columns(
        nivel(pl.col("p_cambio"), bases["y_cambio"]).alias("nivel"),
        pl.when(pl.col("p_baja") / bases["y_baja"] >= pl.col("p_amplia") / bases["y_amplia"]).then(pl.lit("redesarrollo")).otherwise(pl.lit("ampliación")).alias("tipo"),
    )
    op = pred.filter(pl.col("nivel").is_not_null())
    ens = op.filter((pl.col("tipo") == "redesarrollo") & pl.col("nivel").is_in(["A", "B"])).group_by("cod_comuna", "manzana").len("lotes_ab").filter(pl.col("lotes_ab") >= 2)
    op = op.join(ens, on=["cod_comuna", "manzana"], how="left").with_columns(pl.col("lotes_ab").fill_null(0).alias("lotes_ab_manzana"), (pl.col("lotes_ab").fill_null(0) >= 2).alias("ensamble")).drop("lotes_ab")
    rep.descartar("probabilidad_bajo_nivel_C", pred.height - op.height)

    mz = _f(pl.read_parquet(STAGING / "map_barrio.parquet", columns=["cod_comuna", "manzana", "microbarrio_id", "barrio_id"]))
    cols_salida = ["rol_id", "cod_comuna", "manzana", "microbarrio_id", "tipo", "nivel", "p_cambio", "p_baja", "p_amplia", "razones",
                   "ensamble", "lotes_ab_manzana", "sup_terreno_m2", "sup_construida_total", "coef", "coef_manzana", "ahorro_anual"]
    salida = op.join(mz, on=["cod_comuna", "manzana"], how="left").with_columns(pl.lit(None, dtype=pl.Float64).alias("ahorro_anual")).select(cols_salida)
    # §4: ahorro de contribuciones = señales fuertes del auditor (ya validadas), nivel por ahorro anual
    au = _f(pl.read_parquet(MARTS / "auditoria_roles_2026_2.parquet")).filter(
        (pl.col("nivel") == "fuerte") & pl.col("senal").is_in(["terreno_sobre_manzana", "avaluo_m2_sobre_edificio"]) & (pl.col("ahorro_anual") > 0)
    ).group_by("rol_id", "cod_comuna").agg(pl.col("ahorro_anual").max())
    au = au.with_columns(pl.col("rol_id").str.split("-").list.get(1).cast(pl.Int32).alias("manzana")).join(mz, on=["cod_comuna", "manzana"], how="left")
    ahorro = au.with_columns(
        pl.lit("ahorro").alias("tipo"),
        pl.when(pl.col("ahorro_anual") >= 200_000).then(pl.lit("A")).when(pl.col("ahorro_anual") >= 80_000).then(pl.lit("B")).otherwise(pl.lit("C")).alias("nivel"),
        pl.lit("indicio fuerte de error técnico en el avalúo").alias("razones"), pl.lit(False).alias("ensamble"), pl.lit(0, dtype=pl.UInt32).alias("lotes_ab_manzana"),
    )
    for c, t in salida.schema.items():
        if c not in ahorro.columns:
            ahorro = ahorro.with_columns(pl.lit(None, dtype=t).alias(c))
    salida = pl.concat([salida, ahorro.select([pl.col(c).cast(t) for c, t in salida.schema.items()])])
    rep.notas["ahorro_por_nivel"] = dict(salida.filter(pl.col("tipo") == "ahorro").group_by("nivel").len().sort("nivel").iter_rows())
    univ = pred.join(mz, on=["cod_comuna", "manzana"], how="left")
    rep.notas["universo_2026"] = pred.height
    rep.notas["tasas_base_2022_2026"] = {k: round(v, 4) for k, v in bases.items()}
    rep.notas["por_nivel"] = dict(salida.filter(pl.col("tipo") != "ahorro").group_by("nivel").len().sort("nivel").iter_rows())
    rep.notas["por_tipo"] = dict(salida.group_by("tipo").len().iter_rows())
    rep.notas["manzanas_con_ensamble"] = int(salida.filter(pl.col("ensamble")).select(pl.struct("cod_comuna", "manzana").n_unique()).item())
    if acepta:
        sc, m = ajustar(ent, "y_cambio")
        rep.notas["coeficientes_estandarizados_cambio"] = {k: round(float(c), 3) for k, c in zip(VARS, m.coef_[0])}
    rep.notas["salida_incluye_ahorro_de_contribuciones"] = int((salida["tipo"] == "ahorro").sum())
    rep.descartes_zona = op.height  # filas de oportunidades (sin ahorro) de la zona
    return salida, univ


def main() -> None:
    global FILTRO
    rep = Reporte("oportunidades")
    salidas, univs, regiones, n_op = [], [], {}, 0
    for zona, comunas in ZONAS.items():
        FILTRO = list(comunas)
        rz = Reporte(f"oportunidades_{zona}")
        rz.entrada, rz.descartes = 0, rep.descartes  # descartes acumulados en el reporte general
        salida, univ = una_zona(rz)
        if univ.is_empty():
            continue
        n_op += rz.descartes_zona
        salidas.append(salida)
        univs.append(univ)
        rep.entrada += rz.entrada
        if zona == "gran_santiago":
            rep.notas.update(rz.notas)
        else:
            regiones[zona] = rz.notas
        print(f"[oportunidades] {NOMBRE_ZONA[zona]}: {univ.height:,} casas en el universo")
    FILTRO = None
    rep.notas["regiones"] = regiones
    salida, univ = pl.concat(salidas, how="diagonal_relaxed"), pl.concat(univs, how="diagonal_relaxed")
    salida.write_parquet(MARTS / "oportunidades_2026_2.parquet", compression="zstd")

    # Agregados publicables (sin roles)
    def agregar(clave: str) -> pl.DataFrame:
        b = univ.group_by(clave).agg(pl.len().alias("casas_universo"))
        a = salida.group_by(clave).agg(
            *[((pl.col("nivel") == k) & (pl.col("tipo") != "ahorro")).sum().alias(f"nivel_{k}") for k, _ in NIVELES],
            (pl.col("tipo") == "redesarrollo").sum().alias("redesarrollo"), (pl.col("tipo") == "ampliación").sum().alias("ampliacion"),
            (pl.col("tipo") == "ahorro").sum().alias("ahorro"),
            pl.col("sup_terreno_m2").filter(pl.col("nivel").is_in(["A", "B"]) & (pl.col("tipo") != "ahorro")).sum().alias("terreno_ab_m2"),
            pl.struct("cod_comuna", "manzana").filter(pl.col("ensamble")).n_unique().alias("manzanas_ensamble"),
            pl.col("p_cambio").median().alias("p_mediana"),
            pl.col("ahorro_anual").sum().alias("ahorro_anual_total"))
        ab = salida.filter(pl.col("tipo") != "ahorro").group_by(clave).agg(pl.col("nivel").is_in(["A", "B"]).sum().alias("desarrollo_ab"))
        return b.join(a, on=clave, how="left").join(ab, on=clave, how="left").fill_null(0).with_columns(
            (pl.col("desarrollo_ab") / pl.col("casas_universo") * 1000).round(1).alias("ab_por_mil_casas"))
    agregar("cod_comuna").write_parquet(MARTS / "oportunidades_comuna.parquet")
    agregar("microbarrio_id").filter(pl.col("microbarrio_id").is_not_null()).write_parquet(MARTS / "oportunidades_microbarrio.parquet")
    (REPORTES / "oportunidades.json").write_text(json.dumps(rep.notas, indent=2, ensure_ascii=False, default=str))
    rep.cerrar(n_op)  # entrada = universo de casas; el ahorro viene del auditor y se reporta aparte


if __name__ == "__main__":
    main()
