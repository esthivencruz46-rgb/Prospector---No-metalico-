"""API de Prospector RMI.

Endpoints:
  GET  /health        → {"status": "ok"}   (GET y HEAD, para UptimeRobot)
  GET  /materiales    → catálogo para el buscador
  POST /buscar        → cascada RMI → geología 50K → 100K dentro del área
  POST /sentinel      → índices Sentinel-2 de limpieza sobre el área (una cuadrícula 1:25 000)
  GET  /formaciones   → catálogo de formaciones/depósitos silíceos (+ /{id}/hojas)

La app (navegador o APK) no puede leer GEOCATMIN directo porque INGEMMET no
envía cabeceras CORS; por eso estas consultas pasan por aquí (mismo
esquema que MineLINK: frontend en Vercel, backend en Render).
"""

import os
import re
import sys
import threading
import time
from urllib.parse import quote


def _cargar_env_local() -> None:
    """Lee backend/.env (si existe) para correr en la PC sin exportar
    variables a mano. No pisa variables ya definidas (en Render se usan las
    del panel). .env está en .gitignore: nunca se sube a GitHub."""
    ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(ruta):
        return
    with open(ruta, encoding="utf-8-sig") as f:
        for linea in f:
            linea = linea.strip()
            if not linea or linea.startswith("#") or "=" not in linea:
                continue
            clave, valor = linea.split("=", 1)
            valor = valor.strip().strip('"').strip("'")
            if valor:
                os.environ.setdefault(clave.strip(), valor)


_cargar_env_local()

from fastapi import FastAPI, HTTPException, Query, Response  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, Field

import barrido
import bibliografia
import concesiones_info
import geocatmin_rmi
import geologia_mapa
import geologia_texto
import libres
import mapa_geologico
import materias_primas  # carga las materias primas creadas en la app (datos/materias_primas.json)
import relieve
import restricciones
import rutas
import sentinel_silice
import sidemcat
from materiales import filtro_texto, formaciones_publicas, lista_publica

app = FastAPI(title="Prospector RMI API", version="1.0.0")
# índice de la geología local (búsqueda «ortosa», ficha del punto): se arma en segundo plano al arrancar
if "pytest" not in sys.modules:
    geologia_texto.precalentar()
# rankings y censos (~1 MB de JSON) viajan comprimidos: en el celular baja ~6 veces menos
app.add_middleware(GZipMiddleware, minimum_size=20_000)

origenes = [
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    # APK con Capacitor
    "http://localhost",
    "https://localhost",
    "capacitor://localhost",
]
frontend_url = os.environ.get("FRONTEND_URL", "").strip().strip('"').strip("'").rstrip("/")
if frontend_url:
    origenes.append(frontend_url)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origenes,
    # dominios de Vercel del proyecto y sus previews
    allow_origin_regex=os.environ.get(
        "FRONTEND_REGEX", r"https://prospector-rmi[a-z0-9-]*\.vercel\.app"),
    allow_methods=["*"],
    allow_headers=["*"],
)


class Busqueda(BaseModel):
    material: str = "arena_silicea"
    # anillo [[lng, lat], ...] en WGS84
    poligono: list[list[float]] = Field(..., min_length=3, max_length=500)


class AnalisisSentinel(BaseModel):
    poligono: list[list[float]] = Field(..., min_length=3, max_length=500)
    afloramientos: list[dict] = Field(default_factory=list, max_length=300)
    # zonas de la 1:100 000 para los modos de prioridad «1:100 000» y «ambas» (opcional)
    afloramientos_100k: list[dict] = Field(default_factory=list, max_length=300)


@app.get("/health")
@app.head("/health")
def health():
    import geologia_local
    try:
        geo = {e: v["fecha"] for e, v in geologia_local.estado().items() if v["completo"]}
    except Exception:  # noqa: BLE001
        geo = {}
    # geologia_local: escalas con copia local (fecha de descarga); sin ella se consulta GEOCATMIN en vivo
    # geologia_texto: búsqueda por texto, capa de búsqueda e información del punto desde esa copia (la app la usa
    # en vez de GEOCATMIN cuando es true; ver geologia_texto.py)
    try:
        texto_local = geologia_texto.listo()
    except Exception:  # noqa: BLE001
        texto_local = False
    return {"status": "ok", "sentinel": sentinel_silice.disponible(), "geologia_local": geo,
            "geologia_texto": texto_local}


_ESTADO: dict = {"t": 0.0, "geocatmin": None, "fallos": 0,
                 "t_sid": 0.0, "sidemcat": None, "sidemcat_motivo": None, "fallos_sid": 0}


def _geocatmin_responde() -> bool:
    """Dos intentos (desde Render, en EE. UU., GEOCATMIN a veces tarda > 8 s en la primera respuesta)."""
    for url, espera in ((f"{geocatmin_rmi.BASE}/SERV_GEOLOGIA_100K_INTEGRADA/MapServer", 12),
                        (f"{geocatmin_rmi.BASE}?", 15)):
        try:
            r = geocatmin_rmi._SES.get(url.rstrip("?"), params={"f": "json"}, timeout=espera)
            if r.status_code == 200:
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


def _respaldo_responde() -> bool | None:
    """¿Responde el servidor de respaldo de INGEMMET (geocatminnube)? Solo se pregunta con el principal fallando.
    None = no aplica (GEOCATMIN simulado)."""
    if geocatmin_rmi.BASE.rstrip("/") != geocatmin_rmi.PRINCIPAL or not geocatmin_rmi.RESPALDO:
        return None
    try:
        r = geocatmin_rmi._SES.get(f"{geocatmin_rmi.RESPALDO}/SERV_GEOLOGIA_100K_INTEGRADA/MapServer",
                                   params={"f": "json"}, timeout=12)
        return r.status_code == 200 and "layers" in r.text[:4000]
    except Exception:  # noqa: BLE001
        return False


@app.get("/estado")
def estado_servicios():
    """¿Responde GEOCATMIN? (para el indicador de la app; se revisa como máximo cada 60 s).
    Recién a la SEGUNDA revisión fallida seguida se marca «no responde» (una lentitud suelta
    pintaba el indicador en rojo y mostraba el aviso aunque las búsquedas funcionaban)."""
    import time as _t
    from concurrent.futures import ThreadPoolExecutor
    ahora = _t.time()
    revisar_geo = ahora - _ESTADO["t"] > 60
    revisar_sid = ahora - _ESTADO["t_sid"] > 300          # SIDEMCAT: como máximo cada 5 min (24/12/2026)
    if revisar_geo or revisar_sid:
        with ThreadPoolExecutor(2) as ex:
            f_geo = ex.submit(_geocatmin_responde) if revisar_geo else None
            f_sid = ex.submit(sidemcat.responde) if revisar_sid else None
            if f_geo:
                if f_geo.result():
                    _ESTADO["geocatmin"], _ESTADO["fallos"] = True, 0
                    _ESTADO["respaldo"] = None
                else:
                    _ESTADO["fallos"] += 1
                    if _ESTADO["fallos"] >= 2:
                        _ESTADO["geocatmin"] = False
                    _ESTADO["respaldo"] = _respaldo_responde()
                _ESTADO["t"] = _t.time()
            if f_sid:
                ok, motivo = f_sid.result()
                # igual que GEOCATMIN: «no responde» recién a la segunda revisión fallida seguida
                if ok:
                    _ESTADO.update(sidemcat=True, sidemcat_motivo=None, fallos_sid=0)
                else:
                    _ESTADO["fallos_sid"] += 1
                    if _ESTADO["fallos_sid"] >= 2 or _ESTADO["sidemcat"] is None:
                        _ESTADO.update(sidemcat=False, sidemcat_motivo=motivo)
                _ESTADO["t_sid"] = _t.time()
    return {"geocatmin": _ESTADO["geocatmin"], "geocatmin_respaldo": _ESTADO.get("respaldo"),
            "sentinel": sentinel_silice.disponible(),
            "sidemcat": _ESTADO["sidemcat"], "sidemcat_motivo": _ESTADO["sidemcat_motivo"],
            "earthdata": _token_earthdata(), **health()}


def _token_earthdata() -> dict:
    """Vencimiento del token de Earthdata (EMIT): la app avisa una semana antes (27/12/2026). Sin mostrar el token."""
    try:
        import emit
        return emit.token_info()
    except Exception:  # noqa: BLE001
        return {"con_cuenta": False}


@app.get("/materiales")
def materiales():
    return lista_publica()


# ---------------------------------------------------------------- editor de materias primas
class DefMateria(BaseModel):
    id: str | None = None
    nombre: str = ""
    sinonimos: list[str] = []
    clases: dict[str, list[str]] = {}
    formaciones: list[str] = []
    descartar: list[str] = []
    rmi: list[str] = []
    nota: str = ""


class PruebaMateria(BaseModel):
    definicion: DefMateria
    litologia: str = ""
    unidad: str = ""
    roca_dominante: str = ""


@app.get("/materias_primas/{mid}")
def materia_ver(mid: str):
    d = materias_primas.publica(mid)
    if not d:
        raise HTTPException(status_code=404, detail="No existe esa materia prima.")
    return d


@app.post("/materias_primas")
def materia_guardar(d: DefMateria):
    try:
        g = materias_primas.guardar(d.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return g


@app.delete("/materias_primas/{mid}")
def materia_borrar(mid: str):
    if mid in materias_primas.FABRICA:
        raise HTTPException(status_code=422, detail="Las materias primas de fábrica no se borran.")
    if not materias_primas.borrar(mid):
        raise HTTPException(status_code=404, detail="No existe esa materia prima.")
    return {"ok": True}


@app.post("/materias_primas/probar")
def materia_probar(p: PruebaMateria):
    """Clasifica un texto de ejemplo con la definición (sin guardarla)."""
    try:
        return materias_primas.probar(p.definicion.model_dump(), {
            "LITOLOGIA": p.litologia, "UNIDAD": p.unidad, "LITO1": p.roca_dominante or None})
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e




@app.get("/formaciones")
def formaciones(material: str = "arena_silicea"):
    """Catálogo de formaciones/depósitos con sus filtros SQL para el mapa."""
    return formaciones_publicas(material)


def _hojas(clave: str, sql50: str) -> list[dict]:
    """Hojas 1:50 000 con polígonos del filtro: de la copia local si existe (al instante) y si no de GEOCATMIN.
    GEOCATMIN caído → 424 (no 502: la app reintenta los 502 por minutos pensando que el servidor despierta)."""
    if geologia_texto.listo():
        return geologia_texto.hojas(sql50)
    try:
        return geocatmin_rmi.hojas_por_sql(clave, sql50)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=424, detail=f"GEOCATMIN de INGEMMET no respondió ({type(e).__name__}). "
                                                    "Vuelve a intentarlo en unos minutos.") from e


@app.get("/formaciones/{fid}/hojas")
def hojas_formacion(fid: str, material: str = "arena_silicea"):
    """Hojas 1:50 000 donde aparece la formación (para ir a ellas)."""
    from materiales import FORMACIONES
    item = next((f for f in FORMACIONES.get(material, []) if f["id"] == fid), None)
    if not item:
        raise HTTPException(status_code=404, detail="Formación desconocida.")
    return _hojas(f"{material}:{fid}", item["sql50"])


@app.get("/geologia/filtro")
def geologia_filtro(texto: str):
    """Texto libre (p. ej. "Chimú", "cuarcita", "arena cuarzosa") → filtro de mapa."""
    f = filtro_texto(texto)
    if not f:
        raise HTTPException(status_code=422, detail="Escribe al menos una palabra de 3 letras.")
    return f


@app.get("/geologia/hojas")
def geologia_hojas(texto: str):
    """Hojas 1:50 000 donde aparece el texto buscado."""
    f = filtro_texto(texto)
    if not f:
        raise HTTPException(status_code=422, detail="Escribe al menos una palabra de 3 letras.")
    return _hojas(f["id"], f["sql50"])


@app.get("/geologia/filtro/imagen")
def geologia_filtro_imagen(f: str, oeste: float, sur: float, este: float, norte: float,
                           ancho: int = 1024, alto: int = 768, material: str = "arena_silicea"):
    """PNG de la vista con los polígonos de una búsqueda («texto:…») o de un ítem del catálogo, desde la copia
    local (solo en el servidor que la tiene: /health → geologia_texto; si no, 404 y la app usa GEOCATMIN)."""
    if not (-25 < sur < norte < 5 and -90 < oeste < este < -60):
        raise HTTPException(status_code=422, detail="Vista fuera del Perú.")
    try:
        png = geologia_texto.imagen(f, material, oeste, sur, este, norte, ancho, alto)
    except geologia_texto.SinCopia as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/geologia/punto")
def geologia_punto(lat: float, lon: float, material: str = "arena_silicea"):
    """«Ver información» de la tarjeta de la cuadrícula: unidades 1:50 000 y 1:100 000 en el punto tocado, con su
    clase A/B/C y la lectura para la materia prima (copia local o GEOCATMIN en vivo)."""
    if not (-19 < lat < 1 and -82 < lon < -68):
        raise HTTPException(status_code=422, detail="El punto está fuera del Perú.")
    try:
        return geologia_texto.en_punto(lat, lon, material)
    except geologia_texto.SinRespuesta as e:
        raise HTTPException(status_code=424, detail=str(e)) from e


@app.get("/bibliografia")
def bibliografia_zona(sur: float, oeste: float, norte: float, este: float):
    """Boletines, memorias y mapas oficiales de INGEMMET que cubren la cuadrícula."""
    if not (-19 < sur < norte < 1 and -82 < oeste < este < -68) or norte - sur > 0.6 or este - oeste > 0.6:
        raise HTTPException(status_code=422, detail="Área fuera del Perú o demasiado grande.")
    try:
        return bibliografia.consultar(sur, oeste, norte, este)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"GEOCATMIN no respondió ({type(e).__name__}).") from e


class ItemVigilado(BaseModel):
    id: str
    anillo: list[list[float]]
    previo: dict | None = None
    propio: bool = False


class PeticionVigilancia(BaseModel):
    items: list[ItemVigilado] = Field(..., min_length=1, max_length=60)


@app.post("/vigilancia/revisar")
def vigilancia_revisar(p: PeticionVigilancia):
    """Compara el catastro actual de INGEMMET con la foto anterior de cada área vigilada (ver vigilancia.py)."""
    import vigilancia
    return vigilancia.revisar([i.model_dump() for i in p.items])


@app.get("/ranking")
def ranking_nacional():
    """Ranking nacional de cuadrículas con geología A/B libre y utilizable (censos guardados; sin GEOCATMIN)."""
    import ranking
    return {**ranking.resumen(), "filas": ranking.filas(), "vidrio": ranking.vidrio(), "descripcion": ranking.descripcion()}


# ACTUALIZACIÓN INCREMENTAL DEL RANKING (26/12/2026): solo en la laptop (necesita datos/geologia.sqlite y los censos;
# en Render el sistema de archivos se borra en cada despliegue). La corre scripts/actualizar_ranking.py en otro proceso.
def _actualizador_disponible() -> bool:
    return not os.environ.get("RENDER") and os.path.exists(os.path.join(os.path.dirname(__file__), "datos", "geologia.sqlite"))


def _actualizador_en_curso() -> bool:
    lock = os.path.join(os.path.dirname(__file__), "datos", "actualizacion_ranking.lock")
    return os.path.exists(lock) and time.time() - os.path.getmtime(lock) < 6 * 3600


@app.get("/ranking/actualizacion")
def ranking_actualizacion():
    """Fecha de la última actualización, si hay una en curso y las últimas líneas del registro."""
    import ranking
    log = os.path.join(os.path.dirname(__file__), "datos", "actualizacion_ranking.log")
    lineas = []
    if os.path.exists(log):
        with open(log, encoding="utf-8", errors="replace") as fh:
            lineas = [x.rstrip() for x in fh.readlines()[-12:]]
    return {"disponible": _actualizador_disponible(), "en_curso": _actualizador_en_curso(),
            "ultima": ranking.actualizacion(), "registro": lineas}


@app.post("/ranking/actualizar")
def ranking_actualizar(publicar: bool = True):
    """Lanza la actualización incremental en segundo plano (catastro, áreas reservadas y, cada 30 días, geología)."""
    if not _actualizador_disponible():
        raise HTTPException(409, "La actualización del ranking corre en la laptop (con la geología local), no en este servidor.")
    if _actualizador_en_curso():
        return {"lanzado": False, "motivo": "ya hay una actualización en curso"}
    import subprocess
    script = os.path.join(os.path.dirname(__file__), "scripts", "actualizar_ranking.py")
    banderas = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    subprocess.Popen([sys.executable, script] + (["--publicar"] if publicar else []), cwd=os.path.dirname(__file__),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=banderas,
                     env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return {"lanzado": True}


@app.get("/emit/cobertura")
def emit_cobertura(sur: float, oeste: float, norte: float, este: float):
    """Tomas EMIT (NASA) de minerales (calcita, dolomita…) sobre el recuadro: catálogo público CMR, sin cuenta."""
    if not (-19 <= sur < norte <= 1 and -82 <= oeste < este <= -68) or (norte - sur) * (este - oeste) > 1:
        raise HTTPException(422, "Recuadro fuera del Perú o mayor que 1 grado²")
    import emit
    try:
        return emit.cobertura(sur, oeste, norte, este)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(424, f"El catálogo de la NASA (CMR) no respondió: {type(e).__name__}") from e


def _emit_minerales(sur: float, oeste: float, norte: float, este: float, titulo: str | None = None,
                    poligono: dict | None = None, zonas: list[dict] | None = None):
    if not (-19 <= sur < norte <= 1 and -82 <= oeste < este <= -68) or (norte - sur) * (este - oeste) > 0.1:
        raise HTTPException(422, "Recuadro fuera del Perú o mayor que una hoja 1:50 000")
    import emit
    try:
        return emit.minerales(sur, oeste, norte, este, titulo, poligono=poligono, zonas=zonas)
    except emit.SinCuenta as e:
        raise HTTPException(424, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(424, f"La NASA no respondió al leer la toma EMIT: {type(e).__name__}: {str(e)[:120]}") from e


@app.get("/emit/minerales")
def emit_minerales(sur: float, oeste: float, norte: float, este: float, titulo: str | None = None):
    """Mapa de minerales EMIT por píxel (60 m) del recuadro: hierro/ferromagnesianos (grupo 1) y carbonatos/arcillas
    (grupo 2), leído POR PARTES de la nube de la NASA con el token de Earthdata del usuario (EARTHDATA_TOKEN).
    Nunca 502/503/504 (la app los reintenta): 424 = sin cuenta o la NASA no respondió; 422 = datos inválidos."""
    return _emit_minerales(sur, oeste, norte, este, titulo)


class PeticionEmit(BaseModel):
    sur: float
    oeste: float
    norte: float
    este: float
    titulo: str | None = None
    poligono: dict | None = None      # GeoJSON de la concesión / petitorio: cifras solo dentro (27/12/2026)
    zonas: list[dict] = []            # [{unidad, clase, geometria}]: minerales por unidad geológica


@app.post("/emit/minerales")
def emit_minerales_post(p: PeticionEmit):
    """Como GET /emit/minerales, recortado al polígono (concesión de cualquier estado, petitorio, UTM) y con el % de
    cada mineral dentro de cada unidad geológica de las zonas."""
    if len(p.zonas) > 600:
        raise HTTPException(422, "Demasiadas zonas (máximo 600)")
    zonas = [{"unidad": z.get("unidad"), "clase": z.get("clase"), "geometria": z.get("geometria")} for z in p.zonas]
    return _emit_minerales(p.sur, p.oeste, p.norte, p.este, p.titulo, poligono=p.poligono, zonas=zonas)


@app.get("/ranking/materia/{material}")
def ranking_materia(material: str):
    """Ranking de una materia prima distinta de la sílice (dolomita, feldespato_k, feldespato_na): carta 1:50 000,
    boletines, química cercana y catastro (datos/censo_materias.json; sin GEOCATMIN)."""
    import ranking
    r = ranking.materia(material)
    if r is None:
        raise HTTPException(404, f"Sin ranking para «{material}» (hay: {', '.join(ranking.materias_disponibles())})")
    return r


@app.get("/ranking/local")
def ranking_local(materia: str = "arena_silicea"):
    """RANKING POR ESTUDIOS LOCALES (31/12/2026): cuadrículas ordenadas por lo que dicen los documentos de INGEMMET y los
    estudios locales a <= 300 km de la planta sobre ESE lugar (datos/ranking_local.json de scripts/ranking_local.py);
    la carta y la ruta, al día, solo desempatan."""
    import ranking
    r = ranking.local(materia)
    if r is None:
        raise HTTPException(404, f"Sin ranking por estudios locales para «{materia}»")
    return r


@app.get("/ranking/local/celda/{codigo}")
def ranking_local_celda(codigo: str, materia: str = "arena_silicea"):
    """Lo que dicen los estudios locales de UNA cuadrícula (hoja de resultados) o 404."""
    import ranking
    f = ranking.local_celda(materia, codigo)
    if f is None:
        raise HTTPException(404, "Ningún estudio local describe esa cuadrícula para esa materia prima")
    return f


class PeticionLocalArea(BaseModel):
    material: str = Field("arena_silicea", max_length=80)
    celda: dict
    unidades: list[str] = Field(default_factory=list, max_length=300)


@app.post("/ranking/local/area")
def ranking_local_area(q: PeticionLocalArea):
    """Puntos numerados de los estudios locales de una cuadrícula o de una concesión (polígono): los MISMOS del informe
    PDF (informe.puntos_locales), con coordenadas, para la hoja de resultados y el mapa (31/12/2026)."""
    import informe
    c = dict(q.celda)
    try:
        for k in ("sur", "oeste", "norte", "este"):
            c[k] = float(c[k])
        if c.get("poligono"):
            c["poligono"] = [[float(x), float(y)] for x, y in c["poligono"]][:5000]
    except (KeyError, TypeError, ValueError):
        raise HTTPException(422, "El área necesita sur, oeste, norte y este (y, si es una concesión, su polígono en lon/lat).")
    if not (-19 <= c["sur"] < c["norte"] <= 0.5 and -82 <= c["oeste"] < c["este"] <= -68):
        raise HTTPException(422, "El área no está en el Perú.")
    if c.get("poligono") is not None and len(c["poligono"]) < 3:
        c.pop("poligono")
    p = {"celda": c, "material": q.material, "unidades": [{"nombre": u} for u in q.unidades if u]}
    try:
        return informe.puntos_locales(p)
    except (ValueError, KeyError) as e:
        raise HTTPException(422, f"No se pudieron ubicar los estudios locales: {e}")


class ZonaLectura(BaseModel):
    id: str
    unidad: str = ""
    litologia: str = ""
    descripcion: str = ""
    rocas: list[str] = []
    roca_dominante: str = ""


class PeticionLectura(BaseModel):
    material: str
    zonas: list[ZonaLectura] = Field(default_factory=list, max_length=400)


@app.post("/lectura")
def lectura_zonas(p: PeticionLectura):
    """Lectura de aptitud (lectura_materias) para zonas YA analizadas: completa los análisis guardados antes de que
    existiera (10/12/2026). Mismo resultado que «afloramientos[].lectura» de /buscar."""
    import lectura_materias
    if p.material not in lectura_materias.LECTURAS:
        raise HTTPException(404, "Sin lectura para esa materia prima")
    out = {}
    for z in p.zonas:
        rocas = z.rocas or ([z.roca_dominante] if z.roca_dominante else [])
        a = {"UNIDAD": z.unidad, "LITOLOGIA": z.litologia, "DESCRIP": z.descripcion,
             **{f"LITO{i + 1}": r for i, r in enumerate(rocas[:3])}}
        out[z.id] = lectura_materias.leer(p.material, a)
    return {"lecturas": out}


@app.get("/ranking/materia/{material}/celda/{codigo}")
def ranking_materia_celda(material: str, codigo: str):
    """Lo que sabe el ranking de la materia prima de UNA cuadrícula (prioridad, química cercana, boletines, catastro)."""
    import ranking
    f = ranking.materia_celda(material, codigo)
    if f is None:
        raise HTTPException(404, "La cuadrícula no está en el ranking de esa materia prima")
    return f


@app.get("/contacto/celda/{codigo}")
def contacto_celda(codigo: str, materia: str = "dolomita"):
    """CONTACTO ÍGNEO (31/12/2026): unidades carbonatadas de la cuadrícula 1:25 000 con las ígneas MÁS JÓVENES a <= 3 km
    (tipo, código, edad, distancia), las hectáreas a <= 1 km (aureola) y las ígneas más antiguas descartadas
    (datos/contacto_igneo.json de scripts/contacto_igneo.py; sin GEOCATMIN). Sin carbonato en la carta: lista vacía."""
    import contacto
    if not contacto.disponible():
        raise HTTPException(404, "Este servidor no tiene el análisis de contacto ígneo")
    c = contacto.celda(codigo) or {"codigo": codigo, "unidades": [], "categoria": "", "carbonato_ha": 0,
                                   "aureola_ha": {k: 0 for k in contacto.CLASES}, "alteracion_ha": 0}
    # copias (los datos leídos quedan en memoria para la próxima consulta); las ígneas en el orden de la categoría
    us = [{**u, "categoria": contacto._cat_unidad(u),
           "igneas": sorted(({**i, "texto": contacto.texto_ignea(i)} for i in u.get("igneas") or []), key=contacto.orden_ignea),
           "antiguas": [{**i, "texto": contacto.texto_ignea(i)} for i in u.get("antiguas") or []]}
          for u in c.get("unidades") or []]
    return {**c, "unidades": us, "aviso": contacto.AVISO.get(materia, ""), "metodo": contacto.metodo()}


@app.get("/contacto/celdas")
def contacto_celdas():
    """[código, categoría A/B/C, ha de aureola intrusiva, ha de carbonato] de cada cuadrícula (mapa con zoom lejano)."""
    import contacto
    return {"celdas": contacto.celdas_resumen(), "metodo": contacto.metodo()}


@app.get("/contacto/zonas")
def contacto_zonas(sur: float, oeste: float, norte: float, este: float):
    """Aureolas de contacto (carbonato a <= 1 km de una ígnea más joven) que tocan el recuadro, con su carbonato y sus
    ígneas (anillos en polilínea de Google). Para la capa «Aureolas de contacto» del mapa."""
    import contacto
    if not (-19 <= sur < norte <= 0.5 and -82 <= oeste < este <= -68):
        raise HTTPException(422, "El recuadro debe estar en el Perú")
    if (norte - sur) * (este - oeste) > 16:
        raise HTTPException(422, "Recuadro demasiado grande: acerca el mapa")
    return contacto.zonas(sur, oeste, norte, este)


class PeticionContactoArea(BaseModel):
    geometria: dict


@app.post("/contacto/area")
def contacto_area(p: PeticionContactoArea):
    """Aureolas de contacto DENTRO de un área (concesión, petitorio): hectáreas por unidad carbonatada y sus ígneas."""
    import contacto
    from shapely.errors import ShapelyError
    try:
        return contacto.en_area(p.geometria)
    except (ValueError, TypeError, KeyError, AttributeError, ShapelyError) as e:
        raise HTTPException(422, f"Geometría inválida ({e})") from e


@app.get("/supermaduras")
def supermaduras_todo():
    """Unidades supermaduras (fichas, citas de boletines, cuadrículas 1:25 000), química de canteras y ocurrencias."""
    import supermaduras
    d = supermaduras.datos()
    if not d:
        raise HTTPException(503, "Falta datos/supermaduras.json (correr scripts/supermaduras/exportar_app.py)")
    return d


@app.get("/supermaduras/foto/{archivo}")
def supermaduras_foto(archivo: str):
    """Foto recortada de un boletín de INGEMMET (JPEG)."""
    import supermaduras
    from fastapi.responses import FileResponse
    ruta = supermaduras.ruta_foto(archivo)
    if not ruta:
        raise HTTPException(404, "No existe esa foto")
    return FileResponse(ruta, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"})


# ---------------------------------------------------------------- BIBLIOTECA DE BOLETINES (29/11/2026)
@app.get("/biblioteca/estado")
def biblioteca_estado():
    """Boletines leídos e indexados (la carpeta se revisa sola: lo nuevo se lee al llegar)."""
    import biblioteca
    return biblioteca.estado()


@app.post("/biblioteca/revisar")
def biblioteca_revisar():
    """Revisar la carpeta «boletines» ahora (indexa en segundo plano lo nuevo o cambiado)."""
    import biblioteca
    if not biblioteca.CARPETA.is_dir():
        raise HTTPException(404, "La biblioteca funciona en la laptop, donde está la carpeta «boletines».")
    return biblioteca.revisar(forzar=True)


@app.get("/biblioteca/buscar")
def biblioteca_buscar(q: str, todas: bool = False, boletin: str | None = None, limite: int = 80):
    """Conjunto de palabras o frases separadas por comas → páginas de los boletines que las mencionan (con sinónimos
    geológicos), unidades nombradas y palabras relacionadas."""
    import biblioteca
    if not q.strip() or len(q) > 400:
        raise HTTPException(422, "Escribe una o más palabras (máx. 400 caracteres).")
    try:
        return biblioteca.buscar(q, todas=todas, limite=max(1, min(limite, 200)), boletin=boletin)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/fuentes")
def fuentes_info():
    """FUENTES DE INFORMACIÓN (28/12/2026): documentos de INGEMMET (índice SERV_BOLETINES: cartas, geología económica,
    peligros geológicos e informes técnicos, geología regional…) y los de la biblioteca, con el área del Perú que estudia
    cada uno y lo que alimenta en la app (citas del ranking, lugares, figuras, columnas, química)."""
    import fuentes
    try:
        return fuentes.documentos()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"No se pudo armar la lista de fuentes ({type(e).__name__}: {e}).") from e


@app.get("/fuentes/zonas")
def fuentes_zonas():
    """ZONAS ESTUDIADAS: área o punto que estudia cada documento local (cartas, Serie L, peligros geológicos, informes
    técnicos, estudios locales), con lo que dice de las materias primas y lo que alimenta en la app (capa del mapa)."""
    import fuentes
    try:
        return fuentes.zonas()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"No se pudo armar las zonas estudiadas ({type(e).__name__}: {e}).") from e


@app.get("/biblioteca/catalogo")
def biblioteca_catalogo(refrescar: bool = False):
    """Todos los boletines de GEOCATMIN: los descargados y los que faltan, priorizados."""
    import biblioteca
    try:
        return biblioteca.catalogo(refrescar=refrescar)
    except Exception as e:  # noqa: BLE001
        # 500 y no 502: el catálogo sale de datos/fuentes_catalogo.json (la app reintentaría un 502 en vano)
        raise HTTPException(500, f"No se pudo armar el catálogo ({type(e).__name__}).") from e


@app.get("/biblioteca/pdf/{archivo}")
def biblioteca_pdf(archivo: str):
    """El PDF del boletín (para abrirlo en la página exacta con #page=N)."""
    import biblioteca
    from fastapi.responses import FileResponse
    ruta = biblioteca.ruta_pdf(archivo)
    if not ruta:
        raise HTTPException(404, "No existe ese boletín en la carpeta")
    return FileResponse(ruta, media_type="application/pdf", headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(archivo)}"})


@app.get("/concesiones/buscar")
def concesiones_buscar(q: str = ""):
    """Derechos mineros (cualquier estado y sustancia) por código o nombre, en vivo del catastro de INGEMMET."""
    import concesion
    try:
        return {"resultados": concesion.buscar(q)}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"El catastro de INGEMMET no respondió: {type(e).__name__}") from e


@app.get("/concesiones/titulares")
def concesiones_titulares(q: str = ""):
    """Titulares de derechos mineros cuyo nombre contiene el texto, con cuántos derechos tiene cada uno (en vivo).
    28/12/2026, pedido del usuario: «pones TWYFORD y te aparecen las concesiones de dicha empresa»."""
    import concesion
    try:
        return concesion.titulares(q)
    except Exception as e:  # noqa: BLE001   (424, no 502: la app no reintenta un catastro caído)
        raise HTTPException(424, f"El catastro de INGEMMET no respondió: {type(e).__name__}") from e


@app.get("/concesiones/titular")
def concesiones_de_titular(nombre: str = ""):
    """Todos los derechos mineros de un titular (razón social completa), de cualquier estado, con su polígono."""
    import concesion
    try:
        return concesion.de_titular(nombre)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(424, f"El catastro de INGEMMET no respondió: {type(e).__name__}") from e


@app.get("/concesiones/cerca")
def concesiones_cerca(lat: float, lon: float, km: float = 2.0):
    """Derechos mineros donde cae un punto o a ≤ km de él (en vivo del catastro de INGEMMET), los más cercanos primero."""
    import concesion
    try:
        return concesion.cerca(lat, lon, km)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"El catastro de INGEMMET no respondió: {type(e).__name__}") from e


@app.get("/estructuras")
def estructuras_recuadro(sur: float, oeste: float, norte: float, este: float):
    """Rumbo y buzamiento de la carta 1:50 000 (puntos de observación de GEOCATMIN) dentro del recuadro."""
    import estructuras
    try:
        return estructuras.en_recuadro(sur, oeste, norte, este)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"La geología de INGEMMET no respondió: {type(e).__name__}") from e


class PeticionConcManual(BaseModel):
    nombre: str = ""
    codigo: str = ""
    zona: int = 18
    datum: str = "WGS84"
    vertices: list[list[float]] = Field(..., min_length=3, max_length=200)
    estado: str = ""
    origen: str = ""


@app.post("/concesiones/manual")
def concesion_manual(p: PeticionConcManual):
    """Concesión dibujada con sus vértices UTM (WGS84 o PSAD56) para las que ya no están en GEOCATMIN (18/12/2026)."""
    import concesion
    if any(len(v) != 2 for v in p.vertices):
        raise HTTPException(422, "Cada vértice debe tener Este y Norte.")
    try:
        c = concesion.manual(p.nombre, p.codigo, p.zona, p.datum, p.vertices)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if p.estado:
        c["estado"] = p.estado[:60]
    if p.origen:
        c["fuente"] = f"{p.origen[:60]} ({c['datum']} zona {c['zona']} S)"
    return c


@app.get("/sidemcat/buscar")
def sidemcat_buscar(q: str = Query(..., min_length=2, max_length=80)):
    """Busca derechos mineros en la consulta pública de SIDEMCAT (también extinguidos que ya no están en GEOCATMIN)."""
    import sidemcat
    try:
        return {"resultados": sidemcat.buscar(q)}
    except sidemcat.SinRespuesta as e:
        raise HTTPException(424, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(424, f"SIDEMCAT no respondió: {e}") from e


# 25/12/2026: los errores de SIDEMCAT salen con 424 (no responde) o 422 (respondió, pero el PDF no se pudo leer), NUNCA
# 502/503/504: la app reintenta sola esos códigos (servidor dormido) y volvía a pedirle el reporte a SIDEMCAT.
@app.get("/sidemcat/reporte/{codigo}")
def sidemcat_reporte(codigo: str, nuevo: bool = False):
    """Reporte PDF de SIDEMCAT de un derecho → nombre, código, zona, datum, vértices y situación. Se guarda 3 días por
    código (`cache`, `consultado`); `nuevo=1` lo vuelve a pedir."""
    import sidemcat
    try:
        return sidemcat.reporte(codigo, nuevo=nuevo)
    except sidemcat.PdfIlegible as e:
        raise HTTPException(422, str(e)) from e
    except sidemcat.SinRespuesta as e:
        raise HTTPException(424, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(424, f"SIDEMCAT no respondió: {e}") from e


class PeticionPdfSidemcat(BaseModel):
    pdf: str = Field(..., max_length=22_000_000)  # base64, ≤ ~16 MB


@app.post("/concesiones/leer_pdf")
def concesion_leer_pdf(p: PeticionPdfSidemcat):
    """Lee el reporte PDF de SIDEMCAT que el usuario descargó y devuelve nombre, código, zona, datum y vértices
    para llenar el formulario de concesión por coordenadas (20/12/2026). No consulta SIDEMCAT."""
    import base64
    import binascii

    import sidemcat
    try:
        datos = base64.b64decode(p.pdf.split(",", 1)[-1], validate=False)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(422, "No se pudo leer el archivo.") from e
    try:
        return sidemcat.leer(datos)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except ImportError as e:
        raise HTTPException(422, "Falta la librería PyMuPDF en el servidor para leer el PDF. En la laptop: cierra la ventana "
                                 "«Prospector - servidor» y vuelve a abrir «Abrir Prospector» (la instala sola).") from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"No se pudo abrir el PDF: {e}") from e


class PeticionGeoConc(BaseModel):
    concesion: dict
    material: str = "arena_silicea"


class PeticionVisor3D(BaseModel):
    geometria: dict


@app.post("/visor3d")
def visor_3d(p: PeticionVisor3D):
    """Relieve (DEM 30 m) + texturas (satélite, geología, estructuras, curvas) del recuadro de UNA concesión."""
    import visor3d
    try:
        return visor3d.datos(p.geometria)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"No se pudo armar el visor 3D: {type(e).__name__}") from e


class PeticionPerfil(BaseModel):
    linea: list[list[float]] = Field(..., min_length=2, max_length=2)   # [[lon, lat] de A, [lon, lat] de A']
    ev: float = 1                      # exageración vertical (1–10)
    profundidad: float | None = None   # m bajo la cota más baja (None = automática)
    corredor: float = 1500             # m a cada lado: medidas de rumbo y buzamiento que se proyectan
    letra: str = "A"
    concesion: dict | None = None      # {codigo, nombre, geometria}: tramo de la línea dentro de la concesión/petitorio
    punto_ruta: dict | None = None


class PeticionSugerir(BaseModel):
    geometria: dict


@app.post("/perfil")
def perfil_geologico(p: PeticionPerfil):
    """PERFIL GEOLÓGICO A–A' (28/12/2026): sección con buzamientos aparentes, fallas, pliegues, intrusivos y
    cobertura (ver perfil.py). Devuelve la imagen del corte y sus datos."""
    import perfil
    try:
        return perfil.calcular(p.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except perfil.SinRespuesta as e:
        raise HTTPException(424, str(e)) from e
    except Exception as e:  # noqa: BLE001  (424: la app no reintenta)
        raise HTTPException(424, f"No se pudo armar el perfil: {type(e).__name__}") from e


@app.post("/perfil/sugerir")
def perfil_sugerir(p: PeticionSugerir):
    """Línea A–A' sugerida para una concesión o petitorio: por su centro y perpendicular al rumbo medio de las capas."""
    import perfil
    try:
        return perfil.sugerir(p.geometria)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(424, f"No se pudo sugerir la línea: {type(e).__name__}") from e


@app.post("/concesiones/geologia")
def concesion_geologia_poligono(p: PeticionGeoConc):
    """Geología de una concesión dada por su polígono (la ingresada por coordenadas): mismo cálculo que el GET."""
    import concesion_geologia as cg
    c = p.concesion
    if not isinstance(c.get("geometria"), dict):
        raise HTTPException(422, "Falta el polígono de la concesión.")
    try:
        return cg.composicion(str(c.get("codigo") or "MANUAL"), p.material, c={**c, "fuente": c.get("fuente") or "coordenadas"})
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"No se pudo consultar la geología de INGEMMET: {type(e).__name__}") from e


@app.get("/concesiones/{codigo}/geologia")
def concesion_geologia(codigo: str, material: str = "arena_silicea"):
    """Geología de un derecho minero: cada unidad de la carta (1:50 000; 1:100 000 solo donde no hay 50K) con ha, km²
    y % del derecho, y su clase para la materia prima (18/12/2026)."""
    import concesion_geologia as cg
    try:
        return cg.composicion(codigo, material)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"No se pudo consultar la geología o el catastro de INGEMMET: {type(e).__name__}") from e


@app.get("/concesiones/{codigo}")
def concesion_detalle(codigo: str):
    """Polígono completo, ficha y cuadrículas 1:25 000 de un derecho minero (en vivo; copia guardada si GEOCATMIN cae)."""
    import concesion
    try:
        r = concesion.obtener(codigo)
    except RuntimeError as e:
        raise HTTPException(502, str(e)) from e
    if not r:
        raise HTTPException(404, f"No hay ningún derecho minero con el código {codigo} en el catastro de INGEMMET")
    return r


@app.get("/biblioteca/lugares")
def biblioteca_lugares(materia: str = "arena_silicea"):
    """Lugares que los boletines citan para una materia prima en todo el Perú (14/12/2026, pedido del usuario: «qué
    lugares y qué hay de interés de la materia prima»): nombre, cuadrícula, punto, lectura (apta/media/baja), qué
    interesa (roca, a favor, en contra, química citada), cita, boletín y página. Precalculado: funciona en Render."""
    import evidencia_bib as ev
    xs = ev.todos_lugares(materia)
    return {"materia": materia, "total": len(xs), "lugares": xs}


@app.get("/biblioteca/celda/{codigo}")
def biblioteca_celda(codigo: str, unidades: str = "", materia: str = "arena_silicea"):
    """Lo que la biblioteca de boletines aporta a UNA cuadrícula (29/11/2026): lugares citados con roca silícea o
    canteras silíceas (con coordenadas), figuras de columnas estratigráficas de los boletines que la cubren y, por
    unidad («unidades» separadas por «|»), la estratigrafía (espesor, contactos, edad) y la mejor cita para vidrio.
    Sale de archivos precalculados: funciona también en Render (sin la biblioteca)."""
    import evidencia_bib as ev
    import lectura_materias as L
    uds = [u for u in unidades.split("|") if u.strip()][:12]
    por_unidad = {}
    for u in uds:
        # COHERENCIA (27/12/2026): leída con los criterios de la materia prima activa, y de la estratigrafía solo las
        # oraciones de ESTA unidad (no las que la nombran como término de comparación o contacto de otra) y sin las de
        # vetas o minas, recortadas alrededor del dato
        e = ev.para_unidad_materia(codigo, u, materia)
        if e:
            est = {}
            for tipo, xs in (e.get("estratigrafia") or {}).items():
                ok = []
                for x in xs:
                    t = None if L.metalico(x.get("texto") or "") else ev.extracto_estrat(x.get("texto") or "", u, tipo)
                    if t:
                        ok.append({**x, "texto": t})
                if ok:
                    est[tipo] = ok
            por_unidad[u] = {"n_paginas": e["n_paginas"], "cita": e.get("cita"), "estratigrafia": est,
                             "boletines": e.get("boletines", [])}
    return {"codigo": codigo, "puntos": ev.puntos(codigo, materia), "columnas": ev.columnas(codigo, uds), "unidades": por_unidad}


@app.get("/biblioteca/columna/{imagen}")
def biblioteca_columna(imagen: str):
    """Figura recortada de una columna estratigráfica de un boletín (solo nombres del índice)."""
    import evidencia_bib as ev
    from fastapi.responses import FileResponse
    if imagen not in {c["imagen"] for c in ev._leer(ev.COLUMNAS, "columnas") or []}:
        raise HTTPException(404, "No existe esa figura")
    return FileResponse(ev.CARPETA_COLUMNAS / imagen, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"})


@app.get("/biblioteca/figuras/{codigo}")
def biblioteca_figuras(codigo: str, materia: str = "arena_silicea", unidades: str = ""):
    """Figuras y tablas de los documentos de la biblioteca para una cuadrícula y materia prima (24/12/2026)."""
    import evidencia_bib as ev
    figs = ev.figuras(codigo, materia, [u for u in unidades.split("|") if u], maximo=12)
    return {"figuras": [{k: f.get(k) for k in ("codigo", "anio", "pagina", "tipo", "titulo", "lugar", "km", "nivel", "comunes",
                                               "imagen", "ancho", "alto", "ocr", "archivo")} for f in figs]}


@app.get("/biblioteca/fotos_mapa")
def biblioteca_fotos_mapa(materia: str = ""):
    """FOTOS EN EL MAPA, como la cámara de Google Maps (24/12/2026, pedido del usuario): cada lugar donde un documento
    de la biblioteca tiene una foto, figura o tabla ubicada (por el nombre del lugar o coordenadas), con sus imágenes.
    `materia` vacía = todas."""
    import evidencia_bib as ev
    lugares: dict = {}
    figs = ev._leer(ev.FIGURAS, "figuras") or []
    for f in figs:
        if materia and materia not in f.get("materias", []):
            continue
        if not (ev.CARPETA_FIGURAS / f["imagen"]).exists():
            continue
        for lg in f.get("lugares") or []:
            k = (round(lg["lat"], 4), round(lg["lon"], 4))
            d = lugares.setdefault(k, {"lat": lg["lat"], "lon": lg["lon"], "nombre": lg["nombre"], "celda": lg.get("celda"),
                                       "fotos": []})
            if not any(x["imagen"] == f["imagen"] for x in d["fotos"]):
                d["fotos"].append({k2: f.get(k2) for k2 in ("imagen", "titulo", "tipo", "codigo", "anio", "pagina", "archivo",
                                                            "materias", "ocr", "ancho", "alto")})
    # FOTOS DE LOS ESTUDIOS LOCALES (02/01/2027): las que el ranking por estudios locales une a una mención con punto y
    # no tienen lugar propio van en ese punto (el lugar que nombra el documento o el punto de estudio del informe técnico)
    try:
        import informe
        import ranking
        info = {f["imagen"]: f for f in figs if f.get("imagen")}
        for mat, m in (ranking._local_json().get("materias") or {}).items():
            if materia and mat != materia:
                continue
            for c in m.get("celdas") or []:
                for pt in c.get("puntos") or []:
                    for img in pt.get("fotos") or []:
                        f = info.get(img)
                        if not f or not (ev.CARPETA_FIGURAS / img).exists():
                            continue
                        if f.get("lugares"):
                            # ya va en su lugar propio: se le suma la materia prima de la mención (y se pone ahí si el
                            # filtro por materia prima la había dejado fuera)
                            for lg in f["lugares"]:
                                d = lugares.setdefault((round(lg["lat"], 4), round(lg["lon"], 4)), {
                                    "lat": lg["lat"], "lon": lg["lon"], "nombre": lg["nombre"], "celda": lg.get("celda"),
                                    "fotos": []})
                                x = next((x for x in d["fotos"] if x["imagen"] == img), None)
                                if x is None:
                                    d["fotos"].append({**{k2: f.get(k2) for k2 in ("imagen", "titulo", "tipo", "codigo", "anio",
                                                                                  "pagina", "archivo", "ocr", "ancho", "alto")},
                                                       "materias": sorted(set(f.get("materias") or []) | {mat})})
                                elif mat not in (x.get("materias") or []):
                                    x["materias"] = sorted(set(x.get("materias") or []) | {mat})
                            continue
                        if pt.get("lat") is None:
                            continue
                        lug = str(pt.get("lugar") or "")
                        nombre = (lug if lug.upper().startswith("UTM") else informe._nombre_lugar(lug)) if lug else (
                            f"Punto de estudio del informe técnico {pt.get('doc')}"
                            if str(pt.get("metodo") or "").startswith("punto de estudio") else f"Lugar citado por {pt.get('doc')}")
                        k = (round(pt["lat"], 4), round(pt["lon"], 4))
                        d = lugares.setdefault(k, {"lat": pt["lat"], "lon": pt["lon"], "nombre": nombre, "celda": c.get("codigo"),
                                                   "fotos": []})
                        x = next((x for x in d["fotos"] if x["imagen"] == img), None)
                        if x is None:
                            d["fotos"].append({**{k2: f.get(k2) for k2 in ("imagen", "titulo", "tipo", "codigo", "anio", "pagina",
                                                                          "archivo", "ocr", "ancho", "alto")},
                                               "materias": sorted(set(f.get("materias") or []) | {mat}), "estudio_local": True})
                        elif mat not in x["materias"]:
                            x["materias"] = sorted(set(x["materias"]) | {mat})
    except (OSError, ValueError, KeyError, ImportError):
        pass
    orden = {"foto": 0, "figura": 1, "mapa": 2, "tabla": 3}
    for d in lugares.values():
        d["fotos"].sort(key=lambda x: (orden.get(x["tipo"], 9), -(x.get("anio") or 0)))
    return {"lugares": list(lugares.values())}


@app.get("/biblioteca/figura/{imagen}")
def biblioteca_figura(imagen: str):
    """Imagen recortada de una figura o tabla de un documento (solo nombres del índice)."""
    import evidencia_bib as ev
    from fastapi.responses import FileResponse
    if imagen not in {f["imagen"] for f in ev._leer(ev.FIGURAS, "figuras") or []} or not (ev.CARPETA_FIGURAS / imagen).exists():
        raise HTTPException(404, "No existe esa figura")
    return FileResponse(ev.CARPETA_FIGURAS / imagen, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"})


@app.get("/supermaduras/celda/{codigo}")
def supermaduras_celda(codigo: str):
    """Unidades supermaduras, canteras y ocurrencias dentro de una cuadrícula 1:25 000."""
    import supermaduras
    try:
        return supermaduras.en_celda(codigo)
    except ValueError as ex:
        raise HTTPException(400, str(ex))


class PeticionLamina(BaseModel):
    tipo: str = "geologia"            # geologia · arcillas · hierro · libres · prioridad · ruta
    titulo: str = ""
    subtitulo: str = ""
    autor: str = ""
    empresa: str = ""                 # membrete (p. ej. KEDA Perú Building Materials Company)
    proyecto: str = ""                # cajetín
    lamina: str = ""                  # N.º de lámina («01»)
    total: str = ""                   # total de láminas del juego
    escala: str = "50K"               # geología completa: carta 1:50 000 o 1:100 000
    fuente: str = ""
    celda: dict | None = None         # {codigo, sur, oeste, norte, este}
    capas: list[dict] = []            # [{png (data URL), crs "4326"|"3857", bbox [o,s,e,n], opacidad}]
    zonas: list[dict] = []            # [{clase, unidad, geometria, relleno}]
    leyenda: list[dict] = []          # [{color, texto, forma}]
    datos: list[list] = []            # [[clave, valor]]
    ruta: dict | None = None          # {origen, destino, bloques, km_total, km_linea_recta, camion}
    secciones: list[dict] = []        # páginas de texto (tipo «texto»)
    # informe PDF (portada · antecedentes · análisis): datos que ya tiene la app
    hoja100: str = ""
    materia: str = ""
    toma: str = ""
    contenido: list[str] = []
    zonas_s2: list[dict] = []
    imagen: dict = {}
    libres: dict = {}
    restricciones: list[dict] = []
    prioridad: dict = {}
    prioridad_ndvi: dict = {}         # Prioridad geología + NDVI (página «analisis»)
    pct_valida: float = 0
    ha_celda: float = 0
    ruta_km: float = 0
    ruta_pista: float = 0
    ruta_trocha: float = 0
    ruta_camion: str = ""             # veredicto de acceso para camión (rutas._resumen_camion)
    ruta_destino: str = ""            # coordenadas del punto de destino (grados y UTM)
    ruta_inicio: str = ""             # coordenadas del punto de inicio = la planta (grados y UTM)
    # punto de destino de la ruta {lat, lon, nombre} (27/12/2026, pedido del usuario): se dibuja en TODAS las láminas
    punto_ruta: dict | None = None
    costo: dict = {}                  # costo puesto en planta en soles (costos.ts): {total, destino, km_total, toneladas, total_cantidad, partidas[{concepto, soles_t, detalle}], parametros}
    unidades: list[dict] = []          # unidades elegidas para la Prioridad (página «unidades» del informe)
    concesiones: list[dict] = []       # concesiones elegidas por el usuario: [{codigo, nombre, estado, geometria}] → solo el borde
    # cuadrículas de 100 ha (1 km UTM, como el catastro) con sus ha y petitorios propuestos (lámina «petitorio»)
    cuadriculas100: list[dict] = []    # [{zona, e, n (km, esquina SO), libre, libreR, conc, ext, noApto}]
    petitorios: list[dict] = []        # [{n, zona, cuadriculas[…], vertices[{este, norte}], libre, conc…}]
    material: str = ""                 # id de la materia prima activa (lugares citados por los boletines); vacío = sílice
    vistas: list[dict] = []            # lámina «vista3d»: [{png (data URL), titulo}] dibujadas en la app (three.js)
    # INFORME DE INVESTIGACIÓN (25/12/2026): página del documento, capítulo, índice, ficha de coordenadas y datos del área
    pagina: int = 0                    # n.º de página en el informe (la portada es la 1)
    paginas: int = 0                   # total de páginas del informe
    capitulo: dict = {}                # {n, titulo, sub}: cornisa y título de las páginas de texto
    indice: list[dict] = []            # página «resumen»: [{nivel 0|1|2, texto, pagina}]
    objeto: dict = {}                  # página «coordenadas»: concesión o petitorio (vértices, geometría, ficha)
    geologia_resumen: list[dict] = []  # [{unidad, clase, ha, escala}] de la carta en el área
    extra: dict = {}                   # {filtros, carta, km_fabrica, fuente_s2, sin_satelite, unidades_elegidas}
    perfil: dict | None = None         # lámina «perfil»: {linea, ev, profundidad, corredor, letra, concesion} (perfil.py)
    # página «campo» (31/12/2026): observaciones de campo del usuario [{n, lat, lon, fecha, prec, materia, roca, unidad,
    # unidad_carta, estado, muestra, quimica{óxido: %}, refractarios, laboratorio, fotos[data URL]}]. Son datos del geólogo:
    # viven en su dispositivo y solo viajan en esta petición (no se guardan en el servidor).
    observaciones: list[dict] = []
    # RECORRIDO DE CAMPO (02/01/2027): lámina «recorrido» y hojas «recorrido_fotos». {nombre, nota, inicio, fin, pausa_seg,
    # tramos [[[lon, lat, t_ms, alt, prec]…]…], marcas [{n, tipo, lat, lon, t, alt, prec, rumbo, inclin, nota, img}]}.
    # Como las observaciones de campo: datos del geólogo que solo viajan en esta petición (no se guardan en el servidor).
    recorrido: dict | None = None


# Páginas de texto del informe (hojas A4 verticales, pueden ocupar varias hojas: ver laminas.pagina_texto)
TIPOS_TEXTO = {"texto", "portada", "antecedentes", "unidades", "estratigrafia", "figuras", "resumen", "introduccion",
               "metodos", "referencias", "coordenadas", "analisis", "social", "contacto", "campo", "recorrido_fotos"}


PROYECTO_SILICE = "Prospección de arena silícea para vidrio flotado"      # proyecto por defecto de la app (sílice)


def _coherente(q: dict) -> dict:
    """La app anterior al 27/12/2026 mandaba el proyecto por defecto de la sílice con CUALQUIER materia prima (portada y
    cajetín decían «arena silícea» en un informe de dolomita): se cambia por el de la materia prima del informe."""
    import informe
    mat = q.get("material") or "arena_silicea"
    if mat != "arena_silicea" and str(q.get("proyecto") or "").strip() == PROYECTO_SILICE:
        # las de la planta (vidrio flotado) por su nombre; las que crea el usuario, sin suponer para qué son
        nombre = informe.NOMBRE_MAT.get(mat) or str(q.get("materia") or mat).lower()
        q = {**q, "proyecto": f"Prospección de {nombre}" + (" para vidrio flotado" if mat in informe.NOMBRE_MAT else "")}
    return q


def _lamina_png(q: dict) -> bytes:
    """PNG de una página del informe según su tipo (lámina, descripción geológica, portada, texto…)."""
    import informe
    import laminas
    q = _coherente(q)
    armar = {"geologia_desc": laminas.descripcion_geologica, "texto": laminas.pagina_texto, "portada": informe.portada,
             "antecedentes": informe.antecedentes, "unidades": informe.unidades, "estratigrafia": informe.estratigrafia,
             "figuras": informe.figuras, "resumen": informe.resumen, "introduccion": informe.introduccion,
             "metodos": informe.metodos, "referencias": informe.referencias, "coordenadas": informe.coordenadas,
             "analisis": informe.analisis, "vista3d": laminas.vista3d_pagina,
             "social": informe.social, "contacto": informe.contacto, "campo": informe.campo}.get(q.get("tipo"), laminas.generar)
    if q.get("tipo") == "perfil":
        import perfil
        armar = perfil.lamina
    elif q.get("tipo") == "recorrido_fotos":
        import recorrido
        armar = recorrido.fotos_paginas
    return armar(q)


def _a_jpeg(im, calidad: int = 70) -> bytes:
    """Página → JPEG calidad 70, 4:2:0 (texto legible; ~40 % menos que a 92)."""
    from io import BytesIO
    buf = BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=calidad, subsampling=2, optimize=True)
    return buf.getvalue()


# TEXTO SELECCIONABLE (27/12/2026, pedido del usuario: «el PDF no lo puedo seleccionar el texto ni nada… quiero que
# se pueda copiar el texto»). Cada página sigue siendo un JPEG incrustado TAL CUAL (DCTDecode: la memoria no crece con
# el número de páginas, 24/11/2026) y ENCIMA va su texto, anotado al dibujarla (laminas._Lienzo): en las páginas de
# texto del informe lo escribe el PDF con la misma fuente DejaVu (nítido, ya no está en la imagen); en las láminas va
# invisible sobre el texto de la imagen. Las fuentes se incrustan una vez y solo con las letras usadas (subset).
_CANDADO_PDF = threading.Lock()                 # PyMuPDF no es seguro entre hilos (informe y /pdf a la vez)


def _escribir_texto(page, tramos: list, fuentes: dict, k: float) -> None:
    """Escribe en la página el texto anotado de una hoja (px a 150 ppp → pt): cada tramo en su línea base, con el
    ancho que tenía en la imagen (escala horizontal) y un espacio al final si la línea sigue a la derecha (al copiar
    no se juntan las palabras). Modo «v» visible; «i» invisible (Tr 3) sobre el texto de la imagen."""
    import fitz
    import laminas as _L
    alto = page.rect.height
    usadas: set[str] = set()
    out = ["q BT"]
    act_f = act_c = act_m = None
    n = len(tramos)
    for i, tr in enumerate(tramos):
        try:
            x, y, w, t, f, c, s, m = tr
        except (TypeError, ValueError):
            continue
        s = str(s).replace("\u00a0", " ").replace("\u202f", " ").rstrip("\r\n")
        if not s.strip() or not t:
            continue
        nombre = os.path.basename(str(f))
        ruta = os.path.join(_L.CARPETA_FUENTES, nombre)
        if not os.path.isfile(ruta):
            if m == "v":
                continue
            nombre, ruta = "DejaVuSans.ttf", os.path.join(_L.CARPETA_FUENTES, "DejaVuSans.ttf")
        if nombre not in fuentes:
            with open(ruta, "rb") as fh:
                buf = fh.read()
            fuentes[nombre] = {"alias": f"PR{len(fuentes)}", "buf": buf, "fuente": fitz.Font(fontbuffer=buf), "glifos": {},
                               "usados": {}}
        fu = fuentes[nombre]
        if fu["alias"] not in usadas:
            page.insert_font(fontname=fu["alias"], fontbuffer=fu["buf"])
            usadas.add(fu["alias"])
        sig = tramos[i + 1] if i + 1 < n else None
        seguido = bool(sig) and isinstance(sig, (list, tuple)) and len(sig) == 8 and abs(float(sig[1]) - float(y)) < 0.8 \
            and float(sig[0]) >= float(x) + float(w) - 3 and not s.endswith(" ")
        gl, nat = [], 0.0
        for ch in s + (" " if seguido else ""):
            g = fu["glifos"].get(ch)
            if g is None:
                cp = ord(ch)
                g = fu["glifos"][ch] = (fu["fuente"].has_glyph(cp), fu["fuente"].glyph_advance(cp))
                if g[0]:
                    fu["usados"].setdefault(g[0], ch)
            gl.append(g[0])
            nat += g[1]
        if seguido:
            nat -= fu["glifos"][" "][1]
        ancho_nat = nat * float(t)
        sx = max(0.5, min(2.0, float(w) / ancho_nat)) if ancho_nat > 0 and float(w) > 0 else 1.0
        if (fu["alias"], t) != act_f:
            out.append(f"/{fu['alias']} {float(t) * k:.3f} Tf")
            act_f = (fu["alias"], t)
        if m != act_m:
            out.append("3 Tr" if m != "v" else "0 Tr")
            act_m = m
        if c != act_c:
            try:
                r_, g_, b_ = (int(str(c)[j:j + 2], 16) / 255 for j in (0, 2, 4))
            except ValueError:
                r_ = g_ = b_ = 0.0
            out.append(f"{r_:.3f} {g_:.3f} {b_:.3f} rg")
            act_c = c
        out.append(f"{sx:.4f} 0 0 1 {float(x) * k:.2f} {alto - float(y) * k:.2f} Tm <{''.join(f'{g:04x}' for g in gl)}> Tj")
    out.append("ET Q")
    if len(out) > 2:
        fitz.TOOLS._insert_contents(page, "\n".join(out).encode("ascii"), True)


def _tablas_unicode(doc, fuentes: dict) -> None:
    """Tabla glifo → letra (/ToUnicode) de cada fuente, solo con las letras usadas y en UTF-16 como pide la norma.
    La que arma PyMuPDF escribe los caracteres de fuera del Unicode básico con 5 cifras («<10300>»): MuPDF la entiende,
    pero otros lectores no (pypdf se cae), y al copiar el texto saldría basura."""
    por_alias = {f["alias"]: f for f in fuentes.values()}
    hechas: set[int] = set()
    for page in doc:
        for xref, _ext, _tipo, _base, alias, *_ in page.get_fonts():
            fu = por_alias.get(alias)
            if fu is None or xref in hechas or not fu["usados"]:
                continue
            hechas.add(xref)
            pares = sorted(fu["usados"].items())
            bloques = []
            for i in range(0, len(pares), 100):
                parte = pares[i:i + 100]
                bloques.append(f"{len(parte)} beginbfchar\n"
                               + "\n".join(f"<{g:04x}> <{ch.encode('utf-16-be').hex()}>" for g, ch in parte)
                               + "\nendbfchar")
            cmap = ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
                    "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
                    "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
                    "1 begincodespacerange\n<0000> <ffff>\nendcodespacerange\n" + "\n".join(bloques)
                    + "\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n").encode("ascii")
            tipo, valor = doc.xref_get_key(xref, "ToUnicode")
            if tipo == "xref":
                doc.update_stream(int(valor.split()[0]), cmap)
            else:
                nuevo = doc.get_new_xref()
                doc.update_object(nuevo, "<<>>")
                doc.update_stream(nuevo, cmap)
                doc.xref_set_key(xref, "ToUnicode", f"{nuevo} 0 R")


def _pdf_de_jpegs(paginas: list, titulo: str, ppp: int = 150) -> bytes:
    """PDF con cada página = un JPEG incrustado tal cual y su texto encima (ver arriba). Cada elemento es el JPEG o
    (JPEG, tramos) con los tramos de laminas._Lienzo (None o [] = solo la imagen)."""
    import fitz
    from io import BytesIO
    from PIL import Image
    k = 72 / ppp
    with _CANDADO_PDF:
        doc = fitz.open()
        try:
            fuentes: dict = {}
            for item in paginas:
                jpg, tramos = item if isinstance(item, tuple) else (item, None)
                with Image.open(BytesIO(jpg)) as im:   # solo lee la cabecera
                    w, h = im.size
                page = doc.new_page(width=w * k, height=h * k)
                page.insert_image(page.rect, stream=jpg)
                if tramos:
                    _escribir_texto(page, tramos, fuentes, k)
            doc.set_metadata({"title": titulo[:200], "author": "Prospector RMI", "creator": "Prospector RMI",
                              "producer": "Prospector RMI"})
            if fuentes:
                doc.subset_fonts()                  # solo las letras usadas (~0,1 MB en vez de ~0,7 MB por fuente)
                _tablas_unicode(doc, fuentes)
            return doc.tobytes(garbage=3, deflate=True)
        finally:
            doc.close()


def _pdf_de_imagenes(imgs: list, titulo: str) -> bytes:
    """PDF a 150 ppp con las páginas en JPEG calidad 70; cada elemento, la imagen o (imagen, tramos de su texto)."""
    return _pdf_de_jpegs([(_a_jpeg(x[0]), x[1]) if isinstance(x, tuple) else _a_jpeg(x) for x in imgs], titulo)


# Láminas a la vez en el informe: 4 en la PC; 1 en Render (plan gratuito, 512 MB: con 4 se quedaba sin memoria).
# Render define la variable RENDER; INFORME_HILOS la fija a mano.
INFORME_HILOS = int(os.environ.get("INFORME_HILOS") or (1 if os.environ.get("RENDER") else 4))


@app.post("/lamina")
def lamina(p: PeticionLamina):
    """Lámina cartográfica profesional (PNG A3 apaisado, 150 ppp): ver laminas.py."""
    if not p.celda and not p.ruta and not p.recorrido:
        raise HTTPException(status_code=422, detail="Falta la cuadrícula, la ruta o el recorrido.")
    try:
        png = _lamina_png(p.model_dump())
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        if p.tipo in ("recorrido", "recorrido_fotos") and isinstance(e, ValueError):
            raise HTTPException(status_code=422, detail=str(e)) from e
        if p.tipo != "perfil":
            raise
        import perfil
        if isinstance(e, ValueError):
            raise HTTPException(status_code=422, detail=str(e)) from e
        if isinstance(e, perfil.SinRespuesta):
            raise HTTPException(status_code=424, detail=str(e)) from e
        raise HTTPException(status_code=424, detail=f"No se pudo armar el perfil: {type(e).__name__}") from e
    return Response(content=png, media_type="image/png")


# ---------------------------------------------------------------- INFORME PDF en el servidor (24/11/2026)
# Las páginas se generan en un hilo de fondo (INFORME_HILOS a la vez); la app consulta el avance y baja el PDF.
_INFORMES: dict[str, dict] = {}


class PeticionInforme(BaseModel):
    titulo: str = "Informe"
    nombre: str = "informe.pdf"
    formato: str = "pdf"               # pdf · docx (27/12/2026, pedido del usuario: «darme la opción si quiero PDF o Word»)
    paginas: list[PeticionLamina] = Field(..., min_length=1, max_length=40)


TIPO_ARCHIVO = {"pdf": "application/pdf",
                "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


@app.post("/informe")
def informe_iniciar(p: PeticionInforme):
    import threading
    import uuid
    from concurrent.futures import ThreadPoolExecutor
    from io import BytesIO
    from PIL import Image
    if p.formato not in TIPO_ARCHIVO:
        raise HTTPException(status_code=422, detail="Formato del informe: pdf o docx.")
    for k in [k for k, v in _INFORMES.items() if v["estado"] != "trabajando"][:-5]:   # se guardan los 5 últimos
        _INFORMES.pop(k, None)
    iid = uuid.uuid4().hex[:12]
    job = {"estado": "trabajando", "total": len(p.paginas), "hechas": 0, "errores": [], "pdf": None,
           "titulo": p.titulo, "nombre": p.nombre, "formato": p.formato, "tipo": TIPO_ARCHIVO[p.formato]}
    _INFORMES[iid] = job
    paginas = [_coherente(x.model_dump()) for x in p.paginas]          # también el encabezado del Word

    def generar(q) -> bytes | None:
        """PNG de una petición (con UN reintento) o, si falla, la página «no disponible» con su número."""
        # 11/12/2026: si una página falla (GEOCATMIN o Esri lentos justo al despertar el servidor) se reintenta UNA vez
        import laminas as _L
        for intento in (1, 2):
            if job.get("cancelado"):
                return None
            cap = _L.captura_activa()
            if cap is not None:              # informe en Word: lo capturado en un intento fallido no se repite
                del cap[:]
            try:
                return _lamina_png(q)
            except Exception as e:  # noqa: BLE001
                if intento == 2 or job.get("cancelado"):
                    job["errores"].append(f"{q.get('titulo') or q.get('tipo')}: {e}")
                    if job.get("cancelado"):
                        return None
                    # 25/12/2026: en su lugar va una página «no disponible» con el mismo número (el índice y
                    # «Página N de T» siguen valiendo); antes se saltaba y la numeración quedaba corrida
                    try:
                        import informe as _inf
                        if cap is not None:
                            del cap[:]
                        return _inf.no_disponible(q, e)
                    except Exception:  # noqa: BLE001
                        return None
                time.sleep(3)
        return None

    def texto(i_q):
        """Fase 1: páginas de texto sin número (se estampa después); devuelve (índice, PNG de sus hojas)."""
        i, q = i_q
        try:
            return i, generar({**q, "_sin_numero": True, "_vector": True})
        finally:
            job["hechas"] += 1

    def mapa(i_q):
        """Fase 2: láminas (ya con su número de página definitivo) → (JPEG, texto de la hoja)."""
        import laminas as _L
        i, q = i_q
        try:
            png = generar({**q, "_vector": True})
            if png is None:
                return i, None
            # se guarda comprimida (~1 MB), no en RGB (~13 MB), con su texto para el PDF
            return i, [(_a_jpeg(h), t) for h, t in _L.hojas_y_texto(png)]
        finally:
            job["hechas"] += 1

    def trabajar():
        # 26/12/2026: las páginas de TEXTO son hojas A4 verticales que pueden ocupar varias hojas. Por eso:
        #  1) se generan primero (sin número) para saber cuántas hojas ocupa cada una;
        #  2) se numera todo el documento, se corrige el índice (que la app armó con una hoja por página) y se
        #     generan las láminas con su número definitivo;
        #  3) se vuelve a generar el resumen con el índice corregido y se estampa «Página N de T» en el texto.
        import laminas as _L
        try:
            es_texto = [str(q.get("tipo")) in TIPOS_TEXTO for q in paginas]
            hojas_txt: dict[int, bytes | None] = {}
            with ThreadPoolExecutor(INFORME_HILOS) as ex:
                for i, png in ex.map(texto, [(i, q) for i, q in enumerate(paginas) if es_texto[i]]):
                    hojas_txt[i] = png
            if job.get("cancelado"):
                job["estado"] = "cancelado"
                return

            def n_hojas(i):
                if not es_texto[i]:
                    return 1
                png = hojas_txt.get(i)
                if png is None:
                    return 0
                with Image.open(BytesIO(png)) as im:
                    try:
                        return max(1, int(im.info.get("paginas") or 1))
                    except (TypeError, ValueError):
                        return 1

            cuantas = [n_hojas(i) for i in range(len(paginas))]
            inicio, k = [], 1
            for n in cuantas:
                inicio.append(k)
                k += n
            total = k - 1
            viejo_nuevo = {int(q.get("pagina") or 0): inicio[i] for i, q in enumerate(paginas) if q.get("pagina")}

            def renumerar(q, i):
                q = {**q, "pagina": inicio[i], "paginas": total}
                if q.get("indice"):
                    q["indice"] = [{**e, "pagina": viejo_nuevo.get(int(e.get("pagina") or 0), e.get("pagina"))}
                                   for e in q["indice"]]
                return q

            mapas = [(i, renumerar(q, i)) for i, q in enumerate(paginas) if not es_texto[i]]
            jpgs: dict[int, list[bytes] | None] = {}
            with ThreadPoolExecutor(INFORME_HILOS) as ex:
                for i, js in ex.map(mapa, mapas):
                    jpgs[i] = js
            if job.get("cancelado"):
                job["estado"] = "cancelado"
                return
            for i, q in enumerate(paginas):
                if not es_texto[i] or hojas_txt.get(i) is None:
                    continue
                png = hojas_txt.pop(i)
                if q.get("tipo") == "resumen" and q.get("indice"):
                    nuevo = generar({**renumerar(q, i), "_sin_numero": True, "_vector": True})
                    if nuevo is not None and len(_L.hojas_de(nuevo)) == cuantas[i]:
                        png = nuevo
                hojas = []
                for k_, (h, t) in enumerate(_L.hojas_y_texto(png)):
                    t = t if t is not None else []
                    if q.get("tipo") != "portada":
                        h = _L.estampar_numero(h, f"Página {inicio[i] + k_} de {total}", t, True)
                    hojas.append((_a_jpeg(h), t))
                jpgs[i] = hojas
            todo = [j_ for i in range(len(paginas)) for j_ in (jpgs.get(i) or [])]
            if not todo or len(job["errores"]) >= len(paginas):
                raise RuntimeError("no se pudo generar ninguna página")
            job["pdf"] = _pdf_de_jpegs(todo, p.titulo)
            job["hojas"] = len(todo)
            job["estado"] = "listo"
        except Exception as e:  # noqa: BLE001
            job["estado"] = "error"
            job["errores"].append(str(e))

    def trabajar_word():
        """Informe en WORD (.docx): mismas páginas y mismo orden; las de texto se guardan como ESTRUCTURA
        (laminas.captura) y informe_word las escribe como texto editable; las láminas van como imagen (sin «pág. N»:
        en Word la numeración la pone Word)."""
        import informe_word
        import laminas as _L

        def estructura(i_q):
            i, q = i_q
            try:
                with _L.captura() as cap:
                    png = generar(q)
                if cap:
                    return i, list(cap)
                if png:
                    return i, [{"tipo": "lamina", "jpg": _a_jpeg(h, 75)} for h in _L.hojas_de(png)]
                return i, None
            finally:
                job["hechas"] += 1

        try:
            pedidos = [(i, q if str(q.get("tipo")) in TIPOS_TEXTO else {**q, "pagina": None, "paginas": None})
                       for i, q in enumerate(paginas)]
            partes: dict[int, list | None] = {}
            with ThreadPoolExecutor(INFORME_HILOS) as ex:
                for i, it in ex.map(estructura, pedidos):
                    partes[i] = it
            if job.get("cancelado"):
                job["estado"] = "cancelado"
                return
            items = [(paginas[i], x) for i in range(len(paginas)) for x in (partes.get(i) or [])]
            if not items or len(job["errores"]) >= len(paginas):
                raise RuntimeError("no se pudo generar ninguna página")
            job["pdf"] = informe_word.armar(items, p.titulo)
            job["estado"] = "listo"
        except Exception as e:  # noqa: BLE001
            job["estado"] = "error"
            job["errores"].append(str(e))

    threading.Thread(target=trabajar_word if p.formato == "docx" else trabajar, daemon=True).start()
    return {"id": iid, "total": job["total"]}


@app.get("/informe/{iid}")
def informe_estado(iid: str):
    j = _INFORMES.get(iid)
    if not j:
        raise HTTPException(404, "Informe no encontrado (¿se reinició el servidor?).")
    return {"estado": j["estado"], "total": j["total"], "hechas": j["hechas"], "errores": j["errores"],
            "mb": round(len(j["pdf"]) / 1e6, 1) if j["pdf"] else None, "hojas": j.get("hojas"),
            "formato": j.get("formato", "pdf")}


@app.delete("/informe/{iid}")
def informe_cancelar(iid: str):
    """Cancela un informe en curso: las páginas que faltan ya no se generan."""
    j = _INFORMES.get(iid)
    if j and j["estado"] == "trabajando":
        j["cancelado"] = True
    return {"ok": True}


@app.get("/informe/{iid}/pdf")
@app.get("/informe/{iid}/archivo")
def informe_pdf(iid: str):
    """El informe terminado: PDF o Word (.docx) según lo pedido (`formato`)."""
    j = _INFORMES.get(iid)
    if not j or not j["pdf"]:
        raise HTTPException(404, "El informe todavía no está listo.")
    return Response(content=j["pdf"], media_type=j.get("tipo") or "application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{j["nombre"]}"'})


# ---------------------------------------------------------------- EXPORTACIÓN SIG (KMZ / shapefile)
class PeticionExportar(BaseModel):
    formato: str = "kmz"              # kmz · shp
    celda: dict
    zonas: list[dict] = Field(default_factory=list, max_length=300)
    prioridad: dict | None = None     # {png (data URL de la Prioridad libre), bbox [o, s, e, n]}


@app.post("/exportar")
def exportar(p: PeticionExportar):
    import exportar_sig
    try:
        datos, tipo, nombre = exportar_sig.exportar(p.model_dump())
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return Response(content=datos, media_type=tipo, headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


class PeticionPdf(BaseModel):
    paginas: list[str]                # láminas PNG (data URL), una por página
    titulo: str = "Láminas"


@app.post("/pdf")
def laminas_pdf(p: PeticionPdf):
    """Une las láminas (PNG de /lamina) en UN PDF: láminas A3 apaisadas y hojas de texto A4 verticales, a 150 ppp."""
    import base64
    from io import BytesIO
    from PIL import Image
    if not 1 <= len(p.paginas) <= 20:
        raise HTTPException(status_code=422, detail="Entre 1 y 20 láminas por PDF.")
    import laminas as _L
    imgs = []
    for d in p.paginas:
        try:
            # texto en varias hojas A4 → una por página, cada una con su texto (seleccionable en el PDF)
            imgs += _L.hojas_y_texto(base64.b64decode(d.split(",", 1)[-1]))
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=422, detail="Una de las láminas no es una imagen válida.") from e
    return Response(content=_pdf_de_imagenes(imgs, p.titulo), media_type="application/pdf")


@app.get("/mapa_geologico")
def mapa_geologico_png(sur: float, oeste: float, norte: float, este: float, escala: str = "50K", titulo: str = ""):
    """Lámina PNG del mapa geológico 1:50 000 o 1:100 000 de una cuadrícula (con leyenda)."""
    if escala not in mapa_geologico.CONFIG:
        raise HTTPException(status_code=422, detail="Escala: 50K o 100K.")
    if not (-19 < sur < norte < 1 and -82 < oeste < este < -68) or norte - sur > 0.6 or este - oeste > 0.6:
        raise HTTPException(status_code=422, detail="Área fuera del Perú o demasiado grande (máx. una hoja 1:50 000).")
    try:
        png = mapa_geologico.generar(sur, oeste, norte, este, escala, titulo[:40])
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"No se pudo armar el mapa: GEOCATMIN no respondió ({type(e).__name__}).") from e
    return Response(content=png, media_type="image/png")


class Poligono(BaseModel):
    poligono: list[list[float]] = Field(..., min_length=3, max_length=500)


@app.post("/restricciones")
def restricciones_area(p: Poligono):
    """Áreas protegidas y restringidas para concesiones dentro del polígono (para «solo satélite»)."""
    try:
        pol = geocatmin_rmi.validar_poligono(p.poligono)
        return restricciones.publicas(restricciones.consultar(pol))
    except geocatmin_rmi.ErrorBusqueda as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"GEOCATMIN no respondió ({type(e).__name__}).") from e


class PeticionSocial(BaseModel):
    poligono: list[list[float]] = Field(..., min_length=3, max_length=500)
    # zonas de la cuadrícula ({id, unidad, clase, geometria GeoJSON}) para decir qué comunidad cae en cada una
    zonas: list[dict] = Field(default_factory=list, max_length=300)


@app.post("/social")
def social_area(p: PeticionSocial):
    """Comunidades campesinas y nativas, pueblos indígenas, reservas PIACI y conflictos sociales registrados en el
    área (social.py; 26/12/2026). Siempre en vivo (o por el servidor de respaldo de INGEMMET)."""
    import social
    try:
        pol = geocatmin_rmi.validar_poligono(p.poligono)
        return social.publico(social.consultar(pol, p.zonas))
    except geocatmin_rmi.ErrorBusqueda as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"GEOCATMIN no respondió ({type(e).__name__}).") from e


class PeticionLibres(BaseModel):
    poligono: list[list[float]] = Field(..., min_length=3, max_length=500)
    # zonas favorables ya calculadas ({id, geometria GeoJSON}) para recalcular su % libre
    zonas: list[dict] = Field(default_factory=list, max_length=300)


@app.post("/libres")
def libres_area(p: PeticionLibres):
    """Áreas libres (sin derecho minero y fuera de áreas protegidas/restringidas) dentro de
    una cuadrícula, más las restricciones y el % libre de cada zona. Siempre en vivo: sirve
    para «solo satélite» y para actualizar análisis guardados hace más de una semana."""
    from shapely.geometry import shape
    try:
        pol = geocatmin_rmi.validar_poligono(p.poligono)
        areas = restricciones.consultar(pol)
        cons = libres.concesiones(pol)
        r = libres.calcular(pol, cons, areas)
        por_zona = {}
        for z in p.zonas:
            try:
                geom = shape(z["geometria"])
                por_zona[str(z["id"])] = {"libre_pct": libres.libre_en_zona(r, geom),
                                          "util_pct": libres.util_en_zona(r, geom),
                                          "negociable_pct": libres.negociable_en_zona(r, geom),
                                          "concesiones": concesiones_info.en_zona(cons, geom),
                                          "restriccion": restricciones.en_zona(areas, geom)}
            except Exception:  # noqa: BLE001
                continue
        # geología favorable debajo de cada derecho (las zonas traen clase/unidad desde la app)
        zonas_geo = [z for z in p.zonas if z.get("clase") in ("A", "B", "C") and z.get("geometria")]
        if zonas_geo:
            try:
                concesiones_info.geologia_debajo(cons, [{"unidad": "", **z} for z in zonas_geo])
                r["concesiones"] = [{k: v for k, v in x.items() if not k.startswith("_")} for x in cons]
            except Exception:  # noqa: BLE001
                pass
        return {"restricciones": restricciones.publicas(areas), "libres": libres.publico(r), "zonas": por_zona}
    except geocatmin_rmi.ErrorBusqueda as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"GEOCATMIN no respondió ({type(e).__name__}).") from e


@app.get("/libres/imagen")
def libres_imagen(oeste: float, sur: float, este: float, norte: float, ancho: int = 1024, alto: int = 768, modo: str = "mapa"):
    """PNG transparente de la vista del mapa con las áreas libres en verde (todo el Perú)."""
    if not (-25 < sur < norte < 5 and -90 < oeste < este < -60):
        raise HTTPException(status_code=422, detail="Vista fuera del Perú.")
    try:
        png = libres.imagen(oeste, sur, este, norte, ancho, alto, modo)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"GEOCATMIN no respondió ({type(e).__name__}).") from e
    # una hora en caché del navegador: INGEMMET actualiza el catastro a diario
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/geologia/complemento100")
def geologia_complemento100(oeste: float, sur: float, este: float, norte: float, ancho: int = 1024, alto: int = 768,
                            material: str | None = None):
    """PNG: rocas de interés de la 1:100 000 SOLO donde la 1:50 000 no tiene geología (capa «Rocas de interés»)."""
    if not (-25 < sur < norte < 5 and -90 < oeste < este < -60):
        raise HTTPException(status_code=422, detail="Vista fuera del Perú.")
    try:
        png = geologia_mapa.complemento_100k(oeste, sur, este, norte, ancho, alto, material)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"GEOCATMIN no respondió ({e}).") from e
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "public, max-age=21600"})


class CeldaBarrido(BaseModel):
    codigo: str
    sur: float
    oeste: float
    norte: float
    este: float


class PeticionBarrido(BaseModel):
    celdas: list[CeldaBarrido] = Field(..., min_length=1, max_length=barrido.MAX_CELDAS)
    material: str = "arena_silicea"


@app.post("/barrido")
def barrido_iniciar(p: PeticionBarrido):
    """Barrido de una región (varias cuadrículas, sin Sentinel-2): trabajo en segundo plano."""
    try:
        return {"id": barrido.iniciar([c.model_dump() for c in p.celdas], p.material), "total": len(p.celdas)}
    except geocatmin_rmi.ErrorBusqueda as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@app.get("/barrido/{tid}")
def barrido_estado(tid: str, desde: int = 0):
    try:
        return barrido.estado(tid, desde)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="Ese barrido ya no existe (¿se reinició el servidor?).") from e


@app.delete("/barrido/{tid}")
def barrido_cancelar(tid: str):
    barrido.cancelar(tid)
    return {"ok": True}


@app.get("/curvas")
def curvas(sur: float, oeste: float, norte: float, este: float, intervalo: float = 0):
    """Curvas de nivel (Copernicus DEM 30 m) del recuadro, como PNG en data URL + sus límites."""
    if not (-19 < sur < norte < 1 and -82 < oeste < este < -68) or norte - sur > 0.6 or este - oeste > 0.6:
        raise HTTPException(status_code=422, detail="Área fuera del Perú o demasiado grande (máx. una hoja 1:50 000).")
    try:
        png, lim = relieve.curvas_png(sur, oeste, norte, este, intervalo)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"No se pudo leer el relieve ({type(e).__name__}).") from e
    import base64
    return {"png": "data:image/png;base64," + base64.b64encode(png).decode(), **lim}


class PeticionTonelaje(BaseModel):
    geometria: dict
    tipo: str | None = None              # «arena» | «roca» (geocatmin_rmi.tipo_material)
    densidad: float | None = Field(None, gt=0.5, lt=4)
    potencia_max: float | None = Field(None, gt=0, lt=500)
    potencia_manto: float | None = Field(None, gt=0, lt=500)
    libre: dict | None = None            # GeoJSON del área libre de la cuadrícula
    zona: dict | None = None             # unidad/litologia/descripcion/roca_dominante → tipo, si no viene


@app.post("/tonelaje")
def tonelaje(p: PeticionTonelaje):
    """Volumen y tonelaje estimados de una zona con el relieve (3 métodos, uno recomendado)."""
    tipo = p.tipo or (geocatmin_rmi.tipo_material(p.zona) if p.zona else None)
    try:
        r = relieve.tonelaje(p.geometria, tipo, p.densidad, p.potencia_max, p.libre, p.potencia_manto)
        return {**r, "tipo": tipo}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"No se pudo calcular el tonelaje ({type(e).__name__}).") from e


class PeticionCubicacion(BaseModel):
    concesion: dict                                          # {codigo, nombre, geometria}: polígono de la concesión o petitorio
    zonas: list[dict] = Field(..., min_length=1, max_length=120)   # zonas de las unidades elegidas (geometria, unidad, escala…)
    espaciado: float = Field(0, ge=0, le=500)                # m entre secciones (0 = automático: 25, 50 o 100)
    nivel0: dict[str, float] = Field(default_factory=dict)   # {clave de la parte: cota (m)} puesto a mano
    espesor: dict[str, float] = Field(default_factory=dict)  # {unidad: espesor verdadero (m)} opcional


@app.post("/cubicacion")
def cubicacion_secciones(p: PeticionCubicacion):
    """TONELAJE POR SECCIONES (31/12/2026): m³ de las unidades elegidas dentro de UNA concesión, sobre el nivel 0
    (cota de la vía más cercana), por secciones perpendiculares al rumbo y las fórmulas de áreas medias / tronco de
    pirámide. Las toneladas las calcula la app con el peso específico que pone el usuario (ver cubicacion.py)."""
    import cubicacion
    import perfil
    try:
        return cubicacion.calcular(p.concesion, p.zonas, p.espaciado, p.nivel0, p.espesor)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except perfil.SinRespuesta as e:
        raise HTTPException(424, str(e)) from e
    except Exception as e:  # noqa: BLE001  (424: la app no reintenta)
        raise HTTPException(424, f"No se pudo calcular el tonelaje por secciones: {type(e).__name__}") from e


@app.get("/ruta")
def ruta(lat1: float, lon1: float, lat2: float, lon2: float):
    """Distancia y tiempo POR CARRETERA de la fábrica (lat1, lon1) a un punto (lat2, lon2)."""
    for lat, lon in ((lat1, lon1), (lat2, lon2)):
        if not (-19 < lat < 1 and -82 < lon < -68):
            raise HTTPException(status_code=422, detail="Punto fuera del Perú.")
    try:
        return rutas.ruta(lat1, lon1, lat2, lon2)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"El servicio de rutas no respondió ({type(e).__name__}).") from e


@app.get("/via_cercana")
def via_cercana(lat: float, lon: float, km: float = 5.0):
    """Distancia en línea recta del punto a la vía más cercana: red vial del MTC (GEOCATMIN) y OpenStreetMap."""
    import vias
    try:
        return vias.cercana(lat, lon, km)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/distancia")
def distancia_carretera(lat1: float, lon1: float, lat2: float, lon2: float):
    """Km por carretera y minutos aproximados en auto entre dos puntos del Perú (panel del punto)."""
    for lat, lon in ((lat1, lon1), (lat2, lon2)):
        if not (-19 < lat < 1 and -82 < lon < -68):
            raise HTTPException(status_code=422, detail="Punto fuera del Perú.")
    try:
        return rutas.distancia(lat1, lon1, lat2, lon2)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"El servicio de rutas no respondió ({type(e).__name__}).") from e


@app.get("/lugares")
def lugares_buscar(q: str, lat: float | None = None, lon: float | None = None):
    """Ciudades, pueblos, caseríos, capitales, lagunas, nevados (y en la laptop cerros, quebradas…) por nombre."""
    import lugares
    return {"resultados": lugares.buscar(q, lat, lon)}


@app.get("/carta_nacional")
def carta_nacional(sur: float, oeste: float, norte: float, este: float, nombre: str = "carta_nacional"):
    """CARTA NACIONAL del IGN (GEOCATMIN SERV_CARTA_IGN) recortada a la cuadrícula, para SIG: ZIP con la imagen JPG,
    su archivo de mundo (.jgw) y la proyección (.prj) en UTM WGS84 — se abre georreferenciada en QGIS/ArcGIS."""
    import zipfile
    from io import BytesIO
    from pyproj import CRS, Transformer
    import laminas
    if not (-19 < sur < norte < 1 and -82 < oeste < este < -68) or (norte - sur) > 1 or (este - oeste) > 1:
        raise HTTPException(status_code=422, detail="Recuadro fuera del Perú o demasiado grande.")
    zona = int((((oeste + este) / 2) + 180) // 6) + 1
    epsg = 32700 + zona
    tr = Transformer.from_crs(4326, epsg, always_xy=True)
    xs, ys = tr.transform([oeste, este, este, oeste], [sur, sur, norte, norte])
    x0, x1, y0, y1 = min(xs) - 300, max(xs) + 300, min(ys) - 300, max(ys) + 300
    px = 5.0                                           # 5 m por píxel (la carta escaneada no da más detalle)
    w, h = min(4000, int((x1 - x0) / px)), min(4000, int((y1 - y0) / px))
    img = laminas.carta_ign((x0, y0, x1, y1), epsg, (w, h))
    if img is None:
        raise HTTPException(status_code=502, detail="GEOCATMIN no entregó la Carta Nacional.")
    jpg = BytesIO()
    img.convert("RGB").save(jpg, "JPEG", quality=88)
    rx, ry = (x1 - x0) / w, (y1 - y0) / h
    jgw = f"{rx:.6f}\n0\n0\n{-ry:.6f}\n{x0 + rx / 2:.3f}\n{y1 - ry / 2:.3f}\n"
    base = re.sub(r"[^\w\-]+", "_", nombre)[:60] or "carta_nacional"
    hojas = laminas.hojas_carta_ign(oeste, sur, este, norte)
    leeme = (f"Carta Nacional 1:100 000 del IGN (hojas {', '.join(hojas) or '—'}), servida por INGEMMET-GEOCATMIN "
             f"(SERV_CARTA_IGN), recortada a {base}.\nProyección: WGS 84 / UTM zona {zona} S (EPSG:{epsg}); {rx:.1f} m por píxel.\n"
             "Abrir el .jpg en QGIS o ArcGIS: se ubica solo con el .jgw y el .prj.\n")
    z = BytesIO()
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{base}.jpg", jpg.getvalue())
        zf.writestr(f"{base}.jgw", jgw)
        zf.writestr(f"{base}.prj", CRS.from_epsg(epsg).to_wkt("WKT1_ESRI"))
        zf.writestr("LEEME.txt", leeme)
    return Response(content=z.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{base}.zip"'})


@app.get("/hojas100")
def hojas100():
    """Hojas 1:100 000 (código y nombre) para el buscador de cuadrángulos."""
    try:
        return geocatmin_rmi.hojas_100k()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"GEOCATMIN no respondió ({type(e).__name__}).") from e




@app.post("/buscar")
def buscar(b: Busqueda):
    try:
        return geocatmin_rmi.buscar(b.material, b.poligono)
    except geocatmin_rmi.ErrorBusqueda as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail=f"GEOCATMIN no respondió a tiempo. Intenta de nuevo en un momento. ({type(e).__name__})",
        ) from e


@app.post("/sentinel")
def sentinel(a: AnalisisSentinel):
    try:
        pol = geocatmin_rmi.validar_poligono(a.poligono)
    except geocatmin_rmi.ErrorBusqueda as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    if geocatmin_rmi.area_ha(pol) / 100 > float(os.environ.get("SENTINEL_MAX_KM2", "600")):
        raise HTTPException(
            status_code=422,
            detail="Para Sentinel-2 dibuja un área de hasta 600 km² (cuida tus créditos de Copernicus).")
    anillo = [list(p) for p in pol.exterior.coords]
    try:
        return sentinel_silice.analizar(anillo, a.afloramientos, a.afloramientos_100k)
    except Exception as e:  # noqa: BLE001
        if "InvalidClient" in type(e).__name__ or "invalid_client" in str(e):
            raise HTTPException(
                status_code=502,
                detail="Copernicus rechazó las credenciales (CDSE_CLIENT_ID / CDSE_CLIENT_SECRET). "
                       "Revisa que estén bien copiadas o crea un cliente OAuth nuevo.") from e
        raise HTTPException(
            status_code=502,
            detail=f"Copernicus no respondió ({type(e).__name__}). Intenta de nuevo.") from e


# ---------------------------------------------------------------- APP WEB en el mismo servidor (14/12/2026)
# Pedido del usuario: «un enlace para abrir la app en otra computadora». La compilación web (scripts/web.sh →
# backend/web/, sin la geología sin conexión de 141 MB) se sirve en la raíz: https://prospector-rmi-api.onrender.com/
# Sin service worker (cachearía las respuestas del API). Las rutas del API no cambian.
from pathlib import Path as _Path
_WEB = _Path(__file__).resolve().parent / "web"
if (_WEB / "index.html").exists():
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    app.mount("/assets", StaticFiles(directory=_WEB / "assets"), name="web_assets")

    # CLAVE DE LA APP WEB (26/12/2026, pedido del usuario): la página y sus /assets piden la clave
    # (acceso.py: solo la huella, la clave no está en el repositorio). El API queda igual (APK y laptop).
    import acceso
    from fastapi import Request
    from fastapi.responses import HTMLResponse, RedirectResponse
    from urllib.parse import parse_qs
    import asyncio
    from starlette.concurrency import run_in_threadpool

    def _ip(request: Request) -> str:
        reenviada = request.headers.get("x-forwarded-for", "")
        return reenviada.split(",")[0].strip() or (request.client.host if request.client else "?")

    @app.middleware("http")
    async def _clave_web(request: Request, call_next):
        p = request.url.path
        if (p in ("/", "/index.html") or p.startswith("/assets/")) and \
                not acceso.cookie_valida(request.cookies.get(acceso.COOKIE)):
            if p.startswith("/assets/"):
                return Response("Se necesita la clave de acceso", status_code=401)
            return HTMLResponse(acceso.pagina(), status_code=401, headers={"Cache-Control": "no-store"})
        return await call_next(request)

    @app.get("/acceso", include_in_schema=False)
    def acceso_ver(request: Request):
        if acceso.cookie_valida(request.cookies.get(acceso.COOKIE)):
            return RedirectResponse("/", status_code=303)
        return HTMLResponse(acceso.pagina(), headers={"Cache-Control": "no-store"})

    @app.post("/acceso", include_in_schema=False)
    async def acceso_entrar(request: Request):
        ip = _ip(request)
        if acceso.bloqueado(ip):
            return HTMLResponse(acceso.pagina("Demasiados intentos. Espera 15 minutos y vuelve a probar."),
                                status_code=429, headers={"Cache-Control": "no-store"})
        cuerpo = (await request.body())[:2000].decode("utf-8", "replace")
        clave = (parse_qs(cuerpo).get("clave") or [""])[0].strip()
        # PBKDF2 (~0,5 s) y la espera, fuera del bucle de eventos
        t = await run_in_threadpool(acceso.comprobar, clave) if clave else None
        if not t:
            acceso.fallo(ip)
            await asyncio.sleep(1)
            return HTMLResponse(acceso.pagina("Clave incorrecta."), status_code=401,
                                headers={"Cache-Control": "no-store"})
        acceso.acierto(ip)
        r = RedirectResponse("/", status_code=303)
        segura = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        r.set_cookie(acceso.COOKIE, t, max_age=acceso.DIAS * 86400, httponly=True, secure=segura,
                     samesite="lax", path="/")
        return r

    @app.get("/salir", include_in_schema=False)
    def acceso_salir():
        r = RedirectResponse("/", status_code=303)
        r.delete_cookie(acceso.COOKIE, path="/")
        return r

    @app.get("/", include_in_schema=False)
    def web_inicio():
        return FileResponse(_WEB / "index.html", media_type="text/html", headers={"Cache-Control": "no-cache"})

    @app.get("/{archivo}", include_in_schema=False)
    def web_publico(archivo: str):
        """Íconos y manifiesto de la app web (solo archivos que existen en web/, nunca rutas del API)."""
        f = _WEB / archivo
        if archivo in {"manifest.webmanifest", "icon-192.png", "icon-512.png", "prospector.ico"} and f.is_file():
            return FileResponse(f, headers={"Cache-Control": "public, max-age=86400"})
        raise HTTPException(404, "No existe")
