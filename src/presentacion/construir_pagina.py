"""Arma la página del atlas: inyecta la geometría, los agregados y los enlaces en web/mapa.html → web/build/{mapa,index}.html.

Fase 10: una página por zona con la misma plantilla. Gran Santiago en web/build/index.html (+ data/); cada región en
web/build/zonas/{zona}/index.html (+ data/), servida en /mapa/{zona}/. Todas llevan el selector de zona.

Uso: python -m src.presentacion.construir_pagina   (después de geometria y agregados)
"""

from __future__ import annotations

import json

import polars as pl

from src.etl.common import NOMBRE_ZONA, REF, ROOT, URL_SERVICIO, ZONAS

WEB = ROOT / "web"


def enlaces(zona: str = "gran_santiago") -> dict:
    """Datos para enlazar el atlas con el servicio: URL base y, por CUT, los códigos SII de la comuna.

    El atlas usa el CUT; el servicio usa el código SII. Santiago (CUT 13101) tiene tres códigos SII
    (Centro, Oeste y Sur), así que cada CUT lleva una lista de [código, nombre]. Los microbarrios ya
    vienen con el código SII en su id (p. ej. 14109-M001), así que no necesitan esta tabla.
    """
    cut = pl.read_csv(REF / "comunas_cut.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32, "cut": pl.Utf8})
    nom = pl.read_csv(REF / "comunas.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32})
    t = cut.filter(pl.col("cod_comuna").is_in(ZONAS[zona])).join(nom, on="cod_comuna", how="left").sort("cod_comuna")
    filas: dict[str, list] = {}
    for r in t.iter_rows(named=True):
        filas.setdefault(r["cut"], []).append(r)
    # Una sola comuna SII: el nombre del mapa (con tildes). Varias: el nombre del F2890 las distingue (Santiago Centro/Oeste/Sur).
    cods = {c: [[r["cod_comuna"], r["nombre_mapa"] if len(rs) == 1 else str(r["nombre_f2890"]).title()] for r in rs] for c, rs in filas.items()}
    return {"servicio": URL_SERVICIO, "cods": cods}


def href(zona: str) -> str:
    return "/mapa/" if zona == "gran_santiago" else f"/mapa/{zona}/"


def zonas_con_datos() -> list[str]:
    return [z for z in ZONAS if (WEB / "data" / ("comunas.json" if z == "gran_santiago" else f"zonas/{z}/comunas.json")).exists()]


def main() -> None:
    plantilla = (WEB / "mapa.html").read_text(encoding="utf8")
    for marca in ("/*__GEO__*/null", "/*__DATA__*/null", "/*__ENLACES__*/null", "/*__ZONA__*/null"):
        if plantilla.count(marca) != 1:
            raise ValueError(f"la plantilla debe tener exactamente una marca {marca}")
    activas = zonas_con_datos()
    selector = [{"id": z, "nombre": NOMBRE_ZONA[z], "href": href(z)} for z in activas]
    for zona in activas:
        origen = WEB / "data" if zona == "gran_santiago" else WEB / "data" / "zonas" / zona
        destino = WEB / "build" if zona == "gran_santiago" else WEB / "build" / "zonas" / zona
        geo = (origen / "comunas.geojson").read_text(encoding="utf8")
        datos = (origen / "comunas.json").read_text(encoding="utf8")
        z = {"id": zona, "nombre": NOMBRE_ZONA[zona], "n": len(json.loads(geo)["features"]), "zonas": selector if len(activas) > 1 else []}
        html = (plantilla.replace("/*__GEO__*/null", geo).replace("/*__DATA__*/null", datos)
                .replace("/*__ENLACES__*/null", json.dumps(enlaces(zona), ensure_ascii=False))
                .replace("/*__ZONA__*/null", json.dumps(z, ensure_ascii=False)))
        (destino / "data").mkdir(parents=True, exist_ok=True)
        if zona == "gran_santiago":
            (destino / "mapa.html").write_text(html, encoding="utf8")
        # Archivos de apoyo (se publican junto a la página como data/…)
        for nombre in ("microbarrios.json", "microbarrios.geojson", "calles.json"):
            if (origen / nombre).exists():
                (destino / "data" / nombre).write_bytes((origen / nombre).read_bytes())
        # index.html: lo sirve el servicio en /mapa/ o /mapa/{zona}/ (src.titulos.construir_servicio lo copia junto a data/)
        (destino / "index.html").write_text(html, encoding="utf8")
        print(f"[pagina] {zona}: {(destino / 'index.html').relative_to(ROOT)} ({(destino / 'index.html').stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
