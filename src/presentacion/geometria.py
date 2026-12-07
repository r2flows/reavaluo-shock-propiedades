"""Polígonos comunales de cada zona del atlas (Gran Santiago y, desde la Fase 10, regiones centro-sur).

Fuente: chilemapas (pachadotdev), data_geojson/comunas/r13.geojson (límites comunales con código CUT),
guardado en data/raw/geo/comunas_r13.geojson. Se filtran las 34 comunas del estudio (las comunas SII
Santiago Centro/Oeste/Sur se representan en el polígono único de Santiago, CUT 13101) y las coordenadas
se redondean a 4 decimales (~11 m), lo que basta para una vista comunal.

Regiones (Fase 10): r06, r07, r08 y r16 de la misma fuente (data/raw/geo/comunas_r{06,07,08,16}.geojson).

Salidas: web/data/comunas.geojson                  Gran Santiago (properties: cut, nombre)
         web/data/zonas/{zona}/comunas.geojson     cada región
Uso: python -m src.presentacion.geometria
"""

from __future__ import annotations

import csv
import json

from src.etl.common import RAW, REF, ROOT, ZONAS

SALIDA = ROOT / "web" / "data" / "comunas.geojson"


ARCHIVOS = {"gran_santiago": ["r13"], "ohiggins": ["r06"], "maule": ["r07"], "nuble": ["r16"], "biobio": ["r08"]}


def salida(zona: str):
    return SALIDA if zona == "gran_santiago" else ROOT / "web" / "data" / "zonas" / zona / "comunas.geojson"


def mapa_cut(zona: str = "gran_santiago") -> dict[str, str]:
    """CUT → nombre del mapa de las comunas de la zona (el CUT viene de la equivalencia SII → CUT)."""
    cods = {str(c) for c in ZONAS[zona]}
    with open(REF / "comunas_cut.csv", encoding="utf8") as f:
        return {r["cut"]: r["nombre_mapa"] for r in csv.DictReader(f, delimiter=";") if r["cod_comuna"] in cods}


def _redondear(c):
    if isinstance(c[0], (int, float)):
        return [round(c[0], 4), round(c[1], 4)]
    out = [_redondear(x) for x in c]
    # quita vértices repetidos consecutivos que deja el redondeo
    if out and isinstance(out[0][0], float):
        dedup = [out[0]] + [p for i, p in enumerate(out[1:], 1) if p != out[i - 1]]
        return dedup if len(dedup) >= 4 else out
    return out


def zona_geo(zona: str) -> dict:
    nombres = mapa_cut(zona)
    feats = []
    for arch in ARCHIVOS[zona]:
        g = json.loads((RAW / "geo" / f"comunas_{arch}.geojson").read_text(encoding="utf8"))
        for f in g["features"]:
            cut = f["properties"]["codigo_comuna"].lstrip("0")
            if cut in nombres:
                feats.append({
                    "type": "Feature",
                    "properties": {"cut": cut, "nombre": nombres[cut]},
                    "geometry": {"type": f["geometry"]["type"], "coordinates": _redondear(f["geometry"]["coordinates"])},
                })
    faltan = set(nombres) - {f["properties"]["cut"] for f in feats}
    if faltan:
        raise ValueError(f"{zona}: comunas sin polígono: {faltan}")
    return {"type": "FeatureCollection", "features": feats}


def main() -> None:
    for zona in ZONAS:
        geo, out = zona_geo(zona), salida(zona)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(geo, separators=(",", ":")), encoding="utf8")
        print(f"[geometria] {zona}: {len(geo['features'])} comunas → {out.relative_to(ROOT)} ({out.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
