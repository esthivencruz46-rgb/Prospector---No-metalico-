"""Acceso para camión y punto de destino de la ruta (sin internet)."""
import rutas


def test_nivel_camion():
    assert rutas.nivel_camion({"surface": "paved_smooth", "use": "road", "road_class": "trunk"}) == "si"
    assert rutas.nivel_camion({"surface": "compacted", "unpaved": True, "use": "road", "road_class": "secondary"}) == "si"
    assert rutas.nivel_camion({"surface": "gravel", "unpaved": True, "use": "road", "road_class": "unclassified"}) == "cuidado"
    assert rutas.nivel_camion({"surface": "dirt", "unpaved": True, "use": "track", "road_class": "service_other"}) == "no"
    assert rutas.nivel_camion({"surface": "gravel", "unpaved": True, "use": "track"}) == "cuidado"
    assert rutas.nivel_camion({"surface": "path", "use": "footway"}) == "no"


def _t(niv, km, x0, x1):
    return {"tipo": "pista" if niv == "si" else "trocha", "km": km, "vias": [], "camion": niv,
            "superficie": "gravel", "coords": [[x0, -12.0], [x1, -12.0]]}


def test_resumen_camion():
    tramos = [_t("si", 50, -76.0, -75.6), _t("cuidado", 1, -75.6, -75.59), _t("no", 2, -75.59, -75.57)]
    r = rutas._resumen_camion(tramos, -12.0, -76.0, -12.0, -75.57)
    assert r["veredicto"] == "no" and r["km"]["no"] == 2
    assert r["llega"]["lon"] == -75.59            # se detiene antes de la huella
    assert r["tramos_dudosos"][0]["nivel"] == "no"
    r = rutas._resumen_camion(tramos[:2], -12.0, -76.0, -12.0, -75.59)
    assert r["veredicto"] == "cuidado"
    r = rutas._resumen_camion(tramos[:1], -12.0, -76.0, -12.0, -75.6)
    assert r["veredicto"] == "si"


def test_punto_destino():
    p = rutas.punto(-12.06, -75.31, -13.0808, -76.3877)
    assert p["utm"]["zona"] == "18S" and 466000 < p["utm"]["este"] < 467000
    assert "destination=-12.060000,-75.310000" in p["como_llegar"] and "origin=-13.080800" in p["como_llegar"]


def test_estudios_locales_serie_l():
    import biblioteca
    import evidencia_bib
    import localidad
    from shapely.geometry import box
    assert biblioteca.codigo_de("L-02-Tesis_Bombon.pdf") == "2-L"
    assert biblioteca._titulo_de("L-02-Tesis_Bombon.pdf") == "Tesis Bombon"
    assert "1-L" in evidencia_bib.COBERTURA_LOCAL
    # un estudio local de recuadro chico no exige localidad; uno del tamaño de un departamento, sí
    assert not localidad.es_amplio("1-L", [box(*evidencia_bib.COBERTURA_LOCAL["1-L"])])
    assert localidad.es_amplio("9-L", [box(-77, -12, -75, -10)])
