"""Carbonatos junto a rocas ígneas MÁS JÓVENES (31/12/2026, pedido del usuario: «las dolomías se forman por
metasomatismo… siempre y cuando la roca volcánica o ígnea haya sido después de la carbonatada»): edades, textos,
resumen del ranking, zonas del mapa, medida dentro de una concesión, endpoints, página del informe y la lectura por
palabras sin los textos de hidroquímica (A6867). Sin internet: datos sintéticos y foto satelital falsa."""
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI / "scripts"))

import contacto as ct  # noqa: E402
import informe  # noqa: E402
import laminas as L  # noqa: E402
import ranking  # noqa: E402

LA, LO = ranking._centro("26k2-NE")
CELDA = {"codigo": "26k2-NE", "sur": LA - 0.0625, "norte": LA + 0.0625, "oeste": LO - 0.0625, "este": LO + 0.0625}


def _ign(unidad, codigo, tipo, roca, edad, relacion, clase, m):
    return {"unidad": unidad, "codigo": codigo, "tipo": tipo, "roca": roca, "edad": edad, "relacion": relacion,
            "clase": clase, "m": m, "escala": "50K"}


TIABAYA = _ign("Súper Unidad Tiabaya", "Ks-t1-gd,tn, Ks-t1-mgr", "intrusivo", "Granodiorita", [72.1, 100.5], "joven", "seg", 0)
CELDAS = {
    "version": 1, "fecha": "2026-12-31",
    "metodo": {"aureola_m": 1000, "vecinos_m": 3000, "contacto_m": 100, "min_ha": 2.0,
               "hierro_dolomias": [
                   {"banda": "≤ 1 km", "dolomias": 5, "fe2o3_mediana": 1.09, "fe2o3_hasta_030": 0, "pucara": 3},
                   {"banda": "1 – 3 km", "dolomias": 10, "fe2o3_mediana": 0.49, "fe2o3_hasta_030": 2, "pucara": 6},
                   {"banda": "3 – 10 km", "dolomias": 36, "fe2o3_mediana": 0.38, "fe2o3_hasta_030": 13, "pucara": 32}]},
    "celdas": {
        "26k2-NE": {
            "carbonato_ha": 3702.0, "aureola_ha": {"seg": 913.2, "pos": 232.6, "vol": 35.5}, "alteracion_ha": 0.0,
            "categoria": "A", "km_planta": 46,
            "unidades": [
                {"unidad": "Formación Atocongo", "codigo": "Ki-at3", "edad": [106.0, 129.4], "ha": 2518.3,
                 "aureola": {"seg": 913.2, "pos": 0.0, "vol": 0.0}, "alteracion_ha": 0.0,
                 "igneas": [TIABAYA,
                            _ign("Súper Unidad Catahuasi", "PN-c1-gd,tn", "intrusivo", "Granodiorita", [11.63, 66.0],
                                 "joven", "seg", 1770),
                            _ign("Formación Tantará - Miembro 3", "Pe-t/3", "volcanico", "Toba lítica", [41.2, 56.0],
                                 "joven", "vol", 1530)],
                 "antiguas": [_ign("Complejo Basal de la Costa", "PE-gn", "intrusivo", "Gneis", [541.0, 1000.0],
                                   "antiguo", None, 2400)],
                 "huellas": [], "dolomia_carta": False, "pucara": False, "escala": "50K"},
                {"unidad": "Formación Huaranguillo", "codigo": "Kis-hu3", "edad": [93.9, 113.0], "ha": 1183.7,
                 "aureola": {"seg": 0.0, "pos": 232.6, "vol": 35.5}, "alteracion_ha": 0.0,
                 # la segura está LEJOS (2,3 km) y la posible en contacto: la principal es la que da la categoría
                 "igneas": [_ign("Súper Unidad Catahuasi", "PN-c1-gd,tn", "intrusivo", "Granodiorita", [11.63, 66.0],
                                 "joven", "seg", 2310),
                            {**TIABAYA, "relacion": "posible", "clase": "pos"}],
                 "antiguas": [], "huellas": ["skarn"], "dolomia_carta": False, "pucara": False, "escala": "50K"}]},
        "19k2-NE": {
            "carbonato_ha": 5143.0, "aureola_ha": {"seg": 0, "pos": 0, "vol": 0}, "alteracion_ha": 0, "categoria": "",
            "unidades": [{"unidad": "Grupo Pucará", "codigo": "TsJi-p", "edad": [174.1, 237.0], "ha": 5143.0,
                          "aureola": {"seg": 0, "pos": 0, "vol": 0}, "alteracion_ha": 0, "igneas": [], "antiguas": [],
                          "huellas": [], "dolomia_carta": False, "pucara": True, "escala": "100K"}]},
    },
}


def _enc(pts) -> str:
    """[(lon, lat)] → polilínea de Google (precisión 1e-5; latitud primero, como la geología sin conexión)."""
    out, plat, plon = [], 0, 0
    for lon, lat in pts:
        ilat, ilon = round(lat * 1e5), round(lon * 1e5)
        for v in (ilat - plat, ilon - plon):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        plat, plon = ilat, ilon
    return "".join(out)


def _cuadro(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


# dos aureolas: una de la Fm. Atocongo (intrusivo más joven) en la cuadrícula y otra lejos (volcánico)
Z0 = (LO - 0.03, LA - 0.02, LO + 0.01, LA + 0.02)
Z1 = (-75.02, -11.02, -75.0, -11.0)
ZONAS = {
    "fecha": "2026-12-31",
    "carb": [["Formación Atocongo", "Ki-at3", 106.0, 129.4, "50K"], ["Formación Jumasha", "Ks-j3", 86.0, 104.0, "50K"]],
    "ign": [["Súper Unidad Tiabaya", "Ks-t1-gd,tn", "intrusivo", 72.1, 100.5, "Granodiorita"],
            ["Sin denominación", "N-3-pri", "volcanico", 5.33, 23.03, "Pórfido riolítico"]],
    "zonas": [{"t": "seg", "ha": 1950.0, "c": 0, "i": [[0, 0]], "g": [[_enc(_cuadro(*Z0))]], "b": list(Z0)},
              {"t": "vol", "ha": 48.0, "c": 1, "i": [[1, 270]], "g": [[_enc(_cuadro(*Z1))]], "b": list(Z1)}],
}


@pytest.fixture
def datos(tmp_path, monkeypatch):
    """Archivos de contacto sintéticos (26k2-NE con Atocongo y Huaranguillo; 19k2-NE con el Pucará sin ígneas)."""
    rc, rz = tmp_path / "contacto_igneo.json", tmp_path / "contacto_zonas.json"
    rc.write_text(json.dumps(CELDAS, ensure_ascii=False), encoding="utf-8")
    rz.write_text(json.dumps(ZONAS, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(ct, "RUTA_CELDAS", str(rc))
    monkeypatch.setattr(ct, "RUTA_ZONAS", str(rz))
    monkeypatch.setattr(ct, "_cache", {})

    def sat(o, s, e, n, ancho, alto, margen=0.2):
        return Image.new("RGBA", (ancho, alto), (226, 230, 235, 255)), L.Marco(o, s, e, n, ancho, alto, margen=margen)
    monkeypatch.setattr(L, "satelite", sat)
    return rc, rz


def test_relacion_de_edades():
    # Atocongo (106–129 Ma) y S.U. Tiabaya (72–100 Ma): la ígnea es más joven con certeza
    assert ct.relacion(106.0, 129.4, 72.1, 100.5) == "joven"
    # Huaranguillo (94–113 Ma): los rangos se superponen, pero Tiabaya puede ser más joven
    assert ct.relacion(93.9, 113.0, 72.1, 100.5) == "posible"
    # una ígnea más antigua que el carbonato no pudo alterarlo
    assert ct.relacion(66.0, 100.0, 100.5, 145.0) == "antiguo"
    assert ct.relacion(70.0, 90.0, 75.0, 85.0) == "contemporaneo"
    assert ct.relacion(None, 90.0, 75.0, 85.0) == "sin_edad"


def test_textos_de_edad_distancia_y_nombre():
    assert ct.edad_txt([72.1, 100.5]) == "72–100 Ma"
    assert ct.edad_txt([5.33, 23.03]) == "5,3–23 Ma"
    assert ct.edad_txt(None) == "sin edad"
    assert ct.distancia_txt(0) == "en contacto" and ct.distancia_txt(100) == "en contacto"
    assert ct.distancia_txt(650) == "a 650 m" and ct.distancia_txt(1770) == "a 1,8 km"
    assert ct.nombre_ignea({"unidad": "Sin denominación", "roca": "Diorita"}) == "Diorita sin nombre"
    assert ct.texto_ignea(TIABAYA) == "S.U. Tiabaya, 72–100 Ma, en contacto"
    assert ct.corto("Formación Atocongo") == "Fm. Atocongo" and ct.corto("Grupo Pucará") == "Gr. Pucará"


def test_resumen_del_ranking_usa_la_unidad_de_la_fila(datos):
    r = ct.resumen("26k2-NE", ["Formación Atocongo"], "dolomita")
    assert r["unidad"] == "Formación Atocongo" and r["misma_unidad"] and r["cat"] == "A"
    assert r["texto"] == "S.U. Tiabaya, 72–100 Ma, en contacto" and r["aureola_ha"] == 913
    assert "FERROSA" in r["aviso"]
    # la principal es la que da la categoría: la posible en contacto, no la segura a 2,3 km
    r = ct.resumen("26k2-NE", ["Formación Huaranguillo"], "dolomita")
    assert r["cat"] == "B" and r["clase"] == "pos" and r["texto"] == "S.U. Tiabaya, 72–100 Ma, en contacto"
    # sin la unidad de la fila: la de la cuadrícula que más se acerca a una ígnea más joven
    r = ct.resumen("26k2-NE", ["Formación Chimú"], "caliza")
    assert r["unidad"] == "Formación Atocongo" and not r["misma_unidad"] and "mármol" in r["aviso"]
    # el Pucará sin ígneas: sin categoría ni aviso
    r = ct.resumen("19k2-NE", ["Grupo Pucará"], "dolomita")
    assert r["cat"] == "" and r["pucara"] and "aviso" not in r and "texto" not in r
    assert ct.resumen("99z9-NE", [], "dolomita") is None
    assert sorted(ct.celdas_resumen()) == [["19k2-NE", "", 0, 5143], ["26k2-NE", "A", 1146, 3702]]


def test_zonas_del_mapa_y_medida_dentro_de_un_area(datos):
    z = ct.zonas(LA - 0.1, LO - 0.1, LA + 0.1, LO + 0.1)
    assert [x["id"] for x in z["zonas"]] == [0] and z["disponible"]
    z0 = z["zonas"][0]
    assert z0["clase"] == "seg" and z0["carbonato"]["unidad"] == "Formación Atocongo"
    assert z0["igneas"][0]["nombre"] == "S.U. Tiabaya" and z0["igneas"][0]["edad"] == [72.1, 100.5]
    assert ct.zonas(-11.1, -75.1, -10.9, -74.9)["zonas"][0]["igneas"][0]["nombre"] == "Pórfido riolítico sin nombre"
    assert ct.zonas(-5.0, -80.0, -4.0, -79.0)["zonas"] == []
    # la polilínea vuelve a dar el cuadro
    g = ct._geom_zona(z0)
    assert g.bounds == pytest.approx(Z0, abs=1e-5)
    # concesión que cubre la mitad oeste de la aureola (y algo fuera)
    x0, y0, x1, y1 = Z0
    mitad = {"type": "Polygon", "coordinates": [[[x0 - 0.01, y0], [(x0 + x1) / 2, y0], [(x0 + x1) / 2, y1], [x0 - 0.01, y1], [x0 - 0.01, y0]]]}
    d = ct.en_area(mitad)
    u = d["unidades"][0]
    assert u["unidad"] == "Formación Atocongo" and u["igneas"][0]["clase"] == "seg"
    assert u["aureola"]["seg"] == pytest.approx(ct._ha(g) / 2, rel=0.01) and u["aureola"]["vol"] == 0
    assert d["area_ha"] > u["aureola"]["seg"]
    fuera = {"type": "Polygon", "coordinates": [[[-70, -15], [-69.99, -15], [-69.99, -14.99], [-70, -15]]]}
    assert ct.en_area(fuera)["unidades"] == []


def test_endpoints(datos):
    from fastapi.testclient import TestClient
    import main
    cli = TestClient(main.app)
    r = cli.get("/contacto/celda/26k2-NE?materia=dolomita")
    assert r.status_code == 200
    d = r.json()
    hu = next(u for u in d["unidades"] if u["unidad"] == "Formación Huaranguillo")
    assert hu["categoria"] == "B" and hu["igneas"][0]["clase"] == "pos"          # ordenadas como la categoría
    at = next(u for u in d["unidades"] if u["unidad"] == "Formación Atocongo")
    assert at["igneas"][0]["texto"] == "S.U. Tiabaya, 72–100 Ma, en contacto"
    assert at["antiguas"][0]["texto"].startswith("Complejo Basal de la Costa")
    assert "FERROSA" in d["aviso"] and d["metodo"]["hierro_dolomias"][0]["fe2o3_mediana"] == 1.09
    # los datos en memoria no se tocan (la respuesta es una copia)
    assert "texto" not in ct.celda("26k2-NE")["unidades"][0]["igneas"][0]
    assert cli.get("/contacto/celda/99z9-NE").json()["unidades"] == []
    assert cli.get("/contacto/celdas").json()["celdas"]
    z = cli.get(f"/contacto/zonas?sur={LA - 0.1}&oeste={LO - 0.1}&norte={LA + 0.1}&este={LO + 0.1}")
    assert z.status_code == 200 and len(z.json()["zonas"]) == 1
    assert cli.get("/contacto/zonas?sur=10&oeste=-76&norte=11&este=-75").status_code == 422      # fuera del Perú
    assert cli.get("/contacto/zonas?sur=-18&oeste=-79&norte=-9&este=-70").status_code == 422     # demasiado grande
    a = cli.post("/contacto/area", json={"geometria": {"type": "Polygon", "coordinates": [[[Z0[0], Z0[1]], [Z0[2], Z0[1]],
                                                                                          [Z0[2], Z0[3]], [Z0[0], Z0[1]]]]}})
    assert a.status_code == 200 and a.json()["unidades"][0]["unidad"] == "Formación Atocongo"
    assert cli.post("/contacto/area", json={"geometria": {"type": "Punto"}}).status_code == 422


def test_ranking_de_dolomita_lleva_el_contacto():
    """Con los datos publicados: las filas de dolomita y caliza traen el resumen (sin cambiar la prioridad)."""
    if not ct.disponible():
        pytest.skip("sin datos/contacto_igneo.json")
    d = ranking.materia("dolomita")
    if not d:
        pytest.skip("sin el ranking de dolomita")
    filas = d.get("filas") or d.get("cuadriculas") or []
    con = [f for f in filas if f.get("contacto")]
    assert con and all(f["contacto"]["cat"] in ("A", "B", "C", "") for f in con)
    assert any(f["contacto"].get("texto") for f in con)


def _p(**k) -> dict:
    return {"celda": CELDA, "material": "dolomita", "materia": "Dolomita", "autor": "prueba",
            "unidades": [{"nombre": "Formación Atocongo"}], "pagina": 7, "paginas": 20, **k}


def _secciones(p) -> dict:
    with L.captura() as cap:
        informe.contacto(p)
    return {s["titulo"]: s for s in cap[-1]["secciones"]}


def test_pagina_del_informe(datos):
    s = _secciones(_p())
    assert list(s)[:3] == ["Resumen", "Plano", "Unidades carbonatadas de la cuadrícula"]
    res = s["Resumen"]["parrafos"][0]
    assert res.startswith("En la cuadrícula 26k2-NE la carta registra 2") and "de las unidades analizadas (Fm. Atocongo)" in res
    assert "S.U. Tiabaya [Ks-t1-gd,tn …] (72–100 Ma), en contacto de la Fm. Atocongo" in res
    assert "dolomitizar" in res and "FERROSA" in res and "Pucará" not in res
    assert [f[0] for f in s["Unidades carbonatadas de la cuadrícula"]["tabla"]["filas"]] == ["Fm. Atocongo [Ki-at3]"]
    ign = s["Rocas ígneas más jóvenes a ≤ 3 km"]["tabla"]["filas"]
    assert ign[0][1].startswith("S.U. Tiabaya") and ign[0][5] == "en contacto"
    assert "Complejo Basal de la Costa [PE-gn]" in s["Descartadas por ser más antiguas que el carbonato"]["tabla"]["filas"][0][1]
    assert "Fm. Huaranguillo" in s["Otros carbonatos del área (no analizados)"]["parrafos"][0]
    assert s["Hierro de las dolomías según la distancia a un intrusivo más joven"]["tabla"]["filas"][0][:3] == ["≤ 1 km", "5", "3"]
    assert "Qué verificar|" in s["Cómo leer esta página"]["vinetas"][2]
    # se dibuja (una o varias hojas A4 verticales)
    hojas = L.hojas_de(informe.contacto(_p()))
    assert hojas and all(h.size == (L.PW, L.PH) for h in hojas)


def test_pagina_caliza_pucara_y_concesion(datos):
    s = _secciones(_p(material="caliza", materia="Caliza", unidades=[]))
    res = s["Resumen"]["parrafos"][0]
    assert "dolomitizar" not in res and "mármol" in res and "Hierro de las dolomías según la distancia a un intrusivo más joven" not in s
    assert "granate, wollastonita" in s["Cómo leer esta página"]["vinetas"][2]
    # el Pucará sin ígneas: sin aviso de hierro ni plano
    la, lo = ranking._centro("19k2-NE")
    c19 = {"codigo": "19k2-NE", "sur": la - 0.0625, "norte": la + 0.0625, "oeste": lo - 0.0625, "este": lo + 0.0625}
    s = _secciones(_p(celda=c19, unidades=[{"nombre": "Grupo Pucará"}]))
    res = s["Resumen"]["parrafos"][0]
    assert "la carta no muestra rocas ígneas más jóvenes a ≤ 3 km" in res and "sedimentaria" in res and "FERROSA" not in res
    assert "Plano" not in s
    # concesión: primero lo de ADENTRO; las cuadrículas que toca son el contexto
    x0, y0, x1, y1 = Z0
    pol = [[x0, y0], [(x0 + x1) / 2, y0], [(x0 + x1) / 2, y1], [x0, y1]]
    conc = {"codigo": "C-PRUEBA", "escala": "CONC", "poligono": pol, "nombre": "PRUEBA", "base": "26k2-NE",
            "sur": y0, "norte": y1, "oeste": x0, "este": (x0 + x1) / 2}
    res = _secciones(_p(celda=conc))["Resumen"]["parrafos"][0]
    assert res.startswith("Dentro de la concesión PRUEBA (") and "de la Fm. Atocongo (106–129 Ma) a ≤ 1 km de S.U. Tiabaya" in res
    assert "Como contexto, en la cuadrícula 1:25 000 que toca (26k2-NE)" in res


def test_metodos_y_referencias_solo_con_la_pagina(datos, monkeypatch):
    vistos: list[dict] = []
    monkeypatch.setattr(L, "pagina_texto", lambda q: vistos.append(q) or b"")
    informe.metodos(_p(extra={"contacto": True}))
    assert "Contacto con rocas ígneas más jóvenes" in [s.get("titulo") for s in vistos[-1]["secciones"]]
    informe.metodos(_p(extra={}))
    assert "Contacto con rocas ígneas más jóvenes" not in [s.get("titulo") for s in vistos[-1]["secciones"]]
    informe.referencias(_p(extra={"contacto": True}))
    ref = json.dumps(vistos[-1], ensure_ascii=False)
    assert "Davies, G. R. y Smith, L. B., Jr. (2006)" in ref and "Meinert, L. D., Dipple, G. M. y Nicolescu, S. (2005)" in ref


def test_lectura_por_palabras_sin_hidroquimica(monkeypatch):
    """A6867: «aguas sobresaturadas con respecto a la calcita y la dolomita» no es una dolomía en el terreno."""
    import lectura_palabras as lp
    monkeypatch.setattr(lp, "lugares", lambda tp, dentro, ref: [])          # sin nomenclátor en la prueba
    texto = "\n\n".join([
        "Los índices de saturación indican que las aguas termales están sobresaturadas con respecto a la calcita y la "
        "dolomita, y subsaturadas con respecto al yeso y la anhidrita.",
        "Las inclusiones fluidas en cristales de dolomita y cuarzo registran salmueras de alta temperatura.",
        "La Formación Chambará está compuesta por dolomías gris claras, masivas, en bancos de 1 a 2 m, con escasas "
        "intercalaciones de calizas."])
    h, _ = lp.analizar("A9998", "A9998.pdf", [(3, texto, "texto")], {"alcance": "local (punto)", "km": 20})
    dol = [x["cita"] for x in h if x["materia"] == "dolomita"]
    assert dol and all(c.startswith("La Formación Chambará") for c in dol)
    assert lp.HIDRO.search(lp.pp("aguas sobresaturadas con respecto a la dolomita"))
    assert not lp.HIDRO.search(lp.pp("dolomías gris claras, masivas, en bancos de 1 a 2 m"))
