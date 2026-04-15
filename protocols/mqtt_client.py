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
    def __init__(self, host='localhost', port=1883, client_id=None):
        if MQTTClient is None:
            raise ImportError("aiomqtt not installed. Run: pip install aiomqtt")

        self.host = host
        self.port = port
        self.client_id = client_id or f'scada_simulator_{id(self)}'
        self.client = None
        self.running = False

        self.publish_mappings = {}
        self.subscribe_callbacks = {}

        self.stats = {
            'messages_published': 0,
            'messages_received': 0,
            'last_publish': None,
            'last_receive': None
        }

    async def connect(self):
        try:
            self.client = MQTTClient(
                hostname=self.host,
                port=self.port,
                identifier=self.client_id  # 'client_id' fue renombrado a 'identifier' en aiomqtt>=1.0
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
        if self.client:
            try:
                await self.client.__aexit__(None, None, None)
                logging.info("MQTT disconnected")
            except Exception as e:
                logging.error(f"MQTT disconnect error: {e}")
        self.running = False

    def add_publish_mapping(self, signal_id, topic):
        self.publish_mappings[signal_id] = topic
        logging.debug(f"MQTT publish mapping: signal_{signal_id} -> {topic}")

    def add_subscribe_callback(self, topic, callback):
        self.subscribe_callbacks[topic] = callback
        logging.debug(f"MQTT subscribe callback: {topic}")

    async def subscribe_to_topics(self):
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
            await self.client.publish(topic, json.dumps(payload), qos=1)
            self.stats['messages_published'] += 1
            self.stats['last_publish'] = datetime.now().isoformat()
        except Exception as e:
            logging.error(f"MQTT publish error: {e}")

    async def publish_batch(self, signals_data):
        for data in signals_data:
            await self.publish_signal(
                data['signal_id'],
                data['value'],
                data['data_type'],
                data.get('signal_name')
            )

    async def listen_commands(self):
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
        topic = message.topic.value
        callback = None
        for pattern, cb in self.subscribe_callbacks.items():
            if self._topic_matches(topic, pattern):
                callback = cb
                break
        if not callback:
            logging.warning(f"No callback for topic: {topic}")
            return
        try:
            data = json.loads(message.payload.decode('utf-8'))
            await callback(topic, data)
            self.stats['messages_received'] += 1
            self.stats['last_receive'] = datetime.now().isoformat()
            logging.debug(f"MQTT command processed: {topic} = {data}")
        except json.JSONDecodeError:
            logging.error(f"Invalid JSON in MQTT message: {message.payload}")
        except Exception as e:
            logging.error(f"Error processing MQTT command: {e}")

    def _topic_matches(self, topic, pattern):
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
        self.publish_mappings.clear()
        self.subscribe_callbacks.clear()
        logging.info("MQTT mappings cleared")


class MQTTCommandHandler:
    def __init__(self, signal_generator, database):
        self.generator = signal_generator
        self.db = database

    async def handle_breaker_command(self, topic, data):
        try:
            breaker_name = topic.split('/')[-1]
            signal_id = self._find_signal_id_by_name(f'BREAKER_{breaker_name.upper()}')
            if signal_id is None:
                logging.warning(f"Breaker signal not found: {breaker_name}")
                return
            command = data.get('value', 2)
            if command == 0:
                self.generator.set_breaker_state(signal_id, 'OPEN')
            elif command == 1:
                self.generator.set_breaker_state(signal_id, 'CLOSED')
            elif command == 2:
                self.generator.command_breaker(signal_id, 'TOGGLE')
            logging.info(f"Breaker {breaker_name} command={command}")
        except Exception as e:
            logging.error(f"Error handling breaker command: {e}")

    async def handle_setpoint_command(self, topic, data):
        try:
            signal_name = topic.split('/')[-1]
            value = float(data.get('value', 0))
            signal_id = self._find_signal_id_by_name(signal_name.upper())
            if signal_id is None:
                logging.warning(f"Setpoint signal not found: {signal_name}")
                return
            self.generator.set_manual_value(signal_id, value)
            logging.info(f"Setpoint {signal_name} = {value}")
        except Exception as e:
            logging.error(f"Error handling setpoint command: {e}")

    async def handle_fault_command(self, topic, data):
        try:
            signal_id = data.get('signal_id')
            fault_value = data.get('value')
            duration = data.get('duration', 0)
            if signal_id and fault_value is not None:
                original_config = self.generator.get_signal_config(signal_id) if hasattr(self.generator, 'get_signal_config') else None
                self.generator.set_manual_value(signal_id, fault_value)
                logging.info(f"Fault injected: signal_{signal_id} = {fault_value}")
                if duration > 0 and original_config is not None:
                    await asyncio.sleep(duration)
                    self.generator.restore_signal_config(signal_id, original_config)
                    logging.info(f"Fault cleared: signal_{signal_id}")
        except Exception as e:
            logging.error(f"Error handling fault command: {e}")

    def _find_signal_id_by_name(self, name):
        signals = self.db.get_signals()
        for signal in signals:
            if signal['name'].upper() == name:
                return signal['id']
        return None
