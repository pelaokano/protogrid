import sqlite3
import json
from datetime import datetime
from pathlib import Path

class SimulatorDB:
    def __init__(self, db_path='simulator.db'):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.create_tables()
    
    def create_tables(self):
        cursor = self.conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS protocols (
                id INTEGER PRIMARY KEY,
                name TEXT UNIQUE NOT NULL,
                protocol_type TEXT NOT NULL,
                enabled INTEGER DEFAULT 1,
                config TEXT NOT NULL,
                last_start TIMESTAMP,
                status TEXT DEFAULT 'stopped'
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY,
                name TEXT UNIQUE NOT NULL,
                signal_type TEXT NOT NULL,
                data_type TEXT NOT NULL,
                current_value REAL,
                config TEXT NOT NULL,
                enabled INTEGER DEFAULT 1,
                last_update TIMESTAMP
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS signal_mappings (
                id INTEGER PRIMARY KEY,
                signal_id INTEGER NOT NULL,
                protocol_id INTEGER NOT NULL,
                address TEXT NOT NULL,
                FOREIGN KEY (signal_id) REFERENCES signals(id),
                FOREIGN KEY (protocol_id) REFERENCES protocols(id),
                UNIQUE(protocol_id, address)
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS scenarios (
                id INTEGER PRIMARY KEY,
                name TEXT UNIQUE NOT NULL,
                description TEXT,
                sequence TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        self.conn.commit()
    
    def add_protocol(self, name, protocol_type, config):
        cursor = self.conn.cursor()
        cursor.execute("""
            INSERT INTO protocols (name, protocol_type, config)
            VALUES (?, ?, ?)
        """, (name, protocol_type, json.dumps(config)))
        self.conn.commit()
        return cursor.lastrowid
    
    def get_protocols(self, enabled_only=False):
        cursor = self.conn.cursor()
        query = "SELECT * FROM protocols"
        if enabled_only:
            query += " WHERE enabled = 1"
        cursor.execute(query)
        return [dict(row) for row in cursor.fetchall()]
    
    def update_protocol_status(self, protocol_id, status):
        cursor = self.conn.cursor()
        cursor.execute("""
            UPDATE protocols 
            SET status = ?, last_start = ?
            WHERE id = ?
        """, (status, datetime.now(), protocol_id))
        self.conn.commit()
    
    def add_signal(self, name, signal_type, data_type, config):
        cursor = self.conn.cursor()
        cursor.execute("""
            INSERT INTO signals (name, signal_type, data_type, current_value, config)
            VALUES (?, ?, ?, ?, ?)
        """, (name, signal_type, data_type, 0.0, json.dumps(config)))
        self.conn.commit()
        return cursor.lastrowid
    
    def get_signals(self, enabled_only=False):
        cursor = self.conn.cursor()
        query = "SELECT * FROM signals"
        if enabled_only:
            query += " WHERE enabled = 1"
        cursor.execute(query)
        return [dict(row) for row in cursor.fetchall()]
    
    def update_signal_value(self, signal_id, value):
        cursor = self.conn.cursor()
        cursor.execute("""
            UPDATE signals 
            SET current_value = ?, last_update = ?
            WHERE id = ?
        """, (value, datetime.now(), signal_id))
        self.conn.commit()
    
    def add_mapping(self, signal_id, protocol_id, address):
        cursor = self.conn.cursor()
        cursor.execute("""
            INSERT INTO signal_mappings (signal_id, protocol_id, address)
            VALUES (?, ?, ?)
        """, (signal_id, protocol_id, address))
        self.conn.commit()
        return cursor.lastrowid
    
    def get_mappings(self, protocol_id=None):
        cursor = self.conn.cursor()
        query = """
            SELECT sm.*, s.name as signal_name, s.data_type, s.current_value, p.protocol_type
            FROM signal_mappings sm
            JOIN signals s ON sm.signal_id = s.id
            JOIN protocols p ON sm.protocol_id = p.id
        """
        if protocol_id:
            query += " WHERE sm.protocol_id = ?"
            cursor.execute(query, (protocol_id,))
        else:
            cursor.execute(query)
        return [dict(row) for row in cursor.fetchall()]
    
    def delete_signal(self, signal_id):
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM signal_mappings WHERE signal_id = ?", (signal_id,))
        cursor.execute("DELETE FROM signals WHERE id = ?", (signal_id,))
        self.conn.commit()
    
    def delete_protocol(self, protocol_id):
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM signal_mappings WHERE protocol_id = ?", (protocol_id,))
        cursor.execute("DELETE FROM protocols WHERE id = ?", (protocol_id,))
        self.conn.commit()
