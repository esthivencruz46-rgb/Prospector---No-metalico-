"""Ranking por estudios locales (31/12/2026): ubicación de cada mención de la búsqueda por palabras clave en su
cuadrícula, la regla «el más moderno manda en el mismo lugar», el orden y el endpoint. Sin internet ni bases locales."""
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI / "scripts"))

import ranking_local as rl  # noqa: E402
from concesion import celda  # noqa: E402


class SinCarta(rl.Carta):
    """Carta vacía (sin geologia.sqlite): no ubica unidades ni verifica cercanía."""

    def __init__(self):
        super().__init__(Path("no-existe.sqlite"))


class CartaFalsa(rl.Carta):
    """La unidad «Formación Chimú» aflora solo cerca de (-12.5, -76.5)."""

    def __init__(self):
        super().__init__(Path("no-existe.sqlite"))

    def cerca(self, host, lat, lon, km_max):
        return rl.coincide(host, "Grupo Goyllarisquizga - Formación Chimú") and abs(lat + 12.5) < 0.05 and abs(lon + 76.5) < 0.05

    def celdas_unidad(self, cod_doc, forma, host):
        return {"27k4-NO": 850.0, "27k4-NE": 120.0} if rl.coincide(host, "Formación Chimú") else {}

    def existe(self, host):
        return rl.coincide(host, "Formación Chimú")


def _h(doc, nivel="media", sitio=None, host=None, materia="silice", pagina=10, quimica=None, cita="areniscas cuarzosas blancas"):
    return {"doc": doc, "archivo": f"{doc}.pdf", "pagina": pagina, "ocr": False, "materia": materia, "terminos": ["arenisca cuarzosa"],
            "fuerza": "fuerte", "host": host, "host_fuente": "oración" if host else None, "host_tipo": "sedimentaria" if host else "sin unidad",
            "sube": ["blanca"], "baja": [], "quimica": quimica or {}, "uso": False, "metalico": False, "puntos": 3, "nivel": nivel,
            "tabla": False, "cita": cita, "lugar": None, "km": 50, "sitio": sitio}


def test_coincide_unidad_con_la_carta():
    assert rl.coincide("Grupo Pucará", "Grupo Pucará - Formación Chambará")
    assert rl.coincide("Formación Chambará", "Grupo Pucará")              # formación de un grupo sin dividir
    assert rl.coincide("Grupo Pucará", "Formación Chambará")
    assert rl.coincide("Depósitos eólicos", "Depósito eólico")
    assert not rl.coincide("Formación Chimú", "Formación Santa")
    assert not rl.coincide("Depósitos eólicos", "Depósito aluvial")
    assert not rl.coincide(None, "Formación Santa")


def test_grado_de_la_quimica_citada():
    assert rl.grado_quimica("silice", {"SiO2": 98.2, "Fe2O3": 0.1}) == "buena"
    assert rl.grado_quimica("silice", {"SiO2": 98.2, "Fe2O3": 0.6}) == "regular"     # hierro alto: no es buena
    assert rl.grado_quimica("silice", {"SiO2": 91}) == "regular"
    assert rl.grado_quimica("caliza", {"CaO": 55.1}) == "buena"
    assert rl.grado_quimica("dolomita", {"MgO": 16}) == "regular"
    assert rl.grado_quimica("feldespato_k", {"K2O": 4}) == "baja"
    assert rl.grado_quimica("silice", {"CaO": 50}) is None                         # no trae el óxido principal
    assert rl.grado_quimica("silice", {}) is None


def test_ubicacion_orden_y_el_mas_moderno_en_el_mismo_lugar():
    docs = {"A7001": {"alcance": "local (punto)", "anio": 2020},
            "50-B": {"alcance": "regional", "anio": 2018},
            "65-B": {"alcance": "regional", "anio": 2019},
            "29-SL": {"alcance": "local (área)", "anio": 2021},
            "19-B": {"alcance": "nacional", "anio": 2007}}
    geoms = {"A7001": {"punto": (-12.95, -76.30)}, "29-SL": {"forma": object()}}
    sitio = {"n": "cerro blanco", "lat": -12.51, "lon": -76.49, "en": "oración"}
    hall = [
        _h("A7001", "media"),                                                         # informe técnico: su punto
        _h("50-B", "alta", sitio=sitio),                                              # lugar nombrado (2018)
        _h("65-B", "baja", sitio={**sitio, "lat": -12.512, "en": "párrafo"}),        # mismo lugar, más reciente (2019)
        _h("19-B", "alta"),                                                           # nacional sin lugar: no entra
        _h("29-SL", "media", host="Formación Chimú"),                                 # carta local: donde aflora la unidad
        _h("50-B", "no (mineralización)", sitio=sitio),                               # mineralización: no cuenta
        _h("A7001", "alta", materia="caliza", quimica={"CaO": 55}),
    ]
    out, sin = rl.armar(hall, docs, geoms, SinCarta())
    sil = {f["codigo"]: f for f in out["arena_silicea"]}
    c_it, c_lugar = celda(-12.95, -76.30), celda(-12.51, -76.49)
    assert c_it in sil and sil[c_it]["certeza"] == "alta" and sil[c_it]["nivel"] == "media"
    assert sil[c_it]["evidencias"][0]["metodo"] == "punto de estudio del informe técnico"
    # el más moderno manda en el mismo lugar: la «alta» de 2018 queda como antecedente y vale la «baja» de 2019
    f = sil[c_lugar]
    assert f["nivel"] == "baja" and f["antecedentes"][0]["doc"] == "50-B"
    assert f["antecedentes"][0]["superada_por"]["doc"] == "65-B"
    # sin la carta no se ubica la unidad de la carta local, y lo nacional sin lugar no entra
    assert "27k4-NO" not in sil and sin["arena_silicea"] == 2
    # caliza del informe técnico con química citada buena
    cal = out["caliza"][0]
    assert cal["grado_quimica"] == "buena" and cal["k"][:2] == [0, 0]


def test_unidad_en_la_carta_local_y_lugar_lejos_de_la_unidad():
    docs = {"29-SL": {"alcance": "local (área)", "anio": 2021}, "50-B": {"alcance": "regional", "anio": 2018}}
    geoms = {"29-SL": {"forma": object()}}
    hall = [_h("29-SL", "alta", host="Formación Chimú"),
            # lugar nombrado lejos de donde la carta pone la unidad que nombra: certeza media
            _h("50-B", "alta", host="Formación Chimú", sitio={"n": "huayllay", "lat": -11.0, "lon": -76.3, "en": "oración"})]
    out, _ = rl.armar(hall, docs, geoms, CartaFalsa())
    sil = {f["codigo"]: f for f in out["arena_silicea"]}
    assert set(sil) >= {"27k4-NO", "27k4-NE", celda(-11.0, -76.3)}
    assert sil["27k4-NO"]["certeza"] == "media" and sil["27k4-NO"]["evidencias"][0]["ha"] == 850.0
    assert "la unidad aflora aquí" in sil["27k4-NO"]["evidencias"][0]["metodo"]
    assert sil[celda(-11.0, -76.3)]["certeza"] == "media"


def test_ranking_local_une_la_carta_ordena_y_responde(tmp_path, monkeypatch):
    import ranking
    filas = [
        {"codigo": "27k4-NO", "lat": -12.9, "lon": -76.4, "km_fabrica": 30, "nivel": "media", "certeza": "media", "n_docs": 1,
         "docs": ["29-SL"], "n_menciones": 1, "grado_quimica": None, "quimica": None, "unidades": [], "lugares": [],
         "k": [1, 2, 1, -1], "evidencias": [], "antecedentes": []},
        {"codigo": "26k2-SE", "lat": -12.4, "lon": -76.1, "km_fabrica": 80, "nivel": "alta", "certeza": "alta", "n_docs": 2,
         "docs": ["A7001", "65-B"], "n_menciones": 3, "grado_quimica": "buena", "quimica": None, "unidades": [], "lugares": [],
         "k": [0, 0, 0, -2], "evidencias": [], "antecedentes": [{"doc": "50-B", "pagina": 3, "superada_por": {"doc": "65-B", "anio": 2019}}]},
        {"codigo": "27k1-SO", "lat": -12.6, "lon": -76.2, "km_fabrica": 60, "nivel": "media", "certeza": "media", "n_docs": 1,
         "docs": ["A7002"], "n_menciones": 1, "grado_quimica": None, "quimica": None, "unidades": [], "lugares": [],
         "k": [1, 2, 1, -1], "evidencias": [], "antecedentes": []},
    ]
    datos = {"generado": "2026-12-31 12:00", "lectura": "2026-12-31 11:30", "radio_km": 300,
             "documentos": {"A7001": {"anio": 2020}, "65-B": {"anio": 2019}, "50-B": {"anio": 2018}, "29-SL": {}, "A7002": {}},
             "materias": {"arena_silicea": {"nombre": "Arena silícea", "celdas": filas, "sin_ubicar": 5}}}
    (tmp_path / "ranking_local.json").write_text(json.dumps(datos), encoding="utf-8")
    (tmp_path / "rutas_ranking.json").write_text(json.dumps({"celdas": {"27k1-SO": {"km_total": 70, "km_pista": 70,
                                                                                    "km_trocha": 0, "km_a_pie": 0}}}), encoding="utf-8")
    monkeypatch.setattr(ranking, "DATOS", str(tmp_path))
    monkeypatch.setattr(ranking, "_cache_loc", {"mtime": None, "datos": None})
    r = ranking.local("arena_silicea")
    # nivel primero; a igual clave, el más cerca por carretera (27k4-NO: 30 km × 1,35 = 40,5 < 70)
    assert [f["codigo"] for f in r["filas"]] == ["26k2-SE", "27k4-NO", "27k1-SO"]
    assert [f["puesto"] for f in r["filas"]] == [1, 2, 3] and r["sin_ubicar"] == 5
    assert r["filas"][2]["ruta"]["km_total"] == 70
    c = ranking.local_celda("arena_silicea", "26k2-SE")
    assert c["total"] == 3 and set(c["documentos"]) == {"A7001", "65-B", "50-B"}
    assert ranking.local("dolomita") is None and ranking.local_celda("arena_silicea", "99z9-NE") is None

    from fastapi.testclient import TestClient
    import main
    cli = TestClient(main.app)
    assert cli.get("/ranking/local", params={"materia": "arena_silicea"}).json()["filas"][0]["codigo"] == "26k2-SE"
    assert cli.get("/ranking/local", params={"materia": "dolomita"}).status_code == 404
    assert cli.get("/ranking/local/celda/27k4-NO", params={"materia": "arena_silicea"}).json()["puesto"] == 2
    assert cli.get("/ranking/local/celda/99z9-NE").status_code == 404


def test_lectura_por_palabras_sin_leyendas_autores_grillas_ni_calificativos_ajenos(monkeypatch):
    """31/12/2026: la leyenda de un mapa, los «masiva/blanca» de otra roca de la oración, los fragmentos de un aluvial,
    el apellido de un autor, las marcas de la grilla y la composición teórica de un mineral no son evidencia local."""
    import lectura_palabras as lp
    monkeypatch.setattr(lp, "lugares", lambda tp, dentro, ref: [])          # sin nomenclátor en la prueba
    texto = "\n\n".join([
        "Las lavas presentan fracturamiento ATVS-y Ki-y Lavas andesíticas masivas, lodolitas y margas silicificadas y chert "
        "blanco oscuro, a diferentes niveles se intercalan limolitas endurecidas, areniscas de grano fino y silexitas.",
        "Ye rba B uena Río Chillón La Cruz Loma Larga La Cruz Paredes Loma Larga Huatocay Paredes Orara LA BAJADA Ceniza "
        "Huatocay Ancón Hermosa Ancón Blanco Encanto Espinal Campana Miramar arena cuarzosa blanca de grano medio",
        "La Formación Chimú está constituida por areniscas cuarzosas blancas de grano medio a grueso, en bancos potentes "
        "que forman los cerros del sector.",
        "En menor porcentaje se distinguen dentro de los sedimentos aluviales fragmentos angulosos a subredondeados de "
        "areniscas o cuarcitas blancas del Grupo Yura.",
        "Q-eo Arenas de cuarzo bien seleccionadas y redondeadas, formando dunas y pampas amplias en el sector costero."])
    h, _ = lp.analizar("A9999", "A9999.pdf", [(5, texto, "texto")], {"alcance": "local (punto)", "km": 20})
    sil = {x["cita"][:12]: lp.depurar(x)["nivel"] for x in h if x["materia"] == "silice"}
    assert not any(c.startswith("Ye rba") for c in sil)                      # leyenda sin química: fuera
    assert sil["Las lavas pr"] == "baja"                                     # antes «alta» por «masivas» y «blanco»
    assert sil["La Formación"] == "alta"
    assert sil["En menor por"] == "baja"                                     # fragmentos de un aluvial = clastos
    assert sil["Q-eo Arenas "] == "alta"                                     # «arena de cuarzo» es término fuerte
    # autores, grilla del mapa y composición teórica
    assert "carpio" not in lp.sin_citas("cantera santa rosa, junin fuente: carpio & chong (2018) usos")
    assert "carpio" not in lp.sin_citas("pegmatitas (carpio et al., 2021, enlace web: https://x)")
    assert "farrat" in lp.sin_citas("descrita por stappenbeck (1929) en la hacienda farrat")
    assert "8 720 000" in lp.sin_citas("coordenadas utm (8 720 000 n, 285 000 e)")
    assert lp.es_grilla("280000 285000 290000 8695000 8700000") and not lp.es_grilla("utm 8 515 000 n y 249 000 e")
    assert lp.quimica(lp.pp("Mineral Fórmula CaO 56,2 CO2 43,8 CaO 30,4 MgO 21,7")) == {}
    assert lp.quimica(lp.pp("Muestra 25m-RNM-137 CaO 55.70 Fe2O3 0.05")) == {"CaO": 55.7, "Fe2O3": 0.05}
    assert lp.prosa("La Formación Chimú está constituida por areniscas cuarzosas blancas de grano medio a grueso.")


def test_quimica_buena_ordena_como_alta_y_etiquetas_legibles():
    docs = {"A7001": {"alcance": "local (punto)", "anio": 2020}}
    geoms = {"A7001": {"punto": (-12.95, -76.30)}}
    out, _ = rl.armar([_h("A7001", "media", quimica={"SiO2": 98.5, "Fe2O3": 0.1})], docs, geoms, SinCarta())
    f = out["arena_silicea"][0]
    assert f["nivel"] == "media" and f["grado_quimica"] == "buena" and f["k"][:2] == [0, 1]
    assert rl.etiqueta(r"\bpb\b|plomo|galena") == "plomo" and rl.etiqueta("gris clar") == "gris claro"
    assert rl.etiqueta(r"(?<!sub)redondead") == "redondeado" and rl.etiqueta(r"\bpur[oa]") == "puro"


def test_ranking_local_trae_el_area_libre(tmp_path, monkeypatch):
    import ranking
    fila = {"codigo": "27k4-NO", "lat": -12.9, "lon": -76.4, "km_fabrica": 30, "nivel": "media", "certeza": "alta",
            "n_docs": 1, "docs": ["A7001"], "n_menciones": 1, "grado_quimica": None, "quimica": None, "unidades": [],
            "lugares": [], "k": [1, 1, 2, 0, -1], "evidencias": [], "antecedentes": []}
    datos = {"documentos": {}, "materias": {"caliza": {"celdas": [fila, {**fila, "codigo": "26k2-SE"},
                                                                {**fila, "codigo": "25k1-NE"}]}}}
    (tmp_path / "ranking_local.json").write_text(json.dumps(datos), encoding="utf-8")
    (tmp_path / "censo_libres.json").write_text(json.dumps({"celdas": {"27k4-NO": {"ok": True, "util_pct_celda": 12.5,
                                                                                   "libre_pct_celda": 20.0}}}), encoding="utf-8")
    (tmp_path / "libres_materias.json").write_text(json.dumps({"dolomita|26k2-SE": {"ok": True, "util_pct": 0.4,
                                                                                    "libre_pct": 3.0}}), encoding="utf-8")
    monkeypatch.setattr(ranking, "DATOS", str(tmp_path))
    monkeypatch.setattr(ranking, "_cache_loc", {"mtime": None, "datos": None})
    monkeypatch.setattr(ranking, "_cache_libre", {"clave": None, "datos": {}})
    monkeypatch.setattr(ranking, "materia", lambda m: {"filas": []})
    r = {f["codigo"]: f for f in ranking.local("caliza")["filas"]}
    assert r["27k4-NO"]["libre"] == {"util_pct": 12.5, "libre_pct": 20.0}
    assert r["26k2-SE"]["libre"]["util_pct"] == 0.4 and r["25k1-NE"]["libre"] is None


def test_utm_un_este_no_sale_de_dentro_de_un_norte():
    """31/12/2026: «8 428 445 N» se leía además como el Este «428 445» (par falso en las 3 zonas)."""
    import evidencia_bib
    import localidad
    pares = {r for _p, _a, _o, r in localidad._pares_utm(evidencia_bib._plano_pos(
        "sus coordenadas UTM son 8 428 445 N y 352 400 E en el sector"))}
    assert pares == {"UTM 352400 E 8428445 N"}
    pares = {r for _p, _a, _o, r in localidad._pares_utm(evidencia_bib._plano_pos("Este 352400 Norte 8428445"))}
    assert pares == {"UTM 352400 E 8428445 N"}


def test_calificativo_de_su_roca_cotas_sueltas_tabla_de_varias_muestras_y_cal(monkeypatch):
    """31/12/2026, segunda revisión con los documentos nuevos: el «blancas» de las areniscas no es de las calizas; la
    leyenda de una columna con cotas no es prosa; en una tabla de varias muestras no se sabe de cuál es cada análisis;
    «cal» suelta (morteros de los egipcios) no es caliza; el «blanco lechoso… por el cuarzo» del monzogranito sigue."""
    import lectura_palabras as lp
    monkeypatch.setattr(lp, "lugares", lambda tp, dentro, ref: [])
    texto = "\n\n".join([
        "En la zona se encuentran afloramientos del Grupo Goyllarisquizga, especialmente areniscas cuarzosas blancas de "
        "la Formación Farrat, además de calizas gris claras y oscuras de la Formación Chunumayo.",
        "ait Arenisca gris oscura de grano medio Grano grueso a medio, cuarzo sucio color 941 beige 920 910 pnt "
        "Arenisca cuarzosa de grano medio a fino.",
        "Por su parte, los egipcios emplearon morteros de yeso y de cal en construcciones monumentales como la pirámide "
        "de Giza (2500 a.C.) y en Troya y Micenas se emplearon piedras unidas por arcilla para construir muros.",
        "Macroscópicamente, la roca presenta una textura gruesa, con cristales subhedrales, inequigranulares, bien "
        "desarrollados de color blanco lechoso, producto de la gran cantidad de cuarzo (figura 6).",
        "Al norte de Cerro Alto aflora una sección parcial compuesta de estratos medianos de caliza gris clara, mármoles "
        "dolomíticos grises, areniscas y calizas recristalizadas con aspecto sacaroideo (figura 2.2)."])
    h, _ = lp.analizar("A9998", "A9998.pdf", [(7, texto, "texto")], {"alcance": "local (punto)", "km": 20})
    por = {(x["materia"], x["cita"][:12]): x for x in h}
    caliza = por[("caliza", "En la zona s")]
    assert caliza["sube"] == ["gris clar"] and caliza["nivel"] == "media"          # antes «alta» por el «blancas»
    assert ("silice", "ait Arenisca") not in por                                  # leyenda de columna: fuera
    assert not any(m == "caliza" and c.startswith("Por su parte") for m, c in por)  # «cal» de un mortero
    assert por[("silice", "Macroscópica")]["nivel"] == "media"                    # el color es del cuarzo
    assert por[("dolomita", "Al norte de ")]["sube"] == []                        # «gris clara» es de la caliza
    assert lp._cotas("cotas 941 beige 920 910 pnt") == 2
    assert lp._cotas("a 9 km de Yangas, coordenadas 8 709 762 Ny 308 825 E, a 4 500 msnm (Fernández et al 2003)") == 0
    tabla = lp.pp("La Mona 23k-RNM-009 Cantera El Viejo 25m-RNM-137 Elemento % % CaO 53.58 55.70 Fe2O3 0.05 0.05")
    assert lp.quimica(tabla) == {}
    assert lp.quimica(lp.pp("La muestra tiene CaO 55,7 % y Fe2O3 0,05 %.")) == {"CaO": 55.7, "Fe2O3": 0.05}
    assert lp.quimica(lp.pp("son de baja pureza, con valores de CaO de 49.08 % y 48.62 %")) == {"CaO": 49.08}
    baja = [x for x, r in lp.MAT["caliza"]["rx_b"] if r.search(lp.pp("calizas en estratos muy delgados, de baja pureza"))]
    assert len(baja) == 2 and rl.etiqueta(baja[0]) == "estratos delgados"


def test_caliza_silicificada_queda_en_media(monkeypatch):
    """31/12/2026, decisión del usuario («las de Atocongo ponlos como media»; A6964: calizas «altamente silicificadas
    por metamorfismo termal»): la caliza silicificada no pasa de media; si lo silicificado es otra roca de la oración,
    la caliza no se topa."""
    import lectura_palabras as lp
    monkeypatch.setattr(lp, "lugares", lambda tp, dentro, ref: [])
    texto = "\n\n".join([
        "En el cerro afloran calizas de color gris clara a beige, masivas, altamente silicificadas por metamorfismo "
        "termal.",
        "En la quebrada aflora una secuencia de calizas blancas, masivas, en bancos gruesos, y encima areniscas "
        "silicificadas."])
    h, _ = lp.analizar("A9997", "A9997.pdf", [(3, texto, "texto")], {"alcance": "local (punto)", "km": 20})
    por = {(x["materia"], x["cita"][:12]): x for x in h}
    silicif = por[("caliza", "En el cerro ")]
    assert silicif["puntos"] >= 4 and silicif["nivel"] == "media"     # sin el tope sería «alta»
    otra = por[("caliza", "En la quebra")]
    assert otra["puntos"] >= 4 and otra["nivel"] == "alta"            # lo silicificado son las areniscas


def test_armar_une_las_fotos_a_sus_menciones_y_a_la_cuadricula():
    """FOTOS DE LOS ESTUDIOS LOCALES (02/01/2027): cada mención lleva las fotos de su página o de una contigua cuya
    leyenda nombra la roca, la unidad o el lugar; la cuadrícula, todas (primero las de las menciones con punto)."""
    docs = {"A7001": {"alcance": "local (punto)", "anio": 2020}, "65-B": {"alcance": "regional", "anio": 2019}}
    geoms = {"A7001": {"punto": (-12.95, -76.30)}}
    sitio = {"n": "cerro blanco", "lat": -12.51, "lon": -76.49, "en": "oración"}
    figs = {("A7001", 10): [{"imagen": "A7001_p10_foto1.jpg", "titulo": "Foto 1. Afloramiento de areniscas cuarzosas",
                             "tipo": "foto"}],
            ("65-B", 11): [{"imagen": "65-B_p11_foto2.jpg", "titulo": "Foto 2. Vista panorámica del cerro Blanco", "tipo": "foto"},
                           {"imagen": "65-B_p11_mapa.jpg", "titulo": "Figura 3. Geología del cerro Blanco", "tipo": "figura"}]}
    hall = [_h("A7001", "media"), _h("65-B", "baja", sitio=sitio, pagina=10)]
    out, _ = rl.armar(hall, docs, geoms, SinCarta(), figs)
    sil = {f["codigo"]: f for f in out["arena_silicea"]}
    f_it = sil[celda(-12.95, -76.30)]
    assert f_it["evidencias"][0]["fotos"] == ["A7001_p10_foto1.jpg"] and f_it["fotos"] == ["A7001_p10_foto1.jpg"]
    assert f_it["puntos"][0]["fotos"] == ["A7001_p10_foto1.jpg"]
    assert sil[celda(-12.51, -76.49)]["fotos"] == ["65-B_p11_foto2.jpg"]           # el mapa no es una foto del lugar
    # sin el índice de figuras: la cuadrícula con la lista vacía y las menciones sin la clave
    out, _ = rl.armar(hall, docs, geoms, SinCarta())
    f_it = {f["codigo"]: f for f in out["arena_silicea"]}[celda(-12.95, -76.30)]
    assert f_it["fotos"] == [] and "fotos" not in f_it["evidencias"][0] and "fotos" not in f_it["puntos"][0]
