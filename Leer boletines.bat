@echo off
title Prospector - leyendo boletines
rem Lee (o vuelve a leer) la carpeta "boletines" con OCR mixto (Tesseract para texto, OCRia-nano para tablas,
rem graficos y mapas) y luego rehace todo lo que depende de ella: evidencia de los documentos para los rankings
rem (silice, dolomita, caliza, feldespatos), lugares e indicios citados, columnas, fotos y tablas, y la lista de fuentes
rem de informacion. Retoma donde quedo. Si la app ya esta leyendo, lo nuevo queda pendiente y se hace al terminar.
cd /d "%~dp0backend"
set PYTHONIOENCODING=utf-8
echo Leyendo boletines y actualizando lo que depende de ellos (puede tardar)...
echo El avance queda en backend\datos\procesar_biblioteca.log y backend\datos\reindexar_biblioteca.log
python scripts\procesar_biblioteca.py
echo.
echo Listo. Puedes cerrar esta ventana.
pause
