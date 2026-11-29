"""Inferencia validada de potencial de desarrollo: coeficiente construido bajo la mitad de la mediana de la manzana."""

import polars as pl

from src.producto import proxies as px


def _comp():
    filas = [(f"1-1-{i}", 1, 1, "H", False, 200, 160) for i in range(8)]          # manzana 1: coeficiente 0,8
    filas += [("1-1-50", 1, 1, "H", False, 400, 100)]                              # 0,25 < 0,4 → marcada
    filas += [("1-1-51", 1, 1, "H", False, 200, 90)]                               # 0,45 ≥ 0,4 → no
    filas += [("1-1-60", 1, 1, "H", True, 0, 60), ("1-1-61", 1, 1, "C", False, 300, 30)]  # copropiedad y comercio: fuera
    filas += [(f"1-2-{i}", 1, 2, "H", False, 500, 50) for i in range(4)]           # manzana 2: solo 4 casas → no se evalúa
    return pl.DataFrame(filas, schema=["rol_id", "cod_comuna", "manzana", "destino", "copropiedad", "sup_terreno_m2", "sup_construida_total"], orient="row")


def test_coeficientes_y_marcado():
    c = px.coeficientes(_comp())
    assert set(c["manzana"]) == {1} and c.height == 10
    m = px.marcar(c)
    assert m["rol_id"].to_list() == ["1-1-50"]
    assert m["coef_manzana"][0] == 0.8 and m["coef"][0] == 0.25
