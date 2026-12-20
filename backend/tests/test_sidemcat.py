"""Lector del reporte PDF de SIDEMCAT (concesiones que ya no están en GEOCATMIN)."""
import base64

import fitz
from fastapi.testclient import TestClient

import sidemcat
from main import app


def _pdf(lineas: list[str]) -> bytes:
    doc = fitz.open()
    pg = doc.new_page()
    y = 50
    for ln in lineas:
        pg.insert_text((40, y), ln, fontsize=9)
        y += 14
    return doc.tobytes()


REPORTE = [
    "SIDEMCAT - REPORTE DE DERECHO MINERO",
    "Código: 01-00135-23     Nombre: SANTA ROSA DOS",
    "Estado: EXTINGUIDO",
    "Zona: 18",
    "COORDENADAS UTM DE LOS VÉRTICES",
    "Vértice   PSAD56 Norte   PSAD56 Este    WGS84 Norte    WGS84 Este",
    "1   8,481,368.00   376,221.00   8,481,000.00   376,000.00",
    "2   8,481,368.00   377,221.00   8,481,000.00   377,000.00",
    "3   8,479,368.00   377,221.00   8,479,000.00   377,000.00",
    "4   8,479,368.00   376,221.00   8,479,000.00   376,000.00",
]


def test_dos_datums_elige_wgs84():
    r = sidemcat.leer(_pdf(REPORTE))
    assert r["datum"] == "WGS84"
    assert r["zona"] == 18
    assert r["codigo"] == "010013523"
    assert r["nombre"] == "SANTA ROSA DOS"
    assert r["vertices"] == [[376000, 8481000], [377000, 8481000], [377000, 8479000], [376000, 8479000]]
    assert r["estado"].startswith("extinguida")


def test_un_datum_psad_y_numeros_con_espacios():
    r = sidemcat.analizar_texto("\n".join([
        "DERECHO MINERO: LA ÑUSTA", "Datum PSAD56  Zona 17",
        "Vértice  Este  Norte",
        "1  612 000,00  9 100 000,00", "2  613 000,00  9 100 000,00", "3  613 000,00  9 099 000,00",
        "4  612 000,00  9 100 000,00",
    ]))
    assert r["datum"] == "PSAD56" and r["zona"] == 17 and r["nombre"] == "LA ÑUSTA"
    assert r["vertices"] == [[612000, 9100000], [613000, 9100000], [613000, 9099000]]


def test_endpoint_y_no_pdf():
    cl = TestClient(app)
    r = cl.post("/concesiones/leer_pdf", json={"pdf": base64.b64encode(_pdf(REPORTE)).decode()})
    assert r.status_code == 200 and len(r.json()["vertices"]) == 4
    r = cl.post("/concesiones/leer_pdf", json={"pdf": base64.b64encode(b"hola").decode()})
    assert r.status_code == 422
    # la concesión se crea con el estado del reporte
    r = cl.post("/concesiones/manual", json={"nombre": "SANTA ROSA DOS", "codigo": "010013523", "zona": 18, "datum": "WGS84",
                                             "vertices": [[376000, 8481000], [377000, 8481000], [377000, 8479000]],
                                             "estado": "extinguida (según el reporte)", "origen": "Reporte SIDEMCAT (PDF)"})
    assert r.status_code == 200 and r.json()["estado"].startswith("extinguida") and "SIDEMCAT" in r.json()["fuente"]


def test_formato_resumen_sidemcat():
    """Formato real del «Resumen del derecho minero» (campos sin dos puntos, zona en la fila de la carta, dos datums)."""
    r = sidemcat.analizar_texto("\n".join([
        "                RESUMEN DEL DERECHO MINERO",
        "   Código                  01000013Y01             Nombre        SANTA ROSA",
        "  Fecha de Formulación      18/05/1878                    Situación        EXTINGUIDO",
        "   Estado               TITULADO(CONCESION)   Tipo           DENUNCIO",
        "Cartas",
        "       Código                 Descripción                       Zona UTM",
        "      31-R             ORCOPAMPA                     19",
        "         Coordenadas UTM PSAD56       Coordenadas WGS84",
        "  Vertice       Norte            Este              Norte              Este",
        "    1      8,308,371.23      789,874.06       8,308,001.05       789,647.34",
        "    2      8,308,279.05      789,733.62       8,307,908.87       789,506.91",
        "    3      8,308,349.28      789,687.53       8,307,979.10       789,460.82",
        "    4      8,308,441.46      789,827.97       8,308,071.28       789,601.25",
    ]))
    assert r["codigo"] == "01000013Y01" and r["nombre"] == "SANTA ROSA" and r["zona"] == 19
    assert r["datum"] == "WGS84" and r["vertices"][0] == [789647.34, 8308001.05]
    assert r["estado"].startswith("EXTINGUIDO") and not r["avisos"]
