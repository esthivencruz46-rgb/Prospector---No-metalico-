"""BIBLIOTECA DE BOLETINES (29/11/2026, pedido del usuario: «descargar y leer boletines automáticamente» y «poner un
conjunto de palabras y que me dé lo relacionado», para cualquier materia prima).

- LECTURA AUTOMÁTICA: cada PDF que el usuario guarde en la carpeta `boletines/` se lee UNA sola vez (capa de texto
  del PDF con PyMuPDF, ~0,6 s por boletín) y queda en un índice SQLite FTS5 por página (`datos/biblioteca.sqlite`).
  La carpeta se revisa sola (como máximo cada 60 s, cuando la app consulta la biblioteca): lo nuevo se indexa, lo
  cambiado se reindexa y lo borrado se quita. Las páginas escaneadas y las tablas o gráficos pegados como imagen se leen
  con OCR Tesseract (ver «OCR» abajo; OCRia-nano NO: su licencia prohíbe el uso comercial en empresas grandes).
- DESCARGA: NO es automática. El repositorio de INGEMMET tiene protección anti-bots (Anubis) y no se elude. El
  catálogo (`catalogo()`) lista TODOS los boletines del índice espacial de GEOCATMIN (SERV_BOLETINES), marca los que
  ya están en la carpeta y prioriza los que faltan por la geología silícea A/B de su área (censo) y la distancia a la
  fábrica; el usuario abre el enlace en SU navegador y guarda el PDF en la carpeta.
- BÚSQUEDA (`buscar()`): conjunto de palabras o frases separadas por comas; cada una se amplía con sus variantes
  (plural, género) y con los sinónimos geológicos de `SINONIMOS`; resultado por página con el fragmento, las
  unidades geológicas nombradas en ella y las PALABRAS RELACIONADAS (las que más se repiten en las páginas halladas
  frente a todo el corpus, tf·idf).
"""
from __future__ import annotations

import itertools
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import unicodedata
from collections import Counter
from pathlib import Path

AQUI = Path(__file__).resolve().parent
CARPETA = Path(os.environ.get("BOLETINES_DIR", AQUI.parent / "boletines"))
DB = Path(os.environ.get("BIBLIOTECA_DB", AQUI / "datos" / "biblioteca.sqlite"))
CATALOGO_JSON = AQUI / "datos" / "catalogo_boletines.json"
REVISAR_CADA = 60          # s entre revisiones automáticas de la carpeta
MIN_TEXTO = 50             # caracteres: menos = página escaneada (sin capa de texto)

_candado = threading.Lock()
_estado = {"estado": "sin_revisar", "hechos": 0, "total": 0, "actual": None, "ultima_revision": 0.0, "error": None,
           "otro_proceso": False}

# PROCESADO AUTOMÁTICO (29/12/2026): al terminar de leer documentos nuevos (descargados de GEODOC, importados de
# Descargas o guardados a mano), la app de la laptop (main.py lo pone en True) rehace en OTRO proceso lo que depende de
# la biblioteca: scripts/procesar_biblioteca.py --sin-indexar. Los scripts no lo activan (el .bat ya corre la cadena).
PROCESAR_AL_INDEXAR = False
CERROJO_VENCE = 3600       # s sin señales de vida del proceso que lee la carpeta = se cortó (laptop apagada…)


def _cerrojo() -> Path:
    """Un solo PROCESO lee la carpeta a la vez: la app de la laptop y «Leer boletines.bat» harían dos veces el OCR."""
    return Path(DB).with_name(Path(DB).stem + ".indexando")


def _tomar_cerrojo() -> bool:
    ruta = _cerrojo()
    for _ in range(2):
        try:
            fd = os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return True
        except FileExistsError:
            try:
                if time.time() - ruta.stat().st_mtime <= CERROJO_VENCE:
                    return False
                ruta.unlink()          # vencido: el otro proceso ya no está
            except OSError:
                return False
        except OSError:
            return True                # sin permiso de escritura (no debería pasar): se lee igual, como antes
    return False


def _avivar_cerrojo() -> None:
    try:
        os.utime(_cerrojo())
    except OSError:
        pass


def _soltar_cerrojo() -> None:
    try:
        _cerrojo().unlink()
    except OSError:
        pass


def programar_procesado() -> bool:
    """Lanza en otro proceso (prioridad baja, sin ventana) scripts/procesar_biblioteca.py --sin-indexar: evidencia para
    el ranking, lugares, columnas, figuras, ranking de materias primas y fuentes. Si ya está corriendo, ese proceso lo
    vuelve a hacer al terminar. Nunca en Render ni en las pruebas."""
    if os.environ.get("RENDER") or "PYTEST_CURRENT_TEST" in os.environ:
        return False
    import sys
    script = AQUI / "scripts" / "procesar_biblioteca.py"
    if not script.exists():
        return False
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.BELOW_NORMAL_PRIORITY_CLASS
    try:
        subprocess.Popen([sys.executable, str(script), "--sin-indexar"], cwd=str(AQUI), creationflags=flags,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env={**os.environ, "PYTHONIOENCODING": "utf-8"}, close_fds=True)
        return True
    except OSError:
        return False

# ---------------------------------------------------------------- texto
def sin_tildes(s: str) -> str:
    return unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()


STOP = set("""
a al algo ante antes asi aunque bajo cada como con contra cual cuales cuando de del desde donde dos e el ella ellas
ello ellos en entre era eran es esa esas ese eso esos esta estas este esto estos fue fueron ha han hasta hay la las
le les lo los mas muy no nos o otra otras otro otros para pero poco por que se ser si sin sobre son su sus tambien
tan tanto te tiene tienen todo todos tres un una unas uno unos y ya the and with figura foto fotografia tabla cuadro
pagina boletin ingemmet serie geologia geologico geologica cuadrangulo cuadrangulos hoja hojas mapa parte zona zonas
formacion formaciones grupo grupos miembro unidad unidades capas capa color colores estratos estrato grano granos
secuencia secuencias region regiones provincia distrito departamento metros espesor grosor nivel niveles tipo tipos
area areas presenta presentan encuentra encuentran observa observan puede pueden siendo hacia segun mediante dicha
dicho dichos dichas misma mismo mismos mismas sector sectores esta estan estas estos otro aproximadamente general
""".split())

# Sinónimos y términos equivalentes de geología no metálica (en español de los boletines de INGEMMET).
# Si una palabra o frase buscada pertenece a un grupo, se buscan también las demás del grupo.
SINONIMOS: list[list[str]] = [
    ["arena silicea", "arena cuarzosa", "arenas silíceas", "arenas cuarzosas", "cuarzoarenita", "arena de cuarzo"],
    ["arenisca cuarzosa", "areniscas cuarzosas", "cuarzoarenita", "ortocuarcita", "arenisca cuarcitica"],
    ["cuarcita", "cuarcitas", "ortocuarcita", "metacuarcita", "cuarcitica"],
    ["silice", "silicea", "siliceo", "silicio"],
    ["eolico", "eolica", "eolicos", "duna", "dunas", "medano", "medanos", "barcana", "barjana"],
    ["caliza", "calizas", "calcarea", "calcareo", "coquina", "carbonato de calcio"],
    ["dolomita", "dolomia", "dolomitica"],
    ["marga", "margas", "calizas margosas"],
    ["arcilla", "arcillas", "caolin", "caolinita", "bentonita", "illita", "montmorillonita", "arcilla refractaria"],
    ["yeso", "yesos", "anhidrita", "sulfato de calcio"],
    ["diatomita", "diatomitas", "tierra de diatomeas", "diatomeas"],
    ["puzolana", "puzolanas", "toba", "tobas", "ceniza volcanica", "pomez"],
    ["feldespato", "feldespatos", "ortosa", "plagioclasa", "pegmatita"],
    ["travertino", "travertinos", "marmol", "marmoles"],
    ["baritina", "barita"],
    ["fosfato", "fosforita", "fosforitas"],
    ["borato", "boratos", "ulexita", "borax", "colemanita"],
    ["sal", "halita", "salmuera", "salar"],
    ["talco", "esteatita"],
    ["mica", "micas", "muscovita", "biotita", "sericita"],
    ["oxido de hierro", "oxidos de hierro", "hematita", "limonita", "goethita", "ferruginosa", "ferruginoso"],
    # fórmulas químicas: exactas (solo su forma escrita en las tablas)
    ["fe2o3", "fe 2o3"], ["sio2", "sio 2"], ["al2o3", "al 2o3"], ["cao"], ["mgo"], ["caco3"], ["p2o5"],
    ["blanca", "blanco", "blanquecina", "blanquecino", "blancas", "blanquecinas"],
    ["grano grueso", "granos gruesos", "grano medio a grueso"],
    ["bien clasificada", "bien seleccionada", "bien clasificadas", "bien seleccionadas"],
    ["cantera", "canteras", "explotacion", "tajo abierto"],
]
_GRUPOS = [[sin_tildes(x) for x in g] for g in SINONIMOS]


def _formas(palabra: str) -> list[str]:
    """Variantes de una palabra: singular/plural y femenino/masculino (sin tildes)."""
    p = sin_tildes(palabra)
    if len(p) < 4 or not p.isalpha():
        return [p]
    base = p
    if base.endswith("es") and len(base) > 5 and base[-3] not in "aeiou":
        base = base[:-2]
    elif base.endswith("s"):
        base = base[:-1]
    out = {p, base, base + ("es" if base[-1] not in "aeiou" else "s")}
    if base[-1] in "ao":
        otra = base[:-1] + ("o" if base[-1] == "a" else "a")
        out |= {otra, otra + "s"}
    return sorted(out)


def _variantes_frase(frase: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+", sin_tildes(frase))
    if not toks:
        return []
    if len(toks) > 3:
        return [" ".join(toks)]
    combos = itertools.product(*[_formas(t) if t not in STOP else [t] for t in toks])
    return sorted({" ".join(c) for c in combos})[:40]


def conceptos(consulta: str) -> list[dict]:
    """«arena cuarzosa, blanca; SiO2» → [{texto, variantes[frases sin tildes]}]: cada parte separada por coma o punto y
    coma es un concepto; se amplía con su grupo de sinónimos y con plural/género."""
    out = []
    for parte in re.split(r"[,;\n]+", consulta):
        parte = parte.strip()
        if not parte:
            continue
        n = " ".join(re.findall(r"[a-z0-9]+", sin_tildes(parte)))
        frases = {n}
        for g in _GRUPOS:
            if n in g or any(_variantes_frase(n) and v in g for v in _variantes_frase(n)):
                frases |= set(g)
        variantes = sorted({v for f in frases for v in _variantes_frase(f)})
        out.append({"texto": parte, "variantes": variantes, "sinonimos": sorted(frases - {n})})
    return out


def _fts(variantes: list[str]) -> str:
    return "(" + " OR ".join(f'"{v}"' for v in variantes) + ")"


# ---------------------------------------------------------------- índice
def _conexion() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=30, check_same_thread=False)
    cols = [r[1] for r in c.execute("PRAGMA table_info(boletines)")]
    if cols and "ocr" not in cols:      # índice anterior al OCR (29/11/2026): se rehace entero
        for t in ("boletines", "paginas", "vocab"):
            c.execute(f"DROP TABLE IF EXISTS {t}")
    c.execute("""CREATE TABLE IF NOT EXISTS boletines (archivo TEXT PRIMARY KEY, codigo TEXT, titulo TEXT, paginas INT,
                 sin_texto INT, tam INT, mtime REAL, indexado TEXT, segundos REAL, ocr INT, motor TEXT)""")
    # origen: «texto» (capa del PDF) · «ocr» (página escaneada) · «texto+ocr» (texto + lo leído en sus imágenes,
    # después del separador SEP_OCR)
    c.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS paginas USING fts5(archivo UNINDEXED, pagina UNINDEXED, texto,
                 origen UNINDEXED, tokenize = "unicode61 remove_diacritics 2")""")
    c.execute("CREATE TABLE IF NOT EXISTS vocab (palabra TEXT PRIMARY KEY, df INT)")
    c.execute("CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT)")
    return c


def codigo_de(nombre: str) -> str | None:
    """«B-033-Estudio…pdf» → «33-B»; «A044-Boletin…» → «44-A»; «L-01-Tesis…» → «1-L» (estudios locales: tesis,
    artículos, informes; su área en evidencia_bib.COBERTURA_LOCAL). 28/12/2026 (índice completo de SERV_BOLETINES,
    fuentes.py): «A7173.pdf» → «A7173» (informe técnico de peligros: así lo nombra INGEMMET), «SL-007-…» → «7-SL»
    (Serie L de INGEMMET, cartas 1:50 000; distinta de la «L» de los estudios locales) y «H-021-…», «I-…», «N-…»,
    «E-…» al INICIO del nombre → «21-H»… («C-0NN» y «D-0NN» ya entraban por la regla general).
    31/12/2026: «Xkdmpab-SL-…» → «Xkdmpab-SL» = código propio de un documento que el índice de INGEMMET no numera
    (fuentes.codigo_sintetico: cartas Serie L preliminares, peligros de la Serie C sin número…)."""
    m = re.match(r"(X[a-p]{6}-(?:SL|OT|[A-Z]))(?![A-Za-z0-9])", nombre)
    if m:
        return m.group(1)
    m = re.match(r"L-0*(\d{1,3})-", nombre)
    if m:
        return f"{int(m.group(1))}-L"
    m = re.match(r"SL-?0*(\d{1,3})(?!\d)", nombre, flags=re.I)
    if m:
        return f"{int(m.group(1))}-SL"
    # 31/12/2026: el repositorio de INGEMMET nombra la Serie L SIN guion («L019-Geologia_cuadrangulo_Huancayo.pdf»,
    # «L03-…La_Oroya») y las series E, H, I, N igual («E017-…»): son de INGEMMET, no estudios locales («L-19-…»)
    m = re.match(r"L(\d{1,3})(?!\d)[-_ .]", nombre)
    if m:
        return f"{int(m.group(1))}-SL"
    m = re.match(r"(A\d{4})(?![\dA-Za-z])", nombre)
    if m:
        return m.group(1)
    m = re.search(r"(?<![A-Za-z])([ABCD])-?0*(\d{1,3})(?!\d)", nombre)
    if m:
        return f"{int(m.group(2))}-{m.group(1)}"
    m = re.match(r"([EHIN])-?0*(\d{1,3})(?!\d)[-_ .]", nombre)
    return f"{int(m.group(2))}-{m.group(1)}" if m else None


# AÑO DE PUBLICACIÓN (24/12/2026, regla del usuario: «si dos boletines hablan del mismo lugar y las fechas son
# diferentes, se hace caso al más moderno»). Se lee de la portada y los créditos (Depósito Legal, edición, «Lima, 2016»,
# ©, mes y año) de las páginas 1–6; si el nombre del archivo o el título traen un año («Chong 2016»), ese manda.
_RE_ANIO = [r"dep[oó]sito legal[^\d]{0,40}(?:n[°º.o]*\s*)?((?:19|20)\d\d)\s*-",
            r"(?:primera|1ra\.?|segunda) edici[oó]n[^\d]{0,40}((?:19|20)\d\d)",
            r"lima[ ,\-–]+(?:per[uú][ ,\-–]+)?(?:\w+\s+(?:de\s+)?)?((?:19|20)\d\d)\b",
            r"©\s*(?:ingemmet|instituto)?[^\d]{0,30}((?:19|20)\d\d)",
            r"\b(?:diciembre|noviembre|octubre|setiembre|septiembre|agosto|julio|junio|mayo|abril|marzo|febrero|enero)"
            r"[ ,del]+((?:19|20)\d\d)\b"]
_ANIOS: dict = {}
# leídos a mano en la carátula (24/12/2026) donde la portada no trae créditos con año; 33-B = año del trabajo de campo
ANIOS_DOC = {"33-B": 2011, "19-L": 2020, "23-L": 2019, "11-L": 2018, "12-L": 2018, "9-L": 2018, "18-L": 2016,
             "20-L": 2016, "22-L": 2017, "24-L": 2023, "27-L": 2024, "28-L": 2014, "3-L": 2010}


def anio(c: sqlite3.Connection, codigo: str) -> int | None:
    """Año de publicación de un documento de la biblioteca (por su código «40-B», «8-L»…) o None."""
    if codigo in ANIOS_DOC:
        return ANIOS_DOC[codigo]
    if codigo in _ANIOS:
        return _ANIOS[codigo]
    try:
        fila = c.execute("SELECT archivo, titulo FROM boletines WHERE codigo = ?", (codigo,)).fetchone()
    except sqlite3.Error:                     # índice antiguo o de prueba sin esas columnas: sin año
        return None
    y = None
    if fila:
        archivo, titulo = fila
        m = re.search(r"(?<!\d)((?:19|20)\d\d)(?!\d)", f"{titulo or ''} {archivo}")
        if m and 1950 <= int(m.group(1)) <= 2030:
            y = int(m.group(1))
        else:
            votos: dict = {}
            try:
                filas = c.execute("SELECT texto FROM paginas WHERE archivo = ? AND pagina <= 6", (archivo,)).fetchall()
            except sqlite3.Error:
                filas = []
            for (t,) in filas:
                t = t.lower()
                for p in _RE_ANIO:
                    for mm in re.finditer(p, t):
                        v = int(mm.group(1))
                        if 1950 <= v <= 2030:
                            votos[v] = votos.get(v, 0) + 1
            if votos:
                y = max(votos, key=lambda k: (votos[k], k))
    _ANIOS[codigo] = y
    return y


_TITULOS: dict | None = None


def _titulo_indice(codigo: str | None) -> str | None:
    """Título oficial del documento en el índice de INGEMMET (datos/fuentes_catalogo.json), si lo tiene."""
    global _TITULOS
    if not codigo:
        return None
    if _TITULOS is None:
        try:        # por fuentes.catalogo(): trae también los códigos propios de los documentos sin número
            import fuentes
            docs = fuentes.catalogo().get("documentos") or []
        except Exception:  # noqa: BLE001
            docs = []
        _TITULOS = {}
        for d in docs:
            if d.get("codigo") and d.get("titulo"):
                _TITULOS.setdefault(d["codigo"], d["titulo"])
    return _TITULOS.get(codigo)


def _titulo_de(nombre: str, primera: str = "") -> str:
    cod = codigo_de(nombre)
    if not cod:      # tesis, informes…: el título entre comillas de la carátula, si lo hay
        m = re.search(r"[“\"]([^”\"]{15,220})[”\"]", primera)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()
    t = re.sub(r"\.pdf$", "", nombre, flags=re.I)
    # el código al inicio: «A-014-», «A044-», «A7181-» (informe técnico), «SL-028-», «C-085-», «H-010-»… (29/12/2026: un
    # informe técnico «A7181-…» quedaba «1-…»)
    t = re.sub(r"^(?:X[a-p]{6}-(?:SL|OT|[A-Z])|A\d{4}|SL-?\d{1,3}|[ABCDLEHIN]-?\d{1,3})(?!\d)-?", "", t)
    t = re.sub(r"[_]+", " ", t).replace("Boletin-", "").replace("Boletin ", "").strip(" -")
    # bajado por la app (GEODOC) o importado de Descargas: el nombre va en minúsculas sin tildes → el título oficial
    if cod and (not t or t == t.lower()):
        return _titulo_indice(cod) or t or cod
    return t


def _pdfs() -> list[Path]:
    if not CARPETA.is_dir():
        return []
    vistos, out = set(), []
    for p in sorted(CARPETA.iterdir()):
        if p.is_file() and p.suffix.lower() == ".pdf" and p.name.lower() not in vistos:
            vistos.add(p.name.lower())
            out.append(p)
    return out


# ---------------------------------------------------------------- OCR (29/11/2026)
# Páginas que son IMAGEN (escaneadas) y tablas o gráficos pegados como imagen dentro de páginas con texto se leen por OCR.
# Motor PRINCIPAL = OCRia-nano (LiteParse `lit`, modelo local), si está instalado en este equipo: es el que mejor lee
# (40 págs de boletines: 97,7 % de las palabras vs 95,8 % de Tesseract; tesis Santa Rosa 99,3 % vs 98,3 %; tablas
# giradas 90 % vs 7 %). RESPALDO = Tesseract (lo que OCRia no lea, o si OCRia no está, p. ej. en Render).
# OJO licencia de OCRia-nano: libre para uso personal / investigación; uso comercial en empresas > US$ 2 M requiere
# licencia de LlamaIndex (el usuario lo usa en su investigación personal, 29/11/2026).
# `BIBLIOTECA_OCR` = ocria (por defecto si existe) · tesseract · no.  `LIT_EXE` / `TESSERACT_EXE` indican dónde están.
TESSERACT = next((x for x in (os.environ.get("TESSERACT_EXE"), shutil.which("tesseract"),
                              r"C:\Program Files\Tesseract-OCR\tesseract.exe") if x and Path(x).is_file()), None)
LIT = next((x for x in (os.environ.get("LIT_EXE"), shutil.which("lit"),
                        str(Path.home() / "ocria-venv" / "Scripts" / "lit.exe"),
                        str(Path.home() / "ocria-venv" / "bin" / "lit")) if x and Path(x).is_file()), None)
_MODELO_OCRIA = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".local" / "share"))) / "liteparse" / "models" / "ocria-nano"
# procesos de OCR a la vez (Tesseract) y trabajadores de OCRia-nano. 29/12/2026: la laptop se apagó de golpe tres veces
# leyendo con 4 a la vez → `BIBLIOTECA_OCR_HILOS=1` (o el script de GEODOC con --hilos 1) lee más lento pero calienta menos
OCR_HILOS = max(1, int(os.environ.get("BIBLIOTECA_OCR_HILOS") or 4))
OCR_DPI = 250
OCR_AREA_MIN = 0.10      # una imagen dentro de una página con texto se lee si ocupa ≥ 10 % de la página
SEP_OCR = "\f"          # en las páginas «texto+ocr», lo leído de sus imágenes va después de este separador


def motor_ocr() -> str | None:
    """«mixto» (texto corrido → Tesseract; tablas, gráficos y mapas → OCRia-nano), «tesseract» o None (sin OCR)."""
    pedido = os.environ.get("BIBLIOTECA_OCR", "mixto").lower()
    if pedido in ("no", "0", "off"):
        return None
    if pedido != "tesseract" and LIT and _MODELO_OCRIA.exists():
        return "mixto"
    return "tesseract" if TESSERACT else None


# Reparto (pedido del usuario, 29/11/2026: «páginas que sean imágenes, tablas o mapas con OCRia-nano; si es texto,
# Tesseract»). Una página escaneada se queda con Tesseract solo si es TEXTO CORRIDO bien leído; si no, va a OCRia.
TEXTO_CONF_MIN = 80        # confianza media de Tesseract (0–100)
TEXTO_PALABRAS_MIN = 120   # palabras con letras
TEXTO_NUM_MAX = 0.20       # fracción de cifras sueltas (una tabla tiene muchas)


def _tesseract_tsv(png: bytes) -> tuple[str, float, int, float]:
    """(texto, confianza media, n.º de palabras, fracción de cifras) de una imagen con Tesseract."""
    try:
        r = subprocess.run([TESSERACT, "stdin", "stdout", "-l", "spa", "--psm", "3", "tsv"], input=png,
                           capture_output=True, timeout=180)
        filas = r.stdout.decode("utf-8", errors="ignore").splitlines()[1:]
    except Exception:  # noqa: BLE001
        return "", 0.0, 0, 0.0
    lineas: dict = {}
    confs, pal, num = [], 0, 0
    for f in filas:
        c = f.split("\t")
        if len(c) < 12 or not c[11].strip():
            continue
        w = c[11].strip()
        lineas.setdefault((c[2], c[3], c[4]), []).append(w)
        try:
            confs.append(float(c[10]))
        except ValueError:
            pass
        if re.search(r"[a-záéíóúñ]{2,}", w, flags=re.I):
            pal += 1
        elif re.fullmatch(r"[\d.,%()+-]+", w):
            num += 1
    texto = "\n".join(" ".join(ws) for ws in lineas.values())
    total = pal + num
    return texto, (sum(confs) / len(confs) if confs else 0.0), pal, (num / total if total else 0.0)


def es_texto_corrido(conf: float, palabras: int, frac_num: float) -> bool:
    return conf >= TEXTO_CONF_MIN and palabras >= TEXTO_PALABRAS_MIN and frac_num <= TEXTO_NUM_MAX


def ocr_activo() -> bool:
    return motor_ocr() is not None


NOMBRE_MOTOR = {"mixto": "Tesseract (texto) + OCRia-nano (tablas, gráficos y mapas)", "tesseract": "Tesseract"}


def _ocria_lote(pngs: list[bytes]) -> list[str]:
    """Lee un lote de PNG con OCRia-nano (`lit batch-parse`, una sola carga del modelo). "" donde falle."""
    import tempfile
    if not pngs:
        return []
    with tempfile.TemporaryDirectory(prefix="ocria_") as d:
        ent, sal = Path(d) / "img", Path(d) / "out"
        ent.mkdir()
        sal.mkdir()
        for k, png in enumerate(pngs):
            (ent / f"i{k:05d}.png").write_bytes(png)
        try:
            h = str(OCR_HILOS)
            subprocess.run([LIT, "batch-parse", str(ent), str(sal), "--ocr-backend", "ocria-nano", "--format", "markdown",
                            "--dpi", str(OCR_DPI), "--num-workers", h, "-q"], capture_output=True,
                           timeout=60 + 20 * len(pngs) * max(1, 4 // OCR_HILOS),
                           env={**os.environ, "OMP_NUM_THREADS": h, "RAYON_NUM_THREADS": h})
        except Exception:  # noqa: BLE001
            pass
        out = []
        for k in range(len(pngs)):
            f = next((sal / f"i{k:05d}{e}" for e in (".md", ".txt", ".png.md") if (sal / f"i{k:05d}{e}").exists()), None)
            out.append(_de_markdown(f.read_text(encoding="utf-8", errors="ignore")) if f else "")
        return out


def _de_markdown(t: str) -> str:
    """Markdown de OCRia → texto plano (las celdas de tabla quedan separadas por espacios)."""
    lineas = []
    for ln in t.splitlines():
        if re.fullmatch(r"\s*\|?[\s:|-]*\|?\s*", ln) and "-" in ln:      # separador de tabla |---|---|
            continue
        ln = re.sub(r"^\s*#+\s*", "", ln).replace("|", "  ")
        ln = re.sub(r"(\*\*|__|<br\s*/?>)", " ", ln)
        lineas.append(ln)
    return "\n".join(lineas)


def _tesseract(png: bytes) -> str:
    """Texto de una imagen PNG con Tesseract en español (por stdin/stdout, sin archivos temporales)."""
    try:
        r = subprocess.run([TESSERACT, "stdin", "stdout", "-l", "spa", "--psm", "3"], input=png,
                           capture_output=True, timeout=180)
        return r.stdout.decode("utf-8", errors="ignore")
    except Exception:  # noqa: BLE001
        return ""


def _limpiar_ocr(t: str) -> str:
    """Quita la «basura» que el OCR saca de mapas y fotos: deja las líneas donde la mayoría de los tokens son palabras
    (con vocal) o cifras."""
    buenas = []
    for linea in t.splitlines():
        toks = linea.split()
        if not toks:
            continue
        ok = sum(1 for w in toks if re.fullmatch(r"[\d.,%()+-]+", w) or
                 (len(re.sub(r"\W", "", w)) >= 3 and re.search(r"[aeiouáéíóú]", w, flags=re.I)))
        if ok / len(toks) >= 0.6 and len("".join(toks)) >= 6:
            buenas.append(linea.strip())
    return corregir_formulas("\n".join(buenas))


# Tesseract lee la «O» de los óxidos como cero (Si02, Fe203, Al203, Ca0…): sin esto, buscar «SiO2» no hallaba las
# tablas de química leídas de imagen (medido el 29/11/2026: 49 páginas OCR con «Si02», 24 con «Fe203»).
_FORMULAS = {"si02": "SiO2", "fe203": "Fe2O3", "al203": "Al2O3", "ti02": "TiO2", "ca0": "CaO", "mg0": "MgO",
             "k20": "K2O", "na20": "Na2O", "mn0": "MnO", "p205": "P2O5", "fe0": "FeO", "cr203": "Cr2O3", "s03": "SO3"}
_RE_FORMULAS = re.compile(r"\b(" + "|".join(_FORMULAS) + r")\b", re.I)


def corregir_formulas(t: str) -> str:
    return _RE_FORMULAS.sub(lambda m: _FORMULAS[m.group(1).lower()], t)


def capa_texto(pag) -> str:
    """Texto de la página, o "" si la capa de texto está CORRIDA (fuente sin tabla Unicode: «$OHMDQGUD» =
    «Alejandra», espacios como \\x03; 160 de 504 páginas del B019). Esas páginas se leen por OCR."""
    t = pag.get_text()
    raros = sum(1 for ch in t if ord(ch) < 32 and ch not in "\n\r\t")
    return "" if t and raros > 0.05 * len(t) else t


def _trabajos_ocr(doc) -> list[tuple[int, str, bytes]]:
    """(índice de página, «pagina»|«imagen», PNG) de lo que hay que leer por OCR."""
    import fitz
    out = []
    for i, pag in enumerate(doc):
        if len(capa_texto(pag).strip()) < MIN_TEXTO:
            out.append((i, "pagina", pag.get_pixmap(dpi=OCR_DPI).tobytes("png")))
            continue
        area = abs(pag.rect)
        vistos: list = []
        for info in pag.get_image_info():
            r = fitz.Rect(info["bbox"]) & pag.rect
            if r.is_empty or abs(r) < OCR_AREA_MIN * area or any(abs(r & v) > 0.8 * abs(r) for v in vistos):
                continue
            vistos.append(r)
            out.append((i, "imagen", pag.get_pixmap(dpi=OCR_DPI, clip=r).tobytes("png")))
    return out


_ultimo_reparto: dict = {}


def _indexar_uno(c: sqlite3.Connection, p: Path) -> None:
    import fitz
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.time()
    doc = fitz.open(p)
    textos = [corregir_formulas(capa_texto(pag)) for pag in doc]
    origen = ["texto"] * len(doc)
    motor = motor_ocr()
    if motor:
        trabajos = _trabajos_ocr(doc)
        leidos = [""] * len(trabajos)
        a_ocria: list[int] = []
        if motor == "mixto":
            # 1) páginas escaneadas: Tesseract rápido (4 a la vez); si es texto corrido bien leído, se queda
            pags = [k for k, t in enumerate(trabajos) if t[1] == "pagina"] if TESSERACT else []
            with ThreadPoolExecutor(OCR_HILOS) as ex:
                for k, (txt, conf, pal, fnum) in zip(pags, ex.map(lambda k: _tesseract_tsv(trabajos[k][2]), pags)):
                    if es_texto_corrido(conf, pal, fnum):
                        leidos[k] = _limpiar_ocr(txt)
                    else:
                        a_ocria.append(k)
            # 2) tablas, gráficos, mapas y páginas mal leídas → OCRia-nano (en lotes de 40: memoria acotada)
            a_ocria += [k for k, t in enumerate(trabajos) if t[1] != "pagina" or not TESSERACT]
            for a in range(0, len(a_ocria), 40):
                lote = a_ocria[a:a + 40]
                for k, txt in zip(lote, _ocria_lote([trabajos[k][2] for k in lote])):
                    leidos[k] = _limpiar_ocr(txt)
        faltan = [k for k, txt in enumerate(leidos) if len(txt) < 20] if TESSERACT else []
        with ThreadPoolExecutor(OCR_HILOS) as ex:       # Tesseract: respaldo de lo que OCRia no leyó
            for k, txt in zip(faltan, ex.map(lambda k: _limpiar_ocr(_tesseract(trabajos[k][2])), faltan)):
                if len(txt) > len(leidos[k]):
                    leidos[k] = txt
        _ultimo_reparto.update(tesseract=len(trabajos) - len(a_ocria), ocria=len(a_ocria))
        extra: dict[int, list[str]] = {}
        for (i, tipo, _), txt in zip(trabajos, leidos):
            if len(txt) < 20:
                continue
            if tipo == "pagina":
                textos[i], origen[i] = txt, "ocr"
            else:
                extra.setdefault(i, []).append(txt)
        for i, xs in extra.items():
            textos[i] += SEP_OCR + "\n".join(xs)
            origen[i] = "texto+ocr"
    n_ocr = sum(o != "texto" for o in origen)
    sin = sum(1 for t in textos if len(t.strip()) < MIN_TEXTO)
    st = p.stat()
    c.execute("DELETE FROM paginas WHERE archivo = ?", (p.name,))
    c.executemany("INSERT INTO paginas (archivo, pagina, texto, origen) VALUES (?, ?, ?, ?)",
                  [(p.name, i + 1, t, o) for i, (t, o) in enumerate(zip(textos, origen))])
    c.execute("INSERT OR REPLACE INTO boletines VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'), ?, ?, ?)",
              (p.name, codigo_de(p.name), _titulo_de(p.name, textos[0] if textos else ""), len(doc), sin, st.st_size,
               st.st_mtime, round(time.time() - t0, 2), n_ocr, motor))
    c.commit()


def _rehacer_vocab(c: sqlite3.Connection) -> None:
    df: Counter = Counter()
    for (txt,) in c.execute("SELECT texto FROM paginas"):
        df.update({w for w in re.findall(r"[a-z]{4,}", sin_tildes(txt)) if w not in STOP})
    c.execute("DELETE FROM vocab")
    c.executemany("INSERT INTO vocab VALUES (?, ?)", [(w, n) for w, n in df.items() if n >= 2])
    c.execute("INSERT OR REPLACE INTO meta VALUES ('n_paginas', ?)", (str(c.execute("SELECT count(*) FROM paginas").fetchone()[0]),))
    c.commit()


def revisar(forzar: bool = False, esperar: bool = False) -> dict:
    """Revisa la carpeta (como máximo cada REVISAR_CADA s salvo `forzar`) e indexa en un hilo lo nuevo o cambiado."""
    with _candado:
        if _estado["estado"] == "indexando":
            return dict(_estado)
        if not forzar and time.time() - _estado["ultima_revision"] < REVISAR_CADA:
            return dict(_estado)
        _estado.update(estado="indexando", error=None, hechos=0, total=0, actual=None, ultima_revision=time.time())

    def trabajo():
        cambios = False
        tengo = _tomar_cerrojo()
        try:
            if not tengo:        # otro proceso (p. ej. «Leer boletines.bat») está leyendo la carpeta: él la termina
                with _candado:
                    _estado["otro_proceso"] = True
                return
            with _candado:
                _estado["otro_proceso"] = False
            c = _conexion()
            hay = {r[0]: (r[1], r[2]) for r in c.execute("SELECT archivo, tam, mtime FROM boletines")}
            # leídos con otro motor de OCR (p. ej. Tesseract y ahora hay OCRia-nano): se vuelven a leer
            otro = {r[0] for r in c.execute("SELECT archivo FROM boletines WHERE COALESCE(motor, '') <> ?", (motor_ocr() or "",))}
            pdfs = _pdfs()
            nombres = {p.name for p in pdfs}
            pendientes = [p for p in pdfs if hay.get(p.name) != (p.stat().st_size, p.stat().st_mtime) or p.name in otro]
            borrados = [a for a in hay if a not in nombres]
            with _candado:
                _estado["total"] = len(pendientes)
            for a in borrados:
                c.execute("DELETE FROM paginas WHERE archivo = ?", (a,))
                c.execute("DELETE FROM boletines WHERE archivo = ?", (a,))
            for p in pendientes:
                _avivar_cerrojo()
                with _candado:
                    _estado["actual"] = p.name
                try:
                    _indexar_uno(c, p)
                except Exception as e:  # noqa: BLE001  (PDF dañado: se sigue con los demás)
                    with _candado:
                        _estado["error"] = f"{p.name}: {type(e).__name__}"
                with _candado:
                    _estado["hechos"] += 1
            if pendientes or borrados or not c.execute("SELECT 1 FROM vocab LIMIT 1").fetchone():
                _rehacer_vocab(c)
            c.commit()
            c.close()
            cambios = bool(pendientes or borrados)
        except Exception as e:  # noqa: BLE001
            with _candado:
                _estado["error"] = f"{type(e).__name__}: {e}"
        finally:
            if tengo:
                _soltar_cerrojo()
            with _candado:
                _estado.update(estado="listo", actual=None)
        if cambios and PROCESAR_AL_INDEXAR:
            programar_procesado()

    h = threading.Thread(target=trabajo, daemon=True)
    h.start()
    if esperar:
        h.join()
    with _candado:
        return dict(_estado)


def estado() -> dict:
    disponible = CARPETA.is_dir()
    if disponible:
        revisar()
    c = _conexion()
    filas = c.execute("SELECT archivo, codigo, titulo, paginas, sin_texto, indexado, segundos, ocr FROM boletines ORDER BY codigo").fetchall()
    c.close()
    with _candado:
        e = dict(_estado)
    return {
        "disponible": disponible, "carpeta": str(CARPETA), **e,
        "n_boletines": len(filas), "n_paginas": sum(f[3] or 0 for f in filas), "n_sin_texto": sum(f[4] or 0 for f in filas),
        "n_ocr": sum(f[7] or 0 for f in filas), "ocr": NOMBRE_MOTOR.get(motor_ocr() or ""),
        "boletines": [{"archivo": a, "codigo": cod, "titulo": t, "paginas": n, "sin_texto": s, "indexado": ix, "segundos": sg, "ocr": o or 0}
                      for a, cod, t, n, s, ix, sg, o in filas],
        "nota": None if disponible else "La biblioteca funciona en la laptop, donde está la carpeta «boletines» con los PDF.",
    }


# ---------------------------------------------------------------- búsqueda
_UNIDAD = re.compile(r"\b(Formaci[oó]n|Fm\.|Grupo|Miembro|Dep[oó]sitos?|Complejo)\s+((?:[A-ZÁÉÍÓÚÑ][\wáéíóúñ'-]+)(?:\s+(?:de\s+)?[A-ZÁÉÍÓÚÑ][\wáéíóúñ'-]+)?)")


_NO_NOMBRE = {"esta", "este", "estas", "estos", "en", "la", "el", "los", "las", "se", "al", "por", "con", "sus", "su", "que",
              "son", "sobre", "hacia", "entre", "y", "a", "del", "de", "una", "un", "foto", "figura", "tabla", "cuadro", "lamina",
              "edad", "estado", "nombre", "litologia", "descripcion", "simbolo", "espesor", "ambiente"}


def _unidades(texto: str) -> list[str]:
    out = []
    texto = re.sub(r"\s+", " ", texto)
    for m in _UNIDAD.finditer(texto):
        ws = m.group(2).split()
        while ws and sin_tildes(ws[-1]) in _NO_NOMBRE:
            ws.pop()
        if not ws:
            continue
        tipo = "Formación" if m.group(1).lower().startswith(("formaci", "fm")) else m.group(1).capitalize()
        nom = " ".join(ws)
        if nom.split()[0].lower() in {"el", "la", "los", "las", "del", "de"} or len(nom) < 4:
            continue
        out.append(f"{tipo} {nom}")
    return out


def _cuenta(texto_n: str, variantes: list[str]) -> int:
    return sum(len(re.findall(r"\b" + re.escape(v) + r"\b", texto_n)) for v in variantes)


def _en_ocr(texto: str, frag: str) -> bool:
    """Página «texto+ocr»: ¿alguna palabra resaltada aparece SOLO en lo leído de sus imágenes (después de SEP_OCR)?"""
    capa, _, ocr = texto.partition(SEP_OCR)
    capa_n, ocr_n = sin_tildes(capa), sin_tildes(ocr)
    return any(m in ocr_n and m not in capa_n for m in (sin_tildes(x) for x in re.findall(r"«([^»]+)»", frag)))


def buscar(consulta: str, todas: bool = False, limite: int = 80, boletin: str | None = None) -> dict:
    cs = conceptos(consulta)
    if not cs:
        return {"conceptos": [], "resultados": [], "relacionadas": [], "unidades": [], "boletines": []}
    c = _conexion()
    expr = (" AND " if todas else " OR ").join(_fts(x["variantes"]) for x in cs)
    filtro, args = "", [expr]
    if boletin:
        filtro, args = " AND archivo = ?", [expr, boletin]
    t0 = time.time()
    try:
        filas = c.execute(f"""SELECT archivo, pagina, texto, snippet(paginas, 2, '«', '»', ' … ', 28), bm25(paginas), origen
                              FROM paginas WHERE paginas MATCH ?{filtro} ORDER BY bm25(paginas) LIMIT 600""", args).fetchall()
    except sqlite3.OperationalError as e:
        c.close()
        raise ValueError(f"Consulta no válida: {e}") from e
    meta = {r[0]: (r[1], r[2]) for r in c.execute("SELECT archivo, codigo, titulo FROM boletines")}
    res = []
    for archivo, pag, texto, frag, bm, origen in filas:
        tn = sin_tildes(texto)
        cuentas = [_cuenta(tn, x["variantes"]) for x in cs]
        hallados = [x["texto"] for x, n in zip(cs, cuentas) if n]
        res.append({"archivo": archivo, "codigo": meta.get(archivo, (None, None))[0], "titulo": meta.get(archivo, (None, archivo))[1],
                    "pagina": pag, "fragmento": re.sub(r"\s+", " ", frag).strip(), "conceptos": hallados,
                    "veces": sum(cuentas), "puntaje": round(len(hallados) * 10 - bm, 2), "_texto": texto,
                    # ¿lo hallado salió de una IMAGEN (OCR)? página escaneada, o el resaltado cae en la parte leída de sus imágenes
                    "ocr": origen == "ocr" or (origen == "texto+ocr" and _en_ocr(texto, frag))})
    # más conceptos distintos en la página primero; luego bm25
    res.sort(key=lambda r: -r["puntaje"])
    # PALABRAS RELACIONADAS: tf en las páginas halladas × idf en todo el corpus
    n_pag = int((c.execute("SELECT valor FROM meta WHERE clave = 'n_paginas'").fetchone() or ["1"])[0])
    propias = {w for x in cs for v in x["variantes"] for w in v.split()}
    tf: Counter = Counter()
    en_pag: Counter = Counter()
    for r in res[:120]:
        ws = [w for w in re.findall(r"[a-z]{5,}", sin_tildes(r["_texto"])) if w not in STOP and w not in propias]
        tf.update(ws)
        en_pag.update(set(ws))
    cand = [w for w, n in en_pag.items() if n >= 3]
    df = {}
    for i in range(0, len(cand), 500):
        lote = cand[i:i + 500]
        df.update(dict(c.execute(f"SELECT palabra, df FROM vocab WHERE palabra IN ({','.join('?' * len(lote))})", lote).fetchall()))
    # cuánto más frecuente es la palabra en las páginas halladas que en todo el corpus («lift»), por su presencia
    R = max(min(len(res), 120), 1)
    puntos = sorted(((en_pag[w] * math.log(lift), w) for w in cand if df.get(w, 0) >= 3
                     for lift in [(en_pag[w] / R) / (df[w] / max(n_pag, 2))] if lift > 2), reverse=True)
    relacionadas = [{"palabra": w, "veces": tf[w], "paginas": en_pag[w]} for _, w in puntos[:24]]
    uds: Counter = Counter()
    for r in res[:200]:
        uds.update(set(_unidades(r["_texto"])))
    por_bol: Counter = Counter(r["archivo"] for r in res)
    c.close()
    salida = []
    for r in res[:limite]:
        u = sorted(set(_unidades(r["_texto"])))[:6]
        r = {k: v for k, v in r.items() if k != "_texto"}
        r["unidades"] = u
        salida.append(r)
    return {
        "consulta": consulta, "todas": todas, "segundos": round(time.time() - t0, 2),
        "conceptos": [{k: v for k, v in x.items() if k != "variantes"} | {"n_variantes": len(x["variantes"])} for x in cs],
        "total_paginas": len(res), "resultados": salida,
        "boletines": [{"archivo": a, "codigo": meta.get(a, (None, None))[0], "titulo": meta.get(a, (None, a))[1], "paginas": n}
                      for a, n in por_bol.most_common(30)],
        "unidades": [{"nombre": u, "paginas": n} for u, n in uds.most_common(20)],
        "relacionadas": relacionadas,
    }


def ruta_pdf(archivo: str) -> Path | None:
    """Ruta segura de un PDF de la carpeta (sin «..» ni rutas)."""
    if "/" in archivo or "\\" in archivo or archivo.startswith("."):
        return None
    p = CARPETA / archivo
    return p if p.is_file() and p.suffix.lower() == ".pdf" else None


# ---------------------------------------------------------------- catálogo (qué falta descargar)
_CAPAS_CAT = {   # capa SERV_BOLETINES → (tipo, campo título, campo número, campo serie, campos de enlace)
    1: ("Carta geológica 1:100 000", "TITULO", "NUMERO_BOL", None, ("REPOSITORIO", "LINK")),
    2: ("Carta geológica 1:50 000", "TITULO", "NUMERO", "SERIE", ("REPOSITORIO", "LINK")),
    4: ("Rocas y minerales industriales / recursos minerales", "TITULOBOLETIN", "NUMERO", "SERIE", ("URL_REPOSITORIO", "URL_WEB")),
    5: ("Geoquímica", "TITULOBOLETIN", "NUMERO", "SERIE", ("URL_REPOSITORIO", "URL_WEB")),
    6: ("Geotermia", "TITULOBOLETIN", "NUMERO", "SERIE", ("URL_REPOSITORIO", "URL_WEB")),
    7: ("Prospección", "TITULOBOLETIN", "NUMERO", "SERIE", ("URL_REPOSITORIO", "URL_WEB")),
}
_cat_cache: tuple[float, list] | None = None


def _codigo_cat(a: dict, c_tit: str, c_num: str, c_serie: str | None) -> str | None:
    tit = str(a.get(c_tit) or "")
    m = re.search(r"BOL\.?\s*(\d{1,3})\s*-?\s*([ABCD])\b", tit, flags=re.I)
    if m:
        return f"{int(m.group(1))}-{m.group(2).upper()}"
    num = re.sub(r"\D", "", str(a.get(c_num) or ""))
    serie = str(a.get(c_serie) or "").strip().upper()[:1] if c_serie else "A"   # capa 1: cartas 1:100 000 = serie A
    if not serie:
        m = re.search(r"\b([ABCD])\s*-?\s*0*(\d{1,3})\b", str(a.get(c_num) or ""))
        if m:
            return f"{int(m.group(2))}-{m.group(1)}"
    return f"{int(num)}-{serie}" if num and serie else None


def _bajar_catalogo() -> list[dict]:
    import geocatmin_rmi as g
    from shapely.prepared import prep
    import ranking
    censo = ranking._leer("censo_silice.json")
    centros = []
    for cod, d in censo.items():
        ab = ranking._ab(d.get("50K")) or ranking._ab(d.get("100K"))
        if ab > 0:
            lat, lon = ranking._centro(cod)
            centros.append((lon, lat, ab))
    from shapely.geometry import Point
    out = []
    for lid, (tipo, c_tit, c_num, c_serie, c_urls) in _CAPAS_CAT.items():
        try:
            j = g._get(f"{g.BASE}/SERV_BOLETINES/MapServer/{lid}/query",
                       {"where": "1=1", "returnGeometry": "true", "outSR": 4326, "maxAllowableOffset": 0.01,
                        "outFields": "*", "f": "json"}, timeout=90)
        except Exception:  # noqa: BLE001
            continue
        for f in j.get("features") or []:
            a = f.get("attributes") or {}
            geom = g.esri_a_shapely(f.get("geometry"))
            link = next((str(a.get(k)).strip() for k in c_urls if a.get(k) and str(a.get(k)).startswith("http")), None)
            ha_ab, lat, lon = 0.0, None, None
            if geom is not None and not geom.is_empty:
                pg = prep(geom)
                ha_ab = sum(ab for x, y, ab in centros if pg.contains(Point(x, y)))
                cp = geom.representative_point()
                lat, lon = round(cp.y, 4), round(cp.x, 4)
            out.append({"codigo": _codigo_cat(a, c_tit, c_num, c_serie), "tipo": tipo, "titulo": str(a.get(c_tit) or "").strip(),
                        "link": link, "lat": lat, "lon": lon,
                        "km_fabrica": round(ranking._km(lat, lon)) if lat is not None else None,
                        "silicea_ab_km2": round(ha_ab / 100, 1)})
    # un registro por código (la capa 1 trae un polígono por boletín; algunos se repiten)
    unicos: dict[str, dict] = {}
    for b in out:
        k = b["codigo"] or b["titulo"]
        if k not in unicos or (b["silicea_ab_km2"] or 0) > (unicos[k]["silicea_ab_km2"] or 0):
            unicos[k] = b
    return list(unicos.values())


GRUPO_SERIE = {"A": 2, "SL": 2, "C": 4, "IT": 4}      # 1 rocas industriales · 2 cartas · 3 regionales · 4 peligros
ORDEN_GRUPO = {1: 0, 2: 1, 4: 2, 3: 3}


def catalogo(refrescar: bool = False) -> dict:
    """Todos los documentos del índice de GEOCATMIN, con los ya descargados marcados y los que faltan priorizados
    (km² de geología silícea A/B en su área según el censo; desempata la cercanía a la fábrica). 28/12/2026: sale del
    ÍNDICE COMPLETO de fuentes.py (también PELIGROS geológicos: Serie C e informes técnicos, Serie D, Serie L 1:50 000 y
    otras); el índice viejo (capas 1, 2, 4–7) queda de respaldo si falta datos/fuentes_catalogo.json."""
    import fuentes
    if refrescar:
        try:
            fuentes.bajar_catalogo(log=lambda s: None)
        except Exception:  # noqa: BLE001
            pass
    docs = fuentes.catalogo().get("documentos") or []
    if docs:
        tengo = {d["codigo"] for d in fuentes.biblioteca()[0] if d.get("codigo")}
        filas = []
        for d in docs:
            t = sin_tildes(d["titulo"])
            if d["serie"] == "B" and ("rocas" in t or "minerales industriales" in t or d.get("capa") in (4, 7)):
                grupo = 1
            else:
                grupo = GRUPO_SERIE.get(d["serie"], 3)
            filas.append({"codigo": d["codigo"], "tipo": d["tipo"], "titulo": d["titulo"], "link": d["link"],
                          "km_fabrica": d.get("km_fabrica"), "silicea_ab_km2": d.get("silicea_ab_km2") or 0,
                          "descargado": bool(d["codigo"]) and d["codigo"] in tengo, "grupo": grupo, "serie": d["serie"],
                          "anio": d.get("anio"), "lugar": d.get("lugar")})
        filas.sort(key=lambda b: (b["descargado"], ORDEN_GRUPO.get(b["grupo"], 9), -(b["silicea_ab_km2"] or 0),
                                  b["km_fabrica"] if b["km_fabrica"] is not None else 1e9))
        return {"total": len(filas), "descargados": sum(b["descargado"] for b in filas), "boletines": filas,
                "nota": ("El repositorio de INGEMMET tiene protección anti-bots: la descarga la haces tú desde tu navegador. "
                         "Guarda el PDF en la carpeta «boletines» con su código al inicio del nombre (p. ej. «C-085-…», "
                         "«A7173.pdf» para un informe técnico) y la app lo lee sola.")}
    return _catalogo_viejo(refrescar)


def _catalogo_viejo(refrescar: bool = False) -> dict:
    global _cat_cache
    lista = None
    if not refrescar and _cat_cache and time.time() - _cat_cache[0] < 24 * 3600:
        lista = _cat_cache[1]
    if lista is None and not refrescar and CATALOGO_JSON.exists() and time.time() - CATALOGO_JSON.stat().st_mtime < 7 * 86400:
        lista = json.loads(CATALOGO_JSON.read_text(encoding="utf-8"))
    if lista is None:
        lista = _bajar_catalogo()
        if lista:
            CATALOGO_JSON.write_text(json.dumps(lista, ensure_ascii=False), encoding="utf-8")
    _cat_cache = (time.time(), lista)
    c = _conexion()
    tengo = {r[0] for r in c.execute("SELECT codigo FROM boletines") if r[0]}
    c.close()
    def grupo(b):   # 1 rocas y minerales industriales · 2 cartas geológicas · 3 regionales (geoquímica, prospección…)
        t = sin_tildes(b["titulo"])
        if "rocas y minerales industriales" in t or "minerales industriales" in t or b["tipo"].startswith("Rocas"):
            return 1
        return 2 if b["tipo"].startswith("Carta") else 3
    filas = [dict(b, descargado=bool(b["codigo"]) and b["codigo"] in tengo, grupo=grupo(b)) for b in lista]
    filas.sort(key=lambda b: (b["descargado"], b["grupo"], -(b["silicea_ab_km2"] or 0), b["km_fabrica"] or 1e9))
    return {"total": len(filas), "descargados": sum(b["descargado"] for b in filas), "boletines": filas,
            "nota": ("El repositorio de INGEMMET tiene protección anti-bots: la descarga la haces tú desde tu navegador. "
                     "Guarda el PDF en la carpeta «boletines» y la app lo lee sola.")}
