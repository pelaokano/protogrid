# Interfaz Visual - Simulador v2.0

## Vista General

### Header
```
┌────────────────────────────────────────────────────────────┐
│ SCADA Protocol Simulator v2.0           ⚫ Stopped  [Start All] │
└────────────────────────────────────────────────────────────┘
```

### Pestañas
```
┌─────────────────────────────────────────────────────────────┐
│  TX Signals  │  RX Signals  │  Protocols  │  Trending      │
└─────────────────────────────────────────────────────────────┘
```

## Pestaña 1: TX Signals

Señales que el simulador GENERA y PUBLICA.

```
[Add TX Signal]  [Refresh]

┌─────────────────────────────────────────────────────────────────────┐
│ Name          │ Type       │ Data Type │ Value  │ Config │ Status │ Actions │
├─────────────────────────────────────────────────────────────────────┤
│ BUS1_VOLTAGE  │ sinusoidal │ FLOAT32   │ 132.5  │ {...}  │ ✓ En   │   🗑    │
│ LINE_CURRENT  │ ramp       │ FLOAT32   │ 245.3  │ {...}  │ ✓ En   │   🗑    │
│ BREAKER_52B1  │ breaker    │ UINT16    │ 1.0    │ {...}  │ ✓ En   │   🗑    │
└─────────────────────────────────────────────────────────────────────┘
```

**Características:**
- Valores se actualizan automáticamente cada 500ms
- No se pueden editar (son generadas)
- Badge verde = Enabled

## Pestaña 2: RX Signals

Señales que el simulador RECIBE como COMANDOS.

```
[Add RX Signal]  [Refresh]

┌──────────────────────────────────────────────────────────────────────────────┐
│ Name              │ Type   │ Data  │ Value │ Manual Value    │ Config │ Status │ Actions │
├──────────────────────────────────────────────────────────────────────────────┤
│ VOLTAGE_SETPOINT  │ manual │ F32   │ 132.0 │ [135.0] [Set]   │ {...}  │ ✓ En   │   🗑    │
│ BREAKER_CMD       │ manual │ U16   │ 0.0   │ [1] [Set]       │ {...}  │ ✓ En   │   🗑    │
└──────────────────────────────────────────────────────────────────────────────┘
```

**Características:**
- Valores se pueden cambiar manualmente
- Input + botón "Set" para actualizar
- Recibe comandos vía MQTT/Modbus
- Badge verde = Enabled

## Pestaña 3: Protocols

Configuración de protocolos de comunicación.

```
[Add Protocol]  [Refresh]

┌─────────────────────────────────────────────────────────────┐
│ Name         │ Type       │ Host      │ Port │ Status  │ Actions │
├─────────────────────────────────────────────────────────────┤
│ Modbus TCP   │ modbus_tcp │ 0.0.0.0   │ 5020 │ running │   🗑    │
│ MQTT Client  │ mqtt       │ localhost │ 1883 │ running │   🗑    │
│ OPC UA       │ opcua      │ 0.0.0.0   │ 4840 │ running │   🗑    │
└─────────────────────────────────────────────────────────────┘
```

**Diálogo "Add Protocol":**
```
┌──────────────────────────────────┐
│ Add Protocol                  × │
├──────────────────────────────────┤
│ Protocol Name                    │
│ [My Protocol]                    │
│                                  │
│ Protocol Type                    │
│ ▼ Modbus TCP                     │
│   │ Modbus TCP                   │
│   │ MQTT Client                  │
│   │ OPC UA Server                │
│                                  │
│ Host / IP        Port            │
│ [0.0.0.0]       [5020]           │
│                                  │
│ Slave ID                         │
│ [1]                              │
│                                  │
│        [Cancel]  [Add Protocol]  │
└──────────────────────────────────┘
```

**Cambios según tipo:**
- **Modbus TCP**: Muestra Slave ID
- **MQTT Client**: Muestra Client ID
- **OPC UA**: Muestra Namespace

## Pestaña 4: Trending

Visualización gráfica en tiempo real.

```
Select Signals (TX only)         Timespan                
┌──────────────────────┐         ▼ Last 1 hour    [Start Trending]
│ ☑ BUS1_VOLTAGE       │         
│ ☑ LINE_CURRENT       │                          [Stop]
│ ☐ BREAKER_52B1       │
│                      │                          [Export CSV]
└──────────────────────┘

┌────────────────────────────────────────────────────────────────┐
│                      GRÁFICO uPlot                              │
│  134 │                                                          │
│  133 │     ╱╲      ╱╲                                          │
│  132 │    ╱  ╲    ╱  ╲                                         │
│  131 │   ╱    ╲  ╱    ╲                                        │
│  130 │__╱______╲╱______╲_______                                │
│      └────────────────────────────────────────────────────────┤
│      15:30    15:35    15:40    15:45                          │
└────────────────────────────────────────────────────────────────┘

┌──────────────────────┐  ┌──────────────────────┐
│ BUS1_VOLTAGE         │  │ LINE_CURRENT         │
│ Count: 7200          │  │ Count: 7200          │
│ Min / Max / Avg      │  │ Min / Max / Avg      │
│ 130.1 / 133.9 / 132.0│  │ 0.0 / 500.0 / 250.5  │
└──────────────────────┘  └──────────────────────┘
```

**Características:**
- Selector múltiple de señales TX
- Solo TX signals (las generadas)
- Gráfico actualiza cada segundo
- Zoom y pan con mouse
- Estadísticas en tiempo real
- Exportación directa a CSV

## Diálogo "Add TX Signal"

```
┌──────────────────────────────────┐
│ Add TX Signal                 × │
├──────────────────────────────────┤
│ Signal Name                      │
│ [BUS2_VOLTAGE]                   │
│                                  │
│ Signal Type      Data Type       │
│ ▼ sinusoidal    ▼ FLOAT32        │
│   │ constant      │ FLOAT32      │
│   │ sinusoidal    │ UINT16       │
│   │ ramp          │ INT16        │
│   │ toggle        │ BOOL         │
│   │ breaker                      │
│   │ noise                        │
│   │ step                         │
│   │ counter                      │
│   │ manual                       │
│                                  │
│ Configuration (JSON)             │
│ ┌──────────────────────────────┐ │
│ │{"amplitude": 2.0,            │ │
│ │ "offset": 132.0,             │ │
│ │ "period": 30.0}              │ │
│ └──────────────────────────────┘ │
│                                  │
│        [Cancel]  [Add Signal]    │
└──────────────────────────────────┘
```

## Diálogo "Add RX Signal"

```
┌──────────────────────────────────┐
│ Add RX Signal                 × │
├──────────────────────────────────┤
│ Signal Name                      │
│ [FREQ_SETPOINT]                  │
│                                  │
│ Signal Type      Data Type       │
│ ▼ manual        ▼ FLOAT32        │
│                                  │
│ Configuration (JSON)             │
│ ┌──────────────────────────────┐ │
│ │{"default": 50.0,             │ │
│ │ "min": 49.5,                 │ │
│ │ "max": 50.5}                 │ │
│ └──────────────────────────────┘ │
│                                  │
│        [Cancel]  [Add Signal]    │
└──────────────────────────────────┘
```

**Nota:** RX signals automáticamente sugiere tipo "manual"

## Flujo de Trabajo Típico

### 1. Configuración Inicial
```
Protocols → Add Protocol → Modbus TCP → IP: 0.0.0.0, Port: 5020
Protocols → Add Protocol → MQTT Client → IP: localhost, Port: 1883
```

### 2. Crear Señales TX
```
TX Signals → Add TX Signal → BUS1_VOLTAGE (sinusoidal)
TX Signals → Add TX Signal → LINE_CURRENT (ramp)
```

### 3. Crear Señales RX
```
RX Signals → Add RX Signal → VOLTAGE_SETPOINT (manual)
RX Signals → Add RX Signal → BREAKER_CMD (manual)
```

### 4. Iniciar Sistema
```
Header → [Start All] → Status cambia a "Running" ⚫→⚫
```

### 5. Ver Trending
```
Trending → Seleccionar señales → Timespan: 1 hour → [Start Trending]
→ Gráfico aparece y se actualiza cada 1s
```

### 6. Control Manual
```
RX Signals → VOLTAGE_SETPOINT → Manual Value: [138.0] → [Set]
→ Valor cambia inmediatamente
→ Se publica en MQTT/Modbus
```

### 7. Exportar Datos
```
Trending → [Export CSV] 
→ Archivo: trending_export_20260410_153045.csv
→ Toast: "Exported successfully"
```

## Colores y Estados

### Badges de Estado
- **Verde** (Enabled): Señal activa
- **Rojo** (Disabled): Señal desactivada
- **Azul** (TX): Señal de transmisión
- **Naranja** (RX): Señal de recepción

### Indicador de Sistema
- **⚫ Rojo** (Stopped): Sistema detenido
- **⚫ Verde pulsante** (Running): Sistema en ejecución

### Botones
- **Azul** (Add/Start): Acción principal
- **Gris** (Refresh): Actualizar
- **Verde** (Set): Aplicar valor
- **Rojo** (Delete): Eliminar

## Mejoras vs v1

| Elemento | v1 | v2 |
|----------|----|----|
| Separación TX/RX | ❌ | ✅ 2 pestañas |
| Trending visual | ❌ | ✅ Gráfico uPlot |
| Diálogo protocolo | Básico | ✅ Lista desplegable |
| Control manual | Botón separado | ✅ En tabla |
| Estadísticas | Solo backend | ✅ Panel visual |
| IP/Puerto | No editable | ✅ Editable |
| Exportación | Solo API | ✅ Botón UI |

---

La interfaz está diseñada para ser intuitiva y profesional, separando claramente las señales que el simulador genera (TX) de las que recibe (RX).
