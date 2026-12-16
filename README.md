# Home Inventory Manager

A simple Docker-based application for tracking household consumables and knowing when to restock.

## Features

- Dashboard showing items that need to be purchased
- Track consumables across categories: Household, Food & Pantry, Personal Care
- Log purchases and automatically update inventory
- **Log usage** (“Used”) to decrement stock — keeps days-left honest (stock truth model B)
- First-run stock setup so seed zeros do not flood Need-to-Buy
- Usage rate estimation based on a family of 5 (2 adults, 3 young children)
- Editable usage rates per item
- Simple password protection

## Quick Start

1. **Create a `.env` file (required):**

```bash
cp .env.example .env
```

Edit `.env` and set your values:
```env
SECRET_KEY=your-long-random-secret-key
APP_PASSWORD=your-secure-password-min-8-chars
```

Generate a secure secret key:
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

2. **Build and run with Docker Compose:**

```bash
docker-compose up -d
```

3. **Access the application:**

Open http://localhost:828 in your browser and log in with your `APP_PASSWORD`.

## Configuration

Environment variables (set in `.env` file):

| Variable | Required | Description |
|----------|----------|-------------|
| `SECRET_KEY` | Yes | Secret key for session encryption |
| `APP_PASSWORD` | Yes | Application password (min 8 characters) |
| `DATABASE_PATH` | No | Database file path (default: /app/data/inventory.db) |
| `APP_ENVIRONMENT` | No | Environment indicator: `dev`, `beta`, `staging`, or `production` (default) |

## Pre-configured Items

The app comes with common household items pre-configured with estimated usage rates for a family of 5:

**Household:** Toilet Paper, Paper Towels, Dish Soap, Laundry Detergent, Trash Bags, Diapers, Baby Wipes, etc.

**Food & Pantry:** Milk, Bread, Eggs, Butter, Cereal, Juice Boxes, Snacks, etc.

**Personal Care:** Toothpaste, Shampoo, Body Wash, Hand Soap, Lotion, Sunscreen, Band-Aids, etc.

## Usage

1. **First login** - Set current quantities for seeded items (or mark all empty). Until this is done, Need-to-Buy stays quiet.
2. **Dashboard** - See what needs to be purchased and items running low
3. **Inventory** - View stock; tap **Used** when you open/consume an item
4. **Purchases** - Log new purchases to increase inventory
5. **Manage Items** - Add/edit/delete consumable types and adjust usage rates

### Stock truth model

Quantity changes only when you **purchase**, **log usage**, or **edit stock** manually. “Days left” is an estimate from current quantity ÷ usage rate — it stays useful when usage is logged. Background time decay is intentionally not used.

## Data Storage

All data is stored in a SQLite database at `./data/inventory.db`. This directory is mounted directly into the container, so your data persists on your local filesystem.

The Docker image runs **one Gunicorn worker** (with threads) so SQLite is not shared across processes.

**Backup:** Simply copy the database file:
```bash
cp ./data/inventory.db ./backup.db
```

**Restore:** Replace the database file, then **restart the container** so the app reopens SQLite cleanly:
```bash
cp ./backup.db ./data/inventory.db
docker compose restart
```

If you restore via Settings → Restore in the UI, restart afterward the same way.

### Migrating from Named Volume

If you previously used the named volume (`inventory-data`), export your data before updating:
```bash
docker cp home-inventory:/app/data/inventory.db ./data/inventory.db
```

## Development

Run locally without Docker:

```bash
cd backend
pip install -r requirements.txt

# Set required environment variables
export SECRET_KEY="dev-secret-key-change-in-prod"
export APP_PASSWORD="devpassword"

python app.py
```
