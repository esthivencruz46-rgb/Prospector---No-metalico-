"""Capa del mapa «Rocas de interés»: la 1:100 000 donde NO hay geología 1:50 000.

Pedido del usuario (19/12/2026): en las zonas sin hoja 1:50 000 la capa de rocas de interés quedaba vacía aunque la
1:100 000 sí tuviera la roca (p. ej. Grupo Pucará / dolomía en 19k2-NE). Esta imagen es el COMPLEMENTO: rocas de
interés de la 1:100 000 (filtro SQL de la materia prima) recortadas a lo que la 1:50 000 no cubre (cualquier polígono
de la capa 7, con cierre morfológico para que los resquicios entre polígonos no dejen pasar la 100K). La 1:50 000 la
sigue dibujando el navegador directo desde GEOCATMIN, encima. Misma regla que `geocatmin_rmi.buscar` (REGLA_CARTA).
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from io import BytesIO

import numpy as np
from PIL import Image, ImageFilter

import geocatmin_rmi as g
import libres
from materiales import lista_publica

_cache: dict[str, tuple[float, bytes]] = {}
_candado = threading.Lock()
_HORAS = 6


def _sql100(material: str | None) -> str:
    lista = lista_publica()
    for m in lista:
        if m["id"] == material:
            return m["sql100"]
    return next((m["sql100"] for m in lista if m["id"] == "arena_silicea"), lista[0]["sql100"])


def _export_rgba(servicio: str, bbox3857: tuple, tam: tuple[int, int], **extra) -> np.ndarray | None:
    try:
        r = g._SES.get(f"{g.BASE}/{servicio}/MapServer/export", params={
            "bbox": ",".join(f"{v:.2f}" for v in bbox3857), "bboxSR": 3857, "imageSR": 3857,
            "size": f"{tam[0]},{tam[1]}", "format": "png32", "transparent": "true", "dpi": 96, "f": "image", **extra,
        }, timeout=60)
        r.raise_for_status()
        if not r.headers.get("Content-Type", "").startswith("image"):
            return None
        im = Image.open(BytesIO(r.content)).convert("RGBA")
        if im.size != tam:
            im = im.resize(tam, Image.NEAREST)
        return np.array(im)
    except Exception:  # noqa: BLE001
        return None


def _vacia(tam: tuple[int, int]) -> bytes:
    buf = BytesIO()
    Image.new("RGBA", tam, (0, 0, 0, 0)).save(buf, "PNG")
    return buf.getvalue()


def complemento_100k(oeste: float, sur: float, este: float, norte: float, ancho: int, alto: int,
                     material: str | None = None) -> bytes:
    ancho, alto = max(8, min(ancho, 2048)), max(8, min(alto, 2048))
    sql = _sql100(material)
    # la clave lleva el FILTRO, no solo el nombre: al editar la materia prima la imagen se vuelve a armar (28/12/2026)
    clave = f"{hashlib.sha1(sql.encode()).hexdigest()[:16]}|{oeste:.4f},{sur:.4f},{este:.4f},{norte:.4f}|{ancho}x{alto}"
    with _candado:
        ahora = time.time()
        for k in [k for k, v in _cache.items() if ahora - v[0] > _HORAS * 3600]:
            del _cache[k]
        if clave in _cache:
            return _cache[clave][1]
    x0, y0 = libres._merc(oeste, sur)
    x1, y1 = libres._merc(este, norte)
    bbox, tam = (x0, y0, x1, y1), (ancho, alto)
    cien = _export_rgba("SERV_GEOLOGIA_100K_INTEGRADA", bbox, tam, layers="show:6",
                        layerDefs=json.dumps({"6": sql}))
    if cien is None:
        raise RuntimeError("GEOCATMIN (1:100 000) no respondió")
    if not cien[..., 3].any():
        png = _vacia(tam)
    else:
        cubierto = libres._export("SERV_GEOLOGIA_50K_INTEGRADA", bbox, tam, layers="show:7",
                                  dynamicLayers=libres._relleno_solido([7]))
        if cubierto is None:
            # sin saber qué cubre la 1:50 000 no se dibuja la 100K (podría quedar encima de la 50K)
            raise RuntimeError("GEOCATMIN (1:50 000) no respondió")
        m = Image.fromarray((cubierto * 255).astype(np.uint8))
        # cierre 7×7 (resquicios entre polígonos y entre hojas) y 3×3 más de margen en el borde de la hoja 50K
        m = m.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.MinFilter(7)).filter(ImageFilter.MaxFilter(3))
        cien[np.asarray(m) > 0, 3] = 0
        buf = BytesIO()
        Image.fromarray(cien, "RGBA").save(buf, "PNG", optimize=True)
        png = buf.getvalue()
    with _candado:
        _cache[clave] = (time.time(), png)
        if len(_cache) > 300:
            for k in sorted(_cache, key=lambda k: _cache[k][0])[:100]:
                del _cache[k]
    return png
