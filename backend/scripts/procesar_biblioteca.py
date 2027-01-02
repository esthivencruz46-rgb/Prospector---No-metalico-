"""Lee la carpeta «boletines» y rehace TODO lo que depende de la biblioteca (29/12/2026).

Uso (desde backend/):
    python scripts/procesar_biblioteca.py                  # lee lo nuevo (OCR) y rehace lo derivado
    python scripts/procesar_biblioteca.py --sin-indexar    # solo lo derivado (lo lanza la app al terminar de leer)
Pasos, cada uno en su propio proceso (si uno falla, se sigue con los demás):
  1. scripts/reindexar_biblioteca.py              lee los PDF nuevos o cambiados (OCR mixto)      [no con --sin-indexar]
  2. scripts/evidencia_biblioteca.py              citas de los documentos para el ranking de sílice
  3. scripts/ubicaciones/lugares_boletines.py     lugares e indicios citados, por materia prima  (si hay toponimos.sqlite)
  4. scripts/ubicaciones/columnas_boletines.py    columnas estratigráficas
  5. scripts/lectura_palabras.py                  búsqueda por palabras clave en los documentos a <= 300 km (capa «Zonas estudiadas»)
  6. scripts/ubicaciones/figuras_boletines.py     fotos y tablas para el informe y el mapa       (si hay toponimos.sqlite)
                                                  (después de la 5: también saca las fotos de la unidad o el lugar de cada mención)
  7. scripts/censo_materias.py                    ranking de dolomita, caliza y feldespatos      (si hay geologia.sqlite)
  8. scripts/fuentes_catalogo.py --solo-biblioteca  qué documentos tienes (para la app en Render)
  9. scripts/ranking_local.py                     ranking por estudios locales (cada mención ubicada en su cuadrícula, con
                                                  sus fotos; publica las fotos que une a un punto)
Un solo proceso a la vez (datos/procesar_biblioteca.lock): si llega otro pedido mientras corre, queda
datos/procesar_biblioteca.pendiente y este vuelve a empezar al terminar. Si la actualización del ranking está corriendo
(escribe los mismos archivos), espera a que termine. Avance en datos/procesar_biblioteca.log.
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
DATOS = AQUI / "datos"
LOG = DATOS / "procesar_biblioteca.log"
CERROJO = DATOS / "procesar_biblioteca.lock"
PENDIENTE = DATOS / "procesar_biblioteca.pendiente"
CERROJO_RANKING = DATOS / "actualizacion_ranking.lock"
VENCE = 8 * 3600          # s: un cerrojo más viejo es de un proceso que se cortó (laptop apagada)
VENCE_RANKING = 6 * 3600  # el mismo plazo que usa actualizar_ranking.py


def log(txt: str) -> None:
    linea = time.strftime("%Y-%m-%d %H:%M:%S ") + txt
    print(linea, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


def _fresco(ruta: Path, plazo: int) -> bool:
    try:
        return time.time() - ruta.stat().st_mtime < plazo
    except OSError:
        return False


def tomar() -> bool:
    for _ in range(2):
        try:
            fd = os.open(CERROJO, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {time.strftime('%Y-%m-%d %H:%M:%S')}".encode())
            os.close(fd)
            return True
        except FileExistsError:
            if _fresco(CERROJO, VENCE):
                return False
            try:
                CERROJO.unlink()
            except OSError:
                return False
    return False


def avivar() -> None:
    try:
        os.utime(CERROJO)
    except OSError:
        pass


def pasos(sin_indexar: bool) -> list[tuple[str, list[str]]]:
    out = []
    if not sin_indexar:
        out.append(("Leer los PDF nuevos o cambiados (OCR)", ["scripts/reindexar_biblioteca.py"]))
    out.append(("Citas de los documentos para el ranking de sílice", ["scripts/evidencia_biblioteca.py"]))
    if (DATOS / "toponimos.sqlite").exists():
        out.append(("Lugares e indicios citados por materia prima", ["scripts/ubicaciones/lugares_boletines.py"]))
    out.append(("Columnas estratigráficas", ["scripts/ubicaciones/columnas_boletines.py"]))
    # la lectura por palabras va ANTES de las fotos: figuras_boletines saca también las fotos de la página de cada mención
    out.append(("Búsqueda por palabras clave a <= 300 km (zonas estudiadas)", ["scripts/lectura_palabras.py"]))
    if (DATOS / "toponimos.sqlite").exists():
        out.append(("Fotos y tablas de los documentos", ["scripts/ubicaciones/figuras_boletines.py"]))
    if (DATOS / "geologia.sqlite").exists():
        out.append(("Ranking de dolomita, caliza y feldespatos (10–20 min)", ["scripts/censo_materias.py"]))
    out.append(("Fuentes de información (qué documentos tienes)", ["scripts/fuentes_catalogo.py", "--solo-biblioteca"]))
    out.append(("Ranking por estudios locales (y sus fotos)", ["scripts/ranking_local.py"]))
    return out


def correr(sin_indexar: bool) -> int:
    fallas = 0
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    for nombre, args in pasos(sin_indexar):
        avivar()
        t0 = time.time()
        log(f"→ {nombre}")
        with open(LOG, "a", encoding="utf-8") as fh:
            r = subprocess.run([sys.executable, *args], cwd=str(AQUI), env=env, stdout=fh, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL)
        if r.returncode:
            fallas += 1
        log(f"  {'listo' if not r.returncode else f'FALLÓ (código {r.returncode})'} · {(time.time() - t0) / 60:.1f} min")
    return fallas


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-indexar", action="store_true")
    a = ap.parse_args()
    if os.name == "nt":            # prioridad baja (los pasos la heredan): la laptop sigue usable mientras lee
        try:
            import ctypes
            k = ctypes.windll.kernel32
            k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)      # BELOW_NORMAL_PRIORITY_CLASS
        except (OSError, AttributeError):
            pass
    if not tomar():
        try:
            previo = PENDIENTE.read_text(encoding="utf-8")
        except OSError:
            previo = ""
        modo = "indexar" if (not a.sin_indexar or "indexar" in previo) else "derivado"
        PENDIENTE.write_text(f"{modo} {time.strftime('%Y-%m-%d %H:%M:%S')}", encoding="utf-8")
        log("ya hay un procesado en curso: lo nuevo se lee y procesa cuando termine (queda pendiente)")
        return
    try:
        espera = time.time()
        while CERROJO_RANKING.exists() and _fresco(CERROJO_RANKING, VENCE_RANKING) and time.time() - espera < VENCE_RANKING:
            avivar()
            log("la actualización del ranking está corriendo: espero 5 min")
            time.sleep(300)
        vuelta, sin_indexar = 0, a.sin_indexar
        while True:
            vuelta += 1
            try:
                PENDIENTE.unlink()
            except OSError:
                pass
            log(f"INICIO del procesado de la biblioteca{' (sin leer PDF)' if sin_indexar else ''}"
                + (f" · vuelta {vuelta}" if vuelta > 1 else ""))
            t0 = time.time()
            fallas = correr(sin_indexar)
            log(f"FIN · {(time.time() - t0) / 60:.1f} min · {fallas} paso(s) con falla")
            if not PENDIENTE.exists() or vuelta >= 5:
                break
            try:
                sin_indexar = "indexar" not in PENDIENTE.read_text(encoding="utf-8")
            except OSError:
                sin_indexar = True
    finally:
        try:
            CERROJO.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    main()
