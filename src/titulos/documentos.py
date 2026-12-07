"""Documentos de la propiedad: qué pedir, a quién y con qué datos, y el expediente cruzado con lo que sube el cliente.

Decisiones del usuario (06-12-2026, docs/conservadores_y_titulos.md §7):
  - El cliente pide y paga los documentos con su propia cuenta (Conservador, Tesorería, Dirección de Obras).
    Aquí solo se le dice qué pedir, dónde, con qué datos, cuánto cuesta y cuánto tarda. No hay bots ni compras
    a nombre del cliente.
  - No se guarda nada: la lista se calcula a partir del rol (el enlace /documentos?cod=…&rol=… la vuelve a generar)
    y los documentos subidos se procesan en memoria dentro de la petición, se muestran y se descartan (CLAUDE.md).

Reutiliza la ficha de terreno (src.producto.terreno), las reglas de diligencia (src.producto.diligencia), la lista de
trámites de la carpeta (src.producto.carpeta.TRAMITES) y el lector de certificados (src.titulos.certificados).
Los datos de cada trámite (cómo, costo, plazo, datos que pide) están en src/etl/ref/tramites_documentos.csv,
con su estado de verificación y la fecha de consulta.
"""

from __future__ import annotations

import datetime as dt
import html
import re
from functools import lru_cache

import polars as pl

from src.etl.common import REF
from src.producto import carpeta as car
from src.producto import diligencia as dil
from src.producto import terreno as ter
from src.titulos import certificados as cert
from src.titulos import estilo
from src.titulos import preinforme as pi

TEMAS = ("Dominio y títulos", "Gravámenes y prohibiciones", "Deuda de contribuciones", "Construcciones", "Normas urbanísticas")
BASE = ("Dominio y títulos", "Gravámenes y prohibiciones", "Deuda de contribuciones")  # los que toda compraventa necesita
COLOR = {"alta": "#b42318", "media": "#b54708", "info": "#175cd3", "ok": "#067647"}
ESTADO_COLOR = {"alerta": "#b42318", "revisar": "#b54708", "sin alertas": "#067647", "falta el documento": "#475467"}
VIGENCIA_TGR_DIAS = 31  # la Tesorería indica que su certificado de deuda vale un mes (ChileAtiende, ficha 4393)


def _n(x: float) -> str:
    """Entero con punto de miles (formato chileno)."""
    return f"{x:,.0f}".replace(",", ".")


@lru_cache(maxsize=1)
def _tramites() -> pl.DataFrame:
    return pl.read_csv(REF / "tramites_documentos.csv", separator=";")


def ficha_tramite(id_: str, cbr_santiago: bool) -> dict | None:
    """Datos de un trámite: la fila del CBR de Santiago si corresponde, si no la general (cbr vacío)."""
    t = _tramites().filter(pl.col("id") == id_)
    if cbr_santiago and t.filter(pl.col("cbr") == "Santiago").height:
        return t.filter(pl.col("cbr") == "Santiago").row(0, named=True)
    g = t.filter(pl.col("cbr").is_null())
    return g.row(0, named=True) if g.height else None


def contexto(rid: str, comuna: str) -> dict | None:
    """Todo lo que la lista y el cruce necesitan de un rol (lecturas por rol, livianas)."""
    d = ter.ficha(rid)
    if d is None:
        return None
    x = dil.cargar(d)
    alertas = dil.evaluar(x)
    r = d["rol"]
    sup = None
    f = pi.STAGING / "avaluo_componentes_2026_2.parquet"
    if d["serie"] == "No agrícola" and f.exists():
        c = pl.scan_parquet(f).filter(pl.col("rol_id") == rid).select("sup_construida_total").collect()
        sup = float(c["sup_construida_total"][0]) if c.height and c["sup_construida_total"][0] else None
    cbr = car.cbr_de(int(rid.split("-")[0]))
    t = x.get("transf")
    hoy = dt.date.today()
    inscr = sorted(f for f in (t["fecha_inscripcion"].drop_nulls().to_list() if t is not None and t.height else []) if f <= hoy)
    return {"rid": rid, "comuna": comuna, "d": d, "x": x, "alertas": alertas, "rol": r, "sup_construida": sup,
            "cbr": cbr, "cbr_santiago": cbr == "CBR de Santiago", "ultima_inscripcion": inscr[-1] if inscr else None,
            "copropiedad": (r.get("bc1_predio") or 0) > 0}


def pedidos(ctx: dict) -> list[dict]:
    """La lista de documentos a pedir para este rol, con cómo, dónde, costo, plazo y por qué importa aquí."""
    motivos: dict[str, list[str]] = {}
    for a in ctx["alertas"]:
        motivos.setdefault(a.regla, []).append(a.texto)
    out = []
    rm = 13 <= int(ctx["rid"].split("-")[0]) // 1000 <= 16  # códigos SII de la Región Metropolitana
    for id_, org, doc, para, donde, cond in car.tramites(ctx["alertas"], ctx["copropiedad"]):
        f = dict(ficha_tramite(id_, ctx["cbr_santiago"]) or {})
        if not rm:  # regiones (Fase 10): el SERVIU es el regional
            f = {k: (v.replace("SERVIU Metropolitano", "SERVIU de la región") if isinstance(v, str) else v) for k, v in f.items()}
            donde = donde.replace("SERVIU Metropolitano", "SERVIU de la región")
        out.append({"id": id_, "organismo": org, "documento": doc, "para": para,
                    "donde": ctx["cbr"] if "Conservador" in org and "Conservador" in donde else donde,
                    "como": f.get("como") or donde, "url": f.get("url"), "costo": f.get("costo") or "—", "plazo": f.get("plazo") or "—",
                    "datos": f.get("datos") or "Rol y dirección", "estado": f.get("estado") or "por_verificar",
                    "motivo": " ".join(motivos.get(cond, [])) if cond else ""})
    if ctx["sup_construida"] and not any(p["id"] == "recepcion" for p in out):
        f = ficha_tramite("recepcion", False) or {}
        out.append({"id": "recepcion", "organismo": "Municipalidad (Dirección de Obras)", "documento": "Certificado de recepción final",
                    "para": "Que las construcciones estén regularizadas", "donde": "Dirección de Obras de la municipalidad",
                    "como": f.get("como", ""), "url": f.get("url"), "costo": f.get("costo", "—"), "plazo": f.get("plazo", "—"),
                    "datos": f.get("datos", "Rol y dirección"), "estado": f.get("estado", "por_verificar"),
                    "motivo": f"El SII registra {_n(ctx['sup_construida'])} m² construidos: la recepción final confirma cuántos están regularizados."})
    return out


def _celda_como(p: dict) -> str:
    e = html.escape
    url = f'<br><a href="{e(p["url"])}" rel="noopener noreferrer" target="_blank">{e(re.sub(r"^https?://(www\.)?", "", p["url"]).rstrip("/"))}</a>' if p.get("url") else ""
    ver = "" if p["estado"] == "verificado" else ' <span class="nota">(por verificar)</span>'
    return f"{e(p['como'])}{url}{ver}"


def html_lista(ctx: dict) -> str:
    e = html.escape
    rid, r = ctx["rid"], ctx["rol"]
    cod, mz, pr = rid.split("-")
    ps = pedidos(ctx)
    filas = "".join(
        f"<tr><td>☐</td><td><b>{e(p['documento'])}</b><br><span class=nota>{e(p['para'])}{(' · ' + e(p['motivo'])) if p['motivo'] else ''}</span></td>"
        f"<td>{e(p['organismo'])}</td><td>{_celda_como(p)}</td><td>{e(p['datos'])}</td><td>{e(p['costo'])}</td><td>{e(p['plazo'])}</td></tr>"
        for p in ps)
    ui = ctx["ultima_inscripcion"]
    pista = (f"Según el SII, la última inscripción de este rol es del <b>{ui:%d-%m-%Y}</b>: ese es el año que pide el Conservador."
             if ui else "El SII no registra transferencias con fecha de inscripción para este rol: la inscripción puede ser antigua o venir de una herencia.")
    carpeta10 = ""
    if ctx["cbr_santiago"]:
        f = ficha_tramite("carpeta10", True)
        if f:
            carpeta10 = (f"<p class='nota'>Si la compra es con crédito hipotecario, el Conservador de Santiago vende la <b>carpeta de estudio de títulos de 10 años</b> "
                         f"(copia con vigencia, títulos anteriores y gravámenes) en una sola compra: {e(f['costo'])}, {e(f['plazo']).lower()}.</p>")
    consulta = dt.date.fromisoformat(max(_tramites()["fecha_consulta"])).strftime("%d-%m-%Y")
    cbr_txt = ctx["cbr"] + ("" if "(probable)" not in ctx["cbr"] else ": confirma en el sitio del Conservador que atiende esa dirección")
    return f"""{estilo.cabeza("Documentos de la propiedad · rol " + e(rid))}<body>
<span class="eye">Documentos de la propiedad · {dt.date.today():%d-%m-%Y}</span>
<h1>Rol {e(f"{mz}-{pr}")} · {e(ctx['comuna'])}</h1>
<p>{e(r.get('direccion') or '—')} · {e(pi.DESTINOS.get(r.get('destino'), r.get('destino') or '—'))}</p>
<p class="caja">Qué pedir, a quién y con qué datos. Tú pides y pagas cada documento con tu propia cuenta; cuando los tengas, súbelos al final de esta página
y armamos el expediente cruzado con lo que registra el SII. Guarda el enlace de esta página para volver: no guardamos nada.</p>
<h2>1. Qué pedir</h2>
<table class="lista"><thead><tr><th></th><th>Documento</th><th>Organismo</th><th>Cómo pedirlo</th><th>Datos que piden</th><th>Costo</th><th>Plazo</th></tr></thead><tbody>{filas}</tbody></table>
{carpeta10}
<h2>2. Datos para el Conservador</h2>
<dl><dt>Conservador</dt><dd>{e(cbr_txt)}</dd>
<dt>Rol SII</dt><dd>{e(rid)}</dd>
<dt>Dirección en el catastro</dt><dd>{e(r.get('direccion') or '—')}</dd>
<dt>Última inscripción</dt><dd>{pista}</dd></dl>
<p class="caja">El Conservador pide la <b>foja, el número y el año</b> de la inscripción. Están en el título del dueño actual (la escritura con el timbre
de inscripción del Conservador) o en un certificado anterior: pídeselos al vendedor. Si no los tiene, el Conservador de Santiago permite buscarlos
en su índice de propiedad por apellido del dueño, comuna y año.</p>
<p class="nota">El certificado de deuda de la Tesorería vale un mes. Para los certificados municipales, revisa si la Municipalidad de {e(ctx['comuna'])}
usa DOM en Línea (se entra con ClaveÚnica); si no, se piden en su Dirección de Obras.</p>
<h2 class="no-print">3. Ya tengo los documentos</h2>
<form class="tarjeta no-print" method="post" action="documentos" enctype="multipart/form-data">
<input type="hidden" name="cod" value="{e(cod)}"><input type="hidden" name="rol" value="{e(f'{mz}-{pr}')}">
<label for="archivos">Documentos en PDF (hasta {cert.MAX_ARCHIVOS})</label>
<input id="archivos" type="file" name="archivos" accept="application/pdf,.pdf" multiple required>
<p class="ayuda">Copia de dominio vigente, certificado de gravámenes, certificado de deuda de la Tesorería, recepción final o informaciones previas.
Se leen en memoria para esta consulta y se descartan: no se guardan ni se registran.</p>
<button type="submit">Armar expediente cruzado</button></form>
<p class="pie">Costos y plazos de las fichas oficiales de ChileAtiende y de los sitios de cada organismo, consultados el {consulta}; los marcados «por verificar»
dependen del Conservador o del municipio. Esta lista no reemplaza el estudio de títulos de un abogado.</p>
</body></html>"""


def _temas_de(L: cert.Lectura) -> list[str]:
    t = L.tipo
    if t == "deuda de contribuciones":
        return ["Deuda de contribuciones"]
    if t == "recepción final":
        return ["Construcciones"]
    if t in ("informaciones previas", "certificado de número"):
        return ["Normas urbanísticas"]
    if "estudio de títulos" in t:
        return ["Dominio y títulos", "Gravámenes y prohibiciones"]
    temas = []
    if "hipotecas" in t:
        temas.append("Gravámenes y prohibiciones")
    if "dominio" in t or (t == "desconocido" and L.inscripciones):
        temas.append("Dominio y títulos")
    return temas


def cruzar(lecturas: list[cert.Lectura], ctx: dict, hoy: dt.date | None = None) -> list[tuple[str, str, str]]:
    """Alertas (tema, nivel, texto) del cruce entre los documentos subidos y lo que registra el SII para el rol."""
    hoy = hoy or dt.date.today()
    al: list[tuple[str, str, str]] = []
    t = ctx["x"].get("transf")
    t = t if t is not None else pl.DataFrame({"fecha_inscripcion": [], "monto_uf_norm": []})
    for nivel, texto in cert.cruzar(lecturas, ctx["rid"], t):  # roles, años de inscripción, montos, cargas, PDF sin texto
        tema = "Gravámenes y prohibiciones" if "cargas" in texto else "Dominio y títulos"
        al.append((tema, nivel, texto))
    for L in lecturas:
        if L.tipo == "deuda de contribuciones":
            if L.deuda_clp:
                al.append(("Deuda de contribuciones", "alta", f"La Tesorería informa una deuda de contribuciones de ${_n(L.deuda_clp)}. Exige que se pague antes de firmar o que se descuente del precio."))
            elif L.sin_deuda:
                al.append(("Deuda de contribuciones", "ok", "La Tesorería no registra deuda de contribuciones para el rol."))
            else:
                al.append(("Deuda de contribuciones", "media", "No se pudo leer el monto de la deuda en el certificado de la Tesorería: revísalo a mano."))
            if L.fecha_emision and (hoy - L.fecha_emision).days > VIGENCIA_TGR_DIAS:
                al.append(("Deuda de contribuciones", "media", f"El certificado de deuda es del {L.fecha_emision:%d-%m-%Y}: vale un mes, pide uno nuevo antes de firmar."))
        elif L.tipo == "recepción final":
            sup, m2 = ctx["sup_construida"], L.m2_recibidos
            if not m2:
                al.append(("Construcciones", "media", "No se pudo leer la superficie recibida en la recepción final: revísala a mano."))
            elif sup is None:
                al.append(("Construcciones", "info", f"La recepción final declara {_n(m2)} m²; el SII no tiene la superficie construida de este rol para compararla."))
            elif sup - m2 > max(10, 0.1 * m2):
                al.append(("Construcciones", "media", f"El SII registra {_n(sup)} m² construidos y la recepción final {_n(m2)} m²: hay unos {_n(sup - m2)} m² sin recepción municipal "
                           "(ampliación no regularizada). Pide el permiso y la recepción de la ampliación, o considera el costo de regularizarla."))
            elif m2 - sup > max(10, 0.1 * sup):
                al.append(("Construcciones", "info", f"La recepción final declara {_n(m2)} m² y el SII registra {_n(sup)} m²: pueden ser terrazas o áreas comunes, o una superficie "
                           "desactualizada en el catastro."))
            else:
                al.append(("Construcciones", "ok", f"La superficie recibida ({_n(m2)} m²) coincide con la del SII ({_n(sup)} m²)."))
        elif L.tipo == "informaciones previas":
            if L.utilidad_publica:
                al.append(("Normas urbanísticas", "alta", "El Certificado de Informaciones Previas indica afectación a utilidad pública (ensanche o apertura de calle, área verde): "
                           "parte del terreno podría expropiarse."))
            elif L.utilidad_publica is False:
                al.append(("Normas urbanísticas", "ok", "El Certificado de Informaciones Previas no indica afectación a utilidad pública."))
            if ctx["rol"].get("destino") == "H" and L.usos and not re.search(r"residen|vivienda|habitac", L.usos, re.I):
                al.append(("Normas urbanísticas", "media", "Entre los usos permitidos que se leyeron no aparece la vivienda: confirma con la Dirección de Obras si está permitida."))
            if L.zona:
                al.append(("Normas urbanísticas", "info", f"Zona {L.zona} del plan regulador: con ella se revisan altura, densidad y constructibilidad."))
    return list(dict.fromkeys(al))


def semaforo(lecturas: list[cert.Lectura], alertas: list[tuple[str, str, str]]) -> list[tuple[str, str]]:
    cubiertos = {tm for L in lecturas if L.con_texto for tm in _temas_de(L)}
    out = []
    for tema in TEMAS:
        niveles = {n for tm, n, _ in alertas if tm == tema}
        if tema not in cubiertos:
            if tema in BASE or niveles:
                out.append((tema, "falta el documento"))
            continue
        out.append((tema, "alerta" if "alta" in niveles else "revisar" if "media" in niveles else "sin alertas"))
    return out


def html_expediente(ctx: dict, lecturas: list[cert.Lectura]) -> str:
    e = html.escape
    rid, r = ctx["rid"], ctx["rol"]
    cod, mz, pr = rid.split("-")
    al = cruzar(lecturas, ctx)
    sem = "".join(f"<tr><td>{e(t)}</td><td><span class='niv' style='background:{ESTADO_COLOR[s]}'>{e(s)}</span></td></tr>" for t, s in semaforo(lecturas, al))
    orden = {"alta": 0, "media": 1, "info": 2, "ok": 3}
    etiqueta = {"alta": "atención", "media": "revisar", "info": "info", "ok": "ok"}
    li = "".join(f"<li><span class='niv' style='background:{COLOR[n]}'>{etiqueta[n]}</span> <b>{e(t)}:</b> {e(x)}</li>" for t, n, x in sorted(al, key=lambda a: orden[a[1]])) \
        or "<li>Sin observaciones del cruce.</li>"
    faltan = [t for t, s in semaforo(lecturas, al) if s == "falta el documento"]
    volver = f"documentos?cod={e(cod)}&amp;rol={e(f'{mz}-{pr}')}"
    return f"""{estilo.cabeza("Expediente cruzado · rol " + e(rid))}<body>
<span class="eye">Expediente cruzado · {dt.date.today():%d-%m-%Y} · documentos procesados en memoria, no se guardan</span>
<h1>Rol {e(f"{mz}-{pr}")} · {e(ctx['comuna'])}</h1>
<p>{e(r.get('direccion') or '—')} · {e(pi.DESTINOS.get(r.get('destino'), r.get('destino') or '—'))}</p>
<div class="cols"><div><h2>Resumen</h2><table><tbody>{sem}</tbody></table></div>
<div><h2>Lo que registra el SII</h2><dl><dt>Avalúo fiscal</dt><dd>{pi.clp(r.get('avaluo_total'))}</dd>
<dt>Contribución semestral</dt><dd>{pi.clp(r.get('contrib_semestral'))}</dd>
<dt>Superficie construida</dt><dd>{f"{_n(ctx['sup_construida'])} m²" if ctx['sup_construida'] else '—'}</dd>
<dt>Última inscripción (F2890)</dt><dd>{f"{ctx['ultima_inscripcion']:%d-%m-%Y}" if ctx['ultima_inscripcion'] else '—'}</dd>
<dt>Conservador</dt><dd>{e(ctx['cbr'])}</dd></dl></div></div>
<h2>Cruce con los documentos</h2><ul class="al">{li}</ul>
{f"<p class='caja'>Faltan documentos para: {e(', '.join(faltan))}. <a href='{volver}'>Ver qué pedir y dónde</a>.</p>" if faltan else ""}
{cert.seccion_html(lecturas, None, "Lo que se leyó en cada documento")}
<p class="pie">Lectura automática del texto de los PDF y cruce con el catastro del SII 2026-2S y el Formulario 2890. Los nombres y RUT que aparezcan
se muestran solo en esta pantalla y no se guardan. No reemplaza el estudio de títulos de un abogado ni la revisión de la Dirección de Obras.</p>
</body></html>"""
