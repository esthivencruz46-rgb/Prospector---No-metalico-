"""EVIDENCIA DE LOS BOLETINES de la biblioteca (29/11/2026): qué dicen los boletines de INGEMMET leídos por la
biblioteca (texto + OCR) sobre una unidad geológica, SOLO en los boletines cuyo polígono (SERV_BOLETINES) cubre la
cuadrícula (los regionales, solo si la mención nombra una localidad de la cuadrícula: localidad.py): páginas que la nombran, mejor cita para vidrio (vidrio_desc.aptitud) y química citada cerca de la mención.

  · scripts/evidencia_biblioteca.py la precalcula para todo el ranking → datos/evidencia_biblioteca.json (va a Render);
  · para_unidad() la entrega al informe PDF y al ranking: primero el JSON y, si no está y la biblioteca existe en este
    equipo (laptop), la calcula en vivo para esa cuadrícula.
Es lectura automática: la cita puede hablar de una unidad vecina; verificar en el PDF."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import unicodedata
from pathlib import Path

import biblioteca as b
import vidrio_desc
from shapely.geometry import Point, box, shape

AQUI = Path(__file__).resolve().parent
SALIDA = AQUI / "datos" / "evidencia_biblioteca.json"
GEOM = AQUI / "scripts" / "supermaduras" / "boletines_geom.json"
PREFIJO = r"(?:formaci[oó]n(?:es)?|fms?\.|grupo|gpo\.|miembro|mbro\.|complejo|serie|unidad)"
GENERICOS = {"sedimentario", "volcanico", "inferior", "superior", "medio", "basal", "eolico", "eolicos", "aluvial",
             "aluviales", "fluvial", "coluvial", "marino", "lacustre", "glaciar", "fluvioglaciar", "indiviso"}
VENTANA = 700


def plano(s: str) -> str:
    return b.sin_tildes(s).lower()


def nombre_clave(unidad: str) -> str | None:
    """«Grupo Goyllarisquizga - Formación Chimú» → «chimu»; «Grupo Mitu - Miembro Sedimentario» → «mitu»;
    «Depósito eólico» → None (no es un nombre propio)."""
    partes = [p.strip() for p in unidad.split(" - ")]
    for p in reversed(partes):
        q = re.sub(r"^(formaci[oó]n|grupo|miembro|complejo|serie|fm\.?|gpo\.?)\s+(de\s+(la\s+|los\s+)?)?", "", p, flags=re.I).strip()
        if re.match(r"^dep[oó]sitos?\b", q, flags=re.I) or not q:
            continue
        q = re.sub(r"\s+(inferior|superior|medio)$", "", q, flags=re.I)
        if plano(q) in GENERICOS:
            continue
        return plano(q)
    return None


def coberturas() -> dict[str, list]:
    """código de boletín → polígonos que cubre (capas 1, 2 y 4 de SERV_BOLETINES)."""
    capas = json.loads(GEOM.read_text(encoding="utf-8"))
    out: dict[str, list] = {}
    for lid, feats in capas.items():
        tipo = b._CAPAS_CAT.get(int(lid))
        if not tipo:
            continue
        for f in feats:
            cod = b._codigo_cat(f.get("attributes") or {}, tipo[1], tipo[2], tipo[3])
            g = f.get("geometry") or {}
            if cod and g.get("rings"):
                try:
                    out.setdefault(cod, []).append(shape({"type": "Polygon", "coordinates": g["rings"]}).buffer(0))
                except Exception:  # noqa: BLE001
                    pass
    # 28/12/2026: el ÍNDICE COMPLETO de SERV_BOLETINES (fuentes.py → datos/fuentes_catalogo.json) agrega la Serie C
    # (peligros geológicos), la D, la L 1:50 000 de INGEMMET, H, I, N, E, geoquímica… y los INFORMES TÉCNICOS de peligros,
    # que son puntos: se toma un círculo de RADIO_INFORME alrededor (estudian un sector: un pueblo, una ladera)
    del_indice: set[str] = set()
    try:
        import fuentes
        for d in fuentes.catalogo().get("documentos") or []:
            cod = d.get("codigo")
            if not cod or cod in out:
                continue
            if d.get("geom"):
                out[cod] = [shape(d["geom"]).buffer(0)]
            elif d.get("punto"):
                out[cod] = [Point(d["punto"][1], d["punto"][0]).buffer(RADIO_INFORME)]
            else:
                continue
            del_indice.add(cod)
    except Exception:  # noqa: BLE001
        pass
    # boletines regionales de rocas industriales que SERV_BOLETINES no trae: su departamento; el compendio, todo el Perú.
    # Si el índice ya trae su polígono oficial (31-D, 35-D, 38-D…) se UNEN los dos: el documento también describe sitios
    # en el borde de su área (38-D: Crucero, a 1,4 km) y la cita de un regional igual exige una localidad a ≤ 15 km
    try:
        deps = json.loads((AQUI / "datos" / "limites" / "PER_ADM1.geojson").read_text(encoding="utf-8"))["features"]
        for cod, nombres in COBERTURA_DEPARTAMENTO.items():
            if cod in out and cod not in del_indice:
                continue
            polys = [shape(f["geometry"]).buffer(0) for f in deps
                     if nombres == "*" or plano(f["properties"].get("shapeName", "")) in nombres]
            if polys:
                out[cod] = out.get(cod, []) + polys
    except (OSError, ValueError, KeyError):
        pass
    for cod, bb in COBERTURA_LOCAL.items():
        out.setdefault(cod, [box(*bb)])
    # documentos de la biblioteca sin área todavía (p. ej. un boletín de peligros de una región que el índice no trae):
    # el departamento que nombra su título («Peligros geológicos en la región Junín» → Junín)
    try:
        import fuentes
        for d in fuentes.biblioteca()[0]:
            cod = d.get("codigo")
            if cod and cod not in out:
                deps = fuentes.departamentos_en(d.get("titulo") or d.get("archivo") or "")
                polys = fuentes._polis_dep(set(deps)) if deps else []
                if polys:
                    out[cod] = polys
    except Exception:  # noqa: BLE001
        pass
    return out


RADIO_INFORME = 0.045      # grados (~5 km): área de un informe técnico de peligros alrededor de su punto


COBERTURA_DEPARTAMENTO = {"37-B": {"la libertad"}, "38-B": {"huanuco"}, "50-B": {"junin"}, "52-B": {"pasco"},
                          "65-B": {"junin"}, "19-B": "*",
                          # documentos descargados por el usuario el 24/12/2026 (rocas industriales y estudios locales).
                          # Todos pasan de ~13 000 km²: sus citas exigen una localidad de la cuadrícula (localidad.py)
                          "39-B": {"san martin"}, "40-B": {"ayacucho"}, "61-B": {"apurimac"}, "68-B": {"cajamarca"},
                          "84-B": "*", "31-D": {"huancavelica"}, "35-D": {"lima", "municipalidad metropolitana de lima", "ica",
                                                                           "arequipa", "ancash"},
                          "38-D": {"puno"}, "136-A": "*", "3-L": "*", "7-L": "*", "29-L": "*",
                          "4-L": {"ica"}, "5-L": {"arequipa"}, "6-L": {"ancash"}, "33-L": {"huancavelica"},
                          "8-L": {"amazonas"}, "13-L": {"la libertad"},
                          "14-L": {"junin"},   # tesis de la cantera de arena silícea Santa Rosa 94-I (Llocllapampa, Jauja)
                          "9-L": {"cajamarca"}, "10-L": {"cajamarca"}, "11-L": {"cajamarca"}, "12-L": {"cajamarca"},
                          "18-L": {"cajamarca"}, "19-L": {"cajamarca"}, "20-L": {"cajamarca"}, "21-L": {"cajamarca"},
                          "22-L": {"cajamarca"}, "24-L": {"cajamarca"}, "23-L": {"junin"},
                          "25-L": {"lima", "municipalidad metropolitana de lima"}, "17-L": {"lima", "pasco"},
                          "15-L": {"junin", "pasco", "huanuco", "san martin", "amazonas", "cajamarca"},
                          "16-L": {"junin", "pasco", "huanuco", "san martin", "amazonas", "cajamarca"},
                          "26-L": {"arequipa"}, "27-L": {"lima", "municipalidad metropolitana de lima"}, "28-L": {"arequipa"},
                          "30-L": {"ancash"}, "31-L": {"arequipa"}, "32-L": {"ica", "arequipa"}}
# ESTUDIOS LOCALES (serie «L» de la biblioteca: tesis, artículos, informes que no son boletines; 10/12/2026):
# recuadro (oeste, sur, este, norte) del área que estudian. Si el recuadro pasa de ~13 000 km², sus citas exigen una
# localidad de la cuadrícula como las de los boletines regionales (localidad.es_amplio).
COBERTURA_LOCAL = {
    "1-L": (-76.25, -9.95, -75.85, -9.55),     # Reyes et al.: columna del Grupo Pucará, sección Chinchao (Huánuco)
    "2-L": (-76.45, -11.25, -75.90, -10.60),   # tesis UNSAAC: estratigrafía de la meseta de Bombón (Pasco–Junín)
}


_RE_SIO2 = re.compile(r"sio2\s*[:=(%)]*\s*(\d{2}[.,]\d{1,3})")
_RE_FE = re.compile(r"fe2o3\s*[:=(%)]*\s*(\d{1,2}[.,]\d{1,3})")


def quimica(texto_plano: str) -> list[dict]:
    out = []
    for m in _RE_SIO2.finditer(texto_plano):
        v = float(m.group(1).replace(",", "."))
        if 50 <= v <= 100:
            fe = _RE_FE.search(texto_plano, m.end(), m.end() + 160)
            fv = float(fe.group(1).replace(",", ".")) if fe else None
            out.append({"SiO2": v, "Fe2O3": fv if fv is not None and fv < 20 else None})
    return out


_RE_RELACION = re.compile(r"(se\s+correla|correla-?\s*ciona|correlacion|infrayace|sobreyace|yace\s+(?:en|con|sobre)|subyace|suprayace|"
                          r"en\s+contacto\s+con|equivalentes?\s+a)")
_RE_OTRA = re.compile(PREFIJO + r"\s+(?:de\s+)?([a-z][a-z]+)")


def _ventana(tp: str, m: re.Match, clave: str) -> tuple[int, int]:
    """Párrafo de la unidad: desde el inicio de la oración de la mención hasta donde se nombra OTRA unidad
    (así la descripción de la Fm. Carhuaz no se le asigna a la Fm. Santa que se nombra al lado)."""
    antes = tp.rfind(". ", max(0, m.start() - 250), m.start())
    ini = antes + 2 if antes >= 0 else max(0, m.start() - 250)
    primera = clave.split()[0]
    if any(o.group(1) != primera for o in _RE_OTRA.finditer(tp, ini, m.start())):
        ini = m.start()          # la oración empieza hablando de otra unidad: se cita desde la mención
    fin = min(len(tp), m.start() + VENTANA)
    for o in _RE_OTRA.finditer(tp, m.end(), fin):
        if o.group(1) != primera and o.start() - m.end() > 30:
            fin = o.start()
            break
    # frases de relación estratigráfica hablan de OTRA unidad («se correlaciona con las cuarcitas de…»)
    r = _RE_RELACION.search(tp, m.end() + 5, fin)
    if r:
        fin = r.start()
    return ini, fin

# ESTRATIGRAFÍA según los boletines (29/11/2026): oraciones que dan el espesor, las relaciones de contacto y la edad
_RE_ESPESOR = re.compile(r"(espesor|grosor|potencia)\w*[^.]{0,120}?\d[\d.,]*\s*(?:a\s*\d[\d.,]*\s*)?(?:m\b|metros|km)")
_RE_CONTACTO = re.compile(r"(infrayace|sobreyace|suprayace|subyace|yace\s+(?:en\s+)?(?:concordan|discordan|sobre)|"
                          r"(?:en\s+)?(?:contacto|relacion)\s+(?:concordante|discordante|transicional|gradacional)|"
                          r"(?:concordante|discordante)(?:mente)?\s+(?:sobre|con|a|bajo))")
_RE_EDAD = re.compile(r"(se\s+le\s+asigna|se\s+(?:la|le)s?\s+(?:considera|atribuye|ubica)|edad|correspond\w*\s+al?\s+\w+)")
_FIN = re.compile(r"[.;]\s+(?=[A-ZÁÉÍÓÚÑ¿«(])|\n\s*\n")


def _oracion(texto: str, pos: int) -> tuple[int, int]:
    """Oración que contiene «pos» (los saltos de línea no cortan; un punto seguido de mayúscula sí)."""
    a = max(0, pos - 320)
    for m in _FIN.finditer(texto, a, pos):
        a = m.end()
    m = _FIN.search(texto, pos, pos + 380)
    return a, (m.start() + 1 if m else min(len(texto), pos + 260))


def _limpia(t: str) -> str:
    t = re.sub(r"\s+", " ", t).strip().lstrip(".,;: ")
    if t[:1].islower() and " " in t:
        t = "… " + t.split(" ", 1)[1].lstrip(".,;: ")
    return t[:420]


# ESTRATIGRAFÍA: el dato a la vista y de la unidad analizada (27/12/2026; lo usan el informe y /biblioteca/celda).
# Antes se cortaba la oración a 240 caracteres desde su inicio y el espesor quedaba fuera («…en estratos…»), y
# pasaban oraciones donde la unidad analizada es solo el término de comparación o de contacto de OTRA («similares a
# los de la formación Huaylas», «cuando yace directamente sobre la formación Huaylas»), fichas de fósiles y textos
# que siguen con la sección de otra unidad («… al Sinemuriano. 4.8.3 FORMACIÓN CONDORSINGA Presenta…»).
RE_OBJETO = re.compile(r"(?:\bsobre|\bbajo|\bdebajo\s+de|\bencima\s+de|\bsimilar\w*\s+a|\bsemejante\w*\s+a|\bigual\s+que|"
                        r"\bcorrelaciona\w*\s+con|\bequivalente\w*\s+a|\byace\w*|\bdescansa\w*|\breposa\w*|\bcubre\w*|"
                        r"\bsuprayace\w*|\bsobreyace\w*|\binfrayace\w*|\bsubyace\w*)"
                        r"(?:\s+\w+mente)?(?:\s+(?:sobre|bajo|a|al|la|el|los|las|de|del|con|en|lo))*"
                        r"(?:\s+(?:formacion|formaciones|grupo|miembro|fm\.?|gpo\.?|unidad|rocas?|secuencias?|areniscas?|calizas?|"
                        r"cuarcitas?|lutitas?|capas))?\s*$")
_FICHA = re.compile(r"n[°º.o]?\s*de\s*registro|codigo\s+de\s+campo|phylum\s*:")      # ficha paleontológica
_NO_UNIDAD = {"la", "las", "los", "el", "del", "de", "que", "una", "un", "y", "e"} | GENERICOS
_COLA = re.compile(r"(?:[\s.,;:\d]|\b(?:la|las|el|los|del|de|a|al|y|e|que|por|con|en)\b)*$", re.I)


def _plano_pos(s: str) -> str:
    """Como plano() pero del MISMO largo que «s»: los signos sin letra ASCII (°, «», –, …) pasan a espacio en vez de
    desaparecer, así sus posiciones sirven en el texto original."""
    return "".join((unicodedata.normalize("NFD", ch).encode("ascii", "ignore").decode() or " ")[:1] for ch in s).lower()


# grupos y sus formaciones: nombrar el grupo de la formación analizada (o una formación del grupo analizado) no es
# hablar de OTRA unidad («la Formación Chimú (Grupo Goyllarisquizga) consiste en…»)
GRUPOS = {"goyllarisquizga": {"chimu", "santa", "carhuaz", "farrat", "oyon"},
          "pucara": {"chambara", "aramachay", "condorsinga"},
          "yura": {"puente", "cachios", "labra", "gramadal", "hualhuani"},
          "machay": {"chulec", "pariatambo"}}


def _misma(unidad: str) -> set[str]:
    """Nombres propios que son la MISMA unidad: sus partes («Grupo Pucará - Formación Chambará» → pucara, chambara),
    su grupo y, si es un grupo, sus formaciones."""
    partes = {w for w in re.findall(r"[a-z]{3,}", plano(unidad or ""))
              if w not in ("grupo", "gpo", "formacion", "miembro", "unidad", "super")}
    out = set(partes)
    for g, fms in GRUPOS.items():
        if partes & fms:          # una formación del grupo: el grupo es la misma unidad (sus otras formaciones, no)
            out.add(g)
        elif g in partes:         # el grupo entero: sus formaciones son parte de él
            out |= fms
    return out


def tipo_deposito(nombre: str | None) -> str | None:
    """«Depósitos eólicos» → «eolic»: el tipo de depósito (5 letras: singular y plural son el mismo)."""
    m = re.search(r"dep[oó]sitos?\s+([a-z]{4,})", plano(nombre or ""))
    return m.group(1)[:5] if m else None


def coincide_unidad(host: str | None, unidad: str | None) -> bool:
    """¿La unidad «unidad» (la de la carta, o una de las analizadas) es la que nombra el documento («host»)? Mismo nombre
    propio, grupo ↔ formación del grupo, o el mismo tipo de depósito («Depósitos eólicos» ↔ «Depósito eólico»). La usan
    el ranking por estudios locales (scripts/ranking_local.py) y el informe (estudios locales de los antecedentes)."""
    if not host or not unidad:
        return False
    import lectura_materias as L
    if L.misma_unidad(host, unidad):
        return True
    kh = L.clave_unidad(host)
    if kh and " " not in kh and len(kh) >= 4 and kh in _misma(unidad):
        return True
    dh = tipo_deposito(host)
    return bool(dh) and dh == tipo_deposito(unidad)


def _otras(tp: str, texto: str, ini: int, misma: set[str]):
    """Menciones de OTRA unidad desde «ini»: prefijo + nombre propio con mayúscula en el texto original («Formación
    Condorsinga», «GRUPO PUCARÁ»); no «esta formación representa», «formación de la…» ni el grupo de la misma unidad."""
    return (o for o in _RE_OTRA.finditer(tp, ini)
            if o.group(1) not in misma and o.group(1) not in _NO_UNIDAD and texto[o.start(1):o.start(1) + 1].isupper())


def extracto_estrat(texto: str, unidad: str, tipo: str, n: int = 280) -> str | None:
    """Parte de la oración con el dato (espesor, contacto o edad) de «unidad»; None si la oración trata de OTRA unidad o
    si es de espesor y no trae la cifra."""
    rx = {"espesor": _RE_ESPESOR, "contacto": _RE_CONTACTO, "edad": _RE_EDAD}[tipo]
    texto = re.sub(r"\s+", " ", texto or "").strip()
    tp = _plano_pos(texto)
    clave = nombre_clave(unidad) or ""
    m = re.search(r"(?<![a-zñ])" + re.escape(clave) + r"(?![a-zñ])", tp) if clave else None
    if m and RE_OBJETO.search(tp[max(0, m.start() - 90):m.start()]):
        return None
    if _FICHA.search(tp):
        return None
    h = rx.search(tp, m.end() if m else 0) or (rx.search(tp) if tipo != "espesor" else None)
    if h is None and tipo == "espesor":
        return None
    if h is not None and tipo != "contacto" and clave:
        # el texto pasa a OTRA unidad después del dato: se corta ahí (un contacto, en cambio, siempre nombra a la otra)
        o = next(_otras(tp, texto, h.end() + 12, _misma(unidad) | {clave.split()[0]}), None)
        if o:
            texto = _COLA.sub("", texto[:o.start()]) + "."
            tp = tp[:len(texto)]
    if len(texto) <= n:
        return texto
    if h is None:
        a, z = 0, n
    else:
        a = max(0, min(m.start() if m else h.start(), h.start()) - 70)
        if h.end() + 70 - a > n:                 # el nombre y el dato lejos: manda el dato
            a = max(0, h.start() - (n - (h.end() - h.start())) // 2)
        z = min(len(texto), max(h.end() + 70, a + n))
        a = max(0, min(a, z - n))
    t = texto[a:z]
    if a > 0:
        t = "… " + (t.split(" ", 1)[1] if " " in t else t)
    if z < len(texto):
        t = t.rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return t


def cita_de_la_unidad(texto: str, unidad: str, minimo: int = 80) -> bool:
    """¿La cita describe la unidad? No, si la nombra como término de comparación o de contacto de otra («similares a los
    de la formación Huaylas», «sobre la Formación X») o si casi todo su texto es de OTRA unidad («Chambará y calizas
    liásicas de Formación Condorsinga. En estudios recientes…») o si es una ficha de fósiles: se exigen «minimo»
    caracteres propios, antes de la mención (si ahí no se nombra otra unidad) y después de ella hasta que se nombra
    otra (27/12/2026)."""
    clave = nombre_clave(unidad) or ""
    if not clave:
        return True
    texto = re.sub(r"\s+", " ", texto or "")
    tp = _plano_pos(texto)
    if _FICHA.search(tp):                 # ficha paleontológica: no describe la roca
        return False
    m = re.search(r"(?<![a-zñ])" + re.escape(clave) + r"(?![a-zñ])", tp)
    if not m:
        return True
    if RE_OBJETO.search(tp[max(0, m.start() - 90):m.start()]):
        return False
    misma = _misma(unidad) | {clave.split()[0]}
    antes = tp[:m.start()]
    otra_antes = any(True for _ in _otras(antes, texto, 0, misma))
    otra = next(_otras(tp, texto, m.end(), misma), None)
    propio = (0 if otra_antes else len(antes.strip(" .…"))) + ((otra.start() if otra else len(tp)) - m.end())
    return propio >= minimo


def evidencia(c: sqlite3.Connection, clave: str, boletines: list[str], calificar=None, quimica_fn=None,
              prefijo: str | None = None, exige: bool | None = None, local: dict | None = None) -> dict | None:
    """Por defecto para vidrio con arena silícea (vidrio_desc.aptitud, SiO2). Otras materias primas pasan su
    «calificar(texto) → {nivel, puntaje, roca, a_favor, en_contra}», su «quimica_fn(texto_plano) → [dict]» y su
    prefijo/exigencia (lectura_materias).
    «local» = {código de boletín regional: función(texto_plano, pos) → localidad cercana o None} (localidad.filtros):
    en esos boletines solo cuentan las menciones que nombran cerca una localidad de la cuadrícula."""
    local = local or {}
    if not boletines:
        return None
    calificar = calificar or vidrio_desc.aptitud
    quimica_fn = quimica_fn or quimica
    patron_pref = re.compile((prefijo or PREFIJO) + r"\s+(?:de\s+)?" + re.escape(clave) + r"\b")
    patron = re.compile(r"\b" + re.escape(clave) + r"\b")
    exige_prefijo = exige if exige is not None else len(clave) < 6 or " " not in clave and clave in vidrio_desc.plano(
        "inca santa chonta muni ene puente labra oriente ambo tarma salinas sandia murco chambira mainique oyon")
    filas = _filas(c, clave, boletines)
    paginas, quim, niveles = [], [], {"alta": 0, "media": 0, "baja": 0, "no": 0}
    mejores: dict = {}            # mejor cita de CADA documento; al final manda el más reciente (regla del usuario)
    estrat: dict[str, list] = {"espesor": [], "contacto": [], "edad": []}
    vistas: set = set()
    for archivo, pag, texto, origen, cod, tp in filas:
        if exige_prefijo and not patron_pref.search(tp):
            continue
        capa, _, ocr_txt = texto.partition(b.SEP_OCR)
        ini_ocr = len(capa) if origen == "texto+ocr" else (0 if origen == "ocr" else None)
        en_pagina = False
        for m in patron.finditer(tp):
            lugar = None
            if cod in local:
                lugar = local[cod](tp, m.start())
                if not lugar:
                    continue                     # boletín regional sin una localidad de la cuadrícula cerca
            if not en_pagina:
                en_pagina = True
                paginas.append({"codigo": cod, "pagina": pag, **({"lugar": lugar} if lugar else {})})
            ini, fin = _ventana(tp, m, clave)
            ventana = texto[ini:fin]
            r = calificar(ventana)
            de_ocr = ini_ocr is not None and m.start() >= ini_ocr
            clave_r = (vidrio_desc.ORDEN_NIVEL[r["nivel"]], -r["puntaje"])
            if r["roca"]:
                niveles[r["nivel"]] += 1
            mejor = mejores.get(cod)
            if r["roca"] and (mejor is None or clave_r < mejor[0]):
                cita = re.sub(r"\s+", " ", ventana).strip().lstrip(".,;: ")
                if cita[:1].islower() and " " in cita:       # empieza a media palabra («nte. Estratigráficamente…»)
                    cita = "… " + cita.split(" ", 1)[1].lstrip(".,;: ")
                mejores[cod] = (clave_r, {"texto": cita[:520], "codigo": cod, "archivo": archivo, "pagina": pag, "ocr": de_ocr,
                                          "nivel": r["nivel"], "puntaje": r["puntaje"], "a_favor": r["a_favor"],
                                          "en_contra": r["en_contra"], "anio": b.anio(c, cod),
                                          "_tp": tp[ini:fin], **({"lugar": lugar} if lugar else {})})
            # estratigrafía: en la oración de la mención, el dato va DESPUÉS del nombre («la Fm. Chimú … infrayace a…»;
            # «Sobreyace a la Fm. Chimú» habla de otra unidad); en la oración siguiente, solo si no nombra otra unidad
            a, z = _oracion(texto, m.start())
            z2 = _oracion(texto, z + 1)[1] if z + 1 < len(texto) else z
            antes = tp[a:m.start()]
            # la oración trata de OTRA unidad si antes del nombre aparece otra unidad o un verbo de contacto
            ajena = bool(_RE_CONTACTO.search(antes) or re.search(r"\bsus?\s+(contactos?|base|techo|limite)", antes)) or any(o.group(1) != clave.split()[0] for o in _RE_OTRA.finditer(antes))
            for tipo, rx in (("espesor", _RE_ESPESOR), ("contacto", _RE_CONTACTO), ("edad", _RE_EDAD)):
                if len(estrat[tipo]) >= 6:
                    continue
                for aa, zz, propia in ((a, z, True), (z, z2, False)):
                    seg = tp[aa:zz]
                    h = rx.search(tp, m.end() if propia else aa, zz)
                    if ajena:                            # ni ella ni la que sigue hablan de esta unidad
                        break
                    if not h or (not propia and any(o.group(1) != clave.split()[0] for o in _RE_OTRA.finditer(seg))):
                        continue
                    if (cod, pag, aa) in vistas or sum(ch.isalpha() for ch in seg) < 0.7 * len(seg.replace(" ", "")):
                        continue                         # ya usada, o basura de OCR de una tabla/figura
                    vistas.add((cod, pag, aa))
                    estrat[tipo].append({"texto": _limpia(texto[a:zz]), "codigo": cod, "archivo": archivo, "pagina": pag,
                                         "ocr": ini_ocr is not None and aa >= ini_ocr})
                    break
            # química solo CERCA de la mención (±1 500 caracteres): una tabla de la página puede ser de otra unidad
            for q in quimica_fn(tp[max(0, m.start() - 1500): m.end() + 1500]):
                quim.append({**q, "codigo": cod, "archivo": archivo, "pagina": pag, "ocr": origen != "texto",
                             **({"lugar": lugar} if lugar else {})})
    if not paginas:
        return None
    vistos, qu = set(), []
    for q in sorted(quim, key=lambda q: -q.get("SiO2", q.get("MgO", q.get("K2O", q.get("Na2O", 0)))) or 0):
        k = (tuple(sorted((a, v) for a, v in q.items() if a not in ("codigo", "archivo", "pagina", "ocr", "lugar"))), q["codigo"], q["pagina"])
        if k not in vistos:
            vistos.add(k)
            qu.append(q)
    import localidad
    cands = []
    for clave_r, x in mejores.values():
        s = localidad.con_lugar(localidad.sitios(x.pop("_tp"), excluir={clave}), x.get("lugar"))
        cands.append({**x, "_clave": clave_r, "_s": s, **({"sitios": s["nombres"][:3]} if s["nombres"] else {})})
    cita, antecedentes, otras = elegir_cita(cands)
    return {"n_paginas": len(paginas), "paginas": paginas[:12], "cita": cita, "antecedentes": antecedentes,
            "otras_citas": otras, "quimica": qu[:6], "niveles": niveles, "estratigrafia": {k: v[:3] for k, v in estrat.items()}}


def elegir_cita(cands: list[dict]) -> tuple[dict | None, list[dict], list[dict]]:
    """EL MÁS MODERNO MANDA, SOLO EN EL MISMO LUGAR (regla del usuario, corregida el 24/12/2026). «cands» = la mejor cita
    de cada documento, con «_clave» (orden de calidad: nivel, −puntaje), «anio» y «_s» (sitios: localidad.sitios).
    Una cita queda SUPERADA si otro documento MÁS RECIENTE la cita en el mismo lugar (misma localidad nombrada o
    puntos a ≤ 2 km; sin año no se compara). Vigente = la MEJOR de las no superadas. Devuelve (cita, antecedentes =
    superadas, con «superada_por», primero las del lugar de la cita; otras_citas = las demás no superadas, de otro
    lugar o sin lugar), máx. 2 de cada una."""
    import localidad
    sup: dict[int, dict] = {}
    for i, x in enumerate(cands):
        if not x.get("anio"):
            continue
        nuevas = [y for y in cands if y is not x and y.get("anio") and y["anio"] > x["anio"] and localidad.mismo_lugar(x["_s"], y["_s"])]
        if nuevas:
            sup[i] = max(nuevas, key=lambda y: y["anio"])
    vig = sorted((x for i, x in enumerate(cands) if i not in sup), key=lambda x: (x["_clave"], -(x.get("anio") or 0)))
    cita = vig[0] if vig else None

    def limpia(x: dict, corto: bool = True) -> dict:
        out = {k: v for k, v in x.items() if not k.startswith("_")}
        return dict(out, texto=out["texto"][:300]) if corto else out
    antecedentes = sorted((i for i in sup), key=lambda i: (0 if cita and localidad.mismo_lugar(cands[i]["_s"], cita["_s"]) else 1,
                                                          -(cands[i].get("anio") or 0)))
    antecedentes = [dict(limpia(cands[i]), superada_por={"codigo": sup[i]["codigo"], "anio": sup[i]["anio"],
                                                        "pagina": sup[i]["pagina"], "nivel": sup[i]["nivel"]})
                    for i in antecedentes[:2]]
    return (limpia(cita, False) if cita else None), antecedentes, [limpia(x) for x in vig[1:3]]



_FILAS: dict = {}
_EV: dict = {}


def _filas(c: sqlite3.Connection, clave: str, boletines: list[str]) -> list:
    """Páginas de esos boletines que nombran la clave (con su texto plano), en caché por proceso."""
    if clave not in _FILAS:                  # todas las páginas que nombran la clave, por boletín (una vez)
        if len(_FILAS) > 400:
            _FILAS.clear()
        por: dict[str, list] = {}
        for r in c.execute("SELECT p.archivo, p.pagina, p.texto, p.origen, b.codigo FROM (SELECT archivo, pagina, texto, origen "
                           "FROM paginas WHERE paginas MATCH ?) p JOIN boletines b ON b.archivo = p.archivo "
                           "WHERE b.codigo IS NOT NULL", (f'"{clave}"',)):
            por.setdefault(r[4], []).append((*r, plano(r[2])))
        _FILAS[clave] = por
    return [r for cod in boletines for r in _FILAS[clave].get(cod, ())]


def evidencia_local(c: sqlite3.Connection, clave: str, boletines: list[str], lat: float, lon: float, cob: dict,
                    excluir: set | None = None, tag: str = "silice", **kw) -> tuple[dict | None, bool]:
    """evidencia() con el filtro de LOCALIDAD de los boletines regionales (localidad.py) para la cuadrícula de centro
    (lat, lon). Devuelve (evidencia, depende_de_la_cuadricula). Se reutiliza entre cuadrículas cuando las menciones
    regionales que pasan (las que nombran una localidad cercana) son las mismas, casi siempre ninguna."""
    import localidad
    loc = localidad.filtros(lat, lon, boletines, cob, excluir)
    firma: tuple = ()
    if loc:
        patron = re.compile(r"\b" + re.escape(clave) + r"\b")
        firma = tuple((archivo, pag, m.start(), lugar) for archivo, pag, _t, _o, cod, tp in _filas(c, clave, boletines)
                      if cod in loc for m in patron.finditer(tp) for lugar in [loc[cod](tp, m.start())] if lugar)
    k = (tag, clave, tuple(boletines), bool(loc), firma)
    if k not in _EV:
        _EV[k] = evidencia(c, clave, boletines, local=loc, **kw)
    return _EV[k], bool(firma)


_cache: dict = {"json": None, "mtime": None, "cob": None, "vivo": {}}


def _json() -> dict:
    try:
        m = os.path.getmtime(SALIDA)
    except OSError:
        return {}
    if _cache["mtime"] != m:
        d = json.loads(SALIDA.read_text(encoding="utf-8"))
        ev = d.get("evidencias") or {}
        _cache.update(json={cod: {u: ev[k] for u, k in us.items() if k in ev} if ev else us
                            for cod, us in (d.get("celdas") or {}).items()}, mtime=m)
    return _cache["json"]


def celda(codigo: str) -> dict:
    """{unidad: evidencia} de la cuadrícula (precalculada)."""
    return _json().get(codigo) or {}


def boletines_de(codigo: str) -> list[str]:
    """Boletines de la biblioteca cuyo polígono cubre el centro de la cuadrícula 1:25 000."""
    import ranking
    from shapely.geometry import Point
    if _cache["cob"] is None:
        if not b.DB.exists():
            return []
        c = sqlite3.connect(b.DB)
        locales = {r[0] for r in c.execute("SELECT codigo FROM boletines WHERE codigo IS NOT NULL")}
        _cache["cob"] = {k: v for k, v in coberturas().items() if k in locales}
    lat, lon = ranking._centro(codigo)
    pt = Point(lon, lat)
    return sorted(k for k, polys in _cache["cob"].items() if any(p.contains(pt) for p in polys))


def para_unidad(codigo: str, unidad: str) -> dict | None:
    """Evidencia de los boletines para «unidad» en la cuadrícula «codigo» (o None si ningún boletín la nombra)."""
    clave = nombre_clave(unidad)
    if not clave:
        return None
    celda = _json().get(codigo) or {}
    if unidad in celda:
        return celda[unidad]
    for u, e in celda.items():               # mismo nombre propio con otra forma («Fm. Chimú» / «Grupo … - Formación Chimú»)
        if nombre_clave(u) == clave:
            return e
    if not b.DB.exists():
        return None
    bols = boletines_de(codigo)
    k = (clave, tuple(bols), codigo)
    if k not in _cache["vivo"]:
        try:
            import ranking
            lat, lon = ranking._centro(codigo)
            with sqlite3.connect(b.DB) as c:
                e, _ = evidencia_local(c, clave, bols, lat, lon, _cache["cob"] or {}, {clave})
            _cache["vivo"][k] = {**e, "boletines": bols} if e else None
        except sqlite3.Error:
            return None
    return _cache["vivo"][k]


_cache_mat_ev: dict = {}


def para_unidad_materia(codigo: str, unidad: str, material: str | None) -> dict | None:
    """Evidencia de los boletines para «unidad» leída con los criterios de la MATERIA PRIMA (27/12/2026, pedido del
    usuario: «si analizo dolomita no me pongas lo de la sílice»). Sílice → para_unidad. Otras: la del ranking por
    materia prima si es la unidad que da la prioridad de la cuadrícula; si no, calculada en vivo con lectura_materias
    (como scripts/censo_materias.py; solo con la biblioteca local)."""
    if not material or material == SILICE:
        return para_unidad(codigo, unidad)
    import lectura_materias as L
    if material not in L.LECTURAS:          # materia prima del usuario sin lectura propia: no hay criterio para citar
        return None
    k = L.clave_unidad(unidad)
    if not k:
        return None
    try:
        import ranking
        d = ranking._censo_materias()
        fila = next((f for f in ((d.get("materias") or {}).get(material) or {}).get("filas", []) if f["codigo"] == codigo), None)
        if fila and fila.get("evid") and L.misma_unidad((fila.get("mejor") or {}).get("unidad") or "", unidad):
            e = (d.get("evidencias") or {}).get(fila["evid"])
            if e:
                return e
    except (OSError, ValueError, KeyError):
        pass
    if not b.DB.exists():
        return None
    bols = boletines_de(codigo)
    if not bols:
        return None
    ck = (material, k, tuple(bols), codigo)
    if ck not in _cache_mat_ev:
        try:
            import ranking
            lat, lon = ranking._centro(codigo)
            with sqlite3.connect(b.DB) as c:
                e, _ = evidencia_local(c, k, bols, lat, lon, _cache["cob"] or {}, L.claves_partes(unidad), tag=material,
                                       calificar=lambda t: L.aptitud_boletin(material, t),
                                       quimica_fn=lambda t: L.quimica_texto(material, t), prefijo=L.PREFIJO,
                                       exige=L.exige_prefijo(k))
            _cache_mat_ev[ck] = {**e, "boletines": bols} if e else None
        except sqlite3.Error:
            return None
    return _cache_mat_ev[ck]


# ------------------------------------------------------------------ LUGARES CITADOS Y COLUMNAS ESTRATIGRÁFICAS
LUGARES = AQUI / "datos" / "lugares_biblioteca.json"           # scripts/ubicaciones/lugares_boletines.py
COLUMNAS = AQUI / "datos" / "columnas_biblioteca.json"         # scripts/ubicaciones/columnas_boletines.py
CARPETA_COLUMNAS = AQUI / "datos" / "columnas_boletines"
_cache2: dict = {}


def _leer(ruta: Path, clave: str):
    try:
        m = os.path.getmtime(ruta)
    except OSError:
        return {} if clave == "celdas" else []
    k = (ruta, clave)                     # un mismo archivo se lee con varias claves («celdas», «materias»…)
    if _cache2.get(k, (None,))[0] != m:
        _cache2[k] = (m, json.loads(ruta.read_text(encoding="utf-8")).get(clave))
    return _cache2[k][1]


SILICE = "arena_silicea"
QUIMICA_MATERIAS = AQUI / "datos" / "quimica_materias.json"


def _por_materia(materia: str) -> dict:
    """{cuadrícula: [lugar…]} de una materia prima (datos/lugares_biblioteca.json «materias»; la sílice también en
    «celdas», el formato anterior)."""
    todas = _leer(LUGARES, "materias") or {}
    if materia in todas:
        return todas[materia]
    return (_leer(LUGARES, "celdas") or {}) if materia in (SILICE, "", None) else {}


def lugares(codigo: str, materia: str = SILICE) -> list[dict]:
    """Lugares que los boletines citan DENTRO de la cuadrícula al hablar de la roca de la materia prima o de una
    cantera/ocurrencia de ella (14/12/2026: por materia prima; antes solo sílice)."""
    return _por_materia(materia or SILICE).get(codigo, [])


def todos_lugares(materia: str = SILICE) -> list[dict]:
    """Todos los lugares citados de una materia prima en el Perú, cada uno con su cuadrícula («celda»): mejor lectura
    primero (apta → media → cantera citada → baja)."""
    orden = {"alta": 0, "media": 1, None: 2, "baja": 3, "no": 4}
    out = [{**x, "celda": cel} for cel, xs in _por_materia(materia or SILICE).items() for x in xs]
    out.sort(key=lambda x: (orden.get(x.get("nivel"), 2), -(x.get("puntaje") or 0), x["celda"]))
    vistos, unicos = set(), []
    for x in out:                          # el mismo lugar en varias páginas del mismo boletín: la mejor lectura
        k = (x["celda"], x["nombre"].lower(), x["codigo"])
        if k not in vistos:
            vistos.add(k)
            unicos.append(x)
    return unicos


_SUBIND = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def _muestras_materia(codigo: str, materia: str) -> list[dict]:
    """Muestras con química (INGEMMET + tablas de boletines, datos/quimica_materias.json) dentro de la cuadrícula."""
    capa = {"dolomita": "dolomita", "caliza": "caliza", "feldespato_k": "feldespato",
            "feldespato_na": "feldespato"}.get(materia)
    if not capa:
        return []
    datos = _leer(QUIMICA_MATERIAS, capa) or []
    tipo = {"feldespato_k": "pot", "feldespato_na": "sod"}.get(materia)
    out = []
    for q in datos:
        if q.get("celda") != codigo or q.get("lat") is None:
            continue
        if tipo and not str(q.get("tipo", "")).lower().startswith(tipo):
            continue
        claves = {"dolomita": ("MgO", "CaO", "Fe2O3", "SiO2"), "caliza": ("CaO", "MgO", "Fe2O3", "SiO2")}.get(
            materia, ("K2O", "Na2O", "Fe2O3", "Al2O3"))
        ox = [f"{k.translate(_SUBIND)} {q[k]:g} %".replace(".", ",") for k in claves if isinstance(q.get(k), (int, float))]
        out.append({"nombre": q.get("sitio") or q.get("codigo") or "—", "lat": q["lat"], "lon": q["lon"],
                    "unidad": (q.get("geologia") or {}).get("unidad", ""), "detalle": " · ".join(ox[:4]),
                    "ref": " ".join(str(q.get("estudio") or q.get("proyecto") or q.get("fuente") or "").split(":")[0].split()),
                    "grado": q.get("grado")})
    return out


def columnas(codigo: str, unidades: list[str] | None = None, maximo: int = 3) -> list[dict]:
    """Figuras de columnas estratigráficas de los boletines que cubren la cuadrícula; primero las de documentos LOCALES
    (Serie A de pocas hojas, estudios locales) y, entre ellas, las que nombran más unidades de la cuadrícula
    («unidades» = nombres de la carta). Las de boletines regionales llevan «regional»: ubican la unidad en la
    secuencia de la región, no son una sección medida en el lugar (27/12/2026)."""
    import localidad
    import ranking
    from shapely.geometry import Point
    cols = _leer(COLUMNAS, "columnas") or []
    if not cols:
        return []
    if "cob_todas" not in _cache2:
        _cache2["cob_todas"] = coberturas()
    lat, lon = ranking._centro(codigo)
    pt = Point(lon, lat)
    cubren = {k for k, polys in _cache2["cob_todas"].items() if any(p.contains(pt) for p in polys)}
    claves = {k for k in (nombre_clave(u) for u in unidades or []) if k}
    out = []
    for col in cols:
        if col["codigo"] in cubren:
            comunes = sorted(claves & set(col["unidades"]))
            regional = localidad.es_amplio(col["codigo"], _cache2["cob_todas"].get(col["codigo"]) or [])
            out.append({**col, "comunes": comunes, "regional": regional})
    out.sort(key=lambda x: (x["regional"], -len(x["comunes"]), -len(x["unidades"])))
    if claves:
        # COHERENCIA (27/12/2026, pedido del usuario: «me pones una columna estratigráfica que no es»): con unidades
        # dadas, solo las columnas que incluyen alguna de ellas; antes salía la «generalizada» de otra región.
        out = [x for x in out if x["comunes"]]
    return out[:maximo]


FIGURAS = AQUI / "datos" / "figuras_biblioteca.json"           # scripts/ubicaciones/figuras_boletines.py
CARPETA_FIGURAS = AQUI / "datos" / "figuras_boletines"
_PRIO_TIPO = {"foto": 0, "tabla": 1, "figura": 2, "columna": 3, "grafico": 4, "mapa": 5}


def figuras(codigo: str, materia: str = SILICE, unidades: list[str] | None = None, maximo: int = 8) -> list[dict]:
    """FIGURAS Y TABLAS de los documentos para el informe de una cuadrícula (24/12/2026, pedido del usuario): de la
    materia prima pedida y (1) ubicadas por un lugar o coordenada DENTRO de la cuadrícula, (2) a ≤ 12 km de su centro,
    o (3) de una unidad de la cuadrícula en un documento LOCAL que la cubre (los regionales necesitan el lugar).
    Orden: cercanía → foto/tabla → documento más reciente. Solo las que tienen su imagen en el disco."""
    import math
    import localidad
    import ranking
    from shapely.geometry import Point
    figs = _leer(FIGURAS, "figuras") or []
    if not figs:
        return []
    materia = materia or SILICE
    lat, lon = ranking._centro(codigo)
    pt = Point(lon, lat)
    if "cob_todas" not in _cache2:
        _cache2["cob_todas"] = coberturas()
    cub = {k: polys for k, polys in _cache2["cob_todas"].items() if any(p.contains(pt) for p in polys)}
    claves = {k for k in (nombre_clave(u) for u in unidades or []) if k}

    def dist(a, b_):
        return math.hypot((a[0] - b_[0]) * 111.0, (a[1] - b_[1]) * 111.0 * math.cos(math.radians(a[0])))
    out = []
    for f in figs:
        if materia not in f.get("materias", []) or not (CARPETA_FIGURAS / f["imagen"]).exists():
            continue
        en, cerca = None, None
        for lg in f.get("lugares") or []:
            d = dist((lat, lon), (lg["lat"], lg["lon"]))
            if lg.get("celda") == codigo:
                en, cerca = lg, 0
                break
            if d <= 12 and (cerca is None or d < cerca):
                en, cerca = lg, d
        nivel = 0 if (en and cerca == 0) else 1 if en else None
        comunes = sorted(claves & set(f.get("unidades") or []))
        if claves:
            # COHERENCIA CON LAS UNIDADES ANALIZADAS (27/12/2026, pedido del usuario: «me pones un gráfico de la
            # Formación Chúlec donde analizo solo el Grupo Pucará»): si la LEYENDA nombra una unidad, tiene que ser una
            # de las analizadas (la página puede nombrar varias); si no nombra ninguna, la página debe nombrar alguna
            # de las analizadas o ninguna unidad.
            tit = plano(f.get("titulo") or "")
            en_tit = {u for u in (f.get("unidades") or []) if re.search(r"\b" + re.escape(u) + r"\b", tit)}
            if en_tit:
                if not en_tit & claves:
                    continue
                comunes = sorted(en_tit & claves)
            elif f.get("unidades") and not comunes:
                continue
        if nivel is None and comunes and f["codigo"] in cub and not localidad.es_amplio(f["codigo"], cub[f["codigo"]]):
            nivel = 2
        if nivel is None:
            continue
        out.append({**f, "nivel": nivel, "lugar": en["nombre"] if en else None,
                    "km": round(cerca, 1) if cerca else None, "comunes": comunes})
    out.sort(key=lambda x: (x["nivel"], _PRIO_TIPO.get(x["tipo"], 9), -(x.get("anio") or 0)))
    # sin repetir la misma página
    vistos, res = set(), []
    for x in out:
        k = (x["codigo"], x["pagina"])
        if k not in vistos:
            vistos.add(k)
            res.append(x)
    return res[:maximo]


def puntos(codigo: str, materia: str = SILICE) -> list[dict]:
    """Puntos numerados para el mapa y el informe: canteras/ocurrencias con química (sílice: informe de supermaduras;
    otras materias primas: muestras de quimica_materias.json) + lugares citados por los boletines dentro de la
    cuadrícula para esa materia prima."""
    materia = materia or SILICE
    out: list[dict] = []
    try:
        if materia == SILICE:
            import supermaduras as sm
            for q in (sm.en_celda(codigo) or {}).get("quimica", []):
                if q.get("lat") is not None:
                    out.append({"clase": "cantera", "nombre": q.get("nombre", "—"), "lat": q["lat"], "lon": q["lon"],
                                "unidad": q.get("unidad", ""), "detalle": f"SiO₂ {q.get('sio2_txt', '—')} % · Fe₂O₃ {q.get('fe2o3_txt', '—')} %",
                                "ref": str(q.get("fuente", "")).split("·")[0].strip(), "nivel": None, "cita": q.get("descripcion", "")})
        else:
            for q in _muestras_materia(codigo, materia):
                out.append({"clase": "cantera", "nombre": q["nombre"], "lat": q["lat"], "lon": q["lon"], "unidad": q["unidad"],
                            "detalle": q["detalle"] + (f" · grado {q['grado']}" if q.get("grado") else ""),
                            "ref": q["ref"], "nivel": None, "cita": ""})
    except Exception:  # noqa: BLE001
        pass
    vistos = {(round(p["lat"], 3), round(p["lon"], 3)) for p in out}
    for l in lugares(codigo, materia):
        k = (round(l["lat"], 3), round(l["lon"], 3))
        if k in vistos:
            continue
        vistos.add(k)
        out.append({"clase": "lugar", "nombre": l["nombre"], "lat": l["lat"], "lon": l["lon"],
                    "unidad": ", ".join(u.capitalize() for u in l.get("unidades", [])), "detalle": l.get("roca") or "",
                    "ref": f"Bol. {l['codigo']}, p. {l['pagina']}", "nivel": l.get("nivel"), "cita": l["cita"],
                    "archivo": l["archivo"], "pagina": l["pagina"], "ocr": l.get("ocr", False), "como": l.get("como"),
                    "interes": l.get("interes", ""), "quimica": l.get("quimica", [])})
    for i, p in enumerate(out, 1):
        p["n"] = i
    return out
