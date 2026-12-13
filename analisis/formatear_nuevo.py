"""Da al dataset por metro de los días nuevos el mismo formato que datos/dataset_metros.parquet."""
import re
import sys
import numpy as np
import pandas as pd


def tolerancias(prod):
    m = re.search(r"\+([\d.]+)/-([\d.]+)", str(prod))
    return (float(m.group(1)), float(m.group(2))) if m else (np.nan, np.nan)


pub = pd.read_parquet(sys.argv[1], columns=["producto", "diametros_nominales_tolerancia_salida",
                                             "diametros_nominales_tolerancia_salida_2"]).dropna()
t = pub.producto.map(tolerancias)
ok = (np.isclose(t.str[0], pub.diametros_nominales_tolerancia_salida) &
      np.isclose(t.str[1], pub.diametros_nominales_tolerancia_salida_2)).mean()
print(f"regla nombre->tolerancias coincide en el dataset publicado: {ok:.2%} de filas")

n = pd.read_parquet(sys.argv[2]).reset_index()
n["metro"] = n["metro"].round().astype("int64")
n["timestamp_referencia"] = (n["timestamp_referencia"].dt.tz_convert("Europe/Madrid")
                             .dt.tz_localize(None).dt.strftime("%Y-%m-%d %H:%M:%S.%f").str[:-3])
t = n.producto.map(tolerancias)
n["diametros_nominales_tolerancia_salida"] = t.str[0]
n["diametros_nominales_tolerancia_salida_2"] = t.str[1]
n.to_parquet(sys.argv[3])
print(n.shape, n.timestamp_referencia.iloc[0], "->", n.timestamp_referencia.iloc[-1])
