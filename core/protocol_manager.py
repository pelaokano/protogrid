import asyncio
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from protocols.modbus_server import ModbusServer
from protocols.opcua_server import OPCUAServer
from core.historian import Historian

try:
    from protocols.mqtt_client import MQTTBidirectionalClient, MQTTCommandHandler
    MQTT_AVAILABLE = True
except ImportError:
    MQTT_AVAILABLE = False
    logging.warning("MQTT client not available - install aiomqtt")


class ProtocolManager:
    def __init__(self, database, signal_generator):
        self.db = database
        self.generator = signal_generator
        self.protocols = {}
        self.update_task = None
        self.running = False
        self.historian = Historian('simulator_history.db')
        self.mqtt_client = None
        self.mqtt_handler = None
        self.mqtt_listen_task = None

    async def initialize_protocols(self):
        protocols = self.db.get_protocols(enabled_only=True)

        for proto in protocols:
            config = json.loads(proto['config'])
            proto_type = proto['protocol_type']

            if proto_type == 'modbus_tcp':
                server = ModbusServer(
                    host=config.get('host', '0.0.0.0'),
                    port=config.get('port', 5020),
                    slave_id=config.get('slave_id', 1)
                )
                self.protocols[proto['id']] = {
                    'type': 'modbus_tcp',
                    'server': server,
                    'config': config
                }

            elif proto_type == 'mqtt':
                if MQTT_AVAILABLE:
                    mqtt_client = MQTTBidirectionalClient(
                        host=config.get('host', 'localhost'),
                        port=config.get('port', 1883),
                        client_id=config.get('client_id', 'scada_simulator')
                    )
                    self.mqtt_client = mqtt_client
                    self.mqtt_handler = MQTTCommandHandler(self.generator, self.db)
                    self.protocols[proto['id']] = {
                        'type': 'mqtt',
                        'client': mqtt_client,
                        'config': config
                    }
                else:
                    logging.error("MQTT protocol requested but aiomqtt not installed")

            elif proto_type == 'opcua':
                server = OPCUAServer(
                    host=config.get('host', '0.0.0.0'),
                    port=config.get('port', 4840),
                    namespace=config.get('namespace', 'SCADA_Simulator')
                )
                self.protocols[proto['id']] = {
                    'type': 'opcua',
                    'server': server,
                    'config': config
                }

        await self._setup_mappings()

    async def _setup_mappings(self):
        all_signals = self.db.get_signals()
        for signal in all_signals:
            await self.register_signal(
                signal['id'],
                signal['name'],
                signal['data_type'],
                signal['direction'],
                signal.get('protocol_id'),
                signal.get('address')
            )

    async def register_signal(self, signal_id, signal_name, data_type,
                               direction, protocol_id, address):
        """
        Registra el mapping de una señal en el protocolo activo.
        Llamado desde _setup_mappings al inicializar, y desde main.add_signal
        cuando se agrega una señal con los protocolos ya corriendo (bug 4).
        """
        if not protocol_id or not address:
            return
        if protocol_id not in self.protocols:
            return

        proto = self.protocols[protocol_id]

        if proto['type'] == 'modbus_tcp':
            proto['server'].add_mapping(address, data_type, signal_id)

        elif proto['type'] == 'mqtt':
            if direction == 'TX':
                proto['client'].add_publish_mapping(signal_id, address)
            else:
                async def create_rx_callback(sig_id):
                    async def callback(topic, data):
                        try:
                            value = data.get('value', 0) if isinstance(data, dict) else float(data)
                            self.db.update_signal_value(sig_id, value)
                        except Exception as e:
                            logging.error(f"Error processing RX message: {e}")
                    return callback
                callback = await create_rx_callback(signal_id)
                proto['client'].add_subscribe_callback(address, callback)

        elif proto['type'] == 'opcua':
            await proto['server'].add_signal(signal_name, data_type, signal_id)

    async def force_update(self, signal_id, value, data_type, signal_name,
                            protocol_id, address):
        """
        Escribe un valor directamente al protocolo sin esperar al update loop.
        Llamado desde main.set_manual_value cuando los protocolos están activos.
        Evita la latencia de hasta 0.5s del ciclo normal.
        """
        if protocol_id not in self.protocols:
            return

        proto = self.protocols[protocol_id]

        if proto['type'] == 'modbus_tcp':
            proto['server'].update_value(address, value, data_type)

        elif proto['type'] == 'mqtt':
            if signal_id in proto['client'].publish_mappings:
                await proto['client'].publish_signal(signal_id, value, data_type, signal_name)

        elif proto['type'] == 'opcua':
            if signal_id in proto['server'].nodes:
                await proto['server'].update_value(signal_id, value, data_type)

    async def start_all(self):
        if self.running:
            return

        for proto_id, proto in self.protocols.items():
            try:
                if proto['type'] == 'mqtt':
                    success = await proto['client'].connect()
                    if success:
                        proto['client'].add_subscribe_callback(
                            'scada/commands/breaker/+',
                            self.mqtt_handler.handle_breaker_command
                        )
                        proto['client'].add_subscribe_callback(
                            'scada/commands/setpoint/+',
                            self.mqtt_handler.handle_setpoint_command
                        )
                        proto['client'].add_subscribe_callback(
                            'scada/commands/fault/inject',
                            self.mqtt_handler.handle_fault_command
                        )
                        await proto['client'].subscribe_to_topics()
                        self.mqtt_listen_task = asyncio.create_task(
                            proto['client'].listen_commands()
                        )
                        self.db.update_protocol_status(proto_id, 'running')
                    else:
                        self.db.update_protocol_status(proto_id, 'error')
                else:
                    await proto['server'].start()
                    self.db.update_protocol_status(proto_id, 'running')
            except Exception as e:
                logging.error(f"Failed to start protocol {proto_id}: {e}")
                self.db.update_protocol_status(proto_id, 'error')

        self.running = True
        self.update_task = asyncio.create_task(self._update_loop())
        logging.info("All protocols started")

    async def stop_all(self):
        if not self.running:
            return

        self.running = False

        if self.update_task:
            self.update_task.cancel()
            try:
                await self.update_task
            except asyncio.CancelledError:
                pass

        if self.mqtt_listen_task:
            self.mqtt_listen_task.cancel()
            try:
                await self.mqtt_listen_task
            except asyncio.CancelledError:
                pass

        if self.mqtt_client:
            await self.mqtt_client.disconnect()

        for proto_id, proto in self.protocols.items():
            try:
                if proto['type'] != 'mqtt':
                    await proto['server'].stop()
                self.db.update_protocol_status(proto_id, 'stopped')
            except Exception as e:
                logging.error(f"Failed to stop protocol {proto_id}: {e}")

        self.historian.flush()
        logging.info("All protocols stopped")

    async def _update_loop(self):
        update_interval = 0.5

        while self.running:
            try:
                signals = self.db.get_signals(enabled_only=True, direction='TX')

                for signal in signals:
                    signal_id = signal['id']
                    signal_type = signal['signal_type']
                    data_type = signal['data_type']
                    config = json.loads(signal['config'])

                    value = self.generator.generate(signal_id, signal_type, data_type, config)
                    self.db.update_signal_value(signal_id, value)
                    self.historian.log_value(signal_id, value)

                    await self._update_protocols(
                        signal_id, value, data_type, signal['name'],
                        signal.get('protocol_id'), signal.get('address')
                    )

                # --- RX: leer del datastore de cada protocolo y actualizar DB ---
                rx_signals = self.db.get_signals(enabled_only=True, direction='RX')
                for signal in rx_signals:
                    protocol_id = signal.get('protocol_id')
                    address     = signal.get('address')
                    if not protocol_id or not address:
                        continue
                    proto = self.protocols.get(protocol_id)
                    if not proto:
                        continue

                    try:
                        if proto['type'] == 'modbus_tcp':
                            value = proto['server'].read_value(address, signal['data_type'])
                            if value is not None:
                                self.db.update_signal_value(signal['id'], value)
                                self.historian.log_value(signal['id'], value)

                        elif proto['type'] == 'opcua':
                            # buscar nodo por signal_id (registrado en add_signal)
                            value = await proto['server'].read_value(signal['id'])
                            if value is not None:
                                self.db.update_signal_value(signal['id'], value)
                                self.historian.log_value(signal['id'], value)

                    except Exception as e:
                        logging.debug(f"RX read error signal {signal['id']}: {e}")

                await asyncio.sleep(update_interval)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logging.error(f"Error in update loop: {e}")
                await asyncio.sleep(update_interval)

    async def _update_protocols(self, signal_id, value, data_type, signal_name='',
                                 protocol_id=None, address=None):
        if not protocol_id or not address:
            return
        if protocol_id not in self.protocols:
            return

        proto = self.protocols[protocol_id]

        if proto['type'] == 'modbus_tcp':
            proto['server'].update_value(address, value, data_type)

        elif proto['type'] == 'mqtt':
            if signal_id in proto['client'].publish_mappings:
                await proto['client'].publish_signal(signal_id, value, data_type, signal_name)

        elif proto['type'] == 'opcua':
            if signal_id in proto['server'].nodes:
                await proto['server'].update_value(signal_id, value, data_type)

    def command_breaker(self, signal_id, command):
        return self.generator.command_breaker(signal_id, command)

    def get_protocol_status(self):
        status = {}
        for proto_id, proto in self.protocols.items():
            if proto['type'] == 'mqtt':
                status[proto_id] = {
                    'type': proto['type'],
                    'running': proto['client'].running
                }
            else:
                status[proto_id] = {
                    'type': proto['type'],
                    'running': proto['server'].running if hasattr(proto['server'], 'running') else False
                }
        return status
