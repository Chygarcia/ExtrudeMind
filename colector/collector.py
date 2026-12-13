"""
Colector OPC UA para Siemens S7-1500 -> Parquet (para análisis y ML).

- Solo LECTURA: usa suscripciones (no sondeo en bucle), mínima carga en la CPU.
- Guarda en formato "largo": timestamp | tag | valor | calidad
- Reconexión automática si se cae la comunicación.

Uso:
    pip install asyncua pandas pyarrow pyyaml
    python collector.py --browse      # lista variables disponibles en el PLC
    python collector.py               # empieza a capturar
"""
import argparse
import asyncio
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml
from asyncua import Client, ua

SIEMENS_NS = "http://www.siemens.com/simatic-s7-opcua"
log = logging.getLogger("collector")
STOP_FILE = Path(__file__).with_name("PARAR")  # crear este fichero para parar limpiamente
# Señales de cambio de bobina (nombres en los datos) vigiladas en tiempo real
BOBINA = {"p_reset_metres_augi", "metros_bobina_impresora", "metros_bobina_impresora_memoria"}
SIN_DATOS_S = 10   # sin datos del PLC más de esto -> fila vacía en la tabla completa
CHEQUEO_S = 5      # cada cuánto se comprueba la conexión
REINTENTO_INCOMPLETO_S = 360  # si el PLC rechazó variables, reconectar pasado este tiempo


def load_config(path="config.yaml"):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


async def make_client(cfg):
    client = Client(cfg["endpoint"], timeout=cfg.get("timeout_s", 30))
    if cfg.get("user"):
        client.set_user(cfg["user"])
        client.set_password(cfg.get("password", ""))
    if cfg.get("security"):
        await client.set_security_string(cfg["security"])
    return client


class Handler:
    """Recibe los cambios de valor de la suscripción y los guarda en un buffer."""

    def __init__(self, names, memoria_bobina=None):
        self.names = names  # nodeid -> nombre legible
        self.buffer = []
        # Estado actual de TODAS las variables (último valor recibido) para grabar una
        # foto completa cada segundo, cambie o no cada variable
        self.columnas = list(dict.fromkeys(names.values()))
        self.estado = {c: None for c in self.columnas}
        self.fotos = []
        self.ultima_notif = time.monotonic()
        # último valor de las señales de bobina; se conserva entre reconexiones para
        # detectar también un cambio de bobina ocurrido durante un corte
        self.ultimo = memoria_bobina if memoria_bobina is not None else {}
        self.ultimo_cambio = None  # para no repetir el aviso si llegan varias señales

    def datachange_notification(self, node, val, data):
        self.ultima_notif = time.monotonic()
        dv = data.monitored_item.Value
        ts = dv.SourceTimestamp or dv.ServerTimestamp or datetime.now(timezone.utc)
        tag = self.names.get(node.nodeid.to_string(), node.nodeid.to_string())
        self.buffer.append({
            "timestamp": ts,
            "tag": tag,
            "value": val if isinstance(val, (int, float, bool)) else str(val),
            "quality": dv.StatusCode.name,
        })
        # para la foto completa: numérico (booleanos 0/1); dato no válido -> vacío
        try:
            num = float(val) if dv.StatusCode.is_good() else None
        except (TypeError, ValueError):
            num = None
        self.estado[tag] = num
        self.vigilar_bobina(tag, val, ts)

    def foto(self):
        """Una fila con el valor actual de todas las variables (hora del PC, UTC).
        Si no llegan datos del PLC desde hace más de SIN_DATOS_S, la fila va vacía y
        comunicacion_ok = 0: nunca se graban valores congelados como si fueran reales."""
        ok = (time.monotonic() - self.ultima_notif) <= SIN_DATOS_S
        fila = {"timestamp": datetime.now(timezone.utc).replace(microsecond=0)}
        fila.update(self.estado if ok else dict.fromkeys(self.columnas))
        fila["comunicacion_ok"] = 1.0 if ok else 0.0
        self.fotos.append(fila)

    def vigilar_bobina(self, tag, val, ts):
        """Escribe CAMBIO DE BOBINA en el log al ver cualquiera de las tres señales."""
        if tag not in BOBINA:
            return
        try:
            v = float(val)
        except (TypeError, ValueError):
            return
        prev = self.ultimo.get(tag)
        self.ultimo[tag] = v
        if prev is None:
            return  # primer valor tras conectar: no es un cambio
        señal = None
        if tag == "p_reset_metres_augi" and v > 0 and prev <= 0:
            señal = "pulso de reset"
        elif tag == "metros_bobina_impresora" and prev - v > 20 and v < 20:
            señal = f"contador de impresora a 0 (bobina anterior: {prev:.1f} m)"
        elif tag == "metros_bobina_impresora_memoria" and v != prev:
            señal = f"memoria de reset ({v:.1f} m)"
        if señal:
            repetido = self.ultimo_cambio and (ts - self.ultimo_cambio).total_seconds() < 30
            log.info("CAMBIO DE BOBINA%s: %s", " (misma)" if repetido else "", señal)
            if not repetido:
                self.ultimo_cambio = ts


def flush(handler, out_dir):
    flush_fotos(handler, out_dir)
    if not handler.buffer:
        return
    rows, handler.buffer = handler.buffer, []
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    # valores como texto en columna aparte para no mezclar tipos
    df["value_num"] = pd.to_numeric(df["value"], errors="coerce")
    df["value_str"] = df["value"].astype(str)
    df = df.drop(columns="value")
    day = df["timestamp"].dt.strftime("%Y-%m-%d").iloc[0]
    folder = Path(out_dir) / f"date={day}"
    folder.mkdir(parents=True, exist_ok=True)
    fname = folder / f"{datetime.now():%H%M%S_%f}.parquet"
    df.to_parquet(fname, index=False)
    log.info("Guardadas %d muestras en %s", len(df), fname)


def flush_fotos(handler, out_dir):
    """Guarda las fotos completas (1 fila/segundo, 1 columna por variable) en
    datos_completo/<linea>/date=AAAA-MM-DD/HHMMSS.parquet"""
    if not handler.fotos:
        return
    rows, handler.fotos = handler.fotos, []
    cols = handler.columnas + ["comunicacion_ok"]
    df = pd.DataFrame(rows, columns=["timestamp"] + cols)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df[cols] = df[cols].astype("float64")
    base = Path(out_dir)
    folder = base.parent.parent / "datos_completo" / base.name / \
        f"date={df['timestamp'].iloc[0]:%Y-%m-%d}"
    folder.mkdir(parents=True, exist_ok=True)
    fname = folder / f"{datetime.now():%H%M%S_%f}.parquet"
    df.to_parquet(fname, index=False)
    log.info("Guardadas %d filas completas (%d variables) en %s",
             len(df), len(handler.columnas), fname)


async def browse(cfg):
    """Recorre el árbol del PLC y muestra variables con su Node ID."""
    client = await make_client(cfg)
    async with client:
        ns = await client.get_namespace_index(SIEMENS_NS)
        root = client.get_objects_node()

        async def walk(node, depth=0, path=""):
            if depth > 8:
                return
            for child in await node.get_children():
                name = (await child.read_browse_name()).Name
                if depth == 0 and name in ("Server", "Aliases", "DeviceSet",
                                           "DeviceTopology", "NetworkSet"):
                    continue  # nodos internos del servidor, no datos del PLC
                cls = await child.read_node_class()
                p = f"{path}/{name}"
                if cls == ua.NodeClass.Variable:
                    nid = child.nodeid.to_string().replace(f"ns={ns};", "ns={ns};")
                    print(f"{p:<70} {nid}")
                elif cls == ua.NodeClass.Object:
                    await walk(child, depth + 1, p)

        await walk(root)


async def run(cfg):
    out_dir = cfg.get("output_dir", "./datos")
    STOP_FILE.unlink(missing_ok=True)
    memoria_bobina = {}  # se conserva entre reconexiones
    handler = None
    while True:
        try:
            client = await make_client(cfg)
            async with client:
                ns = await client.get_namespace_index(SIEMENS_NS)
                groups, names = {}, {}  # sampling_ms -> [nodes]
                for n in cfg["nodes"]:
                    node = client.get_node(n["node"].format(ns=ns, db=cfg.get("db", "")))
                    # sampling_ms por variable: p.ej. pulsos cortos que no deben perderse
                    groups.setdefault(n.get("sampling_ms", 0), []).append(node)
                    names[node.nodeid.to_string()] = n["name"]
                total = sum(len(g) for g in groups.values())

                if handler:  # filas pendientes de la conexión anterior
                    flush(handler, out_dir)
                handler = Handler(names, memoria_bobina)
                sub = await client.create_subscription(cfg.get("publish_interval_ms", 500), handler)
                # Por lotes: el servidor OPC UA del S7-1500 es lento creando
                # muchos monitored items en una sola petición.
                lote, ok = cfg.get("batch_size", 100), 0
                for sampling, nodes in groups.items():
                    for i in range(0, len(nodes), lote):
                        res = await sub.subscribe_data_change(
                            nodes[i:i + lote], sampling_interval=sampling)
                        for node, r in zip(nodes[i:i + lote], res):
                            if isinstance(r, ua.StatusCode):
                                log.warning("Rechazada %s: %s", names[node.nodeid.to_string()], r.name)
                            else:
                                ok += 1
                log.info("Conectado. Capturando %d de %d variables...", ok, total)
                # Si el PLC rechaza variables (p.ej. sesión anterior aún retenida tras una
                # caída), se captura lo aceptado y se reintenta la conexión completa más tarde
                reintento = None
                if ok < total:
                    reintento = time.monotonic() + REINTENTO_INCOMPLETO_S
                    log.warning("Faltan %d variables: se reintentará en %d min.",
                                total - ok, REINTENTO_INCOMPLETO_S // 60)

                while True:
                    for i in range(int(cfg.get("flush_seconds", 60))):
                        await asyncio.sleep(1)
                        handler.foto()  # foto completa de las variables cada segundo
                        if i % CHEQUEO_S == CHEQUEO_S - 1:
                            # detectar pronto una sesión caída (antes: solo cada 60 s)
                            await client.check_connection()
                        if reintento and time.monotonic() > reintento:
                            raise RuntimeError("reconexión para capturar todas las variables")
                        if STOP_FILE.exists():
                            # parada limpia: al salir del "async with" se cierra la
                            # sesión y el PLC libera las suscripciones al momento
                            STOP_FILE.unlink(missing_ok=True)
                            flush(handler, out_dir)
                            log.info("Fichero PARAR detectado. Captura detenida.")
                            return
                    flush(handler, out_dir)
                    await client.check_connection()
        except asyncio.CancelledError:
            if handler:
                flush(handler, out_dir)
            raise
        except Exception as e:
            log.warning("Conexión perdida o error: %r. Reintentando en 10 s...", e,
                        exc_info=log.isEnabledFor(logging.DEBUG))
            # mientras no hay conexión se siguen escribiendo filas, vacías y con
            # comunicacion_ok = 0, para que el hueco quede registrado
            for _ in range(10):
                await asyncio.sleep(1)
                if handler:
                    handler.foto()
            if handler:
                flush(handler, out_dir)


if __name__ == "__main__":
    import os
    # Trabajar siempre en la carpeta del colector (al arrancar como tarea programada
    # o servicio, el directorio de trabajo es otro)
    os.chdir(Path(__file__).resolve().parent)
    Path("logs").mkdir(exist_ok=True)
    handlers = [logging.FileHandler("logs/collector.log", encoding="utf-8")]
    if sys.stderr is not None:  # con pythonw.exe no hay consola
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=handlers)
    logging.getLogger("asyncua").setLevel(logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--browse", action="store_true", help="Listar variables del PLC")
    ap.add_argument("--debug", action="store_true", help="Mostrar trazas de error completas")
    ap.add_argument("--duracion", type=float, default=0, help="Segundos de captura (0 = sin límite)")
    args = ap.parse_args()
    if args.debug:
        log.setLevel(logging.DEBUG)
    cfg = load_config(args.config)
    # Parada voluntaria (4_parar.bat crea PAUSADO): el vigilante no debe rearrancarlo.
    # 2_capturar.bat borra PAUSADO al arrancar a mano.
    if not args.browse and Path("PAUSADO").exists():
        log.info("Captura en pausa (fichero PAUSADO): no se arranca.")
        sys.exit(0)
    # Una sola instancia: si ya hay un colector en marcha (tarea programada, otra
    # ventana...), este no arranca. Evita datos duplicados y doble carga al PLC.
    if not args.browse:
        import msvcrt
        lock = open("logs/collector.lock", "a+")
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            log.error("Ya hay un colector en marcha: este no arranca.")
            sys.exit(1)

    async def main():
        if args.browse:
            return await browse(cfg)
        try:
            # al vencer el plazo se cancela run() y "async with client" cierra
            # la sesión, liberando las suscripciones en el PLC
            await asyncio.wait_for(run(cfg), args.duracion or None)
        except asyncio.TimeoutError:
            log.info("Duración alcanzada, captura terminada.")

    import faulthandler
    crash = open("logs/crash.log", "a", encoding="utf-8")
    faulthandler.enable(crash)  # registra caídas duras del intérprete
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except BaseException:
        log.exception("El colector se ha cerrado por un error inesperado")
        raise
    finally:
        log.info("Proceso del colector terminado.")
