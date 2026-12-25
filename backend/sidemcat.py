"""Lee el reporte PDF de un derecho minero de SIDEMCAT (INGEMMET) y saca nombre, código, zona, datum y vértices UTM.

20/12/2026, pedido del usuario: concesiones extinguidas que ya no están en GEOCATMIN pero sí en el reporte de
SIDEMCAT. La app NO consulta SIDEMCAT (no tiene servicio abierto): el usuario descarga el PDF en su navegador y lo sube.
El resultado solo LLENA el formulario de «concesión por coordenadas»; el usuario lo revisa y dibuja el borde.

Lectura tolerante porque el formato puede variar:
- números con separador de miles («8 481 000,00», «8,481,000.00») → se elige la lectura que cae en el rango UTM del Perú;
- en cada línea se forman pares Este/Norte (en cualquier orden); si una línea trae DOS pares (PSAD56 y WGS84) se elige
  el WGS84 según el orden en que el encabezado nombra los datums;
- se toma el PRIMER bloque continuo de vértices (si hay más, se avisa).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

E_MIN, E_MAX = 100_000, 900_000
N_MIN, N_MAX = 7_900_000, 10_100_000

_NUM = re.compile(r"(?<![\d.,])\d{1,3}(?:[ .,]\d{3})+(?:[.,]\d+)?(?![\d])|(?<![\d.,])\d{6,7}(?:[.,]\d+)?(?![\d])")


def _sin_tildes(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def _valor(tok: str) -> float | None:
    """Número UTM del token o None. Prueba «último separador = decimal» y «todo es miles»."""
    tok = tok.replace("\u00a0", " ")
    cands = []
    seps = [m.start() for m in re.finditer(r"[ .,]", tok)]
    if seps:
        ult = seps[-1]
        ent = re.sub(r"[ .,]", "", tok[:ult])
        dec = tok[ult + 1:]
        if tok[ult] != " ":
            cands.append(f"{ent}.{dec}")
        cands.append(re.sub(r"[ .,]", "", tok))
    else:
        cands.append(tok)
    for c in cands:
        try:
            v = float(c)
        except ValueError:
            continue
        if E_MIN <= v <= E_MAX or N_MIN <= v <= N_MAX:
            return v
    return None


def _pares(linea: str) -> list[tuple[float, float]]:
    vals = []
    for m in _NUM.finditer(linea):
        v = _valor(m.group(0))
        if v is not None:
            vals.append(v)
    pares, i = [], 0
    while i + 1 < len(vals):
        a, b = vals[i], vals[i + 1]
        if E_MIN <= a <= E_MAX and N_MIN <= b <= N_MAX:
            pares.append((a, b)); i += 2
        elif N_MIN <= a <= N_MAX and E_MIN <= b <= E_MAX:
            pares.append((b, a)); i += 2
        else:
            i += 1
    return pares


def texto_pdf(datos: bytes) -> str:
    import fitz  # PyMuPDF
    with fitz.open(stream=datos, filetype="pdf") as doc:
        if doc.page_count > 60:
            raise ValueError("El PDF tiene demasiadas páginas para ser un reporte de un derecho minero.")
        return "\n".join(p.get_text("text", sort=True) for p in doc)


def _ocr(datos: bytes) -> str:
    """Respaldo para PDF escaneados: Tesseract si está instalado (solo en la laptop)."""
    import os
    import shutil
    import subprocess

    import fitz
    exe = os.environ.get("TESSERACT_EXE") or shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if not os.path.exists(exe) and not shutil.which(exe):
        return ""
    partes = []
    with fitz.open(stream=datos, filetype="pdf") as doc:
        for p in list(doc)[:10]:
            png = p.get_pixmap(dpi=250).tobytes("png")
            r = subprocess.run([exe, "stdin", "stdout", "-l", "spa", "--psm", "6"], input=png, capture_output=True, timeout=120)
            partes.append(r.stdout.decode("utf8", "ignore"))
    return "\n".join(partes)


def leer(datos: bytes) -> dict:
    if not datos.startswith(b"%PDF"):
        raise ValueError("El archivo no es un PDF.")
    texto = texto_pdf(datos)
    avisos: list[str] = []
    if len(texto.strip()) < 40:
        texto = _ocr(datos)
        if len(texto.strip()) < 40:
            raise ValueError("El PDF es una imagen escaneada y no se pudo leer el texto. Copia los vértices a mano.")
        avisos.append("PDF escaneado: leído con OCR; revisa bien cada cifra.")
    return analizar_texto(texto, avisos)


def _campo(lineas: list[str], etiqueta: str) -> str:
    """Valor de «Etiqueta     VALOR» (formato del resumen de SIDEMCAT: separado por 2 o más espacios)."""
    et = _sin_tildes(etiqueta).upper()
    for ln in lineas:
        s = _sin_tildes(ln).upper()
        m = re.search(rf"(?:^|\s{{2,}}){re.escape(et)}\s{{2,}}(\S.*?)(?:\s{{2,}}|$)", s)
        if m:
            return ln[m.start(1):m.end(1)].strip()
    return ""


def analizar_texto(texto: str, avisos: list[str] | None = None) -> dict:
    avisos = list(avisos or [])
    lineas = [ln.strip() for ln in texto.splitlines()]
    plano = _sin_tildes(texto).upper()

    # --- bloques de vértices
    bloques: list[list[int]] = []
    actual: list[int] = []
    hueco = 0
    for i, ln in enumerate(lineas):
        if _pares(ln):
            actual.append(i); hueco = 0
        elif actual:
            hueco += 1
            if hueco > 2:
                bloques.append(actual); actual = []; hueco = 0
    if actual:
        bloques.append(actual)
    bloques = [b for b in bloques if len(b) >= 3]
    if not bloques:
        raise ValueError("No encontré una tabla de vértices (Este y Norte UTM) en el PDF.")
    if len(bloques) > 1:
        avisos.append(f"El reporte trae {len(bloques)} tablas de coordenadas; se usó la primera. Revisa que sea la del derecho.")
    bloque = bloques[0]

    # --- datum (y cuál columna si hay dos pares por línea)
    antes = _sin_tildes(" ".join(lineas[max(0, bloque[0] - 15):bloque[0]])).upper()
    def orden(t: str) -> list[str]:
        pos = {d: t.find(k) for d, k in (("WGS84", "WGS"), ("PSAD56", "PSAD"))}
        return [d for d, p in sorted(pos.items(), key=lambda x: x[1]) if p >= 0]
    en_cab = orden(antes)
    en_todo = orden(plano)
    dos = sum(1 for i in bloque if len(_pares(lineas[i])) >= 2) >= len(bloque) / 2
    col = 0
    if dos:
        orden_cols = en_cab if len(en_cab) == 2 else en_todo
        if len(orden_cols) == 2:
            col = orden_cols.index("WGS84")
            datum = "WGS84"
        else:
            datum = en_cab[0] if en_cab else (en_todo[0] if en_todo else "WGS84")
            avisos.append("La tabla trae dos juegos de coordenadas y no se pudo saber cuál es WGS84: se usó el primero; revisa el datum.")
    else:
        if en_cab:
            datum = en_cab[-1] if len(en_cab) == 1 else en_cab[0]
        elif en_todo:
            datum = en_todo[0]
        else:
            datum = "WGS84"
            avisos.append("El reporte no dice el datum: se asumió WGS84 (los títulos antiguos usan PSAD56).")
        if len(en_cab) == 2 or (not en_cab and len(en_todo) == 2):
            avisos.append("El reporte menciona WGS84 y PSAD56: confirma el datum de la tabla.")

    vertices: list[list[float]] = []
    for i in bloque:
        pp = _pares(lineas[i])
        e, n = pp[min(col, len(pp) - 1)]
        if not vertices or vertices[-1] != [e, n]:
            vertices.append([e, n])
    if len(vertices) >= 2 and vertices[0] == vertices[-1]:
        vertices.pop()

    # --- zona
    zona = None
    for i, ln in enumerate(lineas):
        if re.search(r"ZONA\s+UTM\s*$", _sin_tildes(ln).upper()):
            for sig in lineas[i + 1:i + 4]:
                mz = re.search(r"\b(17|18|19)\s*$", sig)
                if mz:
                    zona = int(mz.group(1))
                    break
            if zona:
                break
    m = None if zona else re.search(r"ZONA\s*(?:UTM)?\s*(?:GEOGRAFICA)?\s*[:\-N°º.]*\s*(17|18|19)\b", plano)
    if not m:
        m = re.search(r"\b(17|18|19)\s*(?:SUR|S\b|[KLM]\b)", plano)
    if m:
        zona = int(m.group(1))
    elif not zona:
        zona = 18
        avisos.append("El reporte no dice la zona UTM: se asumió 18; cámbiala si es 17 o 19.")

    # --- código y nombre
    codigo = re.sub(r"[^A-Za-z0-9]", "", _campo(lineas, "Código")).upper()[:20]
    mc = None if codigo else re.search(r"COD(?:IGO)?\.?\s*(?:UNICO|DEL? DERECHO|DE DERECHO)?\s*(?:MINERO)?\s*[:.]?\s*(\d{2}[- ]?\d{5}[- ]?\d{2})", plano) \
        or re.search(r"(?<!\d)(\d{2}-\d{5}-\d{2})(?!\d)", plano) or re.search(r"(?<!\d)(\d{9})(?!\d)", plano)
    if mc:
        codigo = re.sub(r"\D", "", mc.group(1))
    nombre = ""
    for patron in (r"(?:NOMBRE|DENOMINACION)\s*(?:DEL?\s*(?:DERECHO|PETITORIO|CONCESION)(?:\s*MINER[AO])?)?\s*[:]\s*(.+)",
                   r"(?:DERECHO MINERO|PETITORIO|CONCESION MINERA)\s*[:]\s*(.+)"):
        for ln in lineas:
            mm = re.search(patron, _sin_tildes(ln).upper())
            if mm:
                # mismo texto con tildes/Ñ del original
                ini = len(_sin_tildes(ln)) - len(mm.group(1))
                cand = ln[ini:].strip(" :.-")
                cand = re.split(r"\s{2,}|\s(?:COD|CÓD|C[OÓ]DIGO)\b", cand)[0].strip()
                if cand and not re.fullmatch(r"[\d\s\-]+", cand):
                    nombre = cand[:80]
                    break
        if nombre:
            break
    if not nombre:
        nombre = _campo(lineas, "Nombre")[:80]
    situacion, est = _campo(lineas, "Situación"), _campo(lineas, "Estado")
    estado = ""
    if situacion or est:
        estado = " · ".join(x for x in (situacion, est) if x)[:60]
    elif "EXTINGUID" in plano or "EXTINCION" in plano:
        estado = "extinguida (según el reporte)"
    if not nombre:
        avisos.append("No encontré el nombre del derecho: escríbelo.")
    return {"nombre": nombre, "codigo": codigo, "zona": zona, "datum": datum, "vertices": vertices,
            "estado": estado, "avisos": avisos}


# ---------------------------------------------------------------------------------------------------------------
# Consulta pública de SIDEMCAT (20/12/2026; el usuario indicó que es de acceso libre:
# https://digital.ingemmet.gob.pe/serviciosdigitales/app/sidemcat/consulta). Es la MISMA petición que hace la
# página al buscar y al tocar la lupa «generar reporte»: una consulta por pedido del usuario, sin saltar nada.
API = "https://digital.ingemmet.gob.pe/serviciosdigitales/app/backend/api/Consulta"
_UA = {"User-Agent": "Mozilla/5.0 (Prospector RMI)", "Accept": "application/json, application/pdf"}


def _get(url: str, timeout: int = 40):
    """digital.ingemmet.gob.pe tampoco envía el intermedio Sectigo (como GEOCATMIN): sin bundle_ca() Python falla
    con CERTIFICATE_VERIFY_FAILED (24/12/2026). Se usa SIEMPRE el bundle (certifi + intermedio), nunca verify=False."""
    import requests
    import geocatmin_rmi as g
    r = requests.get(url, headers=_UA, timeout=timeout, verify=g.bundle_ca())
    r.raise_for_status()
    return r


PAGINA = "https://digital.ingemmet.gob.pe/serviciosdigitales/app/sidemcat/consulta"


def responde(timeout: int = 12) -> tuple[bool, str | None]:
    """¿Responde SIDEMCAT? (indicador de la cabecera; UNA petición a la página pública de consulta, como máximo cada
    5 min). Devuelve (ok, motivo si no responde)."""
    import requests
    import geocatmin_rmi as g
    try:
        r = requests.get(PAGINA, headers=_UA, timeout=timeout, verify=g.bundle_ca())
        return (r.status_code < 500, None if r.status_code < 500 else f"error {r.status_code} del servidor de INGEMMET")
    except requests.exceptions.SSLError:
        return False, "certificado no válido en el servidor de INGEMMET"
    except requests.exceptions.Timeout:
        return False, "no respondió a tiempo"
    except Exception as e:  # noqa: BLE001
        return False, f"sin conexión ({type(e).__name__})"


def buscar(q: str) -> list[dict]:
    """Derechos mineros de SIDEMCAT por código (si parece código) o por nombre. Máx. 60."""
    from urllib.parse import quote
    q = (q or "").strip()
    if len(q) < 2:
        return []
    es_codigo = bool(re.fullmatch(r"[0-9][0-9A-Za-z\-]{6,}", q)) and sum(c.isdigit() for c in q) >= 6
    modo = 2 if es_codigo else 1
    termino = re.sub(r"[^0-9A-Za-z]", "", q).upper() if es_codigo else q
    try:
        d = _get(f"{API}/GetConsultaDM/{modo}/{quote(termino, safe='')}").json()
    except ValueError as e:
        raise SinRespuesta("SIDEMCAT respondió algo que no es una lista de derechos (el servicio está fallando).") from e
    except Exception as e:  # noqa: BLE001
        raise _sin_respuesta(e, "", 40) from e
    out = []
    for r in ((d.get("data") or {}).get("resultado") or [])[:60]:
        out.append({"codigo": r.get("cgCodigo") or "", "nombre": (r.get("peNomDer") or "").strip(),
                    "situacion": r.get("seDesSit") or "", "estado": re.sub(r"^[A-Z]{2,4}-", "", r.get("estado") or ""),
                    "tipo": r.get("teDesTip") or ""})
    # primero las coincidencias exactas de nombre
    qq = _sin_tildes(q).upper()
    out.sort(key=lambda x: (_sin_tildes(x["nombre"]).upper() != qq, x["situacion"] != "EXTINGUIDO", x["nombre"]))
    return out


# ERRORES CLAROS Y CACHÉ (25/12/2026, pedido del usuario: «¿por qué demora mucho?» y el mensaje «SIDEMCAT no respondió:
# No module named 'fitz'», que en realidad era la librería que faltaba en la laptop). Se separa «SIDEMCAT no respondió»
# de «respondió, pero no se pudo leer el PDF», y cada reporte leído se guarda DIAS_CACHE días por código: volver a
# abrirlo es instantáneo y no se le vuelve a pedir a SIDEMCAT. main.py los devuelve con 424/422 (NO 502: la app
# reintenta sola los 502 y eso volvía a pedir el reporte a SIDEMCAT varias veces).
class SinRespuesta(Exception):
    """SIDEMCAT no respondió (tiempo agotado, sin conexión o error del servidor de INGEMMET)."""


class PdfIlegible(Exception):
    """SIDEMCAT respondió, pero el reporte no se pudo leer."""


ESPERA_REPORTE = 90                    # s: SIDEMCAT arma el PDF en el momento (suele tardar 10–60 s)
DIAS_CACHE = 3
MAX_CACHE = 300
CACHE = Path(__file__).resolve().parent / "datos" / "sidemcat_cache.json"
_LOCK = threading.Lock()


def _cache() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _guardar_cache(cod: str, r: dict, consultado: str) -> None:
    with _LOCK:
        c = _cache()
        c[cod] = {"t": time.time(), "consultado": consultado, "r": r}
        if len(c) > MAX_CACHE:                     # se quedan los más recientes
            c = dict(sorted(c.items(), key=lambda kv: -kv[1].get("t", 0))[:MAX_CACHE])
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            tmp = CACHE.with_suffix(".tmp")
            tmp.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, CACHE)
        except OSError:
            pass


def _sin_respuesta(e: Exception, que: str, espera: int) -> SinRespuesta:
    import requests
    if isinstance(e, requests.exceptions.Timeout):
        return SinRespuesta(f"SIDEMCAT no respondió en {espera} s{que}. Vuelve a intentar en unos minutos o descarga el "
                            "reporte en tu navegador (lupa de la consulta de SIDEMCAT) y súbelo con «Leer el reporte PDF de SIDEMCAT».")
    if isinstance(e, requests.exceptions.SSLError):
        return SinRespuesta("No se pudo verificar el certificado de SIDEMCAT (servidor de INGEMMET).")
    if isinstance(e, requests.exceptions.ConnectionError):
        return SinRespuesta("No se pudo conectar con SIDEMCAT: sin internet o la página de INGEMMET está caída.")
    if isinstance(e, requests.exceptions.HTTPError):
        st = e.response.status_code if e.response is not None else "?"
        return SinRespuesta(f"SIDEMCAT respondió con error {st}: el servicio de INGEMMET está fallando; vuelve a intentar más tarde.")
    return SinRespuesta(f"SIDEMCAT no respondió ({type(e).__name__}).")


def reporte(codigo: str, nuevo: bool = False) -> dict:
    """Descarga el «Resumen del derecho minero» (PDF) de SIDEMCAT y lee sus vértices. Usa el reporte guardado si tiene
    menos de DIAS_CACHE días (salvo `nuevo`). Devuelve además `cache`, `consultado` (ISO, UTC) y `segundos`."""
    cod = re.sub(r"[^0-9A-Za-z]", "", codigo or "").upper()
    if len(cod) < 7:
        raise ValueError("Código de derecho minero no válido.")
    if not nuevo:
        x = _cache().get(cod)
        if x and time.time() - float(x.get("t", 0)) < DIAS_CACHE * 86400 and x.get("r"):
            return {**x["r"], "cache": True, "consultado": x.get("consultado", ""), "segundos": 0}
    t0 = time.time()
    try:
        datos = _get(f"{API}/GetReportePDF/{cod}/false", timeout=ESPERA_REPORTE).content
    except Exception as e:  # noqa: BLE001
        raise _sin_respuesta(e, " (a veces tarda en armar el reporte)", ESPERA_REPORTE) from e
    if not datos.startswith(b"%PDF"):
        raise PdfIlegible("SIDEMCAT respondió, pero no devolvió el reporte en PDF (el código no existe o el servicio está fallando).")
    try:
        r = leer(datos)
    except ImportError as e:
        raise PdfIlegible("SIDEMCAT respondió, pero falta la librería PyMuPDF en el servidor para leer el PDF. En la laptop: cierra "
                          "la ventana «Prospector - servidor» y vuelve a abrir «Abrir Prospector» (la instala sola).") from e
    except ValueError as e:
        raise PdfIlegible(f"SIDEMCAT respondió, pero no se pudo leer el PDF: {e}") from e
    except Exception as e:  # noqa: BLE001
        raise PdfIlegible(f"SIDEMCAT respondió, pero no se pudo leer el PDF ({type(e).__name__}: {e}).") from e
    if not r.get("codigo"):
        r["codigo"] = cod
    consultado = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if len(r.get("vertices") or []) >= 3:          # solo se guardan las lecturas útiles
        _guardar_cache(cod, r, consultado)
    return {**r, "cache": False, "consultado": consultado, "segundos": round(time.time() - t0, 1)}
