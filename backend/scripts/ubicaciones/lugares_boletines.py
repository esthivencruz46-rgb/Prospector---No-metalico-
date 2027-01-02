"""LUGARES QUE CITAN LOS BOLETINES (29/11/2026, pedido del usuario: «si el boletín dice "en tal lugar", marcarlo en la
cuadrícula»). Recorre las páginas de la biblioteca (texto + OCR) y saca:
  · topónimos con su tipo escrito delante («cerro Ventanilla», «quebrada Honda», «cantera Lavasil», «caserío Sirac»…),
    ubicados con el nomenclátor (datos/toponimos.sqlite: poblados del INEI vía GEOCATMIN, lagunas, nevados y
    OpenStreetMap) SOLO dentro del área que cubre el boletín (+ 10 km); si el nombre aparece en varios sitios alejados
    (> 6 km) dentro de esa área, se descarta por ambiguo;
  · coordenadas UTM escritas en el texto («E 449 759 / N 9 232 795»), en la zona UTM del boletín.
Se queda con las menciones cuyo párrafo habla de roca silícea (vidrio_desc), de una cantera/muestra/ocurrencia o de
química; cada una con su cita, boletín, página, si es OCR, unidades nombradas en el párrafo y nivel para vidrio.
Salida: datos/lugares_biblioteca.json {actualizado, celdas: {código 25K: [lugar…]}}.
Uso (desde backend/):  python scripts/ubicaciones/lugares_boletines.py"""
import json
import math
import re
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AQUI))
import biblioteca as b  # noqa: E402
import evidencia_bib as ev  # noqa: E402
import lectura_materias  # noqa: E402
import vidrio_desc  # noqa: E402
from pyproj import Transformer  # noqa: E402
from shapely.geometry import Point  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

TOPO = AQUI / "datos" / "toponimos.sqlite"
SALIDA = AQUI / "datos" / "lugares_biblioteca.json"
ALFABETO = "abcdefghijklmnñopqrstuvxyz"

MAY = r"[A-ZÁÉÍÓÚÑ]"
PAL = MAY + r"[A-Za-záéíóúñü'’]+"
NOMBRE = PAL + r"(?:\s+(?:(?:de\s+la|de\s+los|de\s+las|del|de|la|las|los|el)\s+)?" + PAL + r"){0,3}"
AGUA = {"quebrada/río"}
TIPOS = {  # prefijo escrito → tipos del nomenclátor que le corresponden (None = cualquiera)
    "cerro": {"cerro", "nevado"}, "cerros": {"cerro"}, "cº": {"cerro"}, "co.": {"cerro"}, "loma": {"cerro"}, "lomas": {"cerro"},
    "nevado": {"nevado", "cerro"}, "abra": None, "portachuelo": None,
    "quebrada": AGUA, "qda.": AGUA, "qbda.": AGUA, "río": AGUA, "rio": AGUA,
    "laguna": {"laguna"}, "pampa": None, "pampas": None, "valle": None,
    "cantera": None, "canteras": None, "mina": None, "ocurrencia": None, "prospecto": None,
    "hacienda": None, "hda.": None, "caserío": None, "caserio": None, "pueblo": None, "poblado": None, "localidad": None,
    "anexo": None, "sector": None, "paraje": None, "comunidad": None, "centro poblado": None, "villa": None,
    "fundo": None, "estancia": None,
}
_PREF = "|".join(sorted((re.escape(k) for k in TIPOS), key=len, reverse=True))
RE_TOPO = re.compile(r"(?i:\b(" + _PREF + r"))\s+(?:(?i:de\s+(?:la\s+|los\s+|las\s+)?|del\s+))?(" + NOMBRE + r")")
NO_NOMBRE = {"formacion", "grupo", "miembro", "complejo", "tabla", "figura", "foto", "fotografia", "lamina", "cuadro", "mapa",
             "norte", "sur", "este", "oeste", "the", "superior", "inferior", "medio", "cuaternario", "terciario", "cretaceo",
             "jurasico", "peru", "ingemmet", "boletin", "volcanico", "volcanicos", "sedimentario"}
RE_UTM = re.compile(r"\b([2-8]\d{2}\s?\d{3})(?:[.,]\d+)?\s*(?:m\s*)?(?:E\b|Este\b|mE\b)?[\s,;/:\-–()]{1,8}(?:N\s*[:=]?\s*)?"
                    r"([7-9]\s?\d{3}\s?\d{3})(?:[.,]\d+)?\s*(?:m\s*)?(?:N\b|Norte\b|mN\b)?")
RE_TEMA = re.compile(r"silice|silicea|sio2|cuarcit|areniscas? cuarzos|arenas? (?:cuarzos|silice|blanc|eolic)|vidrio")       # materia silícea (no arcillas, calizas…)
# 14/12/2026 (pedido del usuario: «qué lugares y qué hay de interés de la materia prima requerida»): cada materia prima
# con su tema (cantera/ocurrencia de ESA roca) y su lectura del párrafo (vidrio_desc para la sílice, lectura_materias
# para dolomita y feldespatos)
SILICE = "arena_silicea"
TEMAS = {
    SILICE: RE_TEMA,
    # solo nombres de roca: los óxidos (MgO, K2O…) salen en los encabezados de cualquier tabla de análisis y el
    # «ortosa 5 %» de una diorita no es un yacimiento de feldespato
    "dolomita": re.compile(r"dolom|marmol"),
    "feldespato_k": re.compile(r"feldespat\w* potas\w* (?:para|en|de calidad|explota)|pegmatit|sienit"),
    "feldespato_na": re.compile(r"albitit|sienita nefelin|feldespat\w* sodic|plagiogranit|trondhjem"),
}
# cantera/ocurrencia/muestra como SUSTANTIVO («muestra una variación» es un verbo); sin tablas (OCR con pocas letras)
RE_SITIO = re.compile(r"cantera|ocurrencia|explota|yacimiento|prospecto|"
                      r"\bmuestras?\s+(?:n\W|no\.|de\s+(?:roca|mano|canal|arena|dolom|marmol|pegmat|sienit)|[a-z]{0,5}-?\d)")


def es_tabla(t: str) -> bool:
    s = t.replace(" ", "")
    return sum(ch.isalpha() for ch in s) < 0.72 * max(1, len(s))
RE_CANTERA = re.compile(r"cantera|ocurrencia|explota|muestra|deposito|yacimiento|prospecto")
RE_METAL = re.compile(r"\b(Au|Cu|Ag|Pb|Zn|Mo|Sb|As|W)\b(?:\s*[,;]\s*\b(Au|Cu|Ag|Pb|Zn|Mo|Sb|As|W)\b)|[Ff][il1]+[Oo]?n[il1]+[ao]no|tonalita|granodiorita|filones|vetas|\bAu\b")
RE_ACCESO =re.compile(r"(desde|acceso|carretera|trocha|ruta|camino|hacia|llega|via|km|kilometros|partiendo)[^.]{0,45}$")


def plano(s: str) -> str:
    return b.sin_tildes(s or "").lower()


def celda(lat: float, lon: float) -> str | None:
    """Réplica de celdaEn() de frontend/src/geo.ts (cuadrícula 1:25 000)."""
    fila = math.floor(-lat / 0.5) + 1
    col = math.floor((lon + 81.5) / 0.5)
    if not 0 <= col < len(ALFABETO) or fila < 1:
        return None
    norte, oeste = -(fila - 1) * 0.5, -81.5 + col * 0.5
    n50, e50 = lat >= norte - 0.25, lon >= oeste + 0.25
    q = {(True, True): 1, (False, True): 2, (False, False): 3, (True, False): 4}[(n50, e50)]
    norte50 = norte if n50 else norte - 0.25
    oeste50 = oeste + 0.25 if e50 else oeste
    return f"{fila}{ALFABETO[col]}{q}-" + ("N" if lat >= norte50 - 0.125 else "S") + ("E" if lon >= oeste50 + 0.125 else "O")


def parrafo(texto: str, a: int, z: int) -> str:
    """Oración(es) alrededor de la mención: hasta ~260 caracteres a cada lado, cortando en puntos."""
    i = texto.rfind(". ", max(0, a - 260), a)
    i = i + 2 if i >= 0 else max(0, a - 200)
    f = texto.find(". ", z, z + 320)
    f = f + 1 if f >= 0 else min(len(texto), z + 260)
    t = re.sub(r"</?(?:table|thead|tbody|tr|td|th)[^>]*>", " · ", texto[i:f])      # tablas leídas por OCRia (HTML)
    t = re.sub(r"(?:\s*·\s*){2,}", " · ", t)
    t = re.sub(r"\s+", " ", t).strip(" ·")
    if t[:1].islower() and " " in t:
        t = "… " + t.split(" ", 1)[1]
    return t[:560]


def unidades_en(tp: str) -> list[str]:
    out: list[str] = []
    # «\b»: en «comunidad campesina» no hay una «unidad campesina»
    for m in re.finditer(r"\b" + ev.PREFIJO + r"\s+(?:de\s+)?([a-z][a-z]+)", tp):
        u = m.group(1)
        if u not in ev.GENERICOS and u not in out and len(u) > 3:
            out.append(u)
    return out[:4]


def lectura(materia: str, cita: str) -> dict:
    if materia == SILICE:
        return vidrio_desc.aptitud(cita)
    return lectura_materias.aptitud_boletin(materia, cita)


def quimica(materia: str, pc: str) -> list[dict]:
    if materia == SILICE:
        return ev.quimica(pc)
    return lectura_materias.quimica_texto(materia, pc)


def interes(materia: str, r: dict, q: list[dict], cantera: bool) -> str:
    """Una línea con lo que interesa del lugar para la materia prima: roca, a favor, en contra y química citada."""
    partes = []
    if r.get("roca"):
        partes.append(str(r["roca"]))
    if r.get("a_favor"):
        partes.append("a favor: " + ", ".join(r["a_favor"][:3]))
    if r.get("en_contra"):
        partes.append("en contra: " + ", ".join(r["en_contra"][:2]))
    if q:
        g = q[0]
        partes.append("química citada: " + " · ".join(f"{k} {v:g} %" for k, v in g.items() if isinstance(v, (int, float))))
    if cantera and not partes:
        partes.append("cantera, muestra u ocurrencia citada")
    return "; ".join(partes)


def main() -> None:
    t0 = time.time()
    topo = sqlite3.connect(TOPO)
    lugares = defaultdict(list)
    for nom, clave, tipo, fuente, lat, lon in topo.execute("SELECT nombre, clave, tipo, fuente, lat, lon FROM lugares"):
        if len(clave) >= 4:
            lugares[clave].append((nom, tipo, fuente, lat, lon))
    print(f"nomenclátor: {len(lugares)} nombres")
    c = sqlite3.connect(b.DB)
    bols = {r[0]: r[1] for r in c.execute("SELECT archivo, codigo FROM boletines WHERE codigo IS NOT NULL")}
    cob = {k: unary_union(v) for k, v in ev.coberturas().items() if k in bols.values()}
    area = {k: v.buffer(0.1) for k, v in cob.items()}
    zona = {k: int((v.centroid.x + 180) // 6) + 1 for k, v in cob.items()}
    utm = {z: Transformer.from_crs(f"EPSG:327{z}", "EPSG:4326", always_xy=True) for z in set(zona.values())}
    out: dict[str, dict[str, list]] = {m: defaultdict(list) for m in TEMAS}
    vistos = set()
    n_men = 0
    n_ok = defaultdict(int)
    for archivo, pag, texto, origen in c.execute("SELECT archivo, pagina, texto, origen FROM paginas"):
        cod = bols.get(archivo)
        if cod not in area:
            continue
        capa = texto.partition(b.SEP_OCR)[0]
        ini_ocr = len(capa) if origen == "texto+ocr" else (0 if origen == "ocr" else None)
        menciones = []
        for m in RE_TOPO.finditer(texto):
            pref, nom = m.group(1).lower(), m.group(2).strip()
            clave = plano(nom)
            if len(clave) < 4 or clave.split()[0] in NO_NOMBRE:
                continue
            if RE_ACCESO.search(plano(texto[max(0, m.start() - 60):m.start()])):
                continue                                    # punto de partida del acceso, no el lugar del depósito
            cands = [x for x in lugares.get(clave, []) if area[cod].contains(Point(x[4], x[3]))]
            quiere = TIPOS.get(pref)
            if quiere:
                del_tipo = [x for x in cands if x[1] in quiere]
                cands = del_tipo or ([] if quiere is AGUA else cands)
            if not cands:
                continue
            la, lo = sum(x[3] for x in cands) / len(cands), sum(x[4] for x in cands) / len(cands)
            if max(math.hypot((x[3] - la) * 111, (x[4] - lo) * 111 * math.cos(math.radians(la))) for x in cands) > 6:
                continue                                    # el mismo nombre en lugares distintos del área: ambiguo
            menciones.append((m.start(), m.end(), f"{pref.capitalize()} {nom}", cands[0][1], cands[0][2], la, lo, "nombre"))
        for m in RE_UTM.finditer(texto):
            e, n = float(re.sub(r"\s", "", m.group(1))), float(re.sub(r"\s", "", m.group(2)))
            lo, la = utm[zona[cod]].transform(e, n)
            if area[cod].contains(Point(lo, la)):
                menciones.append((m.start(), m.end(), f"E {int(e):,} · N {int(n):,} (UTM {zona[cod]} S)".replace(",", " "),
                                  "coordenada", "texto", la, lo, "utm"))
        n_men += len(menciones)
        for a, z, nombre, tipo, fuente, la, lo, como in menciones:
            cel = celda(la, lo)
            if not cel:
                continue
            cita = parrafo(texto, a, z)
            pc = plano(cita)
            # fuera las tablas de ocurrencias metálicas (Au, Cu, Ag…, «filoniano»)
            if RE_METAL.search(cita):
                continue
            es_cantera = bool(RE_SITIO.search(pc)) and not es_tabla(pc)
            for materia, tema in TEMAS.items():
                # interesa: el párrafo describe la roca de la materia prima con lectura apta o media, o una
                # cantera/ocurrencia/muestra de ESA materia prima
                r = lectura(materia, cita)
                buena = bool(r["roca"]) and r["nivel"] in ("alta", "media")
                sitio = (RE_CANTERA.search(pc) if materia == SILICE else es_cantera) and tema.search(pc)
                if not buena and not sitio:
                    continue
                k = (materia, cel, plano(nombre), cod, pag)
                if k in vistos:
                    continue
                vistos.add(k)
                n_ok[materia] += 1
                q = quimica(materia, pc)
                out[materia][cel].append({
                    "nombre": nombre, "tipo": tipo, "fuente": fuente, "como": como, "lat": round(la, 5), "lon": round(lo, 5),
                    "codigo": cod, "archivo": archivo, "pagina": pag, "ocr": ini_ocr is not None and a >= ini_ocr,
                    "cita": cita, "unidades": unidades_en(pc), "roca": r["roca"],
                    "nivel": r["nivel"] if r["roca"] else None, "puntaje": r["puntaje"] if r["roca"] else None,
                    "a_favor": (r.get("a_favor") or [])[:4], "en_contra": (r.get("en_contra") or [])[:3],
                    "quimica": q[:2], "interes": interes(materia, r, q, es_cantera), "cantera": es_cantera})
    orden = {"alta": 0, "media": 1, "baja": 2, "no": 3}
    for materia in out:
        for cel in out[materia]:
            out[materia][cel].sort(key=lambda x: (orden.get(x["nivel"], 4), -(x["puntaje"] or 0)))
    # «celdas» = la sílice (compatibilidad con lo anterior); «materias» = todas
    SALIDA.write_text(json.dumps({"actualizado": time.strftime("%Y-%m-%d %H:%M"), "celdas": out[SILICE],
                                  "materias": out}, ensure_ascii=False), encoding="utf-8")
    for materia in out:
        print(f"{materia}: {n_ok[materia]} lugares en {len(out[materia])} cuadrículas")
    print(f"{n_men} menciones ubicadas, {time.time() - t0:.0f} s, {SALIDA.name}")


if __name__ == "__main__":
    main()
