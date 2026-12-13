@echo off
cd /d "%~dp0"
REM Quitar la pausa voluntaria (si se paro con 4_parar.bat)
if exist PAUSADO del PAUSADO
if exist "inventario\config_proceso.yaml" (
    set CFG=inventario\config_proceso.yaml
) else if exist "inventario\config_linia_extrusio.yaml" (
    set CFG=inventario\config_linia_extrusio.yaml
) else (
    set CFG=config.yaml
)
echo Usando configuracion: %CFG%
echo Para parar la captura: Ctrl+C o 4_parar.bat
echo (Si ya hay un colector en marcha, este no arranca: ver logs\collector.log)
python collector.py --config %CFG%
pause
