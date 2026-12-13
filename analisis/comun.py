"""Utilidades comunes del análisis (dataset final ExtrudeMind, 15-23/11/2026).

Convenciones
------------
- Vista por metro: cada fila es un metro de cable tal como lo cuenta el cuentametros y cada
  sensor ya está desplazado a ese metro según posiciones.yaml (cabezal a 165 m antes del
  cuentametros, medidor de diámetro D1 a 3 m).
- Disponibilidad en tiempo real: un sensor situado p metros antes del cuentametros conoce la
  fila k cuando el cuentametros marca k - p. Si el último metro medido por el D1 es k - H, el
  cuentametros marca k - H - 3 y la variable con posición p se conoce hasta la fila
  k - H - 3 + p. Por eso cada variable se retrasa max(0, H + 3 - p) filas: así no se usa
  información que aún no existiría en el momento de la predicción.
"""
from pathlib import Path
import re

import numpy as np
import pandas as pd

RAIZ = Path(__file__).parent
CSV_FINAL = RAIZ.parent / "datos" / "dataset_metros.csv"   # opcional: CSV original (hora local, ";" y coma decimal)
PARQUET = RAIZ.parent / "datos" / "dataset_metros.parquet"
SALIDA = RAIZ / "resultados"
SALIDA.mkdir(exist_ok=True)

# Separación temporal: hasta la parada del 18/11 (17:52) entrenamiento; desde el 19/11, prueba.
CORTE_TRAIN = "2026-11-18 18:00:00"
INICIO_TEST = "2026-11-19 00:00:00"
INICIO_VALIDO = "2026-11-15 16:30:00"   # antes faltan variables (LEEME del dataset)
MIN_SEG = 1500                           # metros mínimos de un tramo estable para usarlo

# Posición (metros antes del cuentametros), mismas reglas que posiciones.yaml
POSICIONES = [
    (r"spark_tester_ent", 170),
    (r"fotos", 168),
    (r"^d1_|ovalidad|desviacion_diametro|fuera_tolerancia|diametro_cabezal|diametro_final|bultos|diametre", 3),
    (r"ext120|extrusora_120|ext_120|ext90|extrusora_90|ext_90", 165),
    (r"spark_tester_s", 5),
]

CABEZAL = [
    "amp_ext120_aill", "amp_ext90_cober", "dynisco_presion_ext_120_aill", "dynisco_presion_ext_90_cober",
    "pid_temp_ext_90_zona1_outputs_outputcool", "pid_temp_ext_90_zona1_outputs_outputheat",
    "pid_temp_ext_90_zona2_outputs_outputcool", "pid_temp_ext_90_zona2_outputs_outputheat",
    "pid_temp_ext_90_zona3_outputs_outputcool", "pid_temp_ext_90_zona3_outputs_outputheat",
    "pv_extrusora_90_zona1", "pv_extrusora_90_zona2", "pv_extrusora_90_zona3",
    "rpm_ext120", "rpm_ext90", "servo_ext120", "servo_ext90",
    "speed_feedback_ext120", "speed_feedback_ext90",
    "temp_bobinat_ext120_aill", "temp_roda_davant_ext120_aill",
    "temperatura_masa_ext120_aill", "temperatura_masa_ext90_cober",
]
LINEA = [
    "amp_oruga_entrada", "amp_oruga_salida", "rpm_oruga_sortida", "servo_linea", "servo_master",
    "vel_real_m_min", "display_kg_siwarex_ent", "pressio_aire",
    "recollides_temp_diposit", "recollides_temp_pou", "tooltemps_temp_diposit",
]
PROCESO = CABEZAL + LINEA
OBJ = "desviacion_diametro_mm"


def posicion(v):
    for patron, metros in POSICIONES:
        if re.search(patron, v):
            return metros
    return 0


def cargar():
    m = pd.read_parquet(PARQUET)
    m["ts"] = pd.to_datetime(m["timestamp_referencia"], format="mixed")
    return m


def tramos_estables(m):
    """Tramos contiguos en régimen estable, con el mismo producto y al menos MIN_SEG metros."""
    e = m[(m.estado_linea == "estable") & (m.ts >= INICIO_VALIDO)].copy()
    corte = (e.metro.diff() != 1) | (e.producto != e.producto.shift())
    e["tramo"] = corte.cumsum()
    n = e.groupby("tramo").size()
    e = e[e.tramo.isin(n[n >= MIN_SEG].index)].copy()
    e["periodo"] = np.where(e.ts < CORTE_TRAIN, "train", np.where(e.ts >= INICIO_TEST, "test", "fuera"))
    e["t_inf"] = e["diametros_nominales_tolerancia_salida_2"]
    e["t_sup"] = e["diametros_nominales_tolerancia_salida"]
    e["nominal"] = e["diametros_nominales_diametro_nominal_salida"]
    return e


def _feat_var(x, lag):
    m10 = x.rolling(10, min_periods=4).mean()
    m30 = x.rolling(30, min_periods=10).mean()
    m300 = x.rolling(300, min_periods=100).mean()
    sd = x.rolling(300, min_periods=100).std().replace(0, np.nan)
    f = {"dev30": (m30 - m300) / sd, "dev10": (m10 - m300) / sd, "tend": (m10 - m10.shift(50)) / sd}
    return {k: v.shift(lag) for k, v in f.items()}


def features(e, H):
    """Variables de entrada y objetivo para predecir la desviación del D1 en la fila k con el
    último dato del D1 en k - H. Objetivo del modelo: cambio y - base (base = persistencia)."""
    partes = []
    for t, s in e.groupby("tramo"):
        f = {}
        d = s[OBJ]
        d30 = d.rolling(30, min_periods=10).mean()
        f["diam@nivel_rel"] = (d30 - d.rolling(300, min_periods=100).mean()).shift(H)
        f["diam@tend"] = (d30 - d30.shift(50)).shift(H)
        f["diam@sd30"] = d.rolling(30, min_periods=10).std().shift(H)
        for v in PROCESO:
            if v not in s or s[v].std() == 0 or s[v].isna().mean() > 0.5:
                continue
            lag = max(0, H + 3 - posicion(v))
            for k, serie in _feat_var(s[v], lag).items():
                f[f"{v}@{k}"] = serie
        f = pd.DataFrame(f, index=s.index)
        f["base"] = d30.shift(H)
        f["y"] = d
        for c in ["tramo", "producto", "periodo", "metro", "ts", "t_inf", "t_sup", "nominal"]:
            f[c] = s[c]
        partes.append(f)
    f = pd.concat(partes)
    return f.dropna(subset=["y", "base", "diam@nivel_rel", "diam@tend"])


META = ["base", "y", "tramo", "producto", "periodo", "metro", "ts", "t_inf", "t_sup", "nominal"]


def columnas(f, tipo):
    todas = [c for c in f.columns if c not in META]
    diam = [c for c in todas if c.startswith("diam@")]
    if tipo == "solo_diam":
        return diam
    if tipo == "solo_proceso":
        return [c for c in todas if c not in diam]
    return todas


PARAMS = dict(n_estimators=400, learning_rate=0.03, num_leaves=31, min_child_samples=200,
              subsample=0.8, subsample_freq=1, colsample_bytree=0.7, random_state=0, verbose=-1)


def mae(a, b):
    return float(np.mean(np.abs(np.asarray(a) - np.asarray(b))))


def bloques(metro, tamano=1000):
    return (np.asarray(metro) // tamano).astype(int)


def ic_mejora(y, p_ref, p_mod, grupos, n=1000, seed=0):
    """Mejora % del MAE del modelo frente a la referencia, con IC 95 % por bootstrap de bloques."""
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({"g": grupos, "er": np.abs(y - p_ref), "em": np.abs(y - p_mod)})
    agg = df.groupby("g").agg(er=("er", "sum"), em=("em", "sum"))
    er, em = agg.er.to_numpy(), agg.em.to_numpy()
    k = len(agg)
    vals = []
    for _ in range(n):
        i = rng.integers(0, k, k)
        vals.append((1 - em[i].sum() / er[i].sum()) * 100)
    punto = (1 - em.sum() / er.sum()) * 100
    return round(punto, 1), round(float(np.percentile(vals, 2.5)), 1), round(float(np.percentile(vals, 97.5)), 1)
