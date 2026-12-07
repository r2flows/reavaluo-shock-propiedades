"""src.publicar: detección de datos viejos y cobertura de la prueba de humo."""

import os

import pytest

from src import publicar as pub


def test_desactualizados(tmp_path):
    nuevo, viejo = tmp_path / "nuevo.parquet", tmp_path / "viejo.parquet"
    nuevo.write_text("x")
    viejo.write_text("x")
    os.utime(viejo, (1_000, 1_000))
    cambio = {"a.py": 2_000.0, "b.py": 0.0}.get
    malos = pub.desactualizados({str(nuevo): ("a.py",), str(viejo): ("b.py", "a.py"), str(tmp_path / "falta.parquet"): ("b.py",)}, cambio)
    assert len(malos) == 2 and any("viejo.parquet" in m and "a.py" in m for m in malos) and any(m.startswith("falta") for m in malos)


def test_productores_apuntan_a_modulos_existentes():
    for mods in pub.PRODUCTORES.values():
        for m in mods:
            assert (pub.ROOT / m).is_file(), m


def test_empaquetar_publica_solo_archivos_con_productor():
    from src.titulos import empaquetar

    fuentes = {str(src) for src, _, _ in empaquetar.TABLAS.values()}
    assert fuentes <= set(pub.PRODUCTORES), fuentes - set(pub.PRODUCTORES)


def test_prueba_de_humo_cubre_todas_las_rutas(monkeypatch):
    pytest.importorskip("fastapi")
    import importlib

    monkeypatch.setenv("PREINFORME_USUARIO", "prueba")
    monkeypatch.setenv("PREINFORME_CLAVE", "clave-de-prueba-larga-123")
    from src.titulos import app as modapp

    importlib.reload(modapp)
    gets = {r.path for r in modapp.app.routes if "GET" in getattr(r, "methods", set())}
    posts = {r.path for r in modapp.app.routes if "POST" in getattr(r, "methods", set())}
    # /estadisticas (clave) y /contacto (depende de CONTACTO_* en el entorno) se prueban en tests/test_metricas.py
    probadas = {g.split("?")[0] for g, _, _ in pub.GETS} | {"/version", "/mapa/data/{nombre}", "/estadisticas", "/contacto"}
    # Atlas por región: se prueba con /mapa/maule (GETS y JSON_ATLAS de src.publicar)
    probadas |= {"/mapa/{zona}", "/mapa/{zona}/", "/mapa/{zona}/data/{nombre}"}
    assert gets <= probadas, gets - probadas
    # las cuatro que prueba probar() con el rol de muestra, más /documentos (subida de PDF: tests/test_documentos.py)
    assert posts == {"/informe", "/reclamo", "/terreno", "/carpeta", "/documentos"}
    assert [f"/mapa/{z}data/{f}" for z in ("", "maule/") for f in modapp.ATLAS_JSON] == pub.JSON_ATLAS
