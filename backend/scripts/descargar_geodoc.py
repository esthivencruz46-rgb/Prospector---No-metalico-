"""Baja de GEODOC los informes técnicos de INGEMMET que faltan en la biblioteca (29/12/2026).

Uso (desde backend/):
    python scripts/descargar_geodoc.py                    # los que faltan a ≤ 300 km de la planta
    python scripts/descargar_geodoc.py --radio 500 --maximo 50
    python scripts/descargar_geodoc.py --codigos A7181,A5203
    python scripts/descargar_geodoc.py --contar           # solo dice cuántos faltan y cuánto pesan (lo ya consultado)
    python scripts/descargar_geodoc.py --leer --hilos 1 --enfriar 20
        # (29/12/2026) baja UNO, lo lee (OCR con 1 proceso), descansa 20 s y recién pasa al siguiente: la laptop se
        # apagó de golpe tres veces bajando y leyendo con 4 procesos a la vez. Para leer espera el cargador y --bateria-min (50 %).
De a uno y con pausa entre pedidos (geodoc.PAUSA); el avance queda en datos/descargar_geodoc.log. Después hay que leerlos:
    python scripts/procesar_biblioteca.py                 # OCR + evidencia, lugares, figuras, columnas, ranking y fuentes
"""
import argparse
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
import geodoc  # noqa: E402

LOG = AQUI / "datos" / "descargar_geodoc.log"


def log(txt: str) -> None:
    linea = time.strftime("%Y-%m-%d %H:%M:%S ") + txt
    print(linea, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


def energia() -> tuple:
    """(enchufada, % de batería) en Windows; ante cualquier duda (True, 100)."""
    try:
        import ctypes

        class Estado(ctypes.Structure):
            _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                        ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
                        ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
        e = Estado()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(e)):
            return True, 100
        pct = e.BatteryLifePercent & 0xFF
        return e.ACLineStatus != 0, (100 if pct == 255 else pct)
    except (OSError, AttributeError):
        return True, 100


def con_bateria() -> bool:
    """True si la laptop está sin cargador (Windows). Ante cualquier duda, False."""
    return not energia()[0]


def esperar_cargador(minimo: int = 0) -> None:
    """Antes de leer (OCR): enchufada y con al menos «minimo» % de batería. 29/12/2026: la batería bajaba aun «en
    cargador» y la laptop se apagó de golpe leyendo; con poca carga se espera a que el cargador la suba."""
    avisado = False
    while True:
        enchufada, pct = energia()
        if enchufada and pct >= minimo:
            if avisado:
                log(f"   energía bien ({pct} %): sigo leyendo")
            return
        if not avisado:
            log(f"   {'a batería' if not enchufada else 'batería en ' + str(pct) + ' %'}: espero cargador y ≥ {minimo} % "
                "para seguir leyendo")
            avisado = True
        time.sleep(120)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--radio", type=float, default=300, help="km a la planta (0 = todo el Perú)")
    ap.add_argument("--maximo", type=int, default=None)
    ap.add_argument("--pausa", type=float, default=geodoc.PAUSA)
    ap.add_argument("--codigos", default="")
    ap.add_argument("--contar", action="store_true")
    ap.add_argument("--leer", action="store_true", help="leer cada PDF (OCR) apenas baja, antes del siguiente")
    ap.add_argument("--hilos", type=int, default=None, help="procesos de OCR a la vez (con --leer; 1 = calienta menos)")
    ap.add_argument("--enfriar", type=float, default=20, help="s de descanso después de leer cada PDF")
    ap.add_argument("--bateria-min", type=int, default=50, help="%% mínimo de batería (y enchufada) para leer con OCR")
    a = ap.parse_args()
    if not geodoc.disponible():
        sys.exit("No hay carpeta «boletines» (o es Render): nada que hacer.")
    cods = [c.strip().upper() for c in a.codigos.split(",") if c.strip()]
    cands = geodoc.candidatos(a.radio or None, cods or None)
    if a.maximo:
        cands = cands[:a.maximo]
    conocidos = [c for c in cands if c.get("bytes")]
    log(f"GEODOC: {len(cands)} informes técnicos por bajar (radio {a.radio or 'todo el Perú'} km); "
        f"{len(conocidos)} ya consultados = {sum(c['bytes'] for c in conocidos) / 1e6:.0f} MB")
    if a.contar or not cands:
        return
    t0 = time.time()
    avance = None
    if a.leer:
        import biblioteca
        if a.hilos:
            biblioteca.OCR_HILOS = max(1, a.hilos)
        log(f"leyendo cada PDF apenas baja · OCR con {biblioteca.OCR_HILOS} proceso(s) · {a.enfriar:.0f} s de descanso")

        def avance(i, c, r):
            if r["estado"] != "bajado":
                return
            esperar_cargador(a.bateria_min)
            t1 = time.time()
            e = biblioteca.revisar(forzar=True, esperar=True)
            while e.get("otro_proceso"):                    # la app está leyendo la carpeta: se espera
                time.sleep(60)
                e = biblioteca.revisar(forzar=True, esperar=True)
            log(f"   leído en {time.time() - t1:.0f} s{' · ' + e['error'] if e.get('error') else ''}")
            time.sleep(a.enfriar)
    tot = geodoc.descargar(cands, pausa=a.pausa, log=log, avance=avance)
    log(f"FIN: {tot['bajados']} bajados ({tot['bytes'] / 1e6:.0f} MB) · {tot['no_estan']} no están en GEODOC · "
        f"{tot['fallidos']} con error · {tot['grandes']} demasiado grandes · {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
