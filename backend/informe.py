"""Páginas de texto del INFORME PDF de una cuadrícula (botón «Informe PDF» de la app), armadas con los datos de la
propia cuadrícula, sin intervención manual:

  · portada   → objeto, fuentes y contenido (índice de láminas).
  · antecedentes → sílice: unidades supermaduras de la cuadrícula, citas de los boletines, química de canteras de la
                   misma hoja 1:100 000, fotos y boletines consultados (datos/supermaduras.json). Otras materias primas
                   (dolomita, caliza, feldespatos): su ranking nacional, la química de las mismas unidades a ≤ 10 km y lo
                   que dicen los boletines leído con SUS criterios (lectura_materias); nada de supermaduras ni de vidrio.
  · analisis  → tabla de índices por unidad, condición legal, relieve (Copernicus DEM) y síntesis.

El texto es de PLANTILLA con cifras: correcto y consistente, pero no reemplaza la lectura de un geólogo.
"""
from __future__ import annotations

import math
import os
import re
from datetime import date

import numpy as np

import laminas


def _cod(c: dict) -> str:
    """Cuadrícula 1:25 000 para buscar boletines y supermaduras: en el análisis por concesión, la del centro (`base`)."""
    return c.get("base") or c.get("codigo", "")


def _usd(v, sin_prefijo=False) -> str:
    """US$ con dos decimales a la peruana (1 234,56)."""
    try:
        t = f"{float(v):,.2f}".replace(",", " ").replace(".", ",")
    except (TypeError, ValueError):
        t = "—"
    return t if sin_prefijo else f"US$ {t}"


def _soles(v, sin_prefijo=False) -> str:
    """Soles con dos decimales a la peruana (S/ 1 234,56)."""
    t = _usd(v, sin_prefijo=True)
    return t if sin_prefijo else f"S/ {t}"


def _num(v, k=1) -> str:
    return f"{v:,.{k}f}".replace(",", " ").replace(".", ",")


def _base(p: dict) -> dict:
    c = p["celda"]
    lug = laminas.lugar((c["sur"] + c["norte"]) / 2, (c["oeste"] + c["este"]) / 2)
    zona = int((((c["oeste"] + c["este"]) / 2) + 180) // 6) + 1
    return {**p, "_lugar": f"{lug['provincia']}, {lug['departamento']}" if lug["provincia"] != "—" else lug["departamento"],
            "_zona": zona}


def _corto(unidad: str) -> str:
    """«Grupo Goyllarisquizga - Formación Farrat» → «Fm. Farrat»; un miembro lleva su formación
    («Formación Ingahuasi - Miembro superior» → «Fm. Ingahuasi, Mbro. superior»)."""
    partes = [x.strip() for x in (unidad or "—").split(" - ")]
    t = partes[-1]
    if len(partes) > 1 and re.match(r"(?i)miembro\b", t):
        t = f"{partes[-2]}, {t}"
    return t.replace("Formación ", "Fm. ").replace("Grupo ", "Gpo. ").replace("Miembro ", "Mbro. ")


# ------------------------------------------------------------------ INFORME DE INVESTIGACIÓN (25/12/2026)
# Pedido del usuario: «haz el informe PDF con láminas más presentable, que sea de investigación» y «una ficha con las
# coordenadas de la concesión o del petitorio». Estructura: portada · resumen e índice · 1 Introducción (ubicación,
# Carta Nacional, ficha de coordenadas, acceso) · 2 Materiales y métodos · 3 Resultados (láminas) · 4 Antecedentes
# bibliográficos · 5 Síntesis, conclusiones y recomendaciones · 6 Referencias. La app arma el orden, los capítulos y
# el índice (Laminas.tsx); aquí se redactan las páginas con las cifras del área.
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "setiembre", "octubre", "noviembre",
         "diciembre")
QUIMICA = {"arena_silicea": "SiO₂, Fe₂O₃, Al₂O₃ y TiO₂", "dolomita": "MgO, CaO, Fe₂O₃ y SiO₂",
           "caliza": "CaO, MgO, Fe₂O₃ y SiO₂", "feldespato_k": "K₂O, Na₂O, Al₂O₃ y Fe₂O₃",
           "feldespato_na": "Na₂O, K₂O, Al₂O₃ y Fe₂O₃"}
# MATERIA PRIMA DEL INFORME (27/12/2026, pedido del usuario: «si estoy analizando dolomita, cómo me vas a poner unidades
# supermaduras si eso es para sílice? Ten criterio… TEN MÁS COHERENCIA»): las páginas de boletines (antecedentes,
# unidades, estratigrafía, figuras, referencias) leen con los criterios de la materia prima de la petición (`material`);
# la sílice conserva sus fuentes (supermaduras, lectura para vidrio).
SILICE = "arena_silicea"
NOMBRE_MAT = {"arena_silicea": "arena silícea", "dolomita": "dolomita", "caliza": "caliza",
              "feldespato_k": "feldespato potásico", "feldespato_na": "feldespato sódico"}
OXIDOS = {"arena_silicea": ("SiO2", "Fe2O3", "Al2O3", "TiO2"), "dolomita": ("MgO", "CaO", "Fe2O3", "SiO2"),
          "caliza": ("CaO", "MgO", "Fe2O3", "SiO2"), "feldespato_k": ("K2O", "Na2O", "Al2O3", "Fe2O3"),
          "feldespato_na": ("Na2O", "K2O", "Al2O3", "Fe2O3")}
GRADOS = {
    # reglas verificadas con las muestras de datos/quimica_materias.json (31/12/2026; réplica en grado_campo y campo.ts)
    "arena_silicea": "Grado: buena = SiO₂ ≥ 95 % y Fe₂O₃ ≤ 0,30 %; regular = SiO₂ ≥ 90 %; si no, baja.",
    "dolomita": "Grado: vidrio = MgO ≥ 19 %, Fe₂O₃ ≤ 0,10 % y SiO₂ ≤ 2 %; casi = MgO ≥ 18 %, Fe₂O₃ ≤ 0,30 % y SiO₂ ≤ 5 %; "
                "dolomítica = MgO ≥ 18 %; dolomítica baja = MgO de 15 a 18 %; caliza dolomítica = MgO < 15 %.",
    "caliza": "Grado según el Fe₂O₃: vidrio ≤ 0,05 % con CaO ≥ 53,2 % (CaCO₃ ≥ 95 %), MgO ≤ 1,5 % y sin indicios de Cr, Zr ni "
              "TiO₂; casi ≤ 0,10 %; con beneficio ≤ 0,30 %; beneficio fuerte ≤ 0,50 % (o CaO < 50 %); no apta > 0,50 %.",
    "feldespato_k": "Grado: apta con beneficio = K₂O + Na₂O ≥ 12 %, Al₂O₃ ≥ 17 % y Fe₂O₃ ≤ 0,5 %; prometedora (tipo aplita) = "
                    "álcalis ≥ 8,5 % y Fe₂O₃ ≤ 0,5 %; regular (beneficio fuerte) = álcalis ≥ 8 % y Fe₂O₃ ≤ 1,5 %; si no, baja. "
                    "Para vidrio se busca K₂O alto con Fe₂O₃ muy bajo.",
    "feldespato_na": "Grado: apta con beneficio = Na₂O + K₂O ≥ 12 %, Al₂O₃ ≥ 17 % y Fe₂O₃ ≤ 0,5 %; prometedora (tipo aplita) = "
                     "álcalis ≥ 8,5 % y Fe₂O₃ ≤ 0,5 %; regular (beneficio fuerte) = álcalis ≥ 8 % y Fe₂O₃ ≤ 1,5 %; si no, baja. "
                     "Para vidrio se busca Na₂O alto con Fe₂O₃ muy bajo."}
ORDEN_GRADO = {"vidrio": 0, "apta con beneficio": 0, "casi": 1, "prometedora (tipo aplita)": 1, "dolomítica": 2,
               "con beneficio": 2, "regular (beneficio fuerte)": 2, "beneficio fuerte": 3,
               "dolomítica baja (15–18 % MgO)": 3}
LECTURA_METODO = {
    "arena_silicea": "Para el vidrio se lee además la descripción por tramos (color, grano, rocas finas intercaladas) para "
                     "estimar la aptitud de cada unidad.",
    "dolomita": "Para la dolomita se lee además la descripción de cada unidad: dolomía o mármol dolomítico como roca principal o "
                "en la secuencia; a favor el color claro y los bancos potentes; en contra el chert, la silicificación, el hierro, "
                "las lutitas o margas, las areniscas y las rocas volcánicas.",
    "caliza": "Para la caliza se lee además la descripción de cada unidad: caliza o travertino como roca principal (la primera "
              "roca nombrada) o en la secuencia; a favor el color claro, los bancos masivos y la pureza; en contra la dolomía "
              "(MgO), el chert, el hierro, las lutitas o margas, la materia orgánica y las rocas volcánicas.",
    "feldespato_k": "Para el feldespato potásico se lee además la descripción de cada unidad: pegmatita, sienita, aplita o granito "
                    "leucócrata como roca principal; a favor el feldespato potásico citado, el color claro o rosado y el grano "
                    "grueso; en contra el hierro y los minerales máficos (biotita, hornblenda: con ellos la aptitud no pasa de "
                    "baja), la caolinización y la foliación.",
    "feldespato_na": "Para el feldespato sódico se lee además la descripción de cada unidad: sienita nefelínica, albitita, "
                     "trondhjemita, aplita o pegmatita; a favor la albita u oligoclasa citada y el color claro; en contra la "
                     "plagioclasa cálcica (andesina, labradorita), el hierro y los minerales máficos."}
_SUBIND = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def _ox(k: str) -> str:
    """«Fe2O3» → «Fe₂O₃»."""
    return k.translate(_SUBIND)


def _material(p: dict) -> str:
    """Id de la materia prima del informe («arena_silicea» si la petición no la trae)."""
    return p.get("material") or SILICE


def _mat_txt(p: dict) -> str:
    """Nombre de la materia prima a media oración («dolomita», «feldespato potásico»)."""
    m = _material(p)
    return NOMBRE_MAT.get(m) or _minus(p.get("materia") or m)


# FILTROS DE LA PRIORIDAD SEGÚN LA MATERIA PRIMA (27/12/2026, pedido del usuario: «que tenga lógica CADA materia prima de
# acuerdo a su ubicación y su geología local»): la dolomita y la caliza NO se filtran por arcilla (el carbonato también
# absorbe cerca de 2,3 µm, en el borde de B12, y el cociente B11/B12 sube con la propia roca). El texto dice los filtros
# que de verdad se usaron: la app los manda en `extra.filtros` («NDVI < P57 · ferruginosa < P30»).
CARBONATOS = {"dolomita", "caliza"}
_FILTROS = (("ndvi", "NDVI", "NDVI bajo", "la vegetación"), ("ferruginosa", "anomalía ferruginosa", "anomalía ferruginosa baja",
                                                             "el hierro"),
            ("arcilla", "arcilla", "arcilla baja", "la arcilla"))


def _y(xs, conj: str = "y") -> str:
    """[«a», «b», «c»] → «a, b y c»."""
    xs = [x for x in xs if x]
    return f" {conj} ".join([", ".join(xs[:-1]), xs[-1]]) if len(xs) > 1 else (xs[0] if xs else "")


def _partes_filtro(p: dict) -> list[tuple[tuple, str]]:
    """Filtros que la app dice haber usado (`extra.filtros` = «NDVI < P57 · ferruginosa < P30 · arcilla < P30»), con su
    texto. Un corte en P100 no filtra nada: la app del celular anterior al 27/12/2026 mandaba «arcilla < P100» con la
    dolomita y la caliza (sin filtro de arcilla) y el informe decía que se había filtrado."""
    out = []
    for parte in re.split(r"\s*·\s*", str((p.get("extra") or {}).get("filtros") or "")):
        pl = parte.strip().lower()
        for x in _FILTROS:
            m = re.match(x[0] + r"\s*<\s*(?:p\s*)?(\d+)?", pl)
            if m:
                if not (m.group(1) and int(m.group(1)) >= 100):
                    out.append((x, parte.strip()))
                break
    return out


def _activos(p: dict) -> list[tuple]:
    """Filtros satelitales de la Prioridad libre de este informe: los del texto de la app (`extra.filtros`) o, si no
    vino, los de la materia prima (los carbonatos, sin arcilla)."""
    if str((p.get("extra") or {}).get("filtros") or "").strip():
        return [x for x, _ in _partes_filtro(p)]
    return [x for x in _FILTROS if not (x[0] == "arcilla" and _material(p) in CARBONATOS)]


def _filtros(p: dict) -> str:
    """Filtros con sus cortes («NDVI < P57 · ferruginosa < P30») o, sin ese dato, en palabras."""
    if str((p.get("extra") or {}).get("filtros") or "").strip():
        return " · ".join(t for _, t in _partes_filtro(p)) or "ningún filtro satelital (cortes en P100)"
    return _y([x[2] for x in _activos(p)])


def _sin_arcilla(p: dict) -> bool:
    return not any(x[0] == "arcilla" for x in _activos(p))


def _nota_arcilla(p: dict) -> str:
    """Por qué la arcilla no filtra en este informe (vacío si filtra)."""
    if not _sin_arcilla(p):
        return ""
    if _material(p) in CARBONATOS:
        return (f"En la {_mat_txt(p)} la arcilla no se usa como filtro: el carbonato también absorbe cerca de 2,3 µm (borde de la "
                "banda B12) y el cociente B11/B12 sube con la propia roca.")
    return "En este análisis la arcilla no se usó como filtro (corte en P100)."


def _lito_extra(d: dict) -> list[str]:
    """Litología y roca principal de la carta cuando la descripción no las dice (p. ej. descripción «Cuarzo.» con
    litología «Aplita»): sin ellas, la lectura de la roca parecía no tener relación con el texto citado."""
    import evidencia_bib as ev
    t = ev.plano(d.get("texto") or "")
    li = str(d.get("litologia") or "").strip()
    ro = str(d.get("roca") or "").strip()
    out = []
    if li and ev.plano(li).strip(" .") not in t:
        out.append(f"Litología (carta)|: {li.rstrip('. ')}.")
    if ro and ev.plano(ro).strip(" .") not in t and ev.plano(ro).strip(" .") not in ev.plano(li):
        out.append(f"Roca principal (carta)|: {ro.rstrip('. ')}.")
    return out


# MATERIAS PRIMAS CREADAS POR EL USUARIO (27/12/2026): la app no tiene para ellas lectura de aptitud, ranking nacional,
# base de química ni criterios para calificar los boletines; el informe lo dice y lee la carta con SUS palabras.
_ABSORBE_B12 = re.compile(r"(yeso|anhidrita|alunita|jarosita|caliza|dolom|m[aá]rmol|travertino|calcita|calc[aá]re|carbonat|"
                          r"magnesita|caol[ií]n|arcilla|bentonita|illita|esmectita|montmorillonita|sericita|moscovita|"
                          r"\bmicas?\b|talco|pirofilita|clorita|serpentin|brucita)", re.I)


def _propia(p: dict) -> bool:
    """Materia prima creada por el usuario (no es una de las de la planta)."""
    return _material(p) not in NOMBRE_MAT


def _palabras(mat: str) -> dict[str, list[str]]:
    """Palabras de cada clase de una materia prima del usuario ({"A": […], "B": […], "C": […]})."""
    import materiales as M
    out: dict[str, list[str]] = {"A": [], "B": [], "C": []}
    for cl, lab, _rx in (M.MATERIALES.get(mat) or {}).get("litologia") or []:
        if str(lab).startswith("Formación de interés"):
            continue
        cl_ = "B" if "(clase B)" in lab else cl
        w = re.sub(r"\s*\((clase b|verificar)\)$", "", str(lab), flags=re.I).strip().lower()
        if w and cl_ in out and w not in out[cl_]:
            out[cl_].append(w)
    return out


def _palabras_txt(mat: str) -> str:
    """«A: yeso, anhidrita; C: evaporita»."""
    return "; ".join(f"{k}: {', '.join(v)}" for k, v in _palabras(mat).items() if v)


def _roca_b12(p: dict) -> str:
    """La roca buscada, si ella misma absorbe en B12 (2,2–2,3 µm): carbonatos, sulfatos, arcillas, micas, talco…"""
    mat = _material(p)
    if mat in CARBONATOS:
        return _mat_txt(p)
    if not _propia(p):
        return ""
    pal = _palabras(mat)
    return next((w for w in [_mat_txt(p)] + pal["A"] + pal["B"] if _ABSORBE_B12.search(w)), "")


def _aviso_b12(p: dict) -> str:
    """Si la arcilla SÍ filtra y la roca buscada también absorbe en B12, el filtro puede descartar la propia roca."""
    r = _roca_b12(p)
    if not r or _sin_arcilla(p):
        return ""
    return (f"Advertencia: la roca buscada ({r}) también absorbe en B12 (2,2–2,3 µm), así que el filtro de arcilla puede "
            "descartarla; si la Prioridad sale vacía donde aflora, subir el corte de arcilla a P100.")


def _metodo_propio(p: dict) -> str:
    pt = _palabras_txt(_material(p))
    return (f"Esta materia prima ({_mat_txt(p)}) la definió el usuario con sus propias palabras" + (f" ({pt})" if pt else "")
            + ": la clase sale de ellas; la app no tiene para ella una lectura de aptitud, un ranking nacional ni una base de "
              "química.")


def _doc(k: str) -> str:
    """«52-B» → «Bol. 52-B»; los estudios locales («15-L»: tesis y artículos) → «Doc. 15-L»; los informes técnicos
    de INGEMMET («A6964») → «Inf. téc. A6964»."""
    k = str(k)
    if re.match(r"^A\d{4}$", k):
        return f"Inf. téc. {k}"
    return f"Doc. {k}" if k.endswith("-L") else f"Bol. {k}"


_GRAVES = str.maketrans("àèìòùÀÈÌÒÙ", "áéíóúÁÉÍÓÚ")
_SIGLAS = re.compile(r"\b(ingemmet|aa\.?\s?hh\.?|aa-hh|pp\.?\s?jj\.?|cc\.?\s?pp\.?|unmsm|sernanp)(?![a-z])", re.I)
_TRAMO_MAY = re.compile(r"(?<![a-záéíóúñü])[A-ZÁÉÍÓÚÑÜ]{2,}(?![a-záéíóúñü])")


def _titulo_doc(t: str) -> str:
    """Título legible: los que INGEMMET registra en mayúsculas, del todo o al inicio («INSPECCIÒN DE LA SEGURIDAD FÌSICA
    … Sector III: AA-HH Las Praderas»), pasan a minúsculas con mayúscula inicial, conservando siglas, números romanos y
    lo que ya venía en minúsculas; lo que va entre comillas, con mayúscula en cada palabra (nombre propio). Las tildes
    graves (errata del catálogo) pasan a agudas."""
    t = " ".join(str(t or "").split()).rstrip(" .").translate(_GRAVES)

    def romano(s: str) -> bool:
        return bool(re.fullmatch(r"[IVXL]+", s))
    tramos = [m.group(0) for m in _TRAMO_MAY.finditer(t) if not romano(m.group(0))]
    letras = sum(ch.isalpha() for ch in t)
    ws = t.split(" ")
    al_inicio = len(ws) >= 4 and all(_TRAMO_MAY.fullmatch(w.strip(',.;:"()')) and not romano(w.strip(',.;:"()'))
                                     for w in ws[:4])
    if letras and (sum(map(len, tramos)) >= 0.5 * letras or al_inicio):
        t = _TRAMO_MAY.sub(lambda m: m.group(0) if romano(m.group(0)) else m.group(0).lower(), t)
        t = re.sub(r"(?<=[a-záéíóúñü,] )([YEOAU])(?= [a-záéíóúñü])", lambda m: m.group(1).lower(), t)
        t = t[:1].upper() + t[1:]
        t = re.sub(r'"([^"]+)"', lambda m: '"' + " ".join(x[:1].upper() + x[1:] for x in m.group(1).split()) + '"', t)
        t = _SIGLAS.sub(lambda m: m.group(0).upper(), t)
    return t


def _recorta(t, n: int) -> str:
    t = (t or "").strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


def _fecha_larga(d: date | None = None) -> str:
    d = d or date.today()
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def _centro(c: dict) -> tuple[float, float]:
    return (c["sur"] + c["norte"]) / 2, (c["oeste"] + c["este"]) / 2


def _utm(lat: float, lon: float, zona: int) -> tuple[float, float]:
    from pyproj import Transformer
    return Transformer.from_crs(4326, 32700 + zona, always_xy=True).transform(lon, lat)


def _es_conc(c: dict) -> bool:
    return bool(c.get("poligono") and c.get("nombre"))


def _cod_conc(c: dict) -> str:
    """Código del derecho analizado («C-010013523» → «010013523»); vacío en petitorios o concesiones por UTM."""
    import re as _re
    cod = str(c.get("codigo", "")).removeprefix("C-")
    return "" if _re.match(r"^(PET|MANUAL)-", cod) else cod


def _area_txt(c: dict) -> str:
    if _es_conc(c):
        cod = _cod_conc(c)
        return f"Concesión {c['nombre']}" + (f" · código {cod}" if cod else "")
    return f"Cuadrícula 1:25 000 {c.get('codigo', '')}"


def _ha_txt(v) -> str:
    return f"{_num(float(v or 0), 0)} ha"


def _minus(s: str) -> str:
    """«Arena silícea» → «arena silícea» a media oración (no toca siglas: «SiO2», «ASTER»)."""
    s = str(s or "")
    return s[0].lower() + s[1:] if len(s) > 1 and s[0].isupper() and s[1].islower() else s


def _pct(v) -> str:
    """Porcentaje con coma decimal y sin «,0» de más («1.2» → «1,2»; 12.0 → «12»)."""
    try:
        t = _num(float(v), 1)
    except (TypeError, ValueError):
        return str(v if v not in (None, "") else "—")
    return t[:-2] if t.endswith(",0") else t


def _fecha_txt(v) -> str:
    """«2014-05-12…» → «12/05/2014»; otros formatos quedan igual."""
    import re as _re
    m = _re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(v or ""))
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else str(v or "—")


def _geo(p: dict) -> list[dict]:
    """Unidades de la carta en el área [{unidad, clase, ha, escala}] de mayor a menor."""
    return sorted(p.get("geologia_resumen") or [], key=lambda u: -float(u.get("ha") or 0))


def _ha_clase(p: dict) -> dict:
    out = {"A": 0.0, "B": 0.0, "C": 0.0}
    for u in _geo(p):
        if u.get("clase") in out:
            out[u["clase"]] += float(u.get("ha") or 0)
    return out


def _carta_txt(p: dict) -> str:
    ex = p.get("extra") or {}
    return ex.get("carta") or "1:50 000"


# ------------------------------------------------------------------ PORTADA
def portada(p: dict) -> bytes:
    """Portada del informe de investigación en A4 VERTICAL (26/12/2026): banda azul tinta con la marca, el tipo de
    documento, el título, el área y el lugar; debajo el área de estudio sobre imagen satelital con su ubicación en el
    Perú y la ficha del documento."""
    from PIL import Image, ImageDraw
    from shapely.geometry import shape
    L = laminas
    c = p["celda"]
    W, H = L.PW, L.PH
    X0, X1 = 96, W - 96
    lam = Image.new("RGB", (W, H), L.BLANCO)
    anot: list = []                      # texto seleccionable en el PDF (ver laminas._Lienzo)
    d = L._Lienzo(lam, anot, vector=bool(p.get("_vector")))
    claro, medio = (226, 232, 240), (176, 190, 208)
    # banda superior: se dibuja primero el texto en una hoja aparte para saber su alto
    titulo = (p.get("proyecto") or "").strip() or f"Evaluación de {_minus(p.get('materia') or 'arena silícea')}"
    ft = L._serif(54, True)
    lin = L._envolver(titulo, ft, X1 - X0, d)
    while len(lin) > 4 and ft.size > 36:
        ft = L._serif(ft.size - 4, True)
        lin = L._envolver(titulo, ft, X1 - X0, d)
    fa = L._serif(30)
    lin_a = L._envolver(_area_txt(c), fa, X1 - X0, d)[:2]
    lug, zona = L.lugar_de(c)
    y_tit = 300
    y_area = y_tit + int(ft.size * 1.22) * min(len(lin), 5) + 22
    y_lug = y_area + 42 * len(lin_a) + 6
    alto_banda = max(560, y_lug + 70)
    d.rectangle([0, 0, W, alto_banda], fill=L.TINTA)
    d.rectangle([0, alto_banda, W, alto_banda + 10], fill=L.COBRE)
    L._logo(d, X0, 70, 70)
    d.text((X0 + 96, 92), "PROSPECTOR RMI", font=L._fuente(28, True), fill=L.BLANCO, anchor="lm")
    d.text((X0 + 96, 128), "Exploración de minerales no metálicos", font=L._fuente(17), fill=medio, anchor="lm")
    d.text((X0, 214), "INFORME TÉCNICO DE INVESTIGACIÓN", font=L._fuente(23, True), fill=L.COBRE, anchor="lt")
    d.rectangle([X0, 256, X0 + 170, 260], fill=L.COBRE)
    for i, t in enumerate(lin[:5]):
        d.text((X0, y_tit + i * int(ft.size * 1.22)), t, font=ft, fill=L.BLANCO)
    for i, t in enumerate(lin_a):
        d.text((X0, y_area + 42 * i), t, font=fa, fill=claro)
    d.text((X0, y_lug + 4), f"{lug} · Perú" if lug else "Perú", font=L._fuente(21), fill=medio)
    # ficha del documento (abajo, dos columnas) y nota final: se reservan para calcular el alto de la imagen
    la, lo = _centro(c)
    filas = [("Empresa", p.get("empresa") or "—"), ("Elaborado por", p.get("autor") or "—"),
             ("Materia prima", p.get("materia") or "—"), ("Hoja IGN 1:100 000", p.get("hoja100") or "—"),
             ("Centro del área (WGS 84)", f"{la:.5f}°, {lo:.5f}° · UTM {zona} S"), ("Fecha", _fecha_larga())]
    alto_ficha = 3 * 66
    y_nota = H - 78
    y_ficha = y_nota - 40 - alto_ficha
    # área de estudio sobre imagen satelital
    ry0 = alto_banda + 44
    d.text((X0, ry0 + 10), "ÁREA DE ESTUDIO", font=L._fuente(17, True), fill=L.TINTA_S, anchor="lm")
    d.line([(X0, ry0 + 30), (X1, ry0 + 30)], fill=L.LINEA, width=1)
    d.rectangle([X0, ry0 + 28, X0 + 160, ry0 + 31], fill=L.COBRE)
    mw = X1 - X0
    my0 = ry0 + 48
    mh = max(380, y_ficha - 30 - 70 - my0)
    o, s_, e, n = c["oeste"], c["sur"], c["este"], c["norte"]
    try:
        img, mr = L.satelite(o, s_, e, n, mw, mh, margen=0.25)
    except Exception:  # noqa: BLE001  sin Esri: fondo liso
        img, mr = Image.new("RGBA", (mw, mh), (226, 230, 235, 255)), L.Marco(o, s_, e, n, mw, mh, margen=0.25)
    dm = ImageDraw.Draw(img, "RGBA")
    leyenda = []
    for g in (p.get("concesiones") or [])[:1]:
        try:
            for pol in L._poligonos(shape(g["geometria"])):
                pts = [mr.geo_px(x, y_) for x, y_ in pol.exterior.coords]
                dm.line(pts, fill=(0, 0, 0, 255), width=8, joint="curve")
                dm.line(pts, fill=L.COLOR_CONC_SEL + (255,), width=4, joint="curve")
            leyenda.append(f"concesión {g.get('nombre') or g.get('codigo')} en cian")
        except Exception:  # noqa: BLE001
            pass
    for pt in (p.get("petitorios") or [])[:3]:
        vs = pt.get("vertices") or []
        if len(vs) >= 3:
            tr = L._utm_a_geo(int(pt.get("zona") or zona))
            pts = [mr.geo_px(*tr.transform(v["este"], v["norte"])) for v in vs]
            col = L.COLOR_PET_PROPIO if pt.get("propio") else L.COLOR_PETITORIO
            dm.line(pts + [pts[0]], fill=(0, 0, 0, 255), width=8, joint="curve")
            dm.line(pts + [pts[0]], fill=col + (255,), width=4, joint="curve")
    if p.get("petitorios"):
        leyenda.append("petitorio en naranja" if any(x.get("propio") for x in p["petitorios"]) else "petitorios propuestos en magenta")
    area = [mr.geo_px(x, y_) for x, y_ in L._contorno_area(c, o, s_, e, n)]
    dm.line(area + [area[0]], fill=(0, 0, 0, 255), width=9, joint="curve")
    dm.line(area + [area[0]], fill=L.COBRE + (255,), width=5, joint="curve")
    pr = L.punto_ruta(p)                                       # punto de destino de la ruta (27/12/2026)
    if pr:
        x_, y_ = mr.geo_px(pr["lon"], pr["lat"])
        if 14 <= x_ <= mw - 14 and 14 <= y_ <= mh - 14:
            L.dibujar_punto_ruta(dm, x_, y_, r=13)
            leyenda.append("punto de destino de la ruta en verde")
    nx, ny = mw - 56, 30                                       # norte
    dm.polygon([(nx, ny), (nx - 16, ny + 42), (nx, ny + 32), (nx + 16, ny + 42)], fill=(255, 255, 255, 235), outline=(0, 0, 0, 255))
    dm.text((nx, ny + 60), "N", font=L._fuente(22, True), fill=(255, 255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0, 255))
    lam.paste(img.convert("RGB"), (X0, my0))
    d.rectangle([X0 - 1, my0 - 1, X0 + mw, my0 + mh], outline=L.TINTA, width=2)
    bw = 230                                                    # ubicación en el Perú (recuadro sobre la imagen)
    bh = min(300, mh - 40)
    bx, by = X0 + 18, my0 + mh - bh - 18
    d.rectangle([bx, by, bx + bw, by + bh], fill=L.BLANCO, outline=L.TINTA, width=2)
    d.text((bx + bw / 2, by + 18), "UBICACIÓN", font=L._fuente(14, True), fill=L.TINTA_S, anchor="mm")
    L.mapa_peru(d, bx + 12, by + 34, bw - 24, bh - 46, la, lo)
    pie = ("Figura 1. Área de estudio (borde cobre) sobre imagen satelital Esri World Imagery"
           + ("; " + "; ".join(leyenda) if leyenda else "") + ". Recuadro: ubicación en el Perú.")
    for i, t in enumerate(L._envolver(pie, L._oblicua(16), mw, d)[:2]):
        d.text((X0, my0 + mh + 14 + 22 * i), t, font=L._oblicua(16), fill=L.GRIS)
    # ficha
    d.line([(X0, y_ficha - 22), (X1, y_ficha - 22)], fill=L.LINEA, width=1)
    colw = (mw - 30) // 2
    for i, (k, v) in enumerate(filas):
        x = X0 + (i % 2) * (colw + 30)
        yy = y_ficha + (i // 2) * 66
        d.text((x, yy), k.upper(), font=L._fuente(14, True), fill=L.COBRE_O, anchor="lt")
        d.text((x, yy + 22), L._cortar(d, v, L._fuente(20), colw - 6), font=L._fuente(20), fill=L.TINTA, anchor="lt")
    nota = ("Información referencial elaborada con datos públicos (INGEMMET, ESA Copernicus, IGN, OpenStreetMap). No reemplaza "
            "la verificación de campo, el muestreo ni la consulta oficial en INGEMMET.")
    d.line([(X0, y_nota - 14), (X1, y_nota - 14)], fill=L.LINEA, width=1)
    for i, t in enumerate(L._envolver(nota, L._fuente(14), mw, d)[:2]):
        d.text((X0, y_nota + 19 * i), t, font=L._fuente(14), fill=L.GRIS)
    cap = L.captura_activa()
    if cap is not None:          # informe en Word: el texto de la portada y la imagen del área de estudio
        cap.append({"tipo": "portada", "titulo": titulo, "area": _area_txt(c), "lugar": f"{lug} · Perú" if lug else "Perú",
                    "filas": filas, "pie": pie, "nota": nota,
                    "imagen": lam.crop((X0 - 1, my0 - 1, X0 + mw + 1, my0 + mh + 1))})
        return b""
    return L.png_con_texto([lam], [anot])


# ------------------------------------------------------------------ RESUMEN E ÍNDICE
def resumen(p: dict) -> bytes:
    c = p["celda"]
    b = _base(p)
    ex = p.get("extra") or {}
    im = p.get("imagen") or {}
    L_ = p.get("libres") or {}
    pl = p.get("prioridad") or {}
    pn = p.get("prioridad_ndvi") or {}
    restr = p.get("restricciones") or []
    geo = _geo(p)
    hc = _ha_clase(p)
    ha_area = float(p.get("ha_celda") or 0)
    materia = _minus(p.get("materia") or "arena silícea")
    area = laminas.nombre_area(c)
    par1 = [f"Se evaluó la {area} ({_ha_txt(ha_area)}; {b['_lugar']}) como fuente de {materia}"
            + (f" para {p['empresa']}" if p.get("empresa") else "") + "."]
    fuentes = [f"la carta geológica de INGEMMET a escala {_carta_txt(p)}"]
    if im.get("fecha"):
        fuentes.append(f"una imagen Sentinel-2 L2A del {im['fecha']} (índices NDVI, BSI, anomalías ferruginosas y arcillas)")
    fuentes += ["el catastro minero y las áreas reservadas consultados en vivo", "la cobertura del suelo",
                "el modelo de elevación Copernicus GLO-30", "la lectura automática de boletines de INGEMMET, tesis y artículos"]
    par1.append("El estudio integró " + ", ".join(fuentes[:-1]) + " y " + fuentes[-1] + ".")
    if geo:
        top = ", ".join(f"{_corto(u['unidad'])} ({_ha_txt(u['ha'])})" for u in geo[:2])
        par1.append(f"La carta registra {len(geo)} unidad{'es' if len(geo) != 1 else ''} de interés: {_ha_txt(hc['A'])} de clase A, "
                    f"{_ha_txt(hc['B'])} de clase B y {_ha_txt(hc['C'])} de clase C (por verificar); las de mayor extensión son {top}.")
    par2 = []
    if pl:
        f_ = _filtros(p)
        txt = (f"Al retener solo los píxeles de las unidades elegidas que cumplen a la vez {f_} (percentiles dentro de cada "
               f"unidad) y descontar las áreas protegidas, la Prioridad libre suma {_ha_txt(pl.get('libre'))} libres y "
               f"{_ha_txt(pl.get('negociable'))} dentro de concesiones tituladas o en trámite")
        mejor = pl.get("mejor")
        par2.append(txt + (f"; la unidad con más superficie libre es {_corto(mejor['unidad'])} ({_ha_txt(mejor['ha'])})." if mejor else "."))
    if pn:
        otros_ = [x[3] for x in _activos(p) if x[0] != "ndvi"] or ["el hierro"]
        par2.append(f"Sin descontar {_y(otros_, 'ni')} (geología + NDVI) la superficie libre llega a {_ha_txt(pn.get('libre'))}.")
    if restr:
        tot = sum(float(r.get("pct") or 0) for r in restr)
        par2.append(f"Las áreas protegidas o restringidas ocupan el {_num(tot)} % del área: "
                    + "; ".join(r["nombre"] for r in restr[:3]) + ".")
    else:
        par2.append("No hay áreas protegidas dentro del área.")
    if L_:
        par2.append(f"{L_.get('n_concesiones', 0)} derechos mineros cubren el {_num(L_.get('concesiones_pct') or 0)} % del área y el "
                    f"{_num(L_.get('util_pct') or L_.get('libre_pct') or 0)} % es libre y utilizable.")
    if p.get("ruta_km"):
        par2.append(f"La planta está a {_num(p['ruta_km'], 0)} km por carretera ({_num(p.get('ruta_pista') or 0, 0)} km asfaltados y "
                    f"{_num(p.get('ruta_trocha') or 0, 0)} km de trocha).")
    elif ex.get("km_fabrica"):
        par2.append(f"La planta está a ≈ {ex['km_fabrica']} km en línea recta.")
    pets = p.get("petitorios") or []
    if pets:
        x = pets[0]
        nc = len(x.get("cuadriculas") or [])
        par2.append(f"{'El petitorio del usuario' if x.get('propio') else 'El petitorio propuesto P1'} reúne {nc} cuadrícula"
                    f"{'s' if nc != 1 else ''} de 100 ha con {_ha_txt(float(x.get('libre') or 0) + float(x.get('libreR') or 0))} libres.")
    try:
        loc = _locales(p)
    except Exception:  # noqa: BLE001 (sin el ranking local el resumen sale igual)
        loc = None
    f0, n_pt = None, 0
    if loc and loc["filas"]:
        f0 = min(loc["filas"], key=lambda f: f.get("puesto") or 10 ** 9)
        n_pt = len(loc["puntos"]) + loc["resto"]
        par2.append(f"En el ranking por estudios locales (documentos a ≤ {_num(loc['radio'], 0)} km de la planta), la cuadrícula "
                    f"{f0['codigo']} ocupa el puesto {f0.get('puesto', '—')} de {f0.get('total', '—')} (nivel "
                    f"«{f0.get('nivel', '—')}»)" + (f", con {n_pt} punto{'s' if n_pt != 1 else ''} con coordenadas "
                                                   "descritos por esos estudios." if n_pt else "."))
    par2.append("Los resultados son referenciales: los índices satelitales son relativos al área y deben confirmarse con muestreo, "
                f"análisis químico ({QUIMICA.get(_material(p), 'óxidos mayores')}) y la verificación "
                "del catastro en INGEMMET.")
    lug = laminas.lugar(*_centro(c))
    claves = [materia, "vidrio flotado" if _material(p) in NOMBRE_MAT else "", "prospección", "Sentinel-2", "teledetección", "catastro minero",
              lug["departamento"] if lug["departamento"] != "—" else "", "INGEMMET"]
    cifras = [["Área evaluada", _ha_txt(ha_area)],
              ["Zonas de interés A · B · C", f"{_num(hc['A'], 0)} · {_num(hc['B'], 0)} · {_num(hc['C'], 0)} ha"]]
    if pl:
        cifras.append(["Prioridad libre", f"{_ha_txt(pl.get('libre'))} libres · {_ha_txt(pl.get('negociable'))} en concesión"])
    if im.get("fecha"):
        cifras.append(["Toma Sentinel-2", f"{im['fecha']} · {_pct(im.get('nubes'))} % de nubes"])
    if f0:
        cifras.append(["Estudios locales (≤ 300 km)", f"puesto {f0.get('puesto', '—')} de {f0.get('total', '—')} · nivel "
                       f"{f0.get('nivel', '—')}" + (f" · {n_pt} punto{'s' if n_pt != 1 else ''}" if n_pt else "")])
    cifras.append(["Distancia a la planta", f"{_num(p['ruta_km'], 0)} km por carretera" if p.get("ruta_km")
                   else f"≈ {ex.get('km_fabrica', '—')} km en línea recta"])
    secc = [{"titulo": "Resumen", "recuadro": True, "parrafos": [" ".join(par1), " ".join(par2)]},
            {"titulo": "Palabras clave", "parrafos": ["; ".join(x for x in claves if x) + "."]},
            {"titulo": "Cifras principales", "datos": cifras},
            {"titulo": "Índice", "nueva_pagina": True, "indice": p.get("indice") or []}]
    return laminas.pagina_texto({**b, "titulo": "Resumen e índice", "capitulo": {},
                                 "fuente": "INGEMMET · ESA Copernicus · IGN", "secciones": secc})


# ------------------------------------------------------------------ 1. INTRODUCCIÓN
def introduccion(p: dict) -> bytes:
    import relieve
    c = p["celda"]
    b = _base(p)
    ex = p.get("extra") or {}
    materia = _minus(p.get("materia") or "arena silícea")
    la, lo = _centro(c)
    zona = b["_zona"]
    E, N = _utm(la, lo, zona)
    lug = laminas.lugar(la, lo)
    ha_area = float(p.get("ha_celda") or 0)
    cons = p.get("concesiones") or []
    if _es_conc(c):
        cn = cons[0] if cons else {}
        obj = (f"Evaluar la concesión {c['nombre']}" + (f" (código {_cod_conc(c)}" + (f", {cn['estado']}" if cn.get("estado") else "") + ")"
               if _cod_conc(c) else "") + f" como fuente de {materia}")
    else:
        obj = f"Evaluar la cuadrícula 1:25 000 {c['codigo']} como fuente de {materia}"
    obj += (f" para la planta de {p['empresa']} en San Vicente de Cañete" if p.get("empresa") else "") + (
        ", integrando la geología de INGEMMET, la teledetección Sentinel-2, la condición legal del terreno (catastro minero y "
        "áreas reservadas), el relieve, el acceso y los antecedentes bibliográficos, para delimitar las áreas libres más "
        "favorables y orientar el trabajo de campo y un eventual petitorio.")
    prov = f"la provincia de {lug['provincia']}, " if lug["provincia"] != "—" else ""
    ubic = (f"El área se ubica en {prov}departamento de {lug['departamento']}, en la hoja {p.get('hoja100') or '—'} de la Carta "
            f"Nacional 1:100 000 (IGN)" + (f", cuadrícula 1:25 000 {c['base']}" if c.get("base") else "")
            + f". Su centro está en {abs(la):.5f}° S, {abs(lo):.5f}° O (UTM WGS 84 zona {zona} S: {E:.0f} E, {N:.0f} N) y "
            f"abarca {_ha_txt(ha_area)}.")
    if p.get("ruta_km"):
        acc = (f"Desde la planta de San Vicente de Cañete (≈ {ex.get('km_fabrica', '—')} km en línea recta) se llega por "
               f"{_num(p['ruta_km'], 0)} km de carretera: {_num(p.get('ruta_pista') or 0, 0)} km asfaltados y "
               f"{_num(p.get('ruta_trocha') or 0, 0)} km de trocha (OpenStreetMap, ruta calculada con Valhalla)."
               + (f" Camión: {p['ruta_camion']}" if p.get("ruta_camion") else ""))
    else:
        acc = f"La planta de San Vicente de Cañete está a ≈ {ex.get('km_fabrica', '—')} km en línea recta."
    datos = [["Área", _area_txt(c)], ["Hoja 1:100 000 (IGN)", p.get("hoja100") or "—"],
             ["Límites norte · sur", f"{laminas.gms(c['norte'], True)} · {laminas.gms(c['sur'], True)}"],
             ["Límites oeste · este", f"{laminas.gms(c['oeste'], False)} · {laminas.gms(c['este'], False)}"],
             ["Centro (WGS 84)", f"{la:.5f}°, {lo:.5f}°"], ["Centro UTM", f"{E:.0f} E · {N:.0f} N · zona {zona} S"],
             ["Superficie", _ha_txt(ha_area)]]
    try:
        import numpy as _np
        z, _ = relieve.dem(c["sur"], c["oeste"], c["norte"], c["este"])
        datos.append(["Altitud (Copernicus DEM)", f"{_num(float(_np.nanmin(z)), 0)} a {_num(float(_np.nanmax(z)), 0)} m s. n. m."])
    except Exception:  # noqa: BLE001
        pass
    datos.append(["Distancia a la planta", f"{_num(p['ruta_km'], 0)} km por carretera" if p.get("ruta_km")
                  else f"≈ {ex.get('km_fabrica', '—')} km en línea recta"])
    geo = _geo(p)
    tot = sum(float(u.get("ha") or 0) for u in geo) or 1
    marco = (f"La carta geológica de INGEMMET ({_carta_txt(p)}) registra en el área {len(geo)} unidad"
             f"{'es' if len(geo) != 1 else ''} con interés para {materia}. La clase resume la lectura de la litología y la "
             "descripción de cada polígono: A = depósito o roca principal de la materia prima; B = roca o formación de interés; "
             "C = mención secundaria, por verificar en campo.") if geo else "La carta geológica no registra unidades de interés en el área."
    elegidas = ex.get("unidades_elegidas") or []
    secc = [{"titulo": "Objetivo", "parrafos": [obj]},
            {"titulo": "Ubicación y acceso", "parrafos": [ubic, acc]},
            {"titulo": "Datos del área de estudio", "datos": datos},
            {"titulo": "Marco geológico", "nueva_columna": True,
             "parrafos": [marco] + ([f"Para la Prioridad libre se eligieron: {', '.join(_corto(u) for u in elegidas)}."] if elegidas else []),
             **({"tabla": {"cab": ["Unidad", "Carta", "Clase", "Área", "%"], "anchos": [0.44, 0.14, 0.12, 0.18, 0.12],
                           "filas": [[_corto(u["unidad"]), "1:50 000" if u.get("escala") != "100K" else "1:100 000", u.get("clase") or "—",
                                      _ha_txt(u["ha"]), _num(100 * float(u["ha"]) / tot)] for u in geo[:12]],
                           "nota": "Área de cada unidad dentro del área analizada (polígonos de la carta recortados)."}} if geo else {})},
            {"titulo": "Alcance y limitaciones",
             "vinetas": ["Información secundaria|: el estudio usa datos públicos; no incluye muestreo ni análisis de laboratorio.",
                         "Índices satelitales|: son relativos al área (percentiles); indican limpieza superficial, no contenido químico.",
                         f"Catastro|: cambia a diario; las cifras corresponden a la consulta del {date.today():%d/%m/%Y}.",
                         "Escala|: la carta geológica generaliza los contactos; los límites pueden diferir decenas de metros en campo.",
                         "Distancias|: en línea recta salvo indicación; tiempos y estado de las vías son referenciales."]}]
    return laminas.pagina_texto({**b, "titulo": "Introducción", "fuente": "INGEMMET · IGN · Copernicus DEM",
                                 "secciones": secc})


# ------------------------------------------------------------------ 2. MATERIALES Y MÉTODOS
def _metodo_perfil(pf: dict) -> str:
    """Cómo se construyó el perfil geológico A–A' (backend/perfil.py, método de PerfilGeo)."""
    donde = ""
    try:
        import perfil as perfil_
        lin = perfil_.Linea(pf["linea"])
        donde = f" (azimut {perfil_.cuadrante(lin.az)}, {lin.L / 1000:.2f} km)".replace(".", ",")
    except Exception:  # noqa: BLE001
        pass
    corr = f"{float(pf.get('corredor') or 1500) / 1000:g}".replace(".", ",")
    ev = float(pf.get("ev") or 1)
    evt = f"{ev:g}".replace(".", ",")
    exag = (f" El corte se dibujó con exageración vertical ×{evt}: los buzamientos se ven más empinados que en la realidad."
            if ev > 1 else " El corte se dibujó sin exageración vertical (escalas iguales).")
    return (f"La sección se construyó a lo largo de la línea A–A' trazada por el usuario{donde}, sobre el relieve Copernicus "
            "DEM 30 m y la carta geológica de INGEMMET (1:50 000; 1:100 000 donde no hay hoja 1:50 000). Las medidas de rumbo "
            f"y buzamiento de la carta a ≤ {corr} km de la línea se proyectan a ella siguiendo su rumbo (en perpendicular si el "
            "rumbo es casi paralelo al perfil) y se convierten en buzamiento aparente: tan δa = tan δ · |cos(α − β)|, con δ el "
            "buzamiento real, α la dirección de buzamiento y β el azimut del perfil (Ragan, 2009). Las rocas sedimentarias y "
            "metamórficas se prolongan en profundidad como pliegue similar, con el orden estratigráfico y los espesores de la "
            "carta; las fallas, como planos con el buzamiento típico de su tipo y el sentido que indica la carta; los intrusivos, "
            "como cuerpos de borde irregular que se ensanchan en profundidad, con apófisis y aureola de contacto. Lo que no "
            "tiene datos se extrapola con la columna (tono claro). Es una construcción preliminar que se verifica en campo "
            "(Groshong, 2006)." + exag)


def metodos(p: dict) -> bytes:
    b = _base(p)
    ex = p.get("extra") or {}
    im = p.get("imagen") or {}
    hoy = f"{date.today():%d/%m/%Y}"
    sin_sat = bool(ex.get("sin_satelite")) or not im.get("fecha")
    fuentes = [["Geología", "INGEMMET · GEOCATMIN (geología integrada)", _carta_txt(p), f"consulta {hoy}"]]
    if not sin_sat:
        fuentes.append(["Imagen satelital", f"Sentinel-2 L2A · {ex.get('fuente_s2') or 'ESA Copernicus'}", "10–20 m", im.get("fecha") or "—"])
    em = ex.get("emit") or {}
    if em:
        fuentes.append(["Minerales (espectrometría)", "NASA EMIT L2B MIN v002 (LP DAAC)", "60 m", em.get("fecha") or "—"])
    fuentes += [["Catastro minero", "INGEMMET · GEOCATMIN", "vectorial", f"en vivo, {hoy}"],
                ["Áreas reservadas", "INGEMMET · SERNANP · SERFOR", "vectorial", f"en vivo, {hoy}"],
                ["Cobertura del suelo", "Esri Land Cover / ESA WorldCover", "10 m", "último año"],
                ["Relieve", "Copernicus DEM GLO-30 (ESA)", "30 m", "2021"],
                ["Carta Nacional", "IGN (servicio de INGEMMET)", "1:100 000", "2011"],
                ["Vías y rutas", "OpenStreetMap · Valhalla", "vectorial", hoy],
                ["Bibliografía", "Boletines de INGEMMET, tesis y artículos", "texto y OCR", "biblioteca local"]]
    if _material(p) != SILICE and not _propia(p):
        fuentes.append(["Química de muestras", "INGEMMET (estudios de rocas y minerales industriales) y tablas de boletines",
                        "puntual", "a ≤ 10 km"])
    con_locales = _material(p) in _MAT_LOCAL and not _propia(p)
    if con_locales:
        fuentes.append(["Estudios locales", "INGEMMET (boletines, Serie L, informes técnicos) y estudios de la biblioteca",
                        "puntual (lugar del texto)", "a ≤ 300 km de la planta"])
    pf = ex.get("perfil") or {}
    if pf.get("linea"):
        fuentes.append(["Estructuras (perfil)", "INGEMMET · carta 1:50 000: rumbo y buzamiento, fallas y pliegues", "1:50 000",
                        f"consulta {hoy}"])
    secc = [{"titulo": "Fuentes de información",
             "tabla": {"cab": ["Información", "Fuente", "Escala", "Fecha"], "anchos": [0.22, 0.42, 0.16, 0.20], "filas": fuentes}},
            {"titulo": "Clasificación geológica",
             "parrafos": ["Cada polígono de la carta se clasifica leyendo su litología y su descripción completa: A = depósito o roca "
                          "principal de la materia prima; B = roca o formación de interés; C = mención secundaria. "
                          + ("Las rocas ígneas o volcánicas bajan la clase. " if _material(p) == SILICE else
                             "Las rocas que la descartan (volcánicas o máficas, según la materia prima) bajan la clase. ")
                          + "Donde no hay hoja 1:50 000 se usa la 1:100 000, recortada al hueco y sin superponerse. "
                          + (LECTURA_METODO.get(_material(p)) or _metodo_propio(p))]}]
    if not sin_sat:
        secc.append({"titulo": "Procesamiento de la imagen Sentinel-2",
                     "parrafos": [f"Se eligió automáticamente la toma del {im.get('fecha')} ({_pct(im.get('nubes'))} % de nubes en el área), "
                                  "priorizando la época seca (junio–octubre), sin nubes y con la menor vegetación. Los índices se calculan "
                                  "con reflectancias L2A y se expresan como percentil (0–100) dentro de cada unidad elegida: son relativos "
                                  "y miden limpieza superficial, no composición química."],
                     "vinetas": ["NDVI|: (B8 − B4) / (B8 + B4): vegetación (Rouse et al., 1974).",
                                 "BSI|: ((B11 + B4) − (B8 + B2)) / ((B11 + B4) + (B8 + B2)): suelo y roca desnuda (Rikimaru et al., 2002).",
                                 "Anomalía ferruginosa|: rango(B4/B2 + B4/B3) + rango(B11/B8A): óxidos férricos y minerales ferrosos (van der Meer et al., 2014).",
                                 "Arcillas|: B11/B12: absorción a 2,2 µm de arcillas, micas y sulfatos."
                                 + (f" {_nota_arcilla(p)}" if _nota_arcilla(p) else "")
                                 + (f" {_aviso_b12(p)}" if _aviso_b12(p) else "")]})
    if em:
        secc.append({"titulo": "Minerales superficiales con EMIT (NASA)",
                     "parrafos": [f"Se usó el producto EMIT L2B «Estimated Mineral Identification» de la toma del {em.get('fecha') or '—'} "
                                  f"({_pct(em.get('nubes'))} % de nubes en la escena): espectrómetro de 285 bandas (0,38–2,5 µm) en la "
                                  "Estación Espacial Internacional que identifica, por píxel de 60 m, el mineral dominante en superficie "
                                  "comparando su espectro con una biblioteca de 312 referencias (Tetracorder; Clark et al., 2003). Da dos "
                                  "resultados independientes: grupo 1 (≈ 1 µm: óxidos de hierro y Fe²⁺) y grupo 2 (≈ 2 µm: carbonatos, "
                                  "arcillas, micas y sulfatos). "
                                  + ("Las cifras se calcularon solo dentro del polígono de la concesión, pesando cada píxel por la parte "
                                     "que cae dentro, y por unidad geológica. " if em.get("area") == "poligono"
                                     else "Las cifras se calcularon por unidad geológica dentro del área. ")
                                  + "La NASA valida diez minerales (calcita, dolomita, clorita, vermiculita, goethita, hematita, yeso, "
                                    "caolinita, illita/moscovita y montmorillonita); el cuarzo no tiene absorciones en ese rango y la "
                                    "vegetación y las nubes tapan la señal."]})
    if pf.get("linea"):
        secc.append({"titulo": "Perfil geológico A–A'", "parrafos": [_metodo_perfil(pf)]})
    if ex.get("contacto"):
        secc.append({"titulo": "Contacto con rocas ígneas más jóvenes", "parrafos": [METODO_CONTACTO]})
    if ex.get("campo"):
        secc.append({"titulo": "Observaciones de campo", "parrafos": [METODO_CAMPO]})
    secc.append({"titulo": "Condición legal y uso del suelo", "nueva_columna": True,
                 "parrafos": ["El catastro minero (titulados, en trámite, extinguidos) y las áreas reservadas se consultan en vivo en "
                              "GEOCATMIN. Las áreas prohibidas (ANP de uso indirecto, zonas arqueológicas, defensa…) se excluyen; las "
                              "restringidas (ANP de uso directo, amortiguamiento, fajas marginales…) se muestran aparte porque requieren "
                              "permiso. Lo libre se descuenta además de cultivos, centros poblados, vías y ríos (cobertura del suelo y "
                              "cartografía base) para obtener lo utilizable para cantera."]})
    secc.append({"titulo": "Prioridad libre", "recuadro": True,
                 "parrafos": ["Prioridad libre = unidades geológicas elegidas ∩ "
                              + (f"{_filtros(p)} (percentiles dentro de cada unidad, filtro modal 3 × 3)" if not sin_sat
                                 else "áreas libres (sin Sentinel-2: no descuenta hierro ni arcillas)")
                              + " − áreas prohibidas. El resultado se clasifica por color: libre y utilizable, en concesión titulada o en "
                                "trámite (negociable), libre pero no apto (chacra, poblado, vía, río), sobre derecho extinguido y "
                                "libre o en concesión dentro de un área restringida."]})
    secc.append({"titulo": "Revisión bibliográfica",
                 "parrafos": ["Los boletines de INGEMMET, tesis y artículos de la biblioteca se leen con su capa de texto y, en las páginas "
                              "escaneadas, con OCR. Para cada unidad se buscan las páginas que la nombran dentro de los documentos que "
                              "cubren el área; en los regionales solo cuentan las citas que nombran una localidad a ≤ 15 km. Si dos "
                              "documentos describen el mismo lugar, se toma el más reciente."]
                 + (["Además se lee todo el texto de los documentos a ≤ 300 km de la planta (boletines, cartas 1:50 000 de la "
                     "Serie L, informes técnicos de INGEMMET y estudios locales) buscando palabras clave de la materia prima, con "
                     "lo que las sube (color, pureza, potencia) y lo que las baja (hierro, intercalaciones, alteración). Cada "
                     "mención se ubica en el punto que da el documento —el lugar que nombra, el punto de estudio del informe "
                     "técnico o las coordenadas UTM del texto— y se compara con la unidad de la carta en ese punto; se mantiene "
                     "aunque no coincida. Con esas menciones se arma el ranking por estudios locales."] if con_locales else [])})
    secc.append({"titulo": "Coordenadas, petitorio y acceso",
                 "parrafos": ["Las coordenadas se dan en UTM WGS 84 (zona de la cuadrícula) y en grados decimales, calculadas con pyproj. "
                              "Las cuadrículas de 100 ha siguen la grilla del catastro minero (1 km UTM). La ruta desde la planta se "
                              "calcula sobre OpenStreetMap con Valhalla y se clasifica por tramos (asfaltado, trocha, a pie)."]})
    return laminas.pagina_texto({**b, "titulo": "Materiales y métodos", "fuente": "INGEMMET · ESA Copernicus · OpenStreetMap",
                                 "secciones": secc})


# ------------------------------------------------------------------ REFERENCIAS
def _docs_citados(p: dict) -> list[str]:
    """Documentos de la biblioteca citados en el informe de esta área (antecedentes, evidencia por unidad, figuras),
    según la materia prima: la sílice suma los boletines de las unidades supermaduras; las demás, los de su propia
    evidencia y de su química (27/12/2026)."""
    import evidencia_bib
    c = p["celda"]
    cod = _cod(c)
    mat = _material(p)
    nombres = _nombres_unidades(p)
    usados: set[str] = set()
    if mat == SILICE:
        try:                     # solo las citas de ESTE lugar y la química cercana de las unidades analizadas
            for x in _silice_local(p)["unidades"]:
                usados.update(ci["bol"] for ci in x["citas"][:3])
                usados.update(_bol_de(q.get("fuente")) for q in x["quimica"][:12])
        except Exception:  # noqa: BLE001
            pass
        try:
            evid = evidencia_bib._json().get(cod) or {}
            sel = [u.get("nombre") for u in p.get("unidades") or [] if u.get("nombre")]
            if sel:              # solo las unidades analizadas, como en la página de antecedentes
                evid = {u: e for u, e in ((u, evidencia_bib.para_unidad(cod, u)) for u in sel) if e}
            for _, e in sorted(evid.items(), key=lambda kv: (_orden_cita(kv[1]), -kv[1]["n_paginas"]))[:5]:
                usados |= _docs_ev(e)
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            for n in nombres[:6]:
                usados |= _docs_ev(evidencia_bib.para_unidad_materia(cod, n, mat))
            for q in (_fila_materia(p) or {}).get("quimica") or []:
                usados |= _docs_quimica(q)
        except Exception:  # noqa: BLE001
            pass
    try:
        for f in evidencia_bib.figuras(cod, mat, nombres or None, maximo=6):
            usados.add(f["codigo"])
    except Exception:  # noqa: BLE001
        pass
    try:                         # los estudios locales que la página de antecedentes cita (31/12/2026)
        usados |= set((_locales(p) or {}).get("usados") or ())
    except Exception:  # noqa: BLE001
        pass
    return sorted(x for x in usados if x)


def _ref_doc(cod: str, meta: dict | None = None) -> str:
    """Referencia de un documento de la biblioteca: datos de supermaduras.json, del catálogo de INGEMMET o del índice;
    `meta` = título y año del índice de fuentes (los trae el ranking por estudios locales: en el servidor sin biblioteca
    es lo único que hay). Los informes técnicos («A6964») y la Serie L 1:50 000 («41-SL») con su nombre."""
    import json as _json
    import re as _re

    import supermaduras as sm
    B = (sm.datos() or {}).get("boletines", {})
    meta = meta or {}
    serie = cod.rsplit("-", 1)[-1] if "-" in cod else ""
    nserie = {"A": "Serie A: Carta Geológica Nacional", "B": "Serie B: Geología Económica", "C": "Serie C: Geodinámica",
              "D": "Serie D: Estudios Regionales", "SL": "Serie L: Carta Geológica Nacional 1:50 000"}.get(serie, "")
    if cod in B:
        x = B[cod]
        return (f"{x.get('autores') or 'INGEMMET'} ({x.get('anio') or _anio_doc(cod) or 's. f.'}). {x.get('titulo', '').rstrip('.')}. "
                f"INGEMMET, Boletín {cod}" + (f", {nserie}" if nserie else "") + ".")
    titulo, anio = "", None
    try:
        import biblioteca
        if biblioteca.DB.exists():
            import sqlite3
            con = sqlite3.connect(biblioteca.DB)
            r = con.execute("SELECT titulo FROM boletines WHERE codigo = ?", (cod,)).fetchone()
            titulo = (r[0] if r else "") or ""
            anio = biblioteca.anio(con, cod)
            con.close()
    except Exception:  # noqa: BLE001
        pass
    if not titulo:
        try:
            ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "catalogo_boletines.json")
            cat = _json.load(open(ruta, encoding="utf-8"))
            x = next((a for a in cat if a.get("codigo") == cod), None)
            if x:
                t = _re.sub(r",?\s*BOL\.?\s*[\w-]+\s*$", "", x.get("titulo", ""), flags=_re.I)
                t = " ".join(t.split()).title()
                for w in (" De ", " Del ", " La ", " Las ", " Los ", " Y ", " En ", " E "):
                    t = t.replace(w, w.lower())
                titulo = t.replace("Boletin", "Boletín")
        except Exception:  # noqa: BLE001
            pass
    titulo = _titulo_doc(titulo or meta.get("titulo") or "")
    anio = anio or meta.get("anio")
    if serie == "L":
        return f"{titulo or 'Estudio local'} ({anio or 's. f.'}). Documento {cod} de la biblioteca (tesis o artículo)."
    if _re.match(r"^A\d{4}$", cod):
        return f"INGEMMET ({anio or 's. f.'}). {titulo or 'Informe técnico'}. Informe técnico {cod}."
    return f"INGEMMET ({anio or 's. f.'}). {titulo or 'Boletín ' + cod}. Boletín {cod}" + (f", {nserie}" if nserie else "") + "."


def referencias(p: dict) -> bytes:
    b = _base(p)
    im = p.get("imagen") or {}
    anio = date.today().year
    hoy = f"{date.today():%d/%m/%Y}"
    datos = sorted([
        f"European Space Agency. (2021). Copernicus DEM: Global Digital Elevation Model (GLO-30). https://doi.org/10.5270/ESA-c5d3d65",
        f"European Space Agency. ({anio}). Sentinel-2 MSI Level-2A" + (f", toma del {im['fecha']}" if im.get("fecha") else "")
        + ". Copernicus Data Space Ecosystem. https://dataspace.copernicus.eu",
        f"Esri. ({anio}). World Imagery y World Hillshade [servicios de mapas]. https://www.arcgis.com",
        f"Instituto Geográfico Nacional. (2011). Carta Nacional 1:100 000" + (f", hoja {p['hoja100']}" if p.get("hoja100") else "")
        + " [escaneada y georreferenciada por INGEMMET, SERV_CARTA_IGN].",
        f"INGEMMET. ({anio}). GEOCATMIN: geología integrada 1:50 000 y 1:100 000, catastro minero y áreas reservadas "
        f"[consulta del {hoy}]. https://geocatmin.ingemmet.gob.pe",
        f"OpenStreetMap contributors. ({anio}). OpenStreetMap [datos de vías, licencia ODbL]; ruta calculada con Valhalla. https://www.openstreetmap.org",
        "Karra, K., Kontgis, C., Statman-Weil, Z., Mazzariello, J. C., Mathis, M. y Brumby, S. P. (2021). Global land use/land "
        "cover with Sentinel 2 and deep learning. IGARSS 2021, 4704–4707.",
        "Zanaga, D., Van De Kerchove, R., Daems, D. et al. (2022). ESA WorldCover 10 m 2021 v200. https://doi.org/10.5281/zenodo.7254221",
        "Runfola, D. et al. (2020). geoBoundaries: A global database of political administrative boundaries. PLoS ONE, 15(4), e0231866.",
    ])
    metodos_ = [
        "Rikimaru, A., Roy, P. S. y Miyatake, S. (2002). Tropical forest cover density mapping. Tropical Ecology, 43(1), 39–47.",
        "Rouse, J. W., Haas, R. H., Schell, J. A. y Deering, D. W. (1974). Monitoring vegetation systems in the Great Plains with "
        "ERTS. Third ERTS Symposium, NASA SP-351, 309–317.",
        "van der Meer, F. D., van der Werff, H. M. A. y van Ruitenbeek, F. J. A. (2014). Potential of ESA's Sentinel-2 for geological "
        "applications. Remote Sensing of Environment, 148, 124–133.",
    ]
    em = (p.get("extra") or {}).get("emit") or {}
    if em:
        datos = sorted(datos + [
            "Green, R. O. et al. (2023). EMIT L2B Estimated Mineral Identification and Band Depth and Uncertainty 60 m V002"
            + (f", toma del {em['fecha']}" if em.get("fecha") else "")
            + ". NASA EOSDIS Land Processes DAAC. https://doi.org/10.5067/EMIT/EMITL2BMIN.002"])
        metodos_ = sorted(metodos_ + [
            "Clark, R. N., Swayze, G. A., Livo, K. E., Kokaly, R. F., Sutley, S. J., Dalton, J. B., McDougal, R. R. y Gent, C. A. "
            "(2003). Imaging spectroscopy: Earth and planetary remote sensing with the USGS Tetracorder and expert systems. "
            "Journal of Geophysical Research, 108(E12), 5131."])
    if ((p.get("extra") or {}).get("perfil") or {}).get("linea"):
        metodos_ = sorted(metodos_ + [
            "Groshong, R. H. (2006). 3-D Structural Geology: A Practical Guide to Quantitative Surface and Subsurface Map "
            "Interpretation (2.ª ed.). Berlín: Springer.",
            "Ragan, D. M. (2009). Structural Geology: An Introduction to Geometrical Techniques (4.ª ed.). Cambridge: "
            "Cambridge University Press."])
    if (p.get("extra") or {}).get("contacto"):
        metodos_ = sorted(metodos_ + REF_CONTACTO)
    norma = ["Decreto Supremo N.º 014-92-EM (1992). Texto Único Ordenado de la Ley General de Minería. Lima: Ministerio de Energía y Minas.",
             "Decreto Supremo N.º 020-2020-EM (2020). Reglamento de Procedimientos Mineros. Lima: Ministerio de Energía y Minas."]
    try:
        meta = (_locales(p) or {}).get("docs") or {}
    except Exception:  # noqa: BLE001
        meta = {}
    docs = [_ref_doc(k, meta.get(k)) for k in _docs_citados(p)]
    secc = [{"titulo": "Datos cartográficos y satelitales", "vinetas": datos},
            {"titulo": "Métodos e índices espectrales", "vinetas": metodos_},
            {"titulo": "Normativa", "vinetas": norma},
            {"titulo": "Boletines y documentos consultados", "nueva_columna": True,
             "vinetas": sorted(set(docs)) or ["No se citaron documentos de la biblioteca para esta área."]}]
    return laminas.pagina_texto({**b, "titulo": "Referencias", "fuente": "Biblioteca de Prospector RMI", "secciones": secc})


# ------------------------------------------------------------------ FICHA DE COORDENADAS
def _limpiar_vertices(utm: list[tuple], geo: list[tuple]) -> tuple[list, list]:
    """Quita vértices repetidos (< 5 cm) y alineados (a < 25 cm de la recta entre sus vecinos)."""
    import math
    u, g = [], []
    for a, b_ in zip(utm, geo):
        if u and math.dist(a, u[-1]) < 0.05:
            continue
        u.append(a)
        g.append(b_)
    if len(u) > 1 and math.dist(u[0], u[-1]) < 0.05:
        u, g = u[:-1], g[:-1]
    cambio = True
    while cambio and len(u) > 3:
        cambio = False
        for i in range(len(u)):
            p0, p1, p2 = u[i - 1], u[i], u[(i + 1) % len(u)]
            base = math.dist(p0, p2)
            if base < 1e-6:
                continue
            area2 = abs((p2[0] - p0[0]) * (p1[1] - p0[1]) - (p1[0] - p0[0]) * (p2[1] - p0[1]))
            if area2 / base < 0.25:
                del u[i], g[i]
                cambio = True
                break
    return u, g


def _fmt_m(v: float, enteros: bool) -> str:
    return f"{round(v):d}" if enteros else f"{v:.2f}"


def _plano(partes_geo: list[list[tuple]], color: tuple, ancho: int, alto: int, punto: dict | None = None) -> tuple:
    """Plano de ubicación del polígono: imagen satelital, grilla UTM rotulada, vértices numerados, norte y escala, con
    el punto de destino de la ruta (27/12/2026) si cae en el plano. Devuelve (imagen, ¿se dibujó el punto?)."""
    import math

    from PIL import ImageDraw
    L = laminas
    lons = [x for pt in partes_geo for x, _ in pt]
    lats = [y for pt in partes_geo for _, y in pt]
    if punto:          # cerca del polígono (hasta 1,5 veces su lado mayor): el plano se agranda para que se vea
        d_ = 1.5 * max(max(lons) - min(lons), max(lats) - min(lats), 0.005)
        if min(lons) - d_ <= punto["lon"] <= max(lons) + d_ and min(lats) - d_ <= punto["lat"] <= max(lats) + d_:
            lons, lats = lons + [punto["lon"]], lats + [punto["lat"]]
    img, mr = L.satelite(min(lons), min(lats), max(lons), max(lats), ancho, alto, margen=0.35)
    dm = ImageDraw.Draw(img, "RGBA")
    span = mr.X1 - mr.X0
    paso = next((s for s in (50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000) if span / s <= 6), 10000)
    f_g = L._fuente(13, True)
    for gx in range(int(math.ceil(mr.X0 / paso) * paso), int(mr.X1), paso):
        x = (gx - mr.X0) / span * ancho
        dm.line([(x, 0), (x, alto)], fill=(255, 255, 255, 110), width=1)
        if x + 4 + dm.textlength(f"{gx} E", font=f_g) < ancho - 84:            # sin cortarse ni tapar el norte
            dm.text((x + 4, 6), f"{gx} E", font=f_g, fill=(255, 255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0, 255))
    for gy in range(int(math.ceil(mr.Y0 / paso) * paso), int(mr.Y1), paso):
        y = (mr.Y1 - gy) / (mr.Y1 - mr.Y0) * alto
        dm.line([(0, y), (ancho, y)], fill=(255, 255, 255, 110), width=1)
        if 40 < y - 18 and y < alto - 8:                                         # sin pisar los rótulos «E» de arriba
            dm.text((6, y - 18), f"{gy} N", font=f_g, fill=(255, 255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0, 255))
    f_v = L._fuente(12, True)
    for pt in partes_geo:
        pts = [mr.geo_px(x, y) for x, y in pt]
        dm.line(pts + [pts[0]], fill=(0, 0, 0, 255), width=8, joint="curve")
        dm.line(pts + [pts[0]], fill=color + (255,), width=4, joint="curve")
        if len(pt) <= 40:
            for i, (x, y) in enumerate(pts, 1):
                dm.ellipse([x - 12, y - 12, x + 12, y + 12], fill=(255, 255, 255, 240), outline=color + (255,), width=2)
                dm.text((x, y), str(i), font=f_v, fill=(20, 24, 31, 255), anchor="mm")
    puesto = False
    if punto:
        x, y = mr.geo_px(punto["lon"], punto["lat"])
        if 14 <= x <= ancho - 14 and 14 <= y <= alto - 14:
            L.dibujar_punto_ruta(dm, x, y, r=12)
            puesto = True
    nx, ny = ancho - 44, 34
    dm.polygon([(nx, ny), (nx - 14, ny + 36), (nx, ny + 28), (nx + 14, ny + 36)], fill=(255, 255, 255, 235), outline=(0, 0, 0, 255))
    dm.text((nx, ny + 52), "N", font=L._fuente(20, True), fill=(255, 255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0, 255))
    largo = next((s for s in (50, 100, 200, 250, 500, 1000, 2000, 5000) if s / span * ancho >= ancho * 0.18), 5000)
    lpx = largo / span * ancho
    x0, y0 = ancho - lpx - 70, alto - 34                  # abajo a la DERECHA: no tapa los rótulos «N» del borde izquierdo
    dm.rectangle([x0 - 14, y0 - 26, x0 + lpx + 56, y0 + 18], fill=(255, 255, 255, 220))
    dm.rectangle([x0, y0, x0 + lpx, y0 + 8], fill=(20, 24, 31, 255))
    dm.text((x0, y0 - 4), "0", font=f_g, fill=(20, 24, 31, 255), anchor="ls")
    dm.text((x0 + lpx, y0 - 4), f"{largo} m" if largo < 1000 else f"{largo // 1000} km", font=f_g, fill=(20, 24, 31, 255), anchor="ms")
    return img.convert("RGB"), puesto


def _alto_secciones(secc: list[dict], colw: int) -> int:
    """Alto aproximado (px) que ocupan `secc` en una columna de `laminas.pagina_texto` (títulos, fichas y tablas)."""
    from PIL import Image, ImageDraw
    L = laminas
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    h = 0
    for s_ in secc:
        if s_.get("titulo"):
            h += 60
        for k, v in s_.get("datos") or []:
            lk = len(L._envolver(str(k).upper(), L._fuente(15, True), int(colw * 0.34) - 12, d)[:2])
            lv = len(L._envolver(str(v), L._serif(19), int(colw * 0.66) - 8, d)[:4])
            h += max(lk * 22, lv * 27) + 14
        if s_.get("datos"):
            h += 16
        tb = s_.get("tabla")
        if tb:
            h += (32 if tb.get("titulo") else 0) + 36 + (31 if tb.get("compacta") else 35) * len(tb.get("filas") or [])
            if tb.get("nota"):
                h += 20 * len(L._envolver(tb["nota"], L._oblicua(14), colw, d)) + 12
            h += 18
    return h


# PÁGINA NO DISPONIBLE (25/12/2026): si una página del informe no se pudo generar (GEOCATMIN caído, Esri lento…),
# va esta en su lugar, con el mismo número: así el índice y «Página N de T» siguen siendo válidos y el lector sabe
# qué falta y por qué. Antes la página se saltaba y la numeración quedaba corrida.
NOMBRE_TIPO = {
    "carta_nacional": "Carta Nacional 1:100 000 del IGN", "geologia_completa": "Mapa geológico",
    "geologia_desc": "Descripción de las unidades geológicas", "topografia": "Mapa topográfico",
    "vista3d": "Vista 3D", "natural": "Imagen real · Sentinel-2 (4-3-2)", "swir": "Imagen geológica · Sentinel-2 (12-11-2)",
    "ndvi": "NDVI · vegetación", "bsi": "BSI · suelo y roca desnuda", "ferruginosas": "Anomalías ferruginosas",
    "arcillas": "Arcillas, micas y sulfatos", "protegidas": "Áreas protegidas y restringidas",
    "concesiones": "Concesiones mineras", "libres": "Zonas libres para petitorio",
    "geologia_libre": "Geología elegida en zonas libres", "prioridad": "Prioridad libre",
    "prioridad_ndvi": "Prioridad geología + NDVI", "petitorio": "Cuadrículas de 100 ha y petitorio",
    "petitorio_vertices": "Petitorio: cuadrículas y vértices", "ruta": "Mapa de ruta y distancias",
    "lugares": "Lugares citados en los boletines", "antecedentes": "Antecedentes bibliográficos",
    "unidades": "Análisis bibliográfico de las unidades", "estratigrafia": "Estratigrafía y lugares citados",
    "figuras": "Figuras y tablas de los documentos", "analisis": "Síntesis, conclusiones y recomendaciones",
    "referencias": "Referencias", "introduccion": "Introducción", "metodos": "Materiales y métodos",
    "coordenadas": "Ficha de coordenadas", "resumen": "Resumen e índice", "portada": "Portada",
    "geologia": "Mapa de geología de interés", "social": "Condición social",
}


def no_disponible(p: dict, motivo) -> bytes:
    """Página que reemplaza, con el mismo número, a una que no se pudo generar."""
    tipo = str(p.get("tipo") or "")
    nombre = str(p.get("titulo") or NOMBRE_TIPO.get(tipo) or tipo or "Página").strip()
    if p.get("lamina") and not p.get("capitulo") and not nombre.lower().startswith("lámina"):
        nombre = f"Lámina {str(p['lamina']).lstrip('0') or '0'}. {nombre}"
    motivo = str(motivo).strip() or "error desconocido"
    secc = [{"titulo": "Página no disponible", "recuadro": True, "parrafos": [
        f"Esta página no se pudo generar al armar el informe. Motivo: {motivo}",
        "Suele ocurrir cuando un servicio externo (GEOCATMIN de INGEMMET, Esri, Copernicus u OpenStreetMap) no "
        "responde en ese momento. Vuelva a generar el informe cuando el servicio esté en línea: el resto del "
        "documento y su numeración no cambian."]}]
    return laminas.pagina_texto({**p, "titulo": nombre, "secciones": secc})


MAX_VERTICES_FICHA = 400          # más vértices: «ver la exportación SIG»


def coordenadas(p: dict) -> bytes:
    """FICHA DE COORDENADAS (pedido del usuario, 25/12/2026): de la concesión elegida (titulada, en trámite, extinguida
    o ingresada por UTM/SIDEMCAT) o del petitorio (el del usuario o los propuestos): identificación, plano de ubicación
    y cuadro de vértices UTM WGS 84 (sin separador de miles, como el formulario de INGEMMET) con latitud y longitud."""
    from pyproj import Transformer
    from shapely.geometry import Polygon, shape
    from shapely.ops import transform as _tr
    b = _base(p)
    o = p.get("objeto") or {}
    es_pet = o.get("tipo") == "petitorio"
    partes: list[tuple[list, list]] = []           # [(utm [(E, N)], geo [(lon, lat)])]
    if es_pet:
        zona = int(o.get("zona") or b["_zona"])
        inv = Transformer.from_crs(32700 + zona, 4326, always_xy=True)
        utm = [(float(v["este"]), float(v["norte"])) for v in o.get("vertices") or []]
        if len(utm) < 3:
            raise RuntimeError("El petitorio no tiene vértices.")
        partes.append((utm, [inv.transform(e, n) for e, n in utm]))
        area_ha = Polygon(utm).area / 1e4
        perim = Polygon(utm).exterior.length
    else:
        g = shape(o["geometria"])
        zona = int(o.get("zona") or (int((g.centroid.x + 180) // 6) + 1))
        fw = Transformer.from_crs(4326, 32700 + zona, always_xy=True)
        for pol in laminas._poligonos(g):
            ring = list(pol.exterior.coords)
            partes.append(_limpiar_vertices([fw.transform(x, y) for x, y in ring], ring))
        gu = _tr(fw.transform, g)
        area_ha, perim = gu.area / 1e4, sum(q.exterior.length for q in laminas._poligonos(gu))
    enteros = all(abs(v - round(v)) < 0.02 for utm, _ in partes for pt in utm for v in pt)
    color = (laminas.COLOR_PET_PROPIO if o.get("propio") else laminas.COLOR_PETITORIO) if es_pet else laminas.COLOR_CONC_SEL
    nombre = o.get("nombre") or ("Petitorio" if es_pet else "Concesión")
    n_v = sum(len(u) for u, _ in partes)
    if es_pet:
        ident = [["Tipo", "Mi petitorio (cuadrículas elegidas por el usuario)" if o.get("propio") else "Petitorio propuesto (simulación)"],
                 ["Nombre", nombre], ["Cuadrículas de 100 ha", str(len(o.get("cuadriculas") or []))],
                 ["Superficie", f"{_num(area_ha, 2)} ha"],
                 ["Libre (de la base elegida)", _ha_txt(float(o.get("libre") or 0) + float(o.get("libreR") or 0))],
                 ["Sobre concesiones", _ha_txt(o.get("conc"))], ["Perímetro", f"{_num(perim, 0)} m"],
                 ["Datum · proyección", f"WGS 84 · UTM zona {zona} S"], ["N.º de vértices", str(n_v)],
                 ["Vigencia estimada", f"US$ {len(o.get('cuadriculas') or []) * 300} al año (régimen general, US$ 3/ha)"],
                 ["Estado", "Simulación: confirmar en GEOCATMIN el mismo día de presentar"]]
    else:
        ident = [["Tipo", "Derecho minero ingresado por coordenadas" if o.get("manual") else "Derecho minero (catastro de INGEMMET)"],
                 ["Código", o.get("codigo") or "—"], ["Nombre", nombre], ["Situación · estado", o.get("estado") or "—"]]
        if o.get("titular"):
            ident.append(["Titular", o["titular"]])
        if o.get("sustancia"):
            ident.append(["Sustancia", {"N": "No metálica", "M": "Metálica"}.get(o["sustancia"], o["sustancia"])])
        if o.get("ha_titulo"):
            ident.append(["Área del título", f"{_num(float(o['ha_titulo']), 2)} ha"])
        ident += [["Área del polígono", f"{_num(area_ha, 2)} ha"], ["Perímetro", f"{_num(perim, 0)} m"],
                  ["Datum · proyección", f"WGS 84 · UTM zona {zona} S"], ["N.º de vértices", str(n_v)]]
        if o.get("fecha"):
            ident.append(["Fecha de formulación", _fecha_txt(o["fecha"])])
        ident.append(["Fuente", f"{o.get('fuente') or 'INGEMMET · GEOCATMIN'} · consulta {date.today():%d/%m/%Y}"])
    # PUNTO DE DESTINO DE LA RUTA (27/12/2026, pedido del usuario): sus coordenadas en la zona de la ficha y si cae
    # dentro del polígono o a cuánto de su borde
    pr = laminas.punto_ruta(p)
    if pr:
        from shapely.geometry import Point
        pe, pn = Transformer.from_crs(4326, 32700 + zona, always_xy=True).transform(pr["lon"], pr["lat"])
        pols = [Polygon(u) for u, _ in partes if len(u) >= 3]
        if any(q.contains(Point(pe, pn)) for q in pols):
            rel = f"dentro del {'petitorio' if es_pet else 'derecho minero'}"
        else:
            dist = min((q.exterior.distance(Point(pe, pn)) for q in pols), default=0)
            rel = f"fuera, a {_num(dist, 0)} m del borde" if dist < 1000 else f"fuera, a {_num(dist / 1000, 1)} km del borde"
        ident.append(["Punto de destino de la ruta", f"{round(pe)} E · {round(pn)} N · {pr['lat']:.6f}, {pr['lon']:.6f} · {rel}"])
    filas = []
    for k, (utm, geo) in enumerate(partes):
        for i, ((e, n), (lon, lat)) in enumerate(zip(utm, geo), 1):
            filas.append([f"{k + 1}.{i}" if len(partes) > 1 else str(i), _fmt_m(e, enteros), _fmt_m(n, enteros), f"{lat:.6f}", f"{lon:.6f}"])
    nota = (f"Coordenadas UTM WGS 84 zona {zona} S sin separador de miles, como las pide el formulario de INGEMMET; latitud y "
            "longitud en grados decimales (WGS 84) calculadas con pyproj. "
            + ("Vértices en sentido horario desde el noroeste." if es_pet else "Verificar contra el título o el reporte de SIDEMCAT."))
    sec_id = {"titulo": "Identificación", "datos": ident}

    def cuadro(filas_, compacta):
        return {"titulo": "Cuadro de coordenadas",
                "tabla": {"titulo": f"Vértices del {'petitorio' if es_pet else 'derecho minero'} · UTM WGS 84 zona {zona} S",
                          "cab": ["Vértice", "Este (m)", "Norte (m)", "Latitud", "Longitud"], "anchos": [0.13, 0.22, 0.23, 0.21, 0.21],
                          "filas": filas_, "compacta": compacta, "nota": nota}}

    extras = []
    orig = o.get("vertices") if not es_pet else None
    if orig and str(o.get("datum") or "").upper().startswith("PSAD"):
        extras.append({"titulo": "Coordenadas originales (PSAD 56)",
                       "tabla": {"cab": ["Vértice", "Este (m)", "Norte (m)"], "anchos": [0.2, 0.4, 0.4], "compacta": True,
                                 "filas": [[str(i), f"{float(v[0]):.2f}", f"{float(v[1]):.2f}"] for i, v in enumerate(orig, 1)],
                                 "nota": "Tal como se ingresaron (título antiguo); el cuadro principal las convierte a WGS 84."}})
    if es_pet and o.get("cuadriculas"):
        extras.append({"titulo": "Cuadrículas de 100 ha",
                       "tabla": {"cab": ["N.º", "Esquina SO (km E · km N)", "Libre", "En concesión"], "anchos": [0.12, 0.42, 0.23, 0.23],
                                 "compacta": True,
                                 "filas": [[str(i), f"{q['e']} · {q['n']}", _ha_txt(float(q.get('libre') or 0) + float(q.get('libreR') or 0)),
                                            _ha_txt(q.get("conc"))] for i, q in enumerate(o["cuadriculas"], 1)]}})
    # Hoja A4 vertical (26/12/2026): identificación, plano de ubicación (llena lo que queda de la primera hoja) y el
    # cuadro de vértices, que sigue en la hoja siguiente si no cabe (con el encabezado repetido).
    L = laminas
    colw = L.TEXTO_W
    geos = [geo for _, geo in partes]
    resto = L.CUERPO_1 - _alto_secciones([sec_id], colw) - 60 - 76 - 12
    alto_pl = max(480, min(820, resto))
    try:
        im_pl, en_plano = _plano(geos, color, colw, alto_pl, pr)
    except Exception:  # noqa: BLE001
        im_pl, en_plano = None, False
    pie_pl = (f"Polígono con sus vértices numerados sobre imagen Esri World Imagery; grilla UTM WGS 84 zona {zona} S"
              + ("; punto verde = destino de la ruta" if en_plano else "") + ".")
    if len(filas) > MAX_VERTICES_FICHA:
        resto_v = len(filas) - (MAX_VERTICES_FICHA - 1)
        filas = filas[: MAX_VERTICES_FICHA - 1] + [["…", f"{resto_v} vértices más", "(ver la exportación", "SIG: KMZ o", "shapefile)"]]
    secc = [sec_id] + ([{"titulo": "Plano de ubicación", "alto_img": alto_pl, "imagenes": [{"img": im_pl, "pie": pie_pl}]}]
                       if im_pl is not None else []) + [cuadro(filas, len(filas) > 30)] + extras
    return laminas.pagina_texto({**b, "titulo": f"Ficha de coordenadas · {nombre}",
                                 "fuente": "INGEMMET (catastro minero) · cálculo propio" if not es_pet else "Simulación sobre la grilla del catastro",
                                 "secciones": secc})


# ------------------------------------------------------------------ BIBLIOTECA (boletines leídos con texto + OCR)
_NIV = {"alta": "apta", "media": "de aptitud media", "baja": "de aptitud baja", "no": "no apta"}


def _cita_valida(e: dict | None, unidad: str = "") -> dict | None:
    """La mejor cita de la evidencia, solo si DESCRIBE la unidad como apta o de aptitud media para la materia prima
    (27/12/2026, pedido del usuario: coherencia). Antes salían como «mejor párrafo» fichas de fósiles, frases de fallas,
    líneas de tablas o párrafos de OTRA unidad que solo la nombraban («similares a los de la formación Huaylas»)."""
    import evidencia_bib as ev
    ci = (e or {}).get("cita")
    if ci and ci.get("nivel") in ("alta", "media") and ev.cita_de_la_unidad(ci.get("texto") or "", unidad):
        return ci
    return None


def _hay_parrafos(e: dict | None) -> bool:
    return any((e or {}).get("niveles", {}).get(k) for k in ("alta", "media", "baja", "no"))


def _lugar_txt(s: str) -> str:
    """«san juan de dios» → «San Juan de Dios»; deja igual lo que ya trae mayúsculas («UTM 766595 E …»)."""
    s = str(s or "").strip()
    if not s.islower():
        return s
    return " ".join(w if w in ("de", "del", "la", "las", "los", "el", "y") and i else w.capitalize()
                    for i, w in enumerate(s.split()))


def _texto_biblioteca(e: dict, n_cita: int = 260, material: str = SILICE, unidad: str = "") -> str:
    """«Biblioteca» de una unidad: páginas que la nombran, mejor cita para la materia prima y química citada
    (evidencia_bib). La sílice conserva su redacción («para vidrio», SiO₂ y Fe₂O₃)."""
    niv = e.get("niveles") or {}
    silice = material == SILICE
    para = "para vidrio" if silice else f"para {NOMBRE_MAT.get(material, material)}"
    # documentos que la nombran DE VERDAD (antes se listaban todos los que cubren el área, aunque no la nombraran)
    docs = sorted({x["codigo"] for x in [*(e.get("paginas") or []), e.get("cita") or {}, *(e.get("quimica") or [])]
                   if x.get("codigo")})
    partes = [f"{e['n_paginas']} página(s) de los documentos que cubren el área la nombran"
              + (f" (entre ellos {', '.join(_doc(k) for k in docs[:5])})" if docs else "")]
    cuenta = ", ".join(f"{niv[k]} {k}" for k in ("alta", "media", "baja", "no") if niv.get(k))
    if cuenta:
        partes[0] += f" (párrafos {para}: {cuenta})"
    ci = _cita_valida(e, unidad)
    if ci:
        t = re.sub(r"\s+", " ", ci["texto"]).strip()
        t = t if len(t) <= n_cita else t[:n_cita].rsplit(" ", 1)[0].rstrip(",;:.") + "…"
        if t and t[-1] not in ".!?…»)":
            t += "…"                     # la cita se corta donde el boletín pasa a otra unidad
        lugar = f"; lugar: {_lugar_txt(ci['lugar'])}" if ci.get("lugar") else ""
        partes.append(f"Mejor párrafo ({_NIV[ci['nivel']]} {para}{lugar}): «{t}» ({'Bol. ' + ci['codigo'] if silice else _doc(ci['codigo'])}, "
                      f"p. {ci['pagina']}{', leído de imagen' if ci.get('ocr') else ''})")
    elif niv.get("alta") or niv.get("media"):
        partes.append(f"Ningún párrafo la describe por sí sola como apta o de aptitud media {para}: los mejor calificados "
                      "hablan también de otras unidades; revisar en el PDF")
    elif _hay_parrafos(e):
        partes.append(f"Ningún párrafo la describe como apta o de aptitud media {para}")
    q = e.get("quimica") or []
    if q and silice:
        partes.append("Química citada: " + "; ".join(
            f"SiO₂ {_num(x['SiO2'], 2)} %" + (f", Fe₂O₃ {_num(x['Fe2O3'], 2)} %" if x.get("Fe2O3") is not None else "")
            + f" (Bol. {x['codigo']}, p. {x['pagina']})" for x in q[:3]) + " — revisar en el PDF a qué muestra corresponde")
    elif q:
        ox = OXIDOS.get(material, ())
        partes.append("Química citada: " + "; ".join(
            ", ".join(f"{_ox(k)} {_num(x[k], 2)} %" for k in ox if isinstance(x.get(k), (int, float)))
            + f" ({_doc(x['codigo'])}, p. {x['pagina']})" for x in q[:3]) + " — revisar en el PDF a qué muestra corresponde")
    return ". ".join(partes) + "."


def _fila_materia(p: dict) -> dict | None:
    """Fila del ranking nacional de la materia prima (no sílice) para la cuadrícula del informe, o None."""
    import lectura_materias as L
    mat = _material(p)
    if mat == SILICE or mat not in L.LECTURAS:
        return None
    try:
        import ranking
        return ranking.materia_celda(mat, _cod(p["celda"]))
    except (OSError, ValueError, KeyError):
        return None


def _nombres_unidades(p: dict) -> list[str]:
    """Unidades del informe: las que manda la app (elegidas para la Prioridad o, si no hay, todas las del área); con
    una versión anterior de la app, las elegidas de `extra`, las de la carta en el área o, en último caso, las de la
    materia prima en el ranking (otras materias) o las que nombran los boletines (sílice)."""
    n = [u.get("nombre", "") for u in (p.get("unidades") or []) if u.get("nombre")]
    n = n or [x for x in ((p.get("extra") or {}).get("unidades_elegidas") or []) if x]
    n = n or [u.get("unidad", "") for u in _geo(p) if u.get("unidad")]
    if n:
        return n
    if _material(p) != SILICE:
        f = _fila_materia(p) or {}
        return [x for x in [(f.get("mejor") or {}).get("unidad")] + [o.get("unidad") for o in f.get("otras") or []] if x]
    import evidencia_bib as ev
    return list(ev.celda(_cod(p["celda"])).keys())


def _docs_ev(e: dict | None) -> set[str]:
    """Documentos que la evidencia de una unidad cita de verdad: los que la NOMBRAN (páginas), el de la mejor cita y los de
    la química citada. No `boletines` (todos los que cubren el área: en 15f2-NO la sílice listaba tesis de calizas,
    mármol y tierras raras) ni las citas que el texto del informe no muestra (antecedentes, otras citas)."""
    if not e:
        return set()
    out = {x["codigo"] for x in e.get("paginas") or [] if x.get("codigo")}
    for x in [e.get("cita")] + list(e.get("quimica") or []):
        if x and x.get("codigo"):
            out.add(x["codigo"])
    return out


def _docs_quimica(q: dict) -> set[str]:
    """Boletín de la biblioteca de donde sale un análisis químico («… + boletín B-052 p.235» → «52-B»)."""
    m = re.search(r"bolet[ií]n\s+([ABCD])-0*(\d+)", str(q.get("fuente") or ""), re.I)
    return {f"{int(m.group(2))}-{m.group(1).upper()}"} if m else set()


def _fuente_q(q: dict) -> str:
    """Fuente corta de un análisis: estudio y año («GE34A3 (2016)») y la página del boletín si la hay."""
    m = re.match(r"\s*([\w-]+)\s*\((\d{4})\)", str(q.get("estudio") or ""))
    t = f"{m.group(1)} ({m.group(2)})" if m else ""
    b_ = re.search(r"bolet[ií]n\s+([ABCD])-0*(\d+)\s*p\.?\s*(\d+)", str(q.get("fuente") or ""), re.I)
    if b_:
        t = (t + " · " if t else "") + f"Bol. {int(b_.group(2))}-{b_.group(1).upper()}, p. {b_.group(3)}"
    if not t:
        t = str(q.get("fuente") or "INGEMMET").split("·")[0].split("(")[0].strip()[:26] + (f" ({q['anio']})" if q.get("anio") else "")
    return t


def _quimica_tabla(qs: list[dict], mat: str) -> dict:
    """Tabla de análisis químicos de la materia prima: los cuatro óxidos que la definen, grado y fuente."""
    ox = OXIDOS.get(mat, ("SiO2", "Fe2O3", "Al2O3", "CaO"))[:4]
    return {"cab": ["Sitio", "Unidad", *[f"{_ox(k)} %" for k in ox], "Grado", "Fuente"],
            "anchos": [0.19, 0.15, 0.08, 0.08, 0.08, 0.08, 0.17, 0.17], "compacta": True,
            "filas": [[f"{q.get('sitio') or '—'} ({q.get('celda') or '—'}, {_num(q.get('km') or 0, 1)} km)",
                       _corto(q.get("unidad") or "—"),
                       *[_num(q[k], 2) if isinstance(q.get(k), (int, float)) else "—" for k in ox],
                       str(q.get("grado") or "—"), _fuente_q(q)] for q in qs[:12]]}


def _lista_docs(usados: set[str], meta: dict | None = None) -> list[str]:
    """Referencias de los documentos de la biblioteca citados en una página (códigos «52-B», «15-L», «41-SL» y los
    informes técnicos «A6964»…); `meta` = título y año de los estudios locales."""
    import supermaduras as sm
    B = (sm.datos() or {}).get("boletines", {})
    out = []
    for k in sorted(x for x in usados if x and _RE_DOC.match(str(x))):
        if k in B:
            out.append(f"Bol. {k}|: {B[k].get('autores', '')} ({B[k].get('anio') or _anio_doc(k) or 's. f.'}). {B[k].get('titulo', '')}.")
        else:
            out.append(f"{_doc(k)}|: {_ref_doc(k, (meta or {}).get(k))}")
    return out


# ------------------------------------------------------------------ ESTUDIOS LOCALES (31/12/2026)
# Pedido del usuario: que el informe diga lo mismo que el ranking por estudios locales y con PRECISIÓN («coordenadas de
# donde se tiene la información local, no solo un cuadradito, aunque no coincida con la geología 50K»). Cada mención de
# la lectura por palabras clave (scripts/lectura_palabras.py: documentos a ≤ 300 km de la planta) va con su punto (lugar
# nombrado, punto de estudio del informe técnico o UTM escrita en el texto), la unidad que muestra la carta EN ese punto
# y si coincide con la del documento: la que no coincide se muestra igual. Solo se dejan fuera las menciones de unidades
# que no se analizan en el informe (ni la que nombra el documento ni la de la carta en el punto), y se dice cuántas son.
_MAT_LOCAL = ("arena_silicea", "caliza", "dolomita", "feldespato_k", "feldespato_na")
_ORD_NIV = {"alta": 0, "media": 1, "baja": 2, "débil": 3}
_ORD_CERT = {"alta": 0, "media": 1, "baja": 2}
_COLOR_NIV = {"alta": (22, 163, 74), "media": (217, 119, 6), "baja": (105, 105, 105), "débil": (150, 150, 150)}
_MAX_PUNTOS_INF = 30
_NB = "\u00a0"
_RE_DOC = re.compile(r"^(\d+-[A-Z]{1,2}|A\d{4}|X[a-p]{6}-[A-Z]{1,2})$")


def _celdas_area(c: dict) -> list[str]:
    """Cuadrículas 1:25 000 del área: la del informe o, en el análisis por concesión, todas las que toca su polígono."""
    if c.get("poligono") and len(c["poligono"]) >= 3:
        try:
            import concesion
            cs = [x["codigo"] for x in concesion.celdas_de(_poligono_area(c))]
            if cs:
                return cs
        except Exception:  # noqa: BLE001
            pass
    return [_cod(c)]


def _km_area(pol, la: float, lo: float) -> float:
    """km del punto al área (0 si está dentro)."""
    from shapely.geometry import Point
    from shapely.ops import nearest_points
    pt = Point(lo, la)
    if pol.covers(pt):
        return 0.0
    q = nearest_points(pol, pt)[0]
    return _km_entre(la, lo, q.y, q.x)


def _locales(p: dict) -> dict | None:
    """Estudios locales del área para el informe: filas del ranking por estudios locales de sus cuadrículas, puntos
    numerados (citas, citas superadas y demás menciones con coordenadas), menciones sin punto, unidades de las menciones
    que se dejan fuera y los documentos. None si la materia prima no tiene esa lectura (las del usuario)."""
    mat = _material(p)
    if mat not in _MAT_LOCAL or _propia(p):
        return None
    c = p["celda"]
    try:
        import ranking
        filas = [f for f in (ranking.local_celda(mat, k) for k in _celdas_area(c)) if f]
        base = ranking._local_json()
    except (OSError, ValueError, KeyError):
        return None
    planta, radio = base.get("planta") or [-13.0808, -76.3877], float(base.get("radio_km") or 300)
    la0, lo0 = _centro(c)
    vacio = {"mat": mat, "filas": [], "puntos": [], "resto": 0, "sin_punto": [], "otras": {}, "docs": {},
             "km_planta": _km_entre(la0, lo0, planta[0], planta[1]), "radio": radio}
    if not filas:
        return vacio
    import evidencia_bib as ev
    pol = _poligono_area(c)
    nombres = _nombres_unidades(p)

    def analizada(u) -> bool:          # misma regla que el ranking: «Depósitos eólicos» = «Depósito eólico»
        return bool(u) and any(ev.coincide_unidad(u, n) for n in nombres)
    todas: dict = {}
    for f in filas:
        for tipo, lista in (("cita", f.get("evidencias")), ("antecedente", f.get("antecedentes")), ("punto", f.get("puntos"))):
            for e in lista or []:
                la, lo = e.get("lat"), e.get("lon")
                k = (e.get("doc"), e.get("pagina"), None if la is None else round(la, 4), None if lo is None else round(lo, 4),
                     e.get("unidad") if la is None else None)
                if k not in todas:
                    sp = e.get("superada_por")
                    todas[k] = {**e, "celda": f["codigo"], "tipo": tipo, "superada_por": sp.get("doc") if isinstance(sp, dict) else sp}
                elif e.get("fotos"):           # la misma mención como cita y como punto: sus fotos se juntan
                    todas[k]["fotos"] = list(dict.fromkeys([*(todas[k].get("fotos") or []), *e["fotos"]]))
    puntos, sin_punto, otras = [], [], {}
    for e in todas.values():
        u = e.get("unidad")
        fuera = bool(nombres and u and not analizada(u))
        # se deja fuera la mención de una unidad que no se analiza SOLO si la carta la muestra en el punto o cerca (el
        # usuario no la eligió) o si no tiene punto; si la carta no la muestra ahí, el documento es la única fuente de ese
        # lugar y se mantiene, marcada (pedido del usuario: «aunque no coincida con la geología 50K»)
        if fuera and not analizada(e.get("carta")) and (e.get("lat") is None or e.get("coincide") not in ("no", "sin_carta")):
            otras[_corto(u)] = otras.get(_corto(u), 0) + 1
            continue
        e["no_analizada"] = fuera
        if e.get("lat") is None:
            sin_punto.append(e)
            continue
        e["km_area"] = _km_area(pol, e["lat"], e["lon"])
        puntos.append(e)
    puntos.sort(key=lambda e: (e["km_area"] > 0.05, bool(e.get("superada_por")), e["tipo"] == "punto",
                               _ORD_NIV.get(e.get("nivel_ef"), 4), _ORD_CERT.get(e.get("certeza"), 3), -(e.get("anio") or 0)))
    resto = max(0, len(puntos) - _MAX_PUNTOS_INF)
    puntos = puntos[:_MAX_PUNTOS_INF]
    for i, e in enumerate(puntos, 1):
        e["n"] = i
    sin_punto.sort(key=lambda e: (_ORD_NIV.get(e.get("nivel_ef"), 4), -(e.get("anio") or 0)))
    sin_punto = sin_punto[:6]
    docs: dict = {}
    for f in filas:
        docs.update(f.get("documentos") or {})
    usados = {e["doc"] for e in puntos + sin_punto} | {e["superada_por"] for e in puntos if e.get("superada_por")} \
        | {(f.get("quimica") or {}).get("doc") for f in filas if (f.get("quimica") or {}).get("valores")}
    usados.discard(None)
    return {**vacio, "filas": filas, "puntos": puntos, "resto": resto, "sin_punto": sin_punto, "otras": otras,
            "docs": {k: v for k, v in docs.items() if k in usados}, "pol": pol, "usados": usados}


def _plano_locales(pol, puntos: list[dict], celdas: list[str], ancho: int, alto: int):
    """Satélite con el borde del área (celeste), las cuadrículas 1:25 000 (blanco fino) y los puntos de los estudios
    locales: UN punto pequeño por lugar (los que caen a < 10 px se juntan) con una etiqueta de los números de la tabla
    que están en él («1–7, 12»), pegada al punto o, si taparía a otro, más lejos con una línea guía; color = el mejor
    nivel del lugar (blanco con borde = solo citas superadas); escala y norte. 31/12/2026, pedido del usuario: «que el
    punto de ubicación sea más pequeño; a veces ocupa mucha parte y se ve horrible» (antes, un círculo de 28 px por
    mención: veinte menciones del mismo lugar se abrían en una flor que tapaba el mapa)."""
    from PIL import ImageDraw
    from shapely.geometry import box
    L = laminas
    o, s, e, n = pol.bounds
    for x in puntos:
        o, s, e, n = min(o, x["lon"]), min(s, x["lat"]), max(e, x["lon"]), max(n, x["lat"])
    img, mr = L.satelite(o, s, e, n, ancho, alto, margen=0.08)
    dm = ImageDraw.Draw(img, "RGBA")
    try:
        import ranking
        for k in celdas:
            la_, lo_ = ranking._centro(k)
            caja = box(lo_ - 0.0625, la_ - 0.0625, lo_ + 0.0625, la_ + 0.0625)
            dm.line([mr.geo_px(x, y) for x, y in caja.exterior.coords], fill=(255, 255, 255, 170), width=2)
    except Exception:  # noqa: BLE001
        pass
    contorno = [mr.geo_px(x, y) for x, y in pol.exterior.coords]
    dm.line(contorno, fill=(0, 0, 0, 255), width=7)
    dm.line(contorno, fill=(34, 211, 238, 255), width=3)
    grupos = _grupos_px([(x, *mr.geo_px(x["lon"], x["lat"])) for x in puntos], 10)
    _, lx = _escala_largo(mr, ancho)
    fijos = [(14, alto - 64, 24 + lx + 70, alto - 16), (ancho - 62, 20, ancho - 18, 86)]     # escala y norte
    f_e, LH = L._fuente(13, True), 16
    R = 8                                                                                     # radio del punto con su halo
    cajas_pt = [(g["px"] - R, g["py"] - R, g["px"] + R, g["py"] + R) for g in grupos]
    puestas: list = []
    for i, g in enumerate(grupos):
        g["lineas"] = _lineas_etiqueta(_rangos([x["n"] for x in g["pts"]]), f_e, dm, 150)
        w = max(dm.textlength(z, font=f_e) for z in g["lineas"]) + 9
        h = LH * len(g["lineas"]) + 4
        g["caja"], g["lejos"] = _sitio_etiqueta(g["px"], g["py"], w, h,
                                                fijos + puestas + [c for j, c in enumerate(cajas_pt) if j != i], ancho, alto)
        puestas.append(g["caja"])
    for g in grupos:                                   # líneas guía (debajo de puntos y etiquetas)
        if g["lejos"]:
            x0, y0, x1, y1 = g["caja"]
            q = (min(max(g["px"], x0), x1), min(max(g["py"], y0), y1))
            dm.line([(g["px"], g["py"]), q], fill=(0, 0, 0, 150), width=3)
            dm.line([(g["px"], g["py"]), q], fill=(255, 255, 255, 235), width=1)
    for g in grupos:
        vig = [x for x in g["pts"] if not x.get("superada_por")]
        mejor = min(vig or g["pts"], key=lambda x: _ORD_NIV.get(x.get("nivel_ef"), 4))
        col = _COLOR_NIV.get(mejor.get("nivel_ef"), (120, 120, 120))
        px, py = g["px"], g["py"]
        dm.ellipse([px - R, py - R, px + R, py + R], fill=(0, 0, 0, 120))
        dm.ellipse([px - 6.5, py - 6.5, px + 6.5, py + 6.5], fill=(255, 255, 255, 255))
        if vig:
            dm.ellipse([px - 4.5, py - 4.5, px + 4.5, py + 4.5], fill=col + (255,))
        else:
            dm.ellipse([px - 4.5, py - 4.5, px + 4.5, py + 4.5], fill=(255, 255, 255, 255), outline=col + (255,), width=2)
    for g in grupos:
        x0, y0, x1, y1 = g["caja"]
        dm.rounded_rectangle([x0, y0, x1, y1], radius=4, fill=(255, 255, 255, 236), outline=(20, 24, 31, 190), width=1)
        for k, z in enumerate(g["lineas"]):
            dm.text((x0 + 4.5, y0 + 2 + LH * k + LH / 2), z, font=f_e, fill=(20, 24, 31, 255), anchor="lm")
    _escala_norte(dm, mr, ancho, alto)
    return img.convert("RGB")


def _grupos_px(items: list, dist: float) -> list[dict]:
    """Puntos de un plano juntados por lugar: `items` = [(punto, px, py)] en el orden de su número; cada uno va al
    grupo cuyo primer punto está a < `dist` px, o abre uno nuevo → [{px, py, pts}]."""
    grupos: list[dict] = []
    for x, px, py in sorted(items, key=lambda t: t[0]["n"]):
        g = next((g for g in grupos if math.hypot(g["px"] - px, g["py"] - py) < dist), None)
        if g is None:
            g = {"px": px, "py": py, "pts": []}
            grupos.append(g)
        g["pts"].append(x)
    return grupos


def _rangos(nums) -> list[str]:
    """[1, 2, 3, 7, 9, 10] → ["1–3", "7", "9", "10"]: tres o más números seguidos van como rango."""
    ns = sorted({int(x) for x in nums})
    out: list[str] = []
    i = 0
    while i < len(ns):
        j = i
        while j + 1 < len(ns) and ns[j + 1] == ns[j] + 1:
            j += 1
        out += [f"{ns[i]}–{ns[j]}"] if j - i >= 2 else [str(x) for x in ns[i:j + 1]]
        i = j + 1
    return out


def _lineas_etiqueta(partes: list[str], f, d, maxw: float) -> list[str]:
    """Partes de una etiqueta («1–3», «7») en líneas de ≤ `maxw` px, cortando solo después de una coma."""
    lineas: list[str] = []
    act = ""
    for k, z in enumerate(partes):
        s = z + ("," if k < len(partes) - 1 else "")
        prueba = f"{act} {s}" if act else s
        if act and d.textlength(prueba, font=f) > maxw:
            lineas.append(act)
            act = s
        else:
            act = prueba
    if act:
        lineas.append(act)
    return lineas or [""]


def _choca(a, b, aire: float = 0) -> bool:
    return a[0] - aire < b[2] and b[0] - aire < a[2] and a[1] - aire < b[3] and b[1] - aire < a[3]


def _sitio_etiqueta(px: float, py: float, w: float, h: float, ocupado: list, ancho: int, alto: int):
    """Caja (x0, y0, x1, y1) de la etiqueta de un punto: pegada a él (derecha, izquierda, arriba, abajo o en diagonal)
    si no tapa otros puntos, otras etiquetas, la escala ni el norte; si no, más lejos; si nada está libre, la que menos
    tapa. Devuelve (caja, ¿lejos? → línea guía)."""
    mejor = None
    for dist in (9, 22, 38, 56, 78):
        for ux, uy in ((1, 0), (-1, 0), (0, -1), (0, 1), (0.8, -0.8), (-0.8, -0.8), (0.8, 0.8), (-0.8, 0.8)):
            x0 = px + ux * dist - (w if ux < 0 else 0 if ux > 0 else w / 2)
            y0 = py + uy * dist - (h if uy < 0 else 0 if uy > 0 else h / 2)
            caja = (x0, y0, x0 + w, y0 + h)
            if x0 < 4 or y0 < 4 or x0 + w > ancho - 4 or y0 + h > alto - 4:
                continue
            n = sum(_choca(caja, c, 2) for c in ocupado)
            if n == 0:
                return caja, dist > 9
            if mejor is None or n < mejor[0]:
                mejor = (n, caja, dist > 9)
    if mejor is None:
        x0, y0 = min(max(4, px + 9), ancho - 4 - w), min(max(4, py - h / 2), alto - 4 - h)
        return (x0, y0, x0 + w, y0 + h), False
    return mejor[1], mejor[2]


def _sitios_sin_tapar(dm, items: list, ancho: int, alto: int) -> dict:
    """Sitio de cada número de un plano: el n.º 1 en su punto; el que taparía a otro (< 30 px) va al primer sitio libre
    en anillos alrededor de SU punto, con una línea guía y un puntito en el lugar real (antes se tapaban los puntos
    cercanos pero no idénticos). `items` = [(n, px, py)] → {n: ((px, py), (qx, qy))}."""
    puestos: list = []
    sitio: dict = {}
    for n, px, py in sorted(items, key=lambda t: t[0]):
        cand = [(px, py)] + [(px + r * math.cos(math.radians(a)), py + r * math.sin(math.radians(a)))
                             for r in (34, 62, 90, 118) for a in range(-90, 270, 30)]
        cand = [q for q in cand if 16 <= q[0] <= ancho - 16 and 16 <= q[1] <= alto - 16] or [(px, py)]
        q = next((q for q in cand if all(math.hypot(q[0] - u, q[1] - v) >= 30 for u, v in puestos)), cand[-1])
        puestos.append(q)
        sitio[n] = ((px, py), q)
    for (px, py), (qx, qy) in sitio.values():
        if (qx, qy) != (px, py):
            dm.line([(px, py), (qx, qy)], fill=(255, 255, 255, 230), width=2)
    for (px, py), q in sitio.values():
        if q != (px, py):
            dm.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(0, 0, 0, 255), outline=(255, 255, 255, 255))
    return sitio


def _escala_largo(mr, ancho: int) -> tuple[int, float]:
    """Largo (m) y px de la escala gráfica de un plano satelital: el primer valor redondo que ocupa ≥ 16 % del ancho."""
    m_px = (mr.X1 - mr.X0) / ancho
    largo = next((v for v in (50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000) if v / m_px >= ancho * 0.16), 20000)
    return largo, largo / m_px


def _escala_norte(dm, mr, ancho: int, alto: int) -> None:
    """Escala gráfica (abajo a la izquierda) y flecha del norte de un plano satelital (`laminas.satelite`)."""
    L = laminas
    largo, lx = _escala_largo(mr, ancho)
    x0, y0 = 24, alto - 30
    dm.rectangle([x0 - 10, y0 - 34, x0 + lx + 70, y0 + 14], fill=(255, 255, 255, 220))
    dm.rectangle([x0, y0 - 6, x0 + lx, y0], fill=(20, 24, 31, 255))
    dm.text((x0 + lx + 8, y0 - 3), f"{largo // 1000} km" if largo >= 1000 else f"{largo} m", font=L._fuente(14, True),
            fill=(20, 24, 31, 255), anchor="lm")
    dm.text((x0, y0 - 22), "0", font=L._fuente(13), fill=(20, 24, 31, 255), anchor="lm")
    nx, ny = ancho - 40, 30
    dm.polygon([(nx, ny), (nx - 13, ny + 34), (nx, ny + 26), (nx + 13, ny + 34)], fill=(255, 255, 255, 235), outline=(0, 0, 0, 255))
    dm.text((nx, ny + 50), "N", font=L._fuente(19, True), fill=(255, 255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0, 255))


_DONDE = {"lugar nombrado en la misma oración": "misma oración", "lugar nombrado en el mismo párrafo": "mismo párrafo",
          "lugar nombrado en la misma página": "misma página",
          "lugar nombrado en la página, donde aflora la unidad": "página; aflora la unidad"}
_MINUSCULAS = {"de", "del", "la", "las", "los", "el", "y", "e", "en", "a"}


def _nombre_lugar(s: str) -> str:
    """«san juan de mejorada» → «San Juan de Mejorada» (el nomenclátor guarda algunos nombres en minúsculas)."""
    if s != s.lower():
        return s
    return " ".join(w if (i and w in _MINUSCULAS) else w[:1].upper() + w[1:] for i, w in enumerate(s.split()))


def _como_ubicado(e: dict) -> str:
    """Lugar del punto y dónde lo nombra el documento respecto de la mención (misma oración, párrafo o página)."""
    lug, m = str(e.get("lugar") or ""), str(e.get("metodo") or "")
    if m.startswith("punto de estudio"):
        return "punto de estudio del informe técnico"
    donde = _DONDE.get(m, m.replace("lugar nombrado en ", ""))
    if lug.upper().startswith("UTM"):
        return f"UTM escrita en el texto ({donde})"
    return f"{_recorta(_nombre_lugar(lug), 34)} ({donde})" if lug else donde


def _carta_punto(e: dict, frac: float = 0.205) -> str:
    """Unidad de la carta en el punto (1:50 000 salvo que diga 1:100 000) y si coincide con la que cita el documento,
    en ≤ 3 líneas de la columna `frac` de la tabla."""
    if not e.get("carta"):
        return "sin polígono de la carta en el punto"
    estado = _coincide_txt(e, _NB)
    return _celda(_corto(e["carta"]), frac, (" (1:100 000)" if e.get("carta_escala") == "100K" else "")
                  + (f" · {estado}" if estado else ""))


def _coincide_txt(e: dict, esp: str = " ") -> str | None:
    """Si la unidad de la carta en el punto coincide con la que cita el documento («la citada aflora a ≤ 3 km»: 5 km
    del punto de estudio de un informe técnico)."""
    km = 5 if str(e.get("metodo") or "").startswith("punto de estudio") else 3
    return {"punto": "coincide", "cerca": f"la citada aflora a ≤{esp}{km}{esp}km", "no": "no coincide",
            "sin_carta": "la citada no está en la carta"}.get(e.get("coincide"))


def _coord_txt(la: float, lo: float) -> str:
    """«-12.05000, -76.98333 · 285104 E 8667337 N · zona 18 S»: cada grupo con espacios duros, para que la celda corte
    entre grupos (grados en una línea, UTM en la siguiente)."""
    z = int((lo + 180) // 6) + 1
    E, N = _utm(la, lo, z)
    return " ".join(g.replace(" ", _NB) for g in (f"{la:.5f}, {lo:.5f}", f"{E:.0f} E", f"{N:.0f} N", f"zona {z} S"))


def _celda(texto: str, frac: float, sufijo: str = "") -> str:
    """Texto de una celda de la tabla compacta (letra 14, columna = `frac` del ancho) en ≤ 3 líneas, que es lo que
    dibuja `laminas.pagina_texto`: las palabras unidas por guion más anchas que la columna («Granodiorita-Granito»)
    se dejan cortar después del guion (`laminas._envolver` solo corta en espacios) y, si aun así no cabe, se acorta
    el texto, nunca el sufijo («(no analizada)», «· coincide»)."""
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    f, ancho = laminas._fuente(14), int(frac * laminas.TEXTO_W) - 14

    def partir(t: str) -> str:
        return " ".join(w.replace("-", "- ") if "-" in w and d.textlength(w, font=f) > ancho else w for w in t.split(" "))
    base = str(texto)
    n, t = len(base), partir(base) + sufijo
    while n > 10 and len(laminas._envolver(t, f, ancho, d)) > 3:
        n -= 3
        t = partir(_recorta(base, n)) + sufijo
    return t


def _nivel_punto(e: dict) -> str:
    niv = f"{e.get('nivel_ef', '—')}, certeza {e.get('certeza', '—')}"
    if e.get("superada_por"):
        return niv + f" · superada: {e['superada_por']}"
    if e.get("km_area", 0) > 0.05:
        return niv + f" · fuera, a {_num(e['km_area'], 1)} km"
    return niv


def puntos_locales(p: dict) -> dict:
    """Los MISMOS puntos numerados de «Lo que dicen los estudios locales» del informe, para la hoja de resultados y el
    mapa de la app (31/12/2026, pedido del usuario: «no me aparece la ubicación; me sale luego, cuando ya estoy en el
    PDF»): coordenadas en grados y UTM, lugar y cómo se ubicó, documento y página, unidad citada y la de la carta en el
    punto, nivel y certeza; las menciones sin punto y las unidades dejadas fuera. Sin geometrías."""
    import ranking
    loc = _locales(p)
    if loc is None:
        return {"disponible": False, "material": _material(p), "celdas": [], "puntos": [], "sin_punto": [], "resto": 0,
                "otras": {}, "docs": {}}
    docs: dict = {}
    for f in loc["filas"]:
        docs.update(f.get("documentos") or {})

    def punto(e: dict) -> dict:
        la, lo = float(e["lat"]), float(e["lon"])
        z = int((lo + 180) // 6) + 1
        E, N = _utm(la, lo, z)
        return {"n": e["n"], "lat": round(la, 6), "lon": round(lo, 6), "utm": {"zona": z, "este": round(E), "norte": round(N)},
                "lugar": _nombre_lugar(str(e.get("lugar") or "")) or None, "como": _como_ubicado(e),
                "metodo": e.get("metodo"), "doc": e.get("doc"), "anio": e.get("anio"), "pagina": e.get("pagina"),
                "ocr": bool(e.get("ocr")), "unidad": e.get("unidad"), "no_analizada": bool(e.get("no_analizada")),
                "carta": e.get("carta"), "carta_escala": e.get("carta_escala"), "coincide": e.get("coincide"),
                "coincide_txt": _coincide_txt(e), "nivel": e.get("nivel_ef"), "certeza": e.get("certeza"),
                "superada_por": e.get("superada_por"), "km_area": round(float(e.get("km_area") or 0), 2),
                "celda": e.get("celda"), "tipo": e.get("tipo"), "cita": _recorta(e.get("cita") or "", 320) or None,
                "a_favor": list(e.get("a_favor") or []), "en_contra": list(e.get("en_contra") or []),
                "fotos": ranking.fotos_locales(e.get("fotos"))}
    usados = set(loc.get("usados") or ()) | {e.get("doc") for e in loc["sin_punto"]}
    return {
        "disponible": True, "material": loc["mat"], "radio_km": loc["radio"], "km_planta": round(loc["km_planta"], 1),
        "celdas": [{"codigo": f["codigo"], "puesto": f.get("puesto"), "total": f.get("total"), "nivel": f.get("nivel"),
                    "certeza": f.get("certeza")} for f in loc["filas"]],
        "puntos": [punto(e) for e in loc["puntos"]], "resto": loc["resto"],
        "sin_punto": [{"doc": e.get("doc"), "anio": e.get("anio"), "pagina": e.get("pagina"), "unidad": e.get("unidad"),
                       "celda": e.get("celda"), "ha": e.get("ha"), "nivel": e.get("nivel_ef"),
                       "cita": _recorta(e.get("cita") or "", 220) or None,
                       "fotos": ranking.fotos_locales(e.get("fotos"))} for e in loc["sin_punto"]],
        "otras": loc["otras"],
        "docs": {k: {"titulo": _titulo_doc((docs.get(k) or {}).get("titulo") or ""), "archivo": (docs.get(k) or {}).get("archivo"),
                     "anio": (docs.get(k) or {}).get("anio")} for k in sorted(x for x in usados if x)},
    }


_MAX_FOTOS_LOC = 6


def _fotos_de_locales(loc: dict | None, maximo: int = _MAX_FOTOS_LOC) -> list[tuple[dict, dict]]:
    """FOTOS DE LOS ESTUDIOS LOCALES (02/01/2027, pedido del usuario: «no me muestras imágenes de las zonas locales»):
    (foto, mención) para el informe: la primera foto de cada punto en el orden de la tabla, luego las segundas… y las de
    las menciones sin punto; sin repetir imagen. Las une scripts/ranking_local.py (misma página de la cita o contigua,
    leyenda que nombra la roca, la unidad o el lugar)."""
    if not loc:
        return []
    import ranking
    grupos = [(e, ranking.fotos_locales(e.get("fotos"))) for e in list(loc.get("puntos") or []) + list(loc.get("sin_punto") or [])]
    out, vistas = [], set()
    for ronda in range(4):
        for e, fs in grupos:
            if ronda < len(fs) and fs[ronda]["imagen"] not in vistas:
                vistas.add(fs[ronda]["imagen"])
                out.append((fs[ronda], e))
                if len(out) >= maximo:
                    return out
    return out


def _pie_foto_local(f: dict, e: dict) -> str:
    """Pie de una foto de los estudios locales: número del punto (o la unidad, sin punto), fuente y leyenda original.
    La fuente va primero: el pie se corta en 3 líneas."""
    quien = f"N.º {e['n']}" if e.get("n") else f"Sin punto ({_corto(e.get('unidad') or '—')})"
    return (f"{quien} · {f.get('doc') or '—'} ({f.get('anio') or 's. f.'}), p. {f.get('pagina', '—')}"
            f"{' · leído de imagen' if f.get('ocr') else ''}: {_recorta(f.get('titulo') or '', 150)}")


def _secciones_locales(p: dict, loc: dict | None) -> list[dict]:
    """Secciones «Lo que dicen los estudios locales» de la página de antecedentes."""
    if loc is None:
        return []
    mtxt = _mat_txt(p)
    titulo = f"Lo que dicen los estudios locales (documentos a ≤ {_num(loc['radio'], 0)} km de la planta)"
    if not loc["filas"]:
        if loc["km_planta"] > loc["radio"] + 5:
            t = (f"El área está a ≈ {_num(loc['km_planta'], 0)} km de la planta, fuera del círculo de {_num(loc['radio'], 0)} km en "
                 "el que se leyeron los estudios locales.")
        else:
            t = f"Ningún documento a ≤ {_num(loc['radio'], 0)} km de la planta ubica menciones de {mtxt} en el área."
        return [{"titulo": titulo, "parrafos": [t]}]
    filas, pts = loc["filas"], loc["puntos"]
    if len(filas) == 1:
        f = filas[0]
        par = [f"En el ranking por estudios locales de {mtxt}, la cuadrícula 1:25 000 {f['codigo']} ocupa el puesto "
               f"{f.get('puesto', '—')} de {f.get('total', '—')}, con nivel «{f.get('nivel', '—')}» y certeza {f.get('certeza', '—')}, "
               f"a partir de {f.get('n_menciones', 0)} menciones en {len(f.get('docs') or [])} documento"
               f"{'s' if len(f.get('docs') or []) != 1 else ''}."]
    else:
        par = [f"El área toca {len(filas)} cuadrículas 1:25 000 con estudios locales de {mtxt}: "
               + "; ".join(f"{f['codigo']} (puesto {f.get('puesto', '—')} de {f.get('total', '—')}, nivel «{f.get('nivel', '—')}»)"
                           for f in filas[:6]) + "."]
    par.append("Cada mención sale de leer todo el texto de los documentos de INGEMMET y de la biblioteca a ≤ "
               f"{_num(loc['radio'], 0)} km de la planta (boletines, cartas 1:50 000 de la Serie L, informes técnicos y estudios "
               f"locales) buscando palabras clave de {mtxt}, y se ubica en el punto que da el propio documento: el lugar que "
               "nombra (centros poblados, cerros, quebradas, lagunas), el punto de estudio del informe técnico o las coordenadas "
               "UTM escritas en el texto. Son coordenadas de ese lugar, no de una muestra medida en campo. En cada punto se indica "
               "la unidad que muestra la carta geológica (1:50 000; 1:100 000 donde no hay hoja 1:50 000) y si coincide con la "
               "que cita el documento: el punto se mantiene aunque no coincida, porque el estudio local puede describir un "
               "afloramiento que la carta no separa. Si el documento cita una unidad que no se analiza en este informe, la mención "
               "se deja fuera cuando la carta muestra esa unidad en el lugar o cerca; si no la muestra, se mantiene, marcada "
               "«no analizada».")
    secc = [{"titulo": titulo, "parrafos": par}]
    if pts:
        try:
            img = _plano_locales(loc["pol"], pts, [f["codigo"] for f in filas], 1040, 640)
            secc.append({"imagenes": [{"img": img, "pie": (
                f"Puntos de los estudios locales (imagen Esri World Imagery): un punto por lugar, y la etiqueta da los números "
                f"de la tabla que están en él. Color = el mejor nivel del lugar para {mtxt}: verde alto, ámbar medio, gris "
                "bajo; blanco con borde de color = solo citas superadas por un estudio más reciente del mismo lugar. Borde "
                "celeste: área analizada; líneas blancas: cuadrículas 1:25 000.")}], "alto_img": 640})
        except Exception:  # noqa: BLE001 (sin el satélite el informe sigue con la tabla)
            pass
        filas_t = []
        for e in pts:
            uni = (_celda(_corto(e["unidad"]), 0.17, " (no analizada)" if e.get("no_analizada") else "") if e.get("unidad")
                   else "no la nombra")
            filas_t.append([str(e["n"]), f"{e['doc']} ({e.get('anio') or 's. f.'}), p. {e.get('pagina', '—')}",
                            _celda(_como_ubicado(e), 0.16), _coord_txt(e["lat"], e["lon"]), uni, _carta_punto(e, 0.205),
                            _nivel_punto(e)])
        nota = ("Coordenadas WGS 84: latitud y longitud en grados decimales; UTM sin separador de miles. Son las del lugar que "
                "nombra el documento (entre paréntesis, si lo nombra en la misma oración, párrafo o página que la mención), las "
                "UTM que escribe o el punto de estudio del informe técnico (centro del sector que inspeccionó INGEMMET: lo "
                "descrito puede estar a unos kilómetros). «Carta en el punto» = unidad del polígono de la carta 1:50 000 (o "
                "1:100 000, si lo dice) en esas coordenadas, y si coincide con la que cita el documento.")
        if loc["resto"]:
            nota += f" Hay {loc['resto']} puntos más en el área que no caben en la tabla."
        secc.append({"titulo": "Puntos de los estudios locales",
                     "tabla": {"cab": ["N.º", "Documento", "Lugar", "Coordenadas", "Unidad citada", "Carta en el punto", "Nivel"],
                               "anchos": [0.04, 0.11, 0.16, 0.17, 0.17, 0.205, 0.145], "compacta": True, "filas": filas_t,
                               "nota": nota}})
        vin = []
        for e in pts:
            if not e.get("cita"):
                continue
            t = f"«{_recorta(e['cita'], 300)}»"
            if e.get("a_favor"):
                t += f" A favor: {', '.join(e['a_favor'])}."
            if e.get("en_contra"):
                t += f" En contra: {', '.join(e['en_contra'])}."
            t += f" Nivel {e.get('nivel_ef', '—')} (certeza {e.get('certeza', '—')})."
            if e.get("ocr"):
                t += " Leído de imagen (OCR)."
            if e.get("superada_por"):
                t += f" Superada por {e['superada_por']}, más reciente, en el mismo lugar: vale esa."
            vin.append(f"N.º {e['n']} · {e['doc']} ({e.get('anio') or 's. f.'}), p. {e.get('pagina', '—')}|: {t}")
        if vin:
            secc.append({"titulo": "Qué dicen los documentos en esos puntos", "vinetas": vin})
    if loc["sin_punto"]:
        secc.append({"titulo": "Menciones sin punto preciso",
                     "parrafos": ["La carta local nombra la unidad y la unidad aflora en la cuadrícula, pero el texto no da un "
                                  "lugar: se ubican por el área donde aflora la unidad, sin coordenadas."],
                     "vinetas": [f"{e['doc']} ({e.get('anio') or 's. f.'}), p. {e.get('pagina', '—')}|: {_corto(e.get('unidad') or '—')}"
                                 + (f", {_num(float(e['ha']), 0)} ha en {e['celda']}" if e.get("ha") else f", en {e['celda']}")
                                 + f". «{_recorta(e.get('cita') or '', 220)}» Nivel {e.get('nivel_ef', '—')}."
                                 for e in loc["sin_punto"]]})
    fotos = _fotos_de_locales(loc)
    if fotos:
        import evidencia_bib as ev
        secc.append({"titulo": "Fotos de los estudios locales", "parrafos": [
            "Fotos y figuras de los mismos documentos, en la página de la cita o en una contigua, cuya leyenda nombra la roca "
            f"de {mtxt}, la unidad o el lugar del punto. El número es el del plano y la tabla; van con el documento, el año, la "
            "página y su leyenda original. Son del autor del estudio: muestran lo que él describió en ese lugar, no una muestra "
            "de este informe."]})
        for i in range(0, len(fotos), 2):
            secc.append({"alto_img": 430, "imagenes": [{"archivo": str(ev.CARPETA_FIGURAS / f["imagen"]), "pie": _pie_foto_local(f, e)}
                                                        for f, e in fotos[i:i + 2]]})
    extra = []
    for f in filas:
        q = f.get("quimica") or {}
        if q.get("valores"):
            extra.append(f"Química citada en {f['codigo']}: " + ", ".join(f"{_ox(k)} {_num(float(v), 2)} %" for k, v in q["valores"].items())
                         + f" ({q.get('doc', '—')}, p. {q.get('pagina', '—')}); es lo que dice el texto: revisar en el PDF.")
    if loc["otras"]:
        n_ = sum(loc["otras"].values())
        extra.append(f"No se incluyen {n_} mención{'es' if n_ != 1 else ''} de unidades que no se analizan en este informe "
                     f"({', '.join(list(loc['otras'])[:4])}): la carta las muestra en el lugar citado o cerca, o el texto no "
                     "da un lugar.")
    extra.append("Lectura automática del texto: confirmar cada cita en el PDF y su página.")
    secc.append({"parrafos": extra})
    return secc


# ------------------------------------------------------------------ ANTECEDENTES
def _orden_cita(e: dict) -> int:
    import vidrio_desc
    ci = e.get("cita")
    return vidrio_desc.ORDEN_NIVEL[ci["nivel"]] if ci else 9


def _antecedentes_materia(p: dict) -> bytes:
    """ANTECEDENTES de una materia prima que no es la sílice (27/12/2026, pedido del usuario: «si estoy analizando
    dolomita, cómo me vas a poner unidades supermaduras si eso es para sílice?»): posición de la cuadrícula en el
    ranking nacional de esa materia prima, química de muestras de las unidades analizadas a ≤ 10 km (y los análisis
    superados por uno más reciente del mismo sitio) y lo que dicen los boletines de cada unidad leído con los criterios
    de esa materia prima (lectura_materias). Sin supermaduras ni lectura para vidrio."""
    import evidencia_bib as ev
    import lectura_materias as L
    c = p["celda"]
    cod = _cod(c)
    mat = _material(p)
    mtxt = _mat_txt(p)
    nombres = _nombres_unidades(p)
    fila = _fila_materia(p)
    secc: list[dict] = []
    usados: set[str] = set()
    donde = f"la cuadrícula 1:25 000 {cod}" + (", donde está la concesión," if _es_conc(c) else "")

    def de_uds(q):
        return not nombres or any(L.misma_unidad(q.get("unidad") or "", n) for n in nombres)
    if fila:
        m = fila.get("mejor") or {}
        par = [f"En el ranking nacional de {mtxt} (carta geológica, boletines, química a ≤ 10 km y catastro), {donde} ocupa el "
               f"puesto {fila.get('puesto', '—')} de {fila.get('total', '—')}, con prioridad P{fila.get('prioridad', '—')}: "
               f"{str(fila.get('motivo') or '').rstrip('.')}."]
        if m.get("unidad"):
            lec = f"{m.get('roca') or 'roca de interés'}, aptitud {m.get('nivel', '—')} ({m.get('p', '—')}/100)"
            if m.get("favor"):
                lec += f"; a favor: {', '.join(m['favor'])}"
            if m.get("contra"):
                lec += f"; en contra: {', '.join(m['contra'])}"
            par.append(f"La unidad que define esa prioridad es {m['unidad']} (carta {'1:100 000' if m.get('escala') == '100K' else '1:50 000'})"
                       + (f", descrita como «{_recorta(m['descripcion'], 220)}»" if m.get("descripcion") else "") + f": {lec}.")
            if nombres and not any(L.misma_unidad(m["unidad"], n) for n in nombres):
                par.append(f"Esa unidad no está entre las analizadas en este informe ({', '.join(_corto(n) for n in nombres[:6])}).")
        secc.append({"titulo": f"Posición en el ranking de {mtxt}", "parrafos": par})
    elif _propia(p):
        secc.append({"titulo": f"Ranking de {mtxt}",
                     "parrafos": [f"No hay ranking nacional de {mtxt}: la app lo calcula solo para las materias primas de la planta "
                                  "(arena silícea, dolomita, caliza y feldespatos). La clase de cada unidad sale de las palabras "
                                  f"definidas por el usuario ({_palabras_txt(mat) or 'sin palabras'})."]})
    else:
        secc.append({"titulo": f"Ranking de {mtxt}",
                     "parrafos": [f"{donde[0].upper() + donde[1:]} no figura en el ranking nacional de {mtxt}: la carta geológica no "
                                  "nombra esa roca en ella o no se evaluó su área libre."]})
    qs = [q for q in (fila or {}).get("quimica") or [] if de_uds(q)]
    qs.sort(key=lambda q: (ORDEN_GRADO.get(str(q.get("grado")), 5), q.get("km") or 99))
    otras = [q for q in (fila or {}).get("quimica") or [] if not de_uds(q)] + list((fila or {}).get("quimica_otra_unidad") or [])
    nota_otras = (f" Hay además {len(otras)} análisis a ≤ 10 km de otras unidades o sin unidad identificada; no cuentan para "
                  "las analizadas." if otras else "")
    if qs:
        for q in qs:
            usados |= _docs_quimica(q)
        secc.append({"titulo": f"Química de {mtxt} de las unidades analizadas (≤ 10 km)",
                     "parrafos": ["Análisis químicos de muestras de las mismas unidades a ≤ 10 km (estudios de rocas y minerales "
                                  "industriales de INGEMMET y tablas de los boletines). Si un sitio se analizó en estudios de años "
                                  "distintos, vale el más reciente." + nota_otras],
                     "tabla": {**_quimica_tabla(qs, mat), "nota": GRADOS.get(mat, "")}})
    elif _propia(p):
        secc.append({"titulo": "Química",
                     "parrafos": [f"La app no tiene análisis químicos de {mtxt}: la química cargada es de arena silícea, dolomita, "
                                  "caliza y feldespatos. Confirmar con muestreo y laboratorio."]})
    else:
        secc.append({"titulo": "Química",
                     "parrafos": [f"No hay análisis químicos de {mtxt} de las unidades analizadas a ≤ 10 km." + nota_otras]})
    sup = [q for q in (fila or {}).get("quimica_superada") or [] if de_uds(q)]
    if sup:
        secc.append({"titulo": "Análisis superados por uno más reciente del mismo sitio",
                     "vinetas": [f"{q.get('sitio', '—')} ({q.get('anio') or 's. f.'})|: grado «{q.get('grado', '—')}»; vale el de "
                                 f"{q.get('superada_por', '—')}." for q in sup[:6]]})
    disp = ev.b.DB.exists()
    vin = []
    for n in ([] if _propia(p) else nombres[:5]):
        e = ev.para_unidad_materia(cod, n, mat)
        if e:
            usados |= _docs_ev(e)
            vin.append(f"{_corto(n)}|: {_texto_biblioteca(e, 220, mat, n)}")
        else:
            vin.append(f"{_corto(n)}|: " + ("ningún documento de la biblioteca que cubra el área la nombra." if disp else
                                            "sin lectura de los boletines en el servidor (la biblioteca completa está en la laptop)."))
    secc.append({"titulo": "Lo que dicen los boletines de la biblioteca",
                 "parrafos": [] if _propia(p) else [
                     "Búsqueda automática de cada unidad en los boletines de INGEMMET, tesis y artículos que cubren el área "
                     f"(texto y páginas escaneadas leídas con OCR), calificando cada párrafo para {mtxt}. En los documentos "
                     "regionales solo cuentan los párrafos que nombran una localidad a ≤ 15 km. Es lectura de texto: "
                     "confirmar cada cita en el PDF."],
                 "vinetas": vin or ([f"La app no tiene criterios para calificar los párrafos de los boletines para {mtxt}: buscar "
                                     f"en la Biblioteca (pestaña Buscar) sus palabras ({_palabras_txt(mat) or mtxt})"
                                     + (f" y {'la unidad' if len(nombres) == 1 else 'las unidades'} {_y([_corto(n) for n in nombres[:5]])}"
                                        if nombres else "") + ", y revisar cada página en el PDF."]
                                     if _propia(p) else ["No se indicaron unidades para buscar."])})
    loc = _locales(p)
    secc += _secciones_locales(p, loc)
    usados |= set((loc or {}).get("usados") or ())
    docs = _lista_docs(usados, (loc or {}).get("docs"))
    if docs:
        secc.append({"titulo": "Documentos citados", "vinetas": docs})
    return laminas.pagina_texto({**_base(p), "titulo": f"Antecedentes bibliográficos · {laminas.nombre_area(c)}",
                                 "fuente": f"INGEMMET · ranking de {mtxt} · biblioteca (boletines, tesis y artículos)",
                                 "secciones": secc})


# SÍLICE DE ESTE LUGAR Y DE ESTAS UNIDADES (27/12/2026, pedido del usuario: «que tenga lógica cada materia prima de
# acuerdo a su ubicación y su geología local»). Del informe de unidades supermaduras (datos/supermaduras.json) se toman
# solo las unidades ANALIZADAS; de sus citas, solo las de documentos que cubren el área (las de un documento regional,
# solo si nombran una localidad a ≤ 15 km o escriben coordenadas cercanas: localidad.py); la química de canteras de la
# MISMA unidad a ≤ 30 km (como el ranking, ranking.KM_QUIMICA) y fotos de esas unidades tomadas a ≤ 30 km o en la
# misma hoja 1:100 000. Antes, para una cuadrícula de Cajamarca salían citas de la Fm. Chimú de Huacho (Bol. 26-A) y la
# química de nueve hojas.
_KM_Q = 30
_ORDEN_GV = {"buena": 0, "regular": 1, "baja": 2}
_COB: dict | None = None


def _cob() -> dict:
    """Polígonos que cubre cada documento (evidencia_bib.coberturas), una vez por proceso."""
    global _COB
    if _COB is None:
        try:
            import evidencia_bib
            _COB = evidencia_bib.coberturas()
        except Exception:  # noqa: BLE001
            _COB = {}
    return _COB


def _km_entre(la1: float, lo1: float, la2: float, lo2: float) -> float:
    import math
    a1, b1, a2, b2 = map(math.radians, (la1, lo1, la2, lo2))
    h = math.sin((a2 - a1) / 2) ** 2 + math.cos(a1) * math.cos(a2) * math.sin((b2 - b1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def _bol_de(fuente) -> str:
    """«Bol. 33-B · INGEMMET (s. f.), tabla 240» → «33-B»."""
    m = re.search(r"\b(\d+-[A-Z])\b", str(fuente or ""))
    return m.group(1) if m else ""


def _anio_doc(cod: str):
    """Año de un documento: biblioteca.anio o, si no lo tiene (o no hay biblioteca, como en Render), el del índice de
    INGEMMET (fuentes.anio_indice). None si ninguno lo sabe."""
    try:
        import sqlite3

        import biblioteca
        if biblioteca.DB.exists():
            con = sqlite3.connect(biblioteca.DB)
            try:
                a = biblioteca.anio(con, cod)
            finally:
                con.close()
            if a:
                return a
    except Exception:  # noqa: BLE001
        pass
    try:
        import fuentes
        return fuentes.anio_indice(cod)
    except Exception:  # noqa: BLE001
        return None


def _cubre(bol, la: float, lo: float) -> bool:
    """¿El polígono del documento cubre el punto?"""
    from shapely.geometry import Point
    return any(pg.contains(Point(lo, la)) for pg in _cob().get(str(bol or "")) or [])


def _otras_zonas(x: dict) -> str:
    """« Las citas del informe de supermaduras son de otros lugares (Bol. 17-A y 26-A: otras regiones; Bol. 33-B: otra
    localidad de la región)…» o vacío. Son las citas CURADAS de ese informe: un párrafo local del mismo boletín puede
    salir abajo, en «Lo que dicen los boletines de la biblioteca»."""
    partes = []
    if x.get("otras"):
        partes.append(_y([f"Bol. {k}" for k in x["otras"][:4]]) + ": otras regiones")
    if x.get("region"):
        partes.append(_y([f"Bol. {k}" for k in x["region"][:3]]) + ": otra localidad de la región")
    if not partes:
        return ""
    return (" Las citas del informe de unidades supermaduras son de otros lugares (" + "; ".join(partes)
            + "); aquí valen la carta y los párrafos locales de los boletines (abajo).")


def _cita_local(ci: dict, la: float, lo: float) -> bool:
    """¿La cita del informe de supermaduras habla de ESTE lugar? Su documento cubre el área y, si es regional o
    amplio, la cita nombra una localidad a ≤ 15 km (o coordenadas UTM cercanas)."""
    import localidad
    from shapely.geometry import Point
    bol = str(ci.get("bol") or "")
    polys = _cob().get(bol) or []
    if not any(pg.contains(Point(lo, la)) for pg in polys):
        return False
    if not localidad.es_amplio(bol, polys):
        return True
    try:
        import evidencia_bib as ev
        tp = ev.plano(ci.get("texto") or "")
        return bool(localidad.filtro(la, lo)(tp, len(tp) // 2))
    except Exception:  # noqa: BLE001
        return False


def _mismo_sm(a, b_) -> bool:
    """Misma unidad supermadura (el Grupo Goyllarisquizga sin dividir vale por sus formaciones y al revés)."""
    import ranking
    return bool(a and b_) and (a == b_ or ({a, b_} <= ranking._GOYLLAR and "goyllarisquizga" in (a, b_)))


def _sm_info(d: dict, uid: str, la: float, lo: float) -> dict:
    """Citas locales, documentos de otras zonas y química a ≤ 30 km de una unidad supermadura."""
    import ranking
    u = next((x for x in d.get("unidades", []) if x["id"] == uid), {})
    loc, otras, region = [], set(), set()
    for ci in u.get("citas", []):
        if _cita_local(ci, la, lo):
            loc.append(ci)
        elif _cubre(ci.get("bol"), la, lo):
            region.add(ci.get("bol"))         # boletín regional que cubre el área, pero la cita es de otra localidad
        else:
            otras.add(ci.get("bol"))
    quim = []
    for q in d.get("quimica", []):
        if not _mismo_sm(q.get("unidad_id"), uid) or q.get("lat") is None or q.get("lon") is None:
            continue
        km = _km_entre(la, lo, q["lat"], q["lon"])
        if km <= _KM_Q:
            quim.append({**q, "km": round(km, 1), "grado": ranking._grado_vidrio(float(q.get("sio2") or 0), q.get("fe2o3"))})
    quim.sort(key=lambda q: (_ORDEN_GV.get(q["grado"], 3), q["km"]))
    return {"u": u, "citas": loc, "otras": sorted(x for x in otras if x), "region": sorted(x for x in region if x), "quimica": quim}


def _silice_local(p: dict) -> dict:
    """Unidades supermaduras analizadas en la cuadrícula (con sus citas locales y su química cercana), las que están
    pero no se analizan, y las fotos de las analizadas tomadas cerca (ver arriba)."""
    import ranking
    import supermaduras as sm
    c = p["celda"]
    cod = _cod(c)
    la, lo = _centro(c)
    d = sm.datos() or {}
    try:
        en = sm.en_celda(cod)
    except ValueError:
        en = {"unidades": [], "fotos": []}
    nombres = _nombres_unidades(p)
    ids = {k for k in (ranking.unidad_sm(n) for n in nombres) if k}

    def analizada(uid) -> bool:
        return not nombres or any(_mismo_sm(uid, k) for k in ids)
    uds, fuera = [], []
    for x in en.get("unidades", []):
        if analizada(x["id"]):
            uds.append({**x, **_sm_info(d, x["id"], la, lo)})
        else:
            fuera.append(x)
    m = re.match(r"^(\d{1,2})([a-zñ])", cod)
    hoja = f"{m.group(1)}{m.group(2)}" if m else ""
    fotos = []
    for f in en.get("fotos", []):
        if not analizada(f.get("unidad")):
            continue
        if f.get("celda") == cod:
            fotos.append({**f, "donde": "en la cuadrícula"})
        elif f.get("celda"):
            try:
                km = _km_entre(la, lo, *ranking._centro(f["celda"]))
            except (ValueError, IndexError, KeyError):
                continue
            if km <= _KM_Q:
                fotos.append({**f, "donde": f"a ≈ {_num(km, 0)} km, cuadrícula {f['celda']}"})
        elif f.get("precision") == "hoja_nombrada" or len(f.get("hojas100") or []) == 1:
            fotos.append({**f, "donde": f"misma hoja 1:100 000 ({hoja})"})
    return {"unidades": uds, "fuera": fuera, "fotos": fotos, "nombres": nombres}


def antecedentes(p: dict) -> bytes:
    if _material(p) != SILICE:
        return _antecedentes_materia(p)
    import evidencia_bib
    c = p["celda"]
    S = _silice_local(p)
    secc = []
    usados: set[str] = set()
    if S["unidades"]:
        vin = []
        for x in S["unidades"]:
            t = (f"{x['nombre']}|: {_num(x['km2'])} km² en {x['afloramientos']} afloramientos de la cuadrícula; el informe de "
                 f"boletines la clasifica como {str(x.get('prioridad_txt') or '').lower()} (prioridad {x.get('prioridad')}).")
            if x["citas"]:
                usados.update(ci["bol"] for ci in x["citas"][:3])
                t += " " + "; ".join(f"«{_recorta(ci['texto'], 170)}» ({ci['ref'].split('·')[0].strip()}, p. {ci['pag']})"
                                     for ci in x["citas"][:3]) + "."
            else:
                t += _otras_zonas(x)
            vin.append(t)
        secc.append({"titulo": "Unidades supermaduras analizadas en la cuadrícula",
                     "parrafos": ["Unidades analizadas que los boletines de INGEMMET describen como areniscas cuarzosas, ortocuarcitas o "
                                  "arenas maduras a supermaduras. Solo se citan los boletines que cubren esta zona (los regionales, si la "
                                  "cita nombra una localidad a ≤ 15 km)."], "vinetas": vin})
        vistos: set = set()
        quim = []
        for q in sorted((q for x in S["unidades"] for q in x["quimica"]), key=lambda q: (_ORDEN_GV.get(q["grado"], 3), q["km"])):
            k_ = (q.get("nombre"), round(float(q["lat"]), 4), round(float(q["lon"]), 4))
            if k_ not in vistos:              # el Grupo Goyllarisquizga sin dividir vale para la Fm. Chimú y la Fm. Farrat
                vistos.add(k_)
                quim.append(q)
        if quim:
            usados.update(_bol_de(q.get("fuente")) for q in quim[:12])
            secc.append({"titulo": f"Química de canteras de las mismas unidades (≤ {_KM_Q} km)",
                         "tabla": {"cab": ["Cantera / ocurrencia", "Unidad", "SiO₂ %", "Fe₂O₃ %", "Cuadrícula · distancia"],
                                   "anchos": [0.34, 0.2, 0.12, 0.12, 0.22],
                                   "filas": [[q["nombre"], _corto(q.get("unidad", "")), q.get("sio2_txt", "—"), q.get("fe2o3_txt", "—"),
                                              f"{q.get('celda', '—')} · {_num(q['km'], 1)} km"] for q in quim[:12]],
                                   "nota": f"Solo canteras y ocurrencias de las unidades analizadas a ≤ {_KM_Q} km del centro del área "
                                           "(INGEMMET). Referencia para vidrio flotado: SiO₂ ≥ 98,5 % y Fe₂O₃ ≤ 0,10 % (en la práctica)."}})
        else:
            secc.append({"titulo": "Química", "parrafos": [f"No hay canteras con análisis químico de estas unidades a ≤ {_KM_Q} km del área."]})
    elif S["fuera"]:
        secc.append({"titulo": "Unidades supermaduras",
                     "parrafos": ["Las unidades analizadas no figuran entre las supermaduras de los boletines. En la cuadrícula sí "
                                  "hay " + _y([x["nombre"] for x in S["fuera"]]) + ", que no se analizan en este informe."]})
    else:
        secc.append({"titulo": "Unidades supermaduras",
                     "parrafos": ["La cuadrícula no tiene unidades supermaduras registradas en el informe de boletines (51 boletines de "
                                  "INGEMMET). La evaluación se apoya en la carta geológica, en los boletines que cubren el área y en el "
                                  "satélite."]})
    evid = evidencia_bib._json().get(_cod(c)) or {}
    sel = [u.get("nombre") for u in p.get("unidades") or [] if u.get("nombre")]
    if sel:          # solo las unidades analizadas en el informe (27/12/2026, coherencia)
        evid = {u: e for u, e in ((u, evidencia_bib.para_unidad(_cod(c), u)) for u in sel) if e}
    if evid:
        orden = sorted(evid.items(), key=lambda kv: (_orden_cita(kv[1]), -kv[1]["n_paginas"]))[:5]
        for _, e in orden:
            usados.update(_docs_ev(e))
        secc.append({"titulo": "Lo que dicen los boletines de la biblioteca",
                     "parrafos": ["Búsqueda automática en los boletines de INGEMMET que cubren la cuadrícula (texto y páginas "
                                  "escaneadas leídas con OCR); en los regionales solo cuentan los párrafos que nombran una localidad a "
                                  "≤ 15 km. Es lectura de texto: confirmar cada cita en el PDF."],
                     "vinetas": [f"{_corto(u)}|: {_texto_biblioteca(e, 200, SILICE, u)}" for u, e in orden]})
    loc = _locales(p)
    secc += _secciones_locales(p, loc)
    usados |= set((loc or {}).get("usados") or ())
    if S["fotos"]:
        import supermaduras as sm
        secc.append({"titulo": "Registro fotográfico de las unidades analizadas (boletines de INGEMMET)", "nueva_columna": True,
                     "imagenes": [{"archivo": os.path.join(sm.CARPETA_FOTOS, f["archivo"]),
                                   "pie": f"{_recorta(f.get('leyenda', ''), 150)} ({f['donde']})"} for f in S["fotos"][:2]]})
    docs = _lista_docs(usados, (loc or {}).get("docs"))
    if docs:
        secc.append({"titulo": "Boletines y estudios consultados" if (loc or {}).get("usados") else "Boletines consultados",
                     "nueva_columna": not S["fotos"], "vinetas": docs})
    return laminas.pagina_texto({**_base(p), "titulo": f"Antecedentes bibliográficos · {laminas.nombre_area(c)}",
                                 "fuente": "INGEMMET · boletines Serie A y Serie B", "secciones": secc})


# ------------------------------------------------------------------ UNIDADES ELEGIDAS (análisis bibliográfico)
def unidades(p: dict) -> bytes:
    """ANÁLISIS BIBLIOGRÁFICO DE LAS UNIDADES ELEGIDAS para la Prioridad libre (pedido del usuario, 24/11/2026: «de las
    que se seleccionan se analizan bibliográficamente, en el informe individual de cuadrícula»). Por unidad: la
    descripción de la carta de INGEMMET y su lectura para vidrio flotado (vidrio_desc = vidrio.ts: a favor, en contra,
    estrato, espesor), las citas de los boletines si es una unidad supermadura (solo las de documentos que cubren el
    área), la química de canteras de esa unidad a ≤ 30 km y su resultado en la Prioridad libre (percentiles calculados
    dentro de la unidad).
    Otras materias primas: _unidades_materia (sin supermaduras ni lectura para vidrio)."""
    if _material(p) != SILICE:
        return _unidades_materia(p)
    import evidencia_bib
    import ranking
    import supermaduras as sm
    import vidrio_desc
    c = p["celda"]
    d = sm.datos() or {}
    U = {u["id"]: u for u in d.get("unidades", [])}
    la, lo = _centro(c)

    def recorta(t, n):
        t = (t or "").strip()
        return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:.") + "…"

    uds = p.get("unidades") or []
    filas_resumen = []
    secc = []
    usados: set[str] = set()
    for k, u in enumerate(uds[:6]):
        # la descripción que más área ocupa en la cuadrícula manda; las demás se mencionan
        descs = sorted(u.get("descripciones") or [], key=lambda x: -(x.get("ha") or 0))
        principal = descs[0] if descs else {"texto": "", "litologia": "", "roca": ""}
        ap = vidrio_desc.aptitud(principal.get("texto", ""), principal.get("litologia", ""), principal.get("roca", ""))
        vin = [f"Descripción (carta {p.get('escala') or '1:50 000'})|: «{recorta(principal.get('texto') or principal.get('litologia'), 330)}»"]
        vin += _lito_extra(principal)
        lectura = f"{vidrio_desc.NIVEL_TEXTO[ap['nivel']]} (puntaje {ap['puntaje']}/100)"
        if ap["a_favor"]:
            lectura += f". A favor: {', '.join(ap['a_favor'])}"
        if ap["en_contra"]:
            lectura += f". En contra: {', '.join(ap['en_contra'])}"
        vin.append(f"Lectura para vidrio|: {lectura}.")
        estr = "; ".join(f"«{e['texto']}» ({e['tipo']})" for e in ap["estratos"]) or "la descripción no lo indica"
        vin.append(f"Estrato|: {estr}{'; espesor de la unidad ≈ ' + ap['espesor'] if ap['espesor'] else ''}.")
        if len(descs) > 1:
            vin.append(f"Otras descripciones|: la unidad tiene {len(descs)} polígonos con textos distintos en la cuadrícula; "
                       "se resume el de mayor área.")
        k_sm = ranking.unidad_sm(u.get("nombre", ""))
        usm = U.get(k_sm) if k_sm else None
        if usm:
            # solo lo de ESTE lugar (27/12/2026): citas de documentos que cubren el área y canteras a ≤ 30 km
            x_sm = _sm_info(d, k_sm, la, lo)
            t_ = (f"Boletines|: unidad supermadura según el informe de boletines (prioridad {usm.get('prioridad')}: "
                  f"{str(usm.get('prioridad_txt', '')).lower()}).")
            if x_sm["citas"]:
                usados.update(ci["bol"] for ci in x_sm["citas"][:2])
                t_ += " En esta zona: " + "; ".join(f"«{recorta(ci['texto'], 160)}» ({ci['ref'].split('·')[0].strip()}, p. {ci['pag']})"
                                                     for ci in x_sm["citas"][:2]) + "."
            else:
                t_ += _otras_zonas(x_sm)
            vin.append(t_)
            quim = x_sm["quimica"]
            if quim:
                q = quim[0]
                usados.update(_bol_de(x.get("fuente")) for x in quim[:12])
                vin.append(f"Química|: {len(quim)} cantera(s) de esta unidad a ≤ {_KM_Q} km; la mejor, {q['nombre']} "
                           f"({q.get('celda', '—')}, a {_num(q['km'], 1)} km): SiO₂ {q.get('sio2_txt', '—')} %, Fe₂O₃ {q.get('fe2o3_txt', '—')} %.")
            else:
                vin.append(f"Química|: sin canteras analizadas de esta unidad a ≤ {_KM_Q} km del área.")
        else:
            vin.append("Boletines|: no figura entre las unidades supermaduras de los 51 boletines revisados; solo la carta la describe.")
        e_bib = evidencia_bib.para_unidad(_cod(c), u.get("nombre", ""))
        if e_bib:
            usados |= _docs_ev(e_bib)
            vin.append(f"Biblioteca|: {_texto_biblioteca(e_bib, 260, SILICE, u.get('nombre', ''))}")
        else:
            vin.append("Biblioteca|: ningún boletín de la biblioteca que cubra la cuadrícula nombra esta unidad.")
        if u.get("libre") is not None:
            vin.append(f"Prioridad libre|: {_num(u.get('libre') or 0, 0)} ha libres y {_num(u.get('negociable') or 0, 0)} ha en concesión; "
                       f"pasa el {_num(u.get('pasa') or 0)} % de su parte visible ({_y([x[1] for x in _activos(p)])} con percentiles de la propia unidad).")
        secc.append({"titulo": f"{k + 1}. {u.get('nombre', '—')} · clase {u.get('clase', '—')} · {_num(u.get('ha') or 0, 0)} ha",
                     "vinetas": vin, **({"nueva_columna": True} if k == (min(len(uds), 6) + 1) // 2 else {})})
        filas_resumen.append((vidrio_desc.ORDEN_NIVEL[ap["nivel"]], -ap["puntaje"], -(u.get("libre") or 0), u.get("nombre", "—"),
                              vidrio_desc.NIVEL_TEXTO[ap["nivel"]], u.get("libre") or 0, bool(usm),
                              _cita_valida(e_bib, u.get("nombre", "")), _hay_parrafos(e_bib)))
    if filas_resumen:
        filas_resumen.sort()
        mejor = filas_resumen[0]
        par = [f"Unidades elegidas para la Prioridad libre: {len(uds)}. Por su descripción bibliográfica, la mejor para vidrio flotado es "
               f"{mejor[3]} ({mejor[4].lower()}, {_num(mejor[5], 0)} ha libres)"
               + (", además respaldada por los boletines como unidad supermadura." if mejor[6] else ".")]
        ci = mejor[7]
        if ci:
            par.append(f"En la biblioteca, su mejor párrafo es {_NIV[ci['nivel']]} para vidrio "
                       f"(Bol. {ci['codigo']}, p. {ci['pagina']})"
                       + (": coincide con la carta." if vidrio_desc.ORDEN_NIVEL[ci["nivel"]] <= mejor[0] else
                          ", menos favorable que la carta: revisar esa página."))
        elif mejor[8]:
            par.append("En la biblioteca ningún párrafo la describe por sí sola como apta o de aptitud media para vidrio: "
                       "confirmar en campo.")
        refuerzan = [f[3] for f in filas_resumen[1:] if f[7] and vidrio_desc.ORDEN_NIVEL[f[7]["nivel"]] <= 1]
        if refuerzan:
            par.append("Otras unidades que algún boletín describe como apta o media para vidrio: " + ", ".join(_corto(x) for x in refuerzan) + ".")
        malas = [f[3] for f in filas_resumen if f[0] >= 2]
        if malas:
            par.append("Con lectura baja o no apta (rocas finas intercaladas, colores de hierro o roca principal no silícea): "
                       + ", ".join(malas) + ". Conviene revisarlas en campo antes de incluirlas.")
        par.append("La lectura es del texto de la carta y de los boletines, no un análisis químico: confirmar con muestreo de canal "
                   "(SiO₂, Fe₂O₃, Al₂O₃, TiO₂) y granulometría.")
        secc.append({"titulo": "Síntesis bibliográfica", "parrafos": par})
    else:
        secc.append({"titulo": "Unidades elegidas", "parrafos": ["No se eligió ninguna unidad para la Prioridad libre."]})
    docs = _lista_docs(usados)
    if docs:
        secc.append({"titulo": "Documentos citados", "vinetas": docs})
    return laminas.pagina_texto({**_base(p), "titulo": f"Análisis bibliográfico de las unidades elegidas · {laminas.nombre_area(c)}",
                                 "fuente": "INGEMMET · carta geológica y boletines Serie A y Serie B", "secciones": secc})


def _unidades_materia(p: dict) -> bytes:
    """ANÁLISIS BIBLIOGRÁFICO DE LAS UNIDADES ELEGIDAS para una materia prima que no es la sílice (27/12/2026, pedido del
    usuario: coherencia con lo que se analiza): por unidad, la descripción de la carta y su lectura para ESA materia
    prima (lectura_materias: roca, aptitud, a favor y en contra), el espesor si la carta lo da, la química de la misma
    unidad a ≤ 10 km (ranking por materia prima), lo que dicen los boletines (evidencia_bib.para_unidad_materia) y su
    resultado en la Prioridad libre."""
    import evidencia_bib as ev
    import lectura_materias as L
    import vidrio_desc
    c = p["celda"]
    cod = _cod(c)
    mat = _material(p)
    mtxt = _mat_txt(p)
    fila = _fila_materia(p) or {}
    qs = list(fila.get("quimica") or [])
    disp = ev.b.DB.exists()
    propia = _propia(p)
    uds = p.get("unidades") or []
    secc: list[dict] = []
    usados: set[str] = set()
    resumen = []
    for k, u in enumerate(uds[:6]):
        nom = u.get("nombre", "—")
        descs = sorted(u.get("descripciones") or [], key=lambda x: -(x.get("ha") or 0))
        pr = descs[0] if descs else {"texto": "", "litologia": "", "roca": ""}
        lec = L.leer(mat, {"DESCRIP": pr.get("texto") or "", "LITOLOGIA": pr.get("litologia") or "", "LITO1": pr.get("roca") or ""})
        vin = [f"Descripción (carta {p.get('escala') or '1:50 000'})|: «{_recorta(pr.get('texto') or pr.get('litologia'), 330)}»"]
        vin += _lito_extra(pr)
        cl_u = None
        if propia:
            import materiales as M
            cl_u = M.clasificar(mat, {"UNIDAD": nom, "DESCRIP": pr.get("texto") or "", "LITOLOGIA": pr.get("litologia") or "",
                                      "LITO1": pr.get("roca") or ""})
            vin.append(f"Lectura para {mtxt}|: " + (f"la carta la clasifica {cl_u[0]} por «{cl_u[1]}» (palabras definidas por el "
                                                    "usuario); la app no tiene una lectura de aptitud propia para esta materia prima."
                                                    if cl_u else f"la descripción no nombra ninguna de las palabras de la materia "
                                                    f"prima ({_palabras_txt(mat) or mtxt})."))
        elif lec:
            t_ = f"{lec['roca']}: aptitud {lec['nivel']} (puntaje {lec['p']}/100)"
            if lec["favor"]:
                t_ += f". A favor: {', '.join(lec['favor'])}"
            if lec["contra"]:
                t_ += f". En contra: {', '.join(lec['contra'])}"
            vin.append(f"Lectura para {mtxt}|: {t_}.")
        else:
            vin.append(f"Lectura para {mtxt}|: la descripción de la carta no nombra la roca que se busca; solo la química y el "
                       "campo pueden confirmarla.")
        if propia:
            vin.append(f"Química y boletines|: la app no tiene análisis químicos de {mtxt} ni criterios para calificar los "
                       "boletines; buscar sus palabras en la Biblioteca de la app.")
        m_esp = vidrio_desc.ESPESOR.search(vidrio_desc.plano(pr.get("texto") or ""))
        if m_esp:
            vin.append(f"Espesor (carta)|: ≈ {(m_esp.group(1) or '±' + m_esp.group(2)).replace('metros', 'm')}.")
        if len(descs) > 1:
            vin.append(f"Otras descripciones|: la unidad tiene {len(descs)} polígonos con textos distintos en la cuadrícula; "
                       "se resume el de mayor área.")
        qu = sorted([q for q in qs if L.misma_unidad(q.get("unidad") or "", nom)],
                    key=lambda q: (ORDEN_GRADO.get(str(q.get("grado")), 5), q.get("km") or 99))
        if propia:
            pass
        elif qu:
            q = qu[0]
            ox = ", ".join(f"{_ox(k_)} {_num(q[k_], 2)} %" for k_ in OXIDOS.get(mat, ()) if isinstance(q.get(k_), (int, float)))
            vin.append(f"Química|: {len(qu)} análisis de esta unidad a ≤ 10 km; el mejor, {q.get('sitio', '—')} ({q.get('celda', '—')}, "
                       f"a {_num(q.get('km') or 0, 1)} km{', ' + str(q['anio']) if q.get('anio') else ''}): grado «{q.get('grado', '—')}»"
                       + (f" ({ox})" if ox else "") + ".")
            for q_ in qu:
                usados |= _docs_quimica(q_)
        else:
            vin.append(f"Química|: sin análisis de {mtxt} de esta unidad a ≤ 10 km.")
        e = None if propia else ev.para_unidad_materia(cod, nom, mat)
        if e:
            usados |= _docs_ev(e)
            vin.append(f"Biblioteca|: {_texto_biblioteca(e, 260, mat, nom)}")
        elif not propia:
            vin.append("Biblioteca|: " + ("ningún documento de la biblioteca que cubra el área nombra esta unidad." if disp
                                          else "sin lectura de los boletines en el servidor (la biblioteca completa está en la laptop)."))
        if u.get("libre") is not None:
            vin.append(f"Prioridad libre|: {_num(u.get('libre') or 0, 0)} ha libres y {_num(u.get('negociable') or 0, 0)} ha en concesión; "
                       f"pasa el {_num(u.get('pasa') or 0)} % de su parte visible ({_y([x[1] for x in _activos(p)])} con percentiles de la propia unidad).")
        secc.append({"titulo": f"{k + 1}. {nom} · clase {u.get('clase', '—')} · {_num(u.get('ha') or 0, 0)} ha", "vinetas": vin})
        niv = lec["nivel"] if lec else "no"
        resumen.append({"orden": (vidrio_desc.ORDEN_NIVEL[niv], -(lec["p"] if lec else 0), -(u.get("libre") or 0), nom),
                        "nombre": nom, "nivel": niv, "libre": u.get("libre") or 0, "q": qu[0] if qu else None,
                        "cita": _cita_valida(e, nom), "parrafos": _hay_parrafos(e), "lee": bool(lec),
                        "clase_carta": cl_u[0] if cl_u else ""})
    if resumen and propia:
        ab = [_corto(r["nombre"]) for r in resumen if r["clase_carta"] in ("A", "B")]
        cc = [_corto(r["nombre"]) for r in resumen if r["clase_carta"] == "C"]
        no = [_corto(r["nombre"]) for r in resumen if not r["clase_carta"]]
        partes = ([f"nombra {mtxt} como roca de interés (clase A o B) en {_y(ab)}"] if ab else []) \
            + ([f"solo como mención secundaria (clase C, verificar) en {_y(cc)}"] if cc else []) \
            + ([f"no la nombra en {_y(no)}"] if no else [])
        par = [f"Unidades elegidas para la Prioridad libre: {len(uds)}. Con las palabras definidas por el usuario, la carta "
               + "; ".join(partes) + ".",
               f"La app no tiene para {mtxt} una lectura de aptitud, un ranking nacional, química ni criterios para los boletines: "
               f"la decisión depende del muestreo de canal ({QUIMICA.get(mat, 'óxidos mayores')}), la mineralogía (DRX) y el campo."]
        secc.append({"titulo": "Síntesis bibliográfica", "parrafos": par})
    elif resumen:
        resumen.sort(key=lambda r: r["orden"])
        mejor = resumen[0]
        if mejor["lee"]:
            par = [f"Unidades elegidas para la Prioridad libre: {len(uds)}. Por la descripción de la carta, la más favorable para "
                   f"{mtxt} es {mejor['nombre']} (aptitud {mejor['nivel']}, {_num(mejor['libre'], 0)} ha libres)."]
        else:
            par = [f"Unidades elegidas para la Prioridad libre: {len(uds)}. La carta no nombra la roca de {mtxt} en ninguna de "
                   "ellas: la decisión depende de la química y del campo."]
        con_q = [r for r in resumen if r["q"]]
        if con_q:
            r = min(con_q, key=lambda r: (ORDEN_GRADO.get(str(r["q"].get("grado")), 5), r["q"].get("km") or 99))
            par.append(f"El mejor análisis químico de las unidades elegidas es {r['q'].get('sitio', '—')} ({_corto(r['nombre'])}, a "
                       f"{_num(r['q'].get('km') or 0, 1)} km): grado «{r['q'].get('grado', '—')}».")
        else:
            par.append(f"Ninguna de las unidades elegidas tiene análisis químicos de {mtxt} a ≤ 10 km.")
        ci = mejor["cita"]
        if not ci and mejor["parrafos"] and mejor["lee"]:
            par.append(f"En la biblioteca ningún párrafo describe {_corto(mejor['nombre'])} por sí sola como apta o de aptitud media "
                       f"para {mtxt}: confirmar en campo.")
        elif ci and mejor["lee"]:
            par.append(f"En la biblioteca, el mejor párrafo de {_corto(mejor['nombre'])} es {_NIV[ci['nivel']]} para {mtxt} "
                       f"({_doc(ci['codigo'])}, p. {ci['pagina']})"
                       + (": coincide con la carta." if vidrio_desc.ORDEN_NIVEL[ci["nivel"]] <= mejor["orden"][0] else
                          ", menos favorable que la carta: revisar esa página."))
        malas = [r["nombre"] for r in resumen if r["orden"][0] >= 2]
        if malas:
            par.append("Con lectura baja o sin la roca en la descripción: " + ", ".join(_corto(x) for x in malas)
                       + ". Conviene revisarlas en campo antes de incluirlas.")
        par.append(f"La lectura es del texto de la carta y de los boletines, no un análisis químico: confirmar con muestreo de canal "
                   f"({QUIMICA.get(mat, 'óxidos mayores')}) y mineralogía (DRX).")
        secc.append({"titulo": "Síntesis bibliográfica", "parrafos": par})
    else:
        secc.append({"titulo": "Unidades elegidas", "parrafos": ["No se eligió ninguna unidad para la Prioridad libre."]})
    docs = _lista_docs(usados)
    if docs:
        secc.append({"titulo": "Documentos citados", "vinetas": docs})
    return laminas.pagina_texto({**_base(p), "titulo": f"Análisis bibliográfico de las unidades elegidas · {laminas.nombre_area(c)}",
                                 "fuente": f"INGEMMET · carta geológica, boletines y química de {mtxt}", "secciones": secc})


# ------------------------------------------------------------------ ESTRATIGRAFÍA Y LUGARES CITADOS (boletines)
def estratigrafia(p: dict) -> bytes:
    """ESTRATIGRAFÍA Y LUGARES CITADOS EN LOS BOLETINES (29/11/2026, pedido del usuario: «incorporar mapas, estratigrafía
    y hacer un mejor análisis»). Por unidad (las analizadas): espesor, contactos y edad según los boletines que cubren
    la cuadrícula; tabla de canteras con química y lugares que los boletines citan dentro de la cuadrícula (los números
    son los de la lámina «Lugares citados»); y la figura de la columna estratigráfica del boletín.
    COHERENCIA (27/12/2026, pedido del usuario: «me pones una columna estratigráfica que no es»): las citas se leen con
    los criterios de la materia prima del informe (evidencia_bib.para_unidad_materia), se descartan las oraciones sobre
    vetas o cuerpos mineralizados (no dan el espesor ni la edad de la unidad) y la columna solo va si incluye alguna de
    las unidades analizadas (nunca la de otra zona)."""
    import evidencia_bib as ev
    import lectura_materias as L
    c = p["celda"]
    cod = _cod(c)
    mat = _material(p)
    nombres = _nombres_unidades(p)
    secc = []
    usados: set[str] = set()
    vin_u = []
    for nom in nombres[:6]:
        # el espesor, los contactos y la edad son de la UNIDAD, no de la materia prima: las del usuario (sin lectura propia
        # de los boletines) usan la evidencia general de la unidad
        e = ev.para_unidad(cod, nom) if _propia(p) else ev.para_unidad_materia(cod, nom, mat)
        if not e:
            continue
        est = e.get("estratigrafia") or {}
        partes = []
        for tipo, rot in (("espesor", "Espesor"), ("contacto", "Contactos"), ("edad", "Edad")):
            for x in (est.get(tipo) or []):
                t = None if L.metalico(x["texto"]) else ev.extracto_estrat(x["texto"], nom, tipo)
                if not t:                # de vetas, de OTRA unidad o sin el dato: la siguiente
                    continue
                partes.append(f"{rot}: «{t}» ({_doc(x['codigo'])}, p. {x['pagina']}{', OCR' if x.get('ocr') else ''})")
                usados.add(x["codigo"])
                break
        if partes:
            vin_u.append(f"{_corto(nom)}|: " + " ".join(partes))
    secc.append({"titulo": "Estratigrafía según los boletines",
                 "parrafos": ["Oraciones de los boletines de INGEMMET que cubren la cuadrícula sobre el espesor, las relaciones de "
                              "contacto y la edad de cada unidad analizada (lectura automática del texto, sin las que tratan de vetas "
                              "o cuerpos mineralizados; confirmar en el PDF)."],
                 "vinetas": vin_u or ["Los boletines de la biblioteca no dan espesor, contactos ni edad de estas unidades."]})
    pts = ev.puntos(cod, mat)
    if pts:
        niv = {"alta": "apta", "media": "media", "baja": "baja", "no": "no apta"}
        secc.append({"titulo": "Canteras y lugares citados en la cuadrícula",
                     "tabla": {"cab": ["N.º", "Lugar", "Unidad", "Dato", "Fuente"], "anchos": [0.07, 0.29, 0.2, 0.26, 0.18],
                               "filas": [[str(q["n"]), q["nombre"][:38], (q.get("unidad") or "—")[:26],
                                          q["detalle"] if q["clase"] == "cantera" else f"{niv.get(q.get('nivel'), 'cantera/ocurrencia')}"
                                          + (f" · {q['detalle']}" if q.get("detalle") else ""), q["ref"]] for q in pts[:14]],
                               "nota": "Los números corresponden a la lámina «Lugares citados en los boletines». Lugares ubicados por "
                                       "su nombre (poblados del INEI, OpenStreetMap) o por coordenadas UTM escritas en el boletín."}})
        for q in pts:
            usados.add(q["ref"].split(",")[0].replace("Bol.", "").strip())
        mejores = [q for q in pts if q["clase"] == "lugar" and q.get("nivel") in ("alta", "media")][:2]
        if mejores:
            secc.append({"titulo": "Lo que dicen de esos lugares",
                         "vinetas": [f"{q['n']}. {q['nombre']}|: «{q['cita'][:300]}{'…' if len(q['cita']) > 300 else ''}» ({q['ref']})"
                                     for q in mejores]})
    elif _propia(p):
        secc.append({"titulo": "Canteras y lugares citados en la cuadrícula",
                     "parrafos": [f"La app ubica los lugares citados en los boletines solo para las materias primas de la planta "
                                  f"(arena silícea, dolomita, caliza y feldespatos); para {_mat_txt(p)}, buscar sus palabras "
                                  f"({_palabras_txt(mat) or _mat_txt(p)}) en la Biblioteca."]})
    else:
        roca = "roca silícea" if mat == SILICE else _mat_txt(p)
        secc.append({"titulo": "Canteras y lugares citados en la cuadrícula",
                     "parrafos": [f"Ningún documento de la biblioteca ubica una cantera o un lugar con {roca} dentro de la cuadrícula."]})
    cols = ev.columnas(cod, nombres, maximo=1) if nombres else []
    nom_de = {ev.nombre_clave(n): _corto(n) for n in nombres}
    if cols:
        col = cols[0]
        usados.add(col["codigo"])
        regional = bool(col.get("regional"))
        secc.append({"titulo": "Columna estratigráfica regional (boletín)" if regional else "Columna estratigráfica (boletín)",
                     "alto_img": 1180,
                     **({"parrafos": [f"Ningún boletín local de esta zona trae una columna con estas unidades; la del {_doc(col['codigo'])} "
                                      "es REGIONAL: ubica las unidades en la secuencia de la región, no es una sección medida aquí."]}
                        if regional else {}),
                     "imagenes": [{"archivo": str(ev.CARPETA_COLUMNAS / col["imagen"]),
                                   "pie": f"{col['titulo']} — {_doc(col['codigo'])}, p. {col['pagina']}"
                                          + (" (columna regional)" if regional else "")
                                          + f". Unidades analizadas en la figura: {', '.join(nom_de.get(x, x.capitalize()) for x in col['comunes'])}."}]})
    elif nombres:
        secc.append({"titulo": "Columna estratigráfica (boletín)",
                     "parrafos": ["Ninguna de las columnas estratigráficas tomadas de los boletines que cubren el área incluye "
                                  + ", ".join(_corto(n) for n in nombres[:6]) + "; no se pone la columna de otra zona."]})
    docs = _lista_docs(usados)
    if docs:
        secc.append({"titulo": "Documentos citados", "vinetas": docs})
    return laminas.pagina_texto({**_base(p), "titulo": f"Estratigrafía y lugares citados en los boletines · {laminas.nombre_area(c)}",
                                 "fuente": "INGEMMET · boletines Serie A y Serie B (biblioteca: texto y OCR)", "secciones": secc})


# ------------------------------------------------------------------ FIGURAS Y TABLAS DE LOS DOCUMENTOS
_TIPO_FIG = {"foto": "Fotografía", "tabla": "Tabla", "figura": "Figura", "columna": "Columna", "grafico": "Gráfico", "mapa": "Mapa"}


def figuras(p: dict) -> bytes:
    """FIGURAS Y TABLAS de boletines, tesis y artículos de la biblioteca (24/12/2026, pedido del usuario: «guarda también
    imágenes y tablas que me puedan servir en el informe PDF»): hasta 4 (fotos de afloramientos y canteras, tablas de
    química, DRX o granulometría…) de la materia prima, ubicadas en la cuadrícula o cerca, o de una unidad de la
    cuadrícula en un estudio local. Cada una con su leyenda original, documento, año y página."""
    import evidencia_bib as ev
    c = p["celda"]
    nombres = _nombres_unidades(p)
    figs = ev.figuras(_cod(c), _material(p), nombres, maximo=12)
    if (p.get("extra") or {}).get("sin_fotos_locales"):
        # los antecedentes del mismo informe ya muestran las fotos de los estudios locales: no se repiten aquí
        ya = {f["imagen"] for f, _ in _fotos_de_locales(_locales(p))}
        figs = [f for f in figs if f["imagen"] not in ya]
    fotos = [f for f in figs if f["tipo"] != "tabla"][:2]
    tablas = [f for f in figs if f["tipo"] == "tabla"][:2]
    elegidas = fotos + tablas
    if len(elegidas) < 4:                                  # completa con lo que haya
        elegidas += [f for f in figs if f not in elegidas][: 4 - len(elegidas)]

    def pie(f):
        donde = ("en la cuadrícula" if f["nivel"] == 0 else f"a {f['km']} km" if f.get("km") else "")
        lug = f" · {f['lugar']} ({donde})" if f.get("lugar") else (f" · unidad {', '.join(x.capitalize() for x in f['comunes'])}"
                                                                    if f.get("comunes") else "")
        anio = f", {f['anio']}" if f.get("anio") else ""
        return f"{f['titulo'][:170]} — {f['codigo']}{anio}, p. {f['pagina']}{lug}{' · leído de imagen' if f.get('ocr') else ''}"
    secc = [{"titulo": "Qué se muestra",
             "parrafos": ["Figuras y tablas tomadas de los boletines, tesis y artículos de la biblioteca que tratan de la materia "
                          "prima y que se refieren a esta cuadrícula: por un lugar o coordenada dentro de ella o a menos de 12 km, "
                          "o por una unidad de la cuadrícula en un estudio local. Van con su leyenda original; si dos documentos "
                          "tratan el mismo lugar, va primero el más reciente."]}]
    if not elegidas:
        secc.append({"titulo": "Sin figuras", "parrafos": ["Ningún documento de la biblioteca trae una figura o tabla de esta materia "
                                                            "prima ubicada en la cuadrícula o cerca de ella."]})
    for i, f in enumerate(elegidas):
        secc.append({"titulo": f"{_TIPO_FIG.get(f['tipo'], 'Figura')} {i + 1}", "nueva_columna": i == 2 and len(elegidas) > 2,
                     "alto_img": 470, "imagenes": [{"archivo": str(ev.CARPETA_FIGURAS / f["imagen"]), "pie": pie(f)}]})
    return laminas.pagina_texto({**_base(p), "titulo": f"Figuras y tablas de los documentos · {laminas.nombre_area(c)}",
                                 "fuente": "Biblioteca: boletines de INGEMMET, tesis y artículos (texto y OCR)", "secciones": secc})


# ------------------------------------------------------------------ ANÁLISIS
def analisis(p: dict) -> bytes:
    import relieve
    c = p["celda"]
    zonas = p.get("zonas_s2") or []       # [{unidad, clase, ha, ndvi, bsi, ferr, arcilla}]
    im = p.get("imagen") or {}
    L = p.get("libres") or {}
    restr = p.get("restricciones") or []
    pl = p.get("prioridad") or {}
    ha_celda = max(float(p.get("ha_celda") or 1), 1)
    area_ = "concesión" if _es_conc(c) else "cuadrícula"
    secc = []
    # satélite
    secc.append({"titulo": "Imagen satelital",
                 "vinetas": [f"Toma Sentinel-2|: {im.get('fecha') or '—'} (hora de Perú), {_pct(im.get('nubes'))} % de nubes en la "
                             f"{area_} y {_pct(im.get('vegetacion'))} % de vegetación. Sentinel-2 ve el suelo en el "
                             f"{_num(float(p.get('pct_valida') or 0), 0)} % de la {area_}; el resto (vegetación densa, sombra, agua) no se evalúa.",
                             "Imagen geológica (SWIR 12-11-2)|: separa las rocas por su respuesta en el infrarrojo de onda corta; "
                             + ("las areniscas y cuarcitas claras se ven en tonos claros." if _material(p) == SILICE
                                else "las rocas claras y sin vegetación se ven en tonos claros.")]})
    con = [z for z in zonas if z.get("ndvi") is not None]
    if con:
        ab = [z for z in con if z.get("clase") in ("A", "B")] or con
        mas_desnuda = max(ab, key=lambda z: z["bsi"])
        mas_cubierta = max(ab, key=lambda z: z["ndvi"])
        mas_fe = max(ab, key=lambda z: z["ferr"])
        menos_fe = min(ab, key=lambda z: z["ferr"])
        if len(ab) == 1:                 # una sola unidad: no hay «la más desnuda» ni «la más cubierta»
            vin = [f"NDVI y BSI|: {_corto(ab[0]['unidad'])} tiene un NDVI medio de {ab[0]['ndvi']:.0f} (vegetación) y un BSI de "
                   f"{ab[0]['bsi']:.0f} (suelo y roca desnuda), en percentil de la {area_}."]
        else:
            vin = [f"NDVI y BSI|: entre las unidades de interés, {_corto(mas_desnuda['unidad'])} es la más desnuda (BSI {mas_desnuda['bsi']:.0f}) "
                   f"y {_corto(mas_cubierta['unidad'])} la más cubierta por vegetación (NDVI {mas_cubierta['ndvi']:.0f})."]
        if mas_fe is not menos_fe:
            vin.append(f"Anomalías ferruginosas|: más altas en {_corto(mas_fe['unidad'])} ({mas_fe['ferr']:.0f}) y más bajas en "
                       f"{_corto(menos_fe['unidad'])} ({menos_fe['ferr']:.0f}).")
        sin_arc = _sin_arcilla(p)
        if sin_arc:                      # dolomita y caliza: la arcilla no filtra (el carbonato también sube B11/B12)
            vin.append(f"Arcillas|: {_nota_arcilla(p)}")
        else:
            arc = max(con, key=lambda z: z.get("arcilla") or 0)
            vin.append(f"Arcillas|: la unidad con más arcilla sobre el corte es {_corto(arc['unidad'])} ({arc.get('arcilla') or 0:.0f} % de lo visible)."
                       + (f" {_aviso_b12(p)}" if _aviso_b12(p) else ""))
        secc.append({"titulo": f"Índices espectrales (relativos a la {area_}, 0–100)", "vinetas": vin,
                     "tabla": {"cab": ["Unidad", "Clase", "Área", "NDVI", "BSI", "Ferrug."] + ([] if sin_arc else ["Arcilla*"]),
                               "anchos": [0.36, 0.10, 0.18, 0.12, 0.12, 0.12] if sin_arc else [0.30, 0.09, 0.15, 0.11, 0.11, 0.12, 0.12],
                               "filas": [[_corto(z["unidad"]), z.get("clase", ""), f"{_num(z['ha'], 0)} ha", f"{z['ndvi']:.0f}",
                                          f"{z['bsi']:.0f}", f"{z['ferr']:.0f}"] + ([] if sin_arc else [f"{z.get('arcilla') or 0:.0f} %"])
                                         for z in con[:10]],
                               "nota": f"NDVI, BSI y ferruginosa = posición media de la unidad en la {area_} (percentil 0–100)."
                                       + ("" if sin_arc else " *Arcilla = % de lo visible sobre el corte.")}})
    # condición legal
    vin = []
    if restr:
        tot = sum(r.get("pct", 0) for r in restr)
        lista = "; ".join(f"{r['nombre']}: {_minus(r.get('tipo') or 'área reservada')}, {_num(r['pct'])} %, "
                          f"{'no concesionable' if r.get('nivel') == 'prohibido' else 'restringido'}" for r in restr[:4])
        vin.append(f"Áreas protegidas|: {_num(tot)} % de la {area_}. {lista}.")
    else:
        vin.append(f"Áreas protegidas|: ninguna dentro de la {area_}.")
    if L:
        nco = int(L.get("n_concesiones") or 0)
        vin.append(f"Concesiones|: {nco} derecho{'s' if nco != 1 else ''} minero{'s' if nco != 1 else ''} "
                   f"cubre{'n' if nco != 1 else ''} el {_num(L.get('concesiones_pct') or 0)} % de la {area_}.")
        no_apto = sorted(L.get("no_apto") or [], key=lambda x: -x.get("ha", 0))
        na = "; ".join(f"{x['texto']} {_num(100 * x['ha'] / ha_celda)} %" for x in no_apto[:4])
        vin.append(f"Zonas libres|: {_num(L.get('util_pct') or L.get('libre_pct') or 0)} % libre y utilizable."
                   + (f" Libre pero no apto para cantera: {na}." if na else ""))
    secc.append({"titulo": "Condición legal y uso del suelo", "nueva_columna": True, "vinetas": vin})
    # geología y relieve
    ab_all = [z for z in zonas if z.get("clase") in ("A", "B")]
    vin = [f"Geología de interés|: {len(ab_all)} zona{'s' if len(ab_all) != 1 else ''} A/B ("
           + ", ".join(f"{_corto(z['unidad'])} {_num(z['ha'], 0)} ha" for z in sorted(ab_all, key=lambda z: -z["ha"])[:4])
           + "); la clase C es «verificar»." if ab_all else f"Geología de interés|: sin zonas A/B en la {area_}."]
    try:
        z, _ = relieve.dem(c["sur"], c["oeste"], c["norte"], c["este"])
        gy, gx = np.gradient(np.nan_to_num(z, nan=float(np.nanmin(z))), 30.0)
        pend = np.degrees(np.arctan(np.hypot(gx, gy)))
        vin.append(f"Topografía|: cotas de {_num(float(np.nanmin(z)), 0)} a {_num(float(np.nanmax(z)), 0)} m (desnivel "
                   f"{_num(float(np.nanmax(z) - np.nanmin(z)), 0)} m); pendiente media {np.nanmean(pend):.0f}° y el 10 % del terreno "
                   f"supera {np.nanpercentile(pend, 90):.0f}°.")
    except Exception:  # noqa: BLE001
        pass
    if p.get("ruta_km"):
        vin.append(f"Acceso|: {_num(p['ruta_km'], 0)} km por carretera desde la planta "
                   f"({_num(p.get('ruta_pista') or 0, 0)} km asfaltados, {_num(p.get('ruta_trocha') or 0, 0)} km de trocha).")
        if p.get("ruta_camion"):
            vin.append(f"Camión|: {p['ruta_camion']}")
        if p.get("ruta_inicio"):
            vin.append(f"Punto de inicio (planta)|: {p['ruta_inicio']}")
        if p.get("ruta_destino"):
            vin.append(f"Punto de destino|: {p['ruta_destino']}")
    for pt in (p.get("petitorios") or [])[:4]:
        nc = len(pt.get("cuadriculas") or [])
        vin.append(f"{'Mi petitorio' if pt.get('propio') else 'Petitorio propuesto P' + str(pt.get('n', ''))}|: {nc} cuadrícula{'s' if nc != 1 else ''} de 100 ha ({_num(nc * 100, 0)} ha, "
                   f"UTM WGS84 zona {pt.get('zona', '')} S) con {_num(float(pt.get('libre') or 0) + float(pt.get('libreR') or 0), 0)} ha "
                   f"de la base elegida libres y {_num(pt.get('conc') or 0, 0)} ha sobre concesiones (INGEMMET solo otorga lo libre).")
    secc.append({"titulo": "Geología y relieve", "vinetas": vin})
    # COSTO PUESTO EN PLANTA (27/12/2026, definición del usuario): en SOLES con los montos que él ingresa en la app (costos.ts):
    # pago por tonelada + flete por tonelada + pago por km de transporte (+ acopio) con los km de la ruta del informe
    co = p.get("costo") or {}
    if co.get("partidas"):
        par_c = [f"Estimación por tonelada puesta en la planta desde {co.get('destino') or 'el punto de la ruta'} "
                 f"({_num(co.get('km_total') or 0, 1)} km por carretera): {_soles(co.get('total'))} por tonelada."]
        if co.get("total_cantidad") is not None and co.get("toneladas"):
            par_c.append(f"Total aproximado para {_num(co['toneladas'], 0)} t: {_soles(co['total_cantidad'])}.")
        par_c.append("Montos ingresados por el usuario: " + "; ".join(co.get("parametros") or []) + ".")
        filas = [[x.get("concepto", ""), x.get("detalle", ""), _soles(x.get("soles_t"), sin_prefijo=True)] for x in co["partidas"]]
        filas.append(["Total por tonelada", "", _soles(co.get("total"), sin_prefijo=True)])
        if co.get("total_cantidad") is not None and co.get("toneladas"):
            filas.append([f"Total para {_num(co['toneladas'], 0)} t", "", _soles(co["total_cantidad"], sin_prefijo=True)])
        secc.append({"titulo": "Costo puesto en planta", "parrafos": par_c,
                     "tabla": {"cab": ["Concepto", "Cálculo", "Soles (S/)"], "anchos": [0.30, 0.50, 0.20], "filas": filas,
                               "nota": "Km = ruta por carretera de la planta al punto (pista, trocha y tramo sin vía). "
                                       "Montos del usuario; la cifra es aproximada."}})
    # síntesis
    par = []
    if pl:
        cond = _y([x[2] for x in _activos(p)])
        par.append(f"La Prioridad libre (unidades elegidas{' que cumplen a la vez ' + cond if cond else ''}, menos áreas protegidas) suma "
                   f"{_num(pl.get('libre') or 0, 0)} ha libres y {_num(pl.get('negociable') or 0, 0)} ha en concesiones tituladas o en trámite.")
        mejor = pl.get("mejor")
        if mejor:
            par.append(f"La unidad con más superficie libre y limpia es {_corto(mejor['unidad'])} ({_num(mejor['ha'], 0)} ha libres).")
    pn = p.get("prioridad_ndvi") or {}
    if pn:
        otros = [x[3] for x in _activos(p) if x[0] != "ndvi"] or ["el hierro"]
        par.append(f"Con solo la geología elegida y el NDVI (roca que aflora, NDVI < {pn.get('corte', '—')} dentro de cada unidad, sin "
                   f"descontar {_y(otros, 'ni')}), la Prioridad geología + NDVI suma {_num(pn.get('libre') or 0, 0)} ha libres y "
                   f"{_num(pn.get('negociable') or 0, 0)} ha en concesiones tituladas o en trámite"
                   + (f". La diferencia frente a la Prioridad libre, {_num(max(0, (pn.get('libre') or 0) - (pl.get('libre') or 0)), 0)} ha "
                      f"libres, corresponde a lo que {'descartan' if len(otros) > 1 else 'descarta'} {_y(otros)}." if pl else "."))
    if not par:
        par.append("Sin Prioridad libre calculada: la evaluación se apoya en la geología, la condición legal y el relieve.")
    secc.append({"titulo": "Conclusiones", "recuadro": True, "parrafos": par})
    quim = QUIMICA.get(_material(p), "óxidos mayores")
    rec = [f"Muestreo|: de canal en las zonas libres de las unidades elegidas, con análisis químico ({quim}) y "
           + ("granulometría" if _material(p) == SILICE else "mineralogía (DRX)") + ", antes de cualquier petitorio.",
           "Catastro|: verificar en GEOCATMIN el mismo día de presentar el petitorio; INGEMMET solo otorga la parte libre.",
           "Campo|: recorrer el acceso indicado en la lámina de ruta y confirmar los contactos geológicos y el espesor útil.",
           "Laboratorio|: los índices satelitales son relativos y no reemplazan el análisis químico ni mineralógico."]
    if any(r.get("nivel") != "prohibido" for r in restr):
        rec.append("Permisos|: en las áreas restringidas, consultar a la autoridad competente (SERNANP, ANA, SERFOR…) antes de operar.")
    secc.append({"titulo": "Recomendaciones", "vinetas": rec})
    return laminas.pagina_texto({**_base(p), "titulo": "Síntesis, conclusiones y recomendaciones",
                                 "fuente": "Sentinel-2 · INGEMMET · Copernicus DEM", "secciones": secc})


# ---------------------------------------------------------------- CONDICIÓN SOCIAL (26/12/2026, pedido del usuario)
COLOR_SOCIAL = {"campesina": (190, 75, 60), "nativa": (217, 119, 6), "pueblo": (147, 51, 234), "piaci": (190, 24, 93)}


def _fecha_peru(iso: str) -> str:
    """dd/mm/aaaa en hora de Perú (UTC−5) de una fecha ISO en UTC."""
    from datetime import datetime, timedelta
    try:
        return (datetime.fromisoformat(str(iso)) - timedelta(hours=5)).strftime("%d/%m/%Y")
    except ValueError:
        return _fecha_txt(str(iso)[:10])


def _poligono_area(c: dict):
    from shapely.geometry import Polygon, box
    if c.get("poligono") and len(c["poligono"]) >= 3:
        return Polygon(c["poligono"])
    return box(c["oeste"], c["sur"], c["este"], c["norte"])


def _plano_social(pol, geoms: list, conflictos: list[dict], ancho: int, alto: int, punto: dict | None = None):
    """Satélite del área con las comunidades (relleno por tipo y número), el ámbito de pueblos indígenas (solo borde),
    el borde del área, los conflictos registrados (triángulos numerados) y el punto de destino de la ruta.
    Devuelve (imagen, ¿se dibujó el punto?)."""
    from PIL import ImageDraw
    L = laminas
    o, s, e, n = pol.bounds
    img, mr = L.satelite(o, s, e, n, ancho, alto, margen=0.18)
    dm = ImageDraw.Draw(img, "RGBA")
    f_n = L._fuente(15, True)
    numero = 0
    for nombre, clave, g_ in geoms:
        col = COLOR_SOCIAL.get(clave, (120, 120, 120))
        partes = getattr(g_, "geoms", [g_])
        for pol_ in partes:
            if pol_.geom_type != "Polygon":
                continue
            pts = [mr.geo_px(x, y) for x, y in pol_.exterior.coords]
            if clave == "pueblo":
                dm.line(pts, fill=col + (230,), width=3)
            else:
                dm.polygon(pts, fill=col + (95,), outline=col + (255,))
                dm.line(pts, fill=col + (255,), width=3)
        if clave != "pueblo":
            numero += 1
            x, y = mr.geo_px(g_.representative_point().x, g_.representative_point().y)
            dm.ellipse([x - 15, y - 15, x + 15, y + 15], fill=(255, 255, 255, 240), outline=col + (255,), width=3)
            dm.text((x, y), str(numero), font=f_n, fill=(20, 24, 31, 255), anchor="mm")
    pts = [mr.geo_px(x, y) for x, y in pol.exterior.coords]
    dm.line(pts, fill=(0, 0, 0, 255), width=7)
    dm.line(pts, fill=(34, 211, 238, 255), width=3)
    for i, cf in enumerate(conflictos[:9], 1):
        x, y = mr.geo_px(cf["lon"], cf["lat"])
        if 0 <= x <= ancho and 0 <= y <= alto:
            dm.polygon([(x, y - 17), (x - 15, y + 11), (x + 15, y + 11)], fill=(250, 204, 21, 245), outline=(0, 0, 0, 255))
            dm.text((x, y + 2), str(i), font=L._fuente(13, True), fill=(20, 24, 31, 255), anchor="mm")
    puesto = False
    if punto:
        x, y = mr.geo_px(punto["lon"], punto["lat"])
        if 14 <= x <= ancho - 14 and 14 <= y <= alto - 14:
            L.dibujar_punto_ruta(dm, x, y, r=13)
            puesto = True
    nx, ny = ancho - 40, 30
    dm.polygon([(nx, ny), (nx - 13, ny + 34), (nx, ny + 26), (nx + 13, ny + 34)], fill=(255, 255, 255, 235), outline=(0, 0, 0, 255))
    dm.text((nx, ny + 50), "N", font=L._fuente(19, True), fill=(255, 255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0, 255))
    return img.convert("RGB"), puesto


def social(p: dict) -> bytes:
    """Condición social del área: comunidades campesinas y nativas, ámbito de pueblos indígenas, reservas PIACI y
    conflictos registrados por la Defensoría, con plano, notas de límites de la información y qué verificar."""
    import social as soc
    b = _base(p)
    c = p["celda"]
    pol = _poligono_area(c)
    zonas = [{"id": i, "unidad": z.get("unidad"), "clase": z.get("clase"), "geometria": z.get("geometria")}
             for i, z in enumerate(p.get("zonas") or []) if z.get("geometria")]
    r = soc.consultar(pol, zonas)
    com, pue, pia, conf = r["comunidades"], r["pueblos"], r["piaci"], r["conflictos"]
    area = laminas.nombre_area(c)
    # resumen
    if com:
        ha = sum(x["ha"] for x in com)
        pct = sum(x["pct"] for x in com)
        res = (f"El área ({area}) se superpone con {len(com)} comunidad{'es' if len(com) != 1 else ''} "
               f"({'campesinas' if all(x['clave'] == 'campesina' for x in com) else 'campesinas o nativas'}) registrada"
               f"{'s' if len(com) != 1 else ''} en la capa oficial: {_num(ha, 0)} ha, {_num(min(pct, 100), 1)} % del área. "
               "En esos sectores el terreno superficial es de la comunidad: cualquier exploración o explotación requiere "
               "su acuerdo, aprobado por la asamblea.")
    else:
        res = (f"La capa oficial no registra comunidades campesinas ni nativas dentro del área ({area}). "
               + ("En este departamento la capa está muy incompleta, así que esto NO prueba que no haya comunidad: "
                  "debe verificarse." if (r.get("campesinas_en_departamento") or 0) < 100 else
                  "Aun así debe verificarse en campo y en los registros públicos."))
    if pue:
        res += (f" El área está en el ámbito referencial del pueblo indígena {', '.join(sorted({x['nombre'] for x in pue}))} "
                "(Ministerio de Cultura): si se confirma una comunidad de ese pueblo, corresponde consulta previa.")
    if pia:
        res += " ATENCIÓN: se superpone con una reserva o solicitud para pueblos en aislamiento (PIACI): no es viable."
    if conf:
        res += (f" La Defensoría del Pueblo registró {len(conf)} conflicto{'s' if len(conf) != 1 else ''} social"
                f"{'es' if len(conf) != 1 else ''} a menos de {r['km_conflictos']} km (datos hasta 2016–2017).")
    secc: list[dict] = [{"titulo": "Resumen", "parrafos": [res], "recuadro": True}]
    # plano
    try:
        plano, en_plano = _plano_social(pol, r.get("_geoms") or [], conf, laminas.TEXTO_W, 700, laminas.punto_ruta(p))
        pie = ("Plano: comunidades campesinas (rojo), nativas (ámbar) y reservas PIACI (magenta) numeradas como en la "
               "tabla; ámbito de pueblo indígena (borde violeta); conflictos registrados (triángulos amarillos); "
               "borde del área (celeste)" + ("; destino de la ruta (punto verde)" if en_plano else "")
               + ". Fondo: Esri World Imagery.")
        secc.append({"titulo": "Plano", "imagenes": [{"img": plano, "pie": pie}], "alto_img": 700})
    except Exception:  # noqa: BLE001
        pass
    if com or pia:
        filas = [[str(i), x["nombre"], x["tipo"].replace("Comunidad ", "C. "), x["lugar"] or "—",
                  _num(x["ha"], 0), _num(x["pct"], 1), x["pueblo"] or "—"] for i, x in enumerate(com + pia, 1)]
        secc.append({"titulo": "Comunidades y reservas en el área", "tabla": {
            "cab": ["N.º", "Nombre", "Tipo", "Distrito, provincia, departamento", "ha", "% área", "Pueblo"],
            "anchos": [0.05, 0.22, 0.14, 0.27, 0.09, 0.09, 0.14], "filas": filas, "compacta": True,
            "nota": "ha y % = superficie de cada comunidad DENTRO del área analizada. Fuente: COFOPRI-MIDAGRI y "
                    "Ministerio de Cultura (GEOCATMIN, SERV_OTRAS_FUENTES)."}})
    filas_z = []
    for z in r.get("zonas") or []:
        for cm in z["comunidades"]:
            filas_z.append([_corto(z.get("unidad") or "—"), z.get("clase") or "—", cm["nombre"], cm["tipo"].replace("Comunidad ", "C. "),
                            _num(cm["pct"], 1)])
    if filas_z:
        secc.append({"titulo": "Zonas de interés dentro de comunidades", "tabla": {
            "cab": ["Unidad", "Clase", "Comunidad o ámbito", "Tipo", "% de la zona"],
            "anchos": [0.28, 0.08, 0.30, 0.20, 0.14], "filas": filas_z[:40], "compacta": True}})
    if conf:
        filas_c = [[str(i), _num(x["km"], 1) if x["km"] else "dentro", x["tipo"] or "—", x["fecha"] or "—",
                    (x["caso"] or "—")[:220]] for i, x in enumerate(conf[:12], 1)]
        secc.append({"titulo": "Conflictos sociales registrados (antecedente)", "tabla": {
            "cab": ["N.º", "km", "Tipo", "Último dato", "Caso"], "anchos": [0.05, 0.08, 0.15, 0.13, 0.59],
            "filas": filas_c, "compacta": True, "nota": r["nota_conflictos"]}})
    else:
        secc.append({"titulo": "Conflictos sociales registrados", "parrafos": [
            f"La capa de la Defensoría del Pueblo en GEOCATMIN no registra conflictos a menos de {r['km_conflictos']} km. "
            + r["nota_conflictos"]]})
    vin = [f"Qué significa «libre»|: {r['nota_legal']}",
           f"Límite de la información|: {r['nota_campesinas']}",
           "Qué verificar antes de invertir|: registro de comunidades de la Dirección Regional Agraria y partida registral "
           "en SUNARP; Base de Datos de Pueblos Indígenas del Ministerio de Cultura; municipalidad distrital; reporte "
           "mensual de conflictos de la Defensoría; visita de campo y conversación con las autoridades locales.",
           "Fuente|: " + r["fuente"] + f", consulta del {_fecha_peru(r['consultado'])}."]
    secc.append({"titulo": "Cómo leer esta página", "vinetas": vin})
    if r.get("avisos"):
        secc.append({"titulo": "Avisos", "vinetas": [f"No disponible|: {a}" for a in r["avisos"]]})
    return laminas.pagina_texto({**b, "titulo": f"Condición social · {area}",
                                 "fuente": "INGEMMET (COFOPRI-MIDAGRI · Cultura · Defensoría)", "secciones": secc})


# ------------------------------------------------------------------ CONTACTO CON ROCAS ÍGNEAS MÁS JÓVENES (31/12/2026)
# Pedido del usuario: la dolomía puede formarse por metasomatismo «siempre y cuando la roca volcánica o ígnea haya sido
# DESPUÉS de la carbonatada». Datos precalculados (contacto.py ← scripts/contacto_igneo.py): no consulta GEOCATMIN.
COLOR_CONTACTO = {"seg": (22, 163, 74), "pos": (245, 158, 11), "vol": (167, 139, 250)}
METODO_CONTACTO = (
    "Para cada polígono carbonatado de la carta (caliza, dolomía o mármol; la 1:100 000 solo donde no hay hoja 1:50 000) "
    "se buscan las rocas ígneas —intrusivas, subvolcánicas y volcánicas— a ≤ 3 km y se compara su edad con la del "
    "carbonato, ambas de la carta de INGEMMET (edad mínima y máxima de cada polígono; si la hoja no la trae, la del código "
    "de la unidad). Solo cuentan las ígneas MÁS JÓVENES: con certeza, si su edad máxima es menor o igual que la mínima del "
    "carbonato; posiblemente, si los rangos se superponen pero la ígnea puede ser más joven. Las más antiguas no pudieron "
    "alterar al carbonato y se descartan. La aureola es el carbonato a ≤ 1 km de una ígnea más joven: ahí los fluidos del "
    "magma pueden dolomitizarlo (dolomita hidrotermal, controlada por fallas y contactos; Davies y Smith, 2006), "
    "recristalizarlo (mármol) o convertirlo en skarn (Meinert et al., 2005). Es un indicio para orientar el muestreo, no "
    "una prueba: la dolomita de contacto suele ser ferrosa y la dolomía del Grupo Pucará es sedimentaria.")
REF_CONTACTO = [
    "Davies, G. R. y Smith, L. B., Jr. (2006). Structurally controlled hydrothermal dolomite reservoir facies: An overview. "
    "AAPG Bulletin, 90(11), 1641–1690.",
    "Meinert, L. D., Dipple, G. M. y Nicolescu, S. (2005). World skarn deposits. Economic Geology 100th Anniversary Volume, "
    "299–336.",
]


def _celdas_contacto(pol) -> list[str]:
    """Cuadrículas 1:25 000 que el área toca con superficie (una cuadrícula: ella misma)."""
    from shapely.geometry import box
    import concesion as cn
    o, s, e, n = pol.bounds
    out = []
    for ix in range(math.floor((o + 81.5) / 0.125), math.floor((e + 81.5) / 0.125) + 1):
        for iy in range(math.floor(-n / 0.125), math.floor(-s / 0.125) + 1):
            caja = box(-81.5 + ix * 0.125, -(iy + 1) * 0.125, -81.5 + (ix + 1) * 0.125, -iy * 0.125)
            if caja.intersects(pol) and caja.intersection(pol).area > 1e-7:
                cod = cn.celda(-(iy + 0.5) * 0.125, -81.5 + (ix + 0.5) * 0.125)
                if cod:
                    out.append(cod)
    return out


def _contacto_unidades(cods: list[str]) -> list[dict]:
    """Unidades carbonatadas de esas cuadrículas, juntas por nombre (ha, aureola, ígneas y descartadas)."""
    import contacto as ct
    por: dict[str, dict] = {}
    for cod in cods:
        d = ct.celda(cod)
        for u in (d or {}).get("unidades") or []:
            x = por.setdefault(u["unidad"], {"unidad": u["unidad"], "codigos": set(), "edad": u.get("edad"), "ha": 0.0,
                                             "aureola": {k: 0.0 for k in ct.CLASES}, "alteracion_ha": 0.0, "igneas": {},
                                             "antiguas": {}, "huellas": set(), "pucara": False, "dolomia": False, "escala": set()})
            x["ha"] += u.get("ha") or 0
            x["codigos"].update(c.strip() for c in (u.get("codigo") or "").replace("…", "").split(", ") if c.strip())
            for k in ct.CLASES:
                x["aureola"][k] += (u.get("aureola") or {}).get(k) or 0
            x["alteracion_ha"] += u.get("alteracion_ha") or 0
            x["huellas"].update(u.get("huellas") or [])
            x["pucara"] = x["pucara"] or bool(u.get("pucara"))
            x["dolomia"] = x["dolomia"] or bool(u.get("dolomia_carta"))
            x["escala"].add(u.get("escala") or "50K")
            for lista, dest in ((u.get("igneas") or [], x["igneas"]), (u.get("antiguas") or [], x["antiguas"])):
                for i in lista:
                    k = (i.get("unidad"), i.get("clase") or i.get("relacion"), i.get("codigo") if ct._SIN_NOMBRE.search(i.get("unidad") or "") else "")
                    if k not in dest or (i.get("m") or 0) < (dest[k].get("m") or 0):
                        dest[k] = i
    out = []
    for x in por.values():
        x["igneas"] = sorted(x["igneas"].values(), key=ct.orden_ignea)
        x["antiguas"] = sorted(x["antiguas"].values(), key=lambda i: i.get("m") or 0)
        out.append(x)
    out.sort(key=lambda x: (-(x["aureola"]["seg"] + x["aureola"]["pos"]), -x["aureola"]["vol"], -x["ha"]))
    return out


def _plano_contacto(pol, ancho: int, alto: int, punto: dict | None = None, analizadas: list[str] | None = None):
    """Satélite del área con las aureolas de contacto (verde = intrusivo más joven, ámbar = posiblemente más joven,
    violeta = solo volcánico; las de carbonatos que no se analizan, solo con borde) y el borde del área.
    Devuelve (imagen, ¿hay aureolas?, ¿se dibujó el punto?, ¿hay aureolas atenuadas?)."""
    import evidencia_bib as ev
    from PIL import ImageDraw
    import contacto as ct
    L = laminas
    o, s, e, n = pol.bounds
    img, mr = L.satelite(o, s, e, n, ancho, alto, margen=0.18)
    mx, my = (e - o) * 0.25, (n - s) * 0.25
    # las aureolas se superponen (una por carbonato y clase): se unen por clase antes de pintarlas, si no la
    # transparencia se acumula y el satélite queda tapado
    from PIL import Image
    from shapely.ops import unary_union
    grupos: dict = {}
    for z in ct.zonas(s - my, o - mx, n + my, e + mx)["zonas"]:
        g = ct._geom_zona(z)
        if g is None or g.is_empty:
            continue
        cb = (z.get("carbonato") or {}).get("unidad") or ""
        fuera = bool(analizadas) and not any(ev.coincide_unidad(nm, cb) or ev.coincide_unidad(cb, nm) for nm in analizadas)
        grupos.setdefault((z["clase"], fuera), []).append(g)
    img = img.convert("RGBA")
    hay = tenue = False
    bordes = []
    for clase in ("vol", "pos", "seg"):
        for fuera in (True, False):
            gs = grupos.get((clase, fuera))
            if not gs:
                continue
            col = COLOR_CONTACTO.get(clase, (120, 120, 120))
            u = unary_union(gs)
            pols_ = [x for x in getattr(u, "geoms", [u]) if x.geom_type == "Polygon"]
            if not fuera:
                mascara = Image.new("L", img.size, 0)
                md = ImageDraw.Draw(mascara)
                for pz in pols_:
                    md.polygon([mr.geo_px(x, y) for x, y in pz.exterior.coords], fill=255)
                    for h in pz.interiors:
                        md.polygon([mr.geo_px(x, y) for x, y in h.coords], fill=0)
                a = 95 if clase != "vol" else 55
                capa = Image.new("RGBA", img.size, col + (0,))
                capa.putalpha(mascara.point(lambda v, a=a: a if v else 0))
                img = Image.alpha_composite(img, capa)
                hay = True
            else:
                tenue = True
            for pz in pols_:
                for anillo in [pz.exterior, *pz.interiors]:
                    bordes.append(([mr.geo_px(x, y) for x, y in anillo.coords], col, fuera, clase))
    dm = ImageDraw.Draw(img, "RGBA")
    for pts_, col, fuera, clase in bordes:
        dm.line(pts_, fill=col + (235 if not fuera else 200,), width=1 if (fuera or clase == "vol") else 2)
    pts = [mr.geo_px(x, y) for x, y in pol.exterior.coords]
    dm.line(pts, fill=(0, 0, 0, 255), width=7)
    dm.line(pts, fill=(34, 211, 238, 255), width=3)
    puesto = False
    if punto:
        x, y = mr.geo_px(punto["lon"], punto["lat"])
        if 14 <= x <= ancho - 14 and 14 <= y <= alto - 14:
            L.dibujar_punto_ruta(dm, x, y, r=13)
            puesto = True
    nx, ny = ancho - 40, 30
    dm.polygon([(nx, ny), (nx - 13, ny + 34), (nx, ny + 26), (nx + 13, ny + 34)], fill=(255, 255, 255, 235), outline=(0, 0, 0, 255))
    dm.text((nx, ny + 50), "N", font=L._fuente(19, True), fill=(255, 255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0, 255))
    return img.convert("RGB"), hay or tenue, puesto, tenue


def _cod1(codigo: str | None) -> str:
    """Primer código de facies («Ks-t1-gd,tn, Ks-t1-mgr …» → «Ks-t1-gd,tn …»)."""
    cs = [c.strip() for c in (codigo or "").replace("…", "").split(", ") if c.strip()]
    return (cs[0] + (" …" if len(cs) > 1 else "")) if cs else "—"


def contacto(p: dict) -> bytes:
    """Carbonatos del área junto a rocas ígneas MÁS JÓVENES (posible dolomitización o mármol/skarn de contacto): resumen,
    plano de las aureolas, unidades carbonatadas, ígneas más jóvenes y descartadas, química del hierro y qué verificar."""
    import contacto as ct
    import evidencia_bib as ev
    from shapely.geometry import mapping
    b = _base(p)
    c = p["celda"]
    pol = _poligono_area(c)
    area = laminas.nombre_area(c)
    mat = _material(p)
    es_conc = bool(c.get("poligono")) or c.get("escala") == "CONC"
    met = ct.metodo()
    todas = _contacto_unidades(_celdas_contacto(pol))
    analizadas = _nombres_unidades(p)
    elegidas = [u for u in todas if any(ev.coincide_unidad(nm, u["unidad"]) or ev.coincide_unidad(u["unidad"], nm)
                                        for nm in analizadas)] if analizadas else list(todas)
    usadas = elegidas or todas
    otras = [u for u in todas if u not in usadas]
    donde = "de la concesión" if es_conc else "de la cuadrícula"

    def edad(e):
        return ct.edad_txt(e) if e else "sin edad"

    def nom_carb(u):
        return f"{_corto(u['unidad'])}" + (f" [{', '.join(sorted(u['codigos'])[:2])}]" if u["codigos"] else "")

    def nom_ign(i):
        n = i.get("unidad") or ""
        if ct._SIN_NOMBRE.search(n):
            return ct.nombre_ignea(i)
        return _corto(re.sub(r"(?i)^s[uú]per\s*unidad\b", "S.U.", n))

    def txt_ign(i):
        return f"{nom_ign(i)}, {edad(i.get('edad'))}, {ct.distancia_txt(i.get('m'))}"

    cods = _celdas_contacto(pol)
    dentro = None
    if es_conc:
        try:
            dentro = ct.en_area(mapping(pol))
        except Exception:  # noqa: BLE001
            dentro = None
    secc: list[dict] = []
    if not todas:
        res = (f"La carta geológica no registra carbonatos (caliza, dolomía o mármol) en el área ({area}): no hay contacto "
               "que evaluar.")
        secc.append({"titulo": "Resumen", "parrafos": [res], "recuadro": True})
    else:
        ha = sum(u["ha"] for u in usadas)
        aur = sum(u["aureola"]["seg"] + u["aureola"]["pos"] for u in usadas)
        vol = sum(u["aureola"]["vol"] for u in usadas)
        nombres = ", ".join(_corto(u["unidad"]) for u in usadas[:4]) + (" …" if len(usadas) > 4 else "")
        res = ""
        aur_in = 0.0
        if dentro is not None:
            # concesión: primero lo de ADENTRO (las cuadrículas que toca solo dan el contexto)
            aur_in = sum(u["aureola"]["seg"] + u["aureola"]["pos"] for u in dentro["unidades"])
            items = []
            for u in dentro["unidades"][:3]:
                h = u["aureola"]["seg"] + u["aureola"]["pos"] + u["aureola"]["vol"]
                if h < 0.1:
                    continue
                ig = u["igneas"][0] if u["igneas"] else None
                items.append(f"{_num(h, 1)} ha de la {_corto(u['unidad'])} ({edad(u.get('edad'))}) a ≤ 1 km de "
                             + (f"{nom_ign(ig)} ({edad(ig.get('edad'))}, {ct.NOMBRE_CLASE.get(ig.get('clase'), '')})"
                                if ig else "una ígnea más joven"))
            res = (f"Dentro de la {area} ({_num(dentro['area_ha'], 0)} ha): " + ("; ".join(items) if items else
                   "ningún carbonato está a ≤ 1 km de una roca ígnea más joven") + ". ")
            res += (f"Como contexto, en {'la cuadrícula 1:25 000' if len(cods) == 1 else 'las cuadrículas 1:25 000'} que "
                    f"toca ({', '.join(cods[:6])}{' …' if len(cods) > 6 else ''}) la carta registra {_num(ha, 0)} ha de carbonato "
                    f"({nombres}), {_num(aur, 0)} ha a ≤ 1 km de un intrusivo más joven. ")
        else:
            res = (f"En la {area} la carta registra {_num(ha, 0)} ha de carbonato "
                   f"{'de las unidades analizadas ' if elegidas and analizadas else ''}({nombres}). ")
            u0 = usadas[0]
            i0 = u0["igneas"][0] if u0["igneas"] else None
            if aur >= ct.MIN_HA and i0:
                res += (f"{_num(aur, 0)} ha están a ≤ 1 km de una roca intrusiva más joven; la principal es "
                        f"{nom_ign(i0)} [{_cod1(i0.get('codigo'))}] ({edad(i0.get('edad'))}), "
                        f"{ct.distancia_txt(i0.get('m'))} de la {_corto(u0['unidad'])} ({edad(u0['edad'])})"
                        + (", con edades que se superponen (posiblemente más joven)" if i0.get("clase") == "pos" else "") + ". ")
            elif vol >= ct.MIN_HA and i0:
                res += (f"Ningún intrusivo más joven está a ≤ 1 km; solo volcánicos más jóvenes ({txt_ign(i0)}), que "
                        "cubren o se intercalan con el carbonato y lo alteran poco. ")
            else:
                cerca = min((i for u in usadas for i in u["igneas"]), key=lambda i: i.get("m") or 0, default=None)
                res += ("Ningún carbonato está a ≤ 1 km de una roca ígnea más joven"
                        + (f"; la más cercana es {txt_ign(cerca)}" if cerca else
                           " (la carta no muestra rocas ígneas más jóvenes a ≤ 3 km)") + ". ")
        hay_aur = (aur_in >= 0.5) if dentro is not None else (aur >= ct.MIN_HA)
        if hay_aur:
            res += ("Es el ambiente donde los fluidos del magma pueden dolomitizar el carbonato (dolomita hidrotermal). "
                    if mat == "dolomita" else "" if mat in ct.AVISO else
                    "Es el ambiente donde los fluidos del magma pueden recristalizar (mármol) o convertir en skarn al "
                    "carbonato. ")
        if any(u["pucara"] for u in usadas):
            res += "La dolomía del Grupo Pucará es sedimentaria: no depende de un intrusivo. "
        if mat in ct.AVISO and hay_aur:
            # la frase del Pucará ya va aparte (solo si el Pucará está en el área)
            res += ct.AVISO[mat].replace("Fe2O3", "Fe₂O₃").split(" La dolomía sedimentaria")[0]
        secc.append({"titulo": "Resumen", "parrafos": [res], "recuadro": True})
        try:
            plano, hay, en_plano, tenue = _plano_contacto(pol, laminas.TEXTO_W, 640, laminas.punto_ruta(p),
                                                          [u["unidad"] for u in usadas] if otras else None)
            if hay:
                secc.append({"titulo": "Plano", "alto_img": 640, "imagenes": [{"img": plano, "pie": (
                    "Plano: carbonato a ≤ 1 km de un intrusivo más joven (verde), de un intrusivo posiblemente más joven "
                    "(ámbar) o solo de un volcánico más joven (violeta)"
                    + ("; las de carbonatos no analizados, solo con borde" if tenue else "")
                    + "; borde del área (celeste)" + ("; destino de la ruta (punto verde)" if en_plano else "")
                    + ". Fondo: Esri World Imagery.")}]})
        except Exception:  # noqa: BLE001
            pass
        filas = [[nom_carb(u), edad(u["edad"]), _num(u["ha"], 0), _num(u["aureola"]["seg"], 0), _num(u["aureola"]["pos"], 0),
                  _num(u["aureola"]["vol"], 0), ", ".join(sorted(u["huellas"])[:3]) or ("dolomía" if u["dolomia"] else "—")]
                 for u in usadas[:8]]
        secc.append({"titulo": f"Unidades carbonatadas {donde}" if not es_conc else "Unidades carbonatadas de las cuadrículas", "tabla": {
            "cab": ["Unidad (código)", "Edad", "ha", "Intrusivo (ha)", "Posible (ha)", "Volcánico (ha)", "La carta menciona"],
            "anchos": [0.25, 0.12, 0.08, 0.13, 0.11, 0.13, 0.18], "filas": filas, "compacta": True,
            "nota": "ha = superficie del carbonato en la cuadrícula. Intrusivo, Posible y Volcánico = hectáreas a ≤ 1 km de un "
                    "intrusivo más joven, de uno posiblemente más joven (edades superpuestas) o solo de un volcánico más joven; "
                    "cada hectárea se cuenta una vez, en ese orden."}})
        filas_i = [[_corto(u["unidad"]), f"{nom_ign(i)}" + (f" [{i.get('codigo')}]" if i.get("codigo") else ""),
                    f"{ {'intrusivo': 'intrusivo', 'subvolcanico': 'subvolcánico', 'volcanico': 'volcánico'}.get(i.get('tipo'), i.get('tipo') or '—')}"
                    + (f" · {i['roca'].lower()}" if i.get("roca") else ""), edad(i.get("edad")),
                    "más joven" if i.get("relacion") == "joven" else "posiblemente más joven", ct.distancia_txt(i.get("m"))]
                   for u in usadas[:6] for i in u["igneas"][:4]]
        if filas_i:
            secc.append({"titulo": "Rocas ígneas más jóvenes a ≤ 3 km", "tabla": {
                "cab": ["Carbonato", "Ígnea (código)", "Tipo · roca", "Edad", "Relación", "Distancia"],
                "anchos": [0.18, 0.27, 0.19, 0.12, 0.13, 0.11], "filas": filas_i[:30], "compacta": True}})
        filas_a = [[_corto(u["unidad"]), f"{nom_ign(i)}" + (f" [{i.get('codigo')}]" if i.get("codigo") else ""),
                    edad(i.get("edad")), ct.distancia_txt(i.get("m"))] for u in usadas[:6] for i in u["antiguas"][:2]]
        if filas_a:
            secc.append({"titulo": "Descartadas por ser más antiguas que el carbonato", "tabla": {
                "cab": ["Carbonato", "Ígnea (código)", "Edad", "Distancia"], "anchos": [0.25, 0.40, 0.18, 0.17],
                "filas": filas_a[:12], "compacta": True,
                "nota": "Una roca ígnea más antigua que el carbonato no pudo alterarlo: el carbonato se depositó después."}})
        if otras:
            secc.append({"titulo": "Otros carbonatos del área (no analizados)", "parrafos": ["; ".join(
                f"{_corto(u['unidad'])} ({_num(u['ha'], 0)} ha" + (f", {_num(u['aureola']['seg'] + u['aureola']['pos'], 0)} ha "
                                                                   "a ≤ 1 km de un intrusivo más joven" if u['aureola']['seg'] + u['aureola']['pos'] >= 1 else "") + ")"
                for u in otras[:6]) + "."]})
    fe = met.get("hierro_dolomias") or []
    if mat == "dolomita" and fe:
        secc.append({"titulo": "Hierro de las dolomías según la distancia a un intrusivo más joven", "tabla": {
            "cab": ["Distancia al intrusivo más joven", "Dolomías (MgO ≥ 15 %)", "del Gpo. Pucará", "Fe₂O₃ mediano (%)",
                    "Con Fe₂O₃ ≤ 0,30 %"],
            "anchos": [0.28, 0.19, 0.15, 0.19, 0.19], "compacta": True,
            "filas": [[x["banda"], str(x["dolomias"]), str(x.get("pucara", "—")),
                       _num(x["fe2o3_mediana"], 2) if x["fe2o3_mediana"] is not None else "—",
                       str(x["fe2o3_hasta_030"])] for x in fe],
            "nota": "Todas las muestras de INGEMMET del Perú (capa de rocas y minerales industriales y tablas de boletines) "
                    "con MgO ≥ 15 % que caen sobre un carbonato de la carta. Pocas muestras junto a los intrusivos: es una "
                    "tendencia, no una regla."}})
    verificar = ("muestrear MgO, CaO, Fe₂O₃ y SiO₂ junto al contacto y lejos de él; buscar dolomita en vetillas, brechas o "
                 "frentes a lo largo de fallas (hidrotermal) frente a capas continuas (sedimentaria)" if mat == "dolomita" else
                 "buscar granate, wollastonita, epidota, óxidos de hierro y sulfuros en el contacto (skarn) y muestrear CaO, "
                 "MgO, Fe₂O₃ y SiO₂ a distintas distancias del intrusivo" if mat == "caliza" else
                 "confirmar en campo la relación de contacto y muestrear a distintas distancias del intrusivo")
    vin = [f"Criterio de edad|: solo cuentan las rocas ígneas más jóvenes que el carbonato (las más antiguas no pudieron "
           "alterarlo). «Más joven» = su edad máxima es menor o igual que la mínima del carbonato; «posiblemente» = las "
           "edades se superponen.",
           "Aureola|: carbonato a ≤ 1 km de la ígnea; se listan las ígneas a ≤ 3 km; ≤ 100 m = en contacto.",
           f"Qué verificar|: {verificar}.",
           "Fuente|: INGEMMET, geología integrada 1:50 000 (edad de cada polígono, GEOCATMIN SERV_GEOLOGIA_50K_INTEGRADA) y "
           f"1:100 000 donde no hay hoja 1:50 000; cálculo del {_fecha_txt(met.get('fecha') or '')}."]
    secc.append({"titulo": "Cómo leer esta página", "vinetas": vin})
    return laminas.pagina_texto({**b, "titulo": f"Carbonatos y rocas ígneas más jóvenes · {area}",
                                 "fuente": "INGEMMET (carta geológica 1:50 000 y 1:100 000, GEOCATMIN)", "secciones": secc})


# ------------------------------------------------------------------ OBSERVACIONES DE CAMPO (31/12/2026)
# Pedido del usuario: registrar lo que ve en el campo aunque la carta y los documentos no lo mencionen.
# Lo que el geólogo ve en el terreno (roca, unidad, fotos) y la química que le devuelve el laboratorio entran al
# informe con la MISMA regla de grado que las muestras de INGEMMET. Los datos son del usuario: viven SOLO en su
# dispositivo (frontend/src/campo.ts) y llegan dentro de la petición; aquí no se guarda nada.
METODO_CAMPO = (
    "Los puntos que el geólogo registró en el terreno (coordenadas del GPS del dispositivo o escritas, roca observada, unidad "
    "reconocida, fotos y, cuando llega, el análisis químico del laboratorio) se califican con las mismas reglas químicas que "
    "las muestras de INGEMMET del ranking de materias primas y se comparan con la unidad que la carta geológica muestra en el "
    "punto, con los rankings de esa materia prima en su cuadrícula (estudios locales y carta) y, en la dolomita y la caliza, "
    "con las aureolas de contacto de rocas ígneas más jóvenes.")
COLOR_NIVEL_CAMPO = [(22, 163, 74), (101, 163, 13), (217, 119, 6), (220, 38, 38), (100, 116, 139)]  # = COLOR_NIVEL (campo.ts)
COLOR_MATERIA_CAMPO = {"arena_silicea": (14, 165, 233), "caliza": (22, 163, 74), "dolomita": (219, 39, 119),
                       "feldespato_k": (240, 138, 93), "feldespato_na": (124, 58, 237)}      # = COLOR_MATERIA (fotosMapa.ts)
OXIDOS_CAMPO = ("SiO2", "Al2O3", "Fe2O3", "CaO", "MgO", "K2O", "Na2O", "TiO2", "PPC")
ESTADO_CAMPO = {"observado": "observado", "muestreado": "muestreado, análisis pendiente", "analizado": "analizado"}


def _numero(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def grado_campo(materia: str, q: dict | None, refr: str | None = "sin dato") -> dict | None:
    """Grado químico de una muestra con las MISMAS reglas que calificaron las muestras de INGEMMET del ranking de
    materias primas (réplica de `gradoCampo` en frontend/src/campo.ts: mantener iguales; tests/test_campo.py las compara
    con datos/quimica_materias.json). None = faltan los óxidos que deciden o la materia prima no tiene criterio químico.
    Devuelve {grado, nivel 0 (para vidrio) … 4 (no sirve), nota}."""
    if not q:
        return None
    si, fe, al, ca, mg, k, na = (_numero(q.get(x)) for x in ("SiO2", "Fe2O3", "Al2O3", "CaO", "MgO", "K2O", "Na2O"))
    refr = refr or "sin dato"
    if materia == SILICE:
        if si is None:
            return None
        if si >= 95 and fe is not None and fe <= 0.3:
            return {"grado": "buena", "nivel": 0, "nota": None}
        return {"grado": "regular", "nivel": 2, "nota": None} if si >= 90 else {"grado": "baja", "nivel": 3, "nota": None}
    if materia == "dolomita":
        if mg is None:
            return None
        if mg >= 19 and fe is not None and fe <= 0.1 and si is not None and si <= 2:
            return {"grado": "vidrio", "nivel": 0, "nota": None}
        if mg >= 18 and fe is not None and fe <= 0.3 and (si is None or si <= 5):
            return {"grado": "casi", "nivel": 1,
                    "nota": "falta el SiO₂" if si is None else ("Fe₂O₃ sobre 0,10 %" if fe > 0.1 else None)}
        if mg >= 18:
            return {"grado": "dolomítica", "nivel": 2, "nota": "falta el Fe₂O₃" if fe is None else None}
        if mg >= 15:
            return {"grado": "dolomítica baja (15–18 % MgO)", "nivel": 3, "nota": None}
        return {"grado": "caliza dolomítica (< 15 % MgO)", "nivel": 4, "nota": None}
    if materia == "caliza":
        if fe is None:
            return None
        c = 1 if fe <= 0.05 else 2 if fe <= 0.1 else 3 if fe <= 0.3 else 4 if fe <= 0.5 else 5
        nota = None
        if c == 1 and (refr != "sin indicios" or (ca or 0) < 53.2 or (mg or 0) > 1.5):
            c = 2
            nota = ("para «vidrio» falta descartar Cr, Zr y TiO₂" if refr != "sin indicios" else
                    "CaO bajo 53,2 % (CaCO₃ < 95 %)" if (ca or 0) < 53.2 else "MgO sobre 1,5 %")
        if ca is not None and ca < 50:
            c, nota = max(c, 4), "CaO bajo 50 %"
        return {"grado": ("vidrio", "casi", "con beneficio", "beneficio fuerte", "no apta")[c - 1], "nivel": c - 1, "nota": nota}
    if materia in ("feldespato_k", "feldespato_na"):
        if k is None and na is None:
            return None
        a, fe_ = (k or 0) + (na or 0), (fe if fe is not None else 99)
        tipo = "potásico" if (k or 0) >= (na or 0) else "sódico"
        otro = f"es {tipo}" if (materia == "feldespato_k") != (tipo == "potásico") else None
        if a >= 12 and (al or 0) >= 17 and fe_ <= 0.5:
            return {"grado": "apta con beneficio", "nivel": 0, "nota": otro}
        if a >= 8.5 and fe_ <= 0.5:
            return {"grado": "prometedora (tipo aplita)", "nivel": 1, "nota": otro}
        if a >= 8 and fe_ <= 1.5:
            return {"grado": "regular (beneficio fuerte)", "nivel": 2, "nota": otro}
        return {"grado": "baja", "nivel": 3, "nota": "falta el Fe₂O₃" if fe is None else otro}
    return None


def _quim_txt(materia: str, q: dict, n: int = 4) -> str:
    """«MgO 20,10 % · Fe₂O₃ 0,08 % · SiO₂ 1,20 %» con los óxidos que deciden el grado primero."""
    orden = list(OXIDOS.get(materia, ())) + [o for o in OXIDOS_CAMPO if o not in OXIDOS.get(materia, ())]
    return " · ".join([f"{_ox(o)} {_num(q[o], 2)} %" for o in orden if o in q][:n])


def _nom_ignea(i: dict) -> str:
    """Nombre corto de una roca ígnea de la carta («Súper Unidad Tiabaya» → «S.U. Tiabaya»; sin nombre → su roca)."""
    import contacto as ct
    nom = i.get("unidad") or ""
    if ct._SIN_NOMBRE.search(nom):
        return ct.nombre_ignea(i)
    return _corto(re.sub(r"(?i)^s[uú]per\s*unidad\b", "S.U.", nom))


def _aureola_en(la: float, lo: float) -> dict | None:
    """Aureola de contacto (carbonato de la carta a ≤ 1 km de una ígnea más joven, contacto.py) que contiene el punto:
    la de clase más fuerte (intrusivo más joven > posiblemente más joven > solo volcánico) o None."""
    import contacto as ct
    from shapely.geometry import Point
    orden = {"seg": 0, "pos": 1, "vol": 2}
    pt, mejor = Point(lo, la), None
    try:
        zs = ct.zonas(la - 0.02, lo - 0.02, la + 0.02, lo + 0.02)["zonas"]
    except Exception:  # noqa: BLE001
        return None
    for z in zs:
        g = ct._geom_zona(z)
        # ~20 m de tolerancia: el GPS y la polilínea simplificada de la aureola
        if g is None or g.is_empty or not g.buffer(0.0002).contains(pt):
            continue
        if mejor is None or orden.get(z["clase"], 9) < orden.get(mejor["clase"], 9):
            mejor = z
    return mejor


def _rankings_obs(mat: str, cod: str) -> dict:
    """La cuadrícula de la observación en los rankings de esa materia prima: {local (fila o None), carta (fila o None),
    hay_local (existe el ranking local de esa materia prima)}."""
    import ranking
    out: dict = {"local": None, "carta": None, "hay_local": False}
    try:
        out["hay_local"] = ranking.local(mat) is not None
        out["local"] = ranking.local_celda(mat, cod) if out["hay_local"] else None
    except Exception:  # noqa: BLE001
        pass
    try:
        if mat == SILICE:
            out["carta"] = next((f for f in ranking.descripcion() if f.get("codigo") == cod), None)
        elif mat in NOMBRE_MAT:
            out["carta"] = ranking.materia_celda(mat, cod)
    except Exception:  # noqa: BLE001
        pass
    return out


def _plano_campo(pol, obs: list[dict], ancho: int, alto: int, punto: dict | None = None):
    """Satélite del área con las observaciones numeradas (círculo del color de la materia prima, anillo del color del
    grado químico; sin análisis, anillo blanco), el borde del área, escala y norte. Devuelve (imagen, ¿punto de la ruta?)."""
    from PIL import ImageDraw
    L = laminas
    o, s, e, n = pol.bounds
    for x in obs:
        o, s, e, n = min(o, x["lon"]), min(s, x["lat"]), max(e, x["lon"]), max(n, x["lat"])
    # puntos casi juntos en un área chica: al menos ~800 m de lado, para que el satélite tenga contexto
    cx, cy, m = (o + e) / 2, (s + n) / 2, 0.0036
    o, e, s, n = min(o, cx - m), max(e, cx + m), min(s, cy - m), max(n, cy + m)
    img, mr = L.satelite(o, s, e, n, ancho, alto, margen=0.10)
    dm = ImageDraw.Draw(img, "RGBA")
    contorno = [mr.geo_px(x, y) for x, y in pol.exterior.coords]
    dm.line(contorno, fill=(0, 0, 0, 255), width=7)
    dm.line(contorno, fill=(34, 211, 238, 255), width=3)
    puesto = False
    if punto:
        x, y = mr.geo_px(punto["lon"], punto["lat"])
        if 14 <= x <= ancho - 14 and 14 <= y <= alto - 14:
            L.dibujar_punto_ruta(dm, x, y, r=13)
            puesto = True
    f_n = L._fuente(14, True)
    sitio = _sitios_sin_tapar(dm, [(x["n"], *mr.geo_px(x["lon"], x["lat"])) for x in obs], ancho, alto)
    for x in sorted(obs, key=lambda x: -x["n"]):          # el n.º 1 queda encima
        qx, qy = sitio[x["n"]][1]
        col = COLOR_MATERIA_CAMPO.get(x["materia"], (192, 138, 74))
        anillo = COLOR_NIVEL_CAMPO[x["grado"]["nivel"]] if x.get("grado") else (255, 255, 255)
        dm.ellipse([qx - 17, qy - 17, qx + 17, qy + 17], fill=anillo + (255,), outline=(0, 0, 0, 255), width=1)
        dm.ellipse([qx - 12, qy - 12, qx + 12, qy + 12], fill=col + (255,), outline=(255, 255, 255, 255), width=1)
        dm.text((qx, qy), str(x["n"]), font=f_n, fill=(255, 255, 255, 255), anchor="mm", stroke_width=1, stroke_fill=(0, 0, 0, 255))
    _escala_norte(dm, mr, ancho, alto)
    return img.convert("RGB"), puesto


def campo(p: dict) -> bytes:
    """Observaciones de campo del geólogo en el área: resumen (qué se vio, la química y su grado, si la carta coincide,
    qué dicen los rankings de esa materia prima en la cuadrícula y, en carbonatos, si el punto cae en una aureola de
    contacto), plano numerado, cuadro de observaciones, química, descripciones y fotos."""
    import concesion as cn
    import contacto as ct
    import evidencia_bib as ev
    b = _base(p)
    c = p["celda"]
    pol = _poligono_area(c)
    area = laminas.nombre_area(c)
    obs: list[dict] = []
    for x in (p.get("observaciones") or [])[:12]:
        la, lo = _numero(x.get("lat")), _numero(x.get("lon"))
        if la is None or lo is None or not (-18.6 <= la <= 0.2 and -81.6 <= lo <= -68.4):
            continue
        q = {k: v for k in OXIDOS_CAMPO if (v := _numero((x.get("quimica") or {}).get(k))) is not None and v >= 0}
        mat = str(x.get("materia") or "")
        nombre = str(x.get("materia_nombre") or NOMBRE_MAT.get(mat) or mat.replace("_", " "))
        obs.append({**x, "lat": la, "lon": lo, "quimica": q, "materia": mat, "nombre": _minus(nombre),
                    "grado": grado_campo(mat, q, x.get("refractarios")), "n": int(_numero(x.get("n")) or len(obs) + 1),
                    "cod": cn.celda(la, lo) or ""})
    secc: list[dict] = []
    titulo = f"Observaciones de campo · {area}"
    fuente = "Observaciones de campo del usuario (GPS del dispositivo) · INGEMMET (carta geológica)"
    if not obs:
        secc.append({"titulo": "Resumen", "recuadro": True,
                     "parrafos": [f"No hay observaciones de campo registradas dentro del área ({area})."]})
        return laminas.pagina_texto({**b, "titulo": titulo, "fuente": fuente, "secciones": secc})
    obs.sort(key=lambda x: x["n"])
    # --- resumen
    from collections import Counter
    cuenta = Counter(x["nombre"] for x in obs)
    de = " y ".join(", ".join(f"{v} de {k}" for k, v in cuenta.most_common()).rsplit(", ", 1))
    res = [f"En el área ({area}) hay {len(obs)} {'observación' if len(obs) == 1 else 'observaciones'} de campo del geólogo"
           + (f" ({obs[0]['nombre']})" if len(obs) == 1 else f": {de}") + "."]
    con_q = [x for x in obs if x["quimica"]]
    pend = [x for x in obs if not x["quimica"] and x.get("estado") == "muestreado"]
    if con_q or pend:
        res.append(f"{len(con_q)} con análisis químico" + (f" y {len(pend)} muestreada{'s' if len(pend) > 1 else ''} con el "
                                                           "análisis pendiente" if pend else "") + ".")
    else:
        res.append("Ninguna tiene todavía análisis químico: el grado se conocerá con el laboratorio.")
    for mat in dict.fromkeys(x["materia"] for x in con_q):
        gs = [x for x in con_q if x["materia"] == mat and x["grado"]]
        if gs:
            m = min(gs, key=lambda x: (x["grado"]["nivel"], x["n"]))
            res.append(f"La mejor química de {m['nombre']} es la n.º {m['n']} ({_quim_txt(mat, m['quimica'])}): grado "
                       f"«{m['grado']['grado']}»" + (f" ({m['grado']['nota']})" if m["grado"].get("nota") else "") + ".")
    res_carta: list[str] = []          # 2.º párrafo: la carta; 3.º: rankings y aureolas
    res_contexto: list[str] = []
    # unidad de campo frente a la de la carta en el punto
    distintas = [x for x in obs if x.get("unidad") and x.get("unidad_carta")
                 and not (ev.coincide_unidad(x["unidad"], x["unidad_carta"]) or ev.coincide_unidad(x["unidad_carta"], x["unidad"]))]
    iguales = [x for x in obs if x.get("unidad") and x.get("unidad_carta") and x not in distintas]
    if iguales:
        res_carta.append(f"La unidad reconocida en campo coincide con la de la carta en {len(iguales)} "
                   f"{'punto' if len(iguales) == 1 else 'puntos'}.")
    for x in distintas[:3]:
        res_carta.append(f"En la n.º {x['n']} la unidad reconocida en campo ({_corto(x['unidad'])}) no es la que la carta "
                   f"{x.get('escala_carta') or '1:50 000'} dibuja en el punto ({_corto(x['unidad_carta'])}): el afloramiento "
                   "puede ser más chico que lo que la carta alcanza a dibujar o el contacto estar desplazado.")
    # rankings de esa materia prima en la cuadrícula de cada observación
    vistos: set = set()
    for x in obs:
        k = (x["materia"], x["cod"])
        if not x["cod"] or k in vistos or (x["materia"] not in NOMBRE_MAT):
            continue
        vistos.add(k)
        r = _rankings_obs(x["materia"], x["cod"])
        partes = []
        if r["hay_local"]:
            lo_ = r["local"]
            partes.append(f"el ranking de estudios locales la tiene en el puesto {lo_.get('puesto')} (nivel {lo_.get('nivel')})"
                          if lo_ else f"ningún documento leído a ≤ 300 km de la planta cita {x['nombre']} en ella")
        ca = r["carta"]
        if ca:
            partes.append(f"el ranking por carta la tiene en el puesto {ca.get('puesto')}"
                          + (f" (P{ca['prioridad']})" if ca.get("prioridad") else ""))
        elif x["materia"] in NOMBRE_MAT:
            partes.append("no está en el ranking por carta")
        if partes:
            frase = f"Cuadrícula {x['cod']} ({x['nombre']}): " + "; ".join(partes) + "."
            if r["hay_local"] and not r["local"] and not ca:
                frase += " La observación de campo es, por ahora, el único registro de esa materia prima allí."
            res_contexto.append(frase)
    # carbonatos: ¿el punto cae en una aureola de contacto de una ígnea más joven?
    for x in obs:
        if x["materia"] not in ("dolomita", "caliza"):
            continue
        z = _aureola_en(x["lat"], x["lon"])
        if not z:
            continue
        ig = min(z.get("igneas") or [{}], key=lambda i: i.get("m") or 0)
        cb = (z.get("carbonato") or {}).get("unidad") or "el carbonato"
        res_contexto.append(f"La n.º {x['n']} cae en la aureola de contacto de la {_corto(cb)} con "
                   + (f"{_nom_ignea(ig)} ({ct.edad_txt(ig.get('edad')) if ig.get('edad') else 'sin edad'}, "
                      f"{ct.NOMBRE_CLASE.get(z['clase'], '')})" if ig.get("unidad") else "una roca ígnea más joven")
                   + (": ahí los fluidos del magma pueden dolomitizar el carbonato." if x["materia"] == "dolomita" else "."))
    secc.append({"titulo": "Resumen", "recuadro": True,
                 "parrafos": [" ".join(x) for x in (res, res_carta, res_contexto) if x]})
    # --- plano
    try:
        plano, en_plano = _plano_campo(pol, obs, laminas.TEXTO_W, 600, laminas.punto_ruta(p))
        mats = ", ".join(f"{k} ({'celeste' if m == SILICE else {'caliza': 'verde', 'dolomita': 'fucsia', 'feldespato_k': 'salmón', 'feldespato_na': 'violeta'}.get(m, 'cobre')})"
                         for k, m in dict.fromkeys((x["nombre"], x["materia"]) for x in obs))
        secc.append({"titulo": "Plano", "alto_img": 600, "imagenes": [{"img": plano, "pie": (
            f"Observaciones numeradas; círculo = materia prima: {mats}; anillo = grado químico (verde = para vidrio, verde "
            "oliva = casi, ámbar = intermedio, rojo = bajo, gris = no sirve; blanco = sin análisis); borde del área (celeste)"
            + ("; destino de la ruta (punto verde)" if en_plano else "") + ". Fondo: Esri World Imagery.")}]})
    except Exception:  # noqa: BLE001
        pass
    # --- cuadro de observaciones
    filas = []
    for x in obs:
        u, uc = x.get("unidad") or "", x.get("unidad_carta") or ""
        esc = " (1:100 000)" if x.get("escala_carta") == "1:100 000" else ""
        if u and uc:
            unid = f"{_corto(u)} (= carta)" if x not in distintas else f"{_corto(u)} · carta: {_corto(uc)}{esc}"
        else:
            unid = _corto(u) if u else (f"carta: {_corto(uc)}{esc}" if uc else "—")
        est = ESTADO_CAMPO.get(x.get("estado") or "", x.get("estado") or "—")
        filas.append([str(x["n"]), _fecha_peru(x.get("fecha") or ""), _coord_txt(x["lat"], x["lon"]), x["nombre"],
                      _celda(unid, 0.20), _celda(x.get("roca") or "—", 0.20),
                      _celda(est + (f" · {x['muestra']}" if x.get("muestra") else ""), 0.12)])
    precs = sorted(v for v in (_numero(x.get("prec")) for x in obs) if v is not None)
    secc.append({"titulo": "Observaciones", "tabla": {
        "cab": ["N.º", "Fecha", "Coordenadas WGS 84", "Materia prima", "Unidad: campo · carta", "Roca observada", "Estado"],
        "anchos": [0.06, 0.10, 0.20, 0.12, 0.20, 0.20, 0.12], "filas": filas, "compacta": True,
        "nota": "Coordenadas: latitud y longitud en grados decimales y UTM WGS 84 sin separador de miles"
                + (f"; precisión del GPS al guardar ±{_num(precs[0], 0)}" + (f" a ±{_num(precs[-1], 0)}" if precs[-1] != precs[0] else "")
                   + " m" if precs else "") + ". «= carta»: la unidad reconocida en campo es la de la carta en el punto."}})
    # --- química
    if con_q:
        cols = [o for o in OXIDOS_CAMPO if any(o in x["quimica"] for x in con_q)]
        decide = [o for m in dict.fromkeys(x["materia"] for x in con_q) for o in OXIDOS.get(m, ())]
        cols = sorted(cols, key=lambda o: (o not in decide, decide.index(o) if o in decide else 0, OXIDOS_CAMPO.index(o)))[:7]
        w_ox = round(0.52 / max(1, len(cols)), 3)
        filas_q = [[str(x["n"]), _celda(x.get("muestra") or "—", 0.12)]
                   + [_num(x["quimica"][o], 2) if o in x["quimica"] else "—" for o in cols]
                   + [_celda((x["grado"]["grado"] + (f" ({x['grado']['nota']})" if x["grado"].get("nota") else ""))
                             if x["grado"] else "sin grado: faltan los óxidos que lo deciden" if x["materia"] in GRADOS
                             else "sin criterio químico (materia prima propia)", 0.30)] for x in con_q]
        labs = [f"n.º {x['n']}: {x['laboratorio']}" + (f" ({_fecha_txt(x['fecha_analisis'])})" if x.get("fecha_analisis") else "")
                for x in con_q if x.get("laboratorio")]
        nota = " ".join(GRADOS[m] for m in dict.fromkeys(x["materia"] for x in con_q) if m in GRADOS)
        if any(x["materia"] == "caliza" for x in con_q):
            nota += " Refractarios (Cr, Zr, TiO₂) según el informe del laboratorio: " + "; ".join(
                f"n.º {x['n']} {x.get('refractarios') or 'sin dato'}" for x in con_q if x["materia"] == "caliza") + "."
        if labs:
            nota += " Laboratorio: " + "; ".join(labs) + "."
        secc.append({"titulo": "Química de las muestras (%)", "tabla": {
            "cab": ["N.º", "Muestra"] + [_ox(o) for o in cols] + ["Grado"],
            "anchos": [0.06, 0.12] + [w_ox] * len(cols) + [round(1 - 0.18 - w_ox * len(cols), 3)],
            "filas": filas_q, "compacta": True, "nota": nota.strip()}})
    # --- descripciones
    desc = [x for x in obs if (x.get("descripcion") or "").strip()]
    if desc:
        secc.append({"titulo": "Descripción de campo", "vinetas": [
            f"N.º {x['n']} · {x['nombre']}|: {_recorta(x['descripcion'], 700)}" for x in desc]})
    # --- fotos (de a dos por fila)
    fotos = []
    for x in obs:
        for k, u in enumerate((x.get("fotos") or [])[:2]):
            try:
                im = laminas._png_de(u).convert("RGB")
            except Exception:  # noqa: BLE001
                continue
            fotos.append({"img": im, "pie": f"N.º {x['n']}{'-' + str(k + 1) if len(x.get('fotos') or []) > 1 else ''} · "
                                            f"{x['nombre']}, {_fecha_peru(x.get('fecha') or '')}"
                                            + (f": {_recorta(x['roca'], 90)}" if x.get("roca") else "")})
    for i in range(0, min(len(fotos), 6), 2):
        secc.append({"titulo": "Fotos de campo" if i == 0 else "", "alto_img": 430, "imagenes": fotos[i:i + 2]})
    # --- cómo leer
    secc.append({"titulo": "Cómo leer esta página", "vinetas": [
        "Datos del geólogo|: lo observado, las fotos y los análisis los registró el usuario en su dispositivo («Mis puntos "
        "de campo»); no salen de la carta ni de los documentos de INGEMMET.",
        "Grado químico|: las mismas reglas que calificaron las muestras de INGEMMET del ranking de materias primas; sin los "
        "óxidos que deciden, no hay grado.",
        "Unidad de la carta|: la de la carta geológica de INGEMMET en el punto (1:50 000, o 1:100 000 donde no hay hoja), "
        "leída al registrar la observación; la carta 1:50 000 no dibuja afloramientos de pocas decenas de metros.",
        "Rankings|: la observación no cambia el orden de los rankings; indica si los documentos y la carta ya conocían esa "
        "materia prima en la cuadrícula."]})
    return laminas.pagina_texto({**b, "titulo": titulo, "fuente": fuente, "secciones": secc})
