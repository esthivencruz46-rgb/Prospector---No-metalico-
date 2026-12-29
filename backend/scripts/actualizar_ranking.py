"""ACTUALIZACIÓN INCREMENTAL DEL RANKING (26/12/2026, pedido del usuario: «que se actualice cada cierto tiempo; si cambian
1 o 2 cuadrángulos de geología o el catastro, tomar esa área y un poquito más y actualizar solo esa parte»).

Por qué el censo completo tarda ~3 h: cada cuadrícula se consulta EN VIVO a GEOCATMIN (catastro, 20 capas de áreas
reservadas, concesiones forestales, geología) + cobertura del suelo, y dos pasos (libres y tipos) lo hacen casi igual;
3 290 cuadrículas a ~40 por minuto, suave con INGEMMET, más las rutas (Valhalla público: 1 petición por segundo).
Este script NO recalcula todo: averigua QUÉ cambió y recalcula solo las cuadrículas que eso toca.

1. CATASTRO MINERO (capas 0 y 1, ~71 000 derechos, ~1 min): «foto» con código, leyenda, estado, ha y geometría
   generalizada de cada derecho; se compara con la foto anterior (datos/estado_catastro.json). La PRIMERA vez (sin foto)
   se toman los derechos con petitorio (FEC_DENU) o resolución de extinción posteriores a la fecha del censo.
   FECHA_ACTUALIZACION no sirve: INGEMMET recarga la capa entera cada día (todos los registros con la misma fecha).
2. ÁREAS RESERVADAS (20 capas de SERV_AREA_RESERVADA + concesiones forestales, ~24 600 polígonos): igual, con
   datos/estado_reservadas.json (la primera vez solo se toma la foto). Los polígonos enormes (faja marginal, red vial)
   guardan su geometría para recalcular solo donde cambió el borde, no todo el país.
3. GEOLOGÍA (con --geologia o cada DIAS_GEOLOGIA días): OBJECTID de GEOCATMIN contra datos/geologia.sqlite
   (geologia_local.sincronizar: baja lo nuevo y borra lo quitado); si cambió algo se rehace censo_silice.
   ÍNDICE DE DOCUMENTOS de INGEMMET (cada DIAS_FUENTES días, scripts/fuentes_catalogo.py → fuentes_catalogo.json):
   «Fuentes de información», «Por descargar» (boletines de peligros e informes técnicos nuevos) y el área de las citas.
4. Cuadrículas afectadas = las que tocan algo que cambió + MARGEN (~1 km) + las PENDIENTES de la vez anterior → se
   borran de censo_libres, censo_tipos y libres_materias y se recalculan SOLO esas (los scripts son reanudables);
   bosque solo para las nuevas; descripción, evidencia de boletines, rutas (solo las nuevas) y censo por materia prima
   se rehacen (minutos, sin GEOCATMIN).
   Si GEOCATMIN cae a mitad (26/12/2026: 289 de 395 quedaron sin catastro), la cuadrícula que no se pudo recalcular
   RECUPERA su fila anterior (marcada «desactualizada») y queda en «pendientes»: el ranking nunca pierde datos y la
   próxima corrida (al día siguiente, aunque no hayan pasado los 7 días) las vuelve a intentar.
5. Resumen en datos/actualizacion_ranking.json (la app lo muestra en el ranking). Con --publicar: commit SOLO de los
   archivos del ranking y push → Render se actualiza solo. No publica si quedaron más cuadrículas con error que antes.

Uso (desde backend/):
    python scripts/actualizar_ranking.py                  # revisa y recalcula lo que cambió
    python scripts/actualizar_ranking.py --publicar       # … y lo sube a GitHub (Render)
    python scripts/actualizar_ranking.py --si-toca 7      # no hace nada si la última actualización tiene < 7 días
    python scripts/actualizar_ranking.py --solo-revisar   # solo dice qué cambió (no recalcula ni guarda la foto)
    python scripts/actualizar_ranking.py --geologia       # revisa también la geología (si no, cada 30 días)
    python scripts/actualizar_ranking.py --programado     # solo si toca según el calendario (PROGRAMA_DESDE/CADA)
CALENDARIO (27/12/2026, pedido del usuario): la próxima actualización el 04/01/2027 y luego cada 5 días. La lanzan con
--programado --publicar la tarea «Prospector RMI - ranking» del Programador de tareas de Windows (scripts/tarea_ranking.bat,
cada 5 días desde el 04/01/2027 a las 10:00; si la laptop estaba apagada, apenas se prende) y «Abrir Prospector.bat»
(al abrir la app). Las dos hacen lo mismo: si ya se actualizó en esa fecha, la segunda no hace nada. SOLO CON LA LAPTOP
ENCHUFADA (pedido del usuario): con batería no empieza (la tarea espera a que se enchufe; el .bat lo deja para después).
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]          # backend/
RAIZ = AQUI.parent
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI / "scripts"))

DATOS = AQUI / "datos"
ESTADO = DATOS / "actualizacion_ranking.json"        # se publica: lo lee el ranking
FOTO_CAT = DATOS / "estado_catastro.json"            # fotos: solo en esta laptop (gitignore)
FOTO_RES = DATOS / "estado_reservadas.json"
LOG = DATOS / "actualizacion_ranking.log"
CERROJO = DATOS / "actualizacion_ranking.lock"
FILAS = DATOS / "actualizacion_ranking_filas.json"   # filas antes de recalcular (gitignore): si el proceso se corta, se recuperan
MARGEN = 0.01            # grados (~1 km) alrededor de lo que cambió: «esa área y un poquito más»
GRANDE = 1.0             # grados²: polígonos más grandes guardan su geometría (se recalcula solo donde cambió)
DIAS_GEOLOGIA = 30
DIAS_FUENTES = 30        # índice de documentos de INGEMMET (INGEMMET publica informes técnicos de peligros cada semana)
DIAS_PENDIENTES = 1      # con cuadrículas pendientes (GEOCATMIN no respondió) se reintenta al día siguiente
# Calendario (--programado): fechas PROGRAMA_DESDE + k·PROGRAMA_CADA días. Si se cambia, cambiar también el
# desencadenador de la tarea «Prospector RMI - ranking» del Programador de tareas de Windows.
PROGRAMA_DESDE = datetime(2027, 1, 4)
PROGRAMA_CADA = 5        # días
PASO = 0.125             # cuadrícula 1:25 000
ARCHIVOS_RANKING = ["censo_silice.json", "censo_libres.json", "censo_tipos.json", "censo_bosque.json",
                    "censo_descripcion.json", "evidencia_biblioteca.json", "rutas_ranking.json", "censo_materias.json",
                    "libres_materias.json", "actualizacion_ranking.json", "fuentes_biblioteca.json",
                    "fuentes_catalogo.json"]


def log(msg: str) -> None:
    linea = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(linea, flush=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(linea + "\n")


def leer(nombre: str | Path, defecto=None):
    p = DATOS / nombre if isinstance(nombre, str) else nombre
    if not p.exists():
        return defecto
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def escribir(nombre: str | Path, datos) -> None:
    p = DATOS / nombre if isinstance(nombre, str) else nombre
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(datos, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, p)


# ------------------------------------------------------------------ fotos de GEOCATMIN
def _hash(*partes) -> str:
    return hashlib.md5(json.dumps(partes, ensure_ascii=False, separators=(",", ":"), default=str).encode()).hexdigest()[:16]


def _anillos(geom: dict) -> list:
    if not geom:
        return []
    if "rings" in geom:
        return geom["rings"]
    if "paths" in geom:
        return geom["paths"]
    if "x" in geom and geom["x"] is not None:
        return [[[geom["x"], geom["y"]]]]
    return []


def _redondear(anillos: list) -> list:
    return [[[round(p[0], 3), round(p[1], 3)] for p in r] for r in anillos]


def _caja(anillos: list) -> list[float]:
    xs = [p[0] for r in anillos for p in r]
    ys = [p[1] for r in anillos for p in r]
    return [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]


def _descargar(servicio: str, capa: int, where: str, campos: str, offset: float, lote: int):
    import geocatmin_rmi as g
    url = f"{g.BASE}/{servicio}/MapServer/{capa}/query"
    ids = sorted(g._post(url, {"where": where, "returnIdsOnly": "true", "f": "json"}, 120).get("objectIds") or [])
    for k in range(0, len(ids), lote):
        j = g._post(url, {"objectIds": ",".join(map(str, ids[k:k + lote])), "outFields": campos, "returnGeometry": "true",
                          "outSR": 4326, "maxAllowableOffset": offset, "geometryPrecision": 4, "f": "json"}, 240)
        yield from j.get("features") or []


def foto_catastro() -> dict:
    """{«capa:código»: [hash, oeste, sur, este, norte]} de cada derecho minero (todas las partes del mismo código juntas)."""
    out: dict = {}
    for capa in (0, 1):
        campos = "OBJECTID,CODIGOU,LEYENDA,ESTADO,HECTAGIS" + (",D_ESTADO" if capa == 0 else "")
        for f in _descargar("SERV_CATASTRO_MINERO_WGS84", capa, "1=1", campos, 0.002, 1000):
            a = f.get("attributes") or {}
            an = _anillos(f.get("geometry"))
            if not an:
                continue
            clave = f"{capa}:{a.get('CODIGOU')}"
            h = _hash(a.get("CODIGOU"), a.get("LEYENDA"), a.get("ESTADO"), a.get("D_ESTADO"),
                      round(a.get("HECTAGIS") or 0, 1), _redondear(an))
            c = _caja(an)
            if clave in out:
                v = out[clave]
                out[clave] = [_hash(*sorted([v[0], h])), min(v[1], c[0]), min(v[2], c[1]), max(v[3], c[2]), max(v[4], c[3])]
            else:
                out[clave] = [h, *c]
    return out


_EXCLUIR = ("OBJECTID", "SHAPE", "GLOBALID", "FECHA_ACT", "FEC_ACT", "ST_AREA", "ST_LENGTH")


def foto_reservadas() -> dict:
    """{«servicio/capa:OBJECTID»: [hash, oeste, sur, este, norte(, anillos si es enorme)]} de las áreas reservadas."""
    import restricciones as restr
    out: dict = {}
    capas = [(restr.SERVICIO, lid, "1=1") for lid, _, _ in restr.CAPAS] + [restr.FORESTAL]
    for srv, lid, where in capas:
        for f in _descargar(srv, lid, where, "*", 0.002, 300):
            a = f.get("attributes") or {}
            an = _anillos(f.get("geometry"))
            if not an:
                continue
            attrs = sorted((k, v) for k, v in a.items() if not any(x in k.upper() for x in _EXCLUIR))
            red = _redondear(an)
            h = _hash(srv, lid, attrs, red)
            c = _caja(an)
            oid = a.get("OBJECTID") if a.get("OBJECTID") is not None else h
            e = [h, *c]
            if (c[2] - c[0]) * (c[3] - c[1]) > GRANDE:
                e.append(red)
            out[f"{srv}/{lid}:{oid}"] = e
    return out


def catastro_desde(fecha: str) -> list[list[float]]:
    """Primera vez (sin foto anterior): derechos con petitorio o resolución de extinción desde la fecha del censo."""
    ts = f"timestamp '{fecha[:10]} 00:00:00'"
    cajas = []
    for capa in (0, 1):
        for f in _descargar("SERV_CATASTRO_MINERO_WGS84", capa, f"FEC_DENU >= {ts} OR FECHA_RESOL_EXTI >= {ts}",
                            "OBJECTID,CODIGOU", 0.002, 1000):
            an = _anillos(f.get("geometry"))
            if an:
                cajas.append(_caja(an))
    return cajas


# ------------------------------------------------------------------ qué cambió y qué cuadrículas toca
def comparar(viejo: dict, nuevo: dict) -> tuple[list, list, int, int]:
    """→ (cajas, geometrías enormes cambiadas, n nuevos, n quitados). Se compara por HASH (contenido), no por
    OBJECTID: si INGEMMET recarga la capa con otros OBJECTID pero el mismo contenido, no cuenta como cambio."""
    cv = collections.Counter(e[0] for e in viejo.values())
    cn = collections.Counter(e[0] for e in nuevo.values())
    solo_v, solo_n = cv - cn, cn - cv
    cajas, grandes, nn, nq = [], [], 0, 0
    pares: dict = {}
    for lado, foto, solo in (("n", nuevo, solo_n), ("v", viejo, solo_v)):
        for k, e in foto.items():
            if solo.get(e[0], 0) <= 0:
                continue
            solo[e[0]] -= 1
            if lado == "n":
                nn += 1
            else:
                nq += 1
            if len(e) > 5:
                pares.setdefault(k, {})[lado] = e[5]
            else:
                cajas.append(e[1:5])
    for k, par in pares.items():
        grandes.append((par.get("v"), par.get("n")))
    return cajas, grandes, nn, nq


def _celdas_en_caja(o: float, s: float, e: float, n: float) -> set[str]:
    from concesion import celda
    out = set()
    x = -81.5 + math.floor((o + 81.5) / PASO) * PASO
    while x < e:
        y = math.floor(s / PASO) * PASO
        while y < n:
            c = celda(y + PASO / 2, x + PASO / 2)
            if c:
                out.add(c)
            y += PASO
        x += PASO
    return out


def celdas_afectadas(cajas: list, grandes: list) -> set[str]:
    from shapely.geometry import box
    import geocatmin_rmi as g
    out: set[str] = set()
    for o, s, e, n in cajas:
        out |= _celdas_en_caja(o - MARGEN, s - MARGEN, e + MARGEN, n + MARGEN)
    for viejo, nuevo in grandes:   # polígono enorme: solo donde cambió el borde (diferencia simétrica)
        gv = g.esri_a_shapely({"rings": viejo}) if viejo else None
        gn = g.esri_a_shapely({"rings": nuevo}) if nuevo else None
        if gv is not None and gn is not None:
            d = gv.buffer(0).symmetric_difference(gn.buffer(0))
        else:
            d = (gv or gn)
        if d is None or d.is_empty:
            continue
        d = d.buffer(MARGEN)
        o, s, e, n = d.bounds
        for c in _celdas_en_caja(o, s, e, n):
            b = limites(c)
            if box(b["oeste"], b["sur"], b["este"], b["norte"]).intersects(d):
                out.add(c)
    return out


_ALFABETO = "abcdefghijklmnñopqrstuvxyz"


def limites(codigo: str) -> dict:
    """'27k4-NE' → {sur, oeste, norte, este} (= censo_libres.limites; ese script fija COBERTURA_FUENTE al importarlo)."""
    hoja, q25 = codigo.split("-")
    i = 0
    while hoja[i].isdigit():
        i += 1
    fila, letra, n50 = int(hoja[:i]), hoja[i], int(hoja[i + 1:])
    norte = -(fila - 1) * 0.5
    oeste = -81.5 + _ALFABETO.index(letra) * 0.5
    q50 = {1: "NE", 2: "SE", 3: "SO", 4: "NO"}[n50]
    norte -= 0.25 if q50[0] == "S" else 0
    oeste += 0.25 if q50[1] == "E" else 0
    norte -= PASO if q25[0] == "S" else 0
    oeste += PASO if q25[1] == "E" else 0
    return {"sur": norte - PASO, "oeste": oeste, "norte": norte, "este": oeste + PASO}


# ------------------------------------------------------------------ recálculo
def fecha_programada(ahora: datetime) -> datetime | None:
    """Fecha del calendario más reciente que ya llegó (None antes de la primera)."""
    if ahora < PROGRAMA_DESDE:
        return None
    return PROGRAMA_DESDE + timedelta(days=(ahora - PROGRAMA_DESDE).days // PROGRAMA_CADA * PROGRAMA_CADA)


def toca_programado(previo: dict, ahora: datetime, cortada: bool = False) -> tuple[bool, str]:
    """¿Toca actualizar según el calendario? Sí si la corrida anterior se cortó, si quedaron cuadrículas pendientes
    (INGEMMET no respondió) y pasó DIAS_PENDIENTES, o si la última actualización es anterior a la fecha programada más
    reciente (así, si ese día la laptop estuvo apagada o sin internet, se hace en cuanto se pueda)."""
    if cortada:
        return True, "la corrida anterior se cortó a mitad"
    if not previo.get("fecha"):
        return True, "nunca se actualizó"
    ultima = datetime.strptime(previo["fecha"][:16], "%Y-%m-%d %H:%M")
    if previo.get("pendientes") and ahora - ultima >= timedelta(days=DIAS_PENDIENTES):
        return True, f"quedaron {len(previo['pendientes'])} cuadrículas pendientes"
    prog = fecha_programada(ahora)
    if prog and ultima < prog:
        return True, f"actualización programada del {prog:%d/%m/%Y}"
    sig = prog + timedelta(days=PROGRAMA_CADA) if prog else PROGRAMA_DESDE
    return False, f"la última es del {ultima:%d/%m/%Y %H:%M} y la próxima programada es el {sig:%d/%m/%Y}"


def con_bateria() -> bool:
    """True si la laptop está funcionando con batería (Windows: GetSystemPowerStatus; ACLineStatus 0 = sin cargador).
    Si no se puede saber (otro sistema, sin batería), False."""
    try:
        import ctypes

        class _Estado(ctypes.Structure):
            _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                        ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                        ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
        e = _Estado()
        return bool(ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(e))) and e.ACLineStatus == 0
    except (AttributeError, OSError):
        return False


def correr(script: str, *args: str) -> bool:
    log(f"▶ {script} {' '.join(args)}")
    t0 = time.time()
    with open(LOG, "a", encoding="utf-8") as fh:
        r = subprocess.run([sys.executable, str(AQUI / "scripts" / script), *args], cwd=str(AQUI), stdout=fh,
                           stderr=subprocess.STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    log(f"{'✓' if r.returncode == 0 else '✗'} {script} ({(time.time() - t0) / 60:.1f} min)")
    return r.returncode == 0


def _es_ab(x: dict) -> bool:
    return any(x.get(e, {}).get(c, 0) > 0 for e in ("50K", "100K") for c in ("A", "B"))


def materias(afectadas: set[str]) -> int:
    """Catastro del ranking por materia prima: solo las claves «materia|código» de las cuadrículas afectadas."""
    import geocatmin_rmi
    import materias_primas  # noqa: F401  (carga las materias primas del usuario)
    from censo_materias import limites as lim_m
    from libres_materias import resumen
    d = leer("libres_materias.json", {})
    claves = [k for k in d if k.split("|", 1)[-1] in afectadas]
    pend: set[str] = set()
    for i, k in enumerate(claves, 1):
        mat, cod = k.split("|", 1)
        o, s, e, n = lim_m(cod)
        try:
            nueva = resumen(geocatmin_rmi.buscar(mat, [[o, s], [e, s], [e, n], [o, n], [o, s]]))
        except Exception as ex:  # noqa: BLE001
            nueva = {"ok": False, "error": f"{type(ex).__name__}: {str(ex)[:120]}"}
        if nueva.get("ok"):
            d[k] = nueva
        else:                 # sin catastro no se pisa lo que había: se conserva y se reintenta la próxima vez
            pend.add(cod)
            if (d.get(k) or {}).get("ok"):
                d[k] = {**d[k], "desactualizada": True}
            else:
                d[k] = nueva
        if i % 10 == 0:
            log(f"  materias {i}/{len(claves)}")
    if claves:
        escribir("libres_materias.json", d)
    return len(claves), pend


def _sobrevive(v: dict) -> bool:
    """Igual que censo_s2_aws.sobrevivientes() (no se importa: arrastra censo_libres, que fija COBERTURA_FUENTE)."""
    if not v.get("ok") or (v.get("util_pct_celda") or 0) < 1:
        return False
    hu = v.get("ha_util") or {}
    return (hu.get("A", 0) + hu.get("B", 0)) > 0 or (v.get("zonas_100k_A_ha") or 0) > 0


def conservar(respaldo: dict) -> set[str]:
    """Las cuadrículas que no se pudieron recalcular (GEOCATMIN no respondió) recuperan su fila anterior, marcada
    «desactualizada», en vez de quedar sin datos en el ranking. Devuelve las pendientes (se reintentan la próxima vez).
    En censo_tipos solo cuenta como pendiente la que sigue siendo sobreviviente (o cuyo cálculo de libres falló): si la
    nueva revisión dice que ya no sobrevive (p. ej. ahora está toda concesionada), sale del ranking."""
    pend: set[str] = set()
    for nombre in ("censo_libres.json", "censo_tipos.json"):
        viejas = respaldo.get(nombre) or {}
        d = leer(nombre)
        if not d or not viejas:
            continue
        lib = (leer("censo_libres.json", {}) or {}).get("celdas", {}) if nombre == "censo_tipos.json" else {}
        cambio = False
        for k, fila in viejas.items():
            if (d["celdas"].get(k) or {}).get("ok"):
                continue
            if nombre == "censo_tipos.json" and k not in pend and not _sobrevive(lib.get(k) or {}):
                continue
            pend.add(k)
            if fila.get("ok"):
                d["celdas"][k] = {**fila, "desactualizada": True}
                cambio = True
        if cambio:
            escribir(nombre, d)
    return pend


def recalcular(afectadas: set[str], geologia_cambio: bool) -> dict:
    r: dict = {}
    if geologia_cambio:
        correr("censo_silice.py")
        ab = {k for k, v in (leer("censo_silice.json", {}).get("celdas") or {}).items() if _es_ab(v)}
        lib = leer("censo_libres.json", {})
        fuera = [k for k in lib.get("celdas", {}) if k not in ab]
        for k in fuera:       # ya no tienen geología A/B: salen del ranking
            lib["celdas"].pop(k, None)
        if fuera:
            escribir("censo_libres.json", lib)
        r["sin_ab"] = len(fuera)
    respaldo: dict = leer(FILAS, {}) or {}      # (si quedó de una corrida cortada, se suma)
    datos_censo = {n: leer(n) for n in ("censo_libres.json", "censo_tipos.json")}
    for nombre, d in datos_censo.items():
        if d:
            borradas = [k for k in afectadas if k in d.get("celdas", {})]
            viejas = respaldo.setdefault(nombre, {})
            for k in borradas:
                fila = d["celdas"].pop(k)
                if k not in viejas or fila.get("ok"):
                    viejas[k] = fila
            r[nombre.split("_")[1].split(".")[0]] = len(borradas)
    escribir(FILAS, respaldo)                  # primero la copia en disco, después se borran las filas
    for nombre, d in datos_censo.items():
        if d:
            escribir(nombre, d)
    correr("censo_libres.py")
    correr("censo_libres.py")          # reintenta lo que haya fallado por un corte de GEOCATMIN
    correr("censo_tipos.py")
    pend = conservar(respaldo)         # lo que no se pudo: vuelve la fila anterior (antes de descripción y materias)
    FILAS.unlink(missing_ok=True)
    if pend:
        log(f"{len(pend)} cuadrículas no se pudieron recalcular (GEOCATMIN): quedan con sus datos anteriores y se reintentan la próxima vez")
    correr("censo_bosque.py")
    correr("censo_descripcion.py")
    if (DATOS / "biblioteca.sqlite").exists():
        correr("evidencia_biblioteca.py")
        correr("fuentes_catalogo.py", "--solo-biblioteca")   # «Fuentes de información» del servidor de internet
    r["materias"], pend_m = materias(afectadas)
    pend |= pend_m
    r["pendientes"] = sorted(pend)
    if (DATOS / "censo_materias.json").exists():
        correr("censo_materias.py")
    correr("rutas_ranking.py", "--solo-nuevas")
    return r


def errores() -> tuple[int, int]:
    d = (leer("censo_libres.json", {}) or {}).get("celdas", {})
    return sum(1 for v in d.values() if v.get("ok")), sum(1 for v in d.values() if not v.get("ok"))


def publicar(resumen: dict) -> str:
    archivos = [f"backend/datos/{f}" for f in ARCHIVOS_RANKING if (DATOS / f).exists()]
    git = lambda *a, **k: subprocess.run(["git", *a], cwd=str(RAIZ), capture_output=True, text=True, **k)  # noqa: E731
    git("add", "--", *archivos)
    if git("diff", "--cached", "--quiet", "--", *archivos).returncode == 0:
        return "sin cambios que publicar"
    msg = (f"Ranking actualizado ({resumen['fecha'][:10]}): {resumen['celdas_recalculadas']} cuadrículas recalculadas "
           f"(catastro +{resumen['catastro'].get('nuevos', 0)}/−{resumen['catastro'].get('quitados', 0)}, áreas reservadas "
           f"+{resumen['reservadas'].get('nuevos', 0)}/−{resumen['reservadas'].get('quitados', 0)}"
           + (f", geología +{resumen['geologia'].get('nuevos', 0)}/−{resumen['geologia'].get('quitados', 0)}" if resumen["geologia"].get("revisada") else "")
           + ") · actualización automática")
    c = git("commit", "-m", msg, "--", *archivos)
    if c.returncode != 0:
        return f"no se pudo hacer el commit: {(c.stderr or c.stdout)[-300:]}"
    p = git("push", timeout=600)
    return "publicado en GitHub (Render se actualiza en unos minutos)" if p.returncode == 0 else f"commit hecho, push falló: {p.stderr[-300:]}"


# ------------------------------------------------------------------ principal
def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    os.environ.setdefault("COBERTURA_FUENTE", "worldcover")   # igual que los censos (solo al correrlo, no al importarlo)
    ap = argparse.ArgumentParser()
    ap.add_argument("--publicar", action="store_true")
    ap.add_argument("--geologia", action="store_true")
    ap.add_argument("--solo-revisar", action="store_true")
    ap.add_argument("--si-toca", type=float, default=0)
    ap.add_argument("--programado", action="store_true")
    a = ap.parse_args()
    previo = leer(ESTADO, {}) or {}
    if a.programado:
        toca, motivo = toca_programado(previo, datetime.now(), FILAS.exists())
        print(("Toca: " if toca else "Todavía no toca: ") + motivo + ".", flush=True)
        if not toca:
            return 0
        if con_bateria():
            print("La laptop está con batería: se actualizará cuando esté enchufada.", flush=True)
            return 0
    if a.si_toca and previo.get("fecha"):
        dias = min(a.si_toca, DIAS_PENDIENTES) if previo.get("pendientes") else a.si_toca
        if datetime.now() - datetime.strptime(previo["fecha"][:16], "%Y-%m-%d %H:%M") < timedelta(days=dias):
            print(f"La última actualización es del {previo['fecha']}: todavía no toca.")
            return 0
    if CERROJO.exists() and time.time() - CERROJO.stat().st_mtime < 6 * 3600:
        print("Ya hay una actualización en curso (datos/actualizacion_ranking.lock).")
        return 0
    CERROJO.write_text(str(os.getpid()), encoding="utf-8")
    t0 = time.time()
    try:
        log("=== actualización incremental del ranking")
        cortadas: set[str] = set()
        if FILAS.exists():      # la corrida anterior se cortó a mitad: se recuperan sus filas antes de nada
            cortadas = conservar(leer(FILAS, {}) or {})
            log(f"la corrida anterior se cortó: {len(cortadas)} cuadrículas recuperan sus datos anteriores y se reintentan")
        # 1. catastro
        cajas, grandes = [], []
        cat = {"nuevos": 0, "quitados": 0}
        foto_c = foto_catastro()
        viejo = leer(FOTO_CAT)
        if viejo:
            cj, gr, cat["nuevos"], cat["quitados"] = comparar(viejo, foto_c)
            cajas += cj
            grandes += gr
        else:
            # fecha del censo completo (NO la de censo_libres.json, que cambia cada vez que se escribe)
            desde = (previo.get("censo_inicial") or (leer("censo_silice.json", {}) or {}).get("actualizado") or "2026-11-29")[:10]
            cj = catastro_desde(desde)
            cajas += cj
            cat.update(base=True, desde=desde, nuevos=len(cj))
        log(f"catastro: {len(foto_c)} derechos · {cat['nuevos']} nuevos o cambiados · {cat['quitados']} quitados o cambiados"
            + (f" (primera vez: petitorios y extinciones desde el {cat['desde']})" if cat.get("base") else ""))
        # 2. áreas reservadas
        res = {"nuevos": 0, "quitados": 0}
        foto_r = foto_reservadas()
        viejo = leer(FOTO_RES)
        if viejo:
            cj, gr, res["nuevos"], res["quitados"] = comparar(viejo, foto_r)
            cajas += cj
            grandes += gr
        else:
            res["base"] = True
        log(f"áreas reservadas: {len(foto_r)} polígonos · {res['nuevos']} nuevos o cambiados · {res['quitados']} quitados o cambiados"
            + (" (primera vez: solo se toma la foto)" if res.get("base") else ""))
        # 3. geología
        geo = {"revisada": False}
        import geologia_local as gl
        ult = (previo.get("geologia") or {}).get("fecha")
        toca_geo = a.geologia or not ult or datetime.now() - datetime.strptime(ult, "%Y-%m-%d") >= timedelta(days=DIAS_GEOLOGIA)
        if toca_geo and gl.disponible("50K") and not a.solo_revisar:
            try:
                for esc in ("100K", "50K"):
                    s = gl.sincronizar(esc, aviso=log)
                    geo[esc] = {"nuevos": s["nuevos"], "quitados": s["quitados"]}
                    cajas += s["cajas"]
                geo.update(revisada=True, fecha=time.strftime("%Y-%m-%d"),
                           nuevos=sum(geo[e]["nuevos"] for e in ("50K", "100K")),
                           quitados=sum(geo[e]["quitados"] for e in ("50K", "100K")))
            except Exception as ex:  # noqa: BLE001
                log(f"geología no revisada: {ex}")
                geo["error"] = str(ex)[:200]
        elif ult:
            geo["fecha"] = ult
        geo_cambio = bool(geo.get("nuevos") or geo.get("quitados"))
        # 3b. índice de documentos (antes de recalcular: la evidencia de los boletines usa sus áreas). Si una capa no
        # responde en ningún servidor, conserva sus documentos anteriores (fuentes.bajar_catalogo)
        try:
            gen = (leer("fuentes_catalogo.json", {}) or {}).get("generado") or ""
            toca_fuentes = not gen or datetime.now() - datetime.strptime(gen[:10], "%Y-%m-%d") >= timedelta(days=DIAS_FUENTES)
        except ValueError:
            toca_fuentes = True
        if toca_fuentes and not a.solo_revisar:
            correr("fuentes_catalogo.py")
        # 4. cuadrículas afectadas (solo las que están en algún censo, o las nuevas A/B si cambió la geología)
        afect = celdas_afectadas(cajas, grandes)
        universo = set((leer("censo_libres.json", {}) or {}).get("celdas", {})) | set((leer("censo_tipos.json", {}) or {}).get("celdas", {}))
        universo |= {k.split("|", 1)[-1] for k in (leer("libres_materias.json", {}) or {})}
        en_censo = afect & universo
        pend_prev = (set(previo.get("pendientes") or []) | cortadas) & universo
        log(f"cuadrículas que tocan algo que cambió: {len(afect)} · en el ranking: {len(en_censo)}"
            + (f" · pendientes de la vez anterior: {len(pend_prev)}" if pend_prev else ""))
        en_censo |= pend_prev
        if a.solo_revisar:
            print(json.dumps({"catastro": cat, "reservadas": res, "celdas": sorted(en_censo)[:50]}, ensure_ascii=False))
            return 0
        ok0, err0 = errores()
        detalle = recalcular(en_censo, geo_cambio) if (en_censo or geo_cambio) else {}
        ok1, err1 = errores()
        # las fotos se guardan al final: si algo se cortó, la próxima vez se vuelve a comparar con la anterior
        escribir(FOTO_CAT, foto_c)
        escribir(FOTO_RES, foto_r)
        resumen = {"fecha": time.strftime("%Y-%m-%d %H:%M"), "duracion_min": round((time.time() - t0) / 60, 1),
                   "catastro": cat, "reservadas": res, "geologia": geo, "celdas_afectadas": len(afect),
                   "celdas_recalculadas": len(en_censo) - len(detalle.get("pendientes") or []),
                   "pendientes": detalle.pop("pendientes", []) if detalle else [], "detalle": detalle, "con_error": err1,
                   "censo_inicial": ((leer("censo_silice.json", {}) or {}).get("actualizado") or "")[:10] or None}
        hist = (previo.get("historial") or [])[-19:] + [{k: resumen[k] for k in ("fecha", "celdas_recalculadas", "duracion_min")}]
        resumen["historial"] = hist
        escribir(ESTADO, resumen)
        log(f"listo en {resumen['duracion_min']} min: {resumen['celdas_recalculadas']} cuadrículas recalculadas · "
            f"{len(resumen['pendientes'])} pendientes (con sus datos anteriores) · {err1} con error (antes {err0})")
        if a.publicar:
            if err1 > err0 + 5 or ok1 < ok0 * 0.99:
                log("NO se publica: quedaron más cuadrículas con error que antes (¿GEOCATMIN cayó?). Se reintentan la próxima vez.")
            else:
                log(publicar(resumen))
        return 0
    finally:
        CERROJO.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
