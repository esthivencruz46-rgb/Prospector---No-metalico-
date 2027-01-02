"""Ranking nacional de cuadrículas 1:25 000 con geología silícea A/B LIBRE y UTILIZABLE, a partir de los
censos ya guardados en backend/datos (no consulta GEOCATMIN: funciona aunque INGEMMET esté caído).

Regla del usuario (CLAUDE.md, «RANKING NACIONAL»): UNA carta por cuadrícula —la 1:50 000 si tiene zonas
A/B; si no (o no hay 50K), la 1:100 000— indicando siempre de cuál salió. Importancia = km² de geología
A/B libre y utilizable. «Selva» = ≥ 50 % de bosque (WorldCover). Si existe el censo por tipo
(datos/censo_tipos.json) se agregan las hectáreas libres de arena · arenisca · cuarcita de la carta usada.
"""
from __future__ import annotations

import json
import math
import os
import re
import unicodedata

import contacto

DATOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos")
FABRICA = (-13.0808, -76.3877)
ALFABETO = "abcdefghijklmnñopqrstuvxyz"
_cache: dict = {"firma": None, "filas": None}

# ---- prioridad de supermaduras (datos/supermaduras.json): las zonas del censo por tipo se asignan a una unidad
# supermadura por su nombre (mismas reglas que scripts/supermaduras/recopilar2.py) y su área libre y utilizable se
# pondera por la prioridad de la unidad (1 = mejor evidencia). La carta de cada unidad en cada cuadrícula es la que
# fijó el informe (1:50 000; la 1:100 000 solo donde no hay 1:50 000).
PESO_PRIORIDAD = {1: 1.0, 2: 0.7, 3: 0.45, 4: 0.25, 5: 0.15}
# Orden de SUPERMADUREZ (pedido del usuario: el ranking va por criterio de supermaduras, no por área). De la mejor a la
# peor evidencia del informe; el área libre y utilizable solo desempata entre cuadrículas con la misma mejor unidad.
ORDEN_SUPERMADUREZ = [
    ("chimu", "Química: SiO₂ 92,3–98,3 %, Fe₂O₃ 0,06–0,21 % (6 canteras, 33-B); ortocuarcita (26-A)"),
    ("goyllarisquizga", "Química: Utco 98,6 % SiO₂, Sumiate 96,9 % (33-B); areniscas blancas friables (76-A)"),
    ("marcavilca", "Petrografía: Q 92–96 %, feldespato 0 % (Alvan et al., 2025); sin química"),
    ("vivian", "Petrografía: «cuarzo-arenitas» bien clasificadas (98-A); sin química"),
    ("farrat", "Química más variable: SiO₂ 92,2–95,5 %, Fe₂O₃ 0,13–1,02 % (33-B)"),
    ("agua_caliente", "Textura: bien seleccionada (32-B); roca de yacimiento petrolífero (98-A)"),
    ("eolico", "Variable: mantos finos claros de cuarzo vs. mantos oscuros con ferromagnesianos (47-A)"),
    ("cushabatay", "Textura: monótona, granos subredondeados (100-A); sin química"),
    ("oriente", "Madura a supermadura; incluye lutitas de Esperanza y concreciones de hierro (98-A)"),
    ("hualhuani", "Madura; química de fundente: SiO₂ 90–93 %, Fe₂O₃ 0,5–1,1 % (26-B, 30-B)"),
    ("salto_fraile", "Madura: areniscas cuarzosas gris verdosas con niveles arcillosos (14-B)"),
    ("huancane", "Heterogénea: de sublitarenita a cuarzoarenita (74-A)"),
    ("labra", "Madura con óxidos de hierro (22-B)"),
    ("naupe", "Certeza baja"), ("yauca", "Certeza baja"),
    ("m_rio_seco", "Metamórfica: cuarcitas grises en estratos masivos"), ("m_ccatca", "Metamórfica: cuarcitas blanquecinas con pizarras"),
    ("m_sandia", "Metamórfica: pizarras con algo de cuarcitas (30-B)"), ("m_cerro_negro", "Metamórfica: cuarcitas oscuras recristalizadas (54-A)"),
    ("m_malaga", "Metamórfica: cuarcita y metaareniscas"), ("m_contaya", "Metamórfica: pizarras sobre cuarcita (101-A)"),
    ("m_excelsior", "Metamórfica: filitas con cuarcitas (14-B)"), ("m_figueroa", "Metamórfica: esquistos con niveles de cuarcita"),
    ("m_chagrapi", "Metamórfica: lutitas y pizarras con cuarcitas (58-A)"), ("m_iscaybamba", "Metamórfica: cuarcitas con micas (30-B)"),
]
RANGO_SM = {k: i + 1 for i, (k, _) in enumerate(ORDEN_SUPERMADUREZ)}
MIN_KM2_SM = 0.5   # mínimo de una unidad libre y utilizable para que cuente en el orden (evita astillas)
_REGLAS_SM = [
    ("eolico", r"DEPOSITO.*(EOLIC|MARIN|LITORAL|PLAYA)"), ("marcavilca", r"MARCAVILCA|^GRUPO MORRO SOLAR$"),
    ("salto_fraile", r"SALTO DEL FRAILE"), ("chimu", r"\bCHIMU\b"), ("farrat", r"FARRAT"),
    ("goyllarisquizga", r"^(GRUPO )?GOYLLARISQUIZGA( INDIVISO)?$"), ("hualhuani", r"HUALHUANI"), ("labra", r"\bLABRA\b"),
    ("huancane", r"FORMACION HUANCANE"), ("cushabatay", r"CUSHABATAY"), ("agua_caliente", r"AGUA CALIENTE"),
    ("oriente", r"^(GRUPO )?ORIENTE( INDIVISO)?$"), ("vivian", r"\bVIVIAN\b"), ("naupe", r"\bNAUPE\b"), ("yauca", r"\bYAUCA\b"),
    ("m_sandia", r"\bSANDIA\b"), ("m_cerro_negro", r"CERRO NEGRO"), ("m_rio_seco", r"RIO SECO"), ("m_malaga", r"\bMALAGA\b"),
    ("m_ccatca", r"CCATCA"), ("m_excelsior", r"EXCELSIOR"), ("m_chagrapi", r"CHAGRAPI"), ("m_contaya", r"CONTAYA"),
    ("m_figueroa", r"PUESTO FIGUEROA"), ("m_iscaybamba", r"ISCAYBAMBA"),
]


def _st(s: str) -> str:
    return unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().upper()


def unidad_sm(nombre: str) -> str | None:
    """Id de la unidad supermadura a la que pertenece una zona del censo (por su nombre de unidad), o None."""
    u = _st(nombre)
    if re.search(r"OYON", u) and re.search(r"CHIMU", u):
        return None
    for k, rx in _REGLAS_SM:
        if re.search(rx, u):
            return k
    return None


def _supermaduras() -> tuple[dict, dict]:
    """({id: (nombre, prioridad)}, {(cuadrícula, id): cartas}) desde datos/supermaduras.json."""
    try:
        with open(os.path.join(DATOS, "supermaduras.json"), encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return {}, {}
    info = {u["id"]: (re.sub(r"\s*\(.*\)$", "", u["nombre"]), u["prioridad"]) for u in d.get("unidades", [])}
    cartas = {(c[0], u["id"]): set(c[3].split("/")) for u in d.get("unidades", []) for c in u["celdas"]}
    return info, cartas


def _leer(nombre: str) -> dict:
    try:
        with open(os.path.join(DATOS, nombre), encoding="utf-8") as fh:
            return json.load(fh).get("celdas", {})
    except (OSError, ValueError):
        return {}


def _centro(codigo: str) -> tuple[float, float]:
    hoja, q25 = codigo.split("-")
    i = 0
    while hoja[i].isdigit():
        i += 1
    norte = -(int(hoja[:i]) - 1) * 0.5
    oeste = -81.5 + ALFABETO.index(hoja[i]) * 0.5
    q50 = {1: "NE", 2: "SE", 3: "SO", 4: "NO"}[int(hoja[i + 1:])]
    norte -= 0.25 if q50[0] == "S" else 0
    oeste += 0.25 if q50[1] == "E" else 0
    norte -= 0.125 if q25[0] == "S" else 0
    oeste += 0.125 if q25[1] == "E" else 0
    return norte - 0.0625, oeste + 0.0625


def _km(lat: float, lon: float) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (FABRICA[0], FABRICA[1], lat, lon))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def _ab(d: dict | None) -> float:
    return (d or {}).get("A", 0) + (d or {}).get("B", 0)


def filas() -> list[dict]:
    firma = tuple(os.path.getmtime(os.path.join(DATOS, f)) if os.path.exists(os.path.join(DATOS, f)) else 0
                  for f in ("censo_libres.json", "censo_silice.json", "censo_bosque.json", "censo_tipos.json", "supermaduras.json"))
    if _cache["firma"] == firma and _cache["filas"] is not None:
        return _cache["filas"]
    libres, silice, bosque, tipos = (_leer(f) for f in ("censo_libres.json", "censo_silice.json",
                                                        "censo_bosque.json", "censo_tipos.json"))
    sm_info, sm_cartas = _supermaduras()
    out = []
    for cod, v in libres.items():
        if not v.get("ok"):
            continue
        s = silice.get(cod, {})
        carta = "50K" if _ab(s.get("50K")) > 0 else "100K"
        aprox = False
        if carta == "50K" or v.get("escala") == "100K":
            ha = _ab(v.get("ha_util"))
        else:   # la 50K tenía algo (no A/B): estimación con el % utilizable de la cuadrícula
            ha = (v.get("zonas_100k_A_ha") or 0) * (v.get("util_pct_celda") or 0) / 100
            aprox = True
        fila = {"codigo": cod, "carta": carta, "km2": round(ha / 100, 2), "aprox": aprox,
                "util_pct": v.get("util_pct_celda"), "libre_pct": v.get("libre_pct_celda"),
                "n_concesiones": v.get("n_concesiones"), "prohibido": bool(v.get("prohibido")),
                "bosque_pct": (bosque.get(cod) or {}).get("bosque_pct")}
        fila["selva"] = (fila["bosque_pct"] or 0) >= 50
        lat, lon = _centro(cod)
        fila["km_fabrica"] = round(_km(lat, lon))
        t = tipos.get(cod)
        if t and t.get("ok"):   # hectáreas libres-utilizables por tipo, de la carta usada (A/B)
            por = {"arena": 0.0, "arenisca": 0.0, "cuarcita": 0.0}
            for z in t.get("zonas", []):
                if z["escala"] == carta and z["clase"] in "AB" and z["tipo"] in por:
                    por[z["tipo"]] += z["ha"] * (z.get("util_pct") or 0) / 100
            fila["tipos_km2"] = {k: round(x / 100, 2) for k, x in por.items()}
            fila["km2"] = round(sum(por.values()) / 100, 2)
            fila["aprox"] = False
            # supermaduras libres y utilizables (todas las clases A/B/C: la unidad decide, no la clase)
            sm: dict[str, float] = {}
            for z in t.get("zonas", []):
                k = unidad_sm(z.get("unidad", ""))
                if not k or k not in sm_info:
                    continue
                cartas = sm_cartas.get((cod, k))
                if cartas is None or z["escala"] not in cartas:
                    continue   # carta que el informe descartó para esa unidad en esta cuadrícula
                sm[k] = sm.get(k, 0.0) + z["ha"] * (z.get("util_pct") or 0) / 100
            uds = sorted(({"id": k, "nombre": sm_info[k][0], "prioridad": sm_info[k][1], "rango": RANGO_SM.get(k, 99),
                           "km2": round(ha / 100, 2)} for k, ha in sm.items() if ha >= 1), key=lambda x: (x["rango"], -x["km2"]))
            if uds:
                fila["sm"] = uds
                fila["sm_km2"] = round(sum(x["km2"] for x in uds), 2)
                fila["sm_puntaje"] = round(sum(x["km2"] * PESO_PRIORIDAD[x["prioridad"]] for x in uds), 2)
                fila["sm_prioridad"] = uds[0]["prioridad"]
                mejor = next((x for x in uds if x["km2"] >= MIN_KM2_SM), None)
                fila["sm_rango"] = mejor["rango"] if mejor else None
        if fila["km2"] > 0 or fila.get("sm"):
            out.append(fila)

    def clave(f: dict):   # supermadurez primero; el área solo desempata dentro de la misma mejor unidad
        if f.get("sm_rango") is None:
            return (999, 0, -f["km2"])
        mejor = next(x for x in f["sm"] if x["rango"] == f["sm_rango"])
        return (f["sm_rango"], -mejor["km2"], -f["km2"])
    out.sort(key=clave)
    for i, f in enumerate(out, 1):
        f["puesto"] = i
    _cache.update(firma=firma, filas=out)
    return out


_cache_vf: dict = {"firma": None, "filas": None}


def vidrio() -> list[dict]:
    """VIDRIO FLOTADO (pedido del usuario, 23/11/2026): cuadrículas cuya carta describe la roca silícea de una unidad
    supermadura con color cercano al blanco y grano medio a grueso (datos/vidrio_flotado.json, de
    scripts/supermaduras/vidrio_flotado.py), con la marca de selva del censo de bosque. Ya vienen ordenadas
    (supermadurez → km² libres ≈ → grano)."""
    rutas = [os.path.join(DATOS, f) for f in ("vidrio_flotado.json", "censo_bosque.json")]
    firma = tuple(os.path.getmtime(r) if os.path.exists(r) else 0 for r in rutas)
    if _cache_vf["firma"] == firma and _cache_vf["filas"] is not None:
        return _cache_vf["filas"]
    try:
        with open(rutas[0], encoding="utf-8") as fh:
            fs = json.load(fh).get("filas", [])
    except (OSError, ValueError):
        fs = []
    bosque = _leer("censo_bosque.json")
    out = []
    for i, f in enumerate(fs, 1):
        b = (bosque.get(f["codigo"]) or {}).get("bosque_pct")
        out.append({**f, "puesto": i, "bosque_pct": b, "selva": (b or 0) >= 50})
    _cache_vf.update(firma=firma, filas=out)
    return out


_cache_desc: dict = {"firma": None, "filas": None}


def _boletin(e: dict | None) -> dict | None:
    """Resumen de la evidencia de los boletines para una fila del ranking (o None si no la nombran)."""
    if not e:
        return None
    return {"n_paginas": e["n_paginas"], "niveles": e.get("niveles", {}), "cita": e.get("cita"),
            "antecedentes": e.get("antecedentes") or [], "otras_citas": e.get("otras_citas") or [],
            "quimica": (e.get("quimica") or [])[:3], "boletines": e.get("boletines", [])}


# QUÍMICA CERCANA (29/11/2026): canteras/ocurrencias con análisis (datos/supermaduras.json, Bol. 33-B, 26-B, 30-B) de la
# MISMA unidad a ≤ KM_QUIMICA del centro de la cuadrícula. «buena» = SiO₂ ≥ 95 % y Fe₂O₃ ≤ 0,30 % (beneficiable para
# vidrio); «regular» = SiO₂ ≥ 90 %; si no, «baja». El grupo Goyllarisquizga vale para sus formaciones y viceversa.
KM_QUIMICA = 30
_GOYLLAR = {"goyllarisquizga", "chimu", "farrat", "carhuaz", "santa"}


def _canteras() -> list[dict]:
    try:
        with open(os.path.join(DATOS, "supermaduras.json"), encoding="utf-8") as fh:
            return [q for q in json.load(fh).get("quimica", []) if q.get("lat") is not None and q.get("sio2") is not None]
    except (OSError, ValueError):
        return []


def _grado_vidrio(sio2: float, fe2o3: float | None) -> str:
    if sio2 >= 95 and fe2o3 is not None and fe2o3 <= 0.30:
        return "buena"
    return "regular" if sio2 >= 90 else "baja"


def _quimica_cerca(canteras: list[dict], unidad: str, lat: float, lon: float) -> dict | None:
    uid = unidad_sm(unidad)
    if not uid:
        return None
    mejor = None
    for q in canteras:
        qid = q.get("unidad_id")
        if not qid or not (qid == uid or {qid, uid} <= _GOYLLAR and "goyllarisquizga" in (qid, uid)):
            continue
        la1, lo1, la2, lo2 = map(math.radians, (lat, lon, q["lat"], q["lon"]))
        km = 6371 * 2 * math.asin(math.sqrt(math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2))
        if km > KM_QUIMICA:
            continue
        x = {"nombre": q["nombre"], "celda": q.get("celda"), "km": round(km, 1), "sio2": q["sio2"], "fe2o3": q.get("fe2o3"),
             "sio2_txt": q.get("sio2_txt"), "fe2o3_txt": q.get("fe2o3_txt"), "fuente": str(q.get("fuente", "")).split("·")[0].strip(),
             "grado": _grado_vidrio(q["sio2"], q.get("fe2o3"))}
        orden = ({"buena": 0, "regular": 1, "baja": 2}[x["grado"]], km)
        if mejor is None or orden < mejor[0]:
            mejor = (orden, x)
    return mejor[1] if mejor else None


def descripcion() -> list[dict]:
    """POR DESCRIPCIÓN (pedido del usuario, 24/11/2026): cuadrículas ordenadas por la aptitud para vidrio flotado que
    da la DESCRIPCIÓN de INGEMMET de su mejor unidad con ≥ 0,5 km² libres y utilizables (vidrio_desc.aptitud =
    frontend/src/vidrio.ts; datos/censo_descripcion.json de scripts/censo_descripcion.py). Orden: nivel (alta → no)
    → QUÍMICA CERCANA (cantera de la misma unidad a ≤ 30 km con SiO₂ ≥ 95 % y Fe₂O₃ ≤ 0,30 %; 29/11/2026) → respaldo
    de los boletines (cita apta → media → ninguna) → puntaje → km² libres. Cada fila lleva además la distancia POR
    CARRETERA a la planta (datos/rutas_ranking.json, scripts/rutas_ranking.py) cuando está trazada. Una arenisca cuarzosa blanca de grano grueso intercalada con limoarcillitas pardas o
    lutitas negras baja de nivel."""
    import vidrio_desc
    rutas = [os.path.join(DATOS, f) for f in ("censo_descripcion.json", "censo_bosque.json", "evidencia_biblioteca.json",
                                              "rutas_ranking.json", "supermaduras.json")]
    firma = tuple(os.path.getmtime(r) if os.path.exists(r) else 0 for r in rutas)
    if _cache_desc["firma"] == firma and _cache_desc["filas"] is not None:
        return _cache_desc["filas"]
    celdas = _leer("censo_descripcion.json")
    bosque = _leer("censo_bosque.json")
    # lo que dicen los BOLETINES de la biblioteca sobre la unidad (scripts/evidencia_biblioteca.py, 29/11/2026)
    import evidencia_bib
    evid = evidencia_bib._json()
    viales = _leer("rutas_ranking.json")
    canteras = _canteras()
    out = []
    for cod, v in celdas.items():
        m = v.get("mejor")
        if not m:
            continue
        b_ = (bosque.get(cod) or {}).get("bosque_pct")
        lat, lon = _centro(cod)
        out.append({"codigo": cod, "carta": v["carta"], "nivel": m["nivel"], "puntaje": m["puntaje"], "unidad": m["unidad"],
                    "descripcion": m["descripcion"], "roca": m["roca"], "a_favor": m["a_favor"], "en_contra": m["en_contra"],
                    "estratos": m["estratos"], "espesor": m["espesor"], "km2_libre": m["km2_libre"], "km2": m["km2"],
                    "km2_nivel": v.get("km2_nivel", {}), "otras": [{"unidad": x["unidad"], "nivel": x["nivel"], "puntaje": x["puntaje"],
                                                                   "km2_libre": x["km2_libre"],
                                                                   "boletin": ((evid.get(cod, {}).get(x["unidad"]) or {}).get("cita") or {}).get("nivel")}
                                                                  for x in v.get("descripciones", [])[1:5]],
                    "bosque_pct": b_, "selva": (b_ or 0) >= 50, "km_fabrica": round(_km(lat, lon)),
                    "boletin": _boletin(evid.get(cod, {}).get(m["unidad"])),
                    "quimica_cerca": _quimica_cerca(canteras, m["unidad"], lat, lon),
                    "ruta": {k: x for k, x in (viales.get(cod) or {}).items() if k != "t"} or None})
    # los BOLETINES (29/11/2026, pedido del usuario): dentro del mismo nivel de la carta, sube la cuadrícula cuya unidad
    # algún boletín describe como apta (0) o media (1) para vidrio; sin respaldo o con lectura baja/no = 2
    for f in out:
        ci = (f["boletin"] or {}).get("cita")
        f["respaldo"] = ci["nivel"] if ci and vidrio_desc.ORDEN_NIVEL[ci["nivel"]] <= 1 else None
    out.sort(key=lambda f: (vidrio_desc.ORDEN_NIVEL[f["nivel"]],
                            0 if (f["quimica_cerca"] or {}).get("grado") == "buena" else 1,
                            vidrio_desc.ORDEN_NIVEL[f["respaldo"]] if f["respaldo"] else 2,
                            -f["puntaje"], -f["km2_libre"]))
    for i, f in enumerate(out, 1):
        f["puesto"] = i
    _cache_desc.update(firma=firma, filas=out)
    return out


def actualizacion() -> dict | None:
    """Última actualización incremental (scripts/actualizar_ranking.py, 26/12/2026): fecha, qué cambió y cuántas
    cuadrículas se recalcularon. None si nunca se corrió (datos del censo completo)."""
    ruta = os.path.join(DATOS, "actualizacion_ranking.json")
    if not os.path.exists(ruta):
        return None
    try:
        with open(ruta, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    out = {k: d.get(k) for k in ("fecha", "catastro", "reservadas", "geologia", "celdas_recalculadas", "duracion_min",
                                 "censo_inicial", "con_error")}
    out["pendientes"] = len(d.get("pendientes") or [])   # GEOCATMIN no respondió: con sus datos anteriores, se reintentan
    return out


def resumen() -> dict:
    fs = filas()
    return {"total": len(fs), "actualizacion": actualizacion(), "con_tipos": any("tipos_km2" in f for f in fs), "con_vidrio": bool(vidrio()), "con_descripcion": bool(descripcion()),
            "con_supermaduras": any("sm" in f for f in fs), "pesos_prioridad": PESO_PRIORIDAD, "min_km2_sm": MIN_KM2_SM,
            "orden_supermadurez": [{"id": k, "rango": i + 1, "motivo": m} for i, (k, m) in enumerate(ORDEN_SUPERMADUREZ)],
            "sm_km2_total": round(sum(f.get("sm_km2", 0) for f in fs)),
            "km2_total": round(sum(f["km2"] for f in fs)),
            "grupos": {f"{c}_{'selva' if s else 'sin_selva'}": sum(1 for f in fs if f["carta"] == c and f["selva"] == s)
                       for c in ("50K", "100K") for s in (False, True)}}


# ---- RANKING POR MATERIA PRIMA (09/12/2026): dolomita (con mármol), feldespato potásico y sódico.
# datos/censo_materias.json (scripts/censo_materias.py): carta 1:50 000 (1:100 000 solo sin 1:50 000) leída con
# lectura_materias + evidencia de los boletines + química a ≤ 10 km + catastro en vivo de las P1/P2 y las ≤ 150 km.
_cache_mat: dict = {"mtime": None, "datos": None}


def materias_disponibles() -> list[str]:
    d = _censo_materias()
    return list((d.get("materias") or {}).keys())


def _censo_materias() -> dict:
    ruta = os.path.join(DATOS, "censo_materias.json")
    try:
        m = os.path.getmtime(ruta)
    except OSError:
        return {}
    if _cache_mat["mtime"] != m:
        with open(ruta, encoding="utf-8") as fh:
            _cache_mat.update(datos=json.load(fh), mtime=m)
    return _cache_mat["datos"]


def materia(material: str) -> dict | None:
    """Filas del ranking de una materia prima con la evidencia de los boletines ya resuelta (sin geometrías)."""
    d = _censo_materias()
    m = (d.get("materias") or {}).get(material)
    if not m:
        return None
    ev = d.get("evidencias") or {}
    filas = []
    for f in m["filas"]:
        e = ev.get(f.get("evid")) if f.get("evid") else None
        bol = None
        if e:
            es = e.get("estratigrafia") or {}
            bol = {"n_paginas": e.get("n_paginas"), "niveles": e.get("niveles"), "cita": e.get("cita"),
                   "antecedentes": e.get("antecedentes") or [], "otras_citas": e.get("otras_citas") or [],
                   "boletines": e.get("boletines"), "quimica": (e.get("quimica") or [])[:3],
                   "espesor": (es.get("espesor") or [])[:2], "contacto": (es.get("contacto") or [])[:1]}
        fila = {**{k: v for k, v in f.items() if k != "evid"}, "boletin": bol}
        if material in contacto.MATERIAS:
            # ¿ígnea MÁS JOVEN junto a su carbonato? (posible dolomitización o mármol/skarn de contacto; no cambia P1–P3)
            fila["contacto"] = contacto.resumen(f["codigo"], [(f.get("mejor") or {}).get("unidad")]
                                                + [o.get("unidad") for o in f.get("otras") or []], material)
        filas.append(fila)
    return {"material": material, "nombre": m["nombre"], "actualizado": d.get("actualizado"), "actualizacion": actualizacion(),
            "filas": filas}


def materia_celda(material: str, codigo: str) -> dict | None:
    """Fila del ranking de esa materia prima para una cuadrícula (hoja de resultados de la app) o None."""
    r = materia(material)
    if not r:
        return None
    return next(({**f, "total": len(r["filas"])} for f in r["filas"] if f["codigo"] == codigo), None)


# ---- RANKING POR ESTUDIOS LOCALES (31/12/2026, pedido del usuario: «ME interesa primero la parte local»):
# datos/ranking_local.json (scripts/ranking_local.py) = cada mención de la búsqueda por palabras clave en los documentos
# a <= 300 km de la planta, ubicada en su cuadrícula (lugar nombrado, punto del informe técnico o la unidad en el área
# de una carta local). Aquí se le une lo de la carta y la ruta AL DÍA (cambian con la actualización del ranking) y se
# ordena: nivel efectivo (la química citada buena vale como alta) → nivel del texto → química → certeza → documentos
# que la describen → lectura de la carta → km; cada fila lleva además el % libre y utilizable de la cuadrícula.
_cache_loc: dict = {"mtime": None, "datos": None}
_ORD_CARTA = {"alta": 0, "media": 1, "baja": 2, "no": 3}


def _local_json() -> dict:
    ruta = os.path.join(DATOS, "ranking_local.json")
    try:
        m = os.path.getmtime(ruta)
    except OSError:
        return {}
    if _cache_loc["mtime"] != m:
        with open(ruta, encoding="utf-8") as fh:
            _cache_loc.update(datos=json.load(fh), mtime=m)
    return _cache_loc["datos"]


_cache_libre: dict = {"clave": None, "datos": {}}


def _libre_celdas() -> dict:
    """{cuadrícula: {util_pct, libre_pct}} del catastro de los rankings (censo de libres de la sílice y el de las materias
    primas): el % libre y utilizable es de la cuadrícula (sin derechos mineros, áreas protegidas, ciudad, chacras ni
    vías), sirve para cualquier materia prima. Sin dato = la cuadrícula no entró en esos censos."""
    rutas = [os.path.join(DATOS, n) for n in ("libres_materias.json", "censo_libres.json")]
    clave = tuple(os.path.getmtime(r) if os.path.exists(r) else 0 for r in rutas)
    if _cache_libre["clave"] != clave:
        out = {}
        try:
            with open(rutas[0], encoding="utf-8") as fh:
                for k, v in json.load(fh).items():
                    if isinstance(v, dict) and v.get("ok") and "|" in k:
                        out[k.split("|", 1)[1]] = {"util_pct": v.get("util_pct"), "libre_pct": v.get("libre_pct")}
        except (OSError, ValueError):
            pass
        for k, v in _leer("censo_libres.json").items():
            if isinstance(v, dict) and v.get("ok"):
                out[k] = {"util_pct": v.get("util_pct_celda"), "libre_pct": v.get("libre_pct_celda")}
        _cache_libre.update(clave=clave, datos=out)
    return _cache_libre["datos"]


_cache_figs: dict = {"clave": None, "info": {}, "pub": set()}


def _figuras_info() -> tuple[dict, set]:
    """Figuras de los documentos por nombre de imagen (figuras_biblioteca.json) y las publicadas (con su JPG)."""
    ruta = os.path.join(DATOS, "figuras_biblioteca.json")
    carpeta = os.path.join(DATOS, "figuras_boletines")
    try:
        clave = (os.path.getmtime(ruta), os.path.getmtime(carpeta))
    except OSError:
        return {}, set()
    if _cache_figs["clave"] != clave:
        try:
            with open(ruta, encoding="utf-8") as fh:
                figs = json.load(fh).get("figuras") or []
        except (OSError, ValueError):
            figs = []
        try:
            pub = set(os.listdir(carpeta))
        except OSError:
            pub = set()
        _cache_figs.update(clave=clave, info={f["imagen"]: f for f in figs if f.get("imagen")}, pub=pub)
    return _cache_figs["info"], _cache_figs["pub"]


def fotos_locales(imagenes) -> list[dict]:
    """FOTOS DE LOS ESTUDIOS LOCALES (02/01/2027, pedido del usuario: «no me muestras imágenes de las zonas locales»):
    detalle de las fotos que scripts/ranking_local.py une a una mención (solo las publicadas, con su JPG): leyenda
    original, tipo, documento, año y página. La imagen se sirve en GET /biblioteca/figura/{imagen}."""
    info, pub = _figuras_info()
    out = []
    for img in imagenes or []:
        f = info.get(img)
        if f and img in pub:
            out.append({"imagen": img, "titulo": f.get("titulo") or "", "tipo": f.get("tipo") or "foto",
                        "doc": f.get("codigo"), "anio": f.get("anio"), "pagina": f.get("pagina"), "ancho": f.get("ancho"),
                        "alto": f.get("alto"), "ocr": bool(f.get("ocr")), "archivo": f.get("archivo")})
    return out


def local(material: str) -> dict | None:
    d = _local_json()
    m = (d.get("materias") or {}).get(material)
    if m is None:
        return None
    if material == "arena_silicea":
        carta = {f["codigo"]: {"nivel": f["nivel"], "unidad": f["unidad"], "puesto": f["puesto"], "km2_libre": f["km2_libre"],
                               "selva": f["selva"], "ruta": f.get("ruta"), "quimica": f.get("quimica_cerca")}
                 for f in descripcion()}
    else:
        r = materia(material) or {}
        carta = {f["codigo"]: {"nivel": f["nivel"], "unidad": (f.get("mejor") or {}).get("unidad"), "puesto": f["puesto"],
                               "prioridad": f["prioridad"], "ruta": f.get("ruta"),
                               "ha_libre_util": (f.get("libre") or {}).get("ha_interes_util"),
                               "libre_pct": (f.get("libre") or {}).get("libre_pct")}
                 for f in r.get("filas") or []}
    viales = _leer("rutas_ranking.json")
    libres = _libre_celdas()
    _, pub = _figuras_info()
    filas = []
    for c in m.get("celdas") or []:
        ca = carta.get(c["codigo"])
        ruta = (ca or {}).get("ruta") or {k: x for k, x in (viales.get(c["codigo"]) or {}).items() if k != "t"} or None
        fotos = [x for x in c.get("fotos") or [] if x in pub]
        # «puntos» (todas las menciones con coordenadas) y el detalle de las fotos solo van en local_celda(): la lista
        # entera lleva cuántas fotos hay y la primera (miniatura)
        fila = {**{k: v for k, v in c.items() if k not in ("puntos", "fotos")},
                "carta": {k: v for k, v in ca.items() if k != "ruta"} if ca else None, "ruta": ruta,
                "libre": libres.get(c["codigo"]), "n_fotos": len(fotos), "foto": fotos[0] if fotos else None}
        if material in contacto.MATERIAS:
            fila["contacto"] = contacto.resumen(c["codigo"], list(c.get("unidades") or []) + [(ca or {}).get("unidad")], material)
        filas.append(fila)

    def km_via(f):
        return f["ruta"]["km_total"] if f.get("ruta") and f["ruta"].get("km_total") else f["km_fabrica"] * 1.35
    filas.sort(key=lambda f: (*f["k"], _ORD_CARTA.get((f["carta"] or {}).get("nivel"), 4), km_via(f)))
    for i, f in enumerate(filas, 1):
        f["puesto"] = i
    return {"material": material, "nombre": m.get("nombre"), "generado": d.get("generado"), "lectura": d.get("lectura"),
            "radio_km": d.get("radio_km"), "sin_ubicar": m.get("sin_ubicar", 0), "documentos": d.get("documentos") or {},
            "actualizacion": actualizacion(), "filas": filas}


def local_celda(material: str, codigo: str) -> dict | None:
    r = local(material)
    if not r:
        return None
    f = next((x for x in r["filas"] if x["codigo"] == codigo), None)
    if not f:
        return None
    docs = r["documentos"]
    crudo = next((c for c in ((_local_json().get("materias") or {}).get(material) or {}).get("celdas") or []
                  if c.get("codigo") == codigo), {})
    puntos = crudo.get("puntos") or []
    usados = set(f["docs"]) | {e.get("doc") for e in f.get("antecedentes", [])} \
        | {(e.get("superada_por") or {}).get("doc") for e in f.get("antecedentes", [])} | {x.get("doc") for x in puntos}
    usados.discard(None)
    return {**f, "puntos": puntos, "total": len(r["filas"]), "documentos": {c: docs[c] for c in usados if c in docs},
            "fotos": fotos_locales(crudo.get("fotos"))}
