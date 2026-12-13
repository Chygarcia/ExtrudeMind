# Análisis sobre el dataset final (OE3–OE8)

Cálculos de la memoria hechos sobre el dataset final por metro (`../datos/dataset_metros.parquet`, 15–23/11/2026). Fecha: 28/11/2026.

## Cómo reproducirlo

```powershell
cd analisis
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe 01_preparar.py      # opcional: solo si se parte del CSV original
.venv\Scripts\python.exe 02_modelo.py        # anticipación (unos 10 min)
.venv\Scripts\python.exe 03_alertas_anomalias_shap.py
.venv\Scripts\python.exe 04_oe8_material.py
.venv\Scripts\python.exe 05_figuras.py
.venv\Scripts\python.exe 06_alerta_adaptativa.py   # regla alternativa (exploratoria)
.venv\Scripts\python.exe 07_figuras_memoria.py     # figuras del capítulo 5
```

Las reglas comunes están en `comun.py`:
- **Tramos:** se usan tramos estables de al menos 1,5 km. En total son 19 tramos: 11 de entrenamiento (87,7 km, hasta la tarde del 18/11) y 8 de prueba (163,4 km, del 19 al 23/11).
- **Disponibilidad en tiempo real:** cada variable se retrasa según su posición en la línea, de modo que nunca se usa un dato que no existiría en el momento de predecir.
- **Hiperparámetros:** son fijos y no se han ajustado mirando la prueba.

## Resultados

### 1. Anticipación de la desviación de diámetro (OE5, OE7)

Resultados en los días de prueba, con IC 95 % por bootstrap de bloques de 1 km (`modelo_anticipacion.csv`, `mejora_vs_horizonte.png`):

| H (m) | MAE persistencia | MAE solo diámetro | MAE modelo completo | Mejora frente a solo diámetro |
|---|---|---|---|---|
| 40 | 0,0431 | 0,0430 | 0,0425 | +1,1 % [−4,5; 6,2] |
| 80 | 0,0511 | 0,0509 | 0,0449 | +11,8 % [7,2; 15,7] |
| 120 | 0,0560 | 0,0549 | 0,0444 | +19,2 % [15,7; 22,4] |
| **162** | 0,0599 | 0,0573 | **0,0473** | **+17,4 % [13,6; 20,7]** |
| 200 | 0,0620 | 0,0584 | 0,0561 | +3,9 % [0,7; 7,1] |
| 250 | 0,0638 | 0,0603 | 0,0626 | −3,9 % [−7,8; −0,1] |

- **Se confirma el resultado anterior** (+17,5 %) con el dataset final.
- **La ventaja desaparece más allá de 162 m.** Es lo esperable: a partir de esa distancia el cable que se quiere predecir todavía no ha pasado por el cabezal.
- **Por producto, a 162 m en prueba** (`modelo_H162_por_producto.csv`):
  - D11.23: +24 %
  - D17.69: +16 %
  - D10.20: +9 %, con un IC que incluye el 0
  - D17.16: −3 %; no mejora, igual que antes
- **Dejando fuera un producto entero** (`modelo_H162_producto_fuera.csv`), la mejora frente a solo diámetro va del +14 % al +35 %, salvo en el D17.16 (+5 %, no significativa). En esta prueba se entrena con todas las fechas.

### 2. Alertas sobre la banda (OE4, OE7)

La banda es provisional: la mitad de la tolerancia a cada lado del nominal. Hay 120 eventos en 92 h de prueba (`alertas_H162.csv`).

| Predictor | Eventos anticipados | Antelación media | Falsas alarmas / turno de 8 h |
|---|---|---|---|
| Persistencia | 33 % | 165 m | 1,2 |
| Solo diámetro | 37 % | 176 m | 0,7 |
| Modelo completo | **68 %** | 164 m | **4,8** |

- **El modelo anticipa el doble de eventos, pero con más falsas alarmas.**
- **El umbral calibrado no se mantiene en los días nuevos.** Con el umbral elegido en entrenamiento para no pasar de 2 falsas alarmas por turno, en entrenamiento se quedaba en 1,3, pero en prueba sube a 4,8. Con la banda de un tercio de la tolerancia, la exhaustividad es del 54 % frente al 16 % de la persistencia, con 3,7 falsas alarmas por turno.
- **Conclusión:** el número máximo de falsas alarmas [N] y la banda tienen que acordarse con la planta, y el umbral habrá que recalibrarlo con más días.

**Desglose por producto.** El D10.20 concentra 44 de las 55 falsas alarmas. Su banda es estrecha (−0,10 mm) para su variabilidad (σ = 0,14 mm) y no estaba en los días de entrenamiento. Sin él, las falsas alarmas bajan a 1,1 por turno, pero en el D17.69 solo se anticipa el 23 % de los eventos.

**Regla alternativa exploratoria** (`06_alerta_adaptativa.py`, `alertas_adaptativas_H162.csv`). Se definió el 28/11, después de ver el resultado anterior, así que su resultado es exploratorio.
- **Banda:** media ± k·σ de los últimos 1000 m medidos, sin salir de la tolerancia.
- **Alerta:** solo si la predicción sigue fuera de la banda durante m metros.
- **Calibración:** con los días de entrenamiento salen k = 2,5 y m = 1.
- **Resultado en prueba:** 27,8 falsas alarmas por turno; empeora. En productos con poca variabilidad, como el D11.23, la banda se estrecha demasiado.
- **No se ha seguido ajustando con los días de prueba.** Una variante con anchura mínima de banda queda como línea futura y solo puede validarse con días nuevos.

### 3. Detección de anomalías (`anomalias_H162.csv`)

- **Salidas de banda:** ni Isolation Forest ni Mahalanobis las anticipan (AUC de 0,53 y 0,49).
- **Cambios grandes del diámetro (percentil 95):** Isolation Forest obtiene un AUC de 0,855, frente a 0,840 de una regla simple sobre el diámetro.

Como detector independiente aporta poco; se mantiene como referencia.

### 4. Explicabilidad, SHAP a 162 m (`shap_H162_por_variable.csv`, `shap_H162.png`)

| Variable | Contribución |
|---|---|
| Presión de la extrusora 90 (cubierta) | 19 % |
| Historial del diámetro | 13 % |
| Amperios de la 90 | 8 % |
| rpm de la oruga de salida | 6 % |
| kg de entrada | 4 % |
| Servo de la 90 | 4 % |
| rpm de la 120 | 4 % |

Coincide con las asociaciones con retardo halladas antes.

### 5. Diámetro objetivo y material recuperable (OE8, `oe8_material_recuperable.csv`)

**Método:** para cada producto, la primera mitad de sus metros estables sirve de calibración y la segunda de comprobación. Se calcula con dos límites inferiores:
- **Nominal (límite principal).** Bajar del nominal adelgaza el aislamiento, cuyo espesor mínimo fija la norma.
- **Tolerancia inferior.** Solo como cota superior del ahorro.

**Resultados en 251 km, con p = 0,1 % (entre paréntesis, p = 1 %):**

| Escenario | Límite nominal | Límite tolerancia |
|---|---|---|
| A: variabilidad actual | 0 L (24 L) | 1 413 L (1 951 L) |
| B: corrigiendo a tiempo lo que anticipa el modelo | **119 L (213 L)** | 1 916 L (2 313 L) |
| Exceso total sobre el nominal | 691 L | 691 L |

**Hallazgos:**
1. **Con la variabilidad actual, el sobrediámetro funciona como colchón.** Para no bajar del nominal más de un 0,1 % de los metros, el objetivo debería estar entre +0,15 y +0,52 mm, y las medias actuales (+0,07 a +0,22) ya están por debajo. Los 691 L de exceso no son recuperables solo «bajando la consigna».
2. **El modelo de anticipación es lo que libera material.** En el escenario B se recuperan unos 120–210 L en 251 km, sobre todo en el D11.23 (113–177 L) y en el D17.16. Es un máximo teórico: supone corregir a tiempo todo lo previsto y el medidor bien calibrado.
3. **Con la tolerancia como límite**, las cifras superan el propio exceso, porque implican fabricar por debajo del nominal. No deben presentarse como ahorro sin el visto bueno de calidad.
4. **El percentil calculado con la primera mitad no siempre garantiza el riesgo en la segunda.** En el D13.32 y el D17.69 la comprobación da entre un 2 % y un 6 % por debajo del límite, frente al 0,1–1 % objetivo; en el D10.20, con tolerancia, un 27 %. La variabilidad cambia con el tiempo, así que el objetivo necesita un margen adicional o recalcularse periódicamente.

## Límites

- **Lazo de control:** el control de diámetro lo activan los operarios sin registro. Los resultados predicen; no demuestran efectos causales.
- **Días de prueba ya vistos:** los días 19–23/11 ya se habían usado en el análisis preliminar. Los días nuevos que se capturen deberían reservarse como prueba a ciegas.
- **Parámetros propuestos:** la memoria (Tabla 3) fija como propuesta del equipo, pendiente de validar con la planta, una banda de alerta de la mitad de la tolerancia, N = 2 falsas alarmas por turno de 8 h, el nominal como límite L y p = 1 % (con 0,1 % como sensibilidad). Los cálculos de este análisis ya usan esos valores.
