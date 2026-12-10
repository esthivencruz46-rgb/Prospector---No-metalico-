"""CENSO POR MATERIA PRIMA (09/12/2026, pedido del usuario: ranking de dolomita y feldespatos con la carta 1:50 000 y
el detalle de los boletines, también en la app). Para DOLOMITA (con mármol), FELDESPATO POTÁSICO y FELDESPATO SÓDICO:

  1. GEOLOGÍA (datos/geologia.sqlite): cada polígono que nombra la roca se califica con lectura_materias (aptitud para
     vidrio por la descripción) y se reparte por cuadrícula 1:25 000 con la regla de cartas de la app (la 1:50 000 donde
     existe la hoja; la 1:100 000 solo donde no hay 1:50 000).
  2. BOLETINES (datos/biblioteca.sqlite): para cada unidad, en los boletines cuyo polígono cubre la cuadrícula, páginas
     que la nombran, mejor cita para ESA materia prima, párrafos por nivel, óxidos citados (MgO, K2O, Na2O…) y
     estratigrafía (evidencia_bib.evidencia con lectura_materias.aptitud).
  3. QUÍMICA (datos/quimica_materias.json, muestras de INGEMMET y tablas de los boletines): grado para vidrio a ≤ 10 km.
  4. CATASTRO (datos/libres_materias.json, consultado en vivo con geocatmin_rmi.buscar en las P1/P2 y las ≤ 150 km).
Prioridad: P1 = química de grado vidrio/apta cerca · P2 = química «casi/prometedora», o carta alta/media, o un boletín
que describe la roca alta/media en esa unidad · P3 = el resto. Dentro de cada prioridad, por distancia a la planta.
Salida: datos/censo_materias.json (va a Render). Uso (desde backend/): python scripts/censo_materias.py  (~5–10 min)"""
import collections
import json
import math
import sqlite3
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
from shapely import wkb  # noqa: E402
from shapely.geometry import Point, box  # noqa: E402

import biblioteca as b  # noqa: E402
import concesion as C  # noqa: E402
import evidencia_bib as eb  # noqa: E402
import lectura_materias as L  # noqa: E402

DATOS = AQUI / "datos"
SALIDA = DATOS / "censo_materias.json"
FAB = (-13.0808, -76.3877)
ALF = "abcdefghijklmnñopqrstuvxyz"
FILTRO = ["olom", "rmol", "egmat", "plit", "ienit", "efel", "lbit", "ranit", "rcos", "rtosa", "icroclin",
          "otásico", "otasico", "rondhj", "lagiogran", "FPsK", "onalit"]
ORD = {"alta": 0, "media": 1, "baja": 2, "no": 3}
NIV = {"alta": 3, "media": 2, "baja": 1, "no": 0}
RADIO = 10
GRADO_D = {"vidrio": 3, "casi": 2, "dolomítica": 1}
GRADO_F = {"apta con beneficio": 3, "prometedora (tipo aplita)": 2, "regular (beneficio fuerte)": 1}


def km(a, b_, c, d):
    r = math.radians
    return 6371 * 2 * math.asin(math.sqrt(math.sin(r(c - a) / 2) ** 2 + math.cos(r(a)) * math.cos(r(c)) * math.sin(r(d - b_) / 2) ** 2))


def limites(codigo):
    hoja, q25 = codigo.split("-")
    i = 0
    while hoja[i].isdigit():
        i += 1
    fila, letra, n50 = int(hoja[:i]), hoja[i], int(hoja[i + 1:])
    norte, oeste = -(fila - 1) * 0.5, -81.5 + ALF.index(letra) * 0.5
    q50 = {1: "NE", 2: "SE", 3: "SO", 4: "NO"}[n50]
    norte -= 0.25 if q50[0] == "S" else 0
    oeste += 0.25 if q50[1] == "E" else 0
    norte -= 0.125 if q25[0] == "S" else 0
    oeste += 0.125 if q25[1] == "E" else 0
    return oeste, norte - 0.125, oeste + 0.125, norte


def ha_de(g, lat):
    return g.area * (111.32 ** 2) * math.cos(math.radians(lat)) * 100


def geologia():
    db = sqlite3.connect(DATOS / "geologia.sqlite")
    hojas50 = set()
    for (blob,) in db.execute("select wkb from pol where escala='50K'"):
        p = wkb.loads(blob).representative_point()
        cd = C.celda(p.y, p.x)
        if cd:
            hojas50.add(cd.split("-")[0])
    print("hojas 1:50 000 con polígonos:", len(hojas50), flush=True)
    where = " or ".join(f"attrs like '%{f}%'" for f in FILTRO)
    celdas = {m: collections.defaultdict(lambda: {"ha": collections.Counter(), "zonas": {}}) for m in L.LECTURAS}
    for esc, attrs, blob in db.execute(f"select escala, attrs, wkb from pol where {where}"):
        a = json.loads(attrs)
        lect = {m: L.leer(m, a) for m in L.LECTURAS}
        lect = {m: v for m, v in lect.items() if v and v["nivel"] != "no"}
        if not lect:
            continue
        g = wkb.loads(blob)
        if not g.is_valid:
            g = g.buffer(0)
        x0, y0, x1, y1 = g.bounds
        unidad = a.get("UNIDAD") or a.get("NAME") or "Sin nombre"
        cx = math.floor((x0 + 81.5) / 0.125)
        while -81.5 + cx * 0.125 < x1:
            cy = math.floor(y0 / 0.125)
            while cy * 0.125 < y1:
                cel = box(-81.5 + cx * 0.125, cy * 0.125, -81.5 + (cx + 1) * 0.125, (cy + 1) * 0.125)
                cy += 1
                cod = C.celda(cel.centroid.y, cel.centroid.x)
                if not cod or (esc == "100K") == (cod.split("-")[0] in hojas50):
                    continue                                   # regla de cartas
                inter = g.intersection(cel)
                if inter.is_empty:
                    continue
                ha = ha_de(inter, cel.centroid.y)
                if ha < 0.5:
                    continue
                for m, x in lect.items():
                    ce = celdas[m][cod]
                    ce["ha"][x["nivel"]] += ha
                    z = ce["zonas"].setdefault((unidad, x["roca"], x["nivel"]), {
                        "unidad": unidad, "escala": esc, "roca": x["roca"], "nivel": x["nivel"], "p": x["p"],
                        "favor": x["favor"], "contra": x["contra"], "ha": 0,
                        "descripcion": (a.get("DESCRIP") or a.get("LITOLOGIA") or "")[:600]})
                    z["ha"] += ha
                    if x["p"] > z["p"]:
                        z.update(p=x["p"], favor=x["favor"], contra=x["contra"], descripcion=(a.get("DESCRIP") or "")[:600])
            cx += 1
    return celdas


def main():
    t0 = time.time()
    celdas = geologia()
    print(f"geología lista ({time.time() - t0:.0f} s)", flush=True)
    q = json.loads((DATOS / "quimica_materias.json").read_text(encoding="utf-8"))
    muestras = {
        "dolomita": [dict(m, g=GRADO_D.get(m["grado"], 0)) for m in q["dolomita"] if m.get("lat")],
        "feldespato_k": [dict(m, g=GRADO_F.get(m["grado"], 0)) for m in q["feldespato"] if m.get("lat") and m["tipo"] == "potásico"],
        "feldespato_na": [dict(m, g=GRADO_F.get(m["grado"], 0)) for m in q["feldespato"] if m.get("lat") and m["tipo"] == "sódico"],
    }
    libres = json.loads((DATOS / "libres_materias.json").read_text(encoding="utf-8")) if (DATOS / "libres_materias.json").exists() else {}
    bib = sqlite3.connect(b.DB) if b.DB.exists() else None
    cob = {}
    if bib:
        locales = {r[0] for r in bib.execute("SELECT codigo FROM boletines WHERE codigo IS NOT NULL")}
        cob = {k: v for k, v in eb.coberturas().items() if k in locales}
    cache_ev: dict = {}

    def evid(mat, unidad, bols):
        k = L.clave_unidad(unidad)
        if not k or not bib or not bols:
            return None
        ck = f"{mat}|{k}|{','.join(bols)}"
        if ck not in cache_ev:
            e = eb.evidencia(bib, k, bols, calificar=lambda t: L.aptitud_boletin(mat, t),
                             quimica_fn=lambda t: L.quimica_texto(mat, t), prefijo=L.PREFIJO, exige=L.exige_prefijo(k))
            cache_ev[ck] = {**e, "boletines": bols, "clave": k} if e else None
        return ck if cache_ev[ck] else None

    def quim(x, k_):
        return {"km": k_, "sitio": x["sitio"], "grado": x["grado"], "celda": x.get("celda"),
                "fuente": x.get("fuente"), "estudio": (x.get("proyecto") or x.get("estudio") or "")[:90],
                **{o: x.get(o) for o in ("MgO", "CaO", "Fe2O3", "SiO2", "Al2O3", "K2O", "Na2O")}}

    out = {}
    for mat in L.LECTURAS:
        filas = []
        codigos = set(celdas[mat]) | {m["celda"] for m in muestras[mat] if m.get("celda") and m["g"] >= (1 if mat == "feldespato_na" else 2)}
        for cod in codigos:
            ce = celdas[mat].get(cod)
            o, s, e, n = limites(cod)
            lat, lon = (s + n) / 2, (o + e) / 2
            pt = Point(lon, lat)
            bols = sorted(k for k, polys in cob.items() if any(p.contains(pt) for p in polys))
            cerca = sorted(((round(km(lat, lon, m["lat"], m["lon"]), 1), m) for m in muestras[mat]), key=lambda x: x[0])
            cerca = [(k_, m) for k_, m in cerca if k_ <= RADIO + 9]
            gq = max((m["g"] for _, m in cerca), default=None)
            if ce:
                zonas = sorted(ce["zonas"].values(), key=lambda z: (ORD[z["nivel"]], -z["p"], -z["ha"]))
                for z in zonas:
                    z["ha"] = round(z["ha"], 1)
                    z["evid"] = evid(mat, z["unidad"], bols)
                mejor = next((z for z in zonas if z["ha"] >= 5), zonas[0])
                ha = {k: round(v, 1) for k, v in ce["ha"].items()}
            else:                    # solo por una muestra buena (la carta no nombra la roca en el punto)
                gg = next((m.get("geologia") or {} for _, m in cerca if m.get("celda") == cod), {})
                mejor = {"unidad": gg.get("unidad") or "—", "escala": gg.get("escala"), "roca": "solo por la muestra (la carta no la nombra)",
                         "nivel": "baja", "p": 0, "favor": [], "contra": [], "ha": 0, "descripcion": (gg.get("descripcion") or "")[:600]}
                mejor["evid"] = evid(mat, mejor["unidad"], bols)
                zonas, ha = [mejor], {}
            ev = cache_ev.get(mejor["evid"]) if mejor.get("evid") else None
            # mejor respaldo de los boletines entre las unidades de la cuadrícula
            resp = None
            for z in zonas:
                e_ = cache_ev.get(z["evid"]) if z.get("evid") else None
                if e_ and e_.get("cita") and ORD[e_["cita"]["nivel"]] <= 1 and (resp is None or ORD[e_["cita"]["nivel"]] < ORD[resp]):
                    resp = e_["cita"]["nivel"]
            ng = NIV[mejor["nivel"]]
            if gq is not None and gq >= 3:
                prio, motivo = 1, "química de grado vidrio a ≤ 10 km"
            elif gq is not None and gq >= 2:
                prio, motivo = 2, "química «casi apta» a ≤ 10 km"
            elif ng >= 2:
                prio, motivo = 2, f"la carta describe la roca: lectura {mejor['nivel']}"
            elif resp:
                prio, motivo = 2, f"un boletín la describe: lectura {resp}"
            else:
                prio, motivo = 3, "solo mención en la carta (lectura baja)"
            lib = libres.get(f"{mat}|{cod}")
            filas.append({
                "codigo": cod, "lat": round(lat, 5), "lon": round(lon, 5), "km_fabrica": round(km(*FAB, lat, lon)),
                "prioridad": prio, "motivo": motivo, "nivel": mejor["nivel"], "respaldo": resp, "ha_nivel": ha,
                "mejor": {k: mejor.get(k) for k in ("unidad", "escala", "roca", "nivel", "p", "favor", "contra", "ha", "descripcion")},
                "evid": mejor.get("evid"),
                "otras": [{"unidad": z["unidad"], "roca": z["roca"], "nivel": z["nivel"], "p": z["p"], "ha": z["ha"],
                           "boletin": (cache_ev[z["evid"]]["cita"] or {}).get("nivel") if z.get("evid") and cache_ev[z["evid"]].get("cita") else None}
                          for z in zonas if z is not mejor][:5],
                "quimica": [quim(m, k_) for k_, m in cerca[:4]], "grado_quimica": gq,
                "libre": None if not lib or not lib.get("ok") else {
                    k: lib.get(k) for k in ("libre_pct", "util_pct", "por_liberarse_pct", "negociable_pct", "n_concesiones",
                                            "ha_interes", "ha_interes_util", "restricciones")},
                "boletines": bols,
            })
            if ev is None and mejor.get("evid"):
                filas[-1]["evid"] = None
        filas.sort(key=lambda f: (f["prioridad"], f["km_fabrica"], ORD[f["nivel"]], -sum(f["ha_nivel"].values())))
        for i, f in enumerate(filas, 1):
            f["puesto"] = i
        out[mat] = {"nombre": L.NOMBRES[mat], "filas": filas}
        c = collections.Counter(f["prioridad"] for f in filas)
        print(mat, len(filas), "cuadrículas · P1", c[1], "· P2", c[2], "· P3", c[3], "· con boletín",
              sum(1 for f in filas if f["evid"]), "· con catastro", sum(1 for f in filas if f["libre"]), flush=True)
    usadas = {f["evid"] for d in out.values() for f in d["filas"] if f["evid"]}
    SALIDA.write_text(json.dumps({"actualizado": time.strftime("%Y-%m-%d %H:%M"),
                                  "evidencias": {k: v for k, v in cache_ev.items() if k in usadas},
                                  "materias": out}, ensure_ascii=False), encoding="utf-8")
    print(f"→ {SALIDA} ({SALIDA.stat().st_size / 1e6:.1f} MB) en {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
