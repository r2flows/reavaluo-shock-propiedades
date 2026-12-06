"""Servicio de pre-informes de títulos (FastAPI).

Acceso (decisión del usuario, 28-11-2026): todas las rutas son abiertas, con un límite de consultas por IP para impedir
la extracción masiva (60 cada 10 minutos) y uno más estricto para la lectura de certificados (20 cada 10 minutos).
Los certificados del Conservador que sube el usuario se siguen procesando solo en memoria (CLAUDE.md). `autenticar` se
conserva para volver a cerrar una ruta si hace falta (dependencies=[Depends(autenticar)]); desde el 06-12-2026 las
credenciales ya no se exigen para arrancar, y una ruta cerrada sin credenciales configuradas responde 503 (no se abre).

Variables de entorno:
  PREINFORME_USUARIO, PREINFORME_CLAVE   opcionales: credenciales (HTTP Basic sobre HTTPS) para rutas con `autenticar`.
  PREINFORME_DATOS                       carpeta con los datos empaquetados (src.titulos.empaquetar)
Privacidad (CLAUDE.md): los certificados subidos se procesan en memoria y se descartan; no hay base de datos, no se
escriben archivos y el registro de accesos está desactivado. Respuestas con no-store y noindex.
Local: PREINFORME_DATOS=privado/servicio/datos .venv/bin/python -m src.titulos.app   (o src.publicar, que construye y prueba)
"""

from __future__ import annotations

import html
import os
import secrets
import time
from collections import defaultdict, deque

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from src.etl.common import REF, ROOT, URL_ATLAS, nombre_comuna
from src.titulos import certificados as cert
from src.producto import expediente as exp
from src.producto import carpeta as car
from src.producto import diligencia as dil
from src.producto import oportunidades_ui as opui
from src.producto import terreno as ter
from src.titulos import preinforme as pi

USUARIO = os.environ.get("PREINFORME_USUARIO", "")
CLAVE = os.environ.get("PREINFORME_CLAVE", "")
CREDENCIALES = bool(USUARIO) and len(CLAVE) >= 16

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
basic = HTTPBasic(realm="Pre-informe de titulos")
FALLOS: dict[str, deque] = defaultdict(deque)
VENTANA, MAX_FALLOS = 900, 10


def ip(req: Request) -> str:
    return (req.headers.get("x-forwarded-for") or (req.client.host if req.client else "?")).split(",")[0].strip()


CONSULTAS: dict[str, deque] = defaultdict(deque)
VENTANA_PUBLICA, MAX_CONSULTAS = 600, 60  # 60 consultas cada 10 minutos por IP en las rutas abiertas


def limitar(req: Request) -> None:
    """Rutas abiertas: limita las consultas por IP (sin registrar nada) para que no se pueda extraer la base."""
    q, ahora = CONSULTAS[ip(req)], time.time()
    while q and ahora - q[0] > VENTANA_PUBLICA:
        q.popleft()
    if len(q) >= MAX_CONSULTAS:
        raise HTTPException(429, "Demasiadas consultas; espere unos minutos.")
    q.append(ahora)
    if len(CONSULTAS) > 50_000:  # evita que el diccionario crezca sin límite
        CONSULTAS.clear()


SUBIDAS: dict[str, deque] = defaultdict(deque)
MAX_SUBIDAS = 20  # lecturas de certificados cada 10 minutos por IP (leer PDF es lo más caro del servicio)


def limitar_subidas(req: Request) -> None:
    q, ahora = SUBIDAS[ip(req)], time.time()
    while q and ahora - q[0] > VENTANA_PUBLICA:
        q.popleft()
    if len(q) >= MAX_SUBIDAS:
        raise HTTPException(429, "Demasiadas lecturas de certificados; espere unos minutos.")
    q.append(ahora)
    if len(SUBIDAS) > 50_000:
        SUBIDAS.clear()


def autenticar(req: Request, cred: HTTPBasicCredentials = Depends(basic)) -> None:
    if not CREDENCIALES:  # sin credenciales válidas una ruta cerrada queda cerrada
        raise HTTPException(503, "Ruta cerrada: faltan PREINFORME_USUARIO y PREINFORME_CLAVE (mínimo 16 caracteres)")
    q, ahora = FALLOS[ip(req)], time.time()
    while q and ahora - q[0] > VENTANA:
        q.popleft()
    if len(q) >= MAX_FALLOS:
        raise HTTPException(429, "Demasiados intentos fallidos; espera 15 minutos.")
    ok = secrets.compare_digest(cred.username.encode(), USUARIO.encode()) & secrets.compare_digest(cred.password.encode(), CLAVE.encode())
    if not ok:
        q.append(ahora)
        raise HTTPException(401, "Credenciales inválidas", headers={"WWW-Authenticate": 'Basic realm="Pre-informe de titulos"'})


CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"
# El atlas es una página estática con agregados (sin datos por rol): usa d3 (cdnjs), fuentes de Google y lee sus JSON
CSP_ATLAS = ("default-src 'none'; script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
             "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
             "connect-src 'self'; img-src 'self' data:; form-action 'none'; frame-ancestors 'none'")


@app.middleware("http")
async def cabeceras(request: Request, call_next):
    r = await call_next(request)
    atlas = request.url.path.startswith("/mapa/")
    r.headers.update({
        "Cache-Control": "public, max-age=600" if atlas else "no-store", "X-Robots-Tag": "noindex, nofollow", "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": CSP_ATLAS if atlas else CSP,
        "Strict-Transport-Security": "max-age=31536000",
    })
    return r


def comunas() -> list[str]:
    import polars as pl

    return sorted(pl.read_csv(REF / "comunas_cut.csv", separator=";")["nombre_mapa"].unique().to_list())


FORM = """<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pre-informe de títulos</title><meta name="robots" content="noindex">
<style>
:root{{--ink:#101828;--ink2:#475467;--rule:#d0d5dd;--bg:#fff;--soft:#f9fafb;--acc:#1849a9}}
@media (prefers-color-scheme:dark){{:root{{--ink:#f2f4f7;--ink2:#98a2b3;--rule:#344054;--bg:#0c111d;--soft:#161b26;--acc:#84adff}}}}
body{{font:15px/1.5 system-ui,sans-serif;color:var(--ink);background:var(--bg);max-width:640px;margin:0 auto;padding:28px 16px}}
h1{{font-size:1.4rem}} label{{display:block;font-weight:600;margin:14px 0 4px}} small{{color:var(--ink2);font-weight:400}}
input,select{{font:inherit;width:100%;box-sizing:border-box;padding:9px 10px;border:1px solid var(--rule);border-radius:8px;background:var(--soft);color:var(--ink)}}
button{{margin-top:18px;font:inherit;font-weight:600;padding:10px 18px;border:0;border-radius:8px;background:var(--acc);color:#fff;cursor:pointer}}
.caja{{background:var(--soft);border:1px solid var(--rule);border-radius:8px;padding:10px 14px;font-size:.88rem;color:var(--ink2)}}
.err{{color:#b42318;font-weight:600}}
</style></head><body>
<p><a href="/">← Inicio</a> · <a href="reclamo">Revisión de avalúo para dueños</a> · <a href="terreno">Ficha de terreno</a> · <a href="carpeta">Carpeta para corredores</a> · <a href="oportunidades">Oportunidades</a> · <a href="__ATLAS__">Mapa del avalúo</a></p>
<h1>Pre-informe de títulos</h1>
<p class="caja">Ingresa un rol o una dirección del Gran Santiago. Opcional: sube los certificados del Conservador (PDF) para cruzarlos con las transferencias informadas al SII. <b>Los certificados se procesan en memoria y no se guardan.</b></p>
{error}
<form method="post" action="informe" enctype="multipart/form-data">
<label for="comuna">Comuna</label>
<select id="comuna" name="comuna" required>{opciones}</select>
<label for="rol">Rol o dirección <small>(rol como manzana-predio, por ejemplo 152-779, o la dirección, por ejemplo «Irarrázaval 366»)</small></label>
<input id="rol" name="rol" required maxlength="120" autocomplete="off">
<label for="pdf">Certificados del Conservador <small>(opcional, hasta 8 PDF de 12 MB)</small></label>
<input id="pdf" name="archivos" type="file" accept="application/pdf" multiple>
<button type="submit">Generar pre-informe</button>
</form></body></html>"""
FORM = FORM.replace("__ATLAS__", URL_ATLAS)


FORM_RECLAMO = """<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Revisión de avalúo</title><meta name="robots" content="noindex">
<style>
:root{{--ink:#101828;--ink2:#475467;--rule:#d0d5dd;--bg:#fff;--soft:#f9fafb;--acc:#1849a9}}
@media (prefers-color-scheme:dark){{:root{{--ink:#f2f4f7;--ink2:#98a2b3;--rule:#344054;--bg:#0c111d;--soft:#161b26;--acc:#84adff}}}}
body{{font:15px/1.5 system-ui,sans-serif;color:var(--ink);background:var(--bg);max-width:640px;margin:0 auto;padding:28px 16px}}
h1{{font-size:1.4rem}} label{{display:block;font-weight:600;margin:14px 0 4px}} small{{color:var(--ink2);font-weight:400}}
input,select{{font:inherit;width:100%;box-sizing:border-box;padding:9px 10px;border:1px solid var(--rule);border-radius:8px;background:var(--soft);color:var(--ink)}}
button{{margin-top:18px;font:inherit;font-weight:600;padding:10px 18px;border:0;border-radius:8px;background:var(--acc);color:#fff;cursor:pointer}}
.caja{{background:var(--soft);border:1px solid var(--rule);border-radius:8px;padding:10px 14px;font-size:.88rem;color:var(--ink2)}}
.err{{color:#b42318;font-weight:600}}
</style></head><body>
<p><a href="/">← Inicio</a> · <a href="terreno">Ficha de terreno</a> · <a href="__ATLAS__">Mapa del avalúo</a></p>
<h1>Revisión de avalúo y contribuciones 2027</h1>
<p class="caja">Para dueños: cuánto pagaría en 2027 en tres escenarios, si hay indicios de error técnico en su avalúo (superficie, clasificación o cálculo), ventas comparables y cómo reclamar.</p>
{error}
<form method="post" action="reclamo" enctype="multipart/form-data">
<label for="comuna">Comuna</label>
<select id="comuna" name="comuna" required>{opciones}</select>
<label for="rol">Rol o dirección <small>(rol como manzana-predio, por ejemplo 152-779, o la dirección, por ejemplo «Irarrázaval 366»)</small></label>
<input id="rol" name="rol" required maxlength="120" autocomplete="off">
<button type="submit">Revisar avalúo</button>
</form></body></html>"""
FORM_RECLAMO = FORM_RECLAMO.replace("__ATLAS__", URL_ATLAS)


@app.get("/salud", response_class=PlainTextResponse)
def salud() -> str:
    return "ok"


@app.get("/version", response_class=PlainTextResponse)
def version() -> str:
    """Versión del paquete (commit y hora de construcción), escrita por src.titulos.construir_servicio. La usa src.publicar."""
    f = ROOT / "VERSION"
    return f.read_text().strip() if f.is_file() else "local"


@app.get("/", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def portada() -> HTMLResponse:
    return HTMLResponse(PAGINA.format(titulo="Avalúo y propiedades · Gran Santiago", cuerpo=PORTADA))


# Atlas del avalúo (antes un sitio aparte con Caddy): index.html y sus tres JSON, armados por src.presentacion.construir_pagina.
# En el servicio vienen en atlas/ (src.titulos.construir_servicio); en local se leen de web/build/.
ATLAS_JSON = ("calles.json", "microbarrios.json", "microbarrios.geojson")


def _archivo_atlas(nombre: str):
    for f in (ROOT / "atlas" / nombre, ROOT / "web" / "build" / (nombre if nombre == "index.html" else f"data/{nombre}")):
        if f.is_file():
            return f
    raise HTTPException(404, "Atlas no disponible")


@app.get("/mapa", include_in_schema=False)
def mapa_sin_barra() -> RedirectResponse:
    return RedirectResponse("/mapa/", status_code=308)


@app.get("/mapa/", include_in_schema=False)
def mapa() -> FileResponse:
    return FileResponse(_archivo_atlas("index.html"), media_type="text/html; charset=utf-8")


@app.get("/mapa/data/{nombre}", include_in_schema=False)
def mapa_datos(nombre: str) -> FileResponse:
    if nombre not in ATLAS_JSON:  # lista cerrada: no sirve ningún otro archivo
        raise HTTPException(404)
    return FileResponse(_archivo_atlas(nombre), media_type="application/geo+json" if nombre.endswith(".geojson") else "application/json")


@app.get("/titulos", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def inicio(error: str = "") -> str:
    ops = "".join(f"<option>{html.escape(c)}</option>" for c in comunas())
    return FORM.format(opciones=ops, error=f'<p class="err">{html.escape(error)}</p>' if error else "")


@app.post("/informe", response_class=HTMLResponse, dependencies=[Depends(limitar)])
async def informe(request: Request, rol: str = Form(...), comuna: str = Form(...), archivos: list[UploadFile] = File(default=[]), rid: str = Form("")) -> HTMLResponse:
    import re

    import polars as pl

    rol = rol.strip()[:120]
    if re.fullmatch(r"\d{4,5}-\d{1,5}-\d{1,5}", rid.strip()):
        cands = [rid.strip()]  # elegido de la lista de direcciones (rol completo, sin ambigüedad entre códigos de comuna)
    elif re.fullmatch(r"\d{1,5}-\d{1,5}", rol):
        try:
            cands = pi.resolver(rol, comuna)
        except SystemExit as e:
            return HTMLResponse(inicio(str(e)), status_code=400)
    else:
        cands, resp = _por_direccion(rol, comuna, "informe", "Pre-informe de títulos", any(a.filename for a in archivos), inicio)
        if resp is not None:
            return resp
    d = pi.leer(cands)
    if d is None:
        return HTMLResponse(inicio(f"El rol {rol} de {comuna} no está en el catastro 2021–2026 del Gran Santiago."), status_code=404)
    extra = ""
    subidos = [a for a in archivos if a.filename][: cert.MAX_ARCHIVOS]
    if subidos:
        limitar_subidas(request)
        datos = [(a.filename, await a.read(cert.MAX_BYTES + 1)) for a in subidos]
        lecturas = cert.leer_archivos(datos)
        del datos
        extra = cert.seccion_html(lecturas, cert.cruzar(lecturas, d["rol_id"], d["transf"]))
        del lecturas
    cuerpo = pi.informe(d, extra).replace("<body>", '<body><p><a href="titulos">← Otro rol</a></p>', 1)
    return HTMLResponse(cuerpo)


def _por_direccion(rol: str, comuna: str, accion: str, titulo: str, con_archivos: bool, volver) -> tuple[list[str] | None, HTMLResponse | None]:
    """Dirección → rol para los formularios por nombre de comuna (pre-informe y revisión de avalúo).

    Una dirección puede corresponder a varios roles (depto, bodega, estacionamiento, lotes): con uno se sigue directo;
    con varios se muestra la lista y cada botón envía el rol completo (rid), sin ambigüedad entre códigos de comuna."""
    import polars as pl

    cuts = pl.read_csv(REF / "comunas_cut.csv", separator=";")
    cods = cuts.filter(pl.col("nombre_mapa") == comuna)["cod_comuna"].to_list()
    res = [ter.buscar(c, rol) for c in cods]
    res = pl.concat([x for x in res if x.height]) if any(x.height for x in res) else pl.DataFrame()
    if res.height:
        res = res.filter(pl.col("serie") == "No agrícola")  # estos informes usan la serie no agrícola
    if not res.height:
        return None, HTMLResponse(volver(f"Sin resultados para «{rol}» en {comuna}. Pruebe con el nombre de la calle y el número, o con el rol."), status_code=404)
    if res.height == 1:
        return [res["rol_id"][0]], None
    filas = "".join(
        f'<tr><td>{html.escape(r["direccion"] or "—")}</td><td>{html.escape(r["rol_id"])}</td><td>{html.escape(pi.DESTINOS.get(r["destino"], r["destino"] or "—"))}</td>'
        f'<td><form class="inline" method="post" action="{accion}" enctype="multipart/form-data"><input type="hidden" name="comuna" value="{html.escape(comuna)}">'
        f'<input type="hidden" name="rol" value="{html.escape(r["rol_id"].split("-", 1)[1])}"><input type="hidden" name="rid" value="{html.escape(r["rol_id"])}"><button>Elegir</button></form></td></tr>'
        for r in res.head(ter.MAX_RESULTADOS).iter_rows(named=True))
    aviso = "<p class='nota'>Los certificados no se trasladan a este paso (no se guardan): adjúntelos de nuevo con el rol elegido si los necesita.</p>" if con_archivos else ""
    cuerpo = (f"<h1>{html.escape(titulo)}</h1><h2>{res.height} propiedad(es) coinciden con «{html.escape(rol)}» en {html.escape(comuna)}</h2>"
              "<p class='nota'>Una misma dirección puede tener varios roles: el departamento, sus bodegas y estacionamientos, o varios lotes. Elija el que corresponde.</p>"
              f"{aviso}<table><thead><tr><th>Dirección</th><th>Rol</th><th>Destino</th><th></th></tr></thead><tbody>{filas}</tbody></table>"
              f"<p><a href='{'titulos' if accion == 'informe' else accion}'>← Nueva búsqueda</a></p>")
    return None, HTMLResponse(PAGINA.format(titulo=titulo, cuerpo=cuerpo))


@app.get("/reclamo", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def reclamo_inicio(error: str = "") -> str:
    ops = "".join(f"<option>{html.escape(c)}</option>" for c in comunas())
    return FORM_RECLAMO.format(opciones=ops, error=f'<p class="err">{html.escape(error)}</p>' if error else "")


@app.post("/reclamo", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def reclamo(rol: str = Form(...), comuna: str = Form(...), rid: str = Form("")) -> HTMLResponse:
    import re

    rol = rol.strip()[:120]
    if re.fullmatch(r"\d{4,5}-\d{1,5}-\d{1,5}", rid.strip()):
        cands = [rid.strip()]
    elif re.fullmatch(r"\d{1,5}-\d{1,5}", rol):
        try:
            cands = pi.resolver(rol, comuna)
        except SystemExit as e:
            return HTMLResponse(reclamo_inicio(str(e)), status_code=400)
    else:
        cands, resp = _por_direccion(rol, comuna, "reclamo", "Revisión de avalúo y contribuciones 2027", False, reclamo_inicio)
        if resp is not None:
            return resp
    d = exp.leer(cands)
    if d is None:
        return HTMLResponse(reclamo_inicio(f"El rol {rol} de {comuna} no está en el catastro 2021–2026 del Gran Santiago."), status_code=404)
    return HTMLResponse(exp.informe(d).replace("<body>", '<body><p><a href="reclamo">← Otro rol</a></p>', 1))


PAGINA = """<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{titulo}</title><meta name="robots" content="noindex">
<style>
:root{{--ink:#101828;--ink2:#475467;--rule:#d0d5dd;--bg:#fff;--soft:#f9fafb;--acc:#1849a9}}
@media (prefers-color-scheme:dark){{:root{{--ink:#f2f4f7;--ink2:#98a2b3;--rule:#344054;--bg:#0c111d;--soft:#161b26;--acc:#84adff}}}}
body{{font:15px/1.5 system-ui,sans-serif;color:var(--ink);background:var(--bg);max-width:760px;margin:0 auto;padding:28px 16px}}
h1{{font-size:1.4rem}} h2{{font-size:1.05rem;margin:1.6em 0 .4em;border-bottom:1px solid var(--rule);padding-bottom:4px}}
label{{display:block;font-weight:600;margin:14px 0 4px}} small{{color:var(--ink2);font-weight:400}}
input,select{{font:inherit;width:100%;box-sizing:border-box;padding:9px 10px;border:1px solid var(--rule);border-radius:8px;background:var(--soft);color:var(--ink)}}
button{{font:inherit;font-weight:600;padding:8px 14px;border:0;border-radius:8px;background:var(--acc);color:#fff;cursor:pointer}}
form.inline{{display:inline}} form.inline button{{padding:4px 10px;font-size:.85rem}}
table{{border-collapse:collapse;width:100%;font-size:.88rem}} th,td{{text-align:left;padding:5px 8px;border-bottom:1px solid var(--rule);vertical-align:top}}
td.n,th.n{{text-align:right;font-variant-numeric:tabular-nums}}
dl{{display:grid;grid-template-columns:max-content 1fr;gap:4px 16px;font-size:.9rem}} dt{{color:var(--ink2)}}
.caja{{background:var(--soft);border:1px solid var(--rule);border-radius:8px;padding:10px 14px;font-size:.88rem;color:var(--ink2)}}
.nota{{font-size:.82rem;color:var(--ink2)}} .err{{color:#b42318;font-weight:600}}
.niv{{display:inline-block;color:#fff;font-size:.7rem;text-transform:uppercase;padding:1px 6px;border-radius:4px;margin-right:4px;white-space:nowrap}} ul.al li{{margin:.4em 0}}
</style></head><body><p><a href="/">Inicio</a> · <a href="__ATLAS__">Mapa del avalúo</a> · <a href="reclamo">Revisión de avalúo 2027</a> · <a href="carpeta">Carpeta para corredores</a> · <a href="terreno">Ficha de terreno</a> · <a href="oportunidades">Oportunidades</a> · <a href="titulos">Pre-informe de títulos</a></p>{cuerpo}</body></html>"""
PAGINA = PAGINA.replace("__ATLAS__", URL_ATLAS)

PORTADA = f"""<h1>Avalúo y propiedades · Gran Santiago</h1>
<p class="caja">Herramientas con datos públicos del SII (catastro, avalúos y compraventas). Las consultas son por rol o dirección; no se guardan datos personales.</p>
<h2><a href="{URL_ATLAS}">Mapa del avalúo →</a></h2>
<p>Las 34 comunas y sus microbarrios: alza de contribuciones con el reavalúo 2027, avalúo frente a precio de venta, precios y oportunidades. Solo cifras agregadas.</p>
<h2>Para dueños</h2>
<p><a href="reclamo">Revisión de avalúo y contribuciones 2027 →</a><br><span class="nota">Cuánto pagaría en 2027 en tres escenarios, indicios de error en el avalúo, ventas comparables y cómo reclamar.</span></p>
<h2>Para corredores y brokers</h2>
<p><a href="carpeta">Carpeta de la propiedad →</a><br><span class="nota">Ficha, comparables, riesgos y documentos a pedir de un rol, en una sola página.</span></p>
<h2>Para quienes buscan terreno o desarrollan</h2>
<p><a href="oportunidades">Oportunidades por comuna →</a><br><span class="nota">Casas con probabilidad medible de redesarrollarse o ampliarse en 4 años.</span></p>
<p><a href="terreno">Ficha de terreno →</a><br><span class="nota">Urbano o rural según el SII, clases de suelo, superficie, avalúo y contribución.</span></p>
<h2>Para revisar títulos</h2>
<p><a href="titulos">Pre-informe de títulos →</a><br><span class="nota">Transferencias informadas al SII por rol, y lectura de certificados del Conservador (se procesan en memoria y no se guardan).</span></p>"""


def _comunas_terreno() -> list[tuple[int, str]]:
    c = ter.comunas_con_datos()
    return [(int(k), nombre_comuna(k, n)) for k, n in zip(c["cod_comuna"], c["nombre_sii"])]


def _form_terreno(error: str = "", cod: int | None = None, q: str = "") -> str:
    ops = "".join(f'<option value="{k}"{" selected" if k == cod else ""}>{html.escape(n)}</option>' for k, n in _comunas_terreno())
    err = f'<p class="err">{html.escape(error)}</p>' if error else ""
    return (f"<h1>Ficha de terreno</h1><p class='caja'>Busque por rol (manzana-predio) o por dirección. Muestra si el predio es urbano o rural según el SII, "
            f"sus clases de suelo si es agrícola, superficie, avalúo y contribución. Gran Santiago: catastro 2026-2S; resto de la Región Metropolitana: predios agrícolas del catastro 2022-1S.</p>{err}"
            f'<form method="post" action="terreno"><label for="cod">Comuna</label><select id="cod" name="cod" required>{ops}</select>'
            f'<label for="q">Rol o dirección <small>(por ejemplo 1035-64, o «Los Héroes parcela 39»)</small></label>'
            f'<input id="q" name="q" required maxlength="120" value="{html.escape(q)}" autocomplete="off"><p><button type="submit">Buscar</button></p></form>')


@app.get("/terreno", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def terreno_inicio() -> str:
    return PAGINA.format(titulo="Ficha de terreno", cuerpo=_form_terreno())


@app.post("/terreno", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def terreno(cod: int = Form(...), q: str = Form(...)) -> HTMLResponse:
    import re

    nombres = dict(_comunas_terreno())
    if cod not in nombres:
        return HTMLResponse(PAGINA.format(titulo="Ficha de terreno", cuerpo=_form_terreno("Comuna sin datos.", None, q)), status_code=400)
    q = q.strip()[:120]
    if re.fullmatch(r"\d{1,5}-\d{1,5}", q):
        m, p = q.split("-")
        d = ter.ficha(f"{cod}-{int(m)}-{int(p)}")
        if d is None:
            return HTMLResponse(PAGINA.format(titulo="Ficha de terreno", cuerpo=_form_terreno(f"El rol {q} no está en los datos de {nombres[cod]}.", cod, q)), status_code=404)
        extra = ""
        import polars as pl

        gs = pl.read_csv(REF / "comunas_cut.csv", separator=";")
        cut = gs.filter(pl.col("cod_comuna") == cod)["nombre_mapa"].to_list()
        if cut and gs.filter(pl.col("nombre_mapa") == cut[0]).height > 1:
            cut = []  # Santiago tiene 3 códigos SII: el formulario por nombre de comuna podría abrir otro rol
        if cut and d["semestre"] == "2026-2S":
            campos = f'<input type="hidden" name="comuna" value="{html.escape(cut[0])}"><input type="hidden" name="rol" value="{int(m)}-{int(p)}">'
            extra = (f'<form class="inline" method="post" action="informe">{campos}<button>Pre-informe de títulos</button></form> '
                     f'<form class="inline" method="post" action="reclamo">{campos}<button>Revisión de avalúo 2027</button></form>')
        boton = (f'<form class="inline" method="post" action="carpeta" enctype="multipart/form-data"><input type="hidden" name="cod" value="{cod}">'
                 f'<input type="hidden" name="rol" value="{int(m)}-{int(p)}"><button>Carpeta para corredores (PDF)</button></form> ')
        extra = "<h2>Más sobre este rol</h2>" + boton + extra
        return HTMLResponse(PAGINA.format(titulo=f"Terreno · rol {d['rol_id']}", cuerpo=ter.html_ficha(d, nombres[cod]) + dil.html_seccion(dil.evaluar(dil.cargar(d))) + extra))
    res = ter.buscar(cod, q)
    if not res.height:
        return HTMLResponse(PAGINA.format(titulo="Ficha de terreno", cuerpo=_form_terreno(f"Sin resultados para «{q}» en {nombres[cod]}. Pruebe con menos palabras o solo el nombre de la calle y el número.", cod, q)), status_code=404)
    filas = "".join(
        f'<tr><td>{html.escape(r["direccion"] or "—")}</td><td>{html.escape(r["rol_id"])}</td><td>{html.escape(pi.DESTINOS.get(r["destino"], r["destino"] or "—"))}</td><td>{html.escape(ter.ubicacion(r["cod_ubicacion"])[0].split(" (")[0])}</td>'
        f'<td><form class="inline" method="post" action="terreno"><input type="hidden" name="cod" value="{cod}"><input type="hidden" name="q" value="{html.escape(r["rol_id"].split("-", 1)[1])}"><button>Ver ficha</button></form></td></tr>'
        for r in res.iter_rows(named=True)
    )
    cuerpo = _form_terreno("", cod, q) + (f"<h2>{res.height} resultado(s){' (se muestran los primeros 30)' if res.height >= ter.MAX_RESULTADOS else ''}</h2>"
                                           f"<table><thead><tr><th>Dirección</th><th>Rol</th><th>Destino</th><th>Ubicación SII</th><th></th></tr></thead><tbody>{filas}</tbody></table>")
    return HTMLResponse(PAGINA.format(titulo="Ficha de terreno", cuerpo=cuerpo))


def _form_carpeta(error: str = "", cod: int | None = None, rol: str = "", corredora: str = "") -> str:
    ops = "".join(f'<option value="{k}"{" selected" if k == cod else ""}>{html.escape(n)}</option>' for k, n in _comunas_terreno())
    err = f'<p class="err">{html.escape(error)}</p>' if error else ""
    return (f"<h1>Carpeta de la propiedad</h1><p class='caja'>Para corredores y brokers: identificación, antifraude, historia de transferencias, valor, riesgos y trámites por organismo de una propiedad, "
            f"en un documento que se imprime o guarda como PDF. Puede buscarla por rol o por dirección.</p>{err}"
            f'<form method="post" action="carpeta" enctype="multipart/form-data"><label for="cod">Comuna</label><select id="cod" name="cod" required>{ops}</select>'
            f'<label for="rol">Rol o dirección <small>(rol como manzana-predio, por ejemplo 1035-64, o la dirección, por ejemplo «Los Héroes parcela 39»)</small></label><input id="rol" name="rol" required maxlength="120" value="{html.escape(rol)}" autocomplete="off">'
            f'<label for="corredora">Preparado por <small>(opcional: nombre de la corredora, aparece en el encabezado)</small></label><input id="corredora" name="corredora" maxlength="80" value="{html.escape(corredora)}">'
            f'<label for="rut">RUT del vendedor <small>(opcional: se compara con el certificado de dominio, en memoria; no se guarda)</small></label><input id="rut" name="rut" maxlength="14" autocomplete="off">'
            f'<label for="pdf">Certificados del Conservador <small>(opcional: dominio vigente y gravámenes, hasta 8 PDF de 12 MB; se procesan en memoria y no se guardan)</small></label>'
            f'<input id="pdf" name="archivos" type="file" accept="application/pdf" multiple><p><button type="submit">Armar carpeta</button></p></form>')


@app.get("/carpeta", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def carpeta_inicio() -> str:
    return PAGINA.format(titulo="Carpeta de la propiedad", cuerpo=_form_carpeta())


@app.post("/carpeta", response_class=HTMLResponse, dependencies=[Depends(limitar)])
async def carpeta(request: Request, cod: int = Form(...), rol: str = Form(...), corredora: str = Form(""), rut: str = Form(""),
                  archivos: list[UploadFile] = File(default=[])) -> HTMLResponse:
    import re

    nombres = dict(_comunas_terreno())
    rol = rol.strip()[:120]
    if cod not in nombres or not rol:
        return HTMLResponse(PAGINA.format(titulo="Carpeta de la propiedad", cuerpo=_form_carpeta("Elija la comuna e ingrese un rol o una dirección.", cod, rol, corredora)), status_code=400)
    if not re.fullmatch(r"\d{1,5}-\d{1,5}", rol):
        # Dirección → rol con el buscador de la ficha de terreno. Con un solo resultado se arma la carpeta directo.
        res = ter.buscar(cod, rol)
        if not res.height:
            return HTMLResponse(PAGINA.format(titulo="Carpeta de la propiedad", cuerpo=_form_carpeta(f"Sin resultados para «{rol}» en {nombres[cod]}. Pruebe con el nombre de la calle y el número, o con el rol.", cod, rol, corredora)), status_code=404)
        if res.height > 1:
            filas = "".join(
                f'<tr><td>{html.escape(r["direccion"] or "—")}</td><td>{html.escape(r["rol_id"])}</td><td>{html.escape(pi.DESTINOS.get(r["destino"], r["destino"] or "—"))}</td>'
                f'<td><form class="inline" method="post" action="carpeta" enctype="multipart/form-data"><input type="hidden" name="cod" value="{cod}">'
                f'<input type="hidden" name="rol" value="{html.escape(r["rol_id"].split("-", 1)[1])}"><input type="hidden" name="corredora" value="{html.escape(corredora[:80])}"><button>Armar carpeta</button></form></td></tr>'
                for r in res.iter_rows(named=True))
            aviso = "<p class='nota'>El RUT del vendedor y los certificados no se trasladan a este paso (no se guardan): vuelva a ingresarlos en el formulario con el rol elegido si los necesita.</p>" if (rut.strip() or any(a.filename for a in archivos)) else ""
            cuerpo = _form_carpeta("", cod, rol, corredora) + (f"<h2>{res.height} propiedad(es) coinciden con «{html.escape(rol)}»{' (se muestran las primeras 30)' if res.height >= ter.MAX_RESULTADOS else ''}</h2>{aviso}"
                                                               f"<table><thead><tr><th>Dirección</th><th>Rol</th><th>Destino</th><th></th></tr></thead><tbody>{filas}</tbody></table>")
            return HTMLResponse(PAGINA.format(titulo="Carpeta de la propiedad", cuerpo=cuerpo))
        rol = res["rol_id"][0].split("-", 1)[1]
    m, p = rol.split("-")
    lecturas = None
    subidos = [a for a in archivos if a.filename][: cert.MAX_ARCHIVOS]
    if subidos:
        limitar_subidas(request)
        datos = [(a.filename, await a.read(cert.MAX_BYTES + 1)) for a in subidos]
        lecturas = cert.leer_archivos(datos)
        del datos
    cuerpo = car.armar(f"{cod}-{int(m)}-{int(p)}", nombres[cod], corredora.strip()[:80], lecturas, rut.strip() or None)
    del lecturas, rut
    if cuerpo is None:
        return HTMLResponse(PAGINA.format(titulo="Carpeta de la propiedad", cuerpo=_form_carpeta(f"El rol {rol} no está en los datos de {nombres[cod]}.", cod, rol, corredora)), status_code=404)
    return HTMLResponse(cuerpo)


PAGINA_ANCHA = PAGINA.replace("max-width:760px", "max-width:1240px").replace(
    "</style>",
    """.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:16px 0}} .kpis div{{background:var(--soft);border:1px solid var(--rule);border-radius:8px;padding:10px 12px}}
.kpis b{{display:block;font-size:1.4rem;font-variant-numeric:tabular-nums}} .kpis span{{font-size:.8rem;color:var(--ink2)}}
.filtros{{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:end;background:var(--soft);border:1px solid var(--rule);border-radius:8px;padding:10px 12px;margin-bottom:16px}}
.filtros label{{margin:0;font-size:.8rem;font-weight:600;display:flex;flex-direction:column;gap:4px}} .filtros select,.filtros input{{width:auto;min-width:120px;padding:6px 8px}}
.filtros .chk{{flex-direction:row;align-items:center;font-weight:400}} .filtros .chk input{{min-width:0}}
.vista{{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:20px;align-items:start}} .mapa{{width:100%;height:auto;background:var(--soft);border-radius:8px}}
@media (max-width:1000px){{.vista{{grid-template-columns:1fr}} .kpis{{grid-template-columns:repeat(2,1fr)}}}}
@media (max-width:640px){{body{{overflow-wrap:anywhere}} table.lista,table.lista tbody{{display:block;width:100%}} .filtros select,.filtros input{{max-width:100%}} .filtros label{{max-width:100%}} table.lista thead{{display:none}} table.lista tr{{display:block;border:1px solid var(--rule);border-radius:8px;margin:0 0 10px;padding:6px}}
table.lista td{{display:block;border:0;padding:3px 6px}} table.lista td.n{{text-align:left}} table.lista td[data-l]:not([data-l=''])::before{{content:attr(data-l) " · ";color:var(--ink2);font-size:.75rem}}}}
</style>""")


@app.get("/oportunidades", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def oportunidades(cod: int | None = None, tipo: str = "desarrollo", nivel: str = "AB", terreno_min: str = "", terreno_max: str = "", mb: str = "", ensamble: str = "") -> HTMLResponse:
    def entero(x: str) -> int:
        return max(0, min(int(x), 10_000_000)) if x.strip().isdigit() else 0

    lista = opui.comunas()
    nombres = dict(lista)
    ops = "".join(f'<option value="{k}"{" selected" if k == cod else ""}>{html.escape(n)}</option>' for k, n in lista)
    if cod is None or cod not in nombres:
        cuerpo = ("<h1>Oportunidades por comuna</h1><p class='caja'>Casas con probabilidad medible de redesarrollarse o ampliarse en 4 años, y viviendas con indicio de error de avalúo. "
                  "Elija una comuna para ver su mapa y el listado.</p>"
                  f"<form method='get' action='oportunidades' class='filtros'><label>Comuna<select name='cod'>{ops}</select></label><button type='submit'>Ver</button></form>"
                  + opui.resumen_comunas())
        return HTMLResponse(PAGINA_ANCHA.format(titulo="Oportunidades", cuerpo=cuerpo))
    f = opui.Filtros(
        tipo=tipo if tipo in ("desarrollo", "redesarrollo", "ampliación", "ahorro") else "desarrollo",
        nivel=nivel if nivel in ("A", "AB", "ABC") else "AB",
        terreno_min=entero(terreno_min),
        terreno_max=entero(terreno_max),
        microbarrio=mb if mb.startswith(f"{cod}-") else "",
        solo_ensamble=ensamble == "1",
    )
    mapa = opui.enlace_mapa(cod)
    ver_mapa = f" · <a href='{html.escape(mapa)}'>Ver {html.escape(nombres[cod])} en el mapa del avalúo →</a>" if mapa else ""
    cuerpo = f"<p><a href='oportunidades'>← Todas las comunas</a>{ver_mapa}</p>" + opui.html_vista(cod, nombres[cod], f, ops)
    return HTMLResponse(PAGINA_ANCHA.format(titulo=f"Oportunidades · {nombres[cod]}", cuerpo=cuerpo))


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")), access_log=False, proxy_headers=True, forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
