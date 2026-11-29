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
    t = re.sub(r"\s+", " ", texto[i:f]).strip()
    if t[:1].islower() and " " in t:
        t = "… " + t.split(" ", 1)[1]
    return t[:560]


def unidades_en(tp: str) -> list[str]:
    out: list[str] = []
    for m in re.finditer(ev.PREFIJO + r"\s+(?:de\s+)?([a-z][a-z]+)", tp):
        u = m.group(1)
        if u not in ev.GENERICOS and u not in out and len(u) > 3:
            out.append(u)
    return out[:4]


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
    out: dict[str, list] = defaultdict(list)
    vistos = set()
    n_men = n_ok = 0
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
            r = vidrio_desc.aptitud(cita)
            # interesa: el párrafo describe roca silícea apta o media para vidrio, o una cantera/ocurrencia/muestra de
            # materia silícea; fuera las tablas de ocurrencias metálicas (Au, Cu, Ag…, «filoniano»)
            if RE_METAL.search(cita):
                continue
            buena = bool(r["roca"]) and r["nivel"] in ("alta", "media")
            if not buena and not (RE_CANTERA.search(pc) and RE_TEMA.search(pc)):
                continue
            k = (cel, plano(nombre), cod, pag)
            if k in vistos:
                continue
            vistos.add(k)
            n_ok += 1
            out[cel].append({"nombre": nombre, "tipo": tipo, "fuente": fuente, "como": como, "lat": round(la, 5), "lon": round(lo, 5),
                             "codigo": cod, "archivo": archivo, "pagina": pag, "ocr": ini_ocr is not None and a >= ini_ocr,
                             "cita": cita, "unidades": unidades_en(pc), "roca": r["roca"],
                             "nivel": r["nivel"] if r["roca"] else None, "puntaje": r["puntaje"] if r["roca"] else None,
                             "cantera": bool(re.search(r"cantera|ocurrencia|explota|muestra", pc))})
    for cel in out:
        out[cel].sort(key=lambda x: (vidrio_desc.ORDEN_NIVEL[x["nivel"]] if x["nivel"] else 4, -(x["puntaje"] or 0)))
    SALIDA.write_text(json.dumps({"actualizado": time.strftime("%Y-%m-%d %H:%M"), "celdas": out}, ensure_ascii=False), encoding="utf-8")
    print(f"{n_men} menciones ubicadas · {n_ok} con roca silícea/cantera/química · {len(out)} cuadrículas · "
          f"{time.time() - t0:.0f} s → {SALIDA.name}")


if __name__ == "__main__":
    main()
