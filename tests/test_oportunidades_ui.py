"""Vista de oportunidades: filtros, cifras y mapa SVG (sin JavaScript)."""

import polars as pl
import pytest

from src.producto import oportunidades_ui as ui


@pytest.fixture
def op():
    filas = []
    for i in range(40):
        nivel = "A" if i < 5 else "B" if i < 15 else "C"
        tipo = "redesarrollo" if i % 2 else "ampliación"
        filas.append((f"1-{i // 10}-{i}", 1, i // 10, f"1-M00{i // 10}", tipo, nivel, 0.08 - i * 0.001, "terreno grande", i < 4, 2 if i < 4 else 0, 300 + 50 * i, None))
    filas += [(f"1-9-{i}", 1, 9, "1-M009", "ahorro", "A" if i < 3 else "B", None, "indicio fuerte", False, 0, 200, 250_000.0 - i * 10_000) for i in range(6)]
    return pl.DataFrame(filas, schema=["rol_id", "cod_comuna", "manzana", "microbarrio_id", "tipo", "nivel", "p_cambio", "razones", "ensamble", "lotes_ab_manzana", "sup_terreno_m2", "ahorro_anual"], orient="row")


def test_filtros(op):
    d = ui.filtrar(op, ui.Filtros())
    assert set(d["nivel"]) == {"A", "B"} and "ahorro" not in set(d["tipo"]) and d.height == 15
    assert d["p_cambio"].to_list() == sorted(d["p_cambio"].to_list(), reverse=True)
    assert ui.filtrar(op, ui.Filtros(nivel="A", tipo="redesarrollo")).height == 2
    assert ui.filtrar(op, ui.Filtros(nivel="ABC", terreno_min=1500)).height == 16
    assert ui.filtrar(op, ui.Filtros(nivel="ABC", microbarrio="1-M001")).height == 10
    assert ui.filtrar(op, ui.Filtros(nivel="ABC", solo_ensamble=True)).height == 4
    h = ui.filtrar(op, ui.Filtros(tipo="ahorro"))
    assert h.height == 6 and h["ahorro_anual"][0] == 250_000.0


def test_cifras(op):
    c = ui.cifras(op)
    assert (c["A"], c["B"], c["C"], c["ahorro"]) == (5, 10, 25, 6)
    assert c["ensamble"] == 1 and c["terreno_ab_ha"] == pytest.approx(sum(300 + 50 * i for i in range(15)) / 10_000)


def test_mapa_svg_coordenadas_validas(monkeypatch, tmp_path):
    import json

    geo = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"id": "1-M001"}, "geometry": {"type": "Polygon", "coordinates": [[[-70.60, -33.40], [-70.59, -33.40], [-70.59, -33.41], [-70.60, -33.40]]]}},
        {"type": "Feature", "properties": {"id": "2-M001"}, "geometry": {"type": "Polygon", "coordinates": [[[-70.70, -33.50], [-70.69, -33.50], [-70.69, -33.51], [-70.70, -33.50]]]}}]}
    f = tmp_path / "mb.geojson"
    f.write_text(json.dumps(geo))
    monkeypatch.setattr(ui, "_rutas", lambda: {"geo": f})
    micro = pl.DataFrame({"microbarrio_id": ["1-M001"], "ab_por_mil_casas": [120.0], "casas_universo": [500]})
    svg = ui.mapa_svg(1, micro, {"1-M001": "Centro"})
    assert svg.count("<path") == 1 and "Centro: 120 oportunidades" in svg
    import re

    d = re.search(r'<path d="([^"]+)"', svg).group(1)
    assert re.fullmatch(r"M[\d.]+,[\d.]+( L[\d.]+,[\d.]+)+ Z", d)  # coordenadas con coma, no con punto de miles
    micro = micro.with_columns(pl.lit(10).alias("casas_universo"))
    assert "sin dato" in ui.mapa_svg(1, micro, {})


def test_filtro_terreno_maximo(op):
    d = ui.filtrar(op, ui.Filtros(nivel="ABC", terreno_max=1000))
    assert d.height == 15 and d["sup_terreno_m2"].max() <= 1000  # 300 + 50·i ≤ 1000 → i ≤ 14
    assert ui.filtrar(op, ui.Filtros(nivel="ABC", terreno_min=500, terreno_max=1000)).height == 11
    assert ui.filtrar(op, ui.Filtros(nivel="ABC", terreno_max=0)).height == 40  # 0 = sin tope
