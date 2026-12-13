"""
Traduce las palabras de avisos/alarmas del HMI a textos, usando la exportación de
TIA Portal (HMIAlarms.xlsx, hoja DiscreteAlarms: Trigger tag + Trigger bit + texto).

Lo usa preparar_dataset.py. También se puede ejecutar solo:
    python alarmas.py            # lista los avisos configurados por palabra
"""
import re
import unicodedata
from pathlib import Path

import pandas as pd
import yaml

FIELD = re.compile(r"\s*\(?<field ref=\"\d+\" */>\s*\w*\)?;?")


def slug(s, n=50):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:n]


def limpiar_texto(t):
    """Quita los campos dinámicos del HMI: 'DETECTOR BULTOS (<field ref="0" />m)'."""
    return re.sub(r"\s+", " ", FIELD.sub("", str(t))).strip(" ;")


def cargar(path="HMIAlarms.xlsx", config="inventario/config_proceso.yaml"):
    """Devuelve DataFrame: id, texto, clase, palabra_plc, columna (nombre en datos), bit, col_alarma."""
    if not Path(path).exists():
        return None
    import openpyxl
    ws = openpyxl.load_workbook(path, read_only=True)["DiscreteAlarms"]
    rows = list(ws.iter_rows(values_only=True))
    cab = rows[0]
    txt = next(c for c in cab if str(c).startswith("Alarm text"))
    df = pd.DataFrame(rows[1:], columns=cab)
    # nombre de la palabra en los datos (mismo que usa el colector)
    nombres = {}
    for p in (config, "inventario/config_linia_extrusio.yaml"):
        if Path(p).exists():
            for n in yaml.safe_load(open(p, encoding="utf-8"))["nodes"]:
                nombres.setdefault(n["node"].split(";s=", 1)[1].strip('"'), n["name"])
    out = pd.DataFrame({
        "id": df["ID"].astype(int),
        "texto": df[txt].map(limpiar_texto),
        "clase": df["Class"],
        "palabra_plc": df["Trigger tag"],
        "bit": df["Trigger bit"].astype(int),
    })
    out["columna"] = out["palabra_plc"].map(lambda t: nombres.get(t, slug(t)))
    out["col_alarma"] = [f"al{i:03d}_{slug(t, 45)}" for i, t in zip(out.id, out.texto)]
    return out.sort_values(["palabra_plc", "bit"]).reset_index(drop=True)


def _bits(serie, bit):
    v = pd.to_numeric(serie, errors="coerce").fillna(0).astype("int64")
    # & 0xFFFF: un Int16 negativo es una palabra con el bit 15 activo
    return pd.Series(((v.to_numpy() & 0xFFFF) >> bit) & 1, index=serie.index)


def eventos(df_largo, cat):
    """Eventos (inicio/fin) de cada aviso a partir de los datos en formato largo."""
    filas = []
    for col, grupo in cat.groupby("columna"):
        s = (df_largo[df_largo["tag"] == col].sort_values("timestamp")
             .set_index("timestamp")["value_num"])
        if s.empty:
            continue
        for _, a in grupo.iterrows():
            b = _bits(s, a.bit)
            cambios = b[b != b.shift(fill_value=0)]
            inicio = None
            for ts, v in cambios.items():
                if v == 1:
                    inicio = ts
                elif inicio is not None:
                    filas.append((a, inicio, ts))
                    inicio = None
            if inicio is not None:
                filas.append((a, inicio, pd.NaT))  # sigue activa al final de los datos
    ev = pd.DataFrame([{
        "inicio": i, "fin": f,
        "duracion_s": (f - i).total_seconds() if pd.notna(f) else None,
        "texto": a.texto, "clase": a.clase, "palabra": a.palabra_plc, "bit": a.bit,
        "id": a.id, "col_alarma": a.col_alarma,
    } for a, i, f in filas])
    return ev.sort_values("inicio").reset_index(drop=True) if len(ev) else ev


def columnas(tabla, cat, ev):
    """Añade a la vista por tiempo: alarmas_activas (texto), n_alarmas y una columna
    0/1 por cada aviso que se ha activado alguna vez en el periodo."""
    activas = pd.Series([[] for _ in range(len(tabla))], index=tabla.index)
    usadas = set(ev["col_alarma"]) if len(ev) else set()
    nuevas = {}
    for _, a in cat.iterrows():
        if a.columna not in tabla:
            continue
        b = _bits(tabla[a.columna], a.bit)
        if a.col_alarma in usadas:
            nuevas[a.col_alarma] = b.astype(float)
        for i in b.index[b == 1]:
            activas[i].append(a.texto)
    tabla = tabla.join(pd.DataFrame(nuevas, index=tabla.index)) if nuevas else tabla
    tabla["n_alarmas"] = activas.map(len)
    tabla["alarmas_activas"] = activas.map(" | ".join)
    return tabla


if __name__ == "__main__":
    cat = cargar()
    if cat is None:
        print("No existe HMIAlarms.xlsx")
    else:
        for pal, g in cat.groupby("palabra_plc"):
            print(f"\n{pal}  (columna en datos: {g.columna.iloc[0]})")
            for _, a in g.iterrows():
                print(f"  bit {a.bit:2}  {a.texto}")
