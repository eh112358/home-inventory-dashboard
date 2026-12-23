"""Home composition API — inventory, chores, and pet-care due glances."""
from flask import Blueprint, jsonify

from cadence import is_due
from common import login_required, resolve_stock_setup_complete
from database import get_db

home_bp = Blueprint('home', __name__)


def _due_chores(cursor, limit=5):
    cursor.execute('''
        SELECT
            c.id, c.title, c.cadence, m.name AS assignee_name,
            (
                SELECT completed_at FROM chore_completions
                WHERE chore_id = c.id
                ORDER BY completed_at DESC, id DESC
                LIMIT 1
            ) AS last_completed_at
        FROM chores c
        LEFT JOIN members m ON c.assignee_member_id = m.id
        WHERE c.is_active = 1
        ORDER BY c.title COLLATE NOCASE
    ''')
    due = []
    for row in cursor.fetchall():
        item = dict(row)
        if is_due(item['cadence'], item['last_completed_at']):
            due.append({
                'id': item['id'],
                'title': item['title'],
                'cadence': item['cadence'],
                'assignee_name': item['assignee_name'],
            })
    return due[:limit], len(due)


def _due_pet_tasks(cursor, limit=5):
    cursor.execute('''
        SELECT
            t.id, t.title, t.cadence, p.name AS pet_name,
            (
                SELECT completed_at FROM pet_care_logs
                WHERE pet_care_task_id = t.id
                ORDER BY completed_at DESC, id DESC
                LIMIT 1
            ) AS last_completed_at
        FROM pet_care_tasks t
        JOIN pets p ON t.pet_id = p.id
        WHERE t.is_active = 1 AND p.is_active = 1
        ORDER BY p.name COLLATE NOCASE, t.title COLLATE NOCASE
    ''')
    due = []
    for row in cursor.fetchall():
        item = dict(row)
        if is_due(item['cadence'], item['last_completed_at']):
            due.append({
                'id': item['id'],
                'title': item['title'],
                'pet_name': item['pet_name'],
                'cadence': item['cadence'],
            })
    return due[:limit], len(due)


@home_bp.route('/api/home', methods=['GET'])
@login_required
def get_home():
    """Calm home composition payload: what needs a human today."""
    conn = get_db()
    cursor = conn.cursor()
    setup_complete = resolve_stock_setup_complete(cursor, conn)

    if setup_complete:
        cursor.execute('''
            SELECT COUNT(*) as count
            FROM inventory i
            JOIN consumable_types ct ON i.consumable_type_id = ct.id
            WHERE i.current_quantity <= ct.min_stock_level
        ''')
        needs_purchase = cursor.fetchone()['count']

        cursor.execute('''
            SELECT ct.name, c.icon as category_icon, i.current_quantity,
                   ct.unit, ct.min_stock_level
            FROM inventory i
            JOIN consumable_types ct ON i.consumable_type_id = ct.id
            JOIN categories c ON ct.category_id = c.id
            WHERE i.current_quantity <= ct.min_stock_level
            ORDER BY i.current_quantity ASC
            LIMIT 5
        ''')
        need_to_buy_preview = [dict(row) for row in cursor.fetchall()]
    else:
        needs_purchase = 0
        need_to_buy_preview = []

    cursor.execute('SELECT COUNT(*) as count FROM consumable_types')
    total_items = cursor.fetchone()['count']

    cursor.execute('SELECT COUNT(*) as count FROM members WHERE is_active = 1')
    member_count = cursor.fetchone()['count']

    chore_preview, chores_due = _due_chores(cursor)
    pet_preview, pet_due = _due_pet_tasks(cursor)

    conn.close()

    if not setup_complete:
        supporting = 'Set current stock so Need-to-Buy stays quiet.'
    else:
        bits = []
        if needs_purchase:
            bits.append(
                f'{needs_purchase} item{"s" if needs_purchase != 1 else ""} need attention'
            )
        if chores_due:
            bits.append(
                f'{chores_due} chore{"s" if chores_due != 1 else ""} due'
            )
        if pet_due:
            bits.append(
                f'{pet_due} pet care task{"s" if pet_due != 1 else ""} due'
            )
        supporting = (
            '. '.join(bits) + '.'
            if bits
            else 'Inventory looks settled — nothing urgent to buy.'
        )

    return jsonify({
        'headline': 'Today at home',
        'supporting': supporting,
        'stock_setup_complete': setup_complete,
        'needs_stock_setup': (not setup_complete) and total_items > 0,
        'callouts': [
            {
                'module': 'inventory',
                'label': 'Need to buy',
                'count': needs_purchase,
                'status': 'ready',
                'preview': need_to_buy_preview,
            },
            {
                'module': 'shopping',
                'label': 'Shopping',
                'count': needs_purchase,
                'status': 'ready',
                'preview': need_to_buy_preview,
            },
            {
                'module': 'chores',
                'label': 'Chores due',
                'count': chores_due,
                'status': 'ready',
                'preview': chore_preview,
            },
            {
                'module': 'pets',
                'label': 'Pet care',
                'count': pet_due,
                'status': 'ready',
                'preview': pet_preview,
            },
        ],
        'household': {
            'member_count': member_count,
        },
        'modules': [
            {'id': 'inventory', 'label': 'Inventory', 'status': 'ready'},
            {'id': 'shopping', 'label': 'Shopping', 'status': 'ready'},
            {'id': 'chores', 'label': 'Chores', 'status': 'ready'},
            {'id': 'pets', 'label': 'Animals', 'status': 'ready'},
        ],
    })
