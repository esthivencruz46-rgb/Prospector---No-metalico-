"""Informe técnico de investigación en WORD (.docx) — 27/12/2026, pedido del usuario: «darme la opción si quiero PDF
o Word».

Mismas páginas y mismo orden que el PDF (main.informe_iniciar → trabajar_word):
 · las páginas de TEXTO llegan como estructura (laminas.captura: título, capítulo y secciones con párrafos, recuadro,
   viñetas «negrita|texto», datos clave → valor, índice, tablas e imágenes) y se escriben como texto de Word con
   estilos: Título 1–3 = capítulos, subcapítulos y páginas del índice que arma la app; Título 4 = títulos de sección
   (no van al índice); tablas con el encabezado repetido en cada hoja; pies de figura. Todo se edita y se copia;
 · la portada lleva la banda de color (tabla de una celda), la imagen del área de estudio y la ficha;
 · las LÁMINAS (mapas) van como imagen, cada una en su hoja A3 apaisada; la descripción de las unidades geológicas
   como tabla en hoja A4 apaisada;
 · el índice es un campo TOC de Word: al abrir, Word pregunta «¿Actualizar los campos?» → Sí pone los números de
   página. El pie lleva «Página N de T» (campos PAGE / NUMPAGES).
Las fuentes son las de Office (Cambria para el texto, Calibri para tablas, rótulos y cabeceras).
"""
from __future__ import annotations

import re
from datetime import datetime
from io import BytesIO

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor
from PIL import Image

import laminas as L

TINTA, TINTA_S, COBRE, COBRE_O = "16263A", "475569", "C08A4A", "7A5228"
GRIS, BANDA, LINEA, NEGRO, CLARO = "5C6878", "F0F3F7", "94A0B0", "14181F", "D5DCE5"
LETRA, SANS = "Cambria", "Calibri"
PX_CM = 2.54 / 150                    # las imágenes del informe están a 150 ppp

# hojas: (ancho, alto, márgenes arriba/abajo/izquierda/derecha, distancia del encabezado y del pie) en cm.
# UN solo tamaño por orientación: con dos tamaños apaisados (A3 y A4) Word, al exportar a PDF, dibuja las letras
# de las hojas del segundo tamaño a escala 0,7 o 1,4 (probado con Word 365, 27/12/2026).
HOJAS = {"a4": (21.0, 29.7, 2.4, 2.2, 2.5, 2.2, 1.1, 1.0),
         "a3h": (42.0, 29.7, 1.6, 1.5, 1.5, 1.5, 0.7, 0.6)}

# orden de los hijos según el esquema de WordprocessingML (Word rechaza el archivo si no se respeta)
PPR = ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr", "suppressLineNumbers",
       "pBdr", "shd", "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap", "overflowPunct", "topLinePunct",
       "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd", "snapToGrid", "spacing", "ind", "contextualSpacing",
       "mirrorIndents", "suppressOverlap", "jc", "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl",
       "divId", "cnfStyle", "rPr", "sectPr", "pPrChange"]
RPR = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike", "outline", "shadow",
       "emboss", "imprint", "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing", "w", "kern", "position",
       "sz", "szCs", "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang",
       "eastAsianLayout", "specVanish", "oMath"]
TCPR = ["cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders", "shd", "noWrap", "tcMar", "textDirection",
        "tcFitText", "vAlign", "hideMark", "headers", "cellIns", "cellDel", "cellMerge", "tcPrChange"]
TBLPR = ["tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize", "tblStyleColBandSize", "tblW", "jc",
         "tblCellSpacing", "tblInd", "tblBorders", "shd", "tblLayout", "tblCellMar", "tblLook", "tblCaption",
         "tblDescription", "tblPrChange"]
TRPR = ["cnfStyle", "divId", "gridBefore", "gridAfter", "wBefore", "wAfter", "cantSplit", "trHeight", "tblHeader",
        "tblCellSpacing", "jc", "hidden", "ins", "del", "trPrChange"]
# hijos de w:settings que van DESPUÉS de autoHyphenation / updateFields
_TRAS_HIFEN = {"consecutiveHyphenLimit", "hyphenationZone", "doNotHyphenateCaps", "showEnvelope", "summaryLength",
               "clickAndTypeStyle", "defaultTableStyle", "evenAndOddHeaders", "bookFoldRevPrinting", "bookFoldPrinting",
               "bookFoldPrintingSheets", "drawingGridHorizontalSpacing", "drawingGridVerticalSpacing",
               "displayHorizontalDrawingGridEvery", "displayVerticalDrawingGridEvery",
               "doNotUseMarginsForDrawingGridOrigin", "drawingGridHorizontalOrigin", "drawingGridVerticalOrigin",
               "doNotShadeFormData", "noPunctuationKerning", "characterSpacingControl", "printTwoOnOne",
               "strictFirstAndLastChars", "noLineBreaksAfter", "noLineBreaksBefore", "savePreviewPicture",
               "doNotValidateAgainstSchema", "saveInvalidXml", "ignoreMixedContent", "alwaysShowPlaceholderText",
               "doNotDemarcateInvalidXml", "saveXmlDataOnly", "useXSLTWhenSaving", "saveThroughXslt", "showXMLTags",
               "alwaysMergeEmptyNamespace", "updateFields", "hdrShapeDefaults", "footnotePr", "endnotePr", "compat",
               "docVars", "rsids", "mathPr", "attachedSchema", "themeFontLang", "clrSchemeMapping",
               "doNotIncludeSubdocsInStats", "doNotAutoCompressPictures", "forceUpgrade", "captions",
               "readModeInkLockDown", "smartTagType", "schemaLibrary", "shapeDefaults", "doNotEmbedSmartTags",
               "decimalSymbol", "listSeparator"}
_TRAS_UPDATE = {"hdrShapeDefaults", "footnotePr", "endnotePr", "compat", "docVars", "rsids", "mathPr", "attachedSchema",
                "themeFontLang", "clrSchemeMapping", "doNotIncludeSubdocsInStats", "doNotAutoCompressPictures",
                "forceUpgrade", "captions", "readModeInkLockDown", "smartTagType", "schemaLibrary", "shapeDefaults",
                "doNotEmbedSmartTags", "decimalSymbol", "listSeparator"}

_RE_MALOS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]")
_PUNT = (":", ";", ",", ".", ")")


def _limpio(s) -> str:
    """Texto válido para XML (el OCR deja \\f y otros caracteres de control) y sin cortes en las cifras."""
    return L._proteger(_RE_MALOS.sub(" ", str(s if s is not None else "")))


def _local(e) -> str:
    t = e.tag
    return t.split("}", 1)[1] if isinstance(t, str) and "}" in t else ""


def _el(nombre: str, **attrs) -> OxmlElement:
    e = OxmlElement(nombre)
    for k, v in attrs.items():
        e.set(qn(k if ":" in k else "w:" + k), str(v))
    return e


def _poner(padre, hijo, orden: list[str]):
    """Pone `hijo` en `padre` en el lugar que le da el esquema (reemplaza al que tenga el mismo nombre)."""
    nombre = _local(hijo)
    for viejo in padre.findall(qn("w:" + nombre)):
        padre.remove(viejo)
    despues = set(orden[orden.index(nombre) + 1:])
    for c in padre:
        if _local(c) in despues:
            c.addprevious(hijo)
            return hijo
    padre.append(hijo)
    return hijo


def _borde(lado: str, color: str = LINEA, sz: int = 4, val: str = "single", espacio: int = 0):
    return _el("w:" + lado, val=val, sz=sz, space=espacio, color=color)


def _fuentes(rpr, nombre: str):
    """rFonts con la fuente en todos los alfabetos y SIN los atributos de tema (que mandarían sobre el nombre)."""
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = _poner(rpr, _el("w:rFonts"), RPR)
    for a in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        rf.attrib.pop(qn("w:" + a), None)
    for a in ("ascii", "hAnsi", "eastAsia", "cs"):
        rf.set(qn("w:" + a), nombre)


def _formato(run, letra=None, tam=None, negrita=None, cursiva=None, color=None, mayus=None):
    f = run.font
    if letra:
        _fuentes(run._r.get_or_add_rPr(), letra)
    if tam:
        f.size = Pt(tam)
    if negrita is not None:
        f.bold = negrita
    if cursiva is not None:
        f.italic = cursiva
    if color:
        f.color.rgb = RGBColor.from_string(color)
    if mayus is not None:
        f.all_caps = mayus
    return run


def _sombra(padre, orden, color: str):
    _poner(padre, _el("w:shd", val="clear", color="auto", fill=color), orden)


def _campo(p, instr: str, texto: str = "", **fmt):
    """Campo simple de Word (PAGE, NUMPAGES…) con su resultado provisional."""
    def r(hijo=None, t=None):
        run = p.add_run(t) if t is not None else p.add_run()
        if hijo is not None:
            run._r.append(hijo)
        if fmt:
            _formato(run, **fmt)
        return run
    r(_el("w:fldChar", fldCharType="begin"))
    it = _el("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = f" {instr} "
    r(it)
    r(_el("w:fldChar", fldCharType="separate"))
    r(t=texto or "1")
    r(_el("w:fldChar", fldCharType="end"))


def _estilos(doc):
    """Estilos del informe: texto Cambria 11 justificado, títulos azul tinta con filete cobre, español del Perú."""
    st = doc.styles
    dd = st.element.find(qn("w:docDefaults"))
    rpr = dd.find(qn("w:rPrDefault")).find(qn("w:rPr"))
    _fuentes(rpr, LETRA)
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = _poner(rpr, _el("w:lang"), RPR)
    lang.set(qn("w:val"), "es-PE")
    lang.set(qn("w:eastAsia"), "es-PE")

    normal = st["Normal"]
    _fuentes(normal.element.get_or_add_rPr(), LETRA)
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string(NEGRO)
    pf = normal.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(0), Pt(6), 1.15

    def titulo(nombre, tam, color, antes, despues, borde=None):
        s = st[nombre]
        _fuentes(s.element.get_or_add_rPr(), LETRA)
        s.font.size, s.font.bold, s.font.italic = Pt(tam), True, False
        s.font.color.rgb = RGBColor.from_string(color)
        f = s.paragraph_format
        f.space_before, f.space_after, f.line_spacing = Pt(antes), Pt(despues), 1.0
        f.keep_with_next, f.keep_together = True, True
        if borde is not None:
            pbdr = _el("w:pBdr")
            pbdr.append(borde)
            _poner(s.element.get_or_add_pPr(), pbdr, PPR)
        return s

    titulo("Heading 1", 17, TINTA, 6, 10, _borde("bottom", COBRE, 12, espacio=4))
    titulo("Heading 2", 14, TINTA, 14, 6)
    titulo("Heading 3", 12, TINTA_S, 12, 4)
    titulo("Heading 4", 11.5, TINTA, 10, 4, _borde("left", COBRE, 24, espacio=6))

    cap = st["Caption"]
    _fuentes(cap.element.get_or_add_rPr(), SANS)
    cap.font.size, cap.font.bold, cap.font.italic = Pt(9), False, True
    cap.font.color.rgb = RGBColor.from_string(GRIS)
    cap.paragraph_format.space_before, cap.paragraph_format.space_after = Pt(3), Pt(10)

    lb = st["List Bullet"]
    lb.paragraph_format.space_after = Pt(3)

    for nombre in ("Header", "Footer"):
        s = st[nombre]
        _fuentes(s.element.get_or_add_rPr(), SANS)
        s.font.size = Pt(8)
        s.paragraph_format.space_after = Pt(0)
        s.paragraph_format.line_spacing = 1.0

    ancho = Cm(HOJAS["a4"][0] - HOJAS["a4"][4] - HOJAS["a4"][5])
    for n, sang in ((1, 0.0), (2, 0.5), (3, 1.0)):
        nombre = f"toc {n}"
        try:
            s = st[nombre]
        except KeyError:              # integrado (sin customStyle): Word lo reconoce como su «TDC 1…3»
            s = st.add_style(nombre, WD_STYLE_TYPE.PARAGRAPH, builtin=True)
            s.base_style = normal
            s.next_paragraph_style = normal
            s.unhide_when_used = True
            s.priority = 39
        s.font.size = Pt(11 if n == 1 else 10.5)
        s.font.bold = n == 1
        s.font.color.rgb = RGBColor.from_string(TINTA if n == 1 else NEGRO)
        f = s.paragraph_format
        f.left_indent = Cm(sang)
        f.space_before, f.space_after, f.line_spacing = Pt(6 if n == 1 else 0), Pt(2), 1.0
        f.tab_stops.add_tab_stop(ancho, WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)

    ajustes = doc.settings.element
    zoom = ajustes.find(qn("w:zoom"))
    if zoom is not None and zoom.get(qn("w:percent")) is None:     # la plantilla de python-docx no lo trae (el esquema lo exige)
        zoom.set(qn("w:percent"), "100")
    for nombre, tras in (("autoHyphenation", _TRAS_HIFEN), ("updateFields", _TRAS_UPDATE)):
        nuevo = _el("w:" + nombre, val="true")
        for viejo in ajustes.findall(qn("w:" + nombre)):
            ajustes.remove(viejo)
        sig = next((c for c in ajustes if _local(c) in tras), None)
        if sig is not None:
            sig.addprevious(nuevo)
        else:
            ajustes.append(nuevo)


class _Armador:
    def __init__(self, titulo: str, meta: dict):
        self.doc = Document()
        self.meta = meta
        self.tipo = "a4"
        self.salto = False                   # la próxima hoja empieza en página nueva
        _estilos(self.doc)
        s = self.doc.sections[0]
        self._pagina(s, "a4")
        s.different_first_page_header_footer = True      # la portada va sin encabezado ni pie
        self._encabezado(s)
        cp = self.doc.core_properties
        cp.title = titulo[:250]
        cp.subject = meta.get("area") or ""
        cp.author = meta.get("autor") or "Prospector RMI"
        cp.last_modified_by = "Prospector RMI"
        cp.comments = "Informe técnico de investigación generado con Prospector RMI."
        cp.keywords = "; ".join(x for x in ("Prospector RMI", meta.get("materia"), meta.get("area")) if x)
        cp.language = "es-PE"
        cp.created = cp.modified = datetime.now()
        cp.revision = 1

    # ---------------------------------------------------------------- hojas, encabezado y pie
    def _pagina(self, s, tipo: str):
        w, h, arr, aba, izq, der, enc, pie = HOJAS[tipo]
        s.orientation = WD_ORIENT.LANDSCAPE if w > h else WD_ORIENT.PORTRAIT
        s.page_width, s.page_height = Cm(w), Cm(h)
        s.top_margin, s.bottom_margin, s.left_margin, s.right_margin = Cm(arr), Cm(aba), Cm(izq), Cm(der)
        s.header_distance, s.footer_distance = Cm(enc), Cm(pie)

    def _encabezado(self, s):
        m = self.meta
        h = s.header
        h.is_linked_to_previous = False
        p = h.paragraphs[0]
        _formato(p.add_run("INFORME TÉCNICO DE INVESTIGACIÓN"), SANS, 8, True, color=COBRE_O)
        p.add_run()._r.append(_el("w:ptab", relativeTo="margin", alignment="right", leader="none"))
        _formato(p.add_run(_limpio(m.get("lugar") or "")), SANS, 8, color=GRIS)
        pbdr = _el("w:pBdr")
        pbdr.append(_borde("bottom", LINEA, 4, espacio=4))
        _poner(p._p.get_or_add_pPr(), pbdr, PPR)
        f = s.footer
        f.is_linked_to_previous = False
        p = f.paragraphs[0]
        izq = " · ".join(x for x in (m.get("empresa"), m.get("proyecto")) if x)
        _formato(p.add_run(_limpio(izq)), SANS, 8, True, color=TINTA_S)
        p.add_run()._r.append(_el("w:ptab", relativeTo="margin", alignment="right", leader="none"))
        fmt = {"letra": SANS, "tam": 8, "negrita": True, "color": TINTA}
        _formato(p.add_run("Página "), **fmt)
        _campo(p, "PAGE", "1", **fmt)
        _formato(p.add_run(" de "), **fmt)
        _campo(p, "NUMPAGES", "1", **fmt)
        pbdr = _el("w:pBdr")
        pbdr.append(_borde("top", LINEA, 4, espacio=4))
        _poner(p._p.get_or_add_pPr(), pbdr, PPR)
        # primera página (portada): encabezado y pie vacíos
        s.first_page_header.is_linked_to_previous = False
        s.first_page_footer.is_linked_to_previous = False

    def ancho(self) -> float:
        w, _h, _a, _b, izq, der, _e, _p = HOJAS[self.tipo]
        return w - izq - der

    def alto(self) -> float:
        _w, h, arr, aba, *_ = HOJAS[self.tipo]
        return h - arr - aba

    def hoja(self, tipo: str):
        """La próxima página empieza en hoja nueva de ese tipo (a4 · a3h); otro tipo = sección nueva."""
        body = self.doc.element.body
        bloques = [c for c in body if _local(c) in ("p", "tbl")]
        if not bloques:                       # documento vacío: es la primera hoja
            self._pagina(self.doc.sections[-1], tipo)
            self.tipo, self.salto = tipo, False
            return
        if tipo == self.tipo:
            self.salto = True
            return
        ult = bloques[-1]
        if _local(ult) != "p" or ult.find(qn("w:pPr") + "/" + qn("w:sectPr")) is not None:
            ult = self._vacio()._p
        ult.set_sectPr(body.get_or_add_sectPr().clone())         # el corte de sección va en el último párrafo
        cola = body.get_or_add_sectPr()
        for e in cola.findall(qn("w:headerReference")) + cola.findall(qn("w:footerReference")) + cola.findall(qn("w:titlePg")):
            cola.remove(e)                                          # encabezado y pie: los mismos (heredados)
        self._pagina(self.doc.sections[-1], tipo)
        self.tipo = tipo
        self.salto = False

    def _vacio(self):
        """Párrafo mínimo (1 pt) para cerrar una sección o separar una tabla."""
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        rpr = _poner(p._p.get_or_add_pPr(), _el("w:rPr"), PPR)
        rpr.append(_el("w:sz", val=2))
        rpr.append(_el("w:szCs", val=2))
        return p

    def parrafo(self, texto: str | None = None, estilo: str | None = None, alinear=None, **fmt):
        p = self.doc.add_paragraph(style=estilo)
        if self.salto:
            p.paragraph_format.page_break_before = True
            self.salto = False
        if alinear is not None:
            p.alignment = alinear
        if texto:
            _formato(p.add_run(_limpio(texto)), **fmt) if fmt else p.add_run(_limpio(texto))
        return p

    def _antes_de_tabla(self):
        if self.salto:                        # una tabla no lleva «salto de página antes»: va en un párrafo mínimo
            p = self._vacio()
            p.paragraph_format.page_break_before = True
            self.salto = False

    # ---------------------------------------------------------------- piezas
    def titulos(self, encabezados: list[tuple[int, str]]):
        for nivel, texto in encabezados:
            self.parrafo(texto, f"Heading {min(3, max(1, nivel + 1))}")

    def tabla(self, tb: dict, ancho_cm: float | None = None):
        cab = [str(c) for c in tb.get("cab") or []]
        filas = tb.get("filas") or []
        if not cab and not filas:
            return
        ncol = len(cab) or max(len(f) for f in filas)
        an = list(tb.get("anchos") or [])
        if len(an) != ncol or sum(an) <= 0:
            an = [1 / ncol] * ncol
        total = ancho_cm or self.ancho()
        anchos = [Cm(total * a / sum(an)) for a in an]
        compacta = bool(tb.get("compacta"))
        tam = 8.5 if compacta else (10 if self.tipo == "a3h" else 9)
        if tb.get("titulo"):
            p = self.parrafo(tb["titulo"], "Caption")
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.space_after = Pt(3)
        self._antes_de_tabla()
        t = self.doc.add_table(rows=(1 if cab else 0) + len(filas), cols=ncol)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        tblpr = t._tbl.tblPr
        _poner(tblpr, _el("w:tblW", w=int(sum(a.twips for a in anchos)), type="dxa"), TBLPR)
        bordes = _el("w:tblBorders")
        for lado, col, sz in (("top", TINTA, 12), ("left", None, 0), ("bottom", TINTA, 12), ("right", None, 0),
                              ("insideH", CLARO, 4), ("insideV", None, 0)):
            bordes.append(_borde(lado, col, sz) if col else _el("w:" + lado, val="nil"))
        _poner(tblpr, bordes, TBLPR)
        _poner(tblpr, _el("w:tblLayout", type="fixed"), TBLPR)
        mar = _el("w:tblCellMar")
        for lado, v in (("top", 45), ("left", 85), ("bottom", 45), ("right", 85)):
            mar.append(_el("w:" + lado, w=v, type="dxa"))
        _poner(tblpr, mar, TBLPR)
        for j, a in enumerate(anchos):
            t.columns[j].width = a
        colores = tb.get("colores") or []
        for r, row in enumerate(t.rows):
            trpr = row._tr.get_or_add_trPr()
            _poner(trpr, _el("w:cantSplit"), TRPR)
            es_cab = bool(cab) and r == 0
            if es_cab:
                _poner(trpr, _el("w:tblHeader"), TRPR)
            datos = cab if es_cab else [str(x) for x in filas[r - (1 if cab else 0)]]
            k = r - (1 if cab else 0)
            for j, cell in enumerate(row.cells):
                cell.width = anchos[j]
                tcpr = cell._tc.get_or_add_tcPr()
                if es_cab:
                    _sombra(tcpr, TCPR, TINTA)
                elif j == 0 and k < len(colores) and colores[k]:
                    _sombra(tcpr, TCPR, "%02X%02X%02X" % tuple(int(v) for v in list(colores[k])[:3]))
                elif k % 2:
                    _sombra(tcpr, TCPR, BANDA)
                p = cell.paragraphs[0]
                pf = p.paragraph_format
                pf.space_before, pf.space_after, pf.line_spacing = Pt(0), Pt(0), 1.0
                pf.keep_with_next = es_cab or None    # el encabezado no queda solo al pie de la hoja
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                texto = datos[j] if j < len(datos) else ""
                lineas = _limpio(texto).split("\n")
                for i, lin in enumerate(lineas):
                    if i:
                        p = cell.add_paragraph()
                        p.paragraph_format.space_after = Pt(0)
                        p.paragraph_format.line_spacing = 1.0
                        p.paragraph_format.keep_with_next = es_cab or None
                    _formato(p.add_run(lin), SANS, tam, True if es_cab else None,
                             color="FFFFFF" if es_cab else NEGRO)
        if tb.get("nota"):
            p = self.parrafo(tb["nota"], letra=SANS, tam=8.5, cursiva=True, color=GRIS)
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(8)
        else:
            p = self._vacio()
            p.paragraph_format.space_after = Pt(6)

    def datos(self, filas: list):
        self._antes_de_tabla()
        total = self.ancho()
        t = self.doc.add_table(rows=len(filas), cols=2)
        t.autofit = False
        tblpr = t._tbl.tblPr
        anchos = [Cm(total * 0.34), Cm(total * 0.66)]
        _poner(tblpr, _el("w:tblW", w=int(sum(a.twips for a in anchos)), type="dxa"), TBLPR)
        bordes = _el("w:tblBorders")
        for lado, col in (("top", CLARO), ("left", None), ("bottom", CLARO), ("right", None), ("insideH", CLARO),
                          ("insideV", None)):
            bordes.append(_borde(lado, col, 4) if col else _el("w:" + lado, val="nil"))
        _poner(tblpr, bordes, TBLPR)
        _poner(tblpr, _el("w:tblLayout", type="fixed"), TBLPR)
        mar = _el("w:tblCellMar")
        for lado, v in (("top", 70), ("left", 40), ("bottom", 70), ("right", 40)):
            mar.append(_el("w:" + lado, w=v, type="dxa"))
        _poner(tblpr, mar, TBLPR)
        for j, a in enumerate(anchos):
            t.columns[j].width = a
        for r, fila in enumerate(filas):
            k, v = (list(fila) + ["", ""])[:2]
            row = t.rows[r]
            _poner(row._tr.get_or_add_trPr(), _el("w:cantSplit"), TRPR)
            for j, (cell, txt) in enumerate(zip(row.cells, (str(k).upper(), str(v)))):
                cell.width = anchos[j]
                p = cell.paragraphs[0]
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.0
                if j == 0:
                    _formato(p.add_run(_limpio(txt)), SANS, 8.5, True, color=TINTA_S)
                else:
                    _formato(p.add_run(_limpio(txt)), LETRA, 10.5, color=NEGRO)
        p = self._vacio()
        p.paragraph_format.space_after = Pt(8)

    def imagenes(self, imgs: list, alto_px: int | None):
        piezas = []
        for im in imgs:
            try:
                piezas.append((_bytes_imagen(im), im.get("pie") or ""))
            except Exception:  # noqa: BLE001  una imagen que no se puede leer no frena el informe
                continue
        if not piezas:
            return
        n = len(piezas)
        hueco = 0.4
        ancho = (self.ancho() - hueco * (n - 1)) / n
        alto_max = min((alto_px or 520) * PX_CM, self.alto() - 4.0)
        if n == 1:
            datos, pie = piezas[0]
            w, h = _medida(datos, ancho, alto_max)
            p = self.parrafo(alinear=WD_ALIGN_PARAGRAPH.CENTER)
            p.paragraph_format.keep_with_next = bool(pie)
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_after = Pt(2)
            p.add_run().add_picture(BytesIO(datos), width=Cm(w), height=Cm(h))
            if pie:
                self.parrafo(pie, "Caption")
            return
        self._antes_de_tabla()
        t = self.doc.add_table(rows=1, cols=n)
        t.autofit = False
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for j, (datos, pie) in enumerate(piezas):
            cell = t.rows[0].cells[j]
            cell.width = Cm(ancho + (hueco if j < n - 1 else 0))
            w, h = _medida(datos, ancho, alto_max)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_after = Pt(2)
            p.add_run().add_picture(BytesIO(datos), width=Cm(w), height=Cm(h))
            if pie:
                cp = cell.add_paragraph(style="Caption")
                cp.add_run(_limpio(pie))
        self._vacio().paragraph_format.space_after = Pt(6)

    def fuente(self, texto: str):
        if texto:
            p = self.parrafo(f"Fuente: {texto}", letra=SANS, tam=8, color=GRIS)
            p.paragraph_format.space_before = Pt(8)

    # ---------------------------------------------------------------- páginas
    def portada(self, it: dict):
        m = self.meta
        ancho = self.ancho()
        titulo = it.get("titulo") or "Informe técnico de investigación"
        n_lin = max(1, -(-len(titulo) // 32))
        t = self.doc.add_table(rows=1, cols=1)
        t.autofit = False
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        tblpr = t._tbl.tblPr
        _poner(tblpr, _el("w:tblW", w=int(Cm(ancho).twips), type="dxa"), TBLPR)
        bordes = _el("w:tblBorders")
        for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
            bordes.append(_borde(lado, COBRE, 36) if lado == "bottom" else _el("w:" + lado, val="nil"))
        _poner(tblpr, bordes, TBLPR)
        mar = _el("w:tblCellMar")
        for lado, v in (("top", 400), ("left", 420), ("bottom", 380), ("right", 420)):
            mar.append(_el("w:" + lado, w=v, type="dxa"))
        _poner(tblpr, mar, TBLPR)
        cell = t.rows[0].cells[0]
        cell.width = Cm(ancho)
        _sombra(cell._tc.get_or_add_tcPr(), TCPR, TINTA)

        def linea(p, texto, letra, tam, negrita, color, antes=0, despues=2):
            p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(antes), Pt(despues)
            p.paragraph_format.line_spacing = 1.0
            _formato(p.add_run(_limpio(texto)), letra, tam, negrita, color=color)
            return p

        linea(cell.paragraphs[0], "PROSPECTOR RMI", SANS, 15, True, "FFFFFF")
        linea(cell.add_paragraph(), "Exploración de minerales no metálicos", SANS, 9.5, False, "B0BED0", despues=18)
        linea(cell.add_paragraph(), "INFORME TÉCNICO DE INVESTIGACIÓN", SANS, 11, True, COBRE, despues=10)
        p = linea(cell.add_paragraph(), titulo, LETRA, 24, True, "FFFFFF", despues=8)
        p.paragraph_format.line_spacing = 1.05
        if it.get("area"):
            linea(cell.add_paragraph(), it["area"], LETRA, 14, False, "E2E8F0", despues=4)
        if it.get("lugar"):
            linea(cell.add_paragraph(), it["lugar"], SANS, 11, False, "B0BED0")
        # área de estudio
        p = self.parrafo("ÁREA DE ESTUDIO", letra=SANS, tam=9, negrita=True, color=TINTA_S)
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(16), Pt(6)
        p.paragraph_format.keep_with_next = True
        pbdr = _el("w:pBdr")
        pbdr.append(_borde("bottom", LINEA, 4, espacio=2))
        _poner(p._p.get_or_add_pPr(), pbdr, PPR)
        img = it.get("imagen")
        if img is not None:
            datos = _bytes_imagen({"img": img}, calidad=85)
            alto_img = max(6.0, min(10.5, self.alto() - 7.6 - 1.05 * n_lin - 7.0))
            w, h = _medida(datos, ancho, alto_img)
            p = self.parrafo(alinear=WD_ALIGN_PARAGRAPH.CENTER)
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.keep_with_next = True
            p.add_run().add_picture(BytesIO(datos), width=Cm(w), height=Cm(h))
        if it.get("pie"):
            self.parrafo(it["pie"], "Caption")
        # ficha del documento
        filas = list(it.get("filas") or [])
        if filas:
            t = self.doc.add_table(rows=-(-len(filas) // 2), cols=2)
            t.autofit = False
            tblpr = t._tbl.tblPr
            _poner(tblpr, _el("w:tblW", w=int(Cm(ancho).twips), type="dxa"), TBLPR)
            bordes = _el("w:tblBorders")
            for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
                bordes.append(_borde(lado, LINEA, 4) if lado == "top" else _el("w:" + lado, val="nil"))
            _poner(tblpr, bordes, TBLPR)
            for j in range(2):
                t.columns[j].width = Cm(ancho / 2)
            for i, (k, v) in enumerate(filas):
                cell = t.rows[i // 2].cells[i % 2]
                cell.width = Cm(ancho / 2)
                p = cell.paragraphs[0]
                p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(6), Pt(0)
                _formato(p.add_run(_limpio(str(k).upper())), SANS, 8, True, color=COBRE_O)
                p2 = cell.add_paragraph()
                p2.paragraph_format.space_after = Pt(4)
                p2.paragraph_format.line_spacing = 1.0
                _formato(p2.add_run(_limpio(v)), LETRA, 11, color=TINTA)
        if it.get("nota"):
            p = self.parrafo(it["nota"], letra=SANS, tam=8, color=GRIS)
            p.paragraph_format.space_before = Pt(10)
            pbdr = _el("w:pBdr")
            pbdr.append(_borde("top", LINEA, 4, espacio=4))
            _poner(p._p.get_or_add_pPr(), pbdr, PPR)
        self.salto = True

    def texto(self, it: dict, q: dict, encabezados: list[tuple[int, str]], indice: list[dict]):
        apaisada = bool(it.get("apaisada"))
        # Las hojas apaisadas de texto van en A3, como las láminas: Word, al exportar a PDF, dibuja las letras
        # a escala 0,7 (o 1,4) en las hojas apaisadas de un SEGUNDO tamaño (probado: A3 apaisada y luego A4
        # apaisada). Con un solo tamaño por orientación (A4 vertical, A3 apaisada) no pasa.
        self.hoja("a3h" if apaisada else "a4")
        es_resumen = q.get("tipo") == "resumen"
        if es_resumen:
            self.parrafo("Resumen", "Heading 1")
        elif encabezados:
            self.titulos(encabezados)
        else:
            cap = it.get("capitulo") or {}
            if cap.get("n") and cap.get("titulo") and cap.get("n") != self.meta.get("_cap"):
                self.meta["_cap"] = cap["n"]
                self.parrafo(f"{cap['n']}. {cap['titulo']}", "Heading 1")
            if it.get("titulo"):
                self.parrafo(it["titulo"], "Heading 2")
        for sec in it.get("secciones") or []:
            tit = str(sec.get("titulo") or "").strip()
            if sec.get("nueva_pagina"):
                self.salto = True
            if "indice" in sec:
                self.indice(indice or sec.get("indice") or [])
                continue
            if tit and not (es_resumen and tit.lower() == "resumen"):
                self.parrafo(tit, "Heading 4")
            pars = [x for par in sec.get("parrafos") or [] for x in str(par).split("\n") if x.strip()]
            for k, par in enumerate(pars):
                p = self.parrafo(par, alinear=WD_ALIGN_PARAGRAPH.JUSTIFY)
                if sec.get("recuadro"):
                    ppr = p._p.get_or_add_pPr()
                    pbdr = _el("w:pBdr")
                    pbdr.append(_borde("left", COBRE, 36, espacio=8))
                    _poner(ppr, pbdr, PPR)
                    _sombra(ppr, PPR, BANDA)
                    p.paragraph_format.left_indent = Cm(0.35)
                    p.paragraph_format.right_indent = Cm(0.2)
                    p.paragraph_format.space_after = Pt(6 if k < len(pars) - 1 else 10)
            for v in sec.get("vinetas") or []:
                neg, _, resto = str(v).partition("|")
                if not resto:
                    neg, resto = "", neg
                neg, resto = neg.strip(), resto.strip()
                p = self.parrafo(estilo="List Bullet", alinear=WD_ALIGN_PARAGRAPH.JUSTIFY)
                if neg:
                    _formato(p.add_run(_limpio(neg)), negrita=True, color=TINTA)
                    if resto and not resto.startswith(_PUNT):
                        p.add_run(" ")
                if resto:
                    p.add_run(_limpio(resto))
            if sec.get("datos"):
                self.datos(sec["datos"])
            if sec.get("tabla"):
                self.tabla(sec["tabla"])
            if sec.get("imagenes"):
                self.imagenes(sec["imagenes"], sec.get("alto_img"))
        self.fuente(it.get("fuente") or "")

    def indice(self, entradas: list[dict]):
        """Índice = campo TOC de Word (títulos 1–3) con las entradas de la app como texto provisional."""
        p = self.parrafo("Índice", letra=LETRA, tam=17, negrita=True, color=TINTA)
        p.paragraph_format.space_after = Pt(10)
        p.paragraph_format.keep_with_next = True
        pbdr = _el("w:pBdr")
        pbdr.append(_borde("bottom", COBRE, 12, espacio=4))
        _poner(p._p.get_or_add_pPr(), pbdr, PPR)
        ents = [e for e in entradas if str(e.get("texto") or "").strip()] or [{"nivel": 0, "texto": "Índice"}]
        for i, e in enumerate(ents):
            p = self.parrafo(estilo=f"toc {min(3, int(e.get('nivel') or 0) + 1)}")
            if i == 0:
                fc = _el("w:fldChar", fldCharType="begin")
                fc.set(qn("w:dirty"), "true")
                p.add_run()._r.append(fc)
                it = _el("w:instrText")
                it.set(qn("xml:space"), "preserve")
                it.text = ' TOC \\o "1-3" \\h \\z \\u '
                p.add_run()._r.append(it)
                p.add_run()._r.append(_el("w:fldChar", fldCharType="separate"))
            p.add_run(_limpio(e.get("texto")))
        p = self.parrafo()
        p.add_run()._r.append(_el("w:fldChar", fldCharType="end"))
        p = self.parrafo("El índice con los números de página lo arma Word: al abrir el archivo responda «Sí» a "
                         "«¿Actualizar los campos?» (o clic derecho sobre el índice → Actualizar campos).",
                         letra=SANS, tam=8, cursiva=True, color=GRIS)
        p.paragraph_format.space_before = Pt(6)

    def lamina(self, it: dict, encabezados: list[tuple[int, str]]):
        self.hoja("a3h")
        self.titulos(encabezados)
        alto_t = sum({0: 1.35, 1: 1.15, 2: 0.95}.get(n, 0.95) for n, _ in encabezados)
        w, h = _medida(it["jpg"], self.ancho(), self.alto() - alto_t - 1.0)
        p = self.parrafo(alinear=WD_ALIGN_PARAGRAPH.CENTER)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(0)
        p.add_run().add_picture(BytesIO(it["jpg"]), width=Cm(w), height=Cm(h))

    def guardar(self) -> bytes:
        buf = BytesIO()
        self.doc.save(buf)
        return buf.getvalue()


def _bytes_imagen(im: dict, calidad: int = 88) -> bytes:
    """Bytes JPEG/PNG de una imagen de la estructura ({img: PIL} o {archivo: ruta})."""
    if im.get("img") is not None:
        pil = im["img"]
    else:
        ruta = im["archivo"]
        with open(ruta, "rb") as fh:
            datos = fh.read()
        if datos[:3] == b"\xff\xd8\xff" or datos[:8] == b"\x89PNG\r\n\x1a\n":
            return datos
        pil = Image.open(BytesIO(datos))
    pil = pil.convert("RGB")
    if max(pil.size) > 2400:
        pil = pil.copy()
        pil.thumbnail((2400, 2400))
    buf = BytesIO()
    pil.save(buf, "JPEG", quality=calidad, subsampling=0 if calidad >= 85 else 2, optimize=True)
    return buf.getvalue()


def _medida(datos: bytes, ancho_max: float, alto_max: float) -> tuple[float, float]:
    """(ancho, alto) en cm de una imagen que entra en el recuadro sin deformarse."""
    with Image.open(BytesIO(datos)) as im:
        w, h = im.size
    k = min(ancho_max / w, alto_max / h)
    return w * k, h * k


def armar(items: list[tuple[dict, dict]], titulo: str) -> bytes:
    """items = [(petición de la página, estructura)] en el orden del informe → bytes del .docx."""
    q0 = next((q for q, _ in items if q.get("tipo") == "portada"), items[0][0])
    celda = q0.get("celda") or {}
    try:
        lugar, _zona = L.lugar_de(celda) if celda else ("", 0)
    except Exception:  # noqa: BLE001
        lugar = ""
    meta = {"empresa": q0.get("empresa") or "", "proyecto": q0.get("proyecto") or "", "autor": q0.get("autor") or "",
            "materia": q0.get("materia") or "", "lugar": lugar or "",
            "area": L.nombre_area(celda) if celda else ""}
    indice = next((q.get("indice") or [] for q, _ in items if q.get("tipo") == "resumen"), [])
    por_pag: dict[int, list[tuple[int, str]]] = {}
    for e in indice:
        try:
            por_pag.setdefault(int(e.get("pagina") or 0), []).append((int(e.get("nivel") or 0), str(e.get("texto") or "")))
        except (TypeError, ValueError):
            continue
    a = _Armador(titulo, meta)
    vistas: set[int] = set()
    for q, it in items:
        try:
            pag = int(q.get("pagina"))
        except (TypeError, ValueError):
            pag = None
        # los títulos del índice van solo con la primera parte de cada página
        enc = por_pag.get(pag, []) if pag is not None and pag not in vistas else []
        if pag is not None:
            vistas.add(pag)
        tipo = it.get("tipo")
        if tipo == "portada":
            a.portada(it)
        elif tipo == "lamina":
            a.lamina(it, enc)
        else:
            a.texto(it, q, enc, indice)
    return a.guardar()
