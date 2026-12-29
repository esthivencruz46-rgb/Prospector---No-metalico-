// Materias primas del usuario guardadas TAMBIÉN en el dispositivo (28/12/2026). El usuario copió la arena silícea y
// después la app decía «No existe esa materia prima»: el servidor de internet (Render, plan gratuito) borra sus archivos
// en cada reinicio o actualización, y las materias primas propias solo vivían en backend/datos/materias_primas.json.
// Ahora cada una que se guarda con el editor queda en localStorage (entra en la copia de seguridad .prmi) y la app la
// vuelve a subir sola cuando el servidor no la tiene o tiene otra versión (al abrir la app, al volver a ella y cuando
// una consulta responde «Material desconocido» / «No existe esa materia prima», que `pedir` reintenta una vez).
import { api, type DefMateria, type Material } from "./api";

const CLAVE = "prospector-rmi:materias-propias";
type Guardada = DefMateria & { guardada?: string };

export function leerPropias(): Record<string, Guardada> {
  try {
    const t = JSON.parse(localStorage.getItem(CLAVE) || "{}");
    return t && typeof t === "object" ? t : {};
  } catch { return {}; }
}

function escribir(t: Record<string, Guardada>) {
  try { localStorage.setItem(CLAVE, JSON.stringify(t)); } catch { /* sin almacenamiento */ }
}

/** Después de guardar en el servidor (la definición que devolvió, con su id). */
export function recordarPropia(d: DefMateria) {
  if (!d.id || d.fabrica) return;
  const t = leerPropias();
  t[d.id] = { ...d, guardada: new Date().toISOString() };
  escribir(t);
}

export function olvidarPropia(id: string) {
  const t = leerPropias();
  if (!(id in t)) return;
  delete t[id];
  escribir(t);
}

/** Lo que cuenta para comparar dos versiones (sin la fecha ni campos que el servidor agrega). */
function huella(d: DefMateria): string {
  const l = (x?: string[]) => [...(x ?? [])].map((s) => s.trim().toLowerCase()).sort();
  return JSON.stringify([d.nombre?.trim(), l(d.clases?.A), l(d.clases?.B), l(d.clases?.C), l(d.formaciones), l(d.descartar),
                         l(d.sinonimos), (d.nota ?? "").trim()]);
}

let enCurso: Promise<boolean> | null = null;

/** Sube al servidor las materias propias que no tiene o que tiene distintas. true si subió alguna. */
export function reponerPropias(lista?: Material[]): Promise<boolean> {
  if (enCurso) return enCurso;
  enCurso = (async () => {
    const propias = Object.values(leerPropias()).filter((d) => d.id);
    if (!propias.length) return false;
    const enServidor = new Set((lista ?? await api.materiales()).map((m) => m.id));
    let subio = false;
    for (const d of propias) {
      const { guardada: _g, ...def } = d;
      try {
        if (enServidor.has(def.id!)) {
          const actual = await api.materiaVerDirecto(def.id!).catch(() => null);
          if (actual && huella(actual) === huella(def)) continue;
        }
        await api.materiaGuardar({ ...def, fabrica: false });
        subio = true;
      } catch { /* sin conexión: se reintenta la próxima vez */ }
    }
    return subio;
  })().finally(() => { enCurso = null; });
  return enCurso;
}
