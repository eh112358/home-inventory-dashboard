"""Home composition API — inventory summary today; chores/pets later."""
from flask import Blueprint, jsonify

from common import login_required, resolve_stock_setup_complete
from database import get_db

home_bp = Blueprint('home', __name__)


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

    cursor.execute('SELECT COUNT(*) as count FROM chores WHERE is_active = 1')
    chore_count = cursor.fetchone()['count']

    cursor.execute('SELECT COUNT(*) as count FROM pets WHERE is_active = 1')
    pet_count = cursor.fetchone()['count']

    conn.close()

    return jsonify({
        'headline': 'Today at home',
        'supporting': (
            'Set current stock so Need-to-Buy stays quiet.'
            if not setup_complete
            else (
                f'{needs_purchase} item{"s" if needs_purchase != 1 else ""} need attention.'
                if needs_purchase
                else 'Inventory looks settled — nothing urgent to buy.'
            )
        ),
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
                'count': 0,
                'status': 'coming_soon',
                'preview': [],
            },
            {
                'module': 'chores',
                'label': 'Chores due',
                'count': chore_count,
                'status': 'coming_soon' if chore_count == 0 else 'ready',
                'preview': [],
            },
            {
                'module': 'pets',
                'label': 'Pet care',
                'count': pet_count,
                'status': 'coming_soon' if pet_count == 0 else 'ready',
                'preview': [],
            },
        ],
        'household': {
            'member_count': member_count,
        },
        'modules': [
            {'id': 'inventory', 'label': 'Inventory', 'status': 'ready'},
            {'id': 'shopping', 'label': 'Shopping', 'status': 'coming_soon'},
            {'id': 'chores', 'label': 'Chores', 'status': 'coming_soon'},
            {'id': 'pets', 'label': 'Animals', 'status': 'coming_soon'},
        ],
    })
