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
    im = Image.open(io.BytesIO(b))
    assert im.size == (L.LW, L.LH)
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
    """4 vértices = plano grande al lado; 26 = plano debajo; 80 = solo el cuadro (con «N vértices más»)."""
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
