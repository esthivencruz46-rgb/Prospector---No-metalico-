"""Distancia de un punto a la carretera más cercana (19/12/2026, pedido del usuario: «una opción de medir la distancia
desde el punto que yo deseo hasta una carretera cercana»).

Dos fuentes, cada una con su punto de la vía más cercano y la distancia EN LÍNEA RECTA (m):
- Red vial oficial del MTC en GEOCATMIN (SERV_CARTOGRAFIA_BASE_WGS84 capas 1 nacional · 2 departamental · 3 vecinal),
  con ruta, superficie y estado.
- OpenStreetMap vía Valhalla `/locate` (la vía para auto más cercana, incluidas trochas y caminos locales que el MTC
  no tiene), con nombre, clase y superficie.
"""
from __future__ import annotations

import math

from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import nearest_points

import geocatmin_rmi as g
import rutas

SERVICIO = "SERV_CARTOGRAFIA_BASE_WGS84"
CAPAS = {1: "Vía nacional", 2: "Vía departamental", 3: "Vía vecinal"}

CLASES_OSM = {
    "motorway": "autopista", "trunk": "carretera troncal", "primary": "carretera principal",
    "secondary": "carretera secundaria", "tertiary": "carretera terciaria", "unclassified": "camino local",
    "residential": "calle / camino de poblado", "service_other": "camino de servicio", "service": "camino de servicio",
}


def _metros(lat0: float, lon0: float):
    """Proyección local (equirectangular) alrededor del punto: suficiente para distancias de algunos km."""
    kx = 111320 * math.cos(math.radians(lat0))
    return (lambda lon, lat: ((lon - lon0) * kx, (lat - lat0) * 110574),
            lambda x, y: (lon0 + x / kx, lat0 + y / 110574))


def _mtc(lat: float, lon: float, km: float) -> list[dict]:
    a_m, a_geo = _metros(lat, lon)
    dlat, dlon = km / 110.574, km / (111.32 * math.cos(math.radians(lat)))
    caja = f"{lon - dlon},{lat - dlat},{lon + dlon},{lat + dlat}"
    pt = Point(0, 0)
    out = []
    for lid, tipo in CAPAS.items():
        try:
            j = g._post(f"{g.BASE}/{SERVICIO}/MapServer/{lid}/query", {
                "geometry": caja, "geometryType": "esriGeometryEnvelope", "inSR": 4326, "spatialRel": "esriSpatialRelIntersects",
                "outFields": "*", "returnGeometry": "true", "outSR": 4326, "f": "json"}, 40)
        except Exception:  # noqa: BLE001
            continue
        mejor = None
        for f in j.get("features") or []:
            caminos = (f.get("geometry") or {}).get("paths") or []
            lineas = [LineString([a_m(x, y) for x, y in c[:]]) for c in caminos if len(c) >= 2]
            if not lineas:
                continue
            geom = lineas[0] if len(lineas) == 1 else MultiLineString(lineas)
            d = geom.distance(pt)
            if mejor is None or d < mejor[0]:
                mejor = (d, nearest_points(pt, geom)[1], f.get("attributes") or {})
        if mejor:
            d, q, a = mejor
            lo, la = a_geo(q.x, q.y)
            ruta = a.get("CCODRUTA_4") or a.get("RUTA") or ""
            sup = a.get("SUPERFICIE") or a.get("SUP_VIA") or ""
            estado = a.get("CESTADOD_3") or ""
            out.append({"fuente": "MTC · GEOCATMIN", "tipo": tipo, "nombre": str(ruta).strip(),
                        "superficie": str(sup).strip().capitalize(), "estado": str(estado).strip(),
                        "m": round(d), "lat": round(la, 6), "lon": round(lo, 6)})
    return out


def _osm(lat: float, lon: float) -> dict | None:
    try:
        rutas._pausa()
        r = rutas._SES.post(f"{rutas.VALHALLA_URL}/locate", json={
            "locations": [{"lat": lat, "lon": lon}], "costing": "auto", "verbose": True}, timeout=30)
        r.raise_for_status()
        edges = (r.json()[0] or {}).get("edges") or []
    except Exception:  # noqa: BLE001
        return None
    a_m, _ = _metros(lat, lon)
    mejor = None
    for e in edges:
        la, lo = e.get("correlated_lat"), e.get("correlated_lon")
        if la is None or lo is None:
            continue
        x, y = a_m(lo, la)
        d = math.hypot(x, y)
        if mejor is None or d < mejor[0]:
            mejor = (d, la, lo, e)
    if not mejor:
        return None
    d, la, lo, e = mejor
    ed = e.get("edge") or {}
    cl = ed.get("classification")
    cl = (cl or {}).get("classification") if isinstance(cl, dict) else cl
    uso = ed.get("use") or ""
    tipo = "trocha / camino rural" if uso == "track" else CLASES_OSM.get(str(cl or ""), str(cl or uso or "vía"))
    sup = ed.get("surface") or ""
    sin_asfalto = ed.get("unpaved") or uso == "track"
    nombres = ((e.get("edge_info") or {}).get("names") or [])
    return {"fuente": "OpenStreetMap", "tipo": tipo, "nombre": ", ".join(nombres[:2]),
            "superficie": "sin asfaltar" if sin_asfalto else ("asfaltada" if sup in ("paved_smooth", "paved", "paved_rough") else str(sup)),
            "estado": "", "m": round(d), "lat": round(la, 6), "lon": round(lo, 6)}


def cercana_a_zona(zona, km: float = 10.0) -> dict | None:
    """VÍA MÁS CERCANA A UNA ZONA (24/12/2026, pedido del usuario para el ranking de la caliza: «tomar la zona de
    geología más cercana a carretera»). «zona» = geometría shapely en lon/lat. Busca la red vial del MTC (capas 1–3)
    en el recuadro de la zona + «km» (si no hay ninguna, + 25 km) y devuelve el par de puntos más cercanos zona ↔ vía
    y la distancia EN LÍNEA RECTA (m); luego mira OpenStreetMap (trochas y caminos que el MTC no tiene) desde ese punto
    de la zona y se queda con la vía más cercana de las dos."""
    from shapely.ops import transform
    c = zona.representative_point()
    a_m, a_geo = _metros(c.y, c.x)
    zona_m = transform(lambda x, y, z=None: a_m(x, y), zona)
    o, s, e, n = zona.bounds
    mejor = None
    for margen in (km, 25.0):
        dlat, dlon = margen / 110.574, margen / (111.32 * math.cos(math.radians(c.y)))
        caja = f"{o - dlon},{s - dlat},{e + dlon},{n + dlat}"
        for lid, tipo in CAPAS.items():
            try:
                j = g._post(f"{g.BASE}/{SERVICIO}/MapServer/{lid}/query", {
                    "geometry": caja, "geometryType": "esriGeometryEnvelope", "inSR": 4326, "spatialRel": "esriSpatialRelIntersects",
                    "outFields": "*", "returnGeometry": "true", "outSR": 4326, "f": "json"}, 60)
            except Exception:  # noqa: BLE001
                continue
            for f in j.get("features") or []:
                lineas = [LineString([a_m(x, y) for x, y in cam]) for cam in ((f.get("geometry") or {}).get("paths") or []) if len(cam) >= 2]
                if not lineas:
                    continue
                geom = lineas[0] if len(lineas) == 1 else MultiLineString(lineas)
                d = zona_m.distance(geom)
                if mejor is None or d < mejor[0]:
                    pz, pv = nearest_points(zona_m, geom)
                    a = f.get("attributes") or {}
                    mejor = (d, pz, pv, tipo, str(a.get("CCODRUTA_4") or a.get("RUTA") or "").strip(),
                             str(a.get("SUPERFICIE") or a.get("SUP_VIA") or "").strip().capitalize())
        if mejor:
            break
    if not mejor:
        return None
    d, pz, pv, tipo, nombre, sup = mejor
    zlo, zla = a_geo(pz.x, pz.y)
    vlo, vla = a_geo(pv.x, pv.y)
    out = {"m": round(d), "punto_zona": {"lat": round(zla, 6), "lon": round(zlo, 6)},
           "punto_via": {"lat": round(vla, 6), "lon": round(vlo, 6)},
           "via": {"fuente": "MTC · GEOCATMIN", "tipo": tipo, "nombre": nombre, "superficie": sup}}
    if d > 30:                                   # ¿una trocha o camino de OpenStreetMap más cerca de ese punto?
        osm = _osm(zla, zlo)
        if osm and osm["m"] < d:
            out.update(m=osm["m"], punto_via={"lat": osm["lat"], "lon": osm["lon"]},
                       via={k: osm[k] for k in ("fuente", "tipo", "nombre", "superficie")})
    return out


def cercana(lat: float, lon: float, km: float = 5.0) -> dict:
    if not (-19 < lat < 1 and -82 < lon < -68):
        raise ValueError("El punto está fuera del Perú.")
    km = max(0.5, min(float(km), 15.0))
    vias = _mtc(lat, lon, km)
    o = _osm(lat, lon)
    if o:
        vias.append(o)
    vias.sort(key=lambda v: v["m"])
    return {"lat": lat, "lon": lon, "km_busqueda": km, "vias": vias,
            "nota": "Distancias en línea recta desde el punto hasta el tramo más cercano de cada vía (no por camino)."}
