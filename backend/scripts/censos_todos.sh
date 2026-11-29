#!/usr/bin/env bash
# Rehace TODOS los censos del ranking con las reglas actuales (29/11/2026), en orden, desde cero:
#   sílice (A/B/C por cuadrícula) → libres (catastro, áreas protegidas, uso del suelo; regla «solo la 50K si existe»)
#   → tipos (arena/arenisca/cuarcita por zona) → bosque → descripción (aptitud para vidrio) → evidencia de boletines
#   → rutas por carretera del ranking.
# Uso (desde backend/):  bash scripts/censos_todos.sh      (avance en datos/censos_todos.log)
set -u
cd "$(dirname "$0")/.."
export PYTHONIOENCODING=utf-8
LOG=datos/censos_todos.log
paso() {
  echo "$(date '+%F %T') ▶ $*" >> "$LOG"
  if ! python "$@" >> "$LOG" 2>&1; then
    echo "$(date '+%F %T') ✗ falló: $* (reintento en 2 min)" >> "$LOG"
    sleep 120
    python "$@" >> "$LOG" 2>&1 || { echo "$(date '+%F %T') ✗✗ falló de nuevo: $*" >> "$LOG"; exit 1; }
  fi
}
echo "$(date '+%F %T') === inicio de los censos" > "$LOG"
paso scripts/censo_silice.py
rm -f datos/censo_libres.json datos/censo_tipos.json datos/censo_bosque.json
paso scripts/censo_libres.py
paso scripts/censo_libres.py          # reanuda lo que haya fallado por un corte de GEOCATMIN
paso scripts/censo_tipos.py
paso scripts/censo_tipos.py
paso scripts/censo_bosque.py
paso scripts/censo_descripcion.py
paso scripts/evidencia_biblioteca.py
paso scripts/rutas_ranking.py
echo "$(date '+%F %T') === FIN" >> "$LOG"
