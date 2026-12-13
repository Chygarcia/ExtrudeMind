"""
Convierte los datos capturados (formato largo) en tablas listas para análisis/ML.

Vista por TIEMPO (siempre): una fila por intervalo, una columna por variable, más
    metro         metros de línea acumulados (sin saltos aunque se resetee el total)
    bobina        nº de bobina (sube con cada pulso de P reset_metres_Augi)
    metro_bobina  metros desde el inicio de la bobina

Vista por METRO (--por-metro N): una fila cada N metros de cable. Cada variable se
desplaza según la posición de su sensor (posiciones.yaml), de forma que en una fila
queda todo lo que le pasó a ese metro de cable a lo largo de la línea.

Uso:
    python preparar_dataset.py --freq 1s --out dataset.parquet
    python preparar_dataset.py --por-metro 1 --out dataset_metros.csv
"""
import argparse
import re

import numpy as np
import pandas as pd
import yaml

import alarmas

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="./datos")
ap.add_argument("--freq", default="1s", help="Resolución temporal: 1s, 10s, 1min...")
ap.add_argument("--out", default="dataset.parquet")
ap.add_argument("--por-metro", type=float, default=0,
                help="Genera la vista por metro con filas cada N metros (0 = vista por tiempo)")
ap.add_argument("--posiciones", default="posiciones.yaml")
ap.add_argument("--alarmas", default="HMIAlarms.xlsx", help="Exportación de avisos HMI de TIA Portal")
ap.add_argument("--eventos", default="alarmas_eventos.csv", help="Tabla de eventos de avisos")
ap.add_argument("--bobinas", default="resumen_bobinas.csv", help="Resumen por bobina (con --por-metro)")
ap.add_argument("--tag-metros", default="metros_metros_reales_total")
ap.add_argument("--tag-reset", default="p_reset_metres_augi")
ap.add_argument("--tag-impresora", default="metros_bobina_impresora",
                help="Contador de metros de bobina de la impresora (respaldo del pulso)")
ap.add_argument("--tag-memoria", default="metros_bobina_impresora_memoria",
                help="Valor del contador de impresora guardado en el último reset")
ap.add_argument("--salto-impresora", type=float, default=20,
                help="Caída mínima (m) del contador de impresora para contar cambio de bobina")
ap.add_argument("--salto-reset", type=float, default=100,
                help="Caída mínima (m) del total para considerarla un reset del contador")
ap.add_argument("--hueco-min", type=float, default=15,
                help="Segundos seguidos casi sin muestras para considerarlo hueco de captura")
ap.add_argument("--eliminadas", default="variables_eliminadas.csv",
                help="Lista de variables quitadas por no aportar información")
ap.add_argument("--conservar-todo", action="store_true",
                help="No quitar variables constantes, obsoletas ni sin sentido")
ap.add_argument("--config", default="inventario/config_proceso.yaml",
                help="Variables en captura (las demás son de configuraciones antiguas)")
args = ap.parse_args()

# Columnas que conservan valor dentro de un hueco de captura (lo demás queda vacío)
NO_VACIAR = {"metro", "bobina", "metro_bobina", "bobina_incompleta", "producto", "hueco",
             "estado_linea"}
# Etiquetas de calidad: se conservan aunque sean constantes (cero fallos es información)
PROTEGIDAS = NO_VACIAR | {"fallos_spark_tester_sort", "fallos_spark_tester_sort_inc",
                          "bit_augi_fallo_spark_tester_sortida", "n_alarmas", "alarmas_activas"}
METROS_CAMBIO, METROS_ARRANQUE, FRAC_VEL = 1000, 300, 0.7


def huecos(df, indice):
    """0/1 por fila: 1 = hueco de captura (el PLC manda ~35 muestras/s; hueco = menos de 20
    en 10 s; silencios de --hueco-min s o más). Se añaden 10 s tras cada hueco: al reconectar, los
    valores llegan poco a poco y con la hora antigua de su último cambio."""
    n = df["timestamp"].dt.floor("1s").value_counts().sort_index()
    n = n.reindex(pd.date_range(n.index.min(), n.index.max(), freq="1s"), fill_value=0)
    b = n.rolling(10, center=True, min_periods=1).sum() < 20
    g = (b != b.shift()).cumsum()
    # la ventana de 10 s acorta cada silencio ~9 s: se compensa en duración y en el inicio
    b &= b.groupby(g).transform("size") + 9 >= args.hueco_min
    b = b.astype(float)
    b = b.rolling(11, min_periods=1).max()                # 10 s después
    b = b[::-1].rolling(6, min_periods=1).max()[::-1]     # 5 s antes
    h = b.resample(args.freq).max().reindex(indice).fillna(0.0)
    k = h.eq(1) & h.shift().ne(1)
    print(f"Huecos de captura: {int(k.sum())}, "
          f"{h.sum() * pd.Timedelta(args.freq).total_seconds() / 3600:.1f} h en total.")
    return h


def vista_tiempo(df):

    # Numéricas: último valor por intervalo y relleno hacia delante
    # (OPC UA solo envía cambios, así que el valor se mantiene hasta el siguiente)
    num = (df.dropna(subset=["value_num"])
             .pivot_table(index="timestamp", columns="tag", values="value_num", aggfunc="last")
             .resample(args.freq).last().ffill())

    # Pulso de reset: se marca el intervalo si hubo flanco de subida dentro de él,
    # aunque el pulso dure menos que el intervalo
    if args.tag_reset in df["tag"].unique():
        r = df[df["tag"] == args.tag_reset].set_index("timestamp")["value_num"].sort_index()
        flancos = r[(r > 0) & (r.shift(fill_value=0) <= 0)]
        num[args.tag_reset] = 0.0
        if len(flancos):
            hits = flancos.resample(args.freq).size()
            num.loc[hits[hits > 0].index.intersection(num.index), args.tag_reset] = 1.0

    # Texto (recetas, estados textuales...)
    txt = df[df["value_num"].isna()]
    if not txt.empty:
        txt = (txt.pivot_table(index="timestamp", columns="tag", values="value_str", aggfunc="last")
                  .resample(args.freq).last().ffill())
        num = num.join(txt, how="outer")
    num = num.ffill()
    num["hueco"] = huecos(df, num.index)
    return añadir_estado(añadir_metros(derivadas(num)))


# Contadores acumulados: al modelo le sirve el incremento (defectos nuevos), no el total
CONTADORES = ["d1_lumpcount", "d1_neckcount", "diametros_reales_bultos_medidor",
              "bultos_medidor_actual", "fallos_spark_tester_ent", "fallos_spark_tester_sort"]
# Contadores de 16 bits del D1 (vuelven a ~0 al pasar de 65535) y cuántos de ellos pueden
# dar la vuelta en un mismo intervalo: bultos_medidor es la SUMA de lumps y necks, así que
# baja 65536 cuando la da uno de los dos y 131072 si la dan ambos
VUELTAS_16B = {"d1_lumpcount": 1, "d1_neckcount": 1, "diametros_reales_bultos_medidor": 2}
MAX_INC_S = 4000   # incremento máximo creíble por segundo (máximo observado: 3541)


def incremento(v, vueltas=0, seg=1.0):
    """Incremento de un contador. Si baja: vuelta de 16 bits (se suman los 65536 perdidos)
    cuando el incremento resultante es creíble; si no, o si baja justo a 0, es un reset y
    cuenta desde 0."""
    d = v.diff()
    inc = d.where(d >= 0, v)
    tope = min(MAX_INC_S * seg, 16384)
    for k in range(1, vueltas + 1):
        real = d + 65536 * k
        inc = inc.mask((d < 0) & (v > 0) & (real >= 0) & (real <= tope), real)
    primero = v.first_valid_index()
    if primero is not None:
        inc[primero] = 0  # el total inicial no son defectos nuevos
    return inc.where(v.notna(), 0).fillna(0)


def derivadas(t):
    # D1_XDiam/YDiam: float32 en metros guardado como entero -> mm
    for c in ("d1_xdiam", "d1_ydiam"):
        if c in t:
            v = t[c].fillna(0).astype("int64").astype(np.int32).to_numpy().view(np.float32)
            t[c + "_mm"] = np.where(t[c].notna(), v * 1000.0, np.nan).round(4)
    if {"d1_xdiam_mm", "d1_ydiam_mm"} <= set(t.columns):
        t["ovalidad_mm"] = (t["d1_xdiam_mm"] - t["d1_ydiam_mm"]).abs().round(4)
    # Incrementos de contadores (resets y vueltas de 16 bits incluidos)
    seg = pd.Timedelta(args.freq).total_seconds()
    for c in CONTADORES:
        if c in t:
            t[c + "_inc"] = incremento(t[c].astype(float), VUELTAS_16B.get(c, 0), seg)
    # Producto: hasta tener la receta/orden, nominal + tolerancias lo identifican
    p = ["diametros_nominales_diametro_nominal_salida", "diametros_nominales_tolerancia_salida",
         "diametros_nominales_tolerancia_salida_2"]
    if all(c in t for c in p):
        t["producto"] = [f"D{n:.2f} +{a:g}/-{b:g}" if pd.notna(n) else None
                         for n, a, b in zip(t[p[0]], t[p[1]], t[p[2]])]
        # Diámetro frente a nominal. Diametro_Cabezal = media de D1 X/Y (comprobado);
        # si no está, se usa la media de X e Y decodificados
        if "diametros_reales_diametro_cabezal" in t:
            medido = t["diametros_reales_diametro_cabezal"]
        elif {"d1_xdiam_mm", "d1_ydiam_mm"} <= set(t.columns):
            medido = (t["d1_xdiam_mm"] + t["d1_ydiam_mm"]) / 2
        else:
            medido = None
        if medido is not None:
            nom = t[p[0]].where(t[p[0]] > 0)
            dev = (medido - nom).where(medido > 0)
            t["desviacion_diametro_mm"] = dev.round(4)
            # tolerancia "-" viene en positivo (0,5 = 0,5 mm por debajo)
            fuera = (dev > t[p[1]]) | (dev < -t[p[2]].abs())
            t["fuera_tolerancia"] = fuera.astype(float).where(dev.notna())
    return t


def resumen_bobinas(m):
    """Una fila por bobina a partir de la vista por metro (defectos ya en su metro)."""
    if "bobina" not in m:
        return None
    incs = [c for c in m.columns if c.endswith("_inc")]
    cols_al = [c for c in m.columns if re.match(r"al\d{3}_", c)]
    g = m.groupby("bobina")
    r = pd.DataFrame({
        "inicio": g["timestamp_referencia"].min(),
        "fin": g["timestamp_referencia"].max(),
        "metros": g["metro_bobina"].max().round(1),
    })
    if "producto" in m:
        r["producto"] = g["producto"].agg(lambda s: s.mode().iat[0] if s.notna().any() else None)
    for c in ("d1_xdiam_mm", "d1_ydiam_mm", "ovalidad_mm", "diametros_reales_diametro_cabezal",
              "desviacion_diametro_mm"):
        if c in m:
            r[c + "_media"] = g[c].mean().round(4)
    if "fuera_tolerancia" in m:
        r["metros_fuera_tolerancia"] = g["fuera_tolerancia"].sum()
        r["pct_fuera_tolerancia"] = (100 * g["fuera_tolerancia"].mean()).round(2)
    if "hueco" in m:  # fiabilidad de la bobina
        r["bobina_incompleta"] = (g["bobina_incompleta"].mean() > 0.5).astype(int)
        r["metros_sin_datos"] = g["hueco"].sum()
        r["pct_sin_datos"] = (100 * g["hueco"].mean()).round(1)
        r["pct_estable"] = (100 * m["estado_linea"].eq("estable").groupby(m["bobina"]).mean()).round(1)
    km = (r["metros"] / 1000).where(r["metros"] > 0)
    for c in incs:
        r[c.replace("_inc", "")] = g[c].sum()
        r[c.replace("_inc", "_por_km")] = (r[c.replace("_inc", "")] / km).round(2)
    for c in cols_al:  # metros de cable afectados por cada aviso
        r["m_" + c] = g[c].sum()
    return r


def añadir_alarmas(t, df):
    """Columnas de avisos HMI y tabla de eventos (si existe HMIAlarms.xlsx)."""
    cat = alarmas.cargar(args.alarmas)
    if cat is None:
        print(f"AVISO: no existe {args.alarmas}; no se decodifican avisos.")
        return t, None
    ev = alarmas.eventos(df, cat)
    t = alarmas.columnas(t, cat, ev)
    if len(ev) and "metro" in t:
        # metro del cuentametros cuando saltó el aviso y metro de cable afectado
        # (desplazado según la posición del sensor en posiciones.yaml)
        idx = t.index.searchsorted(ev["inicio"].dt.floor(args.freq), side="right") - 1
        ev["metro_cuentametros"] = t["metro"].to_numpy()[idx.clip(0)]
        # posición puntual del aviso; si está en un tramo o sin alinear, no se desplaza
        off = {k: (v if isinstance(v, float) else np.nan)
               for k, v in offsets(ev["col_alarma"].unique()).items()}
        ev["posicion_m"] = ev["col_alarma"].map(off)
        ev["metro_cable"] = ev["metro_cuentametros"] - ev["posicion_m"]
        pos = t["metro"].searchsorted(ev["metro_cable"])
        ok = pos < len(t)
        ev["bobina"] = np.where(ok, t["bobina"].to_numpy()[pos.clip(0, len(t) - 1)], np.nan)
        ev["metro_bobina"] = np.where(
            ok, ev["metro_cable"] - (t["metro"] - t["metro_bobina"]).to_numpy()[pos.clip(0, len(t) - 1)],
            np.nan)
    print(f"Avisos HMI: {len(cat)} configurados, {len(ev)} eventos en el periodo, "
          f"{ev['col_alarma'].nunique() if len(ev) else 0} avisos distintos.")
    return t, ev


def añadir_metros(t):
    if args.tag_metros not in t:
        print(f"AVISO: no está {args.tag_metros}; no se añaden columnas de metro.")
        return t
    # En los huecos de captura se interpola por tiempo: con ffill el contador "salta"
    # al volver los datos y parecería que el cable pasó de golpe
    hueco = t["hueco"] > 0
    medido = t[args.tag_metros].astype(float).where(~hueco)
    total = medido.interpolate(method="time", limit_area="inside").ffill().bfill()
    # si el total se reseteó dentro del hueco no se puede interpolar
    con_reset = hueco & (medido.bfill() < medido.ffill() - args.salto_reset)
    total = total.where(~con_reset, medido.ffill())
    # El total se resetea (aprox. semanal): se suman los saltos para que sea continuo
    paso = total.diff().fillna(0)
    reset = paso < -args.salto_reset
    paso[reset] = total[reset]  # tras el reset el contador arranca de ~0
    paso = paso.clip(lower=0)   # pequeñas correcciones negativas no restan metros
    metro = paso.cumsum()
    if reset.any():
        print(f"Detectados {int(reset.sum())} resets del total de metros (corregidos).")

    # Cambio de bobina = pulso de reset O el cuentametros de la impresora vuelve a ~0.
    # El pulso solo no es fiable: el PLC muestrea a 1 s y un pulso más corto se pierde.
    pulso = ((t[args.tag_reset].fillna(0) > 0) & ~hueco) if args.tag_reset in t \
        else pd.Series(False, index=t.index)
    if args.tag_impresora in t:
        imp = t[args.tag_impresora].astype(float).where(~hueco).ffill()
        caida = (imp.diff() < -args.salto_impresora) & (imp < args.salto_impresora)
    else:
        caida = pd.Series(False, index=t.index)
    # memoria: guarda el contador en cada reset y lo mantiene -> cada cambio = un reset
    if args.tag_memoria in t:
        mem = t[args.tag_memoria].astype(float).where(~hueco)
        primero = mem.first_valid_index()
        memoria = mem.ne(mem.ffill().shift()) & mem.notna()
        if primero is not None:
            memoria[primero] = False  # el primer valor leído no es un cambio
    else:
        memoria = pd.Series(False, index=t.index)
    # un mismo cambio puede verse por varias vías con unos segundos de diferencia
    cambio = (pulso | caida | memoria)
    cambio = cambio & ~cambio.shift(fill_value=False).rolling(30, min_periods=1).max().astype(bool)
    cambio, sin_resolver = cambios_en_huecos(t, hueco, metro, cambio)
    bobina = cambio.cumsum().astype(int)
    # longitud desconocida: primera y última (cortadas) y las de cambios sin resolver
    incompletas = {bobina.iloc[0], bobina.iloc[-1]} | {bobina.iloc[i] for i in sin_resolver}
    if args.tag_impresora in t:  # antes de capturar el contador de impresora no es fiable
        primero = t[args.tag_impresora].first_valid_index()
        if primero is not None:
            incompletas |= set(bobina[:primero].unique())
    metro_bobina = metro - metro.groupby(bobina).transform("first")
    out = t.copy()
    out["bobina_incompleta"] = bobina.isin(incompletas).astype(float)
    out.insert(0, "metro_bobina", metro_bobina.round(2))
    out.insert(0, "bobina", bobina)
    out.insert(0, "metro", metro.round(2))
    print(f"Cambios de bobina: {int(cambio.sum())} (señales: pulso de reset {int(pulso.sum())}, "
          f"contador de impresora a 0 {int(caida.sum())}, memoria de reset {int(memoria.sum())})")
    return out


def cambios_en_huecos(t, hueco, metro, cambio):
    """Cambios de bobina ocurridos DENTRO de un hueco de captura.
    Si el contador de impresora no avanzó lo mismo que la línea, hubo cambio:
      - la bobina en curso empezó en  metro_al_volver - contador_al_volver  (exacto)
      - si la memoria (longitud de la última bobina) cuadra con la anterior, hubo UNO solo y
        todo queda resuelto; si no, hubo varios: el tramo intermedio va como bobina aparte y,
        junto con la anterior, se marca bobina_incompleta.
    Devuelve los cambios corregidos y las filas de bobinas de longitud desconocida."""
    cambio = cambio.copy()
    sin_resolver = []
    if args.tag_impresora not in t:
        return cambio, sin_resolver
    h = hueco.to_numpy()
    imp = t[args.tag_impresora].astype(float).to_numpy()
    mem = t[args.tag_memoria].astype(float).to_numpy() if args.tag_memoria in t else None
    m = metro.to_numpy()
    c = cambio.to_numpy().copy()
    ini = np.flatnonzero(h & ~np.r_[False, h[:-1]])
    fin = np.flatnonzero(h & ~np.r_[h[1:], False])
    for a, b in zip(ini, fin):
        if a == 0 or b + 1 >= len(h):
            continue
        i0, i1 = a - 1, b + 1
        avance, di = m[i1] - m[i0], imp[i1] - imp[i0]
        if np.isnan(di):
            continue  # aún no se capturaba el contador de impresora: no se puede saber
        # señales propias del hueco o de los 2 s siguientes: las sustituye este cálculo
        c[a:min(i1 + 3, len(c))] = False
        if abs(di - avance) <= 20 + 0.01 * avance:
            continue  # misma bobina: el contador siguió subiendo con la línea
        ultimo = int(np.clip(np.searchsorted(m, m[i1] - imp[i1]), a, i1))
        c[ultimo] = True
        anterior = imp[i0] + avance - imp[i1]
        if mem is not None and abs(mem[i1] - anterior) <= 20 + 0.01 * avance:
            print(f"  hueco {t.index[a]:%d/%m %H:%M} UTC: 1 cambio de bobina recuperado "
                  f"(anterior {anterior:.0f} m)")
            continue
        if ultimo > a:
            c[a] = True
            sin_resolver.append(a)
        sin_resolver.append(i0)
        print(f"  hueco {t.index[a]:%d/%m %H:%M} UTC: varios cambios sin resolver "
              f"({avance:.0f} m de cable)")
    return pd.Series(c, index=cambio.index), sin_resolver


def añadir_estado(t):
    """estado_linea: hueco / parada / cambio_producto / transitorio / estable.
    La velocidad sale del cuentametros (linea_en_marcha vale 1 con la línea parada)."""
    if "metro" not in t:
        return t
    n = max(int(round(60 / pd.Timedelta(args.freq).total_seconds())), 1)
    v = t["metro"].diff(n)  # metros en 60 s = m/min
    t["vel_real_m_min"] = v.round(2)
    nom = t.get("diametros_nominales_diametro_nominal_salida", pd.Series(0.0, index=t.index)).round(2)
    h = t["hueco"] > 0
    parada = v <= 0.5
    mediana = v[~h & (v > 3)].groupby(nom[~h & (v > 3)]).median()
    cambio = nom.ne(nom.shift()) & nom.shift().notna()
    desde = lambda b: t["metro"] - t["metro"].where(b).ffill()
    e = pd.Series("estable", index=t.index)
    e[(v < FRAC_VEL * nom.map(mediana)) | v.isna() | (desde(parada) < METROS_ARRANQUE)] = "transitorio"
    e[desde(cambio) < METROS_CAMBIO] = "cambio_producto"
    e[parada] = "parada"
    e[h] = "hueco"
    t["estado_linea"] = e
    print("Estado de línea (h):", (e.value_counts() / (60 * n)).round(1).to_dict())
    return t


def vaciar_huecos(t):
    """En un hueco no hay datos: las medidas quedan vacías en lugar de repetir el último
    valor. Los incrementos de contadores ocurridos en el hueco quedan en sus filas."""
    h = t["hueco"] > 0
    for c in t.columns:
        if c in NO_VACIAR or c.endswith("_inc"):
            continue
        t[c] = t[c].where(~h)
    return t


def limpiar(t):
    """Quita variables sin información y deja la lista en --eliminadas."""
    try:
        activas = {n["name"] for n in yaml.safe_load(open(args.config, encoding="utf-8"))["nodes"]}
    except FileNotFoundError:
        activas = None
    tags = set(datos["tag"].unique())
    filas = []
    for c in t.columns:
        if c in PROTEGIDAS:
            continue
        if activas and c in tags and c not in activas:
            filas.append((c, "obsoleta: ya no se captura", ""))
        elif c in ("d1_xdiam", "d1_ydiam"):
            filas.append((c, f"en bruto: usar {c}_mm", ""))
        elif pd.api.types.is_numeric_dtype(t[c]):
            v = t[c].dropna()
            if v.nunique() <= 1:
                filas.append((c, "constante", v.iloc[0] if len(v) else "vacía"))
            elif v.abs().max() < 1e-30:
                filas.append((c, "sin sentido: tipo mal interpretado", v.iloc[0]))
    pd.DataFrame(filas, columns=["variable", "motivo", "valor"]).to_csv(
        args.eliminadas, sep=";", decimal=",", encoding="utf-8-sig", index=False)
    print(f"Variables eliminadas: {len(filas)} -> {args.eliminadas}")
    return t.drop(columns=[f[0] for f in filas])


def offsets(columnas):
    try:
        pos = yaml.safe_load(open(args.posiciones, encoding="utf-8")).get("posiciones", [])
    except FileNotFoundError:
        print(f"AVISO: no existe {args.posiciones}; todas las variables a 0 m.")
        pos = []
    """Por columna: un número (posición puntual), None (sin alinear) o
    ("tramo", entrada, salida, columna_residencia)."""
    res = {}
    for c in columnas:
        p = next((p for p in pos if re.search(p["patron"], c, re.I)), None)
        if p is None:
            res[c] = 0.0
        elif p.get("tramo"):
            a, b = sorted(float(x) for x in p["tramo"])
            res[c] = ("tramo", a, b, p.get("columna_residencia", "tiempo_residencia_s"))
        elif p.get("metros") is None:
            res[c] = None
        else:
            res[c] = float(p["metros"])
    return res


def media_en_tramo(t, cols, entrada, salida, grid):
    """Media de cada columna mientras cada metro de cable estuvo entre entrada y salida
    (metros antes del cuentametros, negativos) y segundos de residencia."""
    m = t["metro"].to_numpy()
    seg = pd.Timedelta(args.freq).total_seconds()
    # el metro g del cuentametros está en la posición d cuando el contador marca g + d
    i0 = np.searchsorted(m, grid + entrada, side="left")
    i1 = np.searchsorted(m, grid + salida, side="right")
    ok = (i0 > 0) & (i1 < len(m)) & (i1 > i0)
    out = {}
    for c in cols:
        v = pd.to_numeric(t[c], errors="coerce").to_numpy(dtype=float)
        val = np.nan_to_num(v)
        cs = np.concatenate([[0], np.cumsum(val)])
        cn = np.concatenate([[0], np.cumsum(~np.isnan(v))])
        n = cn[i1] - cn[i0]
        with np.errstate(invalid="ignore", divide="ignore"):
            out[c] = np.where(ok & (n > 0), (cs[i1] - cs[i0]) / n, np.nan)
    residencia = np.where(ok, (i1 - i0) * seg, np.nan)
    return pd.DataFrame(out, index=grid), residencia


def vista_metro(t):
    paso = args.por_metro
    meta = ["metro", "bobina", "metro_bobina"]
    off = offsets([c for c in t.columns if c not in meta])
    sin_alinear = sorted(c for c, v in off.items() if v is None)
    en_tramo = {c: v for c, v in off.items() if isinstance(v, tuple)}
    puntual = {c: v for c, v in off.items() if isinstance(v, float)}
    vars_ = list(puntual) + list(en_tramo)
    # Binarias (0/1): se agregan con máximo para no perder eventos dentro del tramo
    binarias = {c for c in puntual if pd.api.types.is_numeric_dtype(t[c])
                and set(t[c].dropna().unique()) <= {0, 1}}

    partes = []
    for d in sorted(set(puntual.values())):
        cols = [c for c in puntual if puntual[c] == d]
        # Lo que mide un sensor a d metros corresponde al cable que pasó por la
        # referencia d metros antes
        tramo = np.floor((t["metro"] - d) / paso) * paso
        g = t[cols].groupby(tramo)
        # incrementos de contadores se suman; binarias, máximo; el resto, último valor
        agg = {c: ("sum" if c.endswith("_inc") else "max" if c in binarias else "last")
               for c in cols}
        partes.append(g.agg(agg))
    ref = t.groupby(np.floor(t["metro"] / paso) * paso)
    base = pd.DataFrame({
        "timestamp_referencia": ref.apply(lambda x: x.index[0]),
        "bobina": ref["bobina"].first(),
        "metro_bobina": ref["metro_bobina"].first(),
    })
    out = base.join(partes, how="outer").sort_index()
    out.index.name = "metro"
    # Solo tramos que el cable ya ha recorrido en la referencia
    out = out[out.index >= 0].loc[: base.index.max()]
    # Variables que actúan a lo largo de un tramo (tubo de vapor): media durante el paso
    for spec in sorted(set(en_tramo.values())):
        _, a, b, col_res = spec
        cols = [c for c, v in en_tramo.items() if v == spec]
        medias, resid = media_en_tramo(t, cols, a, b, out.index.to_numpy(dtype=float))
        medias.index = out.index
        medias[col_res] = resid
        out = pd.concat([out.drop(columns=cols, errors="ignore"), medias], axis=1)
    out = out.copy()
    incs = [c for c in vars_ if c.endswith("_inc")]
    out[incs] = out[incs].fillna(0)  # un tramo sin muestras no tiene defectos nuevos
    # solo metros sueltos sin muestra propia: un hueco de captura debe quedar vacío
    out[list(puntual)] = out[list(puntual)].ffill(limit=5)
    # Texto de avisos rehecho con las columnas 0/1 ya desplazadas a su metro
    cols_al = [c for c in out.columns if re.match(r"al\d{3}_", c)]
    if cols_al:
        cat = alarmas.cargar(args.alarmas)
        texto = dict(zip(cat.col_alarma, cat.texto))
        act = out[cols_al].fillna(0) > 0
        out["n_alarmas"] = act.sum(axis=1)
        out["alarmas_activas"] = act.apply(
            lambda r: " | ".join(texto[c] for c in cols_al if r[c]), axis=1)
    # A más de 1 m/s algunos tramos no tienen muestra propia: se interpolan
    # hora y metro de bobina, y la bobina se arrastra
    epoch = pd.Timestamp("1970-01-01", tz="UTC")
    seg = (out["timestamp_referencia"] - epoch).dt.total_seconds()
    seg = seg.interpolate(method="index", limit_area="inside")
    out["timestamp_referencia"] = pd.to_datetime(seg.round(3), unit="s", utc=True)
    out["metro_bobina"] = out["metro_bobina"].interpolate(method="index", limit_area="inside")
    out["bobina"] = out["bobina"].ffill().astype(int)
    desplazadas = sum(1 for v in puntual.values() if v)
    print(f"Vista por metro: tramo {paso} m, {desplazadas} variables desplazadas, "
          f"{len(en_tramo)} promediadas en su tramo y {len(sin_alinear)} sin alinear "
          f"(posición pendiente en {args.posiciones}; siguen en la vista por tiempo)")
    return out


datos = pd.read_parquet(args.data)
datos = datos[datos["quality"] == "Good"]  # descarta muestras con mala calidad
tabla = vista_tiempo(datos)
tabla, eventos = añadir_alarmas(tabla, datos)
tabla = vaciar_huecos(tabla)
if not args.conservar_todo:
    tabla = limpiar(tabla)
if eventos is not None and len(eventos) and not args.por_metro:
    ev = eventos.copy()
    for c in ("inicio", "fin"):
        ev[c] = ev[c].dt.tz_convert("Europe/Madrid").dt.tz_localize(None)
    ev.to_csv(args.eventos, sep=";", decimal=",", encoding="utf-8-sig", index=False)
    print(f"Eventos de avisos -> {args.eventos}")
if args.por_metro:
    tabla = vista_metro(tabla)
    rb = resumen_bobinas(tabla)
    if rb is not None:
        for c in ("inicio", "fin"):
            rb[c] = rb[c].dt.tz_convert("Europe/Madrid").dt.tz_localize(None)
        rb.to_csv(args.bobinas, sep=";", decimal=",", encoding="utf-8-sig")
        print(f"Resumen por bobina ({len(rb)} bobinas) -> {args.bobinas}")

# --out admite varios ficheros separados por comas (parquet y csv en una sola pasada)
for salida in sorted(args.out.split(","), key=lambda o: o.lower().endswith(".csv")):
    if salida.lower().endswith(".csv"):
        # formato Excel en español: separador ; y coma decimal
        for c in tabla.select_dtypes("datetimetz").columns:
            tabla[c] = tabla[c].dt.tz_convert("Europe/Madrid").dt.tz_localize(None)
        if isinstance(tabla.index, pd.DatetimeIndex) and tabla.index.tz is not None:
            tabla.index = tabla.index.tz_convert("Europe/Madrid").tz_localize(None)
        tabla.to_csv(salida, sep=";", decimal=",", encoding="utf-8-sig")
    else:
        tabla.to_parquet(salida)
    print(f"Dataset: {tabla.shape[0]} filas x {tabla.shape[1]} columnas -> {salida}")
