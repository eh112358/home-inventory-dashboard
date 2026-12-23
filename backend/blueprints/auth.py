from flask import Blueprint, jsonify, request, session

from common import (
    any_member_can_sign_in,
    current_member,
    is_household_setup_complete,
    login_required,
    serialize_member,
)
from config import Config
from credentials import apply_credential, member_has_credential, verify_member_credential
from database import get_db

auth_bp = Blueprint('auth', __name__)


def _public_members(cursor):
    cursor.execute('''
        SELECT id, name, role, is_active, created_at, password_hash, pin_hash
        FROM members
        WHERE is_active = 1
        ORDER BY id
    ''')
    members = []
    for row in cursor.fetchall():
        members.append({
            'id': row['id'],
            'name': row['name'],
            'role': row['role'],
            'has_credential': member_has_credential(row),
        })
    return members


def _session_payload(member):
    return {
        'id': member['id'],
        'name': member['name'],
        'role': member['role'],
    }


def _bind_session(member):
    session.clear()
    session['authenticated'] = True
    session['member_id'] = member['id']
    session['member_name'] = member['name']
    session['member_role'] = member['role']


@auth_bp.route('/api/auth/household', methods=['GET'])
def household_login_list():
    """Unauthenticated name picker for LAN sign-in. Never returns hashes."""
    conn = get_db()
    cursor = conn.cursor()
    members = _public_members(cursor)
    needs_setup = not any_member_can_sign_in(cursor)
    conn.close()
    return jsonify({
        'needs_setup': needs_setup,
        'members': members,
    })


@auth_bp.route('/api/auth/setup', methods=['POST'])
def setup_admin_credential():
    """First-run: set Admin's password/PIN when nobody can sign in yet."""
    data = request.get_json() or {}
    credential = data.get('credential') or data.get('password') or data.get('pin')

    conn = get_db()
    cursor = conn.cursor()
    if any_member_can_sign_in(cursor):
        conn.close()
        return jsonify({'error': 'Household login is already set up'}), 400

    cursor.execute('''
        SELECT id, name, role, is_active, created_at, password_hash, pin_hash
        FROM members
        WHERE is_active = 1 AND role = 'adult'
        ORDER BY CASE WHEN name = 'Admin' THEN 0 ELSE 1 END, id
        LIMIT 1
    ''')
    admin = cursor.fetchone()
    if not admin:
        cursor.execute('''
            INSERT INTO members (name, role) VALUES ('Admin', 'adult')
        ''')
        admin_id = cursor.lastrowid
    else:
        admin_id = admin['id']

    err = apply_credential(cursor, admin_id, credential)
    if err:
        conn.close()
        return jsonify({'error': err}), 400

    conn.commit()
    cursor.execute(
        '''
        SELECT id, name, role, is_active, created_at, password_hash, pin_hash
        FROM members WHERE id = ?
        ''',
        (admin_id,),
    )
    member = cursor.fetchone()
    conn.close()

    _bind_session(member)
    return jsonify({
        'success': True,
        'member': _session_payload(member),
    })


@auth_bp.route('/api/auth/login', methods=['POST'])
def login():
    data = request.get_json() or {}
    credential = data.get('credential') or data.get('password') or data.get('pin')
    member_id = data.get('member_id')
    name = data.get('name')

    conn = get_db()
    cursor = conn.cursor()

    row = None
    if member_id is not None and member_id != '':
        try:
            member_id = int(member_id)
        except (TypeError, ValueError):
            conn.close()
            return jsonify({'error': 'member_id must be an integer'}), 400
        cursor.execute(
            '''
            SELECT id, name, role, is_active, created_at, password_hash, pin_hash
            FROM members WHERE id = ? AND is_active = 1
            ''',
            (member_id,),
        )
        row = cursor.fetchone()
    elif isinstance(name, str) and name.strip():
        cursor.execute(
            '''
            SELECT id, name, role, is_active, created_at, password_hash, pin_hash
            FROM members WHERE name = ? COLLATE NOCASE AND is_active = 1
            ''',
            (name.strip(),),
        )
        row = cursor.fetchone()
    else:
        conn.close()
        return jsonify({'error': 'Choose a household member to sign in'}), 400

    conn.close()

    if not row or not member_has_credential(row):
        return jsonify({'error': 'Invalid name or PIN/password'}), 401
    if not verify_member_credential(row, credential or ''):
        return jsonify({'error': 'Invalid name or PIN/password'}), 401

    _bind_session(row)
    return jsonify({
        'success': True,
        'member': _session_payload(row),
    })


@auth_bp.route('/api/auth/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'success': True})


@auth_bp.route('/api/auth/check', methods=['GET'])
def check_auth():
    member = current_member()
    if not member:
        return jsonify({'authenticated': False, 'member': None})

    conn = get_db()
    cursor = conn.cursor()
    household_setup_complete = is_household_setup_complete(cursor)
    conn.close()
    return jsonify({
        'authenticated': True,
        'member': _session_payload(member),
        'household_setup_complete': household_setup_complete,
    })


@auth_bp.route('/api/auth/me', methods=['GET'])
@login_required
def me():
    member = current_member()
    return jsonify(serialize_member(member))


@auth_bp.route('/api/environment', methods=['GET'])
def get_environment():
    return jsonify({'environment': Config.APP_ENVIRONMENT})
