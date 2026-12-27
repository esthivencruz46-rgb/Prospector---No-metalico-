"""Servidor de respaldo de GEOCATMIN (geocatmin_rmi._SesionGeocatmin): si el principal da 502, la consulta se repite
en el respaldo (solo para los servicios que este tiene) y los campos vuelven en MAYÚSCULAS."""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import geocatmin_rmi as g


class _Caido(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(502)
        self.end_headers()

    do_POST = do_GET

    def log_message(self, *a):
        pass


class _Respaldo(BaseHTTPRequestHandler):
    pedidos: list[str] = []

    def do_GET(self):
        _Respaldo.pedidos.append(self.path)
        cuerpo = json.dumps({"objectIdFieldName": "objectid", "fields": [{"name": "unidad"}],
                             "features": [{"attributes": {"objectid": 1, "unidad": "Formación Chimú"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(cuerpo)

    do_POST = do_GET

    def log_message(self, *a):
        pass


def _servir(h):
    s = HTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


@pytest.fixture
def servidores(monkeypatch):
    a, b = _servir(_Caido), _servir(_Respaldo)
    principal = f"http://127.0.0.1:{a.server_port}/arcgis/rest/services"
    respaldo = f"http://127.0.0.1:{b.server_port}/arcgis/rest/services"
    monkeypatch.setattr(g, "BASE", principal)
    monkeypatch.setattr(g, "PRINCIPAL", principal)
    monkeypatch.setattr(g, "RESPALDO", respaldo)
    monkeypatch.setitem(g.ESTADO_RESPALDO, "caido_hasta", 0.0)
    _Respaldo.pedidos.clear()
    yield principal
    a.shutdown()
    b.shutdown()


def test_geologia_va_al_respaldo_en_mayusculas(servidores):
    j = g._get(f"{servidores}/SERV_GEOLOGIA_50K_INTEGRADA/MapServer/7/query", {"where": "1=1", "f": "json"})
    assert j["features"][0]["attributes"] == {"OBJECTID": 1, "UNIDAD": "Formación Chimú"}
    assert j["objectIdFieldName"] == "OBJECTID" and j["fields"][0]["name"] == "UNIDAD"
    assert _Respaldo.pedidos and g.ESTADO_RESPALDO["caido_hasta"] > time.time()


def test_catastro_no_tiene_respaldo(servidores):
    with pytest.raises(Exception):
        g._get(f"{servidores}/SERV_CATASTRO_MINERO_WGS84/MapServer/0/query", {"where": "1=1", "f": "json"})
    assert not _Respaldo.pedidos


def test_sin_respaldo_con_el_simulado(monkeypatch):
    # con GEOCATMIN_BASE apuntando al simulado (pruebas) nunca se desvía
    monkeypatch.setattr(g, "BASE", "http://127.0.0.1:8799/arcgis/rest/services")
    assert g._url_respaldo("http://127.0.0.1:8799/arcgis/rest/services/SERV_GEOLOGIA_50K_INTEGRADA/MapServer/7") is None


class _Bueno(BaseHTTPRequestHandler):
    def do_GET(self):
        cuerpo = json.dumps({"features": [{"attributes": {"OBJECTID": 9}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(cuerpo)

    do_POST = do_GET

    def log_message(self, *a):
        pass


class _RespaldoConError(BaseHTTPRequestHandler):
    def do_GET(self):
        cuerpo = json.dumps({"error": {"code": 400, "message": "Invalid or missing input parameters.", "details": []}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(cuerpo)

    do_POST = do_GET

    def log_message(self, *a):
        pass


def test_respaldo_con_error_vuelve_al_principal(monkeypatch):
    """26/12/2026: el respaldo es un espejo parcial (SERV_AREA_RESERVADA 6 y 21 dan «Invalid or missing input
    parameters» con HTTP 200): durante la ventana de «principal caído», si el respaldo responde con error se pregunta
    al principal."""
    a, b = _servir(_Bueno), _servir(_RespaldoConError)
    principal = f"http://127.0.0.1:{a.server_port}/arcgis/rest/services"
    monkeypatch.setattr(g, "BASE", principal)
    monkeypatch.setattr(g, "PRINCIPAL", principal)
    monkeypatch.setattr(g, "RESPALDO", f"http://127.0.0.1:{b.server_port}/arcgis/rest/services")
    monkeypatch.setitem(g.ESTADO_RESPALDO, "caido_hasta", time.time() + 60)
    try:
        j = g._get(f"{principal}/SERV_AREA_RESERVADA/MapServer/6/query", {"where": "1=1", "f": "json"})
        assert j["features"][0]["attributes"]["OBJECTID"] == 9
    finally:
        a.shutdown()
        b.shutdown()
