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

SCHEMA_VERSION = 3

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
    tray_number  INTEGER,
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

"""

# Triggers are dropped and recreated on every start, so a database made by an
# older version always gets the current rules.
TRIGGERS = """
DROP TRIGGER IF EXISTS txn_no_delete;
DROP TRIGGER IF EXISTS txn_no_replace;
DROP TRIGGER IF EXISTS txn_review_only_update;

CREATE TRIGGER txn_no_delete
BEFORE DELETE ON transactions
BEGIN
    SELECT RAISE(ABORT, 'transactions are append-only');
END;

-- INSERT OR REPLACE would overwrite a row without firing the delete trigger.
CREATE TRIGGER txn_no_replace
BEFORE INSERT ON transactions
WHEN NEW.id IS NOT NULL AND EXISTS (SELECT 1 FROM transactions WHERE id = NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'transactions are append-only');
END;

-- The only allowed change: the review step takes a queued free-text line out
-- of the queue, and may link it to an item. Nothing else may change.
CREATE TRIGGER txn_review_only_update
BEFORE UPDATE ON transactions
WHEN NOT (
        OLD.needs_review = 1
    AND NEW.needs_review = 0
    AND OLD.item_id     IS NULL
    AND OLD.reverses_id IS NULL
    AND NEW.id          =  OLD.id
    AND NEW.created_at  =  OLD.created_at
    AND NEW.batch_id    =  OLD.batch_id
    AND NEW.user_id     =  OLD.user_id
    AND NEW.free_text   IS OLD.free_text
    AND NEW.tray_number IS OLD.tray_number
    AND NEW.action      =  OLD.action
    AND NEW.qty         =  OLD.qty
    AND NEW.reverses_id IS OLD.reverses_id
    AND NEW.note        =  OLD.note
)
BEGIN
    SELECT RAISE(ABORT, 'transactions are append-only');
END;
"""


def _migrate(conn):
    """Bring a database made by an older version up to date.

    Each step checks before it changes anything, so running it twice is safe.
    """
    cols = {r[1] for r in conn.execute("PRAGMA table_info(transactions)")}
    if "tray_number" not in cols:
        # Version 3: an "Other" line can say which tray the item is in.
        conn.execute("ALTER TABLE transactions ADD COLUMN tray_number INTEGER")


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
    _migrate(conn)
    conn.executescript(TRIGGERS)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return conn
