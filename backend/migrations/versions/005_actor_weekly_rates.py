"""Stamp purchases/usage with actor_id and store weekly-only usage rates.

Weather on PR #7 uses version 4. This migration is 5 so either PR can land
first; if 4 is still pending, it still applies afterward.
"""

VERSION = 5
NAME = 'actor_weekly_rates'


def _columns(cursor, table):
    cursor.execute(f'PRAGMA table_info({table})')
    return {row[1] for row in cursor.fetchall()}


def weekly_usage_rate(rate, period):
    """Convert a stored rate into a per-week quantity."""
    try:
        value = float(rate)
    except (TypeError, ValueError):
        value = 0.0
    period = (period or 'week').strip().lower()
    if period == 'day':
        return round(value * 7.0, 4)
    if period == 'month':
        return round(value * 7.0 / 30.0, 4)
    return value


def upgrade(cursor):
    if 'actor_id' not in _columns(cursor, 'purchases'):
        cursor.execute(
            'ALTER TABLE purchases ADD COLUMN actor_id INTEGER REFERENCES members(id)'
        )

    if 'actor_id' not in _columns(cursor, 'usage_log'):
        cursor.execute(
            'ALTER TABLE usage_log ADD COLUMN actor_id INTEGER REFERENCES members(id)'
        )

    cursor.execute(
        'SELECT id, default_usage_rate, usage_rate_period FROM consumable_types'
    )
    for row in cursor.fetchall():
        period = row['usage_rate_period']
        weekly = weekly_usage_rate(row['default_usage_rate'], period)
        cursor.execute(
            '''
            UPDATE consumable_types
            SET default_usage_rate = ?, usage_rate_period = 'week'
            WHERE id = ?
            ''',
            (weekly, row['id']),
        )
        cursor.execute(
            'SELECT custom_usage_rate FROM inventory WHERE consumable_type_id = ?',
            (row['id'],),
        )
        inv = cursor.fetchone()
        if not inv or inv['custom_usage_rate'] is None:
            continue
        cursor.execute(
            '''
            UPDATE inventory
            SET custom_usage_rate = ?
            WHERE consumable_type_id = ?
            ''',
            (weekly_usage_rate(inv['custom_usage_rate'], period), row['id']),
        )
