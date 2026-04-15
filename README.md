# ProtoGrid - SCADA Protocol Simulator

**Simulador SCADA profesional con soporte multi-protocolo (Modbus TCP, MQTT, OPC UA)**

ProtoGrid emula sistemas de control industrial (ICS) permitiendo simular, visualizar y analizar señales en tiempo real a través de los protocolos más usados en la industria. Orientado a pruebas, desarrollo y aprendizaje de sistemas SCADA.

---

## Caracteristicas principales

### Protocolos soportados

| Protocolo | Modo TX (publica/sirve) | Modo RX (suscribe/recibe) |
|-----------|------------------------|--------------------------|
| Modbus TCP | Servidor en puerto 502 | - |
| MQTT | Publisher (topics configurables) | Subscriber (comandos externos) |
| OPC UA | Servidor en puerto 4840 | - |

### Generacion de senales

- **Tipos de senal TX**: sinusoidal, rampa, toggle, breaker, ruido, escalon, contador, manual, estatica
- **Senales TX**: auto-generadas con parametros configurables (amplitud, offset, periodo, fase)
- **Senales RX**: solo lectura, actualizadas por protocolos externos
- **Override manual**: posibilidad de forzar cualquier valor de senal TX en tiempo real

### Tendencias e historicos

- Graficacion en tiempo real con zoom y pan (uPlot)
- Almacenamiento en SQLite con agregaciones por minuto y hora
- Estadisticas calculadas: minimo, maximo, promedio, desviacion estandar
- Exportacion a CSV y Excel

### Interfaz de usuario

- Aplicacion de escritorio basada en pywebview (ventana nativa)
- Cuatro pestanas: Senales TX, Senales RX, Protocolos, Tendencias
- Actualizacion automatica cada 500 ms
- Indicador de estado con pulso animado (rojo/verde)

---

## Estructura del proyecto

```
protogrid/
├── main.py                    # Punto de entrada, clase SimulatorAPI y ventana UI
├── requirements.txt           # Dependencias Python
├── core/
│   ├── database.py            # Capa de persistencia SQLite (senales y protocolos)
│   ├── historian.py           # Buffer en memoria + almacenamiento historico
│   ├── protocol_manager.py    # Orquestador de protocolos (loop principal 0.5 s)
│   └── signal_generator.py    # Motor de generacion de senales (10+ tipos)
├── protocols/
│   ├── modbus_server.py       # Servidor Modbus TCP (pymodbus)
│   ├── mqtt_client.py         # Cliente MQTT bidireccional (aiomqtt)
│   └── opcua_server.py        # Servidor OPC UA (asyncua)
├── ui/
│   ├── simulator.html         # UI principal (uPlot, tablas, dialogos)
│   └── simulator.js           # Logica frontend JavaScript
└── test_modbus.py             # Suite de pruebas Modbus (13 modos)
└── test_mqtt.py               # Suite de pruebas MQTT (5 suites automatizadas)
└── test_opcua.py              # Suite de pruebas OPC UA (6 modos)
```

---

## Instalacion

### Requisitos previos

- Python 3.8 o superior
- Broker MQTT Mosquitto (para funcionalidad MQTT)

### Pasos

```bash
# 1. Clonar o descomprimir el proyecto
cd protogrid

# 2. Crear entorno virtual (recomendado)
python -m venv .venv
source .venv/bin/activate      # Linux/macOS
.venv\Scripts\activate         # Windows

# 3. Instalar dependencias
pip install -r requirements.txt

# 4. Ejecutar
python main.py
```

---

## Configuracion del broker MQTT

ProtoGrid requiere un broker MQTT externo para el protocolo MQTT. La opcion mas sencilla es Mosquitto:

**Windows**
```
Descargar e instalar desde: https://mosquitto.org/download/
Iniciar servicio: net start mosquitto
```

**Docker**
```bash
docker run -d -p 1883:1883 --name mosquitto eclipse-mosquitto
```

**Linux**
```bash
sudo apt install mosquitto mosquitto-clients
sudo systemctl start mosquitto
```

---

## Uso basico

1. Iniciar el broker MQTT
2. Ejecutar `python main.py`
3. En la ventana, hacer clic en **[Start All]** para activar todos los protocolos
4. Navegar entre las pestanas para monitorear senales y tendencias

El simulador inicia con senales de ejemplo preconfiguradas: voltaje, corriente, breaker y setpoints.

---

## Pruebas de protocolos

### Modbus TCP

```bash
# 13 modos disponibles: read, write, monitor, vary, loop...
python test_modbus.py
```

### MQTT

```bash
# Verificar que el broker esta corriendo primero
python test_mqtt.py
```

### OPC UA

```bash
# 6 modos: list, read, monitor-poll, monitor-subscribe, write, write-loop
python test_opcua.py
```

### Verificacion rapida MQTT con mosquitto

```bash
# Terminal 1: Suscribirse a todas las senales TX
mosquitto_sub -t 'scada/signals/#' -v

# Terminal 2: Enviar un comando externo (senal RX)
mosquitto_pub -t 'scada/commands/breaker/external' -m '1'
```

---

## Arquitectura

ProtoGrid utiliza un modelo asincrono basado en `asyncio`:

- El loop principal actualiza senales TX cada **500 ms** y las publica en todos los protocolos activos
- Cada protocolo corre en su propia tarea (`asyncio.Task`)
- La base de datos usa conexiones thread-local para seguridad
- La UI corre en el hilo principal de pywebview y se comunica con el loop async mediante `run_coroutine_threadsafe`

### Diagrama de flujo

```
[signal_generator] → valores TX → [protocol_manager]
                                        ├── [modbus_server]  → clientes Modbus
                                        ├── [mqtt_client]    → broker MQTT
                                        └── [opcua_server]   → clientes OPC UA

[broker MQTT / cliente externo] → mensajes RX → [protocol_manager] → senales RX
                                                        ↓
                                               [historian] → SQLite
```

---

## Estado de implementacion

| Funcionalidad | Estado |
|---------------|--------|
| Modbus TCP Server (TX) | Funcional |
| OPC UA Server (TX) | Funcional |
| MQTT TX/RX | Funcional |
| Modbus Client (RX) | Pendiente |
| OPC UA Client (RX) | Pendiente |
| Trending & graficas | Funcional |
| Exportacion CSV/Excel | Funcional |
| Historico SQLite | Funcional |

---

**ProtoGrid** - Where Protocols Meet the Grid
