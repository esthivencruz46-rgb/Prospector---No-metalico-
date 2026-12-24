"""RUTA DESDE LA ZONA MÁS CERCANA A UNA VÍA (24/12/2026, pedido del usuario para las cuadrículas de caliza sin ruta:
«tomar la zona de geología más cercana a carretera, luego de allí medir cuánto es y luego se le agrega lo de
carretera hacia la planta»).

Para las cuadrículas P1/P2 de una materia prima (datos/censo_materias.json) que NO tienen ruta al centro en
datos/rutas_ranking.json:
  1. zona = polígonos de la unidad que le da la prioridad («mejor») dentro de la cuadrícula, en la carta que usa
     (datos/geologia.sqlite; los que la lectura de la materia prima reconoce, o todos los de la unidad);
  2. punto de esa zona más cercano a una vía (red vial del MTC en GEOCATMIN y, desde ese punto, OpenStreetMap):
     distancia EN LÍNEA RECTA = tramo «sin vía»;
  3. ruta por carretera de ese punto de la vía a la planta (rutas.ruta, Valhalla/OSM);
  km_total = sin vía + carretera.
Salida: datos/rutas_zona.json {celdas: {"<materia>|<código>": {km_total, km_pista, km_trocha, km_a_pie (incluye el
tramo sin vía), km_sin_via, km_carretera, km_recta, punto_zona, punto_via, via, metodo: "zona", fuente, t}}}.
Reanudable (no repite las de los últimos 30 días). ≤ 1 petición/s a los servicios públicos.
Después: volver a correr scripts/censo_materias.py (usa esta ruta si la cuadrícula no tiene la del centro).
Uso (desde backend/): python scripts/rutas_zona.py [materia=caliza]"""
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI / "scripts"))
from shapely.geometry import box  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

import censo_materias as CM  # noqa: E402
import lectura_materias as L  # noqa: E402
import ranking  # noqa: E402
import rutas  # noqa: E402
import vias  # noqa: E402

SALIDA = AQUI / "datos" / "rutas_zona.json"


def zona_de(db, hojas50, f: dict, mat: str):
    """Polígonos de la unidad «mejor» de la fila dentro de su cuadrícula (o None)."""
    cod, uni = f["codigo"], f["mejor"]["unidad"]
    o, s, e, n = CM.limites(cod)
    cel = box(o, s, e, n)
    esc = f["mejor"].get("escala") or CM.escala_de(cod, hojas50)
    de_la_unidad, con_lectura = [], []
    for _pid, a, g in CM.poligonos(db, esc, o, s, e, n):
        u = CM.unidad_de(a)
        if u != uni and not L.misma_unidad(u, uni):
            continue
        parte = g.intersection(cel)
        if parte.is_empty or parte.area <= 0:
            continue
        de_la_unidad.append(parte)
        lect = L.leer(mat, a)
        if lect and lect["nivel"] != "no":
            con_lectura.append(parte)
    partes = con_lectura or de_la_unidad
    return unary_union(partes) if partes else None


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    mat = sys.argv[1] if len(sys.argv) > 1 else "caliza"
    cm = json.loads((AQUI / "datos" / "censo_materias.json").read_text(encoding="utf-8"))
    centro = (json.loads((AQUI / "datos" / "rutas_ranking.json").read_text(encoding="utf-8")).get("celdas") or {}) \
        if (AQUI / "datos" / "rutas_ranking.json").exists() else {}
    hecho = json.loads(SALIDA.read_text(encoding="utf-8")).get("celdas", {}) if SALIDA.exists() else {}
    filas = [f for f in cm["materias"][mat]["filas"] if f["prioridad"] <= 2 and f["codigo"] not in centro]
    hoy = time.time()
    pend = [f for f in filas if not (hecho.get(f"{mat}|{f['codigo']}") and hoy - hecho[f"{mat}|{f['codigo']}"].get("t", 0) < 30 * 86400)]
    print(f"{mat}: {len(filas)} cuadrículas P1/P2 sin ruta al centro · {len(filas) - len(pend)} ya hechas · {len(pend)} por trazar", flush=True)
    db = sqlite3.connect(AQUI / "datos" / "geologia.sqlite")
    hojas50 = hojas_50k(db)
    fab = ranking.FABRICA

    def guardar():
        tmp = SALIDA.with_suffix(".tmp")
        tmp.write_text(json.dumps({"actualizado": time.strftime("%Y-%m-%d %H:%M"),
                                   "origen": {"nombre": "Planta KEDA · San Vicente de Cañete", "lat": fab[0], "lon": fab[1]},
                                   "celdas": hecho}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, SALIDA)

    t0 = time.time()
    for i, f in enumerate(pend, 1):
        cod = f["codigo"]
        try:
            zona = zona_de(db, hojas50, f, mat)
            if zona is None:
                print("sin zona", cod, f["mejor"]["unidad"], flush=True)
                continue
            v = vias.cercana_a_zona(zona)
            if not v:
                print("sin vía a ≤ 25 km", cod, flush=True)
                continue
            pv, pz = v["punto_via"], v["punto_zona"]
            r = rutas.ruta(fab[0], fab[1], pv["lat"], pv["lon"])
            s = r["resumen"]
            sin_via = round(v["m"] / 1000, 2)
            hecho[f"{mat}|{cod}"] = {
                "km_total": round(r["km_total"] + sin_via, 1), "km_carretera": r["km_total"], "km_sin_via": sin_via,
                "km_pista": round(s["pista"], 1), "km_trocha": round(s["trocha"], 1), "km_a_pie": round(s["a_pie"] + sin_via, 1),
                "km_recta": round(rutas.km_linea_recta(fab[0], fab[1], pz["lat"], pz["lon"]), 1),
                "punto_zona": pz, "punto_via": pv, "via": v["via"], "unidad": f["mejor"]["unidad"], "metodo": "zona",
                "fuente": "valhalla" if "Valhalla" in r["fuente"] else "osrm", "t": int(time.time())}
            print(f"{cod}: {sin_via} km sin vía ({v['via']['tipo']} {v['via']['nombre']}) + {r['km_total']} km por carretera", flush=True)
        except Exception as e:  # noqa: BLE001
            print("error", cod, type(e).__name__, str(e)[:100], flush=True)
        if i % 10 == 0 or i == len(pend):
            guardar()
            print(f"{i}/{len(pend)} · {time.time() - t0:.0f} s", flush=True)
    guardar()
    print(f"listo: {sum(1 for k in hecho if k.startswith(mat + '|'))} cuadrículas de {mat} con ruta desde la zona → {SALIDA.name}")


def hojas_50k(db) -> set:
    """Hojas 1:50 000 con polígonos (misma regla de cartas que censo_materias.geologia)."""
    from shapely import wkb
    import concesion as C
    hojas = set()
    for (blob,) in db.execute("select wkb from pol where escala='50K'"):
        p = wkb.loads(blob).representative_point()
        cd = C.celda(p.y, p.x)
        if cd:
            hojas.add(cd.split("-")[0])
    return hojas


if __name__ == "__main__":
    main()
