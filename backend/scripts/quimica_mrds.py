"""Agrega a datos/quimica_materias.json las fichas de dolomita del MRDS del USGS (10/12/2026).

Son fichas que INGEMMET cargó en 1993–1994 a partir del «Reconocimiento y selección de depósitos no metálicos
en el departamento de Ica» (convenio CORDEICA-INGEMMET, 1986, cód. B1444) y del estudio de la mina Luz María
(Banco Minero, 1981). Fuente pública: https://mrdata.usgs.gov/mrds/ (dominio público). Correr desde backend/.
Idempotente: reemplaza las entradas con fuente MRDS.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from concesion import celda  # noqa: E402
from rutas import km_linea_recta  # noqa: E402

DATOS = Path(__file__).resolve().parent.parent / "datos"
FABRICA = (-13.0808, -76.3877)
FUENTE = "USGS MRDS (ficha de INGEMMET)"

MRDS = [
    {"sitio": "Piedras Azules (cantera)", "codigo": "MRDS 10100720", "ubic": "Ica / Pisco (35 km al SO de Ica)",
     "lat": -14.21446, "lon": -76.01638, "MgO": 23.70, "CaO": 31.27, "SiO2": 2.80, "Fe2O3": 0.36,
     "proyecto": "CORDEICA-INGEMMET (1986): Reconocimiento y selección de depósitos no metálicos en Ica, p. 23 (B1444)",
     "nota": "Fm. Marcona, masiva, violácea a rojiza, recristalizada por metamorfismo termal; aprovechable ≈ 50 × 50 m × 5 m. "
             "Acceso por carretera afirmada desde Ica (≈ 38 km)."},
    {"sitio": "Mina 11 (cantera, Marcona)", "codigo": "MRDS 10024236", "ubic": "Ica / Nasca / Marcona (acceso tajo 11)",
     "lat": -15.18942, "lon": -75.12747, "MgO": 24.28, "CaO": 29.52, "SiO2": 4.50, "Fe2O3": 2.77,
     "proyecto": "CORDEICA-INGEMMET (1986): Reconocimiento y selección de depósitos no metálicos en Ica, pp. 23–24 (B1444)",
     "nota": "Promedio de 32 taladros de Hierro Perú. Calcáreos dolomíticos recristalizados, algo silicificados, de la Fm. Marcona."},
    {"sitio": "Luz María (mina, Lacramarca)", "codigo": "MRDS 10003996", "ubic": "Áncash / Santa (margen derecha del río Lacramarca)",
     "lat": -8.94799, "lon": -78.44978, "MgO": round(22.33 * 40.30 / 84.31, 2), "CaO": round(22.57 * 56.08 / 100.09, 2),
     "SiO2": None, "Fe2O3": None,
     "proyecto": "Asesores Empresariales Continental (1981): Estudio de la mina Luz María de dolomita de Lacramarca (Banco Minero, B2336)",
     "nota": "Caliza dolomítica en exploración por cateos, ≈ 400 ha; recursos in situ 650 Mt (1981). El análisis da 22,57 % CaCO3 y "
             "22,33 % MgCO3 (MgO ≈ 10,7 %): dato incompleto, verificar."},
]


def grado(m: dict) -> str:
    mg, fe, si = m.get("MgO") or 0, m.get("Fe2O3"), m.get("SiO2")
    if mg >= 19 and fe is not None and fe <= 0.10 and si is not None and si <= 2:
        return "vidrio"
    if mg >= 18 and fe is not None and fe <= 0.30:
        return "casi"
    if mg >= 18:
        return "dolomítica"
    if mg >= 15:
        return "dolomítica baja (15–18 % MgO)"
    return "caliza dolomítica (< 15 % MgO)"


def main():
    ruta = DATOS / "quimica_materias.json"
    q = json.loads(ruta.read_text(encoding="utf-8"))
    q["dolomita"] = [m for m in q["dolomita"] if not str(m.get("fuente", "")).startswith(FUENTE)]
    for m in MRDS:
        q["dolomita"].append({"capa": "dolomia", **m, "hoja": None, "celda": celda(m["lat"], m["lon"]),
                              "km": round(km_linea_recta(*FABRICA, m["lat"], m["lon"])),
                              "fuente": FUENTE + " · " + m["codigo"], "grado": grado(m)})
    ruta.write_text(json.dumps(q, ensure_ascii=False), encoding="utf-8")
    for m in q["dolomita"][-3:]:
        print(m["sitio"], m["celda"], m["km"], "km", m["grado"])


if __name__ == "__main__":
    main()
