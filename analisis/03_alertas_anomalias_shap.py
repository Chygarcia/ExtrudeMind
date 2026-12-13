"""OE4-OE7 a 162 m: alertas sobre una banda de alerta, detección de anomalías y SHAP.

Banda de alerta PROVISIONAL (pendiente de acordar con la planta): la mitad de la tolerancia
a cada lado del nominal, es decir [-T_inf/2, +T_sup/2] sobre la desviación de diámetro.
Se informa también de una banda alternativa para ver la sensibilidad.

Evento: metros consecutivos con la desviación medida fuera de la banda (huecos <= 20 m se
unen; eventos de al menos 3 m). Una alerta es una predicción fuera de la banda. Un evento se
considera anticipado si alguna fila del intervalo [inicio - 20, fin] recibe alerta antes de
que el D1 mida el inicio del evento (antelación = H - posición de la fila alertada).
Episodio de alerta: filas con alerta consecutivas (huecos <= 50 m se unen); es falsa alarma si
no hay ninguna fila fuera de banda en [inicio - 20, fin + 20]. Se normaliza por turno de 8 h.

Umbral calibrado: como pide la metodología, el umbral de alerta se elige con los días de
entrenamiento (predicciones fuera de muestra por GroupKFold de tramos) para no superar N falsas
alarmas por turno (N provisional = 2): la alerta salta si la predicción sale de la banda
ampliada por un factor s, y s es el menor que cumple N en entrenamiento.
"""
import lightgbm as lgb
from sklearn.model_selection import GroupKFold
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap
from sklearn.covariance import LedoitWolf
from sklearn.ensemble import IsolationForest
from sklearn.metrics import roc_auc_score

import comun as c

H = 162
BANDAS = {"mitad_tolerancia": 0.5, "tercio_tolerancia": 1 / 3}


def episodios(mask, metro, unir):
    """Intervalos [ini, fin] (en metros) de filas True, uniendo huecos <= unir."""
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


N_FALSAS = 2.0
FACTORES = [1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.8, 2.0, 2.3, 2.6, 3.0]


def evaluar_alertas(d, col_pred, frac, s_alerta=1.0):
    res = {"eventos": 0, "anticipados": 0, "antelacion_media_m": np.nan, "episodios_alerta": 0, "falsas": 0}
    antel, horas = [], 0.0
    for _, s in d.groupby("tramo"):
        s = s.sort_values("metro")
        metro = s.metro.to_numpy()
        lo, hi = -frac * s.t_inf.to_numpy(), frac * s.t_sup.to_numpy()
        fuera = (s.y.to_numpy() < lo) | (s.y.to_numpy() > hi)
        p = s[col_pred].to_numpy()
        alerta = (p < s_alerta * lo) | (p > s_alerta * hi)
        horas += (s.ts.max() - s.ts.min()).total_seconds() / 3600
        ev = [(a, b) for a, b in episodios(fuera, metro, 20) if b - a + 1 >= 3]
        res["eventos"] += len(ev)
        for a, b in ev:
            sel = (metro >= a - 20) & (metro <= b) & alerta
            # antelación de cada alerta respecto a la medida del inicio del evento por el D1
            if sel.any():
                ant = H - (metro[sel] - a)
                ant = ant[ant > 0]
                if len(ant):
                    res["anticipados"] += 1
                    antel.append(ant.max())
        for a, b in episodios(alerta, metro, 50):
            res["episodios_alerta"] += 1
            if not fuera[(metro >= a - 20) & (metro <= b + 20)].any():
                res["falsas"] += 1
    res["antelacion_media_m"] = round(float(np.mean(antel)), 0) if antel else np.nan
    res["exhaustividad"] = round(res["anticipados"] / res["eventos"], 2) if res["eventos"] else np.nan
    res["precision_episodios"] = round(1 - res["falsas"] / res["episodios_alerta"], 2) if res["episodios_alerta"] else np.nan
    res["falsas_por_turno_8h"] = round(res["falsas"] / horas * 8, 2)
    res["horas_prueba"] = round(horas, 1)
    return res


def main():
    d = pd.read_parquet(c.SALIDA / "pred_test_H162.parquet")
    filas = []
    for banda, frac in BANDAS.items():
        for k in ["pred_persistencia", "pred_solo_diam", "pred_todo"]:
            filas.append({"banda": banda, "modelo": k.replace("pred_", ""), **evaluar_alertas(d, k, frac)})
    # umbral calibrado en entrenamiento
    e0 = c.tramos_estables(c.cargar())
    f0 = c.features(e0, H)
    tr0 = f0[f0.periodo == "train"]
    cols0 = c.columnas(f0, "todo")
    oof = np.full(len(tr0), np.nan)
    for a, b in GroupKFold(n_splits=5).split(tr0, groups=tr0.tramo):
        sub = tr0.iloc[a].iloc[::3]
        mod0 = lgb.LGBMRegressor(**c.PARAMS).fit(sub[cols0], sub.y - sub.base)
        oof[b] = tr0.iloc[b].base.to_numpy() + mod0.predict(tr0.iloc[b][cols0])
    dtr = tr0[["tramo", "metro", "ts", "y", "base", "t_inf", "t_sup"]].copy()
    dtr["pred_todo"] = oof
    dtr["pred_persistencia"] = dtr.base
    for banda, frac in BANDAS.items():
        for k in ["pred_persistencia", "pred_todo"]:
            ok = [s_ for s_ in FACTORES if evaluar_alertas(dtr, k, frac, s_)["falsas_por_turno_8h"] <= N_FALSAS]
            s_sel = ok[0] if ok else FACTORES[-1]
            r_tr = evaluar_alertas(dtr, k, frac, s_sel)
            filas.append({"banda": banda, "modelo": k.replace("pred_", "") + f" (umbral calibrado, s={s_sel})",
                          **evaluar_alertas(d, k, frac, s_sel),
                          "train_exhaustividad": r_tr["exhaustividad"], "train_falsas_turno": r_tr["falsas_por_turno_8h"]})
    al = pd.DataFrame(filas)
    al.to_csv(c.SALIDA / "alertas_H162.csv", sep=";", decimal=",", index=False)
    print(al.to_string(index=False))

    # ---- anomalías: ¿predicen las variables de proceso del cabezal un evento a 162 m?
    e = c.tramos_estables(c.cargar())
    f = c.features(e, H)
    proc = [x for x in c.columnas(f, "solo_proceso") if x.endswith("@dev30") or x.endswith("@dev10")]
    tr, te = f[f.periodo == "train"], f[f.periodo == "test"]
    Xtr = tr[proc].fillna(0).to_numpy(); Xte = te[proc].fillna(0).to_numpy()
    ev_te = ((te.y < -0.5 * te.t_inf) | (te.y > 0.5 * te.t_sup)).to_numpy()
    cambio = np.abs(te.y - te.base).to_numpy()
    gran_cambio = cambio > np.quantile(np.abs(tr.y - tr.base), 0.95)
    iso = IsolationForest(n_estimators=300, random_state=0).fit(Xtr)
    s_iso = -iso.score_samples(Xte)
    lw = LedoitWolf().fit(Xtr)
    s_mah = lw.mahalanobis(Xte)
    s_regla = np.abs(te["diam@nivel_rel"].to_numpy())
    an = []
    for nombre, y in [("fuera_banda_mitad_tol", ev_te), ("cambio_grande_p95", gran_cambio)]:
        if y.sum() == 0 or y.all():
            continue
        an.append({"objetivo": nombre, "positivos": int(y.sum()), "n": len(y),
                   "AUC_isolation_forest": round(roc_auc_score(y, s_iso), 3),
                   "AUC_mahalanobis": round(roc_auc_score(y, s_mah), 3),
                   "AUC_regla_diametro": round(roc_auc_score(y, s_regla), 3)})
    an = pd.DataFrame(an)
    an.to_csv(c.SALIDA / "anomalias_H162.csv", sep=";", decimal=",", index=False)
    print(an.to_string(index=False))

    # ---- SHAP del modelo completo a 162 m (entrenado con los días de entrenamiento)
    cols = c.columnas(f, "todo")
    mod = lgb.LGBMRegressor(**c.PARAMS).fit(tr.iloc[::3][cols], (tr.y - tr.base).iloc[::3])
    muestra = te.sample(min(5000, len(te)), random_state=0)
    sv = shap.TreeExplainer(mod).shap_values(muestra[cols])
    imp = pd.Series(np.abs(sv).mean(axis=0), index=cols)
    por_var = imp.groupby(lambda s: s.split("@")[0]).sum().sort_values(ascending=False)
    total = por_var.sum()
    tabla = pd.DataFrame({"media_abs_shap_mm": por_var.round(5), "pct": (por_var / total * 100).round(1)})
    tabla.to_csv(c.SALIDA / "shap_H162_por_variable.csv", sep=";", decimal=",")
    print(tabla.head(15).to_string())
    top = por_var.head(12)[::-1]
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.barh(top.index, top.values, color="#2b6cb0")
    ax.set_xlabel("media |SHAP| (mm) sobre el cambio previsto a 162 m")
    ax.set_title("Contribución por variable (días de prueba)")
    fig.tight_layout(); fig.savefig(c.SALIDA / "shap_H162.png", dpi=130)


if __name__ == "__main__":
    main()
