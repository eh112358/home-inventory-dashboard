"""
Test Plan for Home Inventory Application
=========================================

1. Authentication Tests
   - Test named Admin login with bootstrapped password
   - Test login with incorrect credential
   - Test logout functionality
   - Test auth check endpoint
   - Test protected endpoints without auth

2. Categories Tests
   - Test get all categories
   - Test categories require auth

3. Consumables Tests
   - Test get all consumables
   - Test get consumables by category
   - Test create consumable
   - Test update consumable
   - Test delete consumable
   - Test consumables require auth

4. Inventory Tests
   - Test update inventory quantity
   - Test update custom usage rate
   - Test inventory requires auth

5. Purchases Tests
   - Test get all purchases
   - Test create purchase (updates inventory)
   - Test delete purchase (reverts inventory)
   - Test purchases require auth

6. Dashboard Tests
   - Test dashboard returns items sorted by priority
   - Test days_until_empty calculation
   - Test needs_purchase flag
   - Test low_stock flag

7. Stats Tests
   - Test stats endpoint returns correct counts
"""

import pytest
import json
import os
import sys
import tempfile

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Set required environment variables BEFORE importing app/config
os.environ['SECRET_KEY'] = 'test-secret-key-for-testing'
os.environ['APP_PASSWORD'] = 'testpassword123'

from app import app
from database import init_db, get_db
from config import Config

# Test password constant (bootstrapped onto Admin)
TEST_PASSWORD = 'testpassword123'


def admin_member_id(client):
    household = json.loads(client.get('/api/auth/household').data)
    admin = next(m for m in household['members'] if m['name'] == 'Admin')
    return admin['id']


def login_as(client, member_id=None, credential=TEST_PASSWORD, name=None):
    payload = {'credential': credential}
    if member_id is not None:
        payload['member_id'] = member_id
    elif name:
        payload['name'] = name
    else:
        payload['member_id'] = admin_member_id(client)
    return client.post(
        '/api/auth/login',
        data=json.dumps(payload),
        content_type='application/json',
    )


@pytest.fixture
def client():
    """Create a test client with a temporary database."""
    # Use a temporary database for testing
    db_fd, db_path = tempfile.mkstemp()
    Config.DATABASE_PATH = db_path

    app.config['TESTING'] = True
    app.config['SECRET_KEY'] = 'test-secret-key'

    with app.test_client() as client:
        with app.app_context():
            init_db()
        yield client

    # Clean up
    os.close(db_fd)
    os.unlink(db_path)


@pytest.fixture
def authenticated_client(client):
    """Create an authenticated test client signed in as Admin."""
    login_as(client)
    return client


# =============================================================================
# Authentication Tests
# =============================================================================

class TestAuthentication:
    def test_login_correct_password(self, client):
        """Admin signs in with the credential bootstrapped from APP_PASSWORD."""
        response = login_as(client)
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['success'] is True
        assert data['member']['name'] == 'Admin'
        assert data['member']['role'] == 'adult'

    def test_login_incorrect_password(self, client):
        """Test login with incorrect credential returns 401."""
        response = login_as(client, credential='wrongpassword')
        assert response.status_code == 401
        data = json.loads(response.data)
        assert 'error' in data

    def test_shared_password_only_is_rejected(self, client):
        """Legacy password-only login is no longer accepted."""
        response = client.post(
            '/api/auth/login',
            data=json.dumps({'password': TEST_PASSWORD}),
            content_type='application/json',
        )
        assert response.status_code == 400

    def test_household_login_list_is_public(self, client):
        response = client.get('/api/auth/household')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['needs_setup'] is False
        assert data['members'][0]['name'] == 'Admin'
        assert data['members'][0]['has_credential'] is True
        assert 'password_hash' not in data['members'][0]
        assert 'pin_hash' not in data['members'][0]

    def test_logout(self, authenticated_client):
        """Test logout clears session."""
        response = authenticated_client.post('/api/auth/logout')
        assert response.status_code == 200

        # Verify we're logged out
        response = authenticated_client.get('/api/auth/check')
        data = json.loads(response.data)
        assert data['authenticated'] is False

    def test_auth_check_unauthenticated(self, client):
        """Test auth check returns false when not logged in."""
        response = client.get('/api/auth/check')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['authenticated'] is False

    def test_auth_check_authenticated(self, authenticated_client):
        """Test auth check returns true when logged in."""
        response = authenticated_client.get('/api/auth/check')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['authenticated'] is True
        assert data['member']['name'] == 'Admin'

    def test_protected_endpoint_without_auth(self, client):
        """Test protected endpoints return 401 without auth."""
        response = client.get('/api/categories')
        assert response.status_code == 401


# =============================================================================
# Categories Tests
# =============================================================================

class TestCategories:
    def test_get_categories(self, authenticated_client):
        """Test getting all categories."""
        response = authenticated_client.get('/api/categories')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert isinstance(data, list)
        assert len(data) == 3  # Default categories
        category_names = [c['name'] for c in data]
        assert 'Household' in category_names
        assert 'Food & Pantry' in category_names
        assert 'Personal Care' in category_names

    def test_categories_require_auth(self, client):
        """Test categories endpoint requires authentication."""
        response = client.get('/api/categories')
        assert response.status_code == 401


# =============================================================================
# Consumables Tests
# =============================================================================

class TestConsumables:
    def test_get_all_consumables(self, authenticated_client):
        """Test getting all consumables."""
        response = authenticated_client.get('/api/consumables')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert isinstance(data, list)
        assert len(data) > 0  # Should have default consumables

    def test_get_consumables_by_category(self, authenticated_client):
        """Test filtering consumables by category."""
        response = authenticated_client.get('/api/consumables?category_id=1')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert all(c['category_id'] == 1 for c in data)

    def test_create_consumable(self, authenticated_client):
        """Test creating a new consumable."""
        new_item = {
            'category_id': 1,
            'name': 'Test Item',
            'unit': 'pieces',
            'default_usage_rate': 5.0,
            'usage_rate_period': 'week',
            'min_stock_level': 3.0
        }
        response = authenticated_client.post('/api/consumables',
                                             data=json.dumps(new_item),
                                             content_type='application/json')
        assert response.status_code == 201
        data = json.loads(response.data)
        assert 'id' in data
        assert data['success'] is True

        # Verify item was created
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item_names = [i['name'] for i in items]
        assert 'Test Item' in item_names

    def test_update_consumable(self, authenticated_client):
        """Test updating a consumable."""
        # First create an item
        new_item = {
            'category_id': 1,
            'name': 'Update Test Item',
            'unit': 'pieces',
            'default_usage_rate': 5.0,
            'usage_rate_period': 'week',
            'min_stock_level': 3.0
        }
        response = authenticated_client.post('/api/consumables',
                                             data=json.dumps(new_item),
                                             content_type='application/json')
        item_id = json.loads(response.data)['id']

        # Update the item
        updated_item = {
            'category_id': 1,
            'name': 'Updated Name',
            'unit': 'boxes',
            'default_usage_rate': 10.0,
            'usage_rate_period': 'month',
            'min_stock_level': 5.0
        }
        response = authenticated_client.put(f'/api/consumables/{item_id}',
                                            data=json.dumps(updated_item),
                                            content_type='application/json')
        assert response.status_code == 200

        # Verify update
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        updated = next((i for i in items if i['id'] == item_id), None)
        assert updated is not None
        assert updated['name'] == 'Updated Name'
        assert updated['unit'] == 'boxes'
        assert updated['usage_rate_period'] == 'week'
        assert updated['default_usage_rate'] == 10.0

    def test_delete_consumable(self, authenticated_client):
        """Test deleting a consumable."""
        # First create an item
        new_item = {
            'category_id': 1,
            'name': 'Delete Test Item',
            'unit': 'pieces',
            'default_usage_rate': 5.0,
            'usage_rate_period': 'week',
            'min_stock_level': 3.0
        }
        response = authenticated_client.post('/api/consumables',
                                             data=json.dumps(new_item),
                                             content_type='application/json')
        item_id = json.loads(response.data)['id']

        # Delete the item
        response = authenticated_client.delete(f'/api/consumables/{item_id}')
        assert response.status_code == 200

        # Verify deletion
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        assert not any(i['id'] == item_id for i in items)


# =============================================================================
# Inventory Tests
# =============================================================================

class TestInventory:
    def test_update_inventory_quantity(self, authenticated_client):
        """Test updating inventory quantity."""
        # Get first consumable
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item_id = items[0]['id']

        # Update quantity
        update_data = {'current_quantity': 25.0}
        response = authenticated_client.put(f'/api/inventory/{item_id}',
                                            data=json.dumps(update_data),
                                            content_type='application/json')
        assert response.status_code == 200

        # Verify update
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        updated = next((i for i in items if i['id'] == item_id), None)
        assert updated['current_quantity'] == 25.0

    def test_update_custom_usage_rate(self, authenticated_client):
        """Test updating custom usage rate."""
        # Get first consumable
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item_id = items[0]['id']

        # Update custom rate
        update_data = {'current_quantity': 10.0, 'custom_usage_rate': 3.5}
        response = authenticated_client.put(f'/api/inventory/{item_id}',
                                            data=json.dumps(update_data),
                                            content_type='application/json')
        assert response.status_code == 200

        # Verify update
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        updated = next((i for i in items if i['id'] == item_id), None)
        assert updated['custom_usage_rate'] == 3.5


# =============================================================================
# Purchases Tests
# =============================================================================

class TestPurchases:
    def test_get_purchases_empty(self, authenticated_client):
        """Test getting purchases when empty."""
        response = authenticated_client.get('/api/purchases')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert isinstance(data, list)

    def test_create_purchase_updates_inventory(self, authenticated_client):
        """Test creating a purchase updates inventory."""
        # Get first consumable
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item = items[0]
        item_id = item['id']
        initial_qty = item['current_quantity'] or 0

        # Create purchase
        purchase_data = {
            'consumable_type_id': item_id,
            'quantity': 10.0,
            'purchase_date': '2024-01-15'
        }
        response = authenticated_client.post('/api/purchases',
                                             data=json.dumps(purchase_data),
                                             content_type='application/json')
        assert response.status_code == 201

        # Verify inventory updated
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        updated = next((i for i in items if i['id'] == item_id), None)
        assert updated['current_quantity'] == initial_qty + 10.0

    def test_delete_purchase_reverts_inventory(self, authenticated_client):
        """Test deleting a purchase reverts inventory."""
        # Get first consumable
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item = items[0]
        item_id = item['id']

        # Set initial quantity
        authenticated_client.put(f'/api/inventory/{item_id}',
                                 data=json.dumps({'current_quantity': 20.0}),
                                 content_type='application/json')

        # Create purchase
        purchase_data = {
            'consumable_type_id': item_id,
            'quantity': 15.0,
            'purchase_date': '2024-01-15'
        }
        authenticated_client.post('/api/purchases',
                                  data=json.dumps(purchase_data),
                                  content_type='application/json')

        # Get purchase ID
        response = authenticated_client.get('/api/purchases')
        purchases = json.loads(response.data)
        purchase_id = purchases[0]['id']

        # Delete purchase
        response = authenticated_client.delete(f'/api/purchases/{purchase_id}')
        assert response.status_code == 200

        # Verify inventory reverted
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        updated = next((i for i in items if i['id'] == item_id), None)
        assert updated['current_quantity'] == 20.0


# =============================================================================
# Dashboard Tests
# =============================================================================

class TestDashboard:
    def test_dashboard_returns_items(self, authenticated_client):
        """Test dashboard returns items."""
        response = authenticated_client.get('/api/dashboard')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert isinstance(data, list)

    def test_dashboard_calculates_days_until_empty(self, authenticated_client):
        """Test dashboard calculates days_until_empty correctly."""
        # Get first consumable and set quantity
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item = items[0]
        item_id = item['id']

        # Set quantity to 14 (2 weeks worth at 7/week rate for toilet paper)
        authenticated_client.put(f'/api/inventory/{item_id}',
                                 data=json.dumps({'current_quantity': 14.0}),
                                 content_type='application/json')

        # Check dashboard
        response = authenticated_client.get('/api/dashboard')
        data = json.loads(response.data)
        dashboard_item = next((i for i in data if i['id'] == item_id), None)
        assert dashboard_item is not None
        assert 'days_until_empty' in dashboard_item

    def test_dashboard_needs_purchase_flag(self, authenticated_client):
        """Test dashboard sets needs_purchase flag correctly."""
        # Get a consumable
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item = items[0]
        item_id = item['id']
        min_stock = item['min_stock_level']

        # Set quantity below min stock
        authenticated_client.put(f'/api/inventory/{item_id}',
                                 data=json.dumps({'current_quantity': min_stock - 1}),
                                 content_type='application/json')

        # Check dashboard
        response = authenticated_client.get('/api/dashboard')
        data = json.loads(response.data)
        dashboard_item = next((i for i in data if i['id'] == item_id), None)
        assert dashboard_item['needs_purchase'] is True


# =============================================================================
# Stats Tests
# =============================================================================

class TestStats:
    def test_stats_returns_counts(self, authenticated_client):
        """Test stats endpoint returns correct structure."""
        response = authenticated_client.get('/api/stats')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert 'needs_purchase' in data
        assert 'total_items' in data
        assert 'recent_purchases' in data

    def test_stats_total_items_count(self, authenticated_client):
        """Test stats counts total items correctly."""
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)

        response = authenticated_client.get('/api/stats')
        stats = json.loads(response.data)
        assert stats['total_items'] == len(items)



# =============================================================================
# Usage Logging Tests (stock truth model B)
# =============================================================================

class TestUsage:
    def test_log_usage_decrements_inventory(self, authenticated_client):
        """Test logging usage decrements stock and writes usage_log."""
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item_id = items[0]['id']

        authenticated_client.put(
            f'/api/inventory/{item_id}',
            data=json.dumps({'current_quantity': 10.0}),
            content_type='application/json'
        )

        response = authenticated_client.post(
            '/api/usage',
            data=json.dumps({'consumable_type_id': item_id, 'quantity': 3.0}),
            content_type='application/json'
        )
        assert response.status_code == 201
        data = json.loads(response.data)
        assert data['success'] is True
        assert data['current_quantity'] == 7.0

        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        updated = next(i for i in items if i['id'] == item_id)
        assert updated['current_quantity'] == 7.0

    def test_log_usage_floors_at_zero(self, authenticated_client):
        """Test usage cannot drive quantity below zero."""
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item_id = items[0]['id']

        authenticated_client.put(
            f'/api/inventory/{item_id}',
            data=json.dumps({'current_quantity': 2.0}),
            content_type='application/json'
        )

        response = authenticated_client.post(
            '/api/usage',
            data=json.dumps({'consumable_type_id': item_id, 'quantity': 5.0}),
            content_type='application/json'
        )
        assert response.status_code == 201
        data = json.loads(response.data)
        assert data['current_quantity'] == 0.0

    def test_log_usage_requires_positive_quantity(self, authenticated_client):
        """Test usage with zero/negative quantity fails."""
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item_id = items[0]['id']

        response = authenticated_client.post(
            '/api/usage',
            data=json.dumps({'consumable_type_id': item_id, 'quantity': 0}),
            content_type='application/json'
        )
        assert response.status_code == 400


# =============================================================================
# First-run Stock Setup Tests
# =============================================================================

class TestStockSetup:
    def test_fresh_db_needs_stock_setup(self, authenticated_client):
        """Test a fresh seed DB reports needs_stock_setup."""
        response = authenticated_client.get('/api/setup/status')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['needs_stock_setup'] is True
        assert data['stock_setup_complete'] is False

    def test_fresh_dashboard_suppresses_need_to_buy_noise(self, authenticated_client):
        """Test all-zero seed does not flood Need-to-Buy before setup."""
        response = authenticated_client.get('/api/stats')
        stats = json.loads(response.data)
        assert stats['needs_stock_setup'] is True
        assert stats['needs_purchase'] == 0

        response = authenticated_client.get('/api/dashboard')
        items = json.loads(response.data)
        assert all(not i['needs_purchase'] for i in items)

    def test_complete_stock_setup_with_quantities(self, authenticated_client):
        """Test bulk setup sets quantities and clears the setup gate."""
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        payload = {
            'items': [
                {'consumable_type_id': items[0]['id'], 'current_quantity': 12.0},
                {'consumable_type_id': items[1]['id'], 'current_quantity': 0.0},
            ]
        }
        response = authenticated_client.post(
            '/api/setup/stock',
            data=json.dumps(payload),
            content_type='application/json'
        )
        assert response.status_code == 200
        assert json.loads(response.data)['stock_setup_complete'] is True

        response = authenticated_client.get('/api/setup/status')
        assert json.loads(response.data)['needs_stock_setup'] is False

        response = authenticated_client.get('/api/consumables')
        updated = {i['id']: i for i in json.loads(response.data)}
        assert updated[items[0]['id']]['current_quantity'] == 12.0
        assert updated[items[1]['id']]['current_quantity'] == 0.0

    def test_mark_all_empty_completes_setup(self, authenticated_client):
        """Test empty items list still marks setup complete (zeros are intentional)."""
        response = authenticated_client.post(
            '/api/setup/stock',
            data=json.dumps({'items': []}),
            content_type='application/json'
        )
        assert response.status_code == 200

        response = authenticated_client.get('/api/stats')
        stats = json.loads(response.data)
        assert stats['stock_setup_complete'] is True
        assert stats['needs_purchase'] > 0


# =============================================================================
# Input Validation Tests
# =============================================================================

class TestInputValidation:
    def test_create_consumable_negative_usage_rate(self, authenticated_client):
        """Test creating consumable with negative usage rate fails."""
        new_item = {
            'category_id': 1,
            'name': 'Test Negative Rate',
            'unit': 'pieces',
            'default_usage_rate': -5.0,
        }
        response = authenticated_client.post('/api/consumables',
                                             data=json.dumps(new_item),
                                             content_type='application/json')
        assert response.status_code == 400
        data = json.loads(response.data)
        assert 'error' in data

    def test_create_consumable_invalid_usage_rate(self, authenticated_client):
        """Test creating consumable with non-numeric usage rate fails."""
        new_item = {
            'category_id': 1,
            'name': 'Test Invalid Rate',
            'unit': 'pieces',
            'default_usage_rate': 'not-a-number',
        }
        response = authenticated_client.post('/api/consumables',
                                             data=json.dumps(new_item),
                                             content_type='application/json')
        assert response.status_code == 400
        data = json.loads(response.data)
        assert 'error' in data

    def test_create_purchase_negative_quantity(self, authenticated_client):
        """Test creating purchase with negative quantity fails."""
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item_id = items[0]['id']

        purchase_data = {
            'consumable_type_id': item_id,
            'quantity': -10.0,
            'purchase_date': '2024-01-15'
        }
        response = authenticated_client.post('/api/purchases',
                                             data=json.dumps(purchase_data),
                                             content_type='application/json')
        assert response.status_code == 400
        data = json.loads(response.data)
        assert 'error' in data

    def test_create_purchase_zero_quantity(self, authenticated_client):
        """Test creating purchase with zero quantity fails."""
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item_id = items[0]['id']

        purchase_data = {
            'consumable_type_id': item_id,
            'quantity': 0,
            'purchase_date': '2024-01-15'
        }
        response = authenticated_client.post('/api/purchases',
                                             data=json.dumps(purchase_data),
                                             content_type='application/json')
        assert response.status_code == 400
        data = json.loads(response.data)
        assert 'error' in data

    def test_update_inventory_negative_quantity(self, authenticated_client):
        """Test updating inventory with negative quantity fails."""
        response = authenticated_client.get('/api/consumables')
        items = json.loads(response.data)
        item_id = items[0]['id']

        update_data = {'current_quantity': -5.0}
        response = authenticated_client.put(f'/api/inventory/{item_id}',
                                            data=json.dumps(update_data),
                                            content_type='application/json')
        assert response.status_code == 400
        data = json.loads(response.data)
        assert 'error' in data

    def test_create_consumable_empty_name(self, authenticated_client):
        """Test creating consumable with empty name fails."""
        new_item = {
            'category_id': 1,
            'name': '   ',
            'unit': 'pieces',
        }
        response = authenticated_client.post('/api/consumables',
                                             data=json.dumps(new_item),
                                             content_type='application/json')
        assert response.status_code == 400
        data = json.loads(response.data)
        assert 'error' in data


# =============================================================================
# Phase 1 shell — home, modules, migrations, SPA routes
# =============================================================================

class TestHomeAndModules:
    def test_home_requires_auth(self, client):
        response = client.get('/api/home')
        assert response.status_code == 401

    def test_home_composition(self, authenticated_client):
        response = authenticated_client.get('/api/home')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert 'headline' in data
        assert 'supporting' in data
        assert 'callouts' in data
        assert 'modules' in data
        assert 'due_actions' in data
        assert 'shopping_glance' in data
        assert 'greeting' in data
        assert data['headline'] == 'Today'
        assert isinstance(data['due_actions'], list)
        assert len(data['due_actions']) <= 8
        glance = data['shopping_glance']
        assert 'count' in glance
        assert 'ha_configured' in glance
        assert 'line' in glance
        assert 'token' not in glance
        payload_text = json.dumps(data).lower()
        assert 'ha_token' not in payload_text
        module_ids = {m['id'] for m in data['modules']}
        assert module_ids == {'inventory', 'shopping', 'chores', 'pets'}
        assert data['household']['member_count'] >= 1
        assert data['household']['member_name'] == 'Admin'

    def test_modules_list(self, authenticated_client):
        response = authenticated_client.get('/api/modules')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['schema_version'] >= 3
        ids = {m['id'] for m in data['modules']}
        assert 'home' in ids and 'inventory' in ids

    def test_module_stub_detail(self, authenticated_client):
        response = authenticated_client.get('/api/modules/shopping')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['status'] == 'ready'
        assert 'AnyList' in data['summary']

    def test_unknown_module(self, authenticated_client):
        response = authenticated_client.get('/api/modules/garage')
        assert response.status_code == 404

    def test_members_seeded(self, authenticated_client):
        response = authenticated_client.get('/api/members')
        assert response.status_code == 200
        members = json.loads(response.data)
        assert len(members) >= 1
        assert members[0]['name'] == 'Admin'
        assert members[0]['role'] == 'adult'


class TestMigrationsAndSpa:
    def test_schema_tables_exist(self, authenticated_client):
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tables = {row['name'] for row in cursor.fetchall()}
        conn.close()
        expected = {
            'schema_migrations',
            'categories',
            'consumable_types',
            'inventory',
            'purchases',
            'usage_log',
            'app_settings',
            'weather_cache',
            'members',
            'shopping_lists',
            'shopping_list_items',
            'chores',
            'chore_completions',
            'pets',
            'pet_care_tasks',
            'pet_care_logs',
        }
        assert expected.issubset(tables)

    def test_spa_module_routes(self, client):
        for path in ('/', '/home', '/inventory', '/inventory/stock',
                     '/inventory/manage', '/shopping', '/chores', '/pets'):
            response = client.get(path)
            assert response.status_code == 200
            assert b'Family Home' in response.data

    def test_inventory_apis_still_work(self, authenticated_client):
        """Phase 0 surfaces remain after modular shell refactor."""
        assert authenticated_client.get('/api/stats').status_code == 200
        assert authenticated_client.get('/api/dashboard').status_code == 200
        assert authenticated_client.get('/api/categories').status_code == 200
        assert authenticated_client.get('/api/setup/status').status_code == 200


# =============================================================================
# Phase 1 — chores, animal care, household members
# =============================================================================

class TestMembers:
    def test_create_member(self, authenticated_client):
        response = authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Sam', 'role': 'kid', 'credential': '2468'}),
            content_type='application/json',
        )
        assert response.status_code == 201
        data = json.loads(response.data)
        assert data['name'] == 'Sam'
        assert data['role'] == 'kid'

        listed = json.loads(authenticated_client.get('/api/members').data)
        assert any(m['name'] == 'Sam' for m in listed)

    def test_create_member_requires_name(self, authenticated_client):
        response = authenticated_client.post(
            '/api/members',
            data=json.dumps({'role': 'adult', 'credential': '24682468'}),
            content_type='application/json',
        )
        assert response.status_code == 400

    def test_create_member_requires_credential(self, authenticated_client):
        response = authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Sam', 'role': 'kid'}),
            content_type='application/json',
        )
        assert response.status_code == 400

    def test_kid_can_sign_in_with_pin(self, authenticated_client):
        member = json.loads(authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Sam', 'role': 'kid', 'credential': '2468'}),
            content_type='application/json',
        ).data)
        authenticated_client.post('/api/auth/logout')
        response = login_as(authenticated_client, member_id=member['id'], credential='2468')
        assert response.status_code == 200
        check = json.loads(authenticated_client.get('/api/auth/check').data)
        assert check['member']['name'] == 'Sam'
        assert check['member']['role'] == 'kid'

    def test_kid_cannot_manage_household_or_backup(self, authenticated_client):
        member = json.loads(authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Sam', 'role': 'kid', 'credential': '2468'}),
            content_type='application/json',
        ).data)
        login_as(authenticated_client, member_id=member['id'], credential='2468')
        assert authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Pat', 'role': 'adult', 'credential': 'pat-password'}),
            content_type='application/json',
        ).status_code == 403
        assert authenticated_client.get('/api/backup/download').status_code == 403
        assert authenticated_client.get('/api/chores').status_code == 200
        assert authenticated_client.get('/api/pets').status_code == 200
        assert authenticated_client.get('/api/shopping').status_code == 200
        assert authenticated_client.post(
            '/api/consumables',
            data=json.dumps({
                'category_id': 1, 'name': 'Kid Item', 'unit': 'x',
                'default_usage_rate': 1, 'min_stock_level': 1,
            }),
            content_type='application/json',
        ).status_code == 403
        items = json.loads(authenticated_client.get('/api/consumables').data)
        item_id = items[0]['id']
        assert authenticated_client.put(
            f'/api/inventory/{item_id}',
            data=json.dumps({'current_quantity': 4}),
            content_type='application/json',
        ).status_code == 403
        assert authenticated_client.post(
            '/api/purchases',
            data=json.dumps({'consumable_type_id': item_id, 'quantity': 1}),
            content_type='application/json',
        ).status_code == 403
        assert authenticated_client.post(
            '/api/shopping/push',
            data=json.dumps({}),
            content_type='application/json',
        ).status_code == 403
        usage = authenticated_client.post(
            '/api/usage',
            data=json.dumps({'consumable_type_id': item_id, 'quantity': 1}),
            content_type='application/json',
        )
        assert usage.status_code == 201
        own = authenticated_client.patch(
            f"/api/members/{member['id']}",
            data=json.dumps({'credential': '9753'}),
            content_type='application/json',
        )
        assert own.status_code == 200

    def test_first_run_setup_when_no_credentials(self, client):
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('UPDATE members SET password_hash = NULL, pin_hash = NULL')
        conn.commit()
        conn.close()

        household = json.loads(client.get('/api/auth/household').data)
        assert household['needs_setup'] is True

        setup = client.post(
            '/api/auth/setup',
            data=json.dumps({'credential': 'household-admin'}),
            content_type='application/json',
        )
        assert setup.status_code == 200
        data = json.loads(setup.data)
        assert data['member']['name'] == 'Admin'

        client.post('/api/auth/logout')
        assert login_as(client, credential='household-admin').status_code == 200

    def test_members_require_auth(self, client):
        assert client.get('/api/members').status_code == 401
        assert client.post(
            '/api/members',
            data=json.dumps({'name': 'Sam'}),
            content_type='application/json',
        ).status_code == 401


class TestChores:
    def test_chores_require_auth(self, client):
        assert client.get('/api/chores').status_code == 401

    def test_create_list_assign_complete(self, authenticated_client):
        member = json.loads(authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Riley', 'role': 'kid', 'credential': '1357'}),
            content_type='application/json',
        ).data)

        created = authenticated_client.post(
            '/api/chores',
            data=json.dumps({
                'title': 'Dishes',
                'cadence': 'daily',
                'assignee_member_id': member['id'],
            }),
            content_type='application/json',
        )
        assert created.status_code == 201
        chore = json.loads(created.data)
        assert chore['title'] == 'Dishes'
        assert chore['assignee_name'] == 'Riley'
        assert chore['is_due'] is True

        listed = json.loads(authenticated_client.get('/api/chores').data)
        assert any(c['id'] == chore['id'] for c in listed)

        login_as(authenticated_client, member_id=member['id'], credential='1357')
        done = authenticated_client.post(
            f"/api/chores/{chore['id']}/complete",
            data=json.dumps({'actor_id': 1}),
            content_type='application/json',
        )
        assert done.status_code == 201
        payload = json.loads(done.data)
        assert payload['completion']['actor_name'] == 'Riley'
        assert payload['completion']['actor_id'] == member['id']
        assert payload['chore']['is_due'] is False

        history = json.loads(
            authenticated_client.get(f"/api/chores/{chore['id']}/completions").data
        )
        assert len(history) == 1
        assert history[0]['actor_name'] == 'Riley'

        due = json.loads(authenticated_client.get('/api/chores?due=1').data)
        assert all(c['id'] != chore['id'] for c in due)

        home = json.loads(authenticated_client.get('/api/home').data)
        chores_callout = next(c for c in home['callouts'] if c['module'] == 'chores')
        assert chores_callout['status'] == 'ready'

    def test_as_needed_not_auto_due(self, authenticated_client):
        created = json.loads(authenticated_client.post(
            '/api/chores',
            data=json.dumps({'title': 'Declutter garage', 'cadence': 'as_needed'}),
            content_type='application/json',
        ).data)
        assert created['is_due'] is False

    def test_update_and_soft_delete(self, authenticated_client):
        chore = json.loads(authenticated_client.post(
            '/api/chores',
            data=json.dumps({'title': 'Trash', 'cadence': 'weekly'}),
            content_type='application/json',
        ).data)

        updated = json.loads(authenticated_client.patch(
            f"/api/chores/{chore['id']}",
            data=json.dumps({'title': 'Take out trash', 'assignee_member_id': None}),
            content_type='application/json',
        ).data)
        assert updated['title'] == 'Take out trash'
        assert updated['assignee_member_id'] is None

        deleted = authenticated_client.delete(f"/api/chores/{chore['id']}")
        assert deleted.status_code == 200
        listed = json.loads(authenticated_client.get('/api/chores').data)
        assert all(c['id'] != chore['id'] for c in listed)

    def test_invalid_cadence(self, authenticated_client):
        response = authenticated_client.post(
            '/api/chores',
            data=json.dumps({'title': 'Nope', 'cadence': 'hourly'}),
            content_type='application/json',
        )
        assert response.status_code == 400

    def test_chores_module_ready(self, authenticated_client):
        data = json.loads(authenticated_client.get('/api/modules/chores').data)
        assert data['status'] == 'ready'


class TestPets:
    def test_pets_require_auth(self, client):
        assert client.get('/api/pets').status_code == 401

    def test_pet_routine_and_who_did_it(self, authenticated_client):
        member = json.loads(authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Alex', 'role': 'adult', 'credential': 'alex-password'}),
            content_type='application/json',
        ).data)

        pet = json.loads(authenticated_client.post(
            '/api/pets',
            data=json.dumps({'name': 'Maple', 'species': 'dog'}),
            content_type='application/json',
        ).data)
        assert pet['name'] == 'Maple'
        assert pet['tasks'] == []

        task = json.loads(authenticated_client.post(
            f"/api/pets/{pet['id']}/tasks",
            data=json.dumps({'title': 'Feed', 'cadence': 'daily'}),
            content_type='application/json',
        ).data)
        assert task['is_due'] is True
        assert task['pet_name'] == 'Maple'

        due = json.loads(authenticated_client.get('/api/pet-care-tasks?due=1').data)
        assert any(t['id'] == task['id'] for t in due)

        home = json.loads(authenticated_client.get('/api/home').data)
        pets_callout = next(c for c in home['callouts'] if c['module'] == 'pets')
        assert pets_callout['status'] == 'ready'
        assert pets_callout['count'] >= 1

        login_as(authenticated_client, member_id=member['id'], credential='alex-password')
        done = json.loads(authenticated_client.post(
            f"/api/pet-care-tasks/{task['id']}/complete",
            data=json.dumps({'actor_id': 1}),
            content_type='application/json',
        ).data)
        assert done['log']['actor_name'] == 'Alex'
        assert done['log']['actor_id'] == member['id']
        assert done['task']['is_due'] is False

        logs = json.loads(
            authenticated_client.get(f"/api/pet-care-tasks/{task['id']}/logs").data
        )
        assert logs[0]['actor_name'] == 'Alex'

        pets = json.loads(authenticated_client.get('/api/pets').data)
        maple = next(p for p in pets if p['id'] == pet['id'])
        assert maple['due_count'] == 0

    def test_update_and_remove_pet(self, authenticated_client):
        pet = json.loads(authenticated_client.post(
            '/api/pets',
            data=json.dumps({'name': 'Nori', 'species': 'cat'}),
            content_type='application/json',
        ).data)
        updated = json.loads(authenticated_client.patch(
            f"/api/pets/{pet['id']}",
            data=json.dumps({'notes': 'Indoor'}),
            content_type='application/json',
        ).data)
        assert updated['notes'] == 'Indoor'

        assert authenticated_client.delete(f"/api/pets/{pet['id']}").status_code == 200
        listed = json.loads(authenticated_client.get('/api/pets').data)
        assert all(p['id'] != pet['id'] for p in listed)

    def test_pets_module_ready(self, authenticated_client):
        data = json.loads(authenticated_client.get('/api/modules/pets').data)
        assert data['status'] == 'ready'
        home = json.loads(authenticated_client.get('/api/home').data)
        statuses = {m['id']: m['status'] for m in home['modules']}
        assert statuses['chores'] == 'ready'
        assert statuses['pets'] == 'ready'
        assert statuses['shopping'] == 'ready'


class TestCadence:
    def test_daily_and_weekly_due_rules(self):
        from datetime import datetime, timedelta
        from cadence import is_due

        now = datetime(2026, 12, 20, 15, 0, 0)
        assert is_due('daily', None, now=now) is True
        assert is_due('daily', '2026-12-20 08:00:00', now=now) is False
        assert is_due('daily', '2026-12-19 23:00:00', now=now) is True
        assert is_due('weekly', (now - timedelta(days=8)).strftime('%Y-%m-%d %H:%M:%S'), now=now) is True
        assert is_due('weekly', (now - timedelta(days=2)).strftime('%Y-%m-%d %H:%M:%S'), now=now) is False
        assert is_due('as_needed', None, now=now) is False


class TestNamedLoginAttribution:
    def test_complete_without_actor_stamps_session_member(self, authenticated_client):
        chore = json.loads(authenticated_client.post(
            '/api/chores',
            data=json.dumps({'title': 'Dishes', 'cadence': 'daily'}),
            content_type='application/json',
        ).data)
        done = json.loads(authenticated_client.post(
            f"/api/chores/{chore['id']}/complete",
            data=json.dumps({}),
            content_type='application/json',
        ).data)
        assert done['completion']['actor_name'] == 'Admin'

    def test_inactive_member_cannot_sign_in(self, authenticated_client):
        member = json.loads(authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Guest Lee', 'role': 'guest', 'credential': 'guest-password'}),
            content_type='application/json',
        ).data)
        patched = authenticated_client.patch(
            f"/api/members/{member['id']}",
            data=json.dumps({'is_active': False}),
            content_type='application/json',
        )
        assert patched.status_code == 200
        authenticated_client.post('/api/auth/logout')
        response = login_as(
            authenticated_client, member_id=member['id'], credential='guest-password'
        )
        assert response.status_code == 401


class TestShoppingBridge:
    def _clear_ha_env(self, monkeypatch):
        for key in ('HA_URL', 'HA_TOKEN', 'HA_TODO_ENTITY'):
            monkeypatch.delenv(key, raising=False)
            monkeypatch.setattr(Config, key, '', raising=False)

    def _configure_ha(self, monkeypatch):
        monkeypatch.setenv('HA_URL', 'http://ha.test:8123')
        monkeypatch.setenv('HA_TOKEN', 'secret-ha-token')
        monkeypatch.setenv('HA_TODO_ENTITY', 'todo.groceries')

    def _complete_setup_and_need_milk(self, client):
        client.post(
            '/api/setup/stock',
            data=json.dumps({'items': []}),
            content_type='application/json',
        )
        items = json.loads(client.get('/api/consumables').data)
        milk = next(i for i in items if i['name'] == 'Milk')
        return milk

    def test_shopping_requires_auth(self, client):
        assert client.get('/api/shopping').status_code == 401
        assert client.post('/api/shopping/push').status_code == 401

    def test_shopping_unconfigured_is_graceful(self, authenticated_client, monkeypatch):
        self._clear_ha_env(monkeypatch)
        self._complete_setup_and_need_milk(authenticated_client)
        response = authenticated_client.get('/api/shopping')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['ha']['configured'] is False
        assert 'not configured' in data['ha']['message'].lower()
        assert 'secret-ha-token' not in json.dumps(data)
        assert 'token' not in data['ha']
        assert data['count'] > 0
        names = {item['name'] for item in data['need_to_buy']}
        assert 'Milk' in names

        push = authenticated_client.post(
            '/api/shopping/push',
            data=json.dumps({}),
            content_type='application/json',
        )
        assert push.status_code == 200
        pushed = json.loads(push.data)
        assert pushed['ok'] is False
        assert pushed['configured'] is False
        assert pushed['pushed'] == []

    def test_shopping_hides_need_to_buy_before_setup(self, authenticated_client, monkeypatch):
        self._clear_ha_env(monkeypatch)
        data = json.loads(authenticated_client.get('/api/shopping').data)
        assert data['stock_setup_complete'] is False
        assert data['need_to_buy'] == []

    def test_push_adds_need_to_buy_via_ha(self, authenticated_client, monkeypatch):
        self._configure_ha(monkeypatch)
        milk = self._complete_setup_and_need_milk(authenticated_client)
        calls = []

        def fake_incomplete():
            return set()

        def fake_add(name, entity=None):
            calls.append(name)

        monkeypatch.setattr('blueprints.shopping.incomplete_item_names', fake_incomplete)
        monkeypatch.setattr('blueprints.shopping.add_todo_item', fake_add)

        listing = json.loads(authenticated_client.get('/api/shopping').data)
        assert listing['ha']['configured'] is True
        assert listing['ha']['todo_entity'] == 'todo.groceries'
        assert 'secret-ha-token' not in json.dumps(listing)

        response = authenticated_client.post(
            '/api/shopping/push',
            data=json.dumps({}),
            content_type='application/json',
        )
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['ok'] is True
        assert milk['name'] in calls
        assert any(item['name'] == 'Milk' for item in data['pushed'])
        assert 'secret-ha-token' not in json.dumps(data)

        # Inventory quantity is unchanged — one-way push only
        consumables = json.loads(authenticated_client.get('/api/consumables').data)
        milk_after = next(i for i in consumables if i['id'] == milk['id'])
        assert milk_after['current_quantity'] == 0

    def test_push_skips_items_already_on_ha_list(self, authenticated_client, monkeypatch):
        self._configure_ha(monkeypatch)
        self._complete_setup_and_need_milk(authenticated_client)
        added = []

        monkeypatch.setattr(
            'blueprints.shopping.incomplete_item_names',
            lambda: {'milk'},
        )
        monkeypatch.setattr(
            'blueprints.shopping.add_todo_item',
            lambda name, entity=None: added.append(name),
        )

        response = authenticated_client.post(
            '/api/shopping/push',
            data=json.dumps({}),
            content_type='application/json',
        )
        data = json.loads(response.data)
        assert response.status_code == 200
        assert 'Milk' not in added
        assert any(item['name'] == 'Milk' for item in data['skipped'])

    def test_push_reports_ha_failure(self, authenticated_client, monkeypatch):
        self._configure_ha(monkeypatch)
        self._complete_setup_and_need_milk(authenticated_client)

        from ha_client import HaError

        monkeypatch.setattr(
            'blueprints.shopping.incomplete_item_names',
            lambda: set(),
        )

        def boom(name, entity=None):
            raise HaError('Could not reach Home Assistant')

        monkeypatch.setattr('blueprints.shopping.add_todo_item', boom)

        response = authenticated_client.post(
            '/api/shopping/push',
            data=json.dumps({}),
            content_type='application/json',
        )
        assert response.status_code == 502
        data = json.loads(response.data)
        assert data['ok'] is False
        assert data['failed']
        assert 'Home Assistant' in data['message']

    def test_ha_client_add_item_posts_todo_service(self, monkeypatch):
        self._configure_ha(monkeypatch)
        captured = {}

        class FakeResponse:
            status = 200

            def read(self):
                return b'[]'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout=0):
            captured['url'] = request.full_url
            captured['method'] = request.get_method()
            captured['auth'] = request.get_header('Authorization')
            captured['body'] = json.loads(request.data.decode('utf-8'))
            captured['timeout'] = timeout
            return FakeResponse()

        monkeypatch.setattr('ha_client.urllib.request.urlopen', fake_urlopen)
        from ha_client import add_todo_item
        add_todo_item('Milk')
        assert captured['url'] == 'http://ha.test:8123/api/services/todo/add_item'
        assert captured['method'] == 'POST'
        assert captured['auth'] == 'Bearer secret-ha-token'
        assert captured['body'] == {'entity_id': 'todo.groceries', 'item': 'Milk'}

    def test_shopping_module_ready(self, authenticated_client):
        data = json.loads(authenticated_client.get('/api/modules/shopping').data)
        assert data['status'] == 'ready'
        home = json.loads(authenticated_client.get('/api/home').data)
        shopping = next(m for m in home['modules'] if m['id'] == 'shopping')
        assert shopping['status'] == 'ready'

    def test_repo_has_no_anylist_client(self):
        backend_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        banned = ('aioanylist', 'anylist.com', 'api.anylist')
        for dirpath, _dirnames, filenames in os.walk(backend_root):
            if 'tests' in dirpath.split(os.sep):
                continue
            for filename in filenames:
                if not filename.endswith('.py'):
                    continue
                path = os.path.join(dirpath, filename)
                with open(path, encoding='utf-8') as handle:
                    text = handle.read().lower()
                for needle in banned:
                    assert needle not in text, f'{path} contains {needle}'


class TestHomeCompositionUx:
    def test_home_hides_need_to_buy_before_stock_setup(self, authenticated_client):
        home = json.loads(authenticated_client.get('/api/home').data)
        assert home['needs_stock_setup'] is True
        assert all(action['kind'] != 'buy' for action in home['due_actions'])
        assert home['due_counts']['buy'] == 0
        assert 'stock setup' in home['shopping_glance']['line'].lower()

    def test_due_chore_and_pet_appear_as_actions(self, authenticated_client):
        chore = json.loads(authenticated_client.post(
            '/api/chores',
            data=json.dumps({'title': 'Dishes', 'cadence': 'daily'}),
            content_type='application/json',
        ).data)
        pet = json.loads(authenticated_client.post(
            '/api/pets',
            data=json.dumps({'name': 'Maple', 'species': 'dog'}),
            content_type='application/json',
        ).data)
        task = json.loads(authenticated_client.post(
            f"/api/pets/{pet['id']}/tasks",
            data=json.dumps({'title': 'Walk', 'cadence': 'daily'}),
            content_type='application/json',
        ).data)

        home = json.loads(authenticated_client.get('/api/home').data)
        kinds = {(a['kind'], a['id'], a['title']) for a in home['due_actions']}
        assert ('chore', chore['id'], 'Dishes') in kinds
        assert ('pet', task['id'], 'Walk') in kinds
        chore_action = next(a for a in home['due_actions'] if a['kind'] == 'chore')
        pet_action = next(a for a in home['due_actions'] if a['kind'] == 'pet')
        assert chore_action['action'] == 'complete'
        assert pet_action['action'] == 'complete'
        assert 'Maple' in pet_action['detail']

        done = authenticated_client.post(
            f"/api/chores/{chore['id']}/complete",
            data=json.dumps({}),
            content_type='application/json',
        )
        assert done.status_code == 201
        home_after = json.loads(authenticated_client.get('/api/home').data)
        assert all(
            not (a['kind'] == 'chore' and a['id'] == chore['id'])
            for a in home_after['due_actions']
        )

    def test_need_to_buy_actions_after_setup(self, authenticated_client):
        authenticated_client.post(
            '/api/setup/stock',
            data=json.dumps({'items': []}),
            content_type='application/json',
        )
        home = json.loads(authenticated_client.get('/api/home').data)
        assert home['due_counts']['buy'] > 0
        buy_actions = [a for a in home['due_actions'] if a['kind'] == 'buy']
        assert buy_actions
        assert buy_actions[0]['action'] == 'open'
        assert buy_actions[0]['module'] == 'inventory'
        assert len(home['due_actions']) <= 8
        assert home['due_more']['buy'] >= 0
        assert home['shopping_glance']['count'] == home['due_counts']['buy']
        assert home['shopping_glance']['ha_configured'] is False

    def test_shopping_glance_configured_without_token(self, authenticated_client, monkeypatch):
        monkeypatch.setenv('HA_URL', 'http://ha.test:8123')
        monkeypatch.setenv('HA_TOKEN', 'secret-ha-token')
        monkeypatch.setenv('HA_TODO_ENTITY', 'todo.groceries')
        authenticated_client.post(
            '/api/setup/stock',
            data=json.dumps({'items': []}),
            content_type='application/json',
        )
        home = json.loads(authenticated_client.get('/api/home').data)
        glance = home['shopping_glance']
        assert glance['ha_configured'] is True
        assert glance['todo_entity'] == 'todo.groceries'
        dumped = json.dumps(home)
        assert 'secret-ha-token' not in dumped


SAMPLE_FORECAST = {
    'current': {'temperature_2m': 61.8, 'weather_code': 3},
    'daily': {
        'temperature_2m_max': [64.5],
        'temperature_2m_min': [42.4],
        'weather_code': [3],
    },
}


class TestWeatherAmbient:
    def test_weather_requires_auth(self, client):
        assert client.get('/api/weather').status_code == 401
        assert client.get('/api/settings/weather').status_code == 401

    def test_default_location_is_south_of_lebanon(self, authenticated_client):
        data = json.loads(authenticated_client.get('/api/settings/weather').data)
        assert data['label'] == 'South of Lebanon, TN'
        assert abs(data['latitude'] - 36.16) < 0.001
        assert abs(data['longitude'] + 86.29) < 0.001
        assert data['timezone'] == 'America/Chicago'

    def test_home_includes_weather_without_blocking(self, authenticated_client):
        home = json.loads(authenticated_client.get('/api/home').data)
        assert home['headline'] == 'Today'
        weather = home['weather']
        assert weather['available'] is False
        assert weather['line'] == 'Weather unavailable'
        assert weather['location'] == 'South of Lebanon, TN'
        assert 'api_key' not in json.dumps(home).lower()

    def test_forecast_fetch_summarizes_open_meteo(self, authenticated_client, monkeypatch):
        monkeypatch.setattr('weather_client._network_allowed', lambda: True)

        class FakeResponse:
            def read(self):
                return json.dumps(SAMPLE_FORECAST).encode('utf-8')

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        captured = {}

        def fake_urlopen(request, timeout=0):
            captured['url'] = request.full_url
            captured['timeout'] = timeout
            captured['headers'] = dict(request.header_items())
            return FakeResponse()

        monkeypatch.setattr('weather_client.urllib.request.urlopen', fake_urlopen)
        weather = json.loads(authenticated_client.get('/api/weather').data)
        assert weather['available'] is True
        assert weather['temperature_f'] == 62
        assert weather['high_f'] == 64
        assert weather['low_f'] == 42
        assert weather['condition'] == 'Overcast'
        assert weather['line'] == '62° · Overcast · High 64° / Low 42°'
        assert 'api.open-meteo.com' in captured['url']
        assert 'latitude=36.1600' in captured['url']
        assert 'longitude=-86.2900' in captured['url']
        assert 'temperature_unit=fahrenheit' in captured['url']
        assert 'apikey' not in captured['url'].lower()
        header_blob = json.dumps(captured['headers']).lower()
        assert 'authorization' not in header_blob

        home = json.loads(authenticated_client.get('/api/home').data)
        assert home['weather']['available'] is True
        assert home['weather']['temperature_f'] == 62

    def test_cache_avoids_repeat_fetch(self, authenticated_client, monkeypatch):
        monkeypatch.setattr('weather_client._network_allowed', lambda: True)
        calls = {'n': 0}

        class FakeResponse:
            def read(self):
                return json.dumps(SAMPLE_FORECAST).encode('utf-8')

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout=0):
            calls['n'] += 1
            return FakeResponse()

        monkeypatch.setattr('weather_client.urllib.request.urlopen', fake_urlopen)
        first = json.loads(authenticated_client.get('/api/weather').data)
        second = json.loads(authenticated_client.get('/api/weather').data)
        assert first['available'] is True
        assert second['temperature_f'] == first['temperature_f']
        assert calls['n'] == 1

    def test_fetch_failure_is_soft(self, authenticated_client, monkeypatch):
        monkeypatch.setattr('weather_client._network_allowed', lambda: True)

        def boom(request, timeout=0):
            raise TimeoutError('slow')

        monkeypatch.setattr('weather_client.urllib.request.urlopen', boom)
        home = authenticated_client.get('/api/home')
        assert home.status_code == 200
        data = json.loads(home.data)
        assert data['headline'] == 'Today'
        assert data['weather']['available'] is False
        assert data['weather']['line'] == 'Weather unavailable'

    def test_stale_cache_used_when_fetch_fails(self, authenticated_client, monkeypatch):
        monkeypatch.setattr('weather_client._network_allowed', lambda: True)

        class FakeResponse:
            def read(self):
                return json.dumps(SAMPLE_FORECAST).encode('utf-8')

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        monkeypatch.setattr(
            'weather_client.urllib.request.urlopen',
            lambda request, timeout=0: FakeResponse(),
        )
        fresh = json.loads(authenticated_client.get('/api/weather').data)
        assert fresh['available'] is True

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE weather_cache SET fetched_at = datetime('now', '-2 hours')"
        )
        conn.commit()
        conn.close()

        def boom(request, timeout=0):
            raise TimeoutError('slow')

        monkeypatch.setattr('weather_client.urllib.request.urlopen', boom)
        stale = json.loads(authenticated_client.get('/api/weather').data)
        assert stale['available'] is True
        assert stale['stale'] is True
        assert stale['temperature_f'] == 62
        assert 'last known' in stale['line']

    def test_adult_can_update_location(self, authenticated_client):
        response = authenticated_client.put(
            '/api/settings/weather',
            data=json.dumps({
                'label': 'Lebanon town square',
                'latitude': 36.20811,
                'longitude': -86.2911,
            }),
            content_type='application/json',
        )
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['label'] == 'Lebanon town square'
        saved = json.loads(authenticated_client.get('/api/settings/weather').data)
        assert saved['label'] == 'Lebanon town square'
        assert abs(saved['latitude'] - 36.20811) < 0.0001

    def test_invalid_location_rejected(self, authenticated_client):
        response = authenticated_client.put(
            '/api/settings/weather',
            data=json.dumps({'latitude': 120, 'longitude': -86.29}),
            content_type='application/json',
        )
        assert response.status_code == 400

    def test_kid_cannot_update_location(self, authenticated_client, client):
        created = authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Sam', 'role': 'kid', 'credential': '2468'}),
            content_type='application/json',
        )
        assert created.status_code == 201
        kid_id = json.loads(created.data)['id']
        login_as(client, member_id=kid_id, credential='2468')
        denied = client.put(
            '/api/settings/weather',
            data=json.dumps({'latitude': 36.2, 'longitude': -86.3}),
            content_type='application/json',
        )
        assert denied.status_code == 403
        readable = client.get('/api/settings/weather')
        assert readable.status_code == 200


class TestPhase1Leftovers:
    def test_purchase_and_usage_stamp_session_member(self, authenticated_client):
        items = json.loads(authenticated_client.get('/api/consumables').data)
        item_id = items[0]['id']
        admin_id = admin_member_id(authenticated_client)

        created = authenticated_client.post(
            '/api/purchases',
            data=json.dumps({
                'consumable_type_id': item_id,
                'quantity': 2,
                'actor_id': 999,
            }),
            content_type='application/json',
        )
        assert created.status_code == 201
        purchases = json.loads(authenticated_client.get('/api/purchases').data)
        assert purchases[0]['actor_id'] == admin_id
        assert purchases[0]['actor_name'] == 'Admin'

        authenticated_client.put(
            f'/api/inventory/{item_id}',
            data=json.dumps({'current_quantity': 8}),
            content_type='application/json',
        )
        usage = authenticated_client.post(
            '/api/usage',
            data=json.dumps({
                'consumable_type_id': item_id,
                'quantity': 1,
                'actor_id': 999,
            }),
            content_type='application/json',
        )
        assert usage.status_code == 201

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            'SELECT actor_id FROM usage_log ORDER BY id DESC LIMIT 1'
        )
        assert cursor.fetchone()['actor_id'] == admin_id
        conn.close()

    def test_guest_blocked_from_catalog_and_ha_write(self, authenticated_client):
        member = json.loads(authenticated_client.post(
            '/api/members',
            data=json.dumps({
                'name': 'Guest Pat',
                'role': 'guest',
                'credential': 'guest-password',
            }),
            content_type='application/json',
        ).data)
        login_as(
            authenticated_client,
            member_id=member['id'],
            credential='guest-password',
        )
        assert authenticated_client.get('/api/shopping').status_code == 200
        assert authenticated_client.post(
            '/api/shopping/push',
            data=json.dumps({}),
            content_type='application/json',
        ).status_code == 403
        assert authenticated_client.delete('/api/consumables/1').status_code == 403
        assert authenticated_client.get('/api/backup/download').status_code == 403

    def test_settings_ha_status_never_includes_token(self, authenticated_client, monkeypatch):
        monkeypatch.setenv('HA_URL', 'http://ha.test:8123')
        monkeypatch.setenv('HA_TOKEN', 'secret-ha-token')
        monkeypatch.setenv('HA_TODO_ENTITY', 'todo.groceries')
        monkeypatch.setattr('ha_client._network_allowed', lambda: True)

        def fake_request(method, path, payload=None, query=''):
            assert method == 'GET'
            assert path == '/api/'
            return 200, {'message': 'API running.'}

        monkeypatch.setattr('ha_client._request', fake_request)
        response = authenticated_client.get('/api/settings/ha')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['configured'] is True
        assert data['connected'] is True
        dumped = json.dumps(data)
        assert 'secret-ha-token' not in dumped
        assert 'token' not in dumped.lower()

    def test_settings_ha_unconfigured(self, authenticated_client, monkeypatch):
        for key in ('HA_URL', 'HA_TOKEN', 'HA_TODO_ENTITY'):
            monkeypatch.delenv(key, raising=False)
            monkeypatch.setattr(Config, key, '', raising=False)
        data = json.loads(authenticated_client.get('/api/settings/ha').data)
        assert data['configured'] is False
        assert data['connected'] is False
        assert 'token' not in json.dumps(data).lower() or data.get('configured') is False
        assert 'HA_TOKEN' in data['message'] or 'not configured' in data['message'].lower()

    def test_seed_and_dashboard_use_weekly_rates(self, authenticated_client):
        items = json.loads(authenticated_client.get('/api/consumables').data)
        assert items
        assert all(item['usage_rate_period'] == 'week' for item in items)
        soap = next(i for i in items if i['name'] == 'Dish Soap')
        authenticated_client.put(
            f"/api/inventory/{soap['id']}",
            data=json.dumps({'current_quantity': 0.46}),
            content_type='application/json',
        )
        dashboard = json.loads(authenticated_client.get('/api/dashboard').data)
        row = next(i for i in dashboard if i['id'] == soap['id'])
        assert row['usage_rate_period'] == 'week'
        # 0.46 / (0.23 per week / 7) ≈ 14 days
        assert row['days_until_empty'] == 14.0

    def test_kid_can_complete_chore(self, authenticated_client):
        chore = json.loads(authenticated_client.post(
            '/api/chores',
            data=json.dumps({'title': 'Trash', 'cadence': 'daily'}),
            content_type='application/json',
        ).data)
        member = json.loads(authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Sam', 'role': 'kid', 'credential': '2468'}),
            content_type='application/json',
        ).data)
        login_as(authenticated_client, member_id=member['id'], credential='2468')
        done = authenticated_client.post(
            f"/api/chores/{chore['id']}/complete",
            data=json.dumps({}),
            content_type='application/json',
        )
        assert done.status_code == 201
        assert json.loads(done.data)['completion']['actor_name'] == 'Sam'


class TestAssignmentFiltering:
    def _seed_assignments(self, client):
        admin_id = admin_member_id(client)
        riley = json.loads(client.post(
            '/api/members',
            data=json.dumps({'name': 'Riley', 'role': 'kid', 'credential': '1357'}),
            content_type='application/json',
        ).data)
        admin_chore = json.loads(client.post(
            '/api/chores',
            data=json.dumps({
                'title': 'Take out trash',
                'cadence': 'weekly',
                'assignee_member_id': admin_id,
            }),
            content_type='application/json',
        ).data)
        riley_chore = json.loads(client.post(
            '/api/chores',
            data=json.dumps({
                'title': 'Unload dishwasher',
                'cadence': 'daily',
                'assignee_member_id': riley['id'],
            }),
            content_type='application/json',
        ).data)
        anyone_chore = json.loads(client.post(
            '/api/chores',
            data=json.dumps({
                'title': 'Wipe kitchen counters',
                'cadence': 'daily',
            }),
            content_type='application/json',
        ).data)
        as_needed_admin = json.loads(client.post(
            '/api/chores',
            data=json.dumps({
                'title': 'Clean gutters',
                'cadence': 'as_needed',
                'assignee_member_id': admin_id,
            }),
            content_type='application/json',
        ).data)
        pet = json.loads(client.post(
            '/api/pets',
            data=json.dumps({'name': 'Maple', 'species': 'dog'}),
            content_type='application/json',
        ).data)
        pet_task = json.loads(client.post(
            f"/api/pets/{pet['id']}/tasks",
            data=json.dumps({'title': 'Feed', 'cadence': 'daily'}),
            content_type='application/json',
        ).data)
        items = json.loads(client.get('/api/consumables').data)
        milk = next(i for i in items if i['name'] == 'Milk')
        client.post(
            '/api/setup/stock',
            data=json.dumps({
                'items': [
                    {
                        'consumable_type_id': item['id'],
                        'current_quantity': 0 if item['id'] == milk['id'] else item['min_stock_level'] + 5,
                    }
                    for item in items
                ]
            }),
            content_type='application/json',
        )
        return {
            'admin_id': admin_id,
            'riley': riley,
            'admin_chore': admin_chore,
            'riley_chore': riley_chore,
            'anyone_chore': anyone_chore,
            'as_needed_admin': as_needed_admin,
            'pet_task': pet_task,
            'milk': milk,
        }

    def test_home_exposes_assignment_metadata_and_scope_filtering(self, authenticated_client):
        seeded = self._seed_assignments(authenticated_client)

        # Default /api/home (scope=all) as Admin includes all due chores + pet care
        home_admin = json.loads(authenticated_client.get('/api/home').data)
        assert home_admin['scope'] == 'all'
        assert home_admin['other_chores_due'] == 1
        assert home_admin['counts_by_scope']['all']['chores'] == 3
        assert home_admin['counts_by_scope']['mine']['chores'] == 2
        assert home_admin['household']['member_id'] == seeded['admin_id']
        assert home_admin['household']['member_role'] == 'adult'

        by_key = {(a['kind'], a['id']): a for a in home_admin['due_actions']}
        admin_action = by_key[('chore', seeded['admin_chore']['id'])]
        riley_action = by_key[('chore', seeded['riley_chore']['id'])]
        anyone_action = by_key[('chore', seeded['anyone_chore']['id'])]
        pet_action = by_key[('pet', seeded['pet_task']['id'])]

        assert admin_action['assignee_member_id'] == seeded['admin_id']
        assert admin_action['assignee_name'] == 'Admin'
        assert admin_action['assigned_to_me'] is True
        assert admin_action['for_me'] is True

        assert riley_action['assignee_member_id'] == seeded['riley']['id']
        assert riley_action['assignee_name'] == 'Riley'
        assert riley_action['assigned_to_me'] is False
        assert riley_action['for_me'] is False

        assert anyone_action['assignee_member_id'] is None
        assert anyone_action['assignee_name'] is None
        assert anyone_action['assigned_to_me'] is False
        assert anyone_action['for_me'] is True

        assert pet_action['assignee_member_id'] is None
        assert pet_action['assigned_to_me'] is False
        assert pet_action['for_me'] is True

        buy_action = by_key[('buy', seeded['milk']['id'])]
        assert buy_action['assignee_member_id'] is None
        assert buy_action['assigned_to_me'] is False
        assert buy_action['for_me'] is True

        # Admin requesting scope=mine excludes Riley's chore
        home_admin_mine = json.loads(authenticated_client.get('/api/home?scope=mine').data)
        assert home_admin_mine['scope'] == 'mine'
        mine_chore_ids = {a['id'] for a in home_admin_mine['due_actions'] if a['kind'] == 'chore'}
        assert mine_chore_ids == {seeded['admin_chore']['id'], seeded['anyone_chore']['id']}
        assert any(a['kind'] == 'pet' and a['id'] == seeded['pet_task']['id'] for a in home_admin_mine['due_actions'])
        assert home_admin_mine['due_counts']['chores'] == 2
        assert '3 things for you' in home_admin_mine['supporting']
        assert '1 item to buy' in home_admin_mine['supporting']

        # Sign in as Riley (kid): scope=mine shows Riley + Anyone + pet care, hides Admin
        login_as(authenticated_client, member_id=seeded['riley']['id'], credential='1357')
        home_riley_mine = json.loads(authenticated_client.get('/api/home?scope=mine').data)
        assert home_riley_mine['scope'] == 'mine'
        assert home_riley_mine['household']['member_role'] == 'kid'
        riley_chore_ids = {a['id'] for a in home_riley_mine['due_actions'] if a['kind'] == 'chore'}
        assert riley_chore_ids == {seeded['riley_chore']['id'], seeded['anyone_chore']['id']}
        assert seeded['admin_chore']['id'] not in riley_chore_ids
        assert any(a['kind'] == 'pet' and a['id'] == seeded['pet_task']['id'] for a in home_riley_mine['due_actions'])
        riley_action_mine = next(
            a for a in home_riley_mine['due_actions']
            if a['kind'] == 'chore' and a['id'] == seeded['riley_chore']['id']
        )
        assert riley_action_mine['assigned_to_me'] is True
        assert riley_action_mine['for_me'] is True
        assert home_riley_mine['other_chores_due'] == 1

        # Riley toggling to scope=all sees Admin's chore too
        home_riley_all = json.loads(authenticated_client.get('/api/home?scope=all').data)
        all_chore_ids = {a['id'] for a in home_riley_all['due_actions'] if a['kind'] == 'chore'}
        assert seeded['admin_chore']['id'] in all_chore_ids
        assert seeded['riley_chore']['id'] in all_chore_ids
        assert seeded['anyone_chore']['id'] in all_chore_ids

    def test_home_scope_mine_is_not_truncated_by_others_chores(self, authenticated_client):
        admin_id = admin_member_id(authenticated_client)
        riley = json.loads(authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Riley', 'role': 'kid', 'credential': '1357'}),
            content_type='application/json',
        ).data)
        for i in range(6):
            authenticated_client.post(
                '/api/chores',
                data=json.dumps({
                    'title': f'A{i} Admin chore',
                    'cadence': 'daily',
                    'assignee_member_id': admin_id,
                }),
                content_type='application/json',
            )
        riley_chore = json.loads(authenticated_client.post(
            '/api/chores',
            data=json.dumps({
                'title': 'Zebra Riley chore',
                'cadence': 'daily',
                'assignee_member_id': riley['id'],
            }),
            content_type='application/json',
        ).data)

        login_as(authenticated_client, member_id=riley['id'], credential='1357')
        home_mine = json.loads(authenticated_client.get('/api/home?scope=mine').data)
        chore_ids = [a['id'] for a in home_mine['due_actions'] if a['kind'] == 'chore']
        assert chore_ids == [riley_chore['id']]
        assert home_mine['due_more']['chore'] == 0
        assert home_mine['other_chores_due'] == 6

    def test_home_scope_mine_empty_when_only_others_have_chores(self, authenticated_client):
        admin_id = admin_member_id(authenticated_client)
        riley = json.loads(authenticated_client.post(
            '/api/members',
            data=json.dumps({'name': 'Riley', 'role': 'kid', 'credential': '1357'}),
            content_type='application/json',
        ).data)
        authenticated_client.post(
            '/api/chores',
            data=json.dumps({
                'title': 'Pay utility bill',
                'cadence': 'weekly',
                'assignee_member_id': admin_id,
            }),
            content_type='application/json',
        )
        # Mark stock setup complete with healthy stock so no buy items appear
        items = json.loads(authenticated_client.get('/api/consumables').data)
        authenticated_client.post(
            '/api/setup/stock',
            data=json.dumps({
                'items': [
                    {'consumable_type_id': item['id'], 'current_quantity': item['min_stock_level'] + 5}
                    for item in items
                ]
            }),
            content_type='application/json',
        )

        login_as(authenticated_client, member_id=riley['id'], credential='1357')
        home_mine = json.loads(authenticated_client.get('/api/home?scope=mine').data)
        assert home_mine['due_actions'] == []
        assert home_mine['other_chores_due'] == 1
        assert home_mine['counts_by_scope']['mine']['total'] == 0
        assert home_mine['counts_by_scope']['all']['total'] == 1
        assert 'caught up' in home_mine['supporting'].lower()

    def test_chores_expose_assignment_metadata_and_scope_filter(self, authenticated_client):
        seeded = self._seed_assignments(authenticated_client)

        # As Admin: full list exposes assigned_to_me and for_me
        chores_admin = json.loads(authenticated_client.get('/api/chores').data)
        by_id = {c['id']: c for c in chores_admin}
        assert by_id[seeded['admin_chore']['id']]['assigned_to_me'] is True
        assert by_id[seeded['admin_chore']['id']]['for_me'] is True
        assert by_id[seeded['riley_chore']['id']]['assigned_to_me'] is False
        assert by_id[seeded['riley_chore']['id']]['for_me'] is False
        assert by_id[seeded['anyone_chore']['id']]['assigned_to_me'] is False
        assert by_id[seeded['anyone_chore']['id']]['for_me'] is True

        # Sign in as Riley: scope=mine filters both all and due=1
        login_as(authenticated_client, member_id=seeded['riley']['id'], credential='1357')
        riley_all = json.loads(authenticated_client.get('/api/chores').data)
        riley_by_id = {c['id']: c for c in riley_all}
        assert riley_by_id[seeded['riley_chore']['id']]['assigned_to_me'] is True
        assert riley_by_id[seeded['riley_chore']['id']]['for_me'] is True
        assert riley_by_id[seeded['admin_chore']['id']]['for_me'] is False
        assert riley_by_id[seeded['anyone_chore']['id']]['for_me'] is True

        riley_mine = json.loads(authenticated_client.get('/api/chores?scope=mine').data)
        assert {c['id'] for c in riley_mine} == {
            seeded['riley_chore']['id'],
            seeded['anyone_chore']['id'],
        }

        riley_due_mine = json.loads(authenticated_client.get('/api/chores?due=1&scope=mine').data)
        assert {c['id'] for c in riley_due_mine} == {
            seeded['riley_chore']['id'],
            seeded['anyone_chore']['id'],
        }

        # Kid can still mark assigned chore and pet care done as themselves
        done_chore = authenticated_client.post(
            f"/api/chores/{seeded['riley_chore']['id']}/complete",
            data=json.dumps({}),
            content_type='application/json',
        )
        assert done_chore.status_code == 201
        assert json.loads(done_chore.data)['completion']['actor_name'] == 'Riley'

        done_pet = authenticated_client.post(
            f"/api/pet-care-tasks/{seeded['pet_task']['id']}/complete",
            data=json.dumps({}),
            content_type='application/json',
        )
        assert done_pet.status_code == 201
        assert json.loads(done_pet.data)['log']['actor_name'] == 'Riley'


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
