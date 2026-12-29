"""FUENTES DE INFORMACIÓN (28/12/2026): baja el ÍNDICE COMPLETO de documentos de INGEMMET (GEOCATMIN SERV_BOLETINES:
cartas geológicas Serie A y Serie L 1:50 000, geología económica Serie B, PELIGROS GEOLÓGICOS Serie C y sus INFORMES
TÉCNICOS, geología regional Serie D, H, I, N, E) con el área que estudia cada uno → datos/fuentes_catalogo.json, y la
foto de la biblioteca de la laptop → datos/fuentes_biblioteca.json (los dos se publican: el servidor de internet no tiene
la carpeta de los PDF ni consulta el índice). Si GEOCATMIN no responde, usa su servidor de respaldo.

Uso (desde backend/):  python scripts/fuentes_catalogo.py      (~1–3 min)
                       python scripts/fuentes_catalogo.py --solo-biblioteca   (solo la foto de la biblioteca, ~5 s)
Después, para que las citas usen las áreas nuevas: «Leer boletines.bat» (o scripts/evidencia_biblioteca.py)."""
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
import fuentes  # noqa: E402


def main() -> int:
    t0 = time.time()
    if "--solo-biblioteca" in sys.argv:
        n = fuentes.guardar_biblioteca()
        print(f"Foto de la biblioteca: {n} documentos" if n else "Sin biblioteca en este equipo.")
        return 0
    print("Bajando el índice de documentos de INGEMMET (SERV_BOLETINES)…", flush=True)
    out = fuentes.bajar_catalogo(log=lambda s: print(s, flush=True))
    docs = out["documentos"]
    por_serie: dict[str, int] = {}
    for d in docs:
        por_serie[d["serie"]] = por_serie.get(d["serie"], 0) + 1
    print(f"{len(docs)} documentos · {por_serie} · {out['fuente']}")
    if out["errores"]:
        print("Capas que no respondieron:", "; ".join(out["errores"]))
    n = fuentes.guardar_biblioteca()
    print(f"Foto de la biblioteca: {n} documentos" if n else "Sin biblioteca en este equipo (se conserva la foto anterior).")
    print(f"Listo en {time.time() - t0:.0f} s.")
    return 0 if docs else 1


if __name__ == "__main__":
    sys.exit(main())
