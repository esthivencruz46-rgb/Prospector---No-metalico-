// «Ver información» de la tarjeta de la cuadrícula (26/12/2026, pedido del usuario: «al dar clic a una capa
// geológica primero me bota analizar la cuadrícula; quiero dos botones: analizar cuadrícula y ver información»).
// Ficha de las unidades 1:50 000 y 1:100 000 en el punto tocado: nombre, símbolo, clase A/B/C de la materia prima,
// lectura para vidrio, litología, rocas y descripción. Datos: GET /geologia/punto (copia local del servidor o
// GEOCATMIN en vivo) o, sin conexión, la copia guardada en la app (geologiaLocal.unidadesEnPunto).
import { Hourglass, Info, X } from "lucide-react";
import type { Clase, InfoPunto } from "./api";
import { COLOR_CLASE } from "./Mapa";
import { unidadesEnPunto } from "./geologiaLocal";

export interface EstadoInfo { lat: number; lon: number; cargando: boolean; datos?: InfoPunto; error?: string }

/** Ficha desde la copia guardada en la app (sin internet): sin rocas LITO ni lectura; la clase solo para la sílice. */
export async function infoDeLaApp(lat: number, lon: number, material: string, esSilice: boolean): Promise<InfoPunto | null> {
  const r = await unidadesEnPunto(lat, lon).catch(() => null);
  if (!r) return null;
  return {
    lat, lon, material, fuente: "app", fecha: r.fecha || null,
    carta: r.unidades.some((u) => u.escala === "50K") ? "50K" : r.unidades.length ? "100K" : null,
    unidades: r.unidades.map((u) => ({
      escala: u.escala, unidad: u.unidad, simbolo: u.simbolo, litologia: u.litologia, descripcion: u.descripcion,
      rocas: [], clase: esSilice && u.clase ? (u.clase as Clase) : null, motivo: null, lectura: null,
    })),
    avisos: [],
  };
}

const ESCALA = { "50K": "1:50 000", "100K": "1:100 000" } as const;
const NIVEL = { alta: "apta", media: "media", baja: "baja", no: "no apta" } as Record<string, string>;

function fechaCorta(f: string | null): string {
  const m = f?.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : f ?? "";
}

export default function CajaInfoPunto({ estado, nombreMateria, esSilice, onCerrar }: {
  estado: EstadoInfo; nombreMateria: string; esSilice: boolean; onCerrar: () => void;
}) {
  const d = estado.datos;
  const fuente = !d ? "" : d.fuente === "local" ? `Copia local de la carta de INGEMMET${d.fecha ? ` (${fechaCorta(d.fecha)})` : ""}`
    : d.fuente === "app" ? `Copia guardada en la app (INGEMMET${d.fecha ? `, ${fechaCorta(d.fecha)}` : ""}) · sin conexión`
      : "GEOCATMIN de INGEMMET, en vivo";
  return (
    <div className="info-geo" role="region" aria-label="Geología del punto">
      <div className="ig-cab">
        <Info size={15} />
        <b>Geología del punto</b>
        <span className="mono">{estado.lat.toFixed(5)}, {estado.lon.toFixed(5)}</span>
        <button className="cerrar-ig" aria-label="Cerrar la información" onClick={onCerrar}><X size={14} /></button>
      </div>
      {estado.cargando && <p className="nota"><Hourglass size={13} /> Leyendo la carta geológica…</p>}
      {estado.error && <p className="ig-error">{estado.error}</p>}
      {d && !estado.cargando && d.unidades.length === 0 && (
        <p className="nota">Sin unidad geológica en este punto (mar, lago o fuera de las cartas 1:50 000 y 1:100 000).</p>
      )}
      {d && !estado.cargando && d.unidades.map((u, k) => {
        const manda = u.escala === d.carta;
        return (
          <div key={`${u.escala}-${k}`} className={manda ? "ig-unidad" : "ig-unidad secundaria"}>
            <div className="ig-esc">
              <span>Carta {ESCALA[u.escala]}</span>
              {manda && d.unidades.some((o) => o.escala !== u.escala) && <span className="ig-manda">la que se usa aquí</span>}
            </div>
            <div className="ig-nombre">
              {u.clase && <span className="badge" style={{ background: COLOR_CLASE[u.clase] }}>{u.clase}</span>}
              <b>{u.unidad}</b>
              {u.simbolo && <span className="ig-simb">{u.simbolo}</span>}
            </div>
            {u.clase && u.motivo && <div className="ig-motivo">{nombreMateria}: clase {u.clase} · {u.motivo}</div>}
            {!u.clase && d.fuente !== "app" && <div className="ig-motivo tenue">No es de interés para {nombreMateria.toLowerCase()} según la carta.</div>}
            {u.lectura && (
              <div className={`vidrio-zona ${u.lectura.nivel}`}>
                <div className="vz-cab">
                  <span className="vz-nivel">{esSilice ? "Para vidrio" : "Lectura"}: {NIVEL[u.lectura.nivel] ?? u.lectura.nivel}</span>
                  {u.lectura.roca && <span>{u.lectura.roca}</span>}
                </div>
                {u.lectura.a_favor.length > 0 && <span className="vz-mas">A favor: {u.lectura.a_favor.join(" · ")}</span>}
                {u.lectura.en_contra.length > 0 && <span className="vz-menos">En contra: {u.lectura.en_contra.join(" · ")}</span>}
                {u.lectura.espesor && <span className="vz-mas">Espesor: {u.lectura.espesor}</span>}
              </div>
            )}
            <dl>
              {u.litologia && <><dt>Litología</dt><dd>{u.litologia}</dd></>}
              {u.rocas.length > 0 && <><dt>Rocas</dt><dd>{u.rocas.join(" · ")}</dd></>}
              {u.descripcion && u.descripcion !== u.litologia && <><dt>Descripción</dt><dd>{u.descripcion}</dd></>}
            </dl>
          </div>
        );
      })}
      {d && !estado.cargando && d.avisos.map((a) => <small key={a} className="ig-aviso">{a}</small>)}
      {d && !estado.cargando && <small className="ig-fuente">Fuente: {fuente}</small>}
    </div>
  );
}
