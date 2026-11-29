"""COLUMNAS ESTRATIGRÁFICAS DE LOS BOLETINES (29/11/2026, pedido del usuario: «incorporar mapas, estratigrafía»).
Busca en la biblioteca las páginas que son la FIGURA de una columna/cuadro estratigráfico (leyenda «Fig. N° 5 Columna
estratigráfica…», «LÁMINA III COLUMNAS ESTRATIGRÁFICAS», «CUADRO ESTRATIGRÁFICO DE LOS CUADRÁNGULOS…», o el título en
mayúsculas en una página leída de imagen), recorta la figura (la imagen más grande de la página si ocupa ≥ 30 %, si no la
página entera) y la guarda en datos/columnas_boletines/<archivo>_p<N>.jpg (≤ 1800 px, JPEG 72).
Salida: datos/columnas_biblioteca.json [{codigo, archivo, pagina, titulo, unidades (claves nombradas), imagen}].
Uso (desde backend/):  python scripts/ubicaciones/columnas_boletines.py"""
import io
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AQUI))
import biblioteca as b  # noqa: E402
import evidencia_bib as ev  # noqa: E402
import fitz  # noqa: E402
from PIL import Image  # noqa: E402

SALIDA = AQUI / "datos" / "columnas_biblioteca.json"
CARPETA = AQUI / "datos" / "columnas_boletines"
RE_LEYENDA = re.compile(r"(?:fig(?:ura)?\.?\s*n?[°º.o]?\s*[\w.]{1,6}|l[aá]mina\s+[\divxl]+)[\s.:\-–]*"
                        r"((?:columnas?|cuadro|correlaci[oó]n(?:\s+de\s+las\s+columnas)?)\s+(?:lito)?estratigr[aá]fic\w*[^\n]{0,120})", re.I)
RE_INDICE = re.compile(r"relaci[oó]n de (mapas|figuras|ilustraciones)|[íi]ndice de (figuras|ilustraciones)", re.I)
DESCARTE = {("99-A", 41), ("8-B", 203)}   # revisados a mano en la hoja de contacto: mapa de la frontera e índice de figuras
RE_TITULO = re.compile(r"((?:COLUMNAS?|CUADRO)\s+(?:LITO)?ESTRATIGR[AÁ]FIC[OA]S?[^\n<]{0,110})")


def titulo_figura(texto: str, origen: str) -> str | None:
    m = RE_LEYENDA.search(texto)
    if m:
        return re.sub(r"\s+", " ", m.group(0)).strip()[:160]
    if origen != "texto":                       # página leída de imagen con el título en mayúsculas
        m = RE_TITULO.search(texto)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip().capitalize()[:160]
    return None


def recorte(pdf: Path, pagina: int) -> Image.Image:
    doc = fitz.open(pdf)
    pg = doc[pagina - 1]
    area = pg.rect.width * pg.rect.height
    caja = None
    for info in pg.get_image_info():
        r = fitz.Rect(info["bbox"]) & pg.rect
        if r.width * r.height >= 0.30 * area and (caja is None or r.width * r.height > caja.width * caja.height):
            caja = r
    esc = min(3.0, 1800 / max((caja or pg.rect).width, (caja or pg.rect).height))
    pix = pg.get_pixmap(matrix=fitz.Matrix(esc, esc), clip=caja)
    return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


def main() -> None:
    t0 = time.time()
    CARPETA.mkdir(exist_ok=True)
    for viejo in CARPETA.glob("*.jpg"):
        viejo.unlink()
    c = sqlite3.connect(b.DB)
    bols = {r[0]: r[1] for r in c.execute("SELECT archivo, codigo FROM boletines WHERE codigo IS NOT NULL")}
    filas = c.execute("SELECT archivo, pagina, origen, texto FROM paginas WHERE paginas MATCH "
                      "'\"columna estratigrafica\" OR \"columnas estratigraficas\" OR \"columna litoestratigrafica\" OR "
                      "\"cuadro estratigrafico\" OR \"columnas litoestratigraficas\"'").fetchall()
    out = []
    for archivo, pag, origen, texto in filas:
        if archivo not in bols:
            continue
        tit = titulo_figura(texto, origen)
        if not tit or (bols[archivo], pag) in DESCARTE:
            continue
        if RE_INDICE.search(texto) or len(re.findall(r"\bfig(?:ura)?\.?\s*n?[°º.o]?\s*\d", texto, re.I)) >= 5:
            continue
        # una figura tiene poco texto corrido: si la página es casi todo prosa, es una mención en el texto, no la figura
        capa = texto.partition(b.SEP_OCR)[0]
        if origen == "texto" and len(capa) > 1800:
            continue
        pdf = b.ruta_pdf(archivo)
        if not pdf:
            continue
        try:
            img = recorte(pdf, pag)
        except Exception as e:  # noqa: BLE001
            print("no se pudo recortar", archivo, pag, e)
            continue
        nombre = f"{Path(archivo).stem[:40]}_p{pag}.jpg".replace(" ", "_")
        img.save(CARPETA / nombre, "JPEG", quality=72, optimize=True)
        tp = b.sin_tildes(texto).lower()
        claves = sorted({m.group(1) for m in re.finditer(ev.PREFIJO + r"\s+(?:de\s+)?([a-z]{4,})", tp)} - ev.GENERICOS)
        out.append({"codigo": bols[archivo], "archivo": archivo, "pagina": pag, "titulo": tit, "unidades": claves,
                    "imagen": nombre, "ancho": img.width, "alto": img.height})
    SALIDA.write_text(json.dumps({"actualizado": time.strftime("%Y-%m-%d %H:%M"), "columnas": out}, ensure_ascii=False, indent=0),
                      encoding="utf-8")
    peso = sum(p.stat().st_size for p in CARPETA.glob("*.jpg")) / 1e6
    print(f"{len(out)} figuras de columnas en {len({x['codigo'] for x in out})} boletines · {peso:.1f} MB · {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
