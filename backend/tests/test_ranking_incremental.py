"""Actualización incremental del ranking (26/12/2026, scripts/actualizar_ranking.py): qué cambió entre dos «fotos»
de GEOCATMIN y qué cuadrículas 1:25 000 hay que recalcular (sin internet)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import actualizar_ranking as ar  # noqa: E402

CAJA_CANETE = [-76.40, -13.10, -76.39, -13.09]       # un derecho chico junto a la planta


def test_comparar_por_contenido_y_no_por_objectid():
    viejo = {"0:A": ["h1", *CAJA_CANETE], "0:B": ["h2", -76.0, -14.0, -75.99, -13.99]}
    # A cambió de estado (otro hash); B solo cambió de clave (INGEMMET recargó la capa): no cuenta
    nuevo = {"0:A": ["h1x", *CAJA_CANETE], "0:B2": ["h2", -76.0, -14.0, -75.99, -13.99]}
    cajas, grandes, nn, nq = ar.comparar(viejo, nuevo)
    assert (nn, nq) == (1, 1) and cajas == [CAJA_CANETE, CAJA_CANETE] and grandes == []
    assert ar.comparar(viejo, dict(viejo)) == ([], [], 0, 0)


def test_cuadriculas_afectadas_con_margen():
    c = ar.celdas_afectadas([CAJA_CANETE], [])
    assert c == {"27k4-NO"}                               # la planta está en 27k4-NO; el margen de ~1 km no llega a la vecina
    lejos = ar.celdas_afectadas([[-70.0, -15.0, -69.99, -14.99]], [])
    assert not (c & lejos)


def test_poligono_enorme_solo_donde_cambio_el_borde():
    # faja de 3° × 0,1°: cambia solo un extremo → no se recalculan las ~70 cuadrículas que cruza
    viejo = [[[-78.0, -12.0], [-75.0, -12.0], [-75.0, -12.1], [-78.0, -12.1], [-78.0, -12.0]]]
    nuevo = [[[-78.0, -12.0], [-74.9, -12.0], [-74.9, -12.1], [-78.0, -12.1], [-78.0, -12.0]]]
    c = ar.celdas_afectadas([], [(viejo, nuevo)])
    assert 1 <= len(c) <= 6
