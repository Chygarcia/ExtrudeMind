"""Prueba a ciegas: días nuevos (3-4/12 y 9-11/12/2026), evaluados UNA sola vez.

Reglas fijadas antes de ver el resultado (las del repositorio, sin cambios):
- Modelo: mismo código y PARAMS que 02_modelo.py, entrenado SOLO con los tramos hasta el 18/11.
- Alertas: misma función y bandas que 03; umbrales calibrados ya publicados
  (mitad: modelo s=1.0, persistencia s=1.1; tercio: modelo s=1.1, persistencia s=1.2).
- Centrado (OE8): objetivos delta* ya publicados en oe8_material_recuperable.csv (L = nominal);
  se comprueba la fracción de metros que quedaría por debajo del nominal en los días nuevos.
"""
import importlib
import sys
import numpy as np
import pandas as pd
import lightgbm as lgb
import comun as c

NUEVO = sys.argv[1]
al = importlib.import_module("03_alertas_anomalias_shap")
HORIZONTES = [40, 80, 120, 162, 200, 250]
OUT = c.SALIDA / "ciega"
OUT.mkdir(exist_ok=True)

e_old = c.tramos_estables(c.cargar())
m_new = pd.read_parquet(NUEVO)
m_new["ts"] = pd.to_datetime(m_new["timestamp_referencia"], format="mixed")
e_new = c.tramos_estables(m_new)
print("nuevos tramos estables:", e_new.tramo.nunique(), "| km:", round(len(e_new) / 1000, 1),
      "| periodo:", e_new.periodo.unique().tolist())
print((e_new.groupby("producto").size() / 1000).round(1).to_string())
faltan = [v for v in c.PROCESO if v not in m_new.columns]
print("variables de proceso ausentes en los días nuevos:", faltan)


def ajustar(f, cols):
    return lgb.LGBMRegressor(**c.PARAMS).fit(f[cols], f.y - f.base)


def predecir(mod, f, cols):
    X = f.reindex(columns=cols)          # columnas que no existan en los días nuevos -> NaN
    return f.base.to_numpy() + mod.predict(X)


filas = []
for H in HORIZONTES:
    f_old = c.features(e_old, H)
    tr = f_old[f_old.periodo == "train"].iloc[::3]
    te = c.features(e_new, H)
    y = te.y.to_numpy()
    preds = {"persistencia": te.base.to_numpy()}
    for t in ["solo_diam", "todo"]:
        cols = c.columnas(f_old, t)
        preds[t] = predecir(ajustar(tr, cols), te, cols)
    g = c.bloques(te.metro)
    fila = {"H_m": H, "km": round(len(te) / 1000, 1)}
    for k, p in preds.items():
        fila[f"MAE_{k}"] = round(c.mae(y, p), 4)
        fila[f"RMSE_{k}"] = round(float(np.sqrt(np.mean((y - p) ** 2))), 4)
    for ref in ["persistencia", "solo_diam"]:
        pt, lo, hi = c.ic_mejora(y, preds[ref], preds["todo"], g)
        fila[f"mejora_vs_{ref}_%"] = pt
        fila[f"IC95_vs_{ref}"] = f"[{lo}, {hi}]"
    filas.append(fila)
    print(fila)
    if H == 162:
        d = te[["tramo", "producto", "metro", "ts", "y", "base", "t_inf", "t_sup", "nominal"]].copy()
        for k, p in preds.items():
            d[f"pred_{k}"] = p
        d.to_parquet(OUT / "pred_ciega_H162.parquet")
        pp = []
        for prod, idx in d.groupby("producto").indices.items():
            pt, lo, hi = c.ic_mejora(y[idx], preds["solo_diam"][idx], preds["todo"][idx], g[idx])
            pt2, lo2, hi2 = c.ic_mejora(y[idx], preds["persistencia"][idx], preds["todo"][idx], g[idx])
            pp.append({"producto": prod, "km": round(len(idx) / 1000, 1),
                       "visto_en_train": prod in set(e_old[e_old.periodo == "train"].producto),
                       "MAE_persist": round(c.mae(y[idx], preds["persistencia"][idx]), 4),
                       "MAE_solo_diam": round(c.mae(y[idx], preds["solo_diam"][idx]), 4),
                       "MAE_todo": round(c.mae(y[idx], preds["todo"][idx]), 4),
                       "mejora_vs_solo_diam_%": pt, "IC95": f"[{lo}, {hi}]",
                       "mejora_vs_persist_%": pt2, "IC95_p": f"[{lo2}, {hi2}]"})
        pp = pd.DataFrame(pp)
        pp.to_csv(OUT / "ciega_H162_por_producto.csv", sep=";", decimal=",", index=False)
        print(pp.to_string(index=False))

res = pd.DataFrame(filas)
res.to_csv(OUT / "ciega_modelo.csv", sep=";", decimal=",", index=False)

# ---- alertas con las reglas publicadas
d = pd.read_parquet(OUT / "pred_ciega_H162.parquet")
fa = []
for banda, frac in al.BANDAS.items():
    for k in ["pred_persistencia", "pred_solo_diam", "pred_todo"]:
        fa.append({"banda": banda, "modelo": k[5:], **al.evaluar_alertas(d, k, frac)})
S = {("mitad_tolerancia", "pred_todo"): 1.0, ("mitad_tolerancia", "pred_persistencia"): 1.1,
     ("tercio_tolerancia", "pred_todo"): 1.1, ("tercio_tolerancia", "pred_persistencia"): 1.2}
for (banda, k), s in S.items():
    fa.append({"banda": banda, "modelo": f"{k[5:]} (umbral calibrado, s={s})",
               **al.evaluar_alertas(d, k, al.BANDAS[banda], s)})
fa = pd.DataFrame(fa)
fa["F1"] = (2 * fa.precision_episodios * fa.exhaustividad / (fa.precision_episodios + fa.exhaustividad)).round(2)
fa.to_csv(OUT / "ciega_alertas.csv", sep=";", decimal=",", index=False)
print(fa[["banda", "modelo", "eventos", "anticipados", "exhaustividad", "precision_episodios", "F1",
          "antelacion_media_m", "falsas", "falsas_por_turno_8h", "horas_prueba"]].to_string(index=False))
# falsas por producto (regla principal)
fp = []
for prod, s in d.groupby("producto"):
    r = al.evaluar_alertas(s, "pred_todo", 0.5)
    fp.append({"producto": prod, **{k: r[k] for k in ["eventos", "anticipados", "falsas", "falsas_por_turno_8h", "horas_prueba"]}})
print(pd.DataFrame(fp).to_string(index=False))

# ---- OE8: ¿se mantiene el objetivo publicado en los días nuevos?
o = pd.read_csv(c.SALIDA / "oe8_material_recuperable.csv", sep=";", decimal=",")
o = o[o.limite == "nominal"]
ch = []
for prod, s in e_new.dropna(subset=[c.OBJ]).groupby("producto"):
    for _, r in o[o.producto == prod].iterrows():
        x = s[c.OBJ]
        fila = {"producto": prod, "p_%": r.p * 100, "km_nuevos": round(len(x) / 1000, 1),
                "mu_nuevo_mm": round(x.mean(), 3), "mu_publicado_mm": r.mu_actual_mm,
                "delta_A_mm": r.delta_obj_A_mm,
                "frac_bajo_nominal_A_%": round(((x - x.mean() + r.delta_obj_A_mm) < 0).mean() * 100, 2)}
        dd = d[d.producto == prod]
        if len(dd) > 1000 and not np.isnan(r.get("delta_obj_B_mm", np.nan)):
            res_b = dd.y - dd.pred_todo
            fila["delta_B_mm"] = r.delta_obj_B_mm
            fila["frac_bajo_nominal_B_%"] = round(((res_b - res_b.mean() + r.delta_obj_B_mm) < 0).mean() * 100, 2)
        fila["frac_bajo_nominal_actual_%"] = round((x < 0).mean() * 100, 2)
        ch.append(fila)
ch = pd.DataFrame(ch)
ch.to_csv(OUT / "ciega_oe8.csv", sep=";", decimal=",", index=False)
print(ch.to_string(index=False))
