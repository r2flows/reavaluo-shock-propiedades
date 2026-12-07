"""Utilidades compartidas del ETL: rutas, comunas y reporte de filas por paso."""

from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
STAGING = ROOT / "data" / "staging"
MARTS = ROOT / "data" / "marts"
REPORTES = STAGING / "_reportes"
REF = Path(__file__).resolve().parent / "ref"

# Dónde se sirven el atlas y las herramientas por propiedad. Desde la etapa 2 de integración el servicio sirve ambos
# (el atlas en /mapa/), así que son rutas del mismo sitio. Se pueden cambiar por entorno.
URL_ATLAS = os.environ.get("URL_ATLAS", "/mapa/")
URL_SERVICIO = os.environ.get("URL_SERVICIO", "/")

# Comunas piloto (código SII).
PILOTO = (15105, 15103, 14109)  # Ñuñoa, Providencia, Maipú
# Gran Santiago: Provincia de Santiago (Santiago dividido en Centro/Oeste/Sur por el SII) + Puente Alto + San Bernardo
GRAN_SANTIAGO = (
    13101, 13134, 13135, 13159, 13167, 14107, 14109, 14111, 14113, 14114, 14127, 14155, 14156, 14157, 14158, 14166,
    15103, 15105, 15108, 15128, 15132, 15151, 15152, 15160, 15161, 16106, 16110, 16131, 16153, 16154, 16162, 16163,
    16164, 16165, 16301, 16401,
)

# Regiones centro-sur (Fase 10, 07-12-2026), con todas sus comunas. Códigos SII, que NO son el CUT: el SII mantiene
# Ñuble dentro de la región 8 (8101–8121), y el CUT de Ñuble (16xxx) choca con los códigos SII de la RM sur.
# La equivalencia SII → CUT está en src/etl/ref/comunas_cut.csv y solo se usa para geometría y Conservadores.
OHIGGINS = (*range(6101, 6118), *range(6201, 6210), 6214, *range(6301, 6307))
MAULE = (*range(7101, 7110), *range(7201, 7211), *range(7301, 7307), 7309, 7310, *range(7401, 7404))
NUBLE = tuple(range(8101, 8122))
BIOBIO = (*range(8201, 8213), *range(8301, 8308), *range(8401, 8415))
ZONAS: dict[str, tuple[int, ...]] = {
    "gran_santiago": GRAN_SANTIAGO, "ohiggins": OHIGGINS, "maule": MAULE, "nuble": NUBLE, "biobio": BIOBIO,
}
NOMBRE_ZONA = {"gran_santiago": "Gran Santiago", "ohiggins": "O'Higgins", "maule": "Maule", "nuble": "Ñuble", "biobio": "Biobío"}
# Todo lo que cubren el atlas y las herramientas.
AMBITO: tuple[int, ...] = tuple(c for z in ZONAS.values() for c in z)
_ZONA_DE = {c: z for z, cs in ZONAS.items() for c in cs}


def zona_de(cod: int) -> str | None:
    """Zona del estudio de una comuna (código SII), o None si está fuera del ámbito."""
    return _ZONA_DE.get(int(cod))


def expr_zona(col: str = "cod_comuna") -> pl.Expr:
    """Expresión Polars con la zona de cada fila según su código SII de comuna."""
    return pl.col(col).replace_strict(_ZONA_DE, default=None, return_dtype=pl.Utf8).alias("zona")


@cache
def _nombres() -> dict[int, str]:
    t = pl.read_csv(REF / "comunas_nombres.csv", separator=";", schema={"cod_comuna": pl.Int32, "nombre": pl.Utf8})
    return dict(zip(t["cod_comuna"], t["nombre"]))


def nombre_comuna(cod: int, respaldo: str = "") -> str:
    """Nombre para mostrar, con tildes (RM y regiones del estudio: src/etl/ref/comunas_nombres.csv).

    comunas.csv trae los nombres del SII en mayúsculas y sin tildes («NUNOA»); fuera de la tabla se usa el respaldo
    en formato título."""
    return _nombres().get(int(cod)) or str(respaldo).title()


def comunas() -> pl.DataFrame:
    """Tabla de comunas: código SII, nombre en el PDF del SII y nombre usado en el F2890."""
    return pl.read_csv(
        REF / "comunas.csv",
        separator=";",
        schema={"cod_comuna": pl.Int32, "nombre_sii": pl.Utf8, "nombre_f2890": pl.Utf8},
    )


@dataclass
class Reporte:
    """Registra filas de entrada, descartes por motivo y filas de salida de un paso."""

    paso: str
    entrada: int = 0
    descartes: Counter = field(default_factory=Counter)
    salida: int = 0
    notas: dict = field(default_factory=dict)

    def descartar(self, motivo: str, n: int = 1) -> None:
        if n:
            self.descartes[motivo] += n

    def cerrar(self, salida: int) -> None:
        self.salida = salida
        total = sum(self.descartes.values())
        if self.entrada and self.entrada != self.salida + total:
            self.notas["advertencia"] = (
                f"entrada ({self.entrada}) != salida ({self.salida}) + descartes ({total})"
            )
        REPORTES.mkdir(parents=True, exist_ok=True)
        (REPORTES / f"{self.paso}.json").write_text(
            json.dumps(
                {
                    "paso": self.paso,
                    "entrada": self.entrada,
                    "descartes": dict(self.descartes),
                    "salida": self.salida,
                    "notas": self.notas,
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        print(f"[{self.paso}] entrada={self.entrada:,} salida={self.salida:,}")
        for motivo, n in self.descartes.most_common():
            print(f"  descarte {motivo}: {n:,}")
        for k, v in self.notas.items():
            print(f"  {k}: {v}")
