"""CONCESIÓN ELEGIDA (03/12/2026, pedido del usuario: «poner la concesión indicada y que su polígono aparezca —solo el
borde— en todas las láminas»). Busca un derecho minero en el catastro de INGEMMET por código o nombre, de cualquier
estado (titulado, en trámite, extinguido, otros…) y sustancia (metálica o no metálica), y devuelve su polígono COMPLETO
(sin recortar a una cuadrícula), su ficha y las cuadrículas 1:25 000 que toca.

Siempre EN VIVO contra SERV_CATASTRO_MINERO_WGS84 (capas 0 INGEMMET y 1 DGM): si INGEMMET cambia el estado o el
polígono, la siguiente consulta ya lo trae. Cada consulta buena se guarda en datos/concesiones_cache.json y SOLO se usa
si GEOCATMIN no responde (la respuesta lo dice con `fuente` y la fecha de la copia)."""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from pathlib import Path

from shapely.geometry import box

import concesiones_info as ci
import geocatmin_rmi as g

CATASTRO = "SERV_CATASTRO_MINERO_WGS84"
CAPAS = (0, 1)
CACHE = Path(__file__).resolve().parent / "datos" / "concesiones_cache.json"
ALFABETO = "abcdefghijklmnñopqrstuvxyz"
_cerrojo = threading.Lock()


def celda(lat: float, lon: float) -> str | None:
    """Código de la cuadrícula 1:25 000 del punto (réplica de celdaEn() de frontend/src/geo.ts)."""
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


def celdas_de(geom) -> list[dict]:
    """Cuadrículas 1:25 000 (7′30″, alineadas a 81°30′ O y 0°) que toca el polígono, con las ha de la concesión en cada una."""
    o, s, e, n = geom.bounds
    paso = 0.125
    out = []
    x0 = -81.5 + math.floor((o + 81.5) / paso) * paso
    y0 = math.floor(s / paso) * paso
    y = y0
    while y < n:
        x = x0
        while x < e:
            caja = box(x, y, x + paso, y + paso)
            if caja.intersects(geom):
                parte = geom.intersection(caja)
                ha = g.area_ha(parte) if not parte.is_empty else 0
                cod = celda(y + paso / 2, x + paso / 2)
                if cod and ha >= 0.01:
                    out.append({"codigo": cod, "ha": round(ha, 1), "sur": y, "oeste": x, "norte": y + paso, "este": x + paso})
            x += paso
        y += paso
    total = sum(c["ha"] for c in out) or 1
    for c in out:
        c["pct"] = round(100 * c["ha"] / total, 1)
    return sorted(out, key=lambda c: -c["ha"])


def _limpia(q: str) -> str:
    """Texto seguro para el SQL de ArcGIS: mayúsculas, sin comillas ni comodines raros."""
    q = q.upper().translate(str.maketrans("ÁÉÍÓÚÜ", "AEIOUU"))      # la Ñ se queda (PEÑA ≠ PENA en el catastro)
    return re.sub(r"[^A-Z0-9Ñ .\-]", " ", q).strip()


def _es_codigo(q: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]?\d[\d\-]{4,}[A-Z]?", q.replace(" ", "")))


def _ids(lid: int, where: str, timeout: int = 30) -> list[int]:
    url = f"{g.BASE}/{CATASTRO}/MapServer/{lid}/query"
    return g._post(url, {"where": where, "returnIdsOnly": "true", "f": "json"}, timeout).get("objectIds") or []


def _features(lid: int, ids: list[int], geometria: bool, timeout: int = 40) -> list[dict]:
    if not ids:
        return []
    url = f"{g.BASE}/{CATASTRO}/MapServer/{lid}/query"
    j = g._post(url, {"objectIds": ",".join(map(str, ids)), "outFields": "*", "returnGeometry": "true" if geometria else "false",
                      "outSR": 4326, "f": "json"}, timeout)
    return j.get("features") or []


def _where(q: str) -> str:
    if _es_codigo(q):
        c = q.replace(" ", "")
        return f"CODIGOU = '{c}' OR CODIGOU LIKE '{c}%'"
    palabras = [p for p in q.split() if len(p) >= 2][:5] or [q]
    return " AND ".join(f"UPPER(CONCESION) LIKE '%{p}%'" for p in palabras)


def buscar(texto: str, maximo: int = 15) -> list[dict]:
    """Derechos mineros cuyo código empieza con el texto o cuyo nombre contiene todas sus palabras (ambas capas)."""
    q = _limpia(texto)
    if len(q) < 3:
        return []
    where = _where(q)
    vistos: dict[str, dict] = {}
    for lid in CAPAS:
        try:
            ids = sorted(_ids(lid, where))[:maximo * 2]
            feats = _features(lid, ids, geometria=False)
        except Exception:  # noqa: BLE001  (la capa 1 a veces no tiene los mismos campos)
            if lid == 0:
                raise
            continue
        for f in feats:
            a = f.get("attributes") or {}
            fi = ci.ficha(a)
            if fi["codigo"] and fi["codigo"] not in vistos:
                vistos[fi["codigo"]] = {k: fi.get(k) for k in ("codigo", "nombre", "titular", "estado", "vigente", "sustancia",
                                                                "ha_total", "ubicacion", "fecha_petitorio")}
    exacto = q.replace(" ", "")
    return sorted(vistos.values(), key=lambda c: (c["codigo"] != exacto, not str(c["nombre"]).upper().startswith(q),
                                                  str(c["nombre"])))[:maximo]


# ---------------------------------------------------------------- BÚSQUEDA POR TITULAR (28/12/2026)
# Pedido del usuario: «si coloco el nombre del titular de la concesión deben aparecer varias a nombre de él; por
# ejemplo pones TWYFORD y te aparecen las concesiones de dicha empresa». EN VIVO de las capas 0/1 del catastro, como todo
# este módulo. La razón social se compara sin tildes ni puntuación («S.A.C.» = «SAC»).
_SIN_TILDE = str.maketrans("ÁÉÍÓÚÜÀÈÌÒÙ", "AEIOUUAEIOU")
_SUFIJOS = {"SAC", "SA", "SAA", "SRL", "EIRL", "SCRL", "SCR", "SL", "SPA", "LTDA", "LTD", "INC", "CORP", "CIA"}
_VACIAS_TIT = {"DE", "DEL", "LA", "LAS", "LOS", "EL", "Y", "E", "EN", "AND", "THE", "OF"}
MAX_TITULAR = 500          # derechos de un titular que se devuelven con su polígono (si tiene más, se avisa)
MAX_CONTEO = 1500          # registros que se leen por capa para contar los derechos de cada titular en las sugerencias
_cache_tit: dict[str, tuple[float, dict]] = {}


def compacto(s) -> str:
    """Razón social sin tildes, espacios ni puntuación: «Twyford Resources S.A.C.» → «TWYFORDRESOURCESSAC»."""
    return re.sub(r"[^A-Z0-9Ñ]", "", str(s or "").upper().translate(_SIN_TILDE))


def _palabras_tit(s) -> list[str]:
    """Palabras del titular para el LIKE: sin tildes, ≥ 2 letras, sin «S.A.C.», «E.I.R.L.» ni artículos (máx. 5)."""
    toks = re.sub(r"[^A-Z0-9Ñ]+", " ", str(s or "").upper().translate(_SIN_TILDE)).split()
    return [t for t in toks if len(t) >= 2 and t not in _SUFIJOS and t not in _VACIAS_TIT][:5]


def _where_titular(palabras: list[str]) -> str:
    """TODAS las palabras en TIT_CONCES, cada una sin tilde o con UNA tilde (el catastro escribe «MINERÍA» o «MINERIA»)."""
    from materiales import variantes_tilde
    partes = []
    for w in palabras:
        ors = [f"UPPER(TIT_CONCES) LIKE '%{v}%'" for v in variantes_tilde(w)]
        partes.append(ors[0] if len(ors) == 1 else "(" + " OR ".join(ors) + ")")
    return " AND ".join(partes)


def _contiene(titular, palabras: list[str]) -> bool:
    t = " ".join(re.sub(r"[^A-Z0-9Ñ]+", " ", str(titular or "").upper().translate(_SIN_TILDE)).split())
    return all(w in t for w in palabras)


def _atributos(lid: int, ids: list[int], campos: str, lote: int = 500, timeout: int = 40) -> list[dict]:
    url = f"{g.BASE}/{CATASTRO}/MapServer/{lid}/query"
    out: list[dict] = []
    for i in range(0, len(ids), lote):
        j = g._post(url, {"objectIds": ",".join(map(str, ids[i:i + lote])), "outFields": campos,
                          "returnGeometry": "false", "f": "json"}, timeout)
        out += [f.get("attributes") or {} for f in j.get("features") or []]
    return out


def titulares(texto: str, maximo: int = 6) -> dict:
    """Titulares cuyo nombre contiene todas las palabras del texto, con cuántos derechos tiene cada uno (capas 0 y 1).
    Con palabras muy comunes («MINERA») se cuentan solo los primeros MAX_CONTEO registros de cada capa (`parcial`)."""
    palabras = _palabras_tit(texto)
    if not palabras or len("".join(palabras)) < 3 or _es_codigo(_limpia(texto)):
        return {"titulares": [], "total": 0, "parcial": False}
    where = _where_titular(palabras)
    grupos: dict[str, dict] = {}
    vistos: set[str] = set()
    parcial = False
    for lid in CAPAS:
        try:
            ids = sorted(_ids(lid, where))
            if len(ids) > MAX_CONTEO:
                parcial, ids = True, ids[:MAX_CONTEO]
            filas = _atributos(lid, ids, "CODIGOU,TIT_CONCES,LEYENDA")
        except Exception:  # noqa: BLE001  (la capa 1 a veces no tiene los mismos campos)
            if lid == 0:
                raise
            continue
        for a in filas:
            tit = " ".join(str(a.get("TIT_CONCES") or "").split())
            cod = str(a.get("CODIGOU") or "").strip()
            if not tit or not cod or cod in vistos or not _contiene(tit, palabras):
                continue
            vistos.add(cod)
            gr = grupos.setdefault(compacto(tit), {"titular": tit, "derechos": 0, "vigentes": 0})
            gr["derechos"] += 1
            gr["vigentes"] += str(a.get("LEYENDA") or "").upper() in ("TITULADO", "TRAMITE")
    q = compacto(texto)
    lista = sorted(grupos.values(), key=lambda x: (not compacto(x["titular"]).startswith(q), -x["derechos"], x["titular"]))
    return {"titulares": lista[:maximo], "total": len(lista), "parcial": parcial}


def _features_simples(lid: int, ids: list[int], timeout: int = 60) -> list[dict]:
    """Atributos + polígono generalizado (~20 m) de los derechos, de a 200."""
    url = f"{g.BASE}/{CATASTRO}/MapServer/{lid}/query"
    out: list[dict] = []
    for i in range(0, len(ids), 200):
        j = g._post(url, {"objectIds": ",".join(map(str, ids[i:i + 200])), "outFields": "*", "returnGeometry": "true",
                          "outSR": 4326, "maxAllowableOffset": 0.0002, "geometryPrecision": 6, "f": "json"}, timeout)
        out += j.get("features") or []
    return out


def de_titular(nombre: str, maximo: int = MAX_TITULAR) -> dict:
    """Todos los derechos mineros de UN titular (la razón social completa, comparada sin tildes ni puntuación), de
    cualquier estado y sustancia: ficha breve, centro, recuadro, cuadrícula 1:25 000 y polígono generalizado.
    Vigentes primero, luego por ubicación y nombre. Caché en memoria de 10 min."""
    from shapely.ops import unary_union
    objetivo = compacto(nombre)
    palabras = _palabras_tit(nombre)
    if len(objetivo) < 3 or not palabras:
        raise ValueError("Escribe el nombre del titular (al menos 3 letras).")
    ahora = time.time()
    en_cache = _cache_tit.get(objetivo)
    if en_cache and ahora - en_cache[0] < 600:
        return en_cache[1]
    where = _where_titular(palabras)
    por_codigo: dict[str, dict] = {}
    for lid in CAPAS:
        try:
            ids = sorted(_ids(lid, where))
            if len(ids) > 400:   # nombre parecido al de otros titulares: primero los códigos, luego solo sus polígonos
                cods = sorted({str(a.get("CODIGOU") or "").strip() for a in _atributos(lid, ids, "CODIGOU,TIT_CONCES")
                               if compacto(a.get("TIT_CONCES")) == objetivo} - {""})
                ids = []
                for i in range(0, len(cods), 100):
                    ids += _ids(lid, " OR ".join(f"CODIGOU = '{c}'" for c in cods[i:i + 100]))
                ids = sorted(set(ids))
            feats = _features_simples(lid, ids)
        except Exception:  # noqa: BLE001
            if lid == 0:
                raise
            continue
        for f in feats:
            a = f.get("attributes") or {}
            if compacto(a.get("TIT_CONCES")) != objetivo:
                continue
            gm = g.esri_a_shapely(f.get("geometry"))
            fi = ci.ficha(a)
            cod = fi.get("codigo")
            if not cod:
                continue
            if cod in por_codigo:        # el mismo derecho en varias piezas o en las dos capas
                if gm is not None and not gm.is_empty:
                    previo = por_codigo[cod]["_g"]
                    por_codigo[cod]["_g"] = gm if previo is None else unary_union([previo, gm])
                continue
            por_codigo[cod] = {**{k: fi.get(k) for k in ("codigo", "nombre", "titular", "estado", "vigente", "sustancia",
                                                        "ha_total", "fecha_petitorio", "ubicacion")},
                               "_g": gm if gm is not None and not gm.is_empty else None}
    lista = []
    for c in por_codigo.values():
        gm = c.pop("_g")
        if gm is not None:
            pt = gm.representative_point()
            c.update(centro=[round(pt.y, 6), round(pt.x, 6)], bbox=[round(x, 6) for x in gm.bounds],
                     celda=celda(pt.y, pt.x), geometria=g._geojson(gm, 5))
        else:
            c.update(centro=None, bbox=None, celda=None, geometria=None)
        lista.append(c)
    lista.sort(key=lambda c: (not c["vigente"], (c["ubicacion"] or "~").split(" · ")[-1], c["nombre"] or ""))
    caja = [c["bbox"] for c in lista if c["bbox"]]
    deps: dict[str, int] = {}
    estados: dict[str, int] = {}
    for c in lista:
        dep = (c["ubicacion"] or "").split(" · ")[-1]
        if dep:
            deps[dep] = deps.get(dep, 0) + 1
        estados[c["estado"] or "—"] = estados.get(c["estado"] or "—", 0) + 1
    res = {
        "titular": lista[0]["titular"] if lista else " ".join(str(nombre).split()),
        "total": len(lista),
        "parcial": len(lista) > maximo,
        "resumen": {
            "derechos": len(lista),
            "vigentes": sum(1 for c in lista if c["vigente"]),
            "ha_total": round(sum(c["ha_total"] or 0 for c in lista), 1),
            "ha_vigentes": round(sum(c["ha_total"] or 0 for c in lista if c["vigente"]), 1),
            "por_estado": dict(sorted(estados.items(), key=lambda x: -x[1])),
            "departamentos": dict(sorted(deps.items(), key=lambda x: -x[1])),
        },
        "bbox": [min(b[0] for b in caja), min(b[1] for b in caja), max(b[2] for b in caja), max(b[3] for b in caja)] if caja else None,
        "concesiones": lista[:maximo],
        "consultado": time.strftime("%Y-%m-%d %H:%M"),
        "fuente": "GEOCATMIN (en vivo)",
    }
    _cache_tit[objetivo] = (ahora, res)
    if len(_cache_tit) > 30:
        for k in sorted(_cache_tit, key=lambda k: _cache_tit[k][0])[:10]:
            _cache_tit.pop(k, None)
    return res


def _leer_cache() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _guardar_cache(codigo: str, datos: dict) -> None:
    with _cerrojo:
        c = _leer_cache()
        c[codigo] = datos
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps(c, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, CACHE)


def obtener(codigo: str) -> dict | None:
    """Ficha + polígono completo (GeoJSON) + cuadrículas 1:25 000 de un derecho minero, EN VIVO desde GEOCATMIN.
    Si GEOCATMIN no responde y hay copia guardada, la devuelve con fuente «copia guardada»."""
    cod = re.sub(r"[^A-Za-z0-9\-]", "", codigo or "").upper()
    if not cod:
        return None
    try:
        geoms, attrs = [], None
        for lid in CAPAS:
            try:
                feats = _features(lid, sorted(_ids(lid, f"CODIGOU = '{cod}'"))[:20], geometria=True)
            except Exception:  # noqa: BLE001
                if lid == 0:
                    raise
                continue
            for f in feats:
                gm = g.esri_a_shapely(f.get("geometry"))
                if gm is not None and not gm.is_empty:
                    geoms.append(gm)
                    attrs = attrs or (f.get("attributes") or {})
            if geoms:              # el mismo derecho puede venir en las dos capas: basta la primera que lo tiene
                break
        if not geoms:
            return None
        from shapely.ops import unary_union
        geom = g._limpiar(unary_union(geoms)) or unary_union(geoms)
        fi = ci.ficha({**attrs, "CODIGOU": cod})
        act = attrs.get("FECHA_ACTUALIZACION")
        res = {
            **{k: v for k, v in fi.items() if not k.startswith("_")},
            "ha_poligono": round(g.area_ha(geom), 1),
            "geometria": g._geojson(geom, 6),
            "bbox": [round(x, 6) for x in geom.bounds],
            "celdas": celdas_de(geom),
            "actualizado_ingemmet": time.strftime("%Y-%m-%d", time.gmtime(act / 1000)) if isinstance(act, (int, float)) else None,
            "consultado": time.strftime("%Y-%m-%d %H:%M"),
            "fuente": "GEOCATMIN (en vivo)",
        }
        _guardar_cache(cod, res)
        return res
    except Exception as ex:  # noqa: BLE001
        copia = _leer_cache().get(cod)
        if copia:
            return {**copia, "fuente": f"copia guardada del {copia.get('consultado', '—')} (GEOCATMIN no respondió)"}
        raise RuntimeError(f"No se pudo consultar el catastro minero de INGEMMET: {type(ex).__name__}") from ex


def cerca(lat: float, lon: float, km: float = 2.0, maximo: int = 12) -> dict:
    """Derechos mineros en un punto o a ≤ km de él (16/12/2026, pedido del usuario: «coordenadas para ubicar el punto
    que yo deseo, o que esté cercano al punto de concesión»), EN VIVO de las capas 0/1 del catastro: cada uno con
    `dentro` (el punto cae en el derecho) y `km` (distancia del punto al borde; 0 si está dentro), los más cercanos
    primero."""
    from shapely.geometry import Point
    from shapely.ops import unary_union
    if not (-20 <= lat <= 1 and -82 <= lon <= -68):
        raise ValueError("El punto está fuera del Perú.")
    km = max(0.1, min(float(km), 10.0))
    dlat = km / 111.32
    dlon = km / (111.32 * max(0.2, math.cos(math.radians(lat))))
    caja = f"{lon - dlon},{lat - dlat},{lon + dlon},{lat + dlat}"
    pt = Point(lon, lat)
    kx = 111.32 * math.cos(math.radians(lat))            # grados → km cerca del punto
    por_codigo: dict[str, dict] = {}
    for lid in CAPAS:
        url = f"{g.BASE}/{CATASTRO}/MapServer/{lid}/query"
        try:
            j = g._post(url, {"geometry": caja, "geometryType": "esriGeometryEnvelope", "inSR": 4326,
                              "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "returnGeometry": "true",
                              "outSR": 4326, "f": "json"}, 40)
        except Exception:  # noqa: BLE001
            if lid == 0:
                raise
            continue
        for f in j.get("features") or []:
            gm = g.esri_a_shapely(f.get("geometry"))
            if gm is None or gm.is_empty:
                continue
            fi = ci.ficha(f.get("attributes") or {})
            cod = fi.get("codigo")
            if not cod:
                continue
            if cod in por_codigo:
                por_codigo[cod]["_g"] = unary_union([por_codigo[cod]["_g"], gm])
                continue
            por_codigo[cod] = {**{k: fi.get(k) for k in ("codigo", "nombre", "titular", "estado", "vigente", "sustancia",
                                                        "ha_total", "fecha_petitorio")}, "_g": gm}
    out = []
    for c in por_codigo.values():
        gm = c.pop("_g")
        dentro = gm.contains(pt)
        if dentro:
            dist = 0.0
        else:
            from shapely.ops import nearest_points
            q = nearest_points(gm.boundary, pt)[0]
            dist = math.hypot((q.x - lon) * kx, (q.y - lat) * 111.32)
        if dist <= km:
            out.append({**c, "dentro": dentro, "km": round(dist, 2)})
    out.sort(key=lambda c: (not c["dentro"], c["km"]))
    return {"lat": lat, "lon": lon, "km": km, "celda": celda(lat, lon), "total": len(out), "concesiones": out[:maximo]}


# ---------------------------------------------------------------- CONCESIÓN POR COORDENADAS UTM (18/12/2026)
# Pedido del usuario: «hay concesiones que ya no están en GEOCATMIN y solo tengo sus coordenadas: colocar las
# coordenadas UTM y que se dibuje el borde, para el % de geología y las láminas». Vértices UTM (sur) en WGS84 o en
# PSAD56 (datum de los títulos antiguos; pyproj lo convierte a WGS84 con la transformación de EPSG).
DATUMS = {"WGS84": 32700, "PSAD56": 24860}          # EPSG = base + zona (327xx WGS84 sur · 248xx PSAD56 sur)


def manual(nombre: str, codigo: str, zona: int, datum: str, vertices: list[list[float]]) -> dict:
    from pyproj import Transformer
    from shapely.geometry import Polygon
    datum = (datum or "WGS84").upper()
    if datum not in DATUMS:
        raise ValueError("Datum desconocido: usa WGS84 o PSAD56.")
    if zona not in (17, 18, 19):
        raise ValueError("La zona UTM del Perú es 17, 18 o 19.")
    pts = [(float(e), float(n)) for e, n in vertices]
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3:
        raise ValueError("Se necesitan al menos 3 vértices (Este, Norte).")
    for e, n in pts:
        if not (100_000 <= e <= 900_000 and 7_900_000 <= n <= 10_100_000):
            raise ValueError(f"Vértice fuera del rango UTM del Perú: E {e:.0f} · N {n:.0f} (¿Este y Norte al revés?).")
    tr = Transformer.from_crs(f"EPSG:{DATUMS[datum] + zona}", "EPSG:4326", always_xy=True)
    lonlat = [tr.transform(e, n) for e, n in pts]
    pol = Polygon(lonlat)
    if not pol.is_valid:
        pol = g._limpiar(pol.buffer(0))
        if pol is None or pol.is_empty:
            raise ValueError("Los vértices no forman un polígono válido (revisa el orden).")
    if g.area_ha(pol) > 20_000:
        raise ValueError("El polígono pasa de 20 000 ha: revisa los vértices.")
    nom = (nombre or "").strip()[:80] or "Concesión por coordenadas"
    cod = re.sub(r"[^A-Za-z0-9\-]", "", codigo or "").upper()[:20] or "MANUAL-" + time.strftime("%y%m%d%H%M%S")
    return {
        "codigo": cod, "nombre": nom, "titular": "", "estado": "ingresada por coordenadas", "vigente": False,
        "sustancia": "", "ha_total": None, "ubicacion": "", "fecha_petitorio": None,
        "ha_poligono": round(g.area_ha(pol), 1), "geometria": g._geojson(pol, 6), "bbox": [round(x, 6) for x in pol.bounds],
        "celdas": celdas_de(pol), "actualizado_ingemmet": None, "consultado": time.strftime("%Y-%m-%d %H:%M"),
        "fuente": f"coordenadas UTM ingresadas por el usuario ({datum} zona {zona} S)",
        "manual": True, "datum": datum, "zona": zona, "vertices": [[round(e, 2), round(n, 2)] for e, n in pts],
    }
