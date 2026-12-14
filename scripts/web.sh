#!/usr/bin/env bash
# App web para abrir desde cualquier computadora (14/12/2026): compila el frontend contra el servidor de Render y lo
# deja en backend/web/, que el mismo servidor publica en https://prospector-rmi-api.onrender.com/
# Uso (desde la raíz del proyecto): bash scripts/web.sh   → luego git add backend/web && git commit && git push
set -e
cd "$(dirname "$0")/../frontend"
VITE_API_URL=https://prospector-rmi-api.onrender.com VITE_SIN_SW=1 npx vite build --outDir ../backend/web --emptyOutDir
rm -rf ../backend/web/geologia ../backend/web/sw.js     # la geología sin conexión (141 MB) solo va en el APK
du -sh ../backend/web
