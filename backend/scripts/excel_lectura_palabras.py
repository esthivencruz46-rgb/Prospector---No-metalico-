"""Excel de la búsqueda por palabras clave (<= 300 km). python -I scripts/excel_lectura_palabras.py datos/lectura_palabras.json <salida.xlsx>"""
import collections
import json
import re
import sys
import unicodedata

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

d = json.load(open(sys.argv[1], encoding="utf-8"))
H = d["hallazgos"]
for x in H:   # clastos de un conglomerado o roca de otra unidad: no describen la unidad como materia prima
    if any(b_.startswith(("clastos", "roca de otra")) for b_ in x["baja"]) and x["nivel"] in ("alta", "media"):
        x["nivel"] = "baja"
    if x["host"]:
        x["host"] = re.sub(r"\s+(Fotograf[ií]a|Foto|Figura|Tabla|Cuadro|L[aá]mina)\b.*$", "", x["host"])
        if re.match(r"^(Monzogranito|Granito|Sienita|Tonalita|Diorita|Granodiorita|Gabro) (Sienogranito|Monzogranito|"
                    r"Granito|Granodiorita|Tonalita|Diorita|Ordoviciano|Cretácico|Jurásico|Paleozoico)", x["host"]):
            x["host"], x["host_tipo"], x["host_fuente"] = None, "sin unidad", None
DOCS = {x["doc"]: x for x in d["documentos"]}
NOMBRE = {"silice": "Sílice", "caliza": "Caliza", "dolomita": "Dolomita", "feldespato_k": "Feldespato potásico",
          "feldespato_na": "Feldespato sódico"}
ORD_NIV = {"alta": 0, "media": 1, "baja": 2, "no (mineralización)": 3}


def plano(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower()


def clave_unidad(h):
    if not h:
        return None
    k = plano(h)
    k = re.sub(r"^(formacion|fm\.?|grupo|gr\.?|miembro)\s+", lambda m: {"fm": "formacion", "gr": "grupo"}.get(
        m.group(1).rstrip("."), m.group(1)) + " ", k)
    return re.sub(r"\s+", " ", k).strip()


def termino(t):
    t = plano(t)
    t = re.sub(r"\s+", " ", t)
    return re.sub(r"(?<=[a-z])(es|s)\b", "", t) if not t.endswith(("sis", "gneis")) else t


def anio(doc):
    return DOCS.get(doc, {}).get("anio") or ""


def cita_txt(x):
    q = " · ".join(f"{k} {v}" for k, v in x["quimica"].items())
    return f'{x["doc"]} ({anio(x["doc"])}) p.{x["pagina"]}: «{x["cita"][:350]}»' + (f" [{q}]" if q else "")


# ---------------------------------------------------------------- por unidad
U = collections.defaultdict(list)
nombres = collections.defaultdict(collections.Counter)
for x in H:
    k = clave_unidad(x["host"])
    if not k:
        continue
    U[(k, x["materia"])].append(x)
    nombres[k][x["host"]] += 1


def mejor(xs):
    return sorted(xs, key=lambda x: (ORD_NIV[x["nivel"]], x["tabla"], -x["puntos"], x["fuerza"] != "fuerte"))[0]


filas_u = []
for (k, mat), xs in U.items():
    c = collections.Counter(x["nivel"] for x in xs)
    tipos = collections.Counter(x["host_tipo"] for x in xs)
    docs = sorted({x["doc"] for x in xs})
    q = {}
    for x in xs:
        for kk, v in x["quimica"].items():
            q[kk] = max(q.get(kk, 0), v) if kk != "Fe2O3" else min(q.get(kk, 99), v)
    m = mejor(xs)
    filas_u.append({
        "materia": NOMBRE[mat], "unidad": nombres[k].most_common(1)[0][0], "tipo": tipos.most_common(1)[0][0],
        "alta": c["alta"], "media": c["media"], "baja": c["baja"], "mineraliz": c["no (mineralización)"],
        "total": len(xs), "n_docs": len(docs), "docs": ", ".join(f"{dd} ({anio(dd)})" if anio(dd) else dd for dd in docs),
        "terminos": ", ".join(t for t, _ in collections.Counter(termino(t) for x in xs for t in x["terminos"]).most_common(6)),
        "a_favor": ", ".join(t for t, _ in collections.Counter(s for x in xs for s in x["sube"]).most_common(5)),
        "en_contra": ", ".join(t for t, _ in collections.Counter(s for x in xs for s in x["baja"]).most_common(5)),
        "quimica": " · ".join(f"{kk} {v}" for kk, v in q.items()), "mejor_nivel": m["nivel"], "mejor_cita": cita_txt(m),
        "km_min": min((x["km"] for x in xs if x["km"] is not None), default=None),
        "lugares": ", ".join(sorted({x["lugar"] for x in xs if x["lugar"]})[:6]),
    })
filas_u.sort(key=lambda f: (f["materia"], ORD_NIV[f["mejor_nivel"]], -f["alta"], -f["media"], -f["n_docs"]))

# ---------------------------------------------------------------- por palabra
P = collections.defaultdict(lambda: collections.defaultdict(list))
for x in H:
    for t in x["terminos"]:
        P[(x["materia"], termino(t))][x["host"] or "(sin unidad: texto general o tabla)"].append(x)
filas_p = []
for (mat, t), us in P.items():
    tot = sum(len(v) for v in us.values())
    orden = sorted(us.items(), key=lambda kv: (-sum(1 for x in kv[1] if x["nivel"] in ("alta", "media")), -len(kv[1])))
    por_tipo = collections.Counter(x["host_tipo"] for v in us.values() for x in v)
    filas_p.append({"materia": NOMBRE[mat], "palabra": t, "menciones": tot, "unidades": len(us),
                    "sedimentaria": por_tipo["sedimentaria"], "ignea": por_tipo["ígnea intrusiva"],
                    "volcanica": por_tipo["volcánica"], "metamorfica": por_tipo["metamórfica"],
                    "deposito": por_tipo["depósito"], "sin_unidad": por_tipo["sin unidad"],
                    "principales": "; ".join(f"{u} ({len(v)})" for u, v in orden[:12])})
filas_p.sort(key=lambda f: (f["materia"], -f["menciones"]))

# ---------------------------------------------------------------- por documento
filas_d = []
for dd in sorted(DOCS.values(), key=lambda x: (x["km"] if x["km"] is not None else 0)):
    xs = [x for x in H if x["doc"] == dd["doc"]]
    partes = []
    cuenta = {}
    for mat in NOMBRE:
        ms = [x for x in xs if x["materia"] == mat]
        cuenta[mat] = len(ms)
        if not ms:
            continue
        c = collections.Counter(x["nivel"] for x in ms)
        us = collections.defaultdict(list)
        for x in ms:
            if x["host"] and x["nivel"] in ("alta", "media"):
                us[x["host"]].append(x)
        top = sorted(us.items(), key=lambda kv: (ORD_NIV[mejor(kv[1])["nivel"]], -len(kv[1])))[:4]
        partes.append(f"{NOMBRE[mat]}: {len(ms)} menciones ({c['alta']} alta, {c['media']} media)"
                      + ("; en " + ", ".join(f"{u} ({mejor(v)['nivel']}, p.{mejor(v)['pagina']})" for u, v in top) if top else ""))
    mejores = sorted([x for x in xs if x["nivel"] in ("alta", "media") and x["host"]],
                     key=lambda x: (ORD_NIV[x["nivel"]], x["tabla"], -x["puntos"]))[:2]
    filas_d.append({"doc": dd["doc"], "anio": dd.get("anio") or "", "titulo": dd.get("titulo"), "serie": dd.get("serie"),
                    "alcance": dd["alcance"], "km": dd["km"], "paginas": dd["paginas"], "total": len(xs),
                    **{NOMBRE[m]: cuenta[m] for m in NOMBRE}, "fuera": dd["descartados_fuera_300km"],
                    "resumen": " | ".join(partes) or "Sin menciones de las materias primas.",
                    "destacado": " || ".join(f"[{NOMBRE[x['materia']]} · {x['host']} · {x['nivel']}] " + cita_txt(x) for x in mejores)})

# ---------------------------------------------------------------- Excel
wb = Workbook()
AZ = PatternFill("solid", fgColor="1F3A5F")
COL = {"alta": "C6EFCE", "media": "FFEB9C", "baja": "F2F2F2", "no (mineralización)": "FFC7CE"}


def limpio(v):
    """Excel no acepta caracteres de control (salen del OCR y de PDF viejos)."""
    return ILLEGAL_CHARACTERS_RE.sub(" ", v) if isinstance(v, str) else v


def hoja(ws, cab, filas, anchos, nivel_col=None):
    ws.append([c for c, _ in cab])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF", name="Arial")
        c.fill = AZ
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for f in filas:
        ws.append([limpio(f.get(k)) for _, k in cab])
    for i, w in enumerate(anchos, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name="Arial", size=9)
            c.alignment = Alignment(wrap_text=True, vertical="top")
        if nivel_col:
            v = row[nivel_col - 1].value
            if v in COL:
                row[nivel_col - 1].fill = PatternFill("solid", fgColor=COL[v])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


ws = wb.active
ws.title = "Léeme"
txt = [
    "Búsqueda por palabras clave de materias primas en los documentos a ≤ 300 km de la planta (San Vicente de Cañete).",
    f"Documentos leídos: {len(DOCS)} (biblioteca + informes técnicos con capa de texto). Menciones halladas: {len(H)}.",
    "Método: cada palabra de la lista aprobada se buscó en TODAS las páginas, sin filtrar antes por geología.",
    "Palabras «fuertes» cuentan solas; «débiles» (cuarzo, sílice, feldespato, granito…) solo con un calificativo en la misma oración (abundante, gran cantidad, puro, %…).",
    "Hospedante = unidad nombrada en la misma oración (salvo si va tras «corta a», «sobre», «infrayace»…), si no el título de la sección, si no el párrafo.",
    "Nivel = palabras que suben (blanco, masivo, bien seleccionada, bancos gruesos…) menos las que bajan (hierro, máficos, arcilla, intercalaciones, clastos…) + química citada en la oración.",
    "«no (mineralización)» = la oración habla de vetas, mena o sulfuros: no describe la roca como materia prima.",
    "Documentos regionales o nacionales: solo cuentan las menciones con un lugar a ≤ 300 km en el párrafo o la página (columna «fuera» = descartadas).",
    "Es lectura automática del texto: verificar cada cita en el PDF (columna documento y página).",
    "Hojas: «Por unidad» (qué formación / roca ígnea / metamórfica tiene cada materia prima), «Por palabra», «Por documento» (resumen de interés) y «Citas» (todas).",
]
for t in txt:
    ws.append([t])
ws.column_dimensions["A"].width = 160

hoja(wb.create_sheet("Por unidad"),
     [("Materia prima", "materia"), ("Unidad / roca", "unidad"), ("Tipo de roca", "tipo"), ("Mejor nivel", "mejor_nivel"),
      ("Alta", "alta"), ("Media", "media"), ("Baja", "baja"), ("Mineraliz.", "mineraliz"), ("Total", "total"),
      ("N.º docs", "n_docs"), ("Documentos", "docs"), ("Palabras halladas", "terminos"), ("A favor", "a_favor"),
      ("En contra", "en_contra"), ("Química citada", "quimica"), ("Km mín. a planta", "km_min"), ("Lugares", "lugares"),
      ("Mejor cita", "mejor_cita")],
     filas_u, [16, 34, 14, 12, 6, 6, 6, 8, 6, 7, 28, 30, 28, 28, 22, 9, 24, 90], nivel_col=4)
hoja(wb.create_sheet("Por palabra"),
     [("Materia prima", "materia"), ("Palabra", "palabra"), ("Menciones", "menciones"), ("Unidades", "unidades"),
      ("Sedimentaria", "sedimentaria"), ("Ígnea intrusiva", "ignea"), ("Volcánica", "volcanica"),
      ("Metamórfica", "metamorfica"), ("Depósito", "deposito"), ("Sin unidad", "sin_unidad"),
      ("Unidades donde aparece (menciones)", "principales")],
     filas_p, [16, 26, 10, 9, 11, 11, 10, 11, 9, 9, 120])
hoja(wb.create_sheet("Por documento"),
     [("Documento", "doc"), ("Año", "anio"), ("Título", "titulo"), ("Serie", "serie"), ("Alcance", "alcance"),
      ("Km", "km"), ("Págs.", "paginas"), ("Menciones", "total")] + [(v, v) for v in NOMBRE.values()] +
     [("Fuera de 300 km / sin ubicar", "fuera"), ("Resumen de interés", "resumen"), ("Citas destacadas", "destacado")],
     filas_d, [10, 6, 40, 6, 12, 7, 6, 9, 8, 8, 8, 10, 10, 10, 80, 90])
citas = sorted(H, key=lambda x: (x["materia"], ORD_NIV[x["nivel"]], x["doc"], x["pagina"]))
hoja(wb.create_sheet("Citas"),
     [("Materia prima", "m"), ("Nivel", "nivel"), ("Documento", "doc"), ("Año", "anio"), ("Página", "pagina"),
      ("Palabras", "t"), ("Fuerza", "fuerza"), ("Unidad / roca", "host"), ("Tipo de roca", "host_tipo"),
      ("Unidad tomada de", "host_fuente"), ("A favor", "s"), ("En contra", "b"), ("Química", "q"), ("Tabla", "tb"),
      ("OCR", "ocr"), ("Lugar (regionales)", "lugar"), ("Km", "km"), ("Cita", "cita")],
     [{**x, "m": NOMBRE[x["materia"]], "anio": anio(x["doc"]), "t": ", ".join(x["terminos"]), "s": ", ".join(x["sube"]),
       "b": ", ".join(x["baja"]), "q": " · ".join(f"{k} {v}" for k, v in x["quimica"].items()),
       "tb": "sí" if x["tabla"] else "", "ocr": "sí" if x["ocr"] else ""} for x in citas],
     [14, 12, 9, 6, 6, 22, 12, 28, 13, 12, 22, 22, 18, 5, 5, 14, 6, 100], nivel_col=2)
wb.save(sys.argv[2])
json.dump({"por_unidad": filas_u, "por_palabra": filas_p, "por_documento": filas_d},
          open(sys.argv[2].replace(".xlsx", "_resumen.json"), "w", encoding="utf-8"), ensure_ascii=False)
print("ok", len(filas_u), "unidad×materia,", len(filas_p), "palabras,", len(filas_d), "documentos")
