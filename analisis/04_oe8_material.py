"""OE8: diámetro objetivo por producto y material potencialmente recuperable.

Para cada producto, con los tramos estables ordenados en el tiempo, la primera mitad de sus
metros sirve de calibración y la segunda de comprobación (varios productos solo aparecen en
los días nuevos, por lo que no puede usarse la separación temporal global).

  e        fluctuación de la desviación alrededor de su media (calibración)
  q_p      percentil p de e (p = riesgo admisible de quedar por debajo de la tolerancia)
  L        límite inferior que no debe cruzarse más que un p de los metros:
           "nominal" (principal: bajar del nominal adelgaza el aislamiento, cuyo espesor
           mínimo fija la norma) o "tolerancia" (-T_inf, cota superior del ahorro)
  delta*   desviación media objetivo = L - q_p
  material π/4·((D + μ)² - (D + delta*)²) en mm² = litros por km (1 mm² x 1 km = 1 L)

Escenario A: variabilidad observada. Escenario B: la que quedaría si se corrigieran a tiempo
las desviaciones que anticipa el modelo a 162 m, representada por su error fuera de muestra.
Comprobación: en la mitad de comprobación, desplazando la distribución a la media objetivo,
la fracción de metros por debajo de L debe ser <= p.
Supone el medidor D1 bien calibrado; es un máximo teórico.
"""
import numpy as np
import pandas as pd

import comun as c

P_RIESGO = [0.001, 0.01]


def litros_km(D, mu, delta):
    return max(0.0, np.pi / 4 * ((D + mu) ** 2 - (D + delta) ** 2))


def main():
    e = c.tramos_estables(c.cargar())
    e = e[e.periodo != "fuera"]
    oof = pd.read_parquet(c.SALIDA / "pred_oof_H162.parquet")
    filas = []
    for prod, s in e.sort_values("ts").groupby("producto"):
        s = s.dropna(subset=[c.OBJ])
        if len(s) < 5000:
            continue
        D, t_inf = s.nominal.iloc[0], s.t_inf.iloc[0]
        mitad = s.ts.iloc[len(s) // 2]
        cal, chk = s[s.ts < mitad], s[s.ts >= mitad]
        mu_cal, mu_all = cal[c.OBJ].mean(), s[c.OBJ].mean()
        r = oof[(oof.producto == prod)].dropna(subset=["pred_todo_oof"])
        r_cal = (r.y - r.pred_todo_oof)[r.ts < mitad]
        r_chk = (r.y - r.pred_todo_oof)[r.ts >= mitad]
        for limite, L in [("nominal", 0.0), ("tolerancia", -t_inf)]:
          for p in P_RIESGO:
            qA = np.quantile(cal[c.OBJ] - mu_cal, p)
            dA = L - qA
            fila = {"limite": limite, "producto": prod, "nominal_mm": round(D, 2), "T_inf_mm": t_inf, "p": p,
                    "km_estable": round(len(s) / 1000, 1), "mu_actual_mm": round(mu_all, 3),
                    "delta_obj_A_mm": round(dA, 3),
                    "L_km_A": round(litros_km(D, mu_all, dA), 2),
                    "litros_A": round(litros_km(D, mu_all, dA) * len(s) / 1000, 0),
                    "chk_frac_bajo_limite_A_%": round(((chk[c.OBJ] - chk[c.OBJ].mean() + dA) < L).mean() * 100, 3)}
            if len(r_cal) > 1000 and len(r_chk) > 1000:
                qB = np.quantile(r_cal - r_cal.mean(), p)
                dB = L - qB
                fila.update({"delta_obj_B_mm": round(dB, 3),
                             "L_km_B": round(litros_km(D, mu_all, dB), 2),
                             "litros_B": round(litros_km(D, mu_all, dB) * len(s) / 1000, 0),
                             "chk_frac_bajo_limite_B_%": round(((r_chk - r_chk.mean() + dB) < L).mean() * 100, 3)})
            fila["L_km_exceso_total"] = round(litros_km(D, mu_all, 0.0), 2)
            filas.append(fila)
    t = pd.DataFrame(filas)
    t.to_csv(c.SALIDA / "oe8_material_recuperable.csv", sep=";", decimal=",", index=False)
    print(t.to_string(index=False))
    for (lim, p), s in t.groupby(["limite", "p"]):
        print(f"limite={lim} p={p}: litros A={s.litros_A.sum():.0f}  B={s.litros_B.sum():.0f}  "
              f"exceso total sobre nominal={(s.L_km_exceso_total * s.km_estable).sum():.0f} L "
              f"en {s.km_estable.sum():.0f} km")


if __name__ == "__main__":
    main()
