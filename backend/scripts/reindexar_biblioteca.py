"""Lee (o vuelve a leer) la carpeta de boletines con el motor de OCR actual y escribe el avance en
datos/reindexar_biblioteca.log. Retoma donde quedó: solo lee los PDF nuevos, cambiados o leídos con otro motor.
Uso (desde backend/):  python scripts/reindexar_biblioteca.py"""
import sqlite3
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import biblioteca as b  # noqa: E402

LOG = Path(__file__).resolve().parents[1] / "datos" / "reindexar_biblioteca.log"


def log(txt: str) -> None:
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + txt + "\n")


t0 = time.time()
log(f"inicio · motor {b.motor_ocr()}")
hilo = threading.Thread(target=lambda: b.revisar(forzar=True, esperar=True))
hilo.start()
while hilo.is_alive():
    hilo.join(60)
    e = b._estado
    log(f"{e['hechos']}/{e['total']} · leyendo {e['actual']} · último reparto {b._ultimo_reparto}")
c = sqlite3.connect(b.DB)
n = c.execute("SELECT count(*), sum(paginas), sum(ocr), sum(sin_texto), group_concat(DISTINCT motor) FROM boletines").fetchone()
log(f"FIN: {n[0]} documentos · {n[1]} págs · con OCR {n[2]} · sin texto legible {n[3]} · motor {n[4]} · "
    f"{(time.time() - t0) / 60:.1f} min · error {b._estado['error']}")
