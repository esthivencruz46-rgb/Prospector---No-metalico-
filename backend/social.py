"""Condición SOCIAL del área (26/12/2026, pedido del usuario): comunidades campesinas y nativas, pueblos indígenas,
reservas para pueblos en aislamiento (PIACI) y conflictos sociales registrados.

Fuente: GEOCATMIN `SERV_OTRAS_FUENTES` (mismo INGEMMET; también en su servidor de respaldo «geocatminnube»):
  47 Comunidad campesina (COFOPRI-MIDAGRI) · 46 Comunidad nativa (COFOPRI-MIDAGRI) · 45 Pueblo indígena (Ministerio de
  Cultura) · 48 Reservas y solicitudes PIACI (Cultura) · 5 Conflicto social (Defensoría del Pueblo, puntos).
LÍMITES (verificados el 26/12/2026, se dicen siempre al usuario):
  · la capa de comunidades campesinas es MUY INCOMPLETA (1 925 de más de 6 000; casi todas en Áncash, Ayacucho y Puno;
    Lima 6, Junín 20, Cajamarca 1, ninguna en Ica, La Libertad o Piura): sin polígono = «sin información», NUNCA «sin
    comunidad»;
  · los conflictos son de los reportes de la Defensoría hasta 2016–2017 (la capa no se actualiza): solo antecedente.
«Libre» en la app = sin derecho minero ni área protegida; el terreno superficial puede ser de una comunidad: para
explorar o explotar hace falta acuerdo con el propietario (en una comunidad, con su asamblea) y, si es pueblo
indígena, el Estado hace consulta previa antes de autorizar la actividad.
"""
from __future__ import annotations

import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from shapely.geometry import Point, Polygon, shape

import geocatmin_rmi as g

SERVICIO = "SERV_OTRAS_FUENTES"
CAPAS = {
    47: {"clave": "campesina", "tipo": "Comunidad campesina", "fuente": "COFOPRI-MIDAGRI"},
    46: {"clave": "nativa", "tipo": "Comunidad nativa", "fuente": "COFOPRI-MIDAGRI"},
    45: {"clave": "pueblo", "tipo": "Ámbito de pueblo indígena (referencial)", "fuente": "Ministerio de Cultura"},
    48: {"clave": "piaci", "tipo": "Reserva o solicitud PIACI", "fuente": "Ministerio de Cultura"},
}
CAPA_CONFLICTOS = 5
KM_CONFLICTOS = 25                 # conflictos registrados a esta distancia del área
DEFENSORIA = "https://www.defensoria.gob.pe/?p=57399"     # mapa interactivo y reportes mensuales vigentes
NOTA_CAMPESINAS = ("La capa oficial de comunidades campesinas (COFOPRI-MIDAGRI en GEOCATMIN) está incompleta: tiene "
                   "1 925 comunidades de las más de 6 000 reconocidas, casi todas en Áncash, Ayacucho y Puno. Si aquí no "
                   "aparece ninguna, NO significa que no haya: hay que verificarlo con la municipalidad, la Dirección "
                   "Regional Agraria y en campo.")
NOTA_CONFLICTOS = ("Conflictos de los reportes de la Defensoría del Pueblo hasta 2016–2017 (la capa de GEOCATMIN no se "
                   "actualiza): sirven solo como antecedente. El estado vigente está en el reporte mensual de la "
                   f"Defensoría: {DEFENSORIA}")
NOTA_LEGAL = ("«Libre» en la app significa sin derecho minero ni área protegida; el terreno superficial puede pertenecer a "
              "una comunidad o a un particular. La concesión da derecho al subsuelo: para explorar o explotar se necesita "
              "acuerdo con el propietario del terreno (en una comunidad, aprobado por su asamblea) y, si la comunidad es "
              "parte de un pueblo indígena, el Estado realiza consulta previa antes de autorizar la actividad.")
_CACHE: dict[str, tuple[float, dict]] = {}
_POR_DEP: dict = {"t": 0.0, "n": {}}


def _txt(v) -> str:
    s = str(v or "").strip()
    return "" if s in ("<Null>", "None", "Null", "-", "0") else s


def _anillo(pol: Polygon) -> list:
    return [[round(x, 6), round(y, 6)] for x, y in pol.exterior.coords]


def _caja_ampliada(pol: Polygon, km: float) -> list:
    o, s, e, n = pol.bounds
    d_lat = km / 111.0
    d_lon = km / (111.0 * max(0.2, math.cos(math.radians((s + n) / 2))))
    o, s, e, n = o - d_lon, s - d_lat, e + d_lon, n + d_lat
    return [[o, s], [e, s], [e, n], [o, n], [o, s]]


def _km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def campesinas_por_departamento() -> dict[str, int]:
    """Cuántas comunidades campesinas trae la capa por departamento (para decir cuán completa es; caché 7 días)."""
    if _POR_DEP["n"] and time.time() - _POR_DEP["t"] < 7 * 86400:
        return _POR_DEP["n"]
    try:
        j = g._get(f"{g.BASE}/{SERVICIO}/MapServer/47/query", {
            "where": "1=1", "groupByFieldsForStatistics": "NOMDEP", "f": "json",
            "outStatistics": '[{"statisticType":"count","onStatisticField":"OBJECTID","outStatisticFieldName":"N"}]'}, 40)
        n = {}
        for f in j.get("features") or []:
            a = {k.upper(): v for k, v in (f.get("attributes") or {}).items()}
            if a.get("NOMDEP"):
                n[_sin_tilde(a["NOMDEP"]).upper()] = int(a.get("N") or 0)
        if n:
            _POR_DEP.update(t=time.time(), n=n)
    except Exception:  # noqa: BLE001
        pass
    return _POR_DEP["n"]


def _sin_tilde(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", str(t)) if unicodedata.category(c) != "Mn")


def _fecha_conflicto(a: dict) -> str:
    """Mes y año del último dato del conflicto («No se registraron nuevos hechos durante el mes de julio del 2016»)."""
    for k in ("FEC_FIN", "FEC_INICIO"):
        v = a.get(k)
        if isinstance(v, (int, float)) and v > 0:
            return datetime.fromtimestamp(v / 1000, tz=timezone.utc).strftime("%m/%Y")
    m = re.search(r"(enero|febrero|marzo|abril|mayo|junio|julio|agosto|setiembre|septiembre|octubre|noviembre|diciembre)"
                  r"\s+(?:del?\s+)?(\d{4})", _txt(a.get("ESTADO_ACTUAL")).lower())
    return f"{m.group(1)} {m.group(2)}" if m else ""


def _capa(lid: int, pol: Polygon) -> list[dict]:
    cfg = CAPAS[lid]
    feats = g.query_en_poligono(SERVICIO, lid, _anillo(pol), "*", timeout=40, max_obj=400)
    area_total = g.area_ha(pol) or 1.0
    out = []
    for f in feats:
        a = {k.upper(): v for k, v in (f.get("attributes") or {}).items()}
        geom = g.esri_a_shapely(f.get("geometry"), recorte=pol)
        if geom is None or geom.is_empty:
            continue
        try:
            inter = geom.intersection(pol)
        except Exception:  # noqa: BLE001
            inter = g._limpiar(geom).intersection(pol)
        ha = g.area_ha(inter)
        if ha < 0.05:
            continue
        nombre = _txt(a.get("NOMBRE")) or _txt(a.get("NOMRES")) or _txt(a.get("NOMPIN")) or "(sin nombre)"
        lugar = ", ".join(x for x in (_txt(a.get("NOMDIS")), _txt(a.get("NOMPRO")), _txt(a.get("NOMDEP"))) if x)
        out.append({
            "capa": lid, "clave": cfg["clave"], "tipo": cfg["tipo"], "fuente": cfg["fuente"],
            "nombre": nombre, "lugar": lugar,
            "pueblo": _txt(a.get("PINDIG")) or _txt(a.get("NOMPIN")),
            "categoria": _txt(a.get("CATRES")) or _txt(a.get("TIPPIN")),
            "estado": _txt(a.get("ESTADO")), "norma": _txt(a.get("DOCLEG")),
            "ha_total": round(float(a.get("AREHAS") or a.get("ARESIG") or a.get("ARELEG") or 0) or g.area_ha(geom), 1),
            "ha": round(ha, 1), "pct": round(100 * ha / area_total, 1),
            "_geom": inter,
        })
    # Una misma comunidad suele venir en varios polígonos (anexos, sectores): se juntan por (nombre, tipo, lugar) y se
    # suman sus ha dentro del área; el área total del título se toma una vez por polígono distinto.
    junt: dict[tuple, dict] = {}
    for x in out:
        k = (x["nombre"].upper(), x["clave"], x["lugar"].upper())
        if k not in junt:
            junt[k] = {**x, "partes": 1, "_tot": {x["ha_total"]}}
            continue
        y = junt[k]
        y["ha"] = round(y["ha"] + x["ha"], 1)
        y["pct"] = round(100 * y["ha"] / area_total, 1)
        y["partes"] += 1
        y["_tot"].add(x["ha_total"])
        for c_ in ("pueblo", "categoria", "estado", "norma"):
            y[c_] = y[c_] or x[c_]
        try:
            y["_geom"] = y["_geom"].union(x["_geom"])
        except Exception:  # noqa: BLE001
            pass
    out = []
    for y in junt.values():
        y["ha_total"] = round(sum(y.pop("_tot")), 1)
        out.append(y)
    out.sort(key=lambda x: -x["ha"])
    return out


def _conflictos(pol: Polygon) -> list[dict]:
    feats = g.query_en_poligono(SERVICIO, CAPA_CONFLICTOS, _caja_ampliada(pol, KM_CONFLICTOS), "*", timeout=40, max_obj=400)
    c = pol.centroid
    out = []
    for f in feats:
        a = {k.upper(): v for k, v in (f.get("attributes") or {}).items()}
        geo = f.get("geometry") or {}
        if geo.get("x") is None:
            continue
        km = 0.0 if pol.contains(Point(geo["x"], geo["y"])) else _km(c.y, c.x, geo["y"], geo["x"])
        if km > KM_CONFLICTOS + 15:
            continue
        out.append({"tipo": _txt(a.get("TIPO")), "caso": _txt(a.get("CASO")), "ubicacion": _txt(a.get("UBICACION")),
                    "actores": _txt(a.get("ACTORES_PRIMARIOS")), "estado": _txt(a.get("ESTADO_ACTUAL")),
                    "fecha": _fecha_conflicto(a), "km": round(km, 1), "lat": geo["y"], "lon": geo["x"]})
    out.sort(key=lambda x: x["km"])
    return out


def _zonas(zonas: list[dict], comunidades: list[dict]) -> list[dict]:
    """% de cada zona (afloramiento) dentro de cada comunidad o pueblo."""
    res = []
    for z in zonas or []:
        try:
            gz = g._limpiar(shape(z["geometria"]))
        except Exception:  # noqa: BLE001
            continue
        if gz is None or gz.is_empty:
            continue
        ha_z = g.area_ha(gz) or 1.0
        dentro = []
        for c in comunidades:
            try:
                ha = g.area_ha(gz.intersection(c["_geom"]))
            except Exception:  # noqa: BLE001
                continue
            if ha >= 0.05:
                dentro.append({"nombre": c["nombre"], "tipo": c["tipo"], "ha": round(ha, 1), "pct": round(100 * ha / ha_z, 1)})
        res.append({"id": z.get("id"), "unidad": z.get("unidad"), "clase": z.get("clase"), "comunidades": dentro})
    return res


def consultar(pol: Polygon, zonas: list[dict] | None = None) -> dict:
    """Comunidades, pueblos, PIACI y conflictos del área (y por zona si se mandan sus geometrías). Caché 1 h."""
    clave = f"{pol.wkt[:400]}|{len(zonas or [])}|{sum(len(str(z.get('id'))) for z in zonas or [])}"
    if clave in _CACHE and time.time() - _CACHE[clave][0] < 3600:
        return _CACHE[clave][1]
    avisos: list[str] = []
    capas: dict[int, list[dict]] = {}
    with ThreadPoolExecutor(5) as ex:
        fut = {lid: ex.submit(_capa, lid, pol) for lid in CAPAS}
        f_conf = ex.submit(_conflictos, pol)
        for lid, f in fut.items():
            try:
                capas[lid] = f.result()
            except Exception as e:  # noqa: BLE001
                capas[lid] = []
                avisos.append(f"{CAPAS[lid]['tipo']}: INGEMMET no respondió ({type(e).__name__}); no se pudo revisar.")
        try:
            conflictos = f_conf.result()
        except Exception as e:  # noqa: BLE001
            conflictos = []
            avisos.append(f"Conflictos sociales: INGEMMET no respondió ({type(e).__name__}).")
    todas = [c for lid in CAPAS for c in capas[lid]]
    por_zona = _zonas(zonas or [], [c for c in todas if c["clave"] in ("campesina", "nativa", "pueblo", "piaci")])
    c = pol.centroid
    try:
        import laminas
        dep = laminas.lugar(c.y, c.x)["departamento"]
    except Exception:  # noqa: BLE001
        dep = ""
    n_dep = campesinas_por_departamento().get(_sin_tilde(dep).upper()) if dep else None
    limpio = lambda lst: [{k: v for k, v in x.items() if k != "_geom"} for x in lst]  # noqa: E731
    res = {
        "comunidades": limpio(capas[47] + capas[46]),
        "pueblos": limpio(capas[45]),
        "piaci": limpio(capas[48]),
        "conflictos": conflictos,
        "zonas": por_zona,
        "departamento": dep,
        "campesinas_en_departamento": n_dep,
        "nota_campesinas": NOTA_CAMPESINAS + (f" En {dep} la capa trae {n_dep} comunidades campesinas." if dep and n_dep is not None
                                              else (f" En {dep} la capa no trae ninguna comunidad campesina." if dep and _POR_DEP["n"] else "")),
        "nota_conflictos": NOTA_CONFLICTOS,
        "nota_legal": NOTA_LEGAL,
        "defensoria": DEFENSORIA,
        "km_conflictos": KM_CONFLICTOS,
        "avisos": avisos,
        "fuente": "INGEMMET – GEOCATMIN, SERV_OTRAS_FUENTES (COFOPRI-MIDAGRI, Ministerio de Cultura, Defensoría del Pueblo)",
        "consultado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "_geoms": [(x["nombre"], x["clave"], x["_geom"]) for x in todas],
    }
    if len(_CACHE) > 60:
        _CACHE.clear()
    _CACHE[clave] = (time.time(), res)
    return res


def publico(res: dict) -> dict:
    """Respuesta para el API (sin geometrías shapely)."""
    return {k: v for k, v in res.items() if not k.startswith("_")}
