import sqlite3
import time
from datetime import datetime, timedelta
import logging
import csv
import json

class Historian:
    """
    Sistema de almacenamiento histórico de señales
    - Buffer en memoria para escrituras eficientes
    - Agregación automática por minuto/hora/día
    - Exportación a múltiples formatos
    """
    
    def __init__(self, db_path='simulator_history.db'):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.create_tables()
        self.buffer = []
        self.buffer_size = 100
        logging.info(f"Historian initialized: {db_path}")
    
    def create_tables(self):
        cursor = self.conn.cursor()
        
        # Tabla principal de históricos (raw data)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS signal_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                signal_id INTEGER NOT NULL,
                timestamp INTEGER NOT NULL,
                value REAL NOT NULL,
                quality TEXT DEFAULT 'good'
            )
        ''')
        
        # Índice compuesto para búsquedas rápidas
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_signal_timestamp 
            ON signal_history(signal_id, timestamp DESC)
        ''')
        
        # Tabla de agregaciones por minuto
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS signal_history_minute (
                signal_id INTEGER NOT NULL,
                timestamp INTEGER NOT NULL,
                min_value REAL,
                max_value REAL,
                avg_value REAL,
                count INTEGER,
                PRIMARY KEY (signal_id, timestamp)
            )
        ''')
        
        # Tabla de agregaciones por hora
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS signal_history_hour (
                signal_id INTEGER NOT NULL,
                timestamp INTEGER NOT NULL,
                min_value REAL,
                max_value REAL,
                avg_value REAL,
                count INTEGER,
                PRIMARY KEY (signal_id, timestamp)
            )
        ''')
        
        # Tabla de metadatos
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS history_metadata (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        ''')
        
        self.conn.commit()
    
    def log_value(self, signal_id, value, quality='good'):
        """Registrar valor en buffer (escritura diferida)"""
        timestamp = int(time.time() * 1000)
        self.buffer.append((signal_id, timestamp, value, quality))
        
        if len(self.buffer) >= self.buffer_size:
            self.flush()
    
    def flush(self):
        """Escribir buffer a base de datos"""
        if not self.buffer:
            return
        
        try:
            cursor = self.conn.cursor()
            cursor.executemany(
                'INSERT INTO signal_history (signal_id, timestamp, value, quality) VALUES (?, ?, ?, ?)',
                self.buffer
            )
            self.conn.commit()
            
            count = len(self.buffer)
            self.buffer.clear()
            logging.debug(f"Historian: flushed {count} records")
        except Exception as e:
            logging.error(f"Historian flush error: {e}")
    
    def get_history(self, signal_id, start_time=None, end_time=None, limit=10000):
        """
        Obtener histórico de una señal
        
        Args:
            signal_id: ID de señal
            start_time: Timestamp inicio (ms), None = última hora
            end_time: Timestamp fin (ms), None = ahora
            limit: Máximo de registros
            
        Returns:
            Lista de tuplas (timestamp, value, quality)
        """
        cursor = self.conn.cursor()
        
        if start_time is None:
            start_time = int((time.time() - 3600) * 1000)
        if end_time is None:
            end_time = int(time.time() * 1000)
        
        cursor.execute('''
            SELECT timestamp, value, quality 
            FROM signal_history 
            WHERE signal_id = ? 
              AND timestamp >= ? 
              AND timestamp <= ?
            ORDER BY timestamp ASC
            LIMIT ?
        ''', (signal_id, start_time, end_time, limit))
        
        return cursor.fetchall()
    
    def get_latest(self, signal_id, count=100):
        """Obtener últimos N valores de una señal"""
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT timestamp, value, quality 
            FROM signal_history 
            WHERE signal_id = ? 
            ORDER BY timestamp DESC 
            LIMIT ?
        ''', (signal_id, count))
        
        return list(reversed(cursor.fetchall()))
    
    def get_aggregated(self, signal_id, start_time, end_time, interval='minute'):
        """Obtener datos agregados (min/max/avg)"""
        table = f'signal_history_{interval}'
        cursor = self.conn.cursor()
        
        cursor.execute(f'''
            SELECT timestamp, min_value, max_value, avg_value, count
            FROM {table}
            WHERE signal_id = ?
              AND timestamp >= ?
              AND timestamp <= ?
            ORDER BY timestamp
        ''', (signal_id, start_time, end_time))
        
        return cursor.fetchall()
    
    def aggregate_to_minute(self):
        """Agregar datos raw a promedios por minuto"""
        cursor = self.conn.cursor()
        
        # Obtener último timestamp agregado
        cursor.execute('SELECT value FROM history_metadata WHERE key = ?', ('last_minute_agg',))
        result = cursor.fetchone()
        last_agg = int(result[0]) if result else 0
        
        # Agregar nuevos datos
        cursor.execute('''
            INSERT OR REPLACE INTO signal_history_minute
            SELECT 
                signal_id,
                (timestamp / 60000) * 60000 as minute_ts,
                MIN(value) as min_val,
                MAX(value) as max_val,
                AVG(value) as avg_val,
                COUNT(*) as cnt
            FROM signal_history
            WHERE timestamp > ?
            GROUP BY signal_id, minute_ts
        ''', (last_agg,))
        
        # Actualizar metadata
        current_time = int(time.time() * 1000)
        cursor.execute('''
            INSERT OR REPLACE INTO history_metadata (key, value) 
            VALUES (?, ?)
        ''', ('last_minute_agg', str(current_time)))
        
        self.conn.commit()
        logging.info("Aggregated to minute")
    
    def aggregate_to_hour(self):
        """Agregar datos de minuto a hora"""
        cursor = self.conn.cursor()
        
        cursor.execute('SELECT value FROM history_metadata WHERE key = ?', ('last_hour_agg',))
        result = cursor.fetchone()
        last_agg = int(result[0]) if result else 0
        
        cursor.execute('''
            INSERT OR REPLACE INTO signal_history_hour
            SELECT 
                signal_id,
                (timestamp / 3600000) * 3600000 as hour_ts,
                MIN(min_value),
                MAX(max_value),
                AVG(avg_value),
                SUM(count)
            FROM signal_history_minute
            WHERE timestamp > ?
            GROUP BY signal_id, hour_ts
        ''', (last_agg,))
        
        current_time = int(time.time() * 1000)
        cursor.execute('''
            INSERT OR REPLACE INTO history_metadata (key, value) 
            VALUES (?, ?)
        ''', ('last_hour_agg', str(current_time)))
        
        self.conn.commit()
        logging.info("Aggregated to hour")
    
    def cleanup_old_data(self, days=7):
        """Eliminar datos raw antiguos (mantener agregados)"""
        cutoff = int((time.time() - days * 86400) * 1000)
        
        cursor = self.conn.cursor()
        cursor.execute('DELETE FROM signal_history WHERE timestamp < ?', (cutoff,))
        deleted = cursor.rowcount
        self.conn.commit()
        
        logging.info(f"Cleaned up {deleted} old records (>{days} days)")
        
        # Vacuum para recuperar espacio
        cursor.execute('VACUUM')
    
    def get_statistics(self, signal_id, start_time, end_time):
        """Calcular estadísticas de una señal"""
        cursor = self.conn.cursor()
        
        cursor.execute('''
            SELECT 
                COUNT(*) as count,
                MIN(value) as min_val,
                MAX(value) as max_val,
                AVG(value) as avg_val
            FROM signal_history
            WHERE signal_id = ?
              AND timestamp >= ?
              AND timestamp <= ?
        ''', (signal_id, start_time, end_time))
        
        result = cursor.fetchone()
        
        if result[0] == 0:
            return {
                'count': 0,
                'min': 0,
                'max': 0,
                'avg': 0,
                'stddev': 0
            }
        
        # Calcular desviación estándar
        cursor.execute('''
            SELECT AVG((value - ?) * (value - ?))
            FROM signal_history
            WHERE signal_id = ?
              AND timestamp >= ?
              AND timestamp <= ?
        ''', (result[3], result[3], signal_id, start_time, end_time))
        
        variance = cursor.fetchone()[0] or 0
        
        return {
            'count': result[0],
            'min': result[1],
            'max': result[2],
            'avg': result[3],
            'stddev': variance ** 0.5
        }
    
    def export_to_csv(self, signal_ids, start_time, end_time, output_file, include_signal_names=True):
        """Exportar histórico a CSV"""
        cursor = self.conn.cursor()
        
        with open(output_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            
            if include_signal_names:
                writer.writerow(['Timestamp', 'DateTime', 'Signal_ID', 'Signal_Name', 'Value', 'Quality'])
            else:
                writer.writerow(['Timestamp', 'DateTime', 'Signal_ID', 'Value', 'Quality'])
            
            for signal_id in signal_ids:
                if include_signal_names:
                    # Requiere acceso a tabla signals del simulador
                    query = '''
                        SELECT h.timestamp, h.value, h.quality, s.name
                        FROM signal_history h
                        LEFT JOIN signals s ON h.signal_id = s.id
                        WHERE h.signal_id = ?
                          AND h.timestamp >= ?
                          AND h.timestamp <= ?
                        ORDER BY h.timestamp
                    '''
                    cursor.execute(query, (signal_id, start_time, end_time))
                    
                    for row in cursor.fetchall():
                        timestamp_ms = row[0]
                        dt_str = datetime.fromtimestamp(timestamp_ms/1000).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
                        writer.writerow([timestamp_ms, dt_str, signal_id, row[3], row[1], row[2]])
                else:
                    cursor.execute('''
                        SELECT timestamp, value, quality
                        FROM signal_history
                        WHERE signal_id = ?
                          AND timestamp >= ?
                          AND timestamp <= ?
                        ORDER BY timestamp
                    ''', (signal_id, start_time, end_time))
                    
                    for row in cursor.fetchall():
                        timestamp_ms = row[0]
                        dt_str = datetime.fromtimestamp(timestamp_ms/1000).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
                        writer.writerow([timestamp_ms, dt_str, signal_id, row[1], row[2]])
        
        logging.info(f"Exported to CSV: {output_file}")
        return output_file
    
    def export_to_json(self, signal_ids, start_time, end_time, output_file):
        """Exportar histórico a JSON"""
        cursor = self.conn.cursor()
        
        data = {}
        
        for signal_id in signal_ids:
            cursor.execute('''
                SELECT timestamp, value, quality
                FROM signal_history
                WHERE signal_id = ?
                  AND timestamp >= ?
                  AND timestamp <= ?
                ORDER BY timestamp
            ''', (signal_id, start_time, end_time))
            
            data[f'signal_{signal_id}'] = [
                {
                    'timestamp': row[0],
                    'datetime': datetime.fromtimestamp(row[0]/1000).isoformat(),
                    'value': row[1],
                    'quality': row[2]
                }
                for row in cursor.fetchall()
            ]
        
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
        
        logging.info(f"Exported to JSON: {output_file}")
        return output_file
    
    def get_database_size(self):
        """Obtener tamaño de base de datos"""
        cursor = self.conn.cursor()
        
        cursor.execute("SELECT COUNT(*) FROM signal_history")
        raw_count = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM signal_history_minute")
        minute_count = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM signal_history_hour")
        hour_count = cursor.fetchone()[0]
        
        import os
        file_size = os.path.getsize(self.db_path) if os.path.exists(self.db_path) else 0
        
        return {
            'file_size_mb': file_size / (1024 * 1024),
            'raw_records': raw_count,
            'minute_records': minute_count,
            'hour_records': hour_count
        }
    
    def close(self):
        """Cerrar conexión (flush buffer primero)"""
        self.flush()
        self.conn.close()
        logging.info("Historian closed")
