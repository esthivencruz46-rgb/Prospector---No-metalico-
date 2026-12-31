"""Informes técnicos de INGEMMET desde GEODOC (29/12/2026, pedido del usuario: «me aburre descargarlos a mano»).

GEODOC (https://tramite.ingemmet.gob.pe/BusquedaGeodoc/imagenes/Informes/<código>.pdf) es el archivo de trámite de
INGEMMET: sirve el PDF de cada INFORME TÉCNICO (código «A7181») sin protección anti-robots ni robots.txt. Se bajan DE A
UNO, con pausa entre pedidos, con la cadena de certificados completa (`geocatmin_rmi.bundle_ca`, nunca verify=False) y
verificando que lo recibido sea un PDF entero (cabecera, tamaño y que PyMuPDF lo abra) antes de dejarlo en «boletines».
El REPOSITORIO de INGEMMET (hdl.handle.net, repositorio.ingemmet.gob.pe) tiene protección anti-bots (Anubis) y NO se toca:
esos documentos los baja el usuario en su navegador y los guarda en «boletines» (importar solo desde Descargas: pendiente).
Solo en la laptop (carpeta «boletines»); en Render no hay dónde guardarlos.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import biblioteca

AQUI = Path(__file__).resolve().parent
CACHE = Path(os.environ.get("GEODOC_CACHE", AQUI / "datos" / "geodoc_cache.json"))
URL = "https://tramite.ingemmet.gob.pe/BusquedaGeodoc/imagenes/Informes/{}.pdf"
PAUSA = 2.5            # s entre un pedido y el siguiente (uno a la vez)
DIAS_404 = 60          # un «no está en GEODOC» se vuelve a probar después de estos días
MAX_MB = 400           # un PDF más grande no se baja (el mayor a 300 km de la planta pesa 154 MB)
RE_IT = re.compile(r"^A\d{4}$")


class Cancelado(Exception):
    pass


def disponible() -> bool:
    """Solo en la laptop: con la carpeta «boletines» y fuera de Render."""
    return biblioteca.CARPETA.is_dir() and not os.environ.get("RENDER")


def url(codigo: str) -> str:
    return URL.format(codigo)


# ---------------------------------------------------------------- caché de lo consultado (qué está y qué no)
_candado_cache = threading.Lock()


def leer_cache() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _anotar(codigo: str, **datos) -> None:
    with _candado_cache:
        c = leer_cache()
        c[codigo] = {**(c.get(codigo) or {}), **datos, "revisado": datetime.now().strftime("%Y-%m-%d")}
        tmp = CACHE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:      # a disco antes de reemplazar: un corte de luz no la deja en blanco
            fh.write(json.dumps(c, ensure_ascii=False, sort_keys=True))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, CACHE)


def _vencido(e: dict, dias: int) -> bool:
    try:
        return (datetime.now() - datetime.strptime(e.get("revisado") or "", "%Y-%m-%d")).days >= dias
    except ValueError:
        return True


def no_esta(codigo: str) -> bool:
    """True si GEODOC dijo hace poco que no tiene ese informe (404)."""
    e = leer_cache().get(codigo) or {}
    return e.get("estado") == 404 and not _vencido(e, DIAS_404)


# ---------------------------------------------------------------- nombres y candidatos
def nombre_archivo(codigo: str, titulo: str | None = None) -> str:
    """«A7181-evaluacion_de_peligros_geologicos_en_el_sector_x.pdf»: el código al inicio (así lo reconoce
    `biblioteca.codigo_de`) y el título en minúsculas sin tildes (una mayúscula seguida de cifras, p. ej. «Lote B2»,
    se leería como otro código). El título que muestra la app sale del índice de INGEMMET, no del nombre."""
    t = unicodedata.normalize("NFKD", titulo or "").encode("ascii", "ignore").decode().lower()
    palabras = re.findall(r"[a-z0-9]+", t)
    slug = ""
    for w in palabras:
        if len(slug) + len(w) + 1 > 70:
            break
        slug = f"{slug}_{w}" if slug else w
    return f"{codigo}-{slug}.pdf" if slug else f"{codigo}.pdf"


def en_biblioteca() -> set[str]:
    """Códigos de los PDF que ya están en la carpeta «boletines»."""
    return {c for c in (biblioteca.codigo_de(p.name) for p in biblioteca._pdfs()) if c}


def candidatos(radio_km: float | None = 300, codigos=None) -> list[dict]:
    """Informes técnicos del índice de INGEMMET que faltan en la biblioteca, a ≤ radio_km de la planta (None = todos),
    del más cercano al más lejano. Los que GEODOC no tiene (404 reciente) no entran."""
    import fuentes
    docs = fuentes.catalogo().get("documentos") or []
    tengo = en_biblioteca()
    cache = leer_cache()
    pedidos = set(codigos or [])
    out, vistos = [], set()
    for d in docs:
        c = d.get("codigo") or ""
        if not RE_IT.match(c) or c in tengo or c in vistos or (pedidos and c not in pedidos):
            continue
        km = d.get("km_fabrica")
        if radio_km is not None and (km is None or km > radio_km):
            continue
        e = cache.get(c) or {}
        if e.get("estado") == 404 and not _vencido(e, DIAS_404):
            continue
        vistos.add(c)
        out.append({"codigo": c, "titulo": d.get("titulo"), "km": km, "lugar": d.get("lugar"), "anio": d.get("anio"),
                    "bytes": e.get("bytes") if e.get("estado") == 200 else None})
    out.sort(key=lambda x: (x["km"] if x["km"] is not None else 1e9, x["codigo"]))
    return out


# ---------------------------------------------------------------- descarga
def _sesion():
    import requests

    import geocatmin_rmi
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0 (compatible; Prospector-RMI)"
    s.verify = geocatmin_rmi.bundle_ca()
    return s


def _es_pdf_entero(ruta: Path) -> int:
    """Páginas del PDF (0 = no se pudo abrir)."""
    try:
        import fitz
        with fitz.open(ruta) as doc:
            return doc.page_count
    except Exception:  # noqa: BLE001
        return 0


def descargar_uno(ses, codigo: str, titulo: str | None = None, cancelar=None) -> dict:
    """Baja un informe técnico a «boletines». Devuelve {estado: 'bajado'|'no_esta'|'ya'|'grande'|'error', ...}."""
    import requests
    if codigo in en_biblioteca():
        return {"estado": "ya"}
    destino = biblioteca.CARPETA / nombre_archivo(codigo, titulo)
    parte = biblioteca.CARPETA / (destino.name + ".part")
    ultimo = None
    for intento, espera in enumerate((0, 15, 45, 90)):
        if espera:
            for _ in range(espera):
                if cancelar and cancelar():
                    raise Cancelado
                time.sleep(1)
        try:
            with ses.get(url(codigo), stream=True, timeout=(20, 120), allow_redirects=False) as r:
                if r.status_code == 404:
                    _anotar(codigo, estado=404)
                    return {"estado": "no_esta"}
                if r.status_code in (429, 500, 502, 503, 504):
                    ultimo = f"HTTP {r.status_code}"
                    continue
                if r.status_code != 200:
                    _anotar(codigo, estado=r.status_code)
                    return {"estado": "error", "error": f"HTTP {r.status_code}"}
                largo = int(r.headers.get("content-length") or 0)
                if largo > MAX_MB * 1_000_000:
                    _anotar(codigo, estado=200, bytes=largo)
                    return {"estado": "grande", "bytes": largo}
                n, primero = 0, True
                with open(parte, "wb") as fh:
                    for trozo in r.iter_content(1 << 20):
                        if cancelar and cancelar():
                            raise Cancelado
                        if primero:
                            if not trozo.lstrip()[:5].startswith(b"%PDF"):
                                raise ValueError("GEODOC no devolvió un PDF")
                            primero = False
                        fh.write(trozo)
                        n += len(trozo)
                    fh.flush()
                    os.fsync(fh.fileno())     # a disco antes de renombrar (tras un corte de luz no queda un PDF en ceros)
            if largo and n != largo:
                ultimo = f"llegó incompleto ({n} de {largo} bytes)"
                continue
            paginas = _es_pdf_entero(parte)
            if not paginas:
                ultimo = "el PDF llegó dañado"
                continue
            os.replace(parte, destino)
            _anotar(codigo, estado=200, bytes=n)
            return {"estado": "bajado", "archivo": destino.name, "bytes": n, "paginas": paginas}
        except Cancelado:
            raise
        except ValueError as e:
            _anotar(codigo, estado="no_pdf")
            return {"estado": "error", "error": str(e)}
        except (requests.RequestException, OSError) as e:
            ultimo = type(e).__name__
        finally:
            if parte.exists():           # (si salió bien ya se renombró)
                try:
                    parte.unlink()
                except OSError:
                    pass
    return {"estado": "error", "error": ultimo or "sin respuesta"}


def descargar(cands: list[dict], pausa: float = PAUSA, log=print, cancelar=None, avance=None) -> dict:
    """Baja la lista DE A UNO con `pausa` s entre pedidos. `avance(i, cand, resultado)` tras cada uno."""
    ses = _sesion()
    tot = {"bajados": 0, "no_estan": 0, "fallidos": 0, "ya": 0, "grandes": 0, "bytes": 0}
    for i, c in enumerate(cands, 1):
        if cancelar and cancelar():
            break
        try:
            r = descargar_uno(ses, c["codigo"], c.get("titulo"), cancelar)
        except Cancelado:
            break
        clave = {"bajado": "bajados", "no_esta": "no_estan", "ya": "ya", "grande": "grandes"}.get(r["estado"], "fallidos")
        tot[clave] += 1
        tot["bytes"] += r.get("bytes", 0) if r["estado"] == "bajado" else 0
        log(f"{i}/{len(cands)} {c['codigo']} {r['estado']}"
            + (f" · {r['bytes'] / 1e6:.1f} MB · {r['paginas']} págs" if r["estado"] == "bajado" else "")
            + (f" · {r['error']}" if r.get("error") else ""))
        if avance:
            avance(i, c, r)
        if i < len(cands) and r["estado"] != "ya":
            for _ in range(int(pausa * 10)):
                if cancelar and cancelar():
                    break
                time.sleep(0.1)
    return tot


# ---------------------------------------------------------------- trabajo en segundo plano (app en la laptop)
_candado = threading.Lock()
_parar = threading.Event()
_estado: dict = {"estado": "inactivo", "total": 0, "hechos": 0, "bajados": 0, "no_estan": 0, "fallidos": 0, "mb": 0.0,
                 "actual": None, "inicio": None, "fin": None, "error": None, "radio_km": None, "ultimos": []}


def estado() -> dict:
    with _candado:
        e = dict(_estado)
        e["ultimos"] = list(_estado["ultimos"])
    e["disponible"] = disponible()
    return e


def cancelar() -> dict:
    _parar.set()
    return estado()


def iniciar(radio_km: float | None = 300, codigos=None, maximo: int | None = None) -> dict:
    """Empieza a bajar (en un hilo) los informes técnicos que faltan; al terminar, la biblioteca los lee sola."""
    if not disponible():
        raise RuntimeError("La descarga de GEODOC funciona en la laptop (carpeta «boletines»).")
    with _candado:
        if _estado["estado"] == "bajando":
            return estado()
    cands = candidatos(radio_km, codigos)
    if maximo:
        cands = cands[:maximo]
    _parar.clear()
    with _candado:
        _estado.update(estado="bajando", total=len(cands), hechos=0, bajados=0, no_estan=0, fallidos=0, mb=0.0,
                       actual=cands[0]["codigo"] if cands else None, inicio=datetime.now().isoformat(timespec="seconds"),
                       fin=None, error=None, radio_km=radio_km, ultimos=[])

    def avance(i, c, r):
        with _candado:
            _estado["hechos"] = i
            k = {"bajado": "bajados", "no_esta": "no_estan"}.get(r["estado"])
            if k:
                _estado[k] += 1
            elif r["estado"] not in ("ya",):
                _estado["fallidos"] += 1
            if r["estado"] == "bajado":
                _estado["mb"] = round(_estado["mb"] + r["bytes"] / 1e6, 1)
            _estado["ultimos"] = ([{"codigo": c["codigo"], "titulo": c.get("titulo"), "estado": r["estado"],
                                    "error": r.get("error")}] + _estado["ultimos"])[:8]
            _estado["actual"] = cands[i]["codigo"] if i < len(cands) else None

    def trabajo():
        try:
            descargar(cands, log=lambda s: None, cancelar=_parar.is_set, avance=avance)
        except Exception as e:  # noqa: BLE001
            with _candado:
                _estado["error"] = f"{type(e).__name__}: {e}"
        finally:
            with _candado:
                _estado.update(estado="cancelado" if _parar.is_set() else "listo", actual=None,
                               fin=datetime.now().isoformat(timespec="seconds"))
                nuevos = _estado["bajados"]
            if nuevos:
                biblioteca.revisar(forzar=True)      # la biblioteca los lee (OCR) y luego rehace lo que depende de ella

    threading.Thread(target=trabajo, daemon=True).start()
    return estado()
