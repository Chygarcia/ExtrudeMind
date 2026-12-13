@echo off
REM Para la captura y quita el arranque automatico de ESTE PC.
REM Ejecutar con clic derecho -> "Ejecutar como administrador"
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0desinstalar_arranque_automatico.ps1"
pause
