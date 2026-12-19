"""Ruta de la fábrica a un punto, POR TRAMOS según el tipo de vía (sobre OpenStreetMap):

- «pista»:  vía asfaltada (Panamericana, nacionales, departamentales, calles pavimentadas);
- «trocha»: vía para carro SIN asfaltar (afirmado, ripio, tierra, trochas carrozables);
- «a_pie»:  desde donde se acaba la vía para carro hasta el punto: por senderos si los hay, o en
            línea recta (sin camino).

Motor: Valhalla (servidor público de FOSSGIS, uso ligero, sin clave), que da la superficie de
cada tramo (`trace_attributes`: unpaved, surface, use). Ruta en auto = la más rápida → prioriza la
Panamericana y las vías nacionales. Respaldo: OSRM (sin detalle de superficie: todo «pista»).
Para uso intensivo, montar Valhalla propio con el mapa del Perú y apuntar `VALHALLA_URL` a él.
No se calcula tiempo (no es fiable para camiones cargados): solo km por tramo.

ACCESO PARA CAMIÓN (10/12/2026, pedido del usuario: «¿hay camino para que pase un camión si se saca material?»):
cada tramo de la ruta en auto se califica por su clase, uso y superficie de OpenStreetMap (`nivel_camion`):
«si» (asfaltada, o afirmado de la red nacional/departamental/vecinal principal) · «cuidado» (trocha carrozable
local: verificar ancho, curvas y pendiente en campo) · «no» (huella, sendero, vía intransitable). Se da el punto
hasta donde llega el camión sin pasar por un tramo «no» y lo que falta en línea recta. Como control se pide la
ruta con el perfil «truck» de Valhalla (12 m, 30 t, 4,1 m de alto): si da otro recorrido, hay una restricción
registrada (puente, peso, altura). En el Perú OSM casi no registra esas restricciones: es referencial.
"""

from __future__ import annotations

import os
import threading
import time
from math import asin, cos, radians, sin, sqrt

import requests

VALHALLA_URL = os.environ.get("VALHALLA_URL", "https://valhalla1.openstreetmap.de").rstrip("/")
OSRM_URL = os.environ.get("OSRM_URL", "https://router.project-osrm.org").rstrip("/")
_SES = requests.Session()
_SES.headers.update({"User-Agent": "ProspectorRMI/1.0 (rutas a planta; uso ligero)"})
_cache: dict[tuple, tuple[float, dict]] = {}
_candado = threading.Lock()
_ultima = [0.0]

TIPOS = {"pista": "Pista asfaltada", "trocha": "Trocha / afirmado (carro, sin asfaltar)",
         "a_pie": "A pie (sin vía para carro)"}
_SIN_ASFALTO = ("compacted", "dirt", "gravel", "path", "impassable", "unpaved")
NIVELES_CAMION = {"si": "Apta para camión", "cuidado": "Trocha carrozable: camión con precaución (verificar en campo)",
                  "no": "No apta para camión (huella, sendero o vía intransitable)"}
_RED_PRINCIPAL = ("motorway", "trunk", "primary", "secondary", "tertiary")
_USO_NO = ("path", "footway", "steps", "cycleway", "bridleway", "pedestrian", "mountain_bike", "sidewalk",
           "pedestrian_crossing", "elevator", "escalator", "ferry", "rail-ferry")
CAMION = {"height": 4.1, "width": 2.6, "length": 12.0, "weight": 30.0, "axle_load": 9.0}


# ------------------------------------------------------------------ utilidades
def km_linea_recta(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * r * asin(sqrt(a))


def decodificar_polyline(s: str, precision: int = 6) -> list[list[float]]:
    """Polyline codificada de Valhalla (precisión 6) → [[lon, lat], …]."""
    coords, i, lat, lon, f = [], 0, 0, 0, 10 ** precision
    while i < len(s):
        for eje in (0, 1):
            res, sh = 0, 0
            while True:
                b = ord(s[i]) - 63
                i += 1
                res |= (b & 0x1F) << sh
                sh += 5
                if b < 0x20:
                    break
            d = ~(res >> 1) if res & 1 else res >> 1
            if eje == 0:
                lat += d
            else:
                lon += d
        coords.append([lon / f, lat / f])
    return coords


def _largo_km(coords: list[list[float]]) -> float:
    return sum(km_linea_recta(a[1], a[0], b[1], b[0]) for a, b in zip(coords, coords[1:]))


def _pausa():
    """Los servidores públicos piden ~1 petición por segundo."""
    with _candado:
        espera = 1.0 - (time.time() - _ultima[0])
        if espera > 0:
            time.sleep(espera)
        _ultima[0] = time.time()


def tipo_de_tramo(e: dict) -> str:
    """Clasifica un tramo de Valhalla en «pista» o «trocha»."""
    sup = str(e.get("surface") or "").lower()
    if e.get("unpaved") or e.get("use") == "track" or any(s in sup for s in _SIN_ASFALTO):
        return "trocha"
    return "pista"


def _n(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def nivel_camion(e: dict) -> str:
    """¿Pasa un camión por este tramo? «si» · «cuidado» · «no» (clase, uso y superficie de OpenStreetMap)."""
    sup = str(e.get("surface") or "").lower()
    uso = str(e.get("use") or "road").lower()
    clase = str(e.get("road_class") or "").lower()
    if uso in _USO_NO or sup in ("path", "impassable"):
        return "no"
    if uso == "track":
        return "cuidado" if sup in ("gravel", "compacted") else "no"
    if sup.startswith("paved") or (not e.get("unpaved") and not sup):
        return "si"
    if clase in _RED_PRINCIPAL and sup in ("gravel", "compacted", ""):
        return "si"                     # afirmado de la red vial (p. ej. LI-106)
    return "cuidado"                    # afirmado/tierra local, o tierra en la red principal


def utm_de(lat: float, lon: float) -> dict:
    """Coordenadas UTM WGS84 (zona sur en el Perú)."""
    from pyproj import Transformer
    zona = int((lon + 180) // 6) + 1
    epsg = (32700 if lat < 0 else 32600) + zona
    e, n = Transformer.from_crs(4326, epsg, always_xy=True).transform(lon, lat)
    return {"zona": f"{zona}{'S' if lat < 0 else 'N'}", "este": round(e), "norte": round(n),
            "texto": f"{round(e)} E · {round(n)} N · zona {zona}{'S' if lat < 0 else 'N'} (WGS84)"}


def punto(lat: float, lon: float, lat0: float | None = None, lon0: float | None = None) -> dict:
    """Punto con coordenadas en grados y UTM, y enlaces de Google Maps (ver el punto · cómo llegar desde lat0, lon0)."""
    q = f"{lat:.6f},{lon:.6f}"
    p = {"lat": round(lat, 6), "lon": round(lon, 6), "utm": utm_de(lat, lon),
         "maps": f"https://www.google.com/maps/search/?api=1&query={q}"}
    if lat0 is not None and lon0 is not None:
        p["como_llegar"] = (f"https://www.google.com/maps/dir/?api=1&origin={lat0:.6f},{lon0:.6f}"
                            f"&destination={q}&travelmode=driving")
    return p


def _resumen_camion(tramos: list[dict], lat1, lon1, lat2, lon2) -> dict:
    """Veredicto para camión, km por nivel, tramos dudosos y punto hasta donde llega el camión."""
    carro = [t for t in tramos if t["tipo"] != "a_pie"]
    km = {k: round(sum(t["km"] for t in carro if t.get("camion") == k), 2) for k in NIVELES_CAMION}
    llega = [lon1, lat1]
    for t in carro:
        if t.get("camion") == "no":
            break
        llega = t["coords"][-1]
    # tramos dudosos (cuidado/no) unidos si son seguidos, con el km desde la planta donde empiezan
    dudosos, recorrido = [], 0.0
    for t in carro:
        niv = t.get("camion")
        if niv in ("cuidado", "no"):
            if dudosos and dudosos[-1]["nivel"] == niv and abs(dudosos[-1]["_fin"] - recorrido) < 0.01:
                d = dudosos[-1]
                d["km"] += t["km"]
                d["vias"] += [v for v in t["vias"] if v not in d["vias"]]
                if t.get("superficie") and t["superficie"] not in d["superficies"]:
                    d["superficies"].append(t["superficie"])
            else:
                d = {"nivel": niv, "km": t["km"], "vias": list(t["vias"]), "desde_km": round(recorrido, 1),
                     "superficies": [t["superficie"]] if t.get("superficie") else [],
                     "inicio": [round(t["coords"][0][0], 6), round(t["coords"][0][1], 6)]}
                dudosos.append(d)
            d["_fin"] = recorrido + t["km"]
        recorrido += t["km"]
    for d in dudosos:
        d.pop("_fin", None)
        d["km"] = round(d["km"], 2)
        d["vias"] = d["vias"][:3]
    falta = km_linea_recta(llega[1], llega[0], lat2, lon2)
    if km["no"] >= 0.05:
        veredicto = "no"
        texto = (f"El camión llega hasta {_n(falta)} km del punto; en el camino hay {_n(km['no'])} km de huella o "
                 "sendero que habría que ensanchar o abrir.")
    elif falta >= 0.5:
        veredicto = "no"
        texto = f"Las vías llegan a {_n(falta)} km del punto (en línea recta): habría que abrir un acceso de esa longitud."
    elif km["cuidado"] >= 0.05:
        veredicto = "cuidado"
        texto = (f"Hay vía hasta el punto, pero {_n(km['cuidado'])} km son trocha carrozable local: "
                 "verificar ancho, curvas y pendiente para camión en campo.")
    else:
        veredicto = "si"
        texto = "Vía apta para camión hasta el punto (asfaltada o afirmado de la red vial)."
    if veredicto == "no" and km["cuidado"] >= 0.05:
        texto += f" Antes hay {_n(km['cuidado'])} km de trocha carrozable local (verificar ancho y pendiente)."
    dudosos.sort(key=lambda d: (d["nivel"] != "no", -d["km"]))
    return {"veredicto": veredicto, "nombre": {"si": "Sí pasa", "cuidado": "Con precaución", "no": "No llega"}[veredicto],
            "texto": texto, "km": km, "niveles": NIVELES_CAMION,
            "tramos_dudosos": dudosos[:6], "llega": punto(llega[1], llega[0], lat1, lon1),
            "km_falta_recta": round(falta, 2)}


def _agrupar(tramos: list[dict]) -> list[dict]:
    """Une tramos consecutivos del mismo tipo en bloques (km, vías, geometría)."""
    bloques: list[dict] = []
    for t in tramos:
        if bloques and bloques[-1]["tipo"] == t["tipo"]:
            b = bloques[-1]
            b["km"] += t["km"]
            b["coords"].extend(t["coords"][1:] if b["coords"] and b["coords"][-1] == t["coords"][0] else t["coords"])
            for n in t["vias"]:
                b["km_via"][n] = b["km_via"].get(n, 0) + t["km"]
            if t.get("camion"):
                b["km_cam"][t["camion"]] = b["km_cam"].get(t["camion"], 0) + t["km"]
        else:
            bloques.append({"tipo": t["tipo"], "km": t["km"], "km_via": {n: t["km"] for n in t["vias"]},
                            "coords": list(t["coords"]), "detalle": t.get("detalle"),
                            "km_cam": {t["camion"]: t["km"]} if t.get("camion") else {}})
    # retazos < 100 m entre dos bloques del mismo tipo (un puente, un tramo mal etiquetado): se absorben
    i = 1
    while i < len(bloques) - 1:
        a, b, c = bloques[i - 1], bloques[i], bloques[i + 1]
        if b["km"] < 0.1 and a["tipo"] == c["tipo"] != b["tipo"] and b["tipo"] != "a_pie":
            a["km"] += b["km"] + c["km"]
            a["coords"] += b["coords"][1:] + c["coords"][1:]
            for n, k in list(b["km_via"].items()) + list(c["km_via"].items()):
                a["km_via"][n] = a["km_via"].get(n, 0) + k
            for n, k in list(b["km_cam"].items()) + list(c["km_cam"].items()):
                a["km_cam"][n] = a["km_cam"].get(n, 0) + k
            del bloques[i:i + 2]
        else:
            i += 1
    out = []
    for b in bloques:
        if b["km"] < 0.005 or len(b["coords"]) < 2:
            continue
        # vías del bloque ordenadas por km recorridos (las de < 3 % del bloque no se nombran)
        vias = [n for n, k in sorted(b["km_via"].items(), key=lambda x: -x[1]) if k >= 0.03 * b["km"]][:4]
        cam = b["km_cam"]
        peor = next((k for k in ("no", "cuidado", "si") if cam.get(k, 0) >= 0.05), None) if cam else None
        out.append({"tipo": b["tipo"], "nombre": TIPOS[b["tipo"]], "km": round(b["km"], 2), "vias": vias,
                    "detalle": b.get("detalle"), "camion": peor if b["tipo"] != "a_pie" else "no",
                    "km_camion": {k: round(v, 2) for k, v in cam.items()},
                    "geometria": {"type": "LineString", "coordinates": [[round(x, 6), round(y, 6)] for x, y in b["coords"]]}})
    return out


# ------------------------------------------------------------------ Valhalla
def _valhalla_ruta(lat1, lon1, lat2, lon2, costing: str, opciones: dict | None = None) -> dict:
    _pausa()
    cuerpo = {"locations": [{"lat": lat1, "lon": lon1, "search_cutoff": 20000},
                            {"lat": lat2, "lon": lon2, "search_cutoff": 30000}],
              "costing": costing, "units": "kilometers", "directions_type": "none"}
    if opciones:
        cuerpo["costing_options"] = opciones
    r = _SES.post(f"{VALHALLA_URL}/route", json=cuerpo, timeout=45)
    r.raise_for_status()
    return r.json()["trip"]


def _valhalla_atributos(shape: str) -> tuple[list[dict], list[list[float]]]:
    _pausa()
    r = _SES.post(f"{VALHALLA_URL}/trace_attributes", json={
        "encoded_polyline": shape, "costing": "auto", "shape_match": "edge_walk",
        "filters": {"attributes": ["edge.road_class", "edge.surface", "edge.unpaved", "edge.length", "edge.use",
                                   "edge.names", "edge.begin_shape_index", "edge.end_shape_index", "shape"],
                    "action": "include"}}, timeout=45)
    r.raise_for_status()
    j = r.json()
    return j.get("edges", []), decodificar_polyline(j.get("shape") or shape)


def _por_valhalla(lat1, lon1, lat2, lon2) -> dict:
    trip = _valhalla_ruta(lat1, lon1, lat2, lon2, "auto")
    shape = trip["legs"][0]["shape"]
    edges, coords = _valhalla_atributos(shape)
    tramos = []
    for e in edges:
        i0, i1 = e.get("begin_shape_index", 0), e.get("end_shape_index", 0)
        seg = coords[i0:i1 + 1]
        if len(seg) < 2:
            continue
        tramos.append({"tipo": tipo_de_tramo(e), "km": float(e.get("length") or _largo_km(seg)),
                       "vias": [n for n in (e.get("names") or []) if n][:2], "coords": seg,
                       "camion": nivel_camion(e), "superficie": e.get("surface")})
    fin_carro = coords[-1] if coords else [lon1, lat1]

    # tramo A PIE: de donde termina la vía para carro hasta el punto
    falta = km_linea_recta(fin_carro[1], fin_carro[0], lat2, lon2)
    if falta > 0.05:
        pie = None
        try:
            tp = _valhalla_ruta(fin_carro[1], fin_carro[0], lat2, lon2, "pedestrian")
            pc = decodificar_polyline(tp["legs"][0]["shape"])
            largo = _largo_km(pc)
            # solo si arranca donde termina el carro y no da una vuelta grande; si no, en línea recta
            arranca_bien = km_linea_recta(pc[0][1], pc[0][0], fin_carro[1], fin_carro[0]) <= 0.3 if pc else False
            if len(pc) >= 4 and arranca_bien and largo <= 1.6 * falta + 0.5:
                pie = {"tipo": "a_pie", "km": largo, "vias": [], "coords": pc, "detalle": "por sendero o camino peatonal"}
        except Exception:  # noqa: BLE001
            pie = None
        if pie:
            tramos.append(pie)
            ult = pie["coords"][-1]
            resto = km_linea_recta(ult[1], ult[0], lat2, lon2)
            if resto > 0.05:
                tramos.append({"tipo": "a_pie", "km": resto, "vias": [], "coords": [ult, [lon2, lat2]],
                               "detalle": "sin camino (línea recta)"})
        else:
            tramos.append({"tipo": "a_pie", "km": falta, "vias": [], "coords": [fin_carro, [lon2, lat2]],
                           "detalle": "sin camino (línea recta)"})
    camion = _resumen_camion(tramos, lat1, lon1, lat2, lon2)
    km_auto = sum(t["km"] for t in tramos if t["tipo"] != "a_pie")
    try:   # control con el perfil de camión de Valhalla
        tc = _valhalla_ruta(lat1, lon1, lat2, lon2, "truck", {"truck": CAMION})
        km_tc = float(tc["summary"]["length"])
        camion["perfil_camion_km"] = round(km_tc, 1)
        if km_tc > 1.15 * km_auto + 2:
            camion["aviso_perfil"] = (f"Con el perfil de camión (12 m, 30 t, 4,1 m de alto) OpenStreetMap propone otro "
                                      f"recorrido de {km_tc:.0f} km (frente a {km_auto:.0f} km): tiene registrada alguna "
                                      "restricción para vehículos pesados (puente, altura o paso) en el camino más corto. "
                                      "Confirmar en campo o con el MTC.")
    except Exception:  # noqa: BLE001
        pass
    return {"bloques": _agrupar(tramos), "motor": "Valhalla · OpenStreetMap", "camion": camion}


# ------------------------------------------------------------------ respaldo OSRM
def _por_osrm(lat1, lon1, lat2, lon2) -> dict:
    _pausa()
    r = _SES.get(f"{OSRM_URL}/route/v1/driving/{lon1:.6f},{lat1:.6f};{lon2:.6f},{lat2:.6f}",
                 params={"overview": "full", "geometries": "geojson", "steps": "false"}, timeout=30)
    r.raise_for_status()
    j = r.json()
    if j.get("code") != "Ok" or not j.get("routes"):
        raise RuntimeError(f"OSRM: {j.get('code')}")
    rt = j["routes"][0]
    coords = rt["geometry"]["coordinates"]
    tramos = [{"tipo": "pista", "km": rt["distance"] / 1000, "vias": [], "coords": coords,
               "detalle": "sin detalle de superficie (servicio de respaldo)"}]
    fin = coords[-1]
    falta = km_linea_recta(fin[1], fin[0], lat2, lon2)
    if falta > 0.05:
        tramos.append({"tipo": "a_pie", "km": falta, "vias": [], "coords": [fin, [lon2, lat2]], "detalle": "sin camino (línea recta)"})
    return {"bloques": _agrupar(tramos), "motor": "OSRM · OpenStreetMap (sin detalle de superficie)"}


# ------------------------------------------------------------------ API
def ruta(lat1: float, lon1: float, lat2: float, lon2: float) -> dict:
    """Ruta de (lat1, lon1) —la fábrica— a (lat2, lon2) por bloques pista/trocha/a pie. Caché 7 días."""
    clave = tuple(round(v, 4) for v in (lat1, lon1, lat2, lon2))
    with _candado:
        v = _cache.get(clave)
        if v and time.time() - v[0] < 7 * 86400:
            return v[1]
    avisos = []
    try:
        r = _por_valhalla(lat1, lon1, lat2, lon2)
    except Exception as e:  # noqa: BLE001
        avisos.append(f"El servicio con detalle de superficie no respondió ({type(e).__name__}); "
                      "se usó uno sin ese detalle (todo figura como pista).")
        r = _por_osrm(lat1, lon1, lat2, lon2)
    bloques = r["bloques"]
    resumen = {t: round(sum(b["km"] for b in bloques if b["tipo"] == t), 2) for t in TIPOS}
    a_pie = resumen["a_pie"]
    if a_pie >= 0.5 and not r.get("camion"):
        avisos.append(f"Los últimos {a_pie:.1f} km no tienen vía para carro: habría que abrir una trocha de acceso.")
    res = {
        "km_total": round(sum(resumen.values()), 1),
        "km_carro": round(resumen["pista"] + resumen["trocha"], 1),
        "km_linea_recta": round(km_linea_recta(lat1, lon1, lat2, lon2), 1),
        "resumen": resumen,
        "tipos": TIPOS,
        "bloques": bloques,
        "destino": [round(lon2, 6), round(lat2, 6)],
        "punto_destino": punto(lat2, lon2, lat1, lon1),
        "camion": r.get("camion") or {"veredicto": "sin_dato", "nombre": "Sin dato",
                                       "texto": "El servicio de respaldo no da el tipo de vía: no se puede decir si pasa un camión."},
        "fuente": r["motor"],
        "nota": ("Ruta en auto por las vías de OpenStreetMap (prioriza la Panamericana y vías nacionales). "
                 "La superficie (asfaltada o no) es la registrada en OpenStreetMap: puede faltar o estar desactualizada."),
        "avisos": avisos,
    }
    with _candado:
        _cache[clave] = (time.time(), res)
        if len(_cache) > 2000:
            for k in sorted(_cache, key=lambda k: _cache[k][0])[:500]:
                _cache.pop(k, None)
    return res


# ------------------------------------------------------------------ distancia y tiempo (panel del punto)
_cache_dist: dict[tuple, tuple[float, dict]] = {}


def distancia(lat1: float, lon1: float, lat2: float, lon2: float) -> dict:
    """Km por carretera y tiempo aproximado en auto de (lat1, lon1) a (lat2, lon2) (18/12/2026, pedido del usuario:
    «de mi ubicación al punto y del punto a la planta, cuántos km por carretera y un tiempo aproximado»).
    Valhalla (auto) y respaldo OSRM. `km_falta` = tramo en línea recta desde donde termina la vía hasta el punto
    (no entra en el tiempo). Caché 7 días."""
    clave = (round(lat1, 4), round(lon1, 4), round(lat2, 4), round(lon2, 4))
    v = _cache_dist.get(clave)
    if v and time.time() - v[0] < 7 * 86400:
        return v[1]
    recta = km_linea_recta(lat1, lon1, lat2, lon2)
    try:
        t = _valhalla_ruta(lat1, lon1, lat2, lon2, "auto")
        km, seg = float(t["summary"]["length"]), float(t["summary"]["time"])
        fin = decodificar_polyline(t["legs"][-1]["shape"])[-1]
        motor = "Valhalla · OpenStreetMap"
    except Exception:  # noqa: BLE001
        _pausa()
        r = _SES.get(f"{OSRM_URL}/route/v1/driving/{lon1:.6f},{lat1:.6f};{lon2:.6f},{lat2:.6f}",
                     params={"overview": "full", "geometries": "geojson", "steps": "false"}, timeout=30)
        r.raise_for_status()
        j = r.json()
        if j.get("code") != "Ok" or not j.get("routes"):
            raise RuntimeError(f"No hay ruta por carretera ({j.get('code')}).")
        rt = j["routes"][0]
        km, seg = rt["distance"] / 1000, float(rt["duration"])
        fin = rt["geometry"]["coordinates"][-1]
        motor = "OSRM · OpenStreetMap"
    falta = km_linea_recta(fin[1], fin[0], lat2, lon2)
    res = {"km": round(km, 1), "min": round(seg / 60), "km_recta": round(recta, 1),
           "km_falta": round(falta, 2) if falta > 0.05 else 0.0, "motor": motor}
    _cache_dist[clave] = (time.time(), res)
    if len(_cache_dist) > 3000:
        _cache_dist.clear()
    return res
