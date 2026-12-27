// Tarjeta «Costo puesto en planta» (26/12/2026): total US$/t con sus partidas y los parámetros editables (costos.ts).
import { useEffect, useState } from "react";
import { Coins } from "lucide-react";
import { COSTOS_DEFECTO, costoPlanta, guardarCostos, leerCostos, usd, type Acopio, type KmRuta, type ParamCostos, type TipoMaterial } from "./costos";

/** Parámetros vigentes (se actualizan en todos los paneles al guardarlos en uno). */
export function useCostos(): ParamCostos {
  const [p, setP] = useState(leerCostos);
  useEffect(() => {
    const f = () => setP(leerCostos());
    window.addEventListener("prospector-costos", f);
    return () => window.removeEventListener("prospector-costos", f);
  }, []);
  return p;
}

function Num({ etiqueta, valor, paso = 0.01, onCambio, sufijo }: { etiqueta: string; valor: number; paso?: number; sufijo?: string; onCambio: (v: number) => void }) {
  return (
    <label className="campo-costo">
      <span>{etiqueta}</span>
      <input type="number" min={0} step={paso} value={valor} onChange={(e) => onCambio(Math.max(0, Number(e.target.value) || 0))} />
      {sufijo && <small>{sufijo}</small>}
    </label>
  );
}

export function EditorCostos({ tipo }: { tipo?: TipoMaterial }) {
  const p = useCostos();
  const pon = (x: Partial<ParamCostos>) => guardarCostos({ ...p, ...x });
  const ponT = (k: "extraccion" | "beneficio" | "rendimiento", t: TipoMaterial, v: number) => pon({ [k]: { ...p[k], [t]: v } } as Partial<ParamCostos>);
  const tipos: TipoMaterial[] = tipo ? [tipo] : ["arena", "roca"];
  return (
    <div className="editor-costos">
      {tipos.map((t) => (
        <fieldset key={t}>
          <legend>{t === "arena" ? "Arena suelta" : "Roca (arenisca, cuarcita, caliza…)"}</legend>
          <Num etiqueta="Extracción" valor={p.extraccion[t]} sufijo="US$/t extraída" onCambio={(v) => ponT("extraccion", t, v)} />
          <Num etiqueta="Beneficio" valor={p.beneficio[t]} sufijo="US$/t producto" onCambio={(v) => ponT("beneficio", t, v)} />
          <Num etiqueta="Rendimiento" valor={p.rendimiento[t]} paso={1} sufijo="% producto" onCambio={(v) => ponT("rendimiento", t, Math.min(100, v))} />
        </fieldset>
      ))}
      <fieldset>
        <legend>Transporte y acopio</legend>
        <Num etiqueta="Flete en carretera" valor={p.flete_pista} paso={0.005} sufijo="US$/t·km" onCambio={(v) => pon({ flete_pista: v })} />
        <Num etiqueta="Flete en trocha" valor={p.flete_trocha} paso={0.005} sufijo="US$/t·km" onCambio={(v) => pon({ flete_trocha: v })} />
        <label className="campo-costo">
          <span>Acopio</span>
          <select value={p.acopio} onChange={(e) => pon({ acopio: e.target.value as Acopio })}>
            <option value="pie_carretera">Al pie de la carretera (transbordo trocha → camión)</option>
            <option value="planta">En la planta</option>
            <option value="ninguno">Sin acopio</option>
          </select>
        </label>
        {p.acopio !== "ninguno" && <>
          <Num etiqueta="Manipuleo en acopio" valor={p.acopio_manipuleo} sufijo="US$/t" onCambio={(v) => pon({ acopio_manipuleo: v })} />
          <Num etiqueta="Patio o almacén" valor={p.acopio_patio} sufijo="US$/t" onCambio={(v) => pon({ acopio_patio: v })} />
        </>}
        <Num etiqueta="Acceso nuevo (tramo sin vía)" valor={p.acceso_km} paso={1000} sufijo="US$/km" onCambio={(v) => pon({ acceso_km: v })} />
      </fieldset>
      <fieldset>
        <legend>Operación</legend>
        <Num etiqueta="Producción" valor={p.produccion} paso={1000} sufijo="t/año" onCambio={(v) => pon({ produccion: Math.max(1, v) })} />
        <Num etiqueta="Años para amortizar" valor={p.anos} paso={1} sufijo="años" onCambio={(v) => pon({ anos: Math.max(1, v) })} />
        <Num etiqueta="Hectáreas del derecho" valor={p.ha_derecho} paso={100} sufijo="ha (US$ 3/ha/año)" onCambio={(v) => pon({ ha_derecho: v })} />
        <Num etiqueta="Precio actual puesto en planta" valor={p.precio_actual} sufijo="US$/t (0 = sin dato)" onCambio={(v) => pon({ precio_actual: v })} />
      </fieldset>
      <div className="fila-enlaces">
        <button className="enlace" onClick={() => guardarCostos(COSTOS_DEFECTO)}>Volver a los valores de partida</button>
      </div>
      <small className="nota">Valores de partida REFERENCIALES: reemplázalos por cotizaciones (flete, maquinaria, planta de beneficio). Se guardan en este dispositivo.</small>
    </div>
  );
}

/** Tarjeta con el total US$/t, las partidas y (plegado) el editor de parámetros. */
export default function CostoPlanta({ km, tipoInicial = "arena", compacta = false }: { km: KmRuta; tipoInicial?: TipoMaterial; compacta?: boolean }) {
  const p = useCostos();
  const [tipo, setTipo] = useState<TipoMaterial>(tipoInicial);
  useEffect(() => setTipo(tipoInicial), [tipoInicial]);
  const c = costoPlanta(km, tipo, p);
  return (
    <div className={`costo-planta${compacta ? " compacta" : ""}`}>
      <div className="cab-costo">
        <b><Coins size={14} /> Costo puesto en planta</b>
        <span className="tipo-costo">
          {(["arena", "roca"] as TipoMaterial[]).map((t) => (
            <button key={t} className={tipo === t ? "activo" : ""} onClick={() => setTipo(t)}>{t === "arena" ? "Arena" : "Roca"}</button>
          ))}
        </span>
      </div>
      <div className="total-costo">
        <b>≈ {usd(c.total)}/t</b>
        {c.frente_actual !== null && (
          <small className={c.frente_actual <= 0 ? "ahorro" : "mas-caro"}>
            {c.frente_actual <= 0 ? `${usd(-c.frente_actual)}/t menos` : `${usd(c.frente_actual)}/t más`} que hoy ({usd(p.precio_actual)}/t)
          </small>
        )}
      </div>
      <ul className="partidas-costo">
        {c.partidas.map((x) => (
          <li key={x.concepto} title={x.detalle}><span>{x.concepto}</span><b>{usd(x.usd_t)}</b><small>{x.detalle}</small></li>
        ))}
      </ul>
      <details className="plegable param-costo">
        <summary><b>Parámetros</b><small>flete, acopio, extracción, beneficio, producción</small></summary>
        <EditorCostos tipo={tipo} />
      </details>
    </div>
  );
}
