// VISOR 3D DE UNA CONCESIÓN (19/12/2026, pedido del usuario: «un visor 3D de una concesión para ver cómo se ven las
// capas geológicas, también NDVI, ferruginosas…; solo esa concesión para que no esté sobrecargado; con curvas de nivel»).
// Relieve: Copernicus DEM 30 m (POST /visor3d). Textura = una sola imagen armada en un canvas con las capas que el
// usuario enciende: fondo (satélite o altitud) + geología + NDVI/BSI/ferruginosas/arcillas (recortadas de los análisis
// GUARDADOS de las cuadrículas que toca, sin gastar créditos) + curvas + fallas y rumbos + borde de la concesión.
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { Box, Loader2, X } from "lucide-react";
import { api, type ConcesionElegida, type DatosVisor3D, type GeologiaConcesion, type ResultadoSentinel } from "./api";
import { colorUnidad } from "./Concesiones";
import { puntoYPoligono } from "./geo";

type IdCapa3D = "geologia" | "ndvi" | "bsi" | "ferruginosas" | "arcillas" | "curvas" | "estructuras";
const CAPAS_3D: { id: IdCapa3D; nombre: string; s2?: boolean; opac: number }[] = [
  { id: "geologia", nombre: "Geología (INGEMMET)", opac: 0.55 },
  { id: "ndvi", nombre: "NDVI (vegetación)", s2: true, opac: 0.7 },
  { id: "bsi", nombre: "BSI (suelo desnudo)", s2: true, opac: 0.7 },
  { id: "ferruginosas", nombre: "Anomalías ferruginosas", s2: true, opac: 0.7 },
  { id: "arcillas", nombre: "Arcillas", s2: true, opac: 0.7 },
  { id: "curvas", nombre: "Curvas de nivel", opac: 0.9 },
  { id: "estructuras", nombre: "Fallas · rumbo y buzamiento", opac: 1 },
];
const CLAVE = "prospector-rmi:visor3d";

interface Recorte { img: HTMLImageElement; bbox: [number, number, number, number] }

function cargarImg(src: string): Promise<HTMLImageElement> {
  return new Promise((ok, mal) => { const i = new Image(); i.onload = () => ok(i); i.onerror = mal; i.src = src; });
}

/** color de altitud (verde → crema → café → blanco) */
function hipso(t: number): [number, number, number] {
  const p: [number, [number, number, number]][] = [[0, [86, 140, 92]], [0.3, [170, 196, 128]], [0.55, [226, 214, 150]],
    [0.8, [176, 128, 86]], [1, [240, 236, 230]]];
  for (let i = 1; i < p.length; i++) {
    if (t <= p[i][0]) {
      const [a0, c0] = p[i - 1], [a1, c1] = p[i], u = (t - a0) / (a1 - a0);
      return [0, 1, 2].map((k) => Math.round(c0[k] + (c1[k] - c0[k]) * u)) as [number, number, number];
    }
  }
  return p[p.length - 1][1];
}

function anillos(geom: ConcesionElegida["geometria"]): number[][][] {
  const c = geom.coordinates as unknown;
  if (geom.type === "Polygon") return c as number[][][];
  if (geom.type === "MultiPolygon") return (c as number[][][][]).flat();
  return [];
}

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
  const [imgs, setImgs] = useState<Partial<Record<"satelite" | "geologia" | "estructuras" | "curvas", HTMLImageElement>>>({});
  const [s2, setS2] = useState<{ capas: Partial<Record<IdCapa3D, Recorte[]>>; celdas: string[] }>({ capas: {}, celdas: [] });
  const guardado = (() => { try { return JSON.parse(localStorage.getItem(CLAVE) ?? "{}"); } catch { return {}; } })();
  const [fondo, setFondo] = useState<"satelite" | "altitud">(guardado.fondo ?? "satelite");
  const [on, setOn] = useState<Record<IdCapa3D, boolean>>({ geologia: true, ndvi: false, bsi: false, ferruginosas: false, arcillas: false, curvas: true, estructuras: true, ...(guardado.on ?? {}) });
  const [opac, setOpac] = useState<Record<IdCapa3D, number>>(Object.fromEntries(CAPAS_3D.map((k) => [k.id, guardado.opac?.[k.id] ?? k.opac])) as Record<IdCapa3D, number>);
  const [colGeo, setColGeo] = useState<"tabla" | "ingemmet">(guardado.colGeo ?? "tabla");
  const [atenuar, setAtenuar] = useState<boolean>(guardado.atenuar ?? true);
  const [exag, setExag] = useState<number>(guardado.exag ?? 1.5);
  const [panel, setPanel] = useState(true);
  const [cota, setCota] = useState<string>("");
  const geoRef = useRef(p.geologia);
  geoRef.current = p.geologia;
  const tres = useRef<{ mesh: THREE.Mesh; tex: THREE.CanvasTexture; render: () => void } | null>(null);

  useEffect(() => {
    try { localStorage.setItem(CLAVE, JSON.stringify({ fondo, on, opac, atenuar, exag, colGeo })); } catch { /* sin almacenamiento */ }
  }, [fondo, on, opac, atenuar, exag, colGeo]);

  // ---- datos del servidor + análisis guardados de las cuadrículas que toca
  useEffect(() => {
    let vivo = true;
    api.visor3d(c.geometria).then(async (d) => {
      if (!vivo) return;
      const e: typeof imgs = {};
      for (const k of ["satelite", "geologia", "estructuras", "curvas"] as const) {
        const u = d.texturas[k];
        if (u) e[k] = await cargarImg(u).catch(() => undefined);
      }
      if (!vivo) return;
      setImgs(e);
      setDatos(d);
    }).catch((err) => { if (vivo) setError((err as Error).message); });
    (async () => {
      const capas: Partial<Record<IdCapa3D, Recorte[]>> = {};
      const usadas: string[] = [];
      for (const cel of c.celdas ?? []) {
        const a = await p.analisis(cel.codigo).catch(() => undefined);
        const s = a?.s2;
        if (!s?.disponible || !s.capas || !s.bbox) continue;
        usadas.push(cel.codigo);
        for (const k of ["ndvi", "bsi", "ferruginosas", "arcillas"] as const) {
          const u = s.capas[k];
          if (!u) continue;
          const img = await cargarImg(u).catch(() => null);
          if (img) (capas[k] ??= []).push({ img, bbox: s.bbox as [number, number, number, number] });
        }
      }
      if (vivo) setS2({ capas, celdas: usadas });
    })();
    return () => { vivo = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [c.codigo, c.consultado]);

  // ---- textura: un canvas con las capas encendidas
  const lienzo = useMemo(() => {
    if (!datos) return null;
    const base = imgs.satelite ?? imgs.geologia;
    const W = base?.naturalWidth ?? 1200, H = base?.naturalHeight ?? 1200;
    const cv = document.createElement("canvas");
    cv.width = W; cv.height = H;
    const g = cv.getContext("2d")!;
    const [o, s, e, n] = datos.bbox;
    const px = (lon: number, lat: number): [number, number] => [(lon - o) / (e - o) * W, (n - lat) / (n - s) * H];
    if (fondo === "satelite" && imgs.satelite) g.drawImage(imgs.satelite, 0, 0, W, H);
    else {
      const a = document.createElement("canvas");
      a.width = datos.cols; a.height = datos.filas;
      const ga = a.getContext("2d")!, id = ga.createImageData(datos.cols, datos.filas);
      const r = Math.max(1, datos.zmax - datos.zmin);
      datos.z.forEach((v, i) => { const [R, G, B] = hipso((v - datos.zmin) / r); id.data.set([R, G, B, 255], i * 4); });
      ga.putImageData(id, 0, 0);
      g.imageSmoothingEnabled = true;
      g.drawImage(a, 0, 0, W, H);
    }
    for (const k of CAPAS_3D) {
      if (!on[k.id]) continue;
      g.globalAlpha = opac[k.id];
      if (k.s2) {
        for (const r of s2.capas[k.id] ?? []) {
          const [x0, y0] = px(r.bbox[0], r.bbox[3]), [x1, y1] = px(r.bbox[2], r.bbox[1]);
          g.drawImage(r.img, x0, y0, x1 - x0, y1 - y0);
        }
      } else {
        const im = imgs[k.id as "geologia" | "curvas" | "estructuras"];
        if (im) g.drawImage(im, 0, 0, W, H);
        // unidades de la concesión con los colores de la tabla (INGEMMET pinta varias casi del mismo color)
        if (k.id === "geologia" && colGeo === "tabla" && p.geologia) {
          p.geologia.unidades.forEach((u, i) => {
            const ruta = new Path2D();
            for (const r of anillos(u.geometria as ConcesionElegida["geometria"]))
              r.forEach(([lo, la], j) => { const [x, y] = px(lo, la); if (j) ruta.lineTo(x, y); else ruta.moveTo(x, y); });
            g.globalAlpha = Math.min(1, opac.geologia + 0.15);
            g.fillStyle = colorUnidad(i); g.fill(ruta, "evenodd");
            g.globalAlpha = 0.9; g.strokeStyle = "rgba(20,20,20,0.9)"; g.lineWidth = 2; g.stroke(ruta);
          });
        }
      }
    }
    g.globalAlpha = 1;
    // fuera de la concesión, atenuado (pedido: «solo esa concesión»); borde cian con halo
    const rings = anillos(c.geometria);
    const camino = new Path2D();
    for (const r of rings) r.forEach(([lo, la], i) => { const [x, y] = px(lo, la); if (i) camino.lineTo(x, y); else camino.moveTo(x, y); });
    if (atenuar) {
      const velo = new Path2D();
      velo.rect(0, 0, W, H);
      velo.addPath(camino);
      g.fillStyle = "rgba(8, 12, 18, 0.55)";
      g.fill(velo, "evenodd");
    }
    g.lineJoin = "round";
    g.strokeStyle = "rgba(0,0,0,0.85)"; g.lineWidth = 9; g.stroke(camino);
    g.strokeStyle = "#22d3ee"; g.lineWidth = 4; g.stroke(camino);
    return cv;
  }, [datos, imgs, s2, fondo, on, opac, atenuar, c.geometria, colGeo, p.geologia]);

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
    const { filas, cols, ancho_m: Wm, alto_m: Hm } = datos;
    const pos = new Float32Array(filas * cols * 3), uv = new Float32Array(filas * cols * 2);
    for (let r = 0; r < filas; r++) for (let q = 0; q < cols; q++) {
      const i = r * cols + q;
      pos[i * 3] = -Wm / 2 + (q * Wm) / (cols - 1);
      pos[i * 3 + 2] = -Hm / 2 + (r * Hm) / (filas - 1);           // fila 0 = norte = −Z (lejos)
      uv[i * 2] = q / (cols - 1); uv[i * 2 + 1] = 1 - r / (filas - 1);
    }
    const ind: number[] = [];
    for (let r = 0; r < filas - 1; r++) for (let q = 0; q < cols - 1; q++) {
      const a = r * cols + q, b = a + 1, d = a + cols, e2 = d + 1;
      ind.push(a, d, b, b, d, e2);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    geo.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
    geo.setIndex(ind);
    const tex = new THREE.CanvasTexture(lienzo);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = renderer.capabilities.getMaxAnisotropy();
    const mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ map: tex, roughness: 1, metalness: 0, side: THREE.DoubleSide }));
    escena.add(mesh);
    escena.add(new THREE.AmbientLight(0xffffff, 1.6));
    const sol = new THREE.DirectionalLight(0xffffff, 1.6);
    sol.position.set(-Wm, Math.max(Wm, Hm), -Hm);   // luz del noroeste, como el sombreado de los mapas
    escena.add(sol);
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
            {hayS2 ? `NDVI, BSI, ferruginosas y arcillas de ${s2.celdas.join(", ")} (análisis guardado; si la concesión sale de esa cuadrícula, esa parte queda sin índice).`
              : "Para ver NDVI, BSI, ferruginosas y arcillas, analiza con Sentinel-2 la cuadrícula de la concesión y vuelve a abrir el visor."}
            {" "}Un dedo gira, dos dedos acercan y desplazan; toca el terreno para ver la cota.
          </small>
          {datos.avisos.map((a) => <small key={a} className="nota alerta">{a}</small>)}
          <small className="tenue">{datos.fuente}</small>
        </div>
      )}
    </div>
  );
}
