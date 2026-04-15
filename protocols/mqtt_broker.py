import asyncio
import json
from datetime import datetime
from hbmqtt.broker import Broker
from hbmqtt.client import MQTTClient
import logging

class MQTTBroker:
    def __init__(self, host='0.0.0.0', port=1883):
        self.host = host
        self.port = port
        self.running = False
        self.broker = None
        self.client = None
        self.mappings = {}
        self.config = {
            'listeners': {
                'default': {
                    'type': 'tcp',
                    'bind': f'{host}:{port}'
                }
            },
            'sys_interval': 10,
            'auth': {
                'allow-anonymous': True
            }
        }
    
    async def start(self):
        if self.running:
            return
        
        self.broker = Broker(self.config)
        await self.broker.start()
        
        self.client = MQTTClient()
        await self.client.connect(f'mqtt://{self.host}:{self.port}')
        
        self.running = True
        logging.info(f"MQTT broker started on {self.host}:{self.port}")
    
    async def stop(self):
        if not self.running:
            return
        
        if self.client:
            await self.client.disconnect()
        
        if self.broker:
            await self.broker.shutdown()
        
        self.running = False
        logging.info("MQTT broker stopped")
    
    def add_mapping(self, topic, data_type, signal_id):
        self.mappings[topic] = {
            'signal_id': signal_id,
            'data_type': data_type
        }
    
    async def publish_value(self, topic, value, data_type):
        if not self.running or not self.client:
            return
        
        payload = {
            'value': value,
            'timestamp': datetime.now().isoformat(),
            'quality': 'good',
            'type': data_type
        }
        
        message = json.dumps(payload).encode()
        await self.client.publish(topic, message, qos=1)
    
    async def publish_all(self, values_dict):
        tasks = []
        for topic, mapping in self.mappings.items():
            signal_id = mapping['signal_id']
            if signal_id in values_dict:
                value = values_dict[signal_id]
                data_type = mapping['data_type']
                tasks.append(self.publish_value(topic, value, data_type))
        
        if tasks:
            await asyncio.gather(*tasks)
