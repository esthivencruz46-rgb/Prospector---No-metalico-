"""EVIDENCIA DE LOS BOLETINES de la biblioteca (29/11/2026): qué dicen los boletines de INGEMMET leídos por la
biblioteca (texto + OCR) sobre una unidad geológica, SOLO en los boletines cuyo polígono (SERV_BOLETINES) cubre la
cuadrícula: páginas que la nombran, mejor cita para vidrio (vidrio_desc.aptitud) y química citada cerca de la mención.

  · scripts/evidencia_biblioteca.py la precalcula para todo el ranking → datos/evidencia_biblioteca.json (va a Render);
  · para_unidad() la entrega al informe PDF y al ranking: primero el JSON y, si no está y la biblioteca existe en este
    equipo (laptop), la calcula en vivo para esa cuadrícula.
Es lectura automática: la cita puede hablar de una unidad vecina; verificar en el PDF."""
from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path

import biblioteca as b
import vidrio_desc
from shapely.geometry import shape

AQUI = Path(__file__).resolve().parent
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
                if cita[:1].islower() and " " in cita:       # empieza a media palabra («nte. Estratigráficamente…»)
                    cita = "… " + cita.split(" ", 1)[1].lstrip(".,;: ")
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



_cache: dict = {"json": None, "mtime": None, "cob": None, "vivo": {}}


def _json() -> dict:
    try:
        m = os.path.getmtime(SALIDA)
    except OSError:
        return {}
    if _cache["mtime"] != m:
        _cache.update(json=json.loads(SALIDA.read_text(encoding="utf-8")).get("celdas", {}), mtime=m)
    return _cache["json"]


def boletines_de(codigo: str) -> list[str]:
    """Boletines de la biblioteca cuyo polígono cubre el centro de la cuadrícula 1:25 000."""
    import ranking
    from shapely.geometry import Point
    if _cache["cob"] is None:
        if not b.DB.exists():
            return []
        c = sqlite3.connect(b.DB)
        locales = {r[0] for r in c.execute("SELECT codigo FROM boletines WHERE codigo IS NOT NULL")}
        _cache["cob"] = {k: v for k, v in coberturas().items() if k in locales}
    lat, lon = ranking._centro(codigo)
    pt = Point(lon, lat)
    return sorted(k for k, polys in _cache["cob"].items() if any(p.contains(pt) for p in polys))


def para_unidad(codigo: str, unidad: str) -> dict | None:
    """Evidencia de los boletines para «unidad» en la cuadrícula «codigo» (o None si ningún boletín la nombra)."""
    clave = nombre_clave(unidad)
    if not clave:
        return None
    celda = _json().get(codigo) or {}
    if unidad in celda:
        return celda[unidad]
    for u, e in celda.items():               # mismo nombre propio con otra forma («Fm. Chimú» / «Grupo … - Formación Chimú»)
        if nombre_clave(u) == clave:
            return e
    if not b.DB.exists():
        return None
    bols = boletines_de(codigo)
    k = (clave, tuple(bols))
    if k not in _cache["vivo"]:
        try:
            with sqlite3.connect(b.DB) as c:
                e = evidencia(c, clave, bols)
            _cache["vivo"][k] = {**e, "boletines": bols} if e else None
        except sqlite3.Error:
            return None
    return _cache["vivo"][k]
