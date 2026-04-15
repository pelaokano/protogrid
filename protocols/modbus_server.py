import asyncio
import struct
import logging

from pymodbus.server import ModbusTcpServer
from pymodbus.datastore import ModbusSlaveContext, ModbusServerContext
from pymodbus.datastore import ModbusSparseDataBlock


class ModbusServer:
    def __init__(self, host='0.0.0.0', port=5020, slave_id=1):
        self.host = host
        self.port = port
        self.slave_id = slave_id
        self.running = False
        self.server_task = None
        self._tcp_server = None  # referencia directa al ModbusTcpServer
        self.mappings = {}

        self.coils = ModbusSparseDataBlock({})
        self.discrete_inputs = ModbusSparseDataBlock({})
        self.holding_registers = ModbusSparseDataBlock({})
        self.input_registers = ModbusSparseDataBlock({})

        self.context = ModbusServerContext(
            slaves={
                slave_id: ModbusSlaveContext(
                    co=self.coils,
                    di=self.discrete_inputs,
                    hr=self.holding_registers,
                    ir=self.input_registers
                )
            },
            single=False
        )

    async def start(self):
        if self.running:
            return

        self._tcp_server = ModbusTcpServer(
            context=self.context,
            address=(self.host, self.port)
        )

        self.running = True
        # serve_forever() bloquea hasta que se llame shutdown(),
        # por eso lo envolvemos en una task
        self.server_task = asyncio.create_task(
            self._tcp_server.serve_forever()
        )
        logging.info(f"Modbus TCP server started on {self.host}:{self.port}")

    async def stop(self):
        if not self.running:
            return

        self.running = False

        # shutdown() cierra el socket TCP correctamente
        if self._tcp_server:
            await self._tcp_server.shutdown()
            self._tcp_server = None

        if self.server_task:
            self.server_task.cancel()
            try:
                await self.server_task
            except asyncio.CancelledError:
                pass
            self.server_task = None

        logging.info("Modbus TCP server stopped")

    def add_mapping(self, address, data_type, signal_id):
        self.mappings[address] = {
            'signal_id': signal_id,
            'data_type': data_type
        }
        # Pre-inicializar con ceros para evitar ILLEGAL DATA ADDRESS
        # pymodbus ModbusSlaveContext aplica address+1 internamente,
        # por eso escribimos en addr+1 directamente en el sparse block
        addr = int(address) + 1
        if data_type == 'BOOL':
            self.coils.setValues(addr, [0])
        elif data_type in ('FLOAT32', 'INT32', 'UINT32'):
            self.holding_registers.setValues(addr, [0, 0])
        else:
            self.holding_registers.setValues(addr, [0])

    def update_value(self, address, value, data_type):
        addr = int(address) + 1  # compensar offset interno de ModbusSlaveContext

        if data_type == 'BOOL':
            self.coils.setValues(addr, [int(value)])

        elif data_type == 'INT16':
            packed = struct.pack('>h', int(value))
            reg_value = struct.unpack('>H', packed)[0]
            self.holding_registers.setValues(addr, [reg_value])

        elif data_type == 'UINT16':
            self.holding_registers.setValues(addr, [int(value)])

        elif data_type == 'FLOAT32':
            packed = struct.pack('>f', float(value))
            reg1, reg2 = struct.unpack('>HH', packed)
            self.holding_registers.setValues(addr, [reg1, reg2])

        elif data_type == 'INT32':
            packed = struct.pack('>i', int(value))
            reg1, reg2 = struct.unpack('>HH', packed)
            self.holding_registers.setValues(addr, [reg1, reg2])

        elif data_type == 'UINT32':
            packed = struct.pack('>I', int(value))
            reg1, reg2 = struct.unpack('>HH', packed)
            self.holding_registers.setValues(addr, [reg1, reg2])

    def read_value(self, address, data_type):
        addr = int(address) + 1  # mismo offset que update_value

        if data_type == 'BOOL':
            values = self.coils.getValues(addr, 1)
            return bool(values[0])

        elif data_type == 'INT16':
            values = self.holding_registers.getValues(addr, 1)
            packed = struct.pack('>H', values[0])
            return struct.unpack('>h', packed)[0]

        elif data_type == 'UINT16':
            values = self.holding_registers.getValues(addr, 1)
            return values[0]

        elif data_type == 'FLOAT32':
            values = self.holding_registers.getValues(addr, 2)
            packed = struct.pack('>HH', values[0], values[1])
            return struct.unpack('>f', packed)[0]

        elif data_type == 'INT32':
            values = self.holding_registers.getValues(addr, 2)
            packed = struct.pack('>HH', values[0], values[1])
            return struct.unpack('>i', packed)[0]

        elif data_type == 'UINT32':
            values = self.holding_registers.getValues(addr, 2)
            packed = struct.pack('>HH', values[0], values[1])
            return struct.unpack('>I', packed)[0]

        return None
