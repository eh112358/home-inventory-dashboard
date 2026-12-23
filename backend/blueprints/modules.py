"""Module registry plus household member management."""
import sqlite3

from flask import Blueprint, jsonify, request, session

from common import (
    adult_required,
    login_required,
    serialize_member,
    set_household_setup_complete,
    validate_string,
)
from credentials import apply_credential
from database import get_db
from ha_client import ha_connection_status
from migrations import get_schema_version

modules_bp = Blueprint('modules', __name__)

MODULE_META = {
    'shopping': {
        'id': 'shopping',
        'label': 'Shopping',
        'status': 'ready',
        'summary': (
            'Need-to-Buy pushes one-way to AnyList via Home Assistant. '
            'Voice and aisle UX stay in AnyList.'
        ),
    },
    'chores': {
        'id': 'chores',
        'label': 'Chores',
        'status': 'ready',
        'summary': 'Chore board with cadence, assignees, and completion history.',
    },
    'pets': {
        'id': 'pets',
        'label': 'Animals',
        'status': 'ready',
        'summary': 'Pet care routines (feed, walk, meds) with who-did-it logs.',
    },
}

MEMBER_SELECT = '''
    SELECT id, name, role, is_active, created_at, password_hash, pin_hash
    FROM members
'''


def _parse_role(value, default='adult'):
    role = value if value is not None else default
    if not isinstance(role, str) or role.strip().lower() not in ('adult', 'kid', 'guest'):
        return None, 'role must be one of: adult, kid, guest'
    return role.strip().lower(), None


def _credential_from_payload(data):
    if not data:
        return None
    return data.get('credential') or data.get('password') or data.get('pin')


def _member_by_id(cursor, member_id):
    cursor.execute(MEMBER_SELECT + ' WHERE id = ?', (member_id,))
    return cursor.fetchone()


def _active_adult_count(cursor):
    cursor.execute(
        "SELECT COUNT(*) AS c FROM members WHERE is_active = 1 AND role = 'adult'"
    )
    return cursor.fetchone()['c']


@modules_bp.route('/api/modules', methods=['GET'])
@login_required
def list_modules():
    return jsonify({
        'schema_version': get_schema_version(),
        'modules': [
            {'id': 'home', 'label': 'Home', 'status': 'ready'},
            {'id': 'inventory', 'label': 'Inventory', 'status': 'ready'},
            MODULE_META['shopping'],
            MODULE_META['chores'],
            MODULE_META['pets'],
        ],
    })


@modules_bp.route('/api/modules/<module_id>', methods=['GET'])
@login_required
def get_module(module_id):
    if module_id == 'inventory':
        return jsonify({
            'id': 'inventory',
            'label': 'Inventory',
            'status': 'ready',
            'summary': 'Consumables stock, purchases, and usage logging.',
        })
    meta = MODULE_META.get(module_id)
    if not meta:
        return jsonify({'error': 'Unknown module'}), 404
    return jsonify(meta)


@modules_bp.route('/api/members', methods=['GET'])
@login_required
def list_members():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(MEMBER_SELECT + '''
        WHERE is_active = 1
        ORDER BY id
    ''')
    members = [serialize_member(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(members)


@modules_bp.route('/api/members', methods=['POST'])
@adult_required
def create_member():
    """Add a named household member who can sign in with a PIN or password."""
    data = request.get_json() or {}
    name, err = validate_string(data.get('name'), 'name', max_length=80)
    if err:
        return jsonify({'error': err}), 400

    role, err = _parse_role(data.get('role'))
    if err:
        return jsonify({'error': err}), 400

    credential = _credential_from_payload(data)
    if not credential:
        return jsonify({'error': 'PIN or password is required so this person can sign in'}), 400

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            'INSERT INTO members (name, role) VALUES (?, ?)',
            (name, role)
        )
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({'error': 'A household member with that name already exists'}), 400

    member_id = cursor.lastrowid
    cred_err = apply_credential(cursor, member_id, credential)
    if cred_err:
        conn.rollback()
        conn.close()
        return jsonify({'error': cred_err}), 400

    set_household_setup_complete(cursor, True)
    conn.commit()
    member = serialize_member(_member_by_id(cursor, member_id))
    conn.close()
    return jsonify(member), 201


@modules_bp.route('/api/members/<int:member_id>', methods=['PATCH'])
@login_required
def update_member(member_id):
    data = request.get_json() or {}
    actor_id = session.get('member_id')
    actor_role = session.get('member_role')
    is_adult = actor_role == 'adult'
    is_self = actor_id == member_id

    if not is_adult and not is_self:
        return jsonify({'error': 'Adults only'}), 403
    if not is_adult and any(k in data for k in ('name', 'role', 'is_active')):
        return jsonify({'error': 'Adults only'}), 403

    conn = get_db()
    cursor = conn.cursor()
    row = _member_by_id(cursor, member_id)
    if not row:
        conn.close()
        return jsonify({'error': 'Member not found'}), 404

    if 'name' in data:
        name, err = validate_string(data.get('name'), 'name', max_length=80)
        if err:
            conn.close()
            return jsonify({'error': err}), 400
        try:
            cursor.execute('UPDATE members SET name = ? WHERE id = ?', (name, member_id))
        except sqlite3.IntegrityError:
            conn.close()
            return jsonify({'error': 'A household member with that name already exists'}), 400

    if 'role' in data:
        role, err = _parse_role(data.get('role'), default=None)
        if err:
            conn.close()
            return jsonify({'error': err}), 400
        if row['role'] == 'adult' and role != 'adult' and _active_adult_count(cursor) <= 1:
            conn.close()
            return jsonify({'error': 'Keep at least one adult in the household'}), 400
        cursor.execute('UPDATE members SET role = ? WHERE id = ?', (role, member_id))

    if 'is_active' in data:
        active = 1 if data.get('is_active') else 0
        if not active:
            if member_id == session.get('member_id'):
                conn.close()
                return jsonify({'error': 'You cannot deactivate your own login'}), 400
            if row['role'] == 'adult' and row['is_active'] and _active_adult_count(cursor) <= 1:
                conn.close()
                return jsonify({'error': 'Keep at least one adult in the household'}), 400
        cursor.execute(
            'UPDATE members SET is_active = ? WHERE id = ?',
            (active, member_id),
        )

    credential = _credential_from_payload(data)
    if credential:
        cred_err = apply_credential(cursor, member_id, credential)
        if cred_err:
            conn.close()
            return jsonify({'error': cred_err}), 400

    if not any(k in data for k in ('name', 'role', 'is_active', 'credential', 'password', 'pin')):
        conn.close()
        return jsonify({'error': 'No fields to update'}), 400

    conn.commit()
    member = serialize_member(_member_by_id(cursor, member_id))
    conn.close()
    return jsonify(member)


@modules_bp.route('/api/settings/ha', methods=['GET'])
@login_required
def get_ha_settings():
    """Home Assistant connection glance for Settings. Never returns the token."""
    return jsonify(ha_connection_status())


@modules_bp.route('/api/household/setup', methods=['POST'])
@adult_required
def complete_household_setup():
    """Mark the first-upgrade household wizard done (added people or skipped)."""
    conn = get_db()
    cursor = conn.cursor()
    set_household_setup_complete(cursor, True)
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'household_setup_complete': True})
