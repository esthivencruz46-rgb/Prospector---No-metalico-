// Tarjeta «Costo puesto en planta» (27/12/2026): en soles, con los montos que ingresa el usuario (costos.ts):
// pago por tonelada + flete por tonelada + pago por km de transporte + acopio (opcional) = total por t y total aproximado.
import { useEffect, useState } from "react";
import { Coins } from "lucide-react";
import { COSTOS_VACIOS, costoPlanta, guardarCostos, hayCostos, kmTotal, leerCostos, soles, type KmRuta, type ModoKm, type ParamCostos } from "./costos";

/** Montos vigentes de la materia prima (se actualizan en todos los paneles al guardarlos en uno). */
export function useCostos(materia?: string | null): ParamCostos {
  const [p, setP] = useState(() => leerCostos(materia));
  useEffect(() => {
    setP(leerCostos(materia));
    const f = () => setP(leerCostos(materia));
    window.addEventListener("prospector-costos", f);
    return () => window.removeEventListener("prospector-costos", f);
  }, [materia]);
  return p;
}

/** «5,5» = «5.5»; con los dos signos («1,500.50» o «1.500,50») el último es el decimal y el otro separa miles. */
const aNum = (t: string) => {
  let x = t.replace(/\s/g, "");
  if (x.includes(",") && x.includes(".")) {
    const dec = x.lastIndexOf(",") > x.lastIndexOf(".") ? "," : ".";
    x = x.split(dec === "," ? "." : ",").join("").replace(",", ".");
  } else x = x.replace(",", ".");
  const v = Number(x);
  return x !== "" && Number.isFinite(v) && v >= 0 ? v : null;
};

/** Casilla de monto: vacía si es 0; acepta coma o punto decimal. */
function Num({ etiqueta, valor, onCambio, sufijo, ayuda }: { etiqueta: string; valor: number; sufijo?: string; ayuda?: string; onCambio: (v: number) => void }) {
  const [txt, setTxt] = useState(valor ? String(valor).replace(".", ",") : "");
  useEffect(() => {
    if ((aNum(txt) ?? 0) !== valor) setTxt(valor ? String(valor).replace(".", ",") : "");
  }, [valor]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <label className="campo-costo">
      <span>{etiqueta}</span>
      <span className="monto-costo">
        <input type="text" inputMode="decimal" placeholder="0" value={txt}
          onChange={(e) => { setTxt(e.target.value); const v = aNum(e.target.value); if (v !== null || e.target.value.trim() === "") onCambio(v ?? 0); }} />
        {sufijo && <small>{sufijo}</small>}
      </span>
      {ayuda && <small className="ayuda-costo">{ayuda}</small>}
    </label>
  );
}

export function EditorCostos({ materia }: { materia?: string | null }) {
  const p = useCostos(materia);
  const pon = (x: Partial<ParamCostos>) => guardarCostos({ ...p, ...x }, materia);
  return (
    <div className="editor-costos">
      <fieldset>
        <legend>Tus montos (soles)</legend>
        <Num etiqueta="Pago por tonelada" valor={p.pago_t} sufijo="S/ por t" ayuda="compra, regalía o extracción del material"
          onCambio={(v) => pon({ pago_t: v })} />
        <Num etiqueta="Flete por tonelada" valor={p.flete_t} sufijo="S/ por t" onCambio={(v) => pon({ flete_t: v })} />
        <Num etiqueta="Pago por km (transporte)" valor={p.pago_km} sufijo={p.modo_km === "camion" ? "S/ por km del camión" : "S/ por t·km"}
          onCambio={(v) => pon({ pago_km: v })} />
        <label className="campo-costo">
          <span>El pago por km se cobra</span>
          <select value={p.modo_km} onChange={(e) => pon({ modo_km: e.target.value as ModoKm })}>
            <option value="tonelada">por tonelada (S/ por t y por km)</option>
            <option value="camion">por camión (S/ por km recorrido)</option>
          </select>
        </label>
        {p.modo_km === "camion" && <>
          <Num etiqueta="Carga del camión" valor={p.camion_t} sufijo="t por viaje" onCambio={(v) => pon({ camion_t: v })} />
          <label className="campo-costo check-costo">
            <span><input type="checkbox" checked={p.ida_vuelta} onChange={(e) => pon({ ida_vuelta: e.target.checked })} /> Se paga también el regreso (ida y vuelta)</span>
          </label>
        </>}
        <Num etiqueta="Acopio o almacén (opcional)" valor={p.acopio_t} sufijo="S/ por t" onCambio={(v) => pon({ acopio_t: v })} />
        <Num etiqueta="Cantidad (para el total)" valor={p.toneladas} sufijo="toneladas" onCambio={(v) => pon({ toneladas: v })} />
      </fieldset>
      <div className="fila-enlaces">
        <button className="enlace" onClick={() => guardarCostos(COSTOS_VACIOS, materia)}>Borrar los montos</button>
      </div>
      <small className="nota">Los montos los pones tú y se guardan en este dispositivo, aparte para cada materia prima. Los km son los de la ruta por carretera hasta la planta.</small>
    </div>
  );
}

/** Tarjeta con el total en soles, las partidas y los montos editables. */
export default function CostoPlanta({ km, materia, compacta = false }: { km: KmRuta; materia?: string | null; compacta?: boolean }) {
  const p = useCostos(materia);
  const c = costoPlanta(km, p);
  const lleno = hayCostos(p);
  const kmT = kmTotal(km);
  const [abierto] = useState(!lleno);   // abierto solo si al abrir no hay montos (no se cierra mientras se escribe)
  return (
    <div className={`costo-planta${compacta ? " compacta" : ""}`}>
      <div className="cab-costo">
        <b><Coins size={14} /> Costo puesto en planta</b>
        <small className="km-costo">{kmT.toLocaleString("es-PE", { maximumFractionDigits: 1 })} km
          {km.trocha + km.a_pie > 0.05 ? ` (${(km.trocha + km.a_pie).toLocaleString("es-PE", { maximumFractionDigits: 1 })} de trocha o sin vía)` : ""}</small>
      </div>
      {lleno ? (
        <>
          <div className="total-costo">
            <b>≈ {soles(c.total)} por t</b>
            {c.total_cantidad !== null && <small>Total para {c.toneladas.toLocaleString("es-PE")} t: <b className="total-cantidad">≈ {soles(c.total_cantidad)}</b></small>}
          </div>
          <ul className="partidas-costo">
            {c.partidas.map((x) => (
              <li key={x.concepto} title={x.detalle}><span>{x.concepto}</span><b>{soles(x.soles_t)}</b><small>{x.detalle}</small></li>
            ))}
          </ul>
        </>
      ) : (
        <small className="nota">Ingresa tus montos (pago por tonelada, flete por tonelada, pago por km) para ver el total aproximado.</small>
      )}
      <details className="plegable param-costo" open={abierto}>
        <summary><b>Montos</b><small>pago por t, flete por t, pago por km, acopio, cantidad</small></summary>
        <EditorCostos materia={materia} />
      </details>
    </div>
  );
}
