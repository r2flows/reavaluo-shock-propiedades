"""Sistema de diseño común del servicio, derivado del atlas del avalúo (web/mapa.html).

Tinta azul catastral sobre papel claro, títulos en Archivo, texto en IBM Plex Sans y cifras en IBM Plex Mono, con modo
oscuro automático. Lo usan todas las páginas del servicio (portada, formularios, listados) y los informes por rol
(pre-informe, revisión de avalúo y carpeta), para que el sitio se vea como una sola aplicación con el atlas.

Sin JavaScript: la política de seguridad del servicio no lo permite fuera del atlas. Las fuentes vienen de Google Fonts
(la CSP del servicio las autoriza); si no cargan, se usan las del sistema.
"""

from __future__ import annotations

import html
import os
import re

from src.etl.common import NOMBRE_ZONA, ZONAS, URL_ATLAS

FUENTES = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
           '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@500;650;750&family=IBM+Plex+Sans:wght@400;500;600'
           '&family=IBM+Plex+Mono:wght@400;500&display=swap">')

CSS = """
:root{--bg:#f6f7f5;--surface:#fcfcfb;--ink:#15202b;--ink-2:#4b5560;--ink-3:#7a838c;--rule:#dfe3e2;--accent:#1d4e89;--accent-soft:#e3ecf7;
--on-accent:#fff;--alto:#b42318;--alto-soft:#fdecea;--ok:#067647;--ver:#175cd3;
--font-display:"Archivo","Helvetica Neue",Arial,sans-serif;--font-body:"IBM Plex Sans","Segoe UI",system-ui,sans-serif;
--font-mono:"IBM Plex Mono",ui-monospace,"SFMono-Regular",Menlo,monospace;--radius:6px}
@media (prefers-color-scheme:dark){:root{--bg:#121416;--surface:#1a1c1e;--ink:#eef0f1;--ink-2:#b9c0c6;--ink-3:#8c949b;--rule:#2d3236;
--accent:#7fb0ea;--accent-soft:#1e2b3b;--on-accent:#0b1520;--alto:#f97066;--alto-soft:#3a1d1b;--ok:#47cd89;--ver:#84adff;color-scheme:dark}}
/* Alias de los nombres anteriores, usados en estilos en línea y SVG */
:root{--ink2:var(--ink-2);--soft:var(--surface);--acc:var(--accent)}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 var(--font-body);overflow-wrap:break-word}
a{color:var(--accent);text-underline-offset:2px}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
/* Barra superior */
.barra{background:var(--surface);border-bottom:1px solid var(--rule)}
.barra .in{max-width:1240px;margin:0 auto;padding:10px 16px;display:flex;flex-wrap:wrap;align-items:center;gap:6px 22px}
.marca{font-family:var(--font-display);font-weight:750;font-size:1.02rem;color:var(--ink);text-decoration:none;letter-spacing:-.01em;margin-right:auto}
.marca span{color:var(--accent)}
.barra nav{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:.88rem}
.barra nav a{color:var(--ink-2);text-decoration:none;padding:2px 0;border-bottom:2px solid transparent}
.barra nav a:hover{color:var(--accent);border-bottom-color:var(--accent)}
.barra details.menu{position:relative}
.barra details.menu summary{cursor:pointer;color:var(--ink-2);padding:2px 0;list-style:none}
.barra details.menu summary::-webkit-details-marker{display:none}
.barra details.menu summary::after{content:" ▾";font-size:.75em}
.barra details.menu summary:hover,.barra details.menu[open] summary{color:var(--accent)}
.barra details.menu div{position:absolute;top:calc(100% + 6px);left:-10px;z-index:20;min-width:170px;background:var(--surface);border:1px solid var(--rule);border-radius:var(--radius);padding:6px 0;box-shadow:0 6px 18px rgba(0,0,0,.12)}
.barra details.menu div a{display:block;padding:6px 14px;border:0}
.barra details.menu div a:hover{background:var(--accent-soft)}
/* Contenido */
main{max-width:780px;margin:0 auto;padding:28px 16px 56px}
main.ancho{max-width:1240px}
main.informe{max-width:920px}
body>:not(.barra):not(main){max-width:920px;margin-left:auto;margin-right:auto;padding-left:16px;padding-right:16px}
h1,h2,h3{font-family:var(--font-display);letter-spacing:-.01em;text-wrap:balance;line-height:1.25}
h1{font-size:clamp(1.55rem,3.2vw,2.05rem);font-weight:750;margin:.15em 0 .35em}
h2{font-size:1.15rem;font-weight:650;margin:1.9em 0 .6em;padding-bottom:6px;border-bottom:1px solid var(--rule)}
h3{font-size:.98rem;font-weight:650;margin:1.3em 0 .4em}
p{margin:.55em 0}
span.eye{display:block}
.eye,.eyebrow{font-size:.72rem;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3);font-weight:600}
.lede{color:var(--ink-2);font-size:1.04rem;max-width:65ch}
.volver{font-size:.9rem;margin:0 0 14px}
.caja{background:var(--accent-soft);border-left:3px solid var(--accent);border-radius:0 var(--radius) var(--radius) 0;padding:10px 14px;color:var(--ink-2);font-size:.92rem}
.caja.fuerte{background:var(--alto-soft);border-left-color:var(--alto);color:var(--ink)}
.nota,.pie{font-size:.84rem;color:var(--ink-2)}
.pie{margin-top:2.5em;padding-top:12px;border-top:1px solid var(--rule)}
.contacto{margin:2em 0 0;padding:14px 16px;border:1px solid var(--rule);border-radius:var(--radius);background:var(--surface);display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center}
.contacto strong{font-family:Archivo,system-ui,sans-serif;font-size:1rem;margin-right:auto}
.contacto a{font-weight:600}
.sitio{max-width:760px;margin:2.5em auto 1.5em;padding:0 20px;font-size:.8rem;color:var(--ink-2)}
.err{color:var(--alto);font-weight:600;background:var(--alto-soft);border-radius:var(--radius);padding:8px 12px}
small{color:var(--ink-3);font-weight:400}
/* Formularios */
form.tarjeta{background:var(--surface);border:1px solid var(--rule);border-radius:var(--radius);padding:20px 20px 22px;margin:18px 0;display:grid;gap:6px}
label{display:block;font-weight:600;font-size:.92rem;margin:10px 0 2px}
form.tarjeta label:first-child{margin-top:0}
.ayuda{font-size:.82rem;color:var(--ink-3);margin:2px 0 4px}
input,select{font:inherit;width:100%;padding:11px 12px;border:1px solid var(--rule);border-radius:var(--radius);background:var(--bg);color:var(--ink)}
input:focus,select:focus{border-color:var(--accent);outline:2px solid var(--accent-soft);outline-offset:0}
button,.boton{font:inherit;font-weight:600;font-size:.95rem;padding:11px 22px;border:0;border-radius:var(--radius);background:var(--accent);color:var(--on-accent);cursor:pointer;text-decoration:none;display:inline-block}
button:hover,.boton:hover{filter:brightness(1.1)}
form.tarjeta button{justify-self:start;margin-top:12px}
form.inline{display:inline;margin:0}
form.inline button{padding:6px 12px;font-size:.84rem;margin:2px 4px 2px 0;background:var(--surface);color:var(--accent);border:1px solid var(--rule)}
form.inline button:hover{border-color:var(--accent);filter:none}
/* Tablas y datos */
table{border-collapse:collapse;width:100%;font-size:.88rem;margin:.6em 0}
th{font-size:.72rem;letter-spacing:.05em;text-transform:uppercase;color:var(--ink-3);font-weight:600}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--rule);vertical-align:top}
td.n,th.n{text-align:right;font-family:var(--font-mono);font-variant-numeric:tabular-nums}
tr.viejo td{color:var(--ink-3)}
dl{display:grid;grid-template-columns:max-content 1fr;gap:5px 18px;font-size:.92rem}
dt{color:var(--ink-2)} dd{margin:0}
.niv{display:inline-block;color:#fff;font-size:.68rem;font-weight:600;letter-spacing:.04em;text-transform:uppercase;padding:2px 7px;border-radius:4px;margin-right:4px;white-space:nowrap;background:var(--ink-3)}
.niv.fuerte{background:var(--alto)} .niv.verificar{background:var(--ver)}
ul.al{padding-left:1.2em} ul.al li,ol li{margin:.45em 0}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:24px}
.no-print{margin:0 0 1em}
/* Portada */
.herr{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin:14px 0}
.herr a{display:grid;grid-template-columns:42px 1fr;gap:4px 12px;align-items:start;padding:14px 16px;background:var(--surface);border:1px solid var(--rule);border-radius:var(--radius);color:var(--ink);text-decoration:none}
.herr a:hover{border-color:var(--accent)}
.herr strong{font-family:var(--font-display);font-weight:650;font-size:1rem;display:block}
.herr .quien{font-size:.7rem;letter-spacing:.07em;text-transform:uppercase;color:var(--accent);font-weight:600}
.herr span.d{color:var(--ink-2);font-size:.88rem;grid-column:2}
.herr .ic{grid-row:span 3}
.herr a.destacada{grid-column:1/-1;background:var(--accent-soft);border-color:transparent}
.ic{width:42px;height:42px;padding:8px;border-radius:8px;background:var(--accent-soft);color:var(--accent)}
.herr a.destacada .ic{background:var(--surface)}
.zonas-inicio{background:var(--accent-soft);border-radius:var(--radius);padding:16px;margin:14px 0}
.zonas-inicio .cab{display:grid;grid-template-columns:42px 1fr;gap:4px 12px;align-items:start}
.zonas-inicio .cab .ic{grid-row:span 3;background:var(--surface)}
.zonas-inicio strong{font-family:var(--font-display);font-weight:650;font-size:1rem;display:block}
.zonas-inicio .quien{font-size:.7rem;letter-spacing:.07em;text-transform:uppercase;color:var(--accent);font-weight:600}
.zonas-inicio span.d{color:var(--ink-2);font-size:.88rem}
.zonas-inicio .zs{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin-top:12px}
@media (max-width:640px){.zonas-inicio .zs{grid-template-columns:repeat(2,minmax(0,1fr))}}
.zonas-inicio .zs a{display:block;background:var(--surface);border:1px solid var(--rule);border-radius:var(--radius);padding:10px 12px;color:var(--ink);text-decoration:none}
.zonas-inicio .zs a:hover{border-color:var(--accent)}
.zonas-inicio .zs b{display:block;font-family:var(--font-display);font-weight:650}
.zonas-inicio .zs span{font-size:.8rem;color:var(--ink-2)}
/* Oportunidades (vista ancha) */
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:16px 0}
.kpis div{background:var(--surface);border:1px solid var(--rule);border-radius:var(--radius);padding:10px 12px}
.kpis b{display:block;font-family:var(--font-mono);font-size:1.4rem;font-variant-numeric:tabular-nums}
.kpis span{font-size:.8rem;color:var(--ink-2)}
.filtros{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:end;background:var(--surface);border:1px solid var(--rule);border-radius:var(--radius);padding:12px 14px;margin:0 0 16px}
.filtros label{margin:0;font-size:.72rem;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3);display:flex;flex-direction:column;gap:4px}
.filtros select,.filtros input{width:auto;min-width:130px;padding:7px 9px;font-size:.88rem;text-transform:none;letter-spacing:0;color:var(--ink)}
.filtros button{padding:8px 16px}
.filtros .chk{flex-direction:row;align-items:center;text-transform:none;letter-spacing:0;font-size:.88rem;color:var(--ink-2)}
.filtros .chk input{min-width:0;width:auto}
.vista{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:20px;align-items:start}
.mapa{width:100%;height:auto;background:var(--surface);border:1px solid var(--rule);border-radius:var(--radius)}
@media (max-width:1000px){.vista{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(2,1fr)}}
@media (max-width:700px){.cols{grid-template-columns:1fr}}
@media (max-width:640px){table.lista,table.lista tbody{display:block;width:100%}.filtros select,.filtros input,.filtros label{max-width:100%}
table.lista thead{display:none}table.lista tr{display:block;border:1px solid var(--rule);border-radius:var(--radius);margin:0 0 10px;padding:6px;background:var(--surface)}
table.lista td{display:block;border:0;padding:3px 6px}table.lista td.n{text-align:left}
table.lista td[data-l]:not([data-l=''])::before{content:attr(data-l) " · ";color:var(--ink-3);font-size:.75rem}
dl{grid-template-columns:1fr}dt{margin-top:6px}}
@media print{.barra,.no-print,.volver,.contacto,.sitio{display:none}body{background:#fff;font-size:11pt}main,body>*{max-width:none;padding:0}
:root{--ink:#000;--ink-2:#444;--ink-3:#666;--rule:#ccc;--bg:#fff;--surface:#fff}h2{break-after:avoid}tr{break-inside:avoid}
.niv,.caja{-webkit-print-color-adjust:exact;print-color-adjust:exact}a[href]:after{content:""}}
"""

def zonas_atlas() -> list[tuple[str, str, int]]:
    """(href, nombre, nº de comunas) de cada zona del atlas; el Gran Santiago en /mapa/, las regiones en /mapa/{zona}/."""
    import csv
    from src.etl.common import REF
    with open(REF / "comunas_cut.csv", encoding="utf8") as f:
        cut = {int(r["cod_comuna"]): r["cut"] for r in csv.DictReader(f, delimiter=";")}
    return [(URL_ATLAS if z == "gran_santiago" else f"{URL_ATLAS}{z}/", NOMBRE_ZONA[z], len({cut[c] for c in cs if c in cut}))
            for z, cs in ZONAS.items()]


ZONAS_ATLAS = zonas_atlas()

NAV = (("__ATLAS__", "Mapa"), ("reclamo", "Avalúo 2027"), ("carpeta", "Carpeta"), ("documentos", "Documentos"), ("terreno", "Terreno"),
       ("oportunidades", "Oportunidades"), ("titulos", "Títulos"))


def barra() -> str:
    menu = "".join(f'<a href="{h}">{n}</a>' for h, n, _ in ZONAS_ATLAS)
    enlaces = "".join(f'<details class="menu"><summary>{t}</summary><div>{menu}</div></details>' if h == "__ATLAS__" else f'<a href="{h}">{t}</a>'
                      for h, t in NAV)
    return (f'<header class="barra"><div class="in"><a class="marca" href="/" aria-label="Avalia, avalúo y propiedades de Santiago y la zona centro-sur">Avalia <span>Santiago y centro-sur</span></a>'
            f'<nav aria-label="Herramientas">{enlaces}</nav></div></header>')


MARCA = "Avalia"
DESCRIPCION = ("Avalúos, contribuciones 2027, compraventas reales y catastro de las propiedades del Gran Santiago, O'Higgins, Maule, Ñuble y Biobío, "
               "para dueños, corredores y abogados. Busca por rol o dirección.")


def cabeza(titulo: str, indexar: bool = False, sufijo: bool = True) -> str:
    """<head> completo con fuentes y la hoja común. `titulo` ya debe venir escapado.

    Solo las páginas generales (portada, aperturas, privacidad) se dejan indexar: los informes por rol llevan noindex."""
    robots = f'<meta name="description" content="{html.escape(DESCRIPCION)}">' if indexar else '<meta name="robots" content="noindex">'
    marca = f"{titulo} · {MARCA}" if sufijo else titulo
    return (f'<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{marca}</title>{robots}{FUENTES}<style>{CSS}</style></head>')


def plantilla(ancho: bool = False, indexar: bool = False, sufijo: bool = True) -> str:
    """Plantilla para str.format con {titulo} y {cuerpo}: las llaves del CSS van duplicadas."""
    doc = cabeza("\x00T", indexar, sufijo) + f'<body>{barra()}<main{" class=\"ancho\"" if ancho else ""}>\x00C</main>{pie_sitio()}</body></html>'
    return doc.replace("{", "{{").replace("}", "}}").replace("\x00T", "{titulo}").replace("\x00C", "{cuerpo}")


def enlace_documentos(rid: str) -> str:
    """Enlace a la lista de documentos a pedir de un rol completo (comuna SII-manzana-predio)."""
    cod, mz, pr = rid.split("-")
    return f"documentos?cod={int(cod)}&rol={int(mz)}-{int(pr)}"


def contacto(herramienta: str) -> str:
    """Bloque «¿Te ayudamos?» con WhatsApp y correo del equipo. Los datos vienen del entorno (CONTACTO_WHATSAPP,
    CONTACTO_EMAIL), nunca del repo; sin ellos no se muestra. Los enlaces pasan por /contacto, que cuenta el clic
    (sin datos personales) y redirige; no llevan el rol ni nada de la consulta."""
    h = re.sub(r"[^a-z]", "", herramienta.lower())[:20] or "portada"
    enlaces = []
    if re.sub(r"\D", "", os.environ.get("CONTACTO_WHATSAPP", "")):
        enlaces.append(f'<a href="/contacto?canal=whatsapp&amp;h={h}" rel="nofollow">WhatsApp</a>')
    if "@" in os.environ.get("CONTACTO_EMAIL", ""):
        enlaces.append(f'<a href="/contacto?canal=correo&amp;h={h}" rel="nofollow">Correo</a>')
    if not enlaces:
        return ""
    titulo = "¿Dudas o quieres una demo para tu equipo?" if h == "portada" else "¿Te ayudamos con esta propiedad?"
    return f'<aside class="contacto no-print"><strong>{titulo}</strong>{"".join(enlaces)}<span class="nota">Beta gratuita: te respondemos personalmente.</span></aside>'


def pie_sitio() -> str:
    return f'<footer class="sitio">{MARCA} · datos públicos del SII · <a href="/privacidad">Privacidad</a></footer>'


def informe(cuerpo_html: str, volver: str, texto_volver: str = "← Otra propiedad", documentos: str | None = None) -> str:
    """Pone la barra, el enlace de vuelta y el contenedor <main> en un informe completo (pre-informe, revisión de avalúo, carpeta).

    documentos: enlace a la lista de documentos a pedir del mismo rol (ver enlace_documentos)."""
    if "<body>" not in cuerpo_html or "</body>" not in cuerpo_html:
        return cuerpo_html  # documento sin cuerpo estándar: se entrega tal cual
    i, j = cuerpo_html.index("<body>") + len("<body>"), cuerpo_html.rindex("</body>")
    doc = f' · <a href="{html.escape(documentos)}">Conseguir los documentos de esta propiedad →</a>' if documentos else ""
    return (cuerpo_html[:i] + barra() + f'<main class="informe"><p class="volver no-print"><a href="{html.escape(volver)}">{texto_volver}</a>{doc}</p>'
            + cuerpo_html[i:j] + contacto(volver.split("?")[0]) + "</main>" + pie_sitio() + cuerpo_html[j:])


def _opciones(opciones: list[tuple[str, str]], seleccion: str | None, grupos: dict[str, str] | None) -> str:
    """<option> de las comunas; con `grupos` (valor → región) van en <optgroup>, en el orden en que aparece cada región."""
    def op(v: str, t: str) -> str:
        return f'<option value="{html.escape(v)}"{" selected" if v == seleccion else ""}>{html.escape(t)}</option>'

    if not grupos:
        return "".join(op(v, t) for v, t in opciones)
    por: dict[str, list[str]] = {}
    for v, t in opciones:
        por.setdefault(grupos.get(v, "Otras comunas"), []).append(op(v, t))
    return "".join(f'<optgroup label="{html.escape(g)}">{"".join(xs)}</optgroup>' for g, xs in por.items())


def formulario(accion: str, campo_comuna: str, opciones: list[tuple[str, str]], seleccion: str | None, campo_rol: str, valor: str,
               ejemplo: str, boton: str, metodo: str = "post", grupos: dict[str, str] | None = None) -> str:
    """Formulario de apertura: solo comuna y rol o dirección, ambos obligatorios. metodo="get" deja un enlace reutilizable.

    grupos: valor de la opción → nombre de la región (Fase 10), para agrupar las comunas en el selector."""
    ops = (f'<option value="" disabled{" selected" if not seleccion else ""}>Elige la comuna</option>'
           + _opciones(opciones, seleccion, grupos))
    return (f'<form class="tarjeta" method="{metodo}" action="{accion}">'
            f'<label for="comuna">Comuna</label><select id="comuna" name="{campo_comuna}" required>{ops}</select>'
            f'<label for="rol">Rol o dirección</label>'
            f'<input id="rol" name="{campo_rol}" required maxlength="120" value="{html.escape(valor)}" autocomplete="off" placeholder="{html.escape(ejemplo)}">'
            f'<p class="ayuda">El rol es manzana-predio, como aparece en la boleta de contribuciones (por ejemplo 152-779). También puedes escribir la calle y el número.</p>'
            f'<button type="submit">{boton}</button></form>')


def _ic(path: str) -> str:
    return (f'<svg class="ic" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round">{path}</svg>')


ICONOS = {
    "mapa": _ic('<path d="M9 4 3 6.5v13.5l6-2.5 6 2.5 6-2.5V4l-6 2.5z"/><path d="M9 4v13.5M15 6.5V20"/>'),
    "casa": _ic('<path d="M4 11.5 12 5l8 6.5"/><path d="M6 10v9.5h12V10"/><path d="M10 19.5v-5h4v5"/>'),
    "carpeta": _ic('<path d="M4 7.5a1.5 1.5 0 0 1 1.5-1.5H10l2 2h6.5A1.5 1.5 0 0 1 20 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5z"/><path d="M8 13h8"/>'),
    "terreno": _ic('<path d="M3 18.5h18"/><path d="m4 18.5 5-8 3.5 5 2.5-3.5 5 6.5"/><circle cx="16.5" cy="6.5" r="2"/>'),
    "grafico": _ic('<path d="M4 20h16"/><path d="M7 16v-4M12 16V7M17 16v-6"/>'),
    "documentos": _ic('<path d="M7 3.5h7l4 4V20.5H7z"/><path d="M14 3.5v4h4"/><path d="m9.5 14 2 2 3.5-4"/>'),
    "titulos": _ic('<path d="M7 3.5h7l4 4V20.5H7z"/><path d="M14 3.5v4h4"/><path d="M9.5 12h6M9.5 15.5h6"/>'),
}
