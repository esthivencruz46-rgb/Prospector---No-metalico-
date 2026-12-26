"""Colores de la carta geológica por polígono para la capa de búsqueda de la laptop (geologia_texto.imagen).

Lee la copia de la geología que va en el APK (`frontend/public/geologia/`, la escribe geologia_offline.py con el
renderer oficial de GEOCATMIN: 50K por CODI, 100K por NAME) y guarda `datos/geologia_colores.json`
= {"50K": {OBJECTID: "#rrggbb"}, "100K": {…}}. Así la capa de búsqueda tiene los MISMOS colores que la carta sin
pedirle nada a GEOCATMIN. geologia_offline.py también lo escribe al terminar.

Uso (desde backend/):  python scripts/colores_geologia.py
"""
import json
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
BACK = os.path.dirname(AQUI)
TESELAS = os.path.join(os.path.dirname(BACK), "frontend", "public", "geologia")
SALIDA = os.path.join(BACK, "datos", "geologia_colores.json")


def desde_teselas(carpeta: str = TESELAS) -> dict:
    out: dict[str, dict[str, str]] = {}
    for escala in ("50K", "100K"):
        d = os.path.join(carpeta, escala)
        tabla: dict[str, str] = {}
        for nombre in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not nombre.endswith(".json"):
                continue
            with open(os.path.join(d, nombre), encoding="utf-8") as f:
                h = json.load(f)
            for oid, iu, _an in h.get("p", []):
                tabla[str(oid)] = h["u"][iu][4]
        out[escala] = tabla
    return out


def guardar(tablas: dict, ruta: str = SALIDA) -> None:
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(tablas, f, separators=(",", ":"))
    os.replace(tmp, ruta)


def main() -> int:
    if not os.path.isdir(TESELAS):
        print(f"No existe {TESELAS}: corre antes scripts/geologia_offline.py")
        return 1
    t = desde_teselas()
    guardar(t)
    print(f"{SALIDA}: " + ", ".join(f"{e} {len(v):,} polígonos" for e, v in t.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
