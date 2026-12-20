"""Visor 3D de UNA concesión (19/12/2026, pedido del usuario: «un visor 3D de una concesión para ver cómo se ven las
capas geológicas; agregar NDVI, ferruginosas…; solo esa concesión para que no esté sobrecargado; usar curvas de nivel»).

Devuelve, para el recuadro de la concesión + un margen, todo en la MISMA grilla lineal lat/lon (EPSG:4326):
- `z`: cotas del Copernicus DEM 30 m (relieve.dem), reducidas a ≤ LADO_MAX por lado → malla 3D en el navegador.
- texturas (PNG en data URL): satélite (Esri World Imagery), geología 1:50 000 (o 1:100 000 sin 50K) de GEOCATMIN,
  estructuras (fallas y pliegues de GEOCATMIN + rumbo y buzamiento girados) y curvas de nivel.
Los índices Sentinel-2 (NDVI, BSI, ferruginosas, arcillas) NO se piden aquí: la app los recorta de los análisis ya
guardados de las cuadrículas que toca la concesión (sin gastar créditos).
"""
from __future__ import annotations

import base64
import math
from io import BytesIO

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter
from shapely.geometry import shape

import geocatmin_rmi as g
import relieve

LADO_MAX = 180          # vértices por lado de la malla
TEX = 1600              # lado mayor de las texturas (px)
MARGEN = 0.15           # margen alrededor de la concesión (fracción del lado mayor)
MAX_GRADOS = 0.35       # recuadro máximo (~38 km): un derecho minero tiene a lo más 10 000 ha (10 km × 10 km)
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services"


def _url(img: Image.Image, fmt: str = "PNG") -> str:
    b = BytesIO()
    if fmt == "JPEG":
        img.convert("RGB").save(b, "JPEG", quality=82)
    else:
        img.save(b, "PNG", optimize=True)
    return f"data:image/{fmt.lower()};base64," + base64.b64encode(b.getvalue()).decode()


def _exportar(url: str, caja: tuple, tam: tuple[int, int], sesion=None, **extra) -> Image.Image | None:
    """Export de un MapServer en EPSG:4326 (bbox con 6 decimales: en grados .2f no sirve)."""
    o, s, e, n = caja
    try:
        r = (sesion or g._SES).get(url, params={
            "bbox": f"{o:.6f},{s:.6f},{e:.6f},{n:.6f}", "bboxSR": 4326, "imageSR": 4326,
            "size": f"{tam[0]},{tam[1]}", "format": "png32", "transparent": "true", "dpi": 96, "f": "image", **extra,
        }, timeout=60)
        r.raise_for_status()
        if not r.headers.get("Content-Type", "").startswith("image"):
            return None
        return Image.open(BytesIO(r.content)).convert("RGBA").resize(tam)
    except Exception:  # noqa: BLE001
        return None


def _curvas(z: np.ndarray, tam: tuple[int, int], intervalo: float) -> Image.Image:
    """Curvas de nivel (cada `intervalo` m, maestras ×5) al tamaño de la textura."""
    zmin = float(np.nanmin(z))
    zz = np.asarray(Image.fromarray(np.nan_to_num(z, nan=zmin).astype(np.float32), "F").resize(tam, Image.BILINEAR))
    lv = np.floor(zz / intervalo)
    borde = np.zeros(zz.shape, bool)
    borde[:, 1:] |= lv[:, 1:] != lv[:, :-1]
    borde[1:, :] |= lv[1:, :] != lv[:-1, :]
    lm = np.floor(zz / (5 * intervalo))
    maestra = np.zeros(zz.shape, bool)
    maestra[:, 1:] |= lm[:, 1:] != lm[:, :-1]
    maestra[1:, :] |= lm[1:, :] != lm[:-1, :]
    rgba = np.zeros(zz.shape + (4,), np.uint8)
    rgba[borde] = (255, 244, 214, 200)
    mm = np.asarray(Image.fromarray((maestra * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))) > 0
    rgba[mm] = (255, 214, 140, 255)
    return Image.fromarray(rgba, "RGBA")


def datos(geometria: dict) -> dict:
    pol = shape(geometria)
    if pol.is_empty:
        raise ValueError("La concesión no tiene polígono.")
    o, s, e, n = pol.bounds
    pad = max(e - o, n - s) * MARGEN + 0.002
    o, s, e, n = o - pad, s - pad, e + pad, n + pad
    if e - o > MAX_GRADOS or n - s > MAX_GRADOS:
        raise ValueError("El área es demasiado grande para el visor 3D (máx. ~38 km de lado).")
    if not (-19 < s < 1 and -82 < o < -68):
        raise ValueError("La concesión está fuera del Perú.")

    z, (n0, o0) = relieve.dem(s, o, n, e)
    if not np.isfinite(z).any():
        raise ValueError("Sin datos de elevación en el área (¿mar?).")
    # la grilla del DEM manda: todas las texturas usan sus límites exactos (múltiplos de 1″)
    caja = (o0, n0 - z.shape[0] * relieve.PX, o0 + z.shape[1] * relieve.PX, n0)
    lat_c = (caja[1] + caja[3]) / 2
    ancho_m = (caja[2] - caja[0]) * 111320 * math.cos(math.radians(lat_c))
    alto_m = (caja[3] - caja[1]) * 110574
    zmin, zmax = float(np.nanmin(z)), float(np.nanmax(z))
    intervalo = next(v for v in (5, 10, 20, 25, 50, 100, 200) if v >= max((zmax - zmin) / 30, 1))

    # malla reducida
    k = max(1, math.ceil(max(z.shape) / LADO_MAX))
    filas, cols = max(2, round(z.shape[0] / k)), max(2, round(z.shape[1] / k))
    zr = np.asarray(Image.fromarray(np.nan_to_num(z, nan=zmin).astype(np.float32), "F").resize((cols, filas), Image.BILINEAR))

    # texturas con la proporción real del terreno
    if ancho_m >= alto_m:
        tam = (TEX, max(64, round(TEX * alto_m / ancho_m)))
    else:
        tam = (max(64, round(TEX * ancho_m / alto_m)), TEX)
    tex: dict[str, str] = {}
    avisos: list[str] = []
    # las cuatro imágenes en paralelo; Esri a veces falla a la primera: un reintento
    from concurrent.futures import ThreadPoolExecutor

    def _sat():
        # Esri responde 500 («Error: bytes») si la imagen pasa de ~1 500 px por lado: se pide a ≤ 1 200 y se escala
        f = min(1.0, 1200 / max(tam))
        chico = (max(32, round(tam[0] * f)), max(32, round(tam[1] * f)))
        for _ in range(2):
            im = _exportar(f"{ESRI}/World_Imagery/MapServer/export", caja, chico, sesion=requests)
            if im is not None:
                return im.resize(tam, Image.BICUBIC)
        return None
    with ThreadPoolExecutor(4) as ex:
        f_sat = ex.submit(_sat)
        f_g50 = ex.submit(_exportar, f"{g.BASE}/SERV_GEOLOGIA_50K_INTEGRADA/MapServer/export", caja, tam, layers="show:7")
        f_g100 = ex.submit(_exportar, f"{g.BASE}/SERV_GEOLOGIA_100K_INTEGRADA/MapServer/export", caja, tam, layers="show:6")
        f_est = ex.submit(_exportar, f"{g.BASE}/SERV_GEOLOGIA_50K_INTEGRADA/MapServer/export", caja, tam, layers="show:2,3")
        sat, geo, g100, est = f_sat.result(), f_g50.result(), f_g100.result(), f_est.result()
    if sat is not None:
        tex["satelite"] = _url(sat, "JPEG")
    else:
        avisos.append("No llegó la imagen satelital de Esri (usa el fondo «Altitud» o vuelve a abrir el visor).")
    # la 1:50 000 donde existe y la 1:100 000 SOLO en sus huecos (misma regla que el análisis y el mapa, 19/12/2026):
    # antes, si la 50K cubría algo, el resto del área (p. ej. un petitorio en el borde de una hoja 50K) quedaba vacío
    escala = "50K"
    a50 = np.asarray(geo.getchannel("A")) > 20 if geo is not None else None
    cubre50 = float(a50.mean()) if a50 is not None else 0.0
    if g100 is not None and cubre50 < 0.995:
        a100 = np.asarray(g100.getchannel("A")) > 20
        if cubre50 < 0.005:
            geo, escala = g100, "100K"
        elif (a100 & ~a50).mean() >= 0.005:
            fondo = g100.copy()
            fondo.alpha_composite(geo)
            geo, escala = fondo, "50K+100K"
    if geo is not None:
        tex["geologia"] = _url(geo)
    else:
        avisos.append("GEOCATMIN no entregó la geología.")

    # estructuras: fallas y pliegues (líneas de INGEMMET) + rumbo y buzamiento girados
    est = est or Image.new("RGBA", tam, (0, 0, 0, 0))
    n_rb = 0
    try:
        import estructuras
        from laminas import _dibujar_rumbos

        W, H = tam

        class _Marco:
            @staticmethod
            def geo_px(lon, lat):
                return ((lon - caja[0]) / (caja[2] - caja[0]) * W, (caja[3] - lat) / (caja[3] - caja[1]) * H)
        pts = estructuras.en_recuadro(caja[1], caja[0], caja[3], caja[2])["puntos"] if max(caja[2] - caja[0], caja[3] - caja[1]) <= estructuras.MAX_GRADOS else []
        n_rb = _dibujar_rumbos(ImageDraw.Draw(est), _Marco, pts, caja)
    except Exception:  # noqa: BLE001
        pass
    tex["estructuras"] = _url(est)
    tex["curvas"] = _url(_curvas(z, tam, intervalo))

    return {
        "bbox": [caja[0], caja[1], caja[2], caja[3]],
        "filas": filas, "cols": cols,
        "z": [round(float(v), 1) for v in zr.ravel()],
        "zmin": round(zmin), "zmax": round(zmax),
        "ancho_m": round(ancho_m), "alto_m": round(alto_m),
        "intervalo": intervalo, "escala_geologia": escala, "rumbos": n_rb,
        "texturas": tex, "avisos": avisos,
        "fuente": "Relieve: Copernicus DEM 30 m · Geología, fallas y rumbos: INGEMMET (GEOCATMIN) · Satélite: Esri",
    }
