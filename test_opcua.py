"""
Test cliente OPC UA para ProtoGrid simulator.

El servidor expone las senales bajo:
    opc.tcp://localhost:4840/freeopcua/server/
    namespace: SCADA_Simulator
    folder:    Objects/SimulatorSignals/<nombre_senal>

Modos:
    python test_opcua.py                        listar nodos disponibles
    python test_opcua.py --read                 leer todos los nodos
    python test_opcua.py --monitor              leer periodicamente (polling)
    python test_opcua.py --subscribe            monitoreo via suscripcion OPC UA
    python test_opcua.py --write NAME VALUE     escribir valor a un nodo por nombre
    python test_opcua.py --write-loop           escribir WRITE_MAP con valores variables
    python test_opcua.py --interval 0.5         intervalo polling/escritura (default 1.0)
"""

import argparse
import asyncio
import math
import random
import time
import logging

from asyncua import Client, ua
from asyncua.common.subscription import DataChangeNotificationHandler


logging.basicConfig(level=logging.WARNING)

HOST      = 'localhost'
PORT      = 4840
ENDPOINT  = f'opc.tcp://{HOST}:{PORT}/freeopcua/server/'
NAMESPACE = 'SCADA_Simulator'
FOLDER    = 'SimulatorSignals'

# Escritura periodica con variacion en el tiempo.
# (nombre_senal, patron, params)
# Los nombres deben coincidir exactamente con los de la UI de ProtoGrid.
WRITE_MAP = [
    ('VOLTAGE_A',      'sine',  {'center': 132.0, 'amplitude': 5.0, 'period_s': 20.0}),
    # ('ACTIVE_POWER',   'sine',  {'center': 65.0,  'amplitude': 10.0,'period_s': 40.0}),
    # ('FREQUENCY',      'noise', {'center': 50.0,  'std': 0.02}),
    # ('DIGITAL_OUT_1',  'step',  {'values': [False, True], 'dwell_s': 5.0}),
]


# ---------------------------------------------------------------------------
# Generadores
# ---------------------------------------------------------------------------

def _generate(pattern, params, t):
    if pattern == 'sine':
        return params['center'] + params['amplitude'] * math.sin(
            2 * math.pi * t / params['period_s'])
    if pattern == 'ramp':
        frac = (t % params['period_s']) / params['period_s']
        return params['min'] + frac * (params['max'] - params['min'])
    if pattern == 'step':
        idx = int(t / params['dwell_s']) % len(params['values'])
        return params['values'][idx]
    if pattern == 'noise':
        return random.gauss(params['center'], params['std'])
    if pattern == 'constant':
        return params['value']
    raise ValueError(f'patron desconocido: {pattern}')


# ---------------------------------------------------------------------------
# Helpers OPC UA
# ---------------------------------------------------------------------------

async def get_namespace_idx(client):
    idx = await client.get_namespace_index(NAMESPACE)
    return idx


async def get_folder_node(client, ns_idx):
    objects = client.get_objects_node()
    children = await objects.get_children()
    for child in children:
        name = (await child.read_browse_name()).Name
        if name == FOLDER:
            return child
    return None


async def browse_signals(client, ns_idx):
    """
    Devuelve dict {nombre: node} con todos los nodos bajo SimulatorSignals.
    """
    folder = await get_folder_node(client, ns_idx)
    if folder is None:
        return {}
    signals = {}
    children = await folder.get_children()
    for child in children:
        name = (await child.read_browse_name()).Name
        signals[name] = child
    return signals


async def read_node(node):
    """Lee valor, tipo OPC UA y timestamp de un nodo."""
    dv = await node.read_data_value()
    return dv.Value.Value, dv.Value.VariantType, dv.SourceTimestamp


async def write_node(node, value):
    """Escribe valor; infiere VariantType del valor actual."""
    current_dv = await node.read_data_value()
    vt = current_dv.Value.VariantType
    typed = _cast_opc(value, vt)
    await node.write_value(ua.DataValue(ua.Variant(typed, vt)))


def _cast_opc(value, variant_type):
    if variant_type == ua.VariantType.Boolean:
        if isinstance(value, str):
            return value.lower() in ('1', 'true', 'yes')
        return bool(value)
    if variant_type in (ua.VariantType.Float, ua.VariantType.Double):
        return float(value)
    if variant_type in (ua.VariantType.Int16, ua.VariantType.Int32,
                        ua.VariantType.Int64, ua.VariantType.UInt16,
                        ua.VariantType.UInt32, ua.VariantType.UInt64):
        return int(float(value))
    return value


def _fmt(value, vt):
    if vt == ua.VariantType.Float or vt == ua.VariantType.Double:
        return f'{value:.4f}'
    if vt == ua.VariantType.Boolean:
        return f'{"True" if value else "False"}'
    return str(value)


# ---------------------------------------------------------------------------
# Suscripcion OPC UA
# ---------------------------------------------------------------------------

class ChangeHandler(DataChangeNotificationHandler):
    def __init__(self, name_map):
        self.name_map = name_map  # node_id -> nombre

    def datachange_notification(self, node, val, data):
        name  = self.name_map.get(node.nodeid, str(node.nodeid))
        ts    = data.monitored_item.Value.SourceTimestamp
        ts_s  = ts.strftime('%H:%M:%S') if ts else '--'
        vt    = data.monitored_item.Value.Value.VariantType
        print(f'  [{ts_s}] {name:<28} = {_fmt(val, vt)}')

    def event_notification(self, event):
        pass


# ---------------------------------------------------------------------------
# Modos de operacion
# ---------------------------------------------------------------------------

async def list_nodes(client, ns_idx):
    signals = await browse_signals(client, ns_idx)
    if not signals:
        print('No se encontraron nodos bajo SimulatorSignals.')
        return
    print(f'\n{"Nombre":<30} {"NodeId":<40} Tipo')
    print('-' * 85)
    for name, node in sorted(signals.items()):
        val, vt, _ = await read_node(node)
        print(f'{name:<30} {str(node.nodeid):<40} {vt.name}')


async def read_all(client, ns_idx):
    signals = await browse_signals(client, ns_idx)
    if not signals:
        print('No se encontraron nodos.')
        return
    print(f'\n{"Nombre":<30} {"Tipo":<12} {"Valor":<20} Timestamp')
    print('-' * 80)
    for name, node in sorted(signals.items()):
        try:
            val, vt, ts = await read_node(node)
            ts_s = ts.strftime('%H:%M:%S') if ts else '--'
            print(f'{name:<30} {vt.name:<12} {_fmt(val, vt):<20} {ts_s}')
        except Exception as e:
            print(f'{name:<30} ERROR: {e}')


async def monitor_poll(client, ns_idx, interval):
    signals = await browse_signals(client, ns_idx)
    if not signals:
        print('No se encontraron nodos.')
        return
    print(f'\nPolling (interval={interval}s) — Ctrl+C para salir')
    try:
        while True:
            print(f'\n[{time.strftime("%H:%M:%S")}]')
            for name, node in sorted(signals.items()):
                try:
                    val, vt, ts = await read_node(node)
                    ts_s = ts.strftime('%H:%M:%S') if ts else '--'
                    print(f'  {name:<30} {_fmt(val, vt):<20} ({vt.name}) {ts_s}')
                except Exception as e:
                    print(f'  {name:<30} ERROR: {e}')
            await asyncio.sleep(interval)
    except KeyboardInterrupt:
        print('\nPolling detenido.')


async def monitor_subscribe(client, ns_idx):
    """Monitoreo reactivo via suscripcion OPC UA (push del servidor)."""
    signals = await browse_signals(client, ns_idx)
    if not signals:
        print('No se encontraron nodos.')
        return

    name_map = {}
    for name, node in signals.items():
        name_map[node.nodeid] = name

    handler  = ChangeHandler(name_map)
    sub      = await client.create_subscription(500, handler)
    handles  = await sub.subscribe_data_change(list(signals.values()))

    print(f'\nSuscripcion activa ({len(signals)} nodos) — Ctrl+C para salir')
    print(f'{"Nombre":<30} NodeId')
    for name, node in sorted(signals.items()):
        print(f'  {name:<30} {node.nodeid}')
    print()

    try:
        while True:
            await asyncio.sleep(1)
    except KeyboardInterrupt:
        print('\nDesuscribiendo...')
    finally:
        await sub.unsubscribe(handles)
        await sub.delete()


async def write_single(client, ns_idx, name, value):
    signals = await browse_signals(client, ns_idx)
    if name not in signals:
        print(f'Nodo "{name}" no encontrado.')
        print(f'Disponibles: {sorted(signals.keys())}')
        return
    node = signals[name]
    await write_node(node, value)
    val, vt, _ = await read_node(node)
    print(f'Escrito: {name} = {_fmt(val, vt)} ({vt.name})')


async def write_loop(client, ns_idx, interval):
    """Escribe WRITE_MAP con valores variables en el tiempo."""
    signals = await browse_signals(client, ns_idx)

    # Filtrar entradas cuya senal existe en el servidor
    active = [(name, pat, params) for name, pat, params in WRITE_MAP if name in signals]
    missing = [name for name, _, _ in WRITE_MAP if name not in signals]
    if missing:
        print(f'Senales no encontradas en el servidor (se omiten): {missing}')
    if not active:
        print('Ninguna senal de WRITE_MAP existe en el servidor.')
        return

    print(f'\nEscritura variable (interval={interval}s) — Ctrl+C para salir')
    print(f'Senales activas: {[n for n,_,_ in active]}')

    t0 = time.monotonic()
    iteration = 0
    try:
        while True:
            t = time.monotonic() - t0
            iteration += 1
            print(f'\n[{time.strftime("%H:%M:%S")}] t={t:.1f}s  iter={iteration}')
            print(f'  {"Nombre":<30} {"Patron":<10} {"Valor":<20} Estado')
            print(f'  {"-"*70}')
            for name, pattern, params in active:
                raw   = _generate(pattern, params, t)
                node  = signals[name]
                try:
                    await write_node(node, raw)
                    val, vt, _ = await read_node(node)
                    print(f'  {name:<30} {pattern:<10} {_fmt(val, vt):<20} OK')
                except Exception as e:
                    print(f'  {name:<30} {pattern:<10} {"--":<20} FAIL: {e}')
            await asyncio.sleep(interval)
    except KeyboardInterrupt:
        print(f'\nDetenido tras {iteration} iteracion(es), t={time.monotonic()-t0:.1f}s')


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def run(args):
    print(f'Conectando a {args.endpoint} ...')
    async with Client(url=args.endpoint) as client:
        ns_idx = await get_namespace_idx(client)
        print(f'Conectado. Namespace "{NAMESPACE}" -> idx={ns_idx}')

        if args.write:
            await write_single(client, ns_idx, args.write[0], args.write[1])
        elif args.read:
            await read_all(client, ns_idx)
        elif args.monitor:
            await monitor_poll(client, ns_idx, args.interval)
        elif args.subscribe:
            await monitor_subscribe(client, ns_idx)
        elif args.write_loop:
            await write_loop(client, ns_idx, args.interval)
        else:
            await list_nodes(client, ns_idx)


def main():
    parser = argparse.ArgumentParser(
        description='Test OPC UA - ProtoGrid simulator',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--endpoint', default=ENDPOINT,
                        help=f'Endpoint OPC UA (default: {ENDPOINT})')
    parser.add_argument('--interval', type=float, default=1.0,
                        help='Intervalo en segundos para polling/escritura (default 1.0)')

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--read',       action='store_true',
                      help='Leer todos los nodos una vez')
    mode.add_argument('--monitor',    action='store_true',
                      help='Leer todos los nodos periodicamente (polling)')
    mode.add_argument('--subscribe',  action='store_true',
                      help='Monitoreo reactivo via suscripcion OPC UA')
    mode.add_argument('--write-loop', action='store_true',
                      help='Escribir WRITE_MAP con variacion temporal')
    mode.add_argument('--write',      nargs=2, metavar=('NAME', 'VALUE'),
                      help='Escribir un valor: --write NOMBRE VALOR')

    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == '__main__':
    main()
