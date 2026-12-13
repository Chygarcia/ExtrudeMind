@echo off
REM Prueba rapida de conexion con el PLC (segundos). Solo lectura.
cd /d "%~dp0"
python probar_conexion.py
pause
