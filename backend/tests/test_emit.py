"""EMIT de la NASA (26/12/2026): catálogo público de tomas de minerales sobre una cuadrícula (sin internet: CMR simulado)."""
import pytest


@pytest.fixture
def cliente(monkeypatch):
    import emit
    from fastapi.testclient import TestClient
    from main import app        # dentro de la prueba: ver tests/test_acceso.py

    class R:
        def __init__(self, j):
            self._j = j

        def raise_for_status(self):
            pass

        def json(self):
            return self._j

    def falso(url, params=None, timeout=None):
        base = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-"
        ent = [{"time_start": t, "cloud_cover": n, "title": f"EMIT_L2B_MIN_002_{k}", "granule_size": "117.3",
                "links": [{"href": f"{base}protected/EMITL2BMIN.002/x/x.nc"}, {"href": f"{base}protected/EMITL2BMIN.002/x/x_MINUNCERT.nc"},
                          {"href": f"{base}public/EMITL2BMIN.002/x/x.png"}]}
               for k, (t, n) in enumerate([("2026-11-23T15:39:23.000Z", "71"), ("2026-04-30T14:56:16.000Z", "12"),
                                           ("2026-04-30T14:56:16.000Z", "12"), ("2025-08-01T10:00:00.000Z", "5")])]
        return R({"feed": {"entry": ent}})

    emit._cache.clear()
    monkeypatch.setattr(emit.requests, "get", falso)
    return TestClient(app)


def test_cobertura_emit(cliente):
    r = cliente.get("/emit/cobertura", params={"sur": -15.375, "oeste": -75.375, "norte": -15.25, "este": -75.25})
    assert r.status_code == 200
    d = r.json()
    assert d["n_tomas"] == 3 and d["n_despejadas"] == 2           # la toma repetida cuenta una vez
    assert d["mejor"]["nubes"] == 5 and d["ultima"]["fecha_utc"] == "2026-11-23T15:39:23"
    assert d["mejor"]["vista_previa"].endswith(".png") and "MINUNCERT" not in d["mejor"]["nc"]
    assert "search.earthdata.nasa.gov" in d["earthdata_search"]


def test_cobertura_emit_fuera_del_peru(cliente):
    assert cliente.get("/emit/cobertura", params={"sur": 10, "oeste": -75, "norte": 11, "este": -74}).status_code == 422


# ---- mapa de minerales por píxel (27/12/2026): sin internet, con un NetCDF sintético en la misma estructura que la NASA
def test_clases_de_la_biblioteca_emit():
    import emit
    casos = {("carbonate_dolomite", 2): "dolomita", ("carbonate_calcite+dolomite.5", 2): "cal_dol",
             ("carbonate_calcite", 2): "calcita", ("talc+calcite.parkcity", 2): "ferromag",
             ("kaolgrp_kaolinite_wxl", 2): "caolinita", ("alunite.5+kaol.5", 2): "alunita",
             ("micagrp_biotite", 2): "ferromag", ("micagrp_vermiculite_GDS458", 2): "vermiculita",
             ("micagrp_illite", 2): "illita", ("organic_vegetation-dry-grass-golden", 2): "vegetacion",
             ("fe3+_hematite.fine.gr.gds76", 1): "hematita", ("fe3+_hematite.1+goethite.9hg1", 1): "goetita",
             ("fe3+_hematite.4+goeth.1+qtz", 1): "hematita", ("fe3+_sulfate_kjarosite200", 1): "jarosita",
             ("fe2+_pyroxene_augite", 1): "fe2_mafico", ("fe2+_olivine-fine-gr", 1): "fe2_mafico",
             ("fe2+_chlorite.clinochlor", 1): "fe2_clorita", ("fe2+_feldspar_orthoclase", 1): "feldespato",
             ("sulfide_pyrite", 1): "sulfuros", ("organic_green_plastic_tarp_1um", 1): "otros"}
    for (nombre, grupo), esperado in casos.items():
        assert emit.clase_de(nombre, grupo) == esperado, nombre


def test_minerales_sin_cuenta_y_token_vencido(cliente, monkeypatch):
    import base64
    import json
    import emit
    monkeypatch.delenv("EARTHDATA_TOKEN", raising=False)
    r = cliente.get("/emit/minerales", params={"sur": -15.375, "oeste": -75.375, "norte": -15.25, "este": -75.25})
    assert r.status_code == 424 and "EARTHDATA_TOKEN" in r.json()["detail"]
    viejo = "x." + base64.urlsafe_b64encode(json.dumps({"exp": 1700000000}).encode()).decode().rstrip("=") + ".y"
    monkeypatch.setenv("EARTHDATA_TOKEN", viejo)
    inf = emit.token_info()
    assert inf["token_vencido"] and not inf["con_cuenta"] and inf["token_vence"] == "2023-11-14"
    r = cliente.get("/emit/minerales", params={"sur": -15.375, "oeste": -75.375, "norte": -15.25, "este": -75.25})
    assert r.status_code == 424 and "venció" in r.json()["detail"]


def test_minerales_por_pixel_con_archivo_sintetico(tmp_path, monkeypatch):
    import base64
    import io
    import json
    import h5py
    import numpy as np
    import emit
    # toma de 20 × 20 píxeles de swath; la grilla orto (0,001°) es el mismo arreglo girado (como hace la GLT de la NASA)
    ruta = tmp_path / "toma.nc"
    o0, n0, paso = -75.40, -15.20, 0.001
    with h5py.File(ruta, "w") as h:
        h.attrs["geotransform"] = np.array([o0, paso, 0.0, n0, 0.0, -paso])
        h.attrs["time_coverage_start"] = b"2025-08-30T14:59:29+0000"
        md = h.create_group("mineral_metadata")
        nombres = ["fe3+_hematite.fine.gr.gds76", "carbonate_dolomite", "carbonate_calcite", "organic_vegetation-dry-grass-golden"]
        md["index"] = np.array([2, 184, 215, 97], np.uint32)
        md["name"] = np.array([n.encode() for n in nombres], dtype=h5py.string_dtype())
        md["group"] = np.array([1, 2, 2, 2], np.uint32)
        g2 = np.full((20, 20), 97, np.int16)
        g2[:, :10] = 184                       # mitad izquierda del swath: dolomita
        g2[:5, 10:] = 215                      # franja de calcita
        g1 = np.zeros((20, 20), np.int16)
        g1[15:, :] = 2                         # hematita abajo
        h["group_1_mineral_id"] = g1
        h["group_2_mineral_id"] = g2
        h["group_1_band_depth"] = np.full((20, 20), 0.05, np.float32)
        h["group_2_band_depth"] = np.full((20, 20), 0.1, np.float32)
        yy, xx = np.mgrid[0:20, 0:20]
        loc = h.create_group("location")
        loc["glt_x"] = (xx + 1).astype(np.int32)
        loc["glt_y"] = (yy + 1).astype(np.int32)

    class Local(io.FileIO):
        def __init__(self, url, token):
            super().__init__(str(ruta), "r")
            self.leidos = ruta.stat().st_size

    monkeypatch.setattr(emit, "_Remoto", Local)
    monkeypatch.setattr(emit, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setenv("EARTHDATA_TOKEN", "x." + base64.urlsafe_b64encode(json.dumps({"exp": 4102444800}).encode()).decode().rstrip("=") + ".y")
    toma = {"titulo": "EMIT_L2B_MIN_002_PRUEBA", "fecha_utc": "2025-08-30T14:59:29", "nubes": 0.0, "nc": "https://x/toma.nc"}
    monkeypatch.setattr(emit, "cobertura", lambda *a: {"tomas": [toma], "mejor": toma})
    emit._cache.clear(); emit._ram.clear(); emit._resultados.clear()
    r = emit.minerales(-15.22, -75.40, -15.20, -75.38)      # el recuadro = los 20 × 20 píxeles
    assert r["cubre_pct"] == 100.0
    assert [round(v, 3) for v in r["bbox"]] == [-15.22, -75.4, -15.2, -75.38]
    g2 = {c["clave"]: c["pct"] for c in r["clases"]["g2"]}
    assert g2 == {"dolomita": 50.0, "calcita": 12.5, "vegetacion": 37.5}
    g1 = {c["clave"]: c["pct"] for c in r["clases"]["g1"]}
    assert g1 == {"hematita": 25.0} and r["clases"]["g1_sin_deteccion_pct"] == 75.0
    assert r["capas"]["g2"].startswith("data:image/png;base64,")
    assert r["espectros"]["g2"][0]["nombre"] == "carbonate_dolomite"
    assert r["area"] == "recuadro" and r["desde_copia"] is False
    assert list((tmp_path / "cache" / "tomas").glob("*.npz"))   # la toma COMPLETA queda guardada: una toma no cambia

    # 2) la toma se lee UNA vez: otra área de la misma toma sale de la copia (sin volver a la NASA)
    class SinRed:
        def __init__(self, *a):
            raise AssertionError("no debía volver a leer la toma")
    monkeypatch.setattr(emit, "_Remoto", SinRed)
    emit._ram.clear()                                        # ni siquiera en memoria: sale del disco
    r2 = emit.minerales(-15.22, -75.40, -15.21, -75.39)     # cuarto inferior izquierdo: dolomita y hematita
    assert r2["desde_copia"] is True and r2["mb_leidos"] == 0.0
    assert {c["clave"]: c["pct"] for c in r2["clases"]["g2"]} == {"dolomita": 100.0}
    assert {c["clave"]: c["pct"] for c in r2["clases"]["g1"]} == {"hematita": 50.0}

    # 3) RECORTE AL POLÍGONO (concesión / petitorio): mitad izquierda; cifras solo dentro, fuera transparente
    def caja(o, s_, e, n):
        return {"type": "Polygon", "coordinates": [[[o, s_], [e, s_], [e, n], [o, n], [o, s_]]]}
    zonas = [
        {"unidad": "Fm. Arriba", "clase": "B", "geometria": caja(-75.40, -15.21, -75.38, -15.20)},   # mitad de arriba
        {"unidad": "Fm. Abajo", "clase": "C", "geometria": caja(-75.40, -15.215, -75.39, -15.21)},
        {"unidad": "Fm. Abajo", "clase": "A", "geometria": caja(-75.40, -15.22, -75.39, -15.215)},
        {"unidad": "Fm. Fuera", "clase": "A", "geometria": caja(-75.39, -15.22, -75.38, -15.21)},     # fuera del polígono
    ]
    r3 = emit.minerales(-15.22, -75.40, -15.20, -75.38, poligono=caja(-75.40, -15.22, -75.39, -15.20), zonas=zonas)
    assert r3["area"] == "poligono" and r3["cubre_pct"] == 100.0
    assert abs(r3["ha_area"] - 200 * r3["pixel_ha"]) < 0.5
    assert {c["clave"]: c["pct"] for c in r3["clases"]["g2"]} == {"dolomita": 100.0}     # sin la calcita de la derecha
    assert {c["clave"]: c["pct"] for c in r3["clases"]["g1"]} == {"hematita": 25.0}
    from PIL import Image
    png = Image.open(io.BytesIO(base64.b64decode(r3["capas"]["g2"].split(",", 1)[1])))
    alfa = np.asarray(png)[..., 3]
    assert (alfa[:, :10] > 0).all() and (alfa[:, 10:] == 0).all()
    # 4) MINERALES POR UNIDAD: las zonas de la misma unidad se juntan (mejor clase); lo de fuera no aparece
    uds = {u["unidad"]: u for u in r3["unidades"]}
    assert set(uds) == {"Fm. Arriba", "Fm. Abajo"}
    assert uds["Fm. Abajo"]["clase"] == "A" and uds["Fm. Arriba"]["clase"] == "B"
    assert {c["clave"]: c["pct"] for c in uds["Fm. Abajo"]["g1"]} == {"hematita": 50.0}
    assert uds["Fm. Arriba"]["g1"] == [] and uds["Fm. Arriba"]["g1_sin_deteccion_pct"] == 100.0
    assert abs(uds["Fm. Arriba"]["ha"] - 100 * r3["pixel_ha"]) < 0.5


def test_estado_avisa_el_vencimiento_del_token(monkeypatch):
    import base64
    import json
    from datetime import datetime, timedelta, timezone
    import emit
    vence = datetime.now(timezone.utc) + timedelta(days=5, hours=2)
    tok = "x." + base64.urlsafe_b64encode(json.dumps({"exp": int(vence.timestamp())}).encode()).decode().rstrip("=") + ".y"
    monkeypatch.setenv("EARTHDATA_TOKEN", tok)
    t = emit.token_info()
    assert t["con_cuenta"] is True and t["token_vencido"] is False and t["dias"] in (5, 6)
    assert tok not in json.dumps(t)                        # nunca devuelve el token
    import main
    assert main._token_earthdata()["token_vence"] == vence.strftime("%Y-%m-%d")


def test_laptop_pide_emit_al_servidor_en_internet_y_si_no_responde_lee_aqui(monkeypatch):
    """27/12/2026: en la laptop la NASA bajaba a ~20–70 KB/s (274 s por toma); el servidor en internet la lee en ~10 s
    y la laptop solo baja el resultado (~30 KB). Si el servidor no responde, se lee aquí y no se le pregunta en 5 min."""
    import emit
    monkeypatch.setattr(emit, "_servidor_emit", lambda: "" if emit.time.time() < emit._srv["caido_hasta"] else "https://srv")
    emit._resultados.clear(); emit._srv["caido_hasta"] = 0.0
    pedidos = []

    class R:
        def __init__(self, codigo, j):
            self.status_code, self._j = codigo, j

        def json(self):
            return self._j

    def responde(metodo, url, timeout=None, **kw):
        pedidos.append((metodo, url, kw.get("json")))
        return R(200, {"titulo": "T", "capas": {}, "clases": {}, "desde_copia": True})
    monkeypatch.setattr(emit.requests, "request", responde)
    zonas = [{"unidad": "Fm. X", "clase": "A", "geometria": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}}]
    r = emit.minerales(-12.25, -75.375, -12.125, -75.25, zonas=zonas)
    assert r["via"] == "servidor en internet"
    assert pedidos[0][0] == "POST" and pedidos[0][1] == "https://srv/emit/minerales" and pedidos[0][2]["zonas"] == zonas
    emit.minerales(-12.25, -75.375, -12.125, -75.25, zonas=zonas)      # el mismo pedido: de la memoria, sin volver a pedir
    assert len(pedidos) == 1
    # 422 del servidor (la toma no cubre el área) = el mismo error aquí, sin leer la NASA
    monkeypatch.setattr(emit.requests, "request", lambda *a, **k: R(422, {"detail": "no hay tomas EMIT sobre esta área"}))
    with pytest.raises(ValueError, match="no hay tomas"):
        emit.minerales(-12.0, -75.0, -11.9, -74.9)
    # servidor caído → se lee aquí (aquí sin token: SinCuenta) y no se le vuelve a preguntar en 5 min
    def caido(*a, **k):
        raise emit.requests.ConnectionError("sin conexión")
    monkeypatch.setattr(emit.requests, "request", caido)
    monkeypatch.delenv("EARTHDATA_TOKEN", raising=False)
    with pytest.raises(emit.SinCuenta):
        emit.minerales(-13.0, -76.0, -12.9, -75.9)
    assert emit._srv["caido_hasta"] > emit.time.time() + 200
    assert emit._servidor_emit() == ""
    emit._srv["caido_hasta"] = 0.0


def test_bloques_de_la_toma_se_piden_a_la_vez(monkeypatch):
    """Los bloques de 1 MB que cubren los mapas comprimidos se piden en paralelo, sin repetir los ya leídos."""
    import threading
    import emit
    r = emit._Remoto.__new__(emit._Remoto)
    r.bloques, r.leidos, r._lock = {3: b"x"}, 0, threading.Lock()
    pedidos = []
    monkeypatch.setattr(emit._Remoto, "_bloque", lambda self, i: pedidos.append(i) or b"")
    M = emit._Remoto.BLOQUE
    r.precargar([(2 * M + 10, 2 * M), (7 * M, 100), (None, 5), (9 * M, 0)])
    assert sorted(pedidos) == [2, 4, 7]                       # 2–4 sin el 3 (ya leído) y el 7


def test_cobertura_no_se_traba_al_precargar(cliente, monkeypatch):
    """27/12/2026: la 2.ª consulta de la misma cuadrícula (de la memoria) llamaba a _precargar con el cerrojo tomado y
    el servidor quedaba trabado (threading.Lock no es reentrante). _precargar debe poder tomar el cerrojo."""
    import emit
    llamadas = []

    def precargar(toma):
        assert emit._cerrojo.acquire(timeout=2), "el cerrojo seguía tomado"
        emit._cerrojo.release()
        llamadas.append(toma["titulo"] if toma else None)
    monkeypatch.setattr(emit, "_precargar", precargar)
    q = "/emit/cobertura?sur=-15.2&oeste=-75.4&norte=-15.1&este=-75.3"
    assert cliente.get(q).status_code == 200          # calculada
    assert cliente.get(q).status_code == 200          # de la memoria
    assert len(llamadas) == 2
