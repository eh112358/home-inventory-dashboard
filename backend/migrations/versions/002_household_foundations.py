"""Household foundations for Phase 1 modules.

Adds members plus empty shopping / chores / pets tables so later module PRs
can land without another schema bootstrap. Auth still uses the shared
APP_PASSWORD; named-member sessions come in a follow-up.
"""

VERSION = 2
NAME = 'household_foundations'


def upgrade(cursor):
    # Named household members (actor attribution later)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'adult'
                CHECK (role IN ('adult', 'kid', 'guest')),
            pin_hash TEXT,
            password_hash TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Seed a single Admin adult if the table is empty (maps to shared password today)
    cursor.execute('SELECT COUNT(*) AS c FROM members')
    if cursor.fetchone()['c'] == 0:
        cursor.execute('''
            INSERT INTO members (name, role)
            VALUES ('Admin', 'adult')
        ''')

    # Optional in-app shopping list (AnyList bridge pushes via HA later)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS shopping_lists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL DEFAULT 'Shopping',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS shopping_list_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shopping_list_id INTEGER NOT NULL,
            consumable_type_id INTEGER,
            label TEXT NOT NULL,
            quantity REAL,
            unit TEXT,
            is_complete INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            completed_at TIMESTAMP,
            FOREIGN KEY (shopping_list_id) REFERENCES shopping_lists(id),
            FOREIGN KEY (consumable_type_id) REFERENCES consumable_types(id)
        )
    ''')

    # Chores
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS chores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            cadence TEXT NOT NULL DEFAULT 'as_needed'
                CHECK (cadence IN ('daily', 'weekly', 'as_needed')),
            assignee_member_id INTEGER,
            notes TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (assignee_member_id) REFERENCES members(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS chore_completions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chore_id INTEGER NOT NULL,
            actor_id INTEGER,
            completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            notes TEXT,
            FOREIGN KEY (chore_id) REFERENCES chores(id),
            FOREIGN KEY (actor_id) REFERENCES members(id)
        )
    ''')

    # Animal care
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            species TEXT,
            notes TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pet_care_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pet_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            cadence TEXT NOT NULL DEFAULT 'daily'
                CHECK (cadence IN ('daily', 'weekly', 'as_needed')),
            notes TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (pet_id) REFERENCES pets(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pet_care_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pet_care_task_id INTEGER NOT NULL,
            actor_id INTEGER,
            completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            notes TEXT,
            FOREIGN KEY (pet_care_task_id) REFERENCES pet_care_tasks(id),
            FOREIGN KEY (actor_id) REFERENCES members(id)
        )
    ''')
