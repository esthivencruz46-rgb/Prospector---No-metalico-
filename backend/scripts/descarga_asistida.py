"""DESCARGA ASISTIDA de los documentos que faltan a <= 300 km de la planta (31/12/2026, pedido del usuario: «debe
haber alguna forma de bajar los faltantes»).

Los que faltan están SOLO en el repositorio de INGEMMET, que tiene protección contra robots (Anubis): NO se elude.
Lo que hace este script es dejarle al usuario UN clic por documento:

  --lista      arma analisis_materias_primas/descarga_asistida/pendientes.html con los faltantes en orden (primero los
               estudios locales: informes técnicos y cartas 1:50 000; luego Serie A, B, C, D y otros; dentro, por km a
               la planta) y un enlace que abre cada uno en el navegador del usuario (él resuelve la verificación y baja
               el PDF a su carpeta Descargas).
  --vigilar    revisa Descargas cada 10 s y SOLO toma los PDF nuevos (modificados después de encender el vigilante)
               que reconoce como uno de los faltantes: por el código en el nombre del archivo («A7449», «A-043-…»,
               «SL-28…») o, si no, por el código o el título en sus 2 primeras páginas. Los COPIA a «boletines» con el
               nombre que la biblioteca entiende («A7449-titulo.pdf», «A-043-titulo.pdf», «SL-028-…», «H-003-…»),
               no toca los demás PDF de Descargas y, cuando pasan 5 min sin documentos nuevos, corre
               procesar_biblioteca.py (lectura con OCR, ranking, lugares, figuras, zonas estudiadas…). Un documento
               queda «leído» SOLO cuando ya está en el índice de la biblioteca; si otra lectura está en curso, lo deja
               en cola y no la vuelve a pedir hasta que termine. Al encenderse también toma lo que se bajó con el
               vigilante apagado (desde su última revisión, hasta 7 días).
  --horas N    cuánto vigila (por defecto 10 h). Registro: datos/descarga_asistida.log; estado: datos/descarga_asistida.json.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

AQUI = Path(__file__).resolve().parent.parent          # backend/
sys.path.insert(0, str(AQUI))
os.chdir(AQUI)
RAIZ = AQUI.parent
BOL = RAIZ / "boletines"
DESCARGAS = Path(os.environ.get("DESCARGAS_DIR") or (Path.home() / "Downloads"))
ESTADO = AQUI / "datos" / "descarga_asistida.json"
LOG = AQUI / "datos" / "descarga_asistida.log"
HTML = RAIZ / "analisis_materias_primas" / "descarga_asistida" / "pendientes.html"
R_KM = 300
OCR_HILOS = int(os.environ.get("DESCARGA_OCR_HILOS") or 2)
BATERIA_MIN = 50
INDICE = AQUI / "datos" / "biblioteca.sqlite"
CERROJO = AQUI / "datos" / "procesar_biblioteca.lock"
VENCE_CERROJO = 8 * 3600      # = procesar_biblioteca.VENCE: un cerrojo más viejo es de un proceso que se cortó
DIAS_ATRAS = 7                # al encenderse, toma lo bajado con el vigilante apagado hasta hace estos días
ORDEN_SERIE = {"IT": 0, "SL": 1, "A": 2, "B": 3, "C": 4, "D": 5, "OT": 6}
NOMBRE_SERIE = {"IT": "Informe técnico (peligros)", "SL": "Carta 1:50 000 (Serie L)", "A": "Carta 1:100 000 (Serie A)",
                "B": "Geología económica (Serie B)", "C": "Peligros geológicos (Serie C)", "D": "Estudios regionales (Serie D)",
                "OT": "Otras series"}


def log(msg: str) -> None:
    linea = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(linea, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


def plano(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


VACIAS = set("de del la las los el en y a e o u para por con sin su sus al hoja hojas bol boletin geologia geologico "
             "cuadrangulo cuadrangulos serie estudio informe tecnico".split())


def fichas(t: str) -> set:
    return {w for w in plano(t).split() if len(w) > 2 and w not in VACIAS}


def pendientes() -> list[dict]:
    """Documentos de la capa «Zonas estudiadas» a <= 300 km que aún no están en la biblioteca."""
    import fuentes
    z = fuentes.zonas()["zonas"]
    out = [d for d in z if d.get("km") is not None and d["km"] <= R_KM and not d.get("descargado")]
    out.sort(key=lambda d: (ORDEN_SERIE.get(d.get("serie"), 9), d["km"]))
    return out


def nombre_archivo(cod: str | None, titulo: str) -> str:
    """Nombre que biblioteca.codigo_de reconoce (el código AL INICIO)."""
    slug = re.sub(r"\s+", "_", plano(titulo))[:70].strip("_") or "documento"
    if not cod:
        return f"SIN_CODIGO-{slug}.pdf"
    if re.fullmatch(r"A\d{4}", cod) or re.fullmatch(r"X[a-p]{6}-[A-Z]{1,2}", cod):   # informe técnico o código propio
        return f"{cod}-{slug}.pdf"
    n, s = cod.split("-")
    return f"{s}-{int(n):03d}-{slug}.pdf"


def leer_estado() -> dict:
    try:
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar_estado(e: dict) -> None:
    ESTADO.write_text(json.dumps(e, ensure_ascii=False, indent=1), encoding="utf-8")


def enlace(d: dict) -> str:
    l = d.get("link") or ""
    if "repositorio.ingemmet" in l or "hdl.handle.net" in l:
        return l
    return "https://www.google.com/search?q=" + quote_plus(f'site:repositorio.ingemmet.gob.pe "{(d.get("titulo") or "")[:80]}"')


def escribir_html(docs: list[dict], importados: dict) -> None:
    HTML.parent.mkdir(parents=True, exist_ok=True)
    filas, grupo = [], None
    hechos = sum(1 for d in docs if (d.get("codigo") or d["titulo"]) in importados)
    for i, d in enumerate(docs, 1):
        s = d.get("serie")
        if s != grupo:
            grupo = s
            filas.append(f'<tr class="g"><td colspan="6">{html.escape(NOMBRE_SERIE.get(s, s or ""))}</td></tr>')
        clave = d.get("codigo") or d["titulo"]
        ok = clave in importados
        filas.append(
            f'<tr class="{"ok" if ok else ""}"><td>{i}</td><td class="c">{html.escape(d.get("codigo") or "sin código")}</td>'
            f'<td>{html.escape(d.get("titulo") or "")}{" · " + str(d["anio"]) if d.get("anio") else ""}</td>'
            f'<td class="n">{d["km"]:.0f} km</td>'
            f'<td>{"✓ en tu biblioteca" if ok else ""}</td>'
            f'<td><a href="{html.escape(enlace(d))}" target="_blank" rel="noopener">Abrir</a></td></tr>')
    HTML.write_text(f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<title>Prospector RMI · documentos por descargar</title>
<style>body{{font:14px Inter,Segoe UI,sans-serif;margin:24px;color:#1b2430}}h1{{font-size:20px}}
table{{border-collapse:collapse;width:100%}}td{{padding:5px 8px;border-bottom:1px solid #e3e7ec;vertical-align:top}}
tr.g td{{background:#14324d;color:#fff;font-weight:600}}tr.ok td{{color:#7a8794;background:#eef8f1}}
td.c{{font-family:Consolas,monospace;white-space:nowrap}}td.n{{white-space:nowrap;text-align:right}}
a{{background:#2f7fc1;color:#fff;padding:3px 12px;border-radius:5px;text-decoration:none}}a:visited{{background:#6b5aa8}}
.nota{{background:#fff7e6;border-left:4px solid #c08a4a;padding:10px 14px;margin:12px 0}}</style></head><body>
<h1>Documentos de INGEMMET por descargar (≤ {R_KM} km de la planta)</h1>
<p>{hechos} de {len(docs)} ya están en tu biblioteca · actualizado {datetime.now():%d/%m/%Y %H:%M} (recarga la página para ver el avance).</p>
<div class="nota"><b>Para ir rápido (una sola vez):</b> en Chrome abre <code>chrome://settings/content/pdfDocuments</code> y
elige <b>«Descargar archivos PDF»</b>: así cada PDF se baja con un clic, sin abrirse.<br>
1) <b>Ctrl + clic</b> en varios <b>Abrir</b> (por ejemplo 10): cada ficha del repositorio de INGEMMET se abre en su pestaña
(la primera vez tu navegador pasa una verificación de unos segundos). 2) En cada pestaña toca el archivo PDF del documento
(el boletín; los mapas sueltos no hacen falta) y ciérrala. 3) No hace falta renombrar ni mover nada: el vigilante de
Prospector reconoce cada PDF en <b>Descargas</b>, lo copia a tu biblioteca y, 5 min después del último, lee todo y
actualiza el ranking (solo con el cargador puesto). Recarga esta página para ver los ✓.</div>
<table>{"".join(filas)}</table></body></html>""", encoding="utf-8")


def texto_pdf(p: Path, paginas: int = 2) -> str | None:
    """Texto de las primeras páginas + el título y asunto guardados en el PDF; None si no abre como PDF."""
    try:
        import fitz
        with fitz.open(p) as doc:
            if doc.page_count < 1:
                return None
            meta = doc.metadata or {}
            return " ".join([meta.get("title") or "", meta.get("subject") or ""] +
                            [doc[i].get_text() for i in range(min(paginas, doc.page_count))])
    except Exception:
        return None


SERIE_TXT = {"l": "SL", "a": "A", "b": "B", "c": "C", "d": "D", "e": "E", "h": "H", "i": "I", "n": "N"}
RE_BOLETIN = re.compile(r"bolet[ií]n\s*(?:n[°º.o]*\s*)?(\d{1,3})\s*[,.:;]?\s*serie\s*([a-z])\b", re.I)
# 31/12/2026: las portadas del repositorio ponen la serie ANTES del número: «INGEMMET, Boletín Serie L: Actualización
# Carta Geológica Nacional (Escala 1: 50 000), N° 19, 2021», «Boletín Serie D: Estudios Regionales; n° 41», «[Boletín L 15]»
RE_BOLETIN_SERIE = re.compile(r"bolet[ií]n(?:\s+geol[oó]gico)?\s*[,.:;]?\s*serie\s*([a-z])\b[^\[\]]{0,120}?"
                              r"\bn(?:[°º]|o\.|ro\.?|[uú]m\.?|\.)\s*(\d{1,3})(?![\d.,]\d)", re.I)
RE_BOLETIN_CORTO = re.compile(r"\[\s*bolet[ií]n\s+([a-z])\s*-?\s*(\d{1,3})\s*\]", re.I)


def codigos_de_portada(t: str) -> list[str]:
    """Códigos «19-SL», «41-D»… que una portada o sus créditos escriben, en el orden en que aparecen."""
    pares = [(m.start(), m.group(1), m.group(2)) for m in RE_BOLETIN.finditer(t)]
    pares += [(m.start(), m.group(2), m.group(1)) for rx in (RE_BOLETIN_SERIE, RE_BOLETIN_CORTO) for m in rx.finditer(t)]
    out = []
    for _, n, ser in sorted(pares):
        cod = f"{int(n)}-{SERIE_TXT.get(ser.lower(), ser.upper())}"
        if cod not in out:
            out.append(cod)
    return out
RE_HOJA = re.compile(r"\d{1,2}[a-z]\d?")
PARECE_INGEMMET = re.compile(r"ingemmet|bolet[ií]n|informe t[eé]cnico|geolog|serie [abcdl]\b", re.I)


def identificar(p: Path, docs: list[dict], ya: set, avisar: bool = False) -> dict | None:
    """Documento faltante al que corresponde el PDF (o None): 1) código en el nombre del archivo; 2) código en sus
    primeras páginas («Informe Técnico N° A7449», «Boletín N° 19, Serie L»); 3) título del índice (las palabras propias;
    un título corto vale si trae el código de su hoja: «Huanta Hoja 26ñ»), sin empate con otro documento."""
    import biblioteca
    por_cod = {d["codigo"]: d for d in docs if d.get("codigo") and d["codigo"] not in ya}
    # 31/12/2026: si el NOMBRE trae su código («A7463-Evaluacion….pdf», «A-043-….pdf»), es ESE documento: nunca otro por
    # el parecido del título (dos informes de El Niño 2023-2024 casi gemelos se confundieron)
    m = re.search(r"(?<![A-Za-z0-9])(A\d{4})(?!\d)", p.name)
    c = m.group(1) if m else None
    if not c and re.match(r"(?:X[a-p]{6}-|SL-?\d|[ABCDEHINL]-?\d)", p.name):
        c = biblioteca.codigo_de(p.name)     # «L019-…» del repositorio = Serie L N° 19 («19-SL»)
    if c:
        return por_cod.get(c)
    t = texto_pdf(p)
    if not t:
        return None
    # el código de un documento ya copiado (o fuera de la lista) en sus primeras páginas: tampoco se adivina por título
    conocidos = set(re.findall(r"(?<![A-Za-z0-9])(A\d{4})(?!\d)", t[:4000]))
    if conocidos and not (conocidos & set(por_cod)):
        return None
    hallados = []
    for cod in re.findall(r"(?<![A-Za-z0-9])(A\d{4})(?!\d)", t):
        if cod in por_cod and cod not in hallados:
            hallados.append(cod)
    for cod in codigos_de_portada(t):
        if cod in por_cod and cod not in hallados:
            hallados.append(cod)
    if len(hallados) == 1:
        return por_cod[hallados[0]]
    ft = fichas(t)
    puntajes = []
    for d in docs:
        clave = d.get("codigo") or d["titulo"]
        if clave in ya:
            continue
        ftit = fichas(d.get("titulo") or "")
        if not ftit:
            continue
        cob = len(ftit & ft) / len(ftit)
        valido = (len(ftit) >= 3 and cob >= 0.75) or (
            len(ftit) == 2 and cob == 1.0 and any(RE_HOJA.fullmatch(w) for w in ftit))
        if valido:
            puntajes.append((cob + (0.5 if d.get("codigo") in hallados else 0), d))
    puntajes.sort(key=lambda x: -x[0])
    if puntajes and (len(puntajes) == 1 or puntajes[0][0] - puntajes[1][0] >= 0.15):
        return puntajes[0][1]
    if avisar and (PARECE_INGEMMET.search(p.name) or PARECE_INGEMMET.search(t[:3000])):
        log(f"No reconocí «{p.name}» (parece de INGEMMET): si es uno de la lista, renómbralo con su código al inicio "
            f"(p. ej. «A7449.pdf», «SL-019-….pdf» o «A-043-….pdf») y el vigilante lo tomará.")
    return None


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


def puede_leer() -> bool:
    enchufada, pct = energia()
    return enchufada and pct >= BATERIA_MIN


def procesar() -> subprocess.Popen:
    """Lanza la lectura (OCR) y la actualización de todo lo derivado EN OTRO PROCESO: el vigilante sigue copiando lo que
    se baje mientras tanto. Solo se llama ENCHUFADA y con >= 50 % de batería (29/12/2026: la laptop se apagó de golpe
    leyendo con 4 procesos de OCR) y con OCR_HILOS procesos (2 por defecto: el doble de rápido que 1)."""
    log(f"Corro la lectura y la actualización (procesar_biblioteca.py, OCR con {OCR_HILOS} procesos)…")
    env = dict(os.environ, BIBLIOTECA_OCR_HILOS=str(OCR_HILOS), PYTHONIOENCODING="utf-8")
    return subprocess.Popen([sys.executable, "scripts/procesar_biblioteca.py"], cwd=AQUI, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def indexados() -> set[str] | None:
    """Archivos que ya están en el índice de la biblioteca (= leídos). None si ahora no se puede consultar."""
    if not INDICE.exists():
        return None
    try:
        con = sqlite3.connect(INDICE.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        try:
            return {r[0] for r in con.execute("SELECT archivo FROM boletines")}
        finally:
            con.close()
    except sqlite3.Error:
        return None


def marcar_leidos(est: dict) -> list[str]:
    """Marca «leído» SOLO lo que ya está en el índice (31/12/2026: el vigilante marcaba leído lo que apenas había
    quedado en cola de una lectura que estaba en curso)."""
    ya = indexados()
    if ya is None:
        return []
    hechos = [k for k, v in est.get("importados", {}).items() if not v.get("leido") and v.get("archivo") in ya]
    for k in hechos:
        est["importados"][k]["leido"] = True
    return hechos


def lectura_en_curso() -> bool:
    """Hay otra lectura de la biblioteca corriendo (su cerrojo, vigente; uno de > 8 h es de un proceso cortado)."""
    try:
        return time.time() - CERROJO.stat().st_mtime < VENCE_CERROJO
    except OSError:
        return False


INTENTOS = 2      # lecturas que se piden por documento: uno que no entra al índice (PDF dañado) no repite sin fin


def por_leer(est: dict) -> list[str]:
    """Documentos copiados que faltan leer: su archivo sigue en «boletines» y no se pidieron ya INTENTOS veces."""
    return [k for k, v in est.get("importados", {}).items()
            if not v.get("leido") and v.get("intentos", 0) < INTENTOS and (BOL / str(v.get("archivo"))).exists()]


def _clave(d: dict) -> str:
    return d.get("codigo") or d["titulo"]


def vigilar(horas: float) -> None:
    est = leer_estado()
    est.setdefault("importados", {})
    ahora = time.time()
    desde = ahora - 60
    previa = est.get("ultima_revision")      # lo bajado con el vigilante apagado también se toma (máx. DIAS_ATRAS)
    if isinstance(previa, (int, float)) and 0 <= ahora - previa < DIAS_ATRAS * 86400:
        desde = min(desde, previa - 60)
    est["vigilando_desde"] = datetime.fromtimestamp(desde).isoformat(timespec="seconds")
    hechos = marcar_leidos(est)
    guardar_estado(est)
    docs = pendientes()
    escribir_html(docs, est["importados"])
    quedan = sum(1 for d in docs if _clave(d) not in est["importados"])
    log(f"Vigilo {DESCARGAS} (faltan {quedan}; solo PDF nuevos desde {est['vigilando_desde']}).")
    if hechos:
        log(f"Ya leídos e incorporados a la biblioteca: {', '.join(hechos)}")
    vistos: dict[str, float] = {}
    ultimo_nuevo, esperando, en_cola, revisado = 0.0, False, False, time.time()
    proc = None
    # documentos ya copiados a «boletines» que aún no se leyeron (otra vigilancia cortada, o bajados de GEOCATMIN)
    sin_leer = por_leer(est)
    avisados: set[str] = set()
    if sin_leer:
        log(f"{len(sin_leer)} documento(s) ya en la biblioteca sin leer: se leen apenas haya cargador ({', '.join(sin_leer)}).")
    fin = time.time() + horas * 3600
    while time.time() < fin:
        origenes = {v.get("origen") for v in est["importados"].values()}
        for p in DESCARGAS.glob("*.pdf"):
            if p.name in origenes:            # ya copiado (también al reiniciar el vigilante)
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_mtime < desde or str(p) in vistos and vistos[str(p)] == st.st_mtime:
                continue
            if time.time() - st.st_mtime < 5:        # aún descargándose
                continue
            vistos[str(p)] = st.st_mtime
            d = identificar(p, docs, set(est["importados"]), avisar=True)
            if not d:
                continue
            if texto_pdf(p, 1) is None:
                log(f"{p.name}: no abre como PDF (¿descarga incompleta?); se ignora.")
                continue
            destino = BOL / nombre_archivo(d.get("codigo"), d.get("titulo") or p.stem)
            shutil.copy2(p, destino)
            clave = d.get("codigo") or d["titulo"]
            est["importados"][clave] = {"archivo": destino.name, "origen": p.name,
                                        "fecha": datetime.now().isoformat(timespec="seconds")}
            guardar_estado(est)
            escribir_html(docs, est["importados"])
            ultimo_nuevo = time.time()
            quedan = sum(1 for d in docs if _clave(d) not in est["importados"])
            log(f"✓ {clave} ← {p.name} → boletines/{destino.name} (faltan {quedan})")
        if proc is not None and proc.poll() is not None:
            # salió enseguida si otra lectura estaba en curso: lo nuevo quedó en cola (procesar_biblioteca.pendiente)
            en_cola = lectura_en_curso()
            log("procesar_biblioteca: otra lectura estaba en curso; lo nuevo quedó en cola y se lee cuando termine."
                if en_cola else f"procesar_biblioteca terminó (código {proc.returncode}).")
            proc, revisado = None, 0.0
        if en_cola and not lectura_en_curso():
            en_cola, revisado = False, 0.0
        if time.time() - revisado >= 60:           # qué ya quedó leído (y desde cuándo mirar si se reinicia)
            revisado = time.time()
            est["ultima_revision"] = revisado
            hechos = marcar_leidos(est)
            guardar_estado(est)
            if hechos:
                log(f"Leídos e incorporados a la biblioteca: {', '.join(hechos)}")
                escribir_html(docs, est["importados"])
            if proc is None and not en_cola:
                fallidos = [k for k, v in est["importados"].items() if not v.get("leido") and k not in avisados
                            and v.get("intentos", 0) >= INTENTOS]
                if fallidos:
                    avisados.update(fallidos)
                    log(f"No entraron a la biblioteca tras {INTENTOS} lecturas: {', '.join(fallidos)} "
                        "(¿PDF dañado o incompleto? bájalo otra vez).")
        sin_leer = por_leer(est)
        if sin_leer and proc is None and not en_cola and time.time() - ultimo_nuevo >= 300:
            if not puede_leer():
                if not esperando:      # la copia sigue; solo la lectura espera el cargador
                    enchufada, pct = energia()
                    log(f"Espero cargador y >= {BATERIA_MIN} % de batería para leer "
                        f"({'a batería' if not enchufada else str(pct) + ' %'}); mientras, sigo copiando lo que bajes.")
                    esperando = True
            else:
                esperando = False
                for k in sin_leer:
                    est["importados"][k]["intentos"] = est["importados"][k].get("intentos", 0) + 1
                guardar_estado(est)
                proc = procesar()
        time.sleep(10)
    est["ultima_revision"] = time.time()
    marcar_leidos(est)
    guardar_estado(est)
    if proc is None and not en_cola and puede_leer() and por_leer(est):
        procesar()             # sigue sola aunque el vigilante termine
    log("Fin de la vigilancia.")


if __name__ == "__main__":
    if "--vigilar" in sys.argv:
        h = 10.0
        if "--horas" in sys.argv:
            h = float(sys.argv[sys.argv.index("--horas") + 1])
        vigilar(h)
    else:
        ds = pendientes()
        escribir_html(ds, leer_estado().get("importados", {}))
        print(f"{len(ds)} pendientes → {HTML}")
