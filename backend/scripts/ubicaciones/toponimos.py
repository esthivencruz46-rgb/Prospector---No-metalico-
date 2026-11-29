"""NOMENCLÁTOR para ubicar los lugares que citan los boletines (29/11/2026) → datos/toponimos.sqlite (no se sube).
  · GEOCATMIN SERV_CARTOGRAFIA_BASE_WGS84: 12 centros poblados (ARNOMBRE, INEI), 18 lagunas, 19 nevados.
  · OpenStreetMap (Overpass): cerros/picos, lomas, quebradas y ríos con nombre, canteras y minas, parajes.
Uso (desde backend/):  python scripts/ubicaciones/toponimos.py      (reanudable por fuente)"""
import json
import sqlite3
import sys
import time
import unicodedata
from pathlib import Path

import requests

AQUI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AQUI))
import geocatmin_rmi as g  # noqa: E402

DB = AQUI / "datos" / "toponimos.sqlite"
U = "https://geocatmin.ingemmet.gob.pe/arcgis/rest/services/SERV_CARTOGRAFIA_BASE_WGS84/MapServer/"
OVERPASS = "https://overpass-api.de/api/interpreter"


def plano(s: str) -> str:
    s = "".join(ch for ch in unicodedata.normalize("NFD", s or "") if unicodedata.category(ch) != "Mn")
    return " ".join(s.lower().replace("-", " ").split())


def conectar() -> sqlite3.Connection:
    c = sqlite3.connect(DB)
    c.execute("CREATE TABLE IF NOT EXISTS lugares (nombre TEXT, clave TEXT, tipo TEXT, fuente TEXT, lat REAL, lon REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS i_clave ON lugares(clave)")
    c.execute("CREATE TABLE IF NOT EXISTS hecho (fuente TEXT PRIMARY KEY)")
    return c


def geocatmin(c, capa: int, campo: str, tipo: str) -> None:
    fuente = f"geocatmin{capa}"
    if c.execute("SELECT 1 FROM hecho WHERE fuente=?", (fuente,)).fetchone():
        return
    c.execute("DELETE FROM lugares WHERE fuente=?", (fuente,))
    # el servicio no admite paginación: se piden todos los OBJECTID y luego lotes de 1000 por objectIds
    ids = sorted(requests.get(U + f"{capa}/query", params={"where": "1=1", "returnIdsOnly": "true", "f": "json"},
                              verify=g.bundle_ca(), timeout=120).json()["objectIds"])
    n = 0
    for a in range(0, len(ids), 1000):
        for intento in range(5):
            try:
                r = requests.post(U + f"{capa}/query", data={
                    "objectIds": ",".join(map(str, ids[a:a + 1000])), "outFields": f"OBJECTID,{campo}", "returnGeometry": "true",
                    "outSR": 4326, "geometryPrecision": 5, "f": "json"}, verify=g.bundle_ca(), timeout=120)
                j = r.json()
                if "error" in j:
                    raise RuntimeError(j["error"])
                break
            except Exception as e:  # noqa: BLE001
                print("reintento", capa, a, e, flush=True)
                time.sleep(5)
        else:
            raise SystemExit("GEOCATMIN no responde")
        filas = []
        for f in j.get("features") or []:
            at, geo = f["attributes"], f.get("geometry") or {}
            nom = (at.get(campo) or "").strip()
            if "x" in geo:
                x, y = geo["x"], geo["y"]
            elif geo.get("rings") or geo.get("paths"):
                pts = (geo.get("rings") or geo.get("paths"))[0]
                x, y = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
            else:
                continue
            if nom:
                filas.append((nom, plano(nom), tipo, fuente, y, x))
        c.executemany("INSERT INTO lugares VALUES (?,?,?,?,?,?)", filas)
        c.commit()
        n += len(filas)
        if a % 20000 == 0:
            print(fuente, a, "/", len(ids), flush=True)
    c.execute("INSERT INTO hecho VALUES (?)", (fuente,))
    c.commit()


OSM = [  # (fuente, filtro Overpass, tipo)
    ("osm_cerros", 'node["natural"~"^(peak|hill|saddle|ridge|volcano)$"]["name"]', "cerro"),
    ("osm_cerros_v", 'way["natural"~"^(ridge|hill)$"]["name"]', "cerro"),
    ("osm_agua", 'way["waterway"~"^(river|stream)$"]["name"]', "quebrada/río"),
    ("osm_canteras", 'nwr["landuse"="quarry"]["name"]', "cantera"),
    ("osm_minas", 'nwr["man_made"="mineshaft"]["name"]', "mina"),
    ("osm_lugares", 'node["place"~"^(locality|isolated_dwelling|hamlet|village|town|city|neighbourhood)$"]["name"]', "lugar"),
    ("osm_pampas", 'nwr["natural"~"^(plateau|valley|sand|bare_rock|scree)$"]["name"]', "paraje"),
]


def osm(c, fuente: str, filtro: str, tipo: str) -> None:
    if c.execute("SELECT 1 FROM hecho WHERE fuente=?", (fuente,)).fetchone():
        return
    q = f'[out:json][timeout:600];area["ISO3166-1"="PE"][admin_level=2]->.pe;({filtro}(area.pe););out center tags;'
    for intento in range(4):
        try:
            r = requests.post(OVERPASS, data={"data": q}, timeout=700, headers={"User-Agent": "prospector-geologia/1.0"})
            r.raise_for_status()
            els = r.json()["elements"]
            break
        except Exception as e:  # noqa: BLE001
            print("reintento", fuente, e)
            time.sleep(30)
    else:
        print("Overpass no respondió:", fuente)
        return
    filas = []
    for el in els:
        nom = (el.get("tags") or {}).get("name", "").strip()
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        if nom and lat is not None:
            filas.append((nom, plano(nom), tipo, fuente, lat, lon))
    c.execute("DELETE FROM lugares WHERE fuente=?", (fuente,))
    c.executemany("INSERT INTO lugares VALUES (?,?,?,?,?,?)", filas)
    c.execute("INSERT INTO hecho VALUES (?)", (fuente,))
    c.commit()
    print(fuente, len(filas), flush=True)


if __name__ == "__main__":
    c = conectar()
    for capa, campo, tipo in ((19, "NOMBRE", "nevado"), (18, "NOMBRE", "laguna"), (12, "ARNOMBRE", "poblado")):
        geocatmin(c, capa, campo, tipo)
    for fuente, filtro, tipo in OSM:
        osm(c, fuente, filtro, tipo)
    print(c.execute("SELECT tipo, count(*) FROM lugares GROUP BY tipo").fetchall())
