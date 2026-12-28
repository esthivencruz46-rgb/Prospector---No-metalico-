"""Informe con texto que se puede copiar y opción Word (27/12/2026, pedido del usuario: «el PDF no lo puedo
seleccionar… quiero que se pueda copiar el texto y darme la opción si quiero PDF o Word»). Sin internet."""
import base64
import io
import re
import time
import zipfile

import fitz
import pytest
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image
from shapely.geometry import box

import laminas as L
from main import app

CELDA = {"codigo": "28k2-NE", "sur": -13.875, "norte": -13.75, "oeste": -76.125, "este": -76.0}
COMUN = {"celda": CELDA, "empresa": "KEDA Perú Building Materials Company", "proyecto": "Arena silícea para vidrio",
         "autor": "Geólogo de prueba", "materia": "Arena silícea", "material": "arena_silicea"}
TEXTO = {**COMUN, "tipo": "texto", "titulo": "Lectura de la carta", "capitulo": {"n": 1, "titulo": "Resultados", "sub": "1.1"},
         "fuente": "INGEMMET · ESA Copernicus",
         "secciones": [
             {"titulo": "Síntesis", "recuadro": True,
              "parrafos": ["La cuadrícula 28k2-NE tiene 1 537 ha libres de arena silícea en el depósito eólico."]},
             {"titulo": "Puntos", "vinetas": ["Química|SiO2 98,7 % en la cantera más cercana."]},
             {"titulo": "Zonas", "tabla": {"titulo": "Tabla 1. Zonas de la cuadrícula", "cab": ["Unidad", "Clase", "ha"],
                                          "filas": [["Depósito eólico", "A", "1 200"], ["Formación Pisco", "C", "600"]]}}]}
INDICE = [{"nivel": 0, "texto": "1. Resultados", "pagina": 3}, {"nivel": 1, "texto": "1.1 Lectura de la carta", "pagina": 3},
          {"nivel": 2, "texto": "Lámina 1. Descripción de las unidades geológicas", "pagina": 4}]


@pytest.fixture
def sin_internet(monkeypatch):
    """Foto satelital, exportaciones de GEOCATMIN y unidades geológicas: falsas (sin internet)."""
    def sat(o, s, e, n, ancho, alto, margen=0.2):
        return Image.new("RGBA", (ancho, alto), (226, 230, 235, 255)), L.Marco(o, s, e, n, ancho, alto, margen=margen)

    def unidades(pol, esc):
        g = box(-76.12, -13.87, -76.06, -13.76)
        return [{"etiqueta": "Q-eo", "unidad": "Depósito eólico", "lito": "Arenas", "geom": g, "inter": g, "ha": 1200.0,
                 "descripcion": "Arenas cuarzosas formando dunas, blancas a gris claras, bien clasificadas.",
                 "emin": 0.01, "emax": 0.02, "sistema": "Cuaternario", "sistema_max": "", "serie": "", "serie_max": "",
                 "piso": "", "grosor": "", "ambiente": "Eólico", "referencia": ""}]
    monkeypatch.setattr(L, "satelite", sat)
    monkeypatch.setattr(L, "_exportar", lambda *a, **k: None)
    monkeypatch.setattr(L, "_geologia_unidades", unidades)


def _paginas() -> list[dict]:
    return [{**COMUN, "tipo": "portada", "pagina": 1, "paginas": 4, "total": "01", "hoja100": "28-k"},
            {**COMUN, "tipo": "resumen", "indice": INDICE, "pagina": 2, "paginas": 4},
            {**TEXTO, "pagina": 3, "paginas": 4},
            {**COMUN, "tipo": "geologia_desc", "pagina": 4, "paginas": 4, "lamina": "01", "total": "01", "escala": "50K"}]


def _informe(formato: str) -> tuple[dict, object]:
    cl = TestClient(app)
    r = cl.post("/informe", json={"titulo": "Informe de prueba", "nombre": f"Informe_28k2-NE.{formato}", "formato": formato,
                                  "paginas": _paginas()})
    assert r.status_code == 200, r.text
    iid = r.json()["id"]
    for _ in range(240):
        st = cl.get(f"/informe/{iid}").json()
        if st["estado"] != "trabajando":
            break
        time.sleep(0.25)
    return st, cl.get(f"/informe/{iid}/pdf")


def test_pdf_del_informe_con_texto_que_se_copia(sin_internet):
    st, resp = _informe("pdf")
    assert st["estado"] == "listo" and not st["errores"], st
    assert resp.headers["content-type"] == "application/pdf"
    pdf = fitz.open(stream=resp.content, filetype="pdf")
    todo = " ".join(" ".join(p.get_text().split()) for p in pdf)
    for frase in ("1 537 ha libres de arena silícea", "Lectura de la carta", "Depósito eólico", "Formación Pisco",
                  "Química", f"Página 3 de {pdf.page_count}"):
        assert frase in todo, frase
    # el texto de las hojas de texto va VISIBLE (vector), no solo como capa oculta sobre la imagen
    assert any(t["type"] == 0 for t in pdf[2].get_texttrace())
    # tablas de Unicode limpias: origen de 2 bytes y destino UTF-16 (4 u 8 cifras; MuPDF escribía 5 y pypdf fallaba)
    tablas = 0
    for x in range(1, pdf.xref_length()):
        tipo, ref = pdf.xref_get_key(x, "ToUnicode")
        if tipo != "xref":
            continue
        tablas += 1
        cm = pdf.xref_stream(int(ref.split()[0])).decode("latin-1")
        for a, b in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", cm):
            assert len(a) == 4 and len(b) in (4, 8), (a, b)
    assert tablas >= 1
    assert pdf.metadata.get("title") == "Informe de prueba"


def test_laminas_en_pdf_con_texto_invisible_sobre_la_imagen():
    """Las láminas (mapas) siguen siendo imagen, pero llevan el texto invisible encima: se busca y se copia."""
    im = Image.new("RGB", (1200, 800), "white")
    tramos: list = []
    d = L._Lienzo(im, tramos)                     # sin «vector»: se dibuja en la imagen y queda anotado
    d.text((80, 120), "Leyenda de la lámina 28k2-NE", font=L._serif(32), fill=(20, 30, 50))
    assert tramos and tramos[0][-1] == "i"
    url = "data:image/png;base64," + base64.b64encode(L.png_con_texto([im], [tramos])).decode()
    r = TestClient(app).post("/pdf", json={"paginas": [url], "titulo": "Láminas"})
    assert r.status_code == 200
    pg = fitz.open(stream=r.content, filetype="pdf")[0]
    assert "Leyenda de la lámina 28k2-NE" in " ".join(pg.get_text().split())
    assert {t["type"] for t in pg.get_texttrace()} == {3}        # 3 = invisible


def test_informe_en_word(sin_internet):
    st, resp = _informe("docx")
    assert st["estado"] == "listo" and not st["errores"] and st["formato"] == "docx", st
    assert resp.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    doc = Document(io.BytesIO(resp.content))
    estilos = {p.style.name for p in doc.paragraphs}
    assert {"Heading 1", "Heading 2", "Heading 4", "List Bullet", "Caption"} <= estilos
    texto = " ".join(" ".join(p.text.split()) for p in doc.paragraphs)
    assert "1 537 ha libres de arena silícea" in texto
    # tabla con encabezado que se repite en cada hoja y no queda solo al pie
    zonas = next(t for t in doc.tables if t.rows[0].cells[0].text == "Unidad" and len(t.columns) == 3)
    assert zonas.rows[0]._tr.trPr.find(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tblHeader") is not None
    assert zonas.rows[0].cells[0].paragraphs[0].paragraph_format.keep_with_next
    assert any(t.rows[0].cells[0].text == "Símbolo" for t in doc.tables)        # descripción de unidades, como tabla
    assert len(doc.inline_shapes) >= 1                                           # área de estudio de la portada
    # A4 vertical para el texto y A3 apaisada para lo ancho; NUNCA A4 apaisada (Word achica las letras en el PDF)
    tam = {(round(s.page_width.cm, 1), round(s.page_height.cm, 1)) for s in doc.sections}
    assert tam <= {(21.0, 29.7), (42.0, 29.7)} and (42.0, 29.7) in tam, tam
    with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
        cuerpo = z.read("word/document.xml").decode("utf-8")
        pies = " ".join(z.read(n).decode("utf-8") for n in z.namelist() if n.startswith("word/footer"))
    assert 'TOC \\o "1-3"' in cuerpo                       # índice de Word (se actualiza al abrir)
    assert "NUMPAGES" in pies and "PAGE" in pies


def test_formato_desconocido():
    r = TestClient(app).post("/informe", json={"titulo": "x", "nombre": "x.odt", "formato": "odt",
                                               "paginas": [{"tipo": "texto", "celda": CELDA, "secciones": []}]})
    assert r.status_code == 422
