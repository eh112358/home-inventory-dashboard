"""Shared auth decorator, validation helpers, and stock-setup utilities."""
from functools import wraps

from flask import jsonify, session

from database import get_db


def default_actor_id(cursor):
    """First active household member — used until named-member sessions exist."""
    cursor.execute(
        'SELECT id FROM members WHERE is_active = 1 ORDER BY id LIMIT 1'
    )
    row = cursor.fetchone()
    return row['id'] if row else None


def resolve_actor_id(cursor, data):
    """Resolve who-did-it from the request, defaulting to the first member."""
    actor_id = data.get('actor_id') if data else None
    if actor_id is None or actor_id == '':
        return default_actor_id(cursor), None
    try:
        actor_id = int(actor_id)
    except (TypeError, ValueError):
        return None, 'actor_id must be an integer'
    cursor.execute(
        'SELECT id FROM members WHERE id = ? AND is_active = 1',
        (actor_id,)
    )
    if not cursor.fetchone():
        return None, 'actor_id not found'
    return actor_id, None


def resolve_optional_member_id(cursor, value, field_name='assignee_member_id'):
    """Parse an optional member FK. Empty / None means unassigned."""
    if value is None or value == '':
        return None, None
    try:
        member_id = int(value)
    except (TypeError, ValueError):
        return None, f'{field_name} must be an integer'
    cursor.execute(
        'SELECT id FROM members WHERE id = ? AND is_active = 1',
        (member_id,)
    )
    if not cursor.fetchone():
        return None, f'{field_name} not found'
    return member_id, None


def member_name(cursor, member_id):
    if not member_id:
        return None
    cursor.execute('SELECT name FROM members WHERE id = ?', (member_id,))
    row = cursor.fetchone()
    return row['name'] if row else None


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('authenticated'):
            return jsonify({'error': 'Unauthorized'}), 401
        return f(*args, **kwargs)
    return decorated_function


def validate_positive_number(value, field_name, required=True, allow_zero=False):
    if value is None:
        if required:
            return None, f"{field_name} is required"
        return None, None
    try:
        num = float(value)
        if allow_zero and num < 0:
            return None, f"{field_name} must be non-negative"
        if not allow_zero and num <= 0:
            return None, f"{field_name} must be positive"
        return num, None
    except (TypeError, ValueError):
        return None, f"{field_name} must be a valid number"


def validate_string(value, field_name, required=True, max_length=255):
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            return None, f"{field_name} is required"
        return None, None
    if not isinstance(value, str):
        return None, f"{field_name} must be a string"
    value = value.strip()
    if len(value) > max_length:
        return None, f"{field_name} must be at most {max_length} characters"
    return value, None


def is_stock_setup_complete(cursor):
    """Return whether initial stock setup has been marked complete."""
    cursor.execute(
        "SELECT value FROM app_settings WHERE key = 'stock_setup_complete'"
    )
    row = cursor.fetchone()
    return bool(row and row['value'] == '1')


def set_stock_setup_complete(cursor, complete=True):
    cursor.execute('''
        INSERT INTO app_settings (key, value, updated_at)
        VALUES ('stock_setup_complete', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET
            value = excluded.value,
            updated_at = CURRENT_TIMESTAMP
    ''', ('1' if complete else '0',))


def resolve_stock_setup_complete(cursor, conn=None):
    """
    Return setup completion, auto-completing for DBs that already have stock activity
    (purchases, usage, or any quantity > 0) so legacy installs are not stuck.
    """
    if is_stock_setup_complete(cursor):
        return True

    cursor.execute('SELECT COUNT(*) AS c FROM purchases')
    purchase_count = cursor.fetchone()['c']
    cursor.execute('SELECT COUNT(*) AS c FROM usage_log')
    usage_count = cursor.fetchone()['c']
    cursor.execute(
        'SELECT COUNT(*) AS c FROM inventory WHERE current_quantity > 0'
    )
    stocked_count = cursor.fetchone()['c']
    if purchase_count > 0 or usage_count > 0 or stocked_count > 0:
        set_stock_setup_complete(cursor, True)
        if conn is not None:
            conn.commit()
        return True
    return False
