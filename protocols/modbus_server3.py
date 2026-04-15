import asyncio
import struct
from pymodbus.server import StartAsyncTcpServer
from pymodbus.datastore import ModbusSlaveContext, ModbusServerContext
from pymodbus.datastore import ModbusSparseDataBlock
import logging


class ModbusServer:
    def __init__(self, host='0.0.0.0', port=5020, slave_id=1):
        self.host = host
        self.port = port
        self.slave_id = slave_id
        self.running = False
        self.server_task = None
        self.mappings = {}

        self.coils = ModbusSparseDataBlock({})
        self.discrete_inputs = ModbusSparseDataBlock({})
        self.holding_registers = ModbusSparseDataBlock({})
        self.input_registers = ModbusSparseDataBlock({})

        # zero_mode=True: el servidor usa las direcciones PDU directamente
        # sin aplicar offset +1. Esto hace que read_holding_registers(100)
        # lea datablock[100], consistente con setValues(100, ...).
        self.context = ModbusServerContext(
            slaves={
                slave_id: ModbusSlaveContext(
                    co=self.coils,
                    di=self.discrete_inputs,
                    hr=self.holding_registers,
                    ir=self.input_registers,
                    zero_mode=True
                )
            },
            single=False
        )

    async def start(self):
        if self.running:
            return
        self.running = True
        self.server_task = asyncio.create_task(
            StartAsyncTcpServer(
                context=self.context,
                address=(self.host, self.port)
            )
        )
        logging.info(f"Modbus TCP server started on {self.host}:{self.port}")

    async def stop(self):
        if not self.running:
            return
        self.running = False
        if self.server_task:
            self.server_task.cancel()
            try:
                await self.server_task
            except asyncio.CancelledError:
                pass
        logging.info("Modbus TCP server stopped")

    def add_mapping(self, address, data_type, signal_id):
        self.mappings[address] = {
            'signal_id': signal_id,
            'data_type': data_type
        }
        # Pre-inicializar con ceros para evitar ILLEGAL DATA ADDRESS
        # antes del primer ciclo del update loop
        addr = int(address)
        if data_type == 'BOOL':
            self.coils.setValues(addr, [0])
        elif data_type in ('FLOAT32', 'INT32', 'UINT32'):
            self.holding_registers.setValues(addr, [0, 0])
        else:
            self.holding_registers.setValues(addr, [0])

    def update_value(self, address, value, data_type):
        addr = int(address)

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
        addr = int(address)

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
