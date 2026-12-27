"""Clave para abrir la app web publicada en el servidor (pedido del usuario, 26/12/2026).

La página https://prospector-rmi-api.onrender.com/ (y sus /assets) piden una clave; al acertarla queda
una cookie por 30 días en ese navegador. El API no cambia (lo usan el APK y la app de la laptop).

El repositorio es PÚBLICO: la clave NO se guarda aquí. Solo va su HUELLA = sha256(PBKDF2-SHA256(clave, SAL,
600 000 vueltas)), que no se puede revertir. La cookie lleva el PBKDF2 (sin la sha256): el servidor la valida
con una sha256 rápida y nadie puede fabricarla sin conocer la clave.
Para cambiar la clave sin tocar el código: variable CLAVE_WEB en el panel de Render (reemplaza a HUELLA).
"""
from __future__ import annotations

import hashlib
import hmac
import html
import os
import time
from functools import lru_cache

SAL = b"prospector-rmi:acceso-web:v1"
VUELTAS = 600_000
# huella de la clave que eligió el usuario (26/12/2026)
HUELLA = "8cd774871e999cc0093e830d61f6a0e7210b10a92987cdabff5749e1adc343c5"
COOKIE = "prmi_acceso"
DIAS = 30
# intentos fallidos por dirección: máx. MAX_FALLOS en VENTANA segundos
MAX_FALLOS = 8
VENTANA = 15 * 60
_fallos: dict[str, list[float]] = {}


def token(clave: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), SAL, VUELTAS).hex()


def _sha(t: str) -> str:
    return hashlib.sha256(t.encode("ascii", "ignore")).hexdigest()


@lru_cache(maxsize=4)
def _huella_de(clave: str) -> str:
    return _sha(token(clave))


def huella() -> str:
    c = os.environ.get("CLAVE_WEB", "").strip()
    return _huella_de(c) if c else HUELLA


def comprobar(clave: str) -> str | None:
    """Token para la cookie si la clave es correcta; None si no."""
    t = token(clave)
    return t if hmac.compare_digest(_sha(t), huella()) else None


def cookie_valida(valor: str | None) -> bool:
    return bool(valor) and len(valor) < 200 and hmac.compare_digest(_sha(valor), huella())


def bloqueado(ip: str) -> bool:
    ahora = time.time()
    lista = [t for t in _fallos.get(ip, []) if ahora - t < VENTANA]
    _fallos[ip] = lista
    return len(lista) >= MAX_FALLOS


def fallo(ip: str) -> None:
    _fallos.setdefault(ip, []).append(time.time())
    if len(_fallos) > 5000:                         # que no crezca sin fin
        _fallos.clear()


def acierto(ip: str) -> None:
    _fallos.pop(ip, None)


def pagina(error: str = "") -> str:
    aviso = f'<p class="error" role="alert">{html.escape(error)}</p>' if error else ""
    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Prospector RMI · Acceso</title>
<link rel="icon" href="/prospector.ico">
<style>
*{{box-sizing:border-box}}
html,body{{height:100%;margin:0}}
body{{font-family:Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:#e6edf5;
background:radial-gradient(1200px 600px at 20% 0%,#16263a 0%,#0b1118 55%,#070b10 100%);
display:flex;align-items:center;justify-content:center;padding:20px}}
.caja{{width:100%;max-width:380px;background:#101a26;border:1px solid #223349;border-radius:16px;
padding:30px 28px 24px;box-shadow:0 20px 60px rgba(0,0,0,.45);position:relative;overflow:hidden}}
.caja::before{{content:"";position:absolute;left:0;right:0;top:0;height:3px;
background:linear-gradient(90deg,#d39c5f,#4fb3ff)}}
.marca{{display:flex;align-items:center;gap:12px;margin-bottom:22px}}
.marca img{{width:46px;height:46px;border-radius:10px}}
.marca b{{display:block;font-size:17px;letter-spacing:.14em}}
.marca span{{display:block;font-size:12px;color:#8aa0b8;margin-top:2px}}
label{{display:block;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#8aa0b8;margin-bottom:8px}}
input[type=password],input[type=text]{{width:100%;font-size:17px;padding:12px 14px;border-radius:10px;
border:1px solid #2a3f58;background:#0b131d;color:#e6edf5;outline:none}}
input:focus{{border-color:#4fb3ff;box-shadow:0 0 0 3px rgba(79,179,255,.18)}}
.ver{{display:flex;align-items:center;gap:8px;font-size:13px;color:#8aa0b8;margin:10px 0 18px;
text-transform:none;letter-spacing:0}}
button{{width:100%;font-size:16px;font-weight:600;padding:12px;border:0;border-radius:10px;cursor:pointer;
color:#04121f;background:linear-gradient(180deg,#7cc8ff,#4fb3ff)}}
button:hover{{filter:brightness(1.07)}}
.error{{margin:0 0 14px;padding:9px 12px;border-radius:8px;font-size:14px;
background:rgba(239,68,68,.12);border:1px solid rgba(239,68,68,.45);color:#fca5a5}}
.pie{{margin-top:18px;font-size:12px;color:#62788f;text-align:center}}
</style></head>
<body><form class="caja" method="post" action="/acceso" autocomplete="on">
<div class="marca"><img src="/icon-192.png" alt=""><div><b>PROSPECTOR RMI</b>
<span>Exploración de no metálicos</span></div></div>
{aviso}
<label for="clave">Clave de acceso</label>
<input id="clave" name="clave" type="password" required autofocus autocomplete="current-password"
 autocapitalize="off" autocorrect="off" spellcheck="false">
<label class="ver"><input type="checkbox" onclick="document.getElementById('clave').type=this.checked?'text':'password'">
Mostrar la clave</label>
<button type="submit">Entrar</button>
<p class="pie">Acceso restringido · la sesión se recuerda {DIAS} días en este navegador</p>
</form></body></html>"""
