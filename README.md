# ExtrudeMind: predicción del diámetro por metraje en una línea de vulcanización continua de cable

Código y resultados agregados del Proyecto Final del Máster de Formación Permanente en Inteligencia Artificial en Procesos Industriales y de Manufactura (Universidad Internacional de La Rioja).

**Autores:** Pol Sesé Pereira, Javier González Catalán y Concepción García Diéguez · Diciembre de 2026

## Qué hay en este repositorio

En la línea estudiada, el medidor de diámetro está 162 m después del cabezal de extrusión, así que cada desviación se detecta cuando el cable ya está fabricado. El trabajo:

- captura los datos del PLC de la línea con un colector OPC UA de solo lectura;
- alinea las señales de proceso y de calidad por la posición del cable (metraje);
- entrena un modelo que predice la desviación de diámetro del tramo que se está extruyendo;
- lo valida con tramos posteriores al entrenamiento, con productos no vistos y con una prueba a ciegas.

```
colector/   Colector OPC UA (solo lectura), preparación del conjunto de datos y scripts del PC de captura
analisis/   Modelos, validación, alertas, explicabilidad, centrado del proceso y prueba a ciegas
  resultados/        Métricas agregadas (CSV) y figuras de la memoria
  resultados/ciega/  Resultados de la prueba a ciegas (3-4 y 9-11/12/2026)
datos/      Vacía: los datos de la planta son confidenciales (ver datos/LEEME.md)
```

## Datos

Los datos de la planta **no se publican**. La planta ha autorizado su entrega a UNIR exclusivamente para la evaluación del trabajo, como material adjunto. Este repositorio solo contiene el código y métricas agregadas (por horizonte, banda o producto), sin series de producción. La estructura de los ficheros que espera el código se describe en `datos/LEEME.md`.

## Reproducir el análisis (`analisis/`)

Requiere Python 3.12 o superior y los datos en `datos/`. Desde la carpeta `analisis/`:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe 02_modelo.py                    # anticipación (unos 10 min)
.venv\Scripts\python.exe 03_alertas_anomalias_shap.py
.venv\Scripts\python.exe 04_oe8_material.py
.venv\Scripts\python.exe 05_figuras.py
.venv\Scripts\python.exe 06_alerta_adaptativa.py         # regla alternativa (exploratoria)
.venv\Scripts\python.exe 07_figuras_memoria.py
```

`01_preparar.py` solo hace falta si se parte del CSV original. Las reglas comunes están en `comun.py`: tramos estables, retraso de cada variable según su posición y separación entre entrenamiento (hasta el 18/11) y prueba (19–23/11). Los hiperparámetros y las semillas son fijos; ejecutados desde cero, los scripts reproducen los ficheros de `analisis/resultados/`. `analisis/LEEME.md` explica cada resultado y `analisis/CIFRAS.md` relaciona cada cifra de la memoria con su fuente.

### Prueba a ciegas

Días capturados después del conjunto de desarrollo (3–4 y 9–11/12/2026; 90,9 km), evaluados una sola vez con el modelo entrenado hasta el 18/11 y las mismas bandas, umbrales y objetivos:

```powershell
python formatear_nuevo.py ..\datos\dataset_metros.parquet <vista_por_metro_dic.parquet> <salida.parquet>
python 08_prueba_ciega.py <salida.parquet>
```

El protocolo y los resultados están en `analisis/resultados/ciega/LEEME.md`.

### Resultados principales (H = 162 m)

| Resultado | Días de prueba (19–23/11) | Prueba a ciegas (diciembre) |
|---|---|---|
| Mejora del error frente al modelo que solo usa el diámetro | 17,4 % (IC 95 %: 13,6–20,7 %) | 21,4 % (IC 95 %: 17,4–24,9 %) |
| Mejora frente a la persistencia | 20,9 % (IC 95 %: 17,3–24,3 %) | 25,0 % (IC 95 %: 21,2–28,2 %) |
| Eventos anticipados (banda: mitad de la tolerancia) | 68 %, con 164 m de antelación media | 42 %, con 147 m |
| Falsas alarmas por turno de 8 h (máximo propuesto: 2) | 4,8 | 1,95 |
| Material recuperable con anticipación (límite: nominal; riesgo: 1 %) | 213 L en 251 km (24 L sin anticipación) | — |

## Colector (`colector/`)

`collector.py` se conecta por OPC UA al PLC (Siemens S7-1500) en modo de solo lectura, se suscribe a las variables de `config/config_proceso.yaml`, guarda los cambios en Parquet cada minuto, graba una foto del estado cada segundo y marca los cortes de comunicación. `preparar_dataset.py` construye las vistas por tiempo y por metro, marca huecos, estados de la línea y bobinas incompletas, y usa `config/posiciones.yaml` para la alineación por metraje. `alarmas.py` extrae los avisos del HMI e `inventario.py` lista las variables del PLC.

Los scripts `0_` a `7_` (`.bat`) automatizan la instalación, la comprobación del PLC, la captura, la generación del conjunto de datos y el arranque automático en el PC de captura; `LEEME_colector.txt` explica su uso. Para usarlo hay que sustituir `IP_DEL_PLC` por la dirección real del PLC en `config/config_proceso.yaml` y en `1_comprobar_plc.bat`, y crear `plcs.txt` a partir de `plcs.example.txt`.

## Limitaciones

- **Datos:** nueve días de producción para el desarrollo y cinco para la prueba a ciegas.
- **Causalidad:** el control de diámetro lo activan los operarios sin que quede registro, así que las relaciones encontradas son asociaciones, no efectos causales.
- **Medidor:** la cuantificación del material supone el medidor bien calibrado.
- **Parámetros:** la banda de alerta, el número máximo de falsas alarmas y el riesgo admisible son supuestos del equipo, pendientes de validar con la planta.

## Licencia

Pendiente de decidir por los autores.
