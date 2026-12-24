from contextlib import contextmanager
import os
import sqlite3
from config import Config


def _connect():
    """Open a SQLite connection with WAL and foreign keys enabled."""
    db_dir = os.path.dirname(os.path.abspath(Config.DATABASE_PATH))
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(Config.DATABASE_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA foreign_keys=ON')
    return conn


def get_db():
    return _connect()


@contextmanager
def get_db_connection():
    """Context manager for database connections with automatic commit/rollback."""
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def migrate_remove_duplicates(cursor):
    """Remove duplicate consumable_types and rebuild table with UNIQUE constraint."""
    cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='consumable_types'"
    )
    if not cursor.fetchone():
        return

    cursor.execute('''
        SELECT category_id, name, COUNT(*) as cnt
        FROM consumable_types
        GROUP BY category_id, name
        HAVING cnt > 1
    ''')
    if not cursor.fetchone():
        return

    print("Migrating: Removing duplicate consumable_types...")

    cursor.execute('DROP TABLE IF EXISTS consumable_types_new')
    cursor.execute('''
        CREATE TABLE consumable_types_new (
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
        INSERT INTO consumable_types_new
            (category_id, name, unit, default_usage_rate, usage_rate_period,
             min_stock_level, notes, created_at)
        SELECT category_id, name, unit, default_usage_rate, usage_rate_period,
               min_stock_level, notes, created_at
        FROM consumable_types
        WHERE id IN (
            SELECT MIN(id) FROM consumable_types GROUP BY category_id, name
        )
    ''')

    cursor.execute('''
        SELECT MIN(id) as keep_id, category_id, name
        FROM consumable_types
        GROUP BY category_id, name
    ''')
    items_to_keep = {row[0]: (row[1], row[2]) for row in cursor.fetchall()}

    ids = list(items_to_keep.keys())
    if ids:
        placeholders = ','.join('?' * len(ids))
        for table in ('inventory', 'purchases', 'usage_log'):
            cursor.execute(f'''
                DELETE FROM {table}
                WHERE consumable_type_id NOT IN ({placeholders})
            ''', ids)

    cursor.execute('SELECT id, category_id, name FROM consumable_types_new')
    new_items = {(row[1], row[2]): row[0] for row in cursor.fetchall()}

    for old_id, (cat_id, name) in items_to_keep.items():
        new_id = new_items.get((cat_id, name))
        if new_id and old_id != new_id:
            for table in ('inventory', 'purchases', 'usage_log'):
                cursor.execute(
                    f'UPDATE {table} SET consumable_type_id = ? WHERE consumable_type_id = ?',
                    (new_id, old_id)
                )

    cursor.execute('DROP TABLE consumable_types')
    cursor.execute('ALTER TABLE consumable_types_new RENAME TO consumable_types')
    print("Migration complete: Duplicates removed.")


def seed_defaults(cursor):
    """Insert default categories and consumables. Safe to re-run (OR IGNORE)."""
    default_categories = [
        ('Household', '🏠'),
        ('Food & Pantry', '🍎'),
        ('Personal Care', '🧴')
    ]

    for name, icon in default_categories:
        cursor.execute(
            'INSERT OR IGNORE INTO categories (name, icon) VALUES (?, ?)',
            (name, icon)
        )

    # Resolve category IDs by name so seed is not brittle to id order
    cursor.execute('SELECT id, name FROM categories')
    cat_ids = {row['name']: row['id'] for row in cursor.fetchall()}

    default_consumables = [
        ('Household', 'Toilet Paper', 'rolls', 7.0, 'week', 4),
        ('Household', 'Paper Towels', 'rolls', 2.0, 'week', 2),
        ('Household', 'Dish Soap', 'bottles', 0.23, 'week', 1),
        ('Household', 'Laundry Detergent', 'loads', 10.0, 'week', 20),
        ('Household', 'Trash Bags', 'bags', 7.0, 'week', 10),
        ('Household', 'Diapers', 'diapers', 35.0, 'week', 50),
        ('Household', 'Baby Wipes', 'packs', 2.0, 'week', 2),
        ('Household', 'Cleaning Spray', 'bottles', 0.23, 'week', 1),
        ('Household', 'Sponges', 'sponges', 0.47, 'week', 2),
        ('Food & Pantry', 'Milk', 'gallons', 3.0, 'week', 2),
        ('Food & Pantry', 'Bread', 'loaves', 2.0, 'week', 1),
        ('Food & Pantry', 'Eggs', 'dozens', 2.0, 'week', 1),
        ('Food & Pantry', 'Butter', 'sticks', 2.0, 'week', 2),
        ('Food & Pantry', 'Cereal', 'boxes', 2.0, 'week', 2),
        ('Food & Pantry', 'Juice Boxes', 'boxes', 15.0, 'week', 10),
        ('Food & Pantry', 'Snack Crackers', 'boxes', 2.0, 'week', 2),
        ('Food & Pantry', 'Fruit Snacks', 'boxes', 1.0, 'week', 1),
        ('Food & Pantry', 'Pasta', 'boxes', 2.0, 'week', 3),
        ('Food & Pantry', 'Rice', 'pounds', 1.0, 'week', 2),
        ('Personal Care', 'Toothpaste', 'tubes', 0.23, 'week', 1),
        ('Personal Care', 'Shampoo', 'bottles', 0.23, 'week', 1),
        ('Personal Care', 'Conditioner', 'bottles', 0.23, 'week', 1),
        ('Personal Care', 'Body Wash', 'bottles', 0.47, 'week', 1),
        ('Personal Care', 'Hand Soap', 'bottles', 0.47, 'week', 2),
        ('Personal Care', 'Lotion', 'bottles', 0.23, 'week', 1),
        ('Personal Care', 'Sunscreen', 'bottles', 0.23, 'week', 1),
        ('Personal Care', 'Band-Aids', 'boxes', 0.23, 'week', 1),
        ('Personal Care', "Children's Tylenol", 'bottles', 0.23, 'week', 1),
    ]

    for cat_name, name, unit, rate, period, min_stock in default_consumables:
        cat_id = cat_ids.get(cat_name)
        if not cat_id:
            continue
        cursor.execute('''
            INSERT OR IGNORE INTO consumable_types
            (category_id, name, unit, default_usage_rate, usage_rate_period, min_stock_level)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (cat_id, name, unit, rate, period, min_stock))

    cursor.execute('''
        INSERT OR IGNORE INTO inventory (consumable_type_id, current_quantity)
        SELECT id, 0 FROM consumable_types
        WHERE id NOT IN (SELECT consumable_type_id FROM inventory)
    ''')


def init_db():
    """Run versioned migrations, legacy duplicate cleanup, then seed defaults."""
    from migrations import run_migrations

    conn = get_db()
    cursor = conn.cursor()

    # Legacy one-off cleanup for DBs that predate UNIQUE(category_id, name)
    migrate_remove_duplicates(cursor)
    conn.commit()

    run_migrations(conn)

    cursor = conn.cursor()
    seed_defaults(cursor)
    bootstrap_member_credentials(cursor)
    conn.commit()
    conn.close()


def bootstrap_member_credentials(cursor):
    """Map legacy shared APP_PASSWORD onto Admin if they have no login yet.

    Existing installs keep signing in as Admin with the password they already
    set in the environment. Once any member has a credential, this is a no-op
    so a later APP_PASSWORD change cannot reset household logins.
    """
    from config import Config
    from credentials import hash_credential, member_has_credential

    cursor.execute(
        'SELECT id, name, role, password_hash, pin_hash FROM members WHERE is_active = 1'
    )
    members = cursor.fetchall()
    if any(member_has_credential(row) for row in members):
        return

    password = Config.APP_PASSWORD
    if not password:
        return

    admin = None
    for row in members:
        if row['name'] == 'Admin' and row['role'] == 'adult':
            admin = row
            break
    if admin is None:
        for row in members:
            if row['role'] == 'adult':
                admin = row
                break
    if admin is None and members:
        admin = members[0]
    if admin is None:
        return

    kind, hashed, err = hash_credential(password)
    if err or not hashed:
        return
    if kind == 'pin':
        cursor.execute(
            'UPDATE members SET pin_hash = ?, password_hash = NULL WHERE id = ?',
            (hashed, admin['id']),
        )
    else:
        cursor.execute(
            'UPDATE members SET password_hash = ?, pin_hash = NULL WHERE id = ?',
            (hashed, admin['id']),
        )


if __name__ == '__main__':
    init_db()
    print("Database initialized successfully!")
