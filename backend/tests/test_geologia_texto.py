"""Búsqueda de texto, capa de búsqueda e información del punto con la COPIA LOCAL de la geología (geologia_texto.py).
Sin internet: una copia chica con el mismo esquema que datos/geologia.sqlite.
Ejecutar desde backend/:  python -m pytest -q tests/test_geologia_texto.py
"""
import io
import json
import math
import sqlite3

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from shapely.geometry import box

import geologia_texto as gt
from main import app

POLIGONOS = [
    # (escala, OBJECTID, atributos, geometría)
    ("50K", 1, {"UNIDAD": "Formación Chimú", "LITOLOGIA": "Cuarcitas blancas", "LITO1": "Cuarcita",
                "DESCRIP": "Cuarcitas blancas de grano medio en bancos gruesos"}, box(-78.60, -7.90, -78.55, -7.85)),
    ("50K", 2, {"UNIDAD": "Granito Ortosa", "LITOLOGIA": "Granito con ortosa", "LITO1": "Granito",
                "DESCRIP": "Granito rosado con ortosa"}, box(-76.48, -12.97, -76.46, -12.95)),
    # tan chico que con el mapa alejado se pinta como punto
    ("50K", 3, {"UNIDAD": "Pegmatita", "LITOLOGIA": "Pegmatita", "LITO1": "Pegmatita",
                "DESCRIP": "Pegmatitas de ortosa y cuarzo"}, box(-76.3002, -12.8002, -76.2998, -12.7998)),
    ("100K", 4, {"UNIDAD": "Ki-chim", "DESCRIP": "Cuarcitas blancas", "NAME": "Ki-chim"}, box(-78.7, -8.0, -78.4, -7.7)),
]


@pytest.fixture()
def copia(tmp_path, monkeypatch):
    ruta = str(tmp_path / "geologia.sqlite")
    c = sqlite3.connect(ruta)
    c.execute("CREATE TABLE pol (id INTEGER PRIMARY KEY, escala TEXT, oid INTEGER, attrs TEXT, wkb BLOB)")
    c.execute("CREATE VIRTUAL TABLE idx USING rtree(id, minx, maxx, miny, maxy)")
    c.execute("CREATE TABLE meta (clave TEXT PRIMARY KEY, valor TEXT)")
    with c:
        for i, (esc, oid, a, geo) in enumerate(POLIGONOS, 1):
            c.execute("INSERT INTO pol VALUES (?, ?, ?, ?, ?)", (i, esc, oid, json.dumps(a, ensure_ascii=False), geo.wkb))
            x0, y0, x1, y1 = geo.bounds
            c.execute("INSERT INTO idx VALUES (?, ?, ?, ?, ?)", (i, x0, x1, y0, y1))
        c.execute("INSERT INTO meta VALUES ('completo_50K', '2026-11-22'), ('completo_100K', '2026-11-22')")
    c.close()
    monkeypatch.setattr(gt, "RUTA", ruta)
    monkeypatch.setattr(gt, "COLORES", str(tmp_path / "no_hay.json"))
    monkeypatch.setattr(gt, "CODI", str(tmp_path / "no_hay_codi.json"))
    monkeypatch.setattr(gt, "_indice", None)
    monkeypatch.setattr(gt, "_colores", None)
    monkeypatch.setattr(gt, "_codi", None)
    gt._cache_sel.clear()
    gt._cache_png.clear()
    yield ruta
    gt._cache_sel.clear()
    gt._cache_png.clear()


def _px(lon, lat, oeste, sur, este, norte, ancho, alto):
    mx = lambda x: 6378137.0 * math.radians(x)  # noqa: E731
    my = lambda y: 6378137.0 * math.log(math.tan(math.pi / 4 + math.radians(y) / 2))  # noqa: E731
    return (int((mx(lon) - mx(oeste)) / (mx(este) - mx(oeste)) * ancho),
            int((my(norte) - my(lat)) / (my(norte) - my(sur)) * alto))


def test_busqueda_sin_tildes_encuentra_con_tilde(copia):
    assert gt.listo()
    f = gt.resolver("texto:CHIMU")              # el usuario escribe «chimu»; la carta dice «Chimú»
    assert gt.hojas(f["sql50"]) == [{"hoja": "16f2", "poligonos": 1}]
    with pytest.raises(ValueError):
        gt.resolver("no-existe")


def test_ortosa_hojas_e_imagen(copia):
    f = gt.resolver("texto:ORTOSA")
    assert gt.hojas(f["sql50"]) == [{"hoja": "26k3", "poligonos": 2}]
    v = (-76.50, -13.00, -76.25, -12.75, 400, 400)
    im = Image.open(io.BytesIO(gt.imagen("texto:ORTOSA", "arena_silicea", *v))).convert("RGBA")
    assert im.size == (400, 400)
    x, y = _px(-76.47, -12.96, *v)
    assert im.getpixel((x, y))[3] == gt.ALFA["50K"]           # el granito con ortosa, relleno
    x, y = _px(-76.30, -12.80, *v)
    assert any(im.getpixel((x + dx, y + dy))[3] > 0 for dx in (-1, 0, 1) for dy in (-1, 0, 1))   # la pegmatita: punto
    x, y = _px(-76.40, -12.90, *v)
    assert im.getpixel((x, y))[3] == 0                         # fuera de los polígonos: transparente
    # la cuarcita de Chimú NO sale con el filtro «ortosa»
    lejos = Image.open(io.BytesIO(gt.imagen("texto:ORTOSA", "arena_silicea", -78.8, -8.1, -78.3, -7.6, 200, 200)))
    assert not lejos.convert("RGBA").getchannel("A").getbbox()


def test_punto_local(copia):
    r = gt.en_punto(-7.87, -78.57, "arena_silicea")
    assert r["fuente"] == "local" and r["fecha"] == "2026-11-22" and r["carta"] == "50K"
    u50, u100 = r["unidades"]
    assert (u50["escala"], u50["unidad"], u50["clase"]) == ("50K", "Formación Chimú", "B")
    assert u50["rocas"] == ["Cuarcita"] and u50["lectura"]["nivel"] in ("alta", "media", "baja", "no")
    assert (u100["escala"], u100["simbolo"]) == ("100K", "Ki-chim")
    g = gt.en_punto(-12.96, -76.47, "arena_silicea")
    assert [u["unidad"] for u in g["unidades"]] == ["Granito Ortosa"] and g["unidades"][0]["clase"] is None
    assert gt.en_punto(-10.0, -75.0, "arena_silicea")["unidades"] == []


def test_api_con_copia_local(copia):
    cli = TestClient(app)
    assert cli.get("/health").json()["geologia_texto"] is True
    assert cli.get("/geologia/hojas", params={"texto": "ortosa"}).json() == [{"hoja": "26k3", "poligonos": 2}]
    r = cli.get("/geologia/filtro/imagen", params={"f": "texto:ORTOSA", "oeste": -76.5, "sur": -13.0, "este": -76.25,
                                                    "norte": -12.75, "ancho": 300, "alto": 300})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert cli.get("/geologia/filtro/imagen", params={"f": "SELECT 1", "oeste": -76.5, "sur": -13.0, "este": -76.25,
                                                      "norte": -12.75}).status_code == 422   # nunca SQL del cliente
    p = cli.get("/geologia/punto", params={"lat": -7.87, "lon": -78.57, "material": "arena_silicea"}).json()
    assert p["fuente"] == "local" and p["unidades"][0]["unidad"] == "Formación Chimú"
    assert cli.get("/geologia/punto", params={"lat": 5.0, "lon": -75.0}).status_code == 422


def test_sin_copia_local(tmp_path, monkeypatch):
    """Sin copia (Render): la imagen da 404 (la app usa GEOCATMIN directo) y GEOCATMIN caído = 424, no 502."""
    import requests

    import geocatmin_rmi
    monkeypatch.setattr(gt, "RUTA", str(tmp_path / "no_existe.sqlite"))
    monkeypatch.setattr(gt, "_indice", None)
    cli = TestClient(app)
    assert cli.get("/health").json()["geologia_texto"] is False
    assert cli.get("/geologia/filtro/imagen", params={"f": "texto:ORTOSA", "oeste": -76.5, "sur": -13.0, "este": -76.25,
                                                      "norte": -12.75}).status_code == 404

    def caido(*a, **k):
        raise requests.ConnectionError("sin conexión")
    monkeypatch.setattr(gt.g._SES, "post", caido)
    r = cli.get("/geologia/punto", params={"lat": -12.95, "lon": -76.47})
    assert r.status_code == 424 and "GEOCATMIN" in r.json()["detail"]

    def hojas_caido(*a, **k):
        raise RuntimeError("502")
    monkeypatch.setattr(geocatmin_rmi, "hojas_por_sql", hojas_caido)
    r = cli.get("/geologia/hojas", params={"texto": "ortosa"})
    assert r.status_code == 424 and "GEOCATMIN" in r.json()["detail"]
