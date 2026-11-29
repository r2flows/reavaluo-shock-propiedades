"""Oportunidades: variables en t sin filtración, resultados 2022→2026, niveles y razones (fixture sintético de ~50 roles)."""

import numpy as np
import polars as pl
import pytest

from src.producto import oportunidades as op


def _comp(filas):
    return pl.DataFrame(filas, schema=["rol_id", "cod_comuna", "manzana", "destino", "copropiedad", "sup_terreno_m2", "sup_construida_total",
                                       "anio_construccion_max", "clase_calidad_principal"], orient="row")


@pytest.fixture
def comp22():
    f = [(f"1-1-{i}", 1, 1, "H", False, 300, 240, 1980, "C3") for i in range(10)]        # manzana 1: coef 0,8
    f += [("1-1-50", 1, 1, "H", False, 600, 60, 1950, "E4")]                              # coef 0,1 → regla
    f += [("1-1-51", 1, 1, "H", False, 300, 90, 1960, "C4")]                              # coef 0,3 → regla
    f += [(f"1-1-{60 + i}", 1, 1, "H", True, 0, 50, 2015, "B2") for i in range(8)]       # deptos: copropiedad de la manzana
    f += [(f"1-2-{i}", 1, 2, "H", False, 200, 100, 1990, "C3") for i in range(4)]         # manzana con 4 casas: fuera
    f += [(f"1-3-{i}", 1, 3, "C", False, 500, 400, 1990, "B3") for i in range(6)]         # comercio: fuera
    f += [(f"1-4-{i}", 1, 4, "H", False, 250, 150, 2000, "C3") for i in range(18)]        # manzana 4: coef 0,6
    return _comp(f)


def test_universo_y_variables(comp22):
    tend = pl.DataFrame({"cod_comuna": [1], "tendencia_comuna": [0.1]})
    v = op.variables(comp22, 2022, tend)
    assert set(v["manzana"]) == {1, 4} and v.height == 12 + 18
    r = v.filter(pl.col("rol_id") == "1-1-50").row(0, named=True)
    assert r["regla"] and r["l_coef_rel"] == pytest.approx(np.log(0.1 / 0.8))
    assert r["share_bajo_manzana"] == pytest.approx(1 / 11)  # la otra casa marcada de 11 vecinas (sin contarse a sí misma)
    assert r["share_copro_manzana"] == pytest.approx(8 / 20) and r["antiguedad"] == 72 and r["mat_E"] == 1.0 and r["cal_4"] == 1.0
    assert v.filter(pl.col("manzana") == 4)["regla"].sum() == 0


def test_resultados_baja_y_amplia(comp22):
    v = op.variables(comp22, 2022, pl.DataFrame({"cod_comuna": [1], "tendencia_comuna": [0.0]}))
    c26 = comp22.filter(pl.col("rol_id") != "1-1-50").with_columns(
        pl.when(pl.col("rol_id") == "1-1-51").then(130).otherwise(pl.col("sup_construida_total")).alias("sup_construida_total"))
    y = op.resultados(v, c26)
    fila = {r["rol_id"]: r for r in y.iter_rows(named=True)}
    assert fila["1-1-50"]["y_baja"] == 1 and fila["1-1-51"]["y_amplia"] == 1 and fila["1-1-0"]["y_cambio"] == 0


def test_niveles_por_multiplos_de_la_base():
    d = pl.DataFrame({"p": [0.07, 0.04, 0.025, 0.01]}).with_columns(op.nivel(pl.col("p"), 0.015).alias("n"))
    assert d["n"].to_list() == ["A", "B", "C", None]


def test_razones_siguen_el_signo(comp22):
    v = op.variables(comp22, 2022, pl.DataFrame({"cod_comuna": [1], "tendencia_comuna": [0.0]}))
    y = op.resultados(v, comp22.filter(~pl.col("rol_id").is_in(["1-1-50", "1-1-51"])))
    sc, m = op.ajustar(y, "y_cambio")
    rz = dict(zip(y["rol_id"], op.razones(y, sc, m)))
    assert "construye mucho menos" in rz["1-1-50"] and "construye más" not in rz["1-1-50"]
    assert "tendencia_comuna" not in op.VARS  # excluida: fuera del rango de entrenamiento (§6)
