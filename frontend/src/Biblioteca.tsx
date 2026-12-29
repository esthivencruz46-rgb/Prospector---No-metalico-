// BIBLIOTECA DE BOLETINES (29/11/2026, pedido del usuario: «descargar y leer boletines automáticamente» y «poner un
// conjunto de palabras y que me dé lo relacionado»). Backend `biblioteca.py`:
//  · Buscar: palabras o frases separadas por comas (con sinónimos geológicos, plural y género) → páginas de los
//    boletines con el fragmento resaltado, unidades nombradas y PALABRAS RELACIONADAS (tocar = agregar a la búsqueda).
//  · Mis boletines: los PDF de la carpeta «boletines», leídos solos al llegar (índice por página).
//  · Por descargar: todos los boletines de GEOCATMIN que faltan, priorizados; la descarga la hace el usuario en su
//    navegador (el repositorio de INGEMMET tiene protección anti-bots) y el PDF se lee solo al guardarlo en la carpeta.
//    28/12/2026: también los de PELIGROS geológicos (Serie C e informes técnicos: zonas más locales, con más detalle;
//    pedido del usuario) y las demás series; «Fuentes de información» muestra el área que estudia cada uno.
import { useEffect, useMemo, useState } from "react";
import { BookText, Download, ExternalLink, LibraryBig, RefreshCw, Search, X } from "lucide-react";
import { API_URL, pedirCrudo } from "./api";
import Paginador, { usePaginas } from "./Paginador";
import LugaresBoletines, { type LugarCitado } from "./LugaresBoletines";

interface BoletinLocal { archivo: string; codigo: string | null; titulo: string; paginas: number; sin_texto: number; indexado: string; segundos: number; ocr: number }
interface EstadoBib {
  disponible: boolean; carpeta: string; estado: string; hechos: number; total: number; actual: string | null; error: string | null;
  n_boletines: number; n_paginas: number; n_sin_texto: number; n_ocr: number; ocr: string | null; boletines: BoletinLocal[]; nota: string | null;
}
interface Resultado { archivo: string; codigo: string | null; titulo: string; pagina: number; fragmento: string; conceptos: string[]; veces: number; unidades: string[]; ocr: boolean }
interface Busqueda {
  consulta: string; segundos: number; total_paginas: number; resultados: Resultado[];
  conceptos: { texto: string; sinonimos: string[]; n_variantes: number }[];
  boletines: { archivo: string; codigo: string | null; titulo: string; paginas: number }[];
  unidades: { nombre: string; paginas: number }[]; relacionadas: { palabra: string; veces: number; paginas: number }[];
}
interface BoletinCat {
  codigo: string | null; tipo: string; titulo: string; link: string | null; km_fabrica: number | null; silicea_ab_km2: number; descargado: boolean; grupo: number;
  serie?: string; anio?: number | null; lugar?: string | null;
}

const EJEMPLOS = ["arena cuarzosa, blanca, grano grueso", "SiO2, Fe2O3", "cuarcita, Hualhuani", "caliza, CaO", "diatomita", "eólico, dunas"];
const GRUPO_TXT: Record<number, string> = { 1: "Rocas y minerales industriales", 2: "Carta geológica", 3: "Regional y otras series", 4: "Peligros geológicos" };

async function pedir<T>(ruta: string, init?: RequestInit): Promise<T> {
  const r = await pedirCrudo(`${API_URL}${ruta}`, init, 120000);
  if (!r.ok) {
    let d = `Error ${r.status}`;
    try { d = (await r.json()).detail ?? d; } catch { /* sin cuerpo */ }
    throw new Error(d);
  }
  return r.json();
}
const urlPdf = (archivo: string, pagina?: number) => `${API_URL}/biblioteca/pdf/${encodeURIComponent(archivo)}${pagina ? `#page=${pagina}` : ""}`;

/** «… texto con «resaltado» …» → spans con <mark> */
function Fragmento({ t }: { t: string }) {
  const partes = t.split(/(«[^»]*»)/g);
  return <>{partes.map((p, i) => (p.startsWith("«") && p.endsWith("»") ? <mark key={i}>{p.slice(1, -1)}</mark> : <span key={i}>{p}</span>))}</>;
}

export default function Biblioteca({ onCerrar, materia, nombreMateria, onIrLugar, onFuentes, inicial = "buscar" }: {
  onCerrar: () => void; materia: string; nombreMateria: string; onIrLugar: (l: LugarCitado) => void;
  /** abre «Fuentes de información» (el área que estudia cada documento) */
  onFuentes?: () => void;
  inicial?: "buscar" | "lugares" | "mios" | "faltan";
}) {
  const [pestana, setPestana] = useState<"buscar" | "lugares" | "mios" | "faltan">(inicial);
  const [est, setEst] = useState<EstadoBib | null>(null);
  const [errEst, setErrEst] = useState<string | null>(null);
  const [q, setQ] = useState(() => { try { return localStorage.getItem("prospector-rmi:biblio-q") || ""; } catch { return ""; } });
  const [todas, setTodas] = useState(true);
  const [res, setRes] = useState<Busqueda | null>(null);
  const [buscando, setBuscando] = useState(false);
  const [errBus, setErrBus] = useState<string | null>(null);
  const [filtroBol, setFiltroBol] = useState<string | null>(null);
  const [cat, setCat] = useState<{ total: number; descargados: number; boletines: BoletinCat[]; nota: string } | null>(null);
  const [errCat, setErrCat] = useState<string | null>(null);
  const [grupoCat, setGrupoCat] = useState<0 | 1 | 2 | 3 | 4>(0);
  const [ordenCat, setOrdenCat] = useState<"prioridad" | "distancia">("prioridad");

  // estado de la biblioteca: al abrir, cada 4 s mientras indexa y cada 30 s para ver si llegaron PDF nuevos
  useEffect(() => {
    let vivo = true, t: ReturnType<typeof setTimeout>;
    const leer = async () => {
      try {
        const e = await pedir<EstadoBib>("/biblioteca/estado");
        if (!vivo) return;
        setEst(e); setErrEst(null);
        t = setTimeout(leer, e.estado === "indexando" ? 4000 : 30000);
      } catch (e) {
        if (vivo) { setErrEst((e as Error).message); t = setTimeout(leer, 30000); }
      }
    };
    void leer();
    return () => { vivo = false; clearTimeout(t); };
  }, []);

  useEffect(() => {
    if (pestana !== "faltan" || cat) return;
    pedir<typeof cat>("/biblioteca/catalogo").then(setCat).catch((e) => setErrCat((e as Error).message));
  }, [pestana, cat, est?.n_boletines]);

  async function buscar(texto = q, bol: string | null = filtroBol) {
    const t = texto.trim();
    if (!t) return;
    setBuscando(true); setErrBus(null);
    try { localStorage.setItem("prospector-rmi:biblio-q", t); } catch { /* sin almacenamiento */ }
    try {
      const p = new URLSearchParams({ q: t, todas: String(todas), limite: "200" });
      if (bol) p.set("boletin", bol);
      setRes(await pedir<Busqueda>(`/biblioteca/buscar?${p}`));
    } catch (e) {
      setErrBus((e as Error).message);
    } finally {
      setBuscando(false);
    }
  }
  const agregar = (palabra: string) => {
    const n = q.trim() ? `${q.trim()}, ${palabra}` : palabra;
    setQ(n); void buscar(n);
  };

  const sinRes = useMemo<Resultado[]>(() => [], []);
  const pag = usePaginas(res?.resultados ?? sinRes);
  const faltan = useMemo(() => {
    const xs = (cat?.boletines ?? []).filter((b) => !b.descargado && (!grupoCat || b.grupo === grupoCat));
    return ordenCat === "distancia" ? [...xs].sort((a, b) => (a.km_fabrica ?? 1e9) - (b.km_fabrica ?? 1e9)) : xs;
  }, [cat, grupoCat, ordenCat]);
  const pagCat = usePaginas(faltan);

  const seg = <T extends string | number>(val: T, set: (v: T) => void, ops: [T, string][]) => (
    <div className="seg-rk seg-sm">{ops.map(([v, t]) => <button key={String(v)} className={val === v ? "on" : ""} onClick={() => set(v)}>{t}</button>)}</div>
  );
  const indexando = est?.estado === "indexando";

  return (
    <div className="panel-ranking panel-biblio">
      <div className="cab-pet"><b><BookText size={17} /> Biblioteca de boletines</b><button onClick={onCerrar} aria-label="Cerrar"><X size={16} /></button></div>
      {errEst && <p className="error-mp">No responde el servidor: {errEst}</p>}
      {est && !est.disponible && <p className="explica">{est.nota}</p>}
      {est?.disponible && (
        <small className="explica">
          {est.n_boletines} documentos leídos · {est.n_paginas.toLocaleString("es-PE")} páginas
          {est.n_ocr > 0 && <> · {est.n_ocr.toLocaleString("es-PE")} con contenido de imagen leído por OCR</>}
          {indexando && est.total > 0 && <> · <b className="leyendo">leyendo {est.hechos}/{est.total}{est.actual ? ` (${est.actual.slice(0, 28)}…)` : ""}</b></>}
        </small>
      )}
      {seg(pestana, setPestana, [["buscar", "Buscar"], ["lugares", "Lugares citados"], ["mios", `Mis boletines (${est?.n_boletines ?? "…"})`], ["faltan", "Por descargar"]])}

      {pestana === "lugares" && (
        <LugaresBoletines materia={materia} nombreMateria={nombreMateria} enLaptop={!!est?.disponible} onIr={onIrLugar} />
      )}

      {pestana === "buscar" && (
        <>
          <form className="busca-bib" onSubmit={(e) => { e.preventDefault(); void buscar(); }}>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Palabras o frases separadas por comas" aria-label="Palabras a buscar" />
            <button type="submit" className="primario" disabled={buscando || !q.trim()}><Search size={15} /></button>
          </form>
          <div className="fila-bib">
            {seg(todas ? "todas" : "alguna", (v) => setTodas(v === "todas"), [["todas", "Todas en la página"], ["alguna", "Alguna"]])}
          </div>
          {!res && (
            <div className="chips-bib">
              <small>Ejemplos:</small>
              {EJEMPLOS.map((x) => <button key={x} className="chip-bib" onClick={() => { setQ(x); void buscar(x); }}>{x}</button>)}
            </div>
          )}
          {buscando && <p className="explica">Buscando…</p>}
          {errBus && <p className="error-mp">{errBus}</p>}
          {res && !buscando && (
            <>
              <small className="explica">
                <b>{res.total_paginas.toLocaleString("es-PE")}</b> página{res.total_paginas === 1 ? "" : "s"} en {res.boletines.length} {res.boletines.length === 1 ? "boletín" : "boletines"} · {res.segundos} s
                {res.conceptos.some((c) => c.sinonimos.length) && <> · también busca: {res.conceptos.filter((c) => c.sinonimos.length).map((c) => `${c.texto} → ${c.sinonimos.slice(0, 4).join(", ")}${c.sinonimos.length > 4 ? "…" : ""}`).join(" · ")}</>}
              </small>
              {res.relacionadas.length > 0 && (
                <div className="chips-bib">
                  <small>Relacionadas (toca para sumar):</small>
                  {res.relacionadas.slice(0, 16).map((r) => (
                    <button key={r.palabra} className="chip-bib rel" title={`${r.veces} veces en ${r.paginas} páginas halladas`} onClick={() => agregar(r.palabra)}>{r.palabra}</button>
                  ))}
                </div>
              )}
              {res.unidades.length > 0 && (
                <div className="chips-bib">
                  <small>Unidades que nombran:</small>
                  {res.unidades.slice(0, 12).map((u) => (
                    <button key={u.nombre} className="chip-bib uni" title={`en ${u.paginas} página(s)`} onClick={() => agregar(u.nombre.replace(/^(Formación|Grupo|Miembro|Depósitos?|Complejo) /, ""))}>{u.nombre} <i>{u.paginas}</i></button>
                  ))}
                </div>
              )}
              {res.boletines.length > 1 && (
                <div className="chips-bib">
                  <small>Por boletín:</small>
                  {filtroBol && <button className="chip-bib on" onClick={() => { setFiltroBol(null); void buscar(q, null); }}>todos ✕</button>}
                  {res.boletines.slice(0, 10).map((b) => (
                    <button key={b.archivo} className={filtroBol === b.archivo ? "chip-bib on" : "chip-bib"} title={b.titulo}
                      onClick={() => { setFiltroBol(b.archivo); void buscar(q, b.archivo); }}>{b.codigo ?? b.archivo.slice(0, 10)} <i>{b.paginas}</i></button>
                  ))}
                </div>
              )}
              <Paginador p={pag} />
              <ol ref={pag.ref} className="lista-bib">
                {pag.items.map((r) => (
                  <li key={`${r.archivo}|${r.pagina}`} className={r.ocr ? "de-ocr" : undefined}>
                    <div className="fila-q">
                      <b>{r.codigo ?? "—"} · pág. {r.pagina}{r.ocr && <span className="ocr-bib" title="Lo hallado estaba como IMAGEN en el PDF (página escaneada, tabla o gráfico) y se leyó con OCR: revisa las cifras en el PDF">leído de imagen · OCR</span>}</b>
                      <a href={urlPdf(r.archivo, r.pagina)} target="_blank" rel="noreferrer" title="Abrir el PDF en esta página"><ExternalLink size={13} /> PDF</a>
                    </div>
                    <small className="tit-bib">{r.titulo}</small>
                    <p className="frag-bib"><Fragmento t={r.fragmento} /></p>
                    <div className="meta-bib">
                      {r.conceptos.map((c) => <span key={c} className="con-bib">{c}</span>)}
                      {r.unidades.slice(0, 3).map((u) => <span key={u} className="uni-bib">{u}</span>)}
                    </div>
                  </li>
                ))}
              </ol>
              <Paginador p={pag} />
            </>
          )}
        </>
      )}

      {pestana === "mios" && est && (
        <>
          <small className="explica">
            Carpeta: <code>{est.carpeta}</code>. Guarda ahí cualquier boletín en PDF: se lee solo (≈ 1 s cada uno) y entra a la búsqueda.
            {est.ocr ? <> Las páginas escaneadas y las tablas o gráficos pegados como imagen se leen con OCR ({est.ocr}); en los resultados salen marcados «leído de imagen».</>
              : <> Sin OCR instalado: lo que está como imagen no entra.</>}
            {est.n_sin_texto > 0 && <> {est.n_sin_texto.toLocaleString("es-PE")} páginas quedan sin texto legible (mapas y fotos).</>}
          </small>
          <button className="enlace" disabled={indexando} onClick={async () => { try { setEst({ ...est, ...(await pedir<Partial<EstadoBib>>("/biblioteca/revisar", { method: "POST" })) }); } catch (e) { setErrEst((e as Error).message); } }}>
            <RefreshCw size={13} /> Revisar la carpeta ahora
          </button>
          {est.error && <p className="error-mp">{est.error}</p>}
          <ul className="lista-bib mios">
            {est.boletines.map((b) => (
              <li key={b.archivo}>
                <div className="fila-q"><b>{b.codigo ?? "—"}</b><a href={urlPdf(b.archivo)} target="_blank" rel="noreferrer"><ExternalLink size={13} /> PDF</a></div>
                <small className="tit-bib">{b.titulo}</small>
                <small>{b.paginas} págs{b.ocr ? ` · ${b.ocr} con imagen leída por OCR` : ""}{b.sin_texto ? ` · ${b.sin_texto} sin texto legible` : ""} · leído en {b.segundos} s</small>
              </li>
            ))}
          </ul>
        </>
      )}

      {pestana === "faltan" && (
        <>
          {errCat && <p className="error-mp">No se pudo armar la lista: {errCat}</p>}
          {!cat && !errCat && <p className="explica">Consultando el índice de boletines de GEOCATMIN…</p>}
          {cat && (
            <>
              <small className="explica">
                {cat.descargados} de {cat.total} documentos del índice de GEOCATMIN ya están en tu carpeta. {cat.nota}
                {" "}Prioridad: rocas industriales, luego cartas geológicas con más geología silícea A/B en su área. Los de
                peligros geológicos (Serie C e informes técnicos) describen zonas más locales, con más detalle del lugar.
              </small>
              {onFuentes && <button className="enlace" onClick={onFuentes}><LibraryBig size={13} /> Ver en el mapa el área que estudia cada documento</button>}
              <div className="filtros-rk">
                <label>Tipo</label>{seg(grupoCat, setGrupoCat, [[0, "Todos"], [1, "Rocas ind."], [2, "Cartas"], [4, "Peligros"], [3, "Regionales"]])}
                <label>Orden</label>{seg(ordenCat, setOrdenCat, [["prioridad", "Prioridad"], ["distancia", "Cerca de la fábrica"]])}
              </div>
              <Paginador p={pagCat} />
              <ol ref={pagCat.ref} className="lista-bib">
                {pagCat.items.map((b) => (
                  <li key={(b.codigo ?? "") + b.titulo}>
                    <div className="fila-q">
                      <b>{b.codigo ?? "—"}</b>
                      {b.link && <a href={b.link} target="_blank" rel="noreferrer" title="Abre la página del repositorio de INGEMMET en tu navegador"><Download size={13} /> Descargar</a>}
                    </div>
                    <small className="tit-bib">{b.titulo}{b.anio ? ` (${b.anio})` : ""}</small>
                    <small>{GRUPO_TXT[b.grupo] ?? b.tipo}{b.lugar ? ` · ${b.lugar}` : ""} · {b.silicea_ab_km2 ? `${Math.round(b.silicea_ab_km2).toLocaleString("es-PE")} km² silíceos A/B · ` : ""}{b.km_fabrica != null ? `${b.km_fabrica} km de la fábrica` : ""}</small>
                  </li>
                ))}
              </ol>
              <Paginador p={pagCat} />
            </>
          )}
        </>
      )}
    </div>
  );
}
