import math
import time
import random
from enum import IntEnum

class BreakerState(IntEnum):
    OPEN = 0
    CLOSED = 1
    TRANSITIONING = 2
    UNDEFINED = 3

class SignalGenerator:
    def __init__(self):
        self.start_time = time.time()
        self.signal_states = {}
        self.manual_values = {}  # Para señales tipo MANUAL
    
    def generate(self, signal_id, signal_type, data_type, config):
        elapsed = time.time() - self.start_time
        
        if signal_type == 'constant':
            return self._constant(config)
        
        elif signal_type == 'static':
            return self._static(signal_id, config)
        
        elif signal_type == 'ramp':
            return self._ramp(elapsed, config)
        
        elif signal_type == 'sinusoidal':
            return self._sinusoidal(elapsed, config)
        
        elif signal_type == 'toggle':
            return self._toggle(signal_id, elapsed, config)
        
        elif signal_type == 'breaker':
            return self._breaker(signal_id, config)
        
        elif signal_type == 'noise':
            return self._noise(config)
        
        elif signal_type == 'step':
            return self._step(elapsed, config)
        
        elif signal_type == 'counter':
            return self._counter(signal_id, elapsed, config)
        
        elif signal_type == 'manual':
            return self._manual(signal_id, config)
        
        return 0.0
    
    def _constant(self, config):
        return float(config.get('value', 0.0))
    
    def _static(self, signal_id, config):
        """
        Valor estático que solo cambia cuando se actualiza externamente.
        Usado para señales RX que reciben datos de protocolos externos.
        """
        # Si ya tiene un valor guardado, retornarlo
        if signal_id in self.manual_values:
            return self.manual_values[signal_id]
        # Sino, retornar valor por defecto
        return float(config.get('default', 0.0))
    
    def _ramp(self, elapsed, config):
        start = float(config.get('start', 0.0))
        end = float(config.get('end', 100.0))
        duration = float(config.get('duration', 10.0))
        repeat = config.get('repeat', False)
        
        if repeat:
            elapsed = elapsed % duration
        else:
            elapsed = min(elapsed, duration)
        
        progress = elapsed / duration
        return start + (end - start) * progress
    
    def _sinusoidal(self, elapsed, config):
        amplitude = float(config.get('amplitude', 1.0))
        offset = float(config.get('offset', 0.0))
        period = float(config.get('period', 10.0))
        phase = float(config.get('phase', 0.0))
        
        value = offset + amplitude * math.sin(2 * math.pi * elapsed / period + phase)
        return value
    
    def _toggle(self, signal_id, elapsed, config):
        interval = float(config.get('interval', 1.0))
        
        if signal_id not in self.signal_states:
            self.signal_states[signal_id] = {
                'last_toggle': 0,
                'state': False
            }
        
        state = self.signal_states[signal_id]
        
        if elapsed - state['last_toggle'] >= interval:
            state['state'] = not state['state']
            state['last_toggle'] = elapsed
        
        return 1.0 if state['state'] else 0.0
    
    def _breaker(self, signal_id, config):
        if signal_id not in self.signal_states:
            self.signal_states[signal_id] = {
                'state': BreakerState.OPEN,
                'transition_start': None,
                'target_state': None
            }
        
        state = self.signal_states[signal_id]
        
        if state['transition_start'] is not None:
            transition_duration = float(config.get('transition_time', 0.2))
            elapsed_transition = time.time() - state['transition_start']
            
            if elapsed_transition >= transition_duration:
                state['state'] = state['target_state']
                state['transition_start'] = None
                state['target_state'] = None
            else:
                state['state'] = BreakerState.TRANSITIONING
        
        return int(state['state'])
    
    def _noise(self, config):
        amplitude = float(config.get('amplitude', 1.0))
        offset = float(config.get('offset', 0.0))
        return offset + amplitude * (random.random() * 2 - 1)
    
    def _step(self, elapsed, config):
        step_time = float(config.get('step_time', 5.0))
        low_value = float(config.get('low', 0.0))
        high_value = float(config.get('high', 100.0))
        
        return high_value if elapsed >= step_time else low_value
    
    def _counter(self, signal_id, elapsed, config):
        increment = float(config.get('increment', 1.0))
        interval = float(config.get('interval', 1.0))
        max_value = float(config.get('max_value', 999999))
        
        if signal_id not in self.signal_states:
            self.signal_states[signal_id] = {
                'value': 0,
                'last_increment': 0
            }
        
        state = self.signal_states[signal_id]
        
        if elapsed - state['last_increment'] >= interval:
            state['value'] = (state['value'] + increment) % max_value
            state['last_increment'] = elapsed
        
        return state['value']
    
    def command_breaker(self, signal_id, command):
        if signal_id not in self.signal_states:
            self.signal_states[signal_id] = {
                'state': BreakerState.OPEN,
                'transition_start': None,
                'target_state': None
            }
        
        state = self.signal_states[signal_id]
        
        if command == 'OPEN':
            target = BreakerState.OPEN
        elif command == 'CLOSE':
            target = BreakerState.CLOSED
        elif command == 'TOGGLE':
            target = BreakerState.CLOSED if state['state'] == BreakerState.OPEN else BreakerState.OPEN
        else:
            return False
        
        if state['state'] != target:
            state['transition_start'] = time.time()
            state['target_state'] = target
        
        return True
    
    def reset_counter(self, signal_id):
        if signal_id in self.signal_states:
            self.signal_states[signal_id]['value'] = 0
            return True
        return False
    
    def _manual(self, signal_id, config):
        """Retornar valor manual configurado"""
        return self.manual_values.get(signal_id, config.get('default', 0.0))
    
    def set_manual_value(self, signal_id, value):
        """Establecer valor manual de una señal"""
        self.manual_values[signal_id] = float(value)
        return True
    
    def get_manual_value(self, signal_id):
        """Obtener valor manual actual"""
        return self.manual_values.get(signal_id, 0.0)
    
    def set_breaker_state(self, signal_id, state_name):
        """Establecer estado de breaker directamente (sin transición)"""
        if signal_id not in self.signal_states:
            self.signal_states[signal_id] = {
                'state': BreakerState.OPEN,
                'transition_start': None,
                'target_state': None
            }
        
        state_map = {
            'OPEN': BreakerState.OPEN,
            'CLOSED': BreakerState.CLOSED,
            'TRANSITIONING': BreakerState.TRANSITIONING,
            'UNDEFINED': BreakerState.UNDEFINED
        }
        
        if state_name in state_map:
            self.signal_states[signal_id]['state'] = state_map[state_name]
            self.signal_states[signal_id]['transition_start'] = None
            self.signal_states[signal_id]['target_state'] = None
            return True
        
        return False
    
    def get_breaker_state(self, signal_id):
        """Obtener estado actual de breaker"""
        if signal_id in self.signal_states:
            return self.signal_states[signal_id]['state'].name
        return 'UNDEFINED'
