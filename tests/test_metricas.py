"""Medición agregada, contacto y privacidad (plan comercial, 06-12-2026): solo totales, sin datos personales."""

from __future__ import annotations

import datetime as dt
import importlib
import io
import json

import pytest

from src.comercial import reporte
from src.titulos import metricas as m


def test_herramienta_y_limpieza():
    assert m.herramienta("/") == "portada" and m.herramienta("/informe") == "titulos" and m.herramienta("/documentos") == "documentos"
    assert m.herramienta("/salud") is None and m.herramienta("/mapa/data/calles.json") is None and m.herramienta("/estadisticas") is None
    assert m.limpiar(" Instagram ") == "instagram" and m.limpiar("") == "directo" and m.limpiar("<script>x") == "scriptx"
    assert len(m.limpiar("a" * 300)) == 40


def test_origen_desde_url_o_referer_del_mismo_sitio():
    assert m.origen("utm_source=ig&utm_campaign=nunoa", None, "avalia.agentloop.lat") == ("ig", "nunoa")
    ref = "https://avalia.agentloop.lat/carpeta?utm_source=c-07"
    assert m.origen("", ref, "avalia.agentloop.lat") == ("c-07", "directo")
    assert m.origen("", "https://otro.cl/?utm_source=x", "avalia.agentloop.lat") == ("directo", "directo")


def test_contadores_y_volcado_sin_datos_personales():
    m.reiniciar_todo()
    d = dt.date(2026, 12, 8)
    for _ in range(3):
        m.registrar("visita", "carpeta", "ig", "a", dia=d)
    m.registrar("informe", "carpeta", "ig", "a", dia=d)
    with pytest.raises(ValueError):
        m.registrar("otro", "carpeta")
    buf = io.StringIO()
    v = json.loads(m.volcar(salida=buf))
    assert {(f["evento"], f["n"]) for f in v["metricas"]} == {("visita", 3), ("informe", 1)}
    assert set(v["metricas"][0]) == {"dia", "evento", "herramienta", "utm_source", "utm_campaign", "n"}  # nada más
    m.reiniciar_todo()


def _cliente(monkeypatch, **env):
    from fastapi.testclient import TestClient

    for k in ("PREINFORME_USUARIO", "PREINFORME_CLAVE", "CONTACTO_WHATSAPP", "CONTACTO_EMAIL"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from src.titulos import app as modapp

    importlib.reload(modapp)
    m.reiniciar_todo()
    return modapp, TestClient(modapp.app)


def test_el_servicio_cuenta_visitas_por_canal(monkeypatch):
    modapp, c = _cliente(monkeypatch)
    c.get("/?utm_source=ig&utm_campaign=nunoa")
    c.get("/carpeta")
    c.get("/salud")
    t = {(f["evento"], f["herramienta"], f["utm_source"]): f["n"] for f in m.totales()}
    assert t == {("visita", "portada", "ig"): 1, ("visita", "carpeta", "directo"): 1}
    assert "x-avalia-informe" not in c.get("/").headers
    assert c.get("/estadisticas").status_code in (401, 503)  # cerrada: pide clave, y sin credenciales configuradas no abre


def test_contacto_solo_con_variables_y_sin_rol(monkeypatch):
    modapp, c = _cliente(monkeypatch)
    assert "contacto?canal" not in c.get("/").text
    assert c.get("/contacto?canal=whatsapp", follow_redirects=False).status_code == 404
    modapp, c = _cliente(monkeypatch, CONTACTO_WHATSAPP="+56 9 0000 0000", CONTACTO_EMAIL="equipo@ejemplo.cl")
    t = c.get("/").text
    assert "demo para tu equipo" in t and "/contacto?canal=whatsapp&amp;h=portada" in t and "0000" not in t  # el número no va en la página
    r = c.get("/contacto?canal=whatsapp&h=carpeta", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("https://wa.me/56900000000?text=") and "rol" not in r.headers["location"]
    r = modapp.contacto(canal="correo", h="reclamo")  # httpx no acepta redirecciones a mailto:, se llama a la ruta directo
    assert r.status_code == 303 and r.headers["location"].startswith("mailto:equipo@ejemplo.cl")
    assert {(f["evento"], f["herramienta"]) for f in m.totales() if f["evento"] == "contacto"} == {("contacto", "carpeta"), ("contacto", "reclamo")}


def test_privacidad_y_referer_solo_en_el_sitio(monkeypatch):
    modapp, c = _cliente(monkeypatch)
    r = c.get("/privacidad")
    assert r.status_code == 200 and "Cómo tratamos tus datos" in r.text and "/privacidad" in c.get("/").text
    assert r.headers["referrer-policy"] == "same-origin"


def test_reporte_suma_el_ultimo_volcado_de_cada_arranque():
    f = lambda n, desde, hasta: "2026-12-08T10:00:00Z [inf] " + json.dumps(  # noqa: E731
        {"metricas": [{"dia": "2026-12-09", "evento": "visita", "herramienta": "carpeta", "utm_source": "ig", "utm_campaign": "a", "n": n},
                      {"dia": "2026-12-09", "evento": "informe", "herramienta": "carpeta", "utm_source": "ig", "utm_campaign": "a", "n": n // 2}],
         "desde": desde, "hasta": hasta})
    lineas = [f(4, "A", "1"), f(10, "A", "2"), "otra línea del log", f(6, "B", "1")]
    tot = reporte.sumar(reporte.leer_volcados(lineas))
    lunes = dt.date(2026, 12, 7)
    assert tot[(lunes, "ig", "visita")] == 16 and tot[(lunes, "ig", "informe")] == 8  # 10 (último de A) + 6 (B)
    assert "| 07-12-2026 | ig | 16 | 8 | 0 | 50% | 0% |" in reporte.tabla(tot)
