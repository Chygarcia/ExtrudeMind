"""OE5/OE7: anticipación de la desviación de diámetro sobre el dataset final.

Para cada horizonte H se comparan, en los días de prueba (19-23/11), cuatro predictores de la
desviación que medirá el D1 en la fila k con el último dato del D1 en k - H:
  persistencia   media de los últimos 30 m medidos
  solo_diam      LightGBM con el historial del diámetro
  solo_proceso   LightGBM con las variables de proceso (más la persistencia como base)
  todo           LightGBM con diámetro y proceso
Los LightGBM predicen el cambio respecto a la persistencia. Hiperparámetros fijos (no se
ajustan mirando la prueba). Además: validación dejando fuera cada producto, y predicciones
fuera de muestra (GroupKFold por tramo) a 162 m para el cálculo de OE8.
"""
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

import comun as c

HORIZONTES = [40, 80, 120, 162, 200, 250]
TIPOS = ["solo_diam", "solo_proceso", "todo"]


def ajustar(f, cols):
    return lgb.LGBMRegressor(**c.PARAMS).fit(f[cols], f.y - f.base)


def predecir(mod, f, cols):
    return f.base.to_numpy() + mod.predict(f[cols])


def main():
    e = c.tramos_estables(c.cargar())
    print("tramos:", e.groupby("periodo").tramo.nunique().to_dict(),
          "| km:", (e.groupby("periodo").size() / 1000).round(1).to_dict())
    filas, lopo = [], []
    for H in HORIZONTES:
        f = c.features(e, H)
        tr = f[f.periodo == "train"].iloc[::3]          # 1 de cada 3 m: menos filas casi iguales
        te = f[f.periodo == "test"]
        preds = {"persistencia": te.base.to_numpy()}
        for t in TIPOS:
            cols = c.columnas(f, t)
            preds[t] = predecir(ajustar(tr, cols), te, cols)
        g = c.bloques(te.metro)
        y = te.y.to_numpy()
        fila = {"H_m": H, "n_test": len(te), "km_test": round(len(te) / 1000, 1)}
        for k, p in preds.items():
            fila[f"MAE_{k}"] = round(c.mae(y, p), 4)
        for ref in ["persistencia", "solo_diam"]:
            pt, lo, hi = c.ic_mejora(y, preds[ref], preds["todo"], g)
            fila[f"mejora_vs_{ref}_%"] = pt
            fila[f"IC95_vs_{ref}"] = f"[{lo}, {hi}]"
        filas.append(fila)
        print(fila)

        if H == 162:
            # guardar predicciones de prueba para alertas y anomalías
            out = te[["tramo", "producto", "metro", "ts", "y", "base", "t_inf", "t_sup", "nominal"]].copy()
            for k, p in preds.items():
                out[f"pred_{k}"] = p
            out.to_parquet(c.SALIDA / "pred_test_H162.parquet")
            # por producto en prueba
            por_prod = []
            for prod, idx in te.groupby("producto").indices.items():
                yy = y[idx]
                pt, lo, hi = c.ic_mejora(yy, preds["solo_diam"][idx], preds["todo"][idx], g[idx])
                por_prod.append({"producto": prod, "km": round(len(idx) / 1000, 1),
                                 "MAE_persistencia": round(c.mae(yy, preds["persistencia"][idx]), 4),
                                 "MAE_solo_diam": round(c.mae(yy, preds["solo_diam"][idx]), 4),
                                 "MAE_todo": round(c.mae(yy, preds["todo"][idx]), 4),
                                 "mejora_vs_solo_diam_%": pt, "IC95": f"[{lo}, {hi}]"})
            pd.DataFrame(por_prod).to_csv(c.SALIDA / "modelo_H162_por_producto.csv", sep=";", decimal=",", index=False)

            # producto fuera (todas las fechas)
            fa = f[f.periodo != "fuera"]
            for prod in fa.producto.unique():
                trn = fa[fa.producto != prod].iloc[::3]
                tst = fa[fa.producto == prod]
                yy = tst.y.to_numpy()
                p_d = predecir(ajustar(trn, c.columnas(f, "solo_diam")), tst, c.columnas(f, "solo_diam"))
                p_t = predecir(ajustar(trn, c.columnas(f, "todo")), tst, c.columnas(f, "todo"))
                pt, lo, hi = c.ic_mejora(yy, p_d, p_t, c.bloques(tst.metro))
                pt2, lo2, hi2 = c.ic_mejora(yy, tst.base.to_numpy(), p_t, c.bloques(tst.metro))
                lopo.append({"producto_fuera": prod, "km": round(len(tst) / 1000, 1),
                             "mejora_vs_persistencia_%": pt2, "IC95_persist": f"[{lo2}, {hi2}]",
                             "mejora_vs_solo_diam_%": pt, "IC95_solo_diam": f"[{lo}, {hi}]"})
            pd.DataFrame(lopo).to_csv(c.SALIDA / "modelo_H162_producto_fuera.csv", sep=";", decimal=",", index=False)

            # predicciones fuera de muestra en todos los tramos (para OE8, escenario con anticipación)
            cols = c.columnas(f, "todo")
            oof = np.full(len(fa), np.nan)
            for a, b in GroupKFold(n_splits=5).split(fa, groups=fa.tramo):
                mod = ajustar(fa.iloc[a].iloc[::3], cols)
                oof[b] = predecir(mod, fa.iloc[b], cols)
            o = fa[["tramo", "producto", "periodo", "metro", "ts", "y", "base", "t_inf", "nominal"]].copy()
            o["pred_todo_oof"] = oof
            o.to_parquet(c.SALIDA / "pred_oof_H162.parquet")

    res = pd.DataFrame(filas)
    res.to_csv(c.SALIDA / "modelo_anticipacion.csv", sep=";", decimal=",", index=False)
    print(res.to_string(index=False))
    print(pd.DataFrame(lopo).to_string(index=False))


if __name__ == "__main__":
    main()
