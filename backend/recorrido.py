"""RECORRIDO DE CAMPO (02/01/2027, pedido del usuario: «un botón de inicio y uno de finalizar; que se grabe el recorrido;
en el punto donde estoy, poner una foto o un video; al final un video y una lámina aparte»; «en los lugares no habrá
señal»: todo se graba en el celular y la lámina se arma aquí cuando vuelva a haber internet).

La app manda el recorrido DENTRO de la petición de la lámina: tramos del GPS [[lon, lat, t_ms, alt, prec], …] y las
marcas (fotos y videos) con coordenadas, altitud del GPS, precisión, hora y rumbo de la brújula (magnético) en el momento
de la toma. Son datos del geólogo: viven en su celular y solo viajan en esta petición (no se guardan en el servidor).

  · `validar`      limpia lo que llega (solo puntos dentro del Perú; máx. MAX_PUNTOS y MAX_MARCAS).
  · `estadisticas` km, duración, pausas, altitudes y desnivel (con histéresis: la altitud del GPS oscila).
  · `dibujar`      el camino, inicio (I), fin (F) y las fotos/videos numerados con una flecha hacia donde apuntaba la
                   cámara; los números no se tapan (el que choca se corre y queda unido a su punto con una línea).
  · `fotos_paginas` hojas A4 con el cuadro de coordenadas y las fotos de dos en dos con su pie.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from PIL import ImageDraw
from pyproj import Geod, Transformer

PERU = timezone(timedelta(hours=-5))          # el Perú no cambia de hora en el año
_GEOD = Geod(ellps="WGS84")
MAX_PUNTOS = 60_000
MAX_MARCAS = 80
LADO_MIN = 0.006                              # ° (~650 m): un recorrido corto no deja la lámina a 1:500
UMBRAL_DESNIVEL = 5.0                         # m: subidas y bajadas más chicas son ruido del GPS
MAX_FILAS_LAMINA = 6                          # fotos/videos con sus coordenadas en el recuadro DATOS de la lámina

COLOR_TRAZO = (255, 51, 133)
COLOR_PAUSA = (156, 163, 175)
COLOR_INICIO = (21, 128, 61)
COLOR_FIN = (185, 28, 28)
COLOR_FOTO = (37, 99, 235)
COLOR_VIDEO = (124, 58, 237)
BLANCO = (255, 255, 255, 255)
NEGRO = (17, 17, 17, 255)
NBSP = "\u00a0"

RUMBOS = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO")
_TRANSF: dict[int, Transformer] = {}


def cardinal(r: float) -> str:
    """125 → «SE» (rosa de 16 rumbos)."""
    return RUMBOS[int(((r % 360) + 11.25) // 22.5) % 16]


def _f(v, lo: float | None = None, hi: float | None = None) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x) or (lo is not None and x < lo) or (hi is not None and x > hi):
        return None
    return x


def en_peru(lat: float, lon: float) -> bool:
    return -19.5 <= lat <= 0.5 and -82.0 <= lon <= -68.0


def validar(rec) -> dict:
    """Recorrido limpio: {nombre, nota, inicio, fin, pausa_seg, tramos [[(lon, lat, t, alt, prec)…]…], marcas […]}.
    ValueError si no trae ningún punto dentro del Perú o trae demasiados."""
    if not isinstance(rec, dict):
        raise ValueError("Falta el recorrido.")
    tramos: list[list[tuple]] = []
    total = 0
    for tr in rec.get("tramos") or []:
        pts = []
        for q in tr or []:
            if not isinstance(q, (list, tuple)) or len(q) < 2:
                continue
            lon, lat = _f(q[0], -180, 180), _f(q[1], -90, 90)
            if lon is None or lat is None or not en_peru(lat, lon):
                continue
            t = _f(q[2]) if len(q) > 2 else None
            alt = _f(q[3], -500, 7500) if len(q) > 3 else None
            prec = _f(q[4], 0, 100_000) if len(q) > 4 else None
            pts.append((lon, lat, t, alt, prec))
        total += len(pts)
        if total > MAX_PUNTOS:
            raise ValueError(f"El recorrido tiene demasiados puntos GPS (máx. {MAX_PUNTOS:,}).".replace(",", " "))
        if pts:
            tramos.append(pts)
    marcas = []
    for k, m in enumerate((rec.get("marcas") or [])[:MAX_MARCAS]):
        if not isinstance(m, dict):
            continue
        lat, lon = _f(m.get("lat"), -90, 90), _f(m.get("lon"), -180, 180)
        if lat is None or lon is None or not en_peru(lat, lon):
            continue
        rumbo = _f(m.get("rumbo"), -720, 720)
        img = m.get("img")
        marcas.append({
            "n": int(_f(m.get("n"), 1, 9999) or (k + 1)),
            "tipo": "video" if m.get("tipo") == "video" else "foto",
            "lat": lat, "lon": lon,
            "t": _f(m.get("t")),
            "alt": _f(m.get("alt"), -500, 7500),
            "prec": _f(m.get("prec"), 0, 100_000),
            "rumbo": (rumbo % 360) if rumbo is not None else None,
            "inclin": _f(m.get("inclin"), -90, 90),
            "ubic": str(m.get("ubic") or "gps")[:12],
            "nota": " ".join(str(m.get("nota") or "").split())[:300],
            "archivo": str(m.get("archivo") or "")[:80],
            "dur": _f(m.get("dur"), 0, 36_000),
            "img": img if isinstance(img, str) and img.startswith("data:image/") else None,
        })
    marcas.sort(key=lambda m: m["n"])
    if not tramos and not marcas:
        raise ValueError("El recorrido no tiene puntos GPS dentro del Perú.")
    return {
        "nombre": " ".join(str(rec.get("nombre") or "").split())[:80] or "Recorrido",
        "nota": " ".join(str(rec.get("nota") or "").split())[:600],
        "inicio": _f(rec.get("inicio")), "fin": _f(rec.get("fin")),
        "pausa_seg": _f(rec.get("pausa_seg"), 0) or 0.0,
        "tramos": tramos, "marcas": marcas,
    }


def extension(rec: dict) -> tuple[float, float, float, float]:
    """(oeste, sur, este, norte) del camino y las marcas, con un lado mínimo de LADO_MIN."""
    xs = [q[0] for tr in rec["tramos"] for q in tr] + [m["lon"] for m in rec["marcas"]]
    ys = [q[1] for tr in rec["tramos"] for q in tr] + [m["lat"] for m in rec["marcas"]]
    o, e, s, n = min(xs), max(xs), min(ys), max(ys)
    if e - o < LADO_MIN:
        c = (o + e) / 2
        o, e = c - LADO_MIN / 2, c + LADO_MIN / 2
    if n - s < LADO_MIN:
        c = (s + n) / 2
        s, n = c - LADO_MIN / 2, c + LADO_MIN / 2
    return o, s, e, n


def centro(rec: dict) -> tuple[float, float]:
    o, s, e, n = extension(rec)
    return (s + n) / 2, (o + e) / 2


def estadisticas(rec: dict) -> dict:
    km, n_pts, alts, precs = 0.0, 0, [], []
    sube = baja = 0.0
    for tr in rec["tramos"]:
        n_pts += len(tr)
        if len(tr) >= 2:
            km += _GEOD.line_length([q[0] for q in tr], [q[1] for q in tr]) / 1000
        ref = None
        for q in tr:
            if q[4] is not None:
                precs.append(q[4])
            a = q[3]
            if a is None:
                continue
            alts.append(a)
            if ref is None:
                ref = a
            elif a - ref >= UMBRAL_DESNIVEL:
                sube += a - ref
                ref = a
            elif ref - a >= UMBRAL_DESNIVEL:
                baja += ref - a
                ref = a
    tiempos = [q[2] for tr in rec["tramos"] for q in tr if q[2]] + [m["t"] for m in rec["marcas"] if m["t"]]
    ini = rec.get("inicio") or (min(tiempos) if tiempos else None)
    fin = rec.get("fin") or (max(tiempos) if tiempos else None)
    total = (fin - ini) / 1000 if ini and fin and fin >= ini else None
    pausa = float(rec.get("pausa_seg") or 0)
    grabado = max(0.0, total - pausa) if total is not None else None
    return {
        "km": km, "n_puntos": n_pts,
        "alt_min": min(alts) if alts else None, "alt_max": max(alts) if alts else None,
        "sube": sube, "baja": baja,
        "prec_media": sum(precs) / len(precs) if precs else None,
        "inicio": ini, "fin": fin, "total_seg": total, "pausa_seg": pausa, "grabado_seg": grabado,
        "vel_kmh": km / (grabado / 3600) if grabado and grabado >= 120 and km > 0 else None,
        "fotos": sum(1 for m in rec["marcas"] if m["tipo"] == "foto"),
        "videos": sum(1 for m in rec["marcas"] if m["tipo"] == "video"),
    }


# ------------------------------------------------------------------ textos
def fecha_hora(ms: float | None, formato: str = "%d/%m/%Y %H:%M") -> str:
    if not ms:
        return "—"
    return datetime.fromtimestamp(ms / 1000, PERU).strftime(formato)


def duracion(seg: float | None) -> str:
    if seg is None:
        return "—"
    seg = int(round(seg))
    h, r = divmod(seg, 3600)
    m = r // 60
    if h:
        return f"{h}{NBSP}h {m:02d}{NBSP}min"
    return f"{m}{NBSP}min" if m else f"{seg}{NBSP}s"


def miles(v: float) -> str:
    return f"{v:,.0f}".replace(",", NBSP)


def decimal(v: float, d: int = 1) -> str:
    return f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", NBSP)


def utm(lat: float, lon: float, zona: int | None = None) -> tuple[int, float, float]:
    zona = int(zona or (int((lon + 180) // 6) + 1))
    t = _TRANSF.get(zona)
    if t is None:
        t = _TRANSF[zona] = Transformer.from_crs(4326, 32700 + zona, always_xy=True)
    e, n = t.transform(lon, lat)
    return zona, e, n


def utm_txt(lat: float, lon: float, zona: int | None = None) -> str:
    """«UTM 18 S 349551 E 8553516 N»: sin separador de miles, como el formulario de INGEMMET."""
    z, e, n = utm(lat, lon, zona)
    return f"UTM {z}{NBSP}S {round(e)}{NBSP}E {round(n)}{NBSP}N"


def rumbo_txt(m: dict) -> str:
    return f"{round(m['rumbo']) % 360}°{NBSP}{cardinal(m['rumbo'])}" if m.get("rumbo") is not None else "sin brújula"


def rumbo_frase(m: dict) -> str:
    """«rumbo 135° SE» o «sin brújula»."""
    return f"rumbo {rumbo_txt(m)}" if m.get("rumbo") is not None else "sin brújula"


def tipo_txt(m: dict) -> str:
    return "Video" if m["tipo"] == "video" else "Foto"


def _ubic_txt(m: dict) -> str:
    return {"ultima": " (última posición del GPS)", "pendiente": " (posición tomada después)",
            "interpolada": " (entre dos puntos del GPS)"}.get(m.get("ubic") or "", "")


def detalle_marca(m: dict, zona: int | None = None) -> str:
    """Coordenadas, altitud, precisión y nota de una foto o video (una línea larga)."""
    partes = [f"{m['lat']:.5f}, {m['lon']:.5f}", utm_txt(m["lat"], m["lon"], zona)]
    if m.get("alt") is not None:
        partes.append(f"alt. GPS {miles(m['alt'])}{NBSP}m")
    if m.get("prec") is not None:
        partes.append(f"±{miles(m['prec'])}{NBSP}m{_ubic_txt(m)}")
    if m.get("nota"):
        partes.append(m["nota"])
    return " · ".join(partes)


# ------------------------------------------------------------------ lámina
def leyenda(rec: dict, pausas: bool) -> list[dict]:
    from laminas import _hexc
    ley = [{"color": _hexc(COLOR_TRAZO), "forma": "linea", "texto": "Recorrido grabado con el GPS del celular"}]
    if pausas:
        ley.append({"color": _hexc(COLOR_PAUSA), "forma": "punteada", "texto": "Tramo sin grabar (pausa)"})
    ley += [{"color": _hexc(COLOR_INICIO), "forma": "circulo", "simbolo": "I", "texto": "Inicio del recorrido"},
            {"color": _hexc(COLOR_FIN), "forma": "circulo", "simbolo": "F", "texto": "Fin del recorrido"}]
    if any(m["tipo"] == "foto" for m in rec["marcas"]):
        ley.append({"color": _hexc(COLOR_FOTO), "forma": "marca", "simbolo": "1",
                    "texto": "Foto N.º · la flecha apunta hacia donde miraba la cámara (brújula, norte magnético)"})
    if any(m["tipo"] == "video" for m in rec["marcas"]):
        ley.append({"color": _hexc(COLOR_VIDEO), "forma": "marca", "simbolo": "2",
                    "texto": "Video N.º · la flecha apunta hacia donde miraba la cámara al empezar"})
    return ley


def datos_lamina(rec: dict, zona: int | None = None) -> list[list]:
    est = estadisticas(rec)
    filas: list[list] = []
    d_ini, d_fin = fecha_hora(est["inicio"], "%d/%m/%Y"), fecha_hora(est["fin"], "%d/%m/%Y")
    filas.append(["Fecha", d_ini if d_ini == d_fin else f"{d_ini} – {d_fin}"])
    filas.append(["Hora (Perú)", f"{fecha_hora(est['inicio'], '%H:%M')} – {fecha_hora(est['fin'], '%H:%M')}"])
    dur = duracion(est["grabado_seg"])            # lo mismo que muestra la app («Tiempo»)
    if est["pausa_seg"] >= 60:
        dur += f" (+ {duracion(est['pausa_seg'])} en pausa)"
    filas.append(["Tiempo grabando", dur])
    filas.append(["Distancia recorrida", f"{decimal(est['km'], 2 if est['km'] < 10 else 1)}{NBSP}km"])
    if est["vel_kmh"]:
        filas.append(["Velocidad media", f"{decimal(est['vel_kmh'])}{NBSP}km/h"])
    if est["alt_min"] is not None:
        filas.append(["Altitud del GPS", f"{miles(est['alt_min'])} – {miles(est['alt_max'])}{NBSP}m"])
        filas.append(["Desnivel acumulado", f"+{miles(est['sube'])}{NBSP}m · −{miles(est['baja'])}{NBSP}m"])
    pts = miles(est["n_puntos"])
    if est["prec_media"] is not None:
        pts += f" · precisión media ±{miles(est['prec_media'])}{NBSP}m"
    filas.append(["Puntos GPS", pts])
    filas.append(["Fotos · videos", f"{est['fotos']} · {est['videos']}"])
    ms = rec["marcas"]
    for m in ms[:MAX_FILAS_LAMINA]:
        filas.append([f"N.º {m['n']} · {tipo_txt(m)} · {fecha_hora(m['t'], '%H:%M')} · {rumbo_frase(m)}",
                      detalle_marca(m, zona), "lista"])
    if len(ms) > MAX_FILAS_LAMINA:
        filas.append(["Más fotos y videos", f"{len(ms) - MAX_FILAS_LAMINA} más: ver las hojas «Fotos y videos del recorrido»"])
    return filas


def _punta(x: float, y: float, rumbo: float, r: float, largo: float) -> list[tuple]:
    """Triángulo que sale del círculo hacia el rumbo (en la lámina el norte va arriba)."""
    a = math.radians(rumbo)
    ux, uy = math.sin(a), -math.cos(a)
    vx, vy = -uy, ux
    base = r * 0.55
    return [(x + ux * (r + largo), y + uy * (r + largo)),
            (x + ux * r * 0.55 + vx * base, y + uy * r * 0.55 + vy * base),
            (x + ux * r * 0.55 - vx * base, y + uy * r * 0.55 - vy * base)]


def _colocar(x: float, y: float, puestos: list[tuple], r: float, W: int, H: int) -> tuple[float, float, bool]:
    """Sitio libre para un círculo de radio r cerca de (x, y): el mismo punto o, si tapa otro, en anillos alrededor."""
    def libre(px, py):
        return (r + 3 <= px <= W - r - 3 and r + 3 <= py <= H - r - 3
                and all((px - qx) ** 2 + (py - qy) ** 2 >= (2 * r + 8) ** 2 for qx, qy in puestos))
    if libre(x, y):
        return x, y, False
    for k_r, radio in enumerate(range(int(2 * r + 14), int(10 * r), int(r))):
        for k in range(12):
            a = math.radians(k * 30 - 90 + (15 if k_r % 2 else 0))
            px, py = x + radio * math.cos(a), y + radio * math.sin(a)
            if libre(px, py):
                return px, py, True
    return x, y, False


def _guiones(d: ImageDraw.ImageDraw, a: tuple, b: tuple, color, ancho: int, trazo: int = 14, hueco: int = 10):
    (x1, y1), (x2, y2) = a, b
    largo = math.hypot(x2 - x1, y2 - y1)
    k = 0.0
    while k < largo:
        t0, t1 = k / largo, min(k + trazo, largo) / largo
        d.line([(x1 + (x2 - x1) * t0, y1 + (y2 - y1) * t0), (x1 + (x2 - x1) * t1, y1 + (y2 - y1) * t1)],
               fill=color, width=ancho)
        k += trazo + hueco


def dibujar(d: ImageDraw.ImageDraw, mr, rec: dict, fuente) -> bool:
    """Dibuja el recorrido en el mapa de la lámina (imagen RGBA del marco `mr`). Devuelve si hubo tramos sin grabar."""
    W, H = mr.W, mr.H
    px = [[mr.geo_px(q[0], q[1]) for q in tr] for tr in rec["tramos"]]
    # pausas: del fin de un tramo al inicio del siguiente, punteado gris (si hay más de ~30 m)
    pausas = False
    for k in range(1, len(rec["tramos"])):
        a, b = rec["tramos"][k - 1][-1], rec["tramos"][k][0]
        if _GEOD.inv(a[0], a[1], b[0], b[1])[2] > 30:
            pausas = True
            _guiones(d, px[k - 1][-1], px[k][0], BLANCO, 7)
            _guiones(d, px[k - 1][-1], px[k][0], COLOR_PAUSA + (255,), 4)
    for pts in px:
        if len(pts) >= 2:
            d.line(pts, fill=BLANCO, width=11, joint="curve")
    for pts in px:
        if len(pts) >= 2:
            d.line(pts, fill=COLOR_TRAZO + (255,), width=6, joint="curve")
        elif pts:
            x, y = pts[0]
            d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=COLOR_TRAZO + (255,), outline=BLANCO, width=2)
    # sentido de avance: una punta de flecha cada ~240 px de camino
    for pts in px:
        rec_ = 0.0
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            seg = math.hypot(x2 - x1, y2 - y1)
            if seg < 1e-6:
                continue
            rec_ += seg
            if rec_ >= 240:
                rec_ = 0.0
                ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
                cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
                tri = [(cx + ux * 9, cy + uy * 9), (cx - ux * 6 - uy * 7, cy - uy * 6 + ux * 7),
                       (cx - ux * 6 + uy * 7, cy - uy * 6 - ux * 7)]
                d.polygon(tri, fill=BLANCO)
    puestos: list[tuple] = []
    r = 16
    todos = [p for pts in px for p in pts]
    if todos:
        for (x, y), color, letra in ((todos[0], COLOR_INICIO, "I"), (todos[-1], COLOR_FIN, "F")):
            x, y, _ = _colocar(x, y, puestos, r, W, H)
            puestos.append((x, y))
            d.ellipse([x - r - 2, y - r - 2, x + r + 2, y + r + 2], fill=NEGRO)
            d.ellipse([x - r, y - r, x + r, y + r], fill=color + (255,), outline=BLANCO, width=3)
            d.text((x, y), letra, font=fuente, fill=BLANCO, anchor="mm")
    colocadas = []
    for m in rec["marcas"]:
        x0, y0 = mr.geo_px(m["lon"], m["lat"])
        if not (-50 <= x0 <= W + 50 and -50 <= y0 <= H + 50):
            continue
        x, y, movido = _colocar(x0, y0, puestos, r, W, H)
        puestos.append((x, y))
        colocadas.append((m, x0, y0, x, y, movido))
    # primero las líneas guía de los que se corrieron (debajo de todos los círculos: no tapan otro número)
    for m, x0, y0, x, y, movido in colocadas:
        if movido:
            color = (COLOR_VIDEO if m["tipo"] == "video" else COLOR_FOTO) + (255,)
            d.line([(x0, y0), (x, y)], fill=BLANCO, width=4)
            d.line([(x0, y0), (x, y)], fill=NEGRO, width=2)
            d.ellipse([x0 - 5, y0 - 5, x0 + 5, y0 + 5], fill=color, outline=BLANCO, width=2)
    for m, x0, y0, x, y, movido in colocadas:
        color = (COLOR_VIDEO if m["tipo"] == "video" else COLOR_FOTO) + (255,)
        if m.get("rumbo") is not None:
            d.polygon(_punta(x, y, m["rumbo"], r + 2, 17), fill=BLANCO)
            d.polygon(_punta(x, y, m["rumbo"], r, 14), fill=color)
        d.ellipse([x - r - 2, y - r - 2, x + r + 2, y + r + 2], fill=NEGRO)
        d.ellipse([x - r, y - r, x + r, y + r], fill=color, outline=BLANCO, width=3)
        d.text((x, y), str(m["n"]), font=fuente, fill=BLANCO, anchor="mm")
    return pausas


# ------------------------------------------------------------------ hojas de fotos
def _pie(m: dict, zona: int | None) -> str:
    cab = f"N.º {m['n']} · {tipo_txt(m)}{' (fotograma)' if m['tipo'] == 'video' else ''} · {fecha_hora(m['t'])} · {rumbo_frase(m)}"
    return f"{cab}. {detalle_marca(m, zona)}"


def fotos_paginas(p: dict) -> bytes:
    """Hojas A4 «Fotos y videos del recorrido»: datos, cuadro de coordenadas y las fotos de dos en dos (con su pie)."""
    import laminas as L
    rec = validar(p.get("recorrido"))
    est = estadisticas(rec)
    lat_c, lon_c = centro(rec)
    zona = int((lon_c + 180) // 6) + 1
    lug = L.lugar(lat_c, lon_c)
    lugar_txt = f"{lug['provincia']}, {lug['departamento']}" if lug.get("provincia", "—") != "—" else lug.get("departamento", "")
    ms = rec["marcas"]
    secciones: list[dict] = []
    datos = [[k, v] for k, v, *_ in datos_lamina(rec, zona) if not _]
    intro = [f"Recorrido «{rec['nombre']}» grabado con el GPS del celular ({lugar_txt}). Las fotos y los videos se "
             "ubicaron con el GPS en el momento de la toma y llevan el rumbo de la brújula del celular: hacia dónde "
             "apuntaba la cámara."]
    if rec["nota"]:
        intro.append(rec["nota"])
    secciones.append({"titulo": "Datos del recorrido", "parrafos": intro, "datos": datos})
    if ms:
        filas = []
        for m in ms:
            z, e, n = utm(m["lat"], m["lon"], zona)
            filas.append([str(m["n"]), tipo_txt(m), fecha_hora(m["t"], "%H:%M"), f"{m['lat']:.5f}, {m['lon']:.5f}",
                          f"{round(e)} · {round(n)}", "—" if m["alt"] is None else miles(m["alt"]),
                          rumbo_txt(m), m["nota"] or "—"])
        secciones.append({"titulo": "Fotos y videos georreferenciados", "tabla": {
            "cab": ["N.º", "Tipo", "Hora", "Latitud, longitud", f"UTM {zona} S (E · N)", "Alt. (m)", "Rumbo", "Nota"],
            "filas": filas, "anchos": [0.06, 0.08, 0.08, 0.2, 0.19, 0.08, 0.1, 0.21], "compacta": True,
            "nota": "Coordenadas WGS 84 del GPS del celular en el momento de la toma. Rumbo = hacia dónde apuntaba la "
                    "cámara según la brújula del celular (norte magnético)."}})
        con_img = [m for m in ms if m.get("img")]
        for i in range(0, len(con_img), 2):
            ims = []
            for m in con_img[i:i + 2]:
                try:
                    ims.append({"img": L._png_de(m["img"]).convert("RGB"), "pie": _pie(m, zona)})
                except Exception:  # noqa: BLE001  (una imagen rota no impide las demás)
                    continue
            if ims:     # una sola en la fila: no más grande que las de a dos
                secciones.append({"titulo": "Fotos y videos" if i == 0 else "", "imagenes": ims,
                                  "alto_img": 560 if len(ims) > 1 else 400})
    secciones.append({"titulo": "Cómo leer estos datos", "vinetas": [
        "Coordenadas|WGS 84 en grados decimales y UTM (zona sur), tomadas del GPS del celular; el GPS funciona sin "
        "señal de telefonía.",
        "Precisión|radio aproximado (±) que informa el GPS en cada toma; bajo árboles, quebradas profundas o junto a "
        "paredes de roca empeora.",
        "Rumbo|hacia dónde apuntaba la cámara según la brújula del celular, en grados desde el norte MAGNÉTICO "
        "(0° N, 90° E, 180° S, 270° O). En las fotos se mide al tocar «Foto»; en los videos, al empezar a grabar.",
        "Altitud|la del GPS (referencial, ±10–30 m): para cotas precisas, usar el relieve (DEM) o un GPS diferencial.",
    ]})
    q = {**p, "titulo": "Fotos y videos del recorrido", "subtitulo": f"{rec['nombre']} · {fecha_hora(est['inicio'], '%d/%m/%Y')}",
         "cornisa": "REGISTRO DE RECORRIDO DE CAMPO", "_lugar": lugar_txt, "secciones": secciones, "capitulo": {},
         "_sin_numero": True, "celda": None}
    hojas = L.hojas_y_texto(L.pagina_texto(q))
    n = len(hojas)
    imgs, anots = [], []
    for k, (im, tr) in enumerate(hojas):
        tr = tr if tr is not None else []
        imgs.append(L.estampar_numero(im, f"Hoja {k + 1} de {n}", tr))
        anots.append(tr)
    return L.png_con_texto(imgs, anots)
