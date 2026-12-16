"""Baseline inventory schema (Phase 0 tables).

Uses CREATE IF NOT EXISTS so existing Phase 0 databases upgrade cleanly.
"""

VERSION = 1
NAME = 'baseline'


def upgrade(cursor):
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            icon TEXT DEFAULT '📦'
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS consumable_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            unit TEXT NOT NULL DEFAULT 'units',
            default_usage_rate REAL NOT NULL DEFAULT 1.0,
            usage_rate_period TEXT NOT NULL DEFAULT 'week',
            min_stock_level REAL NOT NULL DEFAULT 1.0,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (category_id) REFERENCES categories(id),
            UNIQUE(category_id, name)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS inventory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            consumable_type_id INTEGER NOT NULL UNIQUE,
            current_quantity REAL NOT NULL DEFAULT 0,
            custom_usage_rate REAL,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (consumable_type_id) REFERENCES consumable_types(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS purchases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            consumable_type_id INTEGER NOT NULL,
            quantity REAL NOT NULL,
            purchase_date DATE NOT NULL,
            price REAL,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (consumable_type_id) REFERENCES consumable_types(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS usage_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            consumable_type_id INTEGER NOT NULL,
            quantity_used REAL NOT NULL,
            usage_date DATE NOT NULL,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (consumable_type_id) REFERENCES consumable_types(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
