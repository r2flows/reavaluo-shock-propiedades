"""Servicio: arranque sin credenciales, rutas cerradas que siguen cerradas, y nombres de comuna con tildes."""

import importlib

import polars as pl
import pytest

from src.etl.common import AMBITO, GRAN_SANTIAGO, REF, nombre_comuna


def _app(monkeypatch, usuario=None, clave=None):
    pytest.importorskip("fastapi")
    for k, v in (("PREINFORME_USUARIO", usuario), ("PREINFORME_CLAVE", clave)):
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    from src.titulos import app as modapp

    return importlib.reload(modapp)


def _cerrada(modapp):
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient

    a = FastAPI()
    a.get("/cerrada", dependencies=[Depends(modapp.autenticar)])(lambda: "adentro")
    return TestClient(a)


def test_arranca_sin_credenciales(monkeypatch):
    from fastapi.testclient import TestClient

    modapp = _app(monkeypatch)
    assert TestClient(modapp.app).get("/salud").text == "ok"
    assert _cerrada(modapp).get("/cerrada", auth=("x", "y")).status_code == 503  # sin credenciales no se abre


def test_ruta_cerrada_con_credenciales(monkeypatch):
    modapp = _app(monkeypatch, "prueba", "clave-de-prueba-larga-123")
    c = _cerrada(modapp)
    assert c.get("/cerrada").status_code == 401
    assert c.get("/cerrada", auth=("prueba", "otra-clave-cualquiera-1")).status_code == 401
    assert c.get("/cerrada", auth=("prueba", "clave-de-prueba-larga-123")).status_code == 200


def test_clave_corta_no_habilita(monkeypatch):
    modapp = _app(monkeypatch, "prueba", "corta")
    assert _cerrada(modapp).get("/cerrada", auth=("prueba", "corta")).status_code == 503


def test_nombres_con_tildes_para_toda_la_rm_y_las_regiones():
    c = pl.read_csv(REF / "comunas.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32})
    rm = c.filter((pl.col("cod_comuna") // 1000).is_between(13, 16))
    t = pl.read_csv(REF / "comunas_nombres.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32})
    assert set(rm["cod_comuna"]) | set(AMBITO) == set(t["cod_comuna"]) and t["cod_comuna"].n_unique() == t.height
    assert set(GRAN_SANTIAGO) <= set(t["cod_comuna"])
    assert nombre_comuna(8101) == "Chillán" and nombre_comuna(7101) == "Curicó" and nombre_comuna(8401) == "Los Ángeles"
    assert nombre_comuna(15105, "NUNOA") == "Ñuñoa" and nombre_comuna(16303, "SAN JOSE DE MAIPO") == "San José de Maipo"
    assert nombre_comuna(5101, "VALPARAISO") == "Valparaiso"  # fuera de la RM: respaldo en formato título


def test_formularios_de_apertura_sin_campos_opcionales(monkeypatch):
    """Decisión del 06-12-2026: en las aperturas solo se piden comuna y rol o dirección, ambos obligatorios."""
    import re

    from fastapi.testclient import TestClient

    modapp = _app(monkeypatch)
    monkeypatch.setattr(modapp, "comunas", lambda: ["Maipú", "Ñuñoa"])
    monkeypatch.setattr(modapp, "_comunas_terreno", lambda: [(14109, "Maipú"), (15105, "Ñuñoa")])
    c = TestClient(modapp.app)
    for ruta in ("/titulos", "/reclamo", "/terreno", "/carpeta"):
        t = c.get(ruta).text
        form = re.search(r'<form class="tarjeta".*?</form>', t, re.S).group(0)
        campos = re.findall(r"<(input|select)\b[^>]*>", form)
        assert len(campos) == 2, ruta
        assert all("required" in m.group(0) for m in re.finditer(r"<(?:input|select)\b[^>]*>", form)), ruta
        assert 'type="file"' not in t and "opcional" not in t.lower(), ruta
        assert "Elige la comuna" in form and 'class="barra"' in t, ruta


def test_csp_permite_solo_las_fuentes(monkeypatch):
    from fastapi.testclient import TestClient

    modapp = _app(monkeypatch)
    csp = TestClient(modapp.app).get("/").headers["content-security-policy"]
    assert "font-src https://fonts.gstatic.com" in csp and "script-src" not in csp


def test_dominio_canonico_redirige_la_url_de_railway(monkeypatch):
    from fastapi.testclient import TestClient

    modapp = _app(monkeypatch)
    viejo = {"host": "preinforme-titulos-production.up.railway.app"}
    c = TestClient(modapp.app)
    assert c.get("/carpeta?x=1", headers=viejo, follow_redirects=False).status_code == 200  # sin la variable no redirige
    monkeypatch.setattr(modapp, "DOMINIO_CANONICO", "avalia.agentloop.lat")
    r = c.get("/carpeta?x=1", headers=viejo, follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "https://avalia.agentloop.lat/carpeta?x=1"
    assert c.get("/salud", headers=viejo, follow_redirects=False).status_code == 200  # chequeo de salud de Railway
    assert c.get("/carpeta", headers={"host": "avalia.agentloop.lat"}, follow_redirects=False).status_code == 200


def test_marca_avalia_y_noindex_en_paginas_por_rol(monkeypatch):
    from fastapi.testclient import TestClient

    modapp = _app(monkeypatch)
    t = TestClient(modapp.app).get("/").text
    assert "<title>Avalia · Avalúo y propiedades de Santiago y la zona centro-sur</title>" in t and "noindex" not in t and 'name="description"' in t
    assert 'class="marca"' in t and ">Avalia <span>" in t
    assert "noindex" in modapp.PAGINA_PRIVADA and "noindex" in modapp.PAGINA_ANCHA and "noindex" not in modapp.PAGINA
