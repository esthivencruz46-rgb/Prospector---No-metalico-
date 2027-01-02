"""RECORRIDO DE CAMPO (02/01/2027, pedido del usuario: botón de inicio y fin, fotos y videos georreferenciados con la
brújula, video y lámina aparte; «en los lugares no habrá señal»). Sin internet: el fondo satelital de Esri se reemplaza
por uno liso. Los datos son de prueba (un camino inventado cerca de la planta)."""
import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import laminas as L
import recorrido as R

T0 = 1_767_362_400_000          # 02/01/2026 09:00 (hora del Perú) en ms


def _jpeg(color=(120, 160, 90), tam=(640, 480)) -> str:
    b = io.BytesIO()
    Image.new("RGB", tam, color).save(b, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def _recorrido(con_img=True) -> dict:
    # dos tramos (una pausa en medio) hacia el sureste, ~1 km cada uno; la altitud sube 60 m y baja 20 m con ruido
    t1 = [[-76.3877 + 0.001 * i, -13.0808 - 0.0005 * i, T0 + 60_000 * i, 100 + 6 * i + (1.5 if i % 2 else -1.5), 5]
          for i in range(11)]
    t2 = [[-76.3767 + 0.001 * i, -13.0858 - 0.0005 * i, T0 + 900_000 + 60_000 * i, 160 - 2 * i, 8] for i in range(11)]
    return {
        "nombre": "Prueba quebrada", "nota": "Camino de prueba", "inicio": T0, "fin": T0 + 900_000 + 600_000,
        "pausa_seg": 240, "tramos": [t1, t2, [[-3.7, 40.4, T0, 600, 5]]],       # el último (Madrid) se descarta
        "marcas": [
            {"n": 1, "tipo": "foto", "lat": -13.0818, "lon": -76.3857, "t": T0 + 120_000, "alt": 112, "prec": 4,
             "rumbo": 135.4, "nota": "Afloramiento de arenisca", "img": _jpeg() if con_img else None},
            {"n": 2, "tipo": "foto", "lat": -13.08181, "lon": -76.38571, "t": T0 + 130_000, "alt": 112, "prec": 4,
             "rumbo": 300, "img": _jpeg((200, 180, 150)) if con_img else None},
            {"n": 3, "tipo": "video", "lat": -13.0878, "lon": -76.3727, "t": T0 + 1_140_000, "alt": 152, "prec": 7,
             "rumbo": None, "dur": 12, "img": _jpeg((90, 90, 160)) if con_img else None},
            {"n": 4, "tipo": "foto", "lat": 40.4, "lon": -3.7},                  # fuera del Perú: no entra
        ],
    }


@pytest.fixture
def sin_internet(monkeypatch):
    monkeypatch.setattr(L, "_fondo", lambda mr, tipo: Image.new("RGBA", (mr.W, mr.H), (255, 255, 255, 255)))


def _texto(png: bytes) -> str:
    # el PDF escribe el espacio duro (NBSP) como espacio
    return " ".join(t[6] for _, tr in L.hojas_y_texto(png) for t in (tr or [])).replace("\xa0", " ")


def test_validar_solo_el_peru_y_rechaza_vacios():
    r = R.validar(_recorrido())
    assert len(r["tramos"]) == 2 and [len(t) for t in r["tramos"]] == [11, 11]
    assert [m["n"] for m in r["marcas"]] == [1, 2, 3]
    assert r["marcas"][0]["rumbo"] == pytest.approx(135.4) and r["marcas"][2]["rumbo"] is None
    assert R.validar(r)["marcas"][0]["lat"] == -13.0818                    # validar dos veces no cambia nada
    with pytest.raises(ValueError):
        R.validar({"tramos": [[[-3.7, 40.4, T0, 600, 5]]], "marcas": []})
    with pytest.raises(ValueError):
        R.validar(None)


def test_estadisticas_distancia_tiempo_y_desnivel():
    e = R.estadisticas(R.validar(_recorrido()))
    assert 2.1 < e["km"] < 2.5                                # dos tramos de ~1,2 km; la pausa no suma distancia
    assert e["total_seg"] == 1500 and e["pausa_seg"] == 240 and e["grabado_seg"] == 1260
    assert e["alt_min"] < 100 and e["alt_max"] == 160
    assert 50 <= e["sube"] <= 70 and 10 <= e["baja"] <= 35     # el ruido de ±1,5 m no cuenta como desnivel
    assert e["fotos"] == 2 and e["videos"] == 1 and e["n_puntos"] == 22
    assert R.cardinal(0) == "N" and R.cardinal(135.4) == "SE" and R.cardinal(350) == "N" and R.cardinal(292) == "ONO"


def test_lamina_del_recorrido(sin_internet):
    png = L.generar({"tipo": "recorrido", "titulo": "Recorrido de campo · Prueba quebrada", "recorrido": _recorrido(),
                     "autor": "Geólogo", "fuente": "GPS del celular · Esri World Imagery", "lamina": "01", "total": "01"})
    im = Image.open(io.BytesIO(png))
    assert im.size == (L.LW, L.LH)
    t = _texto(png)
    for frase in ("RECORRIDO DE CAMPO", "Recorrido grabado con el GPS del celular", "Tramo sin grabar (pausa)",
                  "Inicio del recorrido", "Fin del recorrido", "Distancia recorrida", "N.º 1 · Foto", "rumbo 135° SE", "sin brújula",
                  "Afloramiento de arenisca", "UTM 18", "Video N.º"):
        assert frase in t, frase
    # el camino rosado y las marcas azul (foto) y violeta (video) están dibujados
    colores = set(im.convert("RGB").getdata())
    assert R.COLOR_TRAZO in colores and R.COLOR_FOTO in colores and R.COLOR_VIDEO in colores


def test_hojas_de_fotos_con_coordenadas_y_numero(sin_internet):
    png = R.fotos_paginas({"tipo": "recorrido_fotos", "recorrido": _recorrido(), "autor": "Geólogo"})
    hojas = L.hojas_y_texto(png)
    assert hojas and all(h.size == (L.PW, L.PH) for h, _ in hojas)
    t = _texto(png)
    for frase in ("REGISTRO DE RECORRIDO DE CAMPO", "Fotos y videos georreferenciados", "Latitud, longitud",
                  "-13.08180, -76.38570", "Hoja 1 de", "norte MAGNÉTICO", "(fotograma)"):
        assert frase in t, frase
    assert "Madrid" not in t and "40.40000" not in t


def test_endpoints_lamina_y_pdf(sin_internet):
    from main import app
    cli = TestClient(app)
    r = cli.post("/lamina", json={"tipo": "recorrido", "recorrido": {"tramos": [[[-3.7, 40.4, T0, 600, 5]]]}})
    assert r.status_code == 422 and "Perú" in r.json()["detail"]
    r1 = cli.post("/lamina", json={"tipo": "recorrido", "titulo": "Recorrido", "recorrido": _recorrido(False)})
    r2 = cli.post("/lamina", json={"tipo": "recorrido_fotos", "recorrido": _recorrido()})
    assert r1.status_code == 200 and r2.status_code == 200
    urls = ["data:image/png;base64," + base64.b64encode(x.content).decode() for x in (r1, r2)]
    pdf = cli.post("/pdf", json={"paginas": urls, "titulo": "Recorrido"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
