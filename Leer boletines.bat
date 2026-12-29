@echo off
title Prospector - leyendo boletines
rem Lee (o vuelve a leer) la carpeta "boletines" con OCR mixto (Tesseract para texto, OCRia-nano para tablas,
rem graficos y mapas) y luego actualiza la evidencia de los boletines para los rankings (silice, dolomita, caliza,
rem feldespatos) y la lista de fuentes de informacion. Retoma donde quedo.
cd /d "%~dp0backend"
set PYTHONIOENCODING=utf-8
echo Leyendo boletines... el avance queda en backend\datos\reindexar_biblioteca.log
python scripts\reindexar_biblioteca.py
echo Actualizando la evidencia de los boletines para el ranking...
python scripts\evidencia_biblioteca.py
echo Ubicando los lugares citados y recortando las columnas estratigraficas...
if exist datos\toponimos.sqlite python scripts\ubicaciones\lugares_boletines.py
python scripts\ubicaciones\columnas_boletines.py
echo Actualizando el ranking de dolomita, caliza y feldespatos con los documentos (10 a 20 min)...
if exist datos\geologia.sqlite python scripts\censo_materias.py
echo Actualizando las fuentes de informacion (que documentos tienes y que area estudian)...
python scripts\fuentes_catalogo.py --solo-biblioteca
echo.
echo Listo. Puedes cerrar esta ventana.
pause
