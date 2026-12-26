"""Geología al instante: búsqueda por texto, «dónde aparece», capa del mapa e información de un punto.

Pedido del usuario (26/12/2026): «busco ortosa y demora mucho en aparecer» y «al tocar una capa geológica quiero un
botón Ver información». Antes todo se pedía en vivo a GEOCATMIN: el filtro de la capa (`layerDefs` con LIKE sobre
157 000 polígonos en CADA movimiento del mapa), las hojas donde aparece (agrupado en el servidor de INGEMMET) y la
ficha del punto (identify). Lento, y nada cuando GEOCATMIN está caído.

Con la COPIA LOCAL de la laptop (datos/geologia.sqlite, ver geologia_local.py) sale de aquí en menos de 1 s:
  - índice en memoria: las ≈ 14 000 descripciones DISTINTAS (en mayúsculas, con tildes) en un SQLite en memoria
    donde se evalúa el MISMO filtro SQL que recibe GEOCATMIN (filtro_texto / catálogo de formaciones), y los
    recuadros de los 270 000 polígonos en numpy;
  - `hojas()`: hojas 1:50 000 donde aparece (código por el centro del recuadro de cada polígono);
  - `imagen()`: PNG de la vista (Web Mercator, como las demás capas de imagen) con los polígonos que cumplen el
    filtro, en los colores de la carta (los mismos de la copia del APK); los polígonos de menos de 3 px se pintan
    como un punto para que se vea DÓNDE aparece la roca con el mapa alejado;
  - `en_punto()`: unidades 1:50 000 y 1:100 000 en un punto, con su clase A/B/C y su lectura para la materia prima.
Sin copia (Render) la app sigue con GEOCATMIN en vivo; si no responde se lanza SinRespuesta (la API la devuelve como
424 para que la app NO reintente por minutos, ver pedirCrudo en frontend/src/api.ts).
"""
from __future__ import annotations

import colorsys
import hashlib
import json
import math
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw
from shapely import wkb as shp_wkb
from shapely.geometry import Point

import geocatmin_rmi as g
import geologia_local as gl
import lectura_materias
import vidrio_desc
from materiales import FORMACIONES, MATERIALES, clasificar, filtro_texto

AQUI = os.path.dirname(os.path.abspath(__file__))
RUTA = gl.RUTA                      # (las pruebas la cambian por una copia chica)
COLORES = os.path.join(AQUI, "datos", "geologia_colores.json")
CODI = os.path.join(AQUI, "datos", "geologia_codi.json")
ESCALAS = ("50K", "100K")
CAMPOS = ("UNIDAD", "LITOLOGIA", "DESCRIP", "LITO1", "LITO2", "LITO3", "NAME")
ALFA = {"50K": 217, "100K": 153}    # 0,85 y 0,60: como las capas de GEOCATMIN que reemplaza
BORDE = (39, 39, 46, 225)
MIN_PX = 3                          # menos que esto (de ancho y alto) se pinta como un punto
R_TIERRA = 6378137.0
TIEMPO_VIVO = 20                    # s por escala al consultar GEOCATMIN sin copia local


class SinRespuesta(Exception):
    """GEOCATMIN no respondió y no hay copia local (→ 424 en la API, sin reintentos)."""


class SinCopia(Exception):
    """Este servidor no tiene la copia local (→ 404: la app usa GEOCATMIN directo)."""


_candado = threading.Lock()         # construir el índice (una sola vez por proceso)
_candado_mem = threading.Lock()     # el SQLite en memoria se comparte entre hilos
_indice: dict | None = None
_cache_sel: dict[tuple, np.ndarray] = {}
_cache_png: dict[str, tuple[float, bytes]] = {}
_colores: dict | None = None
_codi: dict | None = None


# ------------------------------------------------------------------ índice
def listo(ruta: str | None = None) -> bool:
    """¿Hay copia local COMPLETA de las dos escalas? (la de las pruebas no cuenta: ver geologia_local.disponible)."""
    ruta = ruta or RUTA
    return all(gl.disponible(e, ruta) for e in ESCALAS)


def _mayus(v) -> str | None:
    # NULL se mantiene NULL: «AND NOT (UPPER(X) LIKE …)» da lo mismo que en GEOCATMIN (lógica de tres valores)
    return None if v is None else str(v).upper()


def indice(ruta: str | None = None) -> dict:
    """Índice en memoria (se arma una vez: ~2 s con el archivo en caché del sistema, ~13 s en frío)."""
    global _indice
    ruta = ruta or RUTA
    with _candado:
        if _indice is not None and _indice["ruta"] == ruta:
            return _indice
        if not listo(ruta):
            raise SinCopia("Este servidor no tiene la copia local de la geología.")
        t0 = time.time()
        con = sqlite3.connect(ruta, timeout=60)
        try:
            cajas = {r[0]: r[1:] for r in con.execute("SELECT id, minx, miny, maxx, maxy FROM idx")}
            textos: dict[tuple, int] = {}
            filas_txt: list[tuple] = []
            por = {e: ([], [], [], []) for e in ESCALAS}
            for pid, esc, oid, attrs in con.execute("SELECT id, escala, oid, attrs FROM pol"):
                if esc not in por or pid not in cajas:
                    continue
                a = json.loads(attrs)
                vals = tuple(_mayus(a.get(c)) for c in CAMPOS)
                tid = textos.get((esc,) + vals)
                if tid is None:
                    tid = textos[(esc,) + vals] = len(filas_txt)
                    filas_txt.append((tid, esc) + vals)
                L = por[esc]
                L[0].append(pid)
                L[1].append(oid or 0)
                L[2].append(tid)
                L[3].append(cajas[pid])
        finally:
            con.close()
        mem = sqlite3.connect(":memory:", check_same_thread=False)
        mem.execute("CREATE TABLE txt (tid INTEGER PRIMARY KEY, escala TEXT, "
                    + ", ".join(f"{c} TEXT" for c in CAMPOS) + ")")
        mem.executemany(f"INSERT INTO txt VALUES ({', '.join('?' * (len(CAMPOS) + 2))})", filas_txt)
        mem.commit()
        idx: dict = {"ruta": ruta, "mem": mem, "textos": len(filas_txt), "segundos": round(time.time() - t0, 1)}
        for e, (ids, oids, tids, cj) in por.items():
            idx[e] = {"id": np.array(ids, np.int64), "oid": np.array(oids, np.int64),
                      "tid": np.array(tids, np.int32), "caja": np.array(cj, np.float64).reshape(-1, 4)}
        _cache_sel.clear()
        _cache_png.clear()
        _indice = idx
        return idx


def precalentar() -> None:
    """Arma el índice en segundo plano al arrancar el servidor (la 1.ª búsqueda ya no espera)."""
    if listo():
        threading.Thread(target=lambda: _silencio(indice), name="indice-geologia", daemon=True).start()


def _silencio(f) -> None:
    try:
        f()
    except Exception:  # noqa: BLE001
        pass


def _sel(idx: dict, sql: str | None, escala: str) -> np.ndarray:
    """Posiciones (en los arreglos del índice) de los polígonos de la escala que cumplen el filtro SQL."""
    if not sql:
        return np.zeros(0, np.int64)
    k = (idx["ruta"], escala, sql)
    if k in _cache_sel:
        return _cache_sel[k]
    with _candado_mem:
        tids = [r[0] for r in idx["mem"].execute(f"SELECT tid FROM txt WHERE escala = ? AND ({sql})", (escala,))]
    pos = np.nonzero(np.isin(idx[escala]["tid"], np.array(tids, np.int32)))[0] if tids else np.zeros(0, np.int64)
    if len(_cache_sel) > 64:
        _cache_sel.pop(next(iter(_cache_sel)))
    _cache_sel[k] = pos
    return pos


def resolver(fid: str, material: str = "arena_silicea") -> dict:
    """Filtro del mapa a partir de su id (NUNCA se acepta SQL del cliente): «texto:…» o un ítem del catálogo."""
    if fid.startswith("texto:"):
        f = filtro_texto(fid[6:])
    else:
        f = next((x for x in FORMACIONES.get(material, []) if x["id"] == fid), None)
    if not f or not f.get("sql50"):
        raise ValueError("Filtro desconocido.")
    return {"id": f["id"], "nombre": f.get("nombre", ""), "sql50": f["sql50"], "sql100": f.get("sql100")}


# ------------------------------------------------------------------ hojas
def hojas(sql50: str, ruta: str | None = None) -> list[dict]:
    """Hojas 1:50 000 (código INGEMMET, p. ej. «27k4») con cuántos polígonos del filtro tiene cada una."""
    import concesion
    idx = indice(ruta)
    pos = _sel(idx, sql50, "50K")
    cj = idx["50K"]["caja"][pos]
    cuenta: dict[str, int] = {}
    for x0, y0, x1, y1 in cj:
        c = concesion.celda((y0 + y1) / 2, (x0 + x1) / 2)
        if c:
            h = c.split("-")[0]
            cuenta[h] = cuenta.get(h, 0) + 1
    return [{"hoja": h, "poligonos": n} for h, n in sorted(cuenta.items())]


# ------------------------------------------------------------------ colores
def _color_hash(texto: str) -> tuple[int, int, int]:
    """Mismo color estable que scripts/geologia_offline.py para unidades que el renderer oficial no trae."""
    h = int(hashlib.md5(texto.encode("utf-8")).hexdigest()[:6], 16)
    r, gg, b = colorsys.hls_to_rgb((h % 360) / 360, 0.72, 0.55)
    return int(r * 255), int(gg * 255), int(b * 255)


def _hex_rgb(s: str) -> tuple[int, int, int]:
    s = s.lstrip("#")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def _tabla_colores() -> dict:
    """OBJECTID → color de la carta, por escala (datos/geologia_colores.json; lo escribe
    scripts/colores_geologia.py con los MISMOS colores de la copia del APK). Sin el archivo: color por nombre."""
    global _colores
    if _colores is None:
        try:
            with open(COLORES, encoding="utf-8") as f:
                _colores = json.load(f)
        except (OSError, ValueError):
            _colores = {}
    return _colores


def _simbolo50(oid) -> str:
    """Símbolo de la unidad en la 1:50 000 (ETIQUETA; no está en la copia local, sí en datos/geologia_codi.json)."""
    global _codi
    if _codi is None:
        try:
            with open(CODI, encoding="utf-8") as f:
                _codi = json.load(f)
        except (OSError, ValueError):
            _codi = {}
    v = _codi.get(str(oid))
    return str(v[1]).strip() if v and len(v) > 1 and v[1] else ""


# ------------------------------------------------------------------ imagen
def _merc_x(lon):
    return R_TIERRA * np.radians(lon)


def _merc_y(lat):
    return R_TIERRA * np.log(np.tan(np.pi / 4 + np.radians(lat) / 2))


def imagen(fid: str, material: str, oeste: float, sur: float, este: float, norte: float,
           ancho: int, alto: int, ruta: str | None = None) -> bytes:
    """PNG (RGBA) de la vista con los polígonos del filtro: primero la 1:100 000 y encima la 1:50 000."""
    ancho, alto = max(8, min(int(ancho), 2048)), max(8, min(int(alto), 2048))
    f = resolver(fid, material)
    idx = indice(ruta)
    clave = f"{idx['ruta']}|{f['sql50']}|{f.get('sql100')}|{oeste:.5f},{sur:.5f},{este:.5f},{norte:.5f}|{ancho}x{alto}"
    ahora = time.time()
    hit = _cache_png.get(clave)
    if hit and ahora - hit[0] < 3600:
        return hit[1]
    X0, X1 = float(_merc_x(oeste)), float(_merc_x(este))
    Y0, Y1 = float(_merc_y(sur)), float(_merc_y(norte))
    sx, sy = ancho / (X1 - X0), alto / (Y1 - Y0)
    im = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))
    dib = ImageDraw.Draw(im)
    colores = _tabla_colores()
    con = sqlite3.connect(idx["ruta"], timeout=60)
    try:
        for esc, sql in (("100K", f.get("sql100")), ("50K", f["sql50"])):
            pos = _sel(idx, sql, esc)
            if not len(pos):
                continue
            cj = idx[esc]["caja"][pos]
            dentro = (cj[:, 2] >= oeste) & (cj[:, 0] <= este) & (cj[:, 3] >= sur) & (cj[:, 1] <= norte)
            pos, cj = pos[dentro], cj[dentro]
            if not len(pos):
                continue
            # recuadro en píxeles: los chicos van como punto (sin leer su geometría)
            px0, px1 = (_merc_x(cj[:, 0]) - X0) * sx, (_merc_x(cj[:, 2]) - X0) * sx
            py0, py1 = (Y1 - _merc_y(cj[:, 3])) * sy, (Y1 - _merc_y(cj[:, 1])) * sy
            chico = ((px1 - px0) < MIN_PX) & ((py1 - py0) < MIN_PX)
            tabla = colores.get(esc) or {}
            ids = idx[esc]["id"][pos]
            oids = idx[esc]["oid"][pos]
            grandes = [int(i) for i in ids[~chico]]
            nombres = _nombres(con, [int(i) for i in ids[chico]] if not tabla else [], esc)
            alfa = ALFA[esc]
            # puntos: color de la unidad con borde oscuro (3 × 3 de color dentro de 5 × 5)
            for k in np.nonzero(chico)[0]:
                cx, cy = (px0[k] + px1[k]) / 2, (py0[k] + py1[k]) / 2
                col = _color(tabla, oids[k], nombres.get(int(ids[k])))
                dib.rectangle([cx - 2.5, cy - 2.5, cx + 2.5, cy + 2.5], fill=col + (alfa,), outline=BORDE)
            # polígonos: relleno con máscara (respeta los huecos) y luego el contorno
            for k0 in range(0, len(grandes), 500):
                lote = grandes[k0:k0 + 500]
                q = f"SELECT id, oid, attrs, wkb FROM pol WHERE id IN ({','.join('?' * len(lote))})"
                for _pid, oid, attrs, b in con.execute(q, lote):
                    unidad = None if tabla else str(json.loads(attrs).get("UNIDAD") or "")
                    col = _color(tabla, oid, unidad) + (alfa,)
                    _pintar(im, dib, shp_wkb.loads(b), X0, Y1, sx, sy, col)
    finally:
        con.close()
    buf = BytesIO()
    im.save(buf, "PNG", compress_level=3)
    png = buf.getvalue()
    if len(_cache_png) > 200:
        for k in sorted(_cache_png, key=lambda k: _cache_png[k][0])[:60]:
            del _cache_png[k]
    _cache_png[clave] = (ahora, png)
    return png


def _nombres(con: sqlite3.Connection, ids: list[int], esc: str) -> dict[int, str]:
    """UNIDAD de los polígonos (solo para el color por nombre cuando no hay tabla de colores)."""
    out: dict[int, str] = {}
    for k in range(0, len(ids), 500):
        lote = ids[k:k + 500]
        for pid, attrs in con.execute(f"SELECT id, attrs FROM pol WHERE id IN ({','.join('?' * len(lote))})", lote):
            out[pid] = str(json.loads(attrs).get("UNIDAD") or "")
    return out


def _color(tabla: dict, oid, unidad: str | None) -> tuple[int, int, int]:
    c = tabla.get(str(int(oid))) if tabla else None
    return _hex_rgb(c) if c else _color_hash(unidad or str(oid))


def _anillo_px(coords, X0: float, Y1: float, sx: float, sy: float) -> list[tuple[float, float]]:
    a = np.asarray(coords, dtype=np.float64)[:, :2]
    x = (_merc_x(a[:, 0]) - X0) * sx
    y = (Y1 - _merc_y(a[:, 1])) * sy
    p = np.round(np.column_stack([x, y]), 1)
    # sin vértices repetidos al redondear (con el mapa alejado un polígono de 2 000 vértices queda en pocos)
    if len(p) > 3:
        p = p[np.r_[True, np.any(np.abs(np.diff(p, axis=0)) >= 0.5, axis=1)]]
    return [tuple(v) for v in p.tolist()]


def _pintar(im: Image.Image, dib: ImageDraw.ImageDraw, geom, X0, Y1, sx, sy, col) -> None:
    W, H = im.size
    for pol in getattr(geom, "geoms", [geom]):
        if pol.geom_type != "Polygon" or pol.is_empty:
            continue
        ext = _anillo_px(pol.exterior.coords, X0, Y1, sx, sy)
        if len(ext) < 3:
            continue
        huecos = [h for h in (_anillo_px(r.coords, X0, Y1, sx, sy) for r in pol.interiors) if len(h) >= 3]
        xs, ys = [v[0] for v in ext], [v[1] for v in ext]
        bx0, by0 = max(0, int(math.floor(min(xs))) - 1), max(0, int(math.floor(min(ys))) - 1)
        bx1, by1 = min(W, int(math.ceil(max(xs))) + 2), min(H, int(math.ceil(max(ys))) + 2)
        if bx1 <= bx0 or by1 <= by0:
            continue
        if huecos:
            m = Image.new("L", (bx1 - bx0, by1 - by0), 0)
            dm = ImageDraw.Draw(m)
            dm.polygon([(x - bx0, y - by0) for x, y in ext], fill=255)
            for h in huecos:
                dm.polygon([(x - bx0, y - by0) for x, y in h], fill=0)
            im.paste(col, (bx0, by0, bx1, by1), m)
        else:
            dib.polygon(ext, fill=col)
        dib.line(ext + [ext[0]], fill=BORDE, width=1)
        for h in huecos:
            dib.line(h + [h[0]], fill=BORDE, width=1)


# ------------------------------------------------------------------ punto
def _limpio(v) -> str:
    t = str(v if v is not None else "").strip()
    return "" if t.upper() in ("NULL", "<NULL>", "-") else t


def _ficha(esc: str, a: dict, material: str, simbolo: str = "") -> dict:
    t = {k: _limpio(a.get(k)) for k in CAMPOS}
    c = clasificar(material, t) if material in MATERIALES else None
    lectura = None
    if material in lectura_materias.LECTURAS:
        L = lectura_materias.leer(material, {k: v for k, v in t.items() if v})
        if L:
            lectura = {"nivel": L.get("nivel"), "roca": L.get("roca"),
                       "a_favor": list(L.get("favor") or [])[:4], "en_contra": list(L.get("contra") or [])[:4]}
    elif material == "arena_silicea" and c:
        v = vidrio_desc.aptitud(t["DESCRIP"] or t["LITOLOGIA"], t["LITOLOGIA"], t["LITO1"])
        lectura = {"nivel": v["nivel"], "roca": v.get("roca"),
                   "a_favor": list(v.get("a_favor") or [])[:4], "en_contra": list(v.get("en_contra") or [])[:4],
                   "espesor": v.get("espesor")}
    return {
        "escala": esc,
        "unidad": t["UNIDAD"] or t["NAME"] or "—",
        "simbolo": simbolo or (t["NAME"] if esc == "100K" else ""),
        "litologia": t["LITOLOGIA"],
        "descripcion": t["DESCRIP"] or ("" if esc == "100K" else t["NAME"]),
        "rocas": [r for r in (t["LITO1"], t["LITO2"], t["LITO3"]) if r],
        "clase": c[0] if c else None,
        "motivo": c[1] if c else None,
        "lectura": lectura,
    }


def _local_punto(ruta: str, lat: float, lon: float) -> list[tuple[str, int, dict]]:
    con = sqlite3.connect(ruta, timeout=60)
    pt = Point(lon, lat)
    out = []
    try:
        for esc in ESCALAS:
            d = 0.0003       # ≈ 33 m: si el punto cae en un resquicio de la geometría generalizada, la más cercana
            filas = con.execute(
                "SELECT p.oid, p.attrs, p.wkb FROM idx JOIN pol p ON p.id = idx.id WHERE p.escala = ? "
                "AND idx.minx <= ? AND idx.maxx >= ? AND idx.miny <= ? AND idx.maxy >= ?",
                (esc, lon + d, lon - d, lat + d, lat - d)).fetchall()
            cand = [(oid, attrs, shp_wkb.loads(b)) for oid, attrs, b in filas]
            dentro = [(oid, attrs) for oid, attrs, geo in cand if geo.intersects(pt)]
            if not dentro and cand:
                dist, oid, attrs = min((geo.distance(pt), oid, attrs) for oid, attrs, geo in cand)
                dentro = [(oid, attrs)] if dist <= d else []
            out += [(esc, oid, json.loads(attrs)) for oid, attrs in dentro]
    finally:
        con.close()
    return out


def _vivo_punto(lat: float, lon: float) -> tuple[list[tuple[str, int, dict]], list[str]]:
    d = 0.000005     # cuadradito de ~1 m (el servidor simulado de las pruebas solo entiende polígonos)
    anillo = [[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d], [lon - d, lat + d], [lon - d, lat - d]]
    geom = json.dumps({"rings": [anillo], "spatialReference": {"wkid": 4326}})

    def una(esc: str):
        cfg = g.GEOLOGIA[esc]
        r = g._SES.post(f"{g.BASE}/{cfg['servicio']}/MapServer/{cfg['capa']}/query", data={
            "geometry": geom, "geometryType": "esriGeometryPolygon", "spatialRel": "esriSpatialRelIntersects",
            "inSR": 4326, "outFields": "OBJECTID," + cfg["campos"] + (",ETIQUETA" if esc == "50K" else ""),
            "returnGeometry": "false", "f": "json"}, timeout=TIEMPO_VIVO)
        r.raise_for_status()
        j = g._json_de_respuesta(r)
        if isinstance(j, dict) and "error" in j:
            raise RuntimeError(f"ArcGIS: {j['error']}")
        return [(esc, (f.get("attributes") or {}).get("OBJECTID"), f.get("attributes") or {})
                for f in (j.get("features") or [])[:3]]

    res, errores = [], []
    with ThreadPoolExecutor(2) as ex:
        futs = {e: ex.submit(una, e) for e in ESCALAS}
        for e, fu in futs.items():
            try:
                res += fu.result()
            except Exception as err:  # noqa: BLE001
                errores.append(f"{'1:50 000' if e == '50K' else '1:100 000'}: {type(err).__name__}")
    if len(errores) == len(ESCALAS):
        raise SinRespuesta("GEOCATMIN de INGEMMET no respondió (" + "; ".join(errores) + "). "
                           "Vuelve a intentarlo en unos minutos.")
    return res, errores


def en_punto(lat: float, lon: float, material: str = "arena_silicea", ruta: str | None = None) -> dict:
    """Unidades geológicas en el punto (1:50 000 y 1:100 000) con su ficha. «carta» = la que manda ahí
    (la 1:50 000 si cubre el punto; REGLA_CARTA de geocatmin_rmi)."""
    ruta = ruta or RUTA
    avisos: list[str] = []
    if listo(ruta):
        crudo = _local_punto(ruta, lat, lon)
        fuente, fecha = "local", gl._meta("completo_50K", ruta)
    else:
        crudo, err = _vivo_punto(lat, lon)
        fuente, fecha = "geocatmin", None
        if err:
            avisos.append("No respondió " + "; ".join(err) + ".")
    unidades, vistos = [], set()
    for esc, oid, a in crudo:
        simb = _limpio(a.get("ETIQUETA")) or (_simbolo50(oid) if esc == "50K" and fuente == "local" else "")
        u = _ficha(esc, a, material, simb)
        k = (esc, u["unidad"], u["litologia"], u["descripcion"])
        if k not in vistos:
            vistos.add(k)
            unidades.append(u)
    unidades.sort(key=lambda u: ESCALAS.index(u["escala"]))
    carta = "50K" if any(u["escala"] == "50K" for u in unidades) else ("100K" if unidades else None)
    return {"lat": lat, "lon": lon, "material": material, "fuente": fuente, "fecha": fecha,
            "carta": carta, "unidades": unidades, "avisos": avisos}
