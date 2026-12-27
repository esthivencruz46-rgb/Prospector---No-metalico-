// CONDICIÓN SOCIAL DEL ÁREA (26/12/2026, pedido del usuario: «comunidades campesinas, nativas y conflictos»).
// POST /social (backend/social.py, GEOCATMIN SERV_OTRAS_FUENTES): comunidades que tocan el área con su % y ha, ámbito
// referencial de pueblos indígenas, reservas PIACI, % de cada zona dentro de cada comunidad y conflictos registrados
// cerca (antecedente: la capa de la Defensoría es de 2016–2017). Se consulta al abrir el plegable (no en cada análisis).
import { useEffect, useRef, useState } from "react";
import { Users } from "lucide-react";
import { api, type Social } from "./api";

const cache = new Map<string, Social>();
const ha = (v: number) => v.toLocaleString("es-PE", { maximumFractionDigits: v < 10 ? 1 : 0 });
const corto = (u: string) => (u || "").split(" - ").pop()!.replace("Formación ", "Fm. ").replace("Grupo ", "Gpo. ");

export default function SocialCelda({ codigo, poligono, zonas, onVerCapa, deArea = "de la cuadrícula" }: {
  codigo: string; poligono: number[][];
  zonas: { id: string; geometria: unknown; clase?: string; unidad?: string }[];
  /** enciende la capa «Comunidades y pueblos indígenas» del mapa */
  onVerCapa: () => void;
  deArea?: string;
}) {
  const [abierto, setAbierto] = useState(false);
  const [d, setD] = useState<Social | null>(() => cache.get(codigo) ?? null);
  const [error, setError] = useState("");
  const pedido = useRef("");
  useEffect(() => { setD(cache.get(codigo) ?? null); setError(""); }, [codigo]);
  useEffect(() => {
    if (!abierto || cache.has(codigo) || pedido.current === codigo) return;
    pedido.current = codigo;
    setError("");
    api.social(poligono, zonas).then((r) => { cache.set(codigo, r); if (pedido.current === codigo) setD(r); })
      .catch((e: Error) => { if (pedido.current === codigo) setError(e.message); })
      .finally(() => { if (pedido.current === codigo) pedido.current = ""; });
  }, [abierto, codigo, poligono, zonas]);

  const todas = d ? [...d.piaci, ...d.comunidades] : [];
  const resumen = !d ? "se consulta al abrir"
    : `${todas.length ? `${todas.length} comunidad${todas.length === 1 ? "" : "es"}${d.piaci.length ? " o reserva" : ""}` : "ninguna comunidad registrada"}`
      + ` · ${d.conflictos.length ? `${d.conflictos.length} conflicto${d.conflictos.length === 1 ? "" : "s"} a ≤ ${d.km_conflictos} km` : "sin conflictos registrados cerca"}`;
  const zonasCon = d ? d.zonas.filter((z) => z.comunidades.length) : [];
  return (
    <details className="social-celda plegable" open={abierto} onToggle={(e) => setAbierto((e.target as HTMLDetailsElement).open)}>
      <summary>
        <b><Users size={13} /> Comunidades y conflictos</b>
        <small>{resumen}</small>
      </summary>
      {!d && !error && abierto && <p className="nota">Consultando comunidades y conflictos en GEOCATMIN…</p>}
      {error && <p className="nota error">No se pudo consultar: {error}</p>}
      {d && (
        <div className="social-cuerpo">
          {d.piaci.map((x, i) => (
            <p key={`p${i}`} className="aviso-social"><b>Reserva o solicitud PIACI: {x.nombre}</b> ({ha(x.ha)} ha, {x.pct} % {deArea}). Pueblos en aislamiento o contacto inicial: intangible para actividades extractivas.</p>
          ))}
          {d.comunidades.length > 0 ? (
            <ul className="lista-social">
              {d.comunidades.map((x, i) => (
                <li key={i}>
                  <span className={`punto-social ${x.clave}`} />
                  <b>{x.nombre}</b> <small>{x.tipo.replace("Comunidad ", "C. ")}{x.pueblo ? ` · pueblo ${x.pueblo}` : ""}</small>
                  <span className="cifra">{ha(x.ha)} ha · {x.pct.toLocaleString("es-PE")} %</span>
                  {x.lugar && <small className="lugar-social">{x.lugar}</small>}
                </li>
              ))}
            </ul>
          ) : <p className="nota">La capa oficial no registra comunidades campesinas ni nativas {deArea}.</p>}
          {d.pueblos.length > 0 && (
            <p className="nota">Ámbito referencial del pueblo indígena {d.pueblos.map((x) => x.nombre).join(", ")} (Ministerio de Cultura): si se confirma una comunidad de ese pueblo, corresponde consulta previa.</p>
          )}
          {zonasCon.length > 0 && (
            <>
              <span className="eti">Zonas dentro de comunidades</span>
              <ul className="lista-social">
                {zonasCon.map((z) => (
                  <li key={z.id}><b>{corto(z.unidad)}</b> <small>({z.clase})</small>{" "}
                    {z.comunidades.map((c) => `${c.pct.toLocaleString("es-PE")} % en ${c.nombre}`).join(" · ")}</li>
                ))}
              </ul>
            </>
          )}
          <span className="eti">Conflictos registrados (antecedente)</span>
          {d.conflictos.length ? (
            <ul className="lista-social">
              {d.conflictos.slice(0, 8).map((c, i) => (
                <li key={i}><span className="cifra">{c.km ? `${c.km.toLocaleString("es-PE")} km` : "dentro"}</span> <b>{c.tipo || "Conflicto"}</b>
                  {c.fecha && <small> · {c.fecha}</small>}<br /><small>{(c.caso || c.ubicacion || "").slice(0, 220)}</small></li>
              ))}
            </ul>
          ) : <p className="nota">Ninguno a menos de {d.km_conflictos} km en la capa de la Defensoría.</p>}
          <p className="nota">{d.nota_conflictos.split(": http")[0]}: <a href={d.defensoria} target="_blank" rel="noreferrer">abrir el reporte</a>.</p>
          <p className="nota">{d.nota_legal}</p>
          <p className="nota">{d.nota_campesinas}</p>
          {d.avisos.map((x, i) => <p key={i} className="nota error">{x}</p>)}
          <div className="fila-enlaces"><button className="enlace" onClick={onVerCapa}>Ver comunidades en el mapa</button></div>
        </div>
      )}
    </details>
  );
}
