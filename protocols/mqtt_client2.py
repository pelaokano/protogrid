import asyncio
import json
from datetime import datetime
import logging

try:
    from aiomqtt import Client as MQTTClient
except ImportError:
    logging.warning("aiomqtt not installed. MQTT features disabled.")
    MQTTClient = None

class MQTTBidirectionalClient:
    """
    Cliente MQTT bidireccional para simulador
    - Publica señales (simulador → runtime/clientes)
    - Suscribe a comandos (runtime/clientes → simulador)
    - Requiere broker MQTT externo (Mosquitto, HiveMQ, etc.)
    """
    
    def __init__(self, host='localhost', port=1883, client_id=None):
        if MQTTClient is None:
            raise ImportError("aiomqtt not installed. Run: pip install aiomqtt")
        
        self.host = host
        self.port = port
        self.client_id = client_id or f'scada_simulator_{id(self)}'
        self.client = None
        self.running = False
        
        # Mappings
        self.publish_mappings = {}      # signal_id → topic
        self.subscribe_callbacks = {}   # topic → callback function
        
        # Estadísticas
        self.stats = {
            'messages_published': 0,
            'messages_received': 0,
            'last_publish': None,
            'last_receive': None
        }
    
    async def connect(self):
        """Conectar al broker MQTT"""
        try:
            self.client = MQTTClient(
                hostname=self.host,
                port=self.port,
                client_id=self.client_id
            )
            
            await self.client.__aenter__()
            self.running = True
            
            logging.info(f"MQTT connected to {self.host}:{self.port} as {self.client_id}")
            return True
            
        except Exception as e:
            logging.error(f"MQTT connection failed: {e}")
            logging.info("Make sure Mosquitto broker is running")
            self.running = False
            return False
    
    async def disconnect(self):
        """Desconectar del broker"""
        if self.client:
            try:
                await self.client.__aexit__(None, None, None)
                logging.info("MQTT disconnected")
            except Exception as e:
                logging.error(f"MQTT disconnect error: {e}")
        
        self.running = False
    
    def add_publish_mapping(self, signal_id, topic):
        """
        Configurar mapeo de señal a topic para publicación
        
        Args:
            signal_id: ID de señal del simulador
            topic: Topic MQTT (ej: 'scada/signals/bus1/voltage')
        """
        self.publish_mappings[signal_id] = topic
        logging.debug(f"MQTT publish mapping: signal_{signal_id} → {topic}")
    
    def add_subscribe_callback(self, topic, callback):
        """
        Registrar callback para comandos recibidos
        
        Args:
            topic: Topic MQTT a suscribir (ej: 'scada/commands/breaker/+')
            callback: Función async(data) a ejecutar al recibir mensaje
        """
        self.subscribe_callbacks[topic] = callback
        logging.debug(f"MQTT subscribe callback: {topic}")
    
    async def subscribe_to_topics(self):
        """Suscribirse a todos los topics de comandos"""
        if not self.running:
            logging.warning("MQTT not connected, cannot subscribe")
            return
        
        for topic in self.subscribe_callbacks.keys():
            try:
                await self.client.subscribe(topic)
                logging.info(f"MQTT subscribed to: {topic}")
            except Exception as e:
                logging.error(f"MQTT subscribe error for {topic}: {e}")
    
    async def publish_signal(self, signal_id, value, data_type, signal_name=None):
        """
        Publicar valor de señal en topic configurado
        
        Args:
            signal_id: ID de señal
            value: Valor a publicar
            data_type: Tipo de dato (FLOAT32, BOOL, etc.)
            signal_name: Nombre de señal (opcional)
        """
        if not self.running:
            return
        
        topic = self.publish_mappings.get(signal_id)
        if not topic:
            return
        
        try:
            payload = {
                'signal_id': signal_id,
                'signal_name': signal_name,
                'value': value,
                'type': data_type,
                'timestamp': datetime.now().isoformat(),
                'quality': 'good'
            }
            
            message = json.dumps(payload)
            await self.client.publish(topic, message, qos=1)
            
            self.stats['messages_published'] += 1
            self.stats['last_publish'] = datetime.now().isoformat()
            
        except Exception as e:
            logging.error(f"MQTT publish error: {e}")
    
    async def publish_batch(self, signals_data):
        """
        Publicar múltiples señales en batch
        
        Args:
            signals_data: Lista de dicts con {signal_id, value, data_type, signal_name}
        """
        for data in signals_data:
            await self.publish_signal(
                data['signal_id'],
                data['value'],
                data['data_type'],
                data.get('signal_name')
            )
    
    async def listen_commands(self):
        """
        Loop infinito para escuchar comandos entrantes
        Debe ejecutarse como tarea asyncio separada
        """
        if not self.running:
            logging.warning("MQTT not connected, cannot listen")
            return
        
        logging.info("MQTT command listener started")
        
        try:
            async for message in self.client.messages:
                await self._handle_message(message)
        except asyncio.CancelledError:
            logging.info("MQTT listener cancelled")
        except Exception as e:
            logging.error(f"MQTT listener error: {e}")
    
    async def _handle_message(self, message):
        """Procesar mensaje MQTT recibido"""
        topic = message.topic.value
        
        # Buscar callback registrado
        callback = None
        for pattern, cb in self.subscribe_callbacks.items():
            if self._topic_matches(topic, pattern):
                callback = cb
                break
        
        if not callback:
            logging.warning(f"No callback for topic: {topic}")
            return
        
        try:
            # Decodificar payload
            payload_str = message.payload.decode('utf-8')
            data = json.loads(payload_str)
            
            # Ejecutar callback
            await callback(topic, data)
            
            self.stats['messages_received'] += 1
            self.stats['last_receive'] = datetime.now().isoformat()
            
            logging.debug(f"MQTT command processed: {topic} = {data}")
            
        except json.JSONDecodeError:
            logging.error(f"Invalid JSON in MQTT message: {message.payload}")
        except Exception as e:
            logging.error(f"Error processing MQTT command: {e}")
    
    def _topic_matches(self, topic, pattern):
        """Verificar si topic coincide con patrón (soporta wildcards + y #)"""
        topic_parts = topic.split('/')
        pattern_parts = pattern.split('/')
        
        if len(topic_parts) != len(pattern_parts) and '#' not in pattern:
            return False
        
        for t_part, p_part in zip(topic_parts, pattern_parts):
            if p_part == '#':
                return True
            if p_part == '+':
                continue
            if t_part != p_part:
                return False
        
        return True
    
    def get_status(self):
        """Obtener estado de conexión y estadísticas"""
        return {
            'connected': self.running,
            'host': self.host,
            'port': self.port,
            'client_id': self.client_id,
            'publish_mappings': len(self.publish_mappings),
            'subscribe_topics': len(self.subscribe_callbacks),
            'stats': self.stats
        }
    
    def clear_mappings(self):
        """Limpiar todos los mappings"""
        self.publish_mappings.clear()
        self.subscribe_callbacks.clear()
        logging.info("MQTT mappings cleared")


class MQTTCommandHandler:
    """
    Manejador de comandos MQTT recibidos
    Convierte mensajes MQTT en acciones del simulador
    """
    
    def __init__(self, signal_generator, database):
        self.generator = signal_generator
        self.db = database
    
    async def handle_breaker_command(self, topic, data):
        """
        Manejar comando de breaker
        
        Topic: scada/commands/breaker/{breaker_name}
        Data: {'value': 0|1|2}  # 0=OPEN, 1=CLOSE, 2=TOGGLE
        """
        try:
            # Extraer nombre de breaker del topic
            breaker_name = topic.split('/')[-1]
            
            # Buscar signal_id por nombre
            signal_id = self._find_signal_id_by_name(f'BREAKER_{breaker_name.upper()}')
            
            if signal_id is None:
                logging.warning(f"Breaker signal not found: {breaker_name}")
                return
            
            command = data.get('value', 2)
            
            if command == 0:
                self.generator.set_breaker_state(signal_id, 'OPEN')
                logging.info(f"Breaker {breaker_name} → OPEN")
            elif command == 1:
                self.generator.set_breaker_state(signal_id, 'CLOSED')
                logging.info(f"Breaker {breaker_name} → CLOSED")
            elif command == 2:
                self.generator.command_breaker(signal_id, 'TOGGLE')
                logging.info(f"Breaker {breaker_name} → TOGGLE")
            
        except Exception as e:
            logging.error(f"Error handling breaker command: {e}")
    
    async def handle_setpoint_command(self, topic, data):
        """
        Manejar comando de setpoint
        
        Topic: scada/commands/setpoint/{signal_name}
        Data: {'value': 135.0}
        """
        try:
            signal_name = topic.split('/')[-1]
            value = float(data.get('value', 0))
            
            signal_id = self._find_signal_id_by_name(signal_name.upper())
            
            if signal_id is None:
                logging.warning(f"Setpoint signal not found: {signal_name}")
                return
            
            # Para señales tipo 'manual', actualizar valor
            self.generator.set_manual_value(signal_id, value)
            logging.info(f"Setpoint {signal_name} = {value}")
            
        except Exception as e:
            logging.error(f"Error handling setpoint command: {e}")
    
    async def handle_fault_command(self, topic, data):
        """
        Manejar comando de inyección de falla
        
        Topic: scada/commands/fault/inject
        Data: {'signal_id': 2, 'value': 5000.0, 'duration': 10}
        """
        try:
            signal_id = data.get('signal_id')
            fault_value = data.get('value')
            duration = data.get('duration', 0)  # segundos
            
            if signal_id and fault_value:
                # Guardar valor original
                original_config = self.generator.get_signal_config(signal_id)
                
                # Inyectar falla
                self.generator.set_manual_value(signal_id, fault_value)
                logging.info(f"Fault injected: signal_{signal_id} = {fault_value}")
                
                # Si tiene duración, programar restauración
                if duration > 0:
                    await asyncio.sleep(duration)
                    self.generator.restore_signal_config(signal_id, original_config)
                    logging.info(f"Fault cleared: signal_{signal_id}")
            
        except Exception as e:
            logging.error(f"Error handling fault command: {e}")
    
    def _find_signal_id_by_name(self, name):
        """Buscar signal_id por nombre"""
        signals = self.db.get_signals()
        for signal in signals:
            if signal['name'].upper() == name:
                return signal['id']
        return None
