"""EVIDENCIA DE LOS BOLETINES para el ranking bibliográfico (29/11/2026, pedido del usuario: que lo leído de los
boletines —texto y OCR— alimente el ranking y el informe).

Para cada cuadrícula de datos/censo_descripcion.json y cada unidad de su carta, busca en la biblioteca
(datos/biblioteca.sqlite) SOLO en los boletines cuyo polígono (SERV_BOLETINES, scripts/supermaduras/boletines_geom.json)
cubre la cuadrícula, las páginas que nombran la unidad («Formación Chimú», «Fm. Chimú», «Grupo Yura»…; un nombre
común como «Inca» o «Santa» exige el prefijo), y de ellas:
  · la mejor CITA para vidrio = el párrafo alrededor de la mención calificado con vidrio_desc.aptitud (misma regla que
    la descripción de la carta), con boletín, página y si salió de OCR;
  · QUÍMICA citada en esas páginas: SiO2 (50–100 %) y Fe2O3 (< 20 %) escritos junto a la fórmula;
  · n.º de páginas que la nombran.
Salida: datos/evidencia_biblioteca.json  {actualizado, celdas: {código: {unidad: {...}}}}.
Uso (desde backend/):  python scripts/evidencia_biblioteca.py   (~1–3 min)"""
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
import biblioteca as b  # noqa: E402
import ranking  # noqa: E402
import vidrio_desc  # noqa: E402
from shapely.geometry import Point, shape  # noqa: E402

SALIDA = AQUI / "datos" / "evidencia_biblioteca.json"
GEOM = AQUI / "scripts" / "supermaduras" / "boletines_geom.json"
PREFIJO = r"(?:formaci[oó]n(?:es)?|fms?\.|grupo|gpo\.|miembro|mbro\.|complejo|serie|unidad)"
GENERICOS = {"sedimentario", "volcanico", "inferior", "superior", "medio", "basal", "eolico", "eolicos", "aluvial",
             "aluviales", "fluvial", "coluvial", "marino", "lacustre", "glaciar", "fluvioglaciar", "indiviso"}
VENTANA = 700


def plano(s: str) -> str:
    return b.sin_tildes(s).lower()


def nombre_clave(unidad: str) -> str | None:
    """«Grupo Goyllarisquizga - Formación Chimú» → «chimu»; «Grupo Mitu - Miembro Sedimentario» → «mitu»;
    «Depósito eólico» → None (no es un nombre propio)."""
    partes = [p.strip() for p in unidad.split(" - ")]
    for p in reversed(partes):
        q = re.sub(r"^(formaci[oó]n|grupo|miembro|complejo|serie|fm\.?|gpo\.?)\s+(de\s+(la\s+|los\s+)?)?", "", p, flags=re.I).strip()
        if re.match(r"^dep[oó]sitos?\b", q, flags=re.I) or not q:
            continue
        q = re.sub(r"\s+(inferior|superior|medio)$", "", q, flags=re.I)
        if plano(q) in GENERICOS:
            continue
        return plano(q)
    return None


def coberturas() -> dict[str, list]:
    """código de boletín → polígonos que cubre (capas 1, 2 y 4 de SERV_BOLETINES)."""
    capas = json.loads(GEOM.read_text(encoding="utf-8"))
    out: dict[str, list] = {}
    for lid, feats in capas.items():
        tipo = b._CAPAS_CAT.get(int(lid))
        if not tipo:
            continue
        for f in feats:
            cod = b._codigo_cat(f.get("attributes") or {}, tipo[1], tipo[2], tipo[3])
            g = f.get("geometry") or {}
            if cod and g.get("rings"):
                try:
                    out.setdefault(cod, []).append(shape({"type": "Polygon", "coordinates": g["rings"]}).buffer(0))
                except Exception:  # noqa: BLE001
                    pass
    return out


_RE_SIO2 = re.compile(r"sio2\s*[:=(%)]*\s*(\d{2}[.,]\d{1,3})")
_RE_FE = re.compile(r"fe2o3\s*[:=(%)]*\s*(\d{1,2}[.,]\d{1,3})")


def quimica(texto_plano: str) -> list[dict]:
    out = []
    for m in _RE_SIO2.finditer(texto_plano):
        v = float(m.group(1).replace(",", "."))
        if 50 <= v <= 100:
            fe = _RE_FE.search(texto_plano, m.end(), m.end() + 160)
            fv = float(fe.group(1).replace(",", ".")) if fe else None
            out.append({"SiO2": v, "Fe2O3": fv if fv is not None and fv < 20 else None})
    return out


_RE_RELACION = re.compile(r"(se\s+correla|correla-?\s*ciona|correlacion|infrayace|sobreyace|yace\s+(?:en|con|sobre)|subyace|suprayace|"
                          r"en\s+contacto\s+con|equivalentes?\s+a)")
_RE_OTRA = re.compile(PREFIJO + r"\s+(?:de\s+)?([a-z][a-z]+)")


def _ventana(tp: str, m: re.Match, clave: str) -> tuple[int, int]:
    """Párrafo de la unidad: desde el inicio de la oración de la mención hasta donde se nombra OTRA unidad
    (así la descripción de la Fm. Carhuaz no se le asigna a la Fm. Santa que se nombra al lado)."""
    antes = tp.rfind(". ", max(0, m.start() - 250), m.start())
    ini = antes + 2 if antes >= 0 else max(0, m.start() - 250)
    primera = clave.split()[0]
    if any(o.group(1) != primera for o in _RE_OTRA.finditer(tp, ini, m.start())):
        ini = m.start()          # la oración empieza hablando de otra unidad: se cita desde la mención
    fin = min(len(tp), m.start() + VENTANA)
    for o in _RE_OTRA.finditer(tp, m.end(), fin):
        if o.group(1) != primera and o.start() - m.end() > 30:
            fin = o.start()
            break
    # frases de relación estratigráfica hablan de OTRA unidad («se correlaciona con las cuarcitas de…»)
    r = _RE_RELACION.search(tp, m.end() + 5, fin)
    if r:
        fin = r.start()
    return ini, fin


def evidencia(c: sqlite3.Connection, clave: str, boletines: list[str]) -> dict | None:
    if not boletines:
        return None
    patron_pref = re.compile(PREFIJO + r"\s+(?:de\s+)?" + re.escape(clave) + r"\b")
    patron = re.compile(r"\b" + re.escape(clave) + r"\b")
    exige_prefijo = len(clave) < 6 or " " not in clave and clave in vidrio_desc.plano(
        "inca santa chonta muni ene puente labra oriente ambo tarma salinas sandia murco chambira mainique oyon")
    marcas = ",".join("?" * len(boletines))
    filas = c.execute(f"SELECT p.archivo, p.pagina, p.texto, p.origen, b.codigo FROM (SELECT archivo, pagina, texto, origen "
                      f"FROM paginas WHERE paginas MATCH ?) p JOIN boletines b ON b.archivo = p.archivo "
                      f"WHERE b.codigo IN ({marcas})",
                      (f'"{clave}"', *boletines)).fetchall()
    paginas, mejor, quim, niveles = [], None, [], {"alta": 0, "media": 0, "baja": 0, "no": 0}
    for archivo, pag, texto, origen, cod in filas:
        tp = plano(texto)
        if exige_prefijo and not patron_pref.search(tp):
            continue
        capa, _, ocr_txt = texto.partition(b.SEP_OCR)
        ini_ocr = len(capa) if origen == "texto+ocr" else (0 if origen == "ocr" else None)
        paginas.append({"codigo": cod, "pagina": pag})
        for m in patron.finditer(tp):
            ini, fin = _ventana(tp, m, clave)
            ventana = texto[ini:fin]
            r = vidrio_desc.aptitud(ventana)
            de_ocr = ini_ocr is not None and m.start() >= ini_ocr
            clave_r = (vidrio_desc.ORDEN_NIVEL[r["nivel"]], -r["puntaje"])
            if r["roca"]:
                niveles[r["nivel"]] += 1
            if r["roca"] and (mejor is None or clave_r < mejor[0]):
                cita = re.sub(r"\s+", " ", ventana).strip().lstrip(".,;: ")
                mejor = (clave_r, {"texto": cita[:520], "codigo": cod, "archivo": archivo, "pagina": pag, "ocr": de_ocr, "nivel": r["nivel"],
                                   "puntaje": r["puntaje"], "a_favor": r["a_favor"], "en_contra": r["en_contra"]})
            # química solo CERCA de la mención (±1 500 caracteres): una tabla de la página puede ser de otra unidad
            for q in quimica(tp[max(0, m.start() - 1500): m.end() + 1500]):
                quim.append({**q, "codigo": cod, "archivo": archivo, "pagina": pag, "ocr": origen != "texto"})
    if not paginas:
        return None
    vistos, qu = set(), []
    for q in sorted(quim, key=lambda q: -q["SiO2"]):
        k = (q["SiO2"], q["codigo"], q["pagina"])
        if k not in vistos:
            vistos.add(k)
            qu.append(q)
    return {"n_paginas": len(paginas), "paginas": paginas[:12], "cita": mejor[1] if mejor else None, "quimica": qu[:6],
            "niveles": niveles}


def main() -> None:
    t0 = time.time()
    c = sqlite3.connect(b.DB)
    locales = {r[0] for r in c.execute("SELECT codigo FROM boletines WHERE codigo IS NOT NULL")}
    cob = {k: v for k, v in coberturas().items() if k in locales}
    print(f"{len(locales)} boletines en la biblioteca, {len(cob)} con polígono de cobertura")
    celdas = json.loads((AQUI / "datos" / "censo_descripcion.json").read_text(encoding="utf-8"))["celdas"]
    cache: dict = {}
    out: dict = {}
    for cod, v in celdas.items():
        lat, lon = ranking._centro(cod)
        pt = Point(lon, lat)
        bols = sorted(k for k, polys in cob.items() if any(p.contains(pt) for p in polys))
        if not bols:
            continue
        unidades = {x["unidad"] for x in v.get("descripciones", [])} | ({v["mejor"]["unidad"]} if v.get("mejor") else set())
        res = {}
        for u in unidades:
            k = nombre_clave(u)
            if not k:
                continue
            ck = (k, tuple(bols))
            if ck not in cache:
                cache[ck] = evidencia(c, k, bols)
            if cache[ck]:
                res[u] = {**cache[ck], "boletines": bols}
        if res:
            out[cod] = res
    SALIDA.write_text(json.dumps({"actualizado": time.strftime("%Y-%m-%d %H:%M"), "celdas": out}, ensure_ascii=False),
                      encoding="utf-8")
    n_cita = sum(1 for r in out.values() for e in r.values() if e["cita"])
    n_q = sum(1 for r in out.values() for e in r.values() if e["quimica"])
    print(f"{len(out)} cuadrículas con evidencia · {n_cita} unidades con cita · {n_q} con química · "
          f"{time.time() - t0:.0f} s → {SALIDA.name}")


if __name__ == "__main__":
    main()
