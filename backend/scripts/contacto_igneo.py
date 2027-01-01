"""Carbonatos con roca ígnea MÁS JOVEN alrededor, en todo el Perú (31/12/2026): posible dolomitización o mármol/skarn de
contacto. Ver backend/contacto.py (lo que lee la app) para el criterio.

- Tipo, código y edad de CADA polígono 1:50 000 = GEOCATMIN SERV_GEOLOGIA_50K_INTEGRADA/7 por OBJECTID
  (datos/geologia_edades.json, gitignore). Se bajan solo los que faltan (1 000 por pedido, con pausa, validando que la
  UNIDAD coincida con la copia local); `--bajar` los renueva todos; `--desde archivo.json` los toma de una descarga
  anterior ({OBJECTID: {campo: valor}}). La 1:100 000 se usa solo donde no hay hoja 1:50 000 (edad = la de su código).
- Clasificación = perfil.clasificar (la del perfil geológico): carbonato = trama caliza/dolomía/mármol (no depósitos);
  ígnea = intrusivo, subvolcánico o volcánico (roca principal volcánica: un conglomerado con clastos de andesita no lo es).
- Relación de edad (contacto.relacion): la ígnea más antigua que el carbonato se descarta (se lista aparte).
- Aureola = carbonato a ≤ 1 km de una ígnea más joven; se buscan ígneas a ≤ 3 km (≤ 100 m = en contacto). Las
  distancias de cada cuadrícula se miden desde el pedazo de carbonato que está DENTRO de ella.

Salidas (se publican): datos/contacto_igneo.json y datos/contacto_zonas.json.
Uso (desde backend/): venv/Scripts/python scripts/contacto_igneo.py [--bajar] [--desde archivo.json]   (~5–10 min)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sqlite3
import statistics
import sys
import time
from collections import defaultdict
from datetime import date

BACK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACK)

import shapely  # noqa: E402
from shapely import STRtree, wkb  # noqa: E402
from shapely.geometry import Point, box  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

import concesion  # noqa: E402
import contacto  # noqa: E402
import perfil  # noqa: E402

DB = os.path.join(BACK, "datos", "geologia.sqlite")
EDADES = os.path.join(BACK, "datos", "geologia_edades.json")
QUIMICA = os.path.join(BACK, "datos", "quimica_materias.json")
CAMPOS = ["ETIQUETA", "TIPO_UNIDAD", "CTG_UNIDAD", "MODO_EMPLA", "E_MIN_MA", "E_MAX_MA", "GRADO_META", "TIPO_META"]
PLAT, PLON = -13.0808, -76.3877
KMG = 109.5                          # km por grado (para distancias cortas)
AUREOLA = contacto.AUREOLA_M / 1000 / KMG
VECINOS = contacto.VECINOS_M / 1000 / KMG
LADO = 0.125                         # cuadrícula 1:25 000
RE_META = re.compile(r"marmoliz|m[aá]rmol|recristaliz|metamorf|skarn|silicif|cornean|hornfels|dolomitiz|hidroterm", re.I)
RE_DOLO = re.compile(r"dolom", re.I)
PUCARA = re.compile(r"pucar|chambar|condorsinga|aramachay", re.I)
SIN_TIPO = {"", "sin denominacion", "nan", "<null>", "none"}
IGNEAS = ("intrusivo", "subvolcanico", "volcanico")


SIN_NOMBRE = re.compile(r"^(sin denominaci|unidad sin nombre|sin nombre)", re.I)


def clave_ign(i: dict) -> tuple:
    """La unidad con nombre junta sus facies (Ks-t1-tn,di · Ks-t1-gd,tn = S.U. Tiabaya); las «Sin denominación» son
    cuerpos distintos: van por su código."""
    if SIN_NOMBRE.search(i["nombre"] or ""):
        return (i["nombre"], i["codigo"], i["k"])
    return (i["nombre"], i["k"])


def log(*a):
    print(*a, flush=True)


def km_planta(la, lo):
    p1, p2 = math.radians(PLAT), math.radians(la)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lo - PLON) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def ha(g) -> float:
    if g is None or g.is_empty:
        return 0.0
    return g.area * 110.6 * 111.32 * math.cos(math.radians(g.centroid.y)) * 100


def caja(ix, iy):
    return box(-81.5 + ix * LADO, -(iy + 1) * LADO, -81.5 + (ix + 1) * LADO, -iy * LADO)


def celdas_de(b):
    minx, miny, maxx, maxy = b
    for ix in range(math.floor((minx + 81.5) / LADO), math.floor((maxx + 81.5) / LADO) + 1):
        for iy in range(math.floor(-maxy / LADO), math.floor(-miny / LADO) + 1):
            yield ix, iy


_codigos = {}


def codigo(k):
    if k not in _codigos:
        ix, iy = k
        _codigos[k] = concesion.celda(-(iy + 0.5) * LADO, -81.5 + (ix + 0.5) * LADO)
    return _codigos[k]


def valida(g):
    if g is None or g.is_empty:
        return None
    if not g.is_valid:
        g = shapely.make_valid(g)
        g = unary_union([p for p in getattr(g, "geoms", [g]) if p.geom_type in ("Polygon", "MultiPolygon")]) \
            if g.geom_type == "GeometryCollection" else g
    return None if g.is_empty else g


def corte(a, b):
    try:
        return a.intersection(b)
    except shapely.errors.GEOSException:
        return valida(a).intersection(valida(b))


# ---------------------------------------------------------------- edades de GEOCATMIN por OBJECTID
def bajar_edades(locales: dict, todas: bool) -> dict:
    import geocatmin_rmi as G
    previo = {}
    if os.path.exists(EDADES) and not todas:
        previo = json.load(open(EDADES, encoding="utf-8")).get("oid") or {}
    faltan = sorted(int(o) for o in locales if str(o) not in previo)
    log(f"edades de la 1:50 000: {len(previo)} guardadas, {len(faltan)} por bajar de GEOCATMIN")
    url = f"{G.BASE}/SERV_GEOLOGIA_50K_INTEGRADA/MapServer/7/query"
    malos, t0 = 0, time.time()
    for k in range(0, len(faltan), 1000):
        lote = faltan[k:k + 1000]
        datos = {"where": "1=1", "objectIds": ",".join(map(str, lote)), "outFields": "OBJECTID,UNIDAD," + ",".join(CAMPOS),
                 "returnGeometry": "false", "f": "json"}
        d = {"features": []}
        for intento in range(4):
            try:
                r = G._SES.post(url, data=datos, timeout=120)
                d = G._json_de_respuesta(r)
                if "error" in d:
                    raise RuntimeError(d["error"])
                break
            except Exception as ex:  # noqa: BLE001
                if intento == 3:
                    log(f"  lote {k}: no respondió ({ex}); se reintentará en la próxima corrida")
                    d = {"features": []}
                time.sleep(6)
        for f in d.get("features") or []:
            a = {kk.upper(): v for kk, v in (f.get("attributes") or {}).items()}
            oid = int(a.get("OBJECTID") or -1)
            if oid not in locales or (a.get("UNIDAD") or "").strip() != locales[oid]:
                malos += 1          # otro OBJECTID (servidor de respaldo, o la copia local está desactualizada)
                continue
            previo[str(oid)] = [a.get(c) for c in CAMPOS]
        if (k // 1000) % 20 == 0:
            log(f"  {k + len(lote)}/{len(faltan)} · {time.time() - t0:.0f} s")
        time.sleep(0.6)
    if faltan:
        tmp = EDADES + ".tmp"
        json.dump({"fecha": date.today().isoformat(), "campos": CAMPOS, "oid": previo}, open(tmp, "w", encoding="utf-8"))
        os.replace(tmp, EDADES)
        log(f"  {len(previo)} con edad ({malos} descartados por no coincidir) en {time.time() - t0:.0f} s")
    return previo


def importar(ruta: str) -> None:
    viejo = json.load(open(ruta, encoding="utf-8"))
    oid = {str(k): [v.get(c) for c in CAMPOS] for k, v in viejo.items()}
    json.dump({"fecha": date.today().isoformat(), "campos": CAMPOS, "oid": oid}, open(EDADES, "w", encoding="utf-8"))
    log(f"importados {len(oid)} polígonos de {ruta}")


# ---------------------------------------------------------------- clasificación
def clasif(a: dict, esc: str, atr: list | None) -> dict:
    a2 = dict(a)
    if atr:
        for k, v in zip(CAMPOS, atr):
            if v is not None and str(v).strip() not in ("", "<Null>", "nan"):
                a2[k] = v
    tu = perfil._norm(str(a2.get("TIPO_UNIDAD") or ""))
    if tu in SIN_TIPO:
        a2.pop("TIPO_UNIDAD", None)
    elif tu.startswith(("hipabis", "dique")):
        a2["TIPO_UNIDAD"] = "Subvolcánica"
    texto = " ".join(str(a.get(x) or "") for x in ("LITOLOGIA", "DESCRIP", "LITO1", "LITO2", "LITO3"))
    if (str(a2.get("ETIQUETA") or "").strip() == "Ah" or (a.get("UNIDAD") or "").startswith("Alteraci")
            or (re.search(r"alteraci[oó]n hidroter?m|brecha hidroterm", texto, re.I) and not a.get("LITO1"))):
        return {"k": "alteracion", "emin": None, "emax": None, "nombre": "Alteración hidrotermal", "codigo": "Ah"}
    c = perfil.clasificar(a2, esc)
    tipo, trama = c["tipo"], c["trama"]
    prim = next((x for x in (perfil._primera(perfil._norm(str(a.get(k) or "")), perfil._ROCAS)
                             for k in ("LITO1", "LITOLOGIA", "DESCRIP") if a.get(k)) if x), None)
    tu = perfil._norm(str(a2.get("TIPO_UNIDAD") or ""))
    if tipo in ("intrusivo", "subvolcanico"):
        k = tipo
    elif trama == "caliza" and tipo != "cobertura":
        k = "carbonato"
    elif tipo == "volcanico" and trama == "volcanico" and prim in (None, "volcanica", "subvolcanica"):
        k = "volcanico"
    elif tipo == "cobertura" and prim == "volcanica" and (tu.startswith("volc") or "volc" in perfil._norm(str(a2.get("MODO_EMPLA") or ""))):
        k = "volcanico"
    else:
        k = "otro"
    out = {"k": k, "emin": c["emin"], "emax": c["emax"], "nombre": c["nombre"], "codigo": c["codigo"]}
    if k in IGNEAS:
        r = str(a.get("LITO1") or "").strip()
        out["roca"] = r[:1].upper() + r[1:].lower() if 2 < len(r) <= 40 else ""
    if k == "carbonato":
        out["huellas"] = sorted({m.group(0).lower().replace("á", "a") for m in RE_META.finditer(texto)})
        out["dolomia"] = bool(RE_DOLO.search(texto))
        out["pucara"] = bool(PUCARA.search(c["nombre"] or ""))
    return out


# ---------------------------------------------------------------- polilínea de Google (como scripts/geologia_offline.py)
def polilinea(coords) -> str:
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


def anillos(g):
    g = g.simplify(0.0003, preserve_topology=True)
    out = []
    for p in getattr(g, "geoms", [g]):
        if p.geom_type != "Polygon" or p.is_empty or ha(p) < 0.5:
            continue
        out.append([polilinea(p.exterior.coords)] + [polilinea(r.coords) for r in p.interiors if len(r.coords) >= 4])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bajar", action="store_true", help="renovar TODAS las edades de GEOCATMIN")
    ap.add_argument("--desde", help="importar las edades de una descarga anterior")
    ap.add_argument("--sin-red", action="store_true", help="no consultar GEOCATMIN (usar solo las edades guardadas)")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.time()
    if args.desde:
        importar(args.desde)
    con = sqlite3.connect(DB)
    locales = {int(o): (json.loads(a).get("UNIDAD") or "").strip()
               for o, a in con.execute("SELECT oid, attrs FROM pol WHERE escala = '50K'")}
    if args.sin_red:
        edades = (json.load(open(EDADES, encoding="utf-8")).get("oid") or {}) if os.path.exists(EDADES) else {}
    else:
        edades = bajar_edades(locales, args.bajar)
    log(f"{len(locales)} polígonos 1:50 000, {len(edades)} con edad de GEOCATMIN ({time.time() - t0:.0f} s)")

    # 1) la 1:50 000: cobertura por cuadrícula y polígonos que interesan
    cobertura = defaultdict(float)
    carb, ign, alt = [], [], []
    n = 0
    for oid, attrs, g in con.execute("SELECT oid, attrs, wkb FROM pol WHERE escala = '50K'"):
        geo = wkb.loads(g)
        if geo.is_empty:
            continue
        ks = list(celdas_de(geo.bounds))
        if len(ks) == 1:
            cobertura[ks[0]] += ha(geo)
        else:
            for k in ks:
                cj = caja(*k)
                if geo.intersects(cj):
                    cobertura[k] += ha(corte(geo, cj))
        c = clasif(json.loads(attrs), "50K", edades.get(str(oid)))
        if c["k"] in ("carbonato", "alteracion") + IGNEAS:
            c["g"], c["esc"] = valida(geo), "50K"
            if c["g"] is not None:
                {"carbonato": carb, "alteracion": alt}.get(c["k"], ign).append(c)
        n += 1
        if n % 40000 == 0:
            log(f"  1:50 000: {n} ({time.time() - t0:.0f} s)")
    log(f"1:50 000: {len(carb)} carbonatos · {len(ign)} ígneas · {len(alt)} alteraciones ({time.time() - t0:.0f} s)")

    # 2) la 1:100 000 solo en lo que la 1:50 000 no cubre
    huecos = {}

    def hueco(k):
        if k in huecos:
            return huecos[k]
        cj = caja(*k)
        total = ha(cj)
        cub = cobertura.get(k, 0.0)
        if cub < max(0.5, 0.01 * total):
            h = cj
        elif cub >= 0.95 * total:
            h = None
        else:
            x0, y0, x1, y1 = cj.bounds
            piezas = [valida(wkb.loads(w)) for (w,) in con.execute(
                "SELECT p.wkb FROM pol p JOIN idx i ON i.id = p.id WHERE +p.escala = '50K' AND i.maxx >= ? AND i.minx <= ? "
                "AND i.maxy >= ? AND i.miny <= ?", (x0, x1, y0, y1))]
            h = cj.difference(unary_union([corte(p, cj) for p in piezas if p is not None]))
            h = h.buffer(-0.002).buffer(0.002).intersection(cj)     # sin las franjas finas entre hojas o en la costa
            if h.is_empty or ha(h) < 1 or h.area < 0.01 * cj.area:
                h = None
        huecos[k] = h
        return h

    n100 = 0
    for oid, attrs, g in con.execute("SELECT oid, attrs, wkb FROM pol WHERE escala = '100K'"):
        c = clasif(json.loads(attrs), "100K", None)
        if c["k"] not in ("carbonato", "alteracion") + IGNEAS:
            continue
        geo = valida(wkb.loads(g))
        if geo is None:
            continue
        piezas = []
        for k in celdas_de(geo.bounds):
            h = hueco(k)
            if h is not None and geo.intersects(h):
                piezas.append(corte(geo, h))
        if not piezas:
            continue
        pz = unary_union(piezas).buffer(-0.0003).buffer(0.0003)
        if pz.is_empty or ha(pz) < 1:
            continue
        c["g"], c["esc"] = pz, "100K"
        {"carbonato": carb, "alteracion": alt}.get(c["k"], ign).append(c)
        n100 += 1
    log(f"1:100 000 en los huecos: {n100} polígonos ({sum(1 for h in huecos.values() if h is not None)} cuadrículas sin "
        f"1:50 000) · total {len(carb)} carbonatos, {len(ign)} ígneas ({time.time() - t0:.0f} s)")

    arbol = STRtree([i["g"] for i in ign])
    arbol_alt = STRtree([x["g"] for x in alt]) if alt else None
    tabla_carb, tabla_ign = {}, {}

    def idx_carb(c):
        clave = (c["nombre"], c["codigo"], c["emin"], c["emax"], c["esc"])
        return tabla_carb.setdefault(clave, len(tabla_carb))

    def idx_ign(i):
        clave = (i["nombre"], i["codigo"], i["k"], i["emin"], i["emax"], i.get("roca") or "")
        return tabla_ign.setdefault(clave, len(tabla_ign))

    # 3) cada polígono carbonatado
    celdas = defaultdict(dict)        # (ix, iy) -> nombre de la unidad -> acumulado
    zonas = []
    for nc, c in enumerate(carb):
        g = c["g"]
        mx, my, Mx, My = g.bounds
        marco = box(mx - 0.012, my - 0.012, Mx + 0.012, My + 0.012)
        vec, cand = [], {k: [] for k in contacto.CLASES}
        for j in arbol.query(g, predicate="dwithin", distance=VECINOS):
            i = ign[int(j)]
            rel = contacto.relacion(c["emin"], c["emax"], i["emin"], i["emax"])
            if i["k"] in ("intrusivo", "subvolcanico"):
                clase = {"joven": "seg", "posible": "pos", "antiguo": "ant"}.get(rel)
            else:
                clase = "vol" if rel == "joven" else None
            if clase is None:
                continue
            d = g.distance(i["g"])
            vec.append((int(j), clase, d))
            if d <= AUREOLA and clase != "ant":
                cand[clase].append(corte(i["g"], marco))
        zc = {}
        for k in contacto.CLASES:
            if cand[k]:
                zc[k] = corte(g, unary_union(cand[k]).buffer(AUREOLA, 8))
        if "seg" in zc and "pos" in zc:
            zc["pos"] = zc["pos"].difference(zc["seg"])
        if "vol" in zc:
            for o in ("seg", "pos"):
                if o in zc:
                    zc["vol"] = zc["vol"].difference(zc[o])
        za = None
        if arbol_alt is not None:
            ja = [int(j) for j in arbol_alt.query(g, predicate="dwithin", distance=AUREOLA)]
            if ja:
                za = corte(g, unary_union([corte(alt[j]["g"], marco) for j in ja]).buffer(AUREOLA, 8))
        ks = [k for k in celdas_de(g.bounds) if g.intersects(caja(*k))]
        for k in ks:
            pz = g if len(ks) == 1 else corte(g, caja(*k))
            h = ha(pz)
            if h < 0.2:
                continue
            u = celdas[k].setdefault(c["nombre"], {"unidad": c["nombre"], "codigos": set(), "emin": None, "emax": None,
                                                   "ha": 0.0, "aureola": {x: 0.0 for x in contacto.CLASES},
                                                   "alteracion_ha": 0.0, "ign": {}, "huellas": set(), "dolomia_ha": 0.0,
                                                   "pucara": False, "escalas": set()})
            u["ha"] += h
            if c["codigo"]:
                u["codigos"].add(c["codigo"])
            u["escalas"].add(c["esc"])
            if c["emin"] is not None:
                u["emin"] = c["emin"] if u["emin"] is None else min(u["emin"], c["emin"])
                u["emax"] = c["emax"] if u["emax"] is None else max(u["emax"], c["emax"])
            u["huellas"].update(c["huellas"])
            u["dolomia_ha"] += h if c["dolomia"] else 0
            u["pucara"] = u["pucara"] or c["pucara"]
            cj = caja(*k)
            for x, z in zc.items():
                if z is not None and not z.is_empty:
                    u["aureola"][x] += ha(z if len(ks) == 1 else corte(z, cj))
            if za is not None and not za.is_empty:
                u["alteracion_ha"] += ha(za if len(ks) == 1 else corte(za, cj))
            for j, clase, d in vec:
                dp = d if len(ks) == 1 else pz.distance(ign[j]["g"])
                if dp > VECINOS:
                    continue
                i = ign[j]
                clave = (*clave_ign(i), clase)          # la misma unidad puede ser «más joven» en un cuerpo y «posible» en otro
                prev = u["ign"].get(clave)
                if prev is None:
                    u["ign"][clave] = [dp, clase, j, {i["codigo"]}, i["emin"], i["emax"]]
                    continue
                if dp < prev[0]:
                    prev[0], prev[2] = dp, j
                prev[3].add(i["codigo"])
                if i["emin"] is not None:
                    prev[4] = i["emin"] if prev[4] is None else min(prev[4], i["emin"])
                    prev[5] = i["emax"] if prev[5] is None else max(prev[5], i["emax"])
        # zonas para el mapa (una por polígono y clase)
        for x, z in zc.items():
            if z is None or z.is_empty or ha(z) < 1:
                continue
            ig = sorted(((j, round(d * KMG * 1000 / 10) * 10) for j, cl, d in vec if cl == x and d <= AUREOLA), key=lambda t: t[1])
            vistos, lista = set(), []
            for j, m in ig:
                if clave_ign(ign[j]) not in vistos:
                    vistos.add(clave_ign(ign[j]))
                    lista.append([idx_ign(ign[j]), m])
            g_an = anillos(z)
            if not g_an:
                continue
            b = z.bounds
            zonas.append({"t": x, "b": [round(b[0], 4), round(b[1], 4), round(b[2], 4), round(b[3], 4)], "c": idx_carb(c),
                          "i": lista[:3], "ha": round(ha(z), 1), "g": g_an})
        if nc and nc % 3000 == 0:
            log(f"  {nc}/{len(carb)} carbonatos ({time.time() - t0:.0f} s)")
    log(f"carbonatos analizados: {len(carb)} · zonas de aureola {len(zonas)} ({time.time() - t0:.0f} s)")

    # 4) hierro de las dolomías según la distancia a un intrusivo más joven (química de quimica_materias.json)
    arbol_c = STRtree([c["g"] for c in carb])
    bandas = {"≤ 1 km": [], "1 – 3 km": [], "3 – 10 km": [], "> 10 km": []}
    vistos = set()
    qm = json.load(open(QUIMICA, encoding="utf-8")) if os.path.exists(QUIMICA) else {}
    for mat in ("caliza", "dolomita"):
        for m in qm.get(mat, []):
            if m.get("lat") is None or m.get("MgO") is None or (m.get("MgO") or 0) < 15:
                continue
            clave = (round(m["lat"], 4), round(m["lon"], 4), m.get("MgO"))
            if clave in vistos:
                continue
            vistos.add(clave)
            pt = Point(m["lon"], m["lat"])
            cand = arbol_c.query(pt, predicate="dwithin", distance=0.5 / KMG)
            if len(cand) == 0:
                continue
            hc = min((carb[int(j)] for j in cand), key=lambda c: c["g"].distance(pt))
            dist = None
            for j in arbol.query(pt, predicate="dwithin", distance=10 / KMG):
                i = ign[int(j)]
                if i["k"] in ("intrusivo", "subvolcanico") and contacto.relacion(hc["emin"], hc["emax"], i["emin"], i["emax"]) in ("joven", "posible"):
                    dd = pt.distance(i["g"]) * KMG
                    dist = dd if dist is None else min(dist, dd)
            b = "≤ 1 km" if dist is not None and dist <= 1 else "1 – 3 km" if dist is not None and dist <= 3 else \
                "3 – 10 km" if dist is not None else "> 10 km"
            bandas[b].append((m.get("Fe2O3"), hc["pucara"]))
    hierro = []
    for b, v in bandas.items():
        fe = [x for x, _ in v if x is not None]
        hierro.append({"banda": b, "dolomias": len(v), "fe2o3_mediana": round(statistics.median(fe), 2) if fe else None,
                       "fe2o3_hasta_030": sum(1 for x in fe if x <= 0.30), "pucara": sum(1 for _, p in v if p)})
    log("hierro de las dolomías (MgO ≥ 15 %) según la distancia a un intrusivo más joven:")
    for h in hierro:
        log(f"  {h['banda']:9}: {h['dolomias']:3} · Fe2O3 mediana {h['fe2o3_mediana']} · ≤ 0,30 %: {h['fe2o3_hasta_030']}")

    # 5) salidas
    tabla_c = [list(k) for k, _ in sorted(tabla_carb.items(), key=lambda kv: kv[1])]
    tabla_i = [list(k) for k, _ in sorted(tabla_ign.items(), key=lambda kv: kv[1])]
    salida = {}
    for k, us in celdas.items():
        cod = codigo(k)
        if not cod:
            continue
        lista = []
        for u in us.values():
            if u["ha"] < 0.5:
                continue
            igs = []
            for (dp, clase, j, cods, emin, emax) in u["ign"].values():
                i = ign[j]
                cods = sorted(x for x in cods if x)
                igs.append({"unidad": i["nombre"], "codigo": ", ".join(cods[:3]) + (" …" if len(cods) > 3 else ""), "tipo": i["k"],
                            "roca": i.get("roca") or "", "edad": [emin, emax],
                            "relacion": {"seg": "joven", "vol": "joven", "pos": "posible", "ant": "antiguo"}[clase],
                            "clase": clase, "m": round(dp * KMG * 1000 / 10) * 10, "escala": i["esc"]})
            igs.sort(key=lambda i: ({"seg": 0, "pos": 1, "vol": 2, "ant": 3}[i["clase"]], i["m"]))
            jovenes = [i for i in igs if i["clase"] != "ant"][:4]
            antiguas = [i for i in igs if i["clase"] == "ant" and i["m"] <= contacto.AUREOLA_M][:2]
            for i in antiguas:
                i.pop("clase", None)
            lista.append({"unidad": u["unidad"], "codigo": ", ".join(sorted(u["codigos"])),
                          "edad": [u["emin"], u["emax"]] if u["emin"] is not None else None, "ha": round(u["ha"], 1),
                          "aureola": {x: round(v, 1) for x, v in u["aureola"].items()},
                          "alteracion_ha": round(u["alteracion_ha"], 1), "igneas": jovenes, "antiguas": antiguas,
                          "huellas": sorted(u["huellas"]), "dolomia_carta": u["dolomia_ha"] >= 0.5 * u["ha"],
                          "pucara": u["pucara"], "escala": "/".join(sorted(u["escalas"]))})
        if not lista or sum(u["ha"] for u in lista) < contacto.MIN_HA:
            continue
        lista.sort(key=lambda u: (-(u["aureola"]["seg"] + u["aureola"]["pos"]), -u["aureola"]["vol"], -u["ha"]))
        aur = {x: round(sum(u["aureola"][x] for u in lista), 1) for x in contacto.CLASES}
        cat = next((contacto.CATEGORIA[x] for x in contacto.CLASES if aur[x] >= contacto.MIN_HA), "")
        la, lo = -(k[1] + 0.5) * LADO, -81.5 + (k[0] + 0.5) * LADO
        salida[cod] = {"carbonato_ha": round(sum(u["ha"] for u in lista), 1), "aureola_ha": aur,
                       "alteracion_ha": round(sum(u["alteracion_ha"] for u in lista), 1), "categoria": cat,
                       "km_planta": round(km_planta(la, lo)), "unidades": lista[:8]}
    metodo = {"aureola_m": contacto.AUREOLA_M, "vecinos_m": contacto.VECINOS_M, "contacto_m": contacto.CONTACTO_M,
              "min_ha": contacto.MIN_HA, "edades": f"GEOCATMIN SERV_GEOLOGIA_50K_INTEGRADA/7 ({len(edades)} polígonos)",
              "hierro_dolomias": hierro}
    hoy = date.today().isoformat()
    for ruta, datos in ((os.path.join(BACK, "datos", "contacto_igneo.json"), {"version": 1, "fecha": hoy, "metodo": metodo, "celdas": salida}),
                        (os.path.join(BACK, "datos", "contacto_zonas.json"), {"version": 1, "fecha": hoy, "carb": tabla_c, "ign": tabla_i, "zonas": zonas})):
        tmp = ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(datos, fh, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, ruta)
        log(f"{ruta}: {os.path.getsize(ruta) / 1e6:.1f} MB")
    cuenta = defaultdict(int)
    for v in salida.values():
        cuenta[v["categoria"] or "—"] += 1
    log(f"{len(salida)} cuadrículas con carbonato: " + " · ".join(f"{k} {v}" for k, v in sorted(cuenta.items())) +
        f" ({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
