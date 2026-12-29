"""PERFIL GEOLÓGICO A–A' (28/12/2026, pedido del usuario: «en la zona de petitorio o concesión… un perfil geológico…
ten en cuenta rumbo y buzamiento aparente; las sedimentarias y metamórficas se basan en eso; las plutónicas tienen una
forma irregular que poco a poco se mete en la roca»). Sin internet: GEOCATMIN simulado (zona −75.66…−75.54 /
−11.65…−11.55 de mock_geocatmin: franjas N–S Chimú · Santa · Carhuaz · Farrat · Carhuaz · aluvial · tonalita, falla
normal y sinclinal) y relieve sintético."""
import base64
import io
import math
import os
import socket
import subprocess
import sys
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import geocatmin_rmi as g
import laminas as L
import perfil
import relieve
from main import app

PUERTO = 8796
LINEA = [[-75.655, -11.60], [-75.545, -11.60]]          # O → E (azimut 90°), ~12 km
POLIGONO = {"type": "Polygon", "coordinates": [[[-75.62, -11.62], [-75.58, -11.62], [-75.58, -11.58], [-75.62, -11.58],
                                                [-75.62, -11.62]]]}


def _dem_falso(sur, oeste, norte, este):
    """Lomas suaves alrededor de 3 000 m."""
    n0, o0 = norte, oeste
    filas, cols = max(int((norte - sur) / relieve.PX), 2), max(int((este - oeste) / relieve.PX), 2)
    ff, cc = np.indices((filas, cols))
    lon = o0 + (cc + 0.5) * relieve.PX
    lat = n0 - (ff + 0.5) * relieve.PX
    z = 3000 + 120 * np.cos((lon + 75.6) * 70) + 40 * np.sin((lat + 11.6) * 90)
    return z.astype(np.float32), (n0, o0)


@pytest.fixture(scope="module", autouse=True)
def simulado():
    p = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(__file__), "mock_geocatmin.py"), str(PUERTO)])
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", PUERTO), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(g, "BASE", f"http://127.0.0.1:{PUERTO}/arcgis/rest/services")
        mp.setattr(relieve, "dem", _dem_falso)
        mp.setattr(L, "_fondo", lambda mr, tipo: Image.new("RGBA", (mr.W, mr.H), (255, 255, 255, 255)))
        perfil._CACHE.clear()
        yield
        perfil._CACHE.clear()
    p.terminate()


def test_buzamiento_aparente_y_direccion():
    # el corte va hacia el E (90°): una capa que buza al E muestra todo su buzamiento hacia A'; al O, hacia A
    assert perfil.buz_aparente(40, 90, 90) == pytest.approx(40)
    assert perfil.buz_aparente(40, 270, 90) == pytest.approx(-40)
    # rumbo paralelo al corte: la capa se ve horizontal
    assert abs(perfil.buz_aparente(40, 0, 90)) < 1e-6
    # 45° entre la dirección de buzamiento y el corte: tan δa = tan δ · cos 45°
    assert perfil.buz_aparente(40, 135, 90) == pytest.approx(math.degrees(math.atan(math.tan(math.radians(40)) * math.cos(math.radians(45)))))
    assert perfil.buz_aparente(90, 90, 90) == 90 and perfil.buz_aparente(90, 0, 90) == 90
    # dirección de buzamiento: letras → perpendicular al rumbo más cercana; vacío → regla de la mano derecha
    assert perfil.dir_buzamiento(0, "E") == 90 and perfil.dir_buzamiento(0, "O") == 270 and perfil.dir_buzamiento(0, "W") == 270
    assert perfil.dir_buzamiento(0, "") == 90 and perfil.dir_buzamiento(30, "NO") == 300
    assert perfil.cuadrante(60) == "N60°E" and perfil.cuadrante(300) == "N60°O" and perfil.cardinal(90) == "E"


def test_tipos_de_falla_pliegue_y_unidad():
    f = perfil.tipo_falla({"CODI": 1101})
    assert (f["tipo"], f["certeza"]) == ("inversa", "observada")
    assert perfil.tipo_falla({"CODI": 1111})["tipo"] == "normal" and perfil.tipo_falla({"CODI": 1111})["certeza"] == "inferida"
    assert perfil.tipo_falla({"CODI": 1107})["tipo"] == "inversa_bajo"
    assert perfil.tipo_falla({"CODI": 1117})["tipo"] == "dextral"
    assert perfil.tipo_falla({"CODI": 1125, "CINEMATICA": "IxDx"})["tipo"] == "inversa_dextral"
    assert perfil.tipo_falla({"CODI": 1129})["tipo"] == "lineamiento"
    assert perfil.tipo_pliegue({"CODI": 1225})["tipo"] == "sinclinal"
    p = perfil.tipo_pliegue({"CODI": 1211})
    assert (p["tipo"], p["mod"], p["certeza"]) == ("anticlinal", "volcado", "inferido")
    c = perfil.clasificar
    assert c({"TIPO_UNIDAD": "Plutónica", "UNIDAD": "Súper Unidad Tiabaya", "LITO1": "Tonalita"})["tipo"] == "intrusivo"
    assert c({"TIPO_UNIDAD": "Sedimento", "CTG_UNIDAD": "Depósito", "UNIDAD": "Depósito eólico", "LITO1": "Arena"})["tipo"] == "cobertura"
    assert c({"TIPO_UNIDAD": "Volcánica", "UNIDAD": "Formación Castrovirreyna", "LITO1": "Andesita"})["tipo"] == "volcanico"
    assert c({"TIPO_UNIDAD": "Metasedimentaria", "UNIDAD": "Complejo Marañón", "LITO1": "Esquisto"})["tipo"] == "metamorfico"
    u = c({"TIPO_UNIDAD": "Sedimentaria", "UNIDAD": "Formación Santa", "LITO1": "Caliza", "GROSOR_I": "100 - 300"})
    assert (u["tipo"], u["trama"], u["espesor"], u["estrat"]) == ("sedimentario", "caliza", 200.0, True)
    # 1:100 000 (sin TIPO_UNIDAD): por la descripción y el código
    assert c({"UNIDAD": "Ks-gd", "NAME": "Ks-gd", "DESCRIP": "Granodioritas y tonalitas"}, "100K")["tipo"] == "intrusivo"
    assert c({"UNIDAD": "Q-al", "NAME": "Q-al", "DESCRIP": "Gravas"}, "100K")["tipo"] == "cobertura"


def test_perfil_con_el_simulado():
    c = TestClient(app)
    r = c.post("/perfil", json={"linea": LINEA, "ev": 1})
    assert r.status_code == 200, r.text
    d = r.json()["datos"]
    assert d["azimut_txt"] == "N90°E (090°)" and d["cardinal_a"] == "O" and d["cardinal_b"] == "E"
    tipos = {u["codigo"]: u["tipo"] for u in d["unidades"]}
    assert tipos["KsP-to"] == "intrusivo" and tipos["Qh-al"] == "cobertura" and tipos["Ki-sa"] == "sedimentario"
    # las 3 medidas de la carta (el punto litológico no cuenta) con su buzamiento APARENTE
    ap = sorted(m["aparente"] for m in d["medidas"] if m["origen"] == "directa")
    assert ap == [pytest.approx(-35, abs=0.2), pytest.approx(30, abs=0.2), pytest.approx(40, abs=0.2)]
    # la falla normal inferida (la vergencia E manda el sentido) y el lineamiento fuera
    assert len(d["fallas"]) == 1
    f = d["fallas"][0]
    assert (f["tipo"], f["certeza"], f["dir"], f["buz"]) == ("Falla normal", "inferida", "E", 65)
    assert f["aparente"] == pytest.approx(65, abs=0.5) and "vergencia" in f["criterio"]
    assert any("lineamiento" in a for a in d["avisos"])
    assert [p["tipo"] for p in d["pliegues"]] == ["sinclinal"]
    im = Image.open(io.BytesIO(base64.b64decode(r.json()["imagen"].split(",", 1)[1])))
    assert im.width > 600 and im.height > 300


def test_construccion_intrusivo_cobertura_y_bloques():
    S = perfil.Seccion({"linea": LINEA, "ev": 1})
    ui = next(u["id"] for u in S.U if u["tipo"] == "intrusivo")
    uc = next(u["id"] for u in S.U if u["tipo"] == "cobertura")
    # el intrusivo se ensancha con la profundidad (contacto ~78°) y deja una aureola en la roca encajonante
    fila_alta = int(np.argmax((S.lab == ui).any(axis=1)))
    ancho_arriba = int((S.lab[fila_alta + 6] == ui).sum())
    ancho_abajo = int((S.lab[S.H2 - 4] == ui).sum())
    assert ancho_abajo > ancho_arriba
    assert S.aur.any() and not (S.aur & S.intr).any()
    # la cobertura cuaternaria es una lente delgada bajo la topografía (30 m de aluvial o el mínimo visible)
    filas, cols = np.nonzero((S.lab == uc) & S.cob)
    prof = S.zt_c[cols] - S.Z[filas]
    assert prof.max() <= max(30.0, 2.5 / (S.ppm * S.ev)) + 3 * S.dz
    # la falla separa bloques: a la misma cota, cada lado es un bloque distinto
    F = S.fallas[0]
    z = F["z"] - 300
    assert int(S.codigos(F["d"] - 1500, z)) != int(S.codigos(F["d"] + 1500, z))
    # bajo el eje del sinclinal la unidad más joven (Farrat) está arriba de la más antigua (Chimú)
    edad = {u["id"]: perfil._edad(u) for u in S.U}
    eje = S.pliegues[0]["d"]
    col = int(np.clip(eje / S.lin.L * S.W2, 0, S.W2 - 1))
    vistas = [int(v) for v in S.lab[:, col] if v >= 0 and S.U[int(v)]["estrat"]]
    assert vistas and edad[vistas[0]] <= edad[vistas[-1]]


def test_sugerir_linea_perpendicular_al_rumbo():
    c = TestClient(app)
    r = c.post("/perfil/sugerir", json={"geometria": POLIGONO})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["azimut"] == pytest.approx(90, abs=0.5) and s["n_medidas"] >= 2 and "perpendicular" in s["motivo"]
    (lo0, la0), (lo1, la1) = s["linea"]
    assert lo0 < -75.62 and lo1 > -75.58 and abs(la0 - la1) < 1e-3


def test_lamina_a3_del_perfil():
    c = TestClient(app)
    conc = {"codigo": "010000777", "nombre": "PETITORIO DE PRUEBA", "geometria": POLIGONO}
    r = c.post("/lamina", json={"tipo": "perfil", "celda": {"codigo": "23l4-SO", "sur": -11.65, "oeste": -75.66, "norte": -11.55, "este": -75.54},
                                "perfil": {"linea": LINEA, "ev": 2, "concesion": conc},
                                "punto_ruta": {"lat": -11.60, "lon": -75.60, "nombre": "destino"}})
    assert r.status_code == 200, r.text
    im = Image.open(io.BytesIO(r.content))
    assert im.size == (L.LW, L.LH)
    texto = " ".join(t[6] for _, tr in L.hojas_y_texto(r.content) for t in (tr or []))
    assert "PERFIL GEOLÓGICO A–A'" in texto and "PETITORIO DE PRUEBA" in texto and "Buzamiento aparente" in texto


def test_errores_claros():
    c = TestClient(app)
    assert c.post("/perfil", json={"linea": [[-3.7, 40.4], [-3.6, 40.4]]}).status_code == 422        # fuera del Perú
    r = c.post("/perfil", json={"linea": [[-75.60, -11.60], [-75.6001, -11.60]]})
    assert r.status_code == 422 and "al menos" in r.json()["detail"]                                 # 11 m
    assert c.post("/perfil", json={"linea": [[-75.60, -11.60]]}).status_code == 422                 # un solo punto
    assert c.post("/lamina", json={"tipo": "perfil", "celda": {"codigo": "x"}, "perfil": {}}).status_code == 422


def test_edades_por_codigo_de_ingemmet():
    """La 1:50 000 trae E_MIN_MA = E_MAX_MA = 0 en ~20 % de los polígonos: la edad sale del código, con T = TRIÁSICO
    (Ts-ch = Chambará), Pe = Eoceno, PE = Pérmico, Cm = Misisipiano y las mayúsculas importan (Np ≠ NP)."""
    assert perfil._edad_codigo("Ts-ch3") == (201.3, 237.0)
    assert perfil._edad_codigo("TsJi-p") == (174.1, 237.0)
    assert perfil._edad_codigo("Pe-ca") == (33.9, 56.0)
    assert perfil._edad_codigo("PEc-co") == (272.95, 298.9)
    assert perfil._edad_codigo("Cm-am") == (323.2, 358.9)
    assert perfil._edad_codigo("Np-ca")[1] < 6 and perfil._edad_codigo("NP-gn")[0] > 500
    assert perfil._edad_codigo("Zz-1") == (None, None)
    base = {"UNIDAD": "Grupo Pucará - Formación Chambará", "LITOLOGIA": "Calizas", "TIPO_UNIDAD": "Sedimentaria"}
    u = perfil.clasificar({**base, "ETIQUETA": "Ts-ch3", "E_MIN_MA": 0.0, "E_MAX_MA": 0.0})
    assert (u["emin"], u["emax"], u["edad_cod"]) == (201.3, 237.0, True)
    assert perfil._edad_txt(u) == "≈ 201–237 Ma"
    u = perfil.clasificar({**base, "ETIQUETA": "Ts-ch3", "E_MIN_MA": 205.0, "E_MAX_MA": 228.0})
    assert (u["emin"], u["emax"], u["edad_cod"]) == (205.0, 228.0, False)
    assert perfil._edad_txt({"emin": 0.0, "emax": 0.0117}) == "Holoceno"
