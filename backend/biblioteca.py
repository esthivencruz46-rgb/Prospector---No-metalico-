"""BIBLIOTECA DE BOLETINES (29/11/2026, pedido del usuario: «descargar y leer boletines automáticamente» y «poner un
conjunto de palabras y que me dé lo relacionado», para cualquier materia prima).

- LECTURA AUTOMÁTICA: cada PDF que el usuario guarde en la carpeta `boletines/` se lee UNA sola vez (capa de texto
  del PDF con PyMuPDF, ~0,6 s por boletín) y queda en un índice SQLite FTS5 por página (`datos/biblioteca.sqlite`).
  La carpeta se revisa sola (como máximo cada 60 s, cuando la app consulta la biblioteca): lo nuevo se indexa, lo
  cambiado se reindexa y lo borrado se quita. Las páginas escaneadas sin texto se cuentan aparte (OCR opcional con
  Tesseract, `BIBLIOTECA_OCR=tesseract`; OCRia-nano NO: su licencia prohíbe el uso comercial en empresas grandes).
- DESCARGA: NO es automática. El repositorio de INGEMMET tiene protección anti-bots (Anubis) y no se elude. El
  catálogo (`catalogo()`) lista TODOS los boletines del índice espacial de GEOCATMIN (SERV_BOLETINES), marca los que
  ya están en la carpeta y prioriza los que faltan por la geología silícea A/B de su área (censo) y la distancia a la
  fábrica; el usuario abre el enlace en SU navegador y guarda el PDF en la carpeta.
- BÚSQUEDA (`buscar()`): conjunto de palabras o frases separadas por comas; cada una se amplía con sus variantes
  (plural, género) y con los sinónimos geológicos de `SINONIMOS`; resultado por página con el fragmento, las
  unidades geológicas nombradas en ella y las PALABRAS RELACIONADAS (las que más se repiten en las páginas halladas
  frente a todo el corpus, tf·idf).
"""
from __future__ import annotations

import itertools
import json
import math
import os
import re
import sqlite3
import threading
import time
import unicodedata
from collections import Counter
from pathlib import Path

AQUI = Path(__file__).resolve().parent
CARPETA = Path(os.environ.get("BOLETINES_DIR", AQUI.parent / "boletines"))
DB = Path(os.environ.get("BIBLIOTECA_DB", AQUI / "datos" / "biblioteca.sqlite"))
CATALOGO_JSON = AQUI / "datos" / "catalogo_boletines.json"
REVISAR_CADA = 60          # s entre revisiones automáticas de la carpeta
MIN_TEXTO = 50             # caracteres: menos = página escaneada (sin capa de texto)

_candado = threading.Lock()
_estado = {"estado": "sin_revisar", "hechos": 0, "total": 0, "actual": None, "ultima_revision": 0.0, "error": None}

# ---------------------------------------------------------------- texto
def sin_tildes(s: str) -> str:
    return unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()


STOP = set("""
a al algo ante antes asi aunque bajo cada como con contra cual cuales cuando de del desde donde dos e el ella ellas
ello ellos en entre era eran es esa esas ese eso esos esta estas este esto estos fue fueron ha han hasta hay la las
le les lo los mas muy no nos o otra otras otro otros para pero poco por que se ser si sin sobre son su sus tambien
tan tanto te tiene tienen todo todos tres un una unas uno unos y ya the and with figura foto fotografia tabla cuadro
pagina boletin ingemmet serie geologia geologico geologica cuadrangulo cuadrangulos hoja hojas mapa parte zona zonas
formacion formaciones grupo grupos miembro unidad unidades capas capa color colores estratos estrato grano granos
secuencia secuencias region regiones provincia distrito departamento metros espesor grosor nivel niveles tipo tipos
area areas presenta presentan encuentra encuentran observa observan puede pueden siendo hacia segun mediante dicha
dicho dichos dichas misma mismo mismos mismas sector sectores esta estan estas estos otro aproximadamente general
""".split())

# Sinónimos y términos equivalentes de geología no metálica (en español de los boletines de INGEMMET).
# Si una palabra o frase buscada pertenece a un grupo, se buscan también las demás del grupo.
SINONIMOS: list[list[str]] = [
    ["arena silicea", "arena cuarzosa", "arenas silíceas", "arenas cuarzosas", "cuarzoarenita", "arena de cuarzo"],
    ["arenisca cuarzosa", "areniscas cuarzosas", "cuarzoarenita", "ortocuarcita", "arenisca cuarcitica"],
    ["cuarcita", "cuarcitas", "ortocuarcita", "metacuarcita", "cuarcitica"],
    ["silice", "silicea", "siliceo", "silicio"],
    ["eolico", "eolica", "eolicos", "duna", "dunas", "medano", "medanos", "barcana", "barjana"],
    ["caliza", "calizas", "calcarea", "calcareo", "coquina", "carbonato de calcio"],
    ["dolomita", "dolomia", "dolomitica"],
    ["marga", "margas", "calizas margosas"],
    ["arcilla", "arcillas", "caolin", "caolinita", "bentonita", "illita", "montmorillonita", "arcilla refractaria"],
    ["yeso", "yesos", "anhidrita", "sulfato de calcio"],
    ["diatomita", "diatomitas", "tierra de diatomeas", "diatomeas"],
    ["puzolana", "puzolanas", "toba", "tobas", "ceniza volcanica", "pomez"],
    ["feldespato", "feldespatos", "ortosa", "plagioclasa", "pegmatita"],
    ["travertino", "travertinos", "marmol", "marmoles"],
    ["baritina", "barita"],
    ["fosfato", "fosforita", "fosforitas"],
    ["borato", "boratos", "ulexita", "borax", "colemanita"],
    ["sal", "halita", "salmuera", "salar"],
    ["talco", "esteatita"],
    ["mica", "micas", "muscovita", "biotita", "sericita"],
    ["oxido de hierro", "oxidos de hierro", "hematita", "limonita", "goethita", "ferruginosa", "ferruginoso"],
    # fórmulas químicas: exactas (solo su forma escrita en las tablas)
    ["fe2o3", "fe 2o3"], ["sio2", "sio 2"], ["al2o3", "al 2o3"], ["cao"], ["mgo"], ["caco3"], ["p2o5"],
    ["blanca", "blanco", "blanquecina", "blanquecino", "blancas", "blanquecinas"],
    ["grano grueso", "granos gruesos", "grano medio a grueso"],
    ["bien clasificada", "bien seleccionada", "bien clasificadas", "bien seleccionadas"],
    ["cantera", "canteras", "explotacion", "tajo abierto"],
]
_GRUPOS = [[sin_tildes(x) for x in g] for g in SINONIMOS]


def _formas(palabra: str) -> list[str]:
    """Variantes de una palabra: singular/plural y femenino/masculino (sin tildes)."""
    p = sin_tildes(palabra)
    if len(p) < 4 or not p.isalpha():
        return [p]
    base = p
    if base.endswith("es") and len(base) > 5 and base[-3] not in "aeiou":
        base = base[:-2]
    elif base.endswith("s"):
        base = base[:-1]
    out = {p, base, base + ("es" if base[-1] not in "aeiou" else "s")}
    if base[-1] in "ao":
        otra = base[:-1] + ("o" if base[-1] == "a" else "a")
        out |= {otra, otra + "s"}
    return sorted(out)


def _variantes_frase(frase: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+", sin_tildes(frase))
    if not toks:
        return []
    if len(toks) > 3:
        return [" ".join(toks)]
    combos = itertools.product(*[_formas(t) if t not in STOP else [t] for t in toks])
    return sorted({" ".join(c) for c in combos})[:40]


def conceptos(consulta: str) -> list[dict]:
    """«arena cuarzosa, blanca; SiO2» → [{texto, variantes[frases sin tildes]}]: cada parte separada por coma o punto y
    coma es un concepto; se amplía con su grupo de sinónimos y con plural/género."""
    out = []
    for parte in re.split(r"[,;\n]+", consulta):
        parte = parte.strip()
        if not parte:
            continue
        n = " ".join(re.findall(r"[a-z0-9]+", sin_tildes(parte)))
        frases = {n}
        for g in _GRUPOS:
            if n in g or any(_variantes_frase(n) and v in g for v in _variantes_frase(n)):
                frases |= set(g)
        variantes = sorted({v for f in frases for v in _variantes_frase(f)})
        out.append({"texto": parte, "variantes": variantes, "sinonimos": sorted(frases - {n})})
    return out


def _fts(variantes: list[str]) -> str:
    return "(" + " OR ".join(f'"{v}"' for v in variantes) + ")"


# ---------------------------------------------------------------- índice
def _conexion() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=30, check_same_thread=False)
    c.execute("""CREATE TABLE IF NOT EXISTS boletines (archivo TEXT PRIMARY KEY, codigo TEXT, titulo TEXT, paginas INT,
                 sin_texto INT, tam INT, mtime REAL, indexado TEXT, segundos REAL)""")
    c.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS paginas USING fts5(archivo UNINDEXED, pagina UNINDEXED, texto,
                 tokenize = "unicode61 remove_diacritics 2")""")
    c.execute("CREATE TABLE IF NOT EXISTS vocab (palabra TEXT PRIMARY KEY, df INT)")
    c.execute("CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT)")
    return c


def codigo_de(nombre: str) -> str | None:
    """«B-033-Estudio…pdf» → «33-B»; «A044-Boletin…» → «44-A»."""
    m = re.search(r"(?<![A-Za-z])([ABCD])-?0*(\d{1,3})(?!\d)", nombre)
    return f"{int(m.group(2))}-{m.group(1)}" if m else None


def _titulo_de(nombre: str) -> str:
    t = re.sub(r"\.pdf$", "", nombre, flags=re.I)
    t = re.sub(r"^[ABCD]-?\d{1,3}-?", "", t)
    return re.sub(r"[_]+", " ", t).replace("Boletin-", "").replace("Boletin ", "").strip(" -")


def _pdfs() -> list[Path]:
    if not CARPETA.is_dir():
        return []
    vistos, out = set(), []
    for p in sorted(CARPETA.iterdir()):
        if p.is_file() and p.suffix.lower() == ".pdf" and p.name.lower() not in vistos:
            vistos.add(p.name.lower())
            out.append(p)
    return out


def _ocr(pagina) -> str:
    if os.environ.get("BIBLIOTECA_OCR", "").lower() != "tesseract":
        return ""
    try:
        return pagina.get_textpage_ocr(language="spa", dpi=200, full=True).extractText()
    except Exception:  # noqa: BLE001  (Tesseract no instalado)
        return ""


def _indexar_uno(c: sqlite3.Connection, p: Path) -> None:
    import fitz
    t0 = time.time()
    doc = fitz.open(p)
    filas, sin = [], 0
    for i, pag in enumerate(doc):
        txt = pag.get_text()
        if len(txt.strip()) < MIN_TEXTO:
            txt = _ocr(pag) or txt
            if len(txt.strip()) < MIN_TEXTO:
                sin += 1
        filas.append((p.name, i + 1, txt))
    st = p.stat()
    c.execute("DELETE FROM paginas WHERE archivo = ?", (p.name,))
    c.executemany("INSERT INTO paginas (archivo, pagina, texto) VALUES (?, ?, ?)", filas)
    c.execute("INSERT OR REPLACE INTO boletines VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'), ?)",
              (p.name, codigo_de(p.name), _titulo_de(p.name), len(doc), sin, st.st_size, st.st_mtime, round(time.time() - t0, 2)))
    c.commit()


def _rehacer_vocab(c: sqlite3.Connection) -> None:
    df: Counter = Counter()
    for (txt,) in c.execute("SELECT texto FROM paginas"):
        df.update({w for w in re.findall(r"[a-z]{4,}", sin_tildes(txt)) if w not in STOP})
    c.execute("DELETE FROM vocab")
    c.executemany("INSERT INTO vocab VALUES (?, ?)", [(w, n) for w, n in df.items() if n >= 2])
    c.execute("INSERT OR REPLACE INTO meta VALUES ('n_paginas', ?)", (str(c.execute("SELECT count(*) FROM paginas").fetchone()[0]),))
    c.commit()


def revisar(forzar: bool = False, esperar: bool = False) -> dict:
    """Revisa la carpeta (como máximo cada REVISAR_CADA s salvo `forzar`) e indexa en un hilo lo nuevo o cambiado."""
    with _candado:
        if _estado["estado"] == "indexando":
            return dict(_estado)
        if not forzar and time.time() - _estado["ultima_revision"] < REVISAR_CADA:
            return dict(_estado)
        _estado.update(estado="indexando", error=None, hechos=0, total=0, actual=None, ultima_revision=time.time())

    def trabajo():
        try:
            c = _conexion()
            hay = {r[0]: (r[1], r[2]) for r in c.execute("SELECT archivo, tam, mtime FROM boletines")}
            pdfs = _pdfs()
            nombres = {p.name for p in pdfs}
            pendientes = [p for p in pdfs if hay.get(p.name) != (p.stat().st_size, p.stat().st_mtime)]
            borrados = [a for a in hay if a not in nombres]
            with _candado:
                _estado["total"] = len(pendientes)
            for a in borrados:
                c.execute("DELETE FROM paginas WHERE archivo = ?", (a,))
                c.execute("DELETE FROM boletines WHERE archivo = ?", (a,))
            for p in pendientes:
                with _candado:
                    _estado["actual"] = p.name
                try:
                    _indexar_uno(c, p)
                except Exception as e:  # noqa: BLE001  (PDF dañado: se sigue con los demás)
                    with _candado:
                        _estado["error"] = f"{p.name}: {type(e).__name__}"
                with _candado:
                    _estado["hechos"] += 1
            if pendientes or borrados or not c.execute("SELECT 1 FROM vocab LIMIT 1").fetchone():
                _rehacer_vocab(c)
            c.commit()
            c.close()
        except Exception as e:  # noqa: BLE001
            with _candado:
                _estado["error"] = f"{type(e).__name__}: {e}"
        finally:
            with _candado:
                _estado.update(estado="listo", actual=None)

    h = threading.Thread(target=trabajo, daemon=True)
    h.start()
    if esperar:
        h.join()
    with _candado:
        return dict(_estado)


def estado() -> dict:
    disponible = CARPETA.is_dir()
    if disponible:
        revisar()
    c = _conexion()
    filas = c.execute("SELECT archivo, codigo, titulo, paginas, sin_texto, indexado, segundos FROM boletines ORDER BY codigo").fetchall()
    c.close()
    with _candado:
        e = dict(_estado)
    return {
        "disponible": disponible, "carpeta": str(CARPETA), **e,
        "n_boletines": len(filas), "n_paginas": sum(f[3] or 0 for f in filas), "n_sin_texto": sum(f[4] or 0 for f in filas),
        "boletines": [{"archivo": a, "codigo": cod, "titulo": t, "paginas": n, "sin_texto": s, "indexado": ix, "segundos": sg}
                      for a, cod, t, n, s, ix, sg in filas],
        "nota": None if disponible else "La biblioteca funciona en la laptop, donde está la carpeta «boletines» con los PDF.",
    }


# ---------------------------------------------------------------- búsqueda
_UNIDAD = re.compile(r"\b(Formaci[oó]n|Fm\.|Grupo|Miembro|Dep[oó]sitos?|Complejo)\s+((?:[A-ZÁÉÍÓÚÑ][\wáéíóúñ'-]+)(?:\s+(?:de\s+)?[A-ZÁÉÍÓÚÑ][\wáéíóúñ'-]+)?)")


_NO_NOMBRE = {"esta", "este", "estas", "estos", "en", "la", "el", "los", "las", "se", "al", "por", "con", "sus", "su", "que",
              "son", "sobre", "hacia", "entre", "y", "a", "del", "de", "una", "un", "foto", "figura", "tabla", "cuadro", "lamina",
              "edad", "estado", "nombre", "litologia", "descripcion", "simbolo", "espesor", "ambiente"}


def _unidades(texto: str) -> list[str]:
    out = []
    texto = re.sub(r"\s+", " ", texto)
    for m in _UNIDAD.finditer(texto):
        ws = m.group(2).split()
        while ws and sin_tildes(ws[-1]) in _NO_NOMBRE:
            ws.pop()
        if not ws:
            continue
        tipo = "Formación" if m.group(1).lower().startswith(("formaci", "fm")) else m.group(1).capitalize()
        nom = " ".join(ws)
        if nom.split()[0].lower() in {"el", "la", "los", "las", "del", "de"} or len(nom) < 4:
            continue
        out.append(f"{tipo} {nom}")
    return out


def _cuenta(texto_n: str, variantes: list[str]) -> int:
    return sum(len(re.findall(r"\b" + re.escape(v) + r"\b", texto_n)) for v in variantes)


def buscar(consulta: str, todas: bool = False, limite: int = 80, boletin: str | None = None) -> dict:
    cs = conceptos(consulta)
    if not cs:
        return {"conceptos": [], "resultados": [], "relacionadas": [], "unidades": [], "boletines": []}
    c = _conexion()
    expr = (" AND " if todas else " OR ").join(_fts(x["variantes"]) for x in cs)
    filtro, args = "", [expr]
    if boletin:
        filtro, args = " AND archivo = ?", [expr, boletin]
    t0 = time.time()
    try:
        filas = c.execute(f"""SELECT archivo, pagina, texto, snippet(paginas, 2, '«', '»', ' … ', 28), bm25(paginas)
                              FROM paginas WHERE paginas MATCH ?{filtro} ORDER BY bm25(paginas) LIMIT 600""", args).fetchall()
    except sqlite3.OperationalError as e:
        c.close()
        raise ValueError(f"Consulta no válida: {e}") from e
    meta = {r[0]: (r[1], r[2]) for r in c.execute("SELECT archivo, codigo, titulo FROM boletines")}
    res = []
    for archivo, pag, texto, frag, bm in filas:
        tn = sin_tildes(texto)
        cuentas = [_cuenta(tn, x["variantes"]) for x in cs]
        hallados = [x["texto"] for x, n in zip(cs, cuentas) if n]
        res.append({"archivo": archivo, "codigo": meta.get(archivo, (None, None))[0], "titulo": meta.get(archivo, (None, archivo))[1],
                    "pagina": pag, "fragmento": re.sub(r"\s+", " ", frag).strip(), "conceptos": hallados,
                    "veces": sum(cuentas), "puntaje": round(len(hallados) * 10 - bm, 2), "_texto": texto})
    # más conceptos distintos en la página primero; luego bm25
    res.sort(key=lambda r: -r["puntaje"])
    # PALABRAS RELACIONADAS: tf en las páginas halladas × idf en todo el corpus
    n_pag = int((c.execute("SELECT valor FROM meta WHERE clave = 'n_paginas'").fetchone() or ["1"])[0])
    propias = {w for x in cs for v in x["variantes"] for w in v.split()}
    tf: Counter = Counter()
    en_pag: Counter = Counter()
    for r in res[:120]:
        ws = [w for w in re.findall(r"[a-z]{5,}", sin_tildes(r["_texto"])) if w not in STOP and w not in propias]
        tf.update(ws)
        en_pag.update(set(ws))
    cand = [w for w, n in en_pag.items() if n >= 3]
    df = {}
    for i in range(0, len(cand), 500):
        lote = cand[i:i + 500]
        df.update(dict(c.execute(f"SELECT palabra, df FROM vocab WHERE palabra IN ({','.join('?' * len(lote))})", lote).fetchall()))
    # cuánto más frecuente es la palabra en las páginas halladas que en todo el corpus («lift»), por su presencia
    R = max(min(len(res), 120), 1)
    puntos = sorted(((en_pag[w] * math.log(lift), w) for w in cand if df.get(w, 0) >= 3
                     for lift in [(en_pag[w] / R) / (df[w] / max(n_pag, 2))] if lift > 2), reverse=True)
    relacionadas = [{"palabra": w, "veces": tf[w], "paginas": en_pag[w]} for _, w in puntos[:24]]
    uds: Counter = Counter()
    for r in res[:200]:
        uds.update(set(_unidades(r["_texto"])))
    por_bol: Counter = Counter(r["archivo"] for r in res)
    c.close()
    salida = []
    for r in res[:limite]:
        u = sorted(set(_unidades(r["_texto"])))[:6]
        r = {k: v for k, v in r.items() if k != "_texto"}
        r["unidades"] = u
        salida.append(r)
    return {
        "consulta": consulta, "todas": todas, "segundos": round(time.time() - t0, 2),
        "conceptos": [{k: v for k, v in x.items() if k != "variantes"} | {"n_variantes": len(x["variantes"])} for x in cs],
        "total_paginas": len(res), "resultados": salida,
        "boletines": [{"archivo": a, "codigo": meta.get(a, (None, None))[0], "titulo": meta.get(a, (None, a))[1], "paginas": n}
                      for a, n in por_bol.most_common(30)],
        "unidades": [{"nombre": u, "paginas": n} for u, n in uds.most_common(20)],
        "relacionadas": relacionadas,
    }


def ruta_pdf(archivo: str) -> Path | None:
    """Ruta segura de un PDF de la carpeta (sin «..» ni rutas)."""
    if "/" in archivo or "\\" in archivo or archivo.startswith("."):
        return None
    p = CARPETA / archivo
    return p if p.is_file() and p.suffix.lower() == ".pdf" else None


# ---------------------------------------------------------------- catálogo (qué falta descargar)
_CAPAS_CAT = {   # capa SERV_BOLETINES → (tipo, campo título, campo número, campo serie, campos de enlace)
    1: ("Carta geológica 1:100 000", "TITULO", "NUMERO_BOL", None, ("REPOSITORIO", "LINK")),
    2: ("Carta geológica 1:50 000", "TITULO", "NUMERO", "SERIE", ("REPOSITORIO", "LINK")),
    4: ("Rocas y minerales industriales / recursos minerales", "TITULOBOLETIN", "NUMERO", "SERIE", ("URL_REPOSITORIO", "URL_WEB")),
    5: ("Geoquímica", "TITULOBOLETIN", "NUMERO", "SERIE", ("URL_REPOSITORIO", "URL_WEB")),
    6: ("Geotermia", "TITULOBOLETIN", "NUMERO", "SERIE", ("URL_REPOSITORIO", "URL_WEB")),
    7: ("Prospección", "TITULOBOLETIN", "NUMERO", "SERIE", ("URL_REPOSITORIO", "URL_WEB")),
}
_cat_cache: tuple[float, list] | None = None


def _codigo_cat(a: dict, c_tit: str, c_num: str, c_serie: str | None) -> str | None:
    tit = str(a.get(c_tit) or "")
    m = re.search(r"BOL\.?\s*(\d{1,3})\s*-?\s*([ABCD])\b", tit, flags=re.I)
    if m:
        return f"{int(m.group(1))}-{m.group(2).upper()}"
    num = re.sub(r"\D", "", str(a.get(c_num) or ""))
    serie = str(a.get(c_serie) or "").strip().upper()[:1] if c_serie else "A"   # capa 1: cartas 1:100 000 = serie A
    if not serie:
        m = re.search(r"\b([ABCD])\s*-?\s*0*(\d{1,3})\b", str(a.get(c_num) or ""))
        if m:
            return f"{int(m.group(2))}-{m.group(1)}"
    return f"{int(num)}-{serie}" if num and serie else None


def _bajar_catalogo() -> list[dict]:
    import geocatmin_rmi as g
    from shapely.prepared import prep
    import ranking
    censo = ranking._leer("censo_silice.json")
    centros = []
    for cod, d in censo.items():
        ab = ranking._ab(d.get("50K")) or ranking._ab(d.get("100K"))
        if ab > 0:
            lat, lon = ranking._centro(cod)
            centros.append((lon, lat, ab))
    from shapely.geometry import Point
    out = []
    for lid, (tipo, c_tit, c_num, c_serie, c_urls) in _CAPAS_CAT.items():
        try:
            j = g._get(f"{g.BASE}/SERV_BOLETINES/MapServer/{lid}/query",
                       {"where": "1=1", "returnGeometry": "true", "outSR": 4326, "maxAllowableOffset": 0.01,
                        "outFields": "*", "f": "json"}, timeout=90)
        except Exception:  # noqa: BLE001
            continue
        for f in j.get("features") or []:
            a = f.get("attributes") or {}
            geom = g.esri_a_shapely(f.get("geometry"))
            link = next((str(a.get(k)).strip() for k in c_urls if a.get(k) and str(a.get(k)).startswith("http")), None)
            ha_ab, lat, lon = 0.0, None, None
            if geom is not None and not geom.is_empty:
                pg = prep(geom)
                ha_ab = sum(ab for x, y, ab in centros if pg.contains(Point(x, y)))
                cp = geom.representative_point()
                lat, lon = round(cp.y, 4), round(cp.x, 4)
            out.append({"codigo": _codigo_cat(a, c_tit, c_num, c_serie), "tipo": tipo, "titulo": str(a.get(c_tit) or "").strip(),
                        "link": link, "lat": lat, "lon": lon,
                        "km_fabrica": round(ranking._km(lat, lon)) if lat is not None else None,
                        "silicea_ab_km2": round(ha_ab / 100, 1)})
    # un registro por código (la capa 1 trae un polígono por boletín; algunos se repiten)
    unicos: dict[str, dict] = {}
    for b in out:
        k = b["codigo"] or b["titulo"]
        if k not in unicos or (b["silicea_ab_km2"] or 0) > (unicos[k]["silicea_ab_km2"] or 0):
            unicos[k] = b
    return list(unicos.values())


def catalogo(refrescar: bool = False) -> dict:
    """Todos los boletines del índice espacial de GEOCATMIN, con los ya descargados marcados y los que faltan
    priorizados (km² de geología silícea A/B en su área según el censo; desempata la cercanía a la fábrica)."""
    global _cat_cache
    lista = None
    if not refrescar and _cat_cache and time.time() - _cat_cache[0] < 24 * 3600:
        lista = _cat_cache[1]
    if lista is None and not refrescar and CATALOGO_JSON.exists() and time.time() - CATALOGO_JSON.stat().st_mtime < 7 * 86400:
        lista = json.loads(CATALOGO_JSON.read_text(encoding="utf-8"))
    if lista is None:
        lista = _bajar_catalogo()
        if lista:
            CATALOGO_JSON.write_text(json.dumps(lista, ensure_ascii=False), encoding="utf-8")
    _cat_cache = (time.time(), lista)
    c = _conexion()
    tengo = {r[0] for r in c.execute("SELECT codigo FROM boletines") if r[0]}
    c.close()
    def grupo(b):   # 1 rocas y minerales industriales · 2 cartas geológicas · 3 regionales (geoquímica, prospección…)
        t = sin_tildes(b["titulo"])
        if "rocas y minerales industriales" in t or "minerales industriales" in t or b["tipo"].startswith("Rocas"):
            return 1
        return 2 if b["tipo"].startswith("Carta") else 3
    filas = [dict(b, descargado=bool(b["codigo"]) and b["codigo"] in tengo, grupo=grupo(b)) for b in lista]
    filas.sort(key=lambda b: (b["descargado"], b["grupo"], -(b["silicea_ab_km2"] or 0), b["km_fabrica"] or 1e9))
    return {"total": len(filas), "descargados": sum(b["descargado"] for b in filas), "boletines": filas,
            "nota": ("El repositorio de INGEMMET tiene protección anti-bots: la descarga la haces tú desde tu navegador. "
                     "Guarda el PDF en la carpeta «boletines» y la app lo lee sola.")}
