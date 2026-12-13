@echo off
REM Ejecutar con clic derecho -> "Ejecutar como administrador"
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar_arranque_automatico.ps1"
pause
