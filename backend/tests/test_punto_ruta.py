"""Punto de destino de la ruta en TODAS las láminas (27/12/2026, pedido del usuario: «si pongo el punto de ruta, este
punto debe estar en todas las láminas… en la cuadrícula que estoy de petitorio o concesión»). Sin internet: la foto
satelital y el fondo de Esri se reemplazan por fondos lisos."""
import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pyproj import Transformer
from shapely.geometry import box

import informe
import laminas as L
from main import app

CELDA = {"codigo": "28k2-NE", "sur": -13.875, "norte": -13.75, "oeste": -76.125, "este": -76.0}
CAP = {"n": 1, "titulo": "Introducción y área de estudio", "sub": "1.3"}
DENTRO = {"lat": -13.81, "lon": -76.06, "nombre": "Zona elegida"}


@pytest.fixture
def sin_internet(monkeypatch):
    """Esri (internet) → fondos lisos: la foto satelital gris y el fondo de las láminas blanco."""
    def sat(o, s, e, n, ancho, alto, margen=0.2):
        return Image.new("RGBA", (ancho, alto), (226, 230, 235, 255)), L.Marco(o, s, e, n, ancho, alto, margen=margen)
    monkeypatch.setattr(L, "satelite", sat)
    monkeypatch.setattr(L, "_fondo", lambda mr, tipo: Image.new("RGBA", (mr.W, mr.H), (255, 255, 255, 255)))


def _verdes(im: Image.Image) -> int:
    return sum(1 for px in im.convert("RGB").getdata() if px == L.COLOR_PUNTO_RUTA)


def _texto(png: bytes) -> str:
    return " ".join(t[6] for _, tr in L.hojas_y_texto(png) for t in (tr or []))


def _petitorio_con_punto(punto: dict) -> dict:
    """Petitorio de 2 cuadrículas de 100 ha alrededor de DENTRO (como la ficha de coordenadas del informe)."""
    fw = Transformer.from_crs(4326, 32718, always_xy=True)
    e0, n0 = (int(v // 1000) for v in fw.transform(DENTRO["lon"], DENTRO["lat"]))
    vert = [{"este": e0 * 1000, "norte": (n0 + 1) * 1000}, {"este": (e0 + 2) * 1000, "norte": (n0 + 1) * 1000},
            {"este": (e0 + 2) * 1000, "norte": n0 * 1000}, {"este": e0 * 1000, "norte": n0 * 1000}]
    return {"celda": CELDA, "capitulo": CAP, "pagina": 6, "paginas": 30, "punto_ruta": punto, "objeto": {
        "tipo": "petitorio", "nombre": "Mi petitorio", "propio": True, "zona": 18, "vertices": vert,
        "cuadriculas": [{"e": e0, "n": n0, "libre": 80, "libreR": 0, "conc": 0}, {"e": e0 + 1, "n": n0, "libre": 90, "libreR": 0, "conc": 0}]}}


def test_punto_valido_solo_en_el_peru():
    assert L.punto_ruta({"punto_ruta": DENTRO}) == {"lat": -13.81, "lon": -76.06, "nombre": "Zona elegida"}
    assert L.punto_ruta({}) is None
    assert L.punto_ruta({"punto_ruta": {"lat": "x", "lon": -76}}) is None
    assert L.punto_ruta({"punto_ruta": {"lat": 40.4, "lon": -3.7}}) is None          # Madrid: no se dibuja
    t = L.texto_punto_ruta(L.punto_ruta({"punto_ruta": DENTRO}), 18)
    e, n = Transformer.from_crs(4326, 32718, always_xy=True).transform(DENTRO["lon"], DENTRO["lat"])
    assert t == f"Punto de destino de la ruta · {round(e)} E · {round(n)} N (UTM 18 S)"      # sin separador de miles


def test_lamina_de_mapa_con_el_punto_y_su_leyenda(sin_internet):
    sin = L.generar({"tipo": "geologia", "celda": CELDA})
    con = L.generar({"tipo": "geologia", "celda": CELDA, "punto_ruta": DENTRO})
    assert _verdes(Image.open(io.BytesIO(sin))) == 0
    assert _verdes(Image.open(io.BytesIO(con))) > 300                       # en el mapa y en la leyenda
    assert "Punto de destino de la ruta" in _texto(con) and "Punto de destino" not in _texto(sin)
    # fuera del marco del mapa (Cañete, a ~100 km) no se dibuja ni va a la leyenda
    lejos = L.generar({"tipo": "geologia", "celda": CELDA, "punto_ruta": {"lat": -13.0808, "lon": -76.3877}})
    assert _verdes(Image.open(io.BytesIO(lejos))) == 0 and "Punto de destino" not in _texto(lejos)


def test_lamina_de_ruta_no_lo_repite(sin_internet):
    """En la lámina de ruta el destino ya es la «B»: no se agrega el punto verde."""
    ruta = {"origen": {"lat": -13.80, "lon": -76.05, "nombre": "Inicio"}, "destino": {**DENTRO},
            "bloques": [{"tipo": "pista", "km": 1.6, "vias": ["PE-1S"],
                         "geometria": {"type": "LineString", "coordinates": [[-76.05, -13.80], [-76.06, -13.81]]}}],
            "km_total": 1.6, "km_linea_recta": 1.5}
    png = L.generar({"tipo": "ruta", "celda": CELDA, "ruta": ruta, "punto_ruta": DENTRO})
    assert _verdes(Image.open(io.BytesIO(png))) == 0


def test_endpoint_lamina_recibe_el_punto(sin_internet):
    """`punto_ruta` está declarado en PeticionLamina (pydantic descarta los campos no declarados)."""
    r = TestClient(app).post("/lamina", json={"tipo": "geologia", "celda": CELDA, "punto_ruta": DENTRO})
    assert r.status_code == 200 and _verdes(Image.open(io.BytesIO(r.content))) > 300


def test_ficha_de_coordenadas_dice_si_el_punto_esta_dentro(sin_internet, monkeypatch):
    vistas = []
    monkeypatch.setattr(L, "pagina_texto", lambda q: vistas.append(q) or b"")
    informe.coordenadas(_petitorio_con_punto(DENTRO))
    secc = vistas[-1]["secciones"]
    fila = dict(map(tuple, secc[0]["datos"]))["Punto de destino de la ruta"]
    assert "dentro del petitorio" in fila and "E ·" in fila and "-13.810000, -76.060000" in fila
    plano = secc[1]["imagenes"][0]
    assert _verdes(plano["img"]) > 100 and "punto verde = destino de la ruta" in plano["pie"]
    # a ~1,6 km: fuera, con la distancia al borde (y el plano se agranda para mostrarlo)
    informe.coordenadas(_petitorio_con_punto({"lat": -13.79, "lon": -76.075}))
    secc = vistas[-1]["secciones"]
    fila = dict(map(tuple, secc[0]["datos"]))["Punto de destino de la ruta"]
    assert "fuera, a " in fila and "del borde" in fila
    assert _verdes(secc[1]["imagenes"][0]["img"]) > 100
    # sin punto: ni fila ni mención
    informe.coordenadas(_petitorio_con_punto(None))
    secc = vistas[-1]["secciones"]
    assert "Punto de destino de la ruta" not in dict(map(tuple, secc[0]["datos"]))
    assert "punto verde" not in secc[1]["imagenes"][0]["pie"]


def test_portada_con_el_punto(sin_internet):
    with L.captura() as cap:
        informe.portada({"celda": CELDA, "materia": "Arena silícea", "punto_ruta": DENTRO})
    assert "punto de destino de la ruta en verde" in cap[0]["pie"] and _verdes(cap[0]["imagen"]) > 100
    with L.captura() as cap:
        informe.portada({"celda": CELDA, "materia": "Arena silícea"})
    assert "destino de la ruta" not in cap[0]["pie"] and _verdes(cap[0]["imagen"]) == 0


def test_plano_social_con_el_punto(sin_internet):
    pol = box(CELDA["oeste"], CELDA["sur"], CELDA["este"], CELDA["norte"])
    img, puesto = informe._plano_social(pol, [], [], 900, 600, L.punto_ruta({"punto_ruta": DENTRO}))
    assert puesto and _verdes(img) > 100
    img, puesto = informe._plano_social(pol, [], [], 900, 600, None)
    assert not puesto and _verdes(img) == 0


def test_vista3d_con_el_punto_en_la_leyenda():
    """La app dibuja el poste verde en las vistas 3D; la lámina pone el punto en la leyenda (forma «punto»)."""
    buf = io.BytesIO()
    Image.new("RGB", (400, 240), (200, 210, 220)).save(buf, "PNG")
    vista = {"png": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(), "titulo": "Desde el SO"}
    png = L.vista3d_pagina({"titulo": "Vista 3D", "celda": CELDA, "vistas": [vista],
                            "leyenda": [{"color": "#047857", "forma": "punto", "texto": "Punto de destino de la ruta (poste verde)"}]})
    assert _verdes(Image.open(io.BytesIO(png))) > 100 and "poste verde" in _texto(png)
