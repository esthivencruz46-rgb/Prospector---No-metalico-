"""Carbonatos con roca ígnea MÁS JOVEN alrededor: posible dolomitización o mármol/skarn de contacto (31/12/2026, pedido
del usuario: «las dolomías se forman por metasomatismo… si la formación tiene a los alrededores roca intrusiva o volcánica,
siempre y cuando la ígnea haya sido DESPUÉS de la carbonatada»).

Los datos se precalculan para todo el Perú con scripts/contacto_igneo.py (copia local de la geología + edad de cada
polígono de la carta 1:50 000 de GEOCATMIN) y se publican:
- datos/contacto_igneo.json: por cuadrícula 1:25 000, cada unidad carbonatada con sus ígneas más jóvenes a ≤ 3 km
  (tipo, código, edad, relación, distancia), las hectáreas a ≤ 1 km (aureola) y las ígneas más antiguas descartadas;
- datos/contacto_zonas.json: los polígonos de las aureolas (polilínea de Google) para el mapa y para medir dentro de
  una concesión o un petitorio.
Aquí solo se leen (sin consultar GEOCATMIN), así también funciona en Render.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading

AQUI = os.path.dirname(os.path.abspath(__file__))
RUTA_CELDAS = os.path.join(AQUI, "datos", "contacto_igneo.json")
RUTA_ZONAS = os.path.join(AQUI, "datos", "contacto_zonas.json")
MATERIAS = ("dolomita", "caliza")
# clase de aureola: «seg» intrusivo/subvolcánico más joven con certeza · «pos» posiblemente más joven (las edades se
# superponen) · «vol» solo un volcánico más joven (las lavas que cubren a una caliza la alteran poco)
CLASES = ("seg", "pos", "vol")
NOMBRE_CLASE = {"seg": "intrusivo más joven", "pos": "intrusivo posiblemente más joven", "vol": "volcánico más joven"}
CATEGORIA = {"seg": "A", "pos": "B", "vol": "C"}
CONTACTO_M = 100          # ≤ 100 m = en contacto
AUREOLA_M = 1000          # aureola = carbonato a ≤ 1 km de la ígnea
VECINOS_M = 3000          # se buscan ígneas a ≤ 3 km
MIN_HA = 2.0              # hectáreas mínimas de aureola para la categoría de la cuadrícula

AVISO = {
    "dolomita": ("La dolomita de contacto o hidrotermal (junto a un intrusivo) suele ser FERROSA: verificar el Fe2O3 con "
                 "química antes de pensar en vidrio. La dolomía sedimentaria del Grupo Pucará no depende de un intrusivo."),
    "caliza": ("Junto a un intrusivo más joven la caliza puede estar recristalizada (mármol) o convertida en skarn "
               "(granate, wollastonita, hierro, sulfuros): verificar la pureza con química."),
}
_TIPO = {"intrusivo": "intrusivo", "subvolcanico": "subvolcánico", "volcanico": "volcánico"}

_cache: dict = {}
_candado = threading.Lock()


def relacion(cmin, cmax, imin, imax) -> str:
    """Edad de la ígnea frente al carbonato (Ma): «joven» = la ígnea es más joven con certeza (su edad máxima ≤ la mínima
    del carbonato) · «antiguo» = más antigua (no pudo alterarlo) · «posible» = los rangos se superponen pero la ígnea
    puede ser más joven · «contemporaneo» · «sin_edad»."""
    if None in (cmin, cmax, imin, imax):
        return "sin_edad"
    if imax <= cmin + 1e-6:
        return "joven"
    if imin >= cmax - 1e-6:
        return "antiguo"
    if imin < cmin:
        return "posible"
    return "contemporaneo"


def _leer(ruta: str):
    try:
        mt = os.path.getmtime(ruta)
    except OSError:
        return None
    with _candado:
        v = _cache.get(ruta)
        if v and v[0] == mt:
            return v[1]
    with open(ruta, encoding="utf-8") as fh:
        datos = json.load(fh)
    if ruta == RUTA_ZONAS:
        datos["_cajas"] = [z["b"] for z in datos.get("zonas") or []]
    with _candado:
        _cache[ruta] = (mt, datos)
    return datos


def disponible() -> bool:
    return os.path.exists(RUTA_CELDAS)


# ---------------------------------------------------------------- textos
def corto(nombre: str | None) -> str:
    t = (nombre or "").strip()
    t = re.sub(r"(?i)^s[uú]per\s*unidad\b", "S.U.", t)
    t = re.sub(r"(?i)^formaci[oó]n\b", "Fm.", t)
    t = re.sub(r"(?i)^grupo\b", "Gr.", t)
    return t


def edad_txt(edad) -> str:
    if not edad or edad[0] is None:
        return "sin edad"
    a, b = edad

    def f(x):
        return f"{x:.0f}" if x >= 10 else (f"{x:.1f}".replace(".", ",").replace(",0", "") if x else "0")
    return f"{f(a)}–{f(b)} Ma" if abs(b - a) > 0.05 else f"{f(a)} Ma"


def distancia_txt(m) -> str:
    if m is None:
        return ""
    if m <= CONTACTO_M:
        return "en contacto"
    if m < 1000:
        return f"a {round(m / 10) * 10:.0f} m"
    return f"a {m / 1000:.1f} km".replace(".", ",")


_SIN_NOMBRE = re.compile(r"(?i)^(sin denominaci|unidad sin nombre|sin nombre)")


def nombre_ignea(i: dict) -> str:
    """«S.U. Tiabaya»; las «Sin denominación» con su roca («Diorita sin nombre»)."""
    n = i.get("unidad") or ""
    if _SIN_NOMBRE.search(n):
        r = i.get("roca") or _TIPO.get(i.get("tipo"), "cuerpo")
        return f"{r[:1].upper()}{r[1:]} sin nombre"
    return corto(n)


def texto_ignea(i: dict) -> str:
    """«S.U. Tiabaya, 72–100 Ma, en contacto»."""
    return f"{nombre_ignea(i)}, {edad_txt(i.get('edad'))}, {distancia_txt(i.get('m'))}"


# ---------------------------------------------------------------- consultas
def celda(codigo: str) -> dict | None:
    """La cuadrícula con sus unidades carbonatadas (None = sin carbonato en la carta o sin datos)."""
    d = _leer(RUTA_CELDAS)
    if not d:
        return None
    c = (d.get("celdas") or {}).get(codigo)
    if c is None:
        return None
    return {**c, "codigo": codigo}


def metodo() -> dict:
    d = _leer(RUTA_CELDAS) or {}
    return {"fecha": d.get("fecha"), **(d.get("metodo") or {})}


def orden_ignea(i: dict) -> tuple:
    """Orden de las ígneas de una unidad: primero las que están a ≤ 1 km (las que dan la aureola y su categoría), luego
    intrusivo seguro → posible → volcánico y, al final, la más cercana. Así la «principal» coincide con la categoría:
    un intrusivo seguro a 2,3 km no pasa delante del posible que está en contacto."""
    m = i.get("m") or 0
    return (m > AUREOLA_M, CLASES.index(i["clase"]) if i.get("clase") in CLASES else 9, m)


def _mejor_ignea(u: dict) -> dict | None:
    """La ígnea más joven que más pesa para la unidad (ver `orden_ignea`)."""
    ig = u.get("igneas") or []
    return min(ig, key=orden_ignea) if ig else None


def _cat_unidad(u: dict) -> str:
    a = u.get("aureola") or {}
    for k in CLASES:
        if (a.get(k) or 0) >= MIN_HA:
            return CATEGORIA[k]
    return ""


def resumen(codigo: str, unidades: list[str] | None = None, material: str | None = None) -> dict | None:
    """Resumen corto para una fila del ranking: la unidad carbonatada de la fila (si la carta la tiene en la cuadrícula)
    o, si no, la de la cuadrícula que más se acerca a una ígnea más joven."""
    c = celda(codigo)
    if not c or not c.get("unidades"):
        return None
    import evidencia_bib as ev
    us = c["unidades"]
    propia = None
    for nom in unidades or []:
        propia = next((u for u in us if ev.coincide_unidad(nom, u.get("unidad")) or ev.coincide_unidad(u.get("unidad"), nom)), None)
        if propia:
            break
    orden = {"A": 0, "B": 1, "C": 2, "": 3}
    u = propia or min(us, key=lambda x: (orden[_cat_unidad(x)], -((x.get("aureola") or {}).get("seg", 0)
                                                                   + (x.get("aureola") or {}).get("pos", 0)), -(x.get("ha") or 0)))
    cat = _cat_unidad(u)
    i = _mejor_ignea(u)
    out = {"cat": cat, "cat_celda": c.get("categoria") or "", "unidad": u.get("unidad"), "codigo_unidad": u.get("codigo"),
           "edad_unidad": u.get("edad"), "misma_unidad": propia is not None, "ha": u.get("ha"),
           "aureola_ha": round(sum((u.get("aureola") or {}).get(k, 0) for k in ("seg", "pos"))),
           "aureola_vol_ha": round((u.get("aureola") or {}).get("vol", 0)),
           "huellas": u.get("huellas") or [], "pucara": bool(u.get("pucara"))}
    if i:
        out.update({"ignea": i.get("unidad"), "codigo_ignea": i.get("codigo"), "tipo": i.get("tipo"),
                    "edad_ignea": i.get("edad"), "relacion": i.get("relacion"), "clase": i.get("clase"), "m": i.get("m"),
                    "texto": texto_ignea(i)})
    if material in AVISO and cat in ("A", "B"):
        out["aviso"] = AVISO[material]
    return out


def celdas_resumen() -> list:
    """[código, categoría, ha de aureola intrusiva, ha de carbonato] de todas las cuadrículas (vista lejana del mapa)."""
    d = _leer(RUTA_CELDAS) or {}
    out = []
    for cod, c in (d.get("celdas") or {}).items():
        a = c.get("aureola_ha") or {}
        out.append([cod, c.get("categoria") or "", round((a.get("seg") or 0) + (a.get("pos") or 0)), round(c.get("carbonato_ha") or 0)])
    return out


def _ignea(d: dict, ii: int, m) -> dict:
    nom, cod, tipo, emin, emax, *resto = d["ign"][ii]
    i = {"unidad": nom, "codigo": cod, "tipo": tipo, "tipo_txt": _TIPO.get(tipo, tipo), "roca": resto[0] if resto else "",
         "edad": [emin, emax] if emin is not None else None, "m": m}
    i["nombre"] = nombre_ignea(i)
    return i


def _carb(d: dict, ci: int) -> dict:
    nom, cod, emin, emax, esc = d["carb"][ci]
    return {"unidad": nom, "codigo": cod, "edad": [emin, emax] if emin is not None else None, "escala": esc}


def zonas(sur: float, oeste: float, norte: float, este: float, maximo: int = 6000) -> dict:
    """Aureolas cuyo recuadro toca el recuadro pedido (anillos en polilínea de Google, como la geología sin conexión)."""
    d = _leer(RUTA_ZONAS)
    if not d:
        return {"zonas": [], "disponible": False}
    out = []
    for n, (z, (x0, y0, x1, y1)) in enumerate(zip(d["zonas"], d["_cajas"])):
        if x1 < oeste or x0 > este or y1 < sur or y0 > norte:
            continue
        out.append({"id": n, "clase": z["t"], "ha": z["ha"], "carbonato": _carb(d, z["c"]),
                    "igneas": [_ignea(d, ii, m) for ii, m in z["i"]], "g": z["g"]})
        if len(out) >= maximo:
            break
    return {"zonas": out, "disponible": True, "truncado": len(out) >= maximo, "fecha": d.get("fecha")}


def _decodificar(s: str) -> list:
    """Polilínea de Google (precisión 1e-5) → [(lon, lat)]."""
    pts, i, lat, lon = [], 0, 0, 0
    while i < len(s):
        vals = []
        for _ in range(2):
            res, sh = 0, 0
            while True:
                b = ord(s[i]) - 63
                i += 1
                res |= (b & 0x1f) << sh
                sh += 5
                if b < 0x20:
                    break
            vals.append(~(res >> 1) if res & 1 else res >> 1)
        lat += vals[0]
        lon += vals[1]
        pts.append((lon / 1e5, lat / 1e5))
    return pts


def _geom_zona(z: dict):
    from shapely.geometry import MultiPolygon, Polygon
    pols = []
    for anillos in z["g"]:
        ext = _decodificar(anillos[0])
        if len(ext) < 3:
            continue
        pols.append(Polygon(ext, [_decodificar(h) for h in anillos[1:] if len(h) > 4]))
    return MultiPolygon(pols).buffer(0) if pols else None


def _ha(g) -> float:
    if g is None or g.is_empty:
        return 0.0
    return g.area * 110.6 * 111.32 * math.cos(math.radians(g.centroid.y)) * 100


def en_area(geometria: dict) -> dict:
    """Aureolas DENTRO de un área (concesión, petitorio): hectáreas por unidad carbonatada y clase, con sus ígneas."""
    from shapely.geometry import shape
    d = _leer(RUTA_ZONAS)
    area = shape(geometria).buffer(0)
    if not d or area.is_empty:
        return {"unidades": [], "area_ha": round(_ha(area), 1)}
    x0, y0, x1, y1 = area.bounds
    por = {}
    for z, (a0, b0, a1, b1) in zip(d["zonas"], d["_cajas"]):
        if a1 < x0 or a0 > x1 or b1 < y0 or b0 > y1:
            continue
        g = _geom_zona(z)
        if g is None or not g.intersects(area):
            continue
        h = _ha(g.intersection(area))
        if h < 0.05:
            continue
        cb = _carb(d, z["c"])
        u = por.setdefault(cb["unidad"], {**cb, "aureola": {k: 0.0 for k in CLASES}, "igneas": {}})
        u["aureola"][z["t"]] += h
        for ii, m in z["i"]:
            ig = _ignea(d, ii, m)
            clave = (ig["unidad"], ig["codigo"])
            if clave not in u["igneas"] or (m or 0) < (u["igneas"][clave]["m"] or 0):
                u["igneas"][clave] = {**ig, "clase": z["t"]}
    unidades = []
    for u in por.values():
        u["aureola"] = {k: round(v, 1) for k, v in u["aureola"].items()}
        u["igneas"] = sorted(u["igneas"].values(), key=orden_ignea)[:4]
        unidades.append(u)
    unidades.sort(key=lambda u: -(u["aureola"]["seg"] + u["aureola"]["pos"] + u["aureola"]["vol"]))
    return {"unidades": unidades, "area_ha": round(_ha(area), 1)}
