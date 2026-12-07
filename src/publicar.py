"""Publica el servicio (herramientas por propiedad + atlas en /mapa/) con un solo comando.

Pasos, en orden; cualquier falla detiene todo:
  1. Tests (pytest).
  2. Datos al día: cada archivo que se publica debe ser más nuevo que la última edición del código que lo genera.
  3. Construcción: atlas (construir_pagina), paquete de datos (empaquetar, solo si cambió algo) y carpeta de despliegue
     (construir_servicio). Reporta el tamaño y avisa si se acerca al límite de subida de Railway.
  4. Prueba local: levanta el paquete construido (no el código del repo) y prueba todas las rutas y un rol de muestra.
  5. Solo con --desplegar: `railway up` del servicio y la misma prueba en producción, esperando a que /version cambie.

La redirección del atlas antiguo (web/deploy/) no se despliega aquí: no cambia.

Uso:
  .venv/bin/python -m src.publicar                 # deja todo construido y probado, sin subir nada
  .venv/bin/python -m src.publicar --desplegar     # además despliega (requiere RAILWAY_PROYECTO en el entorno)
Opciones: --sin-tests, --reempaquetar, --aceptar-datos-viejos
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from src.etl.common import ROOT

PY = ROOT / ".venv" / "bin" / "python"
BUILD = ROOT / "privado" / "servicio" / "build"
DATOS = ROOT / "privado" / "servicio" / "datos"
URL_PRODUCCION = os.environ.get("URL_PRODUCCION", "https://avalia.agentloop.lat")
URL_RAILWAY = "https://preinforme-titulos-production.up.railway.app"  # URL vieja: redirige con 301 si DOMINIO_CANONICO está definido
SERVICIO_RAILWAY = "preinforme-titulos"
# Railway rechazó subidas de 259 MB (28-11-2026) y 323 MB (07-12-2026) y aceptó 184 MB: se avisa sobre este umbral.
# Desde la Fase 10 los datos (~280 MB) no van en la subida sino en el volumen (ver subir_datos); la carpeta pesa ~5 MB.
LIMITE_MB = 150
VOLUMEN_RAILWAY = "preinforme-titulos-volume"  # montado en /datos (src.titulos.construir_servicio.VOLUMEN)
DIR_RAILWAY = ROOT / "privado" / "servicio"  # carpeta enlazada con `railway link` al servicio (los comandos de volumen la necesitan)

S, M, W = ROOT / "data" / "staging", ROOT / "data" / "marts", ROOT / "web" / "data"
# Archivo publicado → módulos que lo escriben (src/titulos/empaquetar.py y web/data del atlas).
PRODUCTORES: dict[str, tuple[str, ...]] = {
    **{f"{S}/catastro/roles_{s}.parquet": ("src/etl/catastro.py",) for s in ("2021_2", "2022_1", "2026_2")},
    f"{S}/catastro/lineas_2026_2.parquet": ("src/etl/catastro.py",),
    f"{S}/avaluo_componentes_2026_2.parquet": ("src/features/avaluo_construccion.py",),
    f"{S}/contribucion_2026_2.parquet": ("src/features/contribucion.py",),
    f"{M}/reavaluo2027_roles.parquet": ("src/models/reavaluo2027.py",),
    f"{M}/auditoria_roles_2026_2.parquet": ("src/producto/auditoria_rol.py",),
    f"{S}/uf.parquet": ("src/etl/uf.py",),
    f"{M}/indice_spar_barrio.parquet": ("src/features/indices.py",),
    f"{M}/potencial_construccion_2026_2.parquet": ("src/producto/proxies.py",),
    f"{S}/microbarrio_hitos.parquet": ("src/presentacion/hitos_osm.py",),
    **{f"{M}/oportunidades_{x}.parquet": ("src/producto/oportunidades.py",) for x in ("2026_2", "comuna", "microbarrio")},
    f"{S}/microbarrio_nombres.parquet": ("src/presentacion/nombres.py",),
    **{f"{S}/catastro/agricola_{t}_{s}.parquet": ("src/etl/catastro_agricola.py",) for t in ("roles", "suelos") for s in ("2026_2", "2022_1")},
    f"{S}/map_rol_linaje.parquet": ("src/etl/escrituras.py",),
    f"{S}/fct_transferencia.parquet": ("src/etl/escrituras.py",),
    f"{S}/map_barrio.parquet": ("src/features/barrios.py",),
    f"{S}/f2890.parquet": ("src/etl/f2890.py",),
    f"{M}/fct_venta.parquet": ("src/features/ventas.py", "src/features/indices.py"),
    f"{W}/comunas.json": ("src/presentacion/agregados.py",),
    f"{W}/microbarrios.json": ("src/presentacion/agregados.py",),
    f"{W}/comunas.geojson": ("src/presentacion/geometria.py",),
    f"{W}/microbarrios.geojson": ("src/presentacion/microgeo.py",),
    f"{W}/calles.json": ("src/presentacion/nombres.py",),
}


def paso(n: int, txt: str) -> None:
    print(f"\n[publicar] {n}. {txt}", flush=True)


def falla(txt: str) -> None:
    raise SystemExit(f"[publicar] FALLA: {txt}")


# ---------- 2. Datos al día ----------

def cambio_codigo(rel: str) -> float:
    """Momento de la última edición de un módulo (fecha de modificación del archivo).

    No se usa la fecha del commit: aquí se edita, se regeneran los datos y recién después se hace commit, así que el
    commit siempre es posterior a los datos. Un checkout que toque el archivo lo marca como cambiado (falso positivo
    conservador: obliga a regenerar o a usar --aceptar-datos-viejos)."""
    return (ROOT / rel).stat().st_mtime


def desactualizados(productores: dict[str, tuple[str, ...]], cambio=cambio_codigo) -> list[str]:
    """Archivos que faltan o que son más viejos que el último cambio de su código. `cambio` se inyecta en los tests."""
    malos = []
    for archivo, mods in productores.items():
        f = Path(archivo)
        if not f.exists():
            malos.append(f"falta {f.relative_to(ROOT) if f.is_relative_to(ROOT) else f}")
            continue
        for m in mods:
            if f.stat().st_mtime < cambio(m):
                malos.append(f"{f.relative_to(ROOT) if f.is_relative_to(ROOT) else f} es anterior al último cambio de {m}")
    return malos


def empaquetado_al_dia() -> bool:
    """El paquete de datos es más nuevo que todas sus fuentes y que src/titulos/empaquetar.py."""
    if not DATOS.exists():
        return False
    hecho = min(p.stat().st_mtime for p in DATOS.rglob("*") if p.is_file())
    fuentes = [Path(a).stat().st_mtime for a in PRODUCTORES if Path(a).exists() and not a.startswith(str(W))]
    return hecho > max(fuentes + [cambio_codigo("src/titulos/empaquetar.py"), (W / "microbarrios.geojson").stat().st_mtime])


# ---------- 4 y 5. Prueba de humo ----------

class _SinRedireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_abrir = urllib.request.build_opener(_SinRedireccion).open


def pedir(url: str, datos: dict | None = None, timeout: int = 60) -> tuple[int, str, dict]:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(datos).encode() if datos else None,
                                 headers={"User-Agent": "publicar-smoke"})
    try:
        with _abrir(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf8", "replace"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf8", "replace"), dict(e.headers)


# Comunas de muestra: una del Gran Santiago y una por región (Fase 10)
MUESTRAS = ((15105, "Ñuñoa"), (6101, "Rancagua"), (7201, "Talca"), (8101, "Chillán"), (8201, "Concepción"))


def muestra(cod: int = 15105, comuna: str = "Ñuñoa") -> dict:
    """Un rol habitacional de la comuna, tomado del paquete construido (no se guarda en el repo)."""
    import polars as pl

    r = (pl.scan_parquet(DATOS / "staging" / "catastro" / "roles_2026_2.parquet")
         .filter((pl.col("cod_comuna") == cod) & (pl.col("destino") == "H") & (pl.col("avaluo_total") > 0) & pl.col("direccion").is_not_null())
         .select("rol_id").sort("rol_id").head(1).collect())
    if not r.height:
        falla(f"no hay un rol de muestra de {comuna} en el paquete")
    _, m, p = r["rol_id"][0].split("-")
    return {"cod": cod, "comuna": comuna, "mp": f"{m}-{p}"}


# Rutas GET: (ruta, código esperado, texto que debe aparecer). Un test verifica que cubren todas las rutas del servicio.
GETS = [
    ("/salud", 200, "ok"),
    ("/", 200, "Avalia · Avalúo y propiedades"),
    ("/titulos", 200, "Pre-informe de títulos"),
    ("/reclamo", 200, "Revisión de avalúo"),
    ("/terreno", 200, "Ficha de terreno"),
    ("/carpeta", 200, "Carpeta"),
    ("/documentos", 200, "Documentos de la propiedad"),
    ("/privacidad", 200, "Cómo tratamos tus datos"),
    ("/oportunidades", 200, "Oportunidades por comuna"),
    ("/oportunidades?cod=15105", 200, '<option value="15105" selected>Ñuñoa</option>'),
    ("/mapa", 308, ""),
    ("/mapa/", 200, "const ENLACES = {"),
    ("/mapa/maule", 308, ""),  # Fase 10: atlas por región (/mapa/{zona}/)
    ("/mapa/maule/", 200, '"id": "maule", "nombre": "Maule"'),
]
JSON_ATLAS = ["/mapa/data/calles.json", "/mapa/data/microbarrios.json", "/mapa/data/microbarrios.geojson",
              "/mapa/maule/data/calles.json", "/mapa/maule/data/microbarrios.json", "/mapa/maule/data/microbarrios.geojson"]


def probar(base: str, version: str | None) -> list[str]:
    """Prueba de humo contra un servicio levantado. Devuelve la lista de fallas (vacía si todo está bien)."""
    fallas = []

    def ok(cond: bool, txt: str) -> None:
        print(f"  {'ok ' if cond else 'MAL'} {txt}", flush=True)
        if not cond:
            fallas.append(txt)

    if version:
        _, v, _ = pedir(base + "/version")
        ok(v.strip() == version, f"/version = {v.strip()!r}")
    for ruta, codigo, texto in GETS:
        c, cuerpo, h = pedir(base + ruta)
        ok(c == codigo and texto in cuerpo, f"GET {ruta} → {c}")
        if ruta == "/mapa/":
            ok("cdnjs.cloudflare.com" in h.get("content-security-policy", ""), "CSP del atlas")
        if ruta == "/":
            ok("script-src" not in h.get("content-security-policy", "x"), "CSP estricta fuera del atlas")
    for ruta in JSON_ATLAS:
        c, cuerpo, _ = pedir(base + ruta)
        try:
            json.loads(cuerpo)
            valido = True
        except ValueError:
            valido = False
        ok(c == 200 and valido, f"GET {ruta} → {c}, JSON {'válido' if valido else 'inválido'}")
    ok(pedir(base + "/mapa/data/comunas_cut.csv")[0] == 404, "GET /mapa/data/comunas_cut.csv → 404")
    for cod, comuna in MUESTRAS:
        m = muestra(cod, comuna)
        for ruta, datos in (("/reclamo", {"comuna": m["comuna"], "rol": m["mp"]}), ("/informe", {"comuna": m["comuna"], "rol": m["mp"]}),
                            ("/terreno", {"cod": m["cod"], "q": m["mp"]}), ("/carpeta", {"cod": m["cod"], "rol": m["mp"]})):
            c, cuerpo, _ = pedir(base + ruta, datos, timeout=120)
            ok(c == 200 and m["mp"] in cuerpo, f"POST {ruta} (rol de muestra de {m['comuna']}) → {c}")
        # La lista de documentos va por GET (enlace reutilizable). El POST con PDF se prueba en tests/test_documentos.py.
        c, cuerpo, _ = pedir(f"{base}/documentos?cod={m['cod']}&rol={m['mp']}", timeout=120)
        ok(c == 200 and "Qué pedir" in cuerpo and m["mp"] in cuerpo, f"GET /documentos (rol de muestra de {m['comuna']}) → {c}")
    return fallas


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def prueba_local() -> str:
    """Levanta el paquete construido desde su carpeta (así se prueba el código copiado, no el del repo)."""
    version = (BUILD / "VERSION").read_text().strip()
    port = puerto_libre()
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "URL_ATLAS", "URL_SERVICIO")}
    env.update(PORT=str(port), PREINFORME_DATOS=str(DATOS), POLARS_MAX_THREADS="4")
    for k in ("PREINFORME_USUARIO", "PREINFORME_CLAVE"):  # se prueba que el servicio arranca sin credenciales
        env.pop(k, None)
    proc = subprocess.Popen([str(PY), "-m", "src.titulos.app"], cwd=BUILD, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(60):
            if proc.poll() is not None:
                falla(f"el servicio local no arrancó:\n{proc.stderr.read().decode()[-2000:]}")
            try:
                if pedir(base + "/salud", timeout=2)[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(1)
        else:
            falla("el servicio local no respondió en 60 s")
        fallas = probar(base, version)
    finally:
        proc.terminate()
        proc.wait(10)
    if fallas:
        falla(f"prueba local: {len(fallas)} falla(s)")
    return version


def url_produccion() -> str:
    """El dominio de la marca si ya responde; si no (DNS o certificado pendientes), la URL de Railway, con aviso."""
    try:
        pedir(URL_PRODUCCION + "/salud", timeout=15)
        return URL_PRODUCCION
    except OSError as e:
        print(f"  aviso: {URL_PRODUCCION} no responde ({e.__class__.__name__}); se prueba en {URL_RAILWAY}", flush=True)
        return URL_RAILWAY


def revisar_redireccion(base: str) -> None:
    """Informa si la URL vieja ya redirige al dominio de la marca (depende de DOMINIO_CANONICO en Railway)."""
    if base == URL_RAILWAY:
        return
    c, _, h = pedir(URL_RAILWAY + "/carpeta")
    if c == 301 and h.get("location", h.get("Location", "")).startswith(URL_PRODUCCION):
        print(f"  ok  {URL_RAILWAY} redirige a {URL_PRODUCCION}", flush=True)
    else:
        print(f"  aviso: {URL_RAILWAY} responde {c} sin redirigir (definir DOMINIO_CANONICO en Railway)", flush=True)


def railway_volumen(*args: str, check: bool = True) -> str:
    r = subprocess.run(["railway", "volume", "files", "-v", VOLUMEN_RAILWAY, *args], cwd=DIR_RAILWAY, capture_output=True, text=True)
    if check and r.returncode:
        falla(f"railway volume files {args[0]}: {(r.stderr or r.stdout).strip()[-500:]}")
    return r.stdout


def carpetas_volumen() -> list[str]:
    return [x.strip().rstrip("/") for x in railway_volumen("list", "/").split() if x.strip().endswith("/") and x.strip() != "lost+found/"]


def subir_datos() -> str:
    """Sube el paquete de datos a /datos/{huella}/ del volumen si no está. Se sube a una carpeta temporal y se renombra al
    final, así la carpeta {huella} nunca queda a medias. La imagen nueva lee esa carpeta; la que corre sigue con la suya."""
    huella = (BUILD / "DATOS").read_text().strip()
    if huella in carpetas_volumen():
        print(f"  datos {huella}: ya están en el volumen", flush=True)
        return huella
    tmp = f"{huella}.subiendo"
    mb = sum(p.stat().st_size for p in DATOS.rglob("*") if p.is_file()) / 1e6
    print(f"  subiendo datos {huella} ({mb:.0f} MB) al volumen {VOLUMEN_RAILWAY}…", flush=True)
    railway_volumen("upload", "--overwrite", str(DATOS), f"/{tmp}")
    railway_volumen("rename", f"/{tmp}", f"/{huella}")
    return huella


def limpiar_volumen(actual: str, anterior: str | None) -> None:
    """Lista los datos viejos del volumen (se conservan los en uso y los de la versión anterior, para volver atrás).
    La CLI de Railway no deja borrar a un agente: el comando lo corre una persona."""
    viejos = [c for c in carpetas_volumen() if c not in (actual, anterior)]
    for c in viejos:
        print(f"  volumen: datos viejos {c}; para liberar espacio: cd {DIR_RAILWAY.relative_to(ROOT)} && "
              f"railway volume files -v {VOLUMEN_RAILWAY} delete /{c}", flush=True)


def datos_en_produccion(base: str) -> str | None:
    try:
        c, txt, _ = pedir(base + "/version", timeout=10)
    except OSError:
        return None
    partes = txt.split()
    return partes[2] if c == 200 and len(partes) > 2 else None


def desplegar(version: str) -> None:
    proyecto = os.environ.get("RAILWAY_PROYECTO")
    if not proyecto:
        falla("falta RAILWAY_PROYECTO (id del proyecto de Railway) en el entorno")
    anterior = datos_en_produccion(url_produccion())
    huella = subir_datos()
    r = subprocess.run(["railway", "up", "--ci", "--service", SERVICIO_RAILWAY, "--project", proyecto, "--environment", "production"], cwd=BUILD)
    if r.returncode:
        falla("railway up terminó con error")
    base = url_produccion()
    print(f"  esperando que {base} sirva la versión {version!r}…", flush=True)
    for _ in range(60):
        try:
            if pedir(base + "/version", timeout=10)[1].strip() == version:
                break
        except OSError:
            pass
        time.sleep(5)
    else:
        falla("producción no cambió de versión en 5 minutos")
    fallas = probar(base, version)
    revisar_redireccion(base)
    if fallas:
        falla(f"producción: {len(fallas)} falla(s). Revisar o volver a la versión anterior desde Railway.")
    limpiar_volumen(huella, anterior)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--desplegar", action="store_true", help="después de probar en local, despliega y prueba en producción")
    ap.add_argument("--sin-tests", action="store_true")
    ap.add_argument("--reempaquetar", action="store_true", help="vuelve a empaquetar los datos aunque estén al día")
    ap.add_argument("--aceptar-datos-viejos", action="store_true", help="sigue aunque algún dato sea anterior a su código")
    a = ap.parse_args(argv)
    t0 = time.time()

    paso(1, "Tests")
    if a.sin_tests:
        print("  omitidos (--sin-tests)", flush=True)
    elif subprocess.run([str(PY), "-m", "pytest", "-q"], cwd=ROOT).returncode:
        falla("hay tests que no pasan")

    paso(2, "Datos al día")
    malos = desactualizados(PRODUCTORES)
    for x in malos:
        print(f"  {x}", flush=True)
    if malos and not a.aceptar_datos_viejos:
        falla(f"{len(malos)} archivo(s) anteriores a su código: regenerarlos o usar --aceptar-datos-viejos")
    print(f"  {len(PRODUCTORES) - len(malos)} de {len(PRODUCTORES)} archivos al día", flush=True)

    paso(3, "Construcción")
    if subprocess.run([str(PY), "-m", "src.presentacion.construir_pagina"], cwd=ROOT).returncode:
        falla("construir_pagina")
    if a.reempaquetar or not empaquetado_al_dia():
        if subprocess.run([str(ROOT / "scripts" / "correr.sh"), "--mem", "5G", "src.titulos.empaquetar"], cwd=ROOT).returncode:
            falla("empaquetar")
    else:
        print("  paquete de datos al día: no se vuelve a empaquetar", flush=True)
    if subprocess.run([str(PY), "-m", "src.titulos.construir_servicio"], cwd=ROOT).returncode:
        falla("construir_servicio")
    mb = sum(p.stat().st_size for p in BUILD.rglob("*") if p.is_file()) / 1e6
    print(f"  carpeta de despliegue: {mb:.0f} MB (umbral de aviso {LIMITE_MB} MB)")
    if mb > LIMITE_MB:
        falla(f"{mb:.0f} MB: Railway podría rechazar la subida (rechazó 259 MB el 28-11-2026)")

    paso(4, "Prueba local del paquete construido")
    version = prueba_local()

    if a.desplegar:
        paso(5, f"Despliegue en Railway ({SERVICIO_RAILWAY}) y prueba en producción")
        desplegar(version)
        print(f"\n[publicar] Publicado {version} en {URL_PRODUCCION} ({time.time() - t0:.0f} s)")
    else:
        print(f"\n[publicar] Listo y probado: {version} ({time.time() - t0:.0f} s). Para subirlo: --desplegar")


if __name__ == "__main__":
    sys.exit(main())
