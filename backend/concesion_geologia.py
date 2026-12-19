"""GEOLOGÍA DE UNA CONCESIÓN (18/12/2026, pedido del usuario: «determinar en una concesión el % de cada geología y
cuánto abarca en km² o hectáreas»).

Toma el polígono COMPLETO del derecho minero (concesion.obtener, en vivo) y lo cruza con la carta geológica de
INGEMMET: la 1:50 000 donde existe y la 1:100 000 SOLO en la parte que la 50K no cubre (misma regla que la app: no se
mezclan escalas en un mismo lugar). Agrupa por unidad (y su litología), con ha, km² y % del derecho, y la clase A/B/C
de la materia prima activa. Consulta GEOCATMIN en vivo; si no responde, usa la copia local (datos/geologia.sqlite) si
existe."""
from __future__ import annotations

from shapely.geometry import shape
from shapely.ops import unary_union

import concesion
import geocatmin_rmi as g
from materiales import clasificar

CAMPOS = {"50K": "ETIQUETA,UNIDAD,LITOLOGIA,DESCRIP,LITO1", "100K": "NAME,UNIDAD,DESCRIP"}


def _poligonos(escala: str, pol) -> tuple[list[dict], str]:
    """Polígonos de la carta que tocan la concesión (GEOCATMIN en vivo; copia local si no responde)."""
    cfg = g.GEOLOGIA[escala]
    try:
        feats = g.query_en_poligono(cfg["servicio"], cfg["capa"], g._anillo_esri(pol), CAMPOS[escala], timeout=cfg["timeout"])
        out = []
        for f in feats:
            ge = g.esri_a_shapely(f.get("geometry"), recorte=pol)
            if ge is not None and not ge.is_empty:
                out.append({"a": f.get("attributes") or {}, "g": ge})
        return out, "GEOCATMIN (en vivo)"
    except Exception:  # noqa: BLE001
        import geologia_local as gl
        if not gl.disponible(escala):
            raise
        return [{"a": f["attributes"], "g": f["_shapely"]} for f in gl.features(escala, pol)], "copia local de la carta"


def _texto(v) -> str:
    s = str(v or "").strip()
    return "" if s.upper() in ("<NULL>", "NULL", "-") else s


def composicion(codigo: str, material: str = "arena_silicea", c: dict | None = None) -> dict:
    """`c` = concesión ya armada (p. ej. ingresada por coordenadas UTM); si no, se consulta el catastro."""
    c = c or concesion.obtener(codigo)
    if not c:
        raise LookupError(f"No hay ningún derecho minero con el código {codigo} en el catastro de INGEMMET")
    pol = g._limpiar(shape(c["geometria"]).buffer(0))
    ha_total = g.area_ha(pol)
    grupos: dict[tuple, dict] = {}
    fuentes, cubierto = [], None
    resto = pol
    for escala in ("50K", "100K"):
        if resto is None or resto.is_empty or g.area_ha(resto) < 0.05:
            break
        if escala == "100K" and cubierto is not None:
            r_ha = g.area_ha(resto)
            if r_ha < 1 or r_ha < 0.01 * ha_total:
                break      # huecos mínimos entre polígonos de la 1:50 000: no se rellenan con otra escala
        try:
            feats, fuente = _poligonos(escala, resto)
        except Exception as e:  # noqa: BLE001
            fuentes.append(f"{escala}: no respondió ({type(e).__name__})")
            continue
        piezas = []
        for f in feats:
            parte = g._limpiar(f["g"].intersection(resto))
            if parte is None or parte.is_empty:
                continue
            a = f["a"]
            unidad = _texto(a.get("UNIDAD")) or _texto(a.get("NAME")) or "Sin nombre"
            lito = _texto(a.get("LITOLOGIA")) or _texto(a.get("LITO1"))
            k = (escala, unidad, lito[:120])
            gr = grupos.setdefault(k, {"escala": escala, "unidad": unidad, "simbolo": _texto(a.get("ETIQUETA")) or _texto(a.get("NAME")),
                                        "litologia": lito, "descripcion": _texto(a.get("DESCRIP")),
                                        "clase": (clasificar(material, a) or (None,))[0], "geoms": []})
            gr["geoms"].append(parte)
            piezas.append(parte)
        if piezas:
            fuentes.append(f"{escala}: {fuente}")
            hecho = unary_union(piezas)
            cubierto = hecho if cubierto is None else unary_union([cubierto, hecho])
            resto = g._limpiar(resto.difference(hecho.buffer(1e-7)))
    unidades = []
    for gr in grupos.values():
        geom = g._limpiar(unary_union(gr.pop("geoms")))
        ha = g.area_ha(geom) if geom is not None else 0
        if ha < 0.01:
            continue
        unidades.append({**gr, "ha": round(ha, 2), "km2": round(ha / 100, 4), "pct": round(100 * ha / ha_total, 2),
                         "geometria": g._geojson(geom.simplify(0.00003), 6)})
    unidades.sort(key=lambda u: -u["ha"])
    ha_sin = max(0.0, ha_total - sum(u["ha"] for u in unidades))
    return {
        "codigo": c["codigo"], "nombre": c["nombre"], "estado": c.get("estado"), "fuente_catastro": c.get("fuente"),
        "ha_total": round(ha_total, 2), "km2_total": round(ha_total / 100, 4),
        "ha_titulo": c.get("ha_total"), "material": material,
        "unidades": unidades,
        "sin_carta_ha": round(ha_sin, 2) if ha_sin >= 0.05 else 0, "sin_carta_pct": round(100 * ha_sin / ha_total, 2) if ha_sin >= 0.05 else 0,
        "escalas": sorted({u["escala"] for u in unidades}), "fuentes": fuentes,
        "nota": "Áreas calculadas en UTM sobre el polígono " + ("ingresado por coordenadas UTM" if "coordenadas" in str(c.get("fuente") or "")
                                                               else "del catastro de INGEMMET") + "; carta 1:50 000 y, solo donde no hay, 1:100 000.",
    }
