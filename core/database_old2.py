import sqlite3
import json
import logging

class SimulatorDB:
    def __init__(self, db_path='simulator.db'):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.create_tables()
    
    def create_tables(self):
        cursor = self.conn.cursor()
        
        # Tabla de señales con dirección TX/RX y protocol asociado
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                signal_type TEXT NOT NULL,
                data_type TEXT NOT NULL,
                config TEXT NOT NULL,
                direction TEXT NOT NULL DEFAULT 'TX',
                protocol_id INTEGER,
                address TEXT,
                current_value REAL DEFAULT 0,
                enabled INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (protocol_id) REFERENCES protocols(id) ON DELETE SET NULL
            )
        ''')
        
        # Tabla de protocolos
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS protocols (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                protocol_type TEXT NOT NULL,
                direction TEXT NOT NULL DEFAULT 'TX',
                config TEXT NOT NULL,
                enabled INTEGER DEFAULT 1,
                status TEXT DEFAULT 'stopped',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        self.conn.commit()
    
    def add_signal(self, name, signal_type, data_type, config, direction='TX', protocol_id=None, address=None):
        cursor = self.conn.cursor()
        config_json = json.dumps(config) if isinstance(config, dict) else config
        
        cursor.execute('''
            INSERT INTO signals (name, signal_type, data_type, config, direction, protocol_id, address)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (name, signal_type, data_type, config_json, direction, protocol_id, address))
        
        self.conn.commit()
        return cursor.lastrowid
    
    def get_signals(self, enabled_only=False, direction=None):
        cursor = self.conn.cursor()
        
        query = '''
            SELECT 
                s.*,
                p.name as protocol_name,
                p.protocol_type,
                p.direction as protocol_direction
            FROM signals s
            LEFT JOIN protocols p ON s.protocol_id = p.id
            WHERE 1=1
        '''
        params = []
        
        if enabled_only:
            query += ' AND s.enabled = 1'
        
        if direction:
            query += ' AND s.direction = ?'
            params.append(direction)
        
        query += ' ORDER BY s.id'
        
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]
    
    def update_signal_value(self, signal_id, value):
        cursor = self.conn.cursor()
        cursor.execute('UPDATE signals SET current_value = ? WHERE id = ?', (value, signal_id))
        self.conn.commit()
    
    def delete_signal(self, signal_id):
        cursor = self.conn.cursor()
        cursor.execute('DELETE FROM signals WHERE id = ?', (signal_id,))
        self.conn.commit()
    
    def toggle_signal(self, signal_id):
        cursor = self.conn.cursor()
        cursor.execute('UPDATE signals SET enabled = NOT enabled WHERE id = ?', (signal_id,))
        self.conn.commit()
    
    def add_protocol(self, name, protocol_type, config, direction='TX'):
        cursor = self.conn.cursor()
        config_json = json.dumps(config) if isinstance(config, dict) else config
        
        cursor.execute('''
            INSERT INTO protocols (name, protocol_type, config, direction)
            VALUES (?, ?, ?, ?)
        ''', (name, protocol_type, config_json, direction))
        
        self.conn.commit()
        return cursor.lastrowid
    
    def get_protocols(self, enabled_only=False, direction=None):
        cursor = self.conn.cursor()
        
        query = 'SELECT * FROM protocols WHERE 1=1'
        params = []
        
        if enabled_only:
            query += ' AND enabled = 1'
        
        if direction:
            query += ' AND direction = ?'
            params.append(direction)
        
        query += ' ORDER BY id'
        
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]
    
    def update_protocol_status(self, protocol_id, status):
        cursor = self.conn.cursor()
        cursor.execute('UPDATE protocols SET status = ? WHERE id = ?', (status, protocol_id))
        self.conn.commit()
    
    def delete_protocol(self, protocol_id):
        cursor = self.conn.cursor()
        cursor.execute('DELETE FROM protocols WHERE id = ?', (protocol_id,))
        self.conn.commit()
    
    def toggle_protocol(self, protocol_id):
        cursor = self.conn.cursor()
        cursor.execute('UPDATE protocols SET enabled = NOT enabled WHERE id = ?', (protocol_id,))
        self.conn.commit()
    
    
    def close(self):
        self.conn.close()
