"""FUENTES DE INFORMACIÓN (28/12/2026, pedido del usuario: «un botón que me permita ver de dónde proviene la información:
ver boletines y qué áreas del Perú estudian, así podré saber de qué fuente se alimentan, revisar y ver la posibilidad de
agregar» y «buscar más información: no solo en el boletín económico, también en el de peligros, que se enfoca en zonas
más locales y por ende con más detalle»).

Une tres cosas:
  1. El ÍNDICE de documentos de INGEMMET (GEOCATMIN SERV_BOLETINES): cartas geológicas (Serie A 1:100 000 y 1:50 000,
     Serie L 1:50 000), geología económica (Serie B: rocas industriales, recursos minerales, geoquímica, geotermia,
     prospección), PELIGROS GEOLÓGICOS (Serie C) y sus INFORMES TÉCNICOS (puntos: evaluación de peligros en un sector, muy
     locales), geología regional (Serie D) y otras (H hidrogeología, I geopatrimonio, N línea base, E minería), con el área
     que estudia cada uno. Lo baja `bajar_catalogo()` (scripts/fuentes_catalogo.py) a datos/fuentes_catalogo.json (se
     publica: Render lo usa sin consultar GEOCATMIN).
  2. La BIBLIOTECA del usuario (PDF en «boletines», biblioteca.sqlite en la laptop; en Render, la foto
     datos/fuentes_biblioteca.json que escribe el mismo script).
  3. Lo que cada documento ALIMENTA en la app: cuadrículas donde da la cita vigente o nombra la unidad (ranking de la
     sílice y de cada materia prima), lugares citados, figuras, columnas estratigráficas y análisis químicos.
Los documentos de la biblioteca que no están en el índice toman su área de evidencia_bib (departamento o recuadro) o,
si no, del departamento que nombra su título.
"""
from __future__ import annotations

import json
import math
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from shapely.geometry import Point, box, mapping, shape
from shapely.ops import unary_union

AQUI = Path(__file__).resolve().parent
DATOS = AQUI / "datos"
CATALOGO = DATOS / "fuentes_catalogo.json"
FOTO_BIBLIOTECA = DATOS / "fuentes_biblioteca.json"

# capa de SERV_BOLETINES → (serie de la app, tipo). Las capas 15 y 16 son puntos (informes técnicos).
CAPAS = {
    1: ("A", "Carta geológica 1:100 000 (Serie A)"),
    2: ("A", "Carta geológica 1:50 000 (Serie A)"),
    12: ("SL", "Carta geológica 1:50 000 (Serie L)"),
    4: ("B", "Rocas y minerales industriales / recursos minerales (Serie B)"),
    5: ("B", "Geoquímica (Serie B)"),
    6: ("B", "Geotermia (Serie B)"),
    7: ("B", "Prospección (Serie B)"),
    8: ("C", "Peligros geológicos · geodinámica (Serie C)"),
    15: ("IT", "Informe técnico de peligros geológicos"),
    16: ("IT", "Informe técnico (otros)"),
    9: ("D", "Geología regional (Serie D)"),
    10: ("OT", "Hidrogeología (Serie H)"),
    11: ("OT", "Geopatrimonio (Serie I)"),
    13: ("OT", "Línea base geoambiental (Serie N)"),
    18: ("OT", "Minería (Serie E)"),
}
SERIES = {   # orden, nombre y color (el mismo en la app)
    "A": ("Cartas geológicas (Serie A)", "#60a5fa"),
    "SL": ("Cartas 1:50 000 (Serie L)", "#22d3ee"),
    "B": ("Geología económica (Serie B)", "#f59e0b"),
    "C": ("Peligros geológicos (Serie C)", "#f43f5e"),
    "IT": ("Informes técnicos de peligros", "#fb7185"),
    "D": ("Geología regional (Serie D)", "#a78bfa"),
    "L": ("Estudios locales (tesis, artículos)", "#34d399"),
    "OT": ("Otras series (H, I, N, E)", "#94a3b8"),
    "?": ("Sin código", "#cbd5e1"),
}
SIMPLIFICAR = 0.005     # grados (~500 m): el área de un documento no necesita más detalle
DECIMALES = 3
_candado = threading.Lock()
_cache: dict[str, tuple] = {}


# ---------------------------------------------------------------- utilidades
def plano(s: str) -> str:
    import biblioteca as b
    return b.sin_tildes(s or "").lower()


def _redondear(c):
    if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float)):
        return [round(float(c[0]), DECIMALES), round(float(c[1]), DECIMALES)]
    return [_redondear(x) for x in c]


def _geojson(g) -> dict | None:
    if g is None or g.is_empty:
        return None
    g = g.simplify(SIMPLIFICAR, preserve_topology=True)
    if g.is_empty:
        return None
    m = mapping(g)
    return {"type": m["type"], "coordinates": _redondear(m["coordinates"])}


def _km2(g) -> float:
    try:
        return g.area * (111.32 ** 2) * math.cos(math.radians(g.centroid.y))
    except Exception:  # noqa: BLE001
        return 0.0


def _anio_de(texto: str) -> int | None:
    a = [int(x) for x in re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", texto or "") if 1900 <= int(x) <= datetime.now().year]
    return a[-1] if a else None


def _link(a: dict) -> str | None:
    """Enlace del documento. 31/12/2026: las cartas Serie L preliminares se descargan del servidor de archivos de
    GEOCATMIN con ESPACIOS en la dirección («…/Boletin/Serie L/Boletines/Boletin Serie L 24k -preliminar.pdf»): antes
    se cortaba en el primer espacio y el enlace quedaba roto; ahora los espacios van como %20."""
    for k in ("REPOSITORIO", "URL_REPOSITORIO", "URL_REPOSI", "URL_WEB", "LINK", "URL"):
        v = str(a.get(k) or "").strip()
        if v.startswith("http") and "metadat" not in v:
            return re.sub(r"\s+", "%20", v)
    return None


def codigo_sintetico(d: dict) -> str:
    """Código propio y estable de un documento que el índice de INGEMMET no numera (31/12/2026: 39 documentos, p. ej.
    las cartas Serie L preliminares y estudios de peligros de la Serie C sin número): «X» + 6 LETRAS (a–p) sacadas del
    título y la capa + «-» + su serie («Xkdmpab-SL»). Solo letras para que ningún buscador de códigos lea «…3-C» como
    el boletín 3-C. Así la biblioteca lo reconoce en el nombre del archivo (biblioteca.codigo_de), la app lo marca como
    «tengo» y entra en la lectura por palabras clave."""
    import hashlib
    hx = hashlib.sha1(f"{d.get('capa')}|{plano(d.get('titulo') or '')}".encode("utf-8")).hexdigest()[:6]
    h = "".join("abcdefghijklmnop"[int(c, 16)] for c in hx)
    s = d.get("serie") if d.get("serie") in SERIES and d.get("serie") not in ("?", "IT", "L") else "OT"
    return f"X{h}-{s}"


def serie_de(codigo: str | None) -> str:
    """Serie de la app según el código del documento («45-C» → C, «A7173» → IT, «7-SL» → SL, «3-L» → L)."""
    if not codigo:
        return "?"
    if re.fullmatch(r"A\d{4}", codigo):
        return "IT"
    m = re.fullmatch(r"X[a-p]{6}-([A-Z]{1,2})", codigo)      # código propio (codigo_sintetico)
    if m:
        return m.group(1) if m.group(1) in SERIES else "OT"
    m = re.fullmatch(r"\d{1,3}-([A-Z]{1,2})", codigo)
    if not m:
        return "?"
    s = m.group(1)
    return s if s in SERIES else ("OT" if s in ("H", "I", "N", "E") else "?")


# ---------------------------------------------------------------- 1. índice de INGEMMET
def _codigo(lid: int, a: dict) -> str | None:
    import biblioteca as b
    if lid == 1:
        return b._codigo_cat(a, "TITULO", "NUMERO_BOL", None)
    if lid == 2:
        return b._codigo_cat(a, "TITULO", "NUMERO", "SERIE")
    if lid == 12:
        m = re.search(r"(\d{1,3})", str(a.get("BOLETIN") or ""))
        return f"{int(m.group(1))}-SL" if m else None
    if lid in (15, 16):
        c = str(a.get("CODIGO") or "").strip().upper()
        return c if re.fullmatch(r"A\d{4}", c) else None
    num = re.sub(r"\D", "", str(a.get("NUMERO") or a.get("NRO") or ""))
    serie = str(a.get("SERIE") or "").strip().upper()[:1]
    return f"{int(num)}-{serie}" if num and serie else None


def _titulo(lid: int, a: dict) -> str:
    if lid == 12:
        t = str(a.get("NOMBRE_DEL") or a.get("NOMBRE_HOJ") or "").strip()
    else:
        t = str(a.get("TITULOBOLETIN") or a.get("TITULO") or "").strip()
    return re.sub(r"\s+", " ", t)


def _consulta(base: str, lid: int, params: dict, timeout: int) -> dict:
    """Una consulta a UN servidor (sin pasar al respaldo a mitad de camino: los objectIds de uno no sirven en el otro)."""
    import requests

    import geocatmin_rmi as g
    r = requests.get(f"{base}/SERV_BOLETINES/MapServer/{lid}/query", params=params, timeout=timeout,
                     verify=g.bundle_ca(), headers=dict(g._SES.headers))
    r.raise_for_status()
    j = g._json_de_respuesta(r)
    if isinstance(j, dict) and j.get("error"):
        raise RuntimeError(str(j["error"].get("message") or j["error"])[:120])
    return j


def _todas(lid: int) -> tuple[list[dict], list[str]]:
    """Todas las entidades de la capa en TODOS los servidores que respondan: el principal (más al día) y su respaldo
    (copia más antigua, pero con capas que el principal no tiene: la 12). Los repetidos se juntan después por código o
    título. → (entidades, servidores que respondieron)."""
    import geocatmin_rmi as g
    bases = [g.BASE.rstrip("/")]
    if bases[0] == g.PRINCIPAL and g.RESPALDO:
        bases.append(g.RESPALDO)
    punto = lid in (15, 16)
    ultimo: Exception | None = None
    todas, servidores = [], []
    for base in bases:
        try:
            ids = _consulta(base, lid, {"where": "1=1", "returnIdsOnly": "true", "f": "json"}, 90).get("objectIds") or []
            if not ids:
                raise RuntimeError("la capa no devolvió entidades")
            feats: list[dict] = []
            for i in range(0, len(ids), 400):
                lote = sorted(ids)[i:i + 400]
                p = {"objectIds": ",".join(map(str, lote)), "outFields": "*", "returnGeometry": "true", "outSR": 4326, "f": "json"}
                if not punto:
                    p.update({"maxAllowableOffset": 0.002, "geometryPrecision": 4})
                feats += _consulta(base, lid, p, 120).get("features") or []
            todas += feats
            servidores.append("respaldo" if base == g.RESPALDO else "principal")
        except Exception as e:  # noqa: BLE001
            ultimo = e
    if not servidores:
        raise ultimo or RuntimeError("sin respuesta")
    return todas, servidores


def bajar_catalogo(log=print) -> dict:
    """Baja el índice completo de SERV_BOLETINES (GEOCATMIN o su respaldo) y lo guarda en datos/fuentes_catalogo.json."""
    import concesion
    import geocatmin_rmi as g
    import ranking
    censo = ranking._leer("censo_silice.json")
    centros, ab_celda = [], {}
    for cod, d in censo.items():
        ab = ranking._ab(d.get("50K")) or ranking._ab(d.get("100K"))
        if ab > 0:
            lat, lon = ranking._centro(cod)
            centros.append((lon, lat, ab))
            ab_celda[cod] = ab
    docs: dict[str, dict] = {}
    errores, del_respaldo, fallidas = [], [], []
    for lid, (serie, tipo) in CAPAS.items():
        try:
            feats, servidores = _todas(lid)
        except Exception as e:  # noqa: BLE001
            errores.append(f"capa {lid}: {e}")
            fallidas.append(lid)
            log(f"  capa {lid} ({tipo}): ERROR {e}")
            continue
        if "principal" not in servidores:
            del_respaldo.append(str(lid))
        log(f"  capa {lid} ({tipo}): {len(feats)} entidades ({' + '.join(servidores)})")
        for f in feats:
            a = {k.upper(): v for k, v in (f.get("attributes") or {}).items()}
            geo = f.get("geometry") or {}
            cod = _codigo(lid, a)
            tit = _titulo(lid, a)
            if not tit and not cod:
                continue
            clave = cod or f"{lid}|{plano(tit)}"
            d = docs.get(clave)
            if d is None:
                anio = None
                if lid == 12:
                    anio = _anio_de(str(a.get("AÑO") or a.get("ANO") or ""))
                elif lid in (15, 16):
                    anio = _anio_de(str(a.get("ANO_MES_DI") or "")[:4]) or _anio_de(tit)
                else:
                    anio = _anio_de(tit)
                d = docs[clave] = {"codigo": cod, "serie": serie, "tipo": tipo, "capa": lid, "titulo": tit, "anio": anio,
                                   "link": _link(a), "_g": [], "punto": None, "lugar": None, "autor": None}
            elif not d["link"]:
                d["link"] = _link(a)
            if lid in (15, 16):
                x, y = geo.get("x"), geo.get("y")
                if x is not None and y is not None and -82 < x < -68 and -19 < y < 1:
                    d["punto"] = [round(y, 5), round(x, 5)]
                lugar = " / ".join(str(a.get(k) or "").strip().title() for k in ("DEPARTAMENTO", "PROVINCIA", "DISTRITO") if a.get(k))
                d["lugar"] = lugar or None
                d["autor"] = (str(a.get("AUTOR") or "").strip() or None)
                tp = " · ".join(v for v in (str(a.get(k) or "").strip() for k in ("PELIGRO", "TIPOPELIGRO")) if v)
                if tp:
                    d["tema"] = tp
            elif lid == 12:
                d["autor"] = d["autor"] or (str(a.get("AUTORES") or "").strip() or None)
                d.setdefault("hojas", []).append(str(a.get("CODIHOJA") or "").strip())
                if str(a.get("ESTADO_PUB") or "").strip():
                    d["estado"] = str(a.get("ESTADO_PUB")).strip()
            gs = g.esri_a_shapely(geo) if geo.get("rings") else None
            if gs is not None and not gs.is_empty:
                d["_g"].append(gs.buffer(0))
    salida = []
    for d in docs.values():
        polys = d.pop("_g")
        geom = unary_union(polys) if polys else None
        if geom is not None and not geom.is_empty:
            o, s, e, n = geom.bounds
            cp = geom.representative_point()
            d["geom"] = _geojson(geom)
            d["bbox"] = [round(o, 3), round(s, 3), round(e, 3), round(n, 3)]
            d["km2"] = round(_km2(geom))
            d["centro"] = [round(cp.y, 4), round(cp.x, 4)]
            from shapely.prepared import prep
            pg = prep(geom)
            d["silicea_ab_km2"] = round(sum(ab for x, y, ab in centros if pg.contains(Point(x, y))) / 100, 1)
        elif d["punto"]:
            lat, lon = d["punto"]
            d["geom"] = None
            d["bbox"] = [lon, lat, lon, lat]
            d["km2"] = None
            d["centro"] = [lat, lon]
            d["celda"] = concesion.celda(lat, lon)
            d["silicea_ab_km2"] = round(ab_celda.get(d["celda"] or "", 0) / 100, 1)
        else:
            d["geom"] = d["bbox"] = d["km2"] = d["centro"] = None
            d["silicea_ab_km2"] = 0
        d["km_fabrica"] = round(ranking._km(*d["centro"])) if d.get("centro") else None
        if "hojas" in d:
            d["hojas"] = sorted({h for h in d["hojas"] if h})
        salida.append(d)
    if fallidas and salida and CATALOGO.exists():
        # una capa que no respondió en NINGÚN servidor conserva sus documentos del índice anterior: un corte de GEOCATMIN
        # no debe borrar documentos de «Por descargar» ni de «Fuentes de información»
        try:
            previo = json.loads(CATALOGO.read_text(encoding="utf-8")).get("documentos") or []
        except (OSError, ValueError):
            previo = []
        ya = {d["codigo"] or f"{d['capa']}|{plano(d['titulo'] or '')}" for d in salida}
        for d in previo:
            k = d.get("codigo") or f"{d.get('capa')}|{plano(d.get('titulo') or '')}"
            if d.get("capa") in fallidas and k not in ya:
                salida.append(d)
                ya.add(k)
    salida.sort(key=lambda d: (list(SERIES).index(d["serie"]) if d["serie"] in SERIES else 99, d["codigo"] or "~", d["titulo"]))
    via = "GEOCATMIN · SERV_BOLETINES" + (f" (capas {', '.join(del_respaldo)} solo de su servidor de respaldo)" if del_respaldo else "")
    out = {"generado": datetime.now(timezone.utc).isoformat(timespec="seconds"), "fuente": via,
           "errores": errores, "conservadas": fallidas, "documentos": salida}
    if salida:
        tmp = CATALOGO.with_suffix(".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(CATALOGO)
        _cache.pop("catalogo", None)
    return out


def _leer_cache(clave: str, ruta: Path, leer):
    """Lee un archivo una vez por versión (fecha de modificación)."""
    try:
        mt = ruta.stat().st_mtime
    except OSError:
        return None
    c = _cache.get(clave)
    if c and c[0] == mt:
        return c[1]
    try:
        v = leer(ruta)
    except (OSError, ValueError):
        return None
    _cache[clave] = (mt, v)
    return v


# Documentos que el índice de INGEMMET NO numera pero cuyo boletín SÍ tiene número (31/12/2026, leído en la portada de
# los PDF del repositorio): se usan con su número real, así no quedan dos veces (el que bajó el usuario y el del índice).
ALIAS = {"Xalmfap-SL": "29-SL",     # Geología del cuadrángulo de Matucana, hojas 24k2, 24k3 y 24k4
         "Xjffnjl-SL": "30-SL",     # Machupicchu (27q2, 27q3), Pacaypata (27p2, 27p3, 27p4) y San Miguel (27o1)
         "Xdinagm-SL": "31-SL",     # Huancapi, hojas 28ñ
         "Xeoalnc-SL": "57-SL"}     # el índice trae el «Mapa geológico… Lomitas, hoja 30l4»; su boletín es el L-57 (2024)


def _con_codigos(c: dict) -> dict:
    """Documentos sin número en el índice → código propio (codigo_sintetico) o, si ya se sabe, su número real (ALIAS);
    enlaces con espacios → %20."""
    for d in c.get("documentos") or []:
        if not d.get("codigo"):
            propio = codigo_sintetico(d)
            if propio in ALIAS:
                d["codigo"], d["alias_de"] = ALIAS[propio], propio
            else:
                d["codigo"] = propio
                d["codigo_propio"] = True
        if d.get("link") and " " in d["link"]:
            d["link"] = re.sub(r"\s+", "%20", d["link"].strip())
    return c


def catalogo() -> dict:
    return _leer_cache("catalogo", CATALOGO,
                       lambda p: _con_codigos(json.loads(p.read_text(encoding="utf-8")))) or {"documentos": []}


_ANIO_IDX: tuple = (None, {})


def anio_indice(codigo: str | None) -> int | None:
    """Año del documento según el índice de INGEMMET (fuentes_catalogo.json) o None. Es el respaldo de biblioteca.anio
    SOLO para mostrarlo (pie de las fotos, referencias): a 13 informes técnicos la biblioteca no les halla el año en la
    carátula y salían «s. f.». No se usa en la regla «el más moderno manda» de las citas (cambiaría el ranking)."""
    global _ANIO_IDX
    if not codigo:
        return None
    cat = catalogo()
    if _ANIO_IDX[0] is not cat:
        anios: dict = {}
        for d in cat.get("documentos") or []:
            if d.get("codigo") and d.get("anio"):
                anios.setdefault(d["codigo"], d["anio"])
        _ANIO_IDX = (cat, anios)
    return _ANIO_IDX[1].get(codigo)


# ---------------------------------------------------------------- 2. biblioteca del usuario
def _biblioteca_viva() -> list[dict] | None:
    """Documentos de la carpeta «boletines» (solo en la laptop, donde está la biblioteca)."""
    import biblioteca as b
    if not b.CARPETA.is_dir() or not b.DB.exists():
        return None
    try:
        c = b._conexion()
        filas = c.execute("SELECT archivo, codigo, titulo, paginas, sin_texto, ocr FROM boletines ORDER BY codigo").fetchall()
        anios = _cache.get("anios", (None, {}))[1]
        if not anios:   # el año se lee de los créditos del PDF (lento): primero los de la última foto
            try:
                foto = json.loads(FOTO_BIBLIOTECA.read_text(encoding="utf-8")).get("documentos") or []
                anios.update({d["codigo"]: d.get("anio") for d in foto if d.get("codigo")})
            except (OSError, ValueError):
                pass
        out = []
        for a, cod, t, n, st, o in filas:
            if cod and cod not in anios:
                try:
                    anios[cod] = b.anio(c, cod)
                except Exception:  # noqa: BLE001
                    anios[cod] = None
            out.append({"archivo": a, "codigo": cod, "titulo": t, "paginas": n or 0, "sin_texto": st or 0, "ocr": o or 0,
                        "anio": anios.get(cod) if cod else _anio_de(a)})
        c.close()
        _cache["anios"] = (None, anios)
        return out
    except Exception:  # noqa: BLE001
        return None


def biblioteca() -> tuple[list[dict], bool]:
    """(documentos de la biblioteca, ¿en vivo?). En Render, la foto que dejó la laptop."""
    viva = _biblioteca_viva()
    if viva is not None:
        return viva, True
    foto = _leer_cache("foto_bib", FOTO_BIBLIOTECA, lambda p: json.loads(p.read_text(encoding="utf-8"))) or {}
    return foto.get("documentos") or [], False


def guardar_biblioteca() -> int:
    """Foto de la biblioteca para el servidor de internet (que no tiene la carpeta de los PDF)."""
    viva = _biblioteca_viva()
    if viva is None:
        return 0
    FOTO_BIBLIOTECA.write_text(json.dumps({"generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                           "documentos": viva}, ensure_ascii=False, indent=0), encoding="utf-8")
    return len(viva)


# ---------------------------------------------------------------- áreas que no vienen en el índice
def _departamentos() -> dict[str, object]:
    def leer(p: Path):
        fs = json.loads(p.read_text(encoding="utf-8"))["features"]
        return {plano(f["properties"].get("shapeName", "")): shape(f["geometry"]).buffer(0) for f in fs}
    return _leer_cache("deps", DATOS / "limites" / "PER_ADM1.geojson", leer) or {}


_SINONIMO_DEP = {"el callao": "callao", "municipalidad metropolitana de lima": "lima"}


def departamentos_en(titulo: str) -> list[str]:
    """Departamentos que nombra el título de un documento («…rocas minerales industriales San Martin» → san martin)."""
    t = " " + re.sub(r"[^a-z0-9ñ]+", " ", plano(titulo)) + " "
    hallados = []
    for k in _departamentos():
        nombre = _SINONIMO_DEP.get(k, k)
        if f" {nombre} " in t and nombre not in hallados:
            hallados.append(nombre)
    return hallados


def _nombre_dep(clave: str) -> str:
    """«san martin» → «San Martín» (el nombre con tildes del archivo de límites)."""
    def leer(p: Path):
        fs = json.loads(p.read_text(encoding="utf-8"))["features"]
        return {plano(f["properties"].get("shapeName", "")): f["properties"].get("shapeName", "") for f in fs}
    nombres = _leer_cache("deps_nombres", DATOS / "limites" / "PER_ADM1.geojson", leer) or {}
    n = nombres.get(clave) or clave.title()
    return {"El Callao": "Callao", "Municipalidad Metropolitana de Lima": "Lima Metropolitana"}.get(n, n)


def _polis_dep(nombres) -> list:
    deps = _departamentos()
    out = []
    for k, g in deps.items():
        if _SINONIMO_DEP.get(k, k) in nombres or k in nombres:
            out.append(g)
    return out


def area_propia(codigo: str | None, titulo: str) -> dict:
    """Área de un documento de la biblioteca que no está en el índice de INGEMMET."""
    import evidencia_bib as ev
    if codigo and codigo in ev.COBERTURA_LOCAL:
        bb = ev.COBERTURA_LOCAL[codigo]
        g = box(*bb)
        return {"geom": _geojson(g), "bbox": list(bb), "km2": round(_km2(g)), "texto": "recuadro del área estudiada",
                "como": "manual"}
    deps = ev.COBERTURA_DEPARTAMENTO.get(codigo) if codigo else None
    como = "manual"
    if deps is None:
        deps = set(departamentos_en(titulo))
        como = "titulo"
    if deps == "*":
        return {"geom": None, "bbox": None, "km2": None, "texto": "todo el Perú", "nacional": True, "como": como}
    if deps:
        polis = _polis_dep(deps)
        if polis:
            g = unary_union(polis)
            o, s, e, n = g.bounds
            nombres = sorted({_SINONIMO_DEP.get(x, x) for x in deps})
            txt = ("departamento" if len(nombres) == 1 else "departamentos") + " de " + ", ".join(_nombre_dep(x) for x in nombres)
            if como == "titulo":
                txt += " (según su título)"
            return {"geom": _geojson(g.simplify(0.02, preserve_topology=True)), "bbox": [round(o, 3), round(s, 3), round(e, 3), round(n, 3)],
                    "km2": round(_km2(g)), "texto": txt, "como": como}
    return {"geom": None, "bbox": None, "km2": None, "texto": "sin área definida", "como": None}


# ---------------------------------------------------------------- 3. lo que alimenta cada documento
_RE_COD = re.compile(r"(?<![A-Za-z0-9])([ABCDL])\s*-?\s*0*(\d{1,3})(?!\d)|(?<!\d)(\d{1,3})-([ABCDL])(?![A-Za-z])")


def _codigos_en(texto: str) -> set[str]:
    out = set()
    for m in _RE_COD.finditer(texto or ""):
        if m.group(1):
            out.add(f"{int(m.group(2))}-{m.group(1)}")
        else:
            out.add(f"{int(m.group(3))}-{m.group(4)}")
    return out


def _uso() -> dict[str, dict]:
    archivos = ["evidencia_biblioteca.json", "censo_materias.json", "lugares_biblioteca.json", "figuras_biblioteca.json",
                "columnas_biblioteca.json", "quimica_materias.json", "supermaduras.json"]
    firma = []
    for a in archivos:
        try:
            firma.append((DATOS / a).stat().st_mtime)
        except OSError:
            firma.append(0)
    c = _cache.get("uso")
    if c and c[0] == firma:
        return c[1]
    uso: dict[str, dict] = {}

    def u(cod: str) -> dict:
        return uso.setdefault(cod, {"cita": set(), "mencion": set(), "lugares": 0, "figuras": 0, "columnas": 0, "quimica": 0})

    def leer(nombre):
        try:
            return json.loads((DATOS / nombre).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    ev = leer("evidencia_biblioteca.json") or {}
    evs = ev.get("evidencias") or {}
    for celda, unidades in (ev.get("celdas") or {}).items():
        for clave in (unidades or {}).values():
            e = evs.get(clave) or {}
            if (e.get("cita") or {}).get("codigo"):
                u(e["cita"]["codigo"])["cita"].add(("arena_silicea", celda))
            for p in e.get("paginas") or []:
                if p.get("codigo"):
                    u(p["codigo"])["mencion"].add(("arena_silicea", celda))
    cm = leer("censo_materias.json") or {}
    evm = cm.get("evidencias") or {}
    for mat, dm in (cm.get("materias") or {}).items():
        for f in dm.get("filas") or []:
            e = evm.get(f.get("evid") or "") or {}
            if (e.get("cita") or {}).get("codigo"):
                u(e["cita"]["codigo"])["cita"].add((mat, f.get("codigo")))
            for p in e.get("paginas") or []:
                if p.get("codigo"):
                    u(p["codigo"])["mencion"].add((mat, f.get("codigo")))
    lug = leer("lugares_biblioteca.json") or {}
    vistos = set()
    for mat, celdas in (lug.get("materias") or {}).items():
        for celda, lista in (celdas or {}).items():
            for l in lista or []:
                k = (l.get("codigo"), l.get("nombre"), celda)
                if l.get("codigo") and k not in vistos:
                    vistos.add(k)
                    u(l["codigo"])["lugares"] += 1
    publicadas = set()
    try:
        publicadas = {p.name for p in (DATOS / "figuras_boletines").iterdir()}
    except OSError:
        pass
    for f in (leer("figuras_biblioteca.json") or {}).get("figuras") or []:
        if f.get("codigo") and (not publicadas or f.get("imagen") in publicadas):
            u(f["codigo"])["figuras"] += 1
    for col in (leer("columnas_biblioteca.json") or {}).get("columnas") or []:
        if col.get("codigo"):
            u(col["codigo"])["columnas"] += 1
    for filas in (leer("quimica_materias.json") or {}).values():
        for f in filas if isinstance(filas, list) else []:
            for cod in _codigos_en(f"{f.get('estudio') or ''} {f.get('fuente') or ''}"):
                u(cod)["quimica"] += 1
    sm = leer("supermaduras.json") or {}
    bols = sm.get("boletines") or []
    for item in bols if isinstance(bols, list) else bols.items():
        cod = item[0] if isinstance(item, (list, tuple)) else item
        if isinstance(cod, str):
            u(cod)["supermaduras"] = True
    for q in sm.get("quimica") or []:
        for cod in _codigos_en(str(q.get("fuente") or q.get("boletin") or "")):
            u(cod)["quimica"] += 1
    final = {}
    for cod, d in uso.items():
        materias = sorted({m for m, _ in d["cita"] | d["mencion"]})
        # cuadrículas DISTINTAS (la misma cuadrícula en dos materias primas cuenta una vez); las materias aparte
        final[cod] = {"cuadriculas_cita": len({c for _, c in d["cita"]}), "cuadriculas_mencion": len({c for _, c in d["mencion"]}),
                      "lugares": d["lugares"],
                      "figuras": d["figuras"], "columnas": d["columnas"], "quimica": d["quimica"],
                      "supermaduras": bool(d.get("supermaduras")), "materias": materias}
    _cache["uso"] = (firma, final)
    return final


# ---------------------------------------------------------------- respuesta
def documentos() -> dict:
    """Índice de INGEMMET + biblioteca + uso, listo para la app (lista y áreas en el mapa)."""
    with _candado:
        cat = catalogo()
        bib, en_vivo = biblioteca()
        uso = _uso()
    por_cod = {d["codigo"]: d for d in bib if d.get("codigo")}
    usados = set()
    out = []
    for d in cat.get("documentos") or []:
        x = {k: v for k, v in d.items() if not k.startswith("_")}
        b = por_cod.get(d.get("codigo") or "")
        x["descargado"] = bool(b)
        if b:
            usados.add(b["codigo"])
            x.update({"archivo": b["archivo"], "paginas": b["paginas"], "ocr": b.get("ocr", 0)})
            x["anio"] = b.get("anio") or x.get("anio")
        # texto del área (el de los polígonos lo arma la app con km2 y las hojas, en su formato de números)
        x["area"] = (("punto en " + d["lugar"]) if d.get("lugar") else "punto") if d.get("punto") else (
            None if d.get("geom") else "sin área en el índice")     # (un estudio de < 0,5 km² tiene km2 = 0)
        x["uso"] = uso.get(d.get("codigo") or "")
        out.append(x)
    for b in bib:
        if b.get("codigo") and b["codigo"] in usados:
            continue
        a = area_propia(b.get("codigo"), b.get("titulo") or b.get("archivo") or "")
        out.append({"codigo": b.get("codigo"), "serie": serie_de(b.get("codigo")), "tipo": "Documento de tu biblioteca",
                    "capa": None, "titulo": b.get("titulo") or b.get("archivo"), "anio": b.get("anio"), "link": None,
                    "punto": None, "lugar": None, "autor": None, "geom": a["geom"], "bbox": a["bbox"], "km2": a["km2"],
                    "centro": None, "silicea_ab_km2": None, "km_fabrica": None, "nacional": a.get("nacional", False),
                    "area": a["texto"], "area_como": a["como"], "descargado": True, "archivo": b.get("archivo"),
                    "paginas": b.get("paginas"), "ocr": b.get("ocr", 0), "uso": uso.get(b.get("codigo") or "")})
    series = []
    for s, (nombre, color) in SERIES.items():
        ds = [d for d in out if d["serie"] == s]
        if ds:
            series.append({"id": s, "nombre": nombre, "color": color, "total": len(ds),
                           "descargados": sum(d["descargado"] for d in ds)})
    return {"generado": cat.get("generado"), "fuente": cat.get("fuente"), "biblioteca_en_vivo": en_vivo,
            "total": len(out), "descargados": sum(d["descargado"] for d in out), "series": series, "documentos": out,
            "nota": ("El repositorio de INGEMMET tiene protección anti-bots: los documentos los descargas tú desde tu "
                     "navegador. En la laptop, guarda el PDF en la carpeta «boletines» con su código al inicio del nombre "
                     "(p. ej. «C-085-…», «B-039-…», «A7173.pdf» para un informe técnico) y la app lo lee sola.")}


# ---------------------------------------------------------------- zonas estudiadas (capa del mapa)
LECTURA = DATOS / "lectura_documentos.json"
LOCAL_KM2 = 13000          # más que ~4 hojas 1:100 000 = estudio regional: no se pinta como «zona estudiada»


def lectura() -> dict:
    """Resumen de interés por documento de la búsqueda por palabras clave (scripts/lectura_palabras.py)."""
    return _leer_cache("lectura", LECTURA, lambda p: json.loads(p.read_text(encoding="utf-8"))) or {}


def _km_borde(d: dict) -> float | None:
    """km en línea recta de la planta al punto o al borde más cercano del área (0 si la planta está dentro)."""
    import ranking
    lat0, lon0 = ranking.FABRICA
    if d.get("punto"):
        return round(ranking._km(*d["punto"]), 1)
    if not d.get("geom"):
        return None
    try:
        g = shape(d["geom"])
    except (ValueError, TypeError, AttributeError):
        return None
    p0 = Point(lon0, lat0)
    if g.contains(p0):
        return 0.0
    from shapely.ops import nearest_points
    q = nearest_points(g, p0)[0]
    return round(ranking._km(q.y, q.x), 1)


def zonas() -> dict:
    """ZONAS ESTUDIADAS (31/12/2026, pedido del usuario: «pintar la zona del boletín que se ha estudiado o donde se
    hizo un análisis de riesgo; le das clic y aparece»): los documentos LOCALES del índice (informes técnicos = punto;
    cartas, Serie L, peligros, estudios locales… con área ≤ LOCAL_KM2), con lo que dicen de las materias primas
    (búsqueda por palabras clave, solo los leídos a <= 300 km) y lo que alimentan en la app. Los regionales y
    nacionales no se pintan (cubrirían todo el mapa)."""
    lec = lectura()
    por_doc = lec.get("documentos") or {}
    out = []
    todo = documentos()
    for d in todo["documentos"]:
        if d.get("nacional") or not (d.get("punto") or d.get("geom")):
            continue
        if not d.get("punto") and (d.get("km2") or 0) > LOCAL_KM2:
            continue
        cod = d.get("codigo") or ""
        out.append({
            "codigo": d.get("codigo"), "serie": d.get("serie"), "tipo": d.get("tipo"), "titulo": d.get("titulo"),
            "anio": d.get("anio"), "tema": d.get("tema"), "lugar": d.get("lugar"), "autor": d.get("autor"),
            "link": d.get("link"), "punto": d.get("punto"), "geom": None if d.get("punto") else d.get("geom"),
            "km2": d.get("km2"), "km": _km_borde(d), "descargado": d.get("descargado"), "archivo": d.get("archivo"),
            "paginas": d.get("paginas"), "uso": d.get("uso"), "interes": por_doc.get(cod),
        })
    out.sort(key=lambda z: -(z.get("km2") or 0))     # las áreas grandes debajo, las chicas y los puntos encima
    return {"total": len(out), "biblioteca_en_vivo": todo.get("biblioteca_en_vivo"), "series": {s: {"nombre": n, "color": c} for s, (n, c) in SERIES.items()},
            "lectura": {"generado": lec.get("generado"), "radio_km": lec.get("radio_km"), "documentos": len(por_doc)},
            "zonas": out}
