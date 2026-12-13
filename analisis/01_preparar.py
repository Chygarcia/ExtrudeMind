"""Convierte el CSV final por metro (hora local, ';' y coma decimal) a parquet para el análisis."""
import sys

import pandas as pd

import comun as c

if c.PARQUET.exists() and not c.CSV_FINAL.exists():
    print(f"{c.PARQUET.name} ya está en datos/; no hace falta convertir nada.")
    sys.exit(0)

m = pd.read_csv(c.CSV_FINAL, sep=";", decimal=",", encoding="utf-8-sig", low_memory=False)
c.PARQUET.parent.mkdir(exist_ok=True)
m.to_parquet(c.PARQUET)
print(f"{len(m)} filas x {m.shape[1]} columnas -> {c.PARQUET}")
print("periodo:", m.timestamp_referencia.iloc[0], "->", m.timestamp_referencia.iloc[-1])
