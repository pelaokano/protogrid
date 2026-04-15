"""
Test cliente Modbus TCP para ProtoGrid simulator.

Modos:
    python test_modbus.py                           leer una vez
    python test_modbus.py --monitor                 leer periodicamente
    python test_modbus.py --write                   escribir WRITE_MAP una vez
    python test_modbus.py --write-loop              escribir WRITE_MAP fijo periodicamente
    python test_modbus.py --write-monitor           escribir WRITE_MAP + leer periodicamente
    python test_modbus.py --vary                    escribir senales con variacion en el tiempo
    python test_modbus.py --vary --signals VA P F   subconjunto de senales variables
    python test_modbus.py --set 40001:FLOAT32:135.5 escritura ad-hoc unica
    python test_modbus.py --set 40001:FLOAT32:135.5 --write-loop
    python test_modbus.py --interval 0.5
"""

import argparse
import math
import random
import struct
import time

from pymodbus.client import ModbusTcpClient


HOST     = 'localhost'
PORT     = 5020
SLAVE_ID = 1

BREAKER_STATES = {0: 'OPEN', 1: 'CLOSED', 2: 'TRANSITIONING', 3: 'UNDEFINED'}

# ---------------------------------------------------------------------------
# Mapa de registros para lectura
# (address, data_type, nombre, descripcion)
# ---------------------------------------------------------------------------
REGISTER_MAP = [
    (100,   'UINT16',  'BREAKER_52B1',     'Estado breaker (0=OPEN 1=CLOSED 2=TRANS)'),
    (101,   'UINT16',  'BREAKER_52B2',     'Estado breaker 2'),
    (102,   'UINT16',  'BREAKER_52B3',     'Estado breaker 3'),
    (40001, 'FLOAT32', 'VOLTAGE_A',        'Tension fase A kV'),
    (40003, 'FLOAT32', 'VOLTAGE_B',        'Tension fase B kV'),
    (40005, 'FLOAT32', 'VOLTAGE_C',        'Tension fase C kV'),
    (40007, 'FLOAT32', 'CURRENT_A',        'Corriente fase A A'),
    (40009, 'FLOAT32', 'CURRENT_B',        'Corriente fase B A'),
    (40011, 'FLOAT32', 'CURRENT_C',        'Corriente fase C A'),
    (40013, 'FLOAT32', 'ACTIVE_POWER',     'Potencia activa MW'),
    (40015, 'FLOAT32', 'REACTIVE_POWER',   'Potencia reactiva MVAr'),
    (40017, 'FLOAT32', 'FREQUENCY',        'Frecuencia Hz'),
    (40019, 'INT16',   'TEMP_AMBIENT',     'Temperatura ambiente C'),
    (200,   'BOOL',    'DIGITAL_OUT_1',    'Salida digital 1'),
    (201,   'BOOL',    'DIGITAL_OUT_2',    'Salida digital 2'),
    (202,   'BOOL',    'ALARM_OV',         'Alarma sobretension'),
]

# Escritura fija para --write y --write-loop
WRITE_MAP = [
    (40001, 'FLOAT32', 132.0),
    (40007, 'FLOAT32', 500.0),
    (40013, 'FLOAT32', 65.0),
    (200,   'BOOL',    1),
]

# ---------------------------------------------------------------------------
# Senales con variacion en el tiempo para --vary
#
# Cada entrada: (key, address, data_type, pattern, params)
#
# Patrones:
#   sine     oscilacion senoidal    center, amplitude, period_s
#   ramp     rampa ciclica          min, max, period_s
#   step     alternancia de valores values (list), dwell_s
#   noise    ruido gaussiano        center, std
#   constant valor fijo             value
# ---------------------------------------------------------------------------
VARY_MAP = [
    ('VA', 40001, 'FLOAT32', 'sine',     {'center': 132.0, 'amplitude': 5.0,  'period_s': 20.0}),
    ('VB', 40003, 'FLOAT32', 'sine',     {'center': 131.5, 'amplitude': 4.5,  'period_s': 22.0}),
    ('VC', 40005, 'FLOAT32', 'sine',     {'center': 132.5, 'amplitude': 5.5,  'period_s': 18.0}),
    ('IA', 40007, 'FLOAT32', 'ramp',     {'min': 400.0,    'max': 650.0,      'period_s': 30.0}),
    ('IB', 40009, 'FLOAT32', 'noise',    {'center': 510.0, 'std': 15.0}),
    ('IC', 40011, 'FLOAT32', 'noise',    {'center': 495.0, 'std': 12.0}),
    ('P',  40013, 'FLOAT32', 'sine',     {'center': 65.0,  'amplitude': 10.0, 'period_s': 40.0}),
    ('Q',  40015, 'FLOAT32', 'sine',     {'center': 20.0,  'amplitude': 8.0,  'period_s': 35.0}),
    ('F',  40017, 'FLOAT32', 'noise',    {'center': 50.0,  'std': 0.02}),
    ('T',  40019, 'INT16',   'ramp',     {'min': 15,       'max': 40,         'period_s': 120.0}),
    ('D1', 200,   'BOOL',    'step',     {'values': [0, 1],                   'dwell_s': 5.0}),
    ('D2', 201,   'BOOL',    'step',     {'values': [0, 0, 1],               'dwell_s': 3.0}),
    ('AO', 202,   'BOOL',    'constant', {'value': 0}),
]


# ---------------------------------------------------------------------------
# Generadores de valor
# ---------------------------------------------------------------------------

def _generate(pattern, params, t):
    if pattern == 'sine':
        phase = 2 * math.pi * t / params['period_s']
        return params['center'] + params['amplitude'] * math.sin(phase)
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


def _cast(value, data_type):
    if data_type == 'FLOAT32':
        return float(value)
    if data_type == 'BOOL':
        return int(bool(int(round(value))))
    return int(round(value))


# ---------------------------------------------------------------------------
# Codec
# ---------------------------------------------------------------------------

def decode(registers, data_type):
    if data_type == 'FLOAT32':
        return struct.unpack('>f', struct.pack('>HH', *registers))[0]
    if data_type == 'INT16':
        return struct.unpack('>h', struct.pack('>H', registers[0]))[0]
    if data_type == 'UINT16':
        return registers[0]
    if data_type == 'INT32':
        return struct.unpack('>i', struct.pack('>HH', *registers))[0]
    if data_type == 'UINT32':
        return struct.unpack('>I', struct.pack('>HH', *registers))[0]
    raise ValueError(f'data_type desconocido: {data_type}')


def encode(value, data_type):
    if data_type == 'FLOAT32':
        return list(struct.unpack('>HH', struct.pack('>f', float(value))))
    if data_type == 'INT16':
        return [struct.unpack('>H', struct.pack('>h', int(value)))[0]]
    if data_type == 'UINT16':
        return [int(value)]
    if data_type == 'INT32':
        return list(struct.unpack('>HH', struct.pack('>i', int(value))))
    if data_type == 'UINT32':
        return list(struct.unpack('>HH', struct.pack('>I', int(value))))
    raise ValueError(f'data_type desconocido: {data_type}')


# ---------------------------------------------------------------------------
# Primitivas Modbus
# ---------------------------------------------------------------------------

def read_register(client, address, data_type, slave):
    if data_type == 'BOOL':
        result = client.read_coils(address, count=1, slave=slave)
        if result.isError():
            return None, str(result)
        return int(result.bits[0]), None
    count = 2 if data_type in ('FLOAT32', 'INT32', 'UINT32') else 1
    result = client.read_holding_registers(address, count=count, slave=slave)
    if result.isError():
        return None, str(result)
    return decode(result.registers, data_type), None


def write_register(client, address, data_type, value, slave):
    if data_type == 'BOOL':
        result = client.write_coil(address, bool(int(value)), slave=slave)
        return not result.isError()
    regs = encode(value, data_type)
    if len(regs) == 1:
        result = client.write_register(address, regs[0], slave=slave)
    else:
        result = client.write_registers(address, regs, slave=slave)
    return not result.isError()


# ---------------------------------------------------------------------------
# Formato
# ---------------------------------------------------------------------------

def format_value(value, name, data_type):
    if data_type == 'FLOAT32':
        return f'{value:.4f}'
    if data_type == 'BOOL':
        return f'{value}  ({"True" if value else "False"})'
    if name == 'BREAKER_52B1':
        return f'{value}  ({BREAKER_STATES.get(int(value), "?")})'
    return str(value)


def _name_for(address):
    return next((r[2] for r in REGISTER_MAP if r[0] == address), str(address))


# ---------------------------------------------------------------------------
# Modos de operacion
# ---------------------------------------------------------------------------

def read_all(client, slave):
    print(f"\n{'Nombre':<22} {'Addr':>6} {'Tipo':<10} {'Valor':<30} Descripcion")
    print('-' * 95)
    for address, data_type, name, desc in REGISTER_MAP:
        value, err = read_register(client, address, data_type, slave)
        if err:
            print(f"{name:<22} {address:>6} {data_type:<10} ERROR: {err}")
        else:
            val_str = format_value(value, name, data_type)
            print(f"{name:<22} {address:>6} {data_type:<10} {val_str:<30} {desc}")


def do_write(client, write_map, slave, label=''):
    prefix = f'[{label}] ' if label else ''
    print(f"\n{prefix}Escribiendo {len(write_map)} registro(s):")
    for address, data_type, value in write_map:
        ok = write_register(client, address, data_type, value, slave)
        name = _name_for(address)
        print(f"  {name:<22} addr={address:<6} type={data_type:<8} value={value} -> {'OK' if ok else 'FAIL'}")


def write_once(client, write_map, slave):
    do_write(client, write_map, slave)
    print("\nLeyendo despues de escritura:")
    read_all(client, slave)


def write_loop(client, write_map, slave, interval):
    """
    Escribe write_map cada interval segundos.
    Si la direccion tiene entrada en VARY_MAP, el valor se calcula
    en funcion del tiempo transcurrido (t). Si no, usa el valor fijo.
    """
    vary_lookup = {addr: (pattern, params) for _, addr, _, pattern, params in VARY_MAP}
    t0 = time.monotonic()
    print(f"\nEscritura periodica variable (interval={interval}s) — Ctrl+C para salir")
    iteration = 0
    try:
        while True:
            t = time.monotonic() - t0
            iteration += 1
            resolved = []
            for address, data_type, default_value in write_map:
                if address in vary_lookup:
                    pattern, params = vary_lookup[address]
                    value = _cast(_generate(pattern, params, t), data_type)
                else:
                    value = default_value
                resolved.append((address, data_type, value))
            do_write(client, resolved, slave, label=f"{time.strftime('%H:%M:%S')} t={t:.1f}s")
            time.sleep(interval)
    except KeyboardInterrupt:
        print(f"\nDetenido tras {iteration} iteracion(es).")


def write_monitor(client, write_map, slave, interval):
    """Escribe write_map con valores variables + lee estado cada interval segundos."""
    vary_lookup = {addr: (pattern, params) for _, addr, _, pattern, params in VARY_MAP}
    t0 = time.monotonic()
    print(f"\nEscritura variable + monitoreo (interval={interval}s) — Ctrl+C para salir")
    iteration = 0
    try:
        while True:
            t = time.monotonic() - t0
            iteration += 1
            resolved = []
            for address, data_type, default_value in write_map:
                if address in vary_lookup:
                    pattern, params = vary_lookup[address]
                    value = _cast(_generate(pattern, params, t), data_type)
                else:
                    value = default_value
                resolved.append((address, data_type, value))
            print(f"\n[{time.strftime('%H:%M:%S')}] t={t:.1f}s  iteracion {iteration}")
            do_write(client, resolved, slave)
            read_all(client, slave)
            time.sleep(interval)
    except KeyboardInterrupt:
        print(f"\nDetenido tras {iteration} iteracion(es).")


def monitor(client, slave, interval):
    print(f"\nMonitoreo continuo (interval={interval}s) — Ctrl+C para salir")
    try:
        while True:
            print(f"\n[{time.strftime('%H:%M:%S')}]")
            read_all(client, slave)
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nMonitoreo detenido.")


def vary_loop(client, slave, interval, keys_filter=None):
    """
    Escribe senales con variacion en el tiempo segun VARY_MAP.
    t = segundos transcurridos desde inicio (time.monotonic).
    keys_filter: lista de keys a incluir (None = todas).
    """
    active = [e for e in VARY_MAP if keys_filter is None or e[0] in keys_filter]
    if not active:
        print(f"Ninguna senal coincide con el filtro: {keys_filter}")
        return

    print(f"\nEscritura variable (interval={interval}s) — Ctrl+C para salir")
    print(f"Senales activas: {[e[0] for e in active]}")

    t0 = time.monotonic()
    iteration = 0
    try:
        while True:
            t = time.monotonic() - t0
            iteration += 1
            print(f"\n[{time.strftime('%H:%M:%S')}] t={t:.1f}s  iter={iteration}")
            print(f"  {'Key':<5} {'Nombre':<22} {'Addr':>6} {'Tipo':<10} {'Patron':<10} Valor")
            print(f"  {'-'*68}")
            for key, address, data_type, pattern, params in active:
                raw   = _generate(pattern, params, t)
                value = _cast(raw, data_type)
                ok    = write_register(client, address, data_type, value, slave)
                name  = _name_for(address)
                fmt   = f'{value:.4f}' if data_type == 'FLOAT32' else str(value)
                print(f"  {key:<5} {name:<22} {address:>6} {data_type:<10} {pattern:<10} {fmt}  {'OK' if ok else 'FAIL'}")
            time.sleep(interval)
    except KeyboardInterrupt:
        print(f"\nDetenido tras {iteration} iteracion(es), t={time.monotonic()-t0:.1f}s")


# ---------------------------------------------------------------------------
# Parsing de --set
# ---------------------------------------------------------------------------

def parse_set(specs):
    valid_types = {'BOOL', 'INT16', 'UINT16', 'INT32', 'UINT32', 'FLOAT32'}
    write_map = []
    for spec in specs:
        parts = spec.split(':')
        if len(parts) != 3:
            raise argparse.ArgumentTypeError(
                f"--set requiere ADDR:TYPE:VALUE, recibido: '{spec}'"
            )
        addr_str, dtype, val_str = parts
        if dtype not in valid_types:
            raise argparse.ArgumentTypeError(
                f"Tipo '{dtype}' no valido. Opciones: {', '.join(sorted(valid_types))}"
            )
        addr  = int(addr_str)
        value = float(val_str) if dtype == 'FLOAT32' else int(val_str)
        write_map.append((addr, dtype, value))
    return write_map


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description='Test Modbus TCP - ProtoGrid simulator',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--host',     default=HOST)
    parser.add_argument('--port',     type=int,   default=PORT)
    parser.add_argument('--slave',    type=int,   default=SLAVE_ID)
    parser.add_argument('--interval', type=float, default=1.0,
                        help='Intervalo en segundos (default 1.0)')

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--write',         action='store_true')
    mode.add_argument('--monitor',       action='store_true')
    mode.add_argument('--write-loop',    action='store_true')
    mode.add_argument('--write-monitor', action='store_true')
    mode.add_argument('--vary',          action='store_true',
                      help='Escribir senales con variacion temporal (VARY_MAP)')

    parser.add_argument('--signals', nargs='+', metavar='KEY',
                        help=(
                            'Con --vary: keys a activar. '
                            f'Disponibles: {[e[0] for e in VARY_MAP]}'
                        ))
    parser.add_argument('--set', metavar='ADDR:TYPE:VALUE', nargs='+')

    args = parser.parse_args()

    if args.set:
        try:
            write_map = parse_set(args.set)
        except argparse.ArgumentTypeError as e:
            parser.error(str(e))
    else:
        write_map = WRITE_MAP

    client = ModbusTcpClient(host=args.host, port=args.port)
    if not client.connect():
        print(f"No se pudo conectar a {args.host}:{args.port}")
        return

    print(f"Conectado a {args.host}:{args.port} slave={args.slave}")

    try:
        if args.write:
            write_once(client, write_map, args.slave)
        elif args.monitor:
            monitor(client, args.slave, args.interval)
        elif args.write_loop:
            write_loop(client, write_map, args.slave, args.interval)
        elif args.write_monitor:
            write_monitor(client, write_map, args.slave, args.interval)
        elif args.vary:
            vary_loop(client, args.slave, args.interval, keys_filter=args.signals)
        elif args.set:
            write_once(client, write_map, args.slave)
        else:
            read_all(client, args.slave)
    finally:
        client.close()
        print("\nConexion cerrada.")


if __name__ == '__main__':
    main()
