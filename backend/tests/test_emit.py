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
