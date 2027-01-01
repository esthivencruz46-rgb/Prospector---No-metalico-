"""TONELAJE POR SECCIONES DE UNA CONCESIÓN (31/12/2026). Sin internet: relieve sintético y carta, medidas, áreas
reservadas y vía simuladas. Casos con solución exacta (geometría armada en UTM 18 S): una capa de 200 m de ancho y
1 000 m de largo que buza 45° al este sobre terreno plano a 100 m → sección = ∫ min(100 − nivel 0, s) ds."""
import math

import numpy as np
import pytest
from pyproj import Transformer
from shapely.geometry import shape

import cubicacion as cb
import relieve

A_GEO = Transformer.from_crs(32718, 4326, always_xy=True)
A_UTM = Transformer.from_crs(4326, 32718, always_xy=True)
E0, N0 = 350000.0, 8550000.0
LARGO = 1000.0


def rect(x0, y0, x1, y1):
    xs, ys = [x0, x1, x1, x0, x0], [y0, y0, y1, y1, y0]
    lon, lat = A_GEO.transform(xs, ys)
    return {"type": "Polygon", "coordinates": [[[a, b] for a, b in zip(lon, lat)]]}


BANDA = rect(E0, N0, E0 + 200, N0 + LARGO)
CONC = {"codigo": "010000001", "nombre": "PRUEBA 1", "geometria": rect(E0 - 500, N0 - 200, E0 + 700, N0 + LARGO + 200)}
LAT_C, LON_C = A_GEO.transform(E0 + 100, N0 + 500)[::-1]
VIA = {"m": 180.0, "punto_zona": {"lat": LAT_C, "lon": LON_C}, "punto_via": {"lat": LAT_C, "lon": LON_C - 0.002},
       "via": {"fuente": "MTC", "tipo": "vecinal", "nombre": "LM-999", "superficie": "afirmado"}}


def dem_de(f):
    """relieve.dem falso: cota = f(x, y) en UTM 18 S, en la grilla de 1″ con la misma convención del real."""
    def dem(sur, oeste, norte, este):
        n0, o0 = math.ceil(norte / relieve.PX) * relieve.PX, math.floor(oeste / relieve.PX) * relieve.PX
        filas = int(round((n0 - math.floor(sur / relieve.PX) * relieve.PX) / relieve.PX))
        cols = int(round((math.ceil(este / relieve.PX) * relieve.PX - o0) / relieve.PX))
        ff, cc = np.indices((filas, cols))
        lon = o0 + (cc + 0.5) * relieve.PX
        lat = n0 - (ff + 0.5) * relieve.PX
        x, y = A_UTM.transform(lon, lat)
        return np.asarray(f(np.asarray(x), np.asarray(y)), dtype=np.float32), (n0, o0)
    return dem


def zona(unidad="Formación Prueba", geometria=BANDA, **extra):
    return {"id": 1, "unidad": unidad, "clase": "B", "escala": "50K", "geometria": geometria, "area_ha": 20.0,
            "litologia": "areniscas cuarzosas", "descripcion": "Areniscas cuarzosas blancas", "roca_dominante": "arenisca",
            **extra}


ARENISCA = {"UNIDAD": "Formación Prueba", "LITOLOGIA": "areniscas cuarzosas", "DESCRIP": "Areniscas cuarzosas blancas",
            "LITO1": "arenisca"}
MEDIDA = {"lat": LAT_C, "lon": LON_C, "rumbo": 0, "buz": 45, "dir": "", "tipo": "estrato", "unidad": "Formación Prueba"}


@pytest.fixture(autouse=True)
def simulado(monkeypatch):
    """Todo lo que iría en vivo, simulado; cada prueba cambia lo que necesita."""
    cb._CACHE.clear()
    monkeypatch.setattr(relieve, "dem", dem_de(lambda x, y: np.full_like(x, 100.0)))
    monkeypatch.setattr(cb, "_carta", lambda region, escalas: ([("50K", ARENISCA, shape(BANDA))], []))
    monkeypatch.setattr(cb, "_medidas_carta", lambda *a: ([MEDIDA], None))
    monkeypatch.setattr(cb, "_restricciones", lambda C: ([], None))
    monkeypatch.setattr(cb, "_via", lambda clave, parte: VIA)
    monkeypatch.setattr(cb, "_cota_punto", lambda lat, lon: 0.0)
    yield
    cb._CACHE.clear()


def _una_parte(r):
    assert len(r["unidades"]) == 1 and len(r["unidades"][0]["partes"]) == 1
    return r["unidades"][0], r["unidades"][0]["partes"][0]


def _area_media(p):
    """Área de las secciones interiores (las de los extremos también cortan toda la capa: es un rectángulo)."""
    return float(np.mean([s["area_m2"] for s in p["secciones"]]))


# ----------------------------------------------------------------- fórmulas
def test_formulas_de_cubicacion():
    v, f, dif = cb.volumen_entre(100, 90, 10)
    assert f == "áreas medias" and v == pytest.approx(950) and dif == pytest.approx(0.10)
    v, f, _ = cb.volumen_entre(100, 60, 10)          # difieren 40 %: todavía áreas medias
    assert f == "áreas medias" and v == pytest.approx(800)
    v, f, _ = cb.volumen_entre(100, 50, 10)          # difieren 50 %: tronco de pirámide
    assert f == "tronco de pirámide" and v == pytest.approx(10 / 3 * (150 + math.sqrt(5000)))
    v, f, _ = cb.volumen_entre(0, 120, 30)           # la punta de la capa: pirámide d·A/3
    assert f == "tronco de pirámide" and v == pytest.approx(1200)
    assert cb.volumen_entre(0, 0, 10)[0] == 0
    assert [cb.espaciado_auto(w) for w in (800, 2500, 6000)] == [25, 50, 100]
    assert [cb.cardinal(a) for a in (0, 90, 135, 225, 350)] == ["N", "E", "SE", "SO", "N"]


def test_orientacion_media_axial():
    o = cb.orientacion([{"buz": 40, "dir_az": 80}, {"buz": 50, "dir_az": 100}])
    assert o["buz"] == pytest.approx(45, abs=1.5) and o["dir_az"] == pytest.approx(90, abs=1) and o["R"] > 0.98
    assert o["rumbo"] == pytest.approx(0, abs=1) or o["rumbo"] == pytest.approx(360, abs=1)
    # capas casi verticales que «buzan» a lados opuestos = casi el mismo plano
    o = cb.orientacion([{"buz": 86, "dir_az": 90}, {"buz": 86, "dir_az": 270}])
    assert o["buz"] > 80 and o["R"] > 0.99
    # flancos de un pliegue a 60°: medidas dispersas
    o = cb.orientacion([{"buz": 60, "dir_az": 0}, {"buz": 60, "dir_az": 180}])
    assert o["R"] < cb.R_MIN
    assert cb.orientacion([]) is None


# ----------------------------------------------------------------- casos con solución exacta
def test_capa_que_buza_45_sobre_terreno_plano():
    r = cb.calcular(CONC, [zona()])
    u, p = _una_parte(r)
    assert u["tipo"] == "sedimentario" and p["estructura"]["buz"] == 45 and p["estructura"]["dir"] == "E"
    assert p["estructura"]["usada"] and p["estructura"]["origen"] == "misma unidad"
    assert p["nivel0"]["origen"] == "vía" and p["nivel0"]["cota"] == 0 and p["nivel0"]["via"]["nombre"] == "LM-999"
    assert "buzamiento" in p["piso"]
    assert _area_media(p) == pytest.approx(15000, rel=0.015)         # ∫0^100 s ds + 100 × 100
    assert p["volumen_m3"] == pytest.approx(15000 * LARGO, rel=0.015)
    assert p["dif_pct"] < 1 and p["n_secciones"] >= 4
    assert all(t["formula"] == "áreas medias" for t in p["tramos"])
    assert r["total"]["volumen_m3"] == p["volumen_m3"] and r["total"]["prohibido_m3"] == 0
    assert p["cota_min"] == 100 and p["cota_max"] == 100
    assert "tronco de pirámide" in r["formulas"] and "no reserva" in r["nota"]


def test_nivel0_mas_alto_deja_menos_volumen(monkeypatch):
    monkeypatch.setattr(cb, "_cota_punto", lambda lat, lon: 60.0)
    _, p = _una_parte(cb.calcular(CONC, [zona()]))
    assert p["nivel0"]["cota"] == 60
    assert _area_media(p) == pytest.approx(7200, rel=0.015)          # ∫0^40 s ds + 40 × 160


def test_nivel0_puesto_a_mano(monkeypatch):
    _, p = _una_parte(cb.calcular(CONC, [zona()]))
    clave = p["clave"]

    def sin_via(c, parte):
        raise AssertionError("con el nivel 0 a mano no se busca la vía de esa parte")
    monkeypatch.setattr(cb, "_via", sin_via)
    _, p2 = _una_parte(cb.calcular(CONC, [zona()], nivel0={clave: 60}))
    assert p2["nivel0"]["origen"] == "manual" and p2["nivel0"]["cota"] == 60
    assert _area_media(p2) == pytest.approx(7200, rel=0.015)


def test_nivel0_encima_de_todo_avisa(monkeypatch):
    monkeypatch.setattr(cb, "_cota_punto", lambda lat, lon: 150.0)
    _, p = _una_parte(cb.calcular(CONC, [zona()]))
    assert p["volumen_m3"] == 0 and any("por encima de toda la parte" in a for a in p["avisos"])


def test_ladera_mas_empinada_que_las_capas(monkeypatch):
    """Terreno que baja al este a 60° y capas a 45° al este: la base aflora en el borde de ABAJO de la ladera
    (el contacto del lado de abajo es el más bajo) → columna 146,4 − 0,732 s → sección = 14 640 m²."""
    monkeypatch.setattr(relieve, "dem", dem_de(lambda x, y: 2000.0 - math.tan(math.radians(60)) * (x - E0)))
    _, p = _una_parte(cb.calcular(CONC, [zona()]))
    assert _area_media(p) == pytest.approx(14640, rel=0.015)


def test_deposito_llega_hasta_su_espesor(monkeypatch):
    dep = {"UNIDAD": "Depósito eólico", "DESCRIP": "Arenas eólicas de grano medio"}
    monkeypatch.setattr(cb, "_carta", lambda region, escalas: ([("50K", dep, shape(BANDA))], []))
    u, p = _una_parte(cb.calcular(CONC, [zona("Depósito eólico", descripcion="Arenas eólicas")]))
    assert u["tipo"] == "cobertura" and u["espesor_m"] == 15 and u["espesor_origen"] == "típico del depósito"
    assert p["estructura"] is None
    assert _area_media(p) == pytest.approx(15 * 200, rel=0.04)
    # el espesor que da el usuario manda
    cb._CACHE.clear()
    u, p = _una_parte(cb.calcular(CONC, [zona("Depósito eólico")], espesor={"Depósito eólico": 8}))
    assert u["espesor_m"] == 8 and u["espesor_origen"] == "tu dato"
    assert _area_media(p) == pytest.approx(8 * 200, rel=0.04)


def test_intrusivo_toda_la_columna(monkeypatch):
    intr = {"UNIDAD": "Tonalita Prueba", "TIPO_UNIDAD": "Plutónica", "LITO1": "tonalita"}
    monkeypatch.setattr(cb, "_carta", lambda region, escalas: ([("50K", intr, shape(BANDA))], []))
    u, p = _una_parte(cb.calcular(CONC, [zona("Tonalita Prueba")]))
    assert u["tipo"] == "intrusivo" and "toda la columna" in p["piso"]
    assert _area_media(p) == pytest.approx(100 * 200, rel=0.04)


def test_sin_medidas_avisa_y_usa_toda_la_columna(monkeypatch):
    monkeypatch.setattr(cb, "_medidas_carta", lambda *a: ([], None))
    _, p = _una_parte(cb.calcular(CONC, [zona()]))
    assert p["estructura"] is None and any("Sin medidas de rumbo" in a for a in p["avisos"])
    assert _area_media(p) == pytest.approx(100 * 200, rel=0.04)


def test_medidas_de_otras_unidades(monkeypatch):
    otra = {**MEDIDA, "unidad": "Formación Vecina"}
    monkeypatch.setattr(cb, "_medidas_carta", lambda *a: ([otra], None))
    _, p = _una_parte(cb.calcular(CONC, [zona()]))
    assert p["estructura"]["origen"] == "unidades vecinas" and any("unidades vecinas" in a for a in p["avisos"])


def test_separa_lo_que_cae_en_area_prohibida(monkeypatch):
    prohibida = shape(rect(E0 + 100, N0 - 100, E0 + 400, N0 + LARGO + 100))
    monkeypatch.setattr(cb, "_restricciones", lambda C: ([{"nivel": "prohibido", "nombre": "Zona arqueológica X",
                                                            "_geom": prohibida.intersection(C)}], None))
    r = cb.calcular(CONC, [zona()])
    t = r["total"]
    assert t["areas_prohibidas"] == ["Zona arqueológica X"] and t["restringido_m3"] == 0
    assert t["prohibido_m3"] / t["volumen_m3"] == pytest.approx(10000 / 15000, abs=0.05)   # la mitad este: h = 100


def test_dos_unidades_y_separacion_pedida(monkeypatch):
    dep = {"UNIDAD": "Depósito eólico", "DESCRIP": "Arenas eólicas"}
    banda2 = rect(E0 + 300, N0, E0 + 500, N0 + LARGO)
    monkeypatch.setattr(cb, "_carta", lambda region, escalas: ([("50K", ARENISCA, shape(BANDA)),
                                                                ("50K", dep, shape(banda2))], []))
    r = cb.calcular(CONC, [zona(), zona("Depósito eólico", geometria=banda2)], espaciado=100)
    assert [u["unidad"] for u in r["unidades"]] == ["Formación Prueba", "Depósito eólico"]
    for u in r["unidades"]:
        assert u["partes"][0]["espaciado_pedido_m"] == 100 and u["partes"][0]["n_secciones"] == 11
    assert r["total"]["volumen_m3"] == sum(u["volumen_m3"] for u in r["unidades"])


# ----------------------------------------------------------------- errores
def test_errores_de_datos():
    with pytest.raises(ValueError, match="no afloran"):
        cb.calcular(CONC, [zona(geometria=rect(E0 + 5000, N0, E0 + 5200, N0 + 500))])
    with pytest.raises(ValueError, match="separación"):
        cb.calcular(CONC, [zona()], espaciado=2)
    with pytest.raises(ValueError, match="nivel 0"):
        cb.calcular(CONC, [zona()], nivel0={"x": 9000})
    with pytest.raises(ValueError, match="polígono"):
        cb.calcular({"geometria": {"type": "Point", "coordinates": [-76.4, -13.1]}}, [zona()])
    with pytest.raises(ValueError, match="Perú"):
        cb.calcular({"geometria": {"type": "Polygon", "coordinates": [[[10, 10], [10.01, 10], [10.01, 10.01], [10, 10]]]}},
                    [zona()])


def test_endpoint():
    from fastapi.testclient import TestClient

    from main import app
    c = TestClient(app)
    r = c.post("/cubicacion", json={"concesion": CONC, "zonas": [zona()]})
    assert r.status_code == 200, r.text
    assert r.json()["total"]["volumen_m3"] == pytest.approx(15000 * LARGO, rel=0.04)
    assert c.post("/cubicacion", json={"concesion": CONC, "zonas": []}).status_code == 422
    assert c.post("/cubicacion", json={"concesion": CONC, "zonas": [zona()], "espaciado": 3}).status_code == 422
    assert c.post("/cubicacion", json={"concesion": CONC, "zonas": [zona()], "espaciado": 900}).status_code == 422
