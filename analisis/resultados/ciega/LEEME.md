# Prueba a ciegas: días nuevos de diciembre de 2026

**Datos:** días capturados después del dataset del TFM (3–4/12 y 9–11/12/2026), que no se habían usado nunca. Son 90,9 km, de los que 80,5 km están en régimen estable, repartidos en 12 tramos de al menos 1,5 km. Productos: D17.69 (30,3 km), D12.37 (27,4 km), D14.20 (13,5 km) y D11.23 (9,2 km). **El D12.37 y el D14.20 no aparecen en el dataset del TFM.**

## Protocolo

Las reglas se fijaron antes de ver el resultado, y la evaluación se hizo **una sola vez**.

1. **Preparación del dataset:** `preparar_dataset.py` (versión final) solo con las cinco fechas nuevas, en la vista por metro (`--por-metro 1`).
2. **Formato:** `formatear_nuevo.py` deja el resultado con el mismo formato que `datos/dataset_metros.parquet`:
   - el metro, como columna;
   - la hora, local;
   - las tolerancias, a partir del nombre del producto. Como en estos días todas son +1/−0,5, el limpiador las había eliminado por constantes. La regla coincide en el 100 % de las filas del dataset publicado.
3. **Evaluación:** `08_prueba_ciega.py`, que se ejecuta desde `analisis/` del repositorio, con `comun.py` y `03_alertas_anomalias_shap.py`.
   - **Modelo:** el mismo código y los mismos hiperparámetros que `02_modelo.py`, entrenado solo con los tramos hasta el 18/11, como en el TFM.
   - **Alertas:** las mismas bandas y la misma función; los umbrales calibrados ya publicados (s).
   - **Centrado:** los objetivos δ* publicados en `oe8_material_recuperable.csv`.

## Resultados (H = 162 m)

| | Días de prueba del TFM (19–23/11) | **Días nuevos (diciembre)** |
|---|---|---|
| MAE de la persistencia | 0,060 mm | 0,108 mm |
| MAE del modelo solo-diámetro | 0,057 mm | 0,103 mm |
| MAE del modelo | 0,047 mm | 0,081 mm |
| Mejora frente al modelo solo-diámetro | 17,4 % [13,6; 20,7] | **21,4 % [17,4; 24,9]** |
| Mejora frente a la persistencia | 20,9 % [17,3; 24,3] | **25,0 % [21,2; 28,2]** |
| MASE (modelo / persistencia) | 0,79 | 0,75 |
| Alertas con la banda de la mitad de la tolerancia: exhaustividad / precisión / F1 | 0,68 / 0,53 / 0,60 | 0,42 / 0,70 / 0,52 |
| Falsas alarmas por turno de 8 h (máximo de 2) | 4,8 | **1,95** |
| Antelación media | 164 m | 147 m |

Los ficheros de detalle son `ciega_modelo.csv` (todos los horizontes), `ciega_H162_por_producto.csv`, `ciega_alertas.csv` y `ciega_oe8.csv`.
