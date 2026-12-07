"""Hitos reales de OpenStreetMap para ubicar los microbarrios: barrio, Metro más cercano y plazas o parques.

Descarga (una sola vez, autorizada por el usuario; uso justo de Overpass): dos consultas sobre el bbox del Gran
Santiago, que se guardan inmutables en data/raw/osm/:
  calles_<fecha>.csv   nombres de vías (way[highway][name]), para la ortografía en src.presentacion.nombres
  hitos_<fecha>.json   place=neighbourhood|quarter, leisure=park, place=square, station=subway, railway=station
Datos © colaboradores de OpenStreetMap, licencia ODbL.

Asignación al centro del microbarrio (punto representativo de su polígono aproximado):
  barrio = nodo neighbourhood/quarter más cercano a ≤ 700 m
  metro  = estación de Metro (o tren) más cercana, con distancia
  plazas = hasta 2 parques o plazas con nombre a ≤ 400 m
Salida: data/staging/microbarrio_hitos.parquet
Regiones (Fase 10): las mismas dos consultas sobre la caja de cada región → calles_{zona}_<fecha>.csv y
hitos_{zona}_<fecha>.json. La salida reúne todas las zonas.
Uso: scripts/correr.sh --mem 2G src.presentacion.hitos_osm [--descargar]
"""

from __future__ import annotations

import datetime as dt
import json
import math
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import polars as pl
from shapely.geometry import shape

from src.etl.common import RAW, ROOT, STAGING, ZONAS

DIR = RAW / "osm"
URL = "https://overpass-api.de/api/interpreter"
# Instancias públicas listadas en wiki.openstreetmap.org/wiki/Overpass_API (mismo uso justo): se prueba en orden.
URLS = (URL, "https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter")


def valido(cuerpo: bytes, tipo: str) -> bool:
    """Overpass a veces responde 200 con una página de error (runtime error): eso no son datos."""
    if b"runtime error" in cuerpo[:2000] or cuerpo.lstrip().startswith(b"<"):
        return False
    if tipo == "hitos":
        try:
            return "elements" in json.loads(cuerpo)
        except ValueError:
            return False
    return len(cuerpo) > 1000
UA = "atlas-avaluo-santiago/0.1 (investigacion academica)"
BBOX = "-33.75,-70.95,-33.25,-70.30"


def consultas(bbox: str) -> tuple[str, str]:
    calles = f'[out:csv(name;false)][timeout:300];way["highway"]["name"]({bbox});out tags;'
    hitos = f"""[out:json][timeout:300];
(
  nwr["place"~"^(neighbourhood|quarter)$"]["name"]({bbox});
  nwr["leisure"="park"]["name"]({bbox});
  nwr["place"="square"]["name"]({bbox});
  nwr["station"="subway"]["name"]({bbox});
  nwr["railway"="station"]["name"]({bbox});
);
out center tags;"""
    return calles, hitos


Q_CALLES, Q_HITOS = consultas(BBOX)
KX = math.cos(math.radians(33.5))


def bbox_zona(zona: str) -> str:
    """Caja sur,oeste,norte,este de Overpass a partir de la caja de Nominatim de la zona."""
    if zona == "gran_santiago":
        return BBOX
    from src.presentacion.geocodificar import viewbox

    o, n, e, s_ = viewbox(zona).split(",")
    return f"{s_},{o},{n},{e}"


def archivo(tipo: str, zona: str):
    """Último archivo descargado de la zona (el Gran Santiago usa los nombres sin zona: calles_<fecha>.csv)."""
    ext = "csv" if tipo == "calles" else "json"
    patron = f"{tipo}_2*.{ext}" if zona == "gran_santiago" else f"{tipo}_{zona}_*.{ext}"
    buenos = [f for f in sorted(DIR.glob(patron)) if valido(f.read_bytes(), tipo)]  # se ignoran descargas fallidas
    return buenos[-1] if buenos else None
SAL = STAGING / "microbarrio_hitos.parquet"


def bajar(q: str, destino) -> None:
    tipo = "hitos" if destino.name.startswith("hitos") else "calles"
    datos = urllib.parse.urlencode({"data": q}).encode()
    cuerpo = None
    for intento in range(4):  # Overpass responde 429/502/504 o no responde cuando está cargado: otra instancia o reintento
        url = URLS[intento % len(URLS)]
        try:
            req = urllib.request.Request(url, data=datos, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=300) as r:
                cuerpo = r.read()
            if valido(cuerpo, tipo):
                break
            print(f"[hitos_osm] {url}: respuesta de error, no datos", flush=True)
            cuerpo = None
            time.sleep(30 * (intento + 1))
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code not in (429, 502, 503, 504):
                raise
            print(f"[hitos_osm] {url}: {e}; reintento con otra instancia en {30 * (intento + 1)} s", flush=True)
            time.sleep(30 * (intento + 1))
    if cuerpo is None:
        raise SystemExit("[hitos_osm] Overpass no respondió")
    destino.write_bytes(cuerpo)
    print(f"[hitos_osm] descargado {destino.relative_to(ROOT)} ({len(cuerpo) / 1024:.0f} KB)", flush=True)


def m(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot((a[0] - b[0]) * 111_320 * KX, (a[1] - b[1]) * 110_570)


def ultimo(patron: str):
    xs = sorted(DIR.glob(patron))
    return xs[-1] if xs else None


def una_zona(zona: str) -> pl.DataFrame | None:
    global KX
    from src.presentacion.microgeo import LAT_ZONA, salida

    KX = math.cos(math.radians(LAT_ZONA[zona]))
    DIR.mkdir(parents=True, exist_ok=True)
    if "--descargar" in sys.argv and (archivo("hitos", zona) is None or archivo("calles", zona) is None):
        hoy = dt.datetime.now().strftime("%Y-%m-%dT%H%M")  # con hora: no choca con una descarga fallida del mismo día
        qc, qh = consultas(bbox_zona(zona))
        for q, tipo, nombre in ((qc, "calles", f"calles_{zona}_{hoy}.csv"), (qh, "hitos", f"hitos_{zona}_{hoy}.json")):
            if archivo(tipo, zona) is None and not (DIR / nombre).exists():  # data/raw es inmutable: nunca se sobrescribe
                bajar(q, DIR / nombre)
    fh = archivo("hitos", zona)
    if fh is None:
        print(f"[hitos_osm] {zona}: falta data/raw/osm/hitos_*.json; correr con --descargar")
        return None
    if not salida(zona).exists():
        return None
    els = json.loads(fh.read_text(encoding="utf8"))["elements"]
    barrios, metros, plazas = [], [], []
    for e in els:
        t = e.get("tags", {})
        p = (e["lon"], e["lat"]) if "lon" in e else ((e["center"]["lon"], e["center"]["lat"]) if "center" in e else None)
        if p is None or not t.get("name"):
            continue
        if t.get("place") in ("neighbourhood", "quarter"):
            barrios.append((t["name"], p))
        elif t.get("station") == "subway" or t.get("railway") == "station":
            es_metro = t.get("station") == "subway" or "metro" in (t.get("network", "") + t.get("operator", "")).lower()
            metros.append((t["name"], p, "Metro" if es_metro else "Tren"))
        elif t.get("leisure") == "park" or t.get("place") == "square":
            plazas.append((t["name"], p))
    # Una estación aparece como varios elementos (andenes, nodos): se deduplican por nombre y cercanía
    uniq = []
    for n, p, tipo in metros:
        if not any(n == u[0] and m(p, u[1]) < 400 for u in uniq):
            uniq.append((n, p, tipo))
    metros = uniq
    feats = json.loads(salida(zona).read_text())["features"]
    filas = []
    for f in feats:
        c = shape(f["geometry"]).representative_point()
        c = (c.x, c.y)
        b = min(((m(c, p), n) for n, p in barrios), default=(1e9, None))
        mt = min(((m(c, p), n, tipo) for n, p, tipo in metros), default=(1e9, None, None))
        cerca = sorted((m(c, p), n) for n, p in plazas if m(c, p) <= 400)
        nombres_pl = list(dict.fromkeys(n for _, n in cerca))[:2]
        filas.append({
            "microbarrio_id": f["properties"]["id"],
            "barrio": b[1] if b[0] <= 700 else None,
            "metro": (f"{mt[2]} {mt[1]}" if mt[2] == "Tren" or not mt[1].lower().startswith("metro") else mt[1]) if mt[1] else None,
            "metro_m": round(mt[0], -1) if mt[1] else None,
            "plazas": " · ".join(nombres_pl) or None,
        })
    d = pl.DataFrame(filas)
    print(f"[hitos_osm] {zona} OSM: {len(barrios)} barrios, {len(metros)} estaciones, {len(plazas)} parques/plazas (de {fh.name})")
    print(f"[hitos_osm] {d.height} microbarrios: {d['barrio'].is_not_null().sum()} con barrio, {(d['metro_m'] <= 1000).sum()} con estación a ≤ 1 km, {d['plazas'].is_not_null().sum()} con plaza/parque a ≤ 400 m")
    return d


def main() -> None:
    partes = [d for z in ZONAS if (d := una_zona(z)) is not None]
    pl.concat(partes, how="diagonal_relaxed").write_parquet(SAL)
    print(f"[hitos_osm] → {SAL.relative_to(ROOT)}")




if __name__ == "__main__":
    main()
