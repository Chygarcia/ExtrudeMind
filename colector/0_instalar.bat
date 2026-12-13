@echo off
REM Instala Python (si falta) y las librerias. Funciona SIN internet usando paquetes\
REM Ejecutar con clic derecho -> "Ejecutar como administrador" si hay que instalar Python.
cd /d "%~dp0"

where python >nul 2>nul
if not errorlevel 1 goto librerias

if not exist "paquetes\python-3.12.10-amd64.exe" goto sin_instalador
echo No hay Python. Instalando Python 3.12 para todos los usuarios...
echo Si falla, ejecutar este .bat como administrador.
"paquetes\python-3.12.10-amd64.exe" /passive InstallAllUsers=1 PrependPath=1 Include_test=0
echo.
echo Python instalado. CIERRA esta ventana y vuelve a ejecutar 0_instalar.bat
echo para instalar las librerias.
pause
exit /b 0

:sin_instalador
echo ERROR: no hay Python y no esta paquetes\python-3.12.10-amd64.exe
echo Instalar Python 3.10 o superior desde python.org marcando "Add Python to PATH"
echo y "Install for all users".
pause
exit /b 1

:librerias
python --version
echo Instalando librerias de Python...
if exist "paquetes\*.whl" goto sin_internet
python -m pip install -r requirements.txt
goto fin

:sin_internet
echo Usando paquetes locales de la carpeta paquetes - no necesita internet
python -m pip install --no-index --find-links paquetes -r requirements.txt

:fin
echo.
python -c "import asyncua, pandas, pyarrow, yaml, openpyxl; print('LIBRERIAS OK')"
pause
