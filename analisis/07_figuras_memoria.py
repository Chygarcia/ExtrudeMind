"""Figuras del capítulo 5 de la memoria (etiquetas en castellano)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import comun as c

NOMBRES = {
    "dynisco_presion_ext_90_cober": "Presión extrusora 90 (cubierta)",
    "diam": "Historial del diámetro",
    "amp_ext90_cober": "Consumo extrusora 90",
    "rpm_oruga_sortida": "rpm oruga de salida",
    "display_kg_siwarex_ent": "Peso en la entrada (Siwarex)",
    "servo_ext90": "Consigna servo extrusora 90",
    "rpm_ext120": "rpm extrusora 120",
    "dynisco_presion_ext_120_aill": "Presión extrusora 120 (aislamiento)",
    "servo_ext120": "Consigna servo extrusora 120",
    "amp_oruga_salida": "Consumo oruga de salida",
    "amp_ext120_aill": "Consumo extrusora 120",
    "temperatura_masa_ext90_cober": "Temperatura de masa extrusora 90",
    "pv_extrusora_90_zona3": "Temperatura zona 3 extrusora 90",
    "speed_feedback_ext120": "Velocidad real extrusora 120",
    "pv_extrusora_90_zona1": "Temperatura zona 1 extrusora 90",
}

# Figura: ejemplo de predicción a 162 m en un tramo de prueba
d = pd.read_parquet(c.SALIDA / "pred_test_H162.parquet")
tr = d.groupby("tramo").size().idxmax()
s = d[d.tramo == tr].sort_values("metro").reset_index(drop=True)
ventana = 4000
var = s.y.rolling(ventana).std()
fin = int(var.idxmax()); ini = fin - ventana + 1
w = s.iloc[ini:fin + 1]
x = (w.metro - w.metro.iloc[0]) / 1000
fig, ax = plt.subplots(figsize=(8, 3.8))
ax.plot(x, w.y, color="#4a5568", lw=0.8, label="Desviación medida por el D1")
ax.plot(x, w.pred_persistencia, color="#c05621", lw=1.0, alpha=0.8, label="Persistencia (lo que hoy se sabe)")
ax.plot(x, w.pred_todo, color="#2b6cb0", lw=1.2, label="Modelo (162 m antes)")
ax.set_xlabel("km de cable dentro del tramo")
ax.set_ylabel("desviación respecto al nominal (mm)")
ax.legend(fontsize=8, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3, frameon=False)
fig.tight_layout(); fig.savefig(c.SALIDA / "fig_ejemplo_prediccion.png", dpi=200)

# Figura: SHAP por variable física
sh = pd.read_csv(c.SALIDA / "shap_H162_por_variable.csv", sep=";", decimal=",", index_col=0)
top = sh.head(12).iloc[::-1]
etiquetas = [NOMBRES.get(i, i) for i in top.index]
fig, ax = plt.subplots(figsize=(8, 4.4))
ax.barh(etiquetas, top.pct, color="#2b6cb0")
for i, v in enumerate(top.pct):
    ax.text(v + 0.3, i, f"{v:.1f} %".replace(".", ","), va="center", fontsize=8)
ax.set_xlabel("contribución media a la predicción a 162 m (% del total de |SHAP|)")
ax.set_xlim(0, top.pct.max() * 1.2)
fig.tight_layout(); fig.savefig(c.SALIDA / "fig_shap.png", dpi=200)

# Figura de la mejora según el horizonte, a mayor resolución
r = pd.read_csv(c.SALIDA / "modelo_anticipacion.csv", sep=";", decimal=",")
fig, ax = plt.subplots(figsize=(8, 4))
for ref, color, et in [("persistencia", "#c05621", "frente a persistencia"),
                       ("solo_diam", "#2b6cb0", "frente a modelo solo con el diámetro")]:
    ic = r[f"IC95_vs_{ref}"].str.strip("[]").str.split(",", expand=True).astype(float)
    ax.plot(r.H_m, r[f"mejora_vs_{ref}_%"], "o-", color=color, label=et)
    ax.fill_between(r.H_m, ic[0], ic[1], color=color, alpha=0.15)
ax.axvline(162, color="k", ls="--", lw=1)
ax.text(166, 22, "cabezal → medidor\n(162 m)", fontsize=8)
ax.axhline(0, color="grey", lw=0.8)
ax.set_xlabel("horizonte de anticipación H (m)")
ax.set_ylabel("mejora del error absoluto medio (%)")
ax.legend(fontsize=8, loc="lower left")
fig.tight_layout(); fig.savefig(c.SALIDA / "fig_mejora_horizonte.png", dpi=200)
print("tramo ejemplo:", tr, w.producto.iloc[0], "km", round(len(w) / 1000, 1),
      "MAE modelo", round(c.mae(w.y, w.pred_todo), 4), "persist", round(c.mae(w.y, w.pred_persistencia), 4))
