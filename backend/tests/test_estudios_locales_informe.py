"""Estudios locales en el informe (31/12/2026, pedidos del usuario: «con respecto al documento PDF también se debería
actualizar» y «si los estudios locales se refieren a ciertos puntos, a pesar de que no coincida con la geología 50K,
pon las coordenadas de donde se tiene la información local, no solo un cuadradito»). Sin internet: ranking local
sintético y foto satelital falsa."""
import io
import json
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI / "scripts"))

import informe  # noqa: E402
import laminas as L  # noqa: E402
import ranking  # noqa: E402

LA, LO = ranking._centro("25j4-NO")
CELDA = {"codigo": "25j4-NO", "sur": LA - 0.0625, "norte": LA + 0.0625, "oeste": LO - 0.0625, "este": LO + 0.0625}
CITA_IT = ("Estratos gruesos de calizas de color gris clara a beige, altamente silicificadas por metamorfismo termal y "
           "areniscas en secuencias gruesas.")


def _ev(**k) -> dict:
    base = {"anio": 2003, "ocr": False, "nivel": "media", "nivel_ef": "media", "certeza": "alta", "carta_escala": "50K",
            "a_favor": [], "en_contra": [], "terminos": ["calizas"]}
    return {**base, **k}


FILA = {
    "codigo": "25j4-NO", "puesto": 3, "total": 120, "nivel": "media", "certeza": "alta", "n_menciones": 6,
    "docs": ["A9964", "A9305", "12-B"], "quimica": {"valores": {"CaO": 53.1}, "doc": "A9964", "pagina": 12},
    "evidencias": [
        # punto de estudio del informe técnico: la carta muestra otra unidad, pero la citada aflora cerca
        _ev(doc="A9964", anio=2019, pagina=11, metodo="punto de estudio del informe técnico", lat=-12.05, lon=-76.98333,
            carta="Súper Unidad Patap", coincide="cerca", unidad="Formación Atocongo", cita=CITA_IT,
            a_favor=["gris claro", "estratos gruesos"], en_contra=["silicificado"]),
        # cita una unidad que NO se analiza y la carta no la muestra ahí: se mantiene, marcada
        _ev(doc="A9305", pagina=4, metodo="lugar nombrado en la misma oración", lugar="cerro el agustino", lat=-12.04,
            lon=-76.99, carta="Depósito aluvial", coincide="no", unidad="Formación Pamplona",
            cita="En el cerro El Agustino afloran calizas grises de la Formación Pamplona."),
        # unidad que no se analiza y la carta SÍ la muestra en el punto: fuera (el usuario no la eligió)
        _ev(doc="A9305", pagina=6, metodo="lugar nombrado en el mismo párrafo", lugar="Pamplona Alta", lat=-12.1,
            lon=-76.95, carta="Formación Pamplona", coincide="punto", unidad="Formación Pamplona",
            cita="Calizas margosas de la Formación Pamplona."),
        # sin punto: la carta local nombra la unidad y aflora en la cuadrícula
        _ev(doc="12-B", anio=2002, pagina=168, metodo="la unidad aflora aquí dentro del área del documento (3 cuadrículas)",
            lat=None, lon=None, ha=50.2, carta=None, coincide=None, unidad="Formación Atocongo",
            cita="Cantera Atocongo (calizas) de la Formación Atocongo."),
    ],
    "antecedentes": [
        _ev(doc="A9304", anio=1997, pagina=5, metodo="lugar nombrado en el mismo párrafo", lugar="Cerro El Agustino",
            lat=-12.0405, lon=-76.9902, carta="Depósito aluvial", coincide="cerca", unidad="Formación Atocongo",
            cita="Rocas sedimentarias: calizas intercaladas con lutitas.", superada_por={"doc": "A9964", "anio": 2019}),
    ],
    "puntos": [
        {"doc": "A9964", "anio": 2019, "pagina": 11, "lat": -12.05, "lon": -76.98333,
         "metodo": "punto de estudio del informe técnico", "unidad": "Formación Atocongo", "carta": "Súper Unidad Patap",
         "carta_escala": "50K", "coincide": "cerca", "nivel_ef": "media", "certeza": "alta"},
        # punto sin unidad nombrada: se muestra con la unidad de la carta en el punto
        {"doc": "A9305", "anio": 2003, "pagina": 5, "lat": -12.04782, "lon": -76.99855,
         "metodo": "punto de estudio del informe técnico", "unidad": None, "carta": "Depósito aluvial",
         "carta_escala": "50K", "coincide": None, "nivel_ef": "baja", "certeza": "alta"},
    ],
    "documentos": {"A9964": {"anio": 2019, "titulo": "EVALUACION DE PELIGROS GEOLOGICOS EN EL CERRO EL AGUSTINO"},
                   "A9305": {"anio": 2003, "titulo": "INSPECCIÒN DE VIVIENDAS EN EL AAHH 09 DE OCTUBRE"},
                   "A9304": {"anio": 1997, "titulo": "Inspección de viviendas"}},
}


@pytest.fixture
def local(monkeypatch):
    """Ranking local sintético (25j4-NO) y foto satelital falsa."""
    monkeypatch.setattr(ranking, "local_celda", lambda mat, k: json.loads(json.dumps(FILA)) if k == "25j4-NO" else None)
    monkeypatch.setattr(ranking, "_local_json", lambda: {"planta": [-13.0808, -76.3877], "radio_km": 300})

    def sat(o, s, e, n, ancho, alto, margen=0.2):
        return Image.new("RGBA", (ancho, alto), (226, 230, 235, 255)), L.Marco(o, s, e, n, ancho, alto, margen=margen)
    monkeypatch.setattr(L, "satelite", sat)


def _p(**k) -> dict:
    return {"celda": CELDA, "material": "caliza", "materia": "Caliza", "unidades": [{"nombre": "Formación Atocongo"}], **k}


def _tabla(secc: list[dict]) -> dict:
    return next(s["tabla"] for s in secc if s.get("titulo") == "Puntos de los estudios locales")


def test_puntos_con_coordenadas_aunque_no_coincidan_con_la_carta(local):
    loc = informe._locales(_p())
    secc = informe._secciones_locales(_p(), loc)
    titulos = [s.get("titulo") for s in secc]
    assert "Lo que dicen los estudios locales (documentos a ≤ 300 km de la planta)" in titulos
    assert any(s.get("imagenes") for s in secc)                               # plano de los puntos
    filas = _tabla(secc)["filas"]
    texto = " ".join(c for f in filas for c in f)
    # coordenadas exactas: grados decimales y UTM sin separador de miles, no solo la cuadrícula
    assert "-12.05000,\u00a0-76.98333" in texto and "zona\u00a018\u00a0S" in texto
    fila_it = next(f for f in filas if f[1].startswith("A9964"))
    assert fila_it[2] == "punto de estudio del informe técnico"
    assert "Súper Unidad Patap" in fila_it[5] and "la citada aflora a ≤\u00a05\u00a0km" in fila_it[5]
    # la que no coincide con la carta se mantiene, marcada «no analizada»
    fila_no = next(f for f in filas if "Pamplona" in f[4])
    assert "(no analizada)" in fila_no[4] and "no coincide" in fila_no[5] and fila_no[2] == "Cerro el Agustino (misma oración)"
    # la superada dice por cuál; el punto sin unidad usa la de la carta
    assert any("superada: A9964" in f[6] for f in filas)
    assert any(f[4] == "no la nombra" and f[5] == "Depósito aluvial" for f in filas)
    # la de una unidad no elegida que la carta muestra en el punto queda fuera y se cuenta
    assert loc["otras"] == {"Fm. Pamplona": 1} and not any(f[1].startswith("A9305 (2003), p. 6") for f in filas)
    todo = json.dumps(secc, ensure_ascii=False, default=str)
    assert "Menciones sin punto preciso" in todo and "50 ha en 25j4-NO" in todo
    assert "No se incluyen 1 mención de unidades que no se analizan" in todo
    assert "Química citada en 25j4-NO: CaO 53,10 %" in todo
    assert {"A9964", "A9305", "A9304", "12-B"} <= loc["usados"]


def test_cada_celda_de_la_tabla_cabe_en_tres_lineas(local):
    """`laminas.pagina_texto` dibuja como máximo 3 líneas por celda y no corta las palabras: nada se pierde."""
    secc = informe._secciones_locales(_p(), informe._locales(_p()))
    tb = _tabla(secc)
    d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    f, fb = L._fuente(14), L._fuente(14, True)
    assert abs(sum(tb["anchos"]) - 1) < 1e-9
    for j, cab in enumerate(tb["cab"]):
        assert d.textlength(cab, font=fb) <= tb["anchos"][j] * L.TEXTO_W - 12, cab
    for fila in tb["filas"]:
        for j, val in enumerate(fila):
            ancho = int(tb["anchos"][j] * L.TEXTO_W) - 14
            lin = L._envolver(val, f, ancho, d)
            assert len(lin) <= 3 and all(d.textlength(w, font=f) <= ancho for w in lin), (tb["cab"][j], val)
    # un nombre largo se acorta, nunca la marca ni el estado
    largo = informe._celda("Complejo metamórfico de la Cordillera Oriental del Paleozoico inferior", 0.17, " (no analizada)")
    assert largo.endswith("(no analizada)") and len(L._envolver(largo, f, int(0.17 * L.TEXTO_W) - 14, d)) <= 3
    assert informe._celda("Granodiorita-Granito-Tonalita-Monzonita", 0.17).count("- ") >= 1


def test_pagina_de_antecedentes_resumen_metodos_y_referencias(local, monkeypatch):
    vistos: list[dict] = []
    monkeypatch.setattr(L, "pagina_texto", lambda q: vistos.append(q) or b"")
    informe.antecedentes(_p())
    ant = json.dumps(vistos[-1], ensure_ascii=False, default=str)
    assert "Lo que dicen los estudios locales" in ant and "Puntos de los estudios locales" in ant
    assert "Inf. téc. A9964" in ant and "Inspección de viviendas en el AAHH 09 de octubre" in ant
    informe.resumen({**_p(), "ha_celda": 19000})
    cifras = next(s["datos"] for s in vistos[-1]["secciones"] if s.get("titulo") == "Cifras principales")
    assert ["Estudios locales (≤ 300 km)", "puesto 3 de 120 · nivel media · 4 puntos"] in cifras
    informe.metodos(_p())
    fuentes = next(s["tabla"]["filas"] for s in vistos[-1]["secciones"] if s.get("titulo") == "Fuentes de información")
    assert any(f[0] == "Estudios locales" for f in fuentes)
    assert "se mantiene aunque no coincida" in json.dumps(vistos[-1], ensure_ascii=False)
    informe.referencias({**_p(), "extra": {}})
    ref = json.dumps(vistos[-1], ensure_ascii=False)
    assert "Informe técnico A9964" in ref and "Evaluacion de peligros geologicos en el cerro el agustino" in ref
    # una materia prima del usuario no tiene lectura local: sin la sección (y sin error)
    assert informe._locales({**_p(), "material": "yeso_prueba"}) is None
    assert informe._secciones_locales(_p(), None) == []


def test_pagina_dibujada_y_en_word(local):
    png = informe.antecedentes(_p())
    hojas = L.hojas_de(png)
    assert hojas and all(h.size == (L.PW, L.PH) for h in hojas)
    import informe_word
    from docx import Document
    with L.captura() as cap:
        informe.antecedentes(_p())
    doc = Document(io.BytesIO(informe_word.armar([(_p(), x) for x in cap], "Prueba")))
    texto = " ".join(" ".join(p.text.split()) for p in doc.paragraphs)
    assert "Lo que dicen los estudios locales" in texto
    tabla = next(t for t in doc.tables if t.rows[0].cells[0].text == "N.º")
    assert [c.text for c in tabla.rows[0].cells][3] == "Coordenadas"
    assert any("-12.05000" in c.text for r in tabla.rows for c in r.cells)
    assert len(doc.inline_shapes) >= 1                                      # el plano de los puntos


def test_fuera_del_circulo_o_sin_menciones(monkeypatch):
    monkeypatch.setattr(ranking, "local_celda", lambda mat, k: None)
    monkeypatch.setattr(ranking, "_local_json", lambda: {"planta": [-13.0808, -76.3877], "radio_km": 300})
    lejos = {"codigo": "11e1-NE", "sur": -5.0, "norte": -4.875, "oeste": -78.5, "este": -78.375}
    secc = informe._secciones_locales({"celda": lejos, "material": "caliza"}, informe._locales({"celda": lejos, "material": "caliza"}))
    assert "fuera del círculo de 300 km" in secc[0]["parrafos"][0]
    secc = informe._secciones_locales(_p(), informe._locales(_p()))
    assert secc[0]["parrafos"][0].startswith("Ningún documento a ≤ 300 km")


def test_titulos_del_catalogo_y_codigos_de_documento():
    assert informe._titulo_doc("INSPECCIÒN DE LA SEGURIDAD FÌSICA DE LA UNIÒN, Sector III: AA-HH Las Praderas") == \
        "Inspección de la seguridad física de la unión, Sector III: AA-HH Las Praderas"
    assert informe._titulo_doc('ASENTAMIENTO HUMANO "LAS TERRAZAS"(Distrito de Lima)') == \
        'Asentamiento humano "Las Terrazas"(Distrito de Lima)'
    assert informe._titulo_doc("Evaluación de la Seguridad Física") == "Evaluación de la Seguridad Física"
    assert informe._doc("A6964") == "Inf. téc. A6964"
    assert all(informe._RE_DOC.match(k) for k in ("12-B", "41-SL", "A6964", "Xohioki-SL", "2-L"))


def test_cita_centrada_en_la_palabra_clave():
    import ranking_local as rl
    larga = ("Los cimientos de las viviendas han quedado expuestos y con sus estructuras en el aire, este hundimiento del "
             "terreno hace posible ver que la vivienda con dirección al pasaje fue construida en parte sobre roca muy "
             "fracturada y en material de relleno; esto también se observa en otras viviendas, donde afloran calizas grises.")
    c = rl.cita_centrada(larga, ["calizas"], 200)
    assert c.startswith("… ") and "calizas grises" in c and len(c) <= 200
    assert rl.cita_centrada("Calizas grises en bancos.", ["calizas"]) == "Calizas grises en bancos."
    assert rl.cita_centrada("x " * 200, ["calizas"], 100) == ("x " * 200)[:100]


def test_ranking_local_sin_puntos_en_la_lista_y_con_puntos_en_la_cuadricula(tmp_path, monkeypatch):
    celda = {**{k: v for k, v in FILA.items() if k not in ("documentos", "puesto", "total")}, "lat": LA, "lon": LO,
             "km_fabrica": 125, "n_docs": 3, "grado_quimica": None, "unidades": [], "lugares": [], "k": [1, 2, 1, -1]}
    datos = {"generado": "2026-12-31", "radio_km": 300, "documentos": FILA["documentos"],
             "materias": {"caliza": {"nombre": "Caliza", "celdas": [celda]}}}
    (tmp_path / "ranking_local.json").write_text(json.dumps(datos), encoding="utf-8")
    monkeypatch.setattr(ranking, "DATOS", str(tmp_path))
    monkeypatch.setattr(ranking, "_cache_loc", {"mtime": None, "datos": None})
    monkeypatch.setattr(ranking, "materia", lambda m: {"filas": []})
    assert "puntos" not in ranking.local("caliza")["filas"][0]
    c = ranking.local_celda("caliza", "25j4-NO")
    assert len(c["puntos"]) == 2 and {"A9964", "A9305", "A9304"} <= set(c["documentos"])
