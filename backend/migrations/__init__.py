"""Versioned SQLite migrations.

Migrations live in ``migrations/versions/`` as numbered Python modules
(``001_*.py``, ``002_*.py``, …). Each must export:

- ``VERSION`` — integer version number
- ``NAME`` — short slug
- ``upgrade(cursor)`` — apply schema changes (idempotent where practical)
"""
from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path

from database import get_db

VERSIONS_DIR = Path(__file__).resolve().parent / 'versions'
_MIGRATION_RE = re.compile(r'^(\d+)_.+\.py$')


def _ensure_migrations_table(cursor):
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')


def _applied_versions(cursor):
    cursor.execute('SELECT version FROM schema_migrations ORDER BY version')
    return {row[0] for row in cursor.fetchall()}


def _discover_migrations():
    migrations = []
    if not VERSIONS_DIR.is_dir():
        return migrations

    for path in sorted(VERSIONS_DIR.iterdir()):
        match = _MIGRATION_RE.match(path.name)
        if not match:
            continue
        version = int(match.group(1))
        spec = importlib.util.spec_from_file_location(
            f'migrations.versions.{path.stem}', path
        )
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        if not hasattr(module, 'upgrade'):
            raise RuntimeError(f'Migration {path.name} missing upgrade()')
        migrations.append({
            'version': getattr(module, 'VERSION', version),
            'name': getattr(module, 'NAME', path.stem),
            'upgrade': module.upgrade,
            'path': path.name,
        })

    migrations.sort(key=lambda m: m['version'])
    return migrations


def run_migrations(conn=None):
    """Apply all pending migrations. Returns list of applied version numbers."""
    own_conn = conn is None
    if own_conn:
        conn = get_db()
    cursor = conn.cursor()
    applied = []

    try:
        _ensure_migrations_table(cursor)
        conn.commit()

        already = _applied_versions(cursor)
        for migration in _discover_migrations():
            version = migration['version']
            if version in already:
                continue
            print(f"Migrating: {version:03d}_{migration['name']}...")
            migration['upgrade'](cursor)
            cursor.execute(
                'INSERT INTO schema_migrations (version, name) VALUES (?, ?)',
                (version, migration['name'])
            )
            conn.commit()
            applied.append(version)
            print(f"Migration complete: {version:03d}_{migration['name']}")
    finally:
        if own_conn:
            conn.close()

    return applied


def get_schema_version():
    """Return the highest applied migration version, or 0 if none."""
    conn = get_db()
    try:
        cursor = conn.cursor()
        _ensure_migrations_table(cursor)
        cursor.execute('SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations')
        return cursor.fetchone()['v']
    finally:
        conn.close()
