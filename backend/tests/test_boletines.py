"""Pruebas de lo que se lee de los boletines (29/11/2026): evidencia para vidrio, estratigrafía, química citada,
lugares, columnas, química cercana del ranking y la página del informe. Sin internet: la biblioteca se simula con una
base SQLite en memoria con el mismo esquema que biblioteca.py; el resto usa los archivos de backend/datos del repositorio.
Ejecutar desde backend/:  python -m pytest -q tests/test_boletines.py"""
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import evidencia_bib as ev  # noqa: E402
import ranking  # noqa: E402

# Texto real del Bol. 31-A (p. 28) resumido: la Fm. Chimú y, al lado, la Fm. Santa que «sobreyace a la formación Chimú»
TEXTO_31A = (
    "Formación Chimú\nLitológicamente, la formación Chimú consiste en una alternancia de areniscas, cuarcitas y lutitas en la "
    "parte inferior y de una potente secuencia de cuarcitas blancas de grano medio a grueso, en bancos gruesos, en la parte "
    "superior. Tiene un grosor de 600 m en el cerro Ventanilla. Edad y Correlación.- Por sus relaciones estratigráficas se ubica "
    "a la formación Chimú en el Valanginiano inferior a medio, pues yace sobre la formación Chicama del Titoniano e infrayace a "
    "la formación Santa del Valanginiano superior.\n\nFormación Santa\nConsiste en una intercalación de lutitas y calizas "
    "margosas. Sobreyace a la formación Chimú e infrayace a la formación Carhuaz, aparentemente con discordancia paralela. "
    "Una muestra de cuarcita de la formación Chimú dio SiO2 97,85 % y Fe2O3 0,21 % en el laboratorio.")


@pytest.fixture()
def biblioteca():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE boletines (archivo TEXT PRIMARY KEY, codigo TEXT)")
    c.execute('CREATE VIRTUAL TABLE paginas USING fts5(archivo UNINDEXED, pagina UNINDEXED, texto, origen UNINDEXED, '
              'tokenize = "unicode61 remove_diacritics 2")')
    c.execute("INSERT INTO boletines VALUES ('A-031.pdf', '31-A')")
    c.execute("INSERT INTO paginas VALUES ('A-031.pdf', 28, ?, 'texto')", (TEXTO_31A,))
    yield c
    c.close()


def test_nombre_clave():
    assert ev.nombre_clave("Grupo Goyllarisquizga - Formación Chimú") == "chimu"
    assert ev.nombre_clave("Formación Cercapuquio Superior") == "cercapuquio"
    assert ev.nombre_clave("Depósito eólico") is None
    assert ev.nombre_clave("Grupo Mitu - Miembro Sedimentario") == "mitu"


def test_evidencia_cita_y_quimica(biblioteca):
    e = ev.evidencia(biblioteca, "chimu", ["31-A"])
    assert e and e["n_paginas"] == 1
    assert e["cita"]["nivel"] in ("alta", "media") and e["cita"]["pagina"] == 28
    assert any(abs(q["SiO2"] - 97.85) < 0.01 and abs(q["Fe2O3"] - 0.21) < 0.01 for q in e["quimica"])
    # otro boletín que no cubre la cuadrícula: nada
    assert ev.evidencia(biblioteca, "chimu", ["99-A"]) is None


def test_estratigrafia_de_la_unidad_y_no_de_la_vecina(biblioteca):
    est = ev.evidencia(biblioteca, "chimu", ["31-A"])["estratigrafia"]
    contactos = " ".join(x["texto"] for x in est["contacto"])
    assert "yace sobre la formación Chicama" in contactos
    # «Sobreyace a la formación Chimú…» describe a la Fm. Santa: no es un contacto de la Chimú
    assert "Sobreyace a la formación Chimú" not in contactos
    assert any("600 m" in x["texto"] for x in est["espesor"])


def test_quimica_citada():
    q = ev.quimica("sio2 98,60 % fe2o3 0,18 al2o3 0,44")
    assert q == [{"SiO2": 98.6, "Fe2O3": 0.18}]
    assert ev.quimica("sio2 12,5") == []            # fuera de rango para una roca silícea


def test_celda_de_un_punto_es_la_de_su_centro():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "ubicaciones"))
    from lugares_boletines import celda
    for cod in ("15f2-SE", "27k4-NE", "28k2-NE", "12d4-NE", "29l4-SE", "26m4-NO"):
        assert celda(*ranking._centro(cod)) == cod


def test_quimica_cercana_y_grado():
    assert ranking._grado_vidrio(98.6, 0.18) == "buena"
    assert ranking._grado_vidrio(96.0, 0.5) == "regular"
    assert ranking._grado_vidrio(85.0, 0.1) == "baja"
    lat, lon = ranking._centro("15f2-SE")
    canteras = [
        {"nombre": "Lejos", "lat": lat + 1, "lon": lon, "unidad_id": "chimu", "sio2": 99.0, "fe2o3": 0.05},
        {"nombre": "Otra unidad", "lat": lat, "lon": lon, "unidad_id": "hualhuani", "sio2": 99.0, "fe2o3": 0.05},
        {"nombre": "Regular", "lat": lat + 0.05, "lon": lon, "unidad_id": "chimu", "sio2": 93.0, "fe2o3": 0.4},
        {"nombre": "Buena del grupo", "lat": lat + 0.1, "lon": lon, "unidad_id": "goyllarisquizga", "sio2": 97.0, "fe2o3": 0.2},
    ]
    q = ranking._quimica_cerca(canteras, "Grupo Goyllarisquizga - Formación Chimú", lat, lon)
    assert q["nombre"] == "Buena del grupo" and q["grado"] == "buena" and q["km"] < 30
    assert ranking._quimica_cerca(canteras, "Formación Huaylas", lat, lon) is None


def test_ranking_descripcion_trae_quimica_ruta_y_boletin():
    filas = ranking.descripcion()
    assert filas and all(k in filas[0] for k in ("quimica_cerca", "ruta", "respaldo", "boletin", "puesto"))
    orden = {"alta": 0, "media": 1, "baja": 2, "no": 3}
    niveles = [orden[f["nivel"]] for f in filas]
    assert niveles == sorted(niveles)                # la descripción de la carta sigue mandando
    # dentro del primer nivel, las de química buena cercana van primero
    prim = [f for f in filas if f["nivel"] == filas[0]["nivel"]]
    buenas = [i for i, f in enumerate(prim) if (f["quimica_cerca"] or {}).get("grado") == "buena"]
    assert buenas == list(range(len(buenas)))


def test_api_biblioteca_celda_y_columna():
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    r = c.get("/biblioteca/celda/15f2-SE", params={"unidades": "Grupo Goyllarisquizga - Formación Chimú"}).json()
    assert [p["n"] for p in r["puntos"]] == list(range(1, len(r["puntos"]) + 1))
    assert any(p["clase"] == "cantera" for p in r["puntos"])
    assert r["columnas"] and r["columnas"][0]["codigo"] == "31-A"
    img = c.get(f"/biblioteca/columna/{r['columnas'][0]['imagen']}")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert c.get("/biblioteca/columna/..%2Fmain.py").status_code == 404
    assert c.get("/biblioteca/columna/no_existe.jpg").status_code == 404


def test_informe_estratigrafia_es_png():
    import informe
    celda = {"codigo": "15f2-SE", "sur": -7.5, "oeste": -78.625, "norte": -7.375, "este": -78.5}
    png = informe.estratigrafia({"celda": celda, "unidades": [{"nombre": "Grupo Goyllarisquizga - Formación Farrat"}]})
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 50_000


def test_lugares_citados_por_materia_prima():
    """14/12/2026: lugares que citan los boletines por materia prima, con lo que interesa de cada uno."""
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    for materia in ("arena_silicea", "dolomita"):
        r = c.get("/biblioteca/lugares", params={"materia": materia})
        assert r.status_code == 200
        xs = r.json()["lugares"]
        if not xs:
            continue                        # sin datos precalculados en este equipo
        x = xs[0]
        assert {"celda", "nombre", "lat", "lon", "cita", "codigo", "pagina"} <= set(x)
        assert len({(y["celda"], y["nombre"].lower(), y["codigo"]) for y in xs}) == len(xs)   # sin repetidos
    assert c.get("/biblioteca/lugares", params={"materia": "no_existe"}).json()["lugares"] == []
    # la cuadrícula usa la materia pedida: la dolomita no trae las canteras de sílice
    pts = c.get("/biblioteca/celda/23k2-NE", params={"materia": "dolomita"}).json()["puntos"]
    # (las de sílice empiezan con «SiO₂ … · Fe₂O₃ …»; la dolomita da MgO primero y SiO₂ solo como impureza)
    assert all(not p.get("detalle", "").startswith("SiO₂") for p in pts)
    assert all(p.get("detalle", "").startswith("MgO") for p in pts if p["clase"] == "cantera")


def test_web_en_la_raiz_no_tapa_el_api():
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    assert c.get("/health").json()["status"] == "ok"
    assert c.get("/main.py").status_code == 404


def test_concesiones_cerca_fuera_del_peru():
    from fastapi.testclient import TestClient
    from main import app
    r = TestClient(app).get("/concesiones/cerca", params={"lat": 40.4, "lon": -3.7})
    assert r.status_code == 422


def test_geologia_de_concesion_suma_100(monkeypatch):
    """18/12/2026: la geología de una concesión reparte su área entre las unidades de la carta (suma ≈ 100 %)."""
    import concesion
    import concesion_geologia as cg
    from shapely.geometry import box, mapping
    pol = box(-76.10, -13.80, -76.09, -13.79)
    monkeypatch.setattr(concesion, "obtener", lambda cod: {"codigo": cod, "nombre": "PRUEBA", "estado": "titulado", "ha_total": 120,
                                                            "geometria": mapping(pol), "fuente": "prueba"})
    mitad = [box(-76.10, -13.80, -76.095, -13.79), box(-76.095, -13.80, -76.09, -13.79)]
    monkeypatch.setattr(cg, "_poligonos", lambda escala, p: ([{"a": {"UNIDAD": "Formación A", "LITOLOGIA": "Arenisca cuarzosa", "ETIQUETA": "Ki-a"}, "g": mitad[0]},
                                                               {"a": {"UNIDAD": "Depósito eólico", "LITOLOGIA": "Arena", "ETIQUETA": "Q-eo"}, "g": mitad[1]}], "prueba"))
    d = cg.composicion("X1")
    assert len(d["unidades"]) == 2
    assert abs(sum(u["pct"] for u in d["unidades"]) - 100) < 0.1
    assert abs(d["km2_total"] * 100 - d["ha_total"]) < 0.01
    assert d["escalas"] == ["50K"]


def test_concesion_por_coordenadas_utm():
    """18/12/2026: concesión dibujada con sus vértices UTM (WGS84 o PSAD56), sin consultar el catastro."""
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    v = [[376000, 8481000], [378000, 8481000], [378000, 8479000], [376000, 8479000]]
    w = c.post("/concesiones/manual", json={"nombre": "X", "zona": 18, "datum": "WGS84", "vertices": v}).json()
    p = c.post("/concesiones/manual", json={"nombre": "X", "zona": 18, "datum": "PSAD56", "vertices": v}).json()
    assert abs(w["ha_poligono"] - 400) < 1 and w["manual"] and w["celdas"]
    assert w["bbox"] != p["bbox"]                       # PSAD56 → WGS84 se corre unos cientos de metros
    assert abs(w["bbox"][0] - p["bbox"][0]) < 0.01
    assert c.post("/concesiones/manual", json={"zona": 18, "vertices": [[8481000, 376000], [1, 2], [3, 4]]}).status_code == 422
    assert c.post("/concesiones/manual", json={"zona": 18, "vertices": v[:2]}).status_code == 422


def test_estructuras_rumbo_buzamiento():
    """Rumbo y buzamiento (18/12/2026): CODI → tipo, AZIMUT = rumbo (regla de la mano derecha), sin datos de orientación
    se descarta; un recuadro demasiado grande da 422."""
    import estructuras as e
    p = e.punto({"CODI": 201, "AZIMUT": 465, "BUZAMIENTO": 45, "DIRECCION_BUZAMIENTO": "SO", "UNIDAD": "Fm. Chimú"},
                {"x": -78.7, "y": -7.3})
    assert p["tipo"] == "estrato" and p["rumbo"] == 105 and p["buz"] == 45 and p["dir"] == "SO"
    assert e.punto({"CODI": 101, "AZIMUT": 10}, {"x": -78.7, "y": -7.3}) is None          # punto litológico
    assert e.punto({"CODI": 201, "AZIMUT": None}, {"x": -78.7, "y": -7.3}) is None
    assert e.tipo_de(None, "Rumbo y buzamiento de estrato invertido") == "invertido"
    from fastapi.testclient import TestClient
    import main
    r = TestClient(main.app).get("/estructuras?sur=-8&oeste=-79&norte=-6&este=-77")
    assert r.status_code == 422


def test_distancia_fuera_del_peru():
    """GET /distancia (km por carretera y minutos del panel del punto): fuera del Perú → 422 sin llamar al ruteador."""
    from fastapi.testclient import TestClient
    import main
    assert TestClient(main.app).get("/distancia?lat1=40&lon1=-3&lat2=-13&lon2=-76").status_code == 422


def test_visor3d_valida_area():
    """POST /visor3d: un polígono más grande que el visor (> ~38 km) da 422 sin pedir el DEM."""
    from fastapi.testclient import TestClient
    import main
    g = {"type": "Polygon", "coordinates": [[[-77, -12], [-76, -12], [-76, -11], [-77, -11], [-77, -12]]]}
    assert TestClient(main.app).post("/visor3d", json={"geometria": g}).status_code == 422


def test_area_concesion_en_laminas():
    """Análisis por concesión (19/12/2026): el contorno de las láminas es el polígono y el nombre dice «concesión»;
    la página «vista3d» exige al menos una vista."""
    import laminas
    import pytest
    pol = [[-76.02, -11.29], [-76.01, -11.29], [-76.015, -11.28]]
    c = {"codigo": "C-1", "nombre": "YC018", "poligono": pol, "oeste": -76.02, "sur": -11.29, "este": -76.01, "norte": -11.28}
    assert laminas._contorno_area(c, -76.02, -11.29, -76.01, -11.28) == [tuple(p) for p in pol]
    assert len(laminas._contorno_area({"codigo": "27k4-NE"}, 0, 0, 1, 1)) == 64
    assert laminas.nombre_area(c) == "concesión YC018"
    assert laminas.nombre_area({"codigo": "27k4-NE"}) == "cuadrícula 27k4-NE"
    with pytest.raises(RuntimeError):
        laminas.vista3d_pagina({"titulo": "x", "celda": c, "vistas": []})


def test_via_cercana_fuera_del_peru():
    """GET /via_cercana (medir la distancia a la carretera): fuera del Perú → 422 sin consultar GEOCATMIN ni Valhalla."""
    from fastapi.testclient import TestClient
    import main
    assert TestClient(main.app).get("/via_cercana?lat=40&lon=-3").status_code == 422


def test_complemento100_fuera_del_peru():
    """GET /geologia/complemento100 (rocas de interés 1:100 000 donde no hay 1:50 000): fuera del Perú → 422."""
    from fastapi.testclient import TestClient
    import main
    assert TestClient(main.app).get("/geologia/complemento100?oeste=-3&sur=40&este=-2&norte=41").status_code == 422


def test_sql100_incluye_formaciones_de_interes():
    """La 1:100 000 trae UNIDAD: las formaciones de interés de una materia prima del usuario filtran también la
    capa 1:100 000 del mapa (Grupo Pucará de 19k2-NE con la dolomita, 19/12/2026)."""
    import materias_primas
    cfg, items = materias_primas.compilar({"nombre": "Prueba", "clases": {"A": ["dolomía"], "B": [], "C": []},
                                           "formaciones": ["Grupo Pucará"], "descartar": []})
    assert "UNIDAD" in cfg["sql100"] and "PUCAR" in cfg["sql100"]
    assert all(i["sql100"] for i in items if i["tipo"] == "Formación")


def test_figuras_de_la_cuadricula(tmp_path, monkeypatch):
    """Figuras y tablas de los documentos (24/12/2026): solo de la materia pedida, ubicadas en la cuadrícula o a ≤ 12 km,
    primero la de la cuadrícula; la página del informe se arma con ellas."""
    from PIL import Image
    import evidencia_bib as ev
    import informe
    import ranking
    lat, lon = ranking._centro("28k2-NE")
    carpeta = tmp_path / "figs"
    carpeta.mkdir()
    for n in ("a.jpg", "b.jpg", "c.jpg", "d.jpg"):
        Image.new("RGB", (300, 200), (200, 180, 150)).save(carpeta / n)
    figs = [
        {"codigo": "99-B", "anio": 2010, "pagina": 5, "tipo": "foto", "titulo": "Foto 1. Dunas", "imagen": "a.jpg",
         "materias": ["arena_silicea"], "unidades": [], "lugares": [{"nombre": "Pampa X", "lat": lat + 0.05, "lon": lon, "celda": "otra"}]},
        {"codigo": "99-B", "anio": 2010, "pagina": 6, "tipo": "tabla", "titulo": "Cuadro 2. Química", "imagen": "b.jpg",
         "materias": ["arena_silicea"], "unidades": [], "lugares": [{"nombre": "Cerro Y", "lat": lat, "lon": lon, "celda": "28k2-NE"}]},
        {"codigo": "99-B", "anio": 2010, "pagina": 7, "tipo": "foto", "titulo": "Foto 3. Caliza", "imagen": "c.jpg",
         "materias": ["caliza"], "unidades": [], "lugares": [{"nombre": "Cerro Y", "lat": lat, "lon": lon, "celda": "28k2-NE"}]},
        {"codigo": "99-B", "anio": 2010, "pagina": 8, "tipo": "foto", "titulo": "Foto 4. Lejos", "imagen": "d.jpg",
         "materias": ["arena_silicea"], "unidades": [], "lugares": [{"nombre": "Lejos", "lat": lat + 1, "lon": lon, "celda": "x"}]},
    ]
    monkeypatch.setattr(ev, "CARPETA_FIGURAS", carpeta)
    monkeypatch.setattr(ev, "_leer", lambda ruta, clave: figs if clave == "figuras" else None)
    monkeypatch.setitem(ev._cache2, "cob_todas", {})
    r = ev.figuras("28k2-NE", "arena_silicea", [])
    assert [f["imagen"] for f in r] == ["b.jpg", "a.jpg"]          # la de la cuadrícula primero; ni caliza ni la lejana
    assert r[0]["nivel"] == 0 and r[1]["nivel"] == 1 and 4 < r[1]["km"] < 7
    assert [f["imagen"] for f in ev.figuras("28k2-NE", "caliza", [])] == ["c.jpg"]
    png = informe.figuras({"celda": {"codigo": "28k2-NE", "sur": lat - 0.06, "norte": lat + 0.06, "oeste": lon - 0.06,
                                     "este": lon + 0.06}, "material": "arena_silicea", "unidades": [{"nombre": "Q-eo"}]})
    assert png[:4] == b"\x89PNG"


def test_el_mas_moderno_manda_solo_en_el_mismo_lugar():
    """Regla del usuario (24/12/2026): el documento más reciente reemplaza la cita de otro SOLO si las dos nombran la
    misma localidad o puntos a ≤ 2 km; si no, vale la mejor y las demás van aparte («otras_citas»)."""
    import evidencia_bib as ev

    def cita(cod, anio, nivel, nombres=(), puntos=()):
        orden = {"alta": 0, "media": 1, "baja": 2, "no": 3}[nivel]
        return {"codigo": cod, "anio": anio, "nivel": nivel, "pagina": 1, "texto": "x", "_clave": (orden, 0),
                "_s": {"nombres": list(nombres), "puntos": list(puntos)}}

    # otro lugar: vale la mejor (la antigua apta), la nueva va aparte
    c, ant, otras = ev.elegir_cita([cita("50-B", 2018, "alta", ["huamanhuasi"]), cita("65-B", 2019, "no", ["llipllinan"])])
    assert c["codigo"] == "50-B" and not ant and [o["codigo"] for o in otras] == ["65-B"]
    assert "_s" not in c and "_clave" not in c
    # misma localidad: manda la más reciente aunque sea peor
    c, ant, otras = ev.elegir_cita([cita("42-A", 1993, "alta", ["vilquechico", "cojata"]), cita("11-B", 2002, "baja", ["vilquechico"])])
    assert c["codigo"] == "11-B" and ant[0]["codigo"] == "42-A" and ant[0]["superada_por"]["codigo"] == "11-B"
    # puntos a ≤ 2 km sin nombre en común: mismo lugar; a 17 km: no
    c, ant, _ = ev.elegir_cita([cita("A", 2000, "alta", puntos=[(-12.0, -75.0)]), cita("B", 2010, "media", puntos=[(-12.01, -75.005)])])
    assert c["codigo"] == "B" and ant[0]["codigo"] == "A"
    c, ant, _ = ev.elegir_cita([cita("A", 2000, "alta", puntos=[(-12.0, -75.0)]), cita("B", 2010, "media", puntos=[(-12.15, -75.0)])])
    assert c["codigo"] == "A" and not ant
    # sin lugar nombrado o sin año: no se compara, vale la mejor
    c, ant, _ = ev.elegir_cita([cita("A", 2000, "alta"), cita("B", 2010, "no")])
    assert c["codigo"] == "A" and not ant
    c, ant, _ = ev.elegir_cita([cita("A", None, "baja", ["huancayo"]), cita("B", 2010, "media", ["huancayo"])])
    assert c["codigo"] == "B" and not ant
