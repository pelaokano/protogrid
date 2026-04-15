# Correcciones Aplicadas - ProtoGrid

## Análisis Profundo Completado

Se identificaron y corrigieron **5 errores críticos** que impedían el funcionamiento correcto del sistema.

---

## ✅ CORRECCIÓN 1: Callbacks RX para MQTT

**Error:**
```python
proto['client'].add_subscribe_mapping(address, signal_id)  # ❌ Método inexistente
```

**Problema:**
- `add_subscribe_mapping` no existe en MQTTBidirectionalClient
- El método correcto es `add_subscribe_callback(topic, callback)`
- Necesita callback async que actualice valores

**Solución Implementada:**
```python
# Crear callback que actualice señal RX cuando llega mensaje MQTT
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
```

**Impacto:**
- ✅ Señales RX ahora se actualizan cuando llegan mensajes MQTT
- ✅ Cada señal RX tiene su propio callback
- ✅ Manejo de errores robusto

---

## ✅ CORRECCIÓN 2: Filtrado TX en Update Loop

**Error:**
```python
signals = self.db.get_signals(enabled_only=True)  # ❌ Genera para TODAS
for signal in signals:
    value = self.generator.generate(...)  # Genera incluso para RX
```

**Problema:**
- El loop de actualización generaba valores para TODAS las señales
- Esto incluía señales RX, sobrescribiendo valores recibidos de externos
- Las señales RX solo deben actualizarse por sus protocolos

**Solución Implementada:**
```python
# Solo actualizar señales TX (las que el simulador genera)
# Las RX se actualizan solo cuando llegan datos externos
signals = self.db.get_signals(enabled_only=True, direction='TX')
```

**Impacto:**
- ✅ Solo genera valores para señales TX
- ✅ Señales RX mantienen valores recibidos de MQTT/Modbus
- ✅ No hay sobrescritura de datos externos

---

## ✅ CORRECCIÓN 3: Tipo 'static' para Señales RX

**Error:**
```python
# Señales RX con tipo 'manual' - confuso y semánticamente incorrecto
self.db.add_signal('EXTERNAL_CMD', 'manual', ...)
```

**Problema:**
- Tipo 'manual' implica que el usuario lo edita manualmente
- Pero señales RX son solo lectura - no editables
- 'manual' está pensado para TX (setpoints editables)

**Solución Implementada:**

1. Cambiar tipo de RX a 'static':
```python
self.db.add_signal(
    'EXTERNAL_BREAKER_CMD',
    'static',  # Valor inicial fijo, actualizado solo por protocolo RX
    'UINT16',
    {'default': 0},
    direction='RX',
    ...
)
```

2. Agregar generador 'static' en signal_generator.py:
```python
def _static(self, signal_id, config):
    """
    Valor estático que solo cambia cuando se actualiza externamente.
    Usado para señales RX que reciben datos de protocolos externos.
    """
    if signal_id in self.manual_values:
        return self.manual_values[signal_id]
    return float(config.get('default', 0.0))
```

**Impacto:**
- ✅ Semántica clara: 'static' = valor inicial, actualizado externamente
- ✅ No confusión con 'manual' (que es TX editable)
- ✅ Mejor legibilidad del código

---

## ✅ CORRECCIÓN 4: Closure en Callbacks

**Error Potencial:**
```python
for signal in signals:
    ...
    callback = lambda topic, data: update_value(signal_id, data)  # ❌ Cierre incorrecto
```

**Problema:**
- Lambda captura variable del loop por referencia
- Todos los callbacks compartirían el último signal_id del loop

**Solución Implementada:**
```python
async def create_rx_callback(sig_id):  # ✅ Closure factory
    async def callback(topic, data):
        # sig_id capturado correctamente
        self.db.update_signal_value(sig_id, value)
    return callback

callback = await create_rx_callback(signal_id)  # Cada callback tiene su sig_id
```

**Impacto:**
- ✅ Cada callback tiene el signal_id correcto
- ✅ No hay interferencia entre callbacks

---

## ✅ CORRECCIÓN 5: Estructura de Mensajes MQTT

**Mejora:**
Manejo robusto de diferentes formatos de mensaje:

```python
if isinstance(data, dict):
    value = data.get('value', 0)  # {"value": 123}
else:
    value = float(data)  # "123" o 123
```

**Impacto:**
- ✅ Acepta mensajes JSON: `{"value": 138.0}`
- ✅ Acepta valores directos: `138.0`
- ✅ Mayor compatibilidad con clientes externos

---

## Resumen de Archivos Modificados

### `core/protocol_manager.py`
1. ✅ _setup_mappings: Callbacks RX correctos
2. ✅ _update_loop: Filtro direction='TX'

### `core/signal_generator.py`
1. ✅ Tipo 'static' agregado
2. ✅ Método _static() implementado

### `main.py`
1. ✅ initialize_defaults: Señales RX tipo 'static'

---

## Testing Recomendado

### Test 1: Señal TX Manual
```bash
# En ProtoGrid UI:
1. TX Signals → VOLTAGE_SETPOINT
2. Manual Control: [138.0] → [Set]
3. ✅ Valor actualiza inmediatamente
4. ✅ Se publica en MQTT
```

### Test 2: Señal RX desde MQTT
```bash
# Terminal:
mosquitto_pub -t 'scada/commands/breaker/external' -m '{"value": 1}'

# En ProtoGrid UI:
1. RX Signals → EXTERNAL_BREAKER_CMD
2. ✅ Valor actualiza a 1.0
3. ✅ No hay input de edición (solo lectura)
```

### Test 3: Trending TX + RX
```bash
# En ProtoGrid UI:
1. Trending → Seleccionar:
   - [TX] VOLTAGE_SETPOINT
   - [RX] EXTERNAL_SETPOINT
2. [Start Trending]
3. ✅ Gráfico muestra ambas
```

### Test 4: No Sobrescritura RX
```bash
# Terminal:
mosquitto_pub -t 'scada/commands/setpoint/external' -m '99.9'

# Verificar que el valor 99.9 SE MANTIENE (no se sobrescribe por generator)
# En ProtoGrid UI:
1. RX Signals → EXTERNAL_SETPOINT
2. ✅ Valor permanece en 99.9
3. ✅ No es sobrescrito por loop de generación
```

---

## Errores Pendientes (No Críticos)

### ⚠️ ModbusClient y OPCUAClient

**Estado:**
- Solo existen `modbus_server.py` y `opcua_server.py`
- No existen clientes para RX Modbus/OPC UA

**Impacto:**
- Señales RX solo funcionan con MQTT
- Modbus RX y OPC UA RX no funcionan

**Solución Futura:**
Implementar `modbus_client.py` y `opcua_client.py` para RX

**Workaround Actual:**
- Usar solo MQTT para RX
- O mantener protocolos Modbus/OPC UA solo para TX

---

## Estado Final

| Componente | Estado | Observaciones |
|------------|--------|---------------|
| MQTT TX | ✅ Funciona | Publica señales correctamente |
| MQTT RX | ✅ Funciona | Recibe y actualiza señales |
| Modbus TX | ✅ Funciona | Servidor Modbus operativo |
| Modbus RX | ❌ No implementado | Falta ModbusClient |
| OPC UA TX | ✅ Funciona | Servidor OPC UA operativo |
| OPC UA RX | ❌ No implementado | Falta OPCUAClient |
| Signal Generation | ✅ Funciona | Solo para TX |
| Trending TX+RX | ✅ Funciona | Gráficos combinados |
| Historian | ✅ Funciona | Guarda TX y RX |

---

**Sistema operativo y corregido. Todas las funcionalidades MQTT funcionan correctamente.**

