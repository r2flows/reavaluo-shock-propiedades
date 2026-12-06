"""Vista de oportunidades por comuna (etapa 3): cifras, mapa de microbarrios, filtros y listado limitado.

Sin JavaScript (la política de seguridad del servicio no lo permite): el mapa es un SVG armado en el servidor con
<title> por microbarrio y los filtros son un formulario. Diseño:
  1. Encabezado con 4 cifras de la comuna (A, B, terreno A+B, ahorro).
  2. Mapa de microbarrios coloreado por oportunidades A+B por cada 1.000 casas (quintiles dentro de la comuna).
  3. Filtros: tipo, nivel, terreno mínimo, microbarrio y "solo manzanas con 2+ lotes A/B".
  4. Listado limitado (MAX_FILAS por consulta, ordenado por probabilidad o ahorro), con razones y enlaces a la ficha
     de terreno y la carpeta. En pantallas chicas la tabla se ve como tarjetas.
Privacidad (docs/oportunidades.md §5, decisión del 29-11-2026): el listado por rol está limitado por consulta y por IP
mientras no haya cuentas; no hay datos de dueños.
"""

from __future__ import annotations

import html
import json
import math
from dataclasses import dataclass

import polars as pl

from src.etl.common import URL_ATLAS, nombre_comuna
from src.titulos import preinforme as pi

MAX_FILAS = 30
NIVEL_COLOR = {"A": "#067647", "B": "#175cd3", "C": "#667085"}
TASA_NIVEL = {"A": "≈ 7%", "B": "≈ 5%", "C": "≈ 3%"}  # tasa observada fuera de muestra en 4 años (docs/oportunidades.md §6)
RAMPA = ["#e0f2fe", "#93c5fd", "#3b82f6", "#1d4ed8", "#1e3a8a"]


@dataclass
class Filtros:
    tipo: str = "desarrollo"  # desarrollo | redesarrollo | ampliación | ahorro
    nivel: str = "AB"  # A | AB | ABC
    terreno_min: int = 0
    terreno_max: int = 0  # 0 = sin tope; sirve para enfocarse en casas típicas y no en parcelas grandes
    microbarrio: str = ""
    solo_ensamble: bool = False


def _rutas() -> dict:
    geo = pi.STAGING / "microbarrios.geojson"  # en el servicio viene empaquetada; en local está en web/data
    return {"op": pi.MARTS / "oportunidades_2026_2.parquet", "micro": pi.MARTS / "oportunidades_microbarrio.parquet",
            "geo": geo if geo.exists() else pi.ROOT / "web" / "data" / "microbarrios.geojson", "nombres": pi.STAGING / "microbarrio_nombres.parquet"}


def resumen_comunas() -> str:
    """Tabla de comunas ordenada por oportunidades A+B por cada 1.000 casas, con enlace a cada comuna (nivel 1)."""
    c = pl.read_parquet(pi.MARTS / "oportunidades_comuna.parquet")
    n = pl.read_csv(pi.REF / "comunas.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32})
    c = c.join(n, on="cod_comuna").sort("ab_por_mil_casas", descending=True)
    filas = "".join(
        f"<tr><td><a href='oportunidades?cod={r['cod_comuna']}'>{html.escape(nombre_comuna(r['cod_comuna'], r['nombre_sii']))}</a></td><td class=n>{r['ab_por_mil_casas']:.0f}</td>"
        f"<td class=n>{r['nivel_A']:,}</td><td class=n>{r['nivel_B']:,}</td><td class=n>{r['terreno_ab_m2'] / 10_000:,.0f} ha</td><td class=n>{r['ahorro']:,}</td></tr>".replace(",", ".")
        for r in c.iter_rows(named=True))
    return ("<h2>Comunas</h2><table class='lista'><thead><tr><th>Comuna</th><th class=n>A y B por cada 1.000 casas</th><th class=n>Nivel A</th><th class=n>Nivel B</th>"
            f"<th class=n>Terreno A y B</th><th class=n>Indicio de error de avalúo</th></tr></thead><tbody>{filas}</tbody></table>")


def enlace_mapa(cod: int) -> str | None:
    """Enlace al atlas con la comuna enfocada en la capa de oportunidades (microbarrios), con el mismo hash que arma
    enfocar() en el atlas (sel = foco = CUT). El atlas usa el CUT, no el código SII."""
    t = pl.read_csv(pi.REF / "comunas_cut.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32, "cut": pl.Utf8})
    cut = t.filter(pl.col("cod_comuna") == cod)["cut"].to_list()
    return f"{URL_ATLAS}#desarrollo-s1-m0-{cut[0]}-mb-{cut[0]}-cuant-val" if cut else None


def comunas() -> list[tuple[int, str]]:
    f = pi.MARTS / "oportunidades_comuna.parquet"
    if not f.exists():
        return []
    c = pl.read_parquet(f, columns=["cod_comuna"])
    n = pl.read_csv(pi.REF / "comunas.csv", separator=";", schema_overrides={"cod_comuna": pl.Int32})
    return [(int(k), nombre_comuna(k, v)) for k, v in c.join(n, on="cod_comuna").sort("nombre_sii").select("cod_comuna", "nombre_sii").iter_rows()]


def filtrar(op: pl.DataFrame, f: Filtros) -> pl.DataFrame:
    """op: oportunidades de UNA comuna. Función pura (testeable)."""
    if f.tipo == "ahorro":
        x = op.filter(pl.col("tipo") == "ahorro")
    elif f.tipo in ("redesarrollo", "ampliación"):
        x = op.filter(pl.col("tipo") == f.tipo)
    else:
        x = op.filter(pl.col("tipo") != "ahorro")
    x = x.filter(pl.col("nivel").is_in(list(f.nivel)))
    if f.terreno_min > 0:
        x = x.filter(pl.col("sup_terreno_m2").fill_null(0) >= f.terreno_min)
    if f.terreno_max > 0:
        x = x.filter(pl.col("sup_terreno_m2").fill_null(0) <= f.terreno_max)
    if f.microbarrio:
        x = x.filter(pl.col("microbarrio_id") == f.microbarrio)
    if f.solo_ensamble:
        x = x.filter(pl.col("ensamble"))
    orden = pl.col("ahorro_anual") if f.tipo == "ahorro" else pl.col("p_cambio")
    return x.sort(orden, descending=True, nulls_last=True)


def cifras(op: pl.DataFrame) -> dict:
    d = op.filter(pl.col("tipo") != "ahorro")
    return {
        "A": int((d["nivel"] == "A").sum()), "B": int((d["nivel"] == "B").sum()), "C": int((d["nivel"] == "C").sum()),
        "terreno_ab_ha": float(d.filter(pl.col("nivel").is_in(["A", "B"]))["sup_terreno_m2"].sum() or 0) / 10_000,
        "ensamble": int(d.filter(pl.col("ensamble")).select(pl.col("manzana").n_unique()).item()),
        "ahorro": int((op["tipo"] == "ahorro").sum()),
    }


def mapa_svg(cod: int, micro: pl.DataFrame, nombres: dict[str, str], sel: str = "", ancho: int = 640, alto: int = 470) -> str:
    """SVG de los microbarrios de la comuna, coloreados por quintil de A+B por cada 1.000 casas (dentro de la comuna)."""
    feats = [x for x in json.loads(_rutas()["geo"].read_text())["features"] if x["properties"]["id"].startswith(f"{cod}-")]
    if not feats:
        return ""
    # Microbarrios con < 30 casas en el universo: sin dato (mismo criterio que el atlas)
    val = {m: (x if n >= 30 else None) for m, x, n in zip(micro["microbarrio_id"], micro["ab_por_mil_casas"], micro["casas_universo"])} if micro.height else {}
    xs, ys = [], []
    for ft in feats:
        for ring in _anillos(ft["geometry"]):
            xs += [p[0] for p in ring]
            ys += [p[1] for p in ring]
    lat0 = (min(ys) + max(ys)) / 2
    kx = math.cos(math.radians(lat0))
    w, h = (max(xs) - min(xs)) * kx, max(ys) - min(ys)
    esc = min((ancho - 16) / w, (alto - 56) / h)  # 40 px abajo para la leyenda
    ox, oy = (ancho - w * esc) / 2, 8 + (alto - 56 - h * esc) / 2
    def P(lon: float, lat: float) -> str:
        return f"{ox + (lon - min(xs)) * kx * esc:.1f},{oy + (max(ys) - lat) * esc:.1f}"
    v = sorted(x for x in val.values() if x is not None)
    cortes = [v[int(len(v) * q / 5)] for q in range(1, 5)] if len(v) >= 5 else []
    def color(x):
        if x is None:
            return "url(#sin-dato)"
        return RAMPA[sum(x > c for c in cortes)] if cortes else RAMPA[2]
    partes = []
    for ft in feats:
        mid = ft["properties"]["id"]
        x = val.get(mid)
        d = " ".join("M" + " L".join(P(*p) for p in ring) + " Z" for ring in _anillos(ft["geometry"]))
        tit = f"{nombres.get(mid, mid)}: " + ("sin dato (menos de 30 casas)" if x is None else f"{x:.0f} oportunidades A y B por cada 1.000 casas")
        borde = ' stroke="#f79009" stroke-width="2.5"' if mid == sel else ' stroke="var(--bg)" stroke-width="0.8"'
        partes.append(f'<path d="{d}" fill="{color(x)}"{borde}><title>{html.escape(tit)}</title></path>')
    leyenda = "".join(f'<rect x="{12 + i * 34}" y="{alto - 20}" width="34" height="10" fill="{c}"/>' for i, c in enumerate(RAMPA))
    leyenda += (f'<rect x="{12 + 5 * 34 + 10}" y="{alto - 20}" width="18" height="10" fill="url(#sin-dato)" stroke="var(--rule)"/>'
                f'<text x="{12 + 5 * 34 + 32}" y="{alto - 11}" font-size="11" fill="var(--ink2)">sin dato</text>'
                f'<text x="12" y="{alto - 26}" font-size="11" fill="var(--ink2)">Oportunidades A y B por cada 1.000 casas: menos → más</text>')
    return (f'<svg viewBox="0 0 {ancho} {alto}" role="img" aria-label="Mapa de microbarrios por oportunidades A y B" class="mapa">'
            '<defs><pattern id="sin-dato" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="var(--soft)"/><line x1="0" y1="0" x2="0" y2="6" stroke="var(--rule)" stroke-width="2"/></pattern></defs>'
            + "".join(partes) + leyenda + "</svg>")


def _ent(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


def _anillos(g: dict) -> list:
    if g["type"] == "Polygon":
        return [g["coordinates"][0]]
    return [p[0] for p in g["coordinates"]]


def cargar(cod: int) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, str]]:
    r = _rutas()
    op = pl.scan_parquet(r["op"]).filter(pl.col("cod_comuna") == cod).collect()
    dirs = pl.scan_parquet(pi.STAGING / "catastro" / "roles_2026_2.parquet").filter(pl.col("cod_comuna") == cod).select("rol_id", "direccion").collect()
    op = op.join(dirs, on="rol_id", how="left")
    micro = pl.scan_parquet(r["micro"]).filter(pl.col("microbarrio_id").str.starts_with(f"{cod}-")).collect()
    nombres = {}
    if r["nombres"].exists():
        n = pl.scan_parquet(r["nombres"]).filter(pl.col("microbarrio_id").str.starts_with(f"{cod}-")).select("microbarrio_id", "nombre").collect()
        nombres = dict(zip(n["microbarrio_id"], n["nombre"]))
    return op, micro, nombres


def html_vista(cod: int, comuna: str, f: Filtros, opciones_comuna: str) -> str:
    e = html.escape
    op, micro, nombres = cargar(cod)
    c = cifras(op)
    lista = filtrar(op, f)
    total = lista.height
    lista = lista.head(MAX_FILAS)
    def badge(n: str) -> str:
        return f'<span class="niv" style="background:{NIVEL_COLOR.get(n, "#475467")}">{e(n)}</span>'
    filas = []
    for r in lista.iter_rows(named=True):
        mz_pr = r["rol_id"].split("-", 1)[1]
        if r["tipo"] == "ahorro":
            prob = f"ahorro ≈ {pi.clp(r['ahorro_anual'])}/año"
        elif r["p_cambio"] >= 0.10:  # sobre 10% la calibración fuera de muestra todavía sobreestima (docs/oportunidades.md §6)
            prob = "10% o más en 4 años (menos preciso)"
        else:
            prob = f"{r['p_cambio'] * 100:.1f}% en 4 años".replace(".", ",")
        extra = f" · {r['lotes_ab_manzana']} lotes A/B en la manzana" if r["ensamble"] else ""
        filas.append(
            f"<tr><td data-l='Nivel'>{badge(r['nivel'])} {e(r['tipo'])}</td>"
            f"<td data-l='Dirección'>{e(r.get('direccion') or '—')}<br><span class=nota>rol {e(r['rol_id'])} · {e(nombres.get(r['microbarrio_id'] or '', ''))}</span></td>"
            f"<td data-l='Terreno' class=n>{(r['sup_terreno_m2'] or 0):,} m²".replace(",", ".") + "</td>"
            f"<td data-l='Probabilidad'>{e(prob)}<br><span class=nota>{e(r['razones'] or '')}{e(extra)}</span></td>"
            f"<td data-l=''><form class='inline' method='post' action='terreno'><input type='hidden' name='cod' value='{cod}'><input type='hidden' name='q' value='{e(mz_pr)}'><button>Ficha</button></form> "
            f"<form class='inline' method='post' action='carpeta' enctype='multipart/form-data'><input type='hidden' name='cod' value='{cod}'><input type='hidden' name='rol' value='{e(mz_pr)}'><button>Carpeta</button></form></td></tr>")
    tabla = (f"<table class='lista'><thead><tr><th>Nivel</th><th>Dirección</th><th class=n>Terreno</th><th>Probabilidad y razones</th><th></th></tr></thead><tbody>{''.join(filas)}</tbody></table>"
             if filas else "<p>No hay oportunidades con estos filtros.</p>")
    aviso = (f"<p class='nota'>Se muestran {min(total, MAX_FILAS)} de {total:,} resultados (límite por consulta). Use los filtros para acotar.</p>".replace(",", ".") if total > MAX_FILAS else "")
    ops_micro = "<option value=''>Todos</option>" + "".join(
        f"<option value='{e(m)}'{' selected' if m == f.microbarrio else ''}>{e(nombres.get(m, m))}</option>"
        for m in sorted(micro["microbarrio_id"].to_list(), key=lambda m: nombres.get(m, m)))
    sel = lambda v, a: " selected" if v == a else ""  # noqa: E731
    form = (f"<form method='get' action='oportunidades' class='filtros'>"
            f"<label>Comuna<select name='cod'>{opciones_comuna}</select></label>"
            f"<label>Tipo<select name='tipo'><option value='desarrollo'{sel(f.tipo, 'desarrollo')}>Desarrollo (redesarrollo o ampliación)</option>"
            f"<option value='redesarrollo'{sel(f.tipo, 'redesarrollo')}>Solo redesarrollo</option><option value='ampliación'{sel(f.tipo, 'ampliación')}>Solo ampliación</option>"
            f"<option value='ahorro'{sel(f.tipo, 'ahorro')}>Ahorro de contribuciones</option></select></label>"
            f"<label>Nivel<select name='nivel'><option value='A'{sel(f.nivel, 'A')}>Solo A</option><option value='AB'{sel(f.nivel, 'AB')}>A y B</option><option value='ABC'{sel(f.nivel, 'ABC')}>A, B y C</option></select></label>"
            f"<label>Terreno mínimo (m²)<input name='terreno_min' type='number' min='0' step='50' value='{f.terreno_min or ''}'></label>"
            f"<label>Terreno máximo (m²)<input name='terreno_max' type='number' min='0' step='50' placeholder='sin tope' value='{f.terreno_max or ''}'></label>"
            f"<label>Microbarrio<select name='mb'>{ops_micro}</select></label>"
            f"<label class='chk'><input type='checkbox' name='ensamble' value='1'{' checked' if f.solo_ensamble else ''}> Solo manzanas con 2 o más lotes A/B</label>"
            "<button type='submit'>Aplicar</button></form>")
    kpi = (f"<div class='kpis'><div><b>{c['A']:,}</b><span>nivel A · cambian {TASA_NIVEL['A']}</span></div>"
           f"<div><b>{c['B']:,}</b><span>nivel B · {TASA_NIVEL['B']}</span></div>"
           f"<div><b>{c['terreno_ab_ha']:,.0f} ha</b><span>de terreno en A y B</span></div>"
           f"<div><b>{c['ahorro']:,}</b><span>con indicio de error de avalúo</span></div></div>").replace(",", ".")
    return (f"<h1>Oportunidades · {e(comuna)}</h1>"
            "<p class='caja'>Casas con una probabilidad medible, más alta que lo normal (1,5% en 4 años), de redesarrollarse (demolición, fusión o loteo) o ampliarse, "
            "y viviendas con indicio de error de avalúo. Es una probabilidad, no una certeza: la mayoría de las casas marcadas no cambia. "
            "Lo que se puede construir lo define el plan regulador. Método y validación: docs/oportunidades.md.</p>"
            + kpi + form
            + f"<div class='vista'><div>{mapa_svg(cod, micro, nombres, f.microbarrio)}<p class='nota'>Pase el cursor sobre un microbarrio para ver su valor. Para filtrar por microbarrio, elíjalo en el formulario. "
              f"{_ent(c['ensamble'])} manzanas tienen 2 o más lotes A/B (sin verificar que sean contiguos).</p></div>"
            + f"<div>{aviso}{tabla}</div></div>")
