"""
Lista los cambios de bobina detectados en los datos capturados.

Un cambio se detecta por cualquiera de tres señales (si llegan varias en menos de
30 s cuentan como un solo cambio):
  pulso    P reset_metres_Augi pasa a 1 (puede perderse: el PLC muestrea a 1 s)
  contador el cuentametros de la impresora (metros_pixargus) cae a ~0
  memoria  metros_pixargus_memoria cambia de valor (se guarda en cada reset y se
           mantiene: no se pierde)

Uso:
    python ver_bobinas.py              # todos los datos
    python ver_bobinas.py --dias 1     # solo las últimas 24 h
"""
import argparse

import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="datos/linia_extrusio")
ap.add_argument("--dias", type=float, default=0)
ap.add_argument("--salto", type=float, default=20, help="caída mínima del contador (m)")
args = ap.parse_args()

TAGS = {"p_reset_metres_augi": "pulso", "metros_bobina_impresora": "contador",
        "metros_bobina_impresora_memoria": "memoria", "metros_metros_reales_total": "total"}
df = pd.read_parquet(args.data, columns=["timestamp", "tag", "value_num", "quality"])
df = df[df.tag.isin(TAGS) & (df.quality == "Good")].sort_values("timestamp")
if args.dias:
    df = df[df.timestamp >= df.timestamp.max() - pd.Timedelta(days=args.dias)]

ev = []
for tag, señal in TAGS.items():
    s = df[df.tag == tag].set_index("timestamp")["value_num"]
    if s.empty or señal == "total":
        continue
    if señal == "pulso":
        hits = s[(s > 0) & (s.shift(fill_value=0) <= 0)]
        ev += [(t, señal, None) for t in hits.index]
    elif señal == "contador":
        d = s.diff()
        hits = s[(d < -args.salto) & (s < args.salto)]
        ev += [(t, señal, s.shift().loc[t]) for t in hits.index]  # valor antes de caer
    else:  # memoria: cada cambio de valor (el primero leído no cuenta)
        hits = s[s.ne(s.shift()) & s.shift().notna()]
        ev += [(t, señal, v) for t, v in hits.items()]

total = df[df.tag == "metros_metros_reales_total"].set_index("timestamp")["value_num"]
print(f"Datos desde {df.timestamp.min().tz_convert('Europe/Madrid'):%d/%m %H:%M} "
      f"hasta {df.timestamp.max().tz_convert('Europe/Madrid'):%d/%m %H:%M}")
if not ev:
    print("\nNo se ha detectado ningún cambio de bobina en este periodo.")
    if "metros_bobina_impresora" in set(df.tag):
        u = df[df.tag == "metros_bobina_impresora"].iloc[-1]
        print(f"Bobina actual: {u.value_num:.1f} m (contador de impresora, "
              f"{u.timestamp.tz_convert('Europe/Madrid'):%H:%M:%S})")
    raise SystemExit

ev = pd.DataFrame(ev, columns=["t", "señal", "metros_bobina_anterior"]).sort_values("t")
# agrupar señales del mismo cambio (menos de 30 s entre ellas)
ev["cambio"] = (ev.t.diff() > pd.Timedelta(seconds=30)).cumsum()
print(f"\n{ev.cambio.nunique()} cambios de bobina detectados:\n")
print(f"{'Hora':<20}{'Metros total':>14}{'Bobina anterior (m)':>21}   Señales")
for _, g in ev.groupby("cambio"):
    t0 = g.t.min()
    m = total[:t0].iloc[-1] if len(total[:t0]) else float("nan")
    # la memoria de reset guarda el valor exacto del contador en el reset; el contador
    # puede quedarse corto si el colector estuvo desconectado justo antes
    mem = g[g.señal == "memoria"].metros_bobina_anterior.dropna()
    largo = mem if len(mem) else g.metros_bobina_anterior.dropna()
    largo = f"{largo.iloc[0]:.1f}" if len(largo) else "-"
    print(f"{t0.tz_convert('Europe/Madrid'):%d/%m %H:%M:%S}  {m:>14.1f}{largo:>21}   "
          f"{', '.join(sorted(set(g.señal)))}")
print("\nSi un cambio solo lo detecta 'memoria' o 'contador', el pulso se perdió (normal "
      "con muestreo de 1 s).")
