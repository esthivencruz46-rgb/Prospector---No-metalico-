"""Dolomita y feldespatos (09/12/2026): lectura de la carta, citas de boletines y ranking por materia prima."""
from fastapi.testclient import TestClient

import lectura_materias as L
import main


def test_lectura_dolomita():
    r = L.leer("dolomita", {"LITO1": "Dolomías", "DESCRIP": "dolomías beige en bancos masivos"})
    assert r["nivel"] == "alta" and "color claro" in r["favor"]
    # mármol nombrado nunca baja de «baja» aunque lo acompañen otras rocas (lo vio el laboratorio del usuario)
    r = L.leer("dolomita", {"DESCRIP": "gneis, esquistos y filitas con mármoles, chert y lutitas ferruginosas"})
    assert r["nivel"] == "baja"
    # roca principal volcánica: sin piso
    r = L.leer("dolomita", {"LITO1": "Andesita", "DESCRIP": "andesitas con niveles de mármol y tobas"})
    assert r["nivel"] == "no"
    assert L.leer("dolomita", {"DESCRIP": "areniscas cuarzosas blancas"}) is None


def test_lectura_feldespatos():
    assert L.leer("feldespato_k", {"DESCRIP": "sienita rosada leucócrata con ortosa"})["nivel"] == "alta"
    gd = L.leer("feldespato_k", {"LITO1": "Granodiorita", "DESCRIP": "granodiorita con biotita y hornblenda, diques de aplita"})
    assert gd and gd["nivel"] in ("baja", "no") and any("hierro" in c for c in gd["contra"])
    assert L.leer("feldespato_na", {"DESCRIP": "sienita nefelínica leucócrata"})["nivel"] == "alta"
    assert L.leer("feldespato_k", {"DESCRIP": "sienita nefelínica"}) is None      # va a la lectura sódica


def test_clave_unidad_y_prefijo():
    assert L.clave_unidad("Súper Unidad Tiabaya") == "tiabaya"
    assert L.clave_unidad("Batolito de la Costa - Super Unidad Humaya - monzogranito") == "humaya"
    assert L.clave_unidad("Grupo Pucará - Formación Chambará - Miembro superior") == "chambara"
    assert L.clave_unidad("Sin denominación") is None and L.clave_unidad("Batolito de la Costa") is None
    assert L.exige_prefijo("linga") and L.exige_prefijo("san juan") and not L.exige_prefijo("chambara")


def test_cita_de_boletin_descarta_tablas_y_metalicos():
    tabla = "(Zn), (Cu) gn,cp py,cz Calizas, dolomitas Formación Chambará Ts 212 23-k 8 750 644 359 257 Hidrotermal Ag, Pb, Zn"
    assert L.aptitud_boletin("dolomita", tabla)["roca"] is None
    buena = ("La Formación Chambará está conformada en su base por dolomías beige a gris claro en bancos masivos de "
             "hasta dos metros, con escasos niveles de calizas micríticas")
    r = L.aptitud_boletin("dolomita", buena)
    assert r["nivel"] in ("alta", "media") and r["roca"]


def test_quimica_texto():
    q = L.quimica_texto("dolomita", "muestra: cao 30,5 mgo 20,1 fe2o3 0,12 sio2 1,2")
    assert q == [{"CaO": 30.5, "MgO": 20.1, "Fe2O3": 0.12, "SiO2": 1.2}]
    assert L.quimica_texto("feldespato_k", "mgo 20,1 fe2o3 0,12") == []


def test_api_ranking_materia():
    c = TestClient(main.app)
    r = c.get("/ranking/materia/dolomita")
    if r.status_code == 404:          # sin datos/censo_materias.json en este equipo
        return
    d = r.json()
    assert d["nombre"].startswith("Dolomita") and d["filas"]
    f = d["filas"][0]
    assert f["prioridad"] == 1 and {"codigo", "mejor", "quimica", "boletin", "libre", "motivo"} <= set(f)
    prios = [x["prioridad"] for x in d["filas"]]
    assert prios == sorted(prios)
    assert c.get("/ranking/materia/no_existe").status_code == 404


def test_api_ranking_materia_celda():
    c = TestClient(main.app)
    r = c.get("/ranking/materia/dolomita")
    if r.status_code == 404:
        return
    cod = r.json()["filas"][0]["codigo"]
    f = c.get(f"/ranking/materia/dolomita/celda/{cod}").json()
    assert f["codigo"] == cod and f["puesto"] == 1 and f["total"] > 1
    assert c.get("/ranking/materia/dolomita/celda/99z9-NO").status_code == 404


def test_feldespato_casi_sin_hierro():
    """10/12/2026: feldespato K y Na con hierro o máficos abundantes no pasan de «baja»; con máficos escasos, de «media»."""
    for m in ("feldespato_k", "feldespato_na"):
        con_fe = L.leer(m, {"DESCRIP": "pegmatita blanca con albita y ortosa, abundante biotita y óxidos de hierro"})
        assert con_fe["nivel"] in ("baja", "no")
        poco = L.leer(m, {"DESCRIP": "pegmatita blanca con albita y ortosa y escasa biotita"})
        assert poco["nivel"] in ("media", "baja") and any("escasos" in c for c in poco["contra"])


def test_misma_unidad():
    assert L.misma_unidad("Grupo Pucará - Formación Chambará", "Formación Chambará")
    assert L.misma_unidad("Grupo Pucará", "Grupo Pucará - Formación Chambará")
    assert not L.misma_unidad("Grupo Pucará - Formación Condorsinga", "Grupo Pucará - Formación Chambará")
    assert not L.misma_unidad("Depósito fluvial", "Depósito fluvial")


def test_localidad_utm():
    import localidad
    t = "sus coordenadas utm son 8722991 n y 443532 e. la ocurrencia esta formada de roca caliza"
    assert localidad._utm_cerca(t, 0, len(t), -11.49, -75.45)          # Ricran (Jauja)
    assert localidad._utm_cerca(t, 0, len(t), -11.3125, -76.0625) is None   # 23k2-NE: a ~60 km
    assert localidad.es_amplio("50-B", []) and not localidad.es_amplio("36-A", [])


def test_lectura_endpoint():
    from fastapi.testclient import TestClient
    import main
    r = TestClient(main.app).post("/lectura", json={"material": "feldespato_k", "zonas": [
        {"id": "50K-001", "unidad": "X", "descripcion": "sienita rosada leucócrata con ortosa"}]})
    assert r.status_code == 200 and r.json()["lecturas"]["50K-001"]["nivel"] == "alta"


def test_informe_analisis_prioridad_ndvi():
    """10/12/2026: la síntesis del informe nombra la Prioridad geología + NDVI y la diferencia con la Prioridad libre."""
    import informe
    import main
    p = main.PeticionLamina(tipo="analisis", celda={"codigo": "15f2-NO", "sur": -7.25, "oeste": -78.5, "norte": -7.125, "este": -78.375},
                            prioridad={"libre": 50, "negociable": 10}, prioridad_ndvi={"libre": 120, "negociable": 30, "corte": "P57"})
    d = p.model_dump()
    assert d["prioridad_ndvi"]["libre"] == 120
    png = informe.analisis(d)
    assert png[:4] == b"\x89PNG"


def test_lectura_caliza():
    """Caliza (24/12/2026): principal = la PRIMERA roca nombrada; resta dolomía, chert, lutitas y hierro."""
    r = L.leer("caliza", {"LITO1": "Caliza", "DESCRIP": "calizas blancas masivas, puras"})
    assert r["nivel"] == "alta" and r["roca"] == "caliza principal" and "color claro" in r["favor"]
    r = L.leer("caliza", {"LITO1": "Lutitas", "DESCRIP": "lutitas con niveles de calizas"})
    assert r["roca"] == "caliza en la secuencia" and r["nivel"] == "baja"
    r = L.leer("caliza", {"DESCRIP": "calizas con nódulos de chert y dolomías"})
    assert any("chert" in c for c in r["contra"]) and any("MgO" in c for c in r["contra"])
    assert L.leer("caliza", {"DESCRIP": "andesitas y tobas"}) is None
    assert L.quimica_texto("caliza", L.sn("la muestra dio CaO 55,2 MgO 0,4 Fe2O3 0,05"))[0]["CaO"] == 55.2


def test_estado_incluye_sidemcat(monkeypatch):
    """Indicador SIDEMCAT de la cabecera: /estado lo revisa (como máximo cada 5 min) sin romper si no responde."""
    import sidemcat
    monkeypatch.setattr(main, "_geocatmin_responde", lambda: True)
    monkeypatch.setattr(sidemcat, "responde", lambda timeout=12: (False, "certificado no válido en el servidor de INGEMMET"))
    main._ESTADO.update(t=0.0, t_sid=0.0, sidemcat=None, sidemcat_motivo=None, fallos_sid=0)
    d = TestClient(main.app).get("/estado").json()
    assert d["sidemcat"] is False and "certificado" in d["sidemcat_motivo"] and d["geocatmin"] is True
    monkeypatch.setattr(sidemcat, "responde", lambda timeout=12: (True, None))
    main._ESTADO.update(t_sid=0.0)
    assert TestClient(main.app).get("/estado").json()["sidemcat"] is True


def test_mas_moderno_manda_en_la_quimica():
    """Regla del usuario (24/12/2026): el mismo sitio analizado en dos estudios → vale el más reciente."""
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("censo_materias", pathlib.Path(__file__).parents[1] / "scripts" / "censo_materias.py")
    cm = importlib.util.module_from_spec(spec); spec.loader.exec_module(cm)
    viejo = {"sitio": "Cantera X", "lat": -12.0, "lon": -76.0, "anio": 2009, "g": 3}
    nuevo = {"sitio": "Cantera X", "lat": -12.001, "lon": -76.0, "anio": 2019, "g": 1}
    otro = {"sitio": "Cerro Y", "lat": -12.1, "lon": -76.1, "anio": 2005, "g": 2}
    vig, sup = cm.vigentes([(1.0, viejo, "U"), (1.2, nuevo, "U"), (5.0, otro, "U")])
    assert [m["sitio"] for _, m, _ in vig] == ["Cantera X", "Cerro Y"] and vig[0][1]["anio"] == 2019
    assert sup[0][1]["anio"] == 2009 and "2019" in sup[0][1]["superada_por"]
    assert cm.anio_muestra({"proyecto": "GE34A3 (2016): Junín"}, None) == 2016


def test_capa_interes_100k_se_redibuja_al_editar_la_materia(monkeypatch):
    """«Edité una capa de interés y no se actualiza» (28/12/2026): la imagen del complemento 1:100 000 se guardaba
    por el NOMBRE de la materia prima 6 h; ahora la clave lleva el filtro SQL: al cambiar las palabras se vuelve a pedir."""
    import numpy as np
    import geologia_mapa as gm
    llamadas = []

    def exportar(servicio, bbox, tam, **extra):
        llamadas.append(extra.get("layerDefs"))
        return np.zeros((tam[1], tam[0], 4), np.uint8)          # vacía: no hace falta la 1:50 000
    monkeypatch.setattr(gm, "_export_rgba", exportar)
    gm._cache.clear()
    sql = {"v": "UPPER(LITOLOGIA) LIKE '%DOLOMIA%'"}
    monkeypatch.setattr(gm, "_sql100", lambda material: sql["v"])
    args = (-76.0, -12.0, -75.9, -11.9, 256, 256, "mi_materia")
    gm.complemento_100k(*args)
    gm.complemento_100k(*args)
    assert len(llamadas) == 1                                    # mismo filtro: de la caché
    sql["v"] = "UPPER(LITOLOGIA) LIKE '%DOLOMIA%' OR UPPER(LITOLOGIA) LIKE '%MARMOL%'"
    gm.complemento_100k(*args)
    assert len(llamadas) == 2 and "MARMOL" in llamadas[-1]       # filtro editado: imagen nueva

