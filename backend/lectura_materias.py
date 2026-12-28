"""LECTURA DE LA CARTA GEOLÓGICA PARA DOLOMITA (con mármol), FELDESPATO POTÁSICO, FELDESPATO SÓDICO (09/12/2026) y
CALIZA (24/12/2026).

Como vidrio_desc.py para la arena silícea: califica la descripción de INGEMMET (LITO1/LITOLOGIA/DESCRIP/NAME) de un
polígono —o un párrafo de un boletín— para el lote de vidrio flotado: roca de interés, lo que la favorece y lo que la
malogra (hierro, máficos, chert, lutitas, volcánicas…). Niveles alta ≥ 55 · media ≥ 35 · baja ≥ 15 · no.
  · Dolomita: dolomía o mármol dolomítico principal > mármol > dolomía intercalada > caliza dolomítica. Mármol o dolomía
    NOMBRADOS nunca bajan de «baja» (el laboratorio del usuario vio dolomita en mármoles), salvo roca principal volcánica.
  · Feldespato K: pegmatita > sienita > aplita > leucogranito/sienita cuarzosa > sienogranito > granito/arcosa.
  · Feldespato Na: sienita nefelínica > albitita > trondhjemita/plagiogranito > aplita > pegmatita.
Usada por scripts/censo_materias.py (ranking por materia prima) y por geocatmin_rmi.buscar (lectura de cada zona).
Es lectura del texto, no química: la dolomía se confirma con MgO y el feldespato con K2O+Na2O y Fe2O3."""
from __future__ import annotations

import re
import unicodedata


def sn(s) -> str:
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()


def hay(p, t):
    return re.search(p, t) is not None


NIVELES = [(55, "alta"), (35, "media"), (15, "baja")]


def nivel(p):
    return next((n for u, n in NIVELES if p >= u), "no")


def principal(a):
    """Roca principal del polígono: LITO1 (50K) o el comienzo de LITOLOGIA / DESCRIP."""
    for k in ("LITO1", "LITOLOGIA", "DESCRIP"):
        v = sn(a.get(k))
        if v and v not in ("<null>", "null", "none"):
            return v[:60]
    return ""


def leer_dolomita(a, t):
    pr = principal(a)
    fav, con = [], []
    dolo = r"\bdolom[ií]?(as?|itas?)\b"           # dolomía / dolomita (no «dolomítica»)
    p, roca = 0, None
    if hay(dolo, pr) or hay(r"marmol(es)? dolomitic", pr):
        p, roca = 60, "dolomía principal" if hay(dolo, pr) else "mármol dolomítico principal"
    elif hay(r"marmol", pr):
        p, roca = 40, "mármol principal"
    elif hay(r"marmol(es)? dolomitic|dolomias? marmoliz", t):
        p, roca = 42, "mármol dolomítico en la secuencia"
    elif hay(dolo, t):
        p, roca = 32, "dolomía en la secuencia"
    elif hay(r"calizas? dolomitic|dolomitizad", t):
        p, roca = 20, "caliza dolomítica"
    elif hay(r"marmol", t):
        p, roca = 18, "mármol en la secuencia"
    else:
        return None
    if hay(r"\b(blanc|crema|beige|gris clar|blanquecin)", t):
        p += 6; fav.append("color claro")
    if hay(r"\b(masiv|potente|bancos|gruesos estratos|estratos gruesos)", t):
        p += 5; fav.append("bancos potentes / masiva")
    if hay(r"sacaroid|cristalin", t) and "marmol" in t:
        p += 2; fav.append("mármol cristalino")
    for patron, castigo, txt in [
        (r"chert|silex|pedernal|nodulos? silic", 10, "chert / sílex (SiO2)"),
        (r"silicificad", 10, "silicificada (SiO2)"),
        (r"ferrugin|\brojiz|\boxidos? de hierro|limonit|hematit", 10, "hierro"),
        (r"\b(lutitas?|limolitas?|margas?|limoarcillit|arcillit)", 8, "intercalada con lutitas/margas (Al2O3, Fe2O3)"),
        (r"volcan|andesit|\btobas?\b|derrame|basalt", 12, "rocas volcánicas"),
        (r"skarn|tremolit|wollastonit|granate|serpentin", 8, "metamorfismo de contacto (silicatos de Ca-Mg)"),
        (r"bitumin|carbonos|materia organica", 5, "bituminosa / materia orgánica"),
        (r"\barenisc|\bcuarcit|conglomer", 6, "con areniscas/cuarcitas (SiO2)"),
        (r"\b(gneis|esquisto|filita|anfibolit|migmatit)", 8, "complejo metamórfico (mármol menor)"),
    ]:
        if hay(patron, t):
            p -= castigo; con.append(txt)
    # Mármol o dolomía NOMBRADOS: el laboratorio vio dolomita en mármoles (usuario, 09/12/2026) → nunca se
    # descartan por las otras rocas de la descripción; quedan al menos en «baja» (verificar con MgO),
    # salvo que la roca principal sea volcánica.
    if roca != "caliza dolomítica" and not hay(r"volcan|andesit|\btoba|derrame|basalt", pr):
        p = max(p, 15)
    return {"p": p, "nivel": nivel(p), "roca": roca, "favor": fav, "contra": con}


# FELDESPATOS CASI SIN HIERRO (10/12/2026, pedido del usuario: «tanto potásico como sódico… TODOS con muy poco o nada de
# hierro»): si la descripción cita hierro (óxidos, limonita, hematita, magnetita, pirita) o máficos abundantes (biotita,
# hornblenda, piroxeno…), la lectura no pasa de BAJA; si los máficos van como «escasos / trazas / accesorios», no pasa
# de MEDIA. Leucócrata o «sin máficos» suma.
_RE_FE_FUERTE = r"ferrugin|oxidos? de hierro|limonit|hematit|magnetit|pirit|\brojiz|melanocrat|mesocrat|\bmafic|ferromagnes"
_RE_MAFICO = r"biotit|hornblend|hornablend|anfibol|piroxen|augita|clorit|epidot"
_RE_POCO = r"(escas|poc[oa]s?\b|trazas?|accesori|subordinad|minorit|ocasional|rar[oa]s?\b)[a-z ]{0,25}$"


def _sin_hierro(t, p, roca, fav, con):
    tope = 100
    fuerte = [m.group(0) for m in re.finditer(_RE_FE_FUERTE, t)]
    if re.search(r"(sin|ausencia de|libre de|carece de)\s+(minerales\s+)?(maficos|ferromagnes)", t):
        fuerte = [x for x in fuerte if not x.startswith(("mafic", "ferromagnes"))]
        p += 3
        fav.append("sin minerales máficos")
    maf = [(m.group(0), bool(re.search(_RE_POCO, t[max(0, m.start() - 40):m.start()]))) for m in re.finditer(_RE_MAFICO, t)]
    abundantes = sorted({x for x, poco in maf if not poco})
    pocos = sorted({x for x, poco in maf if poco})
    if fuerte or abundantes:
        tope, p = 34, p - min(4 * len(set(fuerte) | set(abundantes)) + 2, 14)
        con.append("con hierro (se busca casi sin hierro): " + ", ".join(sorted(set(fuerte)) + abundantes))
    elif pocos:
        tope, p = 54, p - 3
        con.append("máficos escasos: " + ", ".join(pocos))
    elif hay(r"leucocrat|blanc", t):
        fav.append("sin hierro citado")
    p = min(p, tope)
    return {"p": p, "nivel": nivel(p), "roca": roca, "favor": fav, "contra": con}


def leer_feld_k(a, t):
    pr = principal(a)
    fav, con = [], []
    if hay(r"nefelin", t):
        return None                                   # va a la lectura sódica
    if hay(r"pegmatit", pr):
        p, roca = 58, "pegmatita principal"
    elif hay(r"\bsienita", pr) and not hay(r"sienita con cuarzo|cuarzosienit", pr):
        p, roca = 50, "sienita principal"
    elif hay(r"\baplit", pr):
        p, roca = 45, "aplita principal"
    elif hay(r"leucogranit|granito (alcalin|leucocrat)|sienita con cuarzo|cuarzosienit", pr):
        p, roca = 38, "granito leucócrata / sienita cuarzosa"
    elif hay(r"pegmatit", t):
        p, roca = 32, "pegmatitas en la unidad"
    elif hay(r"\bsienogranit", pr):
        p, roca = 30, "sienogranito"
    elif hay(r"\baplit|\bsienita", t):
        p, roca = 25, "aplitas / sienita en la unidad"
    elif hay(r"monzogranit|\bgranitos?\b", pr):
        p, roca = 16, "granito / monzogranito"
    elif hay(r"\barcos", pr):
        p, roca = 16, "arcosa (arena feldespática)"
    elif hay(r"\barcos|arenisca feldespat", t):
        p, roca = 10, "arcosa en la secuencia"
    else:
        return None
    if hay(r"feldespatos? (potasic|k\b)|\bortosa|microclin|\bfpsk|ortoclas", t):
        p += 7; fav.append("feldespato K / ortosa citado")
    if hay(r"gran proporcion|abundante feldespato|feldespato k en gran", t):
        p += 4; fav.append("feldespato abundante")
    if hay(r"leucocrat|rosad|\brosa\b|rosace", t):
        p += 5; fav.append("leucócrata / rosado")
    if hay(r"grano grueso|megacrist|\bgrueso", t):
        p += 3; fav.append("grano grueso")
    if hay(r"moscovit|muscovit", t) and not hay(r"biotit", t):
        p += 2; fav.append("mica blanca (no biotita)")
    if hay(r"diorit|gabro|tonalit|granodiorit", pr):
        p -= 8; con.append("roca principal intermedia (plagioclasa cálcica)")
    if hay(r"caoliniz|argiliz|alterad", t):
        p -= 4; con.append("alteración (caolinización)")
    if hay(r"\b(gneis|esquisto|migmatit|milonit|metagranit|meta-granit)", t):
        p -= 5; con.append("metamorfizado / foliado")
    return _sin_hierro(t, p, roca, fav, con)


def leer_feld_na(a, t):
    pr = principal(a)
    fav, con = [], []
    if hay(r"sienita nefelin|nefelin", t):
        p, roca = 62 if hay(r"nefelin", pr) else 45, "sienita nefelínica"
    elif hay(r"albitit", t):
        p, roca = 58, "albitita"
    elif hay(r"trondhj|plagiogranit", pr):
        p, roca = 42, "trondhjemita / plagiogranito"
    elif hay(r"\baplit", pr):
        p, roca = 36, "aplita principal (K-Na)"
    elif hay(r"pegmatit", pr):
        p, roca = 30, "pegmatita principal (K-Na)"
    elif hay(r"\baplit|pegmatit", t):
        p, roca = 20, "aplitas / pegmatitas en la unidad"
    elif hay(r"tonalit", pr) and hay(r"leucocrat", t):
        p, roca = 16, "tonalita leucócrata (plagioclasa)"
    else:
        return None
    if hay(r"\balbita\b|oligoclas|feldespato sodic|plagioclasa sodic", t):
        p += 6; fav.append("albita / oligoclasa citada")
    if hay(r"leucocrat|blanc", t):
        p += 4; fav.append("leucócrata / blanca")
    if hay(r"labradorit|andesina|bytownit|anortit", t):
        p -= 6; con.append("plagioclasa cálcica (andesina/labradorita)")
    return _sin_hierro(t, p, roca, fav, con)


def leer_caliza(a, t):
    """CALIZA (24/12/2026, pedido del usuario: caliza con muy poco hierro y sin refractarios). Caliza o travertino
    principal > mármol calcítico > caliza en la secuencia > calcarenita/coquina. Resta lo que mete MgO (dolomía),
    SiO2 (chert, arenisca), Al2O3 (lutitas, margas), hierro, volcánicas y metamorfismo de contacto.
    La caliza es muy común: «caliza principal» sola es MEDIA; llega a ALTA solo si la carta dice además color claro,
    bancos masivos o pureza (sin eso 1 899 cuadrículas quedaban en P2)."""
    pr = principal(a)
    fav, con = [], []
    caliz = r"\bcaliz(a|as)\b"
    impura_pr = hay(r"caliz(a|as) (margos|arenos|arcillos|dolomit|silic|bitumin|limos)", pr)
    # la roca PRINCIPAL es la primera nombrada («lutitas con niveles de calizas» no es caliza principal)
    m1 = re.search(r"caliz|travertin|marmol|lutit|limolit|arenisc|marga|dolom|andesit|\btoba|conglomer|cuarcit|arcillit|"
                   r"volcan|granit|diorit|pizarr|esquist|basalt|brecha|yeso|limoarcill", pr)
    if m1 and not m1.group(0).startswith(("caliz", "travertin", "marmol")):
        pr = ""                                           # la principal no es carbonatada: caliza solo «en la secuencia»
    if hay(r"travertin", pr):
        p, roca = 50, "travertino principal"
    elif hay(caliz, pr) and not impura_pr:
        p, roca = 46, "caliza principal"
    elif hay(caliz, pr):
        p, roca = 36, "caliza impura principal"
    elif hay(r"marmol", pr) and not hay(r"dolom", pr):
        p, roca = 40, "mármol principal"
    elif hay(caliz, t):
        p, roca = 30, "caliza en la secuencia"
    elif hay(r"travertin", t):
        p, roca = 30, "travertino en la unidad"
    elif hay(r"marmol", t) and not hay(r"marmol(es)? dolomitic", t):
        p, roca = 20, "mármol en la secuencia"
    elif hay(r"calcarenit|coquin", t):
        p, roca = 18, "calcarenita / coquina"
    else:
        return None
    if hay(r"\b(blanc|crema|beige|gris clar|blanquecin)", t):
        p += 6; fav.append("color claro")
    if hay(r"\b(masiv|potente|bancos|gruesos estratos|estratos gruesos)", t):
        p += 5; fav.append("bancos potentes / masiva")
    if hay(r"\bpur[ao]s?\b|alta pureza", t):
        p += 4; fav.append("pura / alta pureza")
    for patron, castigo, txt in [
        (r"dolom", 8, "dolomía / dolomítica (MgO)"),
        (r"chert|silex|pedernal|nodulos? silic", 10, "chert / sílex (SiO2)"),
        (r"silicificad", 10, "silicificada (SiO2)"),
        (r"ferrugin|\brojiz|\boxidos? de hierro|limonit|hematit|\bpirit", 10, "hierro"),
        (r"\b(lutitas?|limolitas?|margas?|margos|limoarcillit|arcillit|arcillos)", 8, "lutitas / margas (Al2O3, Fe2O3)"),
        (r"volcan|andesit|\btobas?\b|derrame|basalt", 12, "rocas volcánicas"),
        (r"skarn|tremolit|wollastonit|granate|serpentin", 8, "metamorfismo de contacto (silicatos de Ca-Mg)"),
        (r"bitumin|carbonos|materia organica|\bnegr", 5, "bituminosa / oscura (materia orgánica)"),
        (r"\barenisc|\bcuarcit|conglomer|arenos", 6, "con areniscas / arena (SiO2)"),
        (r"\b(gneis|esquisto|filita|anfibolit|migmatit)", 8, "complejo metamórfico (mármol menor)"),
    ]:
        if hay(patron, t):
            p -= castigo; con.append(txt)
    if roca in ("caliza principal", "travertino principal", "caliza impura principal") and not hay(r"volcan|andesit|\btoba|derrame|basalt", pr):
        p = max(p, 15)                                    # caliza nombrada como principal: al menos «baja» (verificar con CaO)
    return {"p": p, "nivel": nivel(p), "roca": roca, "favor": fav, "contra": con}


LECTURAS = {"dolomita": leer_dolomita, "feldespato_k": leer_feld_k, "feldespato_na": leer_feld_na, "caliza": leer_caliza}
NOMBRES = {"dolomita": "Dolomita (con mármol)", "feldespato_k": "Feldespato potásico", "feldespato_na": "Feldespato sódico",
           "caliza": "Caliza"}
CAMPOS = ("LITOLOGIA", "DESCRIP", "LITO1", "LITO2", "LITO3", "NAME")


def texto_de(a: dict) -> str:
    return sn(" ".join(str(a.get(k) or "") for k in CAMPOS))


def leer(material: str, a: dict) -> dict | None:
    """Lectura de un polígono de la carta (atributos de GEOCATMIN / geologia.sqlite) o None si no nombra la roca."""
    f = LECTURAS.get(material)
    return f(a, texto_de(a)) if f else None


def aptitud(material: str, texto: str) -> dict:
    """Misma forma que vidrio_desc.aptitud (para evidencia_bib): nivel, puntaje, roca, a_favor, en_contra."""
    L = leer(material, {"DESCRIP": texto})
    if not L:
        return {"nivel": "no", "puntaje": 0, "roca": None, "a_favor": [], "en_contra": []}
    return {"nivel": L["nivel"], "puntaje": L["p"], "roca": L["roca"], "a_favor": L["favor"], "en_contra": L["contra"]}


# nombre propio de la unidad para buscarla en los boletines (los intrusivos: «Súper Unidad Tiabaya» → «tiabaya»)
_ROCAS = re.compile(r"^(granito|monzogranito|sienogranito|granodiorita|tonalita|diorita|aplita|pegmatita|sienita|gabro|"
                    r"monzonita|cuarzomonzonita|adamelita|porfido|\d+)$")
_PREF = re.compile(r"^(s[uú]per\s*unidad|unidad|plut[oó]n|batolito|stock|complejo(\s+metam[oó]rfico)?|formaci[oó]n|grupo|"
                   r"miembro|serie|fm\.?|gpo\.?)\s+((de|del)\s+)?((la|los|las|el)\s+)?", re.I)
_GENERICOS = {"sin denominacion", "nn", "costa", "basal de la costa", "basal", "indiviso", "sedimentario", "volcanico",
              "inferior", "superior", "medio", "intrusivo", "intrusivos", "metamorfico"}
COMUNES = {"santa", "inca", "chonta", "tarma", "ambo", "progreso", "manto", "vilca", "linga", "lachay", "humaya", "calera"}


def clave_unidad(unidad: str) -> str | None:
    for p in reversed([x.strip() for x in str(unidad or "").split(" - ")]):
        q = sn(p)
        q = re.sub(r"\s+(inferior|superior|medio)$", "", _PREF.sub("", q)).strip()
        if not q or _ROCAS.match(q) or q in _GENERICOS or re.match(r"^dep[oó]sitos?\b", q):
            continue
        return q
    return None


def claves_partes(unidad: str) -> set[str]:
    """«Grupo Pucará - Formación Chambará» → {pucara, chambara} (cada parte con nombre propio)."""
    return {k for k in (clave_unidad(p) for p in str(unidad or "").split(" - ")) if k}


def misma_unidad(a: str, b: str) -> bool:
    """¿Es la misma unidad o formación? Igual nombre propio más específico, o una de las dos es solo el grupo de la
    otra («Grupo Pucará» ↔ «Grupo Pucará - Formación Chambará»). Depósitos y unidades sin nombre: nunca por nombre."""
    ka, kb = clave_unidad(a), clave_unidad(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    pa, pb = claves_partes(a), claves_partes(b)
    return (len(pa) == 1 and pa <= pb) or (len(pb) == 1 and pb <= pa)


# roca de la materia prima en la litología/descripción de un polígono (para ubicar la unidad de una muestra)
ROCA_MATERIA = {"dolomita": r"dolom|caliz|marmol|carbonat|calcare",
                "feldespato_k": r"granit|sienit|pegmat|aplit|monzon|intrusiv|leucogran|arcos|feldespat",
                "feldespato_na": r"sienit|nefelin|albit|trondhj|plagiogran|aplit|pegmat|tonalit|granit",
                "caliza": r"caliz|marmol|travert|carbonat|calcare|calcaren|coquin"}


def exige_prefijo(clave: str) -> bool:
    """Nombres que también son palabras o lugares comunes: en el boletín deben ir con «Formación/Unidad/Plutón…»."""
    return len(clave) < 6 or clave in COMUNES or clave.startswith(("san ", "santa ", "santo "))


PREFIJO = (r"(?:formaci[oó]n(?:es)?|fms?\.|grupo|gpo\.|miembro|mbro\.|complejo|serie|unidad|superunidad|s[uú]per\s+unidad|"
           r"plut[oó]n|batolito|stock)")

_RE_OX = re.compile(r"\b(sio2|al2o3|fe2o3|cao|mgo|k2o|na2o)\s*[:=(%)]*\s*(\d{1,2}[.,]\d{1,3})")
PRINCIPAL = {"dolomita": "MgO", "feldespato_k": "K2O", "feldespato_na": "Na2O", "caliza": "CaO"}
_FORM = {"sio2": "SiO2", "al2o3": "Al2O3", "fe2o3": "Fe2O3", "cao": "CaO", "mgo": "MgO", "k2o": "K2O", "na2o": "Na2O"}


def quimica_texto(material: str, texto_plano: str) -> list[dict]:
    """Óxidos escritos junto a su fórmula en un párrafo de boletín (MgO 20,5 …): grupos de valores a ≤ 160 caracteres
    entre sí que incluyan el óxido principal de la materia prima. Lectura automática: revisar en el PDF."""
    grupos, actual, fin = [], {}, -1
    for m in _RE_OX.finditer(texto_plano):
        if actual and m.start() - fin > 160:
            grupos.append(actual); actual = {}
        k = _FORM[m.group(1)]
        v = float(m.group(2).replace(",", "."))
        if k not in actual and v <= 100:
            actual[k] = v
        fin = m.end()
    if actual:
        grupos.append(actual)
    p = PRINCIPAL[material]
    lim = {"MgO": (10, 23), "K2O": (2, 16), "Na2O": (2, 12), "CaO": (40, 57)}[p]
    return [g for g in grupos if p in g and lim[0] <= g[p] <= lim[1] and (g.get("Fe2O3") is None or g["Fe2O3"] < 20)]


_RE_METAL = re.compile(r"hidroterm|\b(ag|pb|zn|cu|au|mo|sn|w)\b\s*[,;)]|galena|esfaler|calcopir|tetraedr|\bmena\b|vetas? de (cuarzo|plata|oro)|"
                       r"mineraliza|yacimiento metal|skarn|reemplazamiento")


def metalico(texto: str) -> bool:
    """¿El párrafo trata de mineralización metálica (vetas, mena, sulfuros, skarn…)? Entonces no describe la roca de la
    unidad: ni su pureza ni su espesor (27/12/2026: el «espesor» del Grupo Pucará salía de una veta de Zn-Pb)."""
    t = sn(texto)
    return bool(_RE_METAL.search(t) or _RE_YACIMIENTO.search(t))


# vocabulario de yacimientos y labores (solo para descartar oraciones de estratigrafía, no las citas de aptitud)
_RE_YACIMIENTO = re.compile(r"filone|filonian|roca caja|metalotecto|yacimiento|\bvetas?\b|\bmina\b")


def aptitud_boletin(material: str, texto: str) -> dict:
    """aptitud() para un párrafo de boletín: descarta tablas (OCR con pocas letras) y párrafos de mineralización
    metálica (la dolomía como roca caja de un depósito de Pb-Zn no dice nada de su pureza)."""
    t = sn(texto)
    letras = sum(ch.isalpha() for ch in t)
    if letras < 0.72 * len(t.replace(" ", "")) or len(t.split()) < 12 or _RE_METAL.search(t):
        return {"nivel": "no", "puntaje": 0, "roca": None, "a_favor": [], "en_contra": []}
    return aptitud(material, texto)
