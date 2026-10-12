# VLM Inventory Station: Handoff to Claude Code

Paste or save this file in the project folder, then tell Claude Code: "Read HANDOFF.md and continue from Next Steps."

## 1. Who and what

- **Developer:** Brian Van, mechanical engineering co-op at Collins Aerospace (Melbourne, FL), WRAU cell. Co-op ends December 2026.
- **Goal:** Replace a former co-op's Power Apps + SharePoint inventory app with a native Windows program that runs 24/7 on a station PC next to a Kardex VLM (vertical lift module).
- **Original system (for reference):** Power Apps canvas app over three SharePoint lists (Items, Transactions, AuthorizedUsers). Barcode scan, name dropdown, Check Out / Check In, low-stock email through the Outlook connector. Its handoff PDF documents many Power Apps pitfalls that no longer apply.
- **How Brian wants help:** Act as a senior software engineer guiding him. Explain why before how. Plain, direct language, short sentences, no em dashes, no filler. He is learning software as he goes.

## 2. Environment constraints (read before proposing anything)

- **Regulated defense manufacturer (RTX).** GCC High tenant, DLP policies, possibly export-controlled data. Do not propose working around security controls. Develop and test with **fake data only** until IT and cybersecurity approve.
- **Work laptop:** VS Code is available. Installs come from the RTX Software Catalog or IT tickets. pip may be blocked by the corporate proxy (ask about an internal mirror such as Artifactory).
- **Python install is broken.** The Software Catalog's Python 3.9 package installs per-user while running as SYSTEM, so files land in `C:\WINDOWS\system32\config\systemprofile\AppData\Local\Programs\Python\Python39` and the Start menu shortcuts point to `C:\Users\<employee-id>\AppData\Local\Programs\Python\Python39`, which does not exist. `python` and `py` are not found. **An IT ticket is needed** for Python 3.12+ installed for all users to `C:\Program Files`, with "Add to PATH" and the `py` launcher. Python 3.9 is also end of life (Oct 2025).
- **Code must stay compatible with Python 3.9+** until IT delivers a newer version. No `X | None` type syntax, no `match`.
- **Standard library only:** `sqlite3`, `tkinter`, `smtplib`, `logging`, `configparser`, `unittest`. Every extra package is another approval.
- **No VLM integration.** The app never talks to the Kardex machine or its Power Pick software. Separate system, no shared data.
- **Shared station.** One PC, many users. Identity comes from badge tap, not the Windows account.
- **GitHub caution:** This is work done for the employer. Before pushing to a personal GitHub account, check RTX policy with the manager. If allowed, use a **private** repo and never commit real part data, badge numbers, or config.ini.

## 3. Pending approvals and requests

| Item | Purpose | Owner | Status |
| --- | --- | --- | --- |
| Python 3.12+ for all users | Run the app | IT | Ticket needed |
| Git for Windows | Version control | IT | Not requested |
| Badge reader model + badge storage rules | Login | Security, Facilities | Asked |
| Dedicated station PC + service account | 24/7 kiosk, auto-login, no sleep | IT | Not requested |
| Internal SMTP relay host and port | Low-stock email | IT | Not requested |
| Network share folder | Nightly backups | IT | Not requested |
| Windows kiosk mode (Assigned Access) + Task Scheduler restart | Lock PC to the app, restart on crash | IT | Not requested |
| Software approval | Internal tool on a floor PC | IT, Cybersecurity | Not requested |

Open questions: Do supervisors need inventory from their desks (decides single PC vs. small server)? Who receives low-stock emails? Who owns the system after December 2026? Does the old SharePoint Items list hold a usable starting catalog?

## 4. Design decisions already made

**Barcodes are not required.** The VLM holds hundreds of mixed items ("everything you can think of"). Labeling all of them takes months. A fellow co-op proposed a pure honor system (type free text of what you took). We rejected pure free text because "drill", "Dewalt cordless", and "power drill 20V" read as three items, which breaks counts, reorder alerts, check-in matching, and "who has it?". The compromise:

1. **Search, do not scan.** Users search a catalog and pick items.
2. **Catalog grows from use.** Seed only the 30 to 50 most-used items before go-live.
3. **Free-text fallback.** If search finds nothing, the user types it in an "Other" line. It is flagged for review.
4. **Weekly review queue.** An admin links each flagged line to a catalog item (or creates one). The line's quantity then applies to the item's count, and the free-text words become **keywords** on that item, so the next search finds it.
5. Barcodes may be added later to high-traffic items as a speed upgrade only.

**Two item kinds:** `returnable` (drill, soldering station, fan: track who has it) and `consumable` (gloves, solder, wipes: track count and reorder).

**Workflow:** Idle screen "Tap your badge" (reader acts as a keyboard: types number + Enter) -> unknown badge shows "See an admin to enroll" -> choose Check Out or Check In -> Check Out cart (search, quantity, Other line) or Check In list (ticks for returnables this user has out, plus search) -> Save -> confirmation with Undo for 10 seconds -> auto logout. 60 seconds idle on any screen cancels and logs out. Admins also see an Admin button.

**Architecture:** three layers, each only talks to the one below. Screens (tkinter) -> Services (rules) -> Database (one SQLite file). Screens never write SQL.

**Ideas adopted from inv-tui** (github.com/AndrewYatzkan/inventree-tui, a Go kiosk front end for InvenTree; not usable directly because it needs an InvenTree server, is Linux-console only, and has no per-person checkout):
- Typo-tolerant search (ported, see `station/search.py`).
- Load catalog into memory; search on every keystroke.
- Show the tray on every result.
- Undo by writing reversing records, never deleting.
- Reject a second save while one runs (double-tap guard) instead of queuing.
- `--check` self-test command.
- Run as a kiosk service with auto-restart (Windows: Task Scheduler + Assigned Access).
- Adjustable text size; separate "count" (stocktake) action; secrets in a git-ignored config file.

Also: low-stock email fires only when a consumable **crosses** below its minimum, not on every later checkout. Counts change atomically (`current_qty = current_qty + ?` inside `BEGIN IMMEDIATE`), fixing the old app's stale-snapshot race.

## 5. Data model (SQLite, enforced in schema)

- **users:** badge_id (unique), name, email, role (operator/admin), active.
- **items:** name, category, keywords, tray_number, kind, current_qty, min_qty, active.
- **transactions:** append-only log. created_at, batch_id (one save = one batch), user_id, item_id (null for free text), free_text, action (check_out/check_in/count), qty, needs_review, reverses_id (undo link), note. Triggers block deletes and block updates except the review step linking a null item_id.
- **trays:** tray_number, description (for a future shelf map).

## 6. Status

Done:
- Proposal doc written (Claude Docs artifact, outside this repo).
- `station/__init__.py`, `db.py`, `search.py`, `config.py`, `notify.py`, `services.py`, `seed.py`, `tests/test_search.py` (full code below). Search tests pass (12/12). services.py is not yet tested.

Not started:
- `tests/test_services.py`
- `app.py` entry point: argparse with `--config`, `--check`, `--backup`, `--seed`; rotating log file in `logs/`; otherwise launch the UI.
- UI (tkinter): idle/badge, action choice, cart (check out), check-in list, confirmation with Undo countdown, admin (review queue, items with add/edit/count, users with enroll, low stock). Large fonts, optional fullscreen, idle timeout via `bind_all` on key and button presses.
- `config.example.ini` (sections: `[paths]` database, logs, backups, backup_keep; `[email]` smtp_host, smtp_port, from_addr, to_addrs separated by `;`; `[station]` idle_timeout_seconds, undo_seconds, fullscreen, font_size), `.gitignore` (config.ini, data/, logs/, backups/, `__pycache__/`), `README.md`.
- GitHub repo (private, after policy check).

## 7. Next steps

1. Run `python -m unittest discover tests` and fix anything that fails.
2. Write `tests/test_services.py`: checkout/checkin counts, append-only triggers, undo, review linking + keywords, low-stock crossing fires once, busy guard, items_out.
3. Write `app.py`, `config.example.ini`, `.gitignore`, `README.md`.
4. Build the tkinter screens.
5. Hardening: logging, Task Scheduler auto-start and restart, nightly `--backup`.
6. Pilot with fake data, then real seed catalog after approval.

## 8. Code written so far

### `station/__init__.py`

```python
"""VLM inventory station: badge login, catalog search, check in and check out."""

__version__ = "0.1.0"
```

### `station/db.py`

```python
"""Database schema and connection.

One SQLite file holds everything. The schema enforces the important rules
itself, so a bug in the app cannot break them:

* Badge numbers are unique.
* The transactions table is append-only. Rows cannot be deleted. A row can be
  changed only one way: the review step links a free-text row to a catalog
  item. Every other field stays fixed.
"""

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY,
    badge_id    TEXT    NOT NULL UNIQUE,
    name        TEXT    NOT NULL,
    email       TEXT    NOT NULL DEFAULT '',
    role        TEXT    NOT NULL DEFAULT 'operator'
                CHECK (role IN ('operator', 'admin')),
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS trays (
    tray_number INTEGER PRIMARY KEY,
    description TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS items (
    id          INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL,
    category    TEXT    NOT NULL DEFAULT '',
    keywords    TEXT    NOT NULL DEFAULT '',
    tray_number INTEGER,
    kind        TEXT    NOT NULL CHECK (kind IN ('returnable', 'consumable')),
    current_qty INTEGER NOT NULL DEFAULT 0,
    min_qty     INTEGER NOT NULL DEFAULT 0,
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS transactions (
    id           INTEGER PRIMARY KEY,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    batch_id     TEXT    NOT NULL,
    user_id      INTEGER NOT NULL REFERENCES users (id),
    item_id      INTEGER REFERENCES items (id),
    free_text    TEXT,
    action       TEXT    NOT NULL
                 CHECK (action IN ('check_out', 'check_in', 'count')),
    qty          INTEGER NOT NULL,
    needs_review INTEGER NOT NULL DEFAULT 0,
    reverses_id  INTEGER REFERENCES transactions (id),
    note         TEXT    NOT NULL DEFAULT '',
    CHECK (item_id IS NOT NULL OR free_text IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS ix_txn_user   ON transactions (user_id);
CREATE INDEX IF NOT EXISTS ix_txn_item   ON transactions (item_id);
CREATE INDEX IF NOT EXISTS ix_txn_batch  ON transactions (batch_id);
CREATE INDEX IF NOT EXISTS ix_txn_review ON transactions (needs_review);

CREATE TRIGGER IF NOT EXISTS txn_no_delete
BEFORE DELETE ON transactions
BEGIN
    SELECT RAISE(ABORT, 'transactions are append-only');
END;

CREATE TRIGGER IF NOT EXISTS txn_review_only_update
BEFORE UPDATE ON transactions
WHEN NOT (
        OLD.item_id IS NULL
    AND NEW.created_at  =  OLD.created_at
    AND NEW.batch_id    =  OLD.batch_id
    AND NEW.user_id     =  OLD.user_id
    AND NEW.free_text   IS OLD.free_text
    AND NEW.action      =  OLD.action
    AND NEW.qty         =  OLD.qty
    AND NEW.reverses_id IS OLD.reverses_id
    AND NEW.note        =  OLD.note
)
BEGIN
    SELECT RAISE(ABORT, 'transactions are append-only');
END;
"""


def connect(path):
    """Open the database, create tables if needed, and return the connection.

    isolation_level=None turns off Python's automatic transactions. The
    services layer opens each transaction itself with BEGIN IMMEDIATE, so the
    write lock is taken before any count is read.
    """
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), isolation_level=None, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return conn
```

### `station/search.py`

```python
"""Typo-tolerant catalog search.

The whole catalog is held in memory and searched on every keystroke. A few
hundred items search instantly.

Rules (ported from inv-tui's fuzzy.go, which follows Meilisearch):

* Every typed word must match something.
* A word matches if it appears exactly inside the item's text.
* If not, a word of 4 to 7 letters may differ by one edit, and a word of
  8 or more letters by two. An edit is one inserted, deleted, wrong, or
  swapped letter. "drll" finds "drill".
* A typed word may also match the start of a longer word ("solder" finds
  "soldering").
* Items where every word matched exactly rank above typo matches.

Filters can sit anywhere in the query:
    tray:14     only items in tray 14
    cat:tools   only items whose category contains "tools"
"""

import re

_WORD = re.compile(r"[a-z0-9]+")


def max_edits(term_len):
    if term_len < 4:
        return 0
    if term_len < 8:
        return 1
    return 2


def edit_distance(a, b, bound):
    """Optimal string alignment distance, or bound + 1 once it exceeds bound."""
    la, lb = len(a), len(b)
    if abs(la - lb) > bound:
        return bound + 1
    prev2 = [0] * (lb + 1)
    prev = list(range(lb + 1))
    cur = [0] * (lb + 1)
    for i in range(1, la + 1):
        cur[0] = i
        row_min = i
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d = min(d, prev2[j - 2] + 1)
            cur[j] = d
            row_min = min(row_min, d)
        if row_min > bound:
            return bound + 1
        prev2, prev, cur = prev, cur, prev2
    return prev[lb]


def fuzzy_match(term, words):
    bound = max_edits(len(term))
    if bound == 0:
        return False
    for w in words:
        if len(w) < len(term) - bound:
            continue
        # A long word may match on its first letters.
        if len(w) > len(term) and edit_distance(term, w[: len(term)], bound) <= bound:
            return True
        if edit_distance(term, w, bound) <= bound:
            return True
    return False


def parse_query(query):
    """Split a query into plain terms and filters."""
    terms, tray, cat = [], None, None
    for token in query.lower().split():
        if token.startswith(("tray:", "bin:")):
            value = token.split(":", 1)[1]
            if value.isdigit():
                tray = int(value)
        elif token.startswith("cat:"):
            cat = token.split(":", 1)[1] or None
        else:
            terms.extend(_WORD.findall(token))
    return terms, tray, cat


class Catalog:
    """In-memory index over catalog items.

    items: iterable of mappings with id, name, category, keywords, tray_number.
    """

    def __init__(self, items):
        self.entries = []
        for item in items:
            item = dict(item)
            text = " ".join(
                str(part)
                for part in (
                    item.get("name", ""),
                    item.get("category", ""),
                    item.get("keywords", ""),
                    f"tray {item['tray_number']}" if item.get("tray_number") is not None else "",
                )
            ).lower()
            self.entries.append((item, text, _WORD.findall(text)))

    def search(self, query, limit=None):
        terms, tray, cat = parse_query(query)
        results = []
        for item, text, words in self.entries:
            if tray is not None and item.get("tray_number") != tray:
                continue
            if cat is not None and cat not in str(item.get("category", "")).lower():
                continue
            exact_hits = 0
            matched = True
            for term in terms:
                if term in text:
                    exact_hits += 1
                elif not fuzzy_match(term, words):
                    matched = False
                    break
            if not matched:
                continue
            name = str(item.get("name", "")).lower()
            all_exact = exact_hits == len(terms)
            name_starts = bool(terms) and name.startswith(terms[0])
            # Lower sorts first: all-exact, then name starts with the first
            # term, then alphabetical.
            results.append(((not all_exact, not name_starts, name), item))
        results.sort(key=lambda r: r[0])
        found = [item for _, item in results]
        return found[:limit] if limit else found
```

### `station/config.py`

```python
"""Settings, read from config.ini.

Nothing site-specific lives in the code. Copy config.example.ini to
config.ini and edit it. config.ini is ignored by Git, so real addresses and
paths never get committed.
"""

import configparser
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

APP_DIR = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    db_path: Path = APP_DIR / "data" / "station.db"
    log_dir: Path = APP_DIR / "logs"
    backup_dir: Path = APP_DIR / "backups"
    backup_keep: int = 14
    smtp_host: str = ""
    smtp_port: int = 25
    from_addr: str = ""
    to_addrs: List[str] = field(default_factory=list)
    idle_timeout_seconds: int = 60
    undo_seconds: int = 10
    fullscreen: bool = False
    font_size: int = 14

    @property
    def email_enabled(self):
        return bool(self.smtp_host and self.from_addr and self.to_addrs)


def _path(value):
    p = Path(value).expanduser()
    return p if p.is_absolute() else APP_DIR / p


def load(path=None):
    """Load settings. A missing file gives the defaults."""
    s = Settings()
    path = Path(path) if path else APP_DIR / "config.ini"
    if not path.exists():
        return s
    cp = configparser.ConfigParser()
    cp.read(path, encoding="utf-8")
    if cp.has_section("paths"):
        sec = cp["paths"]
        s.db_path = _path(sec.get("database", str(s.db_path)))
        s.log_dir = _path(sec.get("logs", str(s.log_dir)))
        s.backup_dir = _path(sec.get("backups", str(s.backup_dir)))
        s.backup_keep = sec.getint("backup_keep", s.backup_keep)
    if cp.has_section("email"):
        sec = cp["email"]
        s.smtp_host = sec.get("smtp_host", "").strip()
        s.smtp_port = sec.getint("smtp_port", s.smtp_port)
        s.from_addr = sec.get("from_addr", "").strip()
        s.to_addrs = [a.strip() for a in sec.get("to_addrs", "").split(";") if a.strip()]
    if cp.has_section("station"):
        sec = cp["station"]
        s.idle_timeout_seconds = sec.getint("idle_timeout_seconds", s.idle_timeout_seconds)
        s.undo_seconds = sec.getint("undo_seconds", s.undo_seconds)
        s.fullscreen = sec.getboolean("fullscreen", s.fullscreen)
        s.font_size = sec.getint("font_size", s.font_size)
    return s
```

### `station/notify.py`

```python
"""Low-stock email through the company SMTP relay.

If email is not configured, messages go to the log file instead. The station
keeps working either way: a failed email never blocks a checkout.
"""

import logging
import smtplib
from email.message import EmailMessage

log = logging.getLogger(__name__)


class Notifier:
    def __init__(self, settings):
        self.s = settings

    def send(self, subject, body):
        if not self.s.email_enabled:
            log.info("Email not configured. Would send: %s | %s", subject, body)
            return False
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.s.from_addr
        msg["To"] = ", ".join(self.s.to_addrs)
        msg.set_content(body)
        try:
            with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=10) as smtp:
                smtp.send_message(msg)
            log.info("Email sent: %s", subject)
            return True
        except (OSError, smtplib.SMTPException):
            log.exception("Email failed: %s", subject)
            return False

    def send_low_stock(self, items):
        if not items:
            return False
        if len(items) == 1:
            subject = f"Low stock: {items[0]['name']}"
        else:
            subject = f"Low stock: {len(items)} items"
        lines = [
            f"- {i['name']} (tray {i['tray_number']}): {i['current_qty']} left, minimum {i['min_qty']}"
            for i in items
        ]
        body = "These VLM items dropped below their minimum:\n\n" + "\n".join(lines) + "\n\nPlease reorder."
        return self.send(subject, body)

    def check(self):
        """Return (ok, detail) for the --check command."""
        if not self.s.email_enabled:
            return False, "not configured (low-stock alerts go to the log)"
        try:
            with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=10) as smtp:
                code, _ = smtp.noop()
            return code == 250, f"{self.s.smtp_host}:{self.s.smtp_port} answered {code}"
        except (OSError, smtplib.SMTPException) as e:
            return False, f"{self.s.smtp_host}:{self.s.smtp_port} unreachable ({e})"
```

### `station/services.py`

```python
"""Business rules. The screens call these functions and never write SQL.

Every change runs inside one database transaction opened with BEGIN
IMMEDIATE. That takes the write lock before any count is read, and counts
change with `current_qty = current_qty - ?`, so two saves at the same time
can never overwrite each other.
"""

import logging
import shutil
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from .search import Catalog

log = logging.getLogger(__name__)

CHECK_OUT = "check_out"
CHECK_IN = "check_in"
COUNT = "count"
OPPOSITE = {CHECK_OUT: CHECK_IN, CHECK_IN: CHECK_OUT}


class BusyError(Exception):
    """Another save is still running. The caller should ask the user to retry."""


class ValidationError(Exception):
    """The request breaks a rule. The message is safe to show the user."""


@dataclass
class CartLine:
    qty: int
    item_id: Optional[int] = None
    free_text: Optional[str] = None


@dataclass
class Receipt:
    batch_id: str
    transaction_ids: List[int] = field(default_factory=list)
    low_stock: List[dict] = field(default_factory=list)


class InventoryService:
    def __init__(self, conn, notifier=None):
        self.conn = conn
        self.notifier = notifier
        self._lock = threading.Lock()
        self._catalog = None

    # ---------------------------------------------------------------- plumbing

    @contextmanager
    def _write(self):
        """Run one save. Reject (do not queue) a second save that starts
        while this one runs. A queued save that fires late is worse than
        asking the user to tap again."""
        if not self._lock.acquire(blocking=False):
            raise BusyError("Still saving the last action. Try again.")
        try:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            else:
                self.conn.execute("COMMIT")
        finally:
            self._lock.release()

    def _item(self, item_id):
        row = self.conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise ValidationError(f"Item {item_id} does not exist.")
        return row

    def _apply(self, item_id, delta):
        """Change a count by delta. Return the low-stock row if this change
        made a consumable cross below its minimum, else None."""
        before = self._item(item_id)
        self.conn.execute(
            "UPDATE items SET current_qty = current_qty + ? WHERE id = ?", (delta, item_id)
        )
        after = self._item(item_id)
        crossed = (
            after["kind"] == "consumable"
            and after["min_qty"] > 0
            and before["current_qty"] >= after["min_qty"] > after["current_qty"]
        )
        return dict(after) if crossed else None

    def _notify(self, low_stock):
        if low_stock and self.notifier:
            self.notifier.send_low_stock(low_stock)

    # ------------------------------------------------------------------ users

    def user_by_badge(self, badge_id):
        badge_id = (badge_id or "").strip()
        if not badge_id:
            return None
        return self.conn.execute(
            "SELECT * FROM users WHERE badge_id = ? AND active = 1", (badge_id,)
        ).fetchone()

    def enroll_user(self, badge_id, name, email="", role="operator"):
        badge_id, name = (badge_id or "").strip(), (name or "").strip()
        if not badge_id or not name:
            raise ValidationError("Name and badge are required.")
        if role not in ("operator", "admin"):
            raise ValidationError("Role must be operator or admin.")
        try:
            with self._write() as c:
                cur = c.execute(
                    "INSERT INTO users (badge_id, name, email, role) VALUES (?, ?, ?, ?)",
                    (badge_id, name, email.strip(), role),
                )
        except sqlite3.IntegrityError:
            raise ValidationError("That badge is already enrolled.") from None
        log.info("Enrolled user %s (%s)", name, role)
        return cur.lastrowid

    def set_user_active(self, user_id, active):
        with self._write() as c:
            c.execute("UPDATE users SET active = ? WHERE id = ?", (1 if active else 0, user_id))

    def list_users(self):
        return self.conn.execute("SELECT * FROM users ORDER BY active DESC, name").fetchall()

    # ------------------------------------------------------------------ items

    def catalog(self):
        if self._catalog is None:
            rows = self.conn.execute("SELECT * FROM items WHERE active = 1").fetchall()
            self._catalog = Catalog(rows)
        return self._catalog

    def search(self, query, limit=50):
        return self.catalog().search(query, limit=limit)

    def _invalidate(self):
        self._catalog = None

    def create_item(self, name, kind, tray_number=None, category="", keywords="",
                    current_qty=0, min_qty=0):
        name = (name or "").strip()
        if not name:
            raise ValidationError("Item name is required.")
        if kind not in ("returnable", "consumable"):
            raise ValidationError("Kind must be returnable or consumable.")
        if int(current_qty) < 0 or int(min_qty) < 0:
            raise ValidationError("Quantities cannot be negative.")
        with self._write() as c:
            cur = c.execute(
                "INSERT INTO items (name, kind, tray_number, category, keywords, current_qty, min_qty)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, kind, tray_number, category.strip(), keywords.strip(),
                 int(current_qty), int(min_qty)),
            )
        self._invalidate()
        return cur.lastrowid

    def update_item(self, item_id, **fields):
        """Edit catalog fields. Counts change only through count_item(), so
        every count change leaves a record."""
        allowed = {"name", "kind", "tray_number", "category", "keywords", "min_qty", "active"}
        bad = set(fields) - allowed
        if bad:
            raise ValidationError(f"Cannot edit {', '.join(sorted(bad))} here.")
        if not fields:
            return
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self._write() as c:
            c.execute(f"UPDATE items SET {sets} WHERE id = ?", (*fields.values(), item_id))
        self._invalidate()

    def count_item(self, item_id, counted, admin_id):
        """Record a physical count and set the count to match."""
        counted = int(counted)
        if counted < 0:
            raise ValidationError("A count cannot be negative.")
        with self._write() as c:
            item = self._item(item_id)
            c.execute(
                "INSERT INTO transactions (batch_id, user_id, item_id, action, qty, note)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, admin_id, item_id, COUNT, counted,
                 f"expected {item['current_qty']}"),
            )
            c.execute("UPDATE items SET current_qty = ? WHERE id = ?", (counted, item_id))
        self._invalidate()

    def list_items(self, include_inactive=False):
        sql = "SELECT * FROM items" + ("" if include_inactive else " WHERE active = 1")
        return self.conn.execute(sql + " ORDER BY name").fetchall()

    def low_stock(self):
        return self.conn.execute(
            "SELECT * FROM items WHERE active = 1 AND kind = 'consumable'"
            " AND min_qty > 0 AND current_qty < min_qty ORDER BY name"
        ).fetchall()

    # ------------------------------------------------------- check out and in

    def check_out(self, user_id, lines):
        return self._move(user_id, lines, CHECK_OUT)

    def check_in(self, user_id, lines):
        return self._move(user_id, lines, CHECK_IN)

    def _move(self, user_id, lines, action):
        lines = [line for line in lines if line.qty]
        if not lines:
            raise ValidationError("Add at least one item.")
        for line in lines:
            if line.qty < 0:
                raise ValidationError("Quantities must be positive.")
            if line.item_id is None and not (line.free_text or "").strip():
                raise ValidationError("Each line needs an item or a description.")
        receipt = Receipt(batch_id=uuid.uuid4().hex)
        sign = -1 if action == CHECK_OUT else 1
        with self._write() as c:
            for line in lines:
                free = (line.free_text or "").strip() or None
                cur = c.execute(
                    "INSERT INTO transactions (batch_id, user_id, item_id, free_text, action, qty, needs_review)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (receipt.batch_id, user_id, line.item_id, free, action, line.qty,
                     1 if line.item_id is None else 0),
                )
                receipt.transaction_ids.append(cur.lastrowid)
                if line.item_id is not None:
                    low = self._apply(line.item_id, sign * line.qty)
                    if low:
                        receipt.low_stock.append(low)
        self._invalidate()
        log.info("User %s %s %d line(s), batch %s", user_id, action, len(lines), receipt.batch_id)
        self._notify(receipt.low_stock)
        return receipt

    def undo(self, batch_id, user_id):
        """Reverse a batch by writing opposite transactions. Nothing is deleted."""
        with self._write() as c:
            rows = c.execute(
                "SELECT * FROM transactions t WHERE batch_id = ? AND action IN (?, ?)"
                " AND NOT EXISTS (SELECT 1 FROM transactions r WHERE r.reverses_id = t.id)",
                (batch_id, CHECK_OUT, CHECK_IN),
            ).fetchall()
            if not rows:
                raise ValidationError("Nothing to undo.")
            if any(r["user_id"] != user_id for r in rows):
                raise ValidationError("You can only undo your own actions.")
            undo_batch = uuid.uuid4().hex
            for r in rows:
                c.execute(
                    "INSERT INTO transactions (batch_id, user_id, item_id, free_text, action, qty, reverses_id, note)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, 'undo')",
                    (undo_batch, user_id, r["item_id"], r["free_text"], OPPOSITE[r["action"]],
                     r["qty"], r["id"]),
                )
                if r["item_id"] is not None:
                    sign = 1 if r["action"] == CHECK_OUT else -1
                    self._apply(r["item_id"], sign * r["qty"])
        self._invalidate()
        log.info("User %s undid batch %s", user_id, batch_id)

    def items_out(self, user_id):
        """Returnable catalog items this user has out right now."""
        return self.conn.execute(
            """
            SELECT i.*, SUM(CASE t.action WHEN 'check_out' THEN t.qty
                                          WHEN 'check_in'  THEN -t.qty END) AS out_qty
            FROM transactions t JOIN items i ON i.id = t.item_id
            WHERE t.user_id = ? AND i.kind = 'returnable' AND t.action IN ('check_out', 'check_in')
            GROUP BY i.id HAVING out_qty > 0 ORDER BY i.name
            """,
            (user_id,),
        ).fetchall()

    def who_has(self, item_id):
        """Users holding a returnable item, with how many each."""
        return self.conn.execute(
            """
            SELECT u.name, SUM(CASE t.action WHEN 'check_out' THEN t.qty
                                             WHEN 'check_in'  THEN -t.qty END) AS out_qty
            FROM transactions t JOIN users u ON u.id = t.user_id
            WHERE t.item_id = ? AND t.action IN ('check_out', 'check_in')
            GROUP BY u.id HAVING out_qty > 0 ORDER BY u.name
            """,
            (item_id,),
        ).fetchall()

    # ----------------------------------------------------------- review queue

    def review_queue(self):
        return self.conn.execute(
            """
            SELECT t.*, u.name AS user_name FROM transactions t
            JOIN users u ON u.id = t.user_id
            WHERE t.needs_review = 1
              AND NOT EXISTS (SELECT 1 FROM transactions r WHERE r.reverses_id = t.id)
            ORDER BY t.created_at
            """
        ).fetchall()

    def resolve_review(self, transaction_id, item_id, add_keywords=True):
        """Link a free-text line to a catalog item.

        The line's quantity now applies to the item's count, and the
        free-text words become keywords so the next search finds the item.
        """
        with self._write() as c:
            t = c.execute(
                "SELECT * FROM transactions WHERE id = ? AND needs_review = 1", (transaction_id,)
            ).fetchone()
            if t is None:
                raise ValidationError("That entry is not in the review queue.")
            item = self._item(item_id)
            c.execute(
                "UPDATE transactions SET item_id = ?, needs_review = 0 WHERE id = ?",
                (item_id, transaction_id),
            )
            sign = -1 if t["action"] == CHECK_OUT else 1
            low = self._apply(item_id, sign * t["qty"])
            if add_keywords and t["free_text"]:
                known = set(f"{item['name']} {item['keywords']}".lower().split())
                new = [w for w in t["free_text"].lower().split() if w not in known]
                if new:
                    keywords = " ".join(filter(None, [item["keywords"], *dict.fromkeys(new)]))
                    c.execute("UPDATE items SET keywords = ? WHERE id = ?", (keywords, item_id))
        self._invalidate()
        self._notify([low] if low else [])

    # ------------------------------------------------------------- operations

    def backup(self, dest_dir, keep=14):
        """Copy the live database safely, then delete the oldest copies."""
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        target = dest_dir / f"station-{datetime.now():%Y%m%d-%H%M%S}.db"
        out = sqlite3.connect(str(target))
        try:
            self.conn.backup(out)
        finally:
            out.close()
        copies = sorted(dest_dir.glob("station-*.db"))
        for old in copies[:-keep] if keep > 0 else []:
            old.unlink()
        log.info("Backup written to %s", target)
        return target


def self_check(settings, conn, notifier):
    """Return a list of (name, ok, detail) for the --check command."""
    results = []
    try:
        ok = conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        n = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        results.append(("database", ok, f"{settings.db_path} ({n} items)"))
    except sqlite3.Error as e:
        results.append(("database", False, str(e)))
    try:
        settings.backup_dir.mkdir(parents=True, exist_ok=True)
        probe = settings.backup_dir / ".write-test"
        probe.write_text("ok")
        probe.unlink()
        free_gb = shutil.disk_usage(settings.backup_dir).free / 1e9
        results.append(("backup folder", True, f"{settings.backup_dir} ({free_gb:.1f} GB free)"))
    except OSError as e:
        results.append(("backup folder", False, f"{settings.backup_dir} not writable ({e})"))
    ok, detail = notifier.check()
    results.append(("email", ok, detail))
    return results
```

### `station/seed.py`

```python
"""Fake demo data for testing. Never load real part data from this file."""

TRAYS = [
    (1, "Power tools"),
    (2, "Hand tools"),
    (3, "Soldering and electronics"),
    (4, "Shop consumables"),
    (5, "PPE"),
]

ITEMS = [
    # name, kind, tray, category, keywords, qty, min
    ("Drill, cordless 20V", "returnable", 1, "Power tools", "dewalt", 3, 0),
    ("Impact driver, cordless", "returnable", 1, "Power tools", "", 2, 0),
    ("Heat gun", "returnable", 1, "Power tools", "", 2, 0),
    ("Ionizing fan", "returnable", 1, "ESD", "ionizer blower", 2, 0),
    ("Torque wrench, 3/8 in", "returnable", 2, "Hand tools", "", 4, 0),
    ("Calipers, digital 6 in", "returnable", 2, "Measuring", "", 5, 0),
    ("Multimeter", "returnable", 3, "Electronics", "dmm fluke", 4, 0),
    ("Soldering station", "returnable", 3, "Electronics", "iron", 3, 0),
    ("Solder, 63/37 rosin core", "consumable", 3, "Electronics", "", 12, 4),
    ("Flux pen", "consumable", 3, "Electronics", "", 20, 6),
    ("Isopropyl wipes", "consumable", 4, "Shop consumables", "ipa alcohol", 40, 10),
    ("Kapton tape, 1 in", "consumable", 4, "Shop consumables", "polyimide", 15, 5),
    ("Zip ties, 8 in (bag)", "consumable", 4, "Shop consumables", "cable ties", 25, 8),
    ("Nitrile gloves, size L (box)", "consumable", 5, "PPE", "", 10, 3),
    ("Safety glasses", "consumable", 5, "PPE", "eye protection", 30, 10),
]

USERS = [
    # badge, name, email, role
    ("1001", "Test Admin", "", "admin"),
    ("1002", "Test Operator", "", "operator"),
]


def load(conn):
    """Insert demo data into an empty database. Returns False if data exists."""
    if conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]:
        return False
    conn.execute("BEGIN")
    conn.executemany("INSERT OR IGNORE INTO trays VALUES (?, ?)", TRAYS)
    conn.executemany(
        "INSERT INTO items (name, kind, tray_number, category, keywords, current_qty, min_qty)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        ITEMS,
    )
    conn.executemany(
        "INSERT OR IGNORE INTO users (badge_id, name, email, role) VALUES (?, ?, ?, ?)", USERS
    )
    conn.execute("COMMIT")
    return True
```

### `tests/test_search.py`

```python
import unittest

from station.search import Catalog, edit_distance, parse_query

ITEMS = [
    {"id": 1, "name": "Drill, cordless 20V", "category": "Power tools", "keywords": "dewalt", "tray_number": 1},
    {"id": 2, "name": "Soldering station", "category": "Electronics", "keywords": "iron", "tray_number": 3},
    {"id": 3, "name": "Solder, 63/37 rosin core", "category": "Electronics", "keywords": "", "tray_number": 3},
    {"id": 4, "name": "Isopropyl wipes", "category": "Shop consumables", "keywords": "ipa", "tray_number": 4},
    {"id": 5, "name": "Drill bits, cobalt set", "category": "Hand tools", "keywords": "", "tray_number": 2},
]


def ids(results):
    return [r["id"] for r in results]


class EditDistanceTest(unittest.TestCase):
    def test_basic_edits(self):
        self.assertEqual(edit_distance("drill", "drill", 2), 0)
        self.assertEqual(edit_distance("drll", "drill", 2), 1)       # insert
        self.assertEqual(edit_distance("dirll", "drill", 2), 1)      # transpose
        self.assertEqual(edit_distance("drilk", "drill", 2), 1)      # substitute

    def test_bound_stops_early(self):
        self.assertEqual(edit_distance("abc", "xyzxyz", 1), 2)


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.cat = Catalog(ITEMS)

    def test_exact_word(self):
        self.assertEqual(set(ids(self.cat.search("drill"))), {1, 5})

    def test_all_words_must_match(self):
        self.assertEqual(ids(self.cat.search("drill cordless")), [1])

    def test_typo_tolerance(self):
        self.assertIn(1, ids(self.cat.search("cordles")))       # 7 letters, 1 edit
        self.assertIn(2, ids(self.cat.search("solderign")))     # 9 letters, transpose

    def test_short_words_must_be_exact(self):
        self.assertEqual(ids(self.cat.search("ipx")), [])

    def test_partial_word(self):
        self.assertIn(2, ids(self.cat.search("solder")))

    def test_keywords_and_category_searched(self):
        self.assertEqual(ids(self.cat.search("dewalt")), [1])
        self.assertEqual(set(ids(self.cat.search("electronics"))), {2, 3})

    def test_exact_ranks_above_typo(self):
        # "soldering" exactly matches item 2; item 3 only by typo/prefix.
        self.assertEqual(ids(self.cat.search("soldering"))[0], 2)

    def test_tray_filter(self):
        self.assertEqual(ids(self.cat.search("drill tray:2")), [5])
        self.assertEqual(set(ids(self.cat.search("tray:3"))), {2, 3})

    def test_category_filter(self):
        self.assertEqual(ids(self.cat.search("drill cat:power")), [1])

    def test_parse_query(self):
        self.assertEqual(parse_query("LED tray:20 cat:tools"), (["led"], 20, "tools"))


if __name__ == "__main__":
    unittest.main()
```

