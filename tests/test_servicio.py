"""Servicio: arranque sin credenciales, rutas cerradas que siguen cerradas, y nombres de comuna con tildes."""

import importlib

import polars as pl
import pytest

from src.etl.common import GRAN_SANTIAGO, REF, nombre_comuna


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


def test_nombres_con_tildes_para_toda_la_rm():
    c = pl.read_csv(REF / "comunas.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32})
    rm = c.filter((pl.col("cod_comuna") // 1000).is_between(13, 16))
    t = pl.read_csv(REF / "comunas_rm_nombres.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32})
    assert sorted(t["cod_comuna"]) == sorted(rm["cod_comuna"]) and t["nombre"].n_unique() == t.height
    assert set(GRAN_SANTIAGO) <= set(t["cod_comuna"])
    assert nombre_comuna(15105, "NUNOA") == "Ñuñoa" and nombre_comuna(16303, "SAN JOSE DE MAIPO") == "San José de Maipo"
    assert nombre_comuna(5101, "VALPARAISO") == "Valparaiso"  # fuera de la RM: respaldo en formato título
