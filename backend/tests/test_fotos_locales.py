"""Fotos de los estudios locales (02/01/2027, pedido del usuario: «no me muestras imágenes de las zonas locales; quiero
que también muestres»): qué leyenda es una foto del lugar, su unión con la mención (misma página o contigua), el ranking
y la cuadrícula con sus fotos y la cámara del mapa. Sin internet ni bases locales."""
import json
import sys
from pathlib import Path

from PIL import Image

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI / "scripts"))
sys.path.insert(0, str(AQUI / "scripts" / "ubicaciones"))

import figuras_boletines as fb  # noqa: E402
import ranking_local as rl  # noqa: E402

P = fb.lb.plano


def _encaja(ley, mat, unidad=None, lugar=None):
    claves = tuple(sorted(fb.claves_unidad(unidad))) if unidad else ()
    return fb.encaja(P(ley), mat, claves, lugar)


def test_que_leyenda_es_una_foto_del_lugar():
    # mapas y gráficos aunque la leyenda diga «Figura» y no «Mapa»
    for ley, tipo in [
        ("Figura 1: Susceptibilidad por movimientos en masa del sector de Retamayoc, Comunidad Campesina San Francisco "
         "de Huacho y alrededores.", "mapa"),
        ("Figura 2. Geología del sector Lomo de Corvina y alrededores (tomado de Palacios et al., 1992).", "mapa"),
        ("Figura 3. Lomo de Corvina en referencia a los cerros bajos, en imágenes de Google Earth.", "mapa"),
        ("Figura 3.81 Distribución espacial de los prospectos de caliza (zona Cullhuas)", "mapa"),
        ("Figura 3.14 Clasificación de pureza de las calizas. Cordillera Occidental, sector central", "grafico"),
        ("Figura 2.7 Perfiles de los elementos traza y de tierras raras para las rocas del Grupo Mitu.", "grafico"),
        ("Figura 5: Unidades geológicas los sectores Ahuaruchayocc y Arroyo Negro (Fuente INGEMMET)", "mapa"),
        ("Figura 114 Principales países proveedores de mármol, año 2006", "grafico"),
    ]:
        assert fb.tipo_de("figura", P(ley)) == tipo, ley
        assert fb.no_es_foto(P(ley)), ley
    assert fb.tipo_de("figura", P("Figura 2.14 Afloramiento de la Formación Vivian en el cuadrángulo de Canaire (25ñ).")) == "foto"
    assert not fb.no_es_foto(P("Fotografía 4. Vista panorámica de las unidades geológicas del sector"))
    # de internet o de otro país, fósiles y una fotomicrografía sola: no son fotos del lugar
    assert _encaja("Fotografía 34 Dolomita de Prodomasa – Malaga, España Fuente: https://www.prodomasa.com", "dolomita") is None
    assert _encaja("Fotografía 2.17 Registros de microfósiles en las limoarcillas intercaladas con areniscas cuarzosas",
                   "arena_silicea") is None
    assert _encaja("Figura 2.24 Fotomicrografías del Plutón Querobamba. Nicoles cruzados.", "feldespato_k",
                   "Plutón Querobamba") is None
    # la lámina con la vista del afloramiento además de la fotomicrografía sí; «calizas fosilíferas» es la roca
    assert _encaja("Figura 2.32 A) vista O-E de afloramientos de Tupicocha; C) fotomicrografía de la muestra.",
                   "feldespato_k", lugar="tupicocha") == "lugar"
    assert _encaja("Fotografía 3.18 Afloramiento de calizas fosilíferas de la Formación Jumasha", "caliza") == "roca"
    # por el lugar: con una palabra de geología ENTERA («Comunidad» no es «unidad») y sin obras ni asentamientos
    assert _encaja("Vista panorámica del cerro Huanchurina", "arena_silicea", lugar="huanchurina") == "lugar"
    assert _encaja("Vista de la Comunidad Campesina San Francisco de Huacho", "caliza", lugar="san francisco de huacho") is None
    assert _encaja("Foto 1. Vista panorámica de los AA.HH. ubicados en una ladera de Lomo de Corvina.", "arena_silicea",
                   lugar="lomo de corvina") is None
    assert _encaja("Figura 2.36 Campamento abandonado de la mina Cercapuquio, vista al sur", "feldespato_na",
                   lugar="cercapuquio") is None
    # un depósito cuaternario no es la roca del feldespato
    assert _encaja("Foto 7. Depósito aluvial conformado por bolones y gravas, en la quebrada Picamarán.", "feldespato_na",
                   lugar="quebrada picamaran") is None
    # por la unidad: el nombre común solo con su prefijo («Comunidad Santa Rosa» no es la Fm. Santa)
    assert _encaja("Afloramiento de la Formación Chicama, miembro Cabracancha", "arena_silicea", "Formación Chicama") == "unidad"
    assert _encaja("Vista de la Comunidad Santa Rosa y sus chacras", "caliza", "Formación Santa") is None
    assert _encaja("Calizas de la Formación Chambará en la ladera sur del cerro Puncomachay.", "dolomita",
                   "Formación Chambará") == "unidad"
    assert _encaja("Depósitos eólicos cubriendo la ladera", "arena_silicea", "Depósito eólico") == "unidad"
    # una foto que solo muestra otra roca no es de la unidad aunque la nombre
    assert _encaja("Calizas de la Formación Chimú", "arena_silicea", "Formación Chimú") is None
    # las unidades de una leyenda y las entradas de un índice de figuras
    assert fb.lb.unidades_en(P("Comunidad Campesina X; información de campo; Formación Chimú")) == ["chimu"]
    assert fb.RE_INDICE_LINEA.search("Figura 2.3 Afloramiento de calizas ............ 96")


def test_fotos_de_la_mencion_en_su_pagina_o_en_una_contigua():
    def fig(img, pag, titulo, tipo="foto"):
        return {"imagen": img, "titulo": titulo, "tipo": tipo, "codigo": "A7001", "pagina": pag}
    figs = {("A7001", 10): [fig("p10_mapa.jpg", 10, "Figura 2. Susceptibilidad por movimientos en masa del sector", "figura"),
                            fig("p10_roca.jpg", 10, "Foto 1. Afloramiento de areniscas cuarzosas blancas")],
            ("A7001", 11): [fig("p11_unidad.jpg", 11, "Foto 3. Vista panorámica donde aflora la Formación Chimú"),
                            fig("p11_micro.jpg", 11, "Foto 4. Fotomicrografía en nicoles cruzados de la arenisca cuarzosa"),
                            fig("p11_dano.jpg", 11, "Foto 5. Vivienda afectada por el huaico en el cerro Huanchurina")],
            ("A7001", 9): [fig("p9_lugar.jpg", 9, "Foto 2. Vista del cerro Huanchurina")],
            ("A7001", 13): [fig("p13_lejos.jpg", 13, "Foto 6. Areniscas cuarzosas de la Formación Chimú")]}
    h = {"doc": "A7001", "pagina": 10, "host": "Grupo Goyllarisquizga - Formación Chimú", "sitio": {"n": "huanchurina"}}
    # por la roca → por la unidad → por el lugar; ni el mapa, ni la fotomicrografía sola, ni la de daños, ni la de p. 13
    assert rl.fotos_mencion(figs, "arena_silicea", h) == ["p10_roca.jpg", "p11_unidad.jpg", "p9_lugar.jpg"]
    # otra materia prima: la leyenda de areniscas no es de la caliza
    assert rl.fotos_mencion(figs, "caliza", {**h, "host": None}) == ["p9_lugar.jpg"]
    # como máximo 4 por mención; sin índice de figuras, ninguna
    muchas = {("A7001", 10): [fig(f"r{i}.jpg", 10, "Areniscas cuarzosas en bancos") for i in range(7)]}
    assert len(rl.fotos_mencion(muchas, "arena_silicea", h)) == rl.MAX_FOTOS_MENCION == 4
    assert rl.fotos_mencion({}, "arena_silicea", h) == []


def _datos_con_fotos(tmp_path):
    """ranking_local.json + figuras_biblioteca.json + dos JPG publicados (la tercera figura no tiene JPG: no se sube)."""
    (tmp_path / "figuras_boletines").mkdir()
    for n in ("A7001_p10_foto1.jpg", "A7001_p11_foto2.jpg"):
        Image.new("RGB", (40, 30), (200, 190, 170)).save(tmp_path / "figuras_boletines" / n)
    figs = [{"imagen": n, "titulo": f"Foto {i}. Afloramiento de areniscas cuarzosas", "tipo": "foto", "codigo": "A7001",
             "anio": 2020, "pagina": p, "archivo": "A7001.pdf", "ancho": 40, "alto": 30, "ocr": i == 1}
            for i, (n, p) in enumerate([("A7001_p10_foto1.jpg", 10), ("A7001_p11_foto2.jpg", 11), ("A7001_p12_otra.jpg", 12)], 1)]
    (tmp_path / "figuras_biblioteca.json").write_text(json.dumps({"figuras": figs}), encoding="utf-8")
    fila = {"codigo": "27k4-NO", "lat": -12.9, "lon": -76.4, "km_fabrica": 30, "nivel": "media", "certeza": "alta",
            "n_docs": 1, "docs": ["A7001"], "n_menciones": 1, "grado_quimica": None, "quimica": None, "unidades": [],
            "lugares": [], "k": [1, 1, 2, 0, -1], "antecedentes": [],
            "evidencias": [{"doc": "A7001", "pagina": 10, "fotos": ["A7001_p10_foto1.jpg"]}],
            "puntos": [{"doc": "A7001", "pagina": 10, "lat": -12.9, "lon": -76.4,
                        "fotos": ["A7001_p10_foto1.jpg", "A7001_p12_otra.jpg"]}],
            "fotos": ["A7001_p12_otra.jpg", "A7001_p10_foto1.jpg", "A7001_p11_foto2.jpg"]}
    datos = {"documentos": {"A7001": {"anio": 2020}},
             "materias": {"arena_silicea": {"celdas": [fila, {**fila, "codigo": "26k2-SE", "fotos": []}]}}}
    (tmp_path / "ranking_local.json").write_text(json.dumps(datos), encoding="utf-8")


def test_ranking_y_cuadricula_con_sus_fotos(tmp_path, monkeypatch):
    import ranking
    _datos_con_fotos(tmp_path)
    monkeypatch.setattr(ranking, "DATOS", str(tmp_path))
    monkeypatch.setattr(ranking, "_cache_loc", {"mtime": None, "datos": None})
    monkeypatch.setattr(ranking, "_cache_libre", {"clave": None, "datos": {}})
    monkeypatch.setattr(ranking, "_cache_figs", {"clave": None, "info": {}, "pub": set()})
    monkeypatch.setattr(ranking, "materia", lambda m: {"filas": []})
    r = {f["codigo"]: f for f in ranking.local("arena_silicea")["filas"]}
    # la lista lleva cuántas fotos PUBLICADAS hay y la primera (miniatura); ni el detalle ni los puntos
    assert r["27k4-NO"]["n_fotos"] == 2 and r["27k4-NO"]["foto"] == "A7001_p10_foto1.jpg"
    assert "fotos" not in r["27k4-NO"] and "puntos" not in r["27k4-NO"]
    assert r["26k2-SE"]["n_fotos"] == 0 and r["26k2-SE"]["foto"] is None
    # la cuadrícula trae el detalle (leyenda, documento, año, página, si se leyó de imagen)
    c = ranking.local_celda("arena_silicea", "27k4-NO")
    assert [x["imagen"] for x in c["fotos"]] == ["A7001_p10_foto1.jpg", "A7001_p11_foto2.jpg"]
    f1 = c["fotos"][0]
    assert f1["titulo"].startswith("Foto 1.") and (f1["doc"], f1["anio"], f1["pagina"], f1["ocr"]) == ("A7001", 2020, 10, True)
    assert ranking.fotos_locales(["A7001_p12_otra.jpg", "no-existe.jpg", "A7001_p11_foto2.jpg"])[0]["imagen"] == "A7001_p11_foto2.jpg"

    from fastapi.testclient import TestClient
    import main
    cl = TestClient(main.app)
    assert cl.get("/ranking/local", params={"materia": "arena_silicea"}).json()["filas"][0]["n_fotos"] == 2
    j = cl.get("/ranking/local/celda/27k4-NO", params={"materia": "arena_silicea"}).json()
    assert [x["imagen"] for x in j["fotos"]] == ["A7001_p10_foto1.jpg", "A7001_p11_foto2.jpg"]


def test_fotos_en_el_mapa_de_los_estudios_locales(tmp_path, monkeypatch):
    """Una foto sin lugar propio va en el punto de su mención (la cámara del mapa); una con lugar propio, en su lugar
    una sola vez, con la materia prima de la mención sumada."""
    import evidencia_bib as ev
    import ranking
    from fastapi.testclient import TestClient
    import main
    for n in ("A7001_p10_foto1.jpg", "65-B_p5_foto2.jpg"):
        Image.new("RGB", (40, 30)).save(tmp_path / n)
    figs = [{"imagen": "A7001_p10_foto1.jpg", "titulo": "Foto 1. Afloramiento de areniscas cuarzosas", "tipo": "foto",
             "codigo": "A7001", "anio": 2020, "pagina": 10, "materias": ["arena_silicea"], "lugares": []},
            {"imagen": "65-B_p5_foto2.jpg", "titulo": "Foto 2. Calizas del cerro Blanco", "tipo": "foto", "codigo": "65-B",
             "anio": 2019, "pagina": 5, "materias": ["caliza"],
             "lugares": [{"nombre": "Cerro Blanco", "lat": -12.51, "lon": -76.49, "celda": "26k3-SE"}]}]
    monkeypatch.setattr(ev, "CARPETA_FIGURAS", tmp_path)
    leer = ev._leer
    monkeypatch.setattr(ev, "_leer", lambda ruta, clave: figs if clave == "figuras" else leer(ruta, clave))
    loc = {"materias": {
        "arena_silicea": {"celdas": [{"codigo": "27k4-NO", "puntos": [
            {"doc": "A7001", "pagina": 10, "lat": -12.95, "lon": -76.3, "metodo": "punto de estudio del informe técnico",
             "fotos": ["A7001_p10_foto1.jpg"]}]}]},
        "dolomita": {"celdas": [{"codigo": "26k3-SE", "puntos": [
            {"doc": "65-B", "pagina": 5, "lat": -12.5, "lon": -76.5, "lugar": "cerro blanco", "fotos": ["65-B_p5_foto2.jpg"]}]}]}}}
    monkeypatch.setattr(ranking, "_local_json", lambda: loc)
    cl = TestClient(main.app)
    lug = cl.get("/biblioteca/fotos_mapa").json()["lugares"]
    it = next(x for x in lug if x["fotos"][0]["imagen"] == "A7001_p10_foto1.jpg")
    assert (it["lat"], it["lon"]) == (-12.95, -76.3) and it["nombre"] == "Punto de estudio del informe técnico A7001"
    assert it["fotos"][0]["estudio_local"] is True and it["fotos"][0]["materias"] == ["arena_silicea"]
    cb = [x for x in lug if any(f["imagen"] == "65-B_p5_foto2.jpg" for f in x["fotos"])]
    assert len(cb) == 1 and cb[0]["nombre"] == "Cerro Blanco" and cb[0]["fotos"][0]["materias"] == ["caliza", "dolomita"]
    # con el filtro por materia prima
    dol = cl.get("/biblioteca/fotos_mapa", params={"materia": "dolomita"}).json()["lugares"]
    assert [f["imagen"] for x in dol for f in x["fotos"]] == ["65-B_p5_foto2.jpg"]
    sil = cl.get("/biblioteca/fotos_mapa", params={"materia": "arena_silicea"}).json()["lugares"]
    assert [f["imagen"] for x in sil for f in x["fotos"]] == ["A7001_p10_foto1.jpg"]


def test_anio_del_indice_cuando_la_biblioteca_no_lo_tiene(tmp_path, monkeypatch):
    """13 informes técnicos salían «s. f.» en el pie de sus fotos: la biblioteca no halla el año en la carátula, pero el
    índice de INGEMMET sí lo trae. Se usa solo para mostrarlo (no en «el más moderno manda»)."""
    import biblioteca
    import fuentes
    import informe
    cat = {"documentos": [{"codigo": "A9001", "anio": 2022}, {"codigo": "A9001", "anio": 1999},
                          {"codigo": "A9002", "anio": None}]}
    monkeypatch.setattr(fuentes, "catalogo", lambda: cat)
    monkeypatch.setattr(fuentes, "_ANIO_IDX", (None, {}))
    assert fuentes.anio_indice("A9001") == 2022          # el primero con año
    assert fuentes.anio_indice("A9002") is None
    assert fuentes.anio_indice(None) is None
    # la biblioteca manda; si no sabe el año, el índice
    monkeypatch.setattr(biblioteca, "anio", lambda c, cod: 2010 if cod == "A9002" else None)
    assert fb.anio_doc(None, "A9001") == 2022
    assert fb.anio_doc(None, "A9002") == 2010
    # informe: sin biblioteca (Render) también da el año del índice
    monkeypatch.setattr(biblioteca, "DB", tmp_path / "no_existe.sqlite")
    assert informe._anio_doc("A9001") == 2022
    assert informe._anio_doc("A9003") is None
