import asyncio
from asyncua import Server, ua
from asyncua.common.methods import uamethod
from datetime import datetime
import logging

class OPCUAServer:
    def __init__(self, host='0.0.0.0', port=4840, namespace='SCADA_Simulator'):
        self.host = host
        self.port = port
        self.namespace = namespace
        self.running = False
        self.server = None
        self.nodes = {}
        self.namespace_idx = None
        self.root_folder = None
        # senales registradas antes de start(); se crean en start()
        self._pending_signals = []  # [(signal_name, data_type, signal_id, initial_value)]
    
    async def start(self):
        if self.running:
            return

        max_retries = 5
        retry_delay = 2.0

        for attempt in range(1, max_retries + 1):
            try:
                self.server = Server()
                await self.server.init()

                self.server.set_endpoint(f'opc.tcp://{self.host}:{self.port}/freeopcua/server/')
                self.server.set_server_name("SCADA Protocol Simulator")
                self.server.set_security_policy([ua.SecurityPolicyType.NoSecurity])

                self.namespace_idx = await self.server.register_namespace(self.namespace)

                objects = self.server.get_objects_node()
                self.root_folder = await objects.add_folder(self.namespace_idx, "SimulatorSignals")

                await self.server.start()
                self.running = True
                logging.info(f"OPC UA server started on {self.host}:{self.port}")

                for sig_name, data_type, signal_id, initial_value in self._pending_signals:
                    await self.add_signal(sig_name, data_type, signal_id, initial_value)
                self._pending_signals.clear()
                return

            except OSError as e:
                if e.errno == 10048 or e.errno == 98:  # WSAEADDRINUSE / EADDRINUSE
                    logging.warning(
                        f"OPC UA port {self.port} busy (attempt {attempt}/{max_retries}), retrying in {retry_delay}s..."
                    )
                    self.root_folder = None
                    if self.server:
                        try:
                            await self.server.stop()
                        except Exception:
                            pass
                        self.server = None
                    if attempt < max_retries:
                        await asyncio.sleep(retry_delay)
                    else:
                        logging.error(f"OPC UA server could not bind to port {self.port} after {max_retries} attempts")
                        raise
                else:
                    raise
    
    async def stop(self):
        if not self.running:
            return

        self.running = False

        try:
            await self.server.stop()
        except Exception as e:
            logging.warning(f"OPC UA stop error (ignorado): {e}")
        finally:
            # Resetear estado para que start() pueda reutilizar el objeto
            self.server        = None
            self.root_folder   = None
            self.namespace_idx = None
            self.nodes.clear()
            self._pending_signals.clear()

        # Pequena espera para que el SO libere el puerto (TIME_WAIT en Windows)
        await asyncio.sleep(0.5)
        logging.info("OPC UA server stopped")
    
    async def add_signal(self, signal_name, data_type, signal_id, initial_value=0):
        # Si el servidor aun no ha arrancado, encolar para registrar en start()
        if self.root_folder is None:
            self._pending_signals.append((signal_name, data_type, signal_id, initial_value))
            return None

        if data_type == 'BOOL':
            node = await self.root_folder.add_variable(
                self.namespace_idx,
                signal_name,
                bool(initial_value)
            )
            await node.set_writable()
        
        elif data_type in ['INT16', 'INT32']:
            node = await self.root_folder.add_variable(
                self.namespace_idx,
                signal_name,
                int(initial_value),
                varianttype=ua.VariantType.Int32
            )
            await node.set_writable()
        
        elif data_type in ['UINT16', 'UINT32']:
            node = await self.root_folder.add_variable(
                self.namespace_idx,
                signal_name,
                int(initial_value),
                varianttype=ua.VariantType.UInt32
            )
            await node.set_writable()
        
        elif data_type == 'FLOAT32':
            node = await self.root_folder.add_variable(
                self.namespace_idx,
                signal_name,
                float(initial_value),
                varianttype=ua.VariantType.Float
            )
            await node.set_writable()
        
        else:
            node = await self.root_folder.add_variable(
                self.namespace_idx,
                signal_name,
                initial_value
            )
            await node.set_writable()
        
        self.nodes[signal_id] = node
        return node
    
    async def update_value(self, signal_id, value, data_type):
        if signal_id not in self.nodes:
            return

        node = self.nodes[signal_id]

        # Mapear data_type al VariantType con el que se creo el nodo.
        # Pasar float() directamente hace que asyncua infiera Double (11)
        # en lugar de Float (10), causando BadTypeMismatch.
        type_map = {
            'BOOL':   (ua.VariantType.Boolean, bool),
            'INT16':  (ua.VariantType.Int16,   int),
            'INT32':  (ua.VariantType.Int32,   int),
            'UINT16': (ua.VariantType.UInt16,  int),
            'UINT32': (ua.VariantType.UInt32,  int),
            'FLOAT32':(ua.VariantType.Float,   float),
        }
        if data_type in type_map:
            vt, cast = type_map[data_type]
            dv = ua.DataValue(
                ua.Variant(cast(value), vt),
                SourceTimestamp=datetime.now()
            )
            await node.write_value(dv)
        else:
            await node.write_value(ua.DataValue(
                ua.Variant(value),
                SourceTimestamp=datetime.now()
            ))
    
    async def read_value(self, signal_id):
        if signal_id not in self.nodes:
            return None
        
        node = self.nodes[signal_id]
        return await node.read_value()
