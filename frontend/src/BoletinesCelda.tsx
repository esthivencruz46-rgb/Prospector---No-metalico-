// LO QUE LOS BOLETINES DICEN DE UNA CUADRÍCULA (29/11/2026, pedido del usuario: «si el boletín dice "en tal lugar",
// marcarlo en la cuadrícula; incorporar mapas y estratigrafía»). GET /biblioteca/celda/{código}: canteras con química y
// lugares citados (numerados, también en el mapa), estratigrafía de cada unidad (espesor, contactos, edad) y la figura
// de la columna estratigráfica del boletín que más unidades de la cuadrícula nombra.
import { useEffect, useState } from "react";
import { BookOpen, MapPin } from "lucide-react";
import { API_URL, pedirCrudo } from "./api";

export interface PuntoBoletin {
  n: number; clase: "cantera" | "lugar"; nombre: string; lat: number; lon: number; unidad: string; detalle: string;
  ref: string; nivel: "alta" | "media" | "baja" | "no" | null; cita: string; archivo?: string; pagina?: number; ocr?: boolean;
  interes?: string;
}
interface Frase { texto: string; codigo: string; archivo: string; pagina: number; ocr: boolean }
interface DatosCelda {
  puntos: PuntoBoletin[];
  /** regional = de un boletín de toda una región (no es una sección medida en esta zona); van después de las locales */
  columnas: { codigo: string; pagina: number; titulo: string; imagen: string; comunes: string[]; archivo: string; regional?: boolean }[];
  unidades: Record<string, { n_paginas: number; estratigrafia: { espesor?: Frase[]; contacto?: Frase[]; edad?: Frase[] } }>;
}
/** figura o tabla recortada de un documento de la biblioteca (24/12/2026) */
interface Figura {
  codigo: string; anio: number | null; pagina: number; tipo: string; titulo: string; lugar: string | null; km: number | null;
  nivel: number; comunes: string[]; imagen: string; archivo?: string; ocr?: boolean;
}
const TIPO_FIG: Record<string, string> = { foto: "Foto", tabla: "Tabla", figura: "Figura", columna: "Columna", grafico: "Gráfico", mapa: "Mapa" };

const NIVEL: Record<string, string> = { alta: "apta", media: "media", baja: "baja", no: "no apta" };
const corto = (u: string) => u.split(" - ").pop()!.replace("Formación ", "Fm. ").replace("Grupo ", "Gpo. ");
const enlace = (f: { archivo?: string; pagina?: number }) =>
  f.archivo ? `${API_URL}/biblioteca/pdf/${encodeURIComponent(f.archivo)}#page=${f.pagina}` : undefined;

export default function BoletinesCelda({ codigo, unidades, onPuntos, onIr, materia = "arena_silicea" }: {
  codigo: string; unidades: string[];
  /** materia prima activa: los lugares citados son los de ESA roca (14/12/2026) */
  materia?: string;
  /** puntos numerados para dibujarlos en el mapa */
  onPuntos: (p: PuntoBoletin[]) => void;
  onIr: (p: PuntoBoletin) => void;
}) {
  const [d, setD] = useState<DatosCelda | null>(null);
  const [figs, setFigs] = useState<Figura[]>([]);
  const clave = unidades.join("|");
  useEffect(() => {
    let vivo = true;
    setD(null); onPuntos([]);
    pedirCrudo(`${API_URL}/biblioteca/celda/${encodeURIComponent(codigo)}?unidades=${encodeURIComponent(clave)}&materia=${encodeURIComponent(materia)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((x: DatosCelda | null) => { if (vivo && x) { setD(x); onPuntos(x.puntos); } })
      .catch(() => { /* sin servidor: no se muestra */ });
    setFigs([]);
    pedirCrudo(`${API_URL}/biblioteca/figuras/${encodeURIComponent(codigo)}?unidades=${encodeURIComponent(clave)}&materia=${encodeURIComponent(materia)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((x: { figuras: Figura[] } | null) => { if (vivo && x) setFigs(x.figuras || []); })
      .catch(() => { /* sin servidor */ });
    return () => { vivo = false; onPuntos([]); };
  }, [codigo, clave, materia]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!d) return null;
  const uds = Object.entries(d.unidades).filter(([, e]) => Object.values(e.estratigrafia || {}).some((v) => v?.length));
  if (!d.puntos.length && !d.columnas.length && !uds.length && !figs.length) return null;
  const col = d.columnas[0];
  return (
    <details className="plegable bol-celda">
      <summary>
        <b><BookOpen size={14} /> Boletines</b>
        <span className="tenue">
          {d.puntos.length ? `${d.puntos.length} lugar${d.puntos.length > 1 ? "es" : ""} en el mapa` : "sin lugares citados"}
          {col ? " · columna estratigráfica" : ""}{uds.length ? ` · estratigrafía de ${uds.length}` : ""}
          {figs.length ? ` · ${figs.length} figura${figs.length > 1 ? "s" : ""} y tablas` : ""}
        </span>
      </summary>
      {!!d.puntos.length && (
        <ol className="puntos-bol">
          {d.puntos.map((p) => (
            <li key={p.n} onClick={() => onIr(p)} title={p.cita}>
              <span className={`num-bol ${p.clase === "cantera" ? "cantera" : `nv-${p.nivel ?? "x"}`}`}>{p.n}</span>
              <span className="nom-bol"><b>{p.nombre}</b>{p.unidad ? ` · ${p.unidad}` : ""}</span>
              <small>
                {p.clase === "cantera" ? p.detalle : `${p.nivel ? `${materia === "arena_silicea" ? "para vidrio" : "lectura"}: ${NIVEL[p.nivel]}` : "cantera u ocurrencia citada"}`}
                {" · "}{enlace(p) ? <a href={enlace(p)} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>{p.ref}</a> : p.ref}
                {p.ocr ? " · OCR" : ""}
              </small>
              {p.clase === "lugar" && p.interes && <small className="interes-bol">{p.interes}</small>}
            </li>
          ))}
        </ol>
      )}
      {uds.map(([u, e]) => (
        <div key={u} className="estr-bol">
          <b>{corto(u)}</b>
          {(["espesor", "contacto", "edad"] as const).map((t) => {
            const f = e.estratigrafia[t]?.[0];
            return f ? (
              <p key={t}><span className="eti">{t === "espesor" ? "Espesor" : t === "contacto" ? "Contactos" : "Edad"}</span>{" "}
                «{f.texto.length > 260 ? f.texto.slice(0, 260) + "…" : f.texto}»{" "}
                <a href={enlace(f)} target="_blank" rel="noreferrer">Bol. {f.codigo}, p. {f.pagina}</a></p>
            ) : null;
          })}
        </div>
      ))}
      {col && (
        <figure className="col-bol">
          <a href={`${API_URL}/biblioteca/columna/${encodeURIComponent(col.imagen)}`} target="_blank" rel="noreferrer">
            <img src={`${API_URL}/biblioteca/columna/${encodeURIComponent(col.imagen)}`} alt={col.titulo} loading="lazy" />
          </a>
          <figcaption>{col.titulo} — Bol. {col.codigo}, p. {col.pagina}
            {col.comunes.length ? ` · nombra ${col.comunes.map((x) => x[0].toUpperCase() + x.slice(1)).join(", ")}` : " · columna general del boletín"}
            {col.regional ? " · columna regional (no es una sección medida en esta zona)" : ""}</figcaption>
        </figure>
      )}
      {!!figs.length && (
        <div className="figs-bol">
          <span className="eti">Figuras y tablas de los documentos</span>
          <div className="figs-rejilla">
            {figs.map((f) => (
              <figure key={f.imagen}>
                <a href={`${API_URL}/biblioteca/figura/${encodeURIComponent(f.imagen)}`} target="_blank" rel="noreferrer">
                  <img src={`${API_URL}/biblioteca/figura/${encodeURIComponent(f.imagen)}`} alt={f.titulo} loading="lazy" />
                </a>
                <figcaption><b>{TIPO_FIG[f.tipo] ?? f.tipo}</b> {f.titulo.length > 140 ? f.titulo.slice(0, 140) + "…" : f.titulo}
                  <small> — {enlace(f) ? <a href={enlace(f)} target="_blank" rel="noreferrer">{f.codigo}{f.anio ? ` (${f.anio})` : ""}, p. {f.pagina}</a>
                    : `${f.codigo}${f.anio ? ` (${f.anio})` : ""}, p. ${f.pagina}`}
                    {f.lugar ? ` · ${f.lugar}${f.km ? ` a ${f.km} km` : " (en la cuadrícula)"}` : f.comunes.length ? ` · ${f.comunes.join(", ")}` : ""}
                    {f.ocr ? " · OCR" : ""}</small></figcaption>
              </figure>
            ))}
          </div>
        </div>
      )}
      <small className="nota"><MapPin size={11} /> Lugares ubicados por su nombre (poblados del INEI, OpenStreetMap) o por coordenadas
        del boletín; lectura automática: confirmar en el PDF.</small>
    </details>
  );
}
