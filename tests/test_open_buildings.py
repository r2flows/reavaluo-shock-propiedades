"""Lector de Google Open Buildings: filtro por rectángulo y confianza, y asignación a microbarrios (fixture de 50 filas reales)."""

from pathlib import Path

import polars as pl
from shapely.geometry import box

from src.etl import open_buildings as ob
from src.etl.common import Reporte

FIX = Path(__file__).parent / "fixtures" / "open_buildings_muestra.csv.gz"
BBOX = (-70.88, -33.69, -70.38, -33.30)


def test_lectura_filtra_y_reporta():
    rep = Reporte("t_ob")
    b = ob.leer(BBOX, rep, FIX)
    assert rep.entrada == 50 and b.height == 40
    assert rep.descartes["fuera_del_gran_santiago"] == 5 and rep.descartes["confianza_menor_0_70"] == 5
    assert (b["confianza"] >= ob.CONF_MIN).all() and (b["area_m2"] > 0).all()
    assert b.schema == pl.Schema({"lat": pl.Float64, "lon": pl.Float64, "area_m2": pl.Float64, "confianza": pl.Float64})


def test_asignacion_a_microbarrio():
    b = pl.DataFrame({"lat": [-33.45, -33.45, -10.0], "lon": [-70.65, -70.55, -70.6], "area_m2": [100.0, 50.0, 10.0], "confianza": [0.9] * 3})
    polis = [box(-70.70, -33.50, -70.60, -33.40), box(-70.60, -33.50, -70.50, -33.40)]
    m = ob.asignar(b, ["A", "B"], polis)
    assert m["microbarrio_id"].to_list() == ["A", "B", None]
