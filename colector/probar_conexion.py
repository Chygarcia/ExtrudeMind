"""Prueba rápida (segundos) de que este PC llega al PLC por OPC UA. Solo lectura."""
import asyncio
import socket
import sys

import yaml
from asyncua import Client

cfg = yaml.safe_load(open("inventario/config_proceso.yaml", encoding="utf-8"))
url = cfg["endpoint"]
host, port = url.split("//")[1].split(":")[0], int(url.rsplit(":", 1)[1])

print(f"PLC: {url}")
try:
    socket.create_connection((host, port), timeout=5).close()
    print(f"  Red: puerto {port} accesible ............ OK")
except OSError as e:
    print(f"  Red: NO se llega al puerto {port}: {e}")
    print("  -> Revisar cable, IP de este PC (red RED_DEL_PLC) y firewall.")
    sys.exit(1)


async def main():
    async with Client(url, timeout=15) as c:
        ns = await c.get_namespace_index("http://www.siemens.com/simatic-s7-opcua")
        nodos = [n for n in cfg["nodes"] if n["name"] in ("vel_linea", "metros_metros_reales_total")]
        for n in nodos:
            v = await c.get_node(n["node"].format(ns=ns)).read_value()
            print(f"  Lectura {n['name']}: {v:.1f}")
    print("  OPC UA: conexión y lectura ................ OK")
    print(f"\nLISTO: este PC puede capturar ({len(cfg['nodes'])} variables configuradas).")

try:
    asyncio.run(main())
except Exception as e:
    print(f"  OPC UA: ERROR {type(e).__name__}: {e}")
    sys.exit(1)
