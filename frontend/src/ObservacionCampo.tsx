// Observaciones de campo (31/12/2026): formulario de cada punto guardado, etiqueta y bloque de los rankings y tira de
// la hoja de resultados. Los datos viven en el dispositivo (ver campo.ts).
import { useEffect, useMemo, useState } from "react";
import { Camera, ClipboardList, Hourglass, MapPin, RefreshCw, Trash2, X } from "lucide-react";
import { api, type Material } from "./api";
import { infoDeLaApp } from "./InfoPunto";
import { borrarAdjunto, guardarAdjunto, leerAdjunto, miniatura } from "./almacen";
import { COLOR_NIVEL, OXIDOS, OXIDOS_MATERIA, SUB, gradoCampo, leerNumero, observaciones, textoQuimica,
  type EstadoObs, type FotoObs, type Observacion, type ObsUbicada, type Oxido, type Refractarios } from "./campo";
import { puntoYPoligono } from "./geo";
import type { PuntoGuardado } from "./PuntosGuardados";

const MAX_FOTOS = 6;
const ESTADOS: { v: EstadoObs; t: string }[] = [
  { v: "observado", t: "Observado" }, { v: "muestreado", t: "Muestreado (esperando el laboratorio)" }, { v: "analizado", t: "Con análisis químico" }];
const REFRACT: Refractarios[] = ["sin dato", "sin indicios", "vigilar", "riesgo"];

function txt(v?: number) { return v == null ? "" : String(v).replace(".", ","); }

/** Formulario de la observación de un punto (se abre debajo del punto en «Mis puntos de campo»). */
export function FormObservacion({ punto, materiales, materiaActiva, enLinea, onGuardar, onQuitar, onCerrar }: {
  punto: PuntoGuardado; materiales: Material[]; materiaActiva: string; enLinea: boolean;
  onGuardar: (o: Observacion) => void; onQuitar: () => void; onCerrar: () => void;
}) {
  const inicial: Observacion = punto.obs ?? { materia: materiaActiva, roca: "", estado: "observado" };
  const [o, setO] = useState<Observacion>(inicial);
  const [q, setQ] = useState<Partial<Record<Oxido, string>>>(() =>
    Object.fromEntries(OXIDOS.map((k) => [k, txt(inicial.quimica?.[k])])) as Partial<Record<Oxido, string>>);
  const [carta, setCarta] = useState<{ cargando: boolean; texto?: string; error?: string }>({ cargando: false });
  const [nuevas, setNuevas] = useState<string[]>([]);
  const [otrosOx, setOtrosOx] = useState(false);
  const cambiar = (c: Partial<Observacion>) => setO((x) => ({ ...x, ...c }));
  const quimica = useMemo(() => {
    const r: Partial<Record<Oxido, number>> = {};
    for (const k of OXIDOS) { const v = leerNumero(q[k] ?? ""); if (v != null) r[k] = v; }
    return Object.keys(r).length ? r : undefined;
  }, [q]);
  const g = gradoCampo(o.materia, quimica, o.refractarios);
  const principales = OXIDOS_MATERIA[o.materia] ?? ["SiO2", "Al2O3", "Fe2O3", "CaO", "MgO"];

  async function leerCarta(forzar = false) {
    if (!forzar && o.unidadCarta) return;
    setCarta({ cargando: true });
    try {
      const d = enLinea ? await api.geologiaPunto(punto.lat, punto.lon, o.materia).catch(() => null) : null;
      const info = d ?? await infoDeLaApp(punto.lat, punto.lon, o.materia, o.materia === "arena_silicea");
      const u = info?.unidades.find((x) => x.escala === info.carta) ?? info?.unidades[0];
      if (!u) { setCarta({ cargando: false, error: "La carta no tiene una unidad en este punto." }); return; }
      const esc = u.escala === "50K" ? "1:50 000" : "1:100 000";
      setO((x) => ({ ...x, unidadCarta: u.unidad, escalaCarta: esc, unidad: x.unidad || u.unidad }));
      setCarta({ cargando: false, texto: `${u.litologia ? `${u.litologia}. ` : ""}${u.descripcion ?? ""}`.slice(0, 260) });
    } catch {
      setCarta({ cargando: false, error: enLinea ? "No se pudo leer la carta en este punto." : "Sin internet y sin la geología guardada para este punto." });
    }
  }
  useEffect(() => { void leerCarta(); }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  async function agregarFotos(fs: FileList | null) {
    if (!fs?.length) return;
    const actuales = o.fotos ?? [];
    const lista: FotoObs[] = [];
    for (const f of Array.from(fs).slice(0, MAX_FOTOS - actuales.length)) {
      const id = `obs-${punto.id}-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`;
      try {
        await guardarAdjunto(id, f);
        lista.push({ id, nombre: f.name || "foto.jpg", mini: await miniatura(f) });
      } catch { /* sin espacio en el dispositivo */ }
    }
    setNuevas((n) => [...n, ...lista.map((x) => x.id)]);
    cambiar({ fotos: [...actuales, ...lista] });
  }
  function quitarFoto(id: string) {
    void borrarAdjunto(id).catch(() => undefined);
    cambiar({ fotos: (o.fotos ?? []).filter((x) => x.id !== id) });
  }
  function cancelar() {
    for (const id of nuevas) void borrarAdjunto(id).catch(() => undefined);   // las que se agregaron y no se guardaron
    onCerrar();
  }
  function guardar() {
    const estado: EstadoObs = quimica && o.estado !== "analizado" ? "analizado" : o.estado;
    onGuardar({ ...o, roca: o.roca.trim(), unidad: o.unidad?.trim() || o.unidadCarta, quimica, estado });
  }
  function quitar() {
    for (const f of o.fotos ?? []) void borrarAdjunto(f.id).catch(() => undefined);
    onQuitar();
  }

  return (
    <div className="form-obs">
      <div className="fila-obs">
        <label>Materia prima
          <select value={o.materia} onChange={(e) => cambiar({ materia: e.target.value })}>
            {materiales.map((m) => <option key={m.id} value={m.id}>{m.nombre}</option>)}
          </select>
        </label>
        <label>Estado
          <select value={o.estado} onChange={(e) => cambiar({ estado: e.target.value as EstadoObs })}>
            {ESTADOS.map((x) => <option key={x.v} value={x.v}>{x.t}</option>)}
          </select>
        </label>
      </div>
      <label>Roca que se ve en el afloramiento
        <input value={o.roca} placeholder="p. ej. dolomía gris clara, masiva, en bancos de 1 m" onChange={(e) => cambiar({ roca: e.target.value })} />
      </label>
      <label>Unidad geológica
        <input value={o.unidad ?? ""} placeholder="la de la carta en el punto, o la que reconoces" onChange={(e) => cambiar({ unidad: e.target.value })} />
      </label>
      <small className="carta-obs">
        {carta.cargando ? <><Hourglass size={12} /> Leyendo la carta en el punto…</>
          : o.unidadCarta ? <>Carta {o.escalaCarta} en el punto: <b>{o.unidadCarta}</b>{carta.texto ? ` — ${carta.texto}` : ""}</>
            : carta.error ?? ""}
        {!carta.cargando && <button type="button" className="enlace" onClick={() => void leerCarta(true)}><RefreshCw size={11} /> leer de nuevo</button>}
      </small>
      <label>Descripción (opcional)
        <textarea rows={2} value={o.descripcion ?? ""} placeholder="espesor, contactos, vetillas, fallas, alteración, color al romper…"
          onChange={(e) => cambiar({ descripcion: e.target.value })} />
      </label>
      <div className="fotos-obs">
        {(o.fotos ?? []).map((f) => (
          <span key={f.id} className="foto-obs">
            {f.mini ? <img src={f.mini} alt={f.nombre} /> : <Camera size={18} />}
            <button type="button" aria-label="Quitar la foto" onClick={() => quitarFoto(f.id)}><X size={11} /></button>
          </span>
        ))}
        {(o.fotos?.length ?? 0) < MAX_FOTOS && (
          <label className="boton-foto"><Camera size={14} /> Foto
            <input type="file" accept="image/*" capture="environment" multiple hidden onChange={(e) => { void agregarFotos(e.target.files); e.target.value = ""; }} />
          </label>
        )}
      </div>
      <fieldset className="quim-obs">
        <legend>Química del laboratorio (%)</legend>
        <div className="ox-obs">
          {(otrosOx ? [...principales, ...OXIDOS.filter((k) => !principales.includes(k))] : principales).map((k) => (
            <label key={k}>{SUB[k]}<input inputMode="decimal" value={q[k] ?? ""} onChange={(e) => setQ((x) => ({ ...x, [k]: e.target.value }))} /></label>
          ))}
        </div>
        <button type="button" className="enlace" onClick={() => setOtrosOx((v) => !v)}>{otrosOx ? "menos óxidos" : "más óxidos"}</button>
        {o.materia === "caliza" && (
          <label>Cr, Zr y TiO₂ (refractarios)
            <select value={o.refractarios ?? "sin dato"} onChange={(e) => cambiar({ refractarios: e.target.value as Refractarios })}>
              {REFRACT.map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
          </label>
        )}
        <div className="fila-obs">
          <label>Muestra<input value={o.muestra ?? ""} placeholder="código" onChange={(e) => cambiar({ muestra: e.target.value })} /></label>
          <label>Laboratorio<input value={o.laboratorio ?? ""} onChange={(e) => cambiar({ laboratorio: e.target.value })} /></label>
          <label>Fecha<input type="date" value={o.fechaAnalisis ?? ""} onChange={(e) => cambiar({ fechaAnalisis: e.target.value })} /></label>
        </div>
        {g ? <small className="grado-vivo" style={{ color: COLOR_NIVEL[g.nivel] }}>Grado: <b>{g.grado}</b>{g.nota ? ` · ${g.nota}` : ""}</small>
          : quimica ? <small className="tenue">Con estos óxidos no se puede calificar esta materia prima.</small> : null}
      </fieldset>
      <div className="acc-punto">
        <button className="primario" onClick={guardar}>Guardar la observación</button>
        <button onClick={cancelar}>Cancelar</button>
        {punto.obs && <button className="peligro" onClick={quitar}><Trash2 size={13} /> Quitar la observación</button>}
      </div>
    </div>
  );
}

/** Miniatura o foto completa (de IndexedDB) de una observación. */
export function FotoGuardada({ f, completa }: { f: FotoObs; completa?: boolean }) {
  const [url, setUrl] = useState<string | null>(completa ? null : f.mini ?? null);
  useEffect(() => {
    if (!completa) return;
    let u: string | null = null;
    void leerAdjunto(f.id).then((b) => { if (b) { u = URL.createObjectURL(b); setUrl(u); } });
    return () => { if (u) URL.revokeObjectURL(u); };
  }, [f.id, completa]);
  return url ? <img src={url} alt={f.nombre} /> : <Camera size={18} />;
}

/** Etiqueta de una fila del ranking: las observaciones del geólogo en esa cuadrícula. */
export function EtiquetaObs({ obs }: { obs: ObsUbicada[] }) {
  if (!obs.length) return null;
  const mejor = [...obs].sort((a, b) => (a.grado?.nivel ?? 9) - (b.grado?.nivel ?? 9))[0];
  return (
    <small className="obs-rk">
      <ClipboardList size={11} /> Tu observación{obs.length > 1 ? ` (${obs.length})` : ""}: <b>{mejor.obs.roca || "sin descripción"}</b>
      {mejor.obs.unidad ? ` · ${mejor.obs.unidad}` : ""}
      {mejor.grado && <span className="grado-obs" style={{ borderColor: COLOR_NIVEL[mejor.grado.nivel], color: COLOR_NIVEL[mejor.grado.nivel] }}>{mejor.grado.grado}</span>}
    </small>
  );
}

/** Observaciones del geólogo agrupadas por cuadrícula (para las filas del ranking). */
export function obsPorCelda(puntos: PuntoGuardado[], materia: string): Map<string, ObsUbicada[]> {
  const m = new Map<string, ObsUbicada[]>();
  for (const x of observaciones(puntos, materia)) m.set(x.codigo, [...(m.get(x.codigo) ?? []), x]);
  return m;
}

/** Bloque arriba del ranking: todas tus observaciones de esta materia prima, con su puesto (o «no está»). */
export function MisObservacionesRanking({ puntos, material, codigos, onIr }: {
  puntos: PuntoGuardado[]; material: string; codigos: string[]; onIr: (codigo: string) => void;
}) {
  const obs = observaciones(puntos, material);
  if (!obs.length) return null;
  const puesto = new Map(codigos.map((c, i) => [c, i + 1]));
  return (
    <details className="plegable mis-obs-rk" open>
      <summary><b><ClipboardList size={13} /> Tus observaciones de campo ({obs.length})</b>
        <small>{obs.filter((x) => !puesto.has(x.codigo)).length
          ? `${obs.filter((x) => !puesto.has(x.codigo)).length} en cuadrículas que el ranking no tiene` : "todas en cuadrículas del ranking"}</small></summary>
      <ul>
        {obs.map((x) => (
          <li key={x.punto.id} onClick={() => onIr(x.codigo)}>
            <span className="mono">{x.codigo}</span>
            <span>{x.obs.roca || "sin descripción"}{x.obs.unidad ? ` · ${x.obs.unidad}` : ""}</span>
            {x.grado && <span className="grado-obs" style={{ borderColor: COLOR_NIVEL[x.grado.nivel], color: COLOR_NIVEL[x.grado.nivel] }}>{x.grado.grado}</span>}
            <small className="tenue">{puesto.has(x.codigo) ? `puesto ${puesto.get(x.codigo)} de ${codigos.length}` : "no está en el ranking"}</small>
          </li>
        ))}
      </ul>
      <small className="nota-pet">Son tus datos: solo están en este dispositivo y no cambian el orden del ranking.</small>
    </details>
  );
}

/** Tira de la hoja de resultados: observaciones dentro de la cuadrícula (o de la concesión analizada). */
export function ObservacionesCelda({ puntos, codigo, poligono, materiales, onIr }: {
  puntos: PuntoGuardado[]; codigo: string; poligono?: number[][] | null; materiales: Material[]; onIr: (p: PuntoGuardado) => void;
}) {
  const obs = observaciones(puntos).filter((x) => (poligono && poligono.length >= 3
    ? puntoYPoligono(x.punto.lat, x.punto.lon, { type: "Polygon", coordinates: [poligono] }).dentro : x.codigo === codigo));
  if (!obs.length) return null;
  const nombre = (id: string) => materiales.find((m) => m.id === id)?.nombre ?? id;
  return (
    <details className="plegable materia-celda obs-celda" open>
      <summary><b><ClipboardList size={12} /> Tus observaciones de campo aquí ({obs.length})</b>
        <small>{obs.map((x) => `${nombre(x.obs.materia)}${x.grado ? ` (${x.grado.grado})` : ""}`).join(" · ")}</small></summary>
      {obs.map((x) => (
        <div key={x.punto.id} className="unidad-contacto">
          <small className="motivo-mt"><b>N.º {x.n} · {nombre(x.obs.materia)}</b>{x.obs.roca ? ` — ${x.obs.roca}` : ""}
            {x.obs.unidad ? ` · ${x.obs.unidad}` : ""}{x.obs.unidadCarta && x.obs.unidadCarta !== x.obs.unidad ? ` (la carta ${x.obs.escalaCarta}: ${x.obs.unidadCarta})` : ""}</small>
          {x.obs.quimica && <small className="otras-mt">{textoQuimica(x.obs.materia, x.obs.quimica)}{x.obs.muestra ? ` · muestra ${x.obs.muestra}` : ""}</small>}
          {x.grado && <small className="otras-mt" style={{ color: COLOR_NIVEL[x.grado.nivel] }}>Grado: <b>{x.grado.grado}</b>{x.grado.nota ? ` · ${x.grado.nota}` : ""}</small>}
          {x.obs.fotos?.length ? <div className="fotos-obs">{x.obs.fotos.map((f) => <span key={f.id} className="foto-obs"><FotoGuardada f={f} /></span>)}</div> : null}
          <button className="enlace" onClick={() => onIr(x.punto)}><MapPin size={11} /> ver en el mapa</button>
        </div>
      ))}
    </details>
  );
}
