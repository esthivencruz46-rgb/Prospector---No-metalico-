"""BÚSQUEDA POR PALABRAS CLAVE de las materias primas en los documentos a <= 300 km de la planta (29/12/2026, pedido
del usuario: «poner en el buscador cada palabra de interés y, sin discriminar, buscar qué formación, roca ígnea o
metamórfica lo tiene»; NO se busca primero por la geología: se lee todo el texto).

Uso (desde backend/):  python scripts/lectura_palabras.py [radio_km]
  → datos/lectura_palabras.json   todas las menciones (para el Excel; no se sube)
  → datos/lectura_documentos.json resumen de interés por documento (se sube: lo muestra la capa «Zonas estudiadas»)
Excel (python del sistema, con openpyxl):  python -I scripts/excel_lectura_palabras.py datos/lectura_palabras.json <salida.xlsx>

Método (aprobado por el usuario; SIN sulfato de sodio ni yeso, que el usuario rechazó):
  palabras FUERTES cuentan solas; las DÉBILES («cuarzo», «sílice», «feldespato»…) solo con un calificativo en la misma
  oración («abundante», «puro», «leucócrata»…). Hospedante = unidad nombrada en la oración (no como objeto de «corta a /
  sobre / infrayace…»), si no el título de la sección, si no la última del párrafo; tipo de roca (sedimentaria, ígnea
  intrusiva, volcánica, metamórfica, depósito). Nivel = fuerza + lo que sube − lo que baja + química citada (SiO2, CaO,
  MgO, K2O, Na2O, Fe2O3); mineralización metálica → «no»; tablas, clastos y roca de otra unidad no pasan de media/baja.
  Documentos REGIONALES o que salen del círculo: la mención cuenta solo si el párrafo o la página nombra un lugar a
  <= radio km (localidad.sitios). Lectura automática: verificar cada cita en su PDF y página.
"""
import collections
import json
import math
import re
import sqlite3
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
import evidencia_bib  # noqa: E402
import lectura_materias  # noqa: E402
import localidad  # noqa: E402

PLANTA = (-13.0808, -76.3877)
R_KM = float(sys.argv[1]) if len(sys.argv) > 1 and __name__ == "__main__" else 300.0
BIB = AQUI / "datos" / "biblioteca.sqlite"
BOL = AQUI.parent / "boletines"
SALIDA = AQUI / "datos" / "lectura_palabras.json"
RESUMEN = AQUI / "datos" / "lectura_documentos.json"
AMPLIO_KM2 = 13000   # más que ~4 hojas 1:100 000: estudio regional
pp = evidencia_bib._plano_pos


def km(a, b, c, d):
    r = math.radians
    return 6371 * 2 * math.asin(math.sqrt(math.sin(r(c - a) / 2) ** 2 + math.cos(r(a)) * math.cos(r(c)) * math.sin(r(d - b) / 2) ** 2))


# ------------------------------------------------------------------ términos
def palabra(w):
    if w.endswith(("o", "a")):
        return w[:-1] + "[oa]s?"
    if w.endswith("e"):
        return w + "s?"
    if w[-1] in "nlrdz":
        return w + "(?:es)?"
    return w


def fr(frase):
    partes = [palabra(w) if not any(c in w for c in "[(\\?") else w for w in frase.split()]
    return r"(?<![a-z0-9])" + r"\s+".join(partes) + r"(?![a-z])"


def rx(lst):
    return re.compile("|".join("(?:%s)" % fr(t) for t in lst))


MAT = {
    "silice": {
        "nombre": "Sílice",
        "fuertes": ["arena cuarzosa", "arena silicea", "arena blanca", "arena eolica", "deposito eolico", "arena de duna",
                    "duna", "medano", "barjan", "barcana", "manto eolico", "arena de playa", "cordon litoral",
                    "arena industrial", "arena para vidrio", "arena de fundicion", "cuarzoarenita", "cuarzo arenita",
                    "ortocuarcita", "protocuarcita", "arenisca cuarzosa", "arenisca cuarcitica", "arenisca silicea",
                    "arenisca blanca", "arenisca sacaroidea", "arenisca friable", "arenisca deleznable",
                    "arenisca madura", "supermadura", "cuarcita", "metacuarcita", "metarenisca cuarzosa",
                    "veta de cuarzo", "vetilla de cuarzo", "filon de cuarzo", "dique de cuarzo", "lente de cuarzo",
                    "bolsonada de cuarzo", "cuerpo de cuarzo", "cuarzo lechoso", "cuarzo hialino", "cuarzo masivo",
                    "cuarzo esteril", "cristal de roca", "nucleo de cuarzo", "cuarzolita", "silexita", "silice masiva",
                    "silice oquerosa", "vuggy silica", "sinter siliceo", "geiserita", "quartz arenite", "silica sand",
                    "quartzite", "vein quartz"],
        "debiles": ["cuarzo", "silice", "quartz"],
        "califica": r"abundante|gran cantidad|rico en|rica en|ricos en|predomin|mayormente|casi exclusivamente|"
                    r"monominerali|\bpur[oa]s?\b|blanco lechoso|lechos[oa]|(?<![\d,.])(?:[4-9]\d|100)(?:[.,]\d+)?\s*%",
        "sube": ["blanc", "lechos", r"\bpur[oa]", "masiv", "bien seleccionad", "bien clasificad", "redondead",
                 "subredondead", "madurez", "madura", "matriz escasa", "cemento siliceo", "sobrecrecimiento",
                 "bancos potentes", "estratos potentes", "grano medio", "grano grueso", "friable", "vidrio", "cantera"],
        "baja": [r"oxidos? de hierro", "limonit", "hematit", "goethit", "jarosit", "rojiz", "pardo", "amarillent",
                 "violace", "abigarrad", "pirit", "materia organica", "carbonos", "glauconit", r"\bmicas?\b",
                 "biotit", "feldespat", "arcos", "litico", "matriz arcillosa", "cromit", "circon", "cianita",
                 "andalucit", "sillimanit", "espinela", "ilmenit", "magnetit", "silicificaci", "stockwork",
                 "greisen", "jasperoide", r"\boro\b|aurifer", "cobre", "lutitas? intercalad", "intercalad"],
    },
    "caliza": {
        "nombre": "Caliza",
        "fuertes": ["caliza", "piedra caliza", "calcita masiva", "carbonato de calcio", r"\bcal\b(?!\s*\.)",
                    "horno de cal", "cal viva", "marmol", "travertino", "toba calcarea", "tufa calcarea", "calcreta",
                    "caliche", "coquina", "lumaquela", "conchuela", "calcarenita", "calcirudita", "calcilutita",
                    "micrita", "biomicrita", "oosparita", "limestone"],
        "debiles": ["calcare[oa]", "mudstone", "wackestone", "packstone", "grainstone", "boundstone", "rudstone",
                    "karst", "karstic[oa]", "dolina"],
        "califica": r"caliz|carbonat|micrit|bioclast|masiv|\bpur[oa]",
        "sube": ["blanc", "gris clar", "crema", "beige", "masiv", "bancos gruesos", "bancos potentes", "estratos gruesos",
                 "alta pureza", "alto calcio", "calcitic", "efervescencia fuerte", "cantera", "cemento", r"\bcal\b"],
        "baja": ["dolomit", "margos", "arcillos", "lutace", "limos", "arenos", "silicificad", "chert", "silex",
                 "bituminos", "negr", "fetid", "pirit", "ferrugin", "tablead", "capas delgadas", "estratos delgados",
                 r"lutitas?", "skarn", "corneana", "hornfels", "mineraliz"],
    },
    "dolomita": {
        "nombre": "Dolomita",
        "fuertes": ["dolomia", "dolomita", "dolomitic[oa]", "dolomitizad[oa]", "dolomitizacion", "caliza magnesiana",
                    "marmol dolomitico", "doloesparita", "dolosparita", "dolomicrita", "dolarenita", "dolostone",
                    "carbonato de magnesio", "marmol", r"reaccion debil (?:al|con el) (?:hcl|acido)", "no efervesce",
                    "efervescencia debil", "efervesce lentamente", "piel de elefante"],
        "debiles": ["magnesian[oa]"],
        "califica": r"dolom|magnes|mgo",
        "sube": ["blanc", "gris clar", "masiv", "bancos gruesos", "bancos potentes", "sacaroide", "cristalin",
                 "cantera"],
        "baja": ["ankerit", "siderit", "ferros", "en silla", "saddle", r"\bpb\b|plomo|galena", r"\bzn\b|zinc|esfalerit",
                 "chert", "silicificad", "arcillos", "bituminos", "evaporit", "vetillas", "skarn", "mineraliz"],
    },
    "feldespato_k": {
        "nombre": "Feldespato potásico",
        "fuertes": ["feldespato potasico", "feldespatos potasicos", r"feldespatos? k\b", "ortosa", "ortoclasa",
                    "microclina", "pertita", "mesopertita", "sanidina", "adularia", "amazonita", "textura rapakivi",
                    "pegmatita", "pegmatitic[oa]", "aplita", "aplitic[oa]", "aplogranito", r"sienita(?!\s+nefelin)",
                    "sienitic[oa]", "cuarzosienita", "sienogranito", "granito alcalino", "granito potasico",
                    "leucogranito", "alaskita", "granofiro", "arcosa", "arcosic[oa]", "arena feldespatica",
                    "arenisca feldespatica", "jabre", "maicillo", "traquita", "k-feldspar", "orthoclase", "microcline",
                    "perthite", "pegmatite", "syenite"],
        "debiles": ["feldespato", "monzogranito", "granito"],
        "califica": r"leucocrat|rosad|carne|abundante|megacrist|fenocrist|potasic|alcalin|gran cantidad",
        "sube": ["leucocrat", "sin maficos", "escasos maficos", "grano grueso", "pegmatit", "cerami", "porcelan",
                 "cantera", "blanc"],
        "baja": ["biotit", "hornblend", "piroxen", "turmalin", "chorlo", "granate", "magnetit", "ilmenit", "esfena",
                 "allanit", "epidot", "clorit", "mesocrat", "melanocrat", "enclaves", "maficos abundantes",
                 "sericitizad", "argilizad", "caolinizad", "propilitic", "alteracion potasica", "sulfuros",
                 r"oxidos? de hierro", "hematit"],
    },
    "feldespato_na": {
        "nombre": "Feldespato sódico",
        "fuertes": ["albita", "albitita", "albitizacion", "albitizad[oa]", "cleavelandita", "oligoclasa",
                    "plagioclasa sodica", "plagioclasa acida", "antipertita", "feldespato sodico", "sienita nefelinica",
                    "foyaita", "nefelina", "sodalita", "cancrinita", "fonolita", "trondhjemita", "plagiogranito",
                    "leucotonalita", "granito sodico", "queratofido", "nepheline syenite", "albite"],
        "debiles": ["tonalita"],
        "califica": r"leucocrat|albit|sodic",
        "sube": ["leucocrat", "sin maficos", "escasos maficos", "grano grueso", "pegmatit", "cerami", "cantera", "blanc"],
        "baja": ["biotit", "hornblend", "piroxen", "magnetit", "epidot", "clorit", "mesocrat", "melanocrat",
                 "andesina", "labradorit", "anortit", "gabro", "diorita", "espilita", "sericitizad", "argilizad",
                 "caolinizad", "propilitic", "sulfuros"],
    },
}
for m in MAT.values():
    m["rx_f"] = rx(m["fuertes"])
    m["rx_d"] = rx(m["debiles"])
    m["rx_c"] = re.compile(m["califica"])
    m["rx_s"] = [(t, re.compile(t)) for t in m["sube"]]
    m["rx_b"] = [(t, re.compile(t)) for t in m["baja"]]

CLASTO = re.compile(r"clastos|rodados|cantos|guijarr|conglomerad|fragmentos de")
USO = re.compile(r"cantera|explotaci|reservas|toneladas|tajo|labor(?:es)? artesanal|concesion no metalica|"
                 r"rocas y minerales industriales|no metalic")
QUIM = {"SiO2": r"si\s?o\s?2", "CaO": r"ca\s?o(?![a-z0-9])", "MgO": r"mg\s?o(?![a-z0-9])", "K2O": r"k\s?2\s?o",
        "Na2O": r"na\s?2\s?o", "Fe2O3": r"fe\s?2\s?o\s?3"}
QUIM = {k: re.compile(r"(?<![a-z])" + v + r"\s*[:=(%)\s]*\s*(\d{1,2}(?:[.,]\d{1,3})?)") for k, v in QUIM.items()}
RANGO = {"SiO2": (40, 100), "CaO": (20, 60), "MgO": (5, 25), "K2O": (2, 17), "Na2O": (2, 15), "Fe2O3": (0, 30)}


def quimica(tp):
    out = {}
    for k, r in QUIM.items():
        for m_ in r.finditer(tp):
            try:
                v = float(m_.group(1).replace(",", "."))
            except ValueError:
                continue
            lo, hi = RANGO[k]
            if lo <= v <= hi:
                out.setdefault(k, []).append(v)
    return {k: max(v) if k != "Fe2O3" else min(v) for k, v in out.items()}


# ------------------------------------------------------------------ hospedante
L = r"[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñü'\-]+"
NOM = L + r"(?:\s+(?:de\s+(?:la\s+|las\s+|los\s+)?|del\s+)?" + L + r"){0,3}"
UNI = re.compile(r"(Complejo\s+[Mm]etam[oó]rfico(?=\s+de\s))\s+(?:de\s+(?:la\s+|los\s+)?)(" + NOM + r")|(Formaci[oó]n|FORMACI[OÓ]N|Fm\.|Grupo|GRUPO|Gr\.|Miembro|Mb\.|Complejo|COMPLEJO|S[uú]per\s*[Uu]nidad|"
                 r"Superunidad|Unidad|Batolito|BATOLITO|Plut[oó]n|PLUT[OÓ]N|Stock|Intrusivo|Centro\s+[Vv]olc[aá]nico|"
                 r"Volc[aá]nico|Secuencia|Monzogranito|Granito|Granodiorita|Tonalita|Diorita|Sienita|Gabro|P[oó]rfido|"
                 r"Esquistos|Gneis|M[aá]rmoles|Cuarcitas|Pegmatitas?)\s+(?:de\s+(?:la\s+|los\s+)?)?(" + NOM + r")")
DEP = re.compile(r"[Dd]ep[oó]sitos?\s+(e[oó]lic|aluvial|aluvia|coluvial|fluvial|marin|glaciar|lacustr|morr[eé]nic|"
                 r"proluvial|fluvioglaciar)\w*")
MALOS = {"Sur", "Norte", "Este", "Oeste", "Perú", "Peru", "Lima", "Tabla", "Figura", "Foto", "Cuadro", "Mapa",
         "Superior", "Inferior", "Medio", "Mineral", "Elemento", "Muestra", "Código", "Codigo", "Unidad", "Estratigráfica", "Estratigrafica", "Geológica", "Geologica", "Relaciones",
         "Ag", "Minera", "Sustancia", "Arqueológico", "Arqueologico", "De", "Litológica", "Litologica", "Geológico", "Geologico", "Regional", "Andes", "Cordillera"}
# títulos de sección: «3.1.3. Monzogranito Huachocolpa», «FORMACIÓN CHAMBARÁ», «Grupo Pucará (TrJi-pu)»
TIT = re.compile(r"^\s*(?:\d+(?:\.\d+){1,4}\.?\s+|[IVX]+\.\s+)?(.{4,90})$")
ROCA_TIPO = [
    ("metamórfica", r"metamorf|esquist|gneis|filita|pizarra|migmatit|cuarcita|marmol|corneana|hornfels|skarn|anfibolit|"
                    r"metamonzo|metagran|metacuarc"),
    ("ígnea intrusiva", r"batolito|pluton|stock|intrusiv|superunidad|super unidad|granit|granodiorit|tonalit|diorit|"
                        r"gabro|sienit|monzonit|monzogranit|porfido|pegmatit|aplita|apofisis|dique"),
    ("volcánica", r"volcanic|andesit|dacit|riolit|toba|ignimbrit|lava|brecha volcan|traquit|basalt|piroclast"),
    ("depósito", r"deposito|aluvial|coluvial|eolic|fluvial|morren|glaciar|cuaternari|duna|medano"),
    ("sedimentaria", r"formacion|grupo|miembro|fm\.|gr\.|arenisca|caliza|lutita|dolom|conglomerad|limolit|marga|secuencia"),
]


def tipo_host(host, contexto):
    h = pp(host or "")
    for t, r in ROCA_TIPO:
        if re.search(r, h):
            if t == "sedimentaria":
                break
            return t
    c = pp(contexto or "")
    if re.search(r"^(formacion|grupo|miembro|fm|gr)\b", h):
        if re.search(ROCA_TIPO[2][1], c) and not re.search(r"arenisca|caliza|lutita|dolom|limolit|conglomer", c):
            return "volcánica"
        return "sedimentaria"
    for t, r in ROCA_TIPO:
        if re.search(r, h):
            return t
    return "sin clasificar"


def unidades_en(texto):
    out = []
    for m_ in UNI.finditer(texto):
        if m_.group(1):
            out.append((m_.start(), m_.end(), "Complejo metamórfico de " + m_.group(2).strip()))
            continue
        nombre = m_.group(4).strip(" -'")
        primero = nombre.split()[0]
        if primero in MALOS or len(nombre) < 3:
            continue
        tipo = m_.group(3)
        tipo = {"Fm.": "Formación", "Gr.": "Grupo", "Mb.": "Miembro"}.get(tipo, tipo)
        tipo = tipo[0].upper() + tipo[1:].lower() if tipo.isupper() else tipo
        nombre = nombre.title() if nombre.isupper() else nombre
        out.append((m_.start(), m_.end(), f"{tipo} {nombre}"))
    for m_ in DEP.finditer(texto):
        out.append((m_.start(), m_.end(), "Depósitos " + {"e": "eólicos", "a": "aluviales", "c": "coluviales",
                                                          "f": "fluviales", "m": "marinos", "g": "glaciares",
                                                          "l": "lacustres", "p": "proluviales"}.get(pp(m_.group(1))[0], m_.group(1))))
    return sorted(out)


SIN = "<sin unidad>"


REL = re.compile(r"(intruy|intrusiv[oa]s? en|cort[ae]n?|sobreyac|infrayac|suprayac|subyac|sobre (?:la|el|los|las)|"
                 r"bajo (?:la|el|los|las)|encima|debajo|contacto|similar|semejante|correlacion|discordan|yace|"
                 r"equivalente|a diferencia|mientras que|al igual)[a-z]*\W+(?:\w+\W+){0,4}$")


def relacion(p, ini):
    return bool(REL.search(pp(p[max(0, ini - 60):ini])))


def titulo_de(linea):
    """Unidad del título; SIN si es un título que no nombra unidad (cierra la sección anterior); None si no es título."""
    s = linea.strip()
    if len(s) < 4 or len(s) > 95 or s.endswith((".", ",", ";")) and not re.match(r"^\d", s):
        return None
    m_ = TIT.match(s)
    if not m_:
        return None
    cuerpo = m_.group(1)
    numerado = bool(re.match(r"^\s*(?:\d+(?:\.\d+){1,4}\.?|[IVX]+\.)\s+[A-ZÁÉÍÓÚÑ]", s))
    mayus = sum(c.isupper() for c in cuerpo) >= 0.8 * max(1, sum(c.isalpha() for c in cuerpo)) and len(cuerpo) >= 6
    us = unidades_en(cuerpo)
    if us and (numerado or mayus or len(cuerpo) < 60):
        return us[0][2]
    if numerado and not re.search(r"\d{3,}", cuerpo):
        return SIN
    return None


# ------------------------------------------------------------------ texto
def parrafos(texto):
    """[(parrafo, titulo_vigente_al_inicio)] para una página; los títulos se detectan por línea."""
    t = re.sub(r"<[^>]+>", " ", texto)
    t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)
    bloques, act, tits = [], [], []
    for linea in t.replace("\f", "\n\n").split("\n"):
        tt = titulo_de(linea)
        if tt:
            if act:
                bloques.append(" ".join(act))
                act = []
            tits.append((len(bloques), tt))
            continue
        if not linea.strip():
            if act:
                bloques.append(" ".join(act))
                act = []
            continue
        act.append(linea.strip())
        if linea.rstrip().endswith((".", ":")) and len(linea.strip()) < 60:
            bloques.append(" ".join(act))
            act = []
    if act:
        bloques.append(" ".join(act))
    return [re.sub(r"\s+", " ", b) for b in bloques], tits


ORACION = re.compile(r"(?<=[.;])\s+(?=[A-ZÁÉÍÓÚÑ(«\"0-9])")


def oraciones(p):
    pos, out = 0, []
    for m_ in ORACION.finditer(p):
        out.append((pos, p[pos:m_.start()]))
        pos = m_.end()
    out.append((pos, p[pos:]))
    return out


# ------------------------------------------------------------------ documentos
def docs_biblioteca(inv):
    con = sqlite3.connect(f"file:{BIB}?mode=ro", uri=True)
    cods = {r[0]: r[1] for r in con.execute("SELECT archivo, codigo FROM boletines")}
    for arch, cod in cods.items():
        if cod not in inv:
            continue
        pags = con.execute("SELECT pagina, texto, origen FROM paginas WHERE archivo=? ORDER BY CAST(pagina AS INTEGER)",
                           (arch,)).fetchall()
        yield cod, arch, [(int(p), t or "", o) for p, t, o in pags]


def docs_sin_indexar(inv, ya):
    import fitz
    for f in sorted(BOL.glob("A[0-9][0-9][0-9][0-9]*.pdf")):
        cod = f.name[:5]
        if cod in ya or cod not in inv:
            continue
        try:
            d = fitz.open(f)
        except Exception:  # noqa: BLE001
            continue
        pags = [(i + 1, p.get_text() or "", "texto") for i, p in enumerate(d)]
        d.close()
        if sum(len(t) for _, t, _ in pags) < 200:
            yield cod, f.name, None          # escaneado: queda para OCR
            continue
        yield cod, f.name, pags


def ubicar(tp_par, tp_pag):
    """Lugar a <= 300 km nombrado en el párrafo (o en la página)."""
    for tp in (tp_par, tp_pag):
        s = localidad.sitios(tp)
        best = None
        for (la, lo), n in zip(s["puntos"], s["nombres"] + ["UTM"] * len(s["puntos"])):
            d_ = km(PLANTA[0], PLANTA[1], la, lo)
            if d_ <= R_KM and (best is None or d_ < best[1]):
                best = (n, d_, la, lo)
        if best:
            return best
    return None


def nivel(pts, met):
    if met:
        return "no (mineralización)"
    return "alta" if pts >= 4 else "media" if pts >= 2 else "baja"


def analizar(cod, arch, pags, f_inv):
    local = f_inv["alcance"].startswith("local") and (
        f_inv["alcance"] == "local (punto)" or (f_inv.get("km2_dentro") or 0) >= 0.9 * (f_inv.get("km2") or 1))
    hall = []
    fuera = 0
    titulo = None
    for pag, texto, origen in pags:
        bloques, tits = parrafos(texto)
        tp_pag = None
        ti = dict(tits) if False else None  # noqa
        tit_por_bloque = {}
        j = 0
        for i in range(len(bloques) + 1):
            while j < len(tits) and tits[j][0] <= i:
                titulo = tits[j][1]
                j += 1
            tit_por_bloque[i] = None if titulo == SIN else titulo
        for bi, p in enumerate(bloques):
            tpp = pp(p)
            letras = sum(c.isalpha() for c in tpp)
            if letras < 0.55 * max(1, len(tpp.replace(" ", ""))):      # tabla / basura de OCR
                continue
            us_par = unidades_en(p)
            for o_ini, o in oraciones(p):
                to = pp(o)
                if len(to) < 25:
                    continue
                for mid, M in MAT.items():
                    tf = sorted({m_.group(0) for m_ in M["rx_f"].finditer(to)})
                    td = []
                    if not tf:
                        td = sorted({m_.group(0) for m_ in M["rx_d"].finditer(to)})
                        if not td or not M["rx_c"].search(to):
                            continue
                    pos = (M["rx_f"].search(to) or M["rx_d"].search(to)).start() + o_ini
                    q = quimica(to)
                    # hospedante: misma oración (la más cercana), luego el párrafo hacia atrás, luego el título
                    host, fuente = None, None
                    en_or = [u for u in us_par if o_ini <= u[0] < o_ini + len(o) and not relacion(p, u[0])]
                    antes = [u for u in us_par if u[0] < o_ini and not relacion(p, u[0])]
                    if en_or:
                        host = min(en_or, key=lambda u: abs(u[0] - pos))[2]
                        fuente = "oración"
                    elif tit_por_bloque.get(bi):
                        host, fuente = tit_por_bloque[bi], "título de sección"
                    elif antes:
                        host, fuente = antes[-1][2], "párrafo"
                    sube = [t for t, r in M["rx_s"] if r.search(to)]
                    baja = [t for t, r in M["rx_b"] if r.search(to)]
                    if CLASTO.search(to):
                        baja.append("clastos/rodados")
                    if REL.search(to[max(0, pos - o_ini - 60):pos - o_ini]):
                        baja.append("roca de otra unidad (corta a / sobre / bajo…)")
                    sl = to.replace(" ", "")
                    tabla = sum(c.isdigit() for c in sl) > 0.15 * max(1, len(sl))
                    met = lectura_materias.metalico(o) and mid in ("silice", "dolomita", "caliza")
                    pts = (2 if tf else 1) + min(3, len(sube)) - min(4, len(baja))
                    if mid == "silice" and q.get("SiO2"):
                        pts += 2 if q["SiO2"] >= 95 else 1 if q["SiO2"] >= 90 else -1
                    if mid == "caliza" and q.get("CaO"):
                        pts += 2 if q["CaO"] >= 54 else 1 if q["CaO"] >= 50 else -1
                    if mid == "dolomita" and q.get("MgO"):
                        pts += 2 if q["MgO"] >= 19 else 1 if q["MgO"] >= 15 else -1
                    if mid == "feldespato_k" and q.get("K2O"):
                        pts += 2 if q["K2O"] >= 10 else 1 if q["K2O"] >= 7 else 0
                    if mid == "feldespato_na" and q.get("Na2O"):
                        pts += 2 if q["Na2O"] >= 8 else 1 if q["Na2O"] >= 6 else 0
                    if "Fe2O3" in q:
                        pts += 1 if q["Fe2O3"] <= 0.3 else -1 if q["Fe2O3"] > 1 else 0
                    lugar = None
                    if not local:
                        if tp_pag is None:
                            tp_pag = pp(texto)
                        lugar = ubicar(pp(p), tp_pag)
                        if not lugar:
                            fuera += 1
                            continue
                    hall.append({
                        "doc": cod, "archivo": arch, "pagina": pag, "ocr": "ocr" in (origen or ""), "materia": mid,
                        "terminos": tf or td, "fuerza": "fuerte" if tf else "débil + calificativo",
                        "host": host, "host_fuente": fuente, "host_tipo": tipo_host(host, o) if host else "sin unidad",
                        "sube": sube, "baja": baja, "quimica": q, "uso": bool(USO.search(to)), "metalico": met,
                        "puntos": pts, "nivel": ("media" if nivel(pts, met) == "alta" else nivel(pts, met)) if tabla else nivel(pts, met),
                        "tabla": tabla, "cita": o.strip()[:600],
                        "lugar": lugar[0] if lugar else None, "km": round(lugar[1], 1) if lugar else f_inv.get("km"),
                    })
    return hall, fuera


def inventario() -> dict:
    """Documentos del índice de fuentes (INGEMMET + biblioteca) a <= R_KM de la planta, con su alcance."""
    import pyproj
    from shapely.geometry import Point, shape
    from shapely.ops import transform
    import fuentes
    aeqd = pyproj.CRS(proj="aeqd", lat_0=PLANTA[0], lon_0=PLANTA[1], datum="WGS84")
    a_m = pyproj.Transformer.from_crs("EPSG:4326", aeqd, always_xy=True).transform
    circ = Point(0, 0).buffer(R_KM * 1000, 256)
    out = {}
    for d in fuentes.documentos()["documentos"]:
        cod = d.get("codigo")
        if not cod:
            continue
        f = {"codigo": cod, "serie": d.get("serie"), "titulo": d.get("titulo"), "anio": d.get("anio")}
        if d.get("punto"):
            x, y = a_m(d["punto"][1], d["punto"][0])
            k = math.hypot(x, y) / 1000
            if k > R_KM:
                continue
            f.update(alcance="local (punto)", km=round(k, 1))
        elif d.get("geom"):
            g = transform(a_m, shape(d["geom"]).buffer(0))
            gi = g.intersection(circ)
            if gi.is_empty or gi.area <= 0:
                continue
            tot = g.area / 1e6
            f.update(km=round(g.distance(Point(0, 0)) / 1000, 1), km2=round(tot), km2_dentro=round(gi.area / 1e6),
                     alcance="regional" if tot > AMPLIO_KM2 else "local (área)")
        elif d.get("nacional"):
            f.update(alcance="nacional", km=0)
        else:
            continue
        out[cod] = f
    return out


def depurar(h: dict) -> dict:
    """Clastos de un conglomerado o roca de otra unidad no describen la unidad como materia prima; nombres basura."""
    if any(b_.startswith(("clastos", "roca de otra")) for b_ in h["baja"]) and h["nivel"] in ("alta", "media"):
        h["nivel"] = "baja"
    if h["host"]:
        h["host"] = re.sub(r"\s+(Fotograf[ií]a|Foto|Figura|Tabla|Cuadro|L[aá]mina)\b.*$", "", h["host"])
        if re.match(r"^(Monzogranito|Granito|Sienita|Tonalita|Diorita|Granodiorita|Gabro) (Sienogranito|Monzogranito|"
                    r"Granito|Granodiorita|Tonalita|Diorita|Ordoviciano|Cretácico|Jurásico|Paleozoico)", h["host"]):
            h["host"], h["host_tipo"], h["host_fuente"] = None, "sin unidad", None
    return h


ORD_NIV = {"alta": 0, "media": 1, "baja": 2, "no (mineralización)": 3}


def _mejor(xs):
    return sorted(xs, key=lambda x: (ORD_NIV[x["nivel"]], x["tabla"], -x["puntos"], x["fuerza"] != "fuerte"))[0]


def resumen(docs: list, hall: list) -> dict:
    """Resumen de interés por documento: por materia prima, cuántas menciones y de qué nivel, en qué unidades y las
    mejores citas (con página). Es lo que muestra la capa «Zonas estudiadas» al tocar un estudio."""
    por_doc = collections.defaultdict(list)
    for h in hall:
        por_doc[h["doc"]].append(h)
    out = {}
    for d in docs:
        xs = por_doc.get(d["doc"], [])
        mats = {}
        for mid in MAT:
            ms = [x for x in xs if x["materia"] == mid]
            if not ms:
                continue
            c = collections.Counter(x["nivel"] for x in ms)
            us = collections.defaultdict(list)
            for x in ms:
                if x["host"]:
                    us[x["host"]].append(x)
            unidades = sorted(({"unidad": u, "tipo": _mejor(v)["host_tipo"], "nivel": _mejor(v)["nivel"],
                                "pagina": _mejor(v)["pagina"], "n": len(v)} for u, v in us.items()),
                              key=lambda u: (ORD_NIV[u["nivel"]], -u["n"]))[:6]
            buenas = sorted([x for x in ms if x["nivel"] in ("alta", "media")],
                            key=lambda x: (ORD_NIV[x["nivel"]], x["tabla"], x["host"] is None, -x["puntos"]))
            vistos, citas = set(), []
            for x in buenas:
                k = (x["host"], x["pagina"])
                if k in vistos:
                    continue
                vistos.add(k)
                citas.append({"unidad": x["host"], "nivel": x["nivel"], "pagina": x["pagina"], "ocr": x["ocr"],
                              "cita": x["cita"][:320], "quimica": x["quimica"], "lugar": x["lugar"],
                              "a_favor": x["sube"][:4], "en_contra": x["baja"][:4]})
                if len(citas) >= 3:
                    break
            mats[mid] = {"n": len(ms), "alta": c["alta"], "media": c["media"], "baja": c["baja"],
                         "mineralizacion": c["no (mineralización)"],
                         "mejor": min((x["nivel"] for x in ms), key=ORD_NIV.get), "unidades": unidades, "citas": citas}
        out[d["doc"]] = {"archivo": d["archivo"], "paginas": d["paginas"], "km": d["km"], "alcance": d["alcance"],
                         "menciones": len(xs), "fuera": d["descartados_fuera_300km"], "materias": mats}
    return out


def main():
    t0 = time.time()
    inv = inventario()
    print(f"{len(inv)} documentos del índice a <= {R_KM:.0f} km", flush=True)
    res, resumen_docs, escaneados = [], [], []
    ya = set()
    for fuente in ("bib", "pdf"):
        it = docs_biblioteca(inv) if fuente == "bib" else docs_sin_indexar(inv, ya)
        for cod, arch, pags in it:
            ya.add(cod)
            if pags is None:
                escaneados.append({"doc": cod, "archivo": arch})
                continue
            h, fuera = analizar(cod, arch, pags, inv[cod])
            h = [depurar(x) for x in h]
            res.extend(h)
            resumen_docs.append({"doc": cod, "archivo": arch, "paginas": len(pags), "fuente": fuente,
                                 "alcance": inv[cod]["alcance"], "km": inv[cod].get("km"), "anio": inv[cod].get("anio"),
                                 "titulo": inv[cod].get("titulo"), "serie": inv[cod].get("serie"),
                                 "hallazgos": len(h), "descartados_fuera_300km": fuera})
            print(f"{cod:8} {len(pags):5} págs  {len(h):5} hallazgos  {fuera:5} fuera/sin ubicar", flush=True)
    gen = time.strftime("%Y-%m-%d %H:%M")
    json.dump({"generado": gen, "radio_km": R_KM, "documentos": resumen_docs, "escaneados": escaneados,
               "hallazgos": res}, open(SALIDA, "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"generado": gen, "radio_km": R_KM, "planta": list(PLANTA), "documentos": resumen(resumen_docs, res)},
              open(RESUMEN, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"TOTAL {len(resumen_docs)} documentos, {len(res)} menciones; escaneados sin texto: "
          f"{[e['doc'] for e in escaneados]} · {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
