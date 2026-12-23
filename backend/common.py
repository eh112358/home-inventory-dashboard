"""Shared auth decorator, validation helpers, and stock-setup utilities."""
from functools import wraps

from flask import jsonify, session

from database import get_db


HOUSEHOLD_SETUP_KEY = 'household_setup_complete'


def serialize_member(row, include_credential_flag=True):
    item = {
        'id': row['id'],
        'name': row['name'],
        'role': row['role'],
        'is_active': row['is_active'],
        'created_at': row['created_at'],
    }
    if include_credential_flag:
        item['has_credential'] = bool(row['password_hash'] or row['pin_hash'])
    return item


def current_member():
    """Return the signed-in active member row, or None (and clear a stale session)."""
    if not session.get('authenticated') or not session.get('member_id'):
        return None
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute(
            '''
            SELECT id, name, role, is_active, created_at, password_hash, pin_hash
            FROM members WHERE id = ?
            ''',
            (session['member_id'],),
        )
        row = cursor.fetchone()
    finally:
        conn.close()
    if not row or not row['is_active']:
        session.clear()
        return None
    session['member_name'] = row['name']
    session['member_role'] = row['role']
    return row


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_member():
            return jsonify({'error': 'Unauthorized'}), 401
        return f(*args, **kwargs)
    return decorated_function


def adult_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        member = current_member()
        if not member:
            return jsonify({'error': 'Unauthorized'}), 401
        if member['role'] != 'adult':
            return jsonify({'error': 'Adults only'}), 403
        return f(*args, **kwargs)
    return decorated_function


def session_actor_id(cursor):
    """Who-did-it is always the signed-in household member."""
    member_id = session.get('member_id')
    if not member_id:
        return None, 'Not signed in'
    cursor.execute(
        'SELECT id FROM members WHERE id = ? AND is_active = 1',
        (member_id,),
    )
    if not cursor.fetchone():
        return None, 'Signed-in member is not active'
    return member_id, None


def default_actor_id(cursor):
    """Deprecated: attribution now uses the signed-in member."""
    return session_actor_id(cursor)[0]


def resolve_actor_id(cursor, data=None):
    """Ignore client-supplied actor_id; stamp the session member."""
    return session_actor_id(cursor)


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


def is_household_setup_complete(cursor):
    cursor.execute(
        'SELECT value FROM app_settings WHERE key = ?',
        (HOUSEHOLD_SETUP_KEY,),
    )
    row = cursor.fetchone()
    if row and row['value'] == '1':
        return True
    cursor.execute('SELECT COUNT(*) AS c FROM members WHERE is_active = 1')
    return cursor.fetchone()['c'] > 1


def set_household_setup_complete(cursor, complete=True):
    cursor.execute('''
        INSERT INTO app_settings (key, value, updated_at)
        VALUES (?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET
            value = excluded.value,
            updated_at = CURRENT_TIMESTAMP
    ''', (HOUSEHOLD_SETUP_KEY, '1' if complete else '0'))


def any_member_can_sign_in(cursor):
    cursor.execute(
        '''
        SELECT COUNT(*) AS c FROM members
        WHERE is_active = 1
          AND (
            (password_hash IS NOT NULL AND password_hash != '')
            OR (pin_hash IS NOT NULL AND pin_hash != '')
          )
        '''
    )
    return cursor.fetchone()['c'] > 0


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
