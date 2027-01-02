"""Láminas cartográficas profesionales (PNG, A3 apaisado a 150 ppp) de una cuadrícula o de una ruta.

Plantilla común (como un informe técnico):
  · marco del mapa con cuadrícula UTM rotulada en los 4 lados, norte, escala gráfica y numérica;
  · columna derecha: título, mapa de UBICACIÓN (Perú por departamentos, el de la cuadrícula
    resaltado), LEYENDA y DATOS;
  · membrete inferior: título · elaborado por · fuente · lugar (provincia, departamento) · datum ·
    escala · logo.

Contenido (lo arma la app con lo que ya tiene del análisis; aquí solo se dibuja):
  · `capas`: imágenes georreferenciadas (PNG data URL) en EPSG:4326 lineal (Sentinel-2, prioridad)
    o Web Mercator (áreas libres); se reproyectan al UTM de la lámina píxel a píxel.
  · `zonas`: polígonos GeoJSON (zonas A/B/C) con su clase y nombre de unidad.
  · `ruta`: tramos (pista / trocha / a pie) con tabla de distancias.
  · tipo «libres»: la lámina de áreas libres se pide aquí mismo a `libres.imagen` (GEOCATMIN).

Límites de departamentos y provincias: geoBoundaries (CC BY 4.0) en backend/datos/limites/.
"""
from __future__ import annotations

import base64
import json
import math
import os
import re
import threading
import weakref
from datetime import date
from functools import lru_cache
from io import BytesIO

import numpy as np
import requests
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont, PngImagePlugin
from pyproj import Transformer
from shapely.geometry import Point, box, shape
from shapely.ops import unary_union

from mapa_geologico import _exportar, _fuente, _opacidad, gms

AQUI = os.path.dirname(os.path.abspath(__file__))
LIMITES = os.path.join(AQUI, "datos", "limites")
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services"
FABRICA = (-13.0808, -76.3877)    # San Vicente de Cañete (fija)

# lienzo A3 apaisado a 150 ppp
LW, LH = 2480, 1754
M = 34                               # margen exterior
COL = 600                            # ancho de la columna derecha
MEMBRETE = 168                       # alto del membrete
ROT = 64                             # franja de rótulos de coordenadas alrededor del mapa

NEGRO, GRIS, GRIS_C, BLANCO = (20, 24, 31), (92, 104, 120), (196, 203, 212), (255, 255, 255)
COBRE, COBRE_O = (192, 138, 74), (122, 82, 40)
# ESTÉTICA (13/12/2026, «más elegante y profesional»): azul tinta para marcos y encabezados, banda clara en los
# títulos de cada recuadro con un filete cobre, líneas finas. Solo diseño: mismos elementos y posiciones.
TINTA, TINTA_S, BANDA, LINEA = (22, 38, 58), (71, 85, 105), (240, 243, 247), (148, 160, 176)

# ------------------------------------------------------------------ TEXTO SELECCIONABLE EN EL PDF (27/12/2026)
# Pedido del usuario: «el PDF no lo puedo seleccionar el texto ni nada … quiero que se pueda copiar el texto». Cada texto
# que se dibuja en el lienzo de una página queda ANOTADO (_Lienzo: línea base, ancho, fuente, tamaño, color) y viaja en
# el PNG (fragmentos «texto0», «texto1»… = uno por hoja, JSON comprimido). Al armar el PDF (main._pdf_de_jpegs) se
# escribe como texto de verdad con la MISMA fuente DejaVu:
#  · modo «v» (páginas de texto del informe y descripción geológica, `_vector`): las letras NO se dibujan en la imagen;
#    el PDF las escribe visibles y nítidas (se ven bien al ampliar e imprimir, se seleccionan y se copian);
#  · modo «i» (láminas, /lamina y /pdf): las letras siguen en la imagen y el PDF pone encima una copia INVISIBLE en el
#    mismo lugar (se selecciona, se copia y se busca con Ctrl+F).
# Los rótulos con halo (stroke) y los que se dibujan en imágenes aparte (mapas, planos) quedan solo en la imagen.
CARPETA_FUENTES = os.path.join(AQUI, "fonts")
_LIENZOS: "weakref.WeakValueDictionary[int, _Lienzo]" = weakref.WeakValueDictionary()


def _rgb_hex(fill) -> str:
    """Color de Pillow (tupla, «#rrggbb», nombre o gris) → «rrggbb»."""
    try:
        if isinstance(fill, str):
            c = ImageColor.getrgb(fill)
        elif isinstance(fill, (tuple, list)) and len(fill) >= 3:
            c = fill
        elif isinstance(fill, (int, float)):
            c = (fill, fill, fill)
        else:
            c = NEGRO
        return "%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in c[:3])
    except (ValueError, TypeError):
        return "%02x%02x%02x" % NEGRO


class _Lienzo(ImageDraw.ImageDraw):
    """ImageDraw que ANOTA cada texto para el PDF (ver arriba). Con `vector` el texto no se dibuja en la imagen (lo
    escribe el PDF), salvo los rótulos con halo y los de fuentes fuera de backend/fonts, que se dibujan y van invisibles."""

    def __init__(self, im: Image.Image, tramos: list | None = None, vector: bool = False):
        super().__init__(im)
        self.tramos: list = [] if tramos is None else tramos
        self.vector = bool(vector)
        self.imagen = im
        _LIENZOS[id(im)] = self

    def text(self, xy, text, fill=None, font=None, anchor=None, *args, **kwargs):
        s = text.decode("utf-8", "replace") if isinstance(text, bytes) else str(text)
        if "\n" in s or "\r" in s:      # Pillow lo parte en líneas y vuelve a llamar a text() con cada una
            return super().text(xy, text, fill, font, anchor, *args, **kwargs)
        halo = kwargs.get("stroke_width") or (args[5] if len(args) > 5 else 0)
        if self._anotar(xy, s, fill, font, anchor, bool(halo)) == "v":
            return None
        return super().text(xy, text, fill, font, anchor, *args, **kwargs)

    def _anotar(self, xy, s: str, fill, font, anchor, halo: bool) -> str | None:
        ruta = getattr(font, "path", None)
        if not s.strip() or not isinstance(font, ImageFont.FreeTypeFont) or not isinstance(ruta, str):
            return None
        try:
            a = font.getbbox(s, anchor=anchor or "la")
            b = font.getbbox(s, anchor="ls")              # la misma línea con el origen en la línea base
            x0, yb = float(xy[0]) + a[0] - b[0], float(xy[1]) + a[1] - b[1]
            ancho = float(font.getlength(s))
        except (ValueError, TypeError, OSError):
            return None
        propia = os.path.normcase(os.path.dirname(os.path.abspath(ruta))) == os.path.normcase(CARPETA_FUENTES)
        modo = "v" if self.vector and propia and not halo else "i"
        self.tramos.append([round(x0, 2), round(yb, 2), round(ancho, 2), int(font.size), os.path.basename(ruta),
                            _rgb_hex(fill), s, modo])
        return modo


def _dibujo(im: Image.Image) -> ImageDraw.ImageDraw:
    """El lienzo que anota el texto de esta imagen (si la página lo creó) o un ImageDraw común."""
    lz = _LIENZOS.get(id(im))
    return lz if lz is not None and lz.imagen is im else ImageDraw.Draw(im)


def png_con_texto(hojas: list, tramos: list | None = None) -> bytes:
    """PNG de una hoja, o de varias lado a lado con la marca «paginas» = n (`hojas_de`), con el texto anotado de cada
    hoja: fragmentos «texto0», «texto1»… (JSON comprimido, uno por hoja: Pillow no lee fragmentos de más de 1 MB)."""
    info = PngImagePlugin.PngInfo()
    for k, tr in enumerate(tramos or []):
        if tr:
            fu: list[str] = []
            filas = []
            for x, y, w, t, f, c, s, m in tr:
                if f not in fu:
                    fu.append(f)
                filas.append([x, y, w, t, fu.index(f), c, s, m])
            info.add_itxt(f"texto{k}", json.dumps({"f": fu, "t": filas}, ensure_ascii=False, separators=(",", ":")), zip=True)
    if len(hojas) == 1:
        im = hojas[0]
    else:
        im = Image.new("RGB", (PW * len(hojas), PH), BLANCO)
        for k, h_ in enumerate(hojas):
            im.paste(h_, (PW * k, 0))
        info.add_text("paginas", str(len(hojas)))
    buf = BytesIO()
    im.save(buf, format="PNG", optimize=True, pnginfo=info)
    return buf.getvalue()


def tramos_de(info: dict, k: int = 0) -> list | None:
    """Texto anotado de la hoja k (ver `png_con_texto`): [[x, y_base, ancho, tamaño, fuente, color, texto, modo]]."""
    raw = (info or {}).get(f"texto{k}")
    if not raw:
        return None
    try:
        j = json.loads(str(raw))
        fu = j["f"]
        return [[x, y, w, t, fu[i], c, s, m] for x, y, w, t, i, c, s, m in j["t"]]
    except (ValueError, KeyError, IndexError, TypeError):
        return None


# INFORME EN WORD (27/12/2026, «darme la opción si quiero PDF o Word»): dentro de `with captura() as paginas:` las
# páginas de texto NO se dibujan; cada una deja su estructura (título, capítulo, secciones) en `paginas` y la escribe
# informe_word.py como texto de Word. Es por hilo: el informe arma varias páginas a la vez.
_HILO = threading.local()


class captura:
    def __enter__(self) -> list:
        self.antes = getattr(_HILO, "captura", None)
        _HILO.captura = []
        return _HILO.captura

    def __exit__(self, *exc):
        _HILO.captura = self.antes
        return False


def captura_activa() -> list | None:
    return getattr(_HILO, "captura", None)


def _panel(d: ImageDraw.ImageDraw, x0, y0, x1, y1, titulo: str, fuente):
    """Recuadro de la columna derecha: borde fino, banda de título clara con filete cobre a la izquierda."""
    d.rectangle([x0, y0, x1, y1], fill=None, outline=LINEA, width=1)
    d.rectangle([x0 + 1, y0 + 1, x1 - 1, y0 + 36], fill=BANDA)
    d.rectangle([x0 + 1, y0 + 1, x0 + 6, y0 + 36], fill=COBRE)
    d.line([(x0 + 1, y0 + 37), (x1 - 1, y0 + 37)], fill=LINEA, width=1)
    d.text((x0 + 18, y0 + 19), titulo, font=fuente, fill=TINTA, anchor="lm")
COLOR_CLASE = {"A": (220, 38, 38), "B": (245, 158, 11), "C": (250, 204, 21)}
COLOR_TRAMO = {"pista": (59, 130, 246), "trocha": (180, 83, 9), "a_pie": (236, 72, 153)}
NOMBRE_TRAMO = {"pista": "Carretera asfaltada", "trocha": "Trocha / afirmado", "a_pie": "A pie"}


# ------------------------------------------------------------------ límites administrativos
@lru_cache(maxsize=1)
def _adm() -> dict:
    """{"dep": [(nombre, geom)], "prov": [(nombre, geom)]} (geoBoundaries, simplificado)."""
    out = {}
    for clave, n in (("dep", 1), ("prov", 2)):
        try:
            with open(os.path.join(LIMITES, f"PER_ADM{n}.geojson"), encoding="utf-8") as fh:
                fs = json.load(fh)["features"]
            out[clave] = [(_arreglar(f["properties"].get("shapeName", "")), shape(f["geometry"]).buffer(0)) for f in fs]
        except (OSError, ValueError, KeyError):
            out[clave] = []
    return out


def _arreglar(t: str) -> str:
    """geoBoundaries trae algunos nombres con la codificación rota («CaÃ±ete» → «Cañete»)."""
    try:
        return t.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return t


def _nombre_dep(n: str) -> str:
    # geoBoundaries separa «Lima Province» (Lima Metropolitana) del departamento
    return {"Lima Province": "Lima", "Municipalidad Metropolitana de Lima": "Lima", "El Callao": "Callao",
            "Ancash": "Áncash"}.get(n, n)


def lugar(lat: float, lon: float) -> dict:
    p = Point(lon, lat)
    a = _adm()
    dep = next((_nombre_dep(n) for n, g in a["dep"] if g.contains(p)), None)
    prov = next((n for n, g in a["prov"] if g.contains(p)), None)
    if dep is None and a["dep"]:   # en la costa el punto puede caer en el mar: el más cercano
        dep = _nombre_dep(min(a["dep"], key=lambda t: t[1].distance(p))[0])
    return {"departamento": dep or "—", "provincia": prov or "—"}


# ------------------------------------------------------------------ utilidades de dibujo
def _hex(c) -> tuple:
    if isinstance(c, (list, tuple)):
        return tuple(int(v) for v in c[:3])
    c = str(c).lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    try:
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return GRIS


def _png_de(data_url: str) -> Image.Image:
    b = base64.b64decode(re.sub(r"^data:image/[a-z]+;base64,", "", data_url))
    return Image.open(BytesIO(b)).convert("RGBA")


def _texto_rotado(lam: Image.Image, xy, texto: str, fuente, color=NEGRO, angulo=90):
    d0 = ImageDraw.Draw(lam)
    x0, y0, x1, y1 = d0.textbbox((0, 0), texto, font=fuente)
    tmp = Image.new("RGBA", (x1 - x0 + 4, y1 - y0 + 4), (0, 0, 0, 0))
    ImageDraw.Draw(tmp).text((2 - x0, 2 - y0), texto, font=fuente, fill=color)
    tmp = tmp.rotate(angulo, expand=True)
    lam.paste(tmp, (int(xy[0] - tmp.width / 2), int(xy[1] - tmp.height / 2)), tmp)


_NBSP = "\u00a0"
_RE_MILES = re.compile(r"(\d) (\d{3})(?!\d)")
_RE_UNIDAD = re.compile(r"(\d) (ha|km²|km|m²|m|%|°|t|kt|Mt|Gt|mm|cm|µm|ppm|px|ppp|años|Ma)(?![\w²])")
_RE_ANTES = re.compile(r"\b(US\$|S/|p\.|pp\.|N\.º|Bol\.) (\d)")
_RE_ESPACIOS = re.compile(r"[ \t\n\r\f\v]+")


def _proteger(texto: str) -> str:
    """Cifras que no se separan al final de una línea: «1 537 ha», «12,4 %», «US$ 900», «p. 40» llevan espacios
    duros (NBSP). `_envolver` y `_linea_justificada` solo cortan en espacios normales."""
    t = str(texto)
    for _ in range(3):                                   # «1 234 567»
        t2 = _RE_MILES.sub(lambda m: m.group(1) + _NBSP + m.group(2), t)
        if t2 == t:
            break
        t = t2
    t = _RE_UNIDAD.sub(lambda m: m.group(1) + _NBSP + m.group(2), t)
    return _RE_ANTES.sub(lambda m: m.group(1) + _NBSP + m.group(2), t)


def _palabras(texto: str) -> list[str]:
    return [w for w in _RE_ESPACIOS.split(str(texto).strip()) if w]


def _envolver(texto: str, fuente, ancho: int, d: ImageDraw.ImageDraw) -> list[str]:
    lineas, actual = [], ""
    for p in _palabras(_proteger(texto)):
        prueba = f"{actual} {p}".strip()
        if d.textlength(prueba, font=fuente) <= ancho:
            actual = prueba
        else:
            if actual:
                lineas.append(actual)
            actual = p
    if actual:
        lineas.append(actual)
    return lineas


def _logo(d: ImageDraw.ImageDraw, x: int, y: int, s: int):
    """Marca de la app (estratos y cumbre), como en la cabecera."""
    k = s / 32
    P = lambda pts: [(x + px * k, y + py * k) for px, py in pts]  # noqa: E731
    d.rounded_rectangle([x, y, x + s, y + s], radius=int(7 * k), fill=(30, 41, 59))
    d.polygon(P([(5, 21), (11, 13), (15, 18), (20, 9), (27, 21)]), fill=COBRE)
    d.polygon(P([(5, 21), (27, 21), (27, 24), (5, 24)]), fill=(138, 90, 43))
    d.polygon(P([(5, 24), (27, 24), (27, 27), (5, 27)]), fill=(91, 59, 29))
    d.ellipse([x + 18 * k, y + 7 * k, x + 22 * k, y + 11 * k], fill=(233, 213, 179))


# ------------------------------------------------------------------ marco geográfico
class Marco:
    """Extensión UTM del mapa ajustada al tamaño del recuadro (sin deformar)."""

    def __init__(self, oeste, sur, este, norte, ancho_px, alto_px, margen=0.07):
        self.zona = int((((oeste + este) / 2) + 180) // 6) + 1
        self.epsg = 32700 + self.zona
        self.a_utm = Transformer.from_crs(4326, self.epsg, always_xy=True)
        self.a_geo = Transformer.from_crs(self.epsg, 4326, always_xy=True)
        xs, ys = self.a_utm.transform([oeste, este, este, oeste], [sur, sur, norte, norte])
        X0, X1, Y0, Y1 = min(xs), max(xs), min(ys), max(ys)
        mx, my = (X1 - X0) * margen, (Y1 - Y0) * margen
        X0, X1, Y0, Y1 = X0 - mx, X1 + mx, Y0 - my, Y1 + my
        # ajustar al aspecto del recuadro
        asp = ancho_px / alto_px
        if (X1 - X0) / (Y1 - Y0) < asp:
            c, w = (X0 + X1) / 2, (Y1 - Y0) * asp
            X0, X1 = c - w / 2, c + w / 2
        else:
            c, h = (Y0 + Y1) / 2, (X1 - X0) / asp
            Y0, Y1 = c - h / 2, c + h / 2
        self.X0, self.X1, self.Y0, self.Y1 = X0, X1, Y0, Y1
        self.W, self.H = ancho_px, alto_px

    def px(self, x, y):
        return (x - self.X0) / (self.X1 - self.X0) * self.W, (self.Y1 - y) / (self.Y1 - self.Y0) * self.H

    def geo_px(self, lon, lat):
        return self.px(*self.a_utm.transform(lon, lat))

    @property
    def bbox(self):
        return (self.X0, self.Y0, self.X1, self.Y1)

    def reproyectar(self, img: Image.Image, crs: str, bb: tuple) -> Image.Image:
        """Imagen en EPSG:4326 lineal («4326») o Web Mercator («3857») con recuadro (o, s, e, n) en grados
        → misma imagen en la grilla UTM del mapa (vecino más cercano)."""
        W, H = self.W, self.H
        xs = self.X0 + (np.arange(W) + 0.5) * (self.X1 - self.X0) / W
        ys = self.Y1 - (np.arange(H) + 0.5) * (self.Y1 - self.Y0) / H
        gx, gy = np.meshgrid(xs, ys)
        lon, lat = self.a_geo.transform(gx, gy)
        o, s, e, n = bb
        if crs == "3857":
            r = 6378137.0
            mx = lambda v: r * np.radians(v)  # noqa: E731
            my = lambda v: r * np.log(np.tan(np.pi / 4 + np.radians(v) / 2))  # noqa: E731
            u = (mx(lon) - mx(o)) / (mx(e) - mx(o))
            v = (my(n) - my(lat)) / (my(n) - my(s))
        else:
            u = (lon - o) / (e - o)
            v = (n - lat) / (n - s)
        a = np.asarray(img)
        h, w = a.shape[:2]
        ci = np.floor(u * w).astype(int)
        ri = np.floor(v * h).astype(int)
        dentro = (ci >= 0) & (ci < w) & (ri >= 0) & (ri < h)
        out = np.zeros((H, W, 4), np.uint8)
        out[dentro] = a[ri[dentro], ci[dentro]]
        return Image.fromarray(out, "RGBA")


CARTA_IGN = "SERV_CARTA_IGN/MapServer"     # 501 hojas 1:100 000 del IGN escaneadas (GEOCATMIN, capa 0 = catálogo)


def carta_ign(bbox: tuple, epsg: int, tam: tuple[int, int]) -> Image.Image | None:
    """Recorte de la Carta Nacional del IGN (GEOCATMIN SERV_CARTA_IGN) en `bbox` (coordenadas de `epsg`)."""
    import geocatmin_rmi as _g
    return _exportar(f"{_g.BASE}/{CARTA_IGN}/export", bbox, epsg, tam, format="jpg", transparent="false")


def hojas_carta_ign(o: float, s: float, e: float, n: float) -> list[str]:
    """Códigos de las hojas IGN 1:100 000 que tocan el recuadro (p. ej. «27-k, 28-k»)."""
    import geocatmin_rmi as _g
    try:
        r = _g._SES.get(f"{_g.BASE}/{CARTA_IGN}/0/query", params={
            "geometry": f"{o + 1e-4},{s + 1e-4},{e - 1e-4},{n - 1e-4}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "outFields": "NAME", "returnGeometry": "false", "f": "json"}, timeout=40)
        nombres = sorted({str(f["attributes"].get("NAME") or "").split(".")[0] for f in r.json().get("features", [])})
        return [re.sub(r"^(\d+)([a-zñ]+)$", r"\1-\2", x) for x in nombres if x]
    except Exception:  # noqa: BLE001
        return []


def _satelite(mr: Marco) -> Image.Image | None:
    """Imagen satelital de Esri al tamaño del marco. Con áreas chicas (un recorrido de 1 km en A3 pide < 1 m por
    píxel) el export de World_Imagery responde «Error: bytes» por encima de ~1 200 px (02/01/2027): entonces se pide
    en TESELAS de ≤ 900 px (misma resolución, a la vez) y, si alguna falla, una sola imagen más chica ampliada."""
    url = f"{ESRI}/World_Imagery/MapServer/export"
    img = _exportar(url, mr.bbox, mr.epsg, (mr.W, mr.H), sesion=requests)
    if img is not None:
        return img
    x0, y0, x1, y1 = mr.bbox
    nx, ny = math.ceil(mr.W / 900), math.ceil(mr.H / 900)
    cx = [round(i * mr.W / nx) for i in range(nx + 1)]
    cy = [round(j * mr.H / ny) for j in range(ny + 1)]
    piezas = []
    for i in range(nx):
        for j in range(ny):
            a, b, c, d = cx[i], cx[i + 1], cy[j], cy[j + 1]  # píxeles: columnas a–b, filas c–d (desde arriba)
            sub = (x0 + (x1 - x0) * a / mr.W, y1 - (y1 - y0) * d / mr.H,
                   x0 + (x1 - x0) * b / mr.W, y1 - (y1 - y0) * c / mr.H)
            piezas.append(((a, c), sub, (b - a, d - c)))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(6, len(piezas))) as ex:
        teselas = list(ex.map(lambda q: _exportar(url, q[1], mr.epsg, q[2], sesion=requests), piezas))
    if all(t is not None for t in teselas):
        lienzo = Image.new("RGBA", (mr.W, mr.H), (0, 0, 0, 0))
        for (pos, _sub, _tam), t in zip(piezas, teselas):
            lienzo.paste(t, pos)
        return lienzo
    for k in (0.5, 0.33):
        img = _exportar(url, mr.bbox, mr.epsg, (max(1, round(mr.W * k)), max(1, round(mr.H * k))), sesion=requests)
        if img is not None:
            return img.resize((mr.W, mr.H), Image.BICUBIC)
    return None


def _fondo(mr: Marco, tipo: str) -> Image.Image:
    """Relieve sombreado (o imagen satelital para la ruta y el recorrido de campo) + límites y poblados de Esri."""
    base = Image.new("RGBA", (mr.W, mr.H), (246, 246, 243, 255))
    if tipo in ("ruta", "recorrido"):
        sat = _satelite(mr)
        if sat is not None:
            base = Image.alpha_composite(base, _opacidad(sat, 0.92))
    else:
        som = _exportar(f"{ESRI}/Elevation/World_Hillshade/MapServer/export", mr.bbox, mr.epsg, (mr.W, mr.H), sesion=requests)
        if som is not None:
            base = Image.alpha_composite(base, _opacidad(som, 0.55))
    ref = _exportar(f"{ESRI}/Reference/World_Boundaries_and_Places/MapServer/export", mr.bbox, mr.epsg,
                    (mr.W, mr.H), sesion=requests)
    if ref is not None:
        base = Image.alpha_composite(base, _opacidad(ref, 0.85))
    return base


# ------------------------------------------------------------------ lámina
def _hexc(c) -> str:
    return "#%02x%02x%02x" % tuple(int(v) for v in c[:3])


def _poligonos(geom):
    for g in getattr(geom, "geoms", [geom]):
        if g.geom_type == "Polygon":
            yield g
        elif hasattr(g, "geoms"):
            yield from _poligonos(g)


def _dibujar_poligono(dm, mr, pol, relleno, borde, ancho=3):
    dm.polygon([mr.geo_px(x, y) for x, y in pol.exterior.coords], fill=relleno, outline=borde, width=ancho)
    for h in pol.interiors:
        dm.polygon([mr.geo_px(x, y) for x, y in h.coords], fill=(0, 0, 0, 0), outline=borde, width=max(1, ancho - 1))


COLOR_RESTR = {"prohibido": (220, 38, 38), "restringido": (217, 119, 6)}
COLOR_ESTADO = {"titulado": (37, 99, 235), "en trámite (petitorio)": (124, 58, 237), "extinguido": (100, 116, 139)}


COLOR_CONC_SEL = (0, 229, 255)        # cian: no lo usa ninguna otra capa de las láminas

# PUNTO DE DESTINO DE LA RUTA EN TODAS LAS LÁMINAS (27/12/2026, pedido del usuario: «si pongo el punto de ruta, este
# punto debe estar en todas las láminas», con un punto verde de ejemplo): verde con anillo blanco y halo negro (se ve
# sobre cualquier fondo) y SIN rótulo encima: las coordenadas van en la leyenda. En la lámina de ruta ya es la «B».
COLOR_PUNTO_RUTA = (4, 120, 87)


def punto_ruta(p: dict) -> dict | None:
    """{lat, lon, nombre} del destino de la ruta que manda la app (`punto_ruta`), o None si no hay o no es válido."""
    q = p.get("punto_ruta") or {}
    try:
        lat, lon = float(q["lat"]), float(q["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-19.0 <= lat <= 0.5 and -82.0 <= lon <= -68.0):      # fuera del Perú: no se dibuja
        return None
    return {"lat": lat, "lon": lon, "nombre": str(q.get("nombre") or "")}


def dibujar_punto_ruta(d: ImageDraw.ImageDraw, x: float, y: float, r: int = 15):
    """El punto: halo negro, anillo blanco y relleno verde (sirve en imágenes RGB y RGBA)."""
    d.ellipse([x - r - 3, y - r - 3, x + r + 3, y + r + 3], fill=(10, 10, 10, 255))
    d.ellipse([x - r, y - r, x + r, y + r], fill=COLOR_PUNTO_RUTA + (255,), outline=(255, 255, 255, 255),
              width=max(3, r // 4))


def texto_punto_ruta(pr: dict, zona: int | None = None) -> str:
    """«Punto de destino de la ruta · 404640 E · 8555560 N (UTM 18 S)»: sin separador de miles, como el formulario de
    INGEMMET, y en la zona UTM de la lámina (la de su grilla)."""
    zona = int(zona or (int((pr["lon"] + 180) // 6) + 1))
    e, n = Transformer.from_crs(4326, 32700 + zona, always_xy=True).transform(pr["lon"], pr["lat"])
    return f"Punto de destino de la ruta · {round(e)} E · {round(n)} N (UTM {zona} S)"


def _contorno_area(celda: dict, o: float, s: float, e: float, n: float, paso: int = 16) -> list[tuple]:
    """Contorno del área analizada en lon/lat: el polígono de la concesión (análisis por concesión, 19/12/2026) o
    el rectángulo de la cuadrícula con puntos intermedios (en UTM no es un rectángulo exacto)."""
    pol = (celda or {}).get("poligono")
    if pol and len(pol) >= 3:
        return [(float(x), float(y)) for x, y in pol]
    return ([(o + (e - o) * i / paso, s) for i in range(paso)] + [(e, s + (n - s) * i / paso) for i in range(paso)]
            + [(e - (e - o) * i / paso, n) for i in range(paso)] + [(o, n - (n - s) * i / paso) for i in range(paso)])


def nombre_area(celda: dict) -> str:
    """«cuadrícula 27k4-NE» o «concesión YC018» (análisis por concesión)."""
    c = celda or {}
    return f"concesión {c['nombre']}" if c.get("poligono") and c.get("nombre") else f"cuadrícula {c.get('codigo', '')}"


def _dibujar_rumbos(d: ImageDraw.ImageDraw, mr, pts: list[dict], caja) -> int:
    """Símbolo de rumbo y buzamiento girado: línea larga = rumbo, marca corta hacia donde buza (rumbo + 90°, regla de
    la mano derecha) y el ángulo al lado. Solo los puntos dentro de la cuadrícula; devuelve cuántos dibujó."""
    o, s, e, n = caja
    f = _fuente(17, True)
    L, T = 20, 11
    k = 0
    for p in pts:
        if not (o <= p["lon"] <= e and s <= p["lat"] <= n):
            continue
        x, y = mr.geo_px(p["lon"], p["lat"])
        col = (220, 38, 38) if p["tipo"] == "falla" else (37, 99, 235) if p["tipo"] == "diaclasa" else (124, 58, 237) if p["tipo"] == "foliacion" else (17, 17, 17)
        if p["tipo"] == "horizontal":
            for w, c in ((7, (255, 255, 255)), (3, col)):
                d.ellipse([x - 8, y - 8, x + 8, y + 8], outline=c, width=w)
                d.line([(x - 12, y), (x + 12, y)], fill=c, width=w)
                d.line([(x, y - 12), (x, y + 12)], fill=c, width=w)
            k += 1
            continue
        a = math.radians(p["rumbo"])
        ux, uy = math.sin(a), -math.cos(a)            # dirección del rumbo en píxeles (norte arriba)
        bx, by = -uy, ux                                # rumbo + 90° = hacia donde buza
        lineas = [((x - ux * L, y - uy * L), (x + ux * L, y + uy * L)), ((x, y), (x + bx * T, y + by * T))]
        if p["tipo"] == "vertical":
            lineas.append(((x, y), (x - bx * T, y - by * T)))
        for w, c in ((8, (255, 255, 255)), (3, col)):
            for a1, a2 in lineas:
                d.line([a1, a2], fill=c, width=w)
        if p.get("buz") is not None and p["tipo"] not in ("vertical",):
            tx, ty = x + bx * (T + 15), y + by * (T + 15)
            d.text((tx, ty), str(p["buz"]), font=f, fill=col, anchor="mm", stroke_width=3, stroke_fill=(255, 255, 255))
        k += 1
    return k


def _dibujar_concesiones(d: ImageDraw.ImageDraw, mr, cons: list[dict], caja) -> list[dict]:
    """Borde (halo negro + cian) y rótulo de cada concesión elegida que se ve en la lámina; devuelve las dibujadas."""
    puestas = []
    for c in cons:
        try:
            gm = shape(c["geometria"])
        except Exception:  # noqa: BLE001
            continue
        if caja is not None and not gm.intersects(caja):
            continue
        for pol in _poligonos(gm):
            for anillo in [pol.exterior, *pol.interiors]:
                pts = [mr.geo_px(x, y) for x, y in anillo.coords]
                d.line(pts + [pts[0]], fill=(10, 10, 10), width=9, joint="curve")
                d.line(pts + [pts[0]], fill=COLOR_CONC_SEL, width=4, joint="curve")
        # 13/12/2026 (pedido del usuario): SIN rótulo sobre el mapa, solo el borde resaltado (el nombre va en la leyenda)
        puestas.append({"codigo": c.get("codigo", ""), "nombre": c.get("nombre", ""), "estado": c.get("estado", "")})
    return puestas


def _geologia_unidades(pol, escala: str = "50K") -> list[dict]:
    """Unidades geológicas de TODA la cuadrícula (GEOCATMIN 50K, o 100K sin cobertura 50K), con descripción."""
    import geocatmin_rmi as g
    if escala == "50K":
        servicio, capa, campos = ("SERV_GEOLOGIA_50K_INTEGRADA", 7, "CODI,ETIQUETA,UNIDAD,LITOLOGIA,DESCRIP,E_MAX_MA,E_MIN_MA,"
                                  "SISTEMA_MAX,SISTEMA_MIN,SERIE_MAX,SERIE_MIN,PISO_MAX,PISO_MIN,GROSOR_M,AMBIENTE_S,REFERENCIA")
    else:
        servicio, capa, campos = "SERV_GEOLOGIA_100K_INTEGRADA", 6, "NAME,UNIDAD,DESCRIP"
    feats = g.query_en_poligono(servicio, capa, g._anillo_esri(pol), campos, timeout=g.GEOLOGIA[escala]["timeout"])
    out = []
    for f in feats:
        a = f.get("attributes") or {}
        geom = g.esri_a_shapely(f.get("geometry"))
        if geom is None or geom.is_empty:
            continue
        inter = geom.intersection(pol)
        if inter.is_empty:
            continue
        def t(k):
            v = str(a.get(k) or "").strip()
            return "" if v.upper() in ("<NULL>", "NULL", "NONE", "0") else v
        try:
            emin, emax = float(a.get("E_MIN_MA")), float(a.get("E_MAX_MA"))
        except (TypeError, ValueError):
            emin = emax = None
        out.append({"etiqueta": t("ETIQUETA") or t("NAME"), "unidad": t("UNIDAD"), "lito": t("LITOLOGIA"),
                    "descripcion": t("DESCRIP"), "geom": geom, "inter": inter, "ha": g.area_ha(inter),
                    "emin": emin, "emax": emax, "sistema": t("SISTEMA_MIN") or t("SISTEMA_MAX"),
                    "sistema_max": t("SISTEMA_MAX"), "serie": t("SERIE_MIN") or t("SERIE_MAX"), "serie_max": t("SERIE_MAX"),
                    "piso": " – ".join(x for x in dict.fromkeys((t("PISO_MAX"), t("PISO_MIN"))) if x),
                    "grosor": t("GROSOR_M"), "ambiente": "" if t("AMBIENTE_S").isdigit() else t("AMBIENTE_S"),
                    "referencia": t("REFERENCIA")})
    return out


def orden_estratigrafico(unidades: list[dict]) -> list[dict]:
    """De lo más JOVEN (arriba) a lo más ANTIGUO, como en la leyenda de una carta geológica; sin edad, al final."""
    return sorted(unidades, key=lambda u: (u.get("emin") is None, u.get("emin") or 0, u.get("emax") or 0, -u["ha"]))


def edad_txt(u: dict) -> str:
    sis = u.get("sistema") or ""
    if u.get("sistema_max") and u["sistema_max"] != sis:
        sis = f"{u['sistema_max']} – {sis}"
    ser = u.get("serie") or ""
    if u.get("serie_max") and u["serie_max"] != ser:
        ser = f"{u['serie_max']} – {ser}"
    return " · ".join(x for x in (sis, ser) if x)


def _cajetin(lam: Image.Image, p: dict, titulo: str, lugar_txt: str, zona: int, escala_txt: str):
    """Cajetín de lámina técnica: título · EMPRESA · PROYECTO · ELABORADO POR · FUENTE · LUGAR · DATUM · ESCALA ·
    FECHA y, a la derecha, el N.º de lámina (en lugar del logo de la app)."""
    d = _dibujo(lam)
    f8, f10, f10b, f11b = _fuente(13), _fuente(17), _fuente(17, True), _fuente(19, True)
    by0, by1 = LH - M - MEMBRETE, LH - M
    bx0, bx1 = M, LW - M
    ancho_num = 190
    fila1 = by0 + 52
    d.rectangle([bx0, by0, bx1 - ancho_num, fila1], fill=TINTA)
    d.rectangle([bx0, fila1 - 4, bx1 - ancho_num, fila1], fill=COBRE)
    d.rectangle([bx0, by0, bx1, by1], outline=TINTA, width=2)
    sub = p.get("subtitulo") or ""
    d.text(((bx0 + bx1 - ancho_num) / 2, by0 + 24), (titulo + (f" · {sub.upper()}" if sub else ""))[:150], font=f11b, fill=BLANCO, anchor="mm")
    celdas = [("EMPRESA", p.get("empresa") or "—", 0.15), ("PROYECTO", p.get("proyecto") or "—", 0.17),
              ("ELABORADO POR", p.get("autor") or "—", 0.12), ("FUENTE", p.get("fuente") or "INGEMMET · Copernicus", 0.17),
              ("LUGAR", lugar_txt, 0.13), ("DATUM · PROYECCIÓN", f"WGS 84 · UTM {zona} S", 0.10),
              ("ESCALA · FECHA" if escala_txt != "—" else "FECHA",
               f"{escala_txt} · {date.today():%d/%m/%Y}" if escala_txt != "—" else f"{date.today():%d/%m/%Y}", 0.16)]
    ancho_util = bx1 - bx0 - ancho_num
    xx = bx0
    for cab, val, fr in celdas:
        w = ancho_util * fr
        d.rectangle([xx, fila1, xx + w, fila1 + 46], fill=BANDA)
        if xx > bx0:
            d.line([(xx, fila1), (xx, by1)], fill=LINEA, width=1)
        d.text((xx + w / 2, fila1 + 24), cab, font=_fuente(13, True), fill=TINTA_S, anchor="mm")
        d.line([(xx, fila1 + 46), (xx + w, fila1 + 46)], fill=LINEA, width=1)
        lin = _envolver(val, _fuente(15), w - 16, d)[:3]
        for i, l in enumerate(lin):
            d.text((xx + w / 2, fila1 + 80 + (i - (len(lin) - 1) / 2) * 20), l, font=_fuente(15), fill=TINTA, anchor="mm")
        xx += w
    d.rectangle([xx, by0, bx1, by1], fill=TINTA)
    d.text(((xx + bx1) / 2, by0 + 30), "LÁMINA", font=f10b, fill=(203, 213, 225), anchor="mm")
    d.text(((xx + bx1) / 2, by0 + 88), str(p.get("lamina") or "—"), font=_fuente(44, True), fill=BLANCO, anchor="mm")
    d.rectangle([xx + 40, by0 + 120, bx1 - 40, by0 + 123], fill=COBRE)
    if p.get("pagina") and p.get("paginas"):     # informe de investigación: lámina N y su página en el documento
        d.text(((xx + bx1) / 2, by1 - 22), f"de {p['total']} · pág. {p['pagina']}" if p.get("total") else f"pág. {p['pagina']}",
               font=f8, fill=(203, 213, 225), anchor="mm")
    elif p.get("total"):
        d.text(((xx + bx1) / 2, by1 - 22), f"de {p['total']}", font=f8, fill=(203, 213, 225), anchor="mm")


COLOR_PETITORIO = (217, 70, 239)
COLOR_PET_PROPIO = (249, 115, 22)


@lru_cache(maxsize=8)
def _utm_a_geo(zona: int) -> Transformer:
    return Transformer.from_crs(f"EPSG:{32700 + int(zona)}", "EPSG:4326", always_xy=True)


def _dibujar_petitorios(d: ImageDraw.ImageDraw, mr, celdas: list[dict], pets: list[dict], bb: tuple, rejilla: bool = True):
    """CUADRÍCULAS DE 100 ha (1 km UTM WGS84, como el catastro de INGEMMET) dentro de la cuadrícula 1:25 000, con las
    hectáreas libres de cada una, y los PETITORIOS propuestos (contorno magenta, vértices numerados y «P1»…)."""
    zona = int((celdas or [{}])[0].get("zona") or (pets or [{}])[0].get("zona") or mr.zona)
    tr = _utm_a_geo(zona)
    px = lambda e_, n_: mr.geo_px(*tr.transform(e_, n_))  # noqa: E731
    o, s, e, n = bb
    fw = Transformer.from_crs("EPSG:4326", f"EPSG:{32700 + zona}", always_xy=True)
    es, ns = zip(*(fw.transform(x, y) for x, y in ((o, s), (e, s), (e, n), (o, n))))
    e0, e1, n0, n1 = int(min(es) // 1000), int(max(es) // 1000) + 1, int(min(ns) // 1000), int(max(ns) // 1000) + 1
    gris = (55, 65, 81)
    # grilla de 1 km (todas las cuadrículas de 100 ha de la hoja)
    for k in (range(e0, e1 + 1) if rejilla else ()):
        d.line([px(k * 1000, n0 * 1000), px(k * 1000, n1 * 1000)], fill=gris, width=1)
    for k in (range(n0, n1 + 1) if rejilla else ()):
        d.line([px(e0 * 1000, k * 1000), px(e1 * 1000, k * 1000)], fill=gris, width=1)
    lado = abs(px(e0 * 1000 + 1000, n0 * 1000)[0] - px(e0 * 1000, n0 * 1000)[0])
    f_ha = _fuente(12 if lado < 70 else 14, True)
    if lado >= 34 and rejilla:
        for c in celdas:
            ha = float(c.get("libre", 0)) + float(c.get("libreR", 0))
            if ha < 1:
                continue
            x, y = px(c["e"] * 1000 + 500, c["n"] * 1000 + 500)
            d.text((x, y), f"{ha:.0f}", font=f_ha, fill=(21, 128, 61), anchor="mm", stroke_width=3, stroke_fill=BLANCO)
    # 13/12/2026 (pedido del usuario: «dice Mío y tapa la parte de interés»): contorno fino, vértices pequeños y el
    # rótulo FUERA del petitorio (encima del borde norte o, si no cabe, debajo del borde sur), nunca encima del área
    f_p, f_v = _fuente(15, True), _fuente(9, True)
    x0m, y0m, x1m, y1m = 0, 0, mr.W, mr.H
    for pt in pets:
        vs = pt.get("vertices") or []
        if len(vs) < 3:
            continue
        pts = [px(v["este"], v["norte"]) for v in vs]
        d.line(pts + [pts[0]], fill=(10, 10, 10), width=7, joint="curve")
        col = COLOR_PET_PROPIO if pt.get("propio") else COLOR_PETITORIO
        d.line(pts + [pts[0]], fill=col, width=4, joint="curve")
        # 13/12/2026 (pedido del usuario: «no pongas letra, solo que resalte el borde»): en las demás láminas solo el
        # contorno; los vértices numerados y el rótulo quedan SOLO en la lámina «petitorio» (va con la tabla de vértices)
        if not rejilla:
            continue
        if len(vs) <= 24:
            for i, (x, y) in enumerate(pts, 1):
                d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=BLANCO, outline=col, width=2)
                d.text((x, y), str(i), font=f_v, fill=NEGRO, anchor="mm")
        txt = "Mi petitorio" if pt.get("propio") else f"Petitorio P{pt.get('n', '')}"
        ha = len(pt.get("cuadriculas") or []) * 100
        if ha:
            txt += f" · {ha} ha"
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        cx = (min(xs) + max(xs)) / 2
        tw = d.textlength(txt, font=f_p)
        cx = min(max(cx, x0m + tw / 2 + 6), x1m - tw / 2 - 6)
        arriba = min(ys) - 14 - 12 > y0m
        cy = min(ys) - 16 if arriba else max(ys) + 16
        if not arriba and cy + 12 > y1m:
            cy = min(ys) + 16                      # sin espacio afuera: pegado al borde, por dentro
        caja = [cx - tw / 2 - 6, cy - 11, cx + tw / 2 + 6, cy + 11]
        d.rectangle(caja, fill=BLANCO, outline=col, width=2)
        d.text((cx, cy), txt, font=f_p, fill=col, anchor="mm")


def _qr(texto: str, lado: int) -> Image.Image | None:
    """Código QR (para abrir el enlace de Google Maps desde la lámina impresa); None si no está `qrcode`."""
    try:
        import qrcode
    except ImportError:
        return None
    q = qrcode.QRCode(border=1, box_size=10, error_correction=qrcode.constants.ERROR_CORRECT_M)
    q.add_data(texto)
    q.make(fit=True)
    return q.make_image(fill_color="black", back_color="white").convert("RGB").resize((lado, lado), Image.NEAREST)


COLOR_CAMION = {"si": (21, 128, 61), "cuidado": (180, 83, 9), "no": (185, 28, 28), "sin_dato": (100, 116, 139)}


def _acceso_ruta(lam: Image.Image, d: ImageDraw.ImageDraw, ruta: dict, x0: int, x1: int, y0: int, alto: int):
    """Recuadro de la lámina de ruta: ¿pasa un camión?, coordenadas del destino (grados y UTM) y QR «cómo llegar»."""
    import rutas
    o, de = ruta.get("origen") or {}, ruta.get("destino") or {}
    if "lat" not in de:
        return
    pd = rutas.punto(de["lat"], de["lon"], o.get("lat"), o.get("lon"))
    cam = ruta.get("camion") or {}
    d.line([(x0 + 8, y0), (x1 - 8, y0)], fill=NEGRO, width=1)
    lado = alto - 30
    qr = _qr(pd.get("como_llegar") or pd["maps"], lado)
    tx = x0 + 16
    if qr:
        lam.paste(qr, (x0 + 14, y0 + 12))
        d.text((x0 + 14 + lado / 2, y0 + 14 + lado), "Cómo llegar (Google Maps)", font=_fuente(12), fill=GRIS, anchor="ma")
        tx = x0 + 30 + lado
    ancho = x1 - 16 - tx
    yy = y0 + 12
    d.text((tx, yy), "ACCESO PARA CAMIÓN", font=_fuente(15, True), fill=NEGRO)
    yy += 22
    if cam.get("nombre"):
        d.text((tx, yy), cam["nombre"].upper(), font=_fuente(19, True), fill=COLOR_CAMION.get(cam.get("veredicto"), GRIS))
        yy += 26
        for l in _envolver(cam.get("texto", ""), _fuente(13), ancho, d)[:4]:
            d.text((tx, yy), l, font=_fuente(13), fill=NEGRO)
            yy += 17
    else:
        d.text((tx, yy), "Sin dato (vuelva a trazar la ruta)", font=_fuente(13), fill=GRIS)
        yy += 20
    # coordenadas del INICIO (la planta) y del DESTINO (punto de interés), en grados y UTM (20/12/2026)
    puntos = []
    if "lat" in o:
        pi = rutas.punto(o["lat"], o["lon"])
        puntos.append((f"INICIO · {o.get('nombre') or 'planta'}".upper(), pi))
    puntos.append(("DESTINO · PUNTO DE INTERÉS", pd))
    for tit, pt in puntos:
        yy += 6
        for l2 in _envolver(tit, _fuente(14, True), ancho, d)[:1]:
            d.text((tx, yy), l2, font=_fuente(14, True), fill=NEGRO)
        yy += 20
        for l in (f"{pt['lat']:.5f}, {pt['lon']:.5f}  ({gms(pt['lat'], True)} · {gms(pt['lon'], False)})",
                  f"UTM {pt['utm']['este']} E · {pt['utm']['norte']} N · zona {pt['utm']['zona']}"):
            for l2 in _envolver(l, _fuente(13), ancho, d)[:2]:
                d.text((tx, yy), l2, font=_fuente(13), fill=NEGRO)
                yy += 17


def generar(p: dict) -> bytes:
    """p: {tipo, titulo, subtitulo, autor, celda{codigo,sur,oeste,norte,este}, capas[{png,crs,bbox,opacidad}],
    zonas[{clase,unidad,geometria}], leyenda[{color,texto,forma}], datos[[clave, valor]], fuente, ruta{…}}"""
    tipo = p.get("tipo", "geologia")
    celda = p.get("celda") or {}
    ruta = p.get("ruta")
    # RECORRIDO DE CAMPO (02/01/2027): el camino grabado con el GPS del celular y sus fotos/videos (recorrido.py)
    rec = None
    if tipo == "recorrido":
        import recorrido as _rec
        rec = _rec.validar(p.get("recorrido"))
        celda = {}

    # extensión: la cuadrícula, la ruta completa o el recorrido
    if rec:
        o, s, e, n = _rec.extension(rec)
        lat_c, lon_c = (s + n) / 2, (o + e) / 2
        alto = n - s                     # aire abajo (escala gráfica) y arriba (norte): el inicio quedaba tapado
        s, n = s - 0.12 * alto, n + 0.05 * alto
    elif ruta:
        pts = [(x, y) for b in ruta.get("bloques", []) for x, y in b["geometria"]["coordinates"]]
        pts += [(ruta["origen"]["lon"], ruta["origen"]["lat"]), (ruta["destino"]["lon"], ruta["destino"]["lat"])]
        o, e = min(x for x, _ in pts), max(x for x, _ in pts)
        s, n = min(y for _, y in pts), max(y for _, y in pts)
        lat_c, lon_c = ruta["destino"]["lat"], ruta["destino"]["lon"]
    else:
        o, s, e, n = celda["oeste"], celda["sur"], celda["este"], celda["norte"]
        lat_c, lon_c = (s + n) / 2, (o + e) / 2

    mx0, my0 = M + ROT, M + ROT
    mw = LW - M - COL - 24 - ROT - mx0
    mh = LH - M - MEMBRETE - 20 - ROT - my0
    mr = Marco(o, s, e, n, mw, mh, margen=0.09 if (ruta or rec) else 0.06)

    # --- contenido del mapa
    mapa = _fondo(mr, tipo)
    for c in p.get("capas") or []:
        try:
            img = mr.reproyectar(_png_de(c["png"]), c.get("crs", "4326"), tuple(c["bbox"]))
            mapa = Image.alpha_composite(mapa, _opacidad(img, float(c.get("opacidad", 0.9))))
        except Exception:  # noqa: BLE001  (una capa rota no impide la lámina)
            continue
    srv_ley: list[dict] = []
    srv_datos: list[list] = []
    unidades_geo: list[dict] = []
    if tipo == "geologia_completa" and celda:
        from mapa_geologico import CONFIG as _CFG
        esc = p.get("escala") or "50K"
        cfg = _CFG.get(esc, _CFG["50K"])
        import geocatmin_rmi as _g
        img = _exportar(f"{_g.BASE}/{cfg['servicio']}/MapServer/export", mr.bbox, mr.epsg, (mr.W, mr.H), layers=f"show:{cfg['capa']}")
        if img is None:
            raise RuntimeError("GEOCATMIN no entregó la imagen de la geología.")
        # SOLO la cuadrícula (pedido del usuario): fuera de ella la geología no se pinta
        corte = Image.new("L", (mr.W, mr.H), 0)
        borde_g = _contorno_area(celda, o, s, e, n)
        ImageDraw.Draw(corte).polygon([mr.geo_px(x, y) for x, y in borde_g], fill=255)
        img_c = img.copy()
        img_c.putalpha(Image.fromarray(np.minimum(np.asarray(img.getchannel("A")), np.asarray(corte))))
        mapa = Image.alpha_composite(mapa, _opacidad(img_c, 0.88))
        try:
            unidades_geo = _geologia_unidades(box(o, s, e, n), esc)
        except Exception as ex:  # noqa: BLE001
            raise RuntimeError(f"No se pudo consultar la geología (GEOCATMIN): {type(ex).__name__}") from ex
        # color de cada unidad = el que GEOCATMIN dibujó (mediana alrededor de un punto interior)
        ga = np.asarray(img)
        por_unidad: dict[str, dict] = {}
        for u in sorted(unidades_geo, key=lambda u: -u["ha"]):
            k = u["etiqueta"] or u["unidad"]
            x = por_unidad.setdefault(k, {**u, "ha": 0.0})
            x["ha"] += u["ha"]
            if "color" not in x:
                pt = u["inter"].representative_point()
                cx, cy = (int(v) for v in mr.geo_px(pt.x, pt.y))
                ven = ga[max(0, cy - 7):cy + 8, max(0, cx - 7):cx + 8].reshape(-1, 4)
                ven = ven[ven[:, 3] > 200]
                x["color"] = tuple(int(v) for v in np.median(ven[:, :3], axis=0)) if len(ven) >= 10 else (200, 200, 200)
        p["_unidades_geo"] = orden_estratigrafico(list(por_unidad.values()))
        # ESTRUCTURAS (18/12/2026, pedido del usuario: fallas, pliegues y rumbo y buzamiento en la lámina geológica):
        # fallas y pliegues = capas 2/3 de la 50K dibujadas por GEOCATMIN; rumbo y buzamiento = puntos de la capa 0
        # girados aquí (INGEMMET no gira el símbolo). Solo dentro de la cuadrícula, leyenda primero.
        n_rb = 0
        if esc == "50K":
            lin = _exportar(f"{_g.BASE}/{cfg['servicio']}/MapServer/export", mr.bbox, mr.epsg, (mr.W, mr.H), layers="show:2,3")
            if lin is not None:
                lin.putalpha(Image.fromarray(np.minimum(np.asarray(lin.getchannel("A")), np.asarray(corte))))
                mapa = Image.alpha_composite(mapa, lin)
            try:
                import estructuras as _est
                pts_rb = _est.en_recuadro(s, o, n, e)["puntos"]
            except Exception:  # noqa: BLE001
                pts_rb = []
            capa_rb = Image.new("RGBA", (mr.W, mr.H), (0, 0, 0, 0))
            n_rb = _dibujar_rumbos(ImageDraw.Draw(capa_rb), mr, pts_rb, (o, s, e, n))
            mapa = Image.alpha_composite(mapa, capa_rb)
            srv_ley.append({"forma": "titulo", "texto": "ESTRUCTURAS (CARTA 1:50 000)"})
            srv_ley.append({"forma": "rumbo", "texto": "Rumbo y buzamiento de estrato (ángulo de buzamiento)"})
            srv_ley.append({"color": "#000000", "forma": "linea", "texto": "Falla · pliegue (símbolos de INGEMMET)"})
            srv_datos.append(["Rumbo y buzamiento", f"{n_rb} medidas de INGEMMET en el área" if n_rb else "sin medidas en el área"])
        grupo = None
        for u in p["_unidades_geo"]:
            g_txt = edad_txt(u) or "Edad no indicada"
            if g_txt != grupo:
                srv_ley.append({"forma": "titulo", "texto": g_txt.upper()})
                grupo = g_txt
            nom = u["unidad"] or "—"
            srv_ley.append({"color": _hexc(u["color"]), "simbolo": u["etiqueta"], "texto": f"{nom}: {u['lito'] or '—'}"})
    if tipo == "carta_nacional" and celda:
        # CARTA NACIONAL 1:100 000 del IGN (13/12/2026): las 501 hojas escaneadas que GEOCATMIN sirve en SERV_CARTA_IGN
        # (base oficial del catastro minero); el servidor las reproyecta a la UTM de la lámina
        img = carta_ign(mr.bbox, mr.epsg, (mr.W, mr.H))
        if img is None:
            raise RuntimeError("GEOCATMIN no entregó la Carta Nacional (SERV_CARTA_IGN).")
        mapa = Image.alpha_composite(mapa, img.convert("RGBA"))
        hojas = hojas_carta_ign(o, s, e, n)
        if hojas:
            srv_datos.append(["Hojas IGN", ", ".join(hojas)])
    areas_libres = None
    etq_pre: list = []
    if tipo == "topografia" and celda:
        import relieve
        try:
            z, (n0, o0) = relieve.dem(s, o, n, e)
        except Exception as ex:  # noqa: BLE001
            raise RuntimeError(f"No se pudo leer el relieve (Copernicus DEM): {type(ex).__name__}") from ex
        if not np.isfinite(z).any():
            raise RuntimeError("Sin datos de elevación en la cuadrícula.")
        PXd = relieve.PX
        zmin, zmax = float(np.nanmin(z)), float(np.nanmax(z))
        zf = np.nan_to_num(z, nan=zmin)
        # sombreado (luz del NO, 45°) + tintas hipsométricas
        gy, gx = np.gradient(zf, 30.0)
        pend = np.arctan(np.hypot(gx, gy))
        asp = np.arctan2(-gx, gy)
        az, alt = np.radians(315), np.radians(45)
        som = np.clip(np.sin(alt) * np.cos(pend) + np.cos(alt) * np.sin(pend) * np.cos(az - asp), 0, 1)
        t = (zf - zmin) / max(zmax - zmin, 1)
        paradas = [(0.0, (111, 168, 110)), (0.2, (170, 200, 130)), (0.4, (226, 220, 150)), (0.6, (214, 176, 112)),
                   (0.8, (168, 124, 88)), (1.0, (236, 232, 226))]
        rgb = np.zeros(z.shape + (3,), np.float32)
        for (x0, c0), (x1, c1) in zip(paradas, paradas[1:]):
            m = (t >= x0) & (t <= x1)
            u = ((t - x0) / (x1 - x0))[m]
            for k in range(3):
                rgb[..., k][m] = c0[k] + (c1[k] - c0[k]) * u
        rgb *= (0.55 + 0.45 * som)[..., None]
        # curvas de nivel (normales y maestras cada 5) a doble resolución
        intervalo = next(v for v in (10, 20, 25, 50, 100, 200) if v >= (zmax - zmin) / 40)
        rgba = np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), np.full(z.shape, 255, np.uint8)])
        # áreas chicas (análisis por concesión: ~35 × 35 celdas del DEM) se suavizan más para que no salgan escalones
        fx = max(2, math.ceil(900 / max(z.shape)))
        img = Image.fromarray(rgba, "RGBA").resize((z.shape[1] * fx, z.shape[0] * fx), Image.BICUBIC)
        zz = np.asarray(Image.fromarray(zf).resize((z.shape[1] * fx, z.shape[0] * fx), Image.BICUBIC))
        lv = np.floor(zz / intervalo)
        borde_c = np.zeros(zz.shape, bool)
        borde_c[:, 1:] |= lv[:, 1:] != lv[:, :-1]
        borde_c[1:, :] |= lv[1:, :] != lv[:-1, :]
        lm = np.floor(zz / (5 * intervalo))
        maestra = np.zeros(zz.shape, bool)
        maestra[:, 1:] |= lm[:, 1:] != lm[:, :-1]
        maestra[1:, :] |= lm[1:, :] != lm[:-1, :]
        a_img = np.asarray(img).copy()
        a_img[borde_c] = (92, 64, 40, 255)
        maestra = np.asarray(Image.fromarray((maestra * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3 if fx <= 3 else 5))) > 0
        a_img[maestra] = (60, 36, 18, 255)
        img = Image.fromarray(a_img, "RGBA")
        bb_dem = (o0, n0 - z.shape[0] * PXd, o0 + z.shape[1] * PXd, n0)
        img_m = mr.reproyectar(img, "4326", bb_dem)
        # solo la cuadrícula
        corte = Image.new("L", (mr.W, mr.H), 0)
        borde_g = _contorno_area(celda, o, s, e, n)
        ImageDraw.Draw(corte).polygon([mr.geo_px(x, y) for x, y in borde_g], fill=255)
        img_m.putalpha(Image.fromarray(np.minimum(np.asarray(img_m.getchannel("A")), np.asarray(corte))))
        mapa = Image.alpha_composite(mapa, img_m)
        # rótulos de cota en las maestras (espaciados)
        pas = 3 * fx
        ys, xs = np.nonzero(maestra[::pas, ::pas])
        tomados: list = []
        for yy, xx in zip(ys * pas, xs * pas):
            lon, lat = o0 + (xx / fx) * PXd, n0 - (yy / fx) * PXd
            if not (o < lon < e and s < lat < n):
                continue
            px_, py_ = mr.geo_px(lon, lat)
            if any(abs(px_ - a_) < 140 and abs(py_ - b_) < 60 for a_, b_ in tomados):
                continue
            tomados.append((px_, py_))
            cota = int(round(zz[yy, xx] / (5 * intervalo)) * 5 * intervalo)
            etq_pre.append(((px_, py_), f"{cota}", 1.0))
            if len(tomados) >= 40:
                break
        p["_topo"] = {"zmin": zmin, "zmax": zmax, "intervalo": intervalo,
                      "zmed": float(np.nanmean(z)), "pend": float(np.degrees(np.nanmean(pend))),
                      "pend90": float(np.degrees(np.nanpercentile(pend, 90)))}
        cotas = [zmin + (zmax - zmin) * f for f in (0, 0.2, 0.4, 0.6, 0.8, 1.0)]
        srv_ley = [{"forma": "titulo", "texto": "ALTITUD (m s. n. m.)"}]
        for (fx, col), c0_ in zip(paradas, cotas):
            srv_ley.append({"color": _hexc(col), "texto": f"{c0_:,.0f}".replace(",", " ")})
        srv_ley += [{"forma": "titulo", "texto": "CURVAS DE NIVEL"},
                    {"color": "#5c4028", "forma": "linea", "texto": f"Curva ordinaria · cada {intervalo} m"},
                    {"color": "#3c2412", "forma": "linea", "texto": f"Curva maestra · cada {5 * intervalo} m (con cota)"}]
        tp = p["_topo"]
        srv_datos = [["Cota mínima · máxima", f"{tp['zmin']:,.0f} · {tp['zmax']:,.0f} m".replace(",", " ")],
                     ["Desnivel", f"{tp['zmax'] - tp['zmin']:,.0f} m".replace(",", " ")],
                     ["Cota media", f"{tp['zmed']:,.0f} m".replace(",", " ")],
                     ["Pendiente media · P90", f"{tp['pend']:.0f}° · {tp['pend90']:.0f}°"],
                     ["Equidistancia", f"{intervalo} m (maestras cada {5 * intervalo} m)"],
                     ["Modelo de elevación", "Copernicus DEM GLO-30 (30 m)"],
                     ["Sombreado", "Iluminación desde el NO, 45°"]]
    if tipo == "libres" and celda:
        # (24/11/2026) Cada motivo por el que algo NO es libre y utilizable va con su color: las áreas protegidas son
        # LAS MISMAS de la lámina de áreas protegidas (mismos polígonos y colores); lo demás (centro poblado, ríos,
        # chacras, vías…) no es ANP sino tierra libre que no sirve para cantera.
        import libres as lib
        import restricciones as restr
        try:
            w = 900
            hgt = max(64, int(w * (n - s) / (e - o)))
            mk = lib.mascaras(o, s, e, n, w, hgt)
            areas_libres = restr.consultar(box(o, s, e, n))
        except Exception as ex:  # noqa: BLE001
            raise RuntimeError(f"No se pudieron calcular las áreas libres (GEOCATMIN): {type(ex).__name__}") from ex
        lz = lib.Lienzo(o, s, e, n, w, hgt)
        celda_m = lz([box(o, s, e, n)]) & mk["tierra"]
        tot = max(int(celda_m.sum()), 1)
        libre_legal = celda_m & ~mk["ocupado"]
        # (29/11/2026) libre DENTRO de un área restringida (no prohibida): se puede pedir, pero operar requiere permiso
        lib_r = celda_m & mk.get("libre_restringido", np.zeros_like(celda_m))
        neg_r = celda_m & mk.get("negociable_restringido", np.zeros_like(celda_m))
        rgba = np.zeros((hgt, w, 4), np.uint8)
        pct = {}
        ya = np.zeros((hgt, w), bool)
        orden_no_apto = [("urbano", (126, 34, 206)), ("poblados", (236, 72, 153)), ("rios", (14, 165, 233)),
                         ("vias", (82, 82, 91)), ("agua", (37, 99, 235)), ("cultivo", (234, 179, 8))]
        for k, col in orden_no_apto:
            mm = (libre_legal | lib_r) & mk[k] & ~ya
            rgba[mm] = col + (200,)
            ya |= mm
            pct[k] = 100 * mm.sum() / tot
        util = libre_legal & ~ya
        util_r = lib_r & ~ya
        rgba[util_r] = (20, 184, 166, 190)
        rgba[neg_r] = (168, 85, 247, 150)
        pct["util_r"] = 100 * util_r.sum() / tot
        pct["neg_r"] = 100 * neg_r.sum() / tot
        rgba[util & ~mk["extinguido"]] = (22, 163, 74, 190)
        rgba[util & mk["extinguido"]] = (125, 211, 252, 200)
        concesion = celda_m & mk["ocupado"] & ~lz([a["_geom"] for a in areas_libres])
        rgba[concesion] = (148, 163, 184, 150)
        pct["util"] = 100 * (util & ~mk["extinguido"]).sum() / tot
        pct["ext"] = 100 * (util & mk["extinguido"]).sum() / tot
        pct["concesion"] = 100 * concesion.sum() / tot
        pct["protegido"] = sum(a["pct_cuadricula"] for a in areas_libres)
        img = Image.fromarray(rgba, "RGBA")
        mapa = Image.alpha_composite(mapa, mr.reproyectar(img, "3857", (o, s, e, n)))
        f1 = lambda v: f"{v:.1f} %".replace(".", ",")  # noqa: E731
        srv_ley = [{"forma": "titulo", "texto": "SE PUEDE PEDIR"},
                   {"color": "#16a34a", "texto": f"Libre y utilizable · {f1(pct['util'])}"},
                   {"color": "#7dd3fc", "texto": f"Derecho extinguido (falta publicar la libre denunciabilidad) · {f1(pct['ext'])}"},
                   {"color": "#14b8a6", "texto": f"Libre en área restringida: se puede pedir, operar requiere permiso · {f1(pct['util_r'])}"},
                   {"forma": "titulo", "texto": "NO SE PUEDE PEDIR"},
                   {"color": "#a855f7", "texto": f"Con derecho minero en área restringida (negociable, con permiso) · {f1(pct['neg_r'])}"},
                   {"color": "#dc2626", "forma": "borde", "texto": f"Área protegida no concesionable (= lámina de áreas protegidas)"},
                   {"color": "#d97706", "forma": "borde", "texto": f"Área restringida · áreas protegidas en total {f1(pct['protegido'])}"},
                   {"color": "#94a3b8", "texto": f"Con derecho minero (ver lámina de concesiones) · {f1(pct['concesion'])}"},
                   {"forma": "titulo", "texto": "LIBRE, PERO NO APTO PARA CANTERA (NO ES ÁREA PROTEGIDA)"}]
        nombres = {"urbano": "Zona construida", "poblados": "A menos de 300 m de un centro poblado",
                   "rios": "Faja de ríos y lagunas (25–50 m)", "vias": "Franja de carreteras (15–50 m)",
                   "agua": "Agua, bofedal o nieve", "cultivo": "Chacras y cultivos"}
        for k, col in orden_no_apto:
            if pct[k] >= 0.01:
                srv_ley.append({"color": _hexc(col), "texto": f"{nombres[k]} · {f1(pct[k])}"})
        srv_datos = [["Libre y utilizable", f1(pct["util"])], ["Extinguido (libre con observación)", f1(pct["ext"])],
                     ["Libre en área restringida (con permiso)", f1(pct["util_r"])],
                     ["Áreas protegidas o restringidas", f1(pct["protegido"])], ["Con derecho minero", f1(pct["concesion"])],
                     ["Libre pero no apto", f1(sum(pct[k] for k, _ in orden_no_apto))],
                     ["Uso del suelo", str(mk.get("_fuente_cobertura") or "—")],
                     ["Criterio no apto", "Cobertura Sentinel-2 10 m (cultivos, construido, agua) y franjas de la cartografía base de INGEMMET (vías, ríos, centros poblados)"]]

    capa = Image.new("RGBA", (mr.W, mr.H), (0, 0, 0, 0))
    dm = ImageDraw.Draw(capa)
    etq_srv: list = list(etq_pre)
    if areas_libres:
        for a in areas_libres:
            col = COLOR_RESTR.get(a.get("nivel"), COLOR_RESTR["restringido"])
            for pol in _poligonos(a["_geom"]):
                _dibujar_poligono(dm, mr, pol, col + (60,), col + (255,), 3)
    # ---- áreas protegidas / restringidas (GEOCATMIN, en vivo)
    if tipo == "protegidas" and celda:
        import restricciones as restr
        try:
            areas = restr.consultar(box(o, s, e, n))
        except Exception as ex:  # noqa: BLE001
            raise RuntimeError(f"No se pudieron consultar las áreas protegidas (GEOCATMIN): {type(ex).__name__}") from ex
        for a in sorted(areas, key=lambda a: -a["pct_cuadricula"]):
            col = COLOR_RESTR.get(a.get("nivel"), COLOR_RESTR["restringido"])
            for pol in _poligonos(a["_geom"]):
                _dibujar_poligono(dm, mr, pol, col + (70,), col + (255,), 3)
            if a["pct_cuadricula"] >= 0.5:
                rp = a["_geom"].representative_point()
                etq_srv.append((mr.geo_px(rp.x, rp.y), str(a["nombre"])[:42], a["pct_cuadricula"]))
        niveles = {a.get("nivel") for a in areas}
        if "prohibido" in niveles:
            srv_ley.append({"color": _hexc(COLOR_RESTR["prohibido"]), "texto": "No concesionable (ANP de uso indirecto, arqueológica, ANAP, defensa…)"})
        if "restringido" in niveles or not niveles:
            srv_ley.append({"color": _hexc(COLOR_RESTR["restringido"]), "texto": "Restringido: requiere autorización u opinión previa"})
        srv_datos = [[str(a["nombre"]), f"{a['tipo']} · {'no concesionable' if a.get('nivel') == 'prohibido' else 'restringido'} · "
                      f"{a['pct_cuadricula']} % de la cuadrícula", "lista"]
                     for a in sorted(areas, key=lambda a: -a["pct_cuadricula"])[:12]] or [["Áreas protegidas", "Ninguna en la cuadrícula"]]
        srv_datos.insert(0, ["Total en la cuadrícula", f"{min(100, sum(a['pct_cuadricula'] for a in areas)):.1f} % · {len(areas)} área(s)"])
    # ---- concesiones mineras (catastro de INGEMMET, en vivo)
    if tipo == "concesiones" and celda:
        import libres as lib
        try:
            cons = lib.concesiones(box(o, s, e, n))
        except Exception as ex:  # noqa: BLE001
            raise RuntimeError(f"No se pudo consultar el catastro minero (GEOCATMIN): {type(ex).__name__}") from ex
        for c_ in sorted(cons, key=lambda c: -c["ha_en_cuadricula"]):
            col = COLOR_ESTADO.get(c_["estado"], (217, 70, 239))
            for pol in _poligonos(c_["_geom"]):
                _dibujar_poligono(dm, mr, pol, col + (60,), col + (255,), 2)
            if c_["ha_en_cuadricula"] >= 40:
                rp = c_["_geom"].representative_point()
                etq_srv.append((mr.geo_px(rp.x, rp.y), str(c_["nombre"])[:24], c_["ha_en_cuadricula"]))
        nombre_est = {"titulado": "Concesión titulada", "en trámite (petitorio)": "Petitorio en trámite",
                      "extinguido": "Derecho extinguido (sin titular; falta publicar la libre denunciabilidad)"}
        for est, col in COLOR_ESTADO.items():
            if any(c_["estado"] == est for c_ in cons):
                srv_ley.append({"color": _hexc(col), "texto": nombre_est.get(est, est)})
        if any(c_["estado"] not in COLOR_ESTADO for c_ in cons):
            srv_ley.append({"color": "#d946ef", "texto": "Otros (cantera del Estado, bloqueado…)"})
        ha_con = sum(c_["ha_en_cuadricula"] for c_ in cons)
        srv_datos = [["Derechos mineros", f"{len(cons)} · {ha_con:,.0f} ha en la cuadrícula".replace(",", " ")]]
        srv_datos += [[f"{c_['nombre']} · {c_['codigo']}",
                       f"{c_.get('titular') or '—'} · {c_['estado']} · {c_['ha_en_cuadricula']:,.0f} ha".replace(",", " "), "lista"]
                      for c_ in sorted(cons, key=lambda c: -c["ha_en_cuadricula"])[:12]]
    # ---- contactos geológicos y rótulos (geología completa)
    if tipo == "geologia_completa" and unidades_geo:
        caja = box(o, s, e, n)
        for u in unidades_geo:
            for pol in _poligonos(u["geom"].intersection(caja)):
                for anillo in [pol.exterior, *pol.interiors]:
                    dm.line([mr.geo_px(x, y) for x, y in anillo.coords], fill=(40, 46, 56, 255), width=2)
        for u in unidades_geo:
            for parte in _poligonos(u["inter"]):
                if parte.area > 0 and u["etiqueta"]:
                    rp = parte.representative_point()
                    import geocatmin_rmi as _g2
                    etq_srv.append((mr.geo_px(rp.x, rp.y), u["etiqueta"], _g2.area_ha(parte)))
    # zonas A/B/C (relleno suave + borde)
    zonas = sorted(p.get("zonas") or [], key=lambda z: "CBA".index(z.get("clase", "C")) if z.get("clase") in "ABC" else 0)
    etiquetas = []
    for z in zonas:
        col = COLOR_CLASE.get(z.get("clase"), GRIS)
        try:
            g = shape(z["geometria"])
        except Exception:  # noqa: BLE001
            continue
        relleno = int(z.get("relleno", 70))
        for pol in getattr(g, "geoms", [g]):
            if pol.geom_type != "Polygon":
                continue
            ext = [mr.geo_px(x, y) for x, y in pol.exterior.coords]
            dm.polygon(ext, fill=col + (relleno,), outline=col + (255,), width=3 if relleno else 2)
            for h in pol.interiors:
                dm.polygon([mr.geo_px(x, y) for x, y in h.coords], fill=(0, 0, 0, 0), outline=col + (255,), width=2)
        if g.area > 0 and z.get("unidad"):
            rp = g.representative_point()
            # la FORMACIÓN, no el grupo («Grupo Goyllarisquizga - Formación Farrat» → «Fm. Farrat»)
            nom = str(z["unidad"]).split(" - ")[-1].replace("Formación ", "Fm. ").replace("Grupo ", "Gpo. ")
            etiquetas.append((mr.geo_px(rp.x, rp.y), nom[:26], g.area))
    mapa = Image.alpha_composite(mapa, capa)

    d = ImageDraw.Draw(mapa)
    f_eti = _fuente(15, True)
    puestas: list[tuple] = []          # recuadros ya ocupados: las etiquetas no se pisan
    etiquetas = etq_srv + etiquetas
    for (x, y), t, _ in sorted(etiquetas, key=lambda t: -t[2])[:45 if tipo in ("geologia_completa", "topografia") else 24]:
        bx = d.textbbox((x, y), t, font=f_eti, anchor="mm")
        bx = (bx[0] - 6, bx[1] - 4, bx[2] + 6, bx[3] + 4)
        if bx[0] < 6 or bx[1] < 6 or bx[2] > mr.W - 6 or bx[3] > mr.H - 6:
            continue
        if tipo == "geologia_completa" and celda:      # el rótulo entero dentro de la cuadrícula
            cx_ = [mr.geo_px(x_, y_) for x_, y_ in ((o, s), (e, s), (e, n), (o, n))]
            if bx[0] < max(c_[0] for c_ in (cx_[0], cx_[3])) + 4 or bx[2] > min(c_[0] for c_ in (cx_[1], cx_[2])) - 4                     or bx[1] < max(c_[1] for c_ in (cx_[2], cx_[3])) + 4 or bx[3] > min(c_[1] for c_ in (cx_[0], cx_[1])) - 4:
                continue
        if any(not (bx[2] < q[0] or bx[0] > q[2] or bx[3] < q[1] or bx[1] > q[3]) for q in puestas):
            continue
        puestas.append(bx)
        d.text((x, y), t, font=f_eti, fill=NEGRO, anchor="mm", stroke_width=3, stroke_fill=BLANCO)

    # borde de la cuadrícula
    if celda:
        pb = [mr.geo_px(x, y) for x, y in _contorno_area(celda, o, s, e, n)]
        d.line(pb + [pb[0]], fill=(10, 10, 10), width=6)
        d.line(pb + [pb[0]], fill=(220, 38, 38), width=3)

    # ---- cuadrículas de 100 ha y petitorios propuestos (11/12/2026)
    # en la lámina «petitorio» con la grilla de 1 km y las ha; en TODAS las demás, solo el contorno del petitorio
    # (pedido del usuario, 11/12/2026: «que esta área aparezca en todas las láminas, como la concesión»)
    if celda and (p.get("cuadriculas100") or p.get("petitorios")):
        _dibujar_petitorios(d, mr, p.get("cuadriculas100") or [], p.get("petitorios") or [], (o, s, e, n),
                            rejilla=tipo == "petitorio")

    # ---- concesiones elegidas por el usuario (03/12/2026): SOLO el borde, encima de todo, en todas las láminas
    con_sel =_dibujar_concesiones(d, mr, p.get("concesiones") or [], box(o, s, e, n) if celda else None)

    # ruta: tramos de colores, origen y destino
    if ruta:
        for b in ruta.get("bloques", []):
            col = COLOR_TRAMO.get(b["tipo"], GRIS)
            pts = [mr.geo_px(x, y) for x, y in b["geometria"]["coordinates"]]
            if len(pts) < 2:
                continue
            d.line(pts, fill=BLANCO, width=11, joint="curve")
            if b["tipo"] == "a_pie":
                for i in range(len(pts) - 1):   # punteado
                    (x1, y1), (x2, y2) = pts[i], pts[i + 1]
                    L = math.hypot(x2 - x1, y2 - y1)
                    k = 0.0
                    while k < L:
                        a, b2 = k / L, min(k + 14, L) / L
                        d.line([(x1 + (x2 - x1) * a, y1 + (y2 - y1) * a), (x1 + (x2 - x1) * b2, y1 + (y2 - y1) * b2)], fill=col, width=7)
                        k += 24
            else:
                d.line(pts, fill=col, width=7, joint="curve")
        f_pin = _fuente(17, True)
        for clave, color, letra in (("origen", (21, 128, 61), "A"), ("destino", (185, 28, 28), "B")):
            q = ruta[clave]
            x, y = mr.geo_px(q["lon"], q["lat"])
            d.ellipse([x - 17, y - 17, x + 17, y + 17], fill=color, outline=BLANCO, width=4)
            d.text((x, y), letra, font=f_pin, fill=BLANCO, anchor="mm")
            nom, fn = q.get("nombre", ""), _fuente(17, True)
            izq = x + 24 + d.textlength(nom, font=fn) > mr.W - 10      # no cortar el nombre en el borde
            d.text((x - 24, y) if izq else (x + 24, y), nom, font=fn, fill=NEGRO, anchor="rm" if izq else "lm",
                   stroke_width=4, stroke_fill=BLANCO)

    if rec:
        pausas_rec = _rec.dibujar(d, mr, rec, _fuente(17, True))
        srv_ley += _rec.leyenda(rec, pausas_rec)
        srv_datos += _rec.datos_lamina(rec, mr.zona)

    # ---- lugares citados por los boletines y canteras con química (evidencia_bib.puntos, 29/11/2026)
    if tipo == "lugares" and celda:
        import evidencia_bib as ev
        mat_ = p.get("material") or "arena_silicea"
        pts = ev.puntos(celda.get("base") or celda.get("codigo", ""), mat_)
        # leyenda según la materia prima (27/12/2026): con dolomita, caliza o feldespatos no se habla de vidrio ni de sílice
        silice_ = mat_ == "arena_silicea"
        nom_ = {"dolomita": "dolomita", "caliza": "caliza", "feldespato_k": "feldespato potásico",
                "feldespato_na": "feldespato sódico"}.get(mat_) or str(p.get("materia") or "la materia prima").lower()
        col_niv = {"alta": (22, 163, 74), "media": (217, 119, 6), "baja": (120, 120, 120), None: (37, 99, 235)}
        f_n = _fuente(15, True)
        for q in pts:
            x, y = mr.geo_px(q["lon"], q["lat"])
            if q["clase"] == "cantera":
                d.rectangle([x - 15, y - 15, x + 15, y + 15], fill=(192, 138, 74), outline=BLANCO, width=4)
            else:
                c_ = col_niv.get(q.get("nivel"), col_niv[None])
                d.ellipse([x - 16, y - 16, x + 16, y + 16], fill=c_, outline=BLANCO, width=4)
            d.text((x, y), str(q["n"]), font=f_n, fill=BLANCO, anchor="mm")
        if any(q["clase"] == "cantera" for q in pts):
            srv_ley.append({"color": "#c08a4a", "texto": "Cantera u ocurrencia con análisis químico (boletines de INGEMMET)" if silice_
                            else f"Muestra con análisis químico de {nom_} (INGEMMET y tablas de boletines)"})
        for niv, txt in (("alta", "Lugar citado: roca apta para vidrio" if silice_ else f"Lugar citado: lectura apta para {nom_}"),
                         ("media", "Lugar citado: aptitud media"), ("baja", "Lugar citado: aptitud baja"),
                         (None, "Lugar citado: cantera u ocurrencia silícea" if silice_ else f"Lugar citado: cantera u ocurrencia de {nom_}")):
            if any(q["clase"] == "lugar" and q.get("nivel") == niv for q in pts):
                srv_ley.append({"color": _hexc(col_niv[niv]), "texto": txt})
        srv_datos = [[f"{q['n']}. {q['nombre']}", " · ".join(x for x in (q.get("unidad"), q.get("detalle"), q.get("ref")) if x), "lista"]
                     for q in pts[:14]] or [["Lugares citados", "Ningún boletín de la biblioteca ubica un lugar silíceo en la cuadrícula" if silice_
                                             else f"Ningún documento de la biblioteca ubica un lugar con {nom_} en la cuadrícula"
                                             if mat_ in ("dolomita", "caliza", "feldespato_k", "feldespato_na")
                                             # materia prima del usuario: la app no busca sus lugares (27/12/2026)
                                             else f"La app ubica lugares citados solo para las materias primas de la planta; para "
                                                  f"{nom_}, buscar sus palabras en la Biblioteca"]]
        srv_datos.insert(0, ["Puntos", f"{sum(q['clase'] == 'cantera' for q in pts)} {'canteras' if silice_ else 'muestras'} con química · "
                                       f"{sum(q['clase'] == 'lugar' for q in pts)} lugares citados"])

    # ---- punto de destino de la ruta (27/12/2026): en TODAS las láminas, encima de todo; en la de ruta ya es la «B»
    pr = punto_ruta(p)
    punto_puesto = False
    if pr and not ruta:
        x_, y_ = mr.geo_px(pr["lon"], pr["lat"])
        if 4 <= x_ <= mr.W - 4 and 4 <= y_ <= mr.H - 4:
            dibujar_punto_ruta(d, x_, y_)
            punto_puesto = True

    # --- lámina
    lam = Image.new("RGB", (LW, LH), BLANCO)
    lam.paste(mapa.convert("RGB"), (mx0, my0))
    _anot: list = []
    d = _Lienzo(lam, _anot)               # texto seleccionable (invisible) en el PDF
    f8, f9, f10, f11 = _fuente(13), _fuente(15), _fuente(17), _fuente(19)
    f10b, f11b, f13b, f16b = _fuente(17, True), _fuente(19, True), _fuente(23, True), _fuente(28, True)

    # cuadrícula UTM con rótulos; en mapas de más de 250 km de ancho (rutas largas, varias zonas UTM) se rotula en
    # GRADOS: los estes UTM salían negativos («−200 000») fuera de la zona central
    ancho_km = (mr.X1 - mr.X0) / 1000
    if ancho_km > 250:
        lons, lats = mr.a_geo.transform([mr.X0, mr.X1, mr.X1, mr.X0], [mr.Y0, mr.Y0, mr.Y1, mr.Y1])
        o, e, s_, n = min(lons), max(lons), min(lats), max(lats)
        paso = 1 if max(e - o, n - s_) <= 8 else 2

        def cruce(pts, eje, valor):
            """Punto donde la polilínea cruza x (eje 0) o y (eje 1) = valor."""
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                v1, v2 = (x1, y1)[eje], (x2, y2)[eje]
                if (v1 - valor) * (v2 - valor) <= 0 and v1 != v2:
                    t = (valor - v1) / (v2 - v1)
                    return x1 + t * (x2 - x1), y1 + t * (y2 - y1)
            return None

        def grados(v, lat):
            return f"{abs(v):.0f}° {('S' if v < 0 else 'N') if lat else ('O' if v < 0 else 'E')}"

        for lon in range(math.ceil(o / paso) * paso, math.floor(e) + 1, paso):
            pts = [mr.geo_px(lon, s_ + (n - s_) * i / 60) for i in range(61)]
            dentro = [(mx0 + x, my0 + y) for x, y in pts if 0 <= x <= mw and 0 <= y <= mh]
            if len(dentro) > 1:
                d.line(dentro, fill=(120, 130, 140), width=1)
            for yb, yy, anc in ((0, my0 - 10, "mb"), (mh, my0 + mh + 10, "mt")):
                c = cruce(pts, 1, yb)
                if c and 0 <= c[0] <= mw:
                    d.text((mx0 + c[0], yy), grados(lon, False), font=f9, fill=NEGRO, anchor=anc)
        for lat in range(math.ceil(s_ / paso) * paso, math.floor(n) + 1, paso):
            pts = [mr.geo_px(o + (e - o) * i / 60, lat) for i in range(61)]
            dentro = [(mx0 + x, my0 + y) for x, y in pts if 0 <= x <= mw and 0 <= y <= mh]
            if len(dentro) > 1:
                d.line(dentro, fill=(120, 130, 140), width=1)
            for xb, xx, ang in ((0, mx0 - 26, 90), (mw, mx0 + mw + 26, 270)):
                c = cruce(pts, 0, xb)
                if c and 0 <= c[1] <= mh:
                    _texto_rotado(lam, (xx, my0 + c[1]), grados(lat, True), f9, angulo=ang)
    paso_m = 10 ** 9 if ancho_km > 250 else next((k for k in (500, 1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000, 200000, 250000, 500000)
                   if ancho_km * 1000 / k <= 7), 1000000)   # rutas largas (Cañete → sierra norte: ~700 km)
    gx = mr.X1 if ancho_km > 250 else math.ceil(mr.X0 / paso_m) * paso_m
    while gx < mr.X1:
        x, _ = mr.px(gx, mr.Y0)
        d.line([(mx0 + x, my0), (mx0 + x, my0 + mh)], fill=(120, 130, 140), width=1)
        for yy, anc in ((my0 - 10, "mb"), (my0 + mh + 10, "mt")):
            d.text((mx0 + x, yy), f"{gx:,.0f}".replace(",", " "), font=f9, fill=NEGRO, anchor=anc)
        d.line([(mx0 + x, my0 - 6), (mx0 + x, my0)], fill=NEGRO, width=2)
        d.line([(mx0 + x, my0 + mh), (mx0 + x, my0 + mh + 6)], fill=NEGRO, width=2)
        gx += paso_m
    gy = mr.Y1 if ancho_km > 250 else math.ceil(mr.Y0 / paso_m) * paso_m
    while gy < mr.Y1:
        _, y = mr.px(mr.X0, gy)
        d.line([(mx0, my0 + y), (mx0 + mw, my0 + y)], fill=(120, 130, 140), width=1)
        t = f"{gy:,.0f}".replace(",", " ")
        _texto_rotado(lam, (mx0 - 26, my0 + y), t, f9, angulo=90)
        _texto_rotado(lam, (mx0 + mw + 26, my0 + y), t, f9, angulo=270)
        d.line([(mx0 - 6, my0 + y), (mx0, my0 + y)], fill=NEGRO, width=2)
        d.line([(mx0 + mw, my0 + y), (mx0 + mw + 6, my0 + y)], fill=NEGRO, width=2)
        gy += paso_m
    d.rectangle([mx0, my0, mx0 + mw, my0 + mh], outline=TINTA, width=3)
    d.rectangle([mx0 - ROT + 8, my0 - ROT + 8, mx0 + mw + ROT - 8, my0 + mh + ROT - 8], outline=TINTA, width=2)
    d.rectangle([mx0 - ROT + 13, my0 - ROT + 13, mx0 + mw + ROT - 13, my0 + mh + ROT - 13], outline=LINEA, width=1)

    # norte (rosa sobria)
    nx, ny = mx0 + 70, my0 + 78
    d.ellipse([nx - 46, ny - 46, nx + 46, ny + 46], fill=(255, 255, 255), outline=NEGRO, width=2)
    d.polygon([(nx, ny - 40), (nx - 16, ny + 6), (nx, ny - 4)], fill=NEGRO)
    d.polygon([(nx, ny - 40), (nx + 16, ny + 6), (nx, ny - 4)], fill=BLANCO, outline=NEGRO)
    d.polygon([(nx, ny + 40), (nx - 16, ny - 6), (nx, ny + 4)], fill=BLANCO, outline=NEGRO)
    d.polygon([(nx, ny + 40), (nx + 16, ny - 6), (nx, ny + 4)], fill=NEGRO)
    d.text((nx, ny - 54), "N", font=f13b, fill=NEGRO, anchor="mb", stroke_width=3, stroke_fill=BLANCO)

    # escala numérica (impresa en A3) y gráfica
    esc = (mr.X1 - mr.X0) / (mw / 150 * 0.0254)
    esc_red = next((v for v in (5000, 10000, 20000, 25000, 50000, 75000, 100000, 150000, 200000, 250000, 500000, 1000000,
                                2000000, 2500000, 3000000, 4000000, 5000000) if v >= esc * 0.92),
                   int(math.ceil(esc / 1e6) * 1e6))
    km_px = mw / ancho_km
    largo = next((k for k in (0.5, 1, 2, 4, 5, 10, 20, 40, 50, 100, 200, 250, 500) if k * km_px >= mw * 0.22), 1000)
    seg = largo * km_px / 4
    ex, ey = mx0 + 40, my0 + mh - 56
    d.rectangle([ex - 20, ey - 44, ex + 4 * seg + 66, ey + 40], fill=(255, 255, 255), outline=LINEA)
    d.rectangle([ex - 20, ey - 44, ex - 16, ey + 40], fill=COBRE)
    d.text((ex, ey - 34), f"Escala 1:{esc_red:,}".replace(",", " ") + " (impresa en A3)", font=f10b, fill=TINTA)
    for i in range(4):
        d.rectangle([ex + i * seg, ey, ex + (i + 1) * seg, ey + 11], fill=TINTA if i % 2 == 0 else BLANCO, outline=TINTA)
    for i in range(5):
        v = largo * i / 4
        d.text((ex + i * seg, ey + 16), f"{v:g}".replace(".", ","), font=f8, fill=NEGRO, anchor="mt")
    d.text((ex + 4 * seg + 14, ey + 16), "km", font=f8, fill=NEGRO, anchor="lt")

    # --- columna derecha
    cx0, cx1 = LW - M - COL, LW - M
    y = M
    titulo = (p.get("titulo") or "MAPA").upper()
    d.rectangle([cx0, y, cx1, y + 64], fill=TINTA)
    d.rectangle([cx0, y + 60, cx1, y + 64], fill=COBRE)
    for i, l in enumerate(_envolver(titulo, f13b, COL - 30, d)[:2]):
        d.text(((cx0 + cx1) / 2, y + (30 if len(_envolver(titulo, f13b, COL - 30, d)) == 1 else 17 + 26 * i)), l,
               font=f13b, fill=BLANCO, anchor="mm")
    y += 80

    # ubicación: Perú por departamentos
    lug = lugar(lat_c, lon_c)
    alto_ub = 430
    _panel(d, cx0, y, cx1, y + alto_ub, "UBICACIÓN", f10b)
    deps = _adm()["dep"]
    if deps:
        todo = unary_union([g for _, g in deps])
        bo, bs, be, bn = todo.bounds
        ix0, iy0, iw, ih = cx0 + 20, y + 44, COL - 40, alto_ub - 60
        k = min(iw / (be - bo), ih / (bn - bs))
        ox, oy = ix0 + (iw - (be - bo) * k) / 2, iy0 + (ih - (bn - bs) * k) / 2
        P = lambda lo, la: (ox + (lo - bo) * k, oy + (bn - la) * k)  # noqa: E731
        for nom, g in deps:
            col = (226, 190, 140) if _nombre_dep(nom) == lug["departamento"] else (234, 237, 241)
            for pol in getattr(g, "geoms", [g]):
                if pol.geom_type == "Polygon":
                    d.polygon([P(*c) for c in pol.exterior.coords], fill=col, outline=(160, 170, 184))
        px_, py_ = P(lon_c, lat_c)
        d.rectangle([px_ - 7, py_ - 7, px_ + 7, py_ + 7], outline=(185, 28, 28), width=3)
        d.text((cx1 - 14, y + alto_ub - 12), f"Departamento de {lug['departamento']}", font=f9, fill=TINTA_S, anchor="rb")
    y += alto_ub + 14

    # leyenda
    leyenda = srv_ley + list(p.get("leyenda") or [])
    # zonas solo con contorno (láminas de satélite): en la leyenda también van como contorno
    if p.get("zonas") and all(not z.get("relleno") for z in p["zonas"]):
        leyenda = [({**it, "forma": "borde"} if str(it.get("texto", "")).startswith("Zona ") else it) for it in leyenda]
    if celda:
        leyenda.append({"color": "#dc2626", "forma": "borde", "texto": f"Área analizada: concesión {celda['nombre']}" if celda.get("poligono")
                        else f"Cuadrícula 1:25 000 {celda.get('codigo', '')}"})
    # arriba de todo: en láminas con leyendas largas (geología completa) lo del final se corta
    leyenda[:0] = [{"color": _hexc(COLOR_CONC_SEL), "forma": "borde", "texto": f"Concesión {c_['nombre']} ({c_['codigo']}) · {c_['estado']}"}
                   for c_ in con_sel] + ([{"color": _hexc(COLOR_PUNTO_RUTA), "forma": "punto",
                                          "texto": texto_punto_ruta(pr, mr.zona)}] if punto_puesto else [])
    if celda and tipo != "petitorio":
        for pt_ in [x for x in (p.get("petitorios") or []) if len(x.get("vertices") or []) >= 3][::-1]:
            nc_ = len(pt_.get("cuadriculas") or [])
            leyenda.insert(0, {"color": _hexc(COLOR_PET_PROPIO if pt_.get("propio") else COLOR_PETITORIO), "forma": "borde",
                               "texto": f"{'Mi petitorio' if pt_.get('propio') else 'Petitorio propuesto P' + str(pt_.get('n', ''))} · {nc_} cuadrícula{'s' if nc_ != 1 else ''} de 100 ha ({nc_ * 100} ha)"})
    if ruta:
        for t in ("pista", "trocha", "a_pie"):
            if any(b["tipo"] == t for b in ruta.get("bloques", [])):
                leyenda.append({"color": COLOR_TRAMO[t], "texto": NOMBRE_TRAMO[t], "forma": "linea" if t != "a_pie" else "punteada"})
    datos = list(p.get("datos") or []) + srv_datos
    tabla = ruta.get("bloques") if ruta else None
    y_fin_col = LH - M - MEMBRETE - 20
    def alto_item(it):
        if it.get("forma") == "titulo":
            return 30
        return 14 + 20 * max(1, min(3, len(_envolver(it.get("texto", ""), f9, COL - 104, d))))
    tope = int((y_fin_col - y) * (0.62 if any(it.get("forma") == "titulo" for it in leyenda) else 0.5))
    alto_ley = min(52 + sum(alto_item(it) for it in leyenda), tope if (datos or tabla) else y_fin_col - y)
    _panel(d, cx0, y, cx1, y + alto_ley, "LEYENDA", f10b)
    ly = y + 46
    for it in leyenda:
        if ly + alto_item(it) > y + alto_ley:
            d.text((cx0 + 16, ly + 2), "… (ver la página de descripción)" if tipo == "geologia_completa" else "…", font=f8, fill=GRIS)
            break
        forma = it.get("forma", "caja")
        if forma == "titulo":
            d.text((cx0 + 16, ly + 8), it.get("texto", ""), font=f9, fill=GRIS)
            d.line([(cx0 + 16, ly + 28), (cx1 - 16, ly + 28)], fill=GRIS_C, width=1)
            ly += 30
            continue
        col = _hex(it.get("color", "#888"))
        if forma == "rumbo":
            d.line([(cx0 + 22, ly + 14), (cx0 + 62, ly + 14)], fill=NEGRO, width=4)
            d.line([(cx0 + 42, ly + 14), (cx0 + 42, ly + 26)], fill=NEGRO, width=4)
            d.text((cx0 + 50, ly + 22), "45", font=f8, fill=NEGRO, anchor="lm")
        elif forma == "borde":
            d.rectangle([cx0 + 16, ly + 3, cx0 + 60, ly + 25], outline=col, width=4)
        elif forma == "punto":
            dibujar_punto_ruta(d, cx0 + 38, ly + 14, r=10)
        elif forma in ("circulo", "marca"):     # inicio/fin y fotos del recorrido (la marca lleva la flecha del rumbo)
            cx_, cy_ = cx0 + 38, ly + 14
            if forma == "marca":
                import recorrido as _rec2
                d.polygon(_rec2._punta(cx_, cy_, 45, 11, 10), fill=col)
            d.ellipse([cx_ - 13, cy_ - 13, cx_ + 13, cy_ + 13], fill=col, outline=(40, 40, 40), width=2)
            if it.get("simbolo"):
                d.text((cx_, cy_), str(it["simbolo"])[:2], font=_fuente(14, True), fill=BLANCO, anchor="mm")
        elif forma in ("linea", "punteada"):
            if forma == "linea":
                d.line([(cx0 + 16, ly + 14), (cx0 + 60, ly + 14)], fill=col, width=7)
            else:
                for k2 in range(0, 44, 14):
                    d.line([(cx0 + 16 + k2, ly + 14), (cx0 + 24 + k2, ly + 14)], fill=col, width=7)
        else:
            d.rectangle([cx0 + 16, ly + 2, cx0 + 76, ly + 28], fill=col, outline=TINTA_S)
            if it.get("simbolo"):
                d.text((cx0 + 46, ly + 15), it["simbolo"][:9], font=f8, fill=NEGRO, anchor="mm")
        lineas = _envolver(it.get("texto", ""), f9, COL - 104, d)[:3]
        for i, l in enumerate(lineas):
            d.text((cx0 + 88, ly + 4 + 20 * i), l, font=f9, fill=NEGRO)
        ly += alto_item(it)
    y += alto_ley + 14

    # datos o tabla de la ruta
    if tabla is not None or datos:
        d.rectangle([cx0, y, cx1, y_fin_col], outline=LINEA, width=1)
        nota = ("Nota: información referencial elaborada con datos públicos (INGEMMET, ESA Copernicus y otros). "
                "Verificar en campo y en INGEMMET antes de cualquier petitorio o inversión. Los índices satelitales "
                "describen la superficie; no reemplazan el muestreo ni el análisis de laboratorio.")
        lin = _envolver(nota, f8, COL - 32, d)
        alto_nota = 19 * len(lin) + 10          # la nota va al pie: lo demás termina antes
        alto_acc = 0
        if tabla is not None:
            alto_acc = 300                       # recuadro «acceso y ubicación» (camión, coordenadas, QR de Google Maps)
            alto_nota += alto_acc
            _panel(d, cx0, y, cx1, y_fin_col, "TRAMOS DE LA RUTA", f10b)
            ty = y + 48
            cols = [cx0 + 14, cx0 + 60, cx0 + 230, cx1 - 14]
            d.rectangle([cx0 + 8, ty - 6, cx1 - 8, ty + 24], fill=(236, 240, 244))
            for xx, t, an in zip(cols, ("N°", "Tipo", "Vía / detalle", "km"), ("la", "la", "la", "ra")):
                d.text((xx, ty), t, font=f10b, fill=NEGRO, anchor=an)
            ty += 32
            for i, b in enumerate(tabla, 1):
                if ty + 24 > y_fin_col - 92 - alto_nota:
                    d.text((cols[0], ty), f"… {len(tabla) - i + 1} tramos más", font=f9, fill=GRIS)
                    ty += 24
                    break
                d.rectangle([cols[0], ty + 4, cols[0] + 12, ty + 16], fill=COLOR_TRAMO.get(b["tipo"], GRIS))
                d.text((cols[0] + 20, ty), str(i), font=f9, fill=NEGRO)
                d.text((cols[1], ty), NOMBRE_TRAMO.get(b["tipo"], b["tipo"]), font=f9, fill=NEGRO)
                via = ", ".join(b.get("vias") or []) or (b.get("detalle") or "—")
                d.text((cols[2], ty), via[:26], font=f9, fill=GRIS)
                d.text((cols[3], ty), f"{b['km']:.2f}".replace(".", ","), font=f9, fill=NEGRO, anchor="ra")
                ty += 26
            ty = max(ty + 6, y_fin_col - 86 - alto_nota)
            d.line([(cx0 + 8, ty), (cx1 - 8, ty)], fill=NEGRO, width=1)
            for t, v in (("Distancia total por la ruta", ruta.get("km_total")),
                         ("Distancia en línea recta", ruta.get("km_linea_recta"))):
                d.text((cols[0], ty + 10), t, font=f10b, fill=NEGRO)
                d.text((cols[3], ty + 10), f"{v} km".replace(".", ","), font=f10b, fill=NEGRO, anchor="ra")
                ty += 32
            _acceso_ruta(lam, d, ruta, cx0, cx1, y_fin_col - alto_nota + 4, alto_acc - 12)
        else:
            _panel(d, cx0, y, cx1, y_fin_col, "DATOS", f10b)
            ty = y + 48
            for fila in datos:
                k2, v = fila[0], fila[1]
                if len(fila) > 2 and fila[2] == "lista":
                    # dos líneas a todo el ancho: nombre en negrita y detalle debajo
                    l1 = _envolver(str(k2), f9, COL - 34, d)[:1]
                    l2 = _envolver(str(v), f8, COL - 34, d)[:2]
                    alto = 22 + 18 * len(l2) + 6
                    if ty + alto > y_fin_col - 8 - alto_nota:
                        break
                    d.text((cx0 + 16, ty), l1[0] if l1 else "", font=_fuente(15, True), fill=NEGRO)
                    for i, l in enumerate(l2):
                        d.text((cx0 + 16, ty + 22 + 18 * i), l, font=f8, fill=GRIS)
                    ty += alto
                    d.line([(cx0 + 12, ty - 3), (cx1 - 12, ty - 3)], fill=GRIS_C, width=1)
                    continue
                lk = _envolver(str(k2), f9, 220, d)[:2]
                lv = _envolver(str(v), f10b, COL - 280, d)[:4]   # se mide con la negrita (la 1.ª línea va en negrita)
                alto = 10 + 20 * max(len(lk), len(lv))
                if ty + alto > y_fin_col - 8 - alto_nota:
                    break
                for i, l in enumerate(lk):
                    d.text((cx0 + 16, ty + 20 * i), l, font=f9, fill=GRIS)
                for i, l in enumerate(lv):
                    d.text((cx1 - 16, ty + 20 * i), l, font=f10b if i == 0 else f9, fill=NEGRO, anchor="ra")
                ty += alto
        for i, l in enumerate(lin):
            d.text((cx0 + 16, y_fin_col - 14 - (len(lin) - i) * 19), l, font=f8, fill=GRIS)

    # --- cajetín
    lugar_txt = f"{lug['provincia']}, {lug['departamento']}" if lug["provincia"] != "—" else lug["departamento"]
    _cajetin(lam, p, titulo, lugar_txt, mr.zona, f"1:{esc_red:,}".replace(",", " "))
    return png_con_texto([lam], [_anot])


def descripcion_geologica(p: dict) -> bytes:
    """Página A3 de texto: cada unidad geológica de la cuadrícula con su color, símbolo, nombre, litología, área y la
    DESCRIPCIÓN completa de la carta (GEOCATMIN). Mismo membrete que las láminas."""
    import geocatmin_rmi as g
    celda = p["celda"]
    o, s_, e, n = celda["oeste"], celda["sur"], celda["este"], celda["norte"]
    esc = p.get("escala") or "50K"
    uds = _geologia_unidades(box(o, s_, e, n), esc)
    por: dict[str, dict] = {}
    for u in sorted(uds, key=lambda u: -u["ha"]):
        k = u["etiqueta"] or u["unidad"]
        x = por.setdefault(k, {**u, "ha": 0.0})
        x["ha"] += u["ha"]
    # colores: los mismos de la lámina (se exporta la geología en la misma extensión)
    mr = Marco(o, s_, e, n, 1200, 900, margen=0.06)
    from mapa_geologico import CONFIG as _CFG
    cfg = _CFG.get(esc, _CFG["50K"])
    img = _exportar(f"{g.BASE}/{cfg['servicio']}/MapServer/export", mr.bbox, mr.epsg, (mr.W, mr.H), layers=f"show:{cfg['capa']}")
    ga = np.asarray(img) if img is not None else None
    for x in por.values():
        x["color"] = (200, 200, 200)
        if ga is not None:
            pt = x["inter"].representative_point()
            cx, cy = (int(v) for v in mr.geo_px(pt.x, pt.y))
            ven = ga[max(0, cy - 7):cy + 8, max(0, cx - 7):cx + 8].reshape(-1, 4)
            ven = ven[ven[:, 3] > 200]
            if len(ven) >= 10:
                x["color"] = tuple(int(v) for v in np.median(ven[:, :3], axis=0))
    unidades = orden_estratigrafico(list(por.values()))

    def edad_de(u):
        return " · ".join(x for x in (edad_txt(u), u.get("piso"),
                                     f"{u['emax']:g}–{u['emin']:g} Ma" if u.get("emin") is not None else "") if x) or "—"

    def espesor_de(u):
        return " · ".join(x for x in ((f"{u['grosor']} m" if u.get("grosor") else ""), u.get("ambiente") or "") if x) or "—"

    cap = captura_activa()
    if cap is not None:          # informe en Word: la misma tabla, como tabla de Word en hoja apaisada
        cap.append({"tipo": "texto", "apaisada": True, "titulo": f"Descripción de las unidades geológicas · {nombre_area(celda)}",
                    "fuente": "INGEMMET · geología integrada (GEOCATMIN)", "secciones": [{"tabla": {
                        "cab": ["Símbolo", "Unidad", "Edad", "Litología",
                                "Descripción (carta 1:" + ("50 000)" if esc == "50K" else "100 000)"), "Espesor · ambiente", "Área"],
                        "anchos": [0.07, 0.15, 0.12, 0.14, 0.36, 0.1, 0.06],
                        "filas": [[u["etiqueta"] or "—", u["unidad"] or "—", edad_de(u), u["lito"] or "—", u["descripcion"] or "—",
                                   espesor_de(u), f"{u['ha']:,.0f} ha".replace(",", " ")] for u in unidades],
                        "colores": [list(u["color"]) for u in unidades]}}]})
        return b""

    lam = Image.new("RGB", (LW, LH), BLANCO)
    _anot: list = []
    d = _Lienzo(lam, _anot, vector=bool(p.get("_vector")))
    f9, f10, f10b, f11b, f13b = _fuente(15), _fuente(17), _fuente(17, True), _fuente(19, True), _fuente(23, True)
    titulo = f"DESCRIPCIÓN DE LAS UNIDADES GEOLÓGICAS · {nombre_area(celda).upper()}"
    p = {**p, "subtitulo": ""}
    d.rectangle([M, M, LW - M, M + 64], fill=TINTA)
    d.rectangle([M, M + 60, LW - M, M + 64], fill=COBRE)
    d.text((LW / 2, M + 30), titulo, font=f13b, fill=BLANCO, anchor="mm")
    y = M + 84
    # color+símbolo · unidad · edad · litología · descripción · espesor/ambiente · área
    cols = [M + 12, M + 96, M + 470, M + 800, M + 1080, LW - M - 330, LW - M - 130]
    d.rectangle([M, y, LW - M, y + 36], fill=(236, 240, 244))
    for xx, t in zip(cols[1:], ("UNIDAD", "EDAD", "LITOLOGÍA", "DESCRIPCIÓN (carta 1:" + ("50 000)" if esc == "50K" else "100 000)"), "ESPESOR · AMBIENTE")):
        d.text((xx, y + 9), t, font=f10b, fill=NEGRO)
    d.text((LW - M - 16, y + 9), "ÁREA", font=f10b, fill=NEGRO, anchor="ra")
    y += 44
    y_fin = LH - M - MEMBRETE - 20
    for u in unidades:
        nom = u["unidad"] or "—"
        lin_nom = _envolver(nom, f10, cols[2] - cols[1] - 16, d)[:3]
        lin_edad = _envolver(edad_de(u), f9, cols[3] - cols[2] - 16, d)[:4]
        lin_lit = _envolver(u["lito"] or "—", f9, cols[4] - cols[3] - 16, d)[:3]
        lin_des = _envolver(u["descripcion"] or "—", f9, cols[5] - cols[4] - 16, d)
        lin_esp = _envolver(espesor_de(u), f9, cols[6] - cols[5] - 16, d)[:4]
        alto = max(len(lin_nom) * 22, len(lin_edad) * 20, len(lin_lit) * 20, len(lin_des) * 20, len(lin_esp) * 20, 30) + 14
        if y + alto > y_fin:
            lin_des = lin_des[: max(1, (y_fin - y - 14) // 20)]
            alto = max(len(lin_nom) * 22, len(lin_edad) * 20, len(lin_lit) * 20, len(lin_des) * 20, 30) + 14
            if y + alto > y_fin:
                d.text((cols[1], y + 4), f"… y {len(unidades) - unidades.index(u)} unidades más (ver GEOCATMIN)", font=f9, fill=GRIS)
                break
        d.rectangle([cols[0], y + 4, cols[0] + 72, y + 32], fill=tuple(u["color"]), outline=NEGRO)
        d.text((cols[0] + 36, y + 18), (u["etiqueta"] or "—")[:9], font=_fuente(14, True), fill=NEGRO, anchor="mm")
        for i, l in enumerate(lin_nom):
            d.text((cols[1], y + 4 + 22 * i), l, font=f10, fill=NEGRO)
        for i, l in enumerate(lin_edad):
            d.text((cols[2], y + 5 + 20 * i), l, font=f9, fill=NEGRO)
        for i, l in enumerate(lin_lit):
            d.text((cols[3], y + 5 + 20 * i), l, font=f9, fill=NEGRO)
        for i, l in enumerate(lin_des):
            d.text((cols[4], y + 5 + 20 * i), l, font=f9, fill=GRIS)
        for i, l in enumerate(lin_esp):
            d.text((cols[5], y + 5 + 20 * i), l, font=f9, fill=NEGRO)
        d.text((LW - M - 16, y + 4), f"{u['ha']:,.0f} ha".replace(",", " "), font=f10, fill=NEGRO, anchor="ra")
        y += alto
        d.line([(M, y), (LW - M, y)], fill=GRIS_C, width=1)
    d.rectangle([M, M + 84, LW - M, y_fin], outline=NEGRO, width=2)

    lug = lugar((s_ + n) / 2, (o + e) / 2)
    lugar_txt = f"{lug['provincia']}, {lug['departamento']}" if lug["provincia"] != "—" else lug["departamento"]
    _cajetin(lam, {**p, "fuente": "INGEMMET · geología integrada (GEOCATMIN)"}, titulo, lugar_txt, mr.zona, "—")
    return png_con_texto([lam], [_anot])


# ------------------------------------------------------------------ INFORME DE INVESTIGACIÓN (25/12/2026)
# Pedido del usuario: «haz el informe PDF con láminas más presentable, que sea de investigación». Las PÁGINAS DE TEXTO
# llevan cornisa, número y nombre del capítulo, texto justificado en tipografía serif (DejaVu Serif, en backend/fonts,
# misma licencia libre que DejaVu Sans) y un pie delgado con «Página N de T»; las LÁMINAS de mapa conservan su cajetín
# técnico (solo suman el número de página).
# 26/12/2026 (pedido del usuario: «el informe de hoja en hoja vertical, no en horizontal; en horizontal caben dos hojas
# verticales»): las páginas de TEXTO son A4 VERTICAL (1240 × 1754 px a 150 ppp = mismo alto que la lámina A3 apaisada)
# en una columna, y continúan en la hoja siguiente si no caben. Las láminas de mapa siguen en A3 apaisado.
PW, PH = 1240, 1754                  # A4 vertical a 150 ppp
PM = 56                              # margen de la cornisa y del pie
PX = 100                             # margen lateral del texto
TEXTO_W = PW - 2 * PX                # ancho de la columna de texto (1040 px)
CABEZA = 176                         # cornisa + título del capítulo (primera hoja)
CABEZA_C = 74                        # cornisa + «(continuación)» (hojas siguientes)
PIE = 70                             # pie de las hojas de texto
CUERPO_1 = (PH - PM - PIE - 24) - (PM + CABEZA + 30)   # alto útil de la primera hoja
MAX_HOJAS = 14                       # tope de hojas por página de texto
CAJA_NUM = "Página 188 de 188"       # lugar reservado en el pie para el número


def _serif(tam: int, negrita: bool = False, cursiva: bool = False):
    nombre = "DejaVuSerif-Bold.ttf" if negrita else "DejaVuSerif-Italic.ttf" if cursiva else "DejaVuSerif.ttf"
    try:
        return ImageFont.truetype(os.path.join(AQUI, "fonts", nombre), tam)
    except OSError:
        return _fuente(tam, negrita)


def _oblicua(tam: int):
    try:
        return ImageFont.truetype(os.path.join(AQUI, "fonts", "DejaVuSans-Oblique.ttf"), tam)
    except OSError:
        return _fuente(tam)


def _cortar(d: ImageDraw.ImageDraw, texto: str, fuente, ancho: float) -> str:
    """Texto recortado con «…» para que quepa en `ancho` px."""
    t = str(texto or "")
    if d.textlength(t, font=fuente) <= ancho:
        return t
    while t and d.textlength(t + "…", font=fuente) > ancho:
        t = t[:-1]
    return t.rstrip(" ,;·") + "…"


def _linea_justificada(d: ImageDraw.ImageDraw, x, y, linea: str, fuente, ancho: float, color=NEGRO):
    """Línea de párrafo justificada: los huecos entre palabras se reparten hasta el margen derecho."""
    pals = _palabras(linea)
    if len(pals) < 2:
        d.text((x, y), linea, font=fuente, fill=color)
        return
    anchos = [d.textlength(w, font=fuente) for w in pals]
    hueco = (ancho - sum(anchos)) / (len(pals) - 1)
    if hueco > 3.2 * d.textlength(" ", font=fuente):       # línea corta: sin justificar (huecos feos)
        d.text((x, y), linea, font=fuente, fill=color)
        return
    xx = x
    for w, a in zip(pals, anchos):
        d.text((xx, y), w, font=fuente, fill=color)
        xx += a + hueco


def lugar_de(celda: dict) -> tuple[str, int]:
    """(«Provincia, Departamento», zona UTM) del centro del área."""
    ce = celda or {}
    if ce.get("sur") is None:
        return "", 18
    la, lo = (ce["sur"] + ce["norte"]) / 2, (ce["oeste"] + ce["este"]) / 2
    q = lugar(la, lo)
    return (f"{q['provincia']}, {q['departamento']}" if q["provincia"] != "—" else q["departamento"]), int((lo + 180) // 6) + 1


def cabecera_doc(d: ImageDraw.ImageDraw, p: dict, titulo: str, lugar_txt: str = "", continua: bool = False) -> int:
    """Cornisa («INFORME TÉCNICO DE INVESTIGACIÓN» · área · lugar) y título de la página con su capítulo
    (p["capitulo"] = {n, titulo, sub}) en la hoja A4 vertical. En las hojas que siguen (`continua`) solo la cornisa y
    una línea «… (continuación)». Devuelve la y donde empieza el cuerpo."""
    c = p.get("celda") or {}
    xi, xd = PX, PW - PX
    yc = PM + 10
    izq = p.get("cornisa") or "INFORME TÉCNICO DE INVESTIGACIÓN"
    f_c = _fuente(14, True)
    d.text((xi, yc), izq, font=f_c, fill=COBRE_O, anchor="lm")
    area = p.get("subtitulo") or (nombre_area(c)[:1].upper() + nombre_area(c)[1:] if c.get("codigo") else "")
    der = " · ".join(x for x in (area, lugar_txt) if x and x != "—")
    disp = xd - xi - d.textlength(izq, font=f_c) - 30
    d.text((xd, yc), _cortar(d, der, _fuente(14), disp), font=_fuente(14), fill=TINTA_S, anchor="rm")
    d.line([(xi, yc + 18), (xd, yc + 18)], fill=LINEA, width=1)
    if c.get("codigo"):                                    # el área ya va en la cornisa
        suf = " · " + nombre_area(c)
        if titulo.lower().endswith(suf.lower()):
            titulo = titulo[: -len(suf)]
    cap = p.get("capitulo") or {}
    if continua:
        ref = (f"Capítulo {cap['n']} · " if cap.get("n") else "") + (f"{cap['sub']} " if cap.get("sub") else "") + titulo
        f_r = _serif(19, cursiva=True)
        y1 = PM + CABEZA_C
        d.text((xi, y1 - 22), _cortar(d, ref, f_r, xd - xi - 160) + " (continuación)", font=f_r, fill=TINTA_S, anchor="ls")
        d.line([(xi, y1), (xd, y1)], fill=TINTA, width=1)
        return y1 + 24
    x, y = xi, PM + 44
    if cap.get("n"):
        num = str(cap["n"])
        f_n = _serif(80, True)
        d.text((x, y - 10), num, font=f_n, fill=COBRE, anchor="lt")
        x += d.textlength(num, font=f_n) + 32
        d.line([(x - 16, y), (x - 16, y + 100)], fill=LINEA, width=2)
        d.text((x, y + 2), _cortar(d, f"CAPÍTULO {num} · {str(cap.get('titulo') or '').upper()}", _fuente(15, True), xd - x),
               font=_fuente(15, True), fill=TINTA_S, anchor="lt")
        y += 32
    else:
        y += 36                                            # sin capítulo: el título baja (no queda un hueco abajo)
    tit = (f"{cap['sub']}   " if cap.get("sub") else "") + titulo
    ancho = xd - x
    ft = _serif(40 if cap.get("n") else 44, True)
    while d.textlength(tit, font=ft) > ancho and ft.size > 30:
        ft = _serif(ft.size - 2, True)
    lin = _envolver(tit, ft, ancho, d) if d.textlength(tit, font=ft) > ancho else [tit]
    for i, t in enumerate(lin[:2]):
        if i == 1 and len(lin) > 2:
            t = _cortar(d, t + " " + " ".join(lin[2:]), ft, ancho)
        d.text((x, y + i * int(ft.size * 1.18)), t, font=ft, fill=TINTA, anchor="lt")
    y1 = PM + CABEZA
    d.line([(xi, y1), (xd, y1)], fill=TINTA, width=2)
    d.rectangle([xi, y1 - 3, xi + 200, y1 + 2], fill=COBRE)
    return y1 + 30


def _texto_numero(p: dict, k: int = 0, n: int = 1) -> str:
    """«Página N de T» de la hoja k (0, 1, …) de una página de texto que ocupa n hojas."""
    pag, tot = p.get("pagina"), p.get("paginas")
    if pag and tot:
        return f"Página {int(pag) + k} de {tot}"
    if str(p.get("lamina") or "").strip() not in ("", "—"):
        if n > 1:
            return f"Página {p['lamina']} ({k + 1}/{n})"
        return f"Página {p['lamina']}" + (f" de {p['total']}" if p.get("total") else "")
    return ""


def _caja_numero(d: ImageDraw.ImageDraw, txt: str):
    """Caja azul tinta con «Página N de T» a la derecha del pie (A4 vertical)."""
    y = PH - PM - PIE
    fb = _fuente(16, True)
    w = d.textlength(txt, font=fb) + 40
    xr = PW - PX
    d.rectangle([xr - w, y + 16, xr, y + 54], fill=TINTA)
    d.rectangle([xr - w, y + 51, xr, y + 54], fill=COBRE)
    d.text((xr - w / 2, y + 34), txt, font=fb, fill=BLANCO, anchor="mm")


def pie_doc(d: ImageDraw.ImageDraw, p: dict, numero: str | None = None):
    """Pie de las hojas de texto: empresa · proyecto y, debajo, autor · fuente · fecha; a la derecha «Página N de T»
    (`numero`; None = se deja el lugar para estampar el número después con `estampar_numero`)."""
    y = PH - PM - PIE
    d.line([(PX, y), (PW - PX, y)], fill=LINEA, width=1)
    f = _fuente(14)
    reserva = d.textlength(CAJA_NUM, font=_fuente(16, True)) + 40 + 26
    if numero:
        _caja_numero(d, numero)
    disp = PW - 2 * PX - reserva
    izq = " · ".join(x for x in (p.get("empresa"), p.get("proyecto")) if x)
    der = " · ".join(x for x in ((f"Elaborado por {p['autor']}" if p.get("autor") else ""),
                                  (f"Fuente: {p['fuente']}" if p.get("fuente") else ""), f"{date.today():%d/%m/%Y}") if x)
    if izq:
        d.text((PX, y + 24), _cortar(d, izq, _fuente(14, True), disp), font=_fuente(14, True), fill=TINTA_S, anchor="lm")
    d.text((PX, y + 48 if izq else y + 34), _cortar(d, der, f, disp), font=f, fill=GRIS, anchor="lm")


def estampar_numero(png_o_img, texto: str, tramos: list | None = None, vector: bool = False):
    """Pone «Página N de T» en el pie de una hoja de texto generada sin número (`_sin_numero`). Con `tramos` el número
    queda anotado para el PDF (con `vector` lo escribe el PDF, como el resto del texto de la hoja)."""
    im = png_o_img if isinstance(png_o_img, Image.Image) else Image.open(BytesIO(png_o_img))
    im = im.convert("RGB")
    _caja_numero(_Lienzo(im, tramos, vector) if tramos is not None else ImageDraw.Draw(im), texto)
    return im


def hojas_de(png: bytes) -> list[Image.Image]:
    """Hojas de una página generada: las de texto A4 vertical que ocupan varias hojas vienen lado a lado en un PNG
    con la marca «paginas» = n (así /lamina sigue devolviendo UN archivo); el resto es una sola hoja."""
    return [h for h, _ in hojas_y_texto(png)]


def hojas_y_texto(png: bytes) -> list[tuple[Image.Image, list | None]]:
    """Como `hojas_de`, con el texto anotado de cada hoja (`tramos_de`; None si el PNG no lo trae)."""
    im = Image.open(BytesIO(png))
    info = dict(im.info)
    try:
        n = int(info.get("paginas") or 1)
    except (TypeError, ValueError):
        n = 1
    if n <= 1 or im.width != PW * n:
        return [(im.convert("RGB"), tramos_de(info, 0))]
    im = im.convert("RGB")
    return [(im.crop((PW * k, 0, PW * (k + 1), PH)), tramos_de(info, k)) for k in range(n)]


def mapa_peru(d: ImageDraw.ImageDraw, x0: int, y0: int, w: int, h: int, lat: float, lon: float,
              resalte=(226, 190, 140), fondo=(234, 237, 241), borde=(160, 170, 184)):
    """Perú por departamentos con el del punto resaltado y un recuadro rojo en el punto (mapa de ubicación)."""
    deps = _adm()["dep"]
    if not deps:
        return
    dep = lugar(lat, lon)["departamento"]
    todo = unary_union([g for _, g in deps])
    bo, bs, be, bn = todo.bounds
    k = min(w / (be - bo), h / (bn - bs))
    ox, oy = x0 + (w - (be - bo) * k) / 2, y0 + (h - (bn - bs) * k) / 2
    P = lambda lo, la: (ox + (lo - bo) * k, oy + (bn - la) * k)  # noqa: E731
    for nom, g in deps:
        col = resalte if _nombre_dep(nom) == dep else fondo
        for pol in getattr(g, "geoms", [g]):
            if pol.geom_type == "Polygon":
                d.polygon([P(*c) for c in pol.exterior.coords], fill=col, outline=borde)
    px_, py_ = P(lon, lat)
    d.rectangle([px_ - 8, py_ - 8, px_ + 8, py_ + 8], outline=(185, 28, 28), width=3)


def satelite(o: float, s: float, e: float, n: float, ancho: int, alto: int, margen: float = 0.2):
    """(imagen RGBA, Marco) de Esri World Imagery para el recuadro (≤ 1 500 px por lado: más grande da error)."""
    mr = Marco(o, s, e, n, ancho, alto, margen=margen)
    base = Image.new("RGBA", (ancho, alto), (226, 230, 235, 255))
    sat = _exportar(f"{ESRI}/World_Imagery/MapServer/export", mr.bbox, mr.epsg, (ancho, alto), sesion=requests)
    if sat is not None:
        base = Image.alpha_composite(base, sat.convert("RGBA"))
    return base, mr


def _alto_fila_imagenes(imgs: list, colw: int, tope: int) -> int:
    """Alto de una fila de imágenes de una sección de texto (como la dibuja pagina_texto) con su pie: para no dejar el
    título de una sección que es solo imágenes al pie de la hoja."""
    if not imgs:
        return 0
    w_ = (colw - 20 * (len(imgs) - 1)) // len(imgs)
    alto = 0
    for im in imgs:
        try:
            if im.get("img") is not None:
                w, h = im["img"].size
            else:
                with Image.open(im["archivo"]) as f:
                    w, h = f.size
        except Exception:  # noqa: BLE001
            continue
        alto = max(alto, int(h * min(1.0, w_ / max(w, 1), tope / max(h, 1))))
    return alto + 76 if alto else 0


def pagina_texto(p: dict) -> bytes:
    """Página de texto del informe en hojas A4 VERTICALES (26/12/2026, pedido del usuario: «el informe de hoja en hoja
    vertical»): una columna, cornisa, capítulo y pie; si el texto no cabe sigue en la hoja siguiente (con «(continuación)»
    y el encabezado de las tablas repetido). Devuelve UN PNG: una hoja, o varias lado a lado con la marca «paginas»
    (`hojas_de` las separa). p["secciones"] = [{titulo, parrafos[], vinetas["negrita|texto"], datos[[clave, valor]],
    indice[{nivel, texto, pagina}], tabla{cab[], filas[[]], anchos[], nota, compacta, titulo}, imagenes[{archivo | img
    (PIL), pie}], recuadro, nueva_pagina, alto_img}] («nueva_columna», de la versión A3 a dos columnas, se ignora).
    `_sin_numero`: el pie deja el lugar de «Página N de T» para estamparlo después (`estampar_numero`).
    `_vector`: el texto no se dibuja en la imagen; queda anotado y lo escribe el PDF (ver _Lienzo)."""
    cap = captura_activa()
    if cap is not None:              # informe en Word: se guarda la estructura (no se dibuja)
        cap.append({"tipo": "texto", "titulo": p.get("titulo") or "", "capitulo": p.get("capitulo") or {},
                    "secciones": p.get("secciones") or [], "fuente": p.get("fuente") or ""})
        return b""
    vector = bool(p.get("_vector"))
    anot: list[list] = []                # texto anotado de cada hoja (PDF seleccionable)
    f_s, f_p, f_pb = _serif(25, True), _serif(20), _serif(20, True)
    f_n = _oblicua(14)
    IL = 31                                        # interlineado del cuerpo
    lug = p.get("_lugar") or ""
    if not lug:
        lug, _ = lugar_de(p.get("celda") or {})
    titulo = p.get("titulo") or ""
    colw = TEXTO_W
    X = PX
    y_fin = PH - PM - PIE - 24
    hojas: list[Image.Image] = []
    lam = d = None
    y = y0 = 0
    lleno = False

    def nueva_hoja() -> bool:
        nonlocal lam, d, y, y0, lleno
        if len(hojas) >= MAX_HOJAS:
            lleno = True
            return False
        lam = Image.new("RGB", (PW, PH), BLANCO)
        anot.append([])
        d = _Lienzo(lam, anot[-1], vector)
        y0 = cabecera_doc(d, p, titulo, lug, continua=bool(hojas))
        y = y0
        hojas.append(lam)
        return True

    nueva_hoja()
    alto_hoja = y_fin - (PM + CABEZA_C + 24)       # cuerpo de una hoja de continuación

    def espacio(h) -> bool:
        """¿Cabe h px en la hoja? Si no, sigue en una hoja nueva (False solo al llegar al máximo de hojas)."""
        if lleno:
            return False
        if y + h > y_fin and y > y0 + 2:
            return nueva_hoja()
        return True

    def parrafo(lineas: list[str], x_off=0, ancho=None, fuente=None, color=NEGRO, justificar=True):
        """Dibuja las líneas una a una (un párrafo puede seguir en la hoja siguiente)."""
        nonlocal y
        ancho = ancho or colw
        for i, l in enumerate(lineas):
            if not espacio(IL):
                return False
            ult = i == len(lineas) - 1
            if justificar and not ult:
                _linea_justificada(d, X + x_off, y, l, fuente or f_p, ancho, color)
            else:
                d.text((X + x_off, y), l, font=fuente or f_p, fill=color)
            y += IL
        return True

    def fila0_tabla(tb) -> int:
        """Alto de la primera fila de una tabla (hasta 3 líneas por celda), para no dejar solo el encabezado (o el título
        de una sección que es solo tabla) al pie de la hoja."""
        compacta = bool(tb.get("compacta"))
        f_m, al_l = (_fuente(14), 21) if compacta else (_fuente(16), 25)
        an = tb.get("anchos") or [1 / len(tb["cab"])] * len(tb["cab"])
        if not tb.get("filas"):
            return al_l + 12
        return al_l * max(len(_envolver(str(c_), f_m, int(an[j] * colw) - 14, d)[:3]) or 1
                          for j, c_ in enumerate(tb["filas"][0])) + 10

    for sec in p.get("secciones") or []:
        if lleno:
            break
        if sec.get("nueva_pagina") and y > y0 + 2 and not nueva_hoja():
            break
        if sec.get("titulo"):
            solo_tabla = sec.get("tabla") and not any(sec.get(k) for k in ("parrafos", "vinetas", "datos", "indice"))
            solo_img = sec.get("imagenes") and not any(sec.get(k) for k in ("parrafos", "vinetas", "datos", "indice", "tabla"))
            minimo = (((34 if sec["tabla"].get("titulo") else 0) + 36 + fila0_tabla(sec["tabla"])) if solo_tabla
                      else (_alto_fila_imagenes(sec["imagenes"], colw, min(int(sec.get("alto_img", 520)), alto_hoja - 80))
                            or 2 * IL) if solo_img else 2 * IL)
            if not espacio(64 + minimo):            # el título no queda solo al pie de la hoja
                break
            d.rectangle([X, y + 8, X + 7, y + 34], fill=COBRE)
            d.text((X + 20, y + 21), _cortar(d, sec["titulo"], f_s, colw - 24), font=f_s, fill=TINTA, anchor="lm")
            d.line([(X, y + 46), (X + colw, y + 46)], fill=LINEA, width=1)
            y += 60
        pars = sec.get("parrafos") or []
        if sec.get("recuadro") and pars:
            # recuadro con fondo: se parte por hojas (cada trozo con su fondo y su filete)
            items = []
            for par in pars:
                l_ = _envolver(par, f_p, colw - 52, d)
                items += [(t, i == len(l_) - 1) for i, t in enumerate(l_)]
            i = 0
            while i < len(items) and not lleno:
                if not espacio(16 + IL + 14):
                    break
                top, h, k = y, 16, i
                while k < len(items) and (top + h + IL + 14 <= y_fin or k == i):
                    h += IL + (10 if items[k][1] else 0)
                    k += 1
                h += 4
                d.rectangle([X, top, X + colw, top + h], fill=BANDA)
                d.rectangle([X, top, X + 6, top + h], fill=COBRE)
                yy = top + 16
                for t, fin in items[i:k]:
                    if fin:
                        d.text((X + 28, yy), t, font=f_p, fill=NEGRO)
                    else:
                        _linea_justificada(d, X + 28, yy, t, f_p, colw - 52)
                    yy += IL + (10 if fin else 0)
                y = top + h + 16
                i = k
                if i < len(items) and not nueva_hoja():
                    break
        else:
            for par in pars:
                if not parrafo(_envolver(par, f_p, colw, d)):
                    break
                y += 10
        for v in sec.get("vinetas") or []:
            if lleno:
                break
            neg, _, resto = str(v).partition("|")
            if not resto:
                neg, resto = "", neg
            sangria = 30
            neg, resto = neg.strip(), resto.strip()
            wneg = d.textlength(neg, font=f_pb) if neg else 0
            if wneg > colw - sangria - 120:                  # negrita larga: va sola en su línea (con sus «:»)
                if resto[:1] in (":", ";", ",", "."):
                    neg, resto = neg + resto[0], resto[1:].strip()
                if not parrafo(_envolver(neg, f_pb, colw - sangria, d), sangria, colw - sangria, f_pb, TINTA, False):
                    break
                neg, wneg = "", 0
            # hueco tras la negrita: ninguno antes de «:», «,»…; un espacio antes de una palabra
            sep = 2 if resto[:1] in (":", ";", ",", ".", ")") else d.textlength(" ", font=f_p)
            palabras, lin, act = _palabras(_proteger(resto)), [], ""
            for w_ in palabras:
                prueba = f"{act} {w_}".strip()
                lim = colw - sangria - (wneg + sep if neg and not lin else 0)
                if d.textlength(prueba, font=f_p) <= lim:
                    act = prueba
                else:
                    lin.append(act)
                    act = w_
            lin.append(act)
            if not espacio(IL):
                break
            d.rectangle([X + 6, y + 10, X + 14, y + 18], fill=COBRE)
            if neg:
                d.text((X + sangria, y), neg, font=f_pb, fill=TINTA)
            for i, t in enumerate(lin):
                if i and not espacio(IL):
                    break
                xo = X + sangria + (wneg + sep if neg and i == 0 else 0)
                ancho = colw - sangria - (wneg + sep if neg and i == 0 else 0)
                if i < len(lin) - 1:
                    _linea_justificada(d, xo, y, t, f_p, ancho)
                else:
                    d.text((xo, y), t, font=f_p, fill=NEGRO)
                y += IL
            y += 6
        if sec.get("vinetas"):
            y += 6
        # ficha clave → valor
        for k, v in sec.get("datos") or []:
            f_k, f_v = _fuente(15, True), _serif(19)
            lk = _envolver(str(k).upper(), f_k, int(colw * 0.34) - 12, d)[:2]
            lv = _envolver(str(v), f_v, int(colw * 0.66) - 8, d)[:4]
            h = max(len(lk) * 22, len(lv) * 27) + 14
            if not espacio(h):
                break
            for i, t in enumerate(lk):
                d.text((X + 2, y + 9 + 22 * i), t, font=f_k, fill=TINTA_S)
            for i, t in enumerate(lv):
                d.text((X + int(colw * 0.34), y + 5 + 27 * i), t, font=f_v, fill=NEGRO)
            y += h
            d.line([(X, y), (X + colw, y)], fill=GRIS_C, width=1)
        if sec.get("datos"):
            y += 16
        # índice con líneas de puntos hasta el número de página
        for e in sec.get("indice") or []:
            nv = int(e.get("nivel", 2))
            h = {0: 42, 1: 32, 2: 30}.get(nv, 30)
            if not espacio(h):
                break
            fe = _serif(21, True) if nv == 0 else _serif(19, True) if nv == 1 else _serif(18)
            col_t = TINTA if nv == 0 else TINTA_S if nv == 1 else NEGRO
            sang = 0 if nv == 0 else 30 if nv == 1 else 60
            yb = y + h - 8
            pag = str(e.get("pagina") or "")
            wp = d.textlength(pag, font=_fuente(17, nv == 0))
            txt = _cortar(d, e.get("texto", ""), fe, colw - sang - max(wp, 34) - 60)
            d.text((X + sang, yb), txt, font=fe, fill=col_t, anchor="ls")
            xa = X + sang + d.textlength(txt, font=fe) + 10
            xb = X + colw - wp - 10
            for xx in range(int(xa), int(xb), 9):
                d.point((xx, yb - 3), fill=LINEA)
            d.text((X + colw, yb), pag, font=_fuente(17, nv == 0), fill=col_t, anchor="rs")
            y += h
        if sec.get("indice"):
            y += 10
        tb = sec.get("tabla")
        if tb and not lleno:
            compacta = bool(tb.get("compacta"))
            f_m, f_c = (_fuente(14), _fuente(14, True)) if compacta else (_fuente(16), _fuente(15, True))
            al_l = 21 if compacta else 25
            an = tb.get("anchos") or [1 / len(tb["cab"])] * len(tb["cab"])
            xs_ = [0]
            for a in an:
                xs_.append(xs_[-1] + a * colw)
            if tb.get("titulo"):
                if not espacio(34 + 70):
                    break
                d.text((X, y + 4), _cortar(d, tb["titulo"], _oblicua(16), colw), font=_oblicua(16), fill=TINTA_S)
                y += 32

            def cabecera_tabla():
                nonlocal y
                d.rectangle([X, y, X + colw, y + 36], fill=TINTA)
                for j, c_ in enumerate(tb["cab"]):
                    d.text((X + xs_[j] + 8, y + 18), _cortar(d, c_, f_c, an[j] * colw - 12), font=f_c, fill=BLANCO, anchor="lm")
                y += 36

            if not espacio(36 + fila0_tabla(tb)):       # el encabezado no queda solo al pie de la hoja
                break
            cabecera_tabla()
            for r, fila in enumerate(tb["filas"]):
                lins = [_envolver(str(c_), f_m, int(an[j] * colw) - 14, d)[:3] for j, c_ in enumerate(fila)]
                h = al_l * max(len(l_) or 1 for l_ in lins) + 10
                n_antes = len(hojas)
                if not espacio(h):
                    break
                if len(hojas) != n_antes:                  # la tabla sigue en la hoja siguiente: se repite el encabezado
                    cabecera_tabla()
                if r % 2:
                    d.rectangle([X, y, X + colw, y + h], fill=BANDA)
                for j, l_ in enumerate(lins):
                    for i, t in enumerate(l_):
                        d.text((X + xs_[j] + 8, y + 5 + al_l * i), t, font=f_m, fill=NEGRO)
                y += h
            if not lleno:
                d.line([(X, y), (X + colw, y)], fill=TINTA, width=2)
                if tb.get("nota"):
                    lin = _envolver(tb["nota"], f_n, colw, d)
                    if espacio(20 * len(lin) + 10):
                        for i, t in enumerate(lin):
                            d.text((X, y + 8 + 20 * i), t, font=f_n, fill=GRIS)
                        y += 20 * len(lin) + 12
                y += 18
        imgs = sec.get("imagenes") or []
        if imgs and not lleno:
            w_ = (colw - 20 * (len(imgs) - 1)) // len(imgs)
            ims = []
            for im in imgs:
                try:
                    f = (im["img"] if im.get("img") is not None else Image.open(im["archivo"])).convert("RGB")
                    f = f.copy()
                    # nunca más alta que el cuerpo de una hoja (si no, no cabría en ninguna)
                    f.thumbnail((w_, min(int(sec.get("alto_img", 520)), alto_hoja - 80)))
                    ims.append((f, im.get("pie", "")))
                except Exception:  # noqa: BLE001
                    continue
            if ims:
                h = max(f.height for f, _ in ims) + 76
                if espacio(h):
                    for k, (f, pie) in enumerate(ims):
                        xx = X + k * (w_ + 20) + (w_ - f.width) // 2
                        lam.paste(f, (int(xx), int(y)))
                        d.rectangle([xx - 1, y - 1, xx + f.width, y + f.height], outline=LINEA)
                        for i, t in enumerate(_envolver(pie, f_n, w_, d)[:3]):
                            d.text((X + k * (w_ + 20), y + f.height + 8 + 20 * i), t, font=f_n, fill=GRIS)
                    y += h
    n = len(hojas)
    for k, h_ in enumerate(hojas):
        pie_doc(_Lienzo(h_, anot[k], vector), p, None if p.get("_sin_numero") else _texto_numero(p, k, n))
    return png_con_texto(hojas, anot)


# ------------------------------------------------------------------ VISTA 3D (19/12/2026)
def vista3d_pagina(p: dict) -> bytes:
    """Lámina «Vista 3D de la concesión»: las vistas en perspectiva que dibuja la app (three.js, el mismo visor 3D)
    llegan como PNG en `vistas` [{png, titulo}]; aquí se componen con la leyenda, los datos y el cajetín."""
    lam = Image.new("RGB", (LW, LH), BLANCO)
    _anot: list = []
    d = _Lienzo(lam, _anot)
    f_t, f_v, f10b, f9 = _fuente(26, True), _fuente(17, True), _fuente(17, True), _fuente(16)
    titulo = p.get("titulo") or "Vista 3D"
    d.rectangle([M, M, LW - M, M + 64], fill=TINTA)
    d.rectangle([M, M + 64, LW - M, M + 69], fill=COBRE)
    d.text((LW / 2, M + 32), titulo.upper(), font=f_t, fill=BLANCO, anchor="mm")
    x0, y0, x1, y1 = M, M + 90, LW - M - COL - 24, LH - M - MEMBRETE - 20
    vistas = []
    for v in (p.get("vistas") or [])[:3]:
        try:
            vistas.append((_png_de(v["png"]).convert("RGB"), v.get("titulo", "")))
        except Exception:  # noqa: BLE001
            continue
    if not vistas:
        raise RuntimeError("No llegó ninguna vista 3D.")
    cajas = [(x0, y0, x1, y1)] if len(vistas) == 1 else (
        [(x0, y0, x1, y0 + int((y1 - y0) * 0.62) - 10)]
        + [(x0 + k * ((x1 - x0) // (len(vistas) - 1)) + (10 if k else 0), y0 + int((y1 - y0) * 0.62) + 10,
            x0 + (k + 1) * ((x1 - x0) // (len(vistas) - 1)) - (10 if k < len(vistas) - 2 else 0), y1) for k in range(len(vistas) - 1)])
    for (im, rot), (a, b, c, e) in zip(vistas, cajas):
        alto_rot = 30
        im = im.copy()
        im.thumbnail((c - a - 4, e - b - alto_rot - 4))
        px_ = a + (c - a - im.width) // 2
        lam.paste(im, (px_, b + alto_rot))
        d.rectangle([a, b, c, e], outline=LINEA, width=1)
        d.rectangle([a + 1, b + 1, c - 1, b + alto_rot - 2], fill=BANDA)
        d.text((a + 12, b + alto_rot // 2), rot, font=f_v, fill=TINTA, anchor="lm")
    # columna derecha: leyenda + datos
    cx0, cx1, y = LW - M - COL, LW - M, M + 90
    ley = p.get("leyenda") or []
    alto = 52 + 34 * len(ley)
    _panel(d, cx0, y, cx1, y + alto, "LEYENDA", f10b)
    ly = y + 50
    for it in ley:
        col = _hex(it.get("color", "#888"))
        if it.get("forma") == "borde":
            d.rectangle([cx0 + 16, ly + 2, cx0 + 60, ly + 24], outline=col, width=4)
        elif it.get("forma") == "punto":
            dibujar_punto_ruta(d, cx0 + 38, ly + 13, r=9)
        elif it.get("forma") == "linea":
            d.line([(cx0 + 16, ly + 13), (cx0 + 60, ly + 13)], fill=col, width=5)
        else:
            d.rectangle([cx0 + 16, ly + 2, cx0 + 60, ly + 24], fill=col, outline=TINTA_S)
        for i, l in enumerate(_envolver(it.get("texto", ""), f9, COL - 100, d)[:1]):
            d.text((cx0 + 72, ly + 4), l, font=f9, fill=NEGRO)
        ly += 34
    y += alto + 14
    datos = p.get("datos") or []
    alto_d = 52 + 50 * len(datos)
    _panel(d, cx0, y, cx1, y + alto_d, "DATOS", f10b)
    dy = y + 50
    for k, v in datos:
        d.text((cx0 + 16, dy), str(k), font=f9, fill=GRIS)
        for i, l in enumerate(_envolver(str(v), f10b, COL - 40, d)[:1]):
            d.text((cx0 + 16, dy + 20), l, font=f10b, fill=NEGRO)
        dy += 50
    y += alto_d + 14
    nota = ("Vista en perspectiva (sin escala) del relieve Copernicus DEM 30 m con las capas indicadas sobre la superficie. "
            "La exageración vertical aumenta las pendientes aparentes. Información referencial: verificar en campo.")
    for i, l in enumerate(_envolver(nota, _fuente(14), COL - 10, d)):
        if y + 20 * i < LH - M - MEMBRETE - 30:
            d.text((cx0 + 4, y + 20 * i), l, font=_fuente(14), fill=GRIS)
    ce = p.get("celda") or {}
    lug, zona = "—", 18
    if ce.get("sur") is not None:
        la, lo = (ce["sur"] + ce["norte"]) / 2, (ce["oeste"] + ce["este"]) / 2
        q = lugar(la, lo)
        lug = f"{q['provincia']}, {q['departamento']}" if q["provincia"] != "—" else q["departamento"]
        zona = int((lo + 180) // 6) + 1
    _cajetin(lam, p, titulo, lug, zona, "Sin escala (perspectiva)")
    return png_con_texto([lam], [_anot])
