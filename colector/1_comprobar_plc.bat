@echo off
cd /d "%~dp0"
echo Comprobando PLC IP_DEL_PLC ...
ping -n 2 IP_DEL_PLC
python inventario.py plcs.txt
echo.
echo Configuracion generada en: inventario\config_linia_extrusio.yaml
echo Lista de variables completa en el mismo archivo.
pause
