"""Medición agregada del servicio, sin datos personales (plan comercial, 06-12-2026).

Cuenta, por día, evento, herramienta y origen (utm_source / utm_campaign), cuántas visitas, informes y clics de contacto hay.
No guarda IP, rol, dirección, consultas ni cookies: solo totales. Los contadores viven en memoria; cada hora (y al apagar
el servicio) se escribe en el log una línea JSON con los totales, que se lee en los logs de Railway con
src/comercial/reporte.py. Así se mide qué canal funciona sin escribir en disco ni registrar a nadie.

Los volcados horarios son acumulados desde el arranque del proceso («desde»); el reporte toma el último de cada arranque y
suma. Si se llega al tope de memoria se vuelca y se reinicia, con un «desde» nuevo.

Atribución: el utm se toma de la URL; en un formulario enviado se toma del Referer, que el navegador manda solo dentro
del mismo sitio (Referrer-Policy: same-origin).
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
import threading
from collections import Counter
from urllib.parse import parse_qs, urlsplit

EVENTOS = ("visita", "informe", "contacto")
HERRAMIENTAS = {"": "portada", "titulos": "titulos", "informe": "titulos", "reclamo": "reclamo", "carpeta": "carpeta",
                "documentos": "documentos", "terreno": "terreno", "oportunidades": "oportunidades", "mapa": "mapa",
                "privacidad": "privacidad", "contacto": "contacto"}
RE_VALOR = re.compile(r"[^a-z0-9_.\-]")
MAX_CLAVES = 20_000  # tope de memoria: al llegar se vuelca al log y se reinicia

_lock = threading.Lock()
_cont: Counter = Counter()
_desde = dt.datetime.now(dt.timezone.utc)


def herramienta(ruta: str) -> str | None:
    """Herramienta a la que pertenece una ruta, o None si no se mide (salud, versión, datos del atlas, estadísticas)."""
    if ruta.startswith("/mapa/data/"):
        return None
    return HERRAMIENTAS.get(ruta.strip("/").split("/")[0])


def limpiar(valor: str | None) -> str:
    """Un valor de utm: minúsculas, solo [a-z0-9_.-], hasta 40 caracteres. Vacío = «directo»."""
    v = RE_VALOR.sub("", (valor or "").strip().lower())[:40]
    return v or "directo"


def origen(consulta: str, referer: str | None, host: str) -> tuple[str, str]:
    """(utm_source, utm_campaign) de la URL; si no trae, del Referer del mismo sitio (formularios enviados)."""
    q = parse_qs(consulta)
    if "utm_source" not in q and referer:
        r = urlsplit(referer)
        if r.netloc.split(":")[0].lower() == host.split(":")[0].lower():
            q = parse_qs(r.query)
    return limpiar((q.get("utm_source") or [""])[0]), limpiar((q.get("utm_campaign") or [""])[0])


def registrar(evento: str, herr: str, fuente: str = "directo", campana: str = "directo", dia: dt.date | None = None) -> None:
    if evento not in EVENTOS:
        raise ValueError(evento)
    clave = ((dia or dt.date.today()).isoformat(), evento, herr, fuente, campana)
    with _lock:
        _cont[clave] += 1
        lleno = len(_cont) >= MAX_CLAVES
    if lleno:
        volcar(reiniciar=True)


def totales() -> list[dict]:
    with _lock:
        filas = [{"dia": d, "evento": e, "herramienta": h, "utm_source": s, "utm_campaign": c, "n": n} for (d, e, h, s, c), n in _cont.items()]
    return sorted(filas, key=lambda f: (f["dia"], f["evento"], f["herramienta"], -f["n"]))


def volcar(reiniciar: bool = False, salida=None) -> str:
    """Escribe en el log una línea JSON con los totales acumulados desde «desde»; con reiniciar, empieza un período nuevo."""
    global _desde
    ahora = dt.datetime.now(dt.timezone.utc)
    with _lock:
        filas = [{"dia": d, "evento": e, "herramienta": h, "utm_source": s, "utm_campaign": c, "n": n} for (d, e, h, s, c), n in _cont.items()]
        linea = json.dumps({"metricas": filas, "desde": _desde.isoformat(timespec="seconds"), "hasta": ahora.isoformat(timespec="seconds")},
                           ensure_ascii=False, separators=(",", ":"))
        if reiniciar:
            _cont.clear()
            _desde = ahora
    print(linea, file=salida or sys.stdout, flush=True)
    return linea


def reiniciar_todo() -> None:
    """Solo para los tests."""
    global _desde
    with _lock:
        _cont.clear()
        _desde = dt.datetime.now(dt.timezone.utc)
