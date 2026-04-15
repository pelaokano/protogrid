# ProtoGrid - Inicio Rapido

Guia minima para tener ProtoGrid corriendo en menos de 5 minutos.

---

## 1. Instalar dependencias

```bash
pip install -r requirements.txt
```

---

## 2. Iniciar el broker MQTT

Elige una opcion segun tu entorno:

```bash
# Windows (si instalaste Mosquitto)
net start mosquitto

# Docker
docker run -d -p 1883:1883 --name mosquitto eclipse-mosquitto

# Linux
sudo systemctl start mosquitto
```

> Si no vas a usar MQTT puedes omitir este paso. Los demas protocolos (Modbus, OPC UA) no lo requieren.

---

## 3. Ejecutar ProtoGrid

```bash
python main.py
```

Se abrira una ventana de escritorio con la interfaz del simulador.

---

## 4. Activar los protocolos

En la barra superior, haz clic en **[Start All]**.

El indicador cambiara a verde cuando los protocolos esten activos:
- Modbus TCP escuchando en `localhost:502`
- OPC UA escuchando en `opc.tcp://localhost:4840`
- MQTT conectado al broker en `localhost:1883`

---

## 5. Verificar senales en tiempo real

### Desde la UI

- Pestana **TX Signals**: senales que el simulador genera y publica
- Pestana **RX Signals**: senales que el simulador recibe de clientes externos
- Pestana **Trending**: graficas en tiempo real con zoom y pan

### Desde terminal (MQTT)

```bash
# Ver todas las senales TX publicadas
mosquitto_sub -t 'scada/signals/#' -v

# Enviar un valor externo (senal RX)
mosquitto_pub -t 'scada/commands/breaker/external' -m '1'
```

### Desde terminal (Modbus)

```bash
# Modo monitor interactivo
python test_modbus.py
```

### Desde terminal (OPC UA)

```bash
# Listar nodos disponibles
python test_opcua.py
```

---

## 6. Senales predeterminadas

Al iniciar, ProtoGrid crea automaticamente estas senales de ejemplo:

| Nombre | Tipo | Protocolo | Descripcion |
|--------|------|-----------|-------------|
| voltage | sinusoidal | TX | Voltaje de linea |
| current | sinusoidal | TX | Corriente de fase |
| breaker | breaker | TX | Interruptor con estados OPEN/CLOSED |
| setpoint_voltage | manual | TX | Setpoint de voltaje editable |

---

## Resolusion de problemas

**La ventana no abre**
- Verificar que pywebview esta instalado: `pip show pywebview`
- En Windows puede requerirse WebView2: instalar desde Microsoft

**Error de conexion MQTT**
- Verificar que el broker esta corriendo: `mosquitto_sub -t '#' -v`
- Revisar que el puerto 1883 no este bloqueado

**Error de puerto en Modbus (502)**
- El puerto 502 requiere permisos de administrador en algunos sistemas
- Alternativa: cambiar el puerto en la configuracion del protocolo

**Error de puerto en OPC UA (4840)**
- Verificar que no haya otro servidor OPC UA activo
- ProtoGrid reintenta automaticamente con puertos alternativos si hay colision
