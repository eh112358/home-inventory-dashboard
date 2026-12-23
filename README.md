# Family Home Dashboard

Self-hosted LAN family dashboard (Flask / SQLite / vanilla JS). Inventory, Chores, and Animals are live modules; Shopping (AnyList via Home Assistant) is next.

## Features

- **Home** composition — calm “what needs a human today” glance (Need-to-Buy, chores due, pet care due)
- **Inventory module** — Need-to-Buy, stock, purchases, manage items
- **Chores** — create, assign, complete with cadence (daily / weekly / as needed)
- **Animals** — pets, care routines, who-did-it logs
- Log purchases and automatically update inventory
- **Log usage** (“Used”) to decrement stock — keeps days-left honest (stock truth model B)
- First-run stock setup so seed zeros do not flood Need-to-Buy
- Versioned SQLite migrations + household foundations (`members`, chores/pets/shopping tables)
- Module stub for Shopping (AnyList via HA later)
- **Named household logins** — each person signs in with a PIN or password; chores and pet care stamp the signed-in member
- Usage rate estimation based on a family of 5 (2 adults, 3 young children)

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

`APP_PASSWORD` is optional after the first start. If Admin has no login yet, that value is hashed onto Admin so you can sign in as Admin with the password you already use. New installs without `APP_PASSWORD` ask you to set Admin’s PIN or password on first visit.

Generate a secure secret key:
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

2. **Build and run with Docker Compose:**

```bash
docker-compose up -d
```

3. **Access the application:**

Open http://localhost:828 in your browser, pick your name, and sign in with your PIN or password.

## Configuration

Environment variables (set in `.env` file):

| Variable | Required | Description |
|----------|----------|-------------|
| `SECRET_KEY` | Yes | Secret key for session encryption |
| `APP_PASSWORD` | No | Bootstrap password hashed onto Admin if they have no login yet (min 8 characters) |
| `DATABASE_PATH` | No | Database file path (default: /app/data/inventory.db) |
| `APP_ENVIRONMENT` | No | Environment indicator: `dev`, `beta`, `staging`, or `production` (default) |

## Pre-configured Items

The app comes with common household items pre-configured with estimated usage rates for a family of 5:

**Household:** Toilet Paper, Paper Towels, Dish Soap, Laundry Detergent, Trash Bags, Diapers, Baby Wipes, etc.

**Food & Pantry:** Milk, Bread, Eggs, Butter, Cereal, Juice Boxes, Snacks, etc.

**Personal Care:** Toothpaste, Shampoo, Body Wash, Hand Soap, Lotion, Sunscreen, Band-Aids, etc.

## Usage

1. **First login** — Sign in as Admin (bootstrapped from `APP_PASSWORD`, or set on first visit). Add the rest of the household with a PIN or password.
2. **Home** — See today’s callouts (Need-to-Buy, chores due, pet care due)
3. **Inventory → Need to buy** — Items below min stock and low-stock warnings
4. **Inventory → Stock** — View quantities; tap **Used** when you open/consume an item
5. **Inventory → Purchases** — Log purchases to increase inventory
6. **Inventory → Manage** — Add/edit/delete consumable types and adjust usage rates
7. **Chores** — Create chores, assign them, mark done (recorded as the signed-in person)
8. **Animals** — Add pets, schedule care routines, log care as the signed-in person

Kids and guests can use chores, animals, inventory, and shopping. Backup/restore and household login management stay with adults.

Module routes: `/`, `/inventory`, `/inventory/stock`, `/shopping`, `/chores`, `/pets`.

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

### Migrating from the shared password

Existing databases keep the seeded **Admin** adult. On upgrade, if Admin has no credential yet and `APP_PASSWORD` is set, that password is hashed onto Admin. Sign in as Admin, then add named household members.

## Project layout

```
backend/
  app.py                 # App shell + SPA routes
  blueprints/            # auth, inventory, home, modules, chores, pets
  cadence.py             # daily/weekly/as-needed due helpers
  credentials.py         # PIN / password hashing
  migrations/versions/   # Numbered schema migrations
  database.py            # Connections + seed (separate from migrate)
  common.py              # Shared auth/validation helpers
frontend/                # Vanilla SPA (home + modules)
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

Sign in as **Admin** with `devpassword`, then add other household members.

Tests:

```bash
cd backend && python -m pytest tests/ -v
```
