"""Páginas de texto del INFORME PDF de una cuadrícula (botón «Informe PDF» de la app), armadas con los datos de la
propia cuadrícula, sin intervención manual:

  · portada   → objeto, fuentes y contenido (índice de láminas).
  · antecedentes → unidades supermaduras de la cuadrícula, citas de los boletines, química de canteras de la misma
                   hoja 1:100 000, fotos y boletines consultados (datos/supermaduras.json).
  · analisis  → tabla de índices por unidad, condición legal, relieve (Copernicus DEM) y síntesis.

El texto es de PLANTILLA con cifras: correcto y consistente, pero no reemplaza la lectura de un geólogo.
"""
from __future__ import annotations

import os
from datetime import date

import numpy as np

import laminas


def _cod(c: dict) -> str:
    """Cuadrícula 1:25 000 para buscar boletines y supermaduras: en el análisis por concesión, la del centro (`base`)."""
    return c.get("base") or c.get("codigo", "")


def _usd(v, sin_prefijo=False) -> str:
    """US$ con dos decimales a la peruana (1 234,56)."""
    try:
        t = f"{float(v):,.2f}".replace(",", " ").replace(".", ",")
    except (TypeError, ValueError):
        t = "—"
    return t if sin_prefijo else f"US$ {t}"


def _soles(v, sin_prefijo=False) -> str:
    """Soles con dos decimales a la peruana (S/ 1 234,56)."""
    t = _usd(v, sin_prefijo=True)
    return t if sin_prefijo else f"S/ {t}"


def _num(v, k=1) -> str:
    return f"{v:,.{k}f}".replace(",", " ").replace(".", ",")


def _base(p: dict) -> dict:
    c = p["celda"]
    lug = laminas.lugar((c["sur"] + c["norte"]) / 2, (c["oeste"] + c["este"]) / 2)
    zona = int((((c["oeste"] + c["este"]) / 2) + 180) // 6) + 1
    return {**p, "_lugar": f"{lug['provincia']}, {lug['departamento']}" if lug["provincia"] != "—" else lug["departamento"],
            "_zona": zona}


def _corto(unidad: str) -> str:
    return (unidad or "—").split(" - ")[-1].replace("Formación ", "Fm. ").replace("Grupo ", "Gpo. ")


# ------------------------------------------------------------------ INFORME DE INVESTIGACIÓN (25/12/2026)
# Pedido del usuario: «haz el informe PDF con láminas más presentable, que sea de investigación» y «una ficha con las
# coordenadas de la concesión o del petitorio». Estructura: portada · resumen e índice · 1 Introducción (ubicación,
# Carta Nacional, ficha de coordenadas, acceso) · 2 Materiales y métodos · 3 Resultados (láminas) · 4 Antecedentes
# bibliográficos · 5 Síntesis, conclusiones y recomendaciones · 6 Referencias. La app arma el orden, los capítulos y
# el índice (Laminas.tsx); aquí se redactan las páginas con las cifras del área.
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "setiembre", "octubre", "noviembre",
         "diciembre")
QUIMICA = {"arena_silicea": "SiO₂, Fe₂O₃, Al₂O₃ y TiO₂", "dolomita": "MgO, CaO, Fe₂O₃ y SiO₂",
           "caliza": "CaO, MgO, Fe₂O₃ y SiO₂", "feldespato_k": "K₂O, Na₂O, Al₂O₃ y Fe₂O₃",
           "feldespato_na": "Na₂O, K₂O, Al₂O₃ y Fe₂O₃"}


def _fecha_larga(d: date | None = None) -> str:
    d = d or date.today()
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def _centro(c: dict) -> tuple[float, float]:
    return (c["sur"] + c["norte"]) / 2, (c["oeste"] + c["este"]) / 2


def _utm(lat: float, lon: float, zona: int) -> tuple[float, float]:
    from pyproj import Transformer
    return Transformer.from_crs(4326, 32700 + zona, always_xy=True).transform(lon, lat)


def _es_conc(c: dict) -> bool:
    return bool(c.get("poligono") and c.get("nombre"))


def _cod_conc(c: dict) -> str:
    """Código del derecho analizado («C-010013523» → «010013523»); vacío en petitorios o concesiones por UTM."""
    import re as _re
    cod = str(c.get("codigo", "")).removeprefix("C-")
    return "" if _re.match(r"^(PET|MANUAL)-", cod) else cod


def _area_txt(c: dict) -> str:
    if _es_conc(c):
        cod = _cod_conc(c)
        return f"Concesión {c['nombre']}" + (f" · código {cod}" if cod else "")
    return f"Cuadrícula 1:25 000 {c.get('codigo', '')}"


def _ha_txt(v) -> str:
    return f"{_num(float(v or 0), 0)} ha"


def _minus(s: str) -> str:
    """«Arena silícea» → «arena silícea» a media oración (no toca siglas: «SiO2», «ASTER»)."""
    s = str(s or "")
    return s[0].lower() + s[1:] if len(s) > 1 and s[0].isupper() and s[1].islower() else s


def _pct(v) -> str:
    """Porcentaje con coma decimal y sin «,0» de más («1.2» → «1,2»; 12.0 → «12»)."""
    try:
        t = _num(float(v), 1)
    except (TypeError, ValueError):
        return str(v if v not in (None, "") else "—")
    return t[:-2] if t.endswith(",0") else t


def _fecha_txt(v) -> str:
    """«2014-05-12…» → «12/05/2014»; otros formatos quedan igual."""
    import re as _re
    m = _re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(v or ""))
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else str(v or "—")


def _geo(p: dict) -> list[dict]:
    """Unidades de la carta en el área [{unidad, clase, ha, escala}] de mayor a menor."""
    return sorted(p.get("geologia_resumen") or [], key=lambda u: -float(u.get("ha") or 0))


def _ha_clase(p: dict) -> dict:
    out = {"A": 0.0, "B": 0.0, "C": 0.0}
    for u in _geo(p):
        if u.get("clase") in out:
            out[u["clase"]] += float(u.get("ha") or 0)
    return out


def _carta_txt(p: dict) -> str:
    ex = p.get("extra") or {}
    return ex.get("carta") or "1:50 000"


# ------------------------------------------------------------------ PORTADA
def portada(p: dict) -> bytes:
    """Portada del informe de investigación en A4 VERTICAL (26/12/2026): banda azul tinta con la marca, el tipo de
    documento, el título, el área y el lugar; debajo el área de estudio sobre imagen satelital con su ubicación en el
    Perú y la ficha del documento."""
    from io import BytesIO

    from PIL import Image, ImageDraw
    from shapely.geometry import shape
    L = laminas
    c = p["celda"]
    W, H = L.PW, L.PH
    X0, X1 = 96, W - 96
    lam = Image.new("RGB", (W, H), L.BLANCO)
    d = ImageDraw.Draw(lam)
    claro, medio = (226, 232, 240), (176, 190, 208)
    # banda superior: se dibuja primero el texto en una hoja aparte para saber su alto
    titulo = (p.get("proyecto") or "").strip() or f"Evaluación de {_minus(p.get('materia') or 'arena silícea')}"
    ft = L._serif(54, True)
    lin = L._envolver(titulo, ft, X1 - X0, d)
    while len(lin) > 4 and ft.size > 36:
        ft = L._serif(ft.size - 4, True)
        lin = L._envolver(titulo, ft, X1 - X0, d)
    fa = L._serif(30)
    lin_a = L._envolver(_area_txt(c), fa, X1 - X0, d)[:2]
    lug, zona = L.lugar_de(c)
    y_tit = 300
    y_area = y_tit + int(ft.size * 1.22) * min(len(lin), 5) + 22
    y_lug = y_area + 42 * len(lin_a) + 6
    alto_banda = max(560, y_lug + 70)
    d.rectangle([0, 0, W, alto_banda], fill=L.TINTA)
    d.rectangle([0, alto_banda, W, alto_banda + 10], fill=L.COBRE)
    L._logo(d, X0, 70, 70)
    d.text((X0 + 96, 92), "PROSPECTOR RMI", font=L._fuente(28, True), fill=L.BLANCO, anchor="lm")
    d.text((X0 + 96, 128), "Exploración de minerales no metálicos", font=L._fuente(17), fill=medio, anchor="lm")
    d.text((X0, 214), "INFORME TÉCNICO DE INVESTIGACIÓN", font=L._fuente(23, True), fill=L.COBRE, anchor="lt")
    d.rectangle([X0, 256, X0 + 170, 260], fill=L.COBRE)
    for i, t in enumerate(lin[:5]):
        d.text((X0, y_tit + i * int(ft.size * 1.22)), t, font=ft, fill=L.BLANCO)
    for i, t in enumerate(lin_a):
        d.text((X0, y_area + 42 * i), t, font=fa, fill=claro)
    d.text((X0, y_lug + 4), f"{lug} · Perú" if lug else "Perú", font=L._fuente(21), fill=medio)
    # ficha del documento (abajo, dos columnas) y nota final: se reservan para calcular el alto de la imagen
    la, lo = _centro(c)
    filas = [("Empresa", p.get("empresa") or "—"), ("Elaborado por", p.get("autor") or "—"),
             ("Materia prima", p.get("materia") or "—"), ("Hoja IGN 1:100 000", p.get("hoja100") or "—"),
             ("Centro del área (WGS 84)", f"{la:.5f}°, {lo:.5f}° · UTM {zona} S"), ("Fecha", _fecha_larga())]
    alto_ficha = 3 * 66
    y_nota = H - 78
    y_ficha = y_nota - 40 - alto_ficha
    # área de estudio sobre imagen satelital
    ry0 = alto_banda + 44
    d.text((X0, ry0 + 10), "ÁREA DE ESTUDIO", font=L._fuente(17, True), fill=L.TINTA_S, anchor="lm")
    d.line([(X0, ry0 + 30), (X1, ry0 + 30)], fill=L.LINEA, width=1)
    d.rectangle([X0, ry0 + 28, X0 + 160, ry0 + 31], fill=L.COBRE)
    mw = X1 - X0
    my0 = ry0 + 48
    mh = max(380, y_ficha - 30 - 70 - my0)
    o, s_, e, n = c["oeste"], c["sur"], c["este"], c["norte"]
    try:
        img, mr = L.satelite(o, s_, e, n, mw, mh, margen=0.25)
    except Exception:  # noqa: BLE001  sin Esri: fondo liso
        img, mr = Image.new("RGBA", (mw, mh), (226, 230, 235, 255)), L.Marco(o, s_, e, n, mw, mh, margen=0.25)
    dm = ImageDraw.Draw(img, "RGBA")
    leyenda = []
    for g in (p.get("concesiones") or [])[:1]:
        try:
            for pol in L._poligonos(shape(g["geometria"])):
                pts = [mr.geo_px(x, y_) for x, y_ in pol.exterior.coords]
                dm.line(pts, fill=(0, 0, 0, 255), width=8, joint="curve")
                dm.line(pts, fill=L.COLOR_CONC_SEL + (255,), width=4, joint="curve")
            leyenda.append(f"concesión {g.get('nombre') or g.get('codigo')} en cian")
        except Exception:  # noqa: BLE001
            pass
    for pt in (p.get("petitorios") or [])[:3]:
        vs = pt.get("vertices") or []
        if len(vs) >= 3:
            tr = L._utm_a_geo(int(pt.get("zona") or zona))
            pts = [mr.geo_px(*tr.transform(v["este"], v["norte"])) for v in vs]
            col = L.COLOR_PET_PROPIO if pt.get("propio") else L.COLOR_PETITORIO
            dm.line(pts + [pts[0]], fill=(0, 0, 0, 255), width=8, joint="curve")
            dm.line(pts + [pts[0]], fill=col + (255,), width=4, joint="curve")
    if p.get("petitorios"):
        leyenda.append("petitorio en naranja" if any(x.get("propio") for x in p["petitorios"]) else "petitorios propuestos en magenta")
    area = [mr.geo_px(x, y_) for x, y_ in L._contorno_area(c, o, s_, e, n)]
    dm.line(area + [area[0]], fill=(0, 0, 0, 255), width=9, joint="curve")
    dm.line(area + [area[0]], fill=L.COBRE + (255,), width=5, joint="curve")
    nx, ny = mw - 56, 30                                       # norte
    dm.polygon([(nx, ny), (nx - 16, ny + 42), (nx, ny + 32), (nx + 16, ny + 42)], fill=(255, 255, 255, 235), outline=(0, 0, 0, 255))
    dm.text((nx, ny + 60), "N", font=L._fuente(22, True), fill=(255, 255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0, 255))
    lam.paste(img.convert("RGB"), (X0, my0))
    d.rectangle([X0 - 1, my0 - 1, X0 + mw, my0 + mh], outline=L.TINTA, width=2)
    bw = 230                                                    # ubicación en el Perú (recuadro sobre la imagen)
    bh = min(300, mh - 40)
    bx, by = X0 + 18, my0 + mh - bh - 18
    d.rectangle([bx, by, bx + bw, by + bh], fill=L.BLANCO, outline=L.TINTA, width=2)
    d.text((bx + bw / 2, by + 18), "UBICACIÓN", font=L._fuente(14, True), fill=L.TINTA_S, anchor="mm")
    L.mapa_peru(d, bx + 12, by + 34, bw - 24, bh - 46, la, lo)
    pie = ("Figura 1. Área de estudio (borde cobre) sobre imagen satelital Esri World Imagery"
           + ("; " + "; ".join(leyenda) if leyenda else "") + ". Recuadro: ubicación en el Perú.")
    for i, t in enumerate(L._envolver(pie, L._oblicua(16), mw, d)[:2]):
        d.text((X0, my0 + mh + 14 + 22 * i), t, font=L._oblicua(16), fill=L.GRIS)
    # ficha
    d.line([(X0, y_ficha - 22), (X1, y_ficha - 22)], fill=L.LINEA, width=1)
    colw = (mw - 30) // 2
    for i, (k, v) in enumerate(filas):
        x = X0 + (i % 2) * (colw + 30)
        yy = y_ficha + (i // 2) * 66
        d.text((x, yy), k.upper(), font=L._fuente(14, True), fill=L.COBRE_O, anchor="lt")
        d.text((x, yy + 22), L._cortar(d, v, L._fuente(20), colw - 6), font=L._fuente(20), fill=L.TINTA, anchor="lt")
    nota = ("Información referencial elaborada con datos públicos (INGEMMET, ESA Copernicus, IGN, OpenStreetMap). No reemplaza "
            "la verificación de campo, el muestreo ni la consulta oficial en INGEMMET.")
    d.line([(X0, y_nota - 14), (X1, y_nota - 14)], fill=L.LINEA, width=1)
    for i, t in enumerate(L._envolver(nota, L._fuente(14), mw, d)[:2]):
        d.text((X0, y_nota + 19 * i), t, font=L._fuente(14), fill=L.GRIS)
    buf = BytesIO()
    lam.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# ------------------------------------------------------------------ RESUMEN E ÍNDICE
def resumen(p: dict) -> bytes:
    c = p["celda"]
    b = _base(p)
    ex = p.get("extra") or {}
    im = p.get("imagen") or {}
    L_ = p.get("libres") or {}
    pl = p.get("prioridad") or {}
    pn = p.get("prioridad_ndvi") or {}
    restr = p.get("restricciones") or []
    geo = _geo(p)
    hc = _ha_clase(p)
    ha_area = float(p.get("ha_celda") or 0)
    materia = _minus(p.get("materia") or "arena silícea")
    area = laminas.nombre_area(c)
    par1 = [f"Se evaluó la {area} ({_ha_txt(ha_area)}; {b['_lugar']}) como fuente de {materia}"
            + (f" para {p['empresa']}" if p.get("empresa") else "") + "."]
    fuentes = [f"la carta geológica de INGEMMET a escala {_carta_txt(p)}"]
    if im.get("fecha"):
        fuentes.append(f"una imagen Sentinel-2 L2A del {im['fecha']} (índices NDVI, BSI, anomalías ferruginosas y arcillas)")
    fuentes += ["el catastro minero y las áreas reservadas consultados en vivo", "la cobertura del suelo",
                "el modelo de elevación Copernicus GLO-30", "la lectura automática de boletines de INGEMMET, tesis y artículos"]
    par1.append("El estudio integró " + ", ".join(fuentes[:-1]) + " y " + fuentes[-1] + ".")
    if geo:
        top = ", ".join(f"{_corto(u['unidad'])} ({_ha_txt(u['ha'])})" for u in geo[:2])
        par1.append(f"La carta registra {len(geo)} unidad{'es' if len(geo) != 1 else ''} de interés: {_ha_txt(hc['A'])} de clase A, "
                    f"{_ha_txt(hc['B'])} de clase B y {_ha_txt(hc['C'])} de clase C (por verificar); las de mayor extensión son {top}.")
    par2 = []
    if pl:
        f_ = ex.get("filtros") or "NDVI, anomalía ferruginosa y arcilla bajos"
        txt = (f"Al retener solo los píxeles de las unidades elegidas que cumplen a la vez {f_} (percentiles dentro de cada "
               f"unidad) y descontar las áreas protegidas, la Prioridad libre suma {_ha_txt(pl.get('libre'))} libres y "
               f"{_ha_txt(pl.get('negociable'))} dentro de concesiones tituladas o en trámite")
        mejor = pl.get("mejor")
        par2.append(txt + (f"; la unidad con más superficie libre es {_corto(mejor['unidad'])} ({_ha_txt(mejor['ha'])})." if mejor else "."))
    if pn:
        par2.append(f"Sin descontar hierro ni arcilla (geología + NDVI) la superficie libre llega a {_ha_txt(pn.get('libre'))}.")
    if restr:
        tot = sum(float(r.get("pct") or 0) for r in restr)
        par2.append(f"Las áreas protegidas o restringidas ocupan el {_num(tot)} % del área: "
                    + "; ".join(r["nombre"] for r in restr[:3]) + ".")
    else:
        par2.append("No hay áreas protegidas dentro del área.")
    if L_:
        par2.append(f"{L_.get('n_concesiones', 0)} derechos mineros cubren el {_num(L_.get('concesiones_pct') or 0)} % del área y el "
                    f"{_num(L_.get('util_pct') or L_.get('libre_pct') or 0)} % es libre y utilizable.")
    if p.get("ruta_km"):
        par2.append(f"La planta está a {_num(p['ruta_km'], 0)} km por carretera ({_num(p.get('ruta_pista') or 0, 0)} km asfaltados y "
                    f"{_num(p.get('ruta_trocha') or 0, 0)} km de trocha).")
    elif ex.get("km_fabrica"):
        par2.append(f"La planta está a ≈ {ex['km_fabrica']} km en línea recta.")
    pets = p.get("petitorios") or []
    if pets:
        x = pets[0]
        nc = len(x.get("cuadriculas") or [])
        par2.append(f"{'El petitorio del usuario' if x.get('propio') else 'El petitorio propuesto P1'} reúne {nc} cuadrícula"
                    f"{'s' if nc != 1 else ''} de 100 ha con {_ha_txt(float(x.get('libre') or 0) + float(x.get('libreR') or 0))} libres.")
    par2.append("Los resultados son referenciales: los índices satelitales son relativos al área y deben confirmarse con muestreo, "
                f"análisis químico ({QUIMICA.get(p.get('material') or 'arena_silicea', QUIMICA['arena_silicea'])}) y la verificación "
                "del catastro en INGEMMET.")
    lug = laminas.lugar(*_centro(c))
    claves = [materia, "vidrio flotado", "prospección", "Sentinel-2", "teledetección", "catastro minero",
              lug["departamento"] if lug["departamento"] != "—" else "", "INGEMMET"]
    cifras = [["Área evaluada", _ha_txt(ha_area)],
              ["Zonas de interés A · B · C", f"{_num(hc['A'], 0)} · {_num(hc['B'], 0)} · {_num(hc['C'], 0)} ha"]]
    if pl:
        cifras.append(["Prioridad libre", f"{_ha_txt(pl.get('libre'))} libres · {_ha_txt(pl.get('negociable'))} en concesión"])
    if im.get("fecha"):
        cifras.append(["Toma Sentinel-2", f"{im['fecha']} · {_pct(im.get('nubes'))} % de nubes"])
    cifras.append(["Distancia a la planta", f"{_num(p['ruta_km'], 0)} km por carretera" if p.get("ruta_km")
                   else f"≈ {ex.get('km_fabrica', '—')} km en línea recta"])
    secc = [{"titulo": "Resumen", "recuadro": True, "parrafos": [" ".join(par1), " ".join(par2)]},
            {"titulo": "Palabras clave", "parrafos": ["; ".join(x for x in claves if x) + "."]},
            {"titulo": "Cifras principales", "datos": cifras},
            {"titulo": "Índice", "nueva_pagina": True, "indice": p.get("indice") or []}]
    return laminas.pagina_texto({**b, "titulo": "Resumen e índice", "capitulo": {},
                                 "fuente": "INGEMMET · ESA Copernicus · IGN", "secciones": secc})


# ------------------------------------------------------------------ 1. INTRODUCCIÓN
def introduccion(p: dict) -> bytes:
    import relieve
    c = p["celda"]
    b = _base(p)
    ex = p.get("extra") or {}
    materia = _minus(p.get("materia") or "arena silícea")
    la, lo = _centro(c)
    zona = b["_zona"]
    E, N = _utm(la, lo, zona)
    lug = laminas.lugar(la, lo)
    ha_area = float(p.get("ha_celda") or 0)
    cons = p.get("concesiones") or []
    if _es_conc(c):
        cn = cons[0] if cons else {}
        obj = (f"Evaluar la concesión {c['nombre']}" + (f" (código {_cod_conc(c)}" + (f", {cn['estado']}" if cn.get("estado") else "") + ")"
               if _cod_conc(c) else "") + f" como fuente de {materia}")
    else:
        obj = f"Evaluar la cuadrícula 1:25 000 {c['codigo']} como fuente de {materia}"
    obj += (f" para la planta de {p['empresa']} en San Vicente de Cañete" if p.get("empresa") else "") + (
        ", integrando la geología de INGEMMET, la teledetección Sentinel-2, la condición legal del terreno (catastro minero y "
        "áreas reservadas), el relieve, el acceso y los antecedentes bibliográficos, para delimitar las áreas libres más "
        "favorables y orientar el trabajo de campo y un eventual petitorio.")
    prov = f"la provincia de {lug['provincia']}, " if lug["provincia"] != "—" else ""
    ubic = (f"El área se ubica en {prov}departamento de {lug['departamento']}, en la hoja {p.get('hoja100') or '—'} de la Carta "
            f"Nacional 1:100 000 (IGN)" + (f", cuadrícula 1:25 000 {c['base']}" if c.get("base") else "")
            + f". Su centro está en {abs(la):.5f}° S, {abs(lo):.5f}° O (UTM WGS 84 zona {zona} S: {E:.0f} E, {N:.0f} N) y "
            f"abarca {_ha_txt(ha_area)}.")
    if p.get("ruta_km"):
        acc = (f"Desde la planta de San Vicente de Cañete (≈ {ex.get('km_fabrica', '—')} km en línea recta) se llega por "
               f"{_num(p['ruta_km'], 0)} km de carretera: {_num(p.get('ruta_pista') or 0, 0)} km asfaltados y "
               f"{_num(p.get('ruta_trocha') or 0, 0)} km de trocha (OpenStreetMap, ruta calculada con Valhalla)."
               + (f" Camión: {p['ruta_camion']}" if p.get("ruta_camion") else ""))
    else:
        acc = f"La planta de San Vicente de Cañete está a ≈ {ex.get('km_fabrica', '—')} km en línea recta."
    datos = [["Área", _area_txt(c)], ["Hoja 1:100 000 (IGN)", p.get("hoja100") or "—"],
             ["Límites norte · sur", f"{laminas.gms(c['norte'], True)} · {laminas.gms(c['sur'], True)}"],
             ["Límites oeste · este", f"{laminas.gms(c['oeste'], False)} · {laminas.gms(c['este'], False)}"],
             ["Centro (WGS 84)", f"{la:.5f}°, {lo:.5f}°"], ["Centro UTM", f"{E:.0f} E · {N:.0f} N · zona {zona} S"],
             ["Superficie", _ha_txt(ha_area)]]
    try:
        import numpy as _np
        z, _ = relieve.dem(c["sur"], c["oeste"], c["norte"], c["este"])
        datos.append(["Altitud (Copernicus DEM)", f"{_num(float(_np.nanmin(z)), 0)} a {_num(float(_np.nanmax(z)), 0)} m s. n. m."])
    except Exception:  # noqa: BLE001
        pass
    datos.append(["Distancia a la planta", f"{_num(p['ruta_km'], 0)} km por carretera" if p.get("ruta_km")
                  else f"≈ {ex.get('km_fabrica', '—')} km en línea recta"])
    geo = _geo(p)
    tot = sum(float(u.get("ha") or 0) for u in geo) or 1
    marco = (f"La carta geológica de INGEMMET ({_carta_txt(p)}) registra en el área {len(geo)} unidad"
             f"{'es' if len(geo) != 1 else ''} con interés para {materia}. La clase resume la lectura de la litología y la "
             "descripción de cada polígono: A = depósito o roca principal de la materia prima; B = roca o formación de interés; "
             "C = mención secundaria, por verificar en campo.") if geo else "La carta geológica no registra unidades de interés en el área."
    elegidas = ex.get("unidades_elegidas") or []
    secc = [{"titulo": "Objetivo", "parrafos": [obj]},
            {"titulo": "Ubicación y acceso", "parrafos": [ubic, acc]},
            {"titulo": "Datos del área de estudio", "datos": datos},
            {"titulo": "Marco geológico", "nueva_columna": True,
             "parrafos": [marco] + ([f"Para la Prioridad libre se eligieron: {', '.join(_corto(u) for u in elegidas)}."] if elegidas else []),
             **({"tabla": {"cab": ["Unidad", "Carta", "Clase", "Área", "%"], "anchos": [0.44, 0.14, 0.12, 0.18, 0.12],
                           "filas": [[_corto(u["unidad"]), "1:50 000" if u.get("escala") != "100K" else "1:100 000", u.get("clase") or "—",
                                      _ha_txt(u["ha"]), _num(100 * float(u["ha"]) / tot)] for u in geo[:12]],
                           "nota": "Área de cada unidad dentro del área analizada (polígonos de la carta recortados)."}} if geo else {})},
            {"titulo": "Alcance y limitaciones",
             "vinetas": ["Información secundaria|: el estudio usa datos públicos; no incluye muestreo ni análisis de laboratorio.",
                         "Índices satelitales|: son relativos al área (percentiles); indican limpieza superficial, no contenido químico.",
                         f"Catastro|: cambia a diario; las cifras corresponden a la consulta del {date.today():%d/%m/%Y}.",
                         "Escala|: la carta geológica generaliza los contactos; los límites pueden diferir decenas de metros en campo.",
                         "Distancias|: en línea recta salvo indicación; tiempos y estado de las vías son referenciales."]}]
    return laminas.pagina_texto({**b, "titulo": "Introducción", "fuente": "INGEMMET · IGN · Copernicus DEM",
                                 "secciones": secc})


# ------------------------------------------------------------------ 2. MATERIALES Y MÉTODOS
def metodos(p: dict) -> bytes:
    b = _base(p)
    ex = p.get("extra") or {}
    im = p.get("imagen") or {}
    hoy = f"{date.today():%d/%m/%Y}"
    sin_sat = bool(ex.get("sin_satelite")) or not im.get("fecha")
    fuentes = [["Geología", "INGEMMET · GEOCATMIN (geología integrada)", _carta_txt(p), f"consulta {hoy}"]]
    if not sin_sat:
        fuentes.append(["Imagen satelital", f"Sentinel-2 L2A · {ex.get('fuente_s2') or 'ESA Copernicus'}", "10–20 m", im.get("fecha") or "—"])
    em = ex.get("emit") or {}
    if em:
        fuentes.append(["Minerales (espectrometría)", "NASA EMIT L2B MIN v002 (LP DAAC)", "60 m", em.get("fecha") or "—"])
    fuentes += [["Catastro minero", "INGEMMET · GEOCATMIN", "vectorial", f"en vivo, {hoy}"],
                ["Áreas reservadas", "INGEMMET · SERNANP · SERFOR", "vectorial", f"en vivo, {hoy}"],
                ["Cobertura del suelo", "Esri Land Cover / ESA WorldCover", "10 m", "último año"],
                ["Relieve", "Copernicus DEM GLO-30 (ESA)", "30 m", "2021"],
                ["Carta Nacional", "IGN (servicio de INGEMMET)", "1:100 000", "2011"],
                ["Vías y rutas", "OpenStreetMap · Valhalla", "vectorial", hoy],
                ["Bibliografía", "Boletines de INGEMMET, tesis y artículos", "texto y OCR", "biblioteca local"]]
    secc = [{"titulo": "Fuentes de información",
             "tabla": {"cab": ["Información", "Fuente", "Escala", "Fecha"], "anchos": [0.22, 0.42, 0.16, 0.20], "filas": fuentes}},
            {"titulo": "Clasificación geológica",
             "parrafos": ["Cada polígono de la carta se clasifica leyendo su litología y su descripción completa: A = depósito o roca "
                          "principal de la materia prima; B = roca o formación de interés; C = mención secundaria. Las rocas ígneas o "
                          "volcánicas bajan la clase. Donde no hay hoja 1:50 000 se usa la 1:100 000, recortada al hueco y sin "
                          "superponerse. Para el vidrio se lee además la descripción por tramos (color, grano, rocas finas "
                          "intercaladas) para estimar la aptitud de cada unidad."]}]
    if not sin_sat:
        secc.append({"titulo": "Procesamiento de la imagen Sentinel-2",
                     "parrafos": [f"Se eligió automáticamente la toma del {im.get('fecha')} ({im.get('nubes', '—')} % de nubes en el área), "
                                  "priorizando la época seca (junio–octubre), sin nubes y con la menor vegetación. Los índices se calculan "
                                  "con reflectancias L2A y se expresan como percentil (0–100) dentro de cada unidad elegida: son relativos "
                                  "y miden limpieza superficial, no composición química."],
                     "vinetas": ["NDVI|: (B8 − B4) / (B8 + B4): vegetación (Rouse et al., 1974).",
                                 "BSI|: ((B11 + B4) − (B8 + B2)) / ((B11 + B4) + (B8 + B2)): suelo y roca desnuda (Rikimaru et al., 2002).",
                                 "Anomalía ferruginosa|: rango(B4/B2 + B4/B3) + rango(B11/B8A): óxidos férricos y minerales ferrosos (van der Meer et al., 2014).",
                                 "Arcillas|: B11/B12: absorción a 2,2 µm de arcillas, micas y sulfatos."]})
    if em:
        secc.append({"titulo": "Minerales superficiales con EMIT (NASA)",
                     "parrafos": [f"Se usó el producto EMIT L2B «Estimated Mineral Identification» de la toma del {em.get('fecha') or '—'} "
                                  f"({em.get('nubes', '—')} % de nubes en la escena): espectrómetro de 285 bandas (0,38–2,5 µm) en la "
                                  "Estación Espacial Internacional que identifica, por píxel de 60 m, el mineral dominante en superficie "
                                  "comparando su espectro con una biblioteca de 312 referencias (Tetracorder; Clark et al., 2003). Da dos "
                                  "resultados independientes: grupo 1 (≈ 1 µm: óxidos de hierro y Fe²⁺) y grupo 2 (≈ 2 µm: carbonatos, "
                                  "arcillas, micas y sulfatos). "
                                  + ("Las cifras se calcularon solo dentro del polígono de la concesión, pesando cada píxel por la parte "
                                     "que cae dentro, y por unidad geológica. " if em.get("area") == "poligono"
                                     else "Las cifras se calcularon por unidad geológica dentro del área. ")
                                  + "La NASA valida diez minerales (calcita, dolomita, clorita, vermiculita, goethita, hematita, yeso, "
                                    "caolinita, illita/moscovita y montmorillonita); el cuarzo no tiene absorciones en ese rango y la "
                                    "vegetación y las nubes tapan la señal."]})
    secc.append({"titulo": "Condición legal y uso del suelo", "nueva_columna": True,
                 "parrafos": ["El catastro minero (titulados, en trámite, extinguidos) y las áreas reservadas se consultan en vivo en "
                              "GEOCATMIN. Las áreas prohibidas (ANP de uso indirecto, zonas arqueológicas, defensa…) se excluyen; las "
                              "restringidas (ANP de uso directo, amortiguamiento, fajas marginales…) se muestran aparte porque requieren "
                              "permiso. Lo libre se descuenta además de cultivos, centros poblados, vías y ríos (cobertura del suelo y "
                              "cartografía base) para obtener lo utilizable para cantera."]})
    secc.append({"titulo": "Prioridad libre", "recuadro": True,
                 "parrafos": ["Prioridad libre = unidades geológicas elegidas ∩ "
                              + (f"{ex.get('filtros')} (percentiles dentro de cada unidad, filtro modal 3 × 3)" if not sin_sat
                                 else "áreas libres (sin Sentinel-2: no descuenta hierro ni arcillas)")
                              + " − áreas prohibidas. El resultado se clasifica por color: libre y utilizable, en concesión titulada o en "
                                "trámite (negociable), libre pero no apto (chacra, poblado, vía, río), sobre derecho extinguido y "
                                "libre o en concesión dentro de un área restringida."]})
    secc.append({"titulo": "Revisión bibliográfica",
                 "parrafos": ["Los boletines de INGEMMET, tesis y artículos de la biblioteca se leen con su capa de texto y, en las páginas "
                              "escaneadas, con OCR. Para cada unidad se buscan las páginas que la nombran dentro de los documentos que "
                              "cubren el área; en los regionales solo cuentan las citas que nombran una localidad a ≤ 15 km. Si dos "
                              "documentos describen el mismo lugar, se toma el más reciente."]})
    secc.append({"titulo": "Coordenadas, petitorio y acceso",
                 "parrafos": ["Las coordenadas se dan en UTM WGS 84 (zona de la cuadrícula) y en grados decimales, calculadas con pyproj. "
                              "Las cuadrículas de 100 ha siguen la grilla del catastro minero (1 km UTM). La ruta desde la planta se "
                              "calcula sobre OpenStreetMap con Valhalla y se clasifica por tramos (asfaltado, trocha, a pie)."]})
    return laminas.pagina_texto({**b, "titulo": "Materiales y métodos", "fuente": "INGEMMET · ESA Copernicus · OpenStreetMap",
                                 "secciones": secc})


# ------------------------------------------------------------------ REFERENCIAS
def _docs_citados(p: dict) -> list[str]:
    """Documentos de la biblioteca citados en el informe de esta área (antecedentes, evidencia por unidad, figuras)."""
    import evidencia_bib
    import supermaduras as sm
    c = p["celda"]
    cod = _cod(c)
    usados: set[str] = set()
    try:
        d = sm.datos() or {}
        U = {u["id"]: u for u in d.get("unidades", [])}
        for x in (sm.en_celda(cod) or {}).get("unidades", []):
            usados.update(ci["bol"] for ci in U.get(x["id"], {}).get("citas", [])[:3])
    except Exception:  # noqa: BLE001
        pass
    try:
        evid = evidencia_bib._json().get(cod) or {}
        for _, e in sorted(evid.items(), key=lambda kv: (_orden_cita(kv[1]), -kv[1]["n_paginas"]))[:5]:
            usados.update(e.get("boletines", []))
    except Exception:  # noqa: BLE001
        pass
    try:
        uds = [u.get("nombre") for u in p.get("unidades") or [] if u.get("nombre")] or None
        for f in evidencia_bib.figuras(cod, p.get("material") or evidencia_bib.SILICE, uds, maximo=6):
            usados.add(f["codigo"])
    except Exception:  # noqa: BLE001
        pass
    return sorted(x for x in usados if x)


def _ref_doc(cod: str) -> str:
    """Referencia de un documento de la biblioteca: datos de supermaduras.json, del catálogo de INGEMMET o del índice."""
    import json as _json
    import re as _re

    import supermaduras as sm
    B = (sm.datos() or {}).get("boletines", {})
    serie = cod.rsplit("-", 1)[-1] if "-" in cod else ""
    nserie = {"A": "Serie A: Carta Geológica Nacional", "B": "Serie B: Geología Económica", "C": "Serie C: Geodinámica",
              "D": "Serie D: Estudios Regionales"}.get(serie, "")
    if cod in B:
        x = B[cod]
        return (f"{x.get('autores') or 'INGEMMET'} ({x.get('anio') or 's. f.'}). {x.get('titulo', '').rstrip('.')}. "
                f"INGEMMET, Boletín {cod}" + (f", {nserie}" if nserie else "") + ".")
    titulo, anio = "", None
    try:
        import biblioteca
        if biblioteca.DB.exists():
            import sqlite3
            con = sqlite3.connect(biblioteca.DB)
            r = con.execute("SELECT titulo FROM boletines WHERE codigo = ?", (cod,)).fetchone()
            titulo = (r[0] if r else "") or ""
            anio = biblioteca.anio(con, cod)
            con.close()
    except Exception:  # noqa: BLE001
        pass
    if not titulo:
        try:
            ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "catalogo_boletines.json")
            cat = _json.load(open(ruta, encoding="utf-8"))
            x = next((a for a in cat if a.get("codigo") == cod), None)
            if x:
                t = _re.sub(r",?\s*BOL\.?\s*[\w-]+\s*$", "", x.get("titulo", ""), flags=_re.I)
                t = " ".join(t.split()).title()
                for w in (" De ", " Del ", " La ", " Las ", " Los ", " Y ", " En ", " E "):
                    t = t.replace(w, w.lower())
                titulo = t.replace("Boletin", "Boletín")
        except Exception:  # noqa: BLE001
            pass
    if serie == "L":
        return f"{titulo or 'Estudio local'} ({anio or 's. f.'}). Documento {cod} de la biblioteca (tesis o artículo)."
    return f"INGEMMET ({anio or 's. f.'}). {titulo or 'Boletín ' + cod}. Boletín {cod}" + (f", {nserie}" if nserie else "") + "."


def referencias(p: dict) -> bytes:
    b = _base(p)
    im = p.get("imagen") or {}
    anio = date.today().year
    hoy = f"{date.today():%d/%m/%Y}"
    datos = sorted([
        f"European Space Agency. (2021). Copernicus DEM: Global Digital Elevation Model (GLO-30). https://doi.org/10.5270/ESA-c5d3d65",
        f"European Space Agency. ({anio}). Sentinel-2 MSI Level-2A" + (f", toma del {im['fecha']}" if im.get("fecha") else "")
        + ". Copernicus Data Space Ecosystem. https://dataspace.copernicus.eu",
        f"Esri. ({anio}). World Imagery y World Hillshade [servicios de mapas]. https://www.arcgis.com",
        f"Instituto Geográfico Nacional. (2011). Carta Nacional 1:100 000" + (f", hoja {p['hoja100']}" if p.get("hoja100") else "")
        + " [escaneada y georreferenciada por INGEMMET, SERV_CARTA_IGN].",
        f"INGEMMET. ({anio}). GEOCATMIN: geología integrada 1:50 000 y 1:100 000, catastro minero y áreas reservadas "
        f"[consulta del {hoy}]. https://geocatmin.ingemmet.gob.pe",
        f"OpenStreetMap contributors. ({anio}). OpenStreetMap [datos de vías, licencia ODbL]; ruta calculada con Valhalla. https://www.openstreetmap.org",
        "Karra, K., Kontgis, C., Statman-Weil, Z., Mazzariello, J. C., Mathis, M. y Brumby, S. P. (2021). Global land use/land "
        "cover with Sentinel 2 and deep learning. IGARSS 2021, 4704–4707.",
        "Zanaga, D., Van De Kerchove, R., Daems, D. et al. (2022). ESA WorldCover 10 m 2021 v200. https://doi.org/10.5281/zenodo.7254221",
        "Runfola, D. et al. (2020). geoBoundaries: A global database of political administrative boundaries. PLoS ONE, 15(4), e0231866.",
    ])
    metodos_ = [
        "Rikimaru, A., Roy, P. S. y Miyatake, S. (2002). Tropical forest cover density mapping. Tropical Ecology, 43(1), 39–47.",
        "Rouse, J. W., Haas, R. H., Schell, J. A. y Deering, D. W. (1974). Monitoring vegetation systems in the Great Plains with "
        "ERTS. Third ERTS Symposium, NASA SP-351, 309–317.",
        "van der Meer, F. D., van der Werff, H. M. A. y van Ruitenbeek, F. J. A. (2014). Potential of ESA's Sentinel-2 for geological "
        "applications. Remote Sensing of Environment, 148, 124–133.",
    ]
    em = (p.get("extra") or {}).get("emit") or {}
    if em:
        datos = sorted(datos + [
            "Green, R. O. et al. (2023). EMIT L2B Estimated Mineral Identification and Band Depth and Uncertainty 60 m V002"
            + (f", toma del {em['fecha']}" if em.get("fecha") else "")
            + ". NASA EOSDIS Land Processes DAAC. https://doi.org/10.5067/EMIT/EMITL2BMIN.002"])
        metodos_ = sorted(metodos_ + [
            "Clark, R. N., Swayze, G. A., Livo, K. E., Kokaly, R. F., Sutley, S. J., Dalton, J. B., McDougal, R. R. y Gent, C. A. "
            "(2003). Imaging spectroscopy: Earth and planetary remote sensing with the USGS Tetracorder and expert systems. "
            "Journal of Geophysical Research, 108(E12), 5131."])
    norma = ["Decreto Supremo N.º 014-92-EM (1992). Texto Único Ordenado de la Ley General de Minería. Lima: Ministerio de Energía y Minas.",
             "Decreto Supremo N.º 020-2020-EM (2020). Reglamento de Procedimientos Mineros. Lima: Ministerio de Energía y Minas."]
    docs = [_ref_doc(k) for k in _docs_citados(p)]
    secc = [{"titulo": "Datos cartográficos y satelitales", "vinetas": datos},
            {"titulo": "Métodos e índices espectrales", "vinetas": metodos_},
            {"titulo": "Normativa", "vinetas": norma},
            {"titulo": "Boletines y documentos consultados", "nueva_columna": True,
             "vinetas": sorted(set(docs)) or ["No se citaron documentos de la biblioteca para esta área."]}]
    return laminas.pagina_texto({**b, "titulo": "Referencias", "fuente": "Biblioteca de Prospector RMI", "secciones": secc})


# ------------------------------------------------------------------ FICHA DE COORDENADAS
def _limpiar_vertices(utm: list[tuple], geo: list[tuple]) -> tuple[list, list]:
    """Quita vértices repetidos (< 5 cm) y alineados (a < 25 cm de la recta entre sus vecinos)."""
    import math
    u, g = [], []
    for a, b_ in zip(utm, geo):
        if u and math.dist(a, u[-1]) < 0.05:
            continue
        u.append(a)
        g.append(b_)
    if len(u) > 1 and math.dist(u[0], u[-1]) < 0.05:
        u, g = u[:-1], g[:-1]
    cambio = True
    while cambio and len(u) > 3:
        cambio = False
        for i in range(len(u)):
            p0, p1, p2 = u[i - 1], u[i], u[(i + 1) % len(u)]
            base = math.dist(p0, p2)
            if base < 1e-6:
                continue
            area2 = abs((p2[0] - p0[0]) * (p1[1] - p0[1]) - (p1[0] - p0[0]) * (p2[1] - p0[1]))
            if area2 / base < 0.25:
                del u[i], g[i]
                cambio = True
                break
    return u, g


def _fmt_m(v: float, enteros: bool) -> str:
    return f"{round(v):d}" if enteros else f"{v:.2f}"


def _plano(partes_geo: list[list[tuple]], color: tuple, ancho: int, alto: int) -> "Image":
    """Plano de ubicación del polígono: imagen satelital, grilla UTM rotulada, vértices numerados, norte y escala."""
    import math

    from PIL import ImageDraw
    L = laminas
    lons = [x for pt in partes_geo for x, _ in pt]
    lats = [y for pt in partes_geo for _, y in pt]
    img, mr = L.satelite(min(lons), min(lats), max(lons), max(lats), ancho, alto, margen=0.35)
    dm = ImageDraw.Draw(img, "RGBA")
    span = mr.X1 - mr.X0
    paso = next((s for s in (50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000) if span / s <= 6), 10000)
    f_g = L._fuente(13, True)
    for gx in range(int(math.ceil(mr.X0 / paso) * paso), int(mr.X1), paso):
        x = (gx - mr.X0) / span * ancho
        dm.line([(x, 0), (x, alto)], fill=(255, 255, 255, 110), width=1)
        if x + 4 + dm.textlength(f"{gx} E", font=f_g) < ancho - 84:            # sin cortarse ni tapar el norte
            dm.text((x + 4, 6), f"{gx} E", font=f_g, fill=(255, 255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0, 255))
    for gy in range(int(math.ceil(mr.Y0 / paso) * paso), int(mr.Y1), paso):
        y = (mr.Y1 - gy) / (mr.Y1 - mr.Y0) * alto
        dm.line([(0, y), (ancho, y)], fill=(255, 255, 255, 110), width=1)
        if 40 < y - 18 and y < alto - 8:                                         # sin pisar los rótulos «E» de arriba
            dm.text((6, y - 18), f"{gy} N", font=f_g, fill=(255, 255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0, 255))
    f_v = L._fuente(12, True)
    for pt in partes_geo:
        pts = [mr.geo_px(x, y) for x, y in pt]
        dm.line(pts + [pts[0]], fill=(0, 0, 0, 255), width=8, joint="curve")
        dm.line(pts + [pts[0]], fill=color + (255,), width=4, joint="curve")
        if len(pt) <= 40:
            for i, (x, y) in enumerate(pts, 1):
                dm.ellipse([x - 12, y - 12, x + 12, y + 12], fill=(255, 255, 255, 240), outline=color + (255,), width=2)
                dm.text((x, y), str(i), font=f_v, fill=(20, 24, 31, 255), anchor="mm")
    nx, ny = ancho - 44, 34
    dm.polygon([(nx, ny), (nx - 14, ny + 36), (nx, ny + 28), (nx + 14, ny + 36)], fill=(255, 255, 255, 235), outline=(0, 0, 0, 255))
    dm.text((nx, ny + 52), "N", font=L._fuente(20, True), fill=(255, 255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0, 255))
    largo = next((s for s in (50, 100, 200, 250, 500, 1000, 2000, 5000) if s / span * ancho >= ancho * 0.18), 5000)
    lpx = largo / span * ancho
    x0, y0 = ancho - lpx - 70, alto - 34                  # abajo a la DERECHA: no tapa los rótulos «N» del borde izquierdo
    dm.rectangle([x0 - 14, y0 - 26, x0 + lpx + 56, y0 + 18], fill=(255, 255, 255, 220))
    dm.rectangle([x0, y0, x0 + lpx, y0 + 8], fill=(20, 24, 31, 255))
    dm.text((x0, y0 - 4), "0", font=f_g, fill=(20, 24, 31, 255), anchor="ls")
    dm.text((x0 + lpx, y0 - 4), f"{largo} m" if largo < 1000 else f"{largo // 1000} km", font=f_g, fill=(20, 24, 31, 255), anchor="ms")
    return img.convert("RGB")


def _alto_secciones(secc: list[dict], colw: int) -> int:
    """Alto aproximado (px) que ocupan `secc` en una columna de `laminas.pagina_texto` (títulos, fichas y tablas)."""
    from PIL import Image, ImageDraw
    L = laminas
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    h = 0
    for s_ in secc:
        if s_.get("titulo"):
            h += 60
        for k, v in s_.get("datos") or []:
            lk = len(L._envolver(str(k).upper(), L._fuente(15, True), int(colw * 0.34) - 12, d)[:2])
            lv = len(L._envolver(str(v), L._serif(19), int(colw * 0.66) - 8, d)[:4])
            h += max(lk * 22, lv * 27) + 14
        if s_.get("datos"):
            h += 16
        tb = s_.get("tabla")
        if tb:
            h += (32 if tb.get("titulo") else 0) + 36 + (31 if tb.get("compacta") else 35) * len(tb.get("filas") or [])
            if tb.get("nota"):
                h += 20 * len(L._envolver(tb["nota"], L._oblicua(14), colw, d)) + 12
            h += 18
    return h


# PÁGINA NO DISPONIBLE (25/12/2026): si una página del informe no se pudo generar (GEOCATMIN caído, Esri lento…),
# va esta en su lugar, con el mismo número: así el índice y «Página N de T» siguen siendo válidos y el lector sabe
# qué falta y por qué. Antes la página se saltaba y la numeración quedaba corrida.
NOMBRE_TIPO = {
    "carta_nacional": "Carta Nacional 1:100 000 del IGN", "geologia_completa": "Mapa geológico",
    "geologia_desc": "Descripción de las unidades geológicas", "topografia": "Mapa topográfico",
    "vista3d": "Vista 3D", "natural": "Imagen real · Sentinel-2 (4-3-2)", "swir": "Imagen geológica · Sentinel-2 (12-11-2)",
    "ndvi": "NDVI · vegetación", "bsi": "BSI · suelo y roca desnuda", "ferruginosas": "Anomalías ferruginosas",
    "arcillas": "Arcillas, micas y sulfatos", "protegidas": "Áreas protegidas y restringidas",
    "concesiones": "Concesiones mineras", "libres": "Zonas libres para petitorio",
    "geologia_libre": "Geología elegida en zonas libres", "prioridad": "Prioridad libre",
    "prioridad_ndvi": "Prioridad geología + NDVI", "petitorio": "Cuadrículas de 100 ha y petitorio",
    "petitorio_vertices": "Petitorio: cuadrículas y vértices", "ruta": "Mapa de ruta y distancias",
    "lugares": "Lugares citados en los boletines", "antecedentes": "Antecedentes bibliográficos",
    "unidades": "Análisis bibliográfico de las unidades", "estratigrafia": "Estratigrafía y lugares citados",
    "figuras": "Figuras y tablas de los documentos", "analisis": "Síntesis, conclusiones y recomendaciones",
    "referencias": "Referencias", "introduccion": "Introducción", "metodos": "Materiales y métodos",
    "coordenadas": "Ficha de coordenadas", "resumen": "Resumen e índice", "portada": "Portada",
    "geologia": "Mapa de geología de interés", "social": "Condición social",
}


def no_disponible(p: dict, motivo) -> bytes:
    """Página que reemplaza, con el mismo número, a una que no se pudo generar."""
    tipo = str(p.get("tipo") or "")
    nombre = str(p.get("titulo") or NOMBRE_TIPO.get(tipo) or tipo or "Página").strip()
    if p.get("lamina") and not p.get("capitulo") and not nombre.lower().startswith("lámina"):
        nombre = f"Lámina {str(p['lamina']).lstrip('0') or '0'}. {nombre}"
    motivo = str(motivo).strip() or "error desconocido"
    secc = [{"titulo": "Página no disponible", "recuadro": True, "parrafos": [
        f"Esta página no se pudo generar al armar el informe. Motivo: {motivo}",
        "Suele ocurrir cuando un servicio externo (GEOCATMIN de INGEMMET, Esri, Copernicus u OpenStreetMap) no "
        "responde en ese momento. Vuelva a generar el informe cuando el servicio esté en línea: el resto del "
        "documento y su numeración no cambian."]}]
    return laminas.pagina_texto({**p, "titulo": nombre, "secciones": secc})


MAX_VERTICES_FICHA = 400          # más vértices: «ver la exportación SIG»


def coordenadas(p: dict) -> bytes:
    """FICHA DE COORDENADAS (pedido del usuario, 25/12/2026): de la concesión elegida (titulada, en trámite, extinguida
    o ingresada por UTM/SIDEMCAT) o del petitorio (el del usuario o los propuestos): identificación, plano de ubicación
    y cuadro de vértices UTM WGS 84 (sin separador de miles, como el formulario de INGEMMET) con latitud y longitud."""
    from pyproj import Transformer
    from shapely.geometry import Polygon, shape
    from shapely.ops import transform as _tr
    b = _base(p)
    o = p.get("objeto") or {}
    es_pet = o.get("tipo") == "petitorio"
    partes: list[tuple[list, list]] = []           # [(utm [(E, N)], geo [(lon, lat)])]
    if es_pet:
        zona = int(o.get("zona") or b["_zona"])
        inv = Transformer.from_crs(32700 + zona, 4326, always_xy=True)
        utm = [(float(v["este"]), float(v["norte"])) for v in o.get("vertices") or []]
        if len(utm) < 3:
            raise RuntimeError("El petitorio no tiene vértices.")
        partes.append((utm, [inv.transform(e, n) for e, n in utm]))
        area_ha = Polygon(utm).area / 1e4
        perim = Polygon(utm).exterior.length
    else:
        g = shape(o["geometria"])
        zona = int(o.get("zona") or (int((g.centroid.x + 180) // 6) + 1))
        fw = Transformer.from_crs(4326, 32700 + zona, always_xy=True)
        for pol in laminas._poligonos(g):
            ring = list(pol.exterior.coords)
            partes.append(_limpiar_vertices([fw.transform(x, y) for x, y in ring], ring))
        gu = _tr(fw.transform, g)
        area_ha, perim = gu.area / 1e4, sum(q.exterior.length for q in laminas._poligonos(gu))
    enteros = all(abs(v - round(v)) < 0.02 for utm, _ in partes for pt in utm for v in pt)
    color = (laminas.COLOR_PET_PROPIO if o.get("propio") else laminas.COLOR_PETITORIO) if es_pet else laminas.COLOR_CONC_SEL
    nombre = o.get("nombre") or ("Petitorio" if es_pet else "Concesión")
    n_v = sum(len(u) for u, _ in partes)
    if es_pet:
        ident = [["Tipo", "Mi petitorio (cuadrículas elegidas por el usuario)" if o.get("propio") else "Petitorio propuesto (simulación)"],
                 ["Nombre", nombre], ["Cuadrículas de 100 ha", str(len(o.get("cuadriculas") or []))],
                 ["Superficie", f"{_num(area_ha, 2)} ha"],
                 ["Libre (de la base elegida)", _ha_txt(float(o.get("libre") or 0) + float(o.get("libreR") or 0))],
                 ["Sobre concesiones", _ha_txt(o.get("conc"))], ["Perímetro", f"{_num(perim, 0)} m"],
                 ["Datum · proyección", f"WGS 84 · UTM zona {zona} S"], ["N.º de vértices", str(n_v)],
                 ["Vigencia estimada", f"US$ {len(o.get('cuadriculas') or []) * 300} al año (régimen general, US$ 3/ha)"],
                 ["Estado", "Simulación: confirmar en GEOCATMIN el mismo día de presentar"]]
    else:
        ident = [["Tipo", "Derecho minero ingresado por coordenadas" if o.get("manual") else "Derecho minero (catastro de INGEMMET)"],
                 ["Código", o.get("codigo") or "—"], ["Nombre", nombre], ["Situación · estado", o.get("estado") or "—"]]
        if o.get("titular"):
            ident.append(["Titular", o["titular"]])
        if o.get("sustancia"):
            ident.append(["Sustancia", {"N": "No metálica", "M": "Metálica"}.get(o["sustancia"], o["sustancia"])])
        if o.get("ha_titulo"):
            ident.append(["Área del título", f"{_num(float(o['ha_titulo']), 2)} ha"])
        ident += [["Área del polígono", f"{_num(area_ha, 2)} ha"], ["Perímetro", f"{_num(perim, 0)} m"],
                  ["Datum · proyección", f"WGS 84 · UTM zona {zona} S"], ["N.º de vértices", str(n_v)]]
        if o.get("fecha"):
            ident.append(["Fecha de formulación", _fecha_txt(o["fecha"])])
        ident.append(["Fuente", f"{o.get('fuente') or 'INGEMMET · GEOCATMIN'} · consulta {date.today():%d/%m/%Y}"])
    filas = []
    for k, (utm, geo) in enumerate(partes):
        for i, ((e, n), (lon, lat)) in enumerate(zip(utm, geo), 1):
            filas.append([f"{k + 1}.{i}" if len(partes) > 1 else str(i), _fmt_m(e, enteros), _fmt_m(n, enteros), f"{lat:.6f}", f"{lon:.6f}"])
    nota = (f"Coordenadas UTM WGS 84 zona {zona} S sin separador de miles, como las pide el formulario de INGEMMET; latitud y "
            "longitud en grados decimales (WGS 84) calculadas con pyproj. "
            + ("Vértices en sentido horario desde el noroeste." if es_pet else "Verificar contra el título o el reporte de SIDEMCAT."))
    sec_id = {"titulo": "Identificación", "datos": ident}

    def cuadro(filas_, compacta):
        return {"titulo": "Cuadro de coordenadas",
                "tabla": {"titulo": f"Vértices del {'petitorio' if es_pet else 'derecho minero'} · UTM WGS 84 zona {zona} S",
                          "cab": ["Vértice", "Este (m)", "Norte (m)", "Latitud", "Longitud"], "anchos": [0.13, 0.22, 0.23, 0.21, 0.21],
                          "filas": filas_, "compacta": compacta, "nota": nota}}

    extras = []
    orig = o.get("vertices") if not es_pet else None
    if orig and str(o.get("datum") or "").upper().startswith("PSAD"):
        extras.append({"titulo": "Coordenadas originales (PSAD 56)",
                       "tabla": {"cab": ["Vértice", "Este (m)", "Norte (m)"], "anchos": [0.2, 0.4, 0.4], "compacta": True,
                                 "filas": [[str(i), f"{float(v[0]):.2f}", f"{float(v[1]):.2f}"] for i, v in enumerate(orig, 1)],
                                 "nota": "Tal como se ingresaron (título antiguo); el cuadro principal las convierte a WGS 84."}})
    if es_pet and o.get("cuadriculas"):
        extras.append({"titulo": "Cuadrículas de 100 ha",
                       "tabla": {"cab": ["N.º", "Esquina SO (km E · km N)", "Libre", "En concesión"], "anchos": [0.12, 0.42, 0.23, 0.23],
                                 "compacta": True,
                                 "filas": [[str(i), f"{q['e']} · {q['n']}", _ha_txt(float(q.get('libre') or 0) + float(q.get('libreR') or 0)),
                                            _ha_txt(q.get("conc"))] for i, q in enumerate(o["cuadriculas"], 1)]}})
    # Hoja A4 vertical (26/12/2026): identificación, plano de ubicación (llena lo que queda de la primera hoja) y el
    # cuadro de vértices, que sigue en la hoja siguiente si no cabe (con el encabezado repetido).
    L = laminas
    colw = L.TEXTO_W
    geos = [geo for _, geo in partes]
    pie_pl = f"Polígono con sus vértices numerados sobre imagen Esri World Imagery; grilla UTM WGS 84 zona {zona} S."
    resto = L.CUERPO_1 - _alto_secciones([sec_id], colw) - 60 - 76 - 12
    alto_pl = max(480, min(820, resto))
    try:
        im_pl = _plano(geos, color, colw, alto_pl)
    except Exception:  # noqa: BLE001
        im_pl = None
    if len(filas) > MAX_VERTICES_FICHA:
        resto_v = len(filas) - (MAX_VERTICES_FICHA - 1)
        filas = filas[: MAX_VERTICES_FICHA - 1] + [["…", f"{resto_v} vértices más", "(ver la exportación", "SIG: KMZ o", "shapefile)"]]
    secc = [sec_id] + ([{"titulo": "Plano de ubicación", "alto_img": alto_pl, "imagenes": [{"img": im_pl, "pie": pie_pl}]}]
                       if im_pl is not None else []) + [cuadro(filas, len(filas) > 30)] + extras
    return laminas.pagina_texto({**b, "titulo": f"Ficha de coordenadas · {nombre}",
                                 "fuente": "INGEMMET (catastro minero) · cálculo propio" if not es_pet else "Simulación sobre la grilla del catastro",
                                 "secciones": secc})


# ------------------------------------------------------------------ BIBLIOTECA (boletines leídos con texto + OCR)
_NIV = {"alta": "apta", "media": "de aptitud media", "baja": "de aptitud baja", "no": "no apta"}


def _texto_biblioteca(e: dict, n_cita: int = 260) -> str:
    """«Biblioteca» de una unidad: páginas que la nombran, mejor cita para vidrio y química citada (evidencia_bib)."""
    niv = e.get("niveles") or {}
    partes = [f"{e['n_paginas']} página(s) la nombran en {', '.join('Bol. ' + k for k in e.get('boletines', [])) or 'los boletines'}"]
    cuenta = ", ".join(f"{niv[k]} {k}" for k in ("alta", "media", "baja", "no") if niv.get(k))
    if cuenta:
        partes[0] += f" (párrafos para vidrio: {cuenta})"
    ci = e.get("cita")
    if ci:
        t = ci["texto"].strip()
        t = t if len(t) <= n_cita else t[:n_cita].rsplit(" ", 1)[0].rstrip(",;:.") + "…"
        partes.append(f"Mejor párrafo ({_NIV[ci['nivel']]} para vidrio): «{t}» (Bol. {ci['codigo']}, p. {ci['pagina']}"
                      f"{', leído de imagen' if ci.get('ocr') else ''})")
    q = e.get("quimica") or []
    if q:
        partes.append("Química citada: " + "; ".join(
            f"SiO₂ {_num(x['SiO2'], 2)} %" + (f", Fe₂O₃ {_num(x['Fe2O3'], 2)} %" if x.get("Fe2O3") is not None else "")
            + f" (Bol. {x['codigo']}, p. {x['pagina']})" for x in q[:3]) + " — revisar en el PDF a qué muestra corresponde")
    return ". ".join(partes) + "."


# ------------------------------------------------------------------ ANTECEDENTES
def _orden_cita(e: dict) -> int:
    import vidrio_desc
    ci = e.get("cita")
    return vidrio_desc.ORDEN_NIVEL[ci["nivel"]] if ci else 9


def antecedentes(p: dict) -> bytes:
    import supermaduras as sm
    c = p["celda"]
    d = sm.datos()
    en = sm.en_celda(_cod(c))
    U = {u["id"]: u for u in d["unidades"]}
    B = d.get("boletines", {})
    # hoja 1:100 000 de la cuadrícula y sus vecinas (fila ±1, columna ±1; alfabeto de la Carta Nacional)
    import re as _re
    ALF = "abcdefghijklmnñopqrstuvxyz"
    mm = _re.match(r"(\d+)([a-zñ])", _cod(c))
    fila, col = int(mm.group(1)), ALF.index(mm.group(2))
    hojas = {f"{f}{ALF[k]}" for f in (fila - 1, fila, fila + 1) for k in (col - 1, col, col + 1) if 0 <= k < len(ALF)}
    hoja = f"{fila}{ALF[col]}"
    secc = []
    usados: set[str] = set()
    if en["unidades"]:
        vin = []
        for x in en["unidades"]:
            u = U.get(x["id"], {})
            citas = u.get("citas", [])[:3]
            usados.update(ci["bol"] for ci in citas)
            def recorta(t, n=170):
                t = t.strip()
                if len(t) <= n:
                    return t.rstrip(".")
                return t[:n].rsplit(" ", 1)[0].rstrip(",;:.") + "…"
            txt = "; ".join(f"«{recorta(ci['texto'])}» ({ci['ref'].split('·')[0].strip()}, p. {ci['pag']})" for ci in citas)
            vin.append(f"{x['nombre']}|: {_num(x['km2'])} km² en {x['afloramientos']} afloramientos (prioridad {x['prioridad']}: "
                       f"{x['prioridad_txt'].lower()}). {txt}.")
        secc.append({"titulo": "Unidades supermaduras en la cuadrícula",
                     "parrafos": ["Unidades de la cuadrícula descritas en los boletines de INGEMMET como areniscas cuarzosas, "
                                  "ortocuarcitas o arenas maduras a supermaduras:"], "vinetas": vin})
        nombres = {U[x["id"]]["nombre"].split(" (")[0] for x in en["unidades"] if x["id"] in U}
        hoja_de = lambda cod: (_re.match(r"(\d+[a-zñ])", str(cod)) or [None, ""])[1]  # noqa: E731
        quim = [q for q in d.get("quimica", []) if hoja_de(q.get("celda", "")) in hojas
                and any(n.split()[-1] in (q.get("unidad") or "") for n in nombres)]
        quim.sort(key=lambda q: -float(str(q.get("sio2_txt", "0")).replace(",", ".") or 0))
        if quim:
            usados.update(str(q.get("fuente", "")).split("·")[0].replace("Bol.", "").strip() for q in quim)
            secc.append({"titulo": f"Química de canteras (hoja {hoja} y vecinas)",
                         "tabla": {"cab": ["Cantera / ocurrencia", "Unidad", "SiO₂ %", "Fe₂O₃ %", "Cuadrícula"],
                                   "anchos": [0.36, 0.22, 0.13, 0.13, 0.16],
                                   "filas": [[q["nombre"], _corto(q.get("unidad", "")), q.get("sio2_txt", "—"),
                                              q.get("fe2o3_txt", "—"), q.get("celda", "—")] for q in quim[:12]],
                                   "nota": "Referencia para vidrio flotado: SiO₂ ≥ 98,5 % y Fe₂O₃ ≤ 0,10 % (en la práctica). "
                                           "Valores de INGEMMET, Bol. 33-B / 26-B / 30-B según la región."}})
        else:
            secc.append({"titulo": "Química", "parrafos": ["No hay canteras con análisis químico de estas unidades en la misma hoja 1:100 000."]})
    else:
        secc.append({"titulo": "Unidades supermaduras",
                     "parrafos": ["La cuadrícula no tiene unidades supermaduras registradas en el informe de boletines (51 boletines de "
                                  "INGEMMET). La evaluación se apoya solo en la carta geológica y en el satélite."]})
    import evidencia_bib
    evid = evidencia_bib._json().get(_cod(c)) or {}
    if evid:
        orden = sorted(evid.items(), key=lambda kv: (_orden_cita(kv[1]), -kv[1]["n_paginas"]))[:5]
        for _, e in orden:
            usados.update(e.get("boletines", []))
        secc.append({"titulo": "Lo que dicen los boletines de la biblioteca",
                     "parrafos": ["Búsqueda automática en los boletines de INGEMMET que cubren la cuadrícula (texto y páginas "
                                  "escaneadas leídas con OCR). Es lectura de texto: confirmar cada cita en el PDF."],
                     "vinetas": [f"{_corto(u)}|: {_texto_biblioteca(e, 200)}" for u, e in orden]})
    if en.get("fotos"):
        secc.append({"titulo": "Registro fotográfico (boletines de INGEMMET)", "nueva_columna": True,
                     "imagenes": [{"archivo": os.path.join(sm.CARPETA_FOTOS, f["archivo"]),
                                   "pie": f"{f.get('leyenda', '')[:150]} ({f.get('motivo', '')})"} for f in en["fotos"][:2]]})
    bol = [k for k in sorted(usados) if k in B]
    if bol:
        secc.append({"titulo": "Boletines consultados", "nueva_columna": not en.get("fotos"),
                     "vinetas": [f"Bol. {k}|: {B[k].get('autores', '')} ({B[k].get('anio') or 's. f.'}). {B[k].get('titulo', '')}." for k in bol]})
    return laminas.pagina_texto({**_base(p), "titulo": f"Antecedentes bibliográficos · {laminas.nombre_area(c)}",
                                 "fuente": "INGEMMET · boletines Serie A y Serie B", "secciones": secc})


# ------------------------------------------------------------------ UNIDADES ELEGIDAS (análisis bibliográfico)
def unidades(p: dict) -> bytes:
    """ANÁLISIS BIBLIOGRÁFICO DE LAS UNIDADES ELEGIDAS para la Prioridad libre (pedido del usuario, 24/11/2026: «de las
    que se seleccionan se analizan bibliográficamente, en el informe individual de cuadrícula»). Por unidad: la
    descripción de la carta de INGEMMET y su lectura para vidrio flotado (vidrio_desc = vidrio.ts: a favor, en contra,
    estrato, espesor), las citas de los boletines si es una unidad supermadura, la química de canteras de esa unidad en
    la hoja 1:100 000 y vecinas, y su resultado en la Prioridad libre (percentiles calculados dentro de la unidad)."""
    import re as _re
    import evidencia_bib
    import ranking
    import supermaduras as sm
    import vidrio_desc
    c = p["celda"]
    d = sm.datos() or {}
    U = {u["id"]: u for u in d.get("unidades", [])}
    B = d.get("boletines", {})
    ALF = "abcdefghijklmnñopqrstuvxyz"
    mm = _re.match(r"(\d+)([a-zñ])", _cod(c))
    fila, col = int(mm.group(1)), ALF.index(mm.group(2))
    hojas = {f"{f}{ALF[k]}" for f in (fila - 1, fila, fila + 1) for k in (col - 1, col, col + 1) if 0 <= k < len(ALF)}
    hoja_de = lambda cod: (_re.match(r"(\d+[a-zñ])", str(cod)) or [None, ""])[1]  # noqa: E731

    def recorta(t, n):
        t = (t or "").strip()
        return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:.") + "…"

    uds = p.get("unidades") or []
    filas_resumen = []
    secc = []
    usados: set[str] = set()
    for k, u in enumerate(uds[:6]):
        # la descripción que más área ocupa en la cuadrícula manda; las demás se mencionan
        descs = sorted(u.get("descripciones") or [], key=lambda x: -(x.get("ha") or 0))
        principal = descs[0] if descs else {"texto": "", "litologia": "", "roca": ""}
        ap = vidrio_desc.aptitud(principal.get("texto", ""), principal.get("litologia", ""), principal.get("roca", ""))
        vin = [f"Descripción (carta {p.get('escala') or '1:50 000'})|: «{recorta(principal.get('texto') or principal.get('litologia'), 330)}»"]
        lectura = f"{vidrio_desc.NIVEL_TEXTO[ap['nivel']]} (puntaje {ap['puntaje']}/100)"
        if ap["a_favor"]:
            lectura += f". A favor: {', '.join(ap['a_favor'])}"
        if ap["en_contra"]:
            lectura += f". En contra: {', '.join(ap['en_contra'])}"
        vin.append(f"Lectura para vidrio|: {lectura}.")
        estr = "; ".join(f"«{e['texto']}» ({e['tipo']})" for e in ap["estratos"]) or "la descripción no lo indica"
        vin.append(f"Estrato|: {estr}{'; espesor de la unidad ≈ ' + ap['espesor'] if ap['espesor'] else ''}.")
        if len(descs) > 1:
            vin.append(f"Otras descripciones|: la unidad tiene {len(descs)} polígonos con textos distintos en la cuadrícula; "
                       "se resume el de mayor área.")
        k_sm = ranking.unidad_sm(u.get("nombre", ""))
        usm = U.get(k_sm) if k_sm else None
        if usm:
            citas = usm.get("citas", [])[:2]
            usados.update(ci["bol"] for ci in citas)
            txt = "; ".join(f"«{recorta(ci['texto'], 160)}» ({ci['ref'].split('·')[0].strip()}, p. {ci['pag']})" for ci in citas)
            vin.append(f"Boletines|: unidad supermadura (prioridad {usm.get('prioridad')}: {str(usm.get('prioridad_txt', '')).lower()}; "
                       f"madurez {str(usm.get('madurez', '—')).rstrip('. ')}). {txt}.")
            quim = [q for q in d.get("quimica", []) if q.get("unidad_id") == k_sm and hoja_de(q.get("celda", "")) in hojas]
            quim.sort(key=lambda q: -float(q.get("sio2") or 0))
            if quim:
                q = quim[0]
                usados.update(str(x.get("fuente", "")).split("·")[0].replace("Bol.", "").strip() for x in quim)
                vin.append(f"Química|: {len(quim)} cantera(s) de esta unidad en la hoja y vecinas; la mejor, {q['nombre']} "
                           f"({q.get('celda', '—')}): SiO₂ {q.get('sio2_txt', '—')} %, Fe₂O₃ {q.get('fe2o3_txt', '—')} %.")
            else:
                vin.append("Química|: sin canteras analizadas de esta unidad en la hoja 1:100 000 ni en las vecinas.")
        else:
            vin.append("Boletines|: no figura entre las unidades supermaduras de los 51 boletines revisados; solo la carta la describe.")
        e_bib = evidencia_bib.para_unidad(_cod(c), u.get("nombre", ""))
        if e_bib:
            usados.update(e_bib.get("boletines", []))
            vin.append(f"Biblioteca|: {_texto_biblioteca(e_bib)}")
        else:
            vin.append("Biblioteca|: ningún boletín de la biblioteca que cubra la cuadrícula nombra esta unidad.")
        if u.get("libre") is not None:
            vin.append(f"Prioridad libre|: {_num(u.get('libre') or 0, 0)} ha libres y {_num(u.get('negociable') or 0, 0)} ha en concesión; "
                       f"pasa el {_num(u.get('pasa') or 0)} % de su parte visible (NDVI, anomalía ferruginosa y arcilla con percentiles de la propia unidad).")
        secc.append({"titulo": f"{k + 1}. {u.get('nombre', '—')} · clase {u.get('clase', '—')} · {_num(u.get('ha') or 0, 0)} ha",
                     "vinetas": vin, **({"nueva_columna": True} if k == (min(len(uds), 6) + 1) // 2 else {})})
        filas_resumen.append((vidrio_desc.ORDEN_NIVEL[ap["nivel"]], -ap["puntaje"], -(u.get("libre") or 0), u.get("nombre", "—"),
                              vidrio_desc.NIVEL_TEXTO[ap["nivel"]], u.get("libre") or 0, bool(usm),
                              (e_bib or {}).get("cita")))
    if filas_resumen:
        filas_resumen.sort()
        mejor = filas_resumen[0]
        par = [f"Unidades elegidas para la Prioridad libre: {len(uds)}. Por su descripción bibliográfica, la mejor para vidrio flotado es "
               f"{mejor[3]} ({mejor[4].lower()}, {_num(mejor[5], 0)} ha libres)"
               + (", además respaldada por los boletines como unidad supermadura." if mejor[6] else ".")]
        ci = mejor[7]
        if ci:
            par.append(f"En la biblioteca, su mejor párrafo es {_NIV[ci['nivel']]} para vidrio "
                       f"(Bol. {ci['codigo']}, p. {ci['pagina']})"
                       + (": coincide con la carta." if vidrio_desc.ORDEN_NIVEL[ci["nivel"]] <= mejor[0] else
                          ", menos favorable que la carta: revisar esa página."))
        refuerzan = [f[3] for f in filas_resumen[1:] if f[7] and vidrio_desc.ORDEN_NIVEL[f[7]["nivel"]] <= 1]
        if refuerzan:
            par.append("Otras unidades que algún boletín describe como apta o media para vidrio: " + ", ".join(_corto(x) for x in refuerzan) + ".")
        malas = [f[3] for f in filas_resumen if f[0] >= 2]
        if malas:
            par.append("Con lectura baja o no apta (rocas finas intercaladas, colores de hierro o roca principal no silícea): "
                       + ", ".join(malas) + ". Conviene revisarlas en campo antes de incluirlas.")
        par.append("La lectura es del texto de la carta y de los boletines, no un análisis químico: confirmar con muestreo de canal "
                   "(SiO₂, Fe₂O₃, Al₂O₃, TiO₂) y granulometría.")
        secc.append({"titulo": "Síntesis bibliográfica", "parrafos": par})
    else:
        secc.append({"titulo": "Unidades elegidas", "parrafos": ["No se eligió ninguna unidad para la Prioridad libre."]})
    bol = [k for k in sorted(usados) if k in B]
    if bol:
        secc.append({"titulo": "Boletines citados",
                     "vinetas": [f"Bol. {k}|: {B[k].get('autores', '')} ({B[k].get('anio') or 's. f.'}). {B[k].get('titulo', '')}." for k in bol]})
    return laminas.pagina_texto({**_base(p), "titulo": f"Análisis bibliográfico de las unidades elegidas · {laminas.nombre_area(c)}",
                                 "fuente": "INGEMMET · carta geológica y boletines Serie A y Serie B", "secciones": secc})


# ------------------------------------------------------------------ ESTRATIGRAFÍA Y LUGARES CITADOS (boletines)
def estratigrafia(p: dict) -> bytes:
    """ESTRATIGRAFÍA Y LUGARES CITADOS EN LOS BOLETINES (29/11/2026, pedido del usuario: «incorporar mapas, estratigrafía
    y hacer un mejor análisis»). Por unidad (las elegidas o, si no hay, las que nombran los boletines): espesor,
    contactos y edad según los boletines que cubren la cuadrícula; tabla de canteras con química y lugares que los
    boletines citan dentro de la cuadrícula (los números son los de la lámina «Lugares citados»); y la figura de la
    columna estratigráfica del boletín que más unidades de la cuadrícula nombra."""
    import evidencia_bib as ev
    c = p["celda"]
    nombres = [u.get("nombre", "") for u in (p.get("unidades") or [])] or list(ev.celda(_cod(c)).keys())
    secc = []
    usados: set[str] = set()
    vin_u = []
    for nom in nombres[:6]:
        e = ev.para_unidad(_cod(c), nom)
        if not e:
            continue
        est = e.get("estratigrafia") or {}
        partes = []
        for tipo, rot in (("espesor", "Espesor"), ("contacto", "Contactos"), ("edad", "Edad")):
            for x in (est.get(tipo) or [])[:1]:
                t = x["texto"] if len(x["texto"]) <= 240 else x["texto"][:240].rsplit(" ", 1)[0] + "…"
                partes.append(f"{rot}: «{t}» (Bol. {x['codigo']}, p. {x['pagina']}{', OCR' if x.get('ocr') else ''})")
                usados.add(x["codigo"])
        if partes:
            vin_u.append(f"{_corto(nom)}|: " + " ".join(partes))
    secc.append({"titulo": "Estratigrafía según los boletines",
                 "parrafos": ["Oraciones de los boletines de INGEMMET que cubren la cuadrícula sobre el espesor, las relaciones de "
                              "contacto y la edad de cada unidad (lectura automática del texto; confirmar en el PDF)."],
                 "vinetas": vin_u or ["Los boletines de la biblioteca no dan espesor, contactos ni edad de estas unidades."]})
    pts = ev.puntos(_cod(c), p.get("material") or "arena_silicea")
    if pts:
        niv = {"alta": "apta", "media": "media", "baja": "baja", "no": "no apta"}
        secc.append({"titulo": "Canteras y lugares citados en la cuadrícula",
                     "tabla": {"cab": ["N.º", "Lugar", "Unidad", "Dato", "Fuente"], "anchos": [0.07, 0.29, 0.2, 0.26, 0.18],
                               "filas": [[str(q["n"]), q["nombre"][:38], (q.get("unidad") or "—")[:26],
                                          q["detalle"] if q["clase"] == "cantera" else f"{niv.get(q.get('nivel'), 'cantera/ocurrencia')}"
                                          + (f" · {q['detalle']}" if q.get("detalle") else ""), q["ref"]] for q in pts[:14]],
                               "nota": "Los números corresponden a la lámina «Lugares citados en los boletines». Lugares ubicados por "
                                       "su nombre (poblados del INEI, OpenStreetMap) o por coordenadas UTM escritas en el boletín."}})
        for q in pts:
            usados.add(q["ref"].split(",")[0].replace("Bol.", "").strip())
        mejores = [q for q in pts if q["clase"] == "lugar" and q.get("nivel") in ("alta", "media")][:2]
        if mejores:
            secc.append({"titulo": "Lo que dicen de esos lugares",
                         "vinetas": [f"{q['n']}. {q['nombre']}|: «{q['cita'][:300]}{'…' if len(q['cita']) > 300 else ''}» ({q['ref']})"
                                     for q in mejores]})
    else:
        secc.append({"titulo": "Canteras y lugares citados en la cuadrícula",
                     "parrafos": ["Ningún boletín de la biblioteca ubica una cantera o un lugar con roca silícea dentro de la cuadrícula."]})
    cols = ev.columnas(_cod(c), nombres, maximo=1)
    if cols:
        col = cols[0]
        usados.add(col["codigo"])
        secc.append({"titulo": "Columna estratigráfica (boletín)", "nueva_columna": True, "alto_img": 1180,
                     "imagenes": [{"archivo": str(ev.CARPETA_COLUMNAS / col["imagen"]),
                                   "pie": f"{col['titulo']} — Bol. {col['codigo']}, p. {col['pagina']}"
                                          + (f". Unidades de la cuadrícula en la figura: {', '.join(x.capitalize() for x in col['comunes'])}."
                                             if col["comunes"] else ". Columna general del área del boletín.")}]})
    import supermaduras as sm
    B = (sm.datos() or {}).get("boletines", {})
    bol = [k for k in sorted(usados) if k in B]
    if bol:
        secc.append({"titulo": "Boletines citados",
                     "vinetas": [f"Bol. {k}|: {B[k].get('autores', '')} ({B[k].get('anio') or 's. f.'}). {B[k].get('titulo', '')}." for k in bol]})
    return laminas.pagina_texto({**_base(p), "titulo": f"Estratigrafía y lugares citados en los boletines · {laminas.nombre_area(c)}",
                                 "fuente": "INGEMMET · boletines Serie A y Serie B (biblioteca: texto y OCR)", "secciones": secc})


# ------------------------------------------------------------------ FIGURAS Y TABLAS DE LOS DOCUMENTOS
_TIPO_FIG = {"foto": "Fotografía", "tabla": "Tabla", "figura": "Figura", "columna": "Columna", "grafico": "Gráfico", "mapa": "Mapa"}


def figuras(p: dict) -> bytes:
    """FIGURAS Y TABLAS de boletines, tesis y artículos de la biblioteca (24/12/2026, pedido del usuario: «guarda también
    imágenes y tablas que me puedan servir en el informe PDF»): hasta 4 (fotos de afloramientos y canteras, tablas de
    química, DRX o granulometría…) de la materia prima, ubicadas en la cuadrícula o cerca, o de una unidad de la
    cuadrícula en un estudio local. Cada una con su leyenda original, documento, año y página."""
    import evidencia_bib as ev
    c = p["celda"]
    nombres = [u.get("nombre", "") for u in (p.get("unidades") or [])] or list(ev.celda(_cod(c)).keys())
    figs = ev.figuras(_cod(c), p.get("material") or "arena_silicea", nombres, maximo=8)
    fotos = [f for f in figs if f["tipo"] != "tabla"][:2]
    tablas = [f for f in figs if f["tipo"] == "tabla"][:2]
    elegidas = fotos + tablas
    if len(elegidas) < 4:                                  # completa con lo que haya
        elegidas += [f for f in figs if f not in elegidas][: 4 - len(elegidas)]

    def pie(f):
        donde = ("en la cuadrícula" if f["nivel"] == 0 else f"a {f['km']} km" if f.get("km") else "")
        lug = f" · {f['lugar']} ({donde})" if f.get("lugar") else (f" · unidad {', '.join(x.capitalize() for x in f['comunes'])}"
                                                                    if f.get("comunes") else "")
        anio = f", {f['anio']}" if f.get("anio") else ""
        return f"{f['titulo'][:170]} — {f['codigo']}{anio}, p. {f['pagina']}{lug}{' · leído de imagen' if f.get('ocr') else ''}"
    secc = [{"titulo": "Qué se muestra",
             "parrafos": ["Figuras y tablas tomadas de los boletines, tesis y artículos de la biblioteca que tratan de la materia "
                          "prima y que se refieren a esta cuadrícula: por un lugar o coordenada dentro de ella o a menos de 12 km, "
                          "o por una unidad de la cuadrícula en un estudio local. Van con su leyenda original; si dos documentos "
                          "tratan el mismo lugar, va primero el más reciente."]}]
    if not elegidas:
        secc.append({"titulo": "Sin figuras", "parrafos": ["Ningún documento de la biblioteca trae una figura o tabla de esta materia "
                                                            "prima ubicada en la cuadrícula o cerca de ella."]})
    for i, f in enumerate(elegidas):
        secc.append({"titulo": f"{_TIPO_FIG.get(f['tipo'], 'Figura')} {i + 1}", "nueva_columna": i == 2 and len(elegidas) > 2,
                     "alto_img": 470, "imagenes": [{"archivo": str(ev.CARPETA_FIGURAS / f["imagen"]), "pie": pie(f)}]})
    return laminas.pagina_texto({**_base(p), "titulo": f"Figuras y tablas de los documentos · {laminas.nombre_area(c)}",
                                 "fuente": "Biblioteca: boletines de INGEMMET, tesis y artículos (texto y OCR)", "secciones": secc})


# ------------------------------------------------------------------ ANÁLISIS
def analisis(p: dict) -> bytes:
    import relieve
    c = p["celda"]
    zonas = p.get("zonas_s2") or []       # [{unidad, clase, ha, ndvi, bsi, ferr, arcilla}]
    im = p.get("imagen") or {}
    L = p.get("libres") or {}
    restr = p.get("restricciones") or []
    pl = p.get("prioridad") or {}
    ha_celda = max(float(p.get("ha_celda") or 1), 1)
    area_ = "concesión" if _es_conc(c) else "cuadrícula"
    secc = []
    # satélite
    secc.append({"titulo": "Imagen satelital",
                 "vinetas": [f"Toma Sentinel-2|: {im.get('fecha') or '—'} (hora de Perú), {_pct(im.get('nubes'))} % de nubes en la "
                             f"{area_} y {_pct(im.get('vegetacion'))} % de vegetación. Sentinel-2 ve el suelo en el "
                             f"{_num(float(p.get('pct_valida') or 0), 0)} % de la {area_}; el resto (vegetación densa, sombra, agua) no se evalúa.",
                             "Imagen geológica (SWIR 12-11-2)|: separa las rocas por su respuesta en el infrarrojo de onda corta; "
                             "las areniscas y cuarcitas claras se ven en tonos claros."]})
    con = [z for z in zonas if z.get("ndvi") is not None]
    if con:
        ab = [z for z in con if z.get("clase") in ("A", "B")] or con
        mas_desnuda = max(ab, key=lambda z: z["bsi"])
        mas_cubierta = max(ab, key=lambda z: z["ndvi"])
        mas_fe = max(ab, key=lambda z: z["ferr"])
        menos_fe = min(ab, key=lambda z: z["ferr"])
        vin = [f"NDVI y BSI|: entre las unidades de interés, {_corto(mas_desnuda['unidad'])} es la más desnuda (BSI {mas_desnuda['bsi']:.0f}) "
               f"y {_corto(mas_cubierta['unidad'])} la más cubierta por vegetación (NDVI {mas_cubierta['ndvi']:.0f})."]
        if mas_fe is not menos_fe:
            vin.append(f"Anomalías ferruginosas|: más altas en {_corto(mas_fe['unidad'])} ({mas_fe['ferr']:.0f}) y más bajas en "
                       f"{_corto(menos_fe['unidad'])} ({menos_fe['ferr']:.0f}).")
        arc = max(con, key=lambda z: z.get("arcilla") or 0)
        vin.append(f"Arcillas|: la unidad con más arcilla sobre el corte es {_corto(arc['unidad'])} ({arc.get('arcilla') or 0:.0f} % de lo visible).")
        secc.append({"titulo": f"Índices espectrales (relativos a la {area_}, 0–100)", "vinetas": vin,
                     "tabla": {"cab": ["Unidad", "Clase", "Área", "NDVI", "BSI", "Ferrug.", "Arcilla*"],
                               "anchos": [0.30, 0.09, 0.15, 0.11, 0.11, 0.12, 0.12],
                               "filas": [[_corto(z["unidad"]), z.get("clase", ""), f"{_num(z['ha'], 0)} ha", f"{z['ndvi']:.0f}",
                                          f"{z['bsi']:.0f}", f"{z['ferr']:.0f}", f"{z.get('arcilla') or 0:.0f} %"] for z in con[:10]],
                               "nota": f"NDVI, BSI y ferruginosa = posición media de la unidad en la {area_} (percentil 0–100). "
                                       "*Arcilla = % de lo visible sobre el corte."}})
    # condición legal
    vin = []
    if restr:
        tot = sum(r.get("pct", 0) for r in restr)
        lista = "; ".join(f"{r['nombre']}: {_minus(r.get('tipo') or 'área reservada')}, {_num(r['pct'])} %, "
                          f"{'no concesionable' if r.get('nivel') == 'prohibido' else 'restringido'}" for r in restr[:4])
        vin.append(f"Áreas protegidas|: {_num(tot)} % de la {area_}. {lista}.")
    else:
        vin.append(f"Áreas protegidas|: ninguna dentro de la {area_}.")
    if L:
        nco = int(L.get("n_concesiones") or 0)
        vin.append(f"Concesiones|: {nco} derecho{'s' if nco != 1 else ''} minero{'s' if nco != 1 else ''} "
                   f"cubre{'n' if nco != 1 else ''} el {_num(L.get('concesiones_pct') or 0)} % de la {area_}.")
        no_apto = sorted(L.get("no_apto") or [], key=lambda x: -x.get("ha", 0))
        na = "; ".join(f"{x['texto']} {_num(100 * x['ha'] / ha_celda)} %" for x in no_apto[:4])
        vin.append(f"Zonas libres|: {_num(L.get('util_pct') or L.get('libre_pct') or 0)} % libre y utilizable."
                   + (f" Libre pero no apto para cantera: {na}." if na else ""))
    secc.append({"titulo": "Condición legal y uso del suelo", "nueva_columna": True, "vinetas": vin})
    # geología y relieve
    ab_all = [z for z in zonas if z.get("clase") in ("A", "B")]
    vin = [f"Geología de interés|: {len(ab_all)} zona{'s' if len(ab_all) != 1 else ''} A/B ("
           + ", ".join(f"{_corto(z['unidad'])} {_num(z['ha'], 0)} ha" for z in sorted(ab_all, key=lambda z: -z["ha"])[:4])
           + "); la clase C es «verificar»." if ab_all else f"Geología de interés|: sin zonas A/B en la {area_}."]
    try:
        z, _ = relieve.dem(c["sur"], c["oeste"], c["norte"], c["este"])
        gy, gx = np.gradient(np.nan_to_num(z, nan=float(np.nanmin(z))), 30.0)
        pend = np.degrees(np.arctan(np.hypot(gx, gy)))
        vin.append(f"Topografía|: cotas de {_num(float(np.nanmin(z)), 0)} a {_num(float(np.nanmax(z)), 0)} m (desnivel "
                   f"{_num(float(np.nanmax(z) - np.nanmin(z)), 0)} m); pendiente media {np.nanmean(pend):.0f}° y el 10 % del terreno "
                   f"supera {np.nanpercentile(pend, 90):.0f}°.")
    except Exception:  # noqa: BLE001
        pass
    if p.get("ruta_km"):
        vin.append(f"Acceso|: {_num(p['ruta_km'], 0)} km por carretera desde la planta "
                   f"({_num(p.get('ruta_pista') or 0, 0)} km asfaltados, {_num(p.get('ruta_trocha') or 0, 0)} km de trocha).")
        if p.get("ruta_camion"):
            vin.append(f"Camión|: {p['ruta_camion']}")
        if p.get("ruta_inicio"):
            vin.append(f"Punto de inicio (planta)|: {p['ruta_inicio']}")
        if p.get("ruta_destino"):
            vin.append(f"Punto de destino|: {p['ruta_destino']}")
    for pt in (p.get("petitorios") or [])[:4]:
        nc = len(pt.get("cuadriculas") or [])
        vin.append(f"{'Mi petitorio' if pt.get('propio') else 'Petitorio propuesto P' + str(pt.get('n', ''))}|: {nc} cuadrícula{'s' if nc != 1 else ''} de 100 ha ({_num(nc * 100, 0)} ha, "
                   f"UTM WGS84 zona {pt.get('zona', '')} S) con {_num(float(pt.get('libre') or 0) + float(pt.get('libreR') or 0), 0)} ha "
                   f"de la base elegida libres y {_num(pt.get('conc') or 0, 0)} ha sobre concesiones (INGEMMET solo otorga lo libre).")
    secc.append({"titulo": "Geología y relieve", "vinetas": vin})
    # COSTO PUESTO EN PLANTA (27/12/2026, definición del usuario): en SOLES con los montos que él ingresa en la app (costos.ts):
    # pago por tonelada + flete por tonelada + pago por km de transporte (+ acopio) con los km de la ruta del informe
    co = p.get("costo") or {}
    if co.get("partidas"):
        par_c = [f"Estimación por tonelada puesta en la planta desde {co.get('destino') or 'el punto de la ruta'} "
                 f"({_num(co.get('km_total') or 0, 1)} km por carretera): {_soles(co.get('total'))} por tonelada."]
        if co.get("total_cantidad") is not None and co.get("toneladas"):
            par_c.append(f"Total aproximado para {_num(co['toneladas'], 0)} t: {_soles(co['total_cantidad'])}.")
        par_c.append("Montos ingresados por el usuario: " + "; ".join(co.get("parametros") or []) + ".")
        filas = [[x.get("concepto", ""), x.get("detalle", ""), _soles(x.get("soles_t"), sin_prefijo=True)] for x in co["partidas"]]
        filas.append(["Total por tonelada", "", _soles(co.get("total"), sin_prefijo=True)])
        if co.get("total_cantidad") is not None and co.get("toneladas"):
            filas.append([f"Total para {_num(co['toneladas'], 0)} t", "", _soles(co["total_cantidad"], sin_prefijo=True)])
        secc.append({"titulo": "Costo puesto en planta", "parrafos": par_c,
                     "tabla": {"cab": ["Concepto", "Cálculo", "Soles (S/)"], "anchos": [0.30, 0.50, 0.20], "filas": filas,
                               "nota": "Km = ruta por carretera de la planta al punto (pista, trocha y tramo sin vía). "
                                       "Montos del usuario; la cifra es aproximada."}})
    # síntesis
    par = []
    if pl:
        par.append(f"La Prioridad libre (zonas A/B que cumplen a la vez NDVI bajo, anomalía ferruginosa baja y arcilla baja, menos áreas protegidas) suma "
                   f"{_num(pl.get('libre') or 0, 0)} ha libres y {_num(pl.get('negociable') or 0, 0)} ha en concesiones tituladas o en trámite.")
        mejor = pl.get("mejor")
        if mejor:
            par.append(f"La unidad con más superficie libre y limpia es {_corto(mejor['unidad'])} ({_num(mejor['ha'], 0)} ha libres).")
    pn = p.get("prioridad_ndvi") or {}
    if pn:
        par.append(f"Con solo la geología elegida y el NDVI (roca que aflora, NDVI < {pn.get('corte', '—')} dentro de cada unidad, sin "
                   f"descontar hierro ni arcilla), la Prioridad geología + NDVI suma {_num(pn.get('libre') or 0, 0)} ha libres y "
                   f"{_num(pn.get('negociable') or 0, 0)} ha en concesiones tituladas o en trámite"
                   + (f". La diferencia frente a la Prioridad libre, {_num(max(0, (pn.get('libre') or 0) - (pl.get('libre') or 0)), 0)} ha "
                      "libres, corresponde a lo que descartan el hierro y la arcilla." if pl else "."))
    if not par:
        par.append("Sin Prioridad libre calculada: la evaluación se apoya en la geología, la condición legal y el relieve.")
    secc.append({"titulo": "Conclusiones", "recuadro": True, "parrafos": par})
    quim = QUIMICA.get(p.get("material") or "arena_silicea", QUIMICA["arena_silicea"])
    rec = [f"Muestreo|: de canal en las zonas libres de las unidades elegidas, con análisis químico ({quim}) y granulometría, "
           "antes de cualquier petitorio.",
           "Catastro|: verificar en GEOCATMIN el mismo día de presentar el petitorio; INGEMMET solo otorga la parte libre.",
           "Campo|: recorrer el acceso indicado en la lámina de ruta y confirmar los contactos geológicos y el espesor útil.",
           "Laboratorio|: los índices satelitales son relativos y no reemplazan el análisis químico ni mineralógico."]
    if any(r.get("nivel") != "prohibido" for r in restr):
        rec.append("Permisos|: en las áreas restringidas, consultar a la autoridad competente (SERNANP, ANA, SERFOR…) antes de operar.")
    secc.append({"titulo": "Recomendaciones", "vinetas": rec})
    return laminas.pagina_texto({**_base(p), "titulo": "Síntesis, conclusiones y recomendaciones",
                                 "fuente": "Sentinel-2 · INGEMMET · Copernicus DEM", "secciones": secc})


# ---------------------------------------------------------------- CONDICIÓN SOCIAL (26/12/2026, pedido del usuario)
COLOR_SOCIAL = {"campesina": (190, 75, 60), "nativa": (217, 119, 6), "pueblo": (147, 51, 234), "piaci": (190, 24, 93)}


def _fecha_peru(iso: str) -> str:
    """dd/mm/aaaa en hora de Perú (UTC−5) de una fecha ISO en UTC."""
    from datetime import datetime, timedelta
    try:
        return (datetime.fromisoformat(str(iso)) - timedelta(hours=5)).strftime("%d/%m/%Y")
    except ValueError:
        return _fecha_txt(str(iso)[:10])


def _poligono_area(c: dict):
    from shapely.geometry import Polygon, box
    if c.get("poligono") and len(c["poligono"]) >= 3:
        return Polygon(c["poligono"])
    return box(c["oeste"], c["sur"], c["este"], c["norte"])


def _plano_social(pol, geoms: list, conflictos: list[dict], ancho: int, alto: int):
    """Satélite del área con las comunidades (relleno por tipo y número), el ámbito de pueblos indígenas (solo borde),
    el borde del área y los conflictos registrados (triángulos numerados)."""
    from PIL import ImageDraw
    L = laminas
    o, s, e, n = pol.bounds
    img, mr = L.satelite(o, s, e, n, ancho, alto, margen=0.18)
    dm = ImageDraw.Draw(img, "RGBA")
    f_n = L._fuente(15, True)
    numero = 0
    for nombre, clave, g_ in geoms:
        col = COLOR_SOCIAL.get(clave, (120, 120, 120))
        partes = getattr(g_, "geoms", [g_])
        for pol_ in partes:
            if pol_.geom_type != "Polygon":
                continue
            pts = [mr.geo_px(x, y) for x, y in pol_.exterior.coords]
            if clave == "pueblo":
                dm.line(pts, fill=col + (230,), width=3)
            else:
                dm.polygon(pts, fill=col + (95,), outline=col + (255,))
                dm.line(pts, fill=col + (255,), width=3)
        if clave != "pueblo":
            numero += 1
            x, y = mr.geo_px(g_.representative_point().x, g_.representative_point().y)
            dm.ellipse([x - 15, y - 15, x + 15, y + 15], fill=(255, 255, 255, 240), outline=col + (255,), width=3)
            dm.text((x, y), str(numero), font=f_n, fill=(20, 24, 31, 255), anchor="mm")
    pts = [mr.geo_px(x, y) for x, y in pol.exterior.coords]
    dm.line(pts, fill=(0, 0, 0, 255), width=7)
    dm.line(pts, fill=(34, 211, 238, 255), width=3)
    for i, cf in enumerate(conflictos[:9], 1):
        x, y = mr.geo_px(cf["lon"], cf["lat"])
        if 0 <= x <= ancho and 0 <= y <= alto:
            dm.polygon([(x, y - 17), (x - 15, y + 11), (x + 15, y + 11)], fill=(250, 204, 21, 245), outline=(0, 0, 0, 255))
            dm.text((x, y + 2), str(i), font=L._fuente(13, True), fill=(20, 24, 31, 255), anchor="mm")
    nx, ny = ancho - 40, 30
    dm.polygon([(nx, ny), (nx - 13, ny + 34), (nx, ny + 26), (nx + 13, ny + 34)], fill=(255, 255, 255, 235), outline=(0, 0, 0, 255))
    dm.text((nx, ny + 50), "N", font=L._fuente(19, True), fill=(255, 255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0, 255))
    return img.convert("RGB")


def social(p: dict) -> bytes:
    """Condición social del área: comunidades campesinas y nativas, ámbito de pueblos indígenas, reservas PIACI y
    conflictos registrados por la Defensoría, con plano, notas de límites de la información y qué verificar."""
    import social as soc
    b = _base(p)
    c = p["celda"]
    pol = _poligono_area(c)
    zonas = [{"id": i, "unidad": z.get("unidad"), "clase": z.get("clase"), "geometria": z.get("geometria")}
             for i, z in enumerate(p.get("zonas") or []) if z.get("geometria")]
    r = soc.consultar(pol, zonas)
    com, pue, pia, conf = r["comunidades"], r["pueblos"], r["piaci"], r["conflictos"]
    area = laminas.nombre_area(c)
    # resumen
    if com:
        ha = sum(x["ha"] for x in com)
        pct = sum(x["pct"] for x in com)
        res = (f"El área ({area}) se superpone con {len(com)} comunidad{'es' if len(com) != 1 else ''} "
               f"({'campesinas' if all(x['clave'] == 'campesina' for x in com) else 'campesinas o nativas'}) registrada"
               f"{'s' if len(com) != 1 else ''} en la capa oficial: {_num(ha, 0)} ha, {_num(min(pct, 100), 1)} % del área. "
               "En esos sectores el terreno superficial es de la comunidad: cualquier exploración o explotación requiere "
               "su acuerdo, aprobado por la asamblea.")
    else:
        res = (f"La capa oficial no registra comunidades campesinas ni nativas dentro del área ({area}). "
               + ("En este departamento la capa está muy incompleta, así que esto NO prueba que no haya comunidad: "
                  "debe verificarse." if (r.get("campesinas_en_departamento") or 0) < 100 else
                  "Aun así debe verificarse en campo y en los registros públicos."))
    if pue:
        res += (f" El área está en el ámbito referencial del pueblo indígena {', '.join(sorted({x['nombre'] for x in pue}))} "
                "(Ministerio de Cultura): si se confirma una comunidad de ese pueblo, corresponde consulta previa.")
    if pia:
        res += " ATENCIÓN: se superpone con una reserva o solicitud para pueblos en aislamiento (PIACI): no es viable."
    if conf:
        res += (f" La Defensoría del Pueblo registró {len(conf)} conflicto{'s' if len(conf) != 1 else ''} social"
                f"{'es' if len(conf) != 1 else ''} a menos de {r['km_conflictos']} km (datos hasta 2016–2017).")
    secc: list[dict] = [{"titulo": "Resumen", "parrafos": [res], "recuadro": True}]
    # plano
    try:
        plano = _plano_social(pol, r.get("_geoms") or [], conf, laminas.TEXTO_W, 700)
        pie = ("Plano: comunidades campesinas (rojo), nativas (ámbar) y reservas PIACI (magenta) numeradas como en la "
               "tabla; ámbito de pueblo indígena (borde violeta); conflictos registrados (triángulos amarillos); "
               "borde del área (celeste). Fondo: Esri World Imagery.")
        secc.append({"titulo": "Plano", "imagenes": [{"img": plano, "pie": pie}], "alto_img": 700})
    except Exception:  # noqa: BLE001
        pass
    if com or pia:
        filas = [[str(i), x["nombre"], x["tipo"].replace("Comunidad ", "C. "), x["lugar"] or "—",
                  _num(x["ha"], 0), _num(x["pct"], 1), x["pueblo"] or "—"] for i, x in enumerate(com + pia, 1)]
        secc.append({"titulo": "Comunidades y reservas en el área", "tabla": {
            "cab": ["N.º", "Nombre", "Tipo", "Distrito, provincia, departamento", "ha", "% área", "Pueblo"],
            "anchos": [0.05, 0.22, 0.14, 0.27, 0.09, 0.09, 0.14], "filas": filas, "compacta": True,
            "nota": "ha y % = superficie de cada comunidad DENTRO del área analizada. Fuente: COFOPRI-MIDAGRI y "
                    "Ministerio de Cultura (GEOCATMIN, SERV_OTRAS_FUENTES)."}})
    filas_z = []
    for z in r.get("zonas") or []:
        for cm in z["comunidades"]:
            filas_z.append([_corto(z.get("unidad") or "—"), z.get("clase") or "—", cm["nombre"], cm["tipo"].replace("Comunidad ", "C. "),
                            _num(cm["pct"], 1)])
    if filas_z:
        secc.append({"titulo": "Zonas de interés dentro de comunidades", "tabla": {
            "cab": ["Unidad", "Clase", "Comunidad o ámbito", "Tipo", "% de la zona"],
            "anchos": [0.28, 0.08, 0.30, 0.20, 0.14], "filas": filas_z[:40], "compacta": True}})
    if conf:
        filas_c = [[str(i), _num(x["km"], 1) if x["km"] else "dentro", x["tipo"] or "—", x["fecha"] or "—",
                    (x["caso"] or "—")[:220]] for i, x in enumerate(conf[:12], 1)]
        secc.append({"titulo": "Conflictos sociales registrados (antecedente)", "tabla": {
            "cab": ["N.º", "km", "Tipo", "Último dato", "Caso"], "anchos": [0.05, 0.08, 0.15, 0.13, 0.59],
            "filas": filas_c, "compacta": True, "nota": r["nota_conflictos"]}})
    else:
        secc.append({"titulo": "Conflictos sociales registrados", "parrafos": [
            f"La capa de la Defensoría del Pueblo en GEOCATMIN no registra conflictos a menos de {r['km_conflictos']} km. "
            + r["nota_conflictos"]]})
    vin = [f"Qué significa «libre»|: {r['nota_legal']}",
           f"Límite de la información|: {r['nota_campesinas']}",
           "Qué verificar antes de invertir|: registro de comunidades de la Dirección Regional Agraria y partida registral "
           "en SUNARP; Base de Datos de Pueblos Indígenas del Ministerio de Cultura; municipalidad distrital; reporte "
           "mensual de conflictos de la Defensoría; visita de campo y conversación con las autoridades locales.",
           "Fuente|: " + r["fuente"] + f", consulta del {_fecha_peru(r['consultado'])}."]
    secc.append({"titulo": "Cómo leer esta página", "vinetas": vin})
    if r.get("avisos"):
        secc.append({"titulo": "Avisos", "vinetas": [f"No disponible|: {a}" for a in r["avisos"]]})
    return laminas.pagina_texto({**b, "titulo": f"Condición social · {area}",
                                 "fuente": "INGEMMET (COFOPRI-MIDAGRI · Cultura · Defensoría)", "secciones": secc})
