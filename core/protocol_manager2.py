import asyncio
import json
import logging
import sys
from pathlib import Path

# Agregar directorio padre al path para imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from protocols.modbus_server import ModbusServer
from protocols.opcua_server import OPCUAServer
from core.historian import Historian

# Importar MQTT client si está disponible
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
        
        # Historian para almacenamiento de históricos
        self.historian = Historian('simulator_history.db')
        
        # MQTT bidireccional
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
                    # Cliente MQTT bidireccional
                    mqtt_client = MQTTBidirectionalClient(
                        host=config.get('host', 'localhost'),
                        port=config.get('port', 1883),
                        client_id=config.get('client_id', 'scada_simulator')
                    )
                    
                    # Guardar referencia global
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
        """Configurar mappings usando protocol_id y address directos de las señales"""
        # Obtener todas las señales (TX y RX)
        all_signals = self.db.get_signals()
        
        for signal in all_signals:
            protocol_id = signal.get('protocol_id')
            address = signal.get('address')
            
            # Si la señal no tiene protocolo asociado, saltar
            if not protocol_id or not address:
                continue
            
            # Si el protocolo no está inicializado, saltar
            if protocol_id not in self.protocols:
                continue
            
            proto = self.protocols[protocol_id]
            signal_id = signal['id']
            data_type = signal['data_type']
            signal_name = signal['name']
            direction = signal['direction']
            
            # Configurar mapping según tipo de protocolo
            if proto['type'] == 'modbus_tcp':
                proto['server'].add_mapping(address, data_type, signal_id)
            
            elif proto['type'] == 'mqtt':
                # TX: Publicar señal en topic
                if direction == 'TX':
                    proto['client'].add_publish_mapping(signal_id, address)
                else:  # RX
                    # Crear callback que actualice valor de señal cuando llega mensaje
                    async def create_rx_callback(sig_id):
                        async def callback(topic, data):
                            try:
                                # Extraer valor del mensaje
                                if isinstance(data, dict):
                                    value = data.get('value', 0)
                                else:
                                    value = float(data)
                                
                                # Actualizar valor en DB
                                self.db.update_signal_value(sig_id, value)
                                logging.info(f"RX signal {sig_id} updated: {value} from {topic}")
                            except Exception as e:
                                logging.error(f"Error processing RX message: {e}")
                        return callback
                    
                    callback = await create_rx_callback(signal_id)
                    proto['client'].add_subscribe_callback(address, callback)
            
            elif proto['type'] == 'opcua':
                await proto['server'].add_signal(signal_name, data_type, signal_id)
    
    async def start_all(self):
        if self.running:
            return
        
        for proto_id, proto in self.protocols.items():
            try:
                if proto['type'] == 'mqtt':
                    # Conectar MQTT
                    success = await proto['client'].connect()
                    if success:
                        # Configurar suscripciones a comandos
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
                        
                        # Iniciar listener de comandos
                        self.mqtt_listen_task = asyncio.create_task(
                            proto['client'].listen_commands()
                        )
                        
                        self.db.update_protocol_status(proto_id, 'running')
                    else:
                        self.db.update_protocol_status(proto_id, 'error')
                else:
                    # Modbus/OPC UA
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
        
        # Detener MQTT listener
        if self.mqtt_listen_task:
            self.mqtt_listen_task.cancel()
            try:
                await self.mqtt_listen_task
            except asyncio.CancelledError:
                pass
        
        # Desconectar MQTT
        if self.mqtt_client:
            await self.mqtt_client.disconnect()
        
        for proto_id, proto in self.protocols.items():
            try:
                if proto['type'] != 'mqtt':
                    await proto['server'].stop()
                self.db.update_protocol_status(proto_id, 'stopped')
            except Exception as e:
                logging.error(f"Failed to stop protocol {proto_id}: {e}")
        
        # Flush historian
        self.historian.flush()
        
        logging.info("All protocols stopped")
    
    async def _update_loop(self):
        update_interval = 0.5
        
        while self.running:
            try:
                # Solo actualizar señales TX (las que el simulador genera)
                # Las RX se actualizan solo cuando llegan datos externos
                signals = self.db.get_signals(enabled_only=True, direction='TX')
                
                for signal in signals:
                    signal_id = signal['id']
                    signal_type = signal['signal_type']
                    data_type = signal['data_type']
                    config = json.loads(signal['config'])
                    
                    value = self.generator.generate(signal_id, signal_type, data_type, config)
                    
                    self.db.update_signal_value(signal_id, value)
                    
                    # Guardar en histórico
                    self.historian.log_value(signal_id, value)
                    
                    await self._update_protocols(signal_id, value, data_type, signal['name'])
                
                await asyncio.sleep(update_interval)
            
            except asyncio.CancelledError:
                break
            except Exception as e:
                logging.error(f"Error in update loop: {e}")
                await asyncio.sleep(update_interval)
    
    async def _update_protocols(self, signal_id, value, data_type, signal_name=''):
        mappings = self.db.get_mappings()
        
        for mapping in mappings:
            if mapping['signal_id'] != signal_id:
                continue
            
            protocol_id = mapping['protocol_id']
            if protocol_id not in self.protocols:
                continue
            
            proto = self.protocols[protocol_id]
            address = mapping['address']
            
            if proto['type'] == 'modbus_tcp':
                proto['server'].update_value(address, value, data_type)
            
            elif proto['type'] == 'mqtt':
                # Publicar en MQTT
                await proto['client'].publish_signal(
                    signal_id, value, data_type, signal_name
                )
            
            elif proto['type'] == 'opcua':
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
