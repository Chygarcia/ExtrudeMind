"""
Inventario masivo de PLCs por OPC UA (solo lectura, no modifica nada).

Para cada IP de la lista:
  1. Comprueba si el servidor OPC UA responde (puerto 4840).
  2. Lista las políticas de seguridad y si admite acceso anónimo.
  3. Intenta leer modelo y firmware de la CPU.
  4. Recorre todas las variables publicadas y genera un config_<ip>.yaml
     listo para el colector (luego solo hay que quitar las que sobren).

Resultado: inventario.csv + carpeta configs/ con un YAML por PLC.

Uso:
    python inventario.py plcs.txt            # un PLC por línea: IP  [nombre_linea]
    python inventario.py plcs.txt --user u --password p
"""
import argparse
import asyncio
import csv
import re
from pathlib import Path

import yaml
from asyncua import Client, ua

SIEMENS_NS = "http://www.siemens.com/simatic-s7-opcua"
SKIP_ROOT = {"Server", "Aliases", "DeviceTopology", "NetworkSet", "Locations", "Types", "Views"}
NUMERIC = {ua.VariantType.Boolean, ua.VariantType.SByte, ua.VariantType.Byte,
           ua.VariantType.Int16, ua.VariantType.UInt16, ua.VariantType.Int32,
           ua.VariantType.UInt32, ua.VariantType.Int64, ua.VariantType.UInt64,
           ua.VariantType.Float, ua.VariantType.Double, ua.VariantType.String}


def clean_name(path):
    s = path.lower()
    for a, b in zip("àáèéíïòóúüç·", "aaeeiioouuc_"):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:80]


async def probe_endpoints(url):
    c = Client(url, timeout=5)
    eps = await c.connect_and_get_server_endpoints()
    policies = sorted({f"{e.SecurityPolicyUri.split('#')[-1]}/{e.SecurityMode.name}" for e in eps})
    anon = any(t.TokenType == ua.UserTokenType.Anonymous
               for e in eps for t in (e.UserIdentityTokens or []))
    return policies, anon


async def cpu_info(client):
    """Modelo/firmware vía DeviceSet (OPC UA for Devices), si el PLC lo publica."""
    info = {}
    try:
        devset = await client.nodes.objects.get_child(["2:DeviceSet"])
        for dev in await devset.get_children():
            for prop in ("Model", "FirmwareRevision", "SerialNumber", "HardwareRevision"):
                try:
                    n = await dev.get_child([f"2:{prop}"])
                    v = await n.read_value()
                    info[prop] = getattr(v, "Text", v)
                except Exception:
                    pass
            if info:
                break
    except Exception:
        pass
    return info


async def browse_vars(client, ns, max_depth=10):
    out = []

    async def walk(node, depth, path):
        if depth > max_depth:
            return
        for child in await node.get_children():
            name = (await child.read_browse_name()).Name
            if depth == 0 and name in SKIP_ROOT | {"DeviceSet"}:
                continue
            cls = await child.read_node_class()
            p = f"{path}/{name}"
            if cls == ua.NodeClass.Variable:
                try:
                    vt = (await child.read_data_value()).Value.VariantType
                except Exception:
                    vt = None
                nid = child.nodeid
                if nid.NamespaceIndex == ns and (vt in NUMERIC):
                    out.append((p, nid.Identifier, vt.name))
                # estructuras: bajar también a sus miembros
                await walk(child, depth + 1, p)
            elif cls == ua.NodeClass.Object:
                await walk(child, depth + 1, p)

    await walk(client.nodes.objects, 0, "")
    return out


async def inventory_one(ip, line, args, outdir):
    url = f"opc.tcp://{ip}:{args.port}"
    row = {"ip": ip, "linea": line, "opcua": "NO", "politicas": "", "anonimo": "",
           "conexion": "", "modelo": "", "firmware": "", "n_variables": 0, "error": ""}
    try:
        policies, anon = await probe_endpoints(url)
        row.update(opcua="SI", politicas=" ".join(policies), anonimo="SI" if anon else "NO")
    except Exception as e:
        row["error"] = f"Sin OPC UA: {type(e).__name__}"
        return row

    if "None/None" not in row["politicas"]:
        row["conexion"] = "REQUIERE CERTIFICADO"
        row["error"] = "Solo admite conexiones cifradas: revisar certificados"
        return row

    try:
        client = Client(url, timeout=10)
        if args.user:
            client.set_user(args.user)
            client.set_password(args.password)
        async with client:
            row["conexion"] = "OK"
            try:
                ns = await client.get_namespace_index(SIEMENS_NS)
            except Exception:
                ns = 3
            info = await cpu_info(client)
            row["modelo"] = info.get("Model", "")
            row["firmware"] = info.get("FirmwareRevision", "")
            variables = await browse_vars(client, ns)
            row["n_variables"] = len(variables)

            used, nodes = set(), []
            for path, ident, vt in variables:
                name = clean_name(path.split("/", 3)[-1] if path.count("/") >= 3 else path)
                base, i = name, 2
                while name in used:
                    name, i = f"{base}_{i}", i + 1
                used.add(name)
                nodes.append({"name": name, "node": f"ns={{ns}};s={ident}", "tipo": vt})

            cfg = {
                "endpoint": url, "user": args.user or "", "password": args.password or "",
                "security": "", "linea": line or ip,
                "publish_interval_ms": 500, "flush_seconds": 60,
                "output_dir": f"./datos/{clean_name(line or ip)}",
                "nodes": nodes,
            }
            f = outdir / f"config_{clean_name(line or ip)}.yaml"
            with open(f, "w", encoding="utf-8") as fh:
                yaml.safe_dump(cfg, fh, allow_unicode=True, sort_keys=False, width=200)
    except Exception as e:
        row["conexion"] = "FALLO"
        row["error"] = f"{type(e).__name__}: {e}"[:200]
    return row


async def main(args):
    targets = []
    for ln in Path(args.lista).read_text(encoding="utf-8").splitlines():
        ln = ln.split("#")[0].strip()
        if ln:
            parts = ln.split(maxsplit=1)
            targets.append((parts[0], parts[1] if len(parts) > 1 else ""))

    outdir = Path(args.out)
    outdir.mkdir(exist_ok=True)
    sem = asyncio.Semaphore(args.paralelo)

    async def guarded(ip, line):
        async with sem:
            print(f"-> {ip} {line}")
            return await inventory_one(ip, line, args, outdir)

    rows = await asyncio.gather(*(guarded(ip, l) for ip, l in targets))
    with open(outdir / "inventario.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=rows[0].keys(), delimiter=";")
        w.writeheader()
        w.writerows(rows)

    print("\nRESUMEN")
    for r in rows:
        estado = "LISTO" if r["conexion"] == "OK" else r["error"]
        print(f"  {r['ip']:<16} {r['linea']:<20} {r['modelo']:<25} vars={r['n_variables']:<5} {estado}")
    print(f"\nInventario: {outdir/'inventario.csv'}  |  Configs: {outdir}/config_*.yaml")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("lista", help="Fichero con IPs (una por línea, opcional nombre de línea)")
    ap.add_argument("--port", default=4840, type=int)
    ap.add_argument("--user", default="")
    ap.add_argument("--password", default="")
    ap.add_argument("--out", default="inventario")
    ap.add_argument("--paralelo", default=5, type=int, help="PLCs consultados a la vez")
    asyncio.run(main(ap.parse_args()))
