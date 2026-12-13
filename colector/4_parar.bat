@echo off
cd /d "%~dp0"
echo Parando la captura (puede tardar unos segundos)...
REM PAUSADO evita que el vigilante (tarea programada) la vuelva a arrancar
type nul > PAUSADO
type nul > PARAR
timeout /t 6 /nobreak > nul
if exist PARAR (
    echo La captura no ha respondido. Puede que no estuviera en marcha.
    del PARAR
) else (
    echo Captura detenida. No se volvera a arrancar sola hasta ejecutar 2_capturar.bat.
)
pause
