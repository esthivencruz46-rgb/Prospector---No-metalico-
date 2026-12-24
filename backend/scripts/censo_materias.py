"""CENSO POR MATERIA PRIMA (09/12/2026, pedido del usuario: ranking de dolomita y feldespatos con la carta 1:50 000 y
el detalle de los boletines, también en la app). Para DOLOMITA (con mármol), FELDESPATO POTÁSICO, FELDESPATO SÓDICO y
CALIZA (24/12/2026; química = capa RMI + tablas de los boletines clasificadas por hierro y refractarios):

  1. GEOLOGÍA (datos/geologia.sqlite): cada polígono que nombra la roca se califica con lectura_materias (aptitud para
     vidrio por la descripción) y se reparte por cuadrícula 1:25 000 con la regla de cartas de la app (la 1:50 000 donde
     existe la hoja; la 1:100 000 solo donde no hay 1:50 000).
  2. BOLETINES (datos/biblioteca.sqlite): para cada unidad, en los boletines cuyo polígono cubre la cuadrícula, páginas
     que la nombran, mejor cita para ESA materia prima, párrafos por nivel, óxidos citados (MgO, K2O, Na2O…) y
     estratigrafía (evidencia_bib.evidencia con lectura_materias.aptitud).
  3. QUÍMICA (datos/quimica_materias.json, muestras de INGEMMET y tablas de los boletines): grado para vidrio a ≤ 10 km
     y SOLO si la muestra es de una unidad/formación que está en la cuadrícula (10/12/2026, pedido del usuario). La
     unidad de la muestra = polígono de la carta en el punto; si cae sobre un depósito cuaternario o una roca que no es
     de la materia prima, la unidad más cercana (≤ 1 km) que sí lo es.
  · Boletines REGIONALES (Serie B, compendio): solo citas que nombran una localidad de la cuadrícula (localidad.py).
  · Distancia POR CARRETERA (datos/rutas_ranking.json, scripts/rutas_ranking.py) para ordenar, como la sílice.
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
import re  # noqa: E402

DATOS = AQUI / "datos"
SALIDA = DATOS / "censo_materias.json"
FAB = (-13.0808, -76.3877)
ALF = "abcdefghijklmnñopqrstuvxyz"
FILTRO = ["olom", "rmol", "egmat", "plit", "ienit", "efel", "lbit", "ranit", "rcos", "rtosa", "icroclin",
          "otásico", "otasico", "rondhj", "lagiogran", "FPsK", "onalit", "aliz", "ravert", "oquin", "alcaren"]
ORD = {"alta": 0, "media": 1, "baja": 2, "no": 3}
NIV = {"alta": 3, "media": 2, "baja": 1, "no": 0}
RADIO = 10
RADIO_UNIDAD_KM = 1.0          # muestra sobre depósito: unidad de la materia prima más cercana hasta 1 km
GRADO_D = {"vidrio": 3, "casi": 2, "dolomítica": 1}
GRADO_F = {"apta con beneficio": 3, "prometedora (tipo aplita)": 2, "regular (beneficio fuerte)": 1}
# caliza (24/12/2026): clase del ranking de materias primas (Fe2O3, CaO, MgO y refractarios Cr/Zr/TiO2)
GRADO_C = {"vidrio": 3, "casi": 2, "con beneficio": 1}


def anio_muestra(m, bib) -> int | None:
    """Año del estudio de la muestra: «GE34A3 (2016): …» o «Tabla del boletín 40-B p. 12» (año del boletín)."""
    t = str(m.get("proyecto") or m.get("estudio") or "")
    x = re.search(r"\(((?:19|20)\d\d)\)", t)
    if x:
        return int(x.group(1))
    x = re.search(r"bolet[ií]n\s+(\d{1,3}-[ABCDL])", t)
    if x and bib is not None:
        return b.anio(bib, x.group(1))
    x = re.search(r"\b((?:19|20)\d\d)\b", t)
    return int(x.group(1)) if x else None


def _mismo_sitio(a, b2) -> bool:
    """Mismo sitio = a ≤ 300 m, o el mismo nombre a ≤ 2 km (hay «San José», «Zapotal»… en todo el Perú)."""
    d = km(a["lat"], a["lon"], b2["lat"], b2["lon"])
    nombre = L.sn(a["sitio"]).strip()
    return d <= 0.3 or (d <= 2 and nombre == L.sn(b2["sitio"]).strip() and "sin nombre" not in nombre)


def vigentes(lista):
    """EL MÁS MODERNO MANDA (24/12/2026, regla del usuario): si el MISMO sitio (≤ 300 m, o mismo nombre a ≤ 2 km) se analizó en
    estudios de años distintos, vale el más reciente; los anteriores salen de la cuenta y quedan como «superada»."""
    vig, sup = [], []
    for k_, m, u in lista:
        nuevo = next((m2 for _, m2, _ in lista if m2 is not m and m2.get("anio") and m.get("anio") and m2["anio"] > m["anio"]
                      and _mismo_sitio(m, m2)), None)
        (sup if nuevo else vig).append((k_, dict(m, superada_por=f"{nuevo['sitio']} ({nuevo['anio']})") if nuevo else m, u))
    return vig, sup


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


def unidad_de(a: dict) -> str:
    return a.get("UNIDAD") or a.get("NAME") or "Sin nombre"


def poligonos(db, esc, o, s, e, n):
    """(id, attrs, geom) de la carta «esc» que tocan el recuadro (índice R*Tree)."""
    out = []
    for pid, attrs, blob in db.execute("SELECT p.id, p.attrs, p.wkb FROM pol p JOIN idx i ON i.id = p.id WHERE p.escala = ? "
                                       "AND i.minx <= ? AND i.maxx >= ? AND i.miny <= ? AND i.maxy >= ?", (esc, e, o, n, s)):
        g = wkb.loads(blob)
        out.append((pid, json.loads(attrs), g if g.is_valid else g.buffer(0)))
    return out


def escala_de(cod, hojas50):
    return "50K" if cod.split("-")[0] in hojas50 else "100K"


def unidades_celda(db, cod, hojas50) -> dict:
    """{unidad: {ha, ids, attrs}} de la carta que usa la cuadrícula (regla de cartas)."""
    o, s, e, n = limites(cod)
    cel = box(o, s, e, n)
    out: dict = {}
    for pid, a, g in poligonos(db, escala_de(cod, hojas50), o, s, e, n):
        inter = g.intersection(cel)
        if inter.is_empty:
            continue
        u = out.setdefault(unidad_de(a), {"ha": 0.0, "ids": set(), "attrs": a})
        u["ha"] += ha_de(inter, (s + n) / 2)
        u["ids"].add(pid)
    return out


def unidad_muestra(db, hojas50, m, mat) -> dict | None:
    """Unidad geológica de la muestra en la carta de su cuadrícula: la del punto, o (si cae sobre un depósito o una roca
    que no es de la materia prima) la más cercana a ≤ 1 km que sí lo es."""
    cod = C.celda(m["lat"], m["lon"])
    if not cod:
        return None
    pt = Point(m["lon"], m["lat"])
    d = RADIO_UNIDAD_KM / 100
    cands = poligonos(db, escala_de(cod, hojas50), m["lon"] - d, m["lat"] - d, m["lon"] + d, m["lat"] + d)
    rx = re.compile(L.ROCA_MATERIA[mat])

    def sirve(a):
        u = unidad_de(a)
        if re.match(r"^dep[oó]sito", L.sn(u)):
            return False
        return bool(rx.search(L.sn(" ".join(str(a.get(k) or "") for k in ("LITOLOGIA", "DESCRIP", "LITO1", "LITO2", "LITO3")) + " " + u)))
    dentro = next(((pid, a) for pid, a, g in cands if g.contains(pt)), None)
    if dentro and sirve(dentro[1]):
        return {"id": dentro[0], "unidad": unidad_de(dentro[1]), "como": "en el punto"}
    cerca = sorted(((g.distance(pt) * 111_000, pid, a) for pid, a, g in cands if sirve(a)), key=lambda x: x[0])
    if cerca and cerca[0][0] <= RADIO_UNIDAD_KM * 1000:
        dist, pid, a = cerca[0]
        sobre = unidad_de(dentro[1]) if dentro else "otra unidad"
        return {"id": pid, "unidad": unidad_de(a), "como": f"unidad más cercana ({dist:.0f} m; la muestra cae sobre {sobre})"}
    # la 1:50 000 cubre el afloramiento con un depósito (p. ej. Piedras Azules: «delgada cubierta aluvial» sobre la
    # Fm. Marcona): se usa la 1:100 000 a ≤ 1 km y se deja dicho (10/12/2026)
    if escala_de(cod, hojas50) == "50K":
        c100 = poligonos(db, "100K", m["lon"] - d, m["lat"] - d, m["lon"] + d, m["lat"] + d)
        cerca = sorted(((g.distance(pt) * 111_000, pid, a) for pid, a, g in c100 if sirve(a)), key=lambda x: x[0])
        if cerca and cerca[0][0] <= RADIO_UNIDAD_KM * 1000:
            dist, pid, a = cerca[0]
            sobre = unidad_de(dentro[1]) if dentro else "otra unidad"
            return {"id": pid, "unidad": unidad_de(a), "escala": "100K", "attrs": a,
                    "como": f"según la 1:100 000 ({dist:.0f} m); la 1:50 000 la cubre con {sobre}"}
    return None


def ha_unidad_100k(db, cod: str, unidad: str) -> float:
    """ha de la unidad de la 1:100 000 dentro de la cuadrícula."""
    o, s, e, n = limites(cod)
    cel = box(o, s, e, n)
    return sum(ha_de(g.intersection(cel), (s + n) / 2) for _, a, g in poligonos(db, "100K", o, s, e, n)
               if unidad_de(a) == unidad)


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
    return celdas, hojas50


def main():
    t0 = time.time()
    celdas, hojas50 = geologia()
    gdb = sqlite3.connect(DATOS / "geologia.sqlite")
    print(f"geología lista ({time.time() - t0:.0f} s)", flush=True)
    q = json.loads((DATOS / "quimica_materias.json").read_text(encoding="utf-8"))
    muestras = {
        "dolomita": [dict(m, g=GRADO_D.get(m["grado"], 0)) for m in q["dolomita"] if m.get("lat")],
        "feldespato_k": [dict(m, g=GRADO_F.get(m["grado"], 0)) for m in q["feldespato"] if m.get("lat") and m["tipo"] == "potásico"],
        "feldespato_na": [dict(m, g=GRADO_F.get(m["grado"], 0)) for m in q["feldespato"] if m.get("lat") and m["tipo"] == "sódico"],
        "caliza": [dict(m, g=GRADO_C.get(m["grado"], 0)) for m in q.get("caliza", []) if m.get("lat")],
    }
    bib0 = sqlite3.connect(b.DB) if b.DB.exists() else None
    for mat, ms in muestras.items():                     # unidad geológica y año de cada muestra
        for m in ms:
            m["u"] = unidad_muestra(gdb, hojas50, m, mat)
            m["anio"] = anio_muestra(m, bib0)
        print(mat, "muestras con unidad:", sum(1 for m in ms if m["u"]), "de", len(ms), flush=True)
    rutas = (json.loads((DATOS / "rutas_ranking.json").read_text(encoding="utf-8")).get("celdas") or {}) \
        if (DATOS / "rutas_ranking.json").exists() else {}
    # cuadrículas sin ruta al centro: ruta desde el punto de la zona más cercano a una vía (scripts/rutas_zona.py, 24/12/2026)
    rutas_zona = (json.loads((DATOS / "rutas_zona.json").read_text(encoding="utf-8")).get("celdas") or {}) \
        if (DATOS / "rutas_zona.json").exists() else {}
    libres = json.loads((DATOS / "libres_materias.json").read_text(encoding="utf-8")) if (DATOS / "libres_materias.json").exists() else {}
    bib = sqlite3.connect(b.DB) if b.DB.exists() else None
    cob = {}
    if bib:
        locales = {r[0] for r in bib.execute("SELECT codigo FROM boletines WHERE codigo IS NOT NULL")}
        cob = {k: v for k, v in eb.coberturas().items() if k in locales}
    cache_ev: dict = {}

    def evid(mat, unidad, bols, cod, lat, lon):
        k = L.clave_unidad(unidad)
        if not k or not bib or not bols:
            return None
        e, propia = eb.evidencia_local(bib, k, bols, lat, lon, cob, L.claves_partes(unidad), tag=mat,
                                       calificar=lambda t: L.aptitud_boletin(mat, t),
                                       quimica_fn=lambda t: L.quimica_texto(mat, t), prefijo=L.PREFIJO,
                                       exige=L.exige_prefijo(k))
        ck = f"{mat}|{k}|{','.join(bols)}" + (f"|{cod}" if propia else "")
        if ck not in cache_ev:
            cache_ev[ck] = {**e, "boletines": bols, "clave": k} if e else None
        return ck if cache_ev[ck] else None

    def quim(x, k_):
        u = x.get("u") or {}
        return {"km": k_, "sitio": x["sitio"], "grado": x["grado"], "celda": x.get("celda"), "anio": x.get("anio"),
                **({"superada_por": x["superada_por"]} if x.get("superada_por") else {}),
                "unidad": u.get("unidad"), "unidad_como": u.get("como"),
                "fuente": x.get("fuente"), "estudio": (x.get("proyecto") or x.get("estudio") or "")[:90],
                **{o: x.get(o) for o in ("MgO", "CaO", "Fe2O3", "SiO2", "Al2O3", "K2O", "Na2O", "TiO2")},
                **({"refractarios": x["refractarios"]} if x.get("refractarios") else {})}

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
            cerca = [(k_, m) for k_, m in cerca if k_ <= RADIO]
            # la muestra cuenta solo si su unidad/formación está en la cuadrícula
            misma, otra = [], []
            if cerca:
                uc = unidades_celda(gdb, cod, hojas50)
                for k_, m in cerca:
                    u = m.get("u")
                    dentro = u and next((nom for nom, x in uc.items() if u["id"] in x["ids"] or L.misma_unidad(u["unidad"], nom)), None)
                    if not dentro and u and u.get("escala") == "100K" and m.get("celda") == cod:
                        dentro = u["unidad"]          # la 1:50 000 la tapa con un depósito: vale la 1:100 000
                        if dentro not in uc:
                            uc[dentro] = {"ha": ha_unidad_100k(gdb, cod, dentro), "ids": {u["id"]}, "attrs": u["attrs"], "escala": "100K"}
                    (misma if dentro else otra).append((k_, m, dentro))
            misma, superadas = vigentes(misma)
            gq = max((m["g"] for _, m, _ in misma), default=None)
            zonas = sorted(ce["zonas"].values(), key=lambda z: (ORD[z["nivel"]], -z["p"], -z["ha"])) if ce else []
            for z in zonas:
                z["ha"] = round(z["ha"], 1)
            # unidades con química que la carta no describe como la roca (p. ej. Chambará = «calizas»)
            for k_, m, nom in sorted(misma, key=lambda x: -x[1]["g"]):
                if not any(z["unidad"] == nom or L.misma_unidad(z["unidad"], nom) for z in zonas):
                    a = uc[nom]["attrs"]
                    zonas.append({"unidad": nom, "escala": uc[nom].get("escala") or escala_de(cod, hojas50),
                                  "roca": ("la 1:50 000 la cubre con un depósito; la 1:100 000 y la muestra la ubican aquí"
                                           if uc[nom].get("escala") == "100K" else "la carta no la destaca como roca de interés; la muestra sí"),
                                  "nivel": "baja", "p": 0, "favor": [], "contra": [], "ha": round(uc[nom]["ha"], 1),
                                  "descripcion": (a.get("DESCRIP") or a.get("LITOLOGIA") or "")[:600]})
            if not zonas:
                continue
            for z in zonas:
                z["evid"] = evid(mat, z["unidad"], bols, cod, lat, lon)
            if gq is not None and gq >= 2:       # la unidad que justifica la prioridad es la de la mejor muestra
                nom = max(misma, key=lambda x: x[1]["g"])[2]
                mejor = next(z for z in zonas if z["unidad"] == nom or L.misma_unidad(z["unidad"], nom))
            else:
                mejor = next((z for z in zonas if z["ha"] >= 5), zonas[0])
            ha = {k: round(v, 1) for k, v in ce["ha"].items()} if ce else {}
            ev = cache_ev.get(mejor["evid"]) if mejor.get("evid") else None
            # mejor respaldo de los boletines entre las unidades de la cuadrícula
            resp = None
            for z in zonas:
                e_ = cache_ev.get(z["evid"]) if z.get("evid") else None
                if e_ and e_.get("cita") and ORD[e_["cita"]["nivel"]] <= 1 and (resp is None or ORD[e_["cita"]["nivel"]] < ORD[resp]):
                    resp = e_["cita"]["nivel"]
            ng = NIV[mejor["nivel"]]
            if gq is not None and gq >= 3:
                prio, motivo = 1, "química de grado vidrio a ≤ 10 km, de la misma unidad"
            elif gq is not None and gq >= 2:
                prio, motivo = 2, "química «casi apta» a ≤ 10 km, de la misma unidad"
            elif ng >= (3 if mat == "caliza" else 2):     # caliza: muy común, la carta debe decir clara/masiva/pura
                prio, motivo = 2, f"la carta describe la roca: lectura {mejor['nivel']}"
            elif resp and (mat != "caliza" or resp == "alta"):
                prio, motivo = 2, f"un boletín la describe: lectura {resp}"
            elif gq is not None:
                prio, motivo = 3, "hay química de la misma unidad a ≤ 10 km, pero no llega a «casi apta» (hierro o sílice altos)"
            else:
                prio, motivo = 3, "solo mención en la carta (lectura baja)"
            lib = libres.get(f"{mat}|{cod}")
            rt = rutas.get(cod) or rutas_zona.get(f"{mat}|{cod}")
            filas.append({
                "codigo": cod, "lat": round(lat, 5), "lon": round(lon, 5), "km_fabrica": round(km(*FAB, lat, lon)),
                "ruta": {k: v for k, v in rt.items() if k != "t"} if rt else None,
                "prioridad": prio, "motivo": motivo, "nivel": mejor["nivel"], "respaldo": resp, "ha_nivel": ha,
                "mejor": {k: mejor.get(k) for k in ("unidad", "escala", "roca", "nivel", "p", "favor", "contra", "ha", "descripcion")},
                "evid": mejor.get("evid"),
                "otras": [{"unidad": z["unidad"], "roca": z["roca"], "nivel": z["nivel"], "p": z["p"], "ha": z["ha"],
                           "boletin": (cache_ev[z["evid"]]["cita"] or {}).get("nivel") if z.get("evid") and cache_ev[z["evid"]].get("cita") else None}
                          for z in zonas if z is not mejor][:5],
                "quimica": [quim(m, k_) for k_, m, _ in sorted(misma, key=lambda x: (-x[1]["g"], x[0]))[:4]], "grado_quimica": gq,
                "quimica_otra_unidad": [quim(m, k_) for k_, m, _ in sorted(otra, key=lambda x: (-x[1]["g"], x[0]))[:3]],
                "quimica_superada": [quim(m, k_) for k_, m, _ in superadas[:3]],
                "libre": None if not lib or not lib.get("ok") else {
                    k: lib.get(k) for k in ("libre_pct", "util_pct", "por_liberarse_pct", "negociable_pct", "n_concesiones",
                                            "ha_interes", "ha_interes_util", "restricciones")},
                "boletines": bols,
            })
            if ev is None and mejor.get("evid"):
                filas[-1]["evid"] = None
        # dentro de cada prioridad: km POR CARRETERA (sin ruta trazada: recta × 1,35, estimación)
        filas.sort(key=lambda f: (f["prioridad"], f["ruta"]["km_total"] if f["ruta"] else f["km_fabrica"] * 1.35,
                                  ORD[f["nivel"]], -sum(f["ha_nivel"].values())))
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
