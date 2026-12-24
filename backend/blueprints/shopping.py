"""Shopping module: Need-to-Buy list + one-way push to HA todo → AnyList."""
from flask import Blueprint, jsonify, request

from common import adult_required, login_required, resolve_stock_setup_complete
from database import get_db
from ha_client import (
    HaError,
    add_todo_item,
    ha_config_status,
    incomplete_item_names,
)

shopping_bp = Blueprint('shopping', __name__)

VOICE_NOTE = (
    'Store-run shopping and voice stay in AnyList (Alexa or Siri). '
    'This app only pushes Need-to-Buy names one way through Home Assistant.'
)


def need_to_buy_items(cursor, setup_complete):
    """Inventory items at or below min stock. Empty until stock setup is done."""
    if not setup_complete:
        return []
    cursor.execute('''
        SELECT
            ct.id, ct.name, ct.unit, ct.min_stock_level,
            c.name AS category_name, c.icon AS category_icon,
            i.current_quantity
        FROM inventory i
        JOIN consumable_types ct ON i.consumable_type_id = ct.id
        JOIN categories c ON ct.category_id = c.id
        WHERE i.current_quantity <= ct.min_stock_level
        ORDER BY i.current_quantity ASC, ct.name COLLATE NOCASE
    ''')
    return [dict(row) for row in cursor.fetchall()]


def _shopping_payload():
    conn = get_db()
    cursor = conn.cursor()
    setup_complete = resolve_stock_setup_complete(cursor, conn)
    items = need_to_buy_items(cursor, setup_complete)
    conn.close()
    ha = ha_config_status()
    return {
        'need_to_buy': items,
        'count': len(items),
        'stock_setup_complete': setup_complete,
        'needs_stock_setup': (not setup_complete),
        'ha': ha,
        'voice_note': VOICE_NOTE,
        'one_way': True,
    }


@shopping_bp.route('/api/shopping', methods=['GET'])
@login_required
def get_shopping():
    return jsonify(_shopping_payload())


@shopping_bp.route('/api/shopping/push', methods=['POST'])
@adult_required
def push_need_to_buy():
    """Push Need-to-Buy item names to the configured HA todo entity."""
    data = request.get_json(silent=True) or {}
    payload = _shopping_payload()
    ha = payload['ha']

    if not payload['stock_setup_complete']:
        return jsonify({
            'ok': False,
            'configured': ha['configured'],
            'message': 'Finish stock setup so Need-to-Buy is trustworthy before pushing.',
            'pushed': [],
            'skipped': [],
            'failed': [],
            'ha': ha,
        }), 400

    if not ha['configured']:
        return jsonify({
            'ok': False,
            'configured': False,
            'message': ha['message'],
            'pushed': [],
            'skipped': [],
            'failed': [],
            'ha': ha,
        })

    items = payload['need_to_buy']
    requested_ids = data.get('item_ids')
    if requested_ids is not None:
        if not isinstance(requested_ids, list):
            return jsonify({'error': 'item_ids must be a list'}), 400
        try:
            id_set = {int(value) for value in requested_ids}
        except (TypeError, ValueError):
            return jsonify({'error': 'item_ids must be integers'}), 400
        items = [item for item in items if item['id'] in id_set]

    if not items:
        return jsonify({
            'ok': True,
            'configured': True,
            'message': 'Nothing to push — Need-to-Buy is empty.',
            'pushed': [],
            'skipped': [],
            'failed': [],
            'ha': ha,
        })

    already = set()
    skip_check_error = None
    try:
        already = incomplete_item_names()
    except HaError as exc:
        skip_check_error = str(exc)

    pushed = []
    skipped = []
    failed = []
    for item in items:
        name = item['name']
        if name.strip().lower() in already:
            skipped.append({'id': item['id'], 'name': name, 'reason': 'already on the Home Assistant list'})
            continue
        try:
            add_todo_item(name)
            pushed.append({'id': item['id'], 'name': name})
            already.add(name.strip().lower())
        except HaError as exc:
            failed.append({'id': item['id'], 'name': name, 'error': str(exc)})

    if failed and not pushed:
        message = failed[0]['error']
        ok = False
    elif failed:
        message = (
            f'Pushed {len(pushed)} item{"s" if len(pushed) != 1 else ""}; '
            f'{len(failed)} failed.'
        )
        ok = False
    elif pushed:
        message = (
            f'Pushed {len(pushed)} item{"s" if len(pushed) != 1 else ""} '
            f'to {ha["todo_entity"]}.'
        )
        if skipped:
            message += (
                f' Skipped {len(skipped)} already on the list.'
            )
        ok = True
    else:
        message = 'Those Need-to-Buy items are already on the Home Assistant list.'
        ok = True

    if skip_check_error and pushed:
        message += ' Could not read the current Home Assistant list first, so duplicates were not checked.'

    status = 502 if failed and not pushed else 200
    return jsonify({
        'ok': ok,
        'configured': True,
        'message': message,
        'pushed': pushed,
        'skipped': skipped,
        'failed': failed,
        'ha': ha,
    }), status
