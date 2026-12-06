"""Enlaces cruzados atlas ↔ servicio: el atlas usa el CUT y el servicio el código SII; cada enlace debe caer en una comuna válida."""

import json
from pathlib import Path

import pytest

from src.etl.common import GRAN_SANTIAGO, URL_ATLAS
from src.presentacion.construir_pagina import enlaces
from src.producto import oportunidades_ui as opui

WEB = Path(__file__).resolve().parents[1] / "web"


def test_cada_codigo_sii_del_gran_santiago_tiene_un_cut():
    cods = [c for lista in enlaces()["cods"].values() for c, _ in lista]
    assert sorted(cods) == sorted(GRAN_SANTIAGO)  # los 36 códigos, cada uno una sola vez
    assert len(enlaces()["cods"]) == 34
    assert [n for _, n in enlaces()["cods"]["13101"]] == ["Santiago Centro", "Santiago Oeste", "Santiago Sur"]


def test_plantilla_tiene_una_marca_de_enlaces():
    assert (WEB / "mapa.html").read_text(encoding="utf8").count("/*__ENLACES__*/null") == 1


@pytest.mark.skipif(not (WEB / "data" / "comunas.json").exists(), reason="agregados no generados")
def test_cuts_del_atlas_coinciden_con_la_tabla():
    d = json.loads((WEB / "data" / "comunas.json").read_text(encoding="utf8"))
    assert {c["cut"] for c in d["comunas"]} == set(enlaces()["cods"])


@pytest.mark.skipif(not (WEB / "data" / "microbarrios.json").exists(), reason="agregados no generados")
def test_microbarrios_llevan_un_codigo_sii_de_su_comuna():
    m = json.loads((WEB / "data" / "microbarrios.json").read_text(encoding="utf8"))
    cods = enlaces()["cods"]
    for cut, filas in m["comunas"].items():
        validos = {str(c) for c, _ in cods[cut]}
        assert {f[0].split("-")[0] for f in filas} <= validos, cut


def test_enlace_mapa_desde_el_servicio():
    cut_de = {c: cut for cut, lista in enlaces()["cods"].items() for c, _ in lista}
    for cod in GRAN_SANTIAGO:
        url = opui.enlace_mapa(cod)
        assert url.startswith(URL_ATLAS + "#")
        p = url.split("#", 1)[1].split("-")
        # Formato que lee leerHash() del atlas: capa-esc-mN-sel-unidad-foco-escala-rel
        assert len(p) == 8 and p[0] == "desarrollo" and p[4] == "mb" and p[3] == p[5] == cut_de[cod]
    assert opui.enlace_mapa(99999) is None


def test_servicio_enlaza_al_mapa(monkeypatch):
    pytest.importorskip("fastapi")
    import importlib

    from fastapi.testclient import TestClient

    monkeypatch.setenv("PREINFORME_USUARIO", "prueba")
    monkeypatch.setenv("PREINFORME_CLAVE", "clave-de-prueba-larga-123")
    from src.titulos import app as modapp

    importlib.reload(modapp)
    assert "__ATLAS__" not in modapp.FORM + modapp.FORM_RECLAMO + modapp.PAGINA + modapp.PAGINA_ANCHA
    for txt in (modapp.FORM, modapp.FORM_RECLAMO, modapp.PAGINA, modapp.PAGINA_ANCHA):
        assert f'href="{URL_ATLAS}"' in txt
    monkeypatch.setattr(modapp, "comunas", lambda: ["Maipú"])
    assert f'href="{URL_ATLAS}"' in TestClient(modapp.app).get("/").text
