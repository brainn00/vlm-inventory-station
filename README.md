# VLM Inventory Station

A Windows program for a shared PC next to a Kardex vertical lift module (VLM).
People tap their badge, search for what they took or returned, and save. It
replaces a Power Apps + SharePoint app.

![Check out screen](docs/screenshots/04-check-out-cart.png)

- Badge login. Identity comes from the badge, not the Windows account.
- Search, not scan. Typo-tolerant search over a small catalog ("drll" finds "drill").
- "Other" line for items not in the catalog. An admin links them later, and the catalog learns new search words.
- Returnables are tracked by person ("who has the heat gun?"). Consumables are tracked by count, with a low-stock email.
- Undo for 10 seconds after a save. Records are never deleted.
- Logs out after 60 seconds with no activity.
- One SQLite file. Python standard library only. Python 3.9 or newer.

**Status:** working prototype on fake data. Not approved for real part data,
real badge numbers, or a floor PC yet. See [docs/GUIDE.md](docs/GUIDE.md#10-before-go-live).

## Quick start

```
python app.py --seed     # load fake demo data
python app.py            # open the station
```

Demo badges: type `1001` (admin) or `1002` (operator) and press Enter.

## Commands

| Command | What it does |
| --- | --- |
| `python app.py` | Open the station screen |
| `python app.py --seed` | Load fake demo data into an empty database |
| `python app.py --check` | Self-test: database, backup folder, email |
| `python app.py --backup` | Copy the database to the backup folder, keep the newest 14 |
| `python app.py --add-admin "Name"` | Enroll an admin; asks for the badge (hidden). Use this on a new database |
| `python app.py --export DIR` | Write items and transactions as CSV for Excel |
| `python app.py --config FILE` | Use a different config file (works with any command) |
| `python -m unittest discover tests` | Run the 130 tests |

## Documentation

- [docs/GUIDE.md](docs/GUIDE.md): user guide, admin guide, install, kiosk setup, troubleshooting, how the code works.
- [docs/HANDOFF.md](docs/HANDOFF.md): original design decisions and constraints.
- [docs/PLAN.md](docs/PLAN.md): the build plan this prototype followed.

## Project layout

```
app.py                 entry point and commands
config.example.ini     copy to config.ini and edit (config.ini is never committed)
station/
  db.py                schema; triggers keep the history append-only
  search.py            typo-tolerant search
  services.py          all business rules; the only code that writes SQL
  notify.py            low-stock email
  config.py            reads config.ini
  seed.py              fake demo data
  ui/                  tkinter screens (never write SQL)
scripts/               launch, auto-restart, backup, scheduled tasks
tools/python39-env/    Python 3.9 test environment (dev only; see its README)
tests/                 unittest suite
docs/                  guide, handoff, plan, screenshots
```

## Data rules

Fake data only until IT and Cybersecurity approve. Never commit `config.ini`,
`data/`, `logs/`, `backups/`, or `exports/`. The `.gitignore` blocks them.
