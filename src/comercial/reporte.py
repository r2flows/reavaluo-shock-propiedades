"""Reporte del embudo por canal a partir de los logs del servicio (medición agregada de src/titulos/metricas.py).

Uso:
    railway logs --service preinforme-titulos --project <id> --environment production > privado/comercial/logs_AAAAMMDD.txt
    uv run python -m src.comercial.reporte privado/comercial/logs_*.txt [--desde 2026-12-08]

Lee las líneas JSON {"metricas": [...], "desde": ..., "hasta": ...}. Cada proceso vuelca totales acumulados desde su
arranque («desde»), así que se toma el último volcado de cada «desde» y se suman. Las otras líneas del log se ignoran.
Los logs exportados van en privado/ (fuera de git). El reporte solo tiene totales: no hay IP, roles ni nombres.

Salida: por semana (lunes) y canal (utm_source), visitas, informes, clics de contacto y las tasas
informe/visita (activación) y contacto/informe. Es la tabla del ritmo semanal de docs/comercial/plan.md §5.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from collections import defaultdict
from pathlib import Path


def leer_volcados(lineas) -> list[dict]:
    """Último volcado de cada arranque («desde»)."""
    ultimos: dict[str, dict] = {}
    for linea in lineas:
        i = linea.find('{"metricas"')
        if i < 0:
            continue
        try:
            v = json.loads(linea[i:].strip())
        except ValueError:
            continue
        if "desde" in v and (v["desde"] not in ultimos or v.get("hasta", "") > ultimos[v["desde"]].get("hasta", "")):
            ultimos[v["desde"]] = v
    return list(ultimos.values())


def sumar(volcados: list[dict], desde: dt.date | None = None) -> dict[tuple, int]:
    """(lunes de la semana, utm_source, evento) → total. Se suman todos los arranques."""
    tot: dict[tuple, int] = defaultdict(int)
    for v in volcados:
        for f in v["metricas"]:
            dia = dt.date.fromisoformat(f["dia"])
            if desde and dia < desde:
                continue
            lunes = dia - dt.timedelta(days=dia.weekday())
            tot[(lunes, f["utm_source"], f["evento"])] += int(f["n"])
    return tot


def tabla(tot: dict[tuple, int]) -> str:
    def pct(a: int, b: int) -> str:
        return f"{100 * a / b:.0f}%" if b else "—"

    filas = sorted({(l, s) for l, s, _ in tot}, key=lambda x: (x[0], -tot.get((x[0], x[1], "visita"), 0)))
    out = ["| Semana | Canal | Visitas | Informes | Contactos | Informe/visita | Contacto/informe |", "|---|---|---:|---:|---:|---:|---:|"]
    for lunes, s in filas:
        vi, inf, co = (tot.get((lunes, s, e), 0) for e in ("visita", "informe", "contacto"))
        out.append(f"| {lunes:%d-%m-%Y} | {s} | {vi} | {inf} | {co} | {pct(inf, vi)} | {pct(co, inf)} |")
    return "\n".join(out) if filas else "Sin volcados de métricas en los archivos."


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("archivos", nargs="+", type=Path)
    ap.add_argument("--desde", type=dt.date.fromisoformat, default=None)
    a = ap.parse_args(argv)
    lineas = [l for f in a.archivos for l in f.read_text(encoding="utf8", errors="replace").splitlines()]
    vol = leer_volcados(lineas)
    print(f"{len(lineas)} líneas leídas, {len(vol)} arranque(s) del servicio con métricas\n")
    print(tabla(sumar(vol, a.desde)))


if __name__ == "__main__":
    main()
