"""¿Están instaladas en este entorno las librerías de requirements.txt (con la versión fijada «==», si la hay)?

Sale con código 1 y las nombra si falta alguna. Lo usa «Abrir Prospector.bat» para instalar SOLO cuando hace falta
(25/12/2026: en la laptop faltaba PyMuPDF y la lectura del reporte de SIDEMCAT fallaba con «No module named 'fitz'»).
Tarda ~0,1 s: no consulta internet.
"""
import re
import sys
from importlib import metadata
from pathlib import Path

REQ = Path(__file__).resolve().parents[1] / "requirements.txt"


def faltantes(req: Path = REQ) -> list[str]:
    falta = []
    for linea in req.read_text(encoding="utf-8").splitlines():
        linea = linea.split("#")[0].strip()
        if not linea or linea.startswith("-"):
            continue
        nombre = re.split(r"[<>=!~\[;\s]", linea, maxsplit=1)[0]
        fijo = re.search(r"==\s*([\w.]+)", linea)
        try:
            v = metadata.version(nombre)
        except metadata.PackageNotFoundError:
            falta.append(nombre)
            continue
        if fijo and v != fijo.group(1):
            falta.append(f"{nombre} {v} → {fijo.group(1)}")
    return falta


if __name__ == "__main__":
    f = faltantes()
    if f:
        print("Faltan o cambiaron: " + ", ".join(f))
        sys.exit(1)
