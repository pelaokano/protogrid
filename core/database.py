import sqlite3
import json
import logging
import threading


class SimulatorDB:
    def __init__(self, db_path='simulator.db'):
        self.db_path = db_path
        self._local = threading.local()
        conn = self._get_conn()
        self._create_tables(conn)

    def _get_conn(self):
        if not hasattr(self._local, 'conn') or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path)
            self._local.conn.row_factory = sqlite3.Row
        return self._local.conn

    def _create_tables(self, conn):
        cursor = conn.cursor()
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
        conn.commit()

    def add_signal(self, name, signal_type, data_type, config, direction='TX', protocol_id=None, address=None):
        conn = self._get_conn()
        cursor = conn.cursor()
        config_json = json.dumps(config) if isinstance(config, dict) else config
        cursor.execute('''
            INSERT INTO signals (name, signal_type, data_type, config, direction, protocol_id, address)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (name, signal_type, data_type, config_json, direction, protocol_id, address))
        conn.commit()
        return cursor.lastrowid

    def get_signals(self, enabled_only=False, direction=None):
        conn = self._get_conn()
        cursor = conn.cursor()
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
        if direction is not None:
            query += ' AND s.direction = ?'
            params.append(direction)
        query += ' ORDER BY s.id'
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]

    def update_signal_value(self, signal_id, value):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('UPDATE signals SET current_value = ? WHERE id = ?', (value, signal_id))
        conn.commit()

    def update_signal(self, signal_id, **kwargs):
        conn = self._get_conn()
        cursor = conn.cursor()
        allowed = {'name', 'signal_type', 'data_type', 'config', 'direction', 'protocol_id', 'address', 'enabled'}
        fields = {k: v for k, v in kwargs.items() if k in allowed}
        if not fields:
            return
        set_clause = ', '.join(f'{k} = ?' for k in fields)
        values = list(fields.values()) + [signal_id]
        cursor.execute(f'UPDATE signals SET {set_clause} WHERE id = ?', values)
        conn.commit()

    def delete_signal(self, signal_id):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM signals WHERE id = ?', (signal_id,))
        conn.commit()

    def toggle_signal(self, signal_id):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('UPDATE signals SET enabled = NOT enabled WHERE id = ?', (signal_id,))
        conn.commit()

    def add_protocol(self, name, protocol_type, config, direction='TX'):
        conn = self._get_conn()
        cursor = conn.cursor()
        config_json = json.dumps(config) if isinstance(config, dict) else config
        cursor.execute('''
            INSERT INTO protocols (name, protocol_type, config, direction)
            VALUES (?, ?, ?, ?)
        ''', (name, protocol_type, config_json, direction))
        conn.commit()
        return cursor.lastrowid

    def get_protocols(self, enabled_only=False, direction=None):
        conn = self._get_conn()
        cursor = conn.cursor()
        query = 'SELECT * FROM protocols WHERE 1=1'
        params = []
        if enabled_only:
            query += ' AND enabled = 1'
        if direction is not None:
            query += ' AND direction = ?'
            params.append(direction)
        query += ' ORDER BY id'
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]

    def update_protocol_status(self, protocol_id, status):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('UPDATE protocols SET status = ? WHERE id = ?', (status, protocol_id))
        conn.commit()

    def delete_protocol(self, protocol_id):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM protocols WHERE id = ?', (protocol_id,))
        conn.commit()

    def toggle_protocol(self, protocol_id):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('UPDATE protocols SET enabled = NOT enabled WHERE id = ?', (protocol_id,))
        conn.commit()

    def close(self):
        if hasattr(self._local, 'conn') and self._local.conn:
            self._local.conn.close()
            self._local.conn = None
