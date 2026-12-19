// VISOR 3D DE UNA CONCESIÓN (19/12/2026, pedido del usuario: «un visor 3D de una concesión para ver cómo se ven las
// capas geológicas, también NDVI, ferruginosas…; solo esa concesión para que no esté sobrecargado; con curvas de nivel»).
// Relieve: Copernicus DEM 30 m (POST /visor3d). Textura = una sola imagen armada en un canvas con las capas que el
// usuario enciende: fondo (satélite o altitud) + geología + NDVI/BSI/ferruginosas/arcillas (recortadas de los análisis
// GUARDADOS de las cuadrículas que toca, sin gastar créditos) + curvas + fallas y rumbos + borde de la concesión.
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { Box, Loader2, X } from "lucide-react";
import { type ConcesionElegida, type DatosVisor3D, type GeologiaConcesion, type ResultadoSentinel } from "./api";
import { colorUnidad } from "./Concesiones";
import { puntoYPoligono } from "./geo";
import { CAPAS_3D, CLAVE_3D, cargarDatos3D, componerLienzo, construirMalla, luces, opcionesGuardadas,
  type IdCapa3D, type Imgs3D, type S2Recortes } from "./render3d";

export default function Visor3D(p: {
  concesion: ConcesionElegida;
  /** análisis guardado de una cuadrícula (memoria → IndexedDB), para recortar NDVI, BSI, ferruginosas y arcillas */
  analisis: (codigo: string) => Promise<{ s2?: ResultadoSentinel | null } | undefined>;
  onCerrar: () => void;
  /** geología de la concesión ya calculada (unidades con su polígono): para decir qué unidad se toca y la leyenda */
  geologia?: GeologiaConcesion;
}) {
  const c = p.concesion;
  const caja = useRef<HTMLDivElement>(null);
  const brujula = useRef<HTMLDivElement>(null);
  const [datos, setDatos] = useState<DatosVisor3D | null>(null);
  const [error, setError] = useState("");
  const [imgs, setImgs] = useState<Imgs3D>({});
  const [s2, setS2] = useState<S2Recortes>({ capas: {}, celdas: [] });
  const guardado = useMemo(opcionesGuardadas, []);
  const [fondo, setFondo] = useState<"satelite" | "altitud">(guardado.fondo);
  const [on, setOn] = useState<Record<IdCapa3D, boolean>>(guardado.on);
  const [opac, setOpac] = useState<Record<IdCapa3D, number>>(guardado.opac);
  const [colGeo, setColGeo] = useState<"tabla" | "ingemmet">(guardado.colGeo);
  const [atenuar, setAtenuar] = useState<boolean>(guardado.atenuar);
  const [exag, setExag] = useState<number>(guardado.exag);
  const [panel, setPanel] = useState(true);
  const [cota, setCota] = useState<string>("");
  const geoRef = useRef(p.geologia);
  geoRef.current = p.geologia;
  const tres = useRef<{ mesh: THREE.Mesh; tex: THREE.CanvasTexture; render: () => void } | null>(null);

  useEffect(() => {
    try { localStorage.setItem(CLAVE_3D, JSON.stringify({ fondo, on, opac, atenuar, exag, colGeo })); } catch { /* sin almacenamiento */ }
  }, [fondo, on, opac, atenuar, exag, colGeo]);

  // ---- datos del servidor + análisis guardados de las cuadrículas que toca
  useEffect(() => {
    let vivo = true;
    cargarDatos3D(c, p.analisis).then((r) => {
      if (!vivo) return;
      setImgs(r.imgs); setS2(r.s2); setDatos(r.datos);
    }).catch((err) => { if (vivo) setError((err as Error).message); });
    return () => { vivo = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [c.codigo, c.consultado]);

  // ---- textura: un canvas con las capas encendidas
  const lienzo = useMemo(() => (datos
    ? componerLienzo(datos, imgs, s2, { fondo, on, opac, atenuar, exag: 1, colGeo }, c.geometria, p.geologia) : null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  , [datos, imgs, s2, fondo, on, opac, atenuar, c.geometria, colGeo, p.geologia]);

  // ---- escena three.js (una vez por datos)
  useEffect(() => {
    const el = caja.current;
    if (!datos || !el || !lienzo) return;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(el.clientWidth, el.clientHeight);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    el.appendChild(renderer.domElement);
    const escena = new THREE.Scene();
    escena.background = new THREE.Color(0x0b1118);
    const { ancho_m: Wm, alto_m: Hm } = datos;
    const geo = construirMalla(datos, 0);
    const tex = new THREE.CanvasTexture(lienzo);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = renderer.capabilities.getMaxAnisotropy();
    const mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ map: tex, roughness: 1, metalness: 0, side: THREE.DoubleSide }));
    escena.add(mesh);
    luces(escena, Wm, Hm);
    const tam = Math.max(Wm, Hm);
    const cam = new THREE.PerspectiveCamera(45, el.clientWidth / el.clientHeight, tam / 500, tam * 20);
    cam.position.set(0, tam * 0.75, tam * 0.95);
    const ctl = new OrbitControls(cam, renderer.domElement);
    ctl.enableDamping = true;
    ctl.maxPolarAngle = Math.PI / 2.05;
    ctl.minDistance = tam / 20; ctl.maxDistance = tam * 4;

    let parar = false;
    const render = () => renderer.render(escena, cam);
    const bucle = () => {
      if (parar) return;
      ctl.update();
      if (brujula.current) brujula.current.style.transform = `rotate(${ctl.getAzimuthalAngle()}rad)`;
      render();
      requestAnimationFrame(bucle);
    };
    bucle();
    const ro = new ResizeObserver(() => {
      renderer.setSize(el.clientWidth, el.clientHeight);
      cam.aspect = el.clientWidth / el.clientHeight; cam.updateProjectionMatrix();
    });
    ro.observe(el);
    // toque sin arrastrar = cota y coordenadas del punto
    const ray = new THREE.Raycaster();
    let ini: [number, number] | null = null;
    const abajo = (ev: PointerEvent) => { ini = [ev.clientX, ev.clientY]; };
    const arriba = (ev: PointerEvent) => {
      if (!ini || Math.hypot(ev.clientX - ini[0], ev.clientY - ini[1]) > 6) return;
      const r = renderer.domElement.getBoundingClientRect();
      ray.setFromCamera(new THREE.Vector2(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1), cam);
      const h = ray.intersectObject(mesh)[0];
      if (!h) return setCota("");
      const [o, s, e, n] = datos.bbox;
      const lon = o + ((h.point.x + Wm / 2) / Wm) * (e - o), lat = n - ((h.point.z + Hm / 2) / Hm) * (n - s);
      const ex = (mesh.userData.exag as number) || 1;
      const u = geoRef.current?.unidades.find((x) => puntoYPoligono(lat, lon, x.geometria).dentro);
      setCota(`${Math.round(datos.zmin + h.point.y / ex).toLocaleString("es-PE")} m s. n. m. · ${lat.toFixed(5)}, ${lon.toFixed(5)}`
        + (u ? ` · ${u.simbolo ? `${u.simbolo} ` : ""}${u.unidad}` : ""));
    };
    renderer.domElement.addEventListener("pointerdown", abajo);
    renderer.domElement.addEventListener("pointerup", arriba);
    tres.current = { mesh, tex, render };
    return () => {
      parar = true;
      ro.disconnect();
      renderer.domElement.removeEventListener("pointerdown", abajo);
      renderer.domElement.removeEventListener("pointerup", arriba);
      ctl.dispose(); geo.dispose(); tex.dispose(); (mesh.material as THREE.Material).dispose(); renderer.dispose();
      el.removeChild(renderer.domElement);
      tres.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [datos]);

  // ---- exageración vertical
  useEffect(() => {
    const t = tres.current;
    if (!t || !datos) return;
    const a = t.mesh.geometry.getAttribute("position") as THREE.BufferAttribute;
    datos.z.forEach((v, i) => a.setY(i, (v - datos.zmin) * exag));
    a.needsUpdate = true;
    t.mesh.geometry.computeVertexNormals();
    t.mesh.geometry.computeBoundingSphere();
    t.mesh.userData.exag = exag;
  }, [exag, datos]);

  // ---- textura nueva al cambiar capas
  useEffect(() => {
    const t = tres.current;
    if (!t || !lienzo) return;
    (t.mesh.material as THREE.MeshStandardMaterial).map!.image = lienzo;
    t.tex.image = lienzo;
    t.tex.needsUpdate = true;
  }, [lienzo]);

  const hayS2 = s2.celdas.length > 0;
  return (
    <div className="visor3d">
      <div className="visor3d-cab">
        <b><Box size={16} /> {c.nombre} <span className="mono tenue">{c.codigo}</span></b>
        <button onClick={() => setPanel((v) => !v)}>{panel ? "Ocultar capas" : "Capas"}</button>
        <button onClick={p.onCerrar} aria-label="Cerrar visor 3D"><X size={18} /></button>
      </div>
      <div className="visor3d-lienzo" ref={caja}>
        {!datos && !error && <div className="visor3d-msg"><Loader2 className="gira" size={22} /> Armando el relieve y las capas de la concesión… (puede tardar ~30 s)</div>}
        {error && <div className="visor3d-msg alerta">No se pudo armar el visor 3D: {error}</div>}
        {datos && <div className="brujula-3d" ref={brujula}><span>N</span></div>}
        {cota && <div className="cota-3d mono">{cota}</div>}
      </div>
      {datos && panel && (
        <div className="visor3d-panel">
          <div className="fila-3d">
            <span className="eti">Fondo</span>
            <div className="seg-rk seg-sm">
              <button className={fondo === "satelite" ? "on" : ""} onClick={() => setFondo("satelite")} disabled={!imgs.satelite}>Satélite</button>
              <button className={fondo === "altitud" ? "on" : ""} onClick={() => setFondo("altitud")}>Altitud</button>
            </div>
          </div>
          {p.geologia && p.geologia.unidades.length > 0 && (
            <div className="fila-3d">
              <span className="eti">Colores de la geología en la concesión</span>
              <div className="seg-rk seg-sm">
                <button className={colGeo === "tabla" ? "on" : ""} onClick={() => setColGeo("tabla")}>Por unidad (tabla)</button>
                <button className={colGeo === "ingemmet" ? "on" : ""} onClick={() => setColGeo("ingemmet")}>INGEMMET</button>
              </div>
            </div>
          )}
          {CAPAS_3D.map((k) => {
            const sin = k.s2 ? !s2.capas[k.id]?.length : !imgs[k.id as "geologia"];
            return (
              <div key={k.id} className={`fila-3d ${sin ? "sin" : ""}`}>
                <label><input type="checkbox" checked={on[k.id] && !sin} disabled={sin} onChange={(e) => setOn((o) => ({ ...o, [k.id]: e.target.checked }))} /> {k.nombre}</label>
                {on[k.id] && !sin && <input type="range" min={0.1} max={1} step={0.05} value={opac[k.id]} onChange={(e) => setOpac((o) => ({ ...o, [k.id]: +e.target.value }))} aria-label={`Opacidad ${k.nombre}`} />}
              </div>
            );
          })}
          <div className="fila-3d">
            <label><input type="checkbox" checked={atenuar} onChange={(e) => setAtenuar(e.target.checked)} /> Oscurecer fuera de la concesión</label>
          </div>
          <div className="fila-3d">
            <span className="eti">Exageración vertical ×{exag.toFixed(1)}</span>
            <input type="range" min={1} max={4} step={0.1} value={exag} onChange={(e) => setExag(+e.target.value)} aria-label="Exageración vertical" />
          </div>
          {p.geologia && p.geologia.unidades.length > 0 && (
            <div className="ley-3d">
              <span className="eti">Geología de la concesión</span>
              {p.geologia.unidades.slice(0, 8).map((u, i) => (
                <span key={i} className="fila-ley-3d">
                  <i style={{ background: colorUnidad(i) }} />
                  <span>{u.simbolo ? <b className="mono">{u.simbolo} </b> : null}{u.unidad}{u.litologia ? ` · ${u.litologia}` : ""}</span>
                  <span className="mono">{u.pct.toLocaleString("es-PE")} %</span>
                </span>
              ))}
              <small className="tenue">{colGeo === "tabla" ? "Mismos colores en el 3D (dentro de la concesión) y en la tabla del panel." : "En el 3D la geología va con los colores de INGEMMET."} Toca el terreno para saber qué unidad es.</small>
            </div>
          )}
          <small className="nota">
            Cotas {datos.zmin.toLocaleString("es-PE")}–{datos.zmax.toLocaleString("es-PE")} m · curvas cada {datos.intervalo} m · geología {datos.escala_geologia === "50K" ? "1:50 000" : "1:100 000"}
            {datos.rumbos ? ` · ${datos.rumbos} rumbos` : ""}.{" "}
            {hayS2 ? (s2.celdas[0].startsWith("C-") ? "NDVI, BSI, ferruginosas y arcillas del análisis de la concesión (percentiles solo dentro de ella)."
              : `NDVI, BSI, ferruginosas y arcillas de ${s2.celdas.join(", ")} (análisis guardado; si la concesión sale de esa cuadrícula, esa parte queda sin índice).`)
              : "Para ver NDVI, BSI, ferruginosas y arcillas, usa «Analizar la concesión» (o analiza su cuadrícula) y vuelve a abrir el visor."}
            {" "}Un dedo gira, dos dedos acercan y desplazan; toca el terreno para ver la cota.
          </small>
          {datos.avisos.map((a) => <small key={a} className="nota alerta">{a}</small>)}
          <small className="tenue">{datos.fuente}</small>
        </div>
      )}
    </div>
  );
}
