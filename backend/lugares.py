"""BUSCADOR DE LUGARES (13/12/2026, pedido del usuario: «en el buscador poder poner ciudad, caserío, etc.»).

Busca por nombre ciudades, pueblos, caseríos y anexos (centros poblados del INEI), capitales, lagunas y nevados, y —en la
laptop— cerros, quebradas, pampas y canteras de OpenStreetMap:

- Con `datos/toponimos.sqlite` (laptop; ver scripts/ubicaciones/toponimos.py): todo desde el archivo, sin internet.
- Sin él (Render): en vivo de GEOCATMIN SERV_CARTOGRAFIA_BASE_WGS84 (capas 10/11 capitales, 12 centros poblados,
  18 lagunas, 19 nevados).

Cada resultado trae el departamento/provincia (límites de geoBoundaries, como las láminas) para distinguir homónimos y
la distancia en línea recta a la planta.
"""
from __future__ import annotations

import math
import os
import re
import sqlite3
import unicodedata
from concurrent.futures import ThreadPoolExecutor

import geocatmin_rmi as g

TOPONIMOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "toponimos.sqlite")
CARTO = "SERV_CARTOGRAFIA_BASE_WGS84/MapServer"
# capa → (campo del nombre, tipo, prioridad: menor = primero)
CAPAS = {10: ("NOMPOB", "capital de departamento", 0), 11: ("NOMPOB", "capital de provincia", 1),
         12: ("ARNOMBRE", "centro poblado", 2), 18: ("NOMBRE", "laguna", 4), 19: ("NOMBRE", "nevado", 4)}
ORDEN_TIPO = {"capital de departamento": 0, "capital de provincia": 1, "poblado": 2, "centro poblado": 2, "lugar": 3,
              "cerro": 3, "quebrada/río": 4, "paraje": 4, "laguna": 4, "nevado": 4, "cantera": 5, "mina": 5}
NOMBRE_TIPO = {"poblado": "centro poblado", "lugar": "lugar", "paraje": "pampa / paraje"}


def clave(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ñ ]", " ", s)).strip()


def _km(lat1, lon1, lat2, lon2) -> float:
    r = math.radians
    a = math.sin(r(lat2 - lat1) / 2) ** 2 + math.cos(r(lat1)) * math.cos(r(lat2)) * math.sin(r(lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def _local(q: str) -> list[dict]:
    palabras = clave(q).split()
    if not palabras:
        return []
    con = sqlite3.connect(f"file:{TOPONIMOS}?mode=ro", uri=True)
    try:
        where = " AND ".join("clave LIKE ?" for _ in palabras)
        filas = con.execute(f"SELECT nombre, clave, tipo, lat, lon FROM lugares WHERE {where} LIMIT 400",
                            [f"%{w}%" for w in palabras]).fetchall()
    finally:
        con.close()
    return [{"nombre": n, "clave": k, "tipo": NOMBRE_TIPO.get(t, t), "lat": la, "lon": lo} for n, k, t, la, lo in filas]


def _vivo(q: str) -> list[dict]:
    from materiales import sql_texto

    def una(lid):
        campo, tipo, _ = CAPAS[lid]
        where = sql_texto(q, [campo])
        if not where:
            return []
        try:
            r = g._SES.get(f"{g.BASE}/{CARTO}/{lid}/query", params={
                "where": where, "outFields": campo, "returnGeometry": "true", "outSR": 4326, "f": "json"}, timeout=30)
            fs = g._json_de_respuesta(r).get("features") or []
        except Exception:  # noqa: BLE001
            return []
        out = []
        for f in fs[:300]:
            geo = f.get("geometry") or {}
            if "x" in geo:
                lat, lon = geo["y"], geo["x"]
            elif geo.get("rings"):
                xs = [p[0] for p in geo["rings"][0]]
                ys = [p[1] for p in geo["rings"][0]]
                lat, lon = sum(ys) / len(ys), sum(xs) / len(xs)
            else:
                continue
            nom = str(f["attributes"].get(campo) or "").strip()
            if nom:
                out.append({"nombre": nom, "clave": clave(nom), "tipo": tipo, "lat": lat, "lon": lon})
        return out

    with ThreadPoolExecutor(len(CAPAS)) as ex:
        return [x for xs in ex.map(una, CAPAS) for x in xs]


def buscar(q: str, lat0: float | None = None, lon0: float | None = None, limite: int = 15) -> list[dict]:
    q = (q or "").strip()
    if len(clave(q)) < 3:
        return []
    filas = _local(q) if os.path.exists(TOPONIMOS) else _vivo(q)
    k = clave(q)
    vistos: dict[tuple, dict] = {}
    for f in filas:
        # el mismo lugar repetido por varias fuentes (INEI y OSM a < 2 km): se queda uno
        llave = (f["clave"], round(f["lat"] / 0.02), round(f["lon"] / 0.02))
        previo = vistos.get(llave)
        if previo is None or ORDEN_TIPO.get(f["tipo"], 6) < ORDEN_TIPO.get(previo["tipo"], 6):
            vistos[llave] = f

    def rango(f):
        exacto = 0 if f["clave"] == k else 1 if f["clave"].startswith(k) else 2
        dist = _km(lat0, lon0, f["lat"], f["lon"]) if lat0 is not None and lon0 is not None else 0
        return (exacto, ORDEN_TIPO.get(f["tipo"], 6), dist)

    elegidos = sorted(vistos.values(), key=rango)[:limite]
    import laminas
    for f in elegidos:
        try:
            lg = laminas.lugar(f["lat"], f["lon"])
            f["departamento"], f["provincia"] = lg["departamento"], lg["provincia"]
        except Exception:  # noqa: BLE001
            f["departamento"] = f["provincia"] = "—"
        if lat0 is not None and lon0 is not None:
            f["km_planta"] = round(_km(lat0, lon0, f["lat"], f["lon"]), 1)
        f.pop("clave", None)
    return elegidos
