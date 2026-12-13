"""Regla de alerta ALTERNATIVA (exploratoria), definida el 28/11/2026 después de ver en los
días 19-23/11 el resultado de la regla principal (banda = mitad de la tolerancia).

Regla
-----
- Banda adaptada a cada producto con información disponible en tiempo real: media de la
  desviación medida por el D1 en los últimos 1000 m ± k desviaciones típicas de esos 1000 m,
  recortada para no salir de la tolerancia del producto [-T_inf, +T_sup]. No necesita haber
  visto el producto en el entrenamiento.
- Evento: metros consecutivos con la desviación medida fuera de esa banda (mismos criterios
  que la regla principal: huecos <= 20 m se unen, al menos 3 m).
- Alerta: la predicción queda fuera de la banda durante al menos m metros consecutivos.
- k y m se calibran SOLO con los días de entrenamiento (predicciones fuera de muestra por
  GroupKFold de tramos): se elige la combinación con mayor exhaustividad que no supera N = 2
  falsas alarmas por turno de 8 h.

El resultado en los días 19-23/11 es EXPLORATORIO (esos días ya se habían visto). La
validación válida será con días capturados después del 23/11.
"""
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

import comun as c

H = 162
VENT = 1000
N_FALSAS = 2.0
KS = [1.5, 2.0, 2.5, 3.0, 3.5]
MS = [1, 5, 10, 20, 40]


def episodios(mask, metro, unir):
    m = metro[mask]
    if len(m) == 0:
        return []
    out, ini, prev = [], m[0], m[0]
    for x in m[1:]:
        if x - prev > unir + 1:
            out.append((ini, prev)); ini = x
        prev = x
    out.append((ini, prev))
    return out


def persistente(mask, m_min):
    """True solo en filas que forman parte de una racha de al menos m_min filas True."""
    if m_min <= 1:
        return mask
    s = pd.Series(mask.astype(int))
    grupo = (s != s.shift()).cumsum()
    largo = s.groupby(grupo).transform("size")
    # la alerta se emite a partir del m-ésimo metro de la racha
    pos = s.groupby(grupo).cumcount() + 1
    return (mask & (largo.to_numpy() >= m_min) & (pos.to_numpy() >= m_min))


def bandas(d):
    """Añade lo/hi por fila con la media y la sd de los últimos VENT m medidos (hasta k - H)."""
    partes = []
    for _, s in d.groupby("tramo"):
        s = s.sort_values("metro").copy()
        mu = s.y.rolling(VENT, min_periods=300).mean().shift(H)
        sd = s.y.rolling(VENT, min_periods=300).std().shift(H)
        s["mu_b"], s["sd_b"] = mu, sd
        partes.append(s)
    return pd.concat(partes).dropna(subset=["mu_b", "sd_b"])


def evaluar(d, col, k, m_min):
    res = dict(eventos=0, anticipados=0, episodios=0, falsas=0)
    antel, horas = [], 0.0
    for _, s in d.groupby("tramo"):
        metro = s.metro.to_numpy()
        lo = np.maximum(s.mu_b - k * s.sd_b, -s.t_inf).to_numpy()
        hi = np.minimum(s.mu_b + k * s.sd_b, s.t_sup).to_numpy()
        y, p = s.y.to_numpy(), s[col].to_numpy()
        fuera = (y < lo) | (y > hi)
        alerta = persistente((p < lo) | (p > hi), m_min)
        horas += (s.ts.max() - s.ts.min()).total_seconds() / 3600
        ev = [(a, b) for a, b in episodios(fuera, metro, 20) if b - a + 1 >= 3]
        res["eventos"] += len(ev)
        for a, b in ev:
            sel = (metro >= a - 20) & (metro <= b) & alerta
            if sel.any():
                ant = H - (metro[sel] - a)
                ant = ant[ant > 0]
                if len(ant):
                    res["anticipados"] += 1
                    antel.append(ant.max())
        for a, b in episodios(alerta, metro, 50):
            res["episodios"] += 1
            if not fuera[(metro >= a - 20) & (metro <= b + 20)].any():
                res["falsas"] += 1
    res["exhaustividad"] = round(res["anticipados"] / res["eventos"], 2) if res["eventos"] else np.nan
    res["falsas_por_turno_8h"] = round(res["falsas"] / horas * 8, 2) if horas else np.nan
    res["antelacion_media_m"] = round(float(np.mean(antel)), 0) if antel else np.nan
    res["horas"] = round(horas, 1)
    return res


def main():
    e = c.tramos_estables(c.cargar())
    f = c.features(e, H)
    tr = f[f.periodo == "train"]
    cols = c.columnas(f, "todo")
    oof = np.full(len(tr), np.nan)
    for a, b in GroupKFold(n_splits=5).split(tr, groups=tr.tramo):
        sub = tr.iloc[a].iloc[::3]
        mod = lgb.LGBMRegressor(**c.PARAMS).fit(sub[cols], sub.y - sub.base)
        oof[b] = tr.iloc[b].base.to_numpy() + mod.predict(tr.iloc[b][cols])
    dtr = tr[["tramo", "producto", "metro", "ts", "y", "base", "t_inf", "t_sup"]].copy()
    dtr["pred_todo"] = oof
    dtr["pred_persistencia"] = dtr.base
    dtr = bandas(dtr)
    dte = bandas(pd.read_parquet(c.SALIDA / "pred_test_H162.parquet"))

    filas = []
    for col in ["pred_todo", "pred_persistencia"]:
        rejilla = [(k, m, evaluar(dtr, col, k, m)) for k in KS for m in MS]
        validos = [x for x in rejilla if x[2]["falsas_por_turno_8h"] <= N_FALSAS]
        k, m, rtr = max(validos, key=lambda x: (x[2]["exhaustividad"], -x[2]["falsas_por_turno_8h"])) if validos \
            else min(rejilla, key=lambda x: x[2]["falsas_por_turno_8h"])
        rte = evaluar(dte, col, k, m)
        filas.append({"modelo": col.replace("pred_", ""), "k": k, "m_min": m, "conjunto": "entrenamiento (calibración)", **rtr})
        filas.append({"modelo": col.replace("pred_", ""), "k": k, "m_min": m, "conjunto": "prueba 19-23/11 (exploratorio)", **rte})
        for prod, s in dte.groupby("producto"):
            filas.append({"modelo": col.replace("pred_", ""), "k": k, "m_min": m, "conjunto": f"prueba: {prod}", **evaluar(s, col, k, m)})
    t = pd.DataFrame(filas)
    t.to_csv(c.SALIDA / "alertas_adaptativas_H162.csv", sep=";", decimal=",", index=False)
    print(t.to_string(index=False))


if __name__ == "__main__":
    main()
