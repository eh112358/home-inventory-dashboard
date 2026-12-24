"""Chore lists: create, assign, complete, with simple cadence due logic."""
from flask import Blueprint, jsonify, request, session

from cadence import is_due, validate_cadence
from common import (
    login_required,
    member_name,
    session_actor_id,
    resolve_optional_member_id,
    validate_string,
)
from database import get_db

chores_bp = Blueprint('chores', __name__)

CHORE_SELECT = '''
        SELECT
            c.id, c.title, c.cadence, c.assignee_member_id, c.notes,
            c.is_active, c.created_at,
            m.name AS assignee_name,
            (
                SELECT completed_at FROM chore_completions
                WHERE chore_id = c.id
                ORDER BY completed_at DESC, id DESC
                LIMIT 1
            ) AS last_completed_at,
            (
                SELECT actor_id FROM chore_completions
                WHERE chore_id = c.id
                ORDER BY completed_at DESC, id DESC
                LIMIT 1
            ) AS last_actor_id
        FROM chores c
        LEFT JOIN members m ON c.assignee_member_id = m.id
'''


def _serialize_chore(cursor, row, member_id=None):
    item = dict(row)
    item['is_due'] = is_due(item['cadence'], item['last_completed_at'])
    item['last_actor_name'] = member_name(cursor, item.get('last_actor_id'))
    assignee_id = item.get('assignee_member_id')
    item['assigned_to_me'] = bool(member_id and assignee_id == member_id)
    item['for_me'] = (assignee_id is None) or item['assigned_to_me']
    return item


def _chore_row(cursor, chore_id, member_id=None):
    cursor.execute(CHORE_SELECT + ' WHERE c.id = ?', (chore_id,))
    row = cursor.fetchone()
    if not row:
        return None
    return _serialize_chore(cursor, row, member_id=member_id)


@chores_bp.route('/api/chores', methods=['GET'])
@login_required
def list_chores():
    due_only = request.args.get('due') == '1'
    include_inactive = request.args.get('all') == '1'
    scope = 'mine' if request.args.get('scope') == 'mine' else 'all'
    member_id = session.get('member_id')

    conn = get_db()
    cursor = conn.cursor()
    where = '' if include_inactive else 'WHERE c.is_active = 1'
    cursor.execute(CHORE_SELECT + f'''
        {where}
        ORDER BY c.title COLLATE NOCASE
    ''')
    chores = []
    for row in cursor.fetchall():
        item = _serialize_chore(cursor, row, member_id=member_id)
        if due_only and not item['is_due']:
            continue
        if scope == 'mine' and not item['for_me']:
            continue
        chores.append(item)
    conn.close()
    return jsonify(chores)


@chores_bp.route('/api/chores', methods=['POST'])
@login_required
def create_chore():
    data = request.get_json() or {}
    title, err = validate_string(data.get('title'), 'title', max_length=200)
    if err:
        return jsonify({'error': err}), 400

    cadence, err = validate_cadence(data.get('cadence'), default='as_needed')
    if err:
        return jsonify({'error': err}), 400

    notes, err = validate_string(
        data.get('notes'), 'notes', required=False, max_length=1000
    )
    if err:
        return jsonify({'error': err}), 400

    conn = get_db()
    cursor = conn.cursor()
    assignee_member_id, err = resolve_optional_member_id(
        cursor, data.get('assignee_member_id')
    )
    if err:
        conn.close()
        return jsonify({'error': err}), 400

    cursor.execute('''
        INSERT INTO chores (title, cadence, assignee_member_id, notes)
        VALUES (?, ?, ?, ?)
    ''', (title, cadence, assignee_member_id, notes))
    chore_id = cursor.lastrowid
    conn.commit()
    item = _chore_row(cursor, chore_id, member_id=session.get('member_id'))
    conn.close()
    return jsonify(item), 201


@chores_bp.route('/api/chores/<int:chore_id>', methods=['PATCH'])
@login_required
def update_chore(chore_id):
    data = request.get_json() or {}
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM chores WHERE id = ?', (chore_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Chore not found'}), 404

    updates = []
    params = []

    if 'title' in data:
        title, err = validate_string(data.get('title'), 'title', max_length=200)
        if err:
            conn.close()
            return jsonify({'error': err}), 400
        updates.append('title = ?')
        params.append(title)

    if 'cadence' in data:
        cadence, err = validate_cadence(data.get('cadence'), default=None)
        if err or cadence is None:
            conn.close()
            return jsonify({'error': err or 'cadence is required'}), 400
        updates.append('cadence = ?')
        params.append(cadence)

    if 'notes' in data:
        notes, err = validate_string(
            data.get('notes'), 'notes', required=False, max_length=1000
        )
        if err:
            conn.close()
            return jsonify({'error': err}), 400
        updates.append('notes = ?')
        params.append(notes)

    if 'assignee_member_id' in data:
        assignee_member_id, err = resolve_optional_member_id(
            cursor, data.get('assignee_member_id')
        )
        if err:
            conn.close()
            return jsonify({'error': err}), 400
        if assignee_member_id is None:
            updates.append('assignee_member_id = NULL')
        else:
            updates.append('assignee_member_id = ?')
            params.append(assignee_member_id)

    if 'is_active' in data:
        updates.append('is_active = ?')
        params.append(1 if data.get('is_active') else 0)

    if not updates:
        conn.close()
        return jsonify({'error': 'No fields to update'}), 400

    params.append(chore_id)
    cursor.execute(
        f"UPDATE chores SET {', '.join(updates)} WHERE id = ?",
        params
    )
    conn.commit()
    item = _chore_row(cursor, chore_id, member_id=session.get('member_id'))
    conn.close()
    return jsonify(item)


@chores_bp.route('/api/chores/<int:chore_id>', methods=['DELETE'])
@login_required
def delete_chore(chore_id):
    """Soft-deactivate a chore (keeps completion history)."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM chores WHERE id = ?', (chore_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Chore not found'}), 404
    cursor.execute('UPDATE chores SET is_active = 0 WHERE id = ?', (chore_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@chores_bp.route('/api/chores/<int:chore_id>/complete', methods=['POST'])
@login_required
def complete_chore(chore_id):
    data = request.get_json() or {}
    notes, err = validate_string(
        data.get('notes'), 'notes', required=False, max_length=1000
    )
    if err:
        return jsonify({'error': err}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        'SELECT id FROM chores WHERE id = ? AND is_active = 1',
        (chore_id,)
    )
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Chore not found'}), 404

    actor_id, err = session_actor_id(cursor)
    if err:
        conn.close()
        return jsonify({'error': err}), 400

    cursor.execute('''
        INSERT INTO chore_completions (chore_id, actor_id, notes)
        VALUES (?, ?, ?)
    ''', (chore_id, actor_id, notes))
    completion_id = cursor.lastrowid
    conn.commit()

    cursor.execute('''
        SELECT cc.id, cc.chore_id, cc.actor_id, cc.completed_at, cc.notes,
               m.name AS actor_name
        FROM chore_completions cc
        LEFT JOIN members m ON cc.actor_id = m.id
        WHERE cc.id = ?
    ''', (completion_id,))
    completion = dict(cursor.fetchone())
    chore = _chore_row(cursor, chore_id, member_id=session.get('member_id'))
    conn.close()
    return jsonify({'completion': completion, 'chore': chore}), 201


@chores_bp.route('/api/chores/<int:chore_id>/completions', methods=['GET'])
@login_required
def list_completions(chore_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM chores WHERE id = ?', (chore_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Chore not found'}), 404

    cursor.execute('''
        SELECT cc.id, cc.chore_id, cc.actor_id, cc.completed_at, cc.notes,
               m.name AS actor_name
        FROM chore_completions cc
        LEFT JOIN members m ON cc.actor_id = m.id
        WHERE cc.chore_id = ?
        ORDER BY cc.completed_at DESC, cc.id DESC
        LIMIT 50
    ''', (chore_id,))
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(rows)
