from datetime import datetime
import os
import shutil

from flask import Blueprint, jsonify, request, send_file

from common import (
    adult_required,
    login_required,
    resolve_stock_setup_complete,
    session_actor_id,
    set_stock_setup_complete,
    validate_positive_number,
    validate_string,
)
from config import Config
from database import get_db, get_db_connection

inventory_bp = Blueprint('inventory', __name__)


# ---------------------------------------------------------------------------
# Backup
# ---------------------------------------------------------------------------

@inventory_bp.route('/api/backup/download', methods=['GET'])
@adult_required
def download_backup():
    db_path = Config.DATABASE_PATH
    if not os.path.exists(db_path):
        return jsonify({'error': 'Database not found'}), 404

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    return send_file(
        db_path,
        mimetype='application/x-sqlite3',
        as_attachment=True,
        download_name=f'inventory_backup_{timestamp}.db'
    )


@inventory_bp.route('/api/backup/upload', methods=['POST'])
@adult_required
def upload_backup():
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    header = file.read(16)
    file.seek(0)
    if header[:16] != b'SQLite format 3\x00':
        return jsonify({'error': 'Invalid SQLite database file'}), 400

    db_path = Config.DATABASE_PATH
    if os.path.exists(db_path):
        shutil.copy2(db_path, db_path + '.bak')

    file.save(db_path)
    return jsonify({
        'success': True,
        'message': (
            'Database restored successfully. Restart the container so the app '
            'reopens the database file: docker compose restart'
        ),
        'restart_required': True
    })


# ---------------------------------------------------------------------------
# Categories / consumables
# ---------------------------------------------------------------------------

@inventory_bp.route('/api/categories', methods=['GET'])
@login_required
def get_categories():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM categories ORDER BY name')
    categories = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(categories)


@inventory_bp.route('/api/consumables', methods=['GET'])
@login_required
def get_consumables():
    conn = get_db()
    cursor = conn.cursor()

    category_id = request.args.get('category_id')
    if category_id:
        cursor.execute('''
            SELECT ct.*, c.name as category_name, c.icon as category_icon,
                   i.current_quantity, i.custom_usage_rate
            FROM consumable_types ct
            JOIN categories c ON ct.category_id = c.id
            LEFT JOIN inventory i ON ct.id = i.consumable_type_id
            WHERE ct.category_id = ?
            ORDER BY ct.name
        ''', (category_id,))
    else:
        cursor.execute('''
            SELECT ct.*, c.name as category_name, c.icon as category_icon,
                   i.current_quantity, i.custom_usage_rate
            FROM consumable_types ct
            JOIN categories c ON ct.category_id = c.id
            LEFT JOIN inventory i ON ct.id = i.consumable_type_id
            ORDER BY c.name, ct.name
        ''')

    consumables = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(consumables)


@inventory_bp.route('/api/consumables', methods=['POST'])
@adult_required
def create_consumable():
    data = request.get_json() or {}

    name, err = validate_string(data.get('name'), 'name')
    if err:
        return jsonify({'error': err}), 400

    category_id, err = validate_positive_number(data.get('category_id'), 'category_id')
    if err:
        return jsonify({'error': err}), 400

    usage_rate = data.get('default_usage_rate', 1.0)
    if usage_rate is not None:
        usage_rate, err = validate_positive_number(usage_rate, 'default_usage_rate')
        if err:
            return jsonify({'error': err}), 400

    min_stock = data.get('min_stock_level', 1.0)
    if min_stock is not None:
        min_stock, err = validate_positive_number(
            min_stock, 'min_stock_level', allow_zero=True
        )
        if err:
            return jsonify({'error': err}), 400

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO consumable_types
            (category_id, name, unit, default_usage_rate, usage_rate_period,
             min_stock_level, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            int(category_id),
            name,
            data.get('unit', 'units'),
            usage_rate or 1.0,
            'week',
            min_stock or 1.0,
            data.get('notes')
        ))
        consumable_id = cursor.lastrowid
        cursor.execute('''
            INSERT INTO inventory (consumable_type_id, current_quantity)
            VALUES (?, 0)
        ''', (consumable_id,))

    return jsonify({'id': consumable_id, 'success': True}), 201


@inventory_bp.route('/api/consumables/<int:id>', methods=['PUT'])
@adult_required
def update_consumable(id):
    data = request.get_json() or {}
    if not data.get('category_id') or not data.get('name'):
        return jsonify({'error': 'category_id and name are required'}), 400
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        UPDATE consumable_types
        SET category_id = ?, name = ?, unit = ?, default_usage_rate = ?,
            usage_rate_period = ?, min_stock_level = ?, notes = ?
        WHERE id = ?
    ''', (
        data['category_id'],
        data['name'],
        data.get('unit', 'units'),
        data.get('default_usage_rate', 1.0),
        'week',
        data.get('min_stock_level', 1.0),
        data.get('notes'),
        id
    ))

    conn.commit()
    conn.close()
    return jsonify({'success': True})


@inventory_bp.route('/api/consumables/<int:id>', methods=['DELETE'])
@adult_required
def delete_consumable(id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM inventory WHERE consumable_type_id = ?', (id,))
        cursor.execute('DELETE FROM purchases WHERE consumable_type_id = ?', (id,))
        cursor.execute('DELETE FROM usage_log WHERE consumable_type_id = ?', (id,))
        cursor.execute('DELETE FROM consumable_types WHERE id = ?', (id,))
    return jsonify({'success': True})


# ---------------------------------------------------------------------------
# Inventory / purchases / usage
# ---------------------------------------------------------------------------

@inventory_bp.route('/api/inventory/<int:consumable_id>', methods=['PUT'])
@adult_required
def update_inventory(consumable_id):
    data = request.get_json() or {}

    current_quantity = data.get('current_quantity', 0)
    current_quantity, err = validate_positive_number(
        current_quantity, 'current_quantity', allow_zero=True
    )
    if err:
        return jsonify({'error': err}), 400

    custom_usage_rate = data.get('custom_usage_rate')
    if custom_usage_rate is not None:
        custom_usage_rate, err = validate_positive_number(
            custom_usage_rate, 'custom_usage_rate', required=False
        )
        if err:
            return jsonify({'error': err}), 400

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE inventory
            SET current_quantity = ?, custom_usage_rate = ?,
                last_updated = CURRENT_TIMESTAMP
            WHERE consumable_type_id = ?
        ''', (current_quantity, custom_usage_rate, consumable_id))
        set_stock_setup_complete(cursor, True)

    return jsonify({'success': True})


@inventory_bp.route('/api/purchases', methods=['GET'])
@login_required
def get_purchases():
    conn = get_db()
    cursor = conn.cursor()

    consumable_id = request.args.get('consumable_id')
    limit = request.args.get('limit', 50)

    if consumable_id:
        cursor.execute('''
            SELECT p.*, ct.name as consumable_name, ct.unit, m.name as actor_name
            FROM purchases p
            JOIN consumable_types ct ON p.consumable_type_id = ct.id
            LEFT JOIN members m ON p.actor_id = m.id
            WHERE p.consumable_type_id = ?
            ORDER BY p.purchase_date DESC
            LIMIT ?
        ''', (consumable_id, limit))
    else:
        cursor.execute('''
            SELECT p.*, ct.name as consumable_name, ct.unit, m.name as actor_name
            FROM purchases p
            JOIN consumable_types ct ON p.consumable_type_id = ct.id
            LEFT JOIN members m ON p.actor_id = m.id
            ORDER BY p.purchase_date DESC
            LIMIT ?
        ''', (limit,))

    purchases = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(purchases)


@inventory_bp.route('/api/purchases', methods=['POST'])
@adult_required
def create_purchase():
    data = request.get_json() or {}

    consumable_type_id, err = validate_positive_number(
        data.get('consumable_type_id'), 'consumable_type_id'
    )
    if err:
        return jsonify({'error': err}), 400

    quantity, err = validate_positive_number(data.get('quantity'), 'quantity')
    if err:
        return jsonify({'error': err}), 400

    price = data.get('price')
    if price is not None:
        price, err = validate_positive_number(
            price, 'price', required=False, allow_zero=True
        )
        if err:
            return jsonify({'error': err}), 400

    conn = get_db()
    cursor = conn.cursor()
    actor_id, actor_err = session_actor_id(cursor)
    conn.close()
    if actor_err:
        return jsonify({'error': actor_err}), 401

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO purchases
            (consumable_type_id, quantity, purchase_date, price, notes, actor_id)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            int(consumable_type_id),
            quantity,
            data.get('purchase_date', datetime.now().strftime('%Y-%m-%d')),
            price,
            data.get('notes'),
            actor_id,
        ))
        cursor.execute('''
            UPDATE inventory
            SET current_quantity = current_quantity + ?,
                last_updated = CURRENT_TIMESTAMP
            WHERE consumable_type_id = ?
        ''', (quantity, int(consumable_type_id)))
        set_stock_setup_complete(cursor, True)

    return jsonify({'success': True}), 201


@inventory_bp.route('/api/purchases/<int:id>', methods=['DELETE'])
@adult_required
def delete_purchase(id):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute(
        'SELECT consumable_type_id, quantity FROM purchases WHERE id = ?', (id,)
    )
    purchase = cursor.fetchone()

    if purchase:
        cursor.execute('''
            UPDATE inventory
            SET current_quantity = MAX(0, current_quantity - ?),
                last_updated = CURRENT_TIMESTAMP
            WHERE consumable_type_id = ?
        ''', (purchase['quantity'], purchase['consumable_type_id']))

    cursor.execute('DELETE FROM purchases WHERE id = ?', (id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@inventory_bp.route('/api/usage', methods=['POST'])
@login_required
def create_usage():
    data = request.get_json() or {}

    consumable_type_id, err = validate_positive_number(
        data.get('consumable_type_id'), 'consumable_type_id'
    )
    if err:
        return jsonify({'error': err}), 400

    quantity, err = validate_positive_number(data.get('quantity'), 'quantity')
    if err:
        return jsonify({'error': err}), 400

    notes, err = validate_string(data.get('notes'), 'notes', required=False)
    if err:
        return jsonify({'error': err}), 400

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            'SELECT current_quantity FROM inventory WHERE consumable_type_id = ?',
            (int(consumable_type_id),)
        )
        row = cursor.fetchone()
        if not row:
            return jsonify({'error': 'Consumable not found in inventory'}), 404

        actor_id, actor_err = session_actor_id(cursor)
        if actor_err:
            return jsonify({'error': actor_err}), 401

        cursor.execute('''
            INSERT INTO usage_log
            (consumable_type_id, quantity_used, usage_date, notes, actor_id)
            VALUES (?, ?, ?, ?, ?)
        ''', (
            int(consumable_type_id),
            quantity,
            data.get('usage_date', datetime.now().strftime('%Y-%m-%d')),
            notes,
            actor_id,
        ))
        cursor.execute('''
            UPDATE inventory
            SET current_quantity = MAX(0, current_quantity - ?),
                last_updated = CURRENT_TIMESTAMP
            WHERE consumable_type_id = ?
        ''', (quantity, int(consumable_type_id)))
        set_stock_setup_complete(cursor, True)
        cursor.execute(
            'SELECT current_quantity FROM inventory WHERE consumable_type_id = ?',
            (int(consumable_type_id),)
        )
        new_qty = cursor.fetchone()['current_quantity']
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return jsonify({'success': True, 'current_quantity': new_qty}), 201


# ---------------------------------------------------------------------------
# First-run stock setup
# ---------------------------------------------------------------------------

@inventory_bp.route('/api/setup/status', methods=['GET'])
@login_required
def get_setup_status():
    conn = get_db()
    cursor = conn.cursor()
    complete = resolve_stock_setup_complete(cursor, conn)
    cursor.execute('SELECT COUNT(*) AS c FROM consumable_types')
    total_items = cursor.fetchone()['c']
    conn.close()
    return jsonify({
        'stock_setup_complete': complete,
        'needs_stock_setup': (not complete) and total_items > 0,
        'total_items': total_items
    })


@inventory_bp.route('/api/setup/stock', methods=['POST'])
@adult_required
def complete_stock_setup():
    data = request.get_json() or {}
    items = data.get('items')
    if items is None:
        items = []
    if not isinstance(items, list):
        return jsonify({'error': 'items must be a list'}), 400

    updates = []
    for entry in items:
        if not isinstance(entry, dict):
            return jsonify({'error': 'each item must be an object'}), 400
        consumable_id, err = validate_positive_number(
            entry.get('consumable_type_id'), 'consumable_type_id'
        )
        if err:
            return jsonify({'error': err}), 400
        qty, err = validate_positive_number(
            entry.get('current_quantity'), 'current_quantity', allow_zero=True
        )
        if err:
            return jsonify({'error': err}), 400
        updates.append((qty, int(consumable_id)))

    with get_db_connection() as conn:
        cursor = conn.cursor()
        for qty, consumable_id in updates:
            cursor.execute('''
                UPDATE inventory
                SET current_quantity = ?, last_updated = CURRENT_TIMESTAMP
                WHERE consumable_type_id = ?
            ''', (qty, consumable_id))
        set_stock_setup_complete(cursor, True)

    return jsonify({'success': True, 'stock_setup_complete': True})


# ---------------------------------------------------------------------------
# Dashboard / stats (inventory module)
# ---------------------------------------------------------------------------

@inventory_bp.route('/api/dashboard', methods=['GET'])
@login_required
def get_dashboard():
    conn = get_db()
    cursor = conn.cursor()
    setup_complete = resolve_stock_setup_complete(cursor, conn)

    cursor.execute('''
        SELECT ct.*, c.name as category_name, c.icon as category_icon,
               i.current_quantity, i.custom_usage_rate,
               COALESCE(i.custom_usage_rate, ct.default_usage_rate)
                   as effective_usage_rate
        FROM consumable_types ct
        JOIN categories c ON ct.category_id = c.id
        LEFT JOIN inventory i ON ct.id = i.consumable_type_id
        ORDER BY
            CASE WHEN i.current_quantity <= ct.min_stock_level THEN 0 ELSE 1 END,
            (i.current_quantity /
             COALESCE(i.custom_usage_rate, ct.default_usage_rate)) ASC
    ''')

    items = []
    for row in cursor.fetchall():
        item = dict(row)

        usage_rate = item['effective_usage_rate'] or item['default_usage_rate']
        current_qty = item['current_quantity'] or 0
        daily_rate = (usage_rate / 7) if usage_rate else 0

        if daily_rate > 0:
            days_until_empty = current_qty / daily_rate
        else:
            days_until_empty = 9999

        item['days_until_empty'] = (
            round(days_until_empty, 1) if days_until_empty < 9999 else None
        )
        if not setup_complete:
            item['needs_purchase'] = False
            item['low_stock'] = False
        else:
            item['needs_purchase'] = current_qty <= item['min_stock_level']
            item['low_stock'] = days_until_empty <= 7 and not item['needs_purchase']

        items.append(item)

    conn.close()
    return jsonify(items)


@inventory_bp.route('/api/stats', methods=['GET'])
@login_required
def get_stats():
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
    else:
        needs_purchase = 0

    cursor.execute('SELECT COUNT(*) as count FROM consumable_types')
    total_items = cursor.fetchone()['count']

    cursor.execute('''
        SELECT COUNT(*) as count FROM purchases
        WHERE purchase_date >= date('now', '-7 days')
    ''')
    recent_purchases = cursor.fetchone()['count']

    conn.close()
    return jsonify({
        'needs_purchase': needs_purchase,
        'total_items': total_items,
        'recent_purchases': recent_purchases,
        'stock_setup_complete': setup_complete,
        'needs_stock_setup': (not setup_complete) and total_items > 0
    })
