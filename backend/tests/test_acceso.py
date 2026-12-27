"""Clave de la app web (acceso.py + middleware de main.py). La clave real no está en el repositorio:
las pruebas usan otra con CLAVE_WEB."""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from fastapi.testclient import TestClient

import acceso

# main se importa DENTRO de la prueba: este archivo se recoge antes que test_api.py y, si importara main aquí,
# geocatmin_rmi quedaría apuntando al GEOCATMIN real en vez del simulado que test_api.py configura.
_WEB = Path(__file__).resolve().parent.parent / "web"


@pytest.fixture
def cli(monkeypatch):
    from main import app
    if not (_WEB / "index.html").exists():
        pytest.skip("sin compilación web")
    monkeypatch.setenv("CLAVE_WEB", "prueba-123")
    monkeypatch.setattr(acceso, "_fallos", {})
    return TestClient(app)


def test_pide_la_clave(cli):
    r = cli.get("/")
    assert r.status_code == 401 and "Clave de acceso" in r.text and 'action="/acceso"' in r.text
    js = next((_WEB / "assets").glob("*.js")).name
    assert cli.get(f"/assets/{js}").status_code == 401
    # lo público sigue público: API, salud e íconos
    assert cli.get("/health").status_code == 200
    assert cli.get("/icon-192.png").status_code == 200


def test_clave_incorrecta_y_bloqueo(cli, monkeypatch):
    monkeypatch.setattr(acceso, "MAX_FALLOS", 2)
    r = cli.post("/acceso", data={"clave": "otra"}, follow_redirects=False)
    assert r.status_code == 401 and "Clave incorrecta" in r.text and acceso.COOKIE not in r.cookies
    cli.post("/acceso", data={"clave": "otra2"}, follow_redirects=False)
    r = cli.post("/acceso", data={"clave": "prueba-123"}, follow_redirects=False)
    assert r.status_code == 429


def test_clave_correcta_abre_la_app(cli):
    r = cli.post("/acceso", data={"clave": " prueba-123 "}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert "httponly" in r.headers["set-cookie"].lower()
    r = cli.get("/")
    assert r.status_code == 200 and "assets/index-" in r.text
    js = next((_WEB / "assets").glob("*.js")).name
    assert cli.get(f"/assets/{js}").status_code == 200
    assert cli.get("/acceso", follow_redirects=False).status_code == 303
    # salir borra la cookie
    cli.get("/salir")
    assert cli.get("/").status_code == 401


def test_cookie_falsa_no_entra(cli):
    cli.cookies.set(acceso.COOKIE, "0" * 64)
    assert cli.get("/").status_code == 401


def test_huella_no_es_la_clave():
    # la huella guardada es una sha256 (64 hex), nunca texto legible
    assert len(acceso.HUELLA) == 64 and all(c in "0123456789abcdef" for c in acceso.HUELLA)
