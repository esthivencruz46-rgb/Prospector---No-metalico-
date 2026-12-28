@echo off
rem Tarea "Prospector RMI - ranking" del Programador de tareas de Windows (27/12/2026, pedido del usuario):
rem actualiza el ranking el 04/01/2027 y luego cada 5 dias (si la laptop estaba apagada, apenas se prende).
rem actualizar_ranking.py --programado decide si toca (calendario en PROGRAMA_DESDE / PROGRAMA_CADA); si ya se hizo
rem ese dia, no hace nada. Minimizado y con prioridad baja; registro en backend\datos\actualizacion_ranking.log.
start "Prospector - ranking" /min /low /D "%~dp0.." "%~dp0..\venv\Scripts\python.exe" scripts\actualizar_ranking.py --programado --publicar
exit /b 0
