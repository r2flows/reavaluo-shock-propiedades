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
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.formparsers import MultiPartParser

from src.etl.common import NOMBRE_ZONA, REF, ROOT, URL_ATLAS, nombre_comuna, zona_de
from src.titulos import certificados as cert
from src.titulos import documentos as docs
from src.titulos import estilo
from src.titulos import metricas
from src.producto import expediente as exp
from src.producto import carpeta as car
from src.producto import diligencia as dil
from src.producto import oportunidades_ui as opui
from src.producto import terreno as ter
from src.titulos import preinforme as pi

USUARIO = os.environ.get("PREINFORME_USUARIO", "")
CLAVE = os.environ.get("PREINFORME_CLAVE", "")
CREDENCIALES = bool(USUARIO) and len(CLAVE) >= 16

@asynccontextmanager
async def _ciclo_de_vida(_app):
    """Vuelca los totales de la medición al log cada hora y al apagar (src/titulos/metricas.py)."""
    import asyncio

    async def ciclo() -> None:
        while True:
            await asyncio.sleep(3600)
            metricas.volcar()

    tarea = asyncio.create_task(ciclo())
    try:
        yield
    finally:
        tarea.cancel()
        metricas.volcar()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=_ciclo_de_vida)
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


# Sin scripts. Fuentes de Google (las mismas del atlas) para el sistema de diseño común (src/titulos/estilo.py)
CSP = ("default-src 'none'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
       "img-src 'self' data:; form-action 'self'; frame-ancestors 'none'")
# El atlas es una página estática con agregados (sin datos por rol): usa d3 (cdnjs), fuentes de Google y lee sus JSON
CSP_ATLAS = ("default-src 'none'; script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
             "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
             "connect-src 'self'; img-src 'self' data:; form-action 'none'; frame-ancestors 'none'")


# Los documentos subidos deben quedar SOLO EN MEMORIA (CLAUDE.md). Starlette pasa a un archivo temporal en disco las
# partes de más de `max_file_size` (1 MB por omisión): se sube ese umbral al tamaño máximo de una petición y se rechaza,
# antes de leerla, toda subida más grande o sin tamaño declarado. Así ninguna parte llega a escribirse en disco.
MAX_SUBIDA_BYTES = 40 * 1024 * 1024
MultiPartParser.max_file_size = MAX_SUBIDA_BYTES + 1


# Dominio canónico (avalia.agentloop.lat): con DOMINIO_CANONICO definido, las visitas que llegan por la URL de Railway
# (*.up.railway.app) se redirigen con 301 a la misma ruta en el dominio nuevo. Sin la variable no se redirige nada, para
# no cortar el servicio mientras el DNS no esté listo. /salud y /version quedan fuera (chequeo de salud y despliegue).
DOMINIO_CANONICO = os.environ.get("DOMINIO_CANONICO", "").strip().lower()
SIN_REDIRECCION = {"/salud", "/version"}


@app.middleware("http")
async def dominio_canonico(request: Request, call_next):
    host = request.headers.get("host", "").split(":")[0].lower()
    if DOMINIO_CANONICO and host.endswith(".up.railway.app") and request.url.path not in SIN_REDIRECCION:
        destino = f"https://{DOMINIO_CANONICO}{request.url.path}" + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(destino, status_code=301)
    return await call_next(request)


@app.middleware("http")
async def tope_subidas(request: Request, call_next):
    if request.method == "POST" and request.headers.get("content-type", "").startswith("multipart/"):
        largo = request.headers.get("content-length", "")
        if not largo.isdigit():
            return PlainTextResponse("La subida debe declarar su tamaño.", status_code=411)
        if int(largo) > MAX_SUBIDA_BYTES:
            return PlainTextResponse("Los documentos superan el máximo de 40 MB por consulta.", status_code=413)
    return await call_next(request)


@app.middleware("http")
async def cabeceras(request: Request, call_next):
    r = await call_next(request)
    atlas = request.url.path.startswith("/mapa/")
    r.headers.update({
        "Cache-Control": "public, max-age=600" if atlas else "no-store", "X-Frame-Options": "DENY",
        # same-origin: el Referer solo viaja dentro del sitio (atribución de formularios); a terceros no se manda nada
        "Referrer-Policy": "same-origin", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": CSP_ATLAS if atlas else CSP,
        "Strict-Transport-Security": "max-age=31536000",
    })
    if not indexable(request):
        r.headers["X-Robots-Tag"] = "noindex, nofollow"
    return r


# Páginas generales que los buscadores pueden indexar (sin datos por rol); todo lo demás lleva noindex.
INDEXABLES = {"/", "/mapa/", "/mapa/ohiggins/", "/mapa/maule/", "/mapa/nuble/", "/mapa/biobio/", "/privacidad", "/reclamo", "/carpeta", "/documentos", "/terreno", "/titulos", "/oportunidades"}


def indexable(request: Request) -> bool:
    otros = [k for k in request.query_params if not k.startswith("utm_")]
    return request.method == "GET" and request.url.path in INDEXABLES and not otros


def _informe(cuerpo: str) -> HTMLResponse:
    """Respuesta de un informe por rol: la medición lo cuenta como «informe» (cabecera interna, se quita al responder)."""
    return HTMLResponse(cuerpo, headers={"X-Avalia-Informe": "1"})


@app.middleware("http")
async def medir(request: Request, call_next):
    """Medición agregada (src/titulos/metricas.py): solo totales por día, herramienta y utm; sin IP, rol ni cookies."""
    r = await call_next(request)
    es_informe = r.headers.get("x-avalia-informe") == "1"
    if es_informe:
        del r.headers["x-avalia-informe"]
    herr = metricas.herramienta(request.url.path)
    if herr and herr != "contacto" and r.status_code == 200:
        fuente, campana = metricas.origen(request.url.query, request.headers.get("referer"), request.headers.get("host", ""))
        if es_informe:
            metricas.registrar("informe", herr, fuente, campana)
        elif request.method == "GET":
            metricas.registrar("visita", herr, fuente, campana)
    return r


def comunas() -> list[str]:
    """Nombres de comuna de los formularios por nombre, ordenados por zona (Gran Santiago primero) y alfabéticamente."""
    import polars as pl

    c = pl.read_csv(REF / "comunas_cut.csv", separator=";").unique("nombre_mapa", keep="first")
    orden = {z: i for i, z in enumerate(NOMBRE_ZONA)}
    return [n for _, n in sorted((orden.get(zona_de(k) or "", 99), n) for k, n in zip(c["cod_comuna"], c["nombre_mapa"]))]


def _grupo(cod: int) -> str:
    z = zona_de(cod)
    if z:
        return NOMBRE_ZONA[z]
    return "Resto de la Región Metropolitana" if 13 <= int(cod) // 1000 <= 16 else "Otras comunas"


def grupos_por_nombre() -> dict[str, str]:
    import polars as pl

    c = pl.read_csv(REF / "comunas_cut.csv", separator=";")
    return {n: _grupo(k) for k, n in zip(c["cod_comuna"], c["nombre_mapa"])}


def grupos_por_codigo(ops: list[tuple[str, str]]) -> dict[str, str]:
    return {v: _grupo(int(v)) for v, _ in ops}


def _ordenar_por_grupo(ops: list[tuple[str, str]]) -> list[tuple[str, str]]:
    orden = {g: i for i, g in enumerate([*NOMBRE_ZONA.values(), "Resto de la Región Metropolitana", "Otras comunas"])}
    return sorted(ops, key=lambda o: (orden[_grupo(int(o[0]))], o[1]))


def _apertura(eyebrow: str, titulo: str, bajada: str, form: str, error: str = "", extra: str = "") -> str:
    """Página de apertura de una herramienta: encabezado, error (si hay) y el formulario con solo los campos obligatorios."""
    err = f'<p class="err" role="alert">{html.escape(error)}</p>' if error else ""
    plantilla = PAGINA_PRIVADA if (error or extra) else PAGINA  # con resultados o errores: noindex
    return plantilla.format(titulo=html.escape(titulo), cuerpo=f'<p class="eyebrow">{eyebrow}</p><h1>{titulo}</h1><p class="lede">{bajada}</p>{err}{form}{extra}')


def _form_por_nombre(accion: str, boton: str, comuna: str | None = None, rol: str = "") -> str:
    """Pre-informe y revisión de avalúo: la comuna va por nombre (Santiago agrupa sus tres códigos SII)."""
    return estilo.formulario(accion, "comuna", [(c, c) for c in comunas()], comuna, "rol", rol, "Ej.: 152-779 o Irarrázaval 366", boton,
                             grupos=grupos_por_nombre())


TXT_TITULOS = ("Para revisar títulos", "Pre-informe de títulos",
               "Las transferencias de la propiedad informadas al SII, su historia en el catastro y las alertas para el estudio de títulos.")
TXT_RECLAMO = ("Para dueños", "Revisión de avalúo y contribuciones 2027",
               "Cuánto pagarías de contribuciones en 2027 en tres escenarios, si hay indicios de error técnico en tu avalúo, "
               "ventas comparables de tu barrio y cómo reclamar.")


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
    return HTMLResponse(PAGINA_INDEXABLE.format(titulo="Avalia · Avalúo y propiedades de Santiago y la zona centro-sur", cuerpo=PORTADA + estilo.contacto("portada")))


@app.get("/contacto", dependencies=[Depends(limitar)])
def contacto(canal: str = "", h: str = "portada") -> RedirectResponse:
    """Cuenta el clic de contacto (agregado) y redirige a WhatsApp o al correo del equipo, que vienen del entorno."""
    import re
    from urllib.parse import quote

    herr = re.sub(r"[^a-z]", "", h.lower())[:20] or "portada"
    numero = re.sub(r"\D", "", os.environ.get("CONTACTO_WHATSAPP", ""))
    correo = os.environ.get("CONTACTO_EMAIL", "").strip()
    texto = f"Hola, vengo de Avalia ({herr}) y quiero ayuda con una propiedad."
    if canal == "whatsapp" and numero:
        destino = f"https://wa.me/{numero}?text={quote(texto)}"
    elif canal == "correo" and "@" in correo:
        destino = f"mailto:{correo}?subject={quote('Avalia: consulta (' + herr + ')')}"
    else:
        raise HTTPException(404, "Contacto no disponible")
    metricas.registrar("contacto", herr, *metricas.origen("", None, ""))
    return RedirectResponse(destino, status_code=303)


@app.get("/privacidad", response_class=HTMLResponse)
def privacidad() -> HTMLResponse:
    correo = os.environ.get("CONTACTO_EMAIL", "").strip()
    escribir = f'escríbenos a <a href="mailto:{html.escape(correo)}">{html.escape(correo)}</a>' if "@" in correo else "escríbenos por los canales de contacto del sitio"
    cuerpo = f"""<p class="eyebrow">Aviso de privacidad</p><h1>Cómo tratamos tus datos</h1>
<p class="lede">Avalia es un proyecto en etapa beta, aún sin sociedad constituida. Usa datos públicos del SII para
mostrar información de propiedades del Gran Santiago y las regiones de O'Higgins, Maule, Ñuble y Biobío.</p>
<h2>Lo que consultas</h2>
<p>Cuando buscas un rol o una dirección, calculamos el informe en el momento con datos públicos (catastro y avalúos del SII
y compraventas informadas en el Formulario 2890). No guardamos qué propiedad consultaste ni quién eres.</p>
<h2>Documentos que subes</h2>
<p>Los certificados del Conservador, de la Tesorería o de la Dirección de Obras que subes se leen en memoria para esa consulta,
se muestran solo en tu pantalla y se descartan. No se guardan en archivos ni bases de datos, no se registran y no se comparten.</p>
<h2>Lo que medimos</h2>
<p>Contamos totales por día: visitas e informes por herramienta, clics en el botón de contacto y el origen de la visita
cuando el enlace lo indica (por ejemplo «utm_source=instagram»). No usamos cookies ni guardamos tu IP en esa medición.</p>
<h2>Lo que queda en otros servicios</h2>
<ul><li>Para evitar abusos, el servidor mantiene en memoria, durante 10 minutos, cuántas consultas hace cada dirección IP.</li>
<li>El proveedor de hosting (Railway) registra datos técnicos de las conexiones, como la IP y la dirección de la página pedida.</li>
<li>Las tipografías se cargan desde Google Fonts, que recibe la IP del navegador.</li>
<li>Si nos escribes por WhatsApp o correo, tus mensajes quedan en esos servicios y los usamos solo para responderte.</li></ul>
<h2>Tus derechos</h2>
<p>Para preguntar qué datos tenemos de ti, corregirlos o pedir que los eliminemos, {escribir}.</p>
<p class="pie">Las cifras del sitio son referenciales: no reemplazan una tasación, un estudio de títulos ni una asesoría tributaria.</p>"""
    return HTMLResponse(PAGINA.format(titulo="Privacidad", cuerpo=cuerpo))


@app.get("/estadisticas", response_class=HTMLResponse, dependencies=[Depends(autenticar)])
def estadisticas() -> HTMLResponse:
    """Totales desde el arranque del proceso (protegido con clave). El histórico está en los logs: src/comercial/reporte.py."""
    filas = metricas.totales()
    tabla = "".join(f"<tr><td>{f['dia']}</td><td>{f['evento']}</td><td>{f['herramienta']}</td><td>{html.escape(f['utm_source'])}</td>"
                    f"<td>{html.escape(f['utm_campaign'])}</td><td class=n>{f['n']}</td></tr>" for f in filas) or "<tr><td colspan=6>Sin datos aún.</td></tr>"
    cuerpo = (f"<h1>Estadísticas</h1><p class='nota'>Totales desde el último arranque del servicio. Sin datos personales.</p>"
              f"<table><thead><tr><th>Día</th><th>Evento</th><th>Herramienta</th><th>utm_source</th><th>utm_campaign</th><th class=n>N</th></tr></thead><tbody>{tabla}</tbody></table>")
    return HTMLResponse(PAGINA_PRIVADA.format(titulo="Estadísticas", cuerpo=cuerpo))


# Atlas del avalúo (antes un sitio aparte con Caddy): index.html y sus tres JSON, armados por src.presentacion.construir_pagina.
# En el servicio vienen en atlas/ (src.titulos.construir_servicio); en local se leen de web/build/.
ATLAS_JSON = ("calles.json", "microbarrios.json", "microbarrios.geojson")


ZONAS_ATLAS = ("ohiggins", "maule", "nuble", "biobio")  # Fase 10: /mapa/{zona}/ (el Gran Santiago sigue en /mapa/)


def _archivo_atlas(nombre: str, zona: str = ""):
    """Archivo del atlas: en el despliegue, atlas/[zonas/{zona}/]; en local, web/build/[zonas/{zona}/]."""
    sub = f"zonas/{zona}/" if zona else ""
    for f in (ROOT / "atlas" / f"{sub}{nombre}", ROOT / "web" / "build" / (f"{sub}{nombre}" if nombre == "index.html" else f"{sub}data/{nombre}")):
        if f.is_file():
            return f
    raise HTTPException(404)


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


@app.get("/mapa/{zona}", include_in_schema=False)
def mapa_zona_sin_barra(zona: str) -> RedirectResponse:
    if zona not in ZONAS_ATLAS:
        raise HTTPException(404)
    return RedirectResponse(f"/mapa/{zona}/", status_code=308)


@app.get("/mapa/{zona}/", include_in_schema=False)
def mapa_zona(zona: str) -> FileResponse:
    if zona not in ZONAS_ATLAS:  # lista cerrada
        raise HTTPException(404)
    return FileResponse(_archivo_atlas("index.html", zona), media_type="text/html; charset=utf-8")


@app.get("/mapa/{zona}/data/{nombre}", include_in_schema=False)
def mapa_zona_datos(zona: str, nombre: str) -> FileResponse:
    if zona not in ZONAS_ATLAS or nombre not in ATLAS_JSON:
        raise HTTPException(404)
    return FileResponse(_archivo_atlas(nombre, zona), media_type="application/geo+json" if nombre.endswith(".geojson") else "application/json")


@app.get("/titulos", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def inicio(error: str = "") -> str:
    return _apertura(*TXT_TITULOS, _form_por_nombre("informe", "Ver pre-informe"), error)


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
        return HTMLResponse(inicio(f"El rol {rol} de {comuna} no está en el catastro 2021–2026 de las zonas que cubrimos (Gran Santiago, O'Higgins, Maule, Ñuble y Biobío)."), status_code=404)
    extra = ""
    subidos = [a for a in archivos if a.filename][: cert.MAX_ARCHIVOS]
    if subidos:
        limitar_subidas(request)
        datos = [(a.filename, await a.read(cert.MAX_BYTES + 1)) for a in subidos]
        lecturas = cert.leer_archivos(datos)
        del datos
        extra = cert.seccion_html(lecturas, cert.cruzar(lecturas, d["rol_id"], d["transf"]))
        del lecturas
    return _informe(estilo.informe(pi.informe(d, extra), "titulos", documentos=estilo.enlace_documentos(d["rol_id"])))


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
        f'<td><form class="inline" method="post" action="{accion}"><input type="hidden" name="comuna" value="{html.escape(comuna)}">'
        f'<input type="hidden" name="rol" value="{html.escape(r["rol_id"].split("-", 1)[1])}"><input type="hidden" name="rid" value="{html.escape(r["rol_id"])}"><button>Elegir</button></form></td></tr>'
        for r in res.head(ter.MAX_RESULTADOS).iter_rows(named=True))
    aviso = "<p class='nota'>Los certificados no se trasladan a este paso (no se guardan): adjúntelos de nuevo con el rol elegido si los necesita.</p>" if con_archivos else ""
    cuerpo = (f"<h1>{html.escape(titulo)}</h1><h2>{res.height} propiedad(es) coinciden con «{html.escape(rol)}» en {html.escape(comuna)}</h2>"
              "<p class='nota'>Una misma dirección puede tener varios roles: el departamento, sus bodegas y estacionamientos, o varios lotes. Elija el que corresponde.</p>"
              f"{aviso}<table><thead><tr><th>Dirección</th><th>Rol</th><th>Destino</th><th></th></tr></thead><tbody>{filas}</tbody></table>"
              f"<p><a href='{'titulos' if accion == 'informe' else accion}'>← Nueva búsqueda</a></p>")
    return None, HTMLResponse(PAGINA_PRIVADA.format(titulo=titulo, cuerpo=cuerpo))


@app.get("/reclamo", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def reclamo_inicio(error: str = "") -> str:
    return _apertura(*TXT_RECLAMO, _form_por_nombre("reclamo", "Revisar mi avalúo"), error)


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
        return HTMLResponse(reclamo_inicio(f"El rol {rol} de {comuna} no está en el catastro 2021–2026 de las zonas que cubrimos (Gran Santiago, O'Higgins, Maule, Ñuble y Biobío)."), status_code=404)
    return _informe(estilo.informe(exp.informe(d), "reclamo", documentos=estilo.enlace_documentos(d["rol_id"])))


PAGINA = estilo.plantilla(indexar=True)  # portada y aperturas: sin datos por rol
PAGINA_ANCHA = estilo.plantilla(ancho=True)
PAGINA_INDEXABLE = estilo.plantilla(indexar=True, sufijo=False)  # portada: la marca va primero en el título
PAGINA_PRIVADA = estilo.plantilla()  # resultados y fichas por rol: noindex


def _tarjeta(href: str, icono: str, quien: str, titulo: str, texto: str, clase: str = "") -> str:
    return (f'<a href="{href}"{f" class={chr(34)}{clase}{chr(34)}" if clase else ""}>{estilo.ICONOS[icono]}<span class="quien">{quien}</span>'
            f'<strong>{titulo}</strong><span class="d">{texto}</span></a>')


PORTADA = ('<p class="eyebrow">Gran Santiago, O\'Higgins, Maule, Ñuble y Biobío · datos públicos del SII</p>'
           '<h1>La información de cada propiedad, lista para usar</h1>'
           '<p class="lede">Avalúos, contribuciones, compraventas reales y catastro de todas las propiedades del Gran Santiago y de las regiones de O\'Higgins, Maule, Ñuble y Biobío, '
           'ordenados para dueños, corredores y quienes buscan terreno. Busca por rol o por dirección.</p>'
           '<section class="zonas-inicio" aria-label="Mapa del avalúo por zona"><div class="cab">' + estilo.ICONOS["mapa"]
           + '<span class="quien">Para empezar</span><strong>Mapa del avalúo: elige tu zona</strong>'
           '<span class="d">Cada comuna y sus microbarrios: cuánto subirían las contribuciones en 2027, precio frente a avalúo y oportunidades.</span></div>'
           '<div class="zs">' + "".join(f'<a href="{h}"><b>{html.escape(n)}</b><span>{k} comunas</span></a>' for h, n, k in estilo.ZONAS_ATLAS)
           + '</div></section>'
           '<div class="herr">'
           + _tarjeta("reclamo", "casa", "Dueños", "Revisión de avalúo 2027",
                      "Cuánto pagarías en 2027, si hay indicios de error en tu avalúo y cómo reclamar.")
           + _tarjeta("carpeta", "carpeta", "Corredores y brokers", "Carpeta de la propiedad",
                      "Ficha, comparables, riesgos y documentos a pedir, lista para imprimir.")
           + _tarjeta("documentos", "documentos", "Corredores y abogados", "Documentos de la propiedad",
                      "Qué certificados pedir, dónde, cuánto cuestan y con qué datos; súbelos y los cruzamos con el SII.")
           + _tarjeta("terreno", "terreno", "Compradores de terreno", "Ficha de terreno",
                      "Urbano o rural según el SII, suelos, superficie, contribución y riesgos.")
           + _tarjeta("oportunidades", "grafico", "Inversionistas y desarrolladores", "Oportunidades por comuna",
                      "Casas con probabilidad medible de redesarrollarse o ampliarse en 4 años.")
           + _tarjeta("titulos", "titulos", "Abogados", "Pre-informe de títulos",
                      "Transferencias informadas al SII y alertas para el estudio de títulos.")
           + '</div><p class="pie">Fuentes: catastro y avalúos del SII, compraventas declaradas al SII (formulario 2890) y UF del SII. '
           'No registramos qué propiedad consultas ni quién eres: solo contamos visitas por herramienta. Las cifras son referenciales: no reemplazan una tasación, '
           'un estudio de títulos ni una asesoría tributaria.</p>')


def _comunas_terreno() -> list[tuple[int, str]]:
    c = ter.comunas_con_datos()
    return [(int(k), nombre_comuna(k, n)) for k, n in zip(c["cod_comuna"], c["nombre_sii"])]


TXT_TERRENO = ("Para compradores de terreno", "Ficha de terreno",
               "Si el predio es urbano o rural según el SII, sus clases de suelo, superficie, avalúo, contribución y los riesgos a revisar antes de comprar.")
NOTA_TERRENO = ("<p class='nota'>Gran Santiago y regiones de O'Higgins, Maule, Ñuble y Biobío: catastro 2026-2S. Resto de la Región Metropolitana: predios agrícolas del catastro 2022-1S.</p>")


def _form_terreno(error: str = "", cod: int | None = None, q: str = "", extra: str = "") -> str:
    """Página de apertura de la ficha de terreno (cuerpo completo), con resultados opcionales debajo (`extra`)."""
    ops = _ordenar_por_grupo([(str(k), n) for k, n in _comunas_terreno()])
    form = estilo.formulario("terreno", "cod", ops, str(cod) if cod else None, "q", q, "Ej.: 1035-64 o Los Héroes parcela 39", "Ver ficha",
                             grupos=grupos_por_codigo(ops))
    return _apertura(*TXT_TERRENO, form, error, NOTA_TERRENO + extra)


@app.get("/terreno", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def terreno_inicio() -> str:
    return _form_terreno()


@app.post("/terreno", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def terreno(cod: int = Form(...), q: str = Form(...)) -> HTMLResponse:
    import re

    nombres = dict(_comunas_terreno())
    if cod not in nombres:
        return HTMLResponse((_form_terreno("Comuna sin datos.", None, q)), status_code=400)
    q = q.strip()[:120]
    if re.fullmatch(r"\d{1,5}-\d{1,5}", q):
        m, p = q.split("-")
        d = ter.ficha(f"{cod}-{int(m)}-{int(p)}")
        if d is None:
            return HTMLResponse((_form_terreno(f"El rol {q} no está en los datos de {nombres[cod]}.", cod, q)), status_code=404)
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
        boton = (f'<form class="inline" method="post" action="carpeta"><input type="hidden" name="cod" value="{cod}">'
                 f'<input type="hidden" name="rol" value="{int(m)}-{int(p)}"><button>Carpeta para corredores (PDF)</button></form> ')
        extra = "<h2>Más sobre este rol</h2>" + boton + extra
        volver = "<p class='volver'><a href='terreno'>← Otra propiedad</a></p>"
        return _informe(PAGINA_PRIVADA.format(titulo=f"Terreno · rol {d['rol_id']}", cuerpo=volver + ter.html_ficha(d, nombres[cod]) + dil.html_seccion(dil.evaluar(dil.cargar(d))) + extra + estilo.contacto("terreno")))
    res = ter.buscar(cod, q)
    if not res.height:
        return HTMLResponse((_form_terreno(f"Sin resultados para «{q}» en {nombres[cod]}. Pruebe con menos palabras o solo el nombre de la calle y el número.", cod, q)), status_code=404)
    filas = "".join(
        f'<tr><td>{html.escape(r["direccion"] or "—")}</td><td>{html.escape(r["rol_id"])}</td><td>{html.escape(pi.DESTINOS.get(r["destino"], r["destino"] or "—"))}</td><td>{html.escape(ter.ubicacion(r["cod_ubicacion"])[0].split(" (")[0])}</td>'
        f'<td><form class="inline" method="post" action="terreno"><input type="hidden" name="cod" value="{cod}"><input type="hidden" name="q" value="{html.escape(r["rol_id"].split("-", 1)[1])}"><button>Ver ficha</button></form></td></tr>'
        for r in res.iter_rows(named=True)
    )
    return HTMLResponse(_form_terreno("", cod, q, f"<h2>{res.height} resultado(s){' (se muestran los primeros 30)' if res.height >= ter.MAX_RESULTADOS else ''}</h2>"
                                             f"<table><thead><tr><th>Dirección</th><th>Rol</th><th>Destino</th><th>Ubicación SII</th><th></th></tr></thead><tbody>{filas}</tbody></table>"))


TXT_CARPETA = ("Para corredores y brokers", "Carpeta de la propiedad",
               "Identificación, historia de transferencias, valor, riesgos y documentos a pedir de una propiedad, "
               "en un documento listo para imprimir o guardar como PDF.")


def _form_carpeta(error: str = "", cod: int | None = None, rol: str = "", corredora: str = "", extra: str = "") -> str:
    """Página de apertura de la carpeta: solo comuna y rol o dirección. `corredora` se conserva por compatibilidad (no se pide)."""
    ops = _ordenar_por_grupo([(str(k), n) for k, n in _comunas_terreno()])
    form = estilo.formulario("carpeta", "cod", ops, str(cod) if cod else None, "rol", rol, "Ej.: 1035-64 o Los Héroes parcela 39", "Armar carpeta",
                             grupos=grupos_por_codigo(ops))
    return _apertura(*TXT_CARPETA, form, error, extra)


@app.get("/carpeta", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def carpeta_inicio() -> str:
    return _form_carpeta()


@app.post("/carpeta", response_class=HTMLResponse, dependencies=[Depends(limitar)])
async def carpeta(request: Request, cod: int = Form(...), rol: str = Form(...), corredora: str = Form(""), rut: str = Form(""),
                  archivos: list[UploadFile] = File(default=[])) -> HTMLResponse:
    import re

    nombres = dict(_comunas_terreno())
    rol = rol.strip()[:120]
    if cod not in nombres or not rol:
        return HTMLResponse((_form_carpeta("Elija la comuna e ingrese un rol o una dirección.", cod, rol, corredora)), status_code=400)
    if not re.fullmatch(r"\d{1,5}-\d{1,5}", rol):
        # Dirección → rol con el buscador de la ficha de terreno. Con un solo resultado se arma la carpeta directo.
        res = ter.buscar(cod, rol)
        if not res.height:
            return HTMLResponse((_form_carpeta(f"Sin resultados para «{rol}» en {nombres[cod]}. Pruebe con el nombre de la calle y el número, o con el rol.", cod, rol, corredora)), status_code=404)
        if res.height > 1:
            filas = "".join(
                f'<tr><td>{html.escape(r["direccion"] or "—")}</td><td>{html.escape(r["rol_id"])}</td><td>{html.escape(pi.DESTINOS.get(r["destino"], r["destino"] or "—"))}</td>'
                f'<td><form class="inline" method="post" action="carpeta"><input type="hidden" name="cod" value="{cod}">'
                f'<input type="hidden" name="rol" value="{html.escape(r["rol_id"].split("-", 1)[1])}"><input type="hidden" name="corredora" value="{html.escape(corredora[:80])}"><button>Armar carpeta</button></form></td></tr>'
                for r in res.iter_rows(named=True))
            aviso = "<p class='nota'>El RUT del vendedor y los certificados no se trasladan a este paso (no se guardan): vuelva a ingresarlos en el formulario con el rol elegido si los necesita.</p>" if (rut.strip() or any(a.filename for a in archivos)) else ""
            return HTMLResponse(_form_carpeta("", cod, rol, corredora, f"<h2>{res.height} propiedad(es) coinciden con «{html.escape(rol)}»{' (se muestran las primeras 30)' if res.height >= ter.MAX_RESULTADOS else ''}</h2>{aviso}"
                                                         f"<table><thead><tr><th>Dirección</th><th>Rol</th><th>Destino</th><th></th></tr></thead><tbody>{filas}</tbody></table>"))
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
        return HTMLResponse((_form_carpeta(f"El rol {rol} no está en los datos de {nombres[cod]}.", cod, rol, corredora)), status_code=404)
    return _informe(estilo.informe(cuerpo, "carpeta", documentos=estilo.enlace_documentos(f"{cod}-{int(m)}-{int(p)}")))


TXT_DOCUMENTOS = ("Para corredores y abogados", "Documentos de la propiedad",
                  "Qué certificados pedir para una propiedad, a quién, con qué datos, cuánto cuestan y cuánto tardan. "
                  "Cuando los tengas, súbelos y los cruzamos con lo que registra el SII.")


def _form_documentos(error: str = "", cod: int | None = None, rol: str = "", extra: str = "") -> str:
    """Apertura: solo comuna y rol o dirección. Va por GET para que la lista quede en un enlace reutilizable (no se guarda nada)."""
    ops = _ordenar_por_grupo([(str(k), n) for k, n in _comunas_terreno()])
    form = estilo.formulario("documentos", "cod", ops, str(cod) if cod else None, "rol", rol, "Ej.: 152-779 o Irarrázaval 366", "Ver qué pedir", metodo="get",
                             grupos=grupos_por_codigo(ops))
    return _apertura(*TXT_DOCUMENTOS, form, error, extra)


def _rol_documentos(cod: int | None, rol: str) -> tuple[str | None, HTMLResponse | None]:
    """Comuna + rol o dirección → rol completo, o la respuesta que corresponde (error o lista de coincidencias)."""
    import re

    nombres = dict(_comunas_terreno())
    rol = rol.strip()[:120]
    if cod not in nombres or not rol:
        return None, HTMLResponse(_form_documentos("Elige la comuna e ingresa un rol o una dirección.", cod, rol), status_code=400)
    if re.fullmatch(r"\d{1,5}-\d{1,5}", rol):
        m, p = rol.split("-")
        return f"{cod}-{int(m)}-{int(p)}", None
    res = ter.buscar(cod, rol)
    if not res.height:
        return None, HTMLResponse(_form_documentos(f"Sin resultados para «{rol}» en {nombres[cod]}. Prueba con el nombre de la calle y el número, o con el rol.", cod, rol), status_code=404)
    if res.height == 1:
        return res["rol_id"][0], None
    filas = "".join(
        f'<tr><td>{html.escape(r["direccion"] or "—")}</td><td>{html.escape(r["rol_id"])}</td><td>{html.escape(pi.DESTINOS.get(r["destino"], r["destino"] or "—"))}</td>'
        f'<td><a class="boton" href="{html.escape(estilo.enlace_documentos(r["rol_id"]))}">Ver qué pedir</a></td></tr>'
        for r in res.iter_rows(named=True))
    return None, HTMLResponse(_form_documentos("", cod, rol, f"<h2>{res.height} propiedad(es) coinciden con «{html.escape(rol)}»{' (se muestran las primeras 30)' if res.height >= ter.MAX_RESULTADOS else ''}</h2>"
                                                        f"<table class='lista'><thead><tr><th>Dirección</th><th>Rol</th><th>Destino</th><th></th></tr></thead><tbody>{filas}</tbody></table>"))


@app.get("/documentos", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def documentos(cod: int | None = None, rol: str = "") -> HTMLResponse:
    if cod is None and not rol:
        return HTMLResponse(_form_documentos())
    rid, resp = _rol_documentos(cod, rol)
    if resp is not None:
        return resp
    nombres = dict(_comunas_terreno())
    ctx = docs.contexto(rid, nombres[cod])
    if ctx is None:
        return HTMLResponse(_form_documentos(f"El rol {rol} no está en los datos de {nombres[cod]}.", cod, rol), status_code=404)
    return _informe(estilo.informe(docs.html_lista(ctx), "documentos"))


@app.post("/documentos", response_class=HTMLResponse, dependencies=[Depends(limitar)])
async def documentos_cruce(request: Request, cod: int = Form(...), rol: str = Form(...), archivos: list[UploadFile] = File(default=[])) -> HTMLResponse:
    """Expediente cruzado. Los documentos se leen en memoria y se descartan al terminar la petición (CLAUDE.md)."""
    rid, resp = _rol_documentos(cod, rol)
    if resp is not None:
        return resp
    subidos = [a for a in archivos if a.filename][: cert.MAX_ARCHIVOS]
    if not subidos:
        return HTMLResponse(_form_documentos("Sube al menos un documento en PDF.", cod, rol), status_code=400)
    limitar_subidas(request)
    datos = [(a.filename, await a.read(cert.MAX_BYTES + 1)) for a in subidos]
    lecturas = cert.leer_archivos(datos)
    del datos
    ctx = docs.contexto(rid, dict(_comunas_terreno())[cod])
    if ctx is None:
        return HTMLResponse(_form_documentos(f"El rol {rol} no está en los datos.", cod, rol), status_code=404)
    cuerpo = docs.html_expediente(ctx, lecturas)
    del lecturas
    return _informe(estilo.informe(cuerpo, estilo.enlace_documentos(rid), "← Volver a la lista de documentos"))


@app.get("/oportunidades", response_class=HTMLResponse, dependencies=[Depends(limitar)])
def oportunidades(cod: int | None = None, tipo: str = "desarrollo", nivel: str = "AB", terreno_min: str = "", terreno_max: str = "", mb: str = "", ensamble: str = "") -> HTMLResponse:
    def entero(x: str) -> int:
        return max(0, min(int(x), 10_000_000)) if x.strip().isdigit() else 0

    lista = opui.comunas()
    nombres = dict(lista)
    ops = "".join(f'<option value="{k}"{" selected" if k == cod else ""}>{html.escape(n)}</option>' for k, n in lista)
    if cod is None or cod not in nombres:
        cuerpo = ("<p class='eyebrow'>Para inversionistas y desarrolladores</p><h1>Oportunidades por comuna</h1>"
                  "<p class='lede'>Casas con probabilidad medible de redesarrollarse o ampliarse en 4 años, y viviendas con indicio de error de avalúo. "
                  "Elige una comuna para ver su mapa y el listado.</p>"
                  f"<form method='get' action='oportunidades' class='filtros'><label>Comuna<select name='cod' required><option value='' disabled selected>Elige la comuna</option>{ops}</select></label><button type='submit'>Ver comuna</button></form>"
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
    cuerpo = f"<p class='volver'><a href='oportunidades'>← Todas las comunas</a>{ver_mapa}</p>" + opui.html_vista(cod, nombres[cod], f, ops)
    return HTMLResponse(PAGINA_ANCHA.format(titulo=f"Oportunidades · {nombres[cod]}", cuerpo=cuerpo))


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")), access_log=False, proxy_headers=True, forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
