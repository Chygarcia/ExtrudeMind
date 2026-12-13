@echo off
cd /d "%~dp0"
if exist "datos\linia_extrusio" (set D=datos\linia_extrusio) else (set D=datos)
echo Vista por TIEMPO (una fila por segundo, con columnas metro / bobina / metro_bobina)
python preparar_dataset.py --data %D% --freq 1s --out dataset.csv
python preparar_dataset.py --data %D% --freq 1s --out dataset.parquet
echo.
echo Vista por METRO (una fila por metro de cable; distancias en posiciones.yaml)
python preparar_dataset.py --data %D% --freq 1s --por-metro 1 --out dataset_metros.csv
python preparar_dataset.py --data %D% --freq 1s --por-metro 1 --out dataset_metros.parquet
echo.
echo Generados: dataset.csv / dataset.parquet (por tiempo)
echo            dataset_metros.csv / dataset_metros.parquet (por metro)
pause
