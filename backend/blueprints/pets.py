"""Animal care: pets, care routines, and who-did-it logs."""
from flask import Blueprint, jsonify, request

from cadence import is_due, validate_cadence
from common import (
    login_required,
    member_name,
    resolve_actor_id,
    validate_string,
)
from database import get_db

pets_bp = Blueprint('pets', __name__)

TASK_SELECT = '''
        SELECT
            t.id, t.pet_id, t.title, t.cadence, t.notes, t.is_active, t.created_at,
            p.name AS pet_name,
            (
                SELECT completed_at FROM pet_care_logs
                WHERE pet_care_task_id = t.id
                ORDER BY completed_at DESC, id DESC
                LIMIT 1
            ) AS last_completed_at,
            (
                SELECT actor_id FROM pet_care_logs
                WHERE pet_care_task_id = t.id
                ORDER BY completed_at DESC, id DESC
                LIMIT 1
            ) AS last_actor_id
        FROM pet_care_tasks t
        JOIN pets p ON t.pet_id = p.id
'''


def _serialize_task(cursor, row):
    item = dict(row)
    item['is_due'] = is_due(item['cadence'], item['last_completed_at'])
    item['last_actor_name'] = member_name(cursor, item.get('last_actor_id'))
    return item


def _task_row(cursor, task_id):
    cursor.execute(TASK_SELECT + ' WHERE t.id = ?', (task_id,))
    row = cursor.fetchone()
    if not row:
        return None
    return _serialize_task(cursor, row)


def _pet_row(cursor, pet_id, include_tasks=False):
    cursor.execute('''
        SELECT id, name, species, notes, is_active, created_at
        FROM pets WHERE id = ?
    ''', (pet_id,))
    row = cursor.fetchone()
    if not row:
        return None
    pet = dict(row)
    if include_tasks:
        cursor.execute(
            TASK_SELECT + '''
            WHERE t.pet_id = ? AND t.is_active = 1
            ORDER BY t.title COLLATE NOCASE
            ''',
            (pet_id,)
        )
        pet['tasks'] = [_serialize_task(cursor, t) for t in cursor.fetchall()]
        pet['due_count'] = sum(1 for t in pet['tasks'] if t['is_due'])
    return pet


@pets_bp.route('/api/pets', methods=['GET'])
@login_required
def list_pets():
    include_inactive = request.args.get('all') == '1'
    conn = get_db()
    cursor = conn.cursor()
    where = '' if include_inactive else 'WHERE is_active = 1'
    cursor.execute(f'''
        SELECT id, name, species, notes, is_active, created_at
        FROM pets
        {where}
        ORDER BY name COLLATE NOCASE
    ''')
    pets = [_pet_row(cursor, row['id'], include_tasks=True) for row in cursor.fetchall()]
    conn.close()
    return jsonify(pets)


@pets_bp.route('/api/pets', methods=['POST'])
@login_required
def create_pet():
    data = request.get_json() or {}
    name, err = validate_string(data.get('name'), 'name', max_length=120)
    if err:
        return jsonify({'error': err}), 400
    species, err = validate_string(
        data.get('species'), 'species', required=False, max_length=80
    )
    if err:
        return jsonify({'error': err}), 400
    notes, err = validate_string(
        data.get('notes'), 'notes', required=False, max_length=1000
    )
    if err:
        return jsonify({'error': err}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        'INSERT INTO pets (name, species, notes) VALUES (?, ?, ?)',
        (name, species, notes)
    )
    pet_id = cursor.lastrowid
    conn.commit()
    pet = _pet_row(cursor, pet_id, include_tasks=True)
    conn.close()
    return jsonify(pet), 201


@pets_bp.route('/api/pets/<int:pet_id>', methods=['PATCH'])
@login_required
def update_pet(pet_id):
    data = request.get_json() or {}
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM pets WHERE id = ?', (pet_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Pet not found'}), 404

    updates = []
    params = []
    if 'name' in data:
        name, err = validate_string(data.get('name'), 'name', max_length=120)
        if err:
            conn.close()
            return jsonify({'error': err}), 400
        updates.append('name = ?')
        params.append(name)
    if 'species' in data:
        species, err = validate_string(
            data.get('species'), 'species', required=False, max_length=80
        )
        if err:
            conn.close()
            return jsonify({'error': err}), 400
        updates.append('species = ?')
        params.append(species)
    if 'notes' in data:
        notes, err = validate_string(
            data.get('notes'), 'notes', required=False, max_length=1000
        )
        if err:
            conn.close()
            return jsonify({'error': err}), 400
        updates.append('notes = ?')
        params.append(notes)
    if 'is_active' in data:
        updates.append('is_active = ?')
        params.append(1 if data.get('is_active') else 0)

    if not updates:
        conn.close()
        return jsonify({'error': 'No fields to update'}), 400

    params.append(pet_id)
    cursor.execute(
        f"UPDATE pets SET {', '.join(updates)} WHERE id = ?",
        params
    )
    conn.commit()
    pet = _pet_row(cursor, pet_id, include_tasks=True)
    conn.close()
    return jsonify(pet)


@pets_bp.route('/api/pets/<int:pet_id>', methods=['DELETE'])
@login_required
def delete_pet(pet_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM pets WHERE id = ?', (pet_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Pet not found'}), 404
    cursor.execute('UPDATE pets SET is_active = 0 WHERE id = ?', (pet_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@pets_bp.route('/api/pets/<int:pet_id>/tasks', methods=['GET'])
@login_required
def list_pet_tasks(pet_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM pets WHERE id = ?', (pet_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Pet not found'}), 404
    cursor.execute(
        TASK_SELECT + '''
        WHERE t.pet_id = ? AND t.is_active = 1
        ORDER BY t.title COLLATE NOCASE
        ''',
        (pet_id,)
    )
    tasks = [_serialize_task(cursor, row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(tasks)


@pets_bp.route('/api/pets/<int:pet_id>/tasks', methods=['POST'])
@login_required
def create_pet_task(pet_id):
    data = request.get_json() or {}
    title, err = validate_string(data.get('title'), 'title', max_length=200)
    if err:
        return jsonify({'error': err}), 400
    cadence, err = validate_cadence(data.get('cadence'), default='daily')
    if err:
        return jsonify({'error': err}), 400
    notes, err = validate_string(
        data.get('notes'), 'notes', required=False, max_length=1000
    )
    if err:
        return jsonify({'error': err}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        'SELECT id FROM pets WHERE id = ? AND is_active = 1',
        (pet_id,)
    )
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Pet not found'}), 404

    cursor.execute('''
        INSERT INTO pet_care_tasks (pet_id, title, cadence, notes)
        VALUES (?, ?, ?, ?)
    ''', (pet_id, title, cadence, notes))
    task_id = cursor.lastrowid
    conn.commit()
    task = _task_row(cursor, task_id)
    conn.close()
    return jsonify(task), 201


@pets_bp.route('/api/pet-care-tasks', methods=['GET'])
@login_required
def list_all_tasks():
    due_only = request.args.get('due') == '1'
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(TASK_SELECT + '''
        WHERE t.is_active = 1 AND p.is_active = 1
        ORDER BY p.name COLLATE NOCASE, t.title COLLATE NOCASE
    ''')
    tasks = []
    for row in cursor.fetchall():
        item = _serialize_task(cursor, row)
        if due_only and not item['is_due']:
            continue
        tasks.append(item)
    conn.close()
    return jsonify(tasks)


@pets_bp.route('/api/pet-care-tasks/<int:task_id>', methods=['PATCH'])
@login_required
def update_pet_task(task_id):
    data = request.get_json() or {}
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM pet_care_tasks WHERE id = ?', (task_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Care task not found'}), 404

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
    if 'is_active' in data:
        updates.append('is_active = ?')
        params.append(1 if data.get('is_active') else 0)

    if not updates:
        conn.close()
        return jsonify({'error': 'No fields to update'}), 400

    params.append(task_id)
    cursor.execute(
        f"UPDATE pet_care_tasks SET {', '.join(updates)} WHERE id = ?",
        params
    )
    conn.commit()
    task = _task_row(cursor, task_id)
    conn.close()
    return jsonify(task)


@pets_bp.route('/api/pet-care-tasks/<int:task_id>', methods=['DELETE'])
@login_required
def delete_pet_task(task_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM pet_care_tasks WHERE id = ?', (task_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Care task not found'}), 404
    cursor.execute(
        'UPDATE pet_care_tasks SET is_active = 0 WHERE id = ?',
        (task_id,)
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@pets_bp.route('/api/pet-care-tasks/<int:task_id>/complete', methods=['POST'])
@login_required
def complete_pet_task(task_id):
    data = request.get_json() or {}
    notes, err = validate_string(
        data.get('notes'), 'notes', required=False, max_length=1000
    )
    if err:
        return jsonify({'error': err}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT t.id FROM pet_care_tasks t
        JOIN pets p ON t.pet_id = p.id
        WHERE t.id = ? AND t.is_active = 1 AND p.is_active = 1
    ''', (task_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Care task not found'}), 404

    actor_id, err = resolve_actor_id(cursor, data)
    if err:
        conn.close()
        return jsonify({'error': err}), 400

    cursor.execute('''
        INSERT INTO pet_care_logs (pet_care_task_id, actor_id, notes)
        VALUES (?, ?, ?)
    ''', (task_id, actor_id, notes))
    log_id = cursor.lastrowid
    conn.commit()

    cursor.execute('''
        SELECT l.id, l.pet_care_task_id, l.actor_id, l.completed_at, l.notes,
               m.name AS actor_name
        FROM pet_care_logs l
        LEFT JOIN members m ON l.actor_id = m.id
        WHERE l.id = ?
    ''', (log_id,))
    log = dict(cursor.fetchone())
    task = _task_row(cursor, task_id)
    conn.close()
    return jsonify({'log': log, 'task': task}), 201


@pets_bp.route('/api/pet-care-tasks/<int:task_id>/logs', methods=['GET'])
@login_required
def list_pet_task_logs(task_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM pet_care_tasks WHERE id = ?', (task_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Care task not found'}), 404

    cursor.execute('''
        SELECT l.id, l.pet_care_task_id, l.actor_id, l.completed_at, l.notes,
               m.name AS actor_name
        FROM pet_care_logs l
        LEFT JOIN members m ON l.actor_id = m.id
        WHERE l.pet_care_task_id = ?
        ORDER BY l.completed_at DESC, l.id DESC
        LIMIT 50
    ''', (task_id,))
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(rows)
