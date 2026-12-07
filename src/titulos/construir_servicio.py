"""Arma la carpeta de despliegue del servicio (Railway): código mínimo + datos empaquetados + atlas del avalúo (/mapa/).

Salida: privado/servicio/build/ (en .gitignore). Requiere haber corrido src.titulos.empaquetar y src.presentacion.construir_pagina.
Los datos (privado/servicio/datos, ~280 MB desde la Fase 10) NO van en la imagen: Railway rechaza subidas de más de ~200 MB.
Viven en el volumen de Railway montado en /datos, en /datos/{huella}/; el Dockerfile apunta PREINFORME_DATOS a esa carpeta,
así código y datos cambian juntos con cada despliegue. Los sube src.publicar --desplegar.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import shutil
import subprocess

from src.etl.common import REF, ROOT

DIR = ROOT / "privado" / "servicio"
BUILD = DIR / "build"
REQ = """polars==2.1.0
fastapi==0.115.6
uvicorn==0.32.1
python-multipart==0.0.20
pypdf==5.1.0
"""
VOLUMEN = "/datos"  # punto de montaje del volumen de Railway (preinforme-titulos-volume)
DOCKERFILE = """FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PREINFORME_DATOS={datos}
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ src/
COPY atlas/ atlas/
COPY VERSION .
USER nobody
CMD ["python", "-m", "src.titulos.app"]
"""


def version() -> str:
    """Commit (con «+cambios» si hay cambios sin commit en src/ o web/) y hora de construcción; lo sirve /version."""
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    sucio = "+cambios" if git("status", "--porcelain", "--", "src", "web") else ""
    return f"{git('rev-parse', '--short', 'HEAD') or 'sin-git'}{sucio} {dt.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}"


def huella_datos(datos=DIR / "datos") -> str:
    """Huella del contenido del paquete de datos (rutas y bytes): nombre de su carpeta en el volumen."""
    h = hashlib.sha256()
    for f in sorted(p for p in datos.rglob("*") if p.is_file()):
        h.update(str(f.relative_to(datos)).encode() + b"\0")
        with f.open("rb") as fh:
            for bloque in iter(lambda: fh.read(1 << 20), b""):
                h.update(bloque)
    return h.hexdigest()[:12]


def main() -> None:
    datos = DIR / "datos"
    if not datos.exists():
        raise SystemExit("Faltan los datos: correr src.titulos.empaquetar")
    if BUILD.exists():
        shutil.rmtree(BUILD)
    (BUILD / "src" / "etl" / "ref").mkdir(parents=True)
    (BUILD / "src" / "titulos").mkdir()
    (BUILD / "src" / "features").mkdir()
    (BUILD / "src" / "producto").mkdir()
    for f in ("src/__init__.py", "src/etl/__init__.py", "src/etl/common.py", "src/features/__init__.py",
              "src/features/avaluo_construccion.py", "src/features/contribucion.py"):
        src = ROOT / f
        (BUILD / f).write_bytes(src.read_bytes() if src.exists() else b"")
    for f in ("comunas_cut.csv", "cbr_por_comuna.csv", "tramites_documentos.csv", "comunas.csv", "vuc_2022.csv", "vuc_2018.csv", "factor_comunal.csv", "parametros_impuesto.csv",
              "clases_suelo_sii.csv", "ubicaciones_sii.csv", "comunas_nombres.csv"):
        shutil.copy(REF / f, BUILD / "src" / "etl" / "ref" / f)
    for f in ("__init__.py", "app.py", "preinforme.py", "certificados.py", "estilo.py", "documentos.py", "metricas.py"):
        shutil.copy(ROOT / "src" / "titulos" / f, BUILD / "src" / "titulos" / f)
    for f in ("__init__.py", "auditoria_rol.py", "comparables.py", "estimador2027.py", "expediente.py", "terreno.py", "diligencia.py", "antifraude.py", "carpeta.py", "oportunidades_ui.py"):
        shutil.copy(ROOT / "src" / "producto" / f, BUILD / "src" / "producto" / f)
    # Atlas del avalúo, servido en /mapa/ (carpeta atlas/: `railway up` respeta el .gitignore, que excluye web/build/ y data/)
    atlas = [ROOT / "web" / "build" / "index.html"] + [ROOT / "web" / "build" / "data" / f for f in ("calles.json", "microbarrios.json", "microbarrios.geojson")]
    if not all(f.exists() for f in atlas):
        raise SystemExit("Falta el atlas: correr src.presentacion.construir_pagina")
    (BUILD / "atlas").mkdir()
    for f in atlas:
        shutil.copy(f, BUILD / "atlas" / f.name)
    # Regiones (Fase 10): web/build/zonas/{zona}/index.html y data/ → atlas/zonas/{zona}/
    zonas = ROOT / "web" / "build" / "zonas"
    if zonas.exists():
        for z in sorted(d for d in zonas.iterdir() if (d / "index.html").exists()):
            (BUILD / "atlas" / "zonas" / z.name).mkdir(parents=True)
            shutil.copy(z / "index.html", BUILD / "atlas" / "zonas" / z.name / "index.html")
            for f in (z / "data").glob("*json"):  # .json y .geojson
                shutil.copy(f, BUILD / "atlas" / "zonas" / z.name / f.name)
    (BUILD / "requirements.txt").write_text(REQ)
    huella = huella_datos(datos)
    (BUILD / "VERSION").write_text(f"{version()} {huella}\n")  # /version: commit, hora y huella de los datos
    (BUILD / "DATOS").write_text(huella + "\n")  # src.publicar sube los datos a {VOLUMEN}/{huella} antes de desplegar
    (BUILD / "Dockerfile").write_text(DOCKERFILE.format(datos=f"{VOLUMEN}/{huella}"))
    tam = sum(p.stat().st_size for p in BUILD.rglob("*") if p.is_file()) / 1e6
    print(f"[servicio] {BUILD.relative_to(ROOT)} listo ({tam:.0f} MB; datos {huella} en el volumen {VOLUMEN})")


if __name__ == "__main__":
    main()
