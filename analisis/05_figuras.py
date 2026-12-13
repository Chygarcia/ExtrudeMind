"""Figura de la mejora del modelo según el horizonte H (días de prueba, IC 95 %)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import comun as c

r = pd.read_csv(c.SALIDA / "modelo_anticipacion.csv", sep=";", decimal=",")
fig, ax = plt.subplots(figsize=(7.5, 4.2))
for ref, color, etiqueta in [("persistencia", "#2b6cb0", "frente a persistencia"),
                             ("solo_diam", "#c05621", "frente a modelo solo diámetro")]:
    ic = r[f"IC95_vs_{ref}"].str.strip("[]").str.split(",", expand=True).astype(float)
    y = r[f"mejora_vs_{ref}_%"]
    ax.plot(r.H_m, y, "o-", color=color, label=etiqueta)
    ax.fill_between(r.H_m, ic[0], ic[1], color=color, alpha=0.15)
ax.axvline(162, color="k", ls="--", lw=1)
ax.text(165, ax.get_ylim()[1] * 0.9, "cabezal → D1 (162 m)", fontsize=8)
ax.axhline(0, color="grey", lw=0.8)
ax.set_xlabel("horizonte de anticipación H (m)")
ax.set_ylabel("mejora del MAE (%)")
ax.set_title("Modelo con variables de proceso: mejora en días no vistos (19-23/11)")
ax.legend(fontsize=8)
fig.tight_layout()
fig.savefig(c.SALIDA / "mejora_vs_horizonte.png", dpi=130)
print("ok")
