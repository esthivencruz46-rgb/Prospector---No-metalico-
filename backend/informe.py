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


# ------------------------------------------------------------------ PORTADA
def portada(p: dict) -> bytes:
    c = p["celda"]
    gms = laminas.gms
    # análisis por concesión (19/12/2026): el objeto es la concesión, no la cuadrícula
    inicio = (f"Evaluar SOLO la concesión {c['nombre']} ({c['codigo'].removeprefix('C-')}; el análisis se recorta a su polígono; "
              f"cuadrícula 1:25 000 {c.get('base') or '—'}, hoja 1:100 000 " if c.get("poligono") and c.get("nombre")
              else f"Evaluar la cuadrícula 1:25 000 {c['codigo']} (hoja 1:50 000 {c['codigo'].split('-')[0]}, hoja 1:100 000 ")
    secc = [
        {"titulo": "Objeto",
         "parrafos": [inicio +
                      f"{p.get('hoja100') or '—'}; {gms(c['norte'], True)} – {gms(c['sur'], True)}, {gms(c['oeste'], False)} – "
                      f"{gms(c['este'], False)}) como fuente de {p.get('materia') or 'arena silícea'}"
                      f"{' para ' + p['empresa'] if p.get('empresa') else ''}: geología de interés, limpieza superficial vista por "
                      "satélite, condición legal (áreas protegidas, concesiones, terreno libre), relieve y acceso."]},
        *([{"titulo": "Concesiones analizadas",
             "parrafos": ["Derechos mineros elegidos (catastro de INGEMMET, consultado en vivo); su borde va en cian en todas las láminas."],
             "vinetas": [f"{x.get('nombre') or '—'}|: código {x.get('codigo') or '—'} · {x.get('estado') or '—'}"
                         for x in (p.get("concesiones") or [])[:10]]}] if p.get("concesiones") else []),
        {"titulo": "Fuentes",
         "vinetas": ["Geología|: INGEMMET, geología integrada (GEOCATMIN) y boletines de las Series A y B.",
                     f"Satélite|: Sentinel-2 L2A (ESA Copernicus), toma {p.get('toma') or '—'}.",
                     "Condición legal|: catastro minero y áreas reservadas de INGEMMET; catastro forestal de SERFOR, consultados en vivo.",
                     "Uso del suelo|: cobertura Sentinel-2 10 m y cartografía base de INGEMMET.",
                     "Relieve|: Copernicus DEM GLO-30. Ruta: OpenStreetMap (Valhalla)."]},
        {"titulo": "Contenido", "nueva_columna": True,
         "tabla": {"cab": ["N.º", "Lámina"], "anchos": [0.12, 0.88],
                   "filas": [[f"{i:02d}", t] for i, t in enumerate(p.get("contenido") or [], 1)],
                   "nota": "Información referencial elaborada con datos públicos. Los índices satelitales son relativos a la "
                           "cuadrícula y no reemplazan el muestreo ni el análisis de laboratorio. Verificar en campo y en INGEMMET "
                           f"antes de cualquier petitorio. Fecha de elaboración: {date.today():%d/%m/%Y}."}},
    ]
    return laminas.pagina_texto({**_base(p), "titulo": f"Informe de prospección · {laminas.nombre_area(c)}",
                                 "fuente": "INGEMMET · ESA Copernicus · SERFOR", "lamina": "—", "secciones": secc})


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
    secc = []
    # satélite
    secc.append({"titulo": "Imagen satelital",
                 "vinetas": [f"Toma Sentinel-2|: {im.get('fecha') or '—'} (hora de Perú), {im.get('nubes', '—')} % de nubes en la "
                             f"cuadrícula y {im.get('vegetacion', '—')} % de vegetación. Sentinel-2 ve el suelo en el "
                             f"{_num(float(p.get('pct_valida') or 0), 0)} % de la cuadrícula; el resto (vegetación densa, sombra, agua) no se evalúa.",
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
        secc.append({"titulo": "Índices espectrales (relativos a la cuadrícula, 0–100)", "vinetas": vin,
                     "tabla": {"cab": ["Unidad", "Clase", "Área", "NDVI", "BSI", "Ferrug.", "Arcilla*"],
                               "anchos": [0.30, 0.09, 0.15, 0.11, 0.11, 0.12, 0.12],
                               "filas": [[_corto(z["unidad"]), z.get("clase", ""), f"{_num(z['ha'], 0)} ha", f"{z['ndvi']:.0f}",
                                          f"{z['bsi']:.0f}", f"{z['ferr']:.0f}", f"{z.get('arcilla') or 0:.0f} %"] for z in con[:10]],
                               "nota": "NDVI, BSI y ferruginosa = posición media de la unidad en la cuadrícula. *Arcilla = % de lo visible sobre el corte."}})
    # condición legal
    vin = []
    if restr:
        tot = sum(r.get("pct", 0) for r in restr)
        lista = ", ".join(f"{r['nombre']} ({r['tipo'].lower()}, {_num(r['pct'])} %, "
                          f"{'no concesionable' if r.get('nivel') == 'prohibido' else 'restringido'})" for r in restr[:4])
        vin.append(f"Áreas protegidas|: {_num(tot)} % de la cuadrícula — {lista}.")
    else:
        vin.append("Áreas protegidas|: ninguna dentro de la cuadrícula.")
    if L:
        vin.append(f"Concesiones|: {L.get('n_concesiones', 0)} derechos mineros cubren el {_num(L.get('concesiones_pct') or 0)} % de la cuadrícula.")
        no_apto = sorted(L.get("no_apto") or [], key=lambda x: -x.get("ha", 0))
        na = "; ".join(f"{x['texto']} {_num(100 * x['ha'] / ha_celda)} %" for x in no_apto[:4])
        vin.append(f"Zonas libres|: {_num(L.get('util_pct') or L.get('libre_pct') or 0)} % libre y utilizable."
                   + (f" Libre pero no apto para cantera: {na}." if na else ""))
    secc.append({"titulo": "Condición legal y uso del suelo", "nueva_columna": True, "vinetas": vin})
    # geología y relieve
    ab_all = [z for z in zonas if z.get("clase") in ("A", "B")]
    vin = [f"Geología de interés|: {len(ab_all)} zona(s) A/B ("
           + ", ".join(f"{_corto(z['unidad'])} {_num(z['ha'], 0)} ha" for z in sorted(ab_all, key=lambda z: -z["ha"])[:4])
           + "); la clase C es «verificar»." if ab_all else "Geología de interés|: sin zonas A/B en la cuadrícula."]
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
                   + (f"; la diferencia con la Prioridad libre ({_num(max(0, (pn.get('libre') or 0) - (pl.get('libre') or 0)), 0)} ha libres) "
                      "es lo que descartan el hierro y la arcilla." if pl else "."))
    par.append("Recomendación: muestreo de canal en las zonas libres de las unidades A/B, con análisis químico (SiO₂, Fe₂O₃, Al₂O₃, "
               "TiO₂) y granulometría, antes de cualquier petitorio. Los índices satelitales son relativos y no reemplazan el "
               "análisis de laboratorio.")
    secc.append({"titulo": "Síntesis", "parrafos": par})
    return laminas.pagina_texto({**_base(p), "titulo": f"Análisis de las capas · {laminas.nombre_area(c)}",
                                 "fuente": "Sentinel-2 · INGEMMET · Copernicus DEM", "secciones": secc})
