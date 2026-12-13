"""
Genera inventario/config_proceso.yaml a partir del inventario completo,
quedándose solo con un núcleo de variables de proceso.

El servidor OPC UA del S7-1500 tiene un cupo pequeño de "monitored items"
compartido con otros clientes (HMI/SCADA), así que la lista es corta a propósito.
Las alarmas se capturan como palabras de 16 bits (alarmas_1, avisos...) y no bit a bit.

Uso:
    python filtrar_config.py [entrada] [salida]
"""
import re
import sys
from collections import Counter

import yaml

SRC = sys.argv[1] if len(sys.argv) > 1 else "inventario/config_linia_extrusio.yaml"
DST = sys.argv[2] if len(sys.argv) > 2 else "inventario/config_proceso.yaml"

# Bloques que se capturan enteros (sin strings ni bits "frio")
BLOQUES = ("PV_EXTRUSORA", "SP_EXTRUSORA", "Diametros_Reales")
# De "datos producción" solo vel_linea (miembro -> nombre en los datos); el resto vale 0
# siempre o duplica otras. Las RPM se cogen de los tags globales (ver EXTRA):
# "datos producción".rpm_ext60/rpm_ext100 son copias idénticas. _vel_linea global
# es copia de vel_linea y NO se captura.
DATOS_PRODUCCION = {"vel_linea": "vel_linea"}
# Miembros de PID útiles: salida de potencia (las temperaturas ya están en PV/SP)
PID_MIEMBROS = {"OutputHeat", "OutputCool", "Output"}
# Tags globales sueltos que se capturan (regex sobre el nombre)
GLOBALES = re.compile(
    r"^(Current (Ext|Eruga|Acumula)|Speed Feedback (Ext|Eruga|Acumula)"
    # Dynisco: solo las escaladas. "temp/pressió dynisco" son las mismas en bruto
    # (corr > 0.97) y las "(1)" dan 32767 (sensor en error).
    r"|_Dynisco presion|temperatura masa"
    r"|D1_(XDiam|YDiam|LumpCount|NeckCount|GaugeStatus)"
    r"|_(amp_ext|vel_oruga_sortida)"
    r"|Bultos medidor|_fallos_spark|kg eruga|display kg siwarex"
    r"|%acumula|nivell$|temp tub$|vapor$"
    r"|alarm(as|es)[ _]|avisos)", re.I)
# Variables concretas pedidas por planta: nodo -> opciones extra
EXTRA = {
    # total de línea; se resetea aprox. una vez por semana
    '"Metros"."Metros_Reales_Total"': {},
    # pone a 0 el cuentametros de la impresora = corte y cambio de bobina.
    # OJO: el PLC impone muestreo mínimo de 1 s (comprobado: pide 100 ms y concede 1000),
    # así que un pulso más corto se puede perder. Respaldo: metros_pixargus (abajo).
    '"P reset_metres_Augi"': {},
    # Cuentametros de la impresora (el que usa el HMI en los textos de defectos).
    # Vuelve a 0 en cada cambio de bobina: respaldo fiable del pulso de reset.
    '"Metros"."metros_pixargus"': {"name": "metros_bobina_impresora"},
    # Valor del contador de impresora guardado en el último reset: se mantiene hasta el
    # siguiente, así que cada cambio de valor = un reset aunque se pierda el pulso
    '"Metros"."metros_pixargus_memoria"': {"name": "metros_bobina_impresora_memoria"},
    # Avisos de calidad (tags globales; la copia de "db sirena" NO coincide)
    '"bit AUGI fallo spark tester entrada"': {},
    '"bit AUGI fallo spark tester sortida"': {},
    '"bit AUGI detector bultos salida"': {},
    '"bit avís diàmetre inferior"': {},
    '"bit avís diàmetre superior"': {},
    '"bit avis fotos NOK"': {},
    # Consigna de diámetro de salida. Mínimo/Máximo NO: son Nominal -/+ tolerancia.
    '"Diametros_Nominales"."Diametro_Nominal salida"': {},
    '"Diametros_Nominales"."Tolerancia salida +"': {},
    '"Diametros_Nominales"."Tolerancia salida -"': {},
    # Motores (lista de planta)
    '"_rpm_ext90 cober"': {"name": "rpm_ext90"},
    '"_rpm_ext120 aill"': {"name": "rpm_ext120"},
    '"_vel_oruga_sortida"': {"name": "rpm_oruga_sortida"},  # en realidad son rpm
    '"_amp _eruga_entrada"': {"name": "amp_oruga_entrada"},
    '"_amp_oruga_salida"': {"name": "amp_oruga_salida"},
    '"_amp bomba1"': {"name": "amp_bomba1"},
    '"_rpm bomba1"': {"name": "rpm_bomba1"},
    # Tubo de enfriamiento: consigna de nivel (= PID_Compact_nivell tub.Setpoint) y avisos
    '"preset nivell"': {"name": "consigna_nivell_tub"},
    '"bit avis nivell tub max"': {},
    '"bit avis nivell tub mín"': {},
    # Vapor: consigna (= PID_Temp_vapor.Setpoint), presión y órdenes a la válvula.
    # ("sonda pressió vapor" da -32768: sensor desconectado)
    '"preset vapor"': {"name": "consigna_vapor"},
    '"DB lectura tooltemps"."pressió vapor"': {"name": "pressio_vapor"},
    # órdenes a la válvula: con muestreo de 1 s se pueden perder pulsos cortos
    '"obrir vapor"': {},
    '"tancar vapor"': {},
    # Temperaturas de motores que funcionan (las de ext90, roda darrera ext120 y
    # bomba1 dan 3276.5 = sonda rota)
    '"temp bobinat ext120 aill"': {},
    '"temp roda davant ext120 aill"': {},
    '"temp bobinat eruga ent"': {},
    '"temp bobinat eruga sort"': {},
    '"temp bobinat acu ent"': {},
    '"temp bobinat acu sort"': {},
    # Servicios: equipo tooltemps y recogida de agua (recollides)
    '"DB lectura tooltemps"."temperatura dipòsit"': {"name": "tooltemps_temp_diposit"},
    '"DB lectura tooltemps"."pressió tooltemps"': {"name": "tooltemps_pressio"},
    '"DB lectura tooltemps"."pressió aire"': {"name": "pressio_aire"},
    '"DB lectura tooltemps"."temperatura armari"': {"name": "tooltemps_temp_armari"},
    '"DB lectura recollides"."temperatura diposit"': {"name": "recollides_temp_diposit"},
    '"DB lectura recollides"."temperatura glicol"': {"name": "recollides_temp_glicol"},
    '"DB lectura recollides"."temperatura sortida radiador"': {"name": "recollides_temp_radiador"},
    '"DB lectura recollides"."temperatura pou"': {"name": "recollides_temp_pou"},
    '"DB lectura recollides"."temperatura armari"': {"name": "recollides_temp_armari"},
    # Marcha de línea y consignas de velocidad (indicadas por planta)
    '"bit auxiliar linea"': {"name": "linea_en_marcha"},
    '"_servo_linea"': {"name": "servo_linea"},  # consigna velocidad de línea
    '"_servo_extrusora_90 cober"': {"name": "servo_ext90"},  # consigna extrusora 90
    '"_servo_extrusora_120 aill"': {"name": "servo_ext120"},  # consigna extrusora 120
    '"_servo_master"': {"name": "servo_master"},
    # Spark tester encendido: sin él, "0 fallos" no significa cable bueno
    '"engegar spark ent"': {"name": "spark_tester_ent_on"},
    '"engegar spark sort"': {"name": "spark_tester_sort_on"},
    # Salida de rampa: distingue transitorio (acelerando hacia la consigna) de estable
    '"_salida_rampa_linea"': {"name": "rampa_linea"},
    '"_salida_rampa_ext90 cober"': {"name": "rampa_ext90"},
    '"_salida_rampa_ext120 aill"': {"name": "rampa_ext120"},
    # Variadores de extrusora en marcha y paros por sobrepresión
    '"Run Ext90"': {"name": "run_ext90"},
    '"Run Ext120"': {"name": "run_ext120"},
    '"bit paro sobrepresión ext90 cober"': {"name": "paro_sobrepresion_ext90"},
    '"bit paro sobrepresión ext120 aill"': {"name": "paro_sobrepresion_ext120"},
}
EXCLUIR = {
    # siempre valen 0 en esta línea
    '"Diametros_Reales"."Diàmetre amb contracció mes"',
    '"Diametros_Reales"."Diàmetre amb contracció menys"',
    # oruga de refuerzo: no se usa
    '"Current Eruga reforç"', '"Speed Feedback Eruga reforç"', '"kg eruga reforç"',
    # intensidad del variador en mA sin filtrar: duplica _amp_* (A filtrados).
    # Se mantienen Current Eruga ent (el signo indica freno) y los de acumuladores (sin _amp).
    '"Current Ext90"', '"Current Ext120"', '"Current Eruga sort"',
}


def parse(node):
    s = node.split(";s=", 1)[1]
    m = re.match(r'^("([^"]*)"|[^.]+)(?:\.(.*))?$', s)
    bloque = (m.group(2) if m.group(2) is not None else m.group(1)) if m else s
    return bloque, (m.group(3) if m else None)


def keep(n):
    sid = n["node"].split(";s=", 1)[1]
    if sid in EXCLUIR:
        return False
    extra = EXTRA.get(sid)
    if extra is not None:
        n.update(extra)
        return True
    bloque, miembro = parse(n["node"])
    tipo = n["tipo"]
    if re.search(r"\[\d+\]", n["node"]):
        return False
    if miembro is None:
        return tipo not in ("String", "Boolean") and bool(GLOBALES.search(bloque))
    miembro = miembro.strip('"')
    if bloque.startswith(("PID_Temp", "PID_Compact")):
        return miembro in PID_MIEMBROS
    if bloque.startswith("datos producci"):
        if miembro in DATOS_PRODUCCION:
            n["name"] = DATOS_PRODUCCION[miembro]
            return True
        return False
    if bloque == "RECETAS":
        return miembro == "Tipo_de_cable"  # nombre de la receta: etiqueta del producto
    if bloque.startswith(BLOQUES):
        return tipo != "String" and not miembro.endswith("_fria")
    return False


def excluidas_excel(path="variables_capturadas.xlsx"):
    """Variables marcadas 'No' en la columna ¿Mantener? del Excel (si existe)."""
    try:
        import openpyxl
        ws = openpyxl.load_workbook(path, read_only=True)["Variables"]
    except (FileNotFoundError, ImportError, KeyError):
        return set()
    filas = ws.iter_rows(min_row=4, values_only=True)
    cab = list(next(filas))
    i_plc, i_mant = cab.index("Variable PLC"), cab.index("¿Mantener?")
    no = {r[i_plc] for r in filas
          if r[i_plc] and str(r[i_mant] or "").strip().lower() == "no"}
    # Las ya quitadas por planta están en la hoja "No capturadas"
    wb = ws.parent
    if "No capturadas" in wb.sheetnames:
        for r in wb["No capturadas"].iter_rows(min_row=4, values_only=True):
            if r and r[0] and str(r[2] or "").startswith("Marcada 'No'"):
                no.add(r[0])
    return no


cfg = yaml.safe_load(open(SRC, encoding="utf-8"))
total = len(cfg["nodes"])
cfg["nodes"] = [n for n in cfg["nodes"] if keep(n)]
NO_EXCEL = excluidas_excel()
if NO_EXCEL:
    antes = len(cfg["nodes"])
    cfg["nodes"] = [n for n in cfg["nodes"]
                    if n["node"].split(";s=", 1)[1].replace('"', "") not in NO_EXCEL]
    print(f"Excel: {antes - len(cfg['nodes'])} variables quitadas por '¿Mantener? = No'")
cfg["publish_interval_ms"] = 1000  # mínimo que acepta este PLC
cfg["batch_size"] = 50
cfg["timeout_s"] = 30
with open(DST, "w", encoding="utf-8") as fh:
    yaml.safe_dump(cfg, fh, allow_unicode=True, sort_keys=False, width=200)

por_bloque = Counter(parse(n["node"])[0] if parse(n["node"])[1] else "(globales)" for n in cfg["nodes"])
print(f"{len(cfg['nodes'])} de {total} variables -> {DST}")
for b, v in por_bloque.most_common():
    print(f"{v:5} {b}")
