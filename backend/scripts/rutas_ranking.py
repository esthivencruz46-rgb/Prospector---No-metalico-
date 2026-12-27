"""DISTANCIA POR CARRETERA a la planta (29/11/2026, mejora pedida por el usuario: ordenar y filtrar el ranking por
km reales y no en línea recta). Para las cuadrículas del ranking «Descripción» con aptitud alta o media, sin selva y a
≤ 900 km en línea recta, traza la ruta planta KEDA (San Vicente de Cañete) → centro de la cuadrícula con rutas.ruta
(Valhalla/OSM: pista, trocha y a pie) y guarda solo el resumen.
Salida: datos/rutas_ranking.json {actualizado, celdas: {código: {km_total, km_pista, km_trocha, km_a_pie, km_recta, fuente}}}
Reanudable (no repite las hechas en los últimos 30 días). ≤ 1 petición/s a los servicios públicos: ~3–4 s por ruta.
También traza las cuadrículas de datos/censo_materias.json (dolomita, feldespatos) a ≤ 900 km.
Uso (desde backend/):  python scripts/rutas_ranking.py [máximo]"""
import json
import os
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
import ranking  # noqa: E402
import rutas  # noqa: E402

SALIDA = AQUI / "datos" / "rutas_ranking.json"
KM_MAX = 900


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    # --solo-nuevas (26/12/2026, actualizar_ranking.py): solo las cuadrículas sin ruta; sin él, también se vuelven a
    # trazar las de más de 30 días
    solo_nuevas = "--solo-nuevas" in sys.argv
    nums = [a for a in sys.argv[1:] if a.isdigit()]
    tope = int(nums[0]) if nums else None
    hecho = json.loads(SALIDA.read_text(encoding="utf-8")).get("celdas", {}) if SALIDA.exists() else {}
    filas = [f for f in ranking.descripcion() if f["nivel"] in ("alta", "media") and not f["selva"] and f["km_fabrica"] <= KM_MAX]
    # también las cuadrículas del ranking por materia prima (dolomita, feldespatos; 10/12/2026): primero P1/P2
    cm = AQUI / "datos" / "censo_materias.json"
    if cm.exists():
        vistos = {f["codigo"] for f in filas}
        extra = [f for d in json.loads(cm.read_text(encoding="utf-8"))["materias"].values() for f in d["filas"]
                 if f["km_fabrica"] <= KM_MAX]
        for f in sorted(extra, key=lambda f: (f["prioridad"], f["km_fabrica"])):
            if f["codigo"] not in vistos:
                vistos.add(f["codigo"])
                filas.append(f)
    hoy = time.time()
    pend = [f for f in filas if not (hecho.get(f["codigo"]) and (solo_nuevas or hoy - hecho[f["codigo"]].get("t", 0) < 30 * 86400))]
    print(f"{len(filas)} cuadrículas candidatas · {len(filas) - len(pend)} ya trazadas · {len(pend)} por trazar", flush=True)
    if tope:
        pend = pend[:tope]
    t0 = time.time()

    def guardar():
        tmp = SALIDA.with_suffix(".tmp")
        tmp.write_text(json.dumps({"actualizado": time.strftime("%Y-%m-%d %H:%M"),
                                   "origen": {"nombre": "Planta KEDA · San Vicente de Cañete", "lat": ranking.FABRICA[0],
                                              "lon": ranking.FABRICA[1]}, "celdas": hecho},
                                  ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, SALIDA)

    for i, f in enumerate(pend, 1):
        lat, lon = ranking._centro(f["codigo"])
        try:
            r = rutas.ruta(ranking.FABRICA[0], ranking.FABRICA[1], lat, lon)
            s = r["resumen"]
            hecho[f["codigo"]] = {"km_total": r["km_total"], "km_pista": round(s["pista"], 1), "km_trocha": round(s["trocha"], 1),
                                  "km_a_pie": round(s["a_pie"], 1), "km_recta": r["km_linea_recta"],
                                  "fuente": "valhalla" if "Valhalla" in r["fuente"] else "osrm", "t": int(time.time())}
        except Exception as e:  # noqa: BLE001
            print("sin ruta", f["codigo"], type(e).__name__, str(e)[:80], flush=True)
        if i % 20 == 0 or i == len(pend):
            guardar()
            v = i / max(time.time() - t0, 1)
            print(f"{i}/{len(pend)} · faltan ~{(len(pend) - i) / v / 60:.0f} min", flush=True)
    guardar()
    print(f"listo: {len(hecho)} cuadrículas con ruta → {SALIDA.name}")


if __name__ == "__main__":
    main()
