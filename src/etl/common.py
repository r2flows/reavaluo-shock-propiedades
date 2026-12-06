"""Utilidades compartidas del ETL: rutas, comunas y reporte de filas por paso."""

from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
STAGING = ROOT / "data" / "staging"
MARTS = ROOT / "data" / "marts"
REPORTES = STAGING / "_reportes"
REF = Path(__file__).resolve().parent / "ref"

# Direcciones públicas del atlas y del servicio (Railway), para enlazarlos entre sí. Se pueden cambiar por entorno.
URL_ATLAS = os.environ.get("URL_ATLAS", "https://atlas-avaluo-santiago-production.up.railway.app/")
URL_SERVICIO = os.environ.get("URL_SERVICIO", "https://preinforme-titulos-production.up.railway.app/")

# Comunas piloto (código SII).
PILOTO = (15105, 15103, 14109)  # Ñuñoa, Providencia, Maipú
# Gran Santiago: Provincia de Santiago (Santiago dividido en Centro/Oeste/Sur por el SII) + Puente Alto + San Bernardo
GRAN_SANTIAGO = (
    13101, 13134, 13135, 13159, 13167, 14107, 14109, 14111, 14113, 14114, 14127, 14155, 14156, 14157, 14158, 14166,
    15103, 15105, 15108, 15128, 15132, 15151, 15152, 15160, 15161, 16106, 16110, 16131, 16153, 16154, 16162, 16163,
    16164, 16165, 16301, 16401,
)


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
