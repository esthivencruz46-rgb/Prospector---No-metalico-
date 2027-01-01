"""Observaciones de campo (31/12/2026, pedido del usuario: «En Zúñiga he encontrado dolomita en la Formación Atocongo,
no obstante no se habla nada de ello allí»): la regla de grado (réplica de frontend/src/campo.ts, que reproduce las
muestras de INGEMMET), la página «campo» del informe (resumen, plano, cuadros, fotos), «Materiales y métodos» y la
petición del servidor. Sin internet: satélite falso, aureola de contacto sintética y rankings fijos."""
import base64
import io
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))

import contacto as ct  # noqa: E402
import informe  # noqa: E402
import laminas as L  # noqa: E402
import ranking  # noqa: E402

LA, LO = ranking._centro("26k2-NE")
CELDA = {"codigo": "26k2-NE", "sur": LA - 0.0625, "norte": LA + 0.0625, "oeste": LO - 0.0625, "este": LO + 0.0625}


def _enc(pts) -> str:
    """[(lon, lat)] → polilínea de Google (precisión 1e-5; latitud primero)."""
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


# aureola de la Fm. Atocongo con la S.U. Tiabaya alrededor de la observación n.º 1 (la n.º 2 queda fuera)
Z0 = (LO - 0.03, LA - 0.02, LO + 0.01, LA + 0.02)
ZONAS = {
    "fecha": "2026-12-31",
    "carb": [["Formación Atocongo", "Ki-at3", 106.0, 129.4, "50K"]],
    "ign": [["Súper Unidad Tiabaya", "Ks-t1-gd,tn", "intrusivo", 72.1, 100.5, "Granodiorita"]],
    "zonas": [{"t": "seg", "ha": 1950.0, "c": 0, "i": [[0, 0]],
               "g": [[_enc([(Z0[0], Z0[1]), (Z0[2], Z0[1]), (Z0[2], Z0[3]), (Z0[0], Z0[3]), (Z0[0], Z0[1])])]],
               "b": list(Z0)}],
}


def _foto() -> str:
    b = io.BytesIO()
    Image.new("RGB", (320, 240), (180, 170, 150)).save(b, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


OBS = [
    {"n": 1, "lat": LA + 0.01, "lon": LO - 0.01, "fecha": "2026-12-30T15:20:00.000Z", "prec": 6, "alt": 310,
     "materia": "dolomita", "materia_nombre": "Dolomita", "roca": "dolomía gris clara, masiva",
     "unidad": "Formación Atocongo", "unidad_carta": "Formación Atocongo", "escala_carta": "1:50 000",
     "descripcion": "bancos de 1 m con vetillas de calcita", "estado": "analizado", "muestra": "ZU-01",
     "quimica": {"MgO": 20.1, "CaO": 31.5, "Fe2O3": 0.08, "SiO2": 1.2}, "laboratorio": "Laboratorio X",
     "fecha_analisis": "2027-01-15", "refractarios": "", "fotos": [_foto()]},
    # guardada a las 21:00 de Perú del 30/12 = 02:00 UTC del 31/12: el informe debe decir 30/12/2026
    {"n": 2, "lat": LA - 0.02, "lon": LO + 0.02, "fecha": "2026-12-31T02:00:00.000Z", "prec": 9,
     "materia": "caliza", "materia_nombre": "Caliza", "roca": "caliza gris", "unidad": "Formación Atocongo",
     "unidad_carta": "Depósito aluvial", "escala_carta": "1:50 000", "estado": "muestreado", "muestra": "ZU-02",
     "quimica": {}, "fotos": []},
]


@pytest.fixture
def datos(tmp_path, monkeypatch):
    rz = tmp_path / "contacto_zonas.json"
    rz.write_text(json.dumps(ZONAS, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(ct, "RUTA_ZONAS", str(rz))
    monkeypatch.setattr(ct, "_cache", {})

    def sat(o, s, e, n, ancho, alto, margen=0.2):
        return Image.new("RGBA", (ancho, alto), (226, 230, 235, 255)), L.Marco(o, s, e, n, ancho, alto, margen=margen)
    monkeypatch.setattr(L, "satelite", sat)
    # rankings fijos: ningún documento ni la carta conocen esa materia prima en la cuadrícula (el caso de Zúñiga)
    monkeypatch.setattr(informe, "_rankings_obs", lambda mat, cod: {"local": None, "carta": None, "hay_local": True})
    return rz


def _p(**k) -> dict:
    return {"celda": CELDA, "material": "dolomita", "materia": "Dolomita", "autor": "prueba", "observaciones": OBS,
            "pagina": 9, "paginas": 20, **k}


def _secciones(p) -> list[dict]:
    with L.captura() as cap:
        informe.campo(p)
    return cap[-1]["secciones"]


# ---------------------------------------------------------------------------- regla de grado
def test_grado_campo_reproduce_las_muestras_de_ingemmet():
    """Las MISMAS reglas que calificaron las muestras del ranking de materias primas (dolomita, caliza, feldespato)."""
    ruta = AQUI / "datos" / "quimica_materias.json"
    if not ruta.exists():
        pytest.skip("sin datos/quimica_materias.json")
    d = json.loads(ruta.read_text(encoding="utf-8"))
    malos, total = [], 0
    for grupo, recs in d.items():
        for r in recs:
            if not r.get("grado"):
                continue
            if grupo == "feldespato":
                mat = "feldespato_k" if (r.get("K2O") or 0) >= (r.get("Na2O") or 0) else "feldespato_na"
            else:
                mat = grupo
            g = informe.grado_campo(mat, r, r.get("refractarios"))
            total += 1
            if not g or g["grado"] != r["grado"]:
                malos.append((grupo, r.get("sitio"), r["grado"], g and g["grado"]))
    assert total > 600 and not malos, malos[:5]


def test_grado_campo_casos():
    g = informe.grado_campo
    assert g("dolomita", {"MgO": 20.1, "Fe2O3": 0.08, "SiO2": 1.2})["grado"] == "vidrio"
    casi = g("dolomita", {"MgO": 18.5, "Fe2O3": 0.2})
    assert casi["grado"] == "casi" and casi["nota"] == "falta el SiO₂"
    assert g("dolomita", {"MgO": 18.5, "Fe2O3": 0.2, "SiO2": 6})["grado"] == "dolomítica"
    assert g("dolomita", {"MgO": 12})["nivel"] == 4
    cal = g("caliza", {"Fe2O3": 0.04, "CaO": 55.0, "MgO": 0.5}, "sin dato")
    assert cal["grado"] == "casi" and "Cr, Zr" in cal["nota"]
    assert g("caliza", {"Fe2O3": 0.04, "CaO": 55.0, "MgO": 0.5}, "sin indicios")["grado"] == "vidrio"
    assert g("caliza", {"Fe2O3": 0.04, "CaO": 52.0, "MgO": 0.5}, "sin indicios")["nota"] == "CaO bajo 53,2 % (CaCO₃ < 95 %)"
    assert g("caliza", {"Fe2O3": 0.04, "CaO": 48.0}, "sin indicios")["grado"] == "beneficio fuerte"
    fk = g("feldespato_k", {"K2O": 3.0, "Na2O": 7.0, "Fe2O3": 0.3})
    assert fk["grado"] == "prometedora (tipo aplita)" and fk["nota"] == "es sódico"
    assert g("arena_silicea", {"SiO2": 96.0, "Fe2O3": 0.2})["grado"] == "buena"
    assert g("arena_silicea", {"SiO2": 96.0})["grado"] == "regular"          # sin Fe₂O₃ no puede ser «buena»
    assert g("yeso_prueba", {"CaO": 30}) is None and g("dolomita", {}) is None and g("dolomita", {"CaO": 30}) is None


# ---------------------------------------------------------------------------- página del informe
def test_pagina_campo(datos):
    s = _secciones(_p())
    tit = [x.get("titulo") for x in s]
    assert tit[:5] == ["Resumen", "Plano", "Observaciones", "Química de las muestras (%)", "Descripción de campo"]
    assert "Fotos de campo" in tit and tit[-1] == "Cómo leer esta página"
    res = " ".join(s[0]["parrafos"])
    assert len(s[0]["parrafos"]) == 3               # lo observado · la carta · rankings y aureola
    assert "hay 2 observaciones de campo del geólogo: 1 de dolomita y 1 de caliza." in res
    assert "1 con análisis químico y 1 muestreada con el análisis pendiente." in res
    assert ("La mejor química de dolomita es la n.º 1 (MgO 20,10 % · CaO 31,50 % · Fe₂O₃ 0,08 % · SiO₂ 1,20 %): "
            "grado «vidrio».") in res
    assert "coincide con la de la carta en 1 punto." in res
    assert ("En la n.º 2 la unidad reconocida en campo (Fm. Atocongo) no es la que la carta 1:50 000 dibuja en el punto "
            "(Depósito aluvial)") in res
    assert ("Cuadrícula 26k2-NE (dolomita): ningún documento leído a ≤ 300 km de la planta cita dolomita en ella; no está "
            "en el ranking por carta. La observación de campo es, por ahora, el único registro de esa materia prima allí.") in res
    assert "Cuadrícula 26k2-NE (caliza):" in res
    assert ("La n.º 1 cae en la aureola de contacto de la Fm. Atocongo con S.U. Tiabaya (72–100 Ma, intrusivo más joven): "
            "ahí los fluidos del magma pueden dolomitizar el carbonato.") in res
    assert "La n.º 2 cae" not in res
    obs = {x["titulo"]: x for x in s if x.get("titulo")}
    filas = obs["Observaciones"]["tabla"]["filas"]
    assert [f[0] for f in filas] == ["1", "2"] and filas[1][1] == "30/12/2026"
    assert "(= carta)" in filas[0][4] and "carta: Depósito aluvial" in filas[1][4]
    assert "zona\xa018\xa0S" in filas[0][2] and "±6 a ±9 m" in obs["Observaciones"]["tabla"]["nota"]
    q = obs["Química de las muestras (%)"]["tabla"]
    assert q["cab"] == ["N.º", "Muestra", "MgO", "CaO", "Fe₂O₃", "SiO₂", "Grado"]
    assert q["filas"] == [["1", "ZU-01", "20,10", "31,50", "0,08", "1,20", "vidrio"]]
    assert abs(sum(q["anchos"]) - 1) < 0.01
    assert informe.GRADOS["dolomita"] in q["nota"] and "Laboratorio: n.º 1: Laboratorio X (15/01/2027)" in q["nota"]
    assert obs["Descripción de campo"]["vinetas"] == ["N.º 1 · dolomita|: bancos de 1 m con vetillas de calcita"]
    fotos = obs["Fotos de campo"]["imagenes"]
    assert len(fotos) == 1 and fotos[0]["img"].size == (320, 240)
    assert fotos[0]["pie"] == "N.º 1 · dolomita, 30/12/2026: dolomía gris clara, masiva"


def test_pagina_campo_se_dibuja_en_hojas_a4(datos):
    png = informe.campo(_p())
    hojas = L.hojas_de(png)
    assert hojas and all(h.size == (L.PW, L.PH) for h in hojas)


def test_plano_numera_y_colorea(datos):
    from shapely.geometry import box
    area = box(CELDA["oeste"], CELDA["sur"], CELDA["este"], CELDA["norte"])
    o1 = {**OBS[0], "grado": informe.grado_campo("dolomita", OBS[0]["quimica"])}
    img, puesto = informe._plano_campo(area, [o1], 800, 500, {"lat": LA, "lon": LO, "nombre": "destino"})
    assert img.size == (800, 500) and puesto
    colores = set(img.getdata())
    assert (219, 39, 119) in colores and (22, 163, 74) in colores     # dolomita (fucsia) con anillo verde = «vidrio»
    img2, puesto2 = informe._plano_campo(area, [{**o1, "grado": None}], 800, 500)
    assert not puesto2 and (22, 163, 74) not in set(img2.getdata())   # sin análisis: anillo blanco


def test_sin_observaciones_en_el_area(datos):
    s = _secciones(_p(observaciones=[{**OBS[0], "lat": 5.0}]))     # fuera del Perú: no cuenta
    assert [x["titulo"] for x in s] == ["Resumen"]
    assert s[0]["parrafos"][0].startswith("No hay observaciones de campo registradas dentro del área")


def test_materia_prima_propia_sin_criterio_quimico(datos):
    o = {**OBS[0], "materia": "yeso_prueba", "materia_nombre": "Yeso de prueba", "quimica": {"CaO": 30.0}}
    s = {x.get("titulo"): x for x in _secciones(_p(observaciones=[o]))}
    assert s["Química de las muestras (%)"]["tabla"]["filas"][0][-1] == "sin criterio químico (materia prima propia)"
    assert "Cuadrícula 26k2-NE" not in " ".join(s["Resumen"]["parrafos"])          # sin ranking para una materia propia
    assert "cae en la aureola" not in " ".join(s["Resumen"]["parrafos"])           # solo dolomita y caliza


def test_metodos_solo_con_la_pagina(datos, monkeypatch):
    vistos: list[dict] = []
    monkeypatch.setattr(L, "pagina_texto", lambda q: vistos.append(q) or b"")
    informe.metodos(_p(extra={"campo": True}))
    assert "Observaciones de campo" in [s.get("titulo") for s in vistos[-1]["secciones"]]
    informe.metodos(_p(extra={}))
    assert "Observaciones de campo" not in [s.get("titulo") for s in vistos[-1]["secciones"]]


def test_la_peticion_declara_las_observaciones():
    import main
    assert "campo" in main.TIPOS_TEXTO
    q = main.PeticionLamina(tipo="campo", observaciones=[OBS[1]]).model_dump()
    assert q["observaciones"][0]["roca"] == "caliza gris"
