"""Informe técnico de investigación (25/12/2026): páginas nuevas (resumen, coordenadas…) sin internet y cifras
que no se parten al final de una línea."""
import io
import math

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from pyproj import Transformer

import informe
import laminas as L
from main import app

CELDA = {"codigo": "28k2-NE", "sur": -13.875, "norte": -13.75, "oeste": -76.125, "este": -76.0}
CAP = {"n": 1, "titulo": "Introducción y área de estudio", "sub": "1.3"}


@pytest.fixture
def sin_satelite(monkeypatch):
    """La foto satelital de Esri (internet) se reemplaza por un fondo gris."""
    def sat(o, s, e, n, ancho, alto, margen=0.2):
        return Image.new("RGBA", (ancho, alto), (226, 230, 235, 255)), L.Marco(o, s, e, n, ancho, alto, margen=margen)
    monkeypatch.setattr(L, "satelite", sat)


def _anillo(lon0: float, lat0: float, n: int, r: float = 0.015) -> dict:
    pts = [(lon0 + r * math.cos(2 * math.pi * k / n), lat0 + r * math.sin(2 * math.pi * k / n) * (1 + 0.1 * (k % 2)))
           for k in range(n)]
    return {"type": "Polygon", "coordinates": [pts + [pts[0]]]}


def _png(b: bytes) -> Image.Image:
    """Página de texto: una o varias hojas A4 verticales lado a lado (26/12/2026)."""
    im = Image.open(io.BytesIO(b))
    n = int(im.info.get("paginas") or 1)
    assert im.size == (L.PW * n, L.PH)
    return im


def test_cifras_no_se_parten():
    t = L._proteger("Quedan 1 537 ha libres (12,4 % del área), vigencia US$ 3 por ha, ver p. 148 y 1 234 567 m²")
    for trozo in ("1\u00a0537\u00a0ha", "12,4\u00a0%", "US$\u00a03", "p.\u00a0148", "1\u00a0234\u00a0567\u00a0m²"):
        assert trozo in t
    assert "libres (12" in t                       # los espacios entre palabras siguen siendo normales
    d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    lineas = L._envolver("Prioridad libre de la cuadrícula: 1 537 ha libres y 820 ha en concesión. " * 4, L._serif(20), 260, d)
    assert len(lineas) > 4
    assert not any(ln.startswith(("ha", "%", "537")) for ln in lineas)


@pytest.mark.parametrize("n", [4, 26, 80])
def test_ficha_de_coordenadas_de_una_concesion(sin_satelite, n):
    """Identificación, plano y cuadro de vértices; con muchos vértices el cuadro sigue en otras hojas A4."""
    png = informe.coordenadas({"celda": CELDA, "capitulo": CAP, "pagina": 5, "paginas": 30, "objeto": {
        "tipo": "concesion", "codigo": "010000999", "nombre": "PRUEBA", "estado": "Titulado", "titular": "PRUEBA S.A.C.",
        "ha_titulo": 300, "fecha": "2014-05-12T00:00:00", "geometria": _anillo(-76.07, -13.82, n)}})
    _png(png)
    assert informe._fecha_txt("2014-05-12T00:00:00") == "12/05/2014"


def test_ficha_de_coordenadas_de_un_petitorio(sin_satelite):
    fw = Transformer.from_crs(4326, 32718, always_xy=True)
    e0, n0 = (int(v // 1000) for v in fw.transform(-76.07, -13.82))
    cuad = [{"e": e0, "n": n0, "libre": 80, "libreR": 0, "conc": 10}, {"e": e0 + 1, "n": n0, "libre": 95, "libreR": 0, "conc": 0}]
    vert = [{"este": e0 * 1000, "norte": (n0 + 1) * 1000}, {"este": (e0 + 2) * 1000, "norte": (n0 + 1) * 1000},
            {"este": (e0 + 2) * 1000, "norte": n0 * 1000}, {"este": e0 * 1000, "norte": n0 * 1000}]
    png = informe.coordenadas({"celda": CELDA, "capitulo": CAP, "pagina": 6, "paginas": 30, "objeto": {
        "tipo": "petitorio", "nombre": "Mi petitorio", "propio": True, "zona": 18, "cuadriculas": cuad, "vertices": vert,
        "libre": 175, "libreR": 0, "conc": 10}})
    _png(png)


def test_resumen_con_indice():
    indice = [{"nivel": 0, "texto": "1. Introducción y área de estudio", "pagina": 3},
              {"nivel": 1, "texto": "1.1 Lámina 1. Carta Nacional", "pagina": 4},
              {"nivel": 0, "texto": "2. Materiales y métodos", "pagina": 5}]
    png = informe.resumen({"celda": CELDA, "materia": "Arena silícea", "material": "arena_silicea", "indice": indice,
                           "pagina": 2, "paginas": 30,
                           "geologia_resumen": [{"unidad": "Depósito eólico", "clase": "A", "ha": 5100, "escala": "50K"}],
                           "extra": {"carta": "1:50 000", "km_fabrica": 89}})
    _png(png)


def test_endpoint_lamina_coordenadas(sin_satelite):
    """`objeto` llega a la página (PeticionLamina lo declara: pydantic descarta los campos no declarados)."""
    r = TestClient(app).post("/lamina", json={"tipo": "coordenadas", "celda": CELDA, "pagina": 5, "paginas": 30,
                                              "capitulo": CAP, "objeto": {"tipo": "concesion", "codigo": "010000999",
                                                                          "nombre": "PRUEBA", "geometria": _anillo(-76.07, -13.82, 5)}})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    _png(r.content)


def test_pagina_que_falla_queda_como_no_disponible(monkeypatch):
    """Si una página no se puede generar (GEOCATMIN caído), va una «no disponible» con su número: el PDF tiene
    tantas páginas como el índice."""
    import time

    import fitz

    import main
    real = main._lamina_png

    def falso(q):
        if q.get("tipo") == "protegidas":
            raise RuntimeError("GEOCATMIN no respondió (HTTPError).")
        return real(q)
    monkeypatch.setattr(main, "_lamina_png", falso)
    texto = {"tipo": "texto", "titulo": "Prueba", "celda": CELDA, "secciones": [{"titulo": "A", "parrafos": ["hola"]}]}
    cl = TestClient(app)
    r = cl.post("/informe", json={"titulo": "Prueba", "nombre": "p.pdf", "paginas": [
        {**texto, "pagina": 1, "paginas": 3}, {"tipo": "protegidas", "celda": CELDA, "lamina": "01", "total": "01",
                                               "pagina": 2, "paginas": 3}, {**texto, "pagina": 3, "paginas": 3}]})
    iid = r.json()["id"]
    for _ in range(120):
        st = cl.get(f"/informe/{iid}").json()
        if st["estado"] != "trabajando":
            break
        time.sleep(0.5)
    assert st["estado"] == "listo" and len(st["errores"]) == 1 and "GEOCATMIN" in st["errores"][0]
    pdf = fitz.open(stream=cl.get(f"/informe/{iid}/pdf").content, filetype="pdf")
    assert pdf.page_count == 3
    png = informe.no_disponible({"tipo": "protegidas", "celda": CELDA, "lamina": "06", "pagina": 12, "paginas": 30},
                                RuntimeError("GEOCATMIN no respondió"))
    _png(png)


def test_texto_largo_sigue_en_otra_hoja_y_el_informe_se_renumera(monkeypatch):
    """26/12/2026: un texto que no cabe en una hoja A4 vertical sigue en la siguiente; el informe numera las hojas
    reales y corrige el índice que armó la app (una hoja por página)."""
    import time

    import fitz

    import main
    real, vistos = main._lamina_png, []

    def espia(q):
        vistos.append(q)
        return real(q)
    monkeypatch.setattr(main, "_lamina_png", espia)
    largo = {"tipo": "texto", "titulo": "Largo", "celda": CELDA, "capitulo": CAP,
             "secciones": [{"titulo": "A", "parrafos": ["Texto de prueba con varias palabras para llenar la hoja. " * 40] * 6},
                           {"titulo": "Tabla", "tabla": {"cab": ["N.º", "Valor"], "filas": [[str(i), "x"] for i in range(80)]}}]}
    png = L.pagina_texto(largo)
    n = len(L.hojas_de(png))
    assert n >= 3
    corto = {"tipo": "texto", "titulo": "Corto", "celda": CELDA, "secciones": [{"titulo": "B", "parrafos": ["hola"]}]}
    indice = [{"nivel": 0, "texto": "Largo", "pagina": 2}, {"nivel": 0, "texto": "Corto", "pagina": 3}]
    cl = TestClient(app)
    r = cl.post("/informe", json={"titulo": "Prueba", "nombre": "p.pdf", "paginas": [
        {"tipo": "resumen", "celda": CELDA, "indice": indice, "pagina": 1, "paginas": 3},
        {**largo, "pagina": 2, "paginas": 3}, {**corto, "pagina": 3, "paginas": 3}]})
    iid = r.json()["id"]
    for _ in range(120):
        st = cl.get(f"/informe/{iid}").json()
        if st["estado"] != "trabajando":
            break
        time.sleep(0.5)
    assert st["estado"] == "listo", st
    pdf = fitz.open(stream=cl.get(f"/informe/{iid}/pdf").content, filetype="pdf")
    n_res = pdf.page_count - n - 1
    assert n_res >= 1
    # hojas A4 verticales (595 × 842 pt) y el número real en el pie de la última
    assert all(abs(p_.rect.width - 595.2) < 1 and abs(p_.rect.height - 841.9) < 1 for p_ in pdf)
    with Image.open(io.BytesIO(pdf[-1].get_pixmap(dpi=40).tobytes("png"))) as im:
        assert im.size[0] < im.size[1]
    # el resumen se volvió a generar con el índice corregido: «Largo» empieza tras el resumen y «Corto» tras el largo
    res = [q for q in vistos if q.get("tipo") == "resumen"][-1]
    assert [e["pagina"] for e in res["indice"]] == [1 + n_res, 1 + n_res + n]
    assert res["paginas"] == pdf.page_count


def test_pdf_de_laminas_separa_las_hojas_de_texto():
    import base64

    import fitz
    png = L.pagina_texto({"tipo": "texto", "titulo": "Largo", "celda": CELDA,
                          "secciones": [{"titulo": "A", "parrafos": ["Palabras de relleno para la prueba. " * 60] * 6}]})
    n = len(L.hojas_de(png))
    assert n >= 2
    url = "data:image/png;base64," + base64.b64encode(png).decode()
    r = TestClient(app).post("/pdf", json={"paginas": [url], "titulo": "x"})
    assert r.status_code == 200
    assert fitz.open(stream=r.content, filetype="pdf").page_count == n


def test_costo_puesto_en_planta_en_el_analisis(monkeypatch):
    """27/12/2026: la página «analisis» trae «Costo puesto en planta» EN SOLES con los montos del usuario (pago por t,
    flete por t, pago por km) y el total aproximado para la cantidad que él pone."""
    import relieve
    monkeypatch.setattr(relieve, "dem", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sin DEM")))
    visto = {}
    real = L.pagina_texto
    monkeypatch.setattr(L, "pagina_texto", lambda p: visto.setdefault("p", p) and real(p))
    costo = {"moneda": "PEN", "total": 48.5, "destino": "Depósito eólico", "km_total": 95, "toneladas": 1000, "total_cantidad": 48500,
             "partidas": [{"concepto": "Pago por tonelada", "soles_t": 15, "detalle": "S/ 15,00 por t"},
                          {"concepto": "Flete por tonelada", "soles_t": 5, "detalle": "S/ 5,00 por t"},
                          {"concepto": "Pago por km (transporte)", "soles_t": 28.5, "detalle": "95 km × S/ 0,30 por t·km"}],
             "parametros": ["pago por tonelada S/ 15,00", "cantidad 1 000 t"]}
    png = informe.analisis({"celda": CELDA, "materia": "Arena silícea", "material": "arena_silicea", "costo": costo,
                            "ruta_km": 95, "ruta_pista": 90, "ruta_trocha": 5})
    _png(png)
    sec = next(s for s in visto["p"]["secciones"] if s["titulo"] == "Costo puesto en planta")
    assert sec["tabla"]["cab"][-1] == "Soles (S/)"
    assert sec["tabla"]["filas"][-2] == ["Total por tonelada", "", "48,50"]
    assert sec["tabla"]["filas"][-1] == ["Total para 1 000 t", "", "48 500,00"]
    assert "S/ 48,50 por tonelada" in sec["parrafos"][0] and "95,0 km" in sec["parrafos"][0]
    assert "S/ 48 500,00" in sec["parrafos"][1]
    assert not any("US$" in x for x in sec["parrafos"])
    # sin costo (sin ruta) la página sale igual, sin la sección
    visto.clear()
    informe.analisis({"celda": CELDA, "materia": "Arena silícea", "material": "arena_silicea"})
    assert all(s["titulo"] != "Costo puesto en planta" for s in visto["p"]["secciones"])


def test_informe_coherente_con_la_materia_prima(monkeypatch):
    """27/12/2026, pedido del usuario: «si estoy analizando dolomita, cómo me vas a poner unidades supermaduras si eso
    es para sílice… una columna estratigráfica que no es… un gráfico de la Formación Chúlec donde analizo SOLO el Grupo
    Pucará. TEN MÁS COHERENCIA». Con dolomita en 21k3-SO y solo el Grupo Pucará: nada de supermaduras ni de vidrio,
    ranking y química de la dolomita, ninguna figura de otra unidad, ninguna columna de otra zona ni oraciones de vetas."""
    import ranking
    if not ranking.materia_celda("dolomita", "21k3-SO"):
        pytest.skip("sin el ranking de dolomita en este equipo")
    vistos = []
    monkeypatch.setattr(L, "pagina_texto", lambda q: vistos.append(q) or b"")
    la, lo = ranking._centro("21k3-SO")
    celda = {"codigo": "21k3-SO", "sur": la - 0.0625, "norte": la + 0.0625, "oeste": lo - 0.0625, "este": lo + 0.0625}
    base = {"celda": celda, "material": "dolomita", "materia": "Dolomita", "escala": "1:50 000"}
    pucara = [{"nombre": "Grupo Pucará"}]

    def textos(q):
        out = [q.get("titulo") or ""]
        for s in q["secciones"]:
            out += [s.get("titulo") or ""] + list(s.get("parrafos") or []) + list(s.get("vinetas") or [])
            out += [str(c) for f in (s.get("tabla") or {}).get("filas", []) for c in f] + [(s.get("tabla") or {}).get("nota") or ""]
            out += [im.get("pie") or "" for im in s.get("imagenes") or []]
        return " ".join(out)

    informe.antecedentes({**base, "unidades": pucara})
    ant = vistos[-1]
    txt = textos(ant).lower()
    # (el grado químico de la dolomita SÍ se llama «vidrio»: lo que no debe estar es la lectura de la sílice)
    assert "supermadur" not in txt and "para vidrio" not in txt and "sio₂ ≥ 98" not in txt
    assert any(s["titulo"] == "Posición en el ranking de dolomita" for s in ant["secciones"])
    tq = next(s["tabla"] for s in ant["secciones"] if s.get("tabla"))
    assert tq["cab"][2] == "MgO %" and "MgO ≥ 19 %" in tq["nota"]
    informe.unidades({**base, "unidades": [{"nombre": "Grupo Pucará", "clase": "C", "ha": 1238,
                                            "descripciones": [{"texto": "Calizas, brechas, dolomía y calcarenitas", "litologia": "",
                                                               "roca": "Calizas", "ha": 1238}], "libre": 61, "negociable": 0, "pasa": 5}]})
    uni = textos(vistos[-1])
    assert "Lectura para dolomita" in uni and "dolomía en la secuencia" in uni
    assert "para vidrio" not in uni.lower() and "supermadur" not in uni.lower()
    informe.figuras({**base, "unidades": pucara})
    assert all("chulec" not in (im.get("pie") or "").lower().replace("ú", "u")
               for s in vistos[-1]["secciones"] for im in s.get("imagenes") or [])
    informe.estratigrafia({**base, "unidades": pucara})
    est = vistos[-1]
    for s in est["secciones"]:
        for im in s.get("imagenes") or []:              # solo columnas que incluyan el Grupo Pucará
            assert "Pucará" in im["pie"]
    sec = next(s for s in est["secciones"] if s["titulo"] == "Estratigrafía según los boletines")
    assert not any(w in x.lower() for x in sec["vinetas"] for w in ("mineraliz", "filone", "roca caja"))
    # la sílice conserva sus antecedentes de supermaduras
    informe.antecedentes({"celda": {**celda, "codigo": "15f2-NO"}, "material": "arena_silicea"})
    assert any("supermadur" in s["titulo"].lower() for s in vistos[-1]["secciones"])
