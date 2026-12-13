@echo off
cd /d "%~dp0"
echo Cambios de bobina detectados en los datos capturados
echo (tambien aparecen al momento en logs\collector.log como "CAMBIO DE BOBINA")
echo.
python ver_bobinas.py
echo.
pause
