"""Coherencia del informe con CADA materia prima, su ubicación y su geología local (27/12/2026, pedido del usuario:
«por favor que tenga lógica cada materia prima de acuerdo a su ubicación y su geología local»). Sin internet: la
página de texto se captura antes de dibujarse."""
import os

import pytest

import evidencia_bib as ev
import informe
import laminas as L

DATOS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "datos")


def _textos(q: dict) -> str:
    out = [q.get("titulo") or ""]
    for s in q["secciones"]:
        out += [s.get("titulo") or ""] + list(s.get("parrafos") or []) + list(s.get("vinetas") or [])
        out += [str(c) for f in (s.get("tabla") or {}).get("filas", []) for c in f] + [(s.get("tabla") or {}).get("nota") or ""]
        out += [im.get("pie") or "" for im in s.get("imagenes") or []]
    return " ".join(out)


@pytest.fixture
def paginas(monkeypatch):
    vistos: list[dict] = []
    monkeypatch.setattr(L, "pagina_texto", lambda q: vistos.append(q) or b"")
    return vistos


def test_cita_y_estratigrafia_solo_de_la_unidad():
    """Una cita vale si describe la unidad misma: no una ficha de fósiles, ni otra roca «similar a» la unidad; la
    edad se corta donde el boletín pasa a la unidad siguiente; un contacto «yace sobre X» es de la unidad de encima."""
    ficha = ("Formación Aramachay. Grupo Pucará. N° de REGISTRO: INGEMMET-3045 CODIGO DE CAMPO: CP-10 LOCALIDAD.- Quebrada "
             "Sharpa MATERIAL.- Caliza gris clara con artejos y placas columnares FAUNA: PHYLUM : Echinodermata CLASE : Crinoidea")
    assert not ev.cita_de_la_unidad(ficha, "Grupo Pucará - Formación Aramachay")
    comparada = ("Al norte afloran areniscas cuarzosas blancas de grano medio, en bancos gruesos, similares a la Formación Chimú, "
                 "con delgadas intercalaciones de lutitas grises y algunos niveles de carbón.")
    assert not ev.cita_de_la_unidad(comparada, "Formación Chimú")
    assert ev.cita_de_la_unidad("La Formación Chimú está constituida por cuarcitas blancas de grano medio a grueso en bancos "
                                "gruesos, con delgadas intercalaciones de lutitas negras y algunos mantos de carbón explotados "
                                "localmente.", "Grupo Goyllarisquizga - Formación Chimú")
    assert ev.cita_de_la_unidad("Farrat Esta formación representa el nivel superior de la parte clástica del Cretáceo inferior. "
                                "Consta de cuarcitas y areniscas blancas de grano medio a grueso, tiene un grosor promedio de "
                                "500 m.", "Formación Farrat")
    edad = ev.extracto_estrat("La Formación Aramachay contiene amonites del Sinemuriano inferior, por lo que se le asigna al "
                              "Sinemuriano. La Formación Condorsinga, de calizas grises, se le asigna al Toarciano.",
                              "Grupo Pucará - Formación Aramachay", "edad")
    assert edad and "Sinemuriano" in edad and "Condorsinga" not in edad
    assert ev.extracto_estrat("En el sector oriental, cuando yace directamente sobre la Formación Huaylas, el contacto es "
                              "discordante.", "Formación Huaylas", "contacto") is None
    assert ev.extracto_estrat("La Formación Chambará presenta espesores variables según el sector.",
                              "Grupo Pucará - Formación Chambará", "espesor") is None
    assert "600 m" in ev.extracto_estrat("La Formación Chambará tiene un espesor aproximado de 600 m y consiste en calizas "
                                         "grises.", "Grupo Pucará - Formación Chambará", "espesor")


def test_filtros_de_la_prioridad_segun_la_materia_prima():
    """La dolomita y la caliza van sin filtro de arcilla (el carbonato también sube B11/B12); un corte en P100 no es un
    filtro (la app del celular anterior mandaba «arcilla < P100») y el informe no lo nombra."""
    sil = {"material": "arena_silicea", "extra": {"filtros": "NDVI < P57 · ferruginosa < P30 · arcilla < P30"}}
    assert [x[0] for x in informe._activos(sil)] == ["ndvi", "ferruginosa", "arcilla"] and not informe._nota_arcilla(sil)
    dol = {"material": "dolomita", "extra": {"filtros": "NDVI < P57 · ferruginosa < P30 · arcilla < P100"}}
    assert informe._filtros(dol) == "NDVI < P57 · ferruginosa < P30"
    assert informe._sin_arcilla(dol) and "carbonato" in informe._nota_arcilla(dol)
    assert informe._sin_arcilla({"material": "caliza"}) and not informe._sin_arcilla({"material": "feldespato_k"})
    assert informe._filtros({"material": "caliza"}) == "NDVI bajo y anomalía ferruginosa baja"


def test_proyecto_de_la_materia_prima():
    import main
    assert main._coherente({"material": "dolomita", "proyecto": main.PROYECTO_SILICE})["proyecto"] == \
        "Prospección de dolomita para vidrio flotado"
    assert main._coherente({"material": "yeso_x", "materia": "Yeso", "proyecto": main.PROYECTO_SILICE})["proyecto"] == \
        "Prospección de yeso"
    assert main._coherente({"material": "arena_silicea", "proyecto": main.PROYECTO_SILICE})["proyecto"] == main.PROYECTO_SILICE
    assert main._coherente({"material": "caliza", "proyecto": "Proyecto propio"})["proyecto"] == "Proyecto propio"


def test_materia_prima_creada_por_el_usuario(monkeypatch, paginas):
    """Una materia prima del usuario (aquí «Yeso») no tiene lectura de aptitud, ranking, química ni criterios para los
    boletines: el informe lo dice, lee la carta con SUS palabras y avisa que el yeso también absorbe en B12."""
    import materiales as M
    import materias_primas as MP
    cfg, _ = MP.compilar({"id": "yeso_prueba", "nombre": "Yeso", "clases": {"A": ["YESO", "ANHIDRITA"], "B": [], "C": ["EVAPORITA"]},
                          "formaciones": [], "descartar": ["ANDESITA"]})
    monkeypatch.setitem(M.MATERIALES, "yeso_prueba", cfg)
    celda = {"codigo": "27q2-SE", "sur": -13.5, "norte": -13.375, "oeste": -72.625, "este": -72.5}
    base = {"celda": celda, "material": "yeso_prueba", "materia": "Yeso", "hoja100": "27q",
            "extra": {"filtros": "NDVI < P57 · ferruginosa < P30 · arcilla < P30"}}
    informe.unidades({**base, "escala": "1:50 000", "unidades": [
        {"nombre": "Formación Maras", "clase": "A", "ha": 3418, "libre": 120, "negociable": 30, "pasa": 12,
         "descripciones": [{"texto": "Secuencias de volcánicos tobas, microconglomerados con ocurrencia de yeso y anhidrita de "
                                     "aspecto caótico.", "litologia": "Toba, conglomerado", "roca": "Toba", "ha": 3418}]}]})
    uni = _textos(paginas[-1])
    assert "la carta la clasifica A" in uni and "no nombra la roca" not in uni and "vidrio" not in uni
    informe.antecedentes({**base, "unidades": [{"nombre": "Formación Maras"}]})
    ant = _textos(paginas[-1])
    assert "No hay ranking nacional de yeso" in ant and "no figura en el ranking" not in ant
    assert "supermadur" not in ant.lower()
    informe.metodos({**base, "imagen": {"fecha": "28/08/2026", "nubes": 0.2}})
    met = paginas[-1]
    assert "definió el usuario" in _textos(met) and "también absorbe en B12" in _textos(met)
    assert not any(f[0] == "Química de muestras" for s in met["secciones"] for f in (s.get("tabla") or {}).get("filas", []))


def test_silice_solo_de_este_lugar(paginas):
    """15f2-NO (Cajamarca): sin citas del informe de supermaduras de otras regiones (Bol. 17-A y 26-A), química de
    canteras de las mismas unidades a ≤ 30 km sin repetir y, en las referencias, solo los documentos que nombran las
    unidades AQUÍ (antes listaba tesis de calizas, mármol y tierras raras que solo cubren el departamento)."""
    if not os.path.exists(os.path.join(DATOS, "supermaduras.json")):
        pytest.skip("sin el informe de supermaduras en este equipo")
    import ranking
    la, lo = ranking._centro("15f2-NO")
    celda = {"codigo": "15f2-NO", "sur": la - 0.0625, "norte": la + 0.0625, "oeste": lo - 0.0625, "este": lo + 0.0625}
    uds = [{"nombre": "Grupo Goyllarisquizga - Formación Chimú"}, {"nombre": "Grupo Goyllarisquizga - Formación Farrat"},
           {"nombre": "Formación Huaylas"}]
    informe.antecedentes({"celda": celda, "material": "arena_silicea", "unidades": uds})
    ant = paginas[-1]
    txt = _textos(ant)
    assert "(Bol. 17-A, p." not in txt and "(Bol. 26-A, p." not in txt
    tq = next((s["tabla"] for s in ant["secciones"] if "Química de canteras" in (s.get("titulo") or "")), None)
    if tq:
        assert len({f[0] for f in tq["filas"]}) == len(tq["filas"])
        for f in tq["filas"]:
            assert float(f[-1].split("·")[-1].replace("km", "").replace(",", ".").strip()) <= 30
    informe.referencias({"celda": celda, "material": "arena_silicea", "unidades": uds, "extra": {}})
    ref = _textos(paginas[-1])
    assert "Tesis calizas" not in ref and "pegmatitas" not in ref and "Grupo Pucara" not in ref
