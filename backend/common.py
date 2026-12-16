"""Shared auth decorator, validation helpers, and stock-setup utilities."""
from functools import wraps

from flask import jsonify, session

from database import get_db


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
