"""Geología SIN INTERNET para el APK (pedido del usuario, 08/12/2026: «la geología debe estar descargada»).

Lee la copia local completa (`datos/geologia.sqlite`, 1:50 000 capa 7 y 1:100 000 capa 6) y escribe
`frontend/public/geologia/` = archivos livianos que van DENTRO del APK:

  indice.json                        {fecha, paso, hojas: {"50K": ["ix_iy", ...], "100K": [...]}}
  50K/<ix>_<iy>.json, 100K/...       un archivo por recuadro de 0,5° (= hoja 1:100 000)

Cada archivo: {"u": [[unidad, etiqueta, litologia, descripcion, "#rrggbb", clase], ...],
               "p": [[i_unidad, [anillo, ...]], ...]}   anillos en polilínea de Google (precisión 5).
Un polígono va en todos los recuadros que toca su caja (el mapa no lo duplica: lo identifica por su número).
Geometría simplificada a ~11 m (la carta 1:50 000 tiene ±25 m de precisión). Color = renderer oficial de
GEOCATMIN (50K por CODI, 100K por NAME); el CODI de la 50K no está en la copia local → se baja una vez
(`datos/geologia_codi.json`). Clase = materiales.clasificar("arena_silicea") (capa «Rocas silíceas»).

Uso (desde backend/):  python scripts/geologia_offline.py
"""
import colorsys
import hashlib
import json
import math
import os
import shutil
import sqlite3
import sys
from collections import defaultdict

AQUI = os.path.dirname(os.path.abspath(__file__))
BACK = os.path.dirname(AQUI)
sys.path.insert(0, BACK)

from shapely import wkb  # noqa: E402

import geocatmin_rmi as g  # noqa: E402
import mapa_geologico as mg  # noqa: E402
from materiales import clasificar  # noqa: E402

DB = os.path.join(BACK, "datos", "geologia.sqlite")
CODI = os.path.join(BACK, "datos", "geologia_codi.json")
SALIDA = os.path.join(os.path.dirname(BACK), "frontend", "public", "geologia")
PASO = 0.5
TOL = 0.0001  # ≈ 11 m


def _codi() -> dict[str, list]:
    """OBJECTID → [CODI, ETIQUETA] de la 50K (una sola vez, ~160 consultas sin geometría)."""
    if os.path.exists(CODI):
        return json.load(open(CODI, encoding="utf-8"))
    con = sqlite3.connect(DB)
    oids = [r[0] for r in con.execute("select oid from pol where escala='50K' order by oid")]
    url = f"{g.BASE}/SERV_GEOLOGIA_50K_INTEGRADA/MapServer/7/query"
    out: dict[str, list] = {}
    for k in range(0, len(oids), 1000):
        lote = oids[k:k + 1000]
        j = g._post(url, {"objectIds": ",".join(map(str, lote)), "outFields": "OBJECTID,CODI,ETIQUETA",
                          "returnGeometry": "false", "f": "json"}, 60)
        for f in j.get("features") or []:
            a = f.get("attributes") or {}
            out[str(a.get("OBJECTID"))] = [str(a.get("CODI") or "").strip(), str(a.get("ETIQUETA") or "").strip()]
        print(f"  CODI {k + len(lote)}/{len(oids)}", flush=True)
    json.dump(out, open(CODI, "w", encoding="utf-8"))
    return out


def _polilinea(coords) -> str:
    """Polilínea de Google, precisión 1e-5 (lat, lon)."""
    res, plat, plon = [], 0, 0
    for x, y in coords:
        lat, lon = round(y * 1e5), round(x * 1e5)
        for v in (lat - plat, lon - plon):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 0x20:
                res.append(chr((0x20 | (v & 0x1f)) + 63))
                v >>= 5
            res.append(chr(v + 63))
        plat, plon = lat, lon
    return "".join(res)


def _color_hash(texto: str) -> str:
    """Color estable para unidades que el renderer oficial no trae (pastel, como la carta)."""
    h = int(hashlib.md5(texto.encode("utf-8")).hexdigest()[:6], 16)
    r, gg, b = colorsys.hls_to_rgb((h % 360) / 360, 0.72, 0.55)
    return "#%02x%02x%02x" % (int(r * 255), int(gg * 255), int(b * 255))


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(v) for v in rgb[:3])


def _limpio(v) -> str:
    t = str(v or "").strip()
    return "" if t.upper() in ("NULL", "<NULL>", "-") else t


def main():
    codi = _codi()
    colores = {e: mg.colores(e) for e in ("50K", "100K")}
    con = sqlite3.connect(DB)
    if os.path.isdir(SALIDA):
        shutil.rmtree(SALIDA)
    indice = {"fecha": dict(con.execute("select clave, valor from meta").fetchall()), "paso": PASO, "hojas": {}}
    colores_oid: dict[str, dict[str, str]] = {}    # OBJECTID → color, para la capa de búsqueda de la laptop
    for escala in ("50K", "100K"):
        colores_oid[escala] = {}
        os.makedirs(os.path.join(SALIDA, escala))
        unidades: dict[tuple, int] = {}
        lista_u: list[list] = []
        hojas: dict[str, list] = defaultdict(list)
        n = vert = 0
        for oid, attrs, blob in con.execute("select oid, attrs, wkb from pol where escala=?", (escala,)):
            geom = wkb.loads(blob)
            s = geom.simplify(TOL, preserve_topology=True)
            if s.is_empty:
                continue
            a = json.loads(attrs)
            if escala == "50K":
                cd, etq = codi.get(str(oid), ["", ""])
                col = colores[escala].get(cd)
            else:
                etq = _limpio(a.get("NAME"))
                col = colores[escala].get(etq)
            unidad = _limpio(a.get("UNIDAD")) or etq
            lito, desc = _limpio(a.get("LITOLOGIA")), _limpio(a.get("DESCRIP"))
            color = _hex(col) if col else _color_hash(unidad)
            colores_oid[escala][str(oid)] = color
            textos = {k: _limpio(a.get(k)) for k in ("UNIDAD", "LITOLOGIA", "DESCRIP", "NAME", "LITO1", "LITO2", "LITO3")}
            c = clasificar("arena_silicea", textos)
            clase = c[0] if c else ""
            clave = (unidad, etq, lito, desc, color, clase)
            iu = unidades.get(clave)
            if iu is None:
                iu = unidades[clave] = len(lista_u)
                lista_u.append(list(clave))
            anillos = []
            for p in getattr(s, "geoms", [s]):
                if p.geom_type != "Polygon":
                    continue
                anillos.append([_polilinea(p.exterior.coords)] + [_polilinea(r.coords) for r in p.interiors])
                vert += len(p.exterior.coords) + sum(len(r.coords) for r in p.interiors)
            if not anillos:
                continue
            x0, y0, x1, y1 = s.bounds
            for ix in range(math.floor(x0 / PASO), math.floor(x1 / PASO) + 1):
                for iy in range(math.floor(y0 / PASO), math.floor(y1 / PASO) + 1):
                    hojas[f"{ix}_{iy}"].append((oid, iu, anillos))
            n += 1
            if n % 20000 == 0:
                print(f"  {escala} {n} polígonos · {vert:,} vértices", flush=True)
        total = 0
        for h, pols in hojas.items():
            usados = sorted({iu for _, iu, _ in pols})
            remap = {iu: k for k, iu in enumerate(usados)}
            datos = {"u": [lista_u[iu] for iu in usados],
                     "p": [[oid, remap[iu], an] for oid, iu, an in pols]}
            ruta = os.path.join(SALIDA, escala, f"{h}.json")
            with open(ruta, "w", encoding="utf-8") as f:
                json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
            total += os.path.getsize(ruta)
        indice["hojas"][escala] = sorted(hojas)
        print(f"{escala}: {n} polígonos, {vert:,} vértices, {len(hojas)} archivos, {total / 1e6:.1f} MB", flush=True)
    with open(os.path.join(SALIDA, "indice.json"), "w", encoding="utf-8") as f:
        json.dump(indice, f, ensure_ascii=False)
    # mismos colores para la capa de búsqueda de la laptop (geologia_texto.imagen; ver scripts/colores_geologia.py)
    with open(os.path.join(BACK, "datos", "geologia_colores.json"), "w", encoding="utf-8") as f:
        json.dump(colores_oid, f, separators=(",", ":"))



def limites():
    """Departamentos y provincias (geoBoundaries, CC BY 4.0) simplificados: fondo del mapa sin internet."""
    from shapely.geometry import mapping, shape
    from laminas import _arreglar, _nombre_dep
    feats = []
    for nivel, tol in (("ADM1", 0.004), ("ADM2", 0.003)):
        d = json.load(open(os.path.join(BACK, "datos", "limites", f"PER_{nivel}.geojson"), encoding="utf-8"))
        for f in d["features"]:
            s = shape(f["geometry"]).simplify(tol, preserve_topology=True)
            nombre = _arreglar(f["properties"].get("shapeName", ""))
            if nivel == "ADM1":
                nombre = _nombre_dep(nombre)
            gj = mapping(s)
            redondear = lambda c: [redondear(x) for x in c] if isinstance(c[0], (list, tuple)) else [round(c[0], 4), round(c[1], 4)]
            feats.append({"type": "Feature", "properties": {"n": nombre, "nivel": 1 if nivel == "ADM1" else 2},
                          "geometry": {"type": gj["type"], "coordinates": redondear(gj["coordinates"])}})
    os.makedirs(SALIDA, exist_ok=True)
    with open(os.path.join(SALIDA, "limites.json"), "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": feats}, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    if "--limites" in sys.argv:
        limites()
    else:
        main()
        limites()
