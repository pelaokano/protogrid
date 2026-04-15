import webview
import asyncio
import threading
import json
import logging
import time
from datetime import datetime
from pathlib import Path

from core.database import SimulatorDB
from core.signal_generator import SignalGenerator
from core.protocol_manager import ProtocolManager

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)


class SimulatorAPI:
    def __init__(self):
        self.db = SimulatorDB('simulator_v2.db')
        self.generator = SignalGenerator()
        self.protocol_manager = ProtocolManager(self.db, self.generator)
        self.loop = None
        self.thread = None
        self.running = False

    def _start_event_loop(self):
        import sys
        if sys.platform == 'win32':
            self.loop = asyncio.SelectorEventLoop()
        else:
            self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def _ensure_loop(self):
        if self.loop is None or not self.loop.is_running():
            self.thread = threading.Thread(target=self._start_event_loop, daemon=True)
            self.thread.start()
            while self.loop is None:
                pass

    def _run_async(self, coro):
        self._ensure_loop()
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return future.result()

    # ========== SEÑALES TX ==========

    def get_tx_signals(self):
        return self.db.get_signals(direction='TX')

    # ========== SEÑALES RX ==========

    def get_rx_signals(self):
        return self.db.get_signals(direction='RX')

    # ========== GESTIÓN DE SEÑALES ==========

    def add_signal(self, name, signal_type, data_type, config, direction='TX', protocol_id=None, address=None):
        """
        Agrega señal a la DB. Si los protocolos están corriendo,
        registra el mapping en el servidor activo de inmediato (bug 4).
        """
        signal_id = self.db.add_signal(
            name, signal_type, data_type, config,
            direction, protocol_id, address
        )

        # Bug 4: registrar el mapping en caliente si los protocolos ya están activos
        if self.running and protocol_id and address:
            self._run_async(
                self.protocol_manager.register_signal(
                    signal_id, name, data_type, direction, protocol_id, address
                )
            )

        return signal_id

    def delete_signal(self, signal_id):
        self.db.delete_signal(signal_id)

    def set_manual_value(self, signal_id, value):
        """
        Establece valor manual de una señal tipo 'manual'.

        Fixes aplicados:
        - Bug 1: actualiza current_value en DB para que la GUI refresque
                 aunque los protocolos estén apagados.
        - Bug 2: persiste el valor en config['default'] para que sobreviva
                 reinicios de la aplicación.
        - Bug running: si los protocolos están activos, escribe directamente
                 al registro Modbus para que el test_modbus.py lo vea de
                 inmediato sin esperar al próximo ciclo del update loop.
        """
        try:
            float_val = float(value)

            # Actualizar generador en memoria
            self.generator.set_manual_value(signal_id, float_val)

            # Bug 1: actualizar DB para que la GUI lo vea sin protocolos
            self.db.update_signal_value(signal_id, float_val)

            # Bug 2: persistir en config['default']
            signals = self.db.get_signals()
            signal = next((s for s in signals if s['id'] == signal_id), None)
            if signal:
                try:
                    cfg = json.loads(signal['config'])
                    cfg['default'] = float_val
                    self.db.update_signal(signal_id, config=json.dumps(cfg))
                except Exception as e:
                    logging.warning(f"Could not persist config default: {e}")

            # Si protocolos activos: propagar al protocolo de inmediato
            if self.running and signal:
                protocol_id = signal.get('protocol_id')
                address = signal.get('address')
                data_type = signal.get('data_type')
                if protocol_id and address and data_type:
                    self._run_async(
                        self.protocol_manager.force_update(
                            signal_id, float_val, data_type, signal['name'],
                            protocol_id, address
                        )
                    )

            return {'success': True, 'signal_id': signal_id, 'value': float_val}

        except Exception as e:
            logging.error(f"Error setting manual value: {e}")
            return {'success': False, 'error': str(e)}

    # ========== PROTOCOLOS ==========

    def get_protocols(self):
        return self.db.get_protocols()

    def add_protocol(self, name, protocol_type, config, direction='TX'):
        return self.db.add_protocol(name, protocol_type, config, direction)

    def get_protocols_by_direction(self, direction):
        return self.db.get_protocols(direction=direction)

    def delete_protocol(self, protocol_id):
        self.db.delete_protocol(protocol_id)

    def start_protocols(self):
        if self.running:
            return

        self._ensure_loop()

        async def init_and_start():
            await self.protocol_manager.initialize_protocols()
            await self.protocol_manager.start_all()

        self._run_async(init_and_start())
        self.running = True
        logging.info("Protocols started")

    def stop_protocols(self):
        if not self.running:
            return

        self._run_async(self.protocol_manager.stop_all())
        self.running = False
        logging.info("Protocols stopped")

    # ========== TRENDING Y HISTÓRICOS ==========

    def get_trending_data(self, signal_ids, timespan_seconds):
        if not self.protocol_manager:
            return []

        end_time = int(time.time() * 1000)
        start_time = end_time - (timespan_seconds * 1000)

        result = []
        signals_cache = {s['id']: s['name'] for s in self.db.get_signals()}

        for signal_id in signal_ids:
            history = self.protocol_manager.historian.get_history(
                signal_id, start_time, end_time, limit=10000
            )
            signal_name = signals_cache.get(signal_id, f'Signal_{signal_id}')
            for timestamp, value, quality in history:
                result.append({
                    'signal_id': signal_id,
                    'signal_name': signal_name,
                    'timestamp': timestamp,
                    'value': value,
                    'quality': quality
                })

        return result

    def get_statistics(self, signal_id, timespan_seconds):
        if not self.protocol_manager:
            return {'count': 0, 'min': 0, 'max': 0, 'avg': 0, 'stddev': 0}

        end_time = int(time.time() * 1000)
        start_time = end_time - (timespan_seconds * 1000)

        return self.protocol_manager.historian.get_statistics(
            signal_id, start_time, end_time
        )

    def export_trending_csv(self, signal_ids, timespan_seconds):
        if not self.protocol_manager:
            return {'success': False, 'error': 'Protocol manager not initialized'}

        try:
            end_time = int(time.time() * 1000)
            start_time = end_time - (timespan_seconds * 1000)
            timestamp_str = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f'trending_export_{timestamp_str}.csv'
            self.protocol_manager.historian.export_to_csv(
                signal_ids, start_time, end_time, filename, include_signal_names=False
            )
            return {'filename': filename, 'success': True}
        except Exception as e:
            logging.error(f"Error exporting CSV: {e}")
            return {'success': False, 'error': str(e)}

    # ========== INICIALIZACIÓN ==========

    def initialize_defaults(self):
        protocols = self.db.get_protocols()
        if not protocols:
            logging.info("Creating default protocols")

            modbus_tx_id = self.db.add_protocol('Modbus TCP Server (TX)', 'modbus_tcp', {
                'host': '0.0.0.0', 'port': 5020, 'slave_id': 1
            }, direction='TX')

            mqtt_tx_id = self.db.add_protocol('MQTT Publisher (TX)', 'mqtt', {
                'host': 'localhost', 'port': 1883, 'client_id': 'scada_pub'
            }, direction='TX')

            self.db.add_protocol('OPC UA Server (TX)', 'opcua', {
                'host': '0.0.0.0', 'port': 4840, 'namespace': 'SCADA_Simulator'
            }, direction='TX')

            mqtt_rx_id = self.db.add_protocol('MQTT Subscriber (RX)', 'mqtt', {
                'host': 'localhost', 'port': 1883, 'client_id': 'scada_sub'
            }, direction='RX')
        else:
            protos = {p['name']: p['id'] for p in protocols}
            modbus_tx_id = protos.get('Modbus TCP Server (TX)', 1)
            mqtt_tx_id = protos.get('MQTT Publisher (TX)', 2)
            mqtt_rx_id = protos.get('MQTT Subscriber (RX)', 4)

        signals = self.db.get_signals()
        if not signals:
            logging.info("Creating default signals")

            self.db.add_signal(
                'BUS1_VOLTAGE', 'sinusoidal', 'FLOAT32',
                {'amplitude': 2.0, 'offset': 132.0, 'period': 30.0, 'phase': 0},
                direction='TX', protocol_id=mqtt_tx_id,
                address='scada/signals/bus1/voltage'
            )
            self.db.add_signal(
                'LINE_CURRENT', 'ramp', 'FLOAT32',
                {'start': 0, 'end': 500, 'duration': 60, 'repeat': True},
                direction='TX', protocol_id=mqtt_tx_id,
                address='scada/signals/line/current'
            )
            self.db.add_signal(
                'BREAKER_52B1', 'breaker', 'UINT16',
                {'transition_time': 0.2},
                direction='TX', protocol_id=modbus_tx_id, address='100'
            )
            self.db.add_signal(
                'VOLTAGE_SETPOINT', 'manual', 'FLOAT32',
                {'default': 132.0, 'min': 100.0, 'max': 150.0},
                direction='TX', protocol_id=modbus_tx_id, address='40001'
            )
            self.db.add_signal(
                'POWER_SETPOINT', 'manual', 'FLOAT32',
                {'default': 50.0, 'min': 0.0, 'max': 100.0},
                direction='TX', protocol_id=mqtt_tx_id,
                address='scada/signals/setpoint/power'
            )
            self.db.add_signal(
                'EXTERNAL_BREAKER_CMD', 'static', 'UINT16',
                {'default': 0},
                direction='RX', protocol_id=mqtt_rx_id,
                address='scada/commands/breaker/external'
            )
            self.db.add_signal(
                'EXTERNAL_SETPOINT', 'static', 'FLOAT32',
                {'default': 0.0},
                direction='RX', protocol_id=mqtt_rx_id,
                address='scada/commands/setpoint/external'
            )


def main():
    api = SimulatorAPI()
    api.initialize_defaults()

    ui_path = Path(__file__).parent / 'ui' / 'simulator.html'

    window = webview.create_window(
        'ProtoGrid - Protocol-Based SCADA Simulator',
        str(ui_path),
        js_api=api,
        width=1600,
        height=900
    )

    webview.start()

    if api.running:
        api.stop_protocols()


if __name__ == '__main__':
    main()
