"""FUENTES DE INFORMACIÓN y boletines de PELIGROS (28/12/2026): índice de documentos de INGEMMET + biblioteca + uso.
Sin internet: un índice, una biblioteca y unos datos de uso de prueba en una carpeta temporal."""
import json

import pytest


def _poligono(o, s, e, n):
    return {"type": "Polygon", "coordinates": [[[o, s], [e, s], [e, n], [o, n], [o, s]]]}


CATALOGO = {"generado": "2026-12-28T00:00:00+00:00", "fuente": "prueba", "errores": [], "documentos": [
    {"codigo": "33-B", "serie": "B", "tipo": "Rocas y minerales industriales / recursos minerales (Serie B)", "capa": 4,
     "titulo": "Rocas y minerales industriales de la región Cajamarca", "anio": 2011, "link": "https://ejemplo/33b",
     "punto": None, "lugar": None, "autor": None, "geom": _poligono(-79, -8, -77, -6), "bbox": [-79, -8, -77, -6],
     "km2": 48000, "centro": [-7, -78], "silicea_ab_km2": 120.5, "km_fabrica": 650},
    {"codigo": "85-C", "serie": "C", "tipo": "Peligros geológicos · geodinámica (Serie C)", "capa": 8,
     "titulo": "Peligro geológico en la región Lima", "anio": 2022, "link": "https://ejemplo/85c", "punto": None,
     "lugar": None, "autor": None, "geom": _poligono(-77.5, -13.5, -76, -10), "bbox": [-77.5, -13.5, -76, -10],
     "km2": 30000, "centro": [-12, -77], "silicea_ab_km2": 10, "km_fabrica": 120},
    {"codigo": "A7173", "serie": "IT", "tipo": "Informe técnico de peligros geológicos", "capa": 15,
     "titulo": "Evaluación de peligros geológicos en el sector Cerro Candela", "anio": 2021, "link": "https://ejemplo/a7173",
     "punto": [-13.08, -76.39], "lugar": "Lima / Cañete / San Vicente De Cañete", "autor": "Equipo de prueba",
     "tema": "Movimientos en masa", "geom": None, "bbox": [-76.39, -13.08, -76.39, -13.08], "km2": None,
     "centro": [-13.08, -76.39], "celda": "27k4-NE", "silicea_ab_km2": 0, "km_fabrica": 1},
]}
BIBLIOTECA = {"documentos": [
    {"archivo": "B-033-Cajamarca.pdf", "codigo": "33-B", "titulo": "Cajamarca", "paginas": 300, "sin_texto": 2, "ocr": 5, "anio": 2011},
    {"archivo": "L-01-Pucara.pdf", "codigo": "1-L", "titulo": "Columna del Grupo Pucará en Chinchao", "paginas": 20, "anio": 2015},
    {"archivo": "B-019-Compendio.pdf", "codigo": "19-B", "titulo": "Compendio de rocas y minerales industriales", "paginas": 504},
    {"archivo": "Tesis_sin_codigo.pdf", "codigo": None, "titulo": "Tesis sin código", "paginas": 50},
]}


@pytest.fixture
def datos(tmp_path, monkeypatch):
    """Carpeta de datos de prueba: índice, foto de la biblioteca y los archivos de los que se cuenta el uso."""
    import biblioteca
    import fuentes
    (tmp_path / "fuentes_catalogo.json").write_text(json.dumps(CATALOGO), encoding="utf-8")
    (tmp_path / "fuentes_biblioteca.json").write_text(json.dumps(BIBLIOTECA), encoding="utf-8")
    escribir = lambda n, d: (tmp_path / n).write_text(json.dumps(d), encoding="utf-8")   # noqa: E731
    # sílice: 33-B es la cita en dos cuadrículas; 85-C solo las nombra
    escribir("evidencia_biblioteca.json", {"evidencias": {"k1": {"cita": {"codigo": "33-B"}, "paginas": [{"codigo": "33-B"}, {"codigo": "85-C"}]}},
                                           "celdas": {"15f2-NO": {"Fm. Chimú": "k1"}, "15f2-NE": {"Fm. Farrat": "k1"}}})
    # caliza: la MISMA cuadrícula 15f2-NO (no debe contarse dos veces)
    escribir("censo_materias.json", {"evidencias": {"e1": {"cita": {"codigo": "33-B"}, "paginas": [{"codigo": "33-B"}]}},
                                     "materias": {"caliza": {"filas": [{"codigo": "15f2-NO", "evid": "e1"}]}}})
    escribir("lugares_biblioteca.json", {"materias": {"arena_silicea": {"15f2-NO": [{"codigo": "33-B", "nombre": "cerro X"},
                                                                                    {"codigo": "33-B", "nombre": "cerro X"}]}}})
    (tmp_path / "figuras_boletines").mkdir()
    (tmp_path / "figuras_boletines" / "f1.jpg").write_bytes(b"x")
    escribir("figuras_biblioteca.json", {"figuras": [{"codigo": "33-B", "imagen": "f1.jpg"}, {"codigo": "33-B", "imagen": "f2.jpg"}]})
    escribir("columnas_biblioteca.json", {"columnas": [{"codigo": "1-L"}]})
    escribir("quimica_materias.json", {"caliza": [{"estudio": "Tabla del boletín 33-B p. 137", "fuente": ""}]})
    escribir("supermaduras.json", {"boletines": [["33-B", {}]], "quimica": [{"fuente": "Boletín 33-B"}]})
    monkeypatch.setattr(fuentes, "DATOS", tmp_path)
    monkeypatch.setattr(fuentes, "CATALOGO", tmp_path / "fuentes_catalogo.json")
    monkeypatch.setattr(fuentes, "FOTO_BIBLIOTECA", tmp_path / "fuentes_biblioteca.json")
    monkeypatch.setattr(biblioteca, "CARPETA", tmp_path / "no_existe")     # sin carpeta de PDF: se usa la foto (Render)
    fuentes._cache.clear()
    yield tmp_path
    fuentes._cache.clear()


def test_codigos_de_las_series_nuevas():
    from biblioteca import codigo_de
    assert codigo_de("A7173.pdf") == "A7173"                     # informe técnico de peligros
    assert codigo_de("SL-007-Sandia.pdf") == "7-SL"              # Serie L de INGEMMET (cartas 1:50 000)
    assert codigo_de("C-085-Peligros-Lima.pdf") == "85-C"
    assert codigo_de("H-021-Hidrogeologia.pdf") == "21-H"
    assert codigo_de("A044-Boletin.pdf") == "44-A"
    assert codigo_de("L-02-Tesis-Bombon.pdf") == "2-L"           # estudios locales del usuario
    assert codigo_de("Tesis_Cantera_Santa_Rosa_Llocllapampa_2014.pdf") is None


def test_series_y_alcance_local_o_regional():
    import fuentes
    from localidad import es_amplio
    assert [fuentes.serie_de(c) for c in ("A7173", "85-C", "7-SL", "21-H", "44-A", "33-B", "2-L", None)] == \
        ["IT", "C", "SL", "OT", "A", "B", "L", "?"]
    assert es_amplio("A7173", []) is False      # un informe técnico estudia un sector: local
    assert es_amplio("85-C", []) is True        # peligros por región: su cita necesita una localidad
    assert fuentes.departamentos_en("Rocas y minerales industriales de la región San Martín") == ["san martin"]
    assert sorted(fuentes.departamentos_en("Estudio de Junín y Pasco")) == ["junin", "pasco"]


def test_documentos_area_y_lo_que_alimenta(datos):
    import fuentes
    r = fuentes.documentos()
    por = {d["codigo"]: d for d in r["documentos"]}
    assert r["total"] == 6 and r["descargados"] == 4 and not r["biblioteca_en_vivo"]
    b = por["33-B"]
    assert b["descargado"] and b["archivo"] == "B-033-Cajamarca.pdf" and b["paginas"] == 300
    assert b["uso"] == {"cuadriculas_cita": 2, "cuadriculas_mencion": 2, "lugares": 1, "figuras": 1, "columnas": 0,
                        "quimica": 2, "supermaduras": True, "materias": ["arena_silicea", "caliza"]}
    assert por["85-C"]["uso"]["cuadriculas_cita"] == 0 and por["85-C"]["uso"]["cuadriculas_mencion"] == 2
    assert not por["85-C"]["descargado"] and por["85-C"]["area"] is None          # polígono: la app escribe sus km²
    assert por["A7173"]["area"] == "punto en Lima / Cañete / San Vicente De Cañete"
    # los de la biblioteca que no están en el índice: su área sale de evidencia_bib o del título
    assert por["1-L"]["tipo"] == "Documento de tu biblioteca" and por["1-L"]["geom"] and por["1-L"]["uso"]["columnas"] == 1
    assert por["19-B"]["nacional"] and por["19-B"]["area"] == "todo el Perú"
    assert por[None]["area"] == "sin área definida" and por[None]["serie"] == "?"
    series = {s["id"]: (s["total"], s["descargados"]) for s in r["series"]}
    assert series == {"B": (2, 2), "C": (1, 0), "IT": (1, 0), "L": (1, 1), "?": (1, 1)}


def test_por_descargar_incluye_los_de_peligros(datos):
    import biblioteca
    c = biblioteca.catalogo()
    grupos = {b["codigo"]: b["grupo"] for b in c["boletines"]}
    assert grupos == {"33-B": 1, "85-C": 4, "A7173": 4}       # 4 = peligros (Serie C e informes técnicos)
    assert c["descargados"] == 1 and c["boletines"][-1]["codigo"] == "33-B"     # los que faltan, primero
    a = next(b for b in c["boletines"] if b["codigo"] == "A7173")
    assert a["serie"] == "IT" and a["anio"] == 2021 and a["lugar"].startswith("Lima")


def test_api_fuentes(datos):
    from fastapi.testclient import TestClient
    import main
    r = TestClient(main.app).get("/fuentes")
    assert r.status_code == 200
    j = r.json()
    assert j["total"] == 6 and {s["id"] for s in j["series"]} == {"B", "C", "IT", "L", "?"} and "anti-bots" in j["nota"]


def test_capa_que_no_responde_conserva_sus_documentos(datos, monkeypatch):
    """Un corte de GEOCATMIN en una capa (aquí la 8, Serie C) no borra sus documentos del índice anterior; una capa que sí
    responde manda la versión nueva. Si no responde ninguna, el índice anterior queda intacto."""
    import fuentes
    import ranking
    monkeypatch.setattr(ranking, "_leer", lambda nombre: {})

    def todas(lid):
        if lid == 8:
            raise RuntimeError("502 Bad Gateway")
        if lid == 4:
            return [{"attributes": {"NUMERO": "33", "SERIE": "B", "TITULO": "Rocas y minerales industriales de Cajamarca"},
                     "geometry": {"rings": [[[-79, -8], [-77, -8], [-77, -6], [-79, -6], [-79, -8]]]}}], ["principal"]
        if lid == 15:
            return [{"attributes": {"CODIGO": "A7999", "TITULO": "Informe técnico nuevo"},
                     "geometry": {"x": -76.3, "y": -13.1}}], ["principal"]
        return [], ["principal"]

    monkeypatch.setattr(fuentes, "_todas", todas)
    out = fuentes.bajar_catalogo(log=lambda s: None)
    assert out["conservadas"] == [8] and out["errores"][0].startswith("capa 8")
    guardado = {d["codigo"] for d in json.loads(fuentes.CATALOGO.read_text(encoding="utf-8"))["documentos"]}
    assert guardado == {"33-B", "85-C", "A7999"}        # 85-C conservado; A7173 ya no está en la capa 15 que respondió

    antes = fuentes.CATALOGO.read_bytes()
    monkeypatch.setattr(fuentes, "_todas", lambda lid: (_ for _ in ()).throw(RuntimeError("sin respuesta")))
    out = fuentes.bajar_catalogo(log=lambda s: None)
    assert out["documentos"] == [] and fuentes.CATALOGO.read_bytes() == antes


def test_zonas_estudiadas_solo_locales_con_su_interes(datos, monkeypatch):
    """ZONAS ESTUDIADAS (31/12/2026): se pintan los documentos LOCALES (informe técnico = punto); los regionales no.
    Cada uno lleva lo que dice de las materias primas (búsqueda por palabras clave) y lo que alimenta."""
    import fuentes
    lec = {"generado": "2026-12-31 03:00", "radio_km": 300, "documentos": {"A7173": {
        "archivo": "A7173.pdf", "paginas": 30, "km": 1, "alcance": "local (punto)", "menciones": 2, "fuera": 0,
        "materias": {"silice": {"n": 2, "alta": 0, "media": 1, "baja": 1, "mineralizacion": 0, "mejor": "media",
                                "unidades": [{"unidad": "Monzogranito Huachocolpa", "tipo": "ígnea intrusiva", "nivel": "media", "pagina": 15, "n": 2}],
                                "citas": []}}}}}
    (datos / "lectura_documentos.json").write_text(json.dumps(lec), encoding="utf-8")
    monkeypatch.setattr(fuentes, "LECTURA", datos / "lectura_documentos.json")
    z = fuentes.zonas()
    cods = [x["codigo"] for x in z["zonas"]]
    assert "A7173" in cods and "33-B" not in cods and "85-C" not in cods     # 33-B y 85-C pasan de 13 000 km²
    it = next(x for x in z["zonas"] if x["codigo"] == "A7173")
    assert it["punto"] == [-13.08, -76.39] and it["geom"] is None and it["km"] is not None and it["km"] < 2
    assert it["interes"]["materias"]["silice"]["mejor"] == "media"
    assert z["lectura"]["documentos"] == 1 and "IT" in z["series"]

    from fastapi.testclient import TestClient
    import main
    r = TestClient(main.app).get("/fuentes/zonas")
    assert r.status_code == 200 and r.json()["total"] == z["total"]


def test_lectura_por_palabras_ubica_la_roca_y_su_unidad():
    """BÚSQUEDA POR PALABRAS (29/12/2026): la palabra manda (no la geología); hospedante = unidad de la oración."""
    import importlib.util
    from pathlib import Path
    ruta = Path(__file__).resolve().parents[1] / "scripts" / "lectura_palabras.py"
    spec = importlib.util.spec_from_file_location("lectura_palabras", ruta)
    lp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lp)
    texto = ("El Monzogranito Huachocolpa aflora en la quebrada. Contiene gran cantidad de cuarzo blanco lechoso y masivo.\n\n"
             "La Formación Casapalca es un conglomerado con clastos de cuarcita y rodados de caliza.")
    inv = {"alcance": "local (punto)", "km": 50}
    hall, fuera = lp.analizar("A9999", "A9999.pdf", [(15, texto, "texto")], inv)
    hall = [lp.depurar(h) for h in hall]
    sil = [h for h in hall if h["materia"] == "silice"]
    assert any(h["host"] == "Monzogranito Huachocolpa" and h["nivel"] in ("alta", "media") for h in sil)
    clastos = [h for h in hall if "clastos/rodados" in h["baja"]]
    assert clastos and all(h["nivel"] not in ("alta", "media") for h in clastos)
    r = lp.resumen([{"doc": "A9999", "archivo": "A9999.pdf", "paginas": 1, "km": 50, "alcance": "local (punto)",
                     "descartados_fuera_300km": fuera}], hall)
    assert r["A9999"]["materias"]["silice"]["mejor"] in ("alta", "media") and r["A9999"]["menciones"] == len(hall)
