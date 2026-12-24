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

import re
import unicodedata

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
    d = _get(f"{API}/GetConsultaDM/{modo}/{quote(termino, safe='')}").json()
    out = []
    for r in ((d.get("data") or {}).get("resultado") or [])[:60]:
        out.append({"codigo": r.get("cgCodigo") or "", "nombre": (r.get("peNomDer") or "").strip(),
                    "situacion": r.get("seDesSit") or "", "estado": re.sub(r"^[A-Z]{2,4}-", "", r.get("estado") or ""),
                    "tipo": r.get("teDesTip") or ""})
    # primero las coincidencias exactas de nombre
    qq = _sin_tildes(q).upper()
    out.sort(key=lambda x: (_sin_tildes(x["nombre"]).upper() != qq, x["situacion"] != "EXTINGUIDO", x["nombre"]))
    return out


def reporte(codigo: str) -> dict:
    """Descarga el «Resumen del derecho minero» (PDF) de SIDEMCAT y lee sus vértices."""
    cod = re.sub(r"[^0-9A-Za-z]", "", codigo or "").upper()
    if len(cod) < 7:
        raise ValueError("Código de derecho minero no válido.")
    datos = _get(f"{API}/GetReportePDF/{cod}/false", timeout=90).content
    if not datos.startswith(b"%PDF"):
        raise ValueError("SIDEMCAT no devolvió el reporte en PDF.")
    r = leer(datos)
    if not r.get("codigo"):
        r["codigo"] = cod
    return r
