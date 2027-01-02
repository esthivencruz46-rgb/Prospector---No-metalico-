// FOTOS DE LOS ESTUDIOS LOCALES (02/01/2027, pedido del usuario: «no me muestras imágenes de las zonas locales; quiero
// que también muestres»). Miniaturas y visor a pantalla completa de las fotos y figuras de los documentos de la
// biblioteca que scripts/ranking_local.py une a cada mención (misma página de la cita o contigua, leyenda que nombra la
// roca, la unidad o el lugar). Imagen: GET /biblioteca/figura/{imagen}. El PDF solo abre en la laptop.
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Camera, ChevronLeft, ChevronRight, X } from "lucide-react";
import { API_URL, urlFigura, type FotoLocal } from "./api";

/** una foto con lo que la une al estudio local: el número del punto del informe («N.º 3») o la unidad, sin punto */
export interface FotoVista extends FotoLocal { quien?: string }

const TIPO: Record<string, string> = { foto: "Foto", figura: "Figura" };

/** Visor a pantalla completa: la imagen, su leyenda original, documento, año y página (con el PDF en la laptop). Va en
 *  document.body: un panel con «transform» encerraría el «position: fixed» en el panel. */
export function VisorDoc({ fotos, inicio, onCerrar }: { fotos: FotoVista[]; inicio: number; onCerrar: () => void }) {
  const [i, setI] = useState(inicio);
  const f = fotos[i];
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCerrar();
      if (e.key === "ArrowRight") setI((x) => Math.min(fotos.length - 1, x + 1));
      if (e.key === "ArrowLeft") setI((x) => Math.max(0, x - 1));
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [fotos.length, onCerrar]);
  if (!f) return null;
  const ref = `${f.doc}${f.anio ? ` (${f.anio})` : ""}, p. ${f.pagina ?? "—"}`;
  const pdf = f.archivo ? `${API_URL}/biblioteca/pdf/${encodeURIComponent(f.archivo)}#page=${f.pagina ?? 1}` : undefined;
  return createPortal(
    <div className="visor-fotos" onClick={(e) => { e.stopPropagation(); onCerrar(); }}>
      <div className="visor-caja" onClick={(e) => e.stopPropagation()}>
        <div className="visor-cab">
          <b><Camera size={15} /> {TIPO[f.tipo] ?? "Figura"} {i + 1} de {fotos.length}{f.quien ? ` · ${f.quien}` : ""}</b>
          <button onClick={onCerrar} aria-label="Cerrar"><X size={16} /></button>
        </div>
        <div className="visor-img">
          <button className="visor-nav" disabled={i === 0} onClick={() => setI(i - 1)} aria-label="Anterior"><ChevronLeft size={22} /></button>
          <img src={urlFigura(f.imagen)} alt={f.titulo} />
          <button className="visor-nav" disabled={i === fotos.length - 1} onClick={() => setI(i + 1)} aria-label="Siguiente"><ChevronRight size={22} /></button>
        </div>
        <q className="visor-ley">{f.titulo}</q>
        <small className="visor-fuente">
          {pdf ? <a href={pdf} target="_blank" rel="noreferrer">{ref}</a> : ref}
          {f.ocr ? " · leyenda leída de imagen (OCR)" : ""}
        </small>
        <small className="visor-nota">Foto del autor del documento en la página de la cita o en una contigua: muestra lo que él describió
          en ese lugar. Confirmar en el PDF (abre solo en la laptop).</small>
      </div>
    </div>,
    document.body,
  );
}

/** Miniaturas que abren el visor (máx. `max`; el resto, en «+N»). */
export function MiniFotos({ fotos, max = 4, clase = "" }: { fotos: FotoVista[]; max?: number; clase?: string }) {
  const [abierta, setAbierta] = useState<number | null>(null);
  if (!fotos.length) return null;
  return (
    <>
      <div className={`galeria-sm fotos-loc ${clase}`}>
        {fotos.slice(0, max).map((f, k) => (
          <button key={f.imagen} className="mini" onClick={(e) => { e.stopPropagation(); setAbierta(k); }}
            title={`${f.quien ? `${f.quien} · ` : ""}${f.titulo}`}>
            <img src={urlFigura(f.imagen)} alt="" loading="lazy" />
            {f.quien && <i>{f.quien}</i>}
          </button>
        ))}
        {fotos.length > max && (
          <button className="mini mas" onClick={(e) => { e.stopPropagation(); setAbierta(max); }}>+{fotos.length - max}</button>
        )}
      </div>
      {abierta != null && <VisorDoc fotos={fotos} inicio={abierta} onCerrar={() => setAbierta(null)} />}
    </>
  );
}

/** Abre el visor desde fuera de React (la ficha de un punto del mapa, que es HTML de Leaflet): lo muestra <VisorGlobal/>. */
export function abrirVisorDoc(fotos: FotoVista[], inicio = 0) {
  window.dispatchEvent(new CustomEvent("prospector-visor-doc", { detail: { fotos, inicio } }));
}

/** Visor de las fotos que se abren desde el mapa (va una vez en App). */
export function VisorGlobal() {
  const [v, setV] = useState<{ fotos: FotoVista[]; inicio: number } | null>(null);
  useEffect(() => {
    const abrir = (e: Event) => setV((e as CustomEvent<{ fotos: FotoVista[]; inicio: number }>).detail);
    window.addEventListener("prospector-visor-doc", abrir);
    return () => window.removeEventListener("prospector-visor-doc", abrir);
  }, []);
  return v && v.fotos.length ? <VisorDoc key={`${v.fotos[0].imagen}|${v.inicio}`} fotos={v.fotos} inicio={v.inicio} onCerrar={() => setV(null)} /> : null;
}
