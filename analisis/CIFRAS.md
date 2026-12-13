# Registro de cifras de la memoria

Cifras cerradas el 28/11/2026 sobre el dataset final (15–23/11/2026). Los capítulos 1 a 5 de la v10 se han redactado o cotejado con este registro. Todas se han reproducido ejecutando de nuevo los scripts desde cero, con resultados idénticos. Cualquier cifra nueva que entre en la memoria debe añadirse aquí con su fuente.

**Cómo leer las fuentes:**
- `resultados/x.csv` es una salida de los scripts de esta carpeta.
- «cálculo directo» quiere decir que el valor sale de `datos/metros.parquet` con el filtro que se indica.
- «planta» quiere decir que el dato lo facilitó la planta.

## Datos y línea

| Cifra | Valor | Fuente | Dónde |
|---|---|---|---|
| Periodo | 15/11 14:35 → 23/11 19:31 | metros.parquet | 2.3.2, 3.2 |
| Cable capturado | 288 km, 147 bobinas | cálculo directo | 2.3.2, 3.2 |
| Estados de la línea | estable 254,3 km; cambio de producto 8,7; transitorio 2,4; hueco 22,4 | cálculo directo (`estado_linea`) | 3.3 |
| Huecos | 21 huecos, 19,1 h | LEEME del dataset (vista por tiempo) | 2.3.2, 3.3 |
| Bobinas incompletas | 12 | cálculo directo (`bobina_incompleta`) | 3.3 |
| Variables del PLC | 4 980 expuestas; unas 140 capturadas (141) | inventario.csv; ficheros en bruto | 2.3.2, 3.2 |
| Variables eliminadas | 76 = 38 obsoletas + 35 constantes + 2 en bruto + 1 sin sentido | variables_eliminadas.csv | 3.3 |
| Posiciones | cabezal −165, D1 −3, spark tester de salida −5, de entrada −170, talco −168 m respecto al cuentametros | posiciones.yaml (planta) | Tabla 7, 2.3.2 |
| Cabezal → D1 | 162 m | posiciones.yaml | todo el documento |
| Velocidades | 14–45 m/min (mediana por producto) | cálculo directo | 1.1.2, Tabla 8 |

## Situación actual (régimen estable)

| Cifra | Valor | Fuente | Dónde |
|---|---|---|---|
| Desviación media por producto | +0,07 a +0,22 mm | cálculo directo | 1.1.1, Tabla 8 |
| Exceso de material | unos 700 L en 254 km (703 L); 2,8 L/km | cálculo directo | 1.1.1, 3.4 |
| Fuera de tolerancia | 394 m en 254 km, unos 33 episodios | cálculo directo | 2.3.4, 3.4 |
| Fuera de tolerancia en cambios de producto | 30 % (30,5 %) | cálculo directo | 3.4 |
| Bultos y estrechamientos | 1 547 172 en total; 99,4 % en cambio de producto; 4 757 en régimen estable | cálculo directo (`diametros_reales_bultos_medidor_inc`) | 2.3.4, 3.4 |
| Spark tester | salida 0; entrada 64 | cálculo directo | 3.4 |
| Retardo presión de la 90 → diámetro | 160–164 m en 14 de 17 tramos (19–46 m/min); máximo a −2 m en la vista por metro | cálculo directo (correlación cruzada con paso alto de 301 m) | 3.5 |

## Modelo (días de prueba 19–23/11)

| Cifra | Valor | Fuente | Dónde |
|---|---|---|---|
| Mejora a 162 m frente a solo diámetro | 17,4 % [13,6; 20,7] | resultados/modelo_anticipacion.csv | cap. 5 |
| Mejora a 162 m frente a persistencia | 20,9 % [17,3; 24,3] | idem | cap. 5 |
| Mejora según el horizonte | máxima a 120–162 m; −3,9 % a 250 m | idem; mejora_vs_horizonte.png | cap. 5 |
| Por producto (prueba) | D11.23 +24 %; D17.69 +16 %; D10.20 +9 % (no significativa); D17.16 −3 % | modelo_H162_por_producto.csv | cap. 5 |
| Producto fuera | +14 % a +35 %; D17.16 +5 % (no significativa) | modelo_H162_producto_fuera.csv | cap. 5 |
| Alertas, regla principal | 120 eventos; 81 anticipados (68 %); 164 m de antelación; 4,8 falsas alarmas por turno; 55 falsas, 44 de ellas en D10.20 | alertas_H162.csv + desglose por producto | cap. 5 |
| Alertas sin D10.20 | 1,1 falsas alarmas por turno; D17.69 con 9 de 39 (23 %) | desglose por producto | cap. 5 |
| Regla alternativa | k = 2,5; m = 1; 27,8 falsas alarmas por turno | alertas_adaptativas_H162.csv | cap. 5 |
| Anomalías | Isolation Forest 0,53 y Mahalanobis 0,49 (salidas de banda); 0,855 frente a 0,840 de la regla (cambios grandes) | anomalias_H162.csv | cap. 5 |
| SHAP | presión de la 90: 19 %; diámetro: 13 %; amperios de la 90: 8 % | shap_H162_por_variable.csv | cap. 5 |
| OE8 (L = nominal, p = 1 %) | A: 24 L; B: 213 L en 251 km | oe8_material_recuperable.csv | cap. 5 |
| OE8 (L = nominal, p = 0,1 %) | A: 0 L; B: 119 L | idem | cap. 5 |

## Pendiente de validación externa

- **Parámetros de la Tabla 5** (banda, N, L, p, turno): propuestos por el equipo y pendientes de confirmar con la planta.
- **Prueba a ciegas:** los días 19–23/11 ya se habían visto. Si llegan días nuevos, se evalúan una sola vez con los modelos y reglas tal como están.
- **Calibración del D1:** sin contrastar con una medida manual. Afecta a todas las cifras de sobrediámetro y de material.
