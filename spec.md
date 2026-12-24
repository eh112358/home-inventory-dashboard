# Home Inventory Manager - Specification

## Overview

**Project Name:** Family Home Dashboard
**Version:** Phase 2 ambient weather / Early Stage
**Status:** Active Development
**Primary Use:** Self-hosted LAN family dashboard (inventory, shopping via HA, chores, animals, named logins)

Flask / SQLite / vanilla JS app. Inventory remains first-class; Home composition and module routes form the shell for upcoming household features.

---

## Goals

### Primary Goal
Provide a simple, reliable way to track household consumable inventory and know when to purchase more before running out.

### Success Criteria
- Never run out of essential household items unexpectedly
- Reduce waste from over-purchasing
- Quick and easy logging of purchases
- At-a-glance visibility into what needs restocking

---

## Target User

- **Single person** managing personal household supplies
- Self-hosting on personal infrastructure (Docker)
- Comfortable with basic technical setup (Docker, environment variables)

---

## Current Features (MVP)

### Dashboard
- Items that need to be purchased (below minimum stock level)
- Low-stock warnings (less than 7 days supply remaining)
- "Days until empty" calculations based on usage rates
- Quick statistics: items needing purchase, total tracked items, recent purchases

### Inventory Management
- Track current stock levels for each item
- Per-item customizable usage rates
- 27 pre-configured consumable items across 3 categories
- Categories: Household, Food & Pantry, Personal Care
- First-run / bulk stock setup so seed quantity `0` does not flood Need-to-Buy

### Purchase Logging
- Log purchases with quantity, date, and optional price
- Automatic inventory quantity updates
- Purchase history with deletion capability

### Usage Logging (stock truth model B)
- Explicit “Used” / opened events decrement quantity and write `usage_log`
- Days-left estimates remain predictive only when usage (or manual edits) keep quantity honest
- No background time decay

### Item Management
- Add/edit/delete consumable types
- Configure: name, unit, usage rate, minimum stock level, notes

### Backup & Restore
- Download SQLite database for backup
- Upload and restore from backup files

### Authentication
- Named household members sign in with a PIN or password
- Sessions bound to a member; chores, pet care, purchases, and usage stamp the signed-in person
- Session cookies are httpOnly
- Legacy `APP_PASSWORD` bootstraps Admin on upgrade if Admin has no credential yet
- Kids and guests can check off chores/pets, view Need-to-Buy, and log usage. Catalog edits, purchase logging, HA writes, backup/restore, and household login management stay with adults

### Mobile Support
- Responsive design
- Bottom navigation bar
- Floating action button for quick purchases

---

## Technical Architecture

### Stack
| Component | Technology |
|-----------|------------|
| Backend | Flask 3.0.0 (Python 3.11) |
| Database | SQLite3 |
| Frontend | Vanilla HTML/CSS/JavaScript (SPA) |
| Server | Gunicorn (production) |
| Containerization | Docker + Docker Compose |
| CI/CD | GitHub Actions |

### Project Structure
```
home-inventory-dashboard/
├── backend/
│   ├── app.py                 # App shell, SPA module routes
│   ├── blueprints/            # auth, inventory, home, modules, chores, pets, shopping
│   ├── ha_client.py           # HA todo REST client (no AnyList cloud client)
│   ├── migrations/versions/   # Numbered SQLite migrations
│   ├── cadence.py             # Recurrence / due helpers
│   ├── database.py            # Connections + seed defaults
│   ├── common.py              # Shared helpers
│   ├── config.py
│   └── tests/
├── frontend/                  # Home + module SPA
├── data/                      # SQLite (mounted volume)
├── docker-compose.yml
├── Dockerfile
└── .github/workflows/
```

### Database Schema
| Table | Purpose |
|-------|---------|
| schema_migrations | Applied migration versions |
| categories | Item categories (Household, Food, Personal Care) |
| consumable_types | Product definitions with usage rates |
| inventory | Current stock levels per item |
| purchases | Purchase history |
| usage_log | Explicit usage events that decrement stock |
| app_settings | App flags (e.g. first-run stock setup complete) |
| members | Named household members with role and PIN/password hashes |
| shopping_lists / shopping_list_items | Unused foundation tables; live shopping reads Need-to-Buy from inventory |
| chores / chore_completions | Chore board with cadence, assignee, completion log |
| pets / pet_care_tasks / pet_care_logs | Pets, care routines, who-did-it logs |

### API Endpoints
- `GET /api/auth/household` - Public name picker for LAN sign-in
- `POST /api/auth/setup` - First-run Admin credential when nobody can sign in yet
- `POST /api/auth/login` - Named member + PIN/password
- `GET /api/auth/check` - Session + signed-in member
- `GET /api/home` - Home composition payload (greeting, due actions for chores / pet care / Need-to-Buy, shopping glance, ambient weather; HA token never included)
- `GET /api/weather` - Cached Open-Meteo glance for the household location
- `GET/PUT /api/settings/weather` - Read weather location; adults update latitude, longitude, and place label
- `GET /api/modules` / `GET /api/modules/<id>` - Module registry
- `GET/POST /api/members` - Household member list / add person with login
- `PATCH /api/members/<id>` - Update name, role, credential, or active flag
- `POST /api/household/setup` - Finish first-run household wizard
- `GET/POST/PATCH/DELETE /api/chores` - Chore list
- `POST /api/chores/<id>/complete` - Mark chore done (stamps signed-in member)
- `GET /api/chores/<id>/completions` - Chore history
- `GET/POST/PATCH/DELETE /api/pets` - Animal list
- `GET/POST /api/pets/<id>/tasks` - Care routines
- `POST /api/pet-care-tasks/<id>/complete` - Log care (stamps signed-in member)
- `GET /api/categories` - List categories
- `GET/POST/PUT/DELETE /api/consumables` - Item management
- `PUT /api/inventory/<id>` - Update stock levels
- `POST /api/usage` - Log usage (decrement stock)
- `GET /api/setup/status` - First-run stock setup status
- `POST /api/setup/stock` - Bulk set quantities + complete setup
- `GET/POST/DELETE /api/purchases` - Purchase logging
- `GET /api/dashboard` - Inventory Need-to-Buy data
- `GET /api/shopping` - Shopping module: Need-to-Buy + HA bridge status (no token)
- `POST /api/shopping/push` - One-way push of Need-to-Buy names to HA `todo.add_item` (adults)
- `GET /api/settings/ha` - Home Assistant connected/configured status for Settings (never the token)
- `GET /api/stats` - Summary statistics
- `GET/POST /api/backup/*` - Backup and restore (restore ⇒ restart container)

SPA module paths: `/`, `/home`, `/inventory`, `/inventory/<tab>`, `/shopping`, `/chores`, `/pets`.

---

## Deployment

### Requirements
- Docker and Docker Compose
- Persistent volume for SQLite database

### Environment Variables
| Variable | Description |
|----------|-------------|
| SECRET_KEY | Flask session secret (required) |
| APP_PASSWORD | Optional bootstrap password hashed onto Admin if they have no login yet |
| ENVIRONMENT | Environment name for UI badge |

### Port
- Container exposes port 5000
- Default host mapping: 828:5000

---

## Roadmap

### Planned Features

#### Phase 1: Notifications & Alerts
- Email notifications when items reach low stock
- Configurable alert thresholds
- Daily/weekly digest option

#### Phase 2: Shopping List Export
- Generate shopping list from items needing purchase
- Export formats: plain text, markdown, printable
- Optional: integration with shopping list apps

#### Phase 3: Usage Analytics
- Charts showing consumption patterns over time
- Per-item usage trends
- Monthly/quarterly consumption reports
- Identify seasonal patterns

#### Phase 4: Barcode Scanning
- Scan product barcodes to quickly add purchases
- Barcode lookup for product information
- Mobile camera integration

### Technical Improvements

#### Standardize Usage Rates
- Weekly-only usage rate calculations (day/month converted on upgrade)
- Period options removed from the UI
- Clearer, more consistent UI

#### Code Consolidation
- Refactor duplicate item rendering functions (~4-5 similar functions)
- Consolidate purchase rendering logic
- Reduce frontend code duplication

---

## Out of Scope

The following are explicitly **not** goals for this project:

- Multi-user/multi-household support
- Commercial/SaaS deployment
- Real-time sync across devices
- Integration with external inventory systems
- Automated purchasing/ordering
- Recipe or meal planning features
- Price comparison or deal finding

---

## Security Considerations

- Named-member PIN/password authentication with hashed credentials and session cookies
- Input validation on all endpoints
- XSS prevention via HTML escaping
- SQL injection prevention via parameterized queries
- SQLite file validation on backup upload
- CORS enabled with credentials support

---

## Testing

- Framework: Pytest with coverage reporting
- CI/CD: GitHub Actions runs tests on every push
- Test categories: Authentication, CRUD operations, Dashboard calculations

---

## Constraints

| Constraint | Details |
|------------|---------|
| Hosting | Self-hosted Docker on personal infrastructure |
| Database | SQLite (single-file, no external database server) |
| Users | Named members of one household, one deploy |
| Budget | Personal project, no recurring costs |
| Availability | Home network only (not publicly accessible) |

---

## Document History

| Date | Version | Changes |
|------|---------|---------|
| 2026-02-09 | 1.0 | Initial specification |
| 2026-12-16 | 1.1 | Phase 0: usage logging, first-run stock setup, single worker, CI gate |
| 2026-12-16 | 1.2 | Phase 1 shell: modular Flask blueprints, migrations, home + module routes |
| 2026-12-20 | 1.3 | Phase 1: chores + animal care modules, home due glances |
| 2026-12-23 | 1.4 | Named household logins; chores/pets attribution from the signed-in member |
| 2026-12-23 | 1.5 | Home composition UX: due actions + shopping glance, not a widget dump |
| 2026-12-23 | 1.6 | Phase 2: ambient Open-Meteo weather on Home; default location south of Lebanon, TN |
