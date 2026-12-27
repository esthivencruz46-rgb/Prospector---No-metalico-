// EMIT de la NASA en la cuadrícula (26/12/2026, pedido del usuario: «minerales con EMIT para dolomita y caliza»).
// Catálogo público (GET /emit/cobertura → CMR de la NASA, sin cuenta): cuántas tomas del mapa de minerales a 60 m hay
// sobre el área, la más despejada, su vista previa y el enlace a Earthdata Search. El mapa de calcita/dolomita por
// píxel necesita una cuenta gratuita de Earthdata (pendiente).
import { useEffect, useState } from "react";
import { Orbit } from "lucide-react";
import { API_URL, pedirCrudo } from "./api";

interface Toma { fecha_utc: string; nubes: number | null; titulo: string; mb: number; vista_previa?: string; nc?: string }
interface Cobertura { n_tomas: number; n_despejadas: number; mejor: Toma | null; ultima: Toma | null; tomas: Toma[]; earthdata_search: string; nota: string }

const cache = new Map<string, Cobertura>();
const fecha = (t: string) => t.slice(0, 10).split("-").reverse().join("/");

export default function EmitCelda({ sur, oeste, norte, este, materia }: { sur: number; oeste: number; norte: number; este: number; materia: string }) {
  const clave = [sur, oeste, norte, este].map((v) => v.toFixed(4)).join(",");
  const [d, setD] = useState<Cobertura | null>(cache.get(clave) ?? null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (cache.has(clave)) { setD(cache.get(clave)!); return; }
    let vivo = true;
    setD(null); setError(null);
    pedirCrudo(`${API_URL}/emit/cobertura?sur=${sur}&oeste=${oeste}&norte=${norte}&este=${este}`, undefined, 40000)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status === 424 ? "el catálogo de la NASA no respondió" : `error ${r.status}`))))
      .then((x: Cobertura) => { cache.set(clave, x); if (vivo) setD(x); })
      .catch((e) => { if (vivo) setError((e as Error).message); });
    return () => { vivo = false; };
  }, [clave]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <small className="nota emit-error">EMIT (NASA): {error}.</small>;
  if (!d) return null;
  const roca = materia === "dolomita" ? "dolomita" : "calcita";
  return (
    <details className="plegable emit-celda">
      <summary>
        <b><Orbit size={14} /> EMIT · NASA (minerales a 60 m): {d.n_tomas} toma{d.n_tomas === 1 ? "" : "s"}</b>
        <small>{d.mejor ? `la más despejada ${fecha(d.mejor.fecha_utc)} (${d.mejor.nubes} % de nubes)` : "sin tomas sobre esta área"}
          {d.n_despejadas ? ` · ${d.n_despejadas} con ≤ 20 % de nubes` : ""}</small>
      </summary>
      <small className="explica">EMIT es un espectrómetro de 285 bandas en la Estación Espacial: identifica por píxel de 60 m la
        <b> calcita</b> y la <b>dolomita</b> (y yeso, arcillas, goethita y hematita) por la forma de su absorción en el infrarrojo de
        onda corta; Sentinel-2 no puede separarlas. Aquí la buscarías como «{roca}».</small>
      {d.tomas.length > 0 && (
        <ul className="lista-emit">
          {d.tomas.map((t) => (
            <li key={t.fecha_utc}>
              <span className="mono">{fecha(t.fecha_utc)} {t.fecha_utc.slice(11, 16)} UTC</span>
              <span>{t.nubes != null ? `${t.nubes} % nubes` : "—"}</span>
              {t.vista_previa && <a href={t.vista_previa} target="_blank" rel="noreferrer">vista previa</a>}
            </li>
          ))}
        </ul>
      )}
      <small className="nota">{d.nota} Ver y bajar las tomas (NetCDF, ~{d.tomas[0]?.mb ?? 120} MB cada una, con cuenta gratuita de
        Earthdata): <a href={d.earthdata_search} target="_blank" rel="noreferrer">Earthdata Search</a>. El mapa de {roca} por píxel
        dentro de la app necesita esa cuenta (pendiente).</small>
    </details>
  );
}
