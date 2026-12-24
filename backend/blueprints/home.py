"""Home composition API — one glance of what needs a person today."""
from datetime import datetime

from flask import Blueprint, jsonify, request

from cadence import is_due
from common import current_member, login_required, resolve_stock_setup_complete
from database import get_db
from ha_client import ha_config_status
from weather_client import unavailable_weather, weather_glance

home_bp = Blueprint('home', __name__)

DUE_LIST_LIMIT = 8
KIND_ORDER = {'pet': 0, 'chore': 1, 'buy': 2}


def _greeting(name, now=None):
    now = now or datetime.now()
    hour = now.hour
    if hour < 12:
        part = 'Good morning'
    elif hour < 17:
        part = 'Good afternoon'
    else:
        part = 'Good evening'
    if name:
        return f'{part}, {name}'
    return part


def _due_chores(cursor):
    cursor.execute('''
        SELECT
            c.id, c.title, c.cadence, c.assignee_member_id, m.name AS assignee_name,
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
            due.append(item)
    return due


def _due_pet_tasks(cursor):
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
            due.append(item)
    return due


def _need_to_buy(cursor, setup_complete):
    if not setup_complete:
        return []
    cursor.execute('''
        SELECT
            ct.id, ct.name, c.icon AS category_icon, i.current_quantity,
            ct.unit, ct.min_stock_level
        FROM inventory i
        JOIN consumable_types ct ON i.consumable_type_id = ct.id
        JOIN categories c ON ct.category_id = c.id
        WHERE i.current_quantity <= ct.min_stock_level
        ORDER BY i.current_quantity ASC, ct.name COLLATE NOCASE
    ''')
    return [dict(row) for row in cursor.fetchall()]


def _cadence_label(cadence):
    if cadence == 'daily':
        return 'Daily'
    if cadence == 'weekly':
        return 'Weekly'
    return 'As needed'


def _is_for_member(assignee_member_id, member_id):
    if assignee_member_id is None:
        return True
    return bool(member_id and assignee_member_id == member_id)


def _compose_due_actions(buy_items, chores, pet_tasks, member_id, limit=DUE_LIST_LIMIT):
    """Mix pet care, chores, and Need-to-Buy into one short actionable list."""
    actions = []
    for task in pet_tasks:
        actions.append({
            'kind': 'pet',
            'id': task['id'],
            'title': task['title'],
            'detail': f"{task['pet_name']} · {_cadence_label(task['cadence'])}",
            'module': 'pets',
            'action': 'complete',
            'assignee_member_id': None,
            'assignee_name': None,
            'assigned_to_me': False,
            'for_me': True,
        })
    for chore in chores:
        assignee_id = chore.get('assignee_member_id')
        assignee_name = chore.get('assignee_name')
        assigned_to_me = bool(member_id and assignee_id == member_id)
        assignee = 'You' if assigned_to_me else (assignee_name or 'Anyone')
        actions.append({
            'kind': 'chore',
            'id': chore['id'],
            'title': chore['title'],
            'detail': f'{assignee} · {_cadence_label(chore["cadence"])}',
            'module': 'chores',
            'action': 'complete',
            'assignee_member_id': assignee_id,
            'assignee_name': assignee_name,
            'assigned_to_me': assigned_to_me,
            'for_me': _is_for_member(assignee_id, member_id),
        })
    for item in buy_items:
        qty = item['current_quantity']
        unit = item.get('unit') or ''
        qty_text = f'{qty:g} {unit}'.strip() if isinstance(qty, (int, float)) else str(qty)
        actions.append({
            'kind': 'buy',
            'id': item['id'],
            'title': item['name'],
            'detail': qty_text,
            'module': 'inventory',
            'action': 'open',
            'assignee_member_id': None,
            'assignee_name': None,
            'assigned_to_me': False,
            'for_me': True,
        })

    # Prefer living care and chores over a long restock list, then fill the rest.
    pets = [a for a in actions if a['kind'] == 'pet']
    chores_only = [a for a in actions if a['kind'] == 'chore']
    buys = [a for a in actions if a['kind'] == 'buy']
    shown = []
    for bucket, cap in ((pets, 3), (chores_only, 3), (buys, 3)):
        shown.extend(bucket[:cap])
    leftovers = pets[3:] + chores_only[3:] + buys[3:]
    for item in leftovers:
        if len(shown) >= limit:
            break
        shown.append(item)
    shown = shown[:limit]
    shown.sort(key=lambda row: (KIND_ORDER.get(row['kind'], 9), row['title'].lower()))

    shown_ids = {(row['kind'], row['id']) for row in shown}
    remaining = {
        'pet': sum(1 for a in pets if ('pet', a['id']) not in shown_ids),
        'chore': sum(1 for a in chores_only if ('chore', a['id']) not in shown_ids),
        'buy': sum(1 for a in buys if ('buy', a['id']) not in shown_ids),
    }
    remaining['total'] = remaining['pet'] + remaining['chore'] + remaining['buy']
    return shown, remaining


def _shopping_glance(needs_purchase, setup_complete):
    ha = ha_config_status()
    if not setup_complete:
        line = 'Finish stock setup before shopping from Need-to-Buy.'
    elif needs_purchase == 0:
        line = 'Nothing to buy. Voice and aisle stay in AnyList.'
    elif ha['configured']:
        noun = 'item' if needs_purchase == 1 else 'items'
        line = (
            f'{needs_purchase} {noun} on Need-to-Buy. '
            'Push them to AnyList from Shopping when you are ready.'
        )
    else:
        noun = 'item' if needs_purchase == 1 else 'items'
        line = (
            f'{needs_purchase} {noun} on Need-to-Buy. '
            'AnyList push waits until Home Assistant is configured.'
        )
    return {
        'count': needs_purchase,
        'stock_setup_complete': setup_complete,
        'ha_configured': bool(ha.get('configured')),
        'todo_entity': ha.get('todo_entity'),
        'line': line,
    }


def _supporting_line(
    setup_complete,
    pet_due,
    chores_due,
    needs_purchase,
    scope='all',
    other_chores_due=0,
):
    if not setup_complete:
        return 'Set current stock so Need-to-Buy stays quiet.'
    people_due = pet_due + chores_due
    if people_due == 0 and needs_purchase == 0:
        if scope == 'mine' and other_chores_due > 0:
            noun = 'chore' if other_chores_due == 1 else 'chores'
            return f'You are caught up. {other_chores_due} {noun} assigned to others.'
        return 'The house is caught up.'
    bits = []
    if people_due:
        if scope == 'mine':
            noun = 'thing' if people_due == 1 else 'things'
            bits.append(f'{people_due} {noun} for you')
        else:
            phrase = (
                '1 thing needs a person'
                if people_due == 1
                else f'{people_due} things need a person'
            )
            bits.append(phrase)
    elif scope == 'mine' and other_chores_due > 0:
        bits.append('Your chores and pet care are caught up')
    if needs_purchase:
        bits.append(
            f'{needs_purchase} item{"s" if needs_purchase != 1 else ""} to buy'
        )
    return '. '.join(bits) + '.'


@home_bp.route('/api/home', methods=['GET'])
@login_required
def get_home():
    """Calm home composition payload: what needs a human today."""
    member = current_member()
    member_id = member['id'] if member else None
    member_name = member['name'] if member else None
    member_role = member['role'] if member else None
    scope = 'mine' if request.args.get('scope') == 'mine' else 'all'

    conn = get_db()
    cursor = conn.cursor()
    setup_complete = resolve_stock_setup_complete(cursor, conn)

    buy_items = _need_to_buy(cursor, setup_complete)
    needs_purchase = len(buy_items)
    need_to_buy_preview = [
        {
            'name': item['name'],
            'category_icon': item['category_icon'],
            'current_quantity': item['current_quantity'],
            'unit': item['unit'],
            'min_stock_level': item['min_stock_level'],
        }
        for item in buy_items[:5]
    ]

    cursor.execute('SELECT COUNT(*) as count FROM consumable_types')
    total_items = cursor.fetchone()['count']

    cursor.execute('SELECT COUNT(*) as count FROM members WHERE is_active = 1')
    member_count = cursor.fetchone()['count']

    due_chores = _due_chores(cursor)
    due_pets = _due_pet_tasks(cursor)
    all_chores_due = len(due_chores)
    for_me_chores = [
        item for item in due_chores
        if _is_for_member(item.get('assignee_member_id'), member_id)
    ]
    for_me_chores_due = len(for_me_chores)
    other_chores_due = all_chores_due - for_me_chores_due
    scoped_chores = for_me_chores if scope == 'mine' else due_chores
    chores_due = len(scoped_chores)
    pet_due = len(due_pets)

    conn.close()

    chore_preview = [
        {
            'id': item['id'],
            'title': item['title'],
            'cadence': item['cadence'],
            'assignee_member_id': item['assignee_member_id'],
            'assignee_name': item['assignee_name'],
            'assigned_to_me': bool(member_id and item['assignee_member_id'] == member_id),
            'for_me': _is_for_member(item['assignee_member_id'], member_id),
        }
        for item in scoped_chores[:5]
    ]
    pet_preview = [
        {
            'id': item['id'],
            'title': item['title'],
            'pet_name': item['pet_name'],
            'cadence': item['cadence'],
        }
        for item in due_pets[:5]
    ]

    due_actions, due_more = _compose_due_actions(
        buy_items, scoped_chores, due_pets, member_id
    )
    shopping_glance = _shopping_glance(needs_purchase, setup_complete)
    supporting = _supporting_line(
        setup_complete,
        pet_due,
        chores_due,
        needs_purchase,
        scope=scope,
        other_chores_due=other_chores_due,
    )
    try:
        weather = weather_glance()
    except Exception:
        weather = unavailable_weather()

    return jsonify({
        'headline': 'Today',
        'greeting': _greeting(member_name),
        'supporting': supporting,
        'scope': scope,
        'other_chores_due': other_chores_due,
        'stock_setup_complete': setup_complete,
        'needs_stock_setup': (not setup_complete) and total_items > 0,
        'due_actions': due_actions,
        'due_more': due_more,
        'due_counts': {
            'buy': needs_purchase,
            'chores': chores_due,
            'pets': pet_due,
        },
        'counts_by_scope': {
            'mine': {
                'buy': needs_purchase,
                'chores': for_me_chores_due,
                'pets': pet_due,
                'people': pet_due + for_me_chores_due,
                'total': pet_due + for_me_chores_due + needs_purchase,
            },
            'all': {
                'buy': needs_purchase,
                'chores': all_chores_due,
                'pets': pet_due,
                'people': pet_due + all_chores_due,
                'total': pet_due + all_chores_due + needs_purchase,
            },
        },
        'shopping_glance': shopping_glance,
        'weather': weather,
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
            'member_name': member_name,
            'member_id': member_id,
            'member_role': member_role,
        },
        'modules': [
            {'id': 'inventory', 'label': 'Inventory', 'status': 'ready'},
            {'id': 'shopping', 'label': 'Shopping', 'status': 'ready'},
            {'id': 'chores', 'label': 'Chores', 'status': 'ready'},
            {'id': 'pets', 'label': 'Animals', 'status': 'ready'},
        ],
    })
