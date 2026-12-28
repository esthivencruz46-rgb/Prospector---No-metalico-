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


def test_geocatmin_cae_a_mitad_y_la_cuadricula_conserva_su_fila(tmp_path, monkeypatch):
    # 26/12/2026: GEOCATMIN devolvió 502 a mitad y 289 cuadrículas quedaron sin catastro. Ahora recuperan su fila anterior
    # (marcada «desactualizada») y quedan pendientes; la que ya no sobrevive sale de censo_tipos sin quedar pendiente.
    monkeypatch.setattr(ar, "DATOS", tmp_path)
    vieja = {"ok": True, "util_pct_celda": 40, "ha_util": {"A": 100, "B": 0}}
    ar.escribir("censo_libres.json", {"celdas": {
        "falla": {"ok": False, "avisos": ["No respondió el catastro minero"]},     # lo que dejó censo_libres
        "bien": {"ok": True, "util_pct_celda": 50, "ha_util": {"A": 5, "B": 0}},
        "ya_no": {"ok": True, "util_pct_celda": 0.2, "ha_util": {"A": 5, "B": 0}}}})
    ar.escribir("censo_tipos.json", {"celdas": {"bien": {"ok": True, "zonas": []}}})
    respaldo = {"censo_libres.json": {"falla": vieja, "bien": vieja, "ya_no": vieja},
                "censo_tipos.json": {"falla": {"ok": True, "zonas": [1]}, "bien": {"ok": True, "zonas": [2]},
                                     "ya_no": {"ok": True, "zonas": [3]}}}
    pend = ar.conservar(respaldo)
    assert pend == {"falla"}
    lib = ar.leer("censo_libres.json")["celdas"]
    tip = ar.leer("censo_tipos.json")["celdas"]
    assert lib["falla"] == {**vieja, "desactualizada": True}
    assert lib["bien"]["util_pct_celda"] == 50 and "desactualizada" not in lib["bien"]
    assert tip["falla"] == {"ok": True, "zonas": [1], "desactualizada": True}
    assert tip["bien"] == {"ok": True, "zonas": []}
    assert "ya_no" not in tip


def test_calendario_04_01_2027_y_cada_5_dias():
    from datetime import datetime as dt
    previo = {"fecha": "2026-12-27 18:06", "pendientes": []}
    # antes del 04/01/2027 no toca (aunque pasen 7 días)
    assert ar.toca_programado(previo, dt(2027, 1, 3, 23, 59))[0] is False
    assert "04/01/2027" in ar.toca_programado(previo, dt(2027, 1, 3, 9, 0))[1]
    # el 04/01 sí; hecha ese día, la segunda vez (tarea + Abrir Prospector.bat) ya no
    assert ar.toca_programado(previo, dt(2027, 1, 4, 10, 0))[0] is True
    hecha = {"fecha": "2027-01-04 10:40", "pendientes": []}
    assert ar.toca_programado(hecha, dt(2027, 1, 4, 18, 0))[0] is False
    assert ar.toca_programado(hecha, dt(2027, 1, 8, 23, 0))[0] is False
    assert ar.toca_programado(hecha, dt(2027, 1, 9, 10, 0))[0] is True          # cada 5 días: 09/01, 14/01…
    assert ar.fecha_programada(dt(2027, 1, 16, 12, 0)) == dt(2027, 1, 14)
    # laptop apagada el 09/01: se hace al prenderla el 11/01
    assert ar.toca_programado(hecha, dt(2027, 1, 11, 8, 0))[0] is True
    # pendientes (INGEMMET no respondió): se reintenta al día siguiente, fuera del calendario
    con_pend = {"fecha": "2027-01-04 10:40", "pendientes": ["14e1-SE"]}
    assert ar.toca_programado(con_pend, dt(2027, 1, 4, 20, 0))[0] is False
    assert ar.toca_programado(con_pend, dt(2027, 1, 5, 11, 0))[0] is True
    # corrida cortada a mitad: siempre
    assert ar.toca_programado(hecha, dt(2027, 1, 5, 11, 0), cortada=True)[0] is True


def test_con_bateria_no_empieza_aunque_toque(tmp_path, monkeypatch, capsys):
    import json
    from datetime import datetime as dt
    estado = tmp_path / "actualizacion_ranking.json"
    estado.write_text(json.dumps({"fecha": "2026-11-20 10:00", "pendientes": []}), encoding="utf-8")
    monkeypatch.setattr(ar, "ESTADO", estado)
    monkeypatch.setattr(ar, "CERROJO", tmp_path / "actualizacion_ranking.lock")
    monkeypatch.setattr(ar, "FILAS", tmp_path / "actualizacion_ranking_filas.json")
    monkeypatch.setattr(ar, "PROGRAMA_DESDE", dt(2026, 12, 1))            # ya pasó una fecha programada: toca
    monkeypatch.setattr(ar, "con_bateria", lambda: True)
    monkeypatch.setattr(ar, "foto_catastro", lambda: (_ for _ in ()).throw(AssertionError("no debía empezar")))
    monkeypatch.setattr(ar.sys, "argv", ["actualizar_ranking.py", "--programado", "--publicar"])
    assert ar.main() == 0
    assert "batería" in capsys.readouterr().out
    assert not (tmp_path / "actualizacion_ranking.lock").exists()
    assert isinstance(ar.con_bateria.__call__(), bool)
