"""Stub / foundation routes for upcoming Phase 1 modules."""
from flask import Blueprint, jsonify

from common import login_required
from database import get_db
from migrations import get_schema_version

modules_bp = Blueprint('modules', __name__)

MODULE_META = {
    'shopping': {
        'id': 'shopping',
        'label': 'Shopping',
        'status': 'coming_soon',
        'summary': (
            'Need-to-Buy will push one-way to AnyList via Home Assistant. '
            'Voice and aisle UX stay in AnyList.'
        ),
    },
    'chores': {
        'id': 'chores',
        'label': 'Chores',
        'status': 'coming_soon',
        'summary': 'Chore board with cadence, assignees, and completion history.',
    },
    'pets': {
        'id': 'pets',
        'label': 'Animals',
        'status': 'coming_soon',
        'summary': 'Pet care routines (feed, walk, meds) with who-did-it logs.',
    },
}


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
    """Read-only member list — auth still uses shared APP_PASSWORD."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT id, name, role, is_active, created_at
        FROM members
        WHERE is_active = 1
        ORDER BY id
    ''')
    members = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(members)
