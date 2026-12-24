# Family Home Dashboard

Self-hosted LAN family dashboard (Flask / SQLite / vanilla JS). Inventory, Shopping, Chores, and Animals are live modules. Shopping pushes Need-to-Buy one way to AnyList through Home Assistant. Home shows ambient weather from Open-Meteo.

## Features

- **Home** composition — one calm “Today” surface: due chores and pet care you can mark done, Need-to-Buy actions, a Shopping / AnyList glance, and ambient weather (conditions plus high/low)
- **Weather** — Open-Meteo, no API key. Default location is south of Lebanon, Tennessee. Adults can change latitude and longitude in Settings. If the forecast cannot be fetched, Home still loads.
- **Inventory module** — Need-to-Buy, stock (including add/edit items), and purchases
- **Shopping** — Need-to-Buy list with a one-way push to AnyList through Home Assistant
- **Chores** — create, assign, complete with cadence (daily / weekly / as needed)
- **Animals** — pets, care routines, who-did-it logs
- Log purchases and automatically update inventory
- **Log usage** (“Used”) to decrement stock — keeps days-left honest (stock truth model B)
- First-run stock setup so seed zeros do not flood Need-to-Buy
- Versioned SQLite migrations + household foundations (`members`, chores/pets/shopping tables)
- **Named household logins** — each person signs in with a PIN or password; chores, pet care, purchases, and usage stamp the signed-in member
- Voice and aisle UX stay in AnyList; this app never talks to AnyList’s cloud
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
| `HA_URL` | No | Home Assistant base URL, e.g. `http://192.168.1.10:8123` |
| `HA_TOKEN` | No | Home Assistant long-lived access token (env only; never shown in the UI) |
| `HA_TODO_ENTITY` | No | AnyList shopping-list entity in HA, e.g. `todo.groceries` |

## Pre-configured Items

The app comes with common household items pre-configured with estimated usage rates for a family of 5:

**Household:** Toilet Paper, Paper Towels, Dish Soap, Laundry Detergent, Trash Bags, Diapers, Baby Wipes, etc.

**Food & Pantry:** Milk, Bread, Eggs, Butter, Cereal, Juice Boxes, Snacks, etc.

**Personal Care:** Toothpaste, Shampoo, Body Wash, Hand Soap, Lotion, Sunscreen, Band-Aids, etc.

## Usage

1. **First login** — Sign in as Admin (bootstrapped from `APP_PASSWORD`, or set on first visit). Add the rest of the household with a PIN or password.
2. **Home** — See what needs a person today (chores, pet care, Need-to-Buy), the shopping glance, and local weather
3. **Inventory → Need to buy** — Items below min stock and low-stock warnings
4. **Inventory → Stock** — View quantities; tap **Used** when you open/consume an item. Adults add or edit items here; usage rates are per week.
5. **Inventory → Purchases** — Adults log purchases to increase inventory
6. **Shopping** — See Need-to-Buy. Adults can push those names to AnyList when Home Assistant is configured
7. **Chores** — Create chores, assign them, mark done (recorded as the signed-in person)
8. **Animals** — Add pets, schedule care routines, log care as the signed-in person
9. **Settings** — Shows whether Home Assistant is connected. The token is never displayed. Adults can change the weather place.

Kids and guests can use chores, animals, shopping Need-to-Buy, and inventory stock/usage. Catalog edits, purchase logging, AnyList push, backup/restore, and household login management stay with adults.

Module routes: `/`, `/inventory`, `/inventory/stock`, `/shopping`, `/chores`, `/pets`.

### Shopping and AnyList via Home Assistant

This app does **not** include an AnyList client or scraper. Home Assistant’s official AnyList integration owns the AnyList account. The family app only calls Home Assistant:

**Need-to-Buy → Home Assistant `todo.add_item` → AnyList shopping list**

Voice stays first-party AnyList (Alexa or Siri). Checking items off at the store stays in AnyList. Inventory quantities stay in this app — there is no reverse sync from AnyList.

#### Map an AnyList list to `HA_TODO_ENTITY`

1. In Home Assistant, add the **AnyList** integration (Settings → Devices & services → Add integration → AnyList) with the AnyList account email and password.
2. Wait until AnyList shopping lists appear as to-do entities. Each AnyList shopping list becomes one `todo.*` entity. The entity state is the number of incomplete items.
3. Find the entity ID for the list the household uses at the store:
   - Settings → Devices & services → **Entities**, filter `todo.`
   - Open the AnyList list (friendly name is often the AnyList list name, such as Groceries)
   - Copy the **Entity ID**, for example `todo.groceries`
4. Create a long-lived access token: click the HA user profile → **Security** → **Long-lived access tokens**.
5. Put these in `.env` (or Docker env) and restart the app:

```env
HA_URL=http://192.168.1.10:8123
HA_TOKEN=your-long-lived-token
HA_TODO_ENTITY=todo.groceries
```

Use the LAN address of Home Assistant. If this app runs in Docker and Home Assistant is on the same machine, `HA_URL` still needs a host the container can reach (LAN IP, or `host.docker.internal` where that works). Do not put the token in Settings or the database.

If `HA_URL`, `HA_TOKEN`, or `HA_TODO_ENTITY` is missing, Shopping still shows Need-to-Buy and explains that push is unavailable.

A repeated push skips names that are already incomplete on that Home Assistant list.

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
  blueprints/            # auth, inventory, home, modules, chores, pets, shopping, weather
  ha_client.py           # Home Assistant todo push (no AnyList client)
  weather_client.py      # Open-Meteo ambient forecast (no API key)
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
