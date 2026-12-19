"""Rumbo y buzamiento de los estratos (18/12/2026, pedido del usuario: «no estás colocando en el mapa geológico
fallas, rumbo y buzamiento; prioriza el rumbo y buzamiento de los estratos»).

Fuente: GEOCATMIN SERV_GEOLOGIA_50K_INTEGRADA capa 0 «Punto de observación» (~120 000 datos con AZIMUT,
BUZAMIENTO y DIRECCION_BUZAMIENTO). INGEMMET los dibuja SIN girar el símbolo (su renderer no tiene
rotationExpression), así que el navegador recibe los datos y dibuja cada símbolo orientado.

AZIMUT = RUMBO por la regla de la mano derecha: el buzamiento va hacia AZIMUT + 90° (verificado en la hoja 15f2:
105° SO, 285° NE, 94° S). Las fallas y los pliegues (capas 2 y 3) son líneas: los dibuja GEOCATMIN tal cual.
"""
from __future__ import annotations

import time

import geocatmin_rmi as g

SERVICIO = "SERV_GEOLOGIA_50K_INTEGRADA"
CAPA_PUNTOS = 0
CAMPOS = "CODI,TIPO_DATO_ESTRUCTURAL,AZIMUT,BUZAMIENTO,DIRECCION_BUZAMIENTO,UNIDAD"

# CODI (estándar de la carta 1:50 000 de INGEMMET) → tipo de dato estructural
TIPOS = {
    201: "estrato", 202: "horizontal", 203: "vertical", 204: "invertido",
    205: "foto", 206: "foto", 207: "foto",
    208: "foliacion", 211: "diaclasa", 214: "falla",
}
NOMBRES = {
    "estrato": "Estrato inclinado", "horizontal": "Estrato horizontal", "vertical": "Estrato vertical",
    "invertido": "Estrato invertido", "foto": "Estrato fotointerpretado", "foliacion": "Foliación / esquistosidad",
    "diaclasa": "Diaclasa", "falla": "Plano de falla", "otro": "Dato estructural",
}
MAX_GRADOS = 0.6          # lado máximo del recuadro pedido (zoom ≥ 11 en el mapa)
_CACHE: dict[str, tuple[float, dict]] = {}
_TTL = 6 * 3600


def tipo_de(codi, texto) -> str | None:
    """None = no es un dato de orientación (p. ej. 101 «punto de observación» litológico)."""
    try:
        t = TIPOS.get(int(codi))
    except (TypeError, ValueError):
        t = None
    if t:
        return t
    s = g._sin_tildes(str(texto or "")).lower()
    if "invertid" in s:
        return "invertido"
    if "vertical" in s:
        return "vertical"
    if "fotointerpret" in s:
        return "foto"
    if "foliac" in s or "esquistos" in s:
        return "foliacion"
    if "diaclas" in s or "fractura" in s:
        return "diaclasa"
    if "falla" in s:
        return "falla"
    if "estrat" in s:
        return "estrato"
    return None


def punto(attrs: dict, geom: dict | None) -> dict | None:
    if not geom or geom.get("x") is None:
        return None
    t = tipo_de(attrs.get("CODI"), attrs.get("TIPO_DATO_ESTRUCTURAL"))
    az = attrs.get("AZIMUT")
    if t is None or az is None:
        return None
    try:
        az = float(az) % 360
        buz = attrs.get("BUZAMIENTO")
        buz = None if buz is None else float(buz)
    except (TypeError, ValueError):
        return None
    return {
        "lat": round(geom["y"], 6), "lon": round(geom["x"], 6),
        "rumbo": round(az), "buz": None if buz is None else round(buz),
        "dir": (attrs.get("DIRECCION_BUZAMIENTO") or "").strip(),
        "tipo": t, "nombre": NOMBRES[t],
        "unidad": (attrs.get("UNIDAD") or "").strip(),
    }


def en_recuadro(sur: float, oeste: float, norte: float, este: float) -> dict:
    if not (sur < norte and oeste < este):
        raise ValueError("Recuadro inválido.")
    if norte - sur > MAX_GRADOS or este - oeste > MAX_GRADOS:
        raise ValueError("Acércate más al mapa para ver el rumbo y buzamiento (recuadro muy grande).")
    clave = f"{sur:.3f},{oeste:.3f},{norte:.3f},{este:.3f}"
    hoy = time.time()
    if clave in _CACHE and hoy - _CACHE[clave][0] < _TTL:
        return _CACHE[clave][1]
    j = g._post(f"{g.BASE}/{SERVICIO}/MapServer/{CAPA_PUNTOS}/query", {
        "geometry": f"{oeste},{sur},{este},{norte}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects", "outFields": CAMPOS, "returnGeometry": "true",
        "outSR": 4326, "f": "json"}, 40)
    pts = [p for f in j.get("features") or [] if (p := punto(f.get("attributes") or {}, f.get("geometry")))]
    r = {"puntos": pts, "total": len(pts), "incompleto": bool(j.get("exceededTransferLimit")),
         "fuente": "INGEMMET · GEOCATMIN, geología 1:50 000 (puntos de observación)"}
    if len(_CACHE) > 400:
        _CACHE.clear()
    _CACHE[clave] = (hoy, r)
    return r
