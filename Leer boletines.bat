@echo off
title Prospector - leyendo boletines
rem Lee (o vuelve a leer) la carpeta "boletines" con OCR mixto (Tesseract para texto, OCRia-nano para tablas,
rem graficos y mapas) y luego actualiza la evidencia de los boletines para el ranking. Retoma donde quedo.
cd /d "%~dp0backend"
set PYTHONIOENCODING=utf-8
echo Leyendo boletines... el avance queda en backend\datos\reindexar_biblioteca.log
python scripts\reindexar_biblioteca.py
echo Actualizando la evidencia de los boletines para el ranking...
python scripts\evidencia_biblioteca.py
echo Ubicando los lugares citados y recortando las columnas estratigraficas...
if exist datos\toponimos.sqlite python scripts\ubicaciones\lugares_boletines.py
python scripts\ubicaciones\columnas_boletines.py
echo.
echo Listo. Puedes cerrar esta ventana.
pause
