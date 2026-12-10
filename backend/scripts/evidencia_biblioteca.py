"""EVIDENCIA DE LOS BOLETINES para el ranking bibliográfico (29/11/2026, pedido del usuario: que lo leído de los
boletines —texto y OCR— alimente el ranking y el informe).

Para cada cuadrícula de datos/censo_descripcion.json y cada unidad de su carta, busca en la biblioteca
(datos/biblioteca.sqlite) SOLO en los boletines cuyo polígono (SERV_BOLETINES, scripts/supermaduras/boletines_geom.json)
cubre la cuadrícula, las páginas que nombran la unidad («Formación Chimú», «Fm. Chimú», «Grupo Yura»…; un nombre
común como «Inca» o «Santa» exige el prefijo), y de ellas:
  · la mejor CITA para vidrio = el párrafo alrededor de la mención calificado con vidrio_desc.aptitud (misma regla que
    la descripción de la carta), con boletín, página y si salió de OCR;
  · QUÍMICA citada en esas páginas: SiO2 (50–100 %) y Fe2O3 (< 20 %) escritos junto a la fórmula;
  · n.º de páginas que la nombran.
Boletines REGIONALES (Serie B, compendio, Serie A de > 4 hojas): solo cuentan las menciones que nombran cerca una
localidad de la cuadrícula (localidad.py, 10/12/2026).
Salida: datos/evidencia_biblioteca.json  {actualizado, celdas: {código: {unidad: {...}}}}.
Uso (desde backend/):  python scripts/evidencia_biblioteca.py   (~1–3 min)"""
import json
import sqlite3
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
import biblioteca as b  # noqa: E402
from evidencia_bib import SALIDA, coberturas, evidencia_local, nombre_clave  # noqa: E402
import ranking  # noqa: E402
from shapely.geometry import Point  # noqa: E402



def main() -> None:
    t0 = time.time()
    c = sqlite3.connect(b.DB)
    locales = {r[0] for r in c.execute("SELECT codigo FROM boletines WHERE codigo IS NOT NULL")}
    cob = {k: v for k, v in coberturas().items() if k in locales}
    print(f"{len(locales)} boletines en la biblioteca, {len(cob)} con polígono de cobertura")
    celdas = json.loads((AQUI / "datos" / "censo_descripcion.json").read_text(encoding="utf-8"))["celdas"]
    cache: dict = {}
    out: dict = {}
    for cod, v in celdas.items():
        lat, lon = ranking._centro(cod)
        pt = Point(lon, lat)
        bols = sorted(k for k, polys in cob.items() if any(p.contains(pt) for p in polys))
        if not bols:
            continue
        unidades = {x["unidad"] for x in v.get("descripciones", [])} | ({v["mejor"]["unidad"]} if v.get("mejor") else set())
        res = {}
        for u in unidades:
            k = nombre_clave(u)
            if not k:
                continue
            # los boletines regionales dependen de la localidad: si alguna mención nombra una de la cuadrícula, la
            # evidencia es propia de ella
            e, propia = evidencia_local(c, k, bols, lat, lon, cob, {k})
            ck = f"{k}|{','.join(bols)}" + (f"|{cod}" if propia else "")
            if ck not in cache:
                cache[ck] = {**e, "boletines": bols} if e else None
            if cache[ck]:
                res[u] = ck
        if res:
            out[cod] = res
    # cada evidencia (unidad × juego de boletines) va UNA vez; las cuadrículas solo la referencian
    ev = {k: v for k, v in cache.items() if v}
    SALIDA.write_text(json.dumps({"actualizado": time.strftime("%Y-%m-%d %H:%M"), "evidencias": ev, "celdas": out},
                                 ensure_ascii=False), encoding="utf-8")
    n_cita = sum(1 for r in out.values() for k in r.values() if ev[k]["cita"])
    n_q = sum(1 for r in out.values() for k in r.values() if ev[k]["quimica"])
    print(f"{len(out)} cuadrículas con evidencia · {n_cita} unidades con cita · {n_q} con química · "
          f"{time.time() - t0:.0f} s → {SALIDA.name}")


if __name__ == "__main__":
    main()
