# Datos

Los datos de la planta son **confidenciales** y no se publican en este repositorio. La planta ha autorizado su entrega a UNIR exclusivamente para la evaluación del trabajo, como material adjunto.

Para reproducir el análisis, copiad en esta carpeta los ficheros del material adjunto (`datos/tfm_15-23nov/`):

| Fichero | Contenido |
|---|---|
| `dataset_metros.parquet` | Vista por metro (15–23/11/2026): una fila por metro de cable, con cada sensor desplazado a su metro |
| `dataset_tiempo.parquet` | Vista por tiempo: una fila por segundo |
| `alarmas_eventos.csv` | Avisos del HMI con inicio, fin y metro de cable afectado |
| `posiciones.yaml` | Posición de cada equipo respecto al cuentametros |
| `LEEME_dataset.md` | Descripción del conjunto de datos, filtros y límites conocidos |

La vista por metro de la prueba a ciegas (`dataset_metros_dic.parquet`) está en `datos/prueba_ciega_dic/` del material adjunto.

Columnas clave: `hueco` (filtrad siempre `hueco == 0`), `estado_linea` (`"estable"` para régimen normal), `producto` y `desviacion_diametro_mm` (variable objetivo). Las marcas de tiempo están en hora local, sin zona horaria.
