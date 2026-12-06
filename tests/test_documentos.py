"""Documentos de la propiedad (/documentos): lista de qué pedir y expediente cruzado, sin guardar nada.

Todos los textos de documentos son sintéticos, con nombres y RUT inventados (CLAUDE.md: nada de datos personales reales).
"""

from __future__ import annotations

import datetime as dt
import importlib
import re

import polars as pl
import pytest

from src.etl.common import REF
from src.titulos import certificados as cert
from src.titulos import documentos as doc

HOY = dt.date(2026, 12, 6)

TGR = [
    ("TESORERÍA GENERAL DE LA REPÚBLICA. Certificado de deuda de contribuciones de bienes raíces. Comuna de Ñuñoa, Rol: 10-1. "
     "Cuotas: 2-2026, 3-2026. Total a pagar: $812.400. Emitido el 01-12-2026.", 812400.0, False),
    ("Tesorería General de la República — Certificado de Deuda de Contribuciones. Rol 10-1. Deuda total $1.250.000 al 30-11-2026. "
     "Incluye reajustes, intereses y multas.", 1250000.0, False),
    ("TESORERIA GENERAL DE LA REPUBLICA certificado de deuda de contribuciones de bienes raices, rol 10-1 comuna Nunoa: "
     "el rol consultado no registra deuda de contribuciones a la fecha 02-12-2026.", 0.0, True),
    ("Tesorería General de la República. Certificado: contribuciones de bienes raíces. Rol: 10-1. No existen deudas para el rol consultado. "
     "Fecha de emisión 15-10-2026.", 0.0, True),
    ("TESORERÍA GENERAL DE LA REPÚBLICA. Certificado de deuda de contribuciones. Rol: 10-1. Monto adeudado: $45.300. Emitido 03-12-2026 "
     "para el semestre en curso.", 45300.0, False),
]
CIP = [
    ("ILUSTRE MUNICIPALIDAD DE ÑUÑOA, DIRECCIÓN DE OBRAS. CERTIFICADO DE INFORMACIONES PREVIAS N° 1234 del 15-11-2026. Rol 10-1. "
     "Zona: Z-3. Usos de suelo permitidos: residencial, equipamiento de comercio. Afecto a utilidad pública: SÍ, por ensanche.", "Z-3", True, "residencial"),
    ("Dirección de Obras Municipales. Certificado de Informaciones Previas. Rol de avalúo 10-1. Zona ZU-2. "
     "Usos permitidos: vivienda y equipamiento. Declaratoria de utilidad pública: NO. Santiago, 02-10-2026.", "ZU-2", False, "vivienda"),
    ("MUNICIPALIDAD DE MACUL. CERTIFICADO DE INFORMACIONES PREVIAS N° 77, fecha 20-09-2026, rol 7842-1. Zona: E-A1. "
     "Usos de suelo permitidos: equipamiento, actividades productivas inofensivas. Afectación a utilidad pública: no.", "E-A1", False, "equipamiento"),
    ("Certificado de informaciones previas emitido por la Dirección de Obras el 05-08-2026 para el rol 10-1. Zona H 1. "
     "Usos permitidos: residencial unifamiliar. Afecta a utilidad pública: sí (apertura de calle).", "H 1", True, "residencial"),
    ("CERTIFICADO DE INFORMACIONES PREVIAS. Rol 10-1. Zona: ZR-4. Usos de suelo permitidos: habitacional, áreas verdes. "
     "Afecto a utilidad pública: NO. Ñuñoa, 11-11-2026.", "ZR-4", False, "habitacional"),
]
RECEPCION = [
    ("DIRECCIÓN DE OBRAS MUNICIPALES. CERTIFICADO DE RECEPCIÓN FINAL N° 55. Rol 10-1. Superficie total edificada: 150,00 m2. "
     "Destino: vivienda. Fecha 03-04-1998.", 150.0),
    ("Certificado de Recepción Definitiva de Obras de Edificación N° 812 del 12-06-2005. Rol 10-1. Superficie construida: 214 m². "
     "Destino habitacional.", 214.0),
    ("MUNICIPALIDAD DE ÑUÑOA. RECEPCIÓN FINAL de ampliación, rol 10-1, permiso N° 33 de 2010. Superficie que se recibe: 52,5 mts. "
     "Fecha 09-09-2011.", 52.5),
    ("Dirección de Obras. Certificado de recepción final N° 4. Rol 10-1. Superficie recibida: 1.120,40 m2 en cuatro pisos. "
     "Fecha 30-01-2015.", 1120.4),
    ("CERTIFICADO DE RECEPCIÓN FINAL. Rol 10-1. Superficie edificada 266 m2. Destino vivienda. Fecha 14-03-2019.", 266.0),
]
DOMINIO = ("CONSERVADOR DE BIENES RAÍCES DE SANTIAGO. Certifico que la inscripción de fojas 12.345 número 9.876 del Registro de Propiedad "
           "del año 2013, a nombre de JUANA PRUEBA INVENTADA, cédula nacional de identidad número 11.111.111-1, se encuentra vigente "
           "al 01-12-2026. Rol de avalúo 10-1.")


@pytest.mark.parametrize("texto,deuda,sin", TGR)
def test_lee_certificado_de_deuda(texto, deuda, sin):
    L = cert.leer_texto("tgr.pdf", texto)
    assert L.tipo == "deuda de contribuciones" and L.deuda_clp == deuda and L.sin_deuda == sin
    assert L.personas == []  # de la Tesorería no se extraen nombres ni RUT


@pytest.mark.parametrize("texto,zona,afecto,uso", CIP)
def test_lee_informaciones_previas(texto, zona, afecto, uso):
    L = cert.leer_texto("cip.pdf", texto)
    assert L.tipo == "informaciones previas" and L.zona == zona and L.utilidad_publica is afecto and uso in L.usos


@pytest.mark.parametrize("texto,m2", RECEPCION)
def test_lee_recepcion_final(texto, m2):
    L = cert.leer_texto("rf.pdf", texto)
    assert L.tipo == "recepción final" and L.m2_recibidos == pytest.approx(m2)


def test_los_certificados_del_conservador_siguen_igual():
    L = cert.leer_texto("dominio.pdf", DOMINIO)
    assert cert.tipo_documento(DOMINIO) == "conservador" and L.tipo == "dominio vigente"
    assert L.inscripciones[0]["fojas"] == "12.345" and L.inscripciones[0]["anio"] == 2013


def _ctx(**k) -> dict:
    base = {"rid": "15105-10-1", "comuna": "Ñuñoa", "rol": {"direccion": "CALLE INVENTADA 123", "destino": "H", "avaluo_total": 100_000_000, "contrib_semestral": 400_000},
            "x": {"transf": pl.DataFrame({"fecha_escritura": [dt.date(2013, 10, 1)], "fecha_inscripcion": [dt.date(2013, 11, 22)], "monto_uf_norm": [5000.0]})},
            "alertas": [], "sup_construida": 266.0, "cbr": "CBR de Santiago", "cbr_santiago": True,
            "ultima_inscripcion": dt.date(2013, 11, 22), "copropiedad": False, "d": {}}
    base.update(k)
    return base


def _al(textos: list[str], **k) -> list[tuple[str, str, str]]:
    return doc.cruzar([cert.leer_texto(f"d{i}.pdf", t) for i, t in enumerate(textos)], _ctx(**k), hoy=HOY)


def test_cruce_deuda():
    assert ("Deuda de contribuciones", "alta") in {(t, n) for t, n, _ in _al([TGR[0][0]])}
    assert ("Deuda de contribuciones", "ok") in {(t, n) for t, n, _ in _al([TGR[2][0]])}
    viejo = [x for x in _al([TGR[3][0]]) if "vale un mes" in x[2]]  # emitido el 15-10-2026
    assert viejo and viejo[0][1] == "media"


def test_cruce_superficie_recibida_contra_catastro():
    al = _al([RECEPCION[0][0]])  # 150 m² recibidos vs 266 m² en el SII
    assert any(n == "media" and "116 m² sin recepción" in x for _, n, x in al)
    assert any(n == "ok" for _, n, _x in _al([RECEPCION[4][0]]))
    assert any(n == "info" for _, n, _x in _al([RECEPCION[0][0]], sup_construida=None))


def test_cruce_informaciones_previas():
    al = _al([CIP[0][0]])
    assert any(n == "alta" and "utilidad pública" in x for _, n, x in al)
    al = _al([CIP[2][0]])  # sin vivienda entre los usos y el rol es habitacional
    assert any(n == "media" and "vivienda" in x for _, n, x in al)
    assert not any(n == "media" for _, n, _x in _al([CIP[4][0]]))  # «habitacional» cuenta como vivienda


def test_semaforo_marca_lo_que_falta():
    ls = [cert.leer_texto("t.pdf", TGR[2][0])]
    sem = dict(doc.semaforo(ls, doc.cruzar(ls, _ctx(), hoy=HOY)))
    assert sem["Deuda de contribuciones"] == "sin alertas"
    assert sem["Dominio y títulos"] == sem["Gravámenes y prohibiciones"] == "falta el documento"
    assert "Construcciones" not in sem  # opcional: solo aparece si se sube o si hay alertas


def test_tramites_y_conservadores_de_referencia():
    t = pl.read_csv(REF / "tramites_documentos.csv", separator=";")
    assert t.columns == ["id", "cbr", "como", "url", "costo", "plazo", "datos", "estado", "fuente", "fecha_consulta"]
    assert set(t["estado"]) <= {"verificado", "por_verificar"} and t.filter(pl.col("estado") == "verificado")["fuente"].null_count() == 0
    assert doc.ficha_tramite("dominio", True)["costo"].startswith("$4.600") and doc.ficha_tramite("dominio", False)["estado"] == "por_verificar"
    assert doc.ficha_tramite("tgr", True)["costo"] == "Gratis"
    c = pl.read_csv(REF / "cbr_por_comuna.csv", separator=";")
    assert c.filter((pl.col("cbr_probable") == "Santiago") & (pl.col("estado") == "verificado")).height == 22
    assert c.filter(pl.col("comuna") == "La Florida")["estado"][0] == "por_verificar"


def test_lista_trae_que_pedir_y_formulario_de_subida():
    h = doc.html_lista(_ctx())
    assert "Qué pedir" in h and "$4.600" in h and "(por verificar)" in h and "22-11-2013" in h and "266 m²" in h
    form = re.search(r'<form class="tarjeta no-print".*?</form>', h, re.S).group(0)
    visibles = [m for m in re.findall(r"<input\b[^>]*>", form) if 'type="hidden"' not in m]
    assert len(visibles) == 1 and 'type="file"' in visibles[0] and "required" in visibles[0]
    assert 'enctype="multipart/form-data"' in form


def _cliente(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.delenv("PREINFORME_USUARIO", raising=False)
    monkeypatch.delenv("PREINFORME_CLAVE", raising=False)
    from src.titulos import app as modapp

    importlib.reload(modapp)
    monkeypatch.setattr(modapp, "_comunas_terreno", lambda: [(15105, "Ñuñoa")])
    monkeypatch.setattr(modapp.docs, "contexto", lambda rid, comuna: _ctx(rid=rid, comuna=comuna))
    return modapp, TestClient(modapp.app)


def test_apertura_por_get_con_dos_campos_obligatorios(monkeypatch):
    _, c = _cliente(monkeypatch)
    t = c.get("/documentos").text
    form = re.search(r'<form class="tarjeta".*?</form>', t, re.S).group(0)
    assert 'method="get"' in form and len(re.findall(r"<(?:input|select)\b", form)) == 2
    assert all("required" in m for m in re.findall(r"<(?:input|select)\b[^>]*>", form))
    r = c.get("/documentos?cod=15105&rol=10-1")
    assert r.status_code == 200 and "Qué pedir" in r.text and "Conservador" in r.text


def test_expediente_en_memoria_sin_escribir_archivos(monkeypatch):
    modapp, c = _cliente(monkeypatch)
    import builtins
    import pathlib

    abiertos = []
    open_real = builtins.open

    def espia(f, mode="r", *a, **k):
        if any(x in mode for x in "wax+"):
            abiertos.append(str(f))
        return open_real(f, mode, *a, **k)

    monkeypatch.setattr(builtins, "open", espia)
    monkeypatch.setattr(pathlib.Path, "write_text", lambda *a, **k: abiertos.append("write_text"))
    monkeypatch.setattr(pathlib.Path, "write_bytes", lambda *a, **k: abiertos.append("write_bytes"))
    archivos = [("archivos", ("tgr.txt", TGR[0][0].encode(), "text/plain")), ("archivos", ("dom.txt", DOMINIO.encode(), "text/plain"))]
    r = c.post("/documentos", data={"cod": "15105", "rol": "10-1"}, files=archivos)
    assert r.status_code == 200 and "Expediente cruzado" in r.text and "$812.400" in r.text
    assert abiertos == []
    assert c.post("/documentos", data={"cod": "15105", "rol": "10-1"}).status_code == 400  # sin documentos


def test_subida_grande_se_rechaza_antes_de_leerla(monkeypatch):
    modapp, c = _cliente(monkeypatch)
    assert modapp.MultiPartParser.max_file_size > modapp.MAX_SUBIDA_BYTES  # ninguna parte se pasa a disco
    r = c.post("/documentos", content=b"x", headers={"content-type": "multipart/form-data; boundary=z", "content-length": str(modapp.MAX_SUBIDA_BYTES + 1)})
    assert r.status_code == 413
