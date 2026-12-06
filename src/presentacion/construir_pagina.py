"""Arma la página del atlas: inyecta la geometría y los agregados en web/mapa.html → web/build/mapa.html.

Uso: python -m src.presentacion.construir_pagina   (después de geometria y agregados)
"""

from __future__ import annotations

import json

import polars as pl

from src.etl.common import GRAN_SANTIAGO, REF, ROOT, URL_SERVICIO

WEB = ROOT / "web"


def enlaces() -> dict:
    """Datos para enlazar el atlas con el servicio: URL base y, por CUT, los códigos SII de la comuna.

    El atlas usa el CUT; el servicio usa el código SII. Santiago (CUT 13101) tiene tres códigos SII
    (Centro, Oeste y Sur), así que cada CUT lleva una lista de [código, nombre]. Los microbarrios ya
    vienen con el código SII en su id (p. ej. 14109-M001), así que no necesitan esta tabla.
    """
    cut = pl.read_csv(REF / "comunas_cut.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32, "cut": pl.Utf8})
    nom = pl.read_csv(REF / "comunas.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32})
    t = cut.filter(pl.col("cod_comuna").is_in(GRAN_SANTIAGO)).join(nom, on="cod_comuna", how="left").sort("cod_comuna")
    filas: dict[str, list] = {}
    for r in t.iter_rows(named=True):
        filas.setdefault(r["cut"], []).append(r)
    # Una sola comuna SII: el nombre del mapa (con tildes). Varias: el nombre del F2890 las distingue (Santiago Centro/Oeste/Sur).
    cods = {c: [[r["cod_comuna"], r["nombre_mapa"] if len(rs) == 1 else str(r["nombre_f2890"]).title()] for r in rs] for c, rs in filas.items()}
    return {"servicio": URL_SERVICIO, "cods": cods}


def main() -> None:
    plantilla = (WEB / "mapa.html").read_text(encoding="utf8")
    geo = (WEB / "data" / "comunas.geojson").read_text(encoding="utf8")
    datos = (WEB / "data" / "comunas.json").read_text(encoding="utf8")
    for marca in ("/*__GEO__*/null", "/*__DATA__*/null", "/*__ENLACES__*/null"):
        if plantilla.count(marca) != 1:
            raise ValueError(f"la plantilla debe tener exactamente una marca {marca}")
    html = (plantilla.replace("/*__GEO__*/null", geo).replace("/*__DATA__*/null", datos)
            .replace("/*__ENLACES__*/null", json.dumps(enlaces(), ensure_ascii=False)))
    salida = WEB / "build" / "mapa.html"
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(html, encoding="utf8")
    # Archivo de apoyo (se publica junto a la página como data/microbarrios.json)
    (salida.parent / "data").mkdir(exist_ok=True)
    for nombre in ("microbarrios.json", "microbarrios.geojson", "calles.json"):
        origen = WEB / "data" / nombre
        if origen.exists():
            (salida.parent / "data" / nombre).write_bytes(origen.read_bytes())
    # Sitio para Railway: index.html + Dockerfile/Caddyfile (web/deploy/)
    (salida.parent / "index.html").write_text(html, encoding="utf8")
    for nombre in ("Dockerfile", "Caddyfile"):
        (salida.parent / nombre).write_bytes((WEB / "deploy" / nombre).read_bytes())
    # Copia de data/ con otro nombre: `railway up` respeta el .gitignore del repo, que excluye "data/"
    (salida.parent / "sitio_datos").mkdir(exist_ok=True)
    for f in (salida.parent / "data").iterdir():
        (salida.parent / "sitio_datos" / f.name).write_bytes(f.read_bytes())
    print(f"[pagina] {salida.relative_to(ROOT)} ({salida.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
