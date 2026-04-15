"""
test_mqtt.py - Test MQTT TX/RX for ProtoGrid
Verifica:
  1. Conexion al broker Mosquitto
  2. TX: publicacion de senales generadas -> suscriptor externo las recibe
  3. RX: publicador externo envia comando -> ProtoGrid lo procesa
  4. Bidireccional: TX+RX simultaneo
"""

import asyncio
import json
import time
import logging
import sys
from pathlib import Path

if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

sys.path.insert(0, str(Path(__file__).parent))

from protocols.mqtt_client import MQTTBidirectionalClient
from core.signal_generator import SignalGenerator
from core.database import SimulatorDB

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
log = logging.getLogger(__name__)

BROKER_HOST = 'localhost'
BROKER_PORT = 1883

# ============================================================
# Test 1: Conexion basica
# ============================================================
async def test_connection():
    log.info("=" * 60)
    log.info("TEST 1: Conexion al broker")
    log.info("=" * 60)

    client = MQTTBidirectionalClient(
        host=BROKER_HOST, port=BROKER_PORT, client_id='test_conn'
    )
    ok = await client.connect()
    assert ok, "Fallo conexion al broker"
    log.info(f"Status: {client.get_status()}")
    await client.disconnect()
    log.info("PASS: conexion/desconexion OK\n")


# ============================================================
# Test 2: TX - Publicar senales, verificar con suscriptor
# ============================================================
async def test_tx():
    log.info("=" * 60)
    log.info("TEST 2: TX - Publicacion de senales")
    log.info("=" * 60)

    received = []

    # Suscriptor independiente que captura mensajes
    subscriber = MQTTBidirectionalClient(
        host=BROKER_HOST, port=BROKER_PORT, client_id='test_sub'
    )
    await subscriber.connect()

    async def on_message(topic, data):
        received.append({'topic': topic, 'data': data})
        log.info(f"  SUB recibido: {topic} -> value={data.get('value', '?')}")

    subscriber.add_subscribe_callback('scada/signals/#', on_message)
    await subscriber.subscribe_to_topics()
    listen_task = asyncio.create_task(subscriber.listen_commands())

    # Esperar a que la suscripcion se establezca
    await asyncio.sleep(0.5)

    # Publisher (simula ProtoGrid TX)
    publisher = MQTTBidirectionalClient(
        host=BROKER_HOST, port=BROKER_PORT, client_id='test_pub'
    )
    await publisher.connect()

    # Configurar mappings TX
    publisher.add_publish_mapping(1, 'scada/signals/bus1/voltage')
    publisher.add_publish_mapping(2, 'scada/signals/line/current')
    publisher.add_publish_mapping(3, 'scada/signals/setpoint/power')

    # Generar y publicar senales
    gen = SignalGenerator()
    signals_config = [
        (1, 'sinusoidal', 'FLOAT32', {'amplitude': 2.0, 'offset': 132.0, 'period': 30.0, 'phase': 0}),
        (2, 'ramp', 'FLOAT32', {'start': 0, 'end': 500, 'duration': 60, 'repeat': True}),
        (3, 'manual', 'FLOAT32', {'default': 50.0}),
    ]

    gen.set_manual_value(3, 75.5)

    n_cycles = 5
    for i in range(n_cycles):
        for sig_id, sig_type, data_type, config in signals_config:
            value = gen.generate(sig_id, sig_type, data_type, config)
            await publisher.publish_signal(sig_id, value, data_type, f'signal_{sig_id}')
        await asyncio.sleep(0.3)

    # Dar tiempo al subscriber
    await asyncio.sleep(1.0)
    listen_task.cancel()
    try:
        await listen_task
    except asyncio.CancelledError:
        pass

    await publisher.disconnect()
    await subscriber.disconnect()

    expected = n_cycles * len(signals_config)
    log.info(f"Publicados: {expected}, Recibidos: {len(received)}")
    assert len(received) >= expected * 0.8, f"Pocos mensajes: {len(received)}/{expected}"

    # Verificar estructura del payload
    sample = received[0]['data']
    assert 'value' in sample, "Falta campo 'value'"
    assert 'timestamp' in sample, "Falta campo 'timestamp'"
    assert 'quality' in sample, "Falta campo 'quality'"
    log.info(f"Payload ejemplo: {json.dumps(sample, indent=2)}")
    log.info("PASS: TX funciona correctamente\n")


# ============================================================
# Test 3: RX - Recibir comandos externos
# ============================================================
async def test_rx():
    log.info("=" * 60)
    log.info("TEST 3: RX - Recepcion de comandos")
    log.info("=" * 60)

    rx_values = {}

    # Simular el lado ProtoGrid (receptor)
    receiver = MQTTBidirectionalClient(
        host=BROKER_HOST, port=BROKER_PORT, client_id='test_rx_recv'
    )
    await receiver.connect()

    async def on_breaker_cmd(topic, data):
        rx_values[topic] = data
        log.info(f"  RX breaker: {topic} -> {data}")

    async def on_setpoint_cmd(topic, data):
        rx_values[topic] = data
        log.info(f"  RX setpoint: {topic} -> {data}")

    async def on_generic_rx(topic, data):
        rx_values[topic] = data
        log.info(f"  RX generico: {topic} -> {data}")

    receiver.add_subscribe_callback('scada/commands/breaker/+', on_breaker_cmd)
    receiver.add_subscribe_callback('scada/commands/setpoint/+', on_setpoint_cmd)
    receiver.add_subscribe_callback('scada/commands/external/#', on_generic_rx)
    await receiver.subscribe_to_topics()
    listen_task = asyncio.create_task(receiver.listen_commands())

    await asyncio.sleep(0.5)

    # Publicador externo (simula SCADA remoto enviando comandos)
    sender = MQTTBidirectionalClient(
        host=BROKER_HOST, port=BROKER_PORT, client_id='test_rx_send'
    )
    await sender.connect()

    # Comando: abrir breaker
    breaker_topic = 'scada/commands/breaker/52B1'
    breaker_payload = json.dumps({'value': 0, 'source': 'remote_scada'})
    await sender.client.publish(breaker_topic, breaker_payload, qos=1)
    log.info(f"  Enviado: {breaker_topic} -> OPEN")

    await asyncio.sleep(0.3)

    # Comando: cerrar breaker
    breaker_payload = json.dumps({'value': 1, 'source': 'remote_scada'})
    await sender.client.publish(breaker_topic, breaker_payload, qos=1)
    log.info(f"  Enviado: {breaker_topic} -> CLOSE")

    await asyncio.sleep(0.3)

    # Comando: setpoint
    sp_topic = 'scada/commands/setpoint/voltage'
    sp_payload = json.dumps({'value': 138.5, 'source': 'remote_scada'})
    await sender.client.publish(sp_topic, sp_payload, qos=1)
    log.info(f"  Enviado: {sp_topic} -> 138.5")

    await asyncio.sleep(0.3)

    # Comando generico a topic RX
    ext_topic = 'scada/commands/external/setpoint1'
    ext_payload = json.dumps({'value': 42.0, 'signal_id': 7})
    await sender.client.publish(ext_topic, ext_payload, qos=1)
    log.info(f"  Enviado: {ext_topic} -> 42.0")

    await asyncio.sleep(1.0)
    listen_task.cancel()
    try:
        await listen_task
    except asyncio.CancelledError:
        pass

    await sender.disconnect()
    await receiver.disconnect()

    log.info(f"Comandos recibidos: {len(rx_values)}")
    assert len(rx_values) >= 3, f"Faltan comandos: {len(rx_values)}/4"
    log.info("PASS: RX funciona correctamente\n")


# ============================================================
# Test 4: Bidireccional - TX y RX simultaneo
# ============================================================
async def test_bidirectional():
    log.info("=" * 60)
    log.info("TEST 4: Bidireccional TX+RX simultaneo")
    log.info("=" * 60)

    tx_received = []
    rx_received = []

    # Cliente ProtoGrid: publica TX y escucha RX
    protogrid = MQTTBidirectionalClient(
        host=BROKER_HOST, port=BROKER_PORT, client_id='protogrid_bidir'
    )
    await protogrid.connect()

    # TX mappings
    protogrid.add_publish_mapping(1, 'scada/signals/voltage')
    protogrid.add_publish_mapping(2, 'scada/signals/current')

    # RX callbacks
    async def on_rx(topic, data):
        rx_received.append({'topic': topic, 'data': data})
        log.info(f"  ProtoGrid RX: {topic} -> {data.get('value', '?')}")

    protogrid.add_subscribe_callback('scada/commands/#', on_rx)
    await protogrid.subscribe_to_topics()
    listen_task = asyncio.create_task(protogrid.listen_commands())

    # Cliente externo: escucha TX de ProtoGrid y envia RX
    external = MQTTBidirectionalClient(
        host=BROKER_HOST, port=BROKER_PORT, client_id='external_bidir'
    )
    await external.connect()

    async def on_tx(topic, data):
        tx_received.append({'topic': topic, 'data': data})

    external.add_subscribe_callback('scada/signals/#', on_tx)
    await external.subscribe_to_topics()
    ext_listen_task = asyncio.create_task(external.listen_commands())

    await asyncio.sleep(0.5)

    gen = SignalGenerator()

    # Ciclo bidireccional: ProtoGrid publica TX, externo envia RX
    for i in range(5):
        # TX: ProtoGrid publica
        v1 = gen.generate(1, 'sinusoidal', 'FLOAT32',
                          {'amplitude': 5.0, 'offset': 132.0, 'period': 10.0, 'phase': 0})
        v2 = gen.generate(2, 'ramp', 'FLOAT32',
                          {'start': 0, 'end': 100, 'duration': 30, 'repeat': True})
        await protogrid.publish_signal(1, v1, 'FLOAT32', 'VOLTAGE')
        await protogrid.publish_signal(2, v2, 'FLOAT32', 'CURRENT')

        # RX: externo envia comando
        cmd = json.dumps({'value': 50.0 + i * 10, 'source': 'external'})
        await external.client.publish('scada/commands/setpoint/power', cmd, qos=1)

        await asyncio.sleep(0.4)

    await asyncio.sleep(1.0)

    listen_task.cancel()
    ext_listen_task.cancel()
    try:
        await listen_task
    except asyncio.CancelledError:
        pass
    try:
        await ext_listen_task
    except asyncio.CancelledError:
        pass

    await protogrid.disconnect()
    await external.disconnect()

    log.info(f"TX recibidos por externo: {len(tx_received)}")
    log.info(f"RX recibidos por ProtoGrid: {len(rx_received)}")
    assert len(tx_received) >= 8, f"TX insuficientes: {len(tx_received)}"
    assert len(rx_received) >= 4, f"RX insuficientes: {len(rx_received)}"
    log.info("PASS: bidireccional OK\n")


# ============================================================
# Test 5: Integracion con DB (flujo completo)
# ============================================================
async def test_with_database():
    log.info("=" * 60)
    log.info("TEST 5: Integracion con DB (flujo ProtoGrid completo)")
    log.info("=" * 60)

    import tempfile, os
    db_path = os.path.join(tempfile.gettempdir(), 'test_mqtt_protogrid.db')
    if os.path.exists(db_path):
        os.remove(db_path)

    db = SimulatorDB(db_path)

    # Crear protocolo MQTT TX
    mqtt_tx_id = db.add_protocol('MQTT TX', 'mqtt', {
        'host': BROKER_HOST, 'port': BROKER_PORT, 'client_id': 'pg_tx'
    }, direction='TX')

    # Crear protocolo MQTT RX
    mqtt_rx_id = db.add_protocol('MQTT RX', 'mqtt', {
        'host': BROKER_HOST, 'port': BROKER_PORT, 'client_id': 'pg_rx'
    }, direction='RX')

    # Senales TX
    s1 = db.add_signal('VOLTAGE_BUS1', 'sinusoidal', 'FLOAT32',
                        json.dumps({'amplitude': 2.0, 'offset': 132.0, 'period': 30.0, 'phase': 0}),
                        direction='TX', protocol_id=mqtt_tx_id,
                        address='scada/test/voltage')

    s2 = db.add_signal('MANUAL_SP', 'manual', 'FLOAT32',
                        json.dumps({'default': 50.0}),
                        direction='TX', protocol_id=mqtt_tx_id,
                        address='scada/test/setpoint')

    # Senal RX
    s3 = db.add_signal('EXT_CMD', 'static', 'FLOAT32',
                        json.dumps({'default': 0.0}),
                        direction='RX', protocol_id=mqtt_rx_id,
                        address='scada/test/commands/ext')

    log.info(f"DB: protocols={mqtt_tx_id},{mqtt_rx_id} signals={s1},{s2},{s3}")

    # Verificar que la DB tiene las senales
    signals = db.get_signals()
    log.info(f"Signals en DB: {len(signals)}")
    for s in signals:
        log.info(f"  [{s['direction']}] {s['name']} -> {s['address']} (proto={s['protocol_id']})")

    # Inicializar protocol manager
    gen = SignalGenerator()
    gen.set_manual_value(s2, 75.0)

    from core.protocol_manager import ProtocolManager
    pm = ProtocolManager(db, gen)
    await pm.initialize_protocols()

    log.info(f"Protocols inicializados: {list(pm.protocols.keys())}")

    # Monitor externo
    monitor_msgs = []
    monitor = MQTTBidirectionalClient(
        host=BROKER_HOST, port=BROKER_PORT, client_id='test_monitor'
    )
    await monitor.connect()

    async def on_monitor(topic, data):
        monitor_msgs.append({'topic': topic, 'data': data})
        log.info(f"  MONITOR: {topic} = {data.get('value', '?')}")

    monitor.add_subscribe_callback('scada/test/#', on_monitor)
    await monitor.subscribe_to_topics()
    mon_task = asyncio.create_task(monitor.listen_commands())

    await asyncio.sleep(0.5)

    # Arrancar protocolos
    await pm.start_all()
    log.info("Protocol manager arrancado")

    # Dejar correr 3 segundos (6 ciclos de update_loop a 0.5s)
    await asyncio.sleep(3.0)

    # Enviar comando RX desde externo
    cmd_payload = json.dumps({'value': 99.9, 'source': 'test'})
    await monitor.client.publish('scada/test/commands/ext', cmd_payload, qos=1)
    log.info("Enviado comando RX: scada/test/commands/ext = 99.9")

    await asyncio.sleep(1.5)

    # Verificar que la senal RX se actualizo en DB
    rx_signal = [s for s in db.get_signals() if s['id'] == s3][0]
    log.info(f"Senal RX en DB: current_value={rx_signal.get('current_value', 'N/A')}")

    # Parar todo
    await pm.stop_all()
    mon_task.cancel()
    try:
        await mon_task
    except asyncio.CancelledError:
        pass
    await monitor.disconnect()

    log.info(f"Total mensajes capturados por monitor: {len(monitor_msgs)}")
    assert len(monitor_msgs) >= 4, f"Muy pocos mensajes TX: {len(monitor_msgs)}"

    # Cleanup
    os.remove(db_path)
    log.info("PASS: integracion completa OK\n")


# ============================================================
# Modo interactivo: SUB (recibir senales TX de ProtoGrid)
# ============================================================
async def mode_sub(host, port, topic):
    client = MQTTBidirectionalClient(host=host, port=port, client_id='cli_subscriber')
    ok = await client.connect()
    if not ok:
        log.error("No se pudo conectar al broker")
        return

    count = 0

    async def on_message(t, data):
        nonlocal count
        count += 1
        if isinstance(data, dict):
            val = data.get('value', '?')
            name = data.get('signal_name', '')
            qual = data.get('quality', '')
            ts = data.get('timestamp', '')
            log.info(f"[{count}] {t} | {name}={val} | q={qual} | {ts}")
        else:
            log.info(f"[{count}] {t} | {data}")

    client.add_subscribe_callback(topic, on_message)
    await client.subscribe_to_topics()
    log.info(f"SUB escuchando en {host}:{port} topic='{topic}' (Ctrl+C para salir)")
    log.info("-" * 60)

    try:
        await client.listen_commands()
    except asyncio.CancelledError:
        pass
    finally:
        await client.disconnect()
        log.info(f"Total recibidos: {count}")


# ============================================================
# Modo interactivo: PUB (enviar senales RX a ProtoGrid)
# ============================================================
async def mode_pub(host, port, topic, value, repeat, interval):
    client = MQTTBidirectionalClient(host=host, port=port, client_id='cli_publisher')
    ok = await client.connect()
    if not ok:
        log.error("No se pudo conectar al broker")
        return

    from datetime import datetime
    count = 0

    try:
        while True:
            payload = json.dumps({
                'value': value,
                'timestamp': datetime.now().isoformat(),
                'quality': 'good',
                'type': 'FLOAT32'
            })
            await client.client.publish(topic, payload, qos=1)
            count += 1
            log.info(f"[{count}] PUB {topic} = {value}")

            if not repeat:
                break
            await asyncio.sleep(interval)
    except asyncio.CancelledError:
        pass
    finally:
        await client.disconnect()
        log.info(f"Total publicados: {count}")


# ============================================================
# Main
# ============================================================

TESTS = {
    'conn':  ("Conexion",        test_connection),
    'tx':    ("TX",              test_tx),
    'rx':    ("RX",              test_rx),
    'bidir': ("Bidireccional",   test_bidirectional),
    'full':  ("Integracion DB",  test_with_database),
}


async def main(selected):
    tests = [TESTS[k] for k in selected]
    passed = 0
    failed = 0

    for name, test_fn in tests:
        try:
            await test_fn()
            passed += 1
        except Exception as e:
            log.error(f"FAIL [{name}]: {e}")
            import traceback
            traceback.print_exc()
            failed += 1

    log.info("=" * 60)
    log.info(f"RESULTADOS: {passed} passed, {failed} failed")
    log.info("=" * 60)

    return failed == 0


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(
        description='ProtoGrid MQTT Test Suite',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python test_mqtt.py --sub                                    # escuchar todo scada/#
  python test_mqtt.py --sub -t scada/signals/bus1/voltage      # escuchar un topic
  python test_mqtt.py --pub -t scada/commands/setpoint/voltage -v 138.5   # enviar una vez
  python test_mqtt.py --pub -t scada/commands/setpoint/voltage -v 50 --repeat --interval 1.0
  python test_mqtt.py --tx --rx                                # ejecutar tests TX y RX
  python test_mqtt.py --all                                    # ejecutar todos los tests
        """
    )

    # Modos interactivos
    parser.add_argument('--sub',      action='store_true', help='Suscribirse y mostrar mensajes en tiempo real')
    parser.add_argument('--pub',      action='store_true', help='Publicar un valor a un topic')
    parser.add_argument('-t',         default='scada/#',   help='Topic MQTT (default: scada/#)')
    parser.add_argument('-v',         type=float,          help='Valor a publicar (requiere --pub)')
    parser.add_argument('--repeat',   action='store_true', help='Publicar continuamente (con --pub)')
    parser.add_argument('--interval', type=float, default=1.0, help='Intervalo entre publicaciones en segundos (default: 1.0)')

    # Tests automatizados
    parser.add_argument('--conn',  action='store_true', help='Test conexion al broker')
    parser.add_argument('--tx',    action='store_true', help='Test publicacion TX')
    parser.add_argument('--rx',    action='store_true', help='Test recepcion RX')
    parser.add_argument('--bidir', action='store_true', help='Test bidireccional TX+RX')
    parser.add_argument('--full',  action='store_true', help='Test integracion completa con DB')
    parser.add_argument('--all',   action='store_true', help='Ejecutar todos los tests')

    # Conexion
    parser.add_argument('--host',  default='localhost', help='Broker host (default: localhost)')
    parser.add_argument('--port',  type=int, default=1883, help='Broker port (default: 1883)')

    args = parser.parse_args()

    globals()['BROKER_HOST'] = args.host
    globals()['BROKER_PORT'] = args.port

    # Modo SUB
    if args.sub:
        try:
            asyncio.run(mode_sub(args.host, args.port, args.t))
        except KeyboardInterrupt:
            log.info("SUB interrumpido")
        sys.exit(0)

    # Modo PUB
    if args.pub:
        if args.v is None:
            parser.error("--pub requiere -v <valor>")
        try:
            asyncio.run(mode_pub(args.host, args.port, args.t, args.v, args.repeat, args.interval))
        except KeyboardInterrupt:
            log.info("PUB interrumpido")
        sys.exit(0)

    # Tests
    flags = {k: getattr(args, k) for k in TESTS}
    selected = [k for k, v in flags.items() if v]

    if args.all or not selected:
        selected = list(TESTS.keys())

    success = asyncio.run(main(selected))
    sys.exit(0 if success else 1)
