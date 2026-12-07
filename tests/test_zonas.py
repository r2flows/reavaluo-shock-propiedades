"""Zonas del estudio (Gran Santiago + regiones centro-sur) y equivalencia de códigos SII → CUT."""

import polars as pl

from src.etl.common import AMBITO, GRAN_SANTIAGO, REF, ZONAS, comunas, expr_zona, zona_de


def _cut() -> dict[int, int]:
    t = pl.read_csv(REF / "comunas_cut.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32, "cut": pl.Int32})
    return dict(zip(t["cod_comuna"], t["cut"]))


def test_zonas_sin_superposicion_y_conocidas_por_el_sii():
    todas = [c for z in ZONAS.values() for c in z]
    assert len(todas) == len(set(todas)) == len(AMBITO) == 36 + 117
    assert set(AMBITO) <= set(comunas()["cod_comuna"])
    assert {k: len(v) for k, v in ZONAS.items()} == {"gran_santiago": 36, "ohiggins": 33, "maule": 30, "nuble": 21, "biobio": 33}


def test_zona_de():
    assert zona_de(15105) == "gran_santiago" and zona_de(6101) == "ohiggins" and zona_de(7201) == "maule"
    assert zona_de(8101) == "nuble" and zona_de(8201) == "biobio" and zona_de(5101) is None
    d = pl.DataFrame({"cod_comuna": [6101, 8401, 5101]}).with_columns(expr_zona())
    assert d["zona"].to_list() == ["ohiggins", "biobio", None]


def test_cut_de_todo_el_ambito_sin_confundir_codigos():
    cut = _cut()
    assert set(AMBITO) == set(cut)
    # El código SII no es el CUT: Curicó es SII 7101 y CUT 7301; Talca es SII 7201 y CUT 7101.
    assert cut[7101] == 7301 and cut[7201] == 7101
    # Ñuble: CUT 16xxx, que coincide en número con códigos SII de la RM sur (16101…): nunca se cruzan.
    assert cut[8101] == 16101 and all(16101 <= cut[c] <= 16999 for c in ZONAS["nuble"])
    assert cut[8201] == 8101 and cut[6101] == 6101
    assert all(cut[c] // 1000 == 13 for c in GRAN_SANTIAGO)
    # Cada CUT regional es único (en la RM, Santiago Centro/Oeste/Sur comparten 13101).
    reg = [cut[c] for c in AMBITO if c not in GRAN_SANTIAGO]
    assert len(reg) == len(set(reg)) == 117


def test_factor_comunal_de_las_regiones():
    """Res. 28/2018 y 143/2021, Anexo 3 §3.3 (data/raw/sii_normativa/): grupos 0,90 y 0,80; el resto del país, 0,70."""
    f = pl.read_csv(REF / "factor_comunal.csv", separator=";")
    assert set(AMBITO) == set(f["cod_comuna"]) and f["cod_comuna"].n_unique() == f.height
    v = {r[0]: (r[2], r[3]) for r in f.iter_rows()}
    assert v[6101] == (0.9, 0.9) and v[6102] == (0.8, 0.8) and v[6206] == (0.7, 0.7)  # Rancagua, Machalí, Lolol
    assert v[8206] == (0.8, 0.9) and v[6205] == (0.7, 0.8) and v[7201] == (0.9, 0.9)  # Talcahuano, Santa Cruz, Talca


def test_conservador_de_cada_comuna_del_ambito():
    """Regiones: territorio del juzgado de letras (COT arts. 33, 34, 35 y 39 quáter) y art. 447."""
    c = pl.read_csv(REF / "cbr_por_comuna.csv", separator=";")
    cut = _cut()
    assert {cut[x] for x in AMBITO} == set(c["cut"]) and c["cut"].n_unique() == c.height
    cbr = dict(zip(c["cut"], c["cbr_probable"]))
    assert cbr[cut[7101]] == "Curicó" and cbr[cut[7201]] == "Talca" and cbr[cut[8101]] == "Chillán"
    assert cbr[cut[8412]] == "Yungay"  # Tucapel (Biobío) depende del juzgado de Yungay (Ñuble)
    assert cbr[cut[6305]] == "Peralillo" and cbr[cut[8212]] == "Talcahuano"  # Marchigüe, Hualpén


def test_comuna_chica_queda_como_un_solo_microbarrio():
    from src.features.barrios import MIN_VENTAS, fusionar

    d = pl.DataFrame({"manzana": list(range(1, 11)), "tramo": [0, 0, 1, 1, 2, 2, 3, 3, 4, 4], "ventas": [10] * 10})
    assert d["ventas"].sum() < MIN_VENTAS
    assert fusionar(d, MIN_VENTAS)["tramo"].n_unique() == 1


def test_busqueda_por_direccion_en_regiones():
    """Fixture sintético con direcciones al estilo del catastro de Talca y Concepción."""
    from src.producto import terreno as ter

    calles = ["1 SUR", "2 NORTE", "11 ORIENTE", "AV SAN MIGUEL", "BARROS ARANA", "O'HIGGINS", "COLO COLO", "PAICAVI", "LOS CARRERA", "CAUPOLICAN"]
    filas = [(f"{7201 if i < 25 else 8201}-{100 + i}-{i % 7 + 1}", f"{calles[i % 10]} {100 + 7 * i}") for i in range(50)]
    df = pl.DataFrame(filas, schema=["rol_id", "direccion"], orient="row")
    assert ter.buscar_en(df, "1 sur 100")["direccion"].to_list() == ["1 SUR 100"]
    assert ter.buscar_en(df, "barros arana 128")["direccion"].to_list() == ["BARROS ARANA 128"]
    assert ter.buscar_en(df, "Avenida San Miguel 121")["direccion"].to_list() == ["AV SAN MIGUEL 121"]


def test_selectores_agrupados_por_region():
    from src.titulos import app as modapp
    from src.titulos import estilo

    g = modapp.grupos_por_nombre()
    assert g["Talca"] == "Maule" and g["Chillán"] == "Ñuble" and g["Concepción"] == "Biobío" and g["Rancagua"] == "O'Higgins"
    assert g["Ñuñoa"] == "Gran Santiago"
    ops = modapp._ordenar_por_grupo([("7201", "Talca"), ("15105", "Ñuñoa"), ("13301", "Colina"), ("8101", "Chillán")])
    assert [v for v, _ in ops] == ["15105", "7201", "8101", "13301"]
    html = estilo.formulario("carpeta", "cod", ops, None, "rol", "", "ej", "Ir", grupos=modapp.grupos_por_codigo(ops))
    assert '<optgroup label="Maule"><option value="7201">Talca</option></optgroup>' in html
    assert '<optgroup label="Resto de la Región Metropolitana">' in html
    assert html.index("Gran Santiago") < html.index("Maule") < html.index("Ñuble")


def test_conservador_regional_en_la_carpeta():
    from src.producto.carpeta import cbr_de

    assert cbr_de(7201) == "CBR de Talca (probable)"
    assert cbr_de(8412) == "CBR de Yungay (probable)"
    assert cbr_de(15105) == "CBR de Santiago"
