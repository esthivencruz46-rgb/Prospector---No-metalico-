"""CATASTRO DEL RANKING POR MATERIA PRIMA (24/12/2026; antes se hizo a mano para dolomita y feldespatos el 09/12/2026).
Para las cuadrículas de datos/censo_materias.json de una materia prima —todas las P1, las P2 a ≤ KM_P2 km de la planta
(en recta) y cualquiera a ≤ 150 km— corre geocatmin_rmi.buscar EN VIVO (geología de la materia prima, áreas protegidas,
derechos mineros, áreas libres y utilizables) y guarda el resumen en datos/libres_materias.json con la clave
«material|código». Reanudable: no repite las que ya tienen «ok». 3 cuadrículas a la vez (como el barrido).
Después hay que volver a correr scripts/censo_materias.py para que el ranking las muestre.
Uso (desde backend/):  python scripts/libres_materias.py caliza [km_p2=400] [máximo]"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
import geocatmin_rmi  # noqa: E402
import materias_primas  # noqa: E402,F401  (carga las materias primas del usuario en MATERIALES)
from censo_materias import limites  # noqa: E402

DATOS = AQUI / "datos"
SALIDA = DATOS / "libres_materias.json"


def resumen(r: dict) -> dict:
    lib = r.get("libres") or {}
    zonas = [{"clase": a.get("clase"), "unidad": a.get("unidad"), "motivo": a.get("motivo"), "ha": round(a.get("area_ha") or 0, 1),
              "libre_pct": a.get("libre_pct"), "util_pct": a.get("util_pct"), "negociable_pct": a.get("negociable_pct")}
             for a in r.get("afloramientos") or []]
    ha = sum(z["ha"] for z in zonas)
    ha_util = sum(z["ha"] * (z["util_pct"] or 0) / 100 for z in zonas)
    cons = sorted(lib.get("concesiones") or [], key=lambda c: -(c.get("ha") or 0))[:12]
    return {"ok": bool(lib), **{k: lib.get(k) for k in ("libre_pct", "util_pct", "por_liberarse_pct", "negociable_pct", "n_concesiones")},
            "concesiones": [{k: c.get(k) for k in ("codigo", "nombre", "titular", "estado", "sustancia", "ha", "pct")} for c in cons],
            "zonas": zonas,
            "restricciones": [{k: x.get(k) for k in ("nombre", "tipo", "nivel")} for x in (r.get("restricciones") or [])][:8],
            "avisos": r.get("avisos") or [], "ha_interes_util": round(ha_util, 1), "ha_interes": round(ha, 1),
            "consultado": time.strftime("%Y-%m-%d")}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    mat = sys.argv[1]
    km_p2 = float(sys.argv[2]) if len(sys.argv) > 2 else 400
    tope = int(sys.argv[3]) if len(sys.argv) > 3 else None
    filas = json.loads((DATOS / "censo_materias.json").read_text(encoding="utf-8"))["materias"][mat]["filas"]
    hecho = json.loads(SALIDA.read_text(encoding="utf-8")) if SALIDA.exists() else {}
    cand = [f for f in filas if f["prioridad"] == 1 or (f["prioridad"] == 2 and f["km_fabrica"] <= km_p2) or f["km_fabrica"] <= 150]
    pend = [f for f in cand if not (hecho.get(f"{mat}|{f['codigo']}") or {}).get("ok")]
    pend.sort(key=lambda f: (f["prioridad"], f["km_fabrica"]))
    if tope:
        pend = pend[:tope]
    print(f"{mat}: {len(cand)} candidatas · {len(cand) - len(pend)} ya consultadas · {len(pend)} por consultar", flush=True)
    t0 = time.time()

    def guardar():
        tmp = SALIDA.with_suffix(".tmp")
        tmp.write_text(json.dumps(hecho, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, SALIDA)

    def uno(f):
        o, s, e, n = limites(f["codigo"])
        anillo = [[o, s], [e, s], [e, n], [o, n], [o, s]]
        for intento in range(2):
            try:
                return f, resumen(geocatmin_rmi.buscar(mat, anillo))
            except Exception as ex:  # noqa: BLE001
                err = f"{type(ex).__name__}: {str(ex)[:120]}"
                time.sleep(5)
        return f, {"ok": False, "error": err}

    with ThreadPoolExecutor(3) as ex:
        futs = [ex.submit(uno, f) for f in pend]
        for i, fu in enumerate(as_completed(futs), 1):
            f, r = fu.result()
            hecho[f"{mat}|{f['codigo']}"] = r
            if i % 5 == 0 or i == len(pend):
                guardar()
            print(f"{i}/{len(pend)} {f['codigo']} P{f['prioridad']} {f['km_fabrica']} km → "
                  f"{'libre ' + str(r.get('libre_pct')) + ' % · ' + str(r.get('ha_interes_util')) + ' ha útiles' if r.get('ok') else r.get('error')}"
                  f" ({time.time() - t0:.0f} s)", flush=True)
    guardar()


if __name__ == "__main__":
    main()
