@echo off
title Prospector RMI
rem Abre Prospector RMI en la laptop: enciende el servidor (con la geologia local) y la app, espera a que respondan y
rem abre el navegador. Para apagar: cerrar las ventanas minimizadas "Prospector - ...".
rem El servidor se REINICIA siempre (13/12/2026): si quedaba uno viejo encendido, seguia con el codigo anterior
rem (p. ej. el limite de 24 paginas del informe -> error 422 aunque Render ya estaba corregido).
rem MAS RAPIDO (25/12/2026): la app se abre COMPILADA (vite preview de frontend\dist-laptop), unas 3 veces mas liviana
rem que la version de desarrollo que se usaba antes; misma direccion http://localhost:5173, asi las carpetas, los
rem analisis guardados y los puntos del navegador se conservan. Si el codigo de la app cambio desde la ultima
rem compilacion, se vuelve a compilar UNA vez (~1 minuto).
powershell -NoProfile -Command "$p = (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue).OwningProcess | Select-Object -Unique; foreach ($x in $p) { taskkill /T /F /PID $x | Out-Null }; Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'multiprocessing.spawn|uvicorn main:app --port 8000' } | ForEach-Object { taskkill /T /F /PID $_.ProcessId | Out-Null }" >nul 2>&1
powershell -NoProfile -Command "$p = (Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue).OwningProcess | Select-Object -Unique; foreach ($x in $p) { taskkill /T /F /PID $x | Out-Null }" >nul 2>&1
rem LIBRERIAS (25/12/2026): si falta alguna de backend\requirements.txt (p. ej. PyMuPDF, que lee el reporte PDF de
rem SIDEMCAT) se instala aqui, solo esa vez; si esta todo, no se descarga nada.
"%~dp0backend\venv\Scripts\python.exe" "%~dp0backend\scripts\revisar_requisitos.py"
if errorlevel 1 (
  echo Instalando las librerias que faltan, solo esta vez...
  "%~dp0backend\venv\Scripts\python.exe" -m pip install -r "%~dp0backend\requirements.txt"
)
start "Prospector - servidor" /min /D "%~dp0backend" venv\Scripts\python.exe -m uvicorn main:app --port 8000
cd /d "%~dp0frontend"
powershell -NoProfile -Command "$i = 'dist-laptop\index.html'; if (-not (Test-Path $i)) { exit 1 }; $d = (Get-Item $i).LastWriteTime; $f = @(Get-ChildItem src -Recurse -File) + @(Get-ChildItem public -File) + @(Get-Item index.html, vite.config.ts, package.json, public\geologia\indice.json -ErrorAction SilentlyContinue); if ($f | Where-Object { $_.LastWriteTime -gt $d } | Select-Object -First 1) { exit 1 } else { exit 0 }"
if errorlevel 1 (
  echo Actualizando la app, solo esta vez - espere un minuto...
  call npx vite build --outDir dist-laptop --emptyOutDir
)
start "Prospector - app" /min /D "%~dp0frontend" cmd /c npx vite preview --outDir dist-laptop --port 5173 --strictPort
echo Abriendo Prospector RMI, espere unos segundos...
set /a intentos=0
:esperar
timeout /t 2 /nobreak >nul
set /a intentos+=1
if %intentos% gtr 60 goto fallo
curl -s -o nul http://localhost:5173/ || goto esperar
curl -s -o nul http://127.0.0.1:8000/health || goto esperar
start "" http://localhost:5173/
rem RANKING AL DIA (26/12/2026; calendario del 27/12/2026): si toca segun el calendario (04/01/2027 y luego cada 5 dias,
rem el mismo de la tarea "Prospector RMI - ranking" del Programador de tareas) o quedaron pendientes, se revisan el
rem catastro, las areas reservadas y (cada 30 dias) la geologia, se recalculan SOLO las cuadriculas que cambiaron y se
rem suben a GitHub (Render se actualiza solo). Minimizado y con prioridad baja; registro en backend\datos\actualizacion_ranking.log.
start "Prospector - ranking" /min /low /D "%~dp0backend" venv\Scripts\python.exe scripts\actualizar_ranking.py --programado --publicar
exit /b 0
:fallo
echo No se pudo encender Prospector RMI. Revise las ventanas "Prospector - servidor" y "Prospector - app".
pause
