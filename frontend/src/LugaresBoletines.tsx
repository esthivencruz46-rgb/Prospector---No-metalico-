// LUGARES CITADOS POR LOS BOLETINES (14/12/2026, pedido del usuario: «si el boletín indica lugares citados, una opción
// de qué lugares y qué hay de interés de la materia prima requerida»). GET /biblioteca/lugares?materia=…: cada lugar
// que un boletín nombra (cerro, quebrada, cantera, caserío… o coordenadas UTM del texto) al describir la roca de la
// materia prima activa o una cantera/ocurrencia de ella, con su lectura, lo que interesa y la cita. Tocar = ir al lugar.
import { useEffect, useMemo, useState } from "react";
import { MapPin } from "lucide-react";
import { API_URL, pedirCrudo } from "./api";
import Paginador, { usePaginas } from "./Paginador";

export interface LugarCitado {
  celda: string; nombre: string; tipo: string; lat: number; lon: number; codigo: string; archivo: string; pagina: number;
  ocr: boolean; cita: string; unidades: string[]; roca: string | null; nivel: "alta" | "media" | "baja" | "no" | null;
  puntaje: number | null; a_favor?: string[]; en_contra?: string[]; quimica?: Record<string, number | null>[];
  interes?: string; cantera: boolean;
}

const NIVEL: Record<string, string> = { alta: "apta", media: "media", baja: "baja", no: "no apta" };

export default function LugaresBoletines({ materia, nombreMateria, enLaptop, onIr }: {
  materia: string; nombreMateria: string;
  /** los PDF solo se abren donde está la biblioteca (laptop) */
  enLaptop: boolean;
  onIr: (l: LugarCitado) => void;
}) {
  const [xs, setXs] = useState<LugarCitado[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [filtro, setFiltro] = useState<"buenas" | "todas">("buenas");
  const [q, setQ] = useState("");
  const [abierta, setAbierta] = useState<string | null>(null);

  useEffect(() => {
    let vivo = true;
    setXs(null); setErr(null);
    pedirCrudo(`${API_URL}/biblioteca/lugares?materia=${encodeURIComponent(materia)}`, undefined, 120000)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`Error ${r.status}`))))
      .then((d: { lugares: LugarCitado[] }) => { if (vivo) setXs(d.lugares); })
      .catch((e) => { if (vivo) setErr((e as Error).message); });
    return () => { vivo = false; };
  }, [materia]);

  const lista = useMemo(() => {
    const t = q.trim().toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
    return (xs ?? []).filter((l) => {
      if (filtro === "buenas" && !(l.nivel === "alta" || l.nivel === "media" || (l.cantera && !l.nivel))) return false;
      if (!t) return true;
      const h = `${l.nombre} ${l.celda} ${l.codigo} ${l.unidades.join(" ")} ${l.interes ?? ""}`.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
      return h.includes(t);
    });
  }, [xs, filtro, q]);
  const pag = usePaginas(lista);

  if (err) return <p className="error-mp">No se pudieron leer los lugares: {err}</p>;
  if (!xs) return <p className="explica">Leyendo los lugares citados…</p>;
  return (
    <div className="lugares-bol">
      <small className="explica">
        Lugares que los boletines nombran al describir <b>{nombreMateria.toLowerCase()}</b> o una cantera u ocurrencia de ella
        ({xs.length} en total). Tocar uno lleva al punto y elige su cuadrícula.
      </small>
      <div className="fila-bib">
        <div className="seg-rk seg-sm">
          <button className={filtro === "buenas" ? "on" : ""} onClick={() => setFiltro("buenas")}>Aptas, medias y canteras</button>
          <button className={filtro === "todas" ? "on" : ""} onClick={() => setFiltro("todas")}>Todas</button>
        </div>
        <input className="filtro-lug" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filtrar: lugar, cuadrícula, unidad…" aria-label="Filtrar lugares" />
      </div>
      {!lista.length && <p className="explica">Ningún lugar con este filtro{xs.length ? "; prueba «Todas»" : " para esta materia prima"}.</p>}
      <Paginador p={pag} />
      <ol className="puntos-bol lista-lug">
        {pag.items.map((l) => {
          const k = `${l.celda}|${l.nombre}|${l.codigo}|${l.pagina}`;
          const pdf = `${API_URL}/biblioteca/pdf/${encodeURIComponent(l.archivo)}#page=${l.pagina}`;
          return (
            <li key={k} onClick={() => onIr(l)}>
              <span className={`num-bol ${l.nivel ? `nv-${l.nivel}` : "cantera"}`}><MapPin size={12} /></span>
              <span className="nom-bol">
                <b>{l.nombre}</b> <span className="mono">{l.celda}</span>
                {l.nivel ? <span className={`eti nv-txt-${l.nivel}`}> {NIVEL[l.nivel]}</span> : <span className="eti"> cantera citada</span>}
              </span>
              <small>
                {l.interes || l.roca || "—"}
                {l.unidades.length ? ` · ${l.unidades.map((u) => u[0].toUpperCase() + u.slice(1)).join(", ")}` : ""}
              </small>
              <small>
                {enLaptop
                  ? <a href={pdf} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>Bol. {l.codigo}, p. {l.pagina}</a>
                  : <>Bol. {l.codigo}, p. {l.pagina}</>}
                {l.ocr ? " · OCR" : ""}
                {" · "}
                <button className="enlace" onClick={(e) => { e.stopPropagation(); setAbierta(abierta === k ? null : k); }}>
                  {abierta === k ? "ocultar cita" : "ver cita"}
                </button>
              </small>
              {abierta === k && <small className="cita-lug">«{l.cita}»</small>}
            </li>
          );
        })}
      </ol>
      <Paginador p={pag} />
      <small className="nota"><MapPin size={11} /> Ubicados por el nombre (poblados del INEI, OpenStreetMap) dentro del área del boletín, o por las
        coordenadas que escribe el boletín. Lectura automática del texto: confirmar en el PDF.</small>
    </div>
  );
}
