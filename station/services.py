"""Business rules. The screens call these functions and never write SQL.

Every change runs inside one database transaction opened with BEGIN
IMMEDIATE. That takes the write lock before any count is read, and counts
change with `current_qty = current_qty - ?`, so two saves at the same time
can never overwrite each other.
"""

import csv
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

from .search import Catalog, words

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
    # Only for "Other" lines: which tray the person says the item is in.
    tray_number: Optional[int] = None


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
        """Run one save inside one database transaction.

        Reject (do not queue) a save that cannot start right away. A queued
        save that fires late is worse than asking the user to tap again.
        The lock guards against a second thread. The screens all run on one
        thread, so they also disable Save while a save runs.

        If anything fails, including COMMIT, the transaction is rolled back,
        so the connection is never left inside a half-finished transaction.
        """
        if not self._lock.acquire(blocking=False):
            raise BusyError("Still saving the last action. Try again.")
        try:
            try:
                self.conn.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as e:
                # Another program holds the write lock (backup, DB browser).
                log.warning("Database busy: %s", e)
                raise BusyError("The database is busy. Wait a moment and try again.") from None
            committed = False
            try:
                yield self.conn
                self.conn.execute("COMMIT")
                committed = True
            except sqlite3.OperationalError as e:
                if "locked" in str(e) or "busy" in str(e):
                    log.warning("Database busy during save: %s", e)
                    raise BusyError("The database is busy. Wait a moment and try again.") from None
                raise
            finally:
                if not committed and self.conn.in_transaction:
                    try:
                        self.conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        log.exception("Rollback failed")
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
        """Send the low-stock alert. The save is already committed, so an
        email problem is logged and never reaches the user as a failure."""
        if not (low_stock and self.notifier):
            return
        try:
            self.notifier.send_low_stock(low_stock)
        except Exception:
            log.exception("Low-stock alert failed")

    # ------------------------------------------------------------------ users

    def user_by_badge(self, badge_id):
        badge_id = (badge_id or "").strip()
        if not badge_id:
            return None
        return self.conn.execute(
            "SELECT * FROM users WHERE badge_id = ? AND active = 1", (badge_id,)
        ).fetchone()

    def is_badge(self, text):
        """True if text is an enrolled badge number (active or not)."""
        text = (text or "").strip()
        if not text:
            return False
        return self.conn.execute(
            "SELECT 1 FROM users WHERE badge_id = ?", (text,)
        ).fetchone() is not None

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
                    (badge_id, name, (email or "").strip(), role),
                )
        except sqlite3.IntegrityError:
            raise ValidationError("That badge is already enrolled.") from None
        log.info("Enrolled user %s (%s)", name, role)
        return cur.lastrowid

    def _user(self, user_id):
        row = self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise ValidationError("That user does not exist.")
        return row

    def _other_active_admins(self, user_id):
        return self.conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1 AND id != ?",
            (user_id,),
        ).fetchone()[0]

    def set_user_active(self, user_id, active):
        with self._write() as c:
            user = self._user(user_id)
            if not active and user["role"] == "admin" and not self._other_active_admins(user_id):
                raise ValidationError("Keep at least one active admin.")
            c.execute("UPDATE users SET active = ? WHERE id = ?", (1 if active else 0, user_id))
        log.info("User %s set active=%s", user_id, bool(active))

    def update_user(self, user_id, name=None, email=None, role=None, badge_id=None):
        """Edit a user. Only the fields passed are changed."""
        fields = {}
        if name is not None:
            if not name.strip():
                raise ValidationError("Name is required.")
            fields["name"] = name.strip()
        if email is not None:
            fields["email"] = email.strip()
        if role is not None:
            if role not in ("operator", "admin"):
                raise ValidationError("Role must be operator or admin.")
            fields["role"] = role
        if badge_id is not None:
            if not badge_id.strip():
                raise ValidationError("Badge is required.")
            fields["badge_id"] = badge_id.strip()
        if not fields:
            return
        sets = ", ".join(f"{k} = ?" for k in fields)
        try:
            with self._write() as c:
                user = self._user(user_id)
                demoting = fields.get("role") == "operator" and user["role"] == "admin"
                if demoting and user["active"] and not self._other_active_admins(user_id):
                    raise ValidationError("Keep at least one active admin.")
                c.execute(f"UPDATE users SET {sets} WHERE id = ?", (*fields.values(), user_id))
        except sqlite3.IntegrityError:
            raise ValidationError("That badge is already enrolled.") from None
        log.info("Updated user %s (%s)", user_id, ", ".join(sorted(fields)))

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

    @staticmethod
    def _tray(tray_number):
        """A tray number, or None when blank. Trays start at 1."""
        if tray_number is None or tray_number == "":
            return None
        try:
            tray = int(tray_number)
        except (TypeError, ValueError):
            raise ValidationError("Tray must be a whole number.") from None
        if tray < 1:
            raise ValidationError("Tray must be 1 or more.")
        return tray

    def create_item(self, name, kind, tray_number=None, category="", keywords="",
                    current_qty=0, min_qty=0):
        name = (name or "").strip()
        if not name:
            raise ValidationError("Item name is required.")
        if kind not in ("returnable", "consumable"):
            raise ValidationError("Kind must be returnable or consumable.")
        if int(current_qty) < 0 or int(min_qty) < 0:
            raise ValidationError("Quantities cannot be negative.")
        tray_number = self._tray(tray_number)
        with self._write() as c:
            cur = c.execute(
                "INSERT INTO items (name, kind, tray_number, category, keywords, current_qty, min_qty)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, kind, tray_number, (category or "").strip(), (keywords or "").strip(),
                 int(current_qty), int(min_qty)),
            )
        self._invalidate()
        log.info("Created item %s: %s", cur.lastrowid, name)
        return cur.lastrowid

    def update_item(self, item_id, **fields):
        """Edit catalog fields. Counts change only through count_item(), so
        every count change leaves a record."""
        allowed = {"name", "kind", "tray_number", "category", "keywords", "min_qty", "active"}
        bad = set(fields) - allowed
        if bad:
            raise ValidationError(f"Cannot edit {', '.join(sorted(bad))} here.")
        if "name" in fields:
            fields["name"] = (fields["name"] or "").strip()
            if not fields["name"]:
                raise ValidationError("Item name is required.")
        if "kind" in fields and fields["kind"] not in ("returnable", "consumable"):
            raise ValidationError("Kind must be returnable or consumable.")
        if "min_qty" in fields:
            fields["min_qty"] = int(fields["min_qty"])
            if fields["min_qty"] < 0:
                raise ValidationError("Quantities cannot be negative.")
        if "tray_number" in fields:
            fields["tray_number"] = self._tray(fields["tray_number"])
        for key in ("category", "keywords"):
            if key in fields:
                fields[key] = (fields[key] or "").strip()
        if not fields:
            return
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self._write() as c:
            self._item(item_id)
            c.execute(f"UPDATE items SET {sets} WHERE id = ?", (*fields.values(), item_id))
        self._invalidate()
        log.info("Updated item %s (%s)", item_id, ", ".join(sorted(fields)))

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
            low = self._apply(item_id, counted - item["current_qty"])
        self._invalidate()
        log.info("User %s counted item %s: %d (expected %d)",
                 admin_id, item_id, counted, item["current_qty"])
        self._notify([low] if low else [])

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
            if line.item_id is None and self.is_badge(line.free_text):
                # A badge tapped into the wrong box. History is permanent, so
                # a badge number must never be saved there.
                raise ValidationError("That looks like a badge number. Describe the item in words.")
            if line.item_id is None:
                self._tray(line.tray_number)
        receipt = Receipt(batch_id=uuid.uuid4().hex)
        sign = -1 if action == CHECK_OUT else 1
        with self._write() as c:
            for line in lines:
                if line.item_id is not None:
                    self._item(line.item_id)
                free = (line.free_text or "").strip() or None
                # A catalog item already knows its tray, so only Other lines keep one.
                tray = self._tray(line.tray_number) if line.item_id is None else None
                cur = c.execute(
                    "INSERT INTO transactions (batch_id, user_id, item_id, free_text, tray_number,"
                    " action, qty, needs_review) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (receipt.batch_id, user_id, line.item_id, free, tray, action, line.qty,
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
                    "INSERT INTO transactions (batch_id, user_id, item_id, free_text, tray_number,"
                    " action, qty, reverses_id, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'undo')",
                    (undo_batch, user_id, r["item_id"], r["free_text"], r["tray_number"],
                     OPPOSITE[r["action"]], r["qty"], r["id"]),
                )
                if r["item_id"] is not None:
                    sign = 1 if r["action"] == CHECK_OUT else -1
                    self._apply(r["item_id"], sign * r["qty"])
        self._invalidate()
        log.info("User %s undid batch %s", user_id, batch_id)

    def _holdings(self):
        """Who holds each returnable right now.

        Replays the history in order. A check out adds to the person's hold.
        A check in comes off the returner's own hold first, then off whoever
        has held the item longest, so returning a coworker's drill clears
        their name. A save that was undone and its undo cancel out and are
        skipped.

        Returns {item_id: {user_id: [qty, last_activity]}} with users in the
        order they took the item.
        """
        rows = self.conn.execute(
            """
            SELECT t.item_id, t.user_id, t.action, t.qty, t.created_at
            FROM transactions t JOIN items i ON i.id = t.item_id
            WHERE i.kind = 'returnable' AND t.action IN ('check_out', 'check_in')
              AND t.reverses_id IS NULL
              AND NOT EXISTS (SELECT 1 FROM transactions r WHERE r.reverses_id = t.id)
            ORDER BY t.id
            """
        ).fetchall()
        held = {}
        for r in rows:
            item = held.setdefault(r["item_id"], {})
            if r["action"] == CHECK_OUT:
                entry = item.setdefault(r["user_id"], [0, r["created_at"]])
                entry[0] += r["qty"]
                entry[1] = r["created_at"]
                continue
            left = r["qty"]
            order = ([r["user_id"]] if r["user_id"] in item else []) +                 [u for u in item if u != r["user_id"]]
            for u in order:
                take = min(left, item[u][0])
                item[u][0] -= take
                left -= take
                if item[u][0] == 0:
                    del item[u]
                if not left:
                    break
        return held

    def _users_by_id(self):
        return {u["id"]: u for u in self.conn.execute("SELECT * FROM users")}

    def items_out(self, user_id):
        """Returnable catalog items this user has out right now."""
        held = self._holdings()
        items = {i["id"]: i for i in self.list_items(include_inactive=True)}
        out = []
        for item_id, holders in held.items():
            if user_id in holders:
                row = dict(items[item_id])
                row["out_qty"] = holders[user_id][0]
                out.append(row)
        return sorted(out, key=lambda r: r["name"].lower())

    def frequent_items(self, user_id, days=30, limit=6):
        """Active catalog items this user checked out most in the last days.

        Counts check out lines. Undo rows and lines that were undone do not
        count, and neither do free-text lines. Each row has the items columns
        plus times.
        """
        rows = self.conn.execute(
            """
            SELECT i.*, COUNT(*) AS times
            FROM transactions t JOIN items i ON i.id = t.item_id
            WHERE t.user_id = ? AND t.action = ?
              AND t.reverses_id IS NULL
              AND NOT EXISTS (SELECT 1 FROM transactions r WHERE r.reverses_id = t.id)
              AND t.item_id IS NOT NULL AND i.active = 1
              AND t.created_at >= datetime('now', 'localtime', ?)
            GROUP BY i.id
            ORDER BY times DESC, i.name COLLATE NOCASE
            LIMIT ?
            """,
            (user_id, CHECK_OUT, f"-{int(days)} days", int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]

    def all_items_out(self):
        """Every returnable out right now, with who has it."""
        held = self._holdings()
        items = {i["id"]: i for i in self.list_items(include_inactive=True)}
        users = self._users_by_id()
        out = []
        for item_id, holders in held.items():
            for user_id, (qty, last) in holders.items():
                out.append({"user_name": users[user_id]["name"], "item_name": items[item_id]["name"],
                            "tray_number": items[item_id]["tray_number"], "out_qty": qty,
                            "last_activity": last})
        return sorted(out, key=lambda r: (r["user_name"].lower(), r["item_name"].lower()))

    def who_has(self, item_id):
        """Users holding a returnable item, with how many each."""
        users = self._users_by_id()
        holders = self._holdings().get(item_id, {})
        out = [{"name": users[u]["name"], "out_qty": q} for u, (q, _) in holders.items()]
        return sorted(out, key=lambda r: r["name"].lower())

    # ----------------------------------------------------------- review queue

    def review_queue(self):
        return self.conn.execute(
            """
            SELECT t.*, u.name AS user_name FROM transactions t
            JOIN users u ON u.id = t.user_id
            WHERE t.needs_review = 1
              AND NOT EXISTS (SELECT 1 FROM transactions r WHERE r.reverses_id = t.id)
            ORDER BY t.created_at, t.id
            """
        ).fetchall()

    def _review_row(self, transaction_id):
        """The queued free-text row, or ValidationError if it is not queued
        (already linked, dismissed, or undone)."""
        t = self.conn.execute(
            "SELECT * FROM transactions t WHERE id = ? AND needs_review = 1"
            " AND NOT EXISTS (SELECT 1 FROM transactions r WHERE r.reverses_id = t.id)",
            (transaction_id,),
        ).fetchone()
        if t is None:
            raise ValidationError("That entry is not in the review queue.")
        return t

    def _link(self, t, item_id, add_keywords):
        """Link review row t to an item inside an open save. Returns low stock."""
        item = self._item(item_id)
        self.conn.execute(
            "UPDATE transactions SET item_id = ?, needs_review = 0 WHERE id = ?",
            (item_id, t["id"]),
        )
        sign = -1 if t["action"] == CHECK_OUT else 1
        low = self._apply(item_id, sign * t["qty"])
        if add_keywords and t["free_text"]:
            known = set(words(f"{item['name']} {item['keywords']}"))
            new = [w for w in words(t["free_text"]) if w not in known]
            if new:
                keywords = " ".join(filter(None, [item["keywords"], *dict.fromkeys(new)]))
                self.conn.execute("UPDATE items SET keywords = ? WHERE id = ?", (keywords, item_id))
        return low

    def resolve_review(self, transaction_id, item_id, add_keywords=True):
        """Link a free-text line to a catalog item.

        The line's quantity now applies to the item's count, and the
        free-text words become keywords so the next search finds the item.
        """
        with self._write():
            t = self._review_row(transaction_id)
            low = self._link(t, item_id, add_keywords)
        self._invalidate()
        log.info("Review: linked transaction %s to item %s", transaction_id, item_id)
        self._notify([low] if low else [])

    def create_item_from_review(self, transaction_id, name, kind, tray_number=None, category="",
                                keywords="", min_qty=0, add_keywords=True):
        """Create a catalog item from a review line and link the line to it.

        The item starts at 0 and the line's quantity is then applied, so a
        check in of 6 water bottles gives a new item with 6 on hand. Asking
        for a separate starting count would count them twice. A check out
        line leaves the new item below 0 until someone counts the tray.

        Both steps happen in one save: either the item exists and the line
        is linked, or neither happened.
        """
        name = (name or "").strip()
        if not name:
            raise ValidationError("Item name is required.")
        if kind not in ("returnable", "consumable"):
            raise ValidationError("Kind must be returnable or consumable.")
        if int(min_qty or 0) < 0:
            raise ValidationError("Quantities cannot be negative.")
        tray_number = self._tray(tray_number)
        with self._write() as c:
            t = self._review_row(transaction_id)
            cur = c.execute(
                "INSERT INTO items (name, kind, tray_number, category, keywords, current_qty, min_qty)"
                " VALUES (?, ?, ?, ?, ?, 0, ?)",
                (name, kind, tray_number, (category or "").strip(), (keywords or "").strip(),
                 int(min_qty or 0)),
            )
            item_id = cur.lastrowid
            low = self._link(t, item_id, add_keywords)
        self._invalidate()
        log.info("Review: created item %s (%s) from transaction %s", item_id, name, transaction_id)
        self._notify([low] if low else [])
        return item_id

    def dismiss_review(self, transaction_id):
        """Clear a free-text line that matches no catalog item, such as a
        personal item typed by mistake. The row stays in the log."""
        with self._write() as c:
            self._review_row(transaction_id)
            c.execute("UPDATE transactions SET needs_review = 0 WHERE id = ?", (transaction_id,))
        log.info("Review: dismissed transaction %s", transaction_id)

    # ---------------------------------------------------------------- reports

    def other_line_trend(self):
        """How many saved lines were "Other", this week and last week.

        A week here is the last 7 days, and the 7 before that. An Other line
        still counts as Other after review links it, because what matters is
        that the person could not find the item. Undo rows, the lines they
        reversed, and counts are left out.

        When the Other share drops to a few lines a week, the catalog covers
        what people actually use.
        """
        row = self.conn.execute(
            """
            SELECT
              SUM(CASE WHEN created_at >= datetime('now', 'localtime', '-7 days')
                        AND free_text IS NOT NULL THEN 1 ELSE 0 END),
              SUM(CASE WHEN created_at >= datetime('now', 'localtime', '-7 days') THEN 1 ELSE 0 END),
              SUM(CASE WHEN created_at <  datetime('now', 'localtime', '-7 days')
                        AND free_text IS NOT NULL THEN 1 ELSE 0 END),
              SUM(CASE WHEN created_at <  datetime('now', 'localtime', '-7 days') THEN 1 ELSE 0 END)
            FROM transactions t
            WHERE action IN ('check_out', 'check_in')
              AND reverses_id IS NULL
              AND NOT EXISTS (SELECT 1 FROM transactions r WHERE r.reverses_id = t.id)
              AND created_at >= datetime('now', 'localtime', '-14 days')
            """
        ).fetchone()
        keys = ("this_week_other", "this_week_total", "last_week_other", "last_week_total")
        return {k: (v or 0) for k, v in zip(keys, row)}

    def history(self, limit=200):
        """Most recent transactions first, with names filled in."""
        return self.conn.execute(
            """
            SELECT t.*, u.name AS user_name, COALESCE(i.name, t.free_text) AS item_label
            FROM transactions t
            JOIN users u ON u.id = t.user_id
            LEFT JOIN items i ON i.id = t.item_id
            ORDER BY t.id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()

    def export_csv(self, dest_dir):
        """Write items and transactions CSV files for Excel. Returns the paths."""
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
        paths = {
            "items": dest_dir / f"items-{stamp}.csv",
            "transactions": dest_dir / f"transactions-{stamp}.csv",
        }
        with open(paths["items"], "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "name", "kind", "tray", "category", "keywords",
                        "current_qty", "min_qty", "active"])
            for i in self.list_items(include_inactive=True):
                w.writerow([i["id"], i["name"], i["kind"], i["tray_number"], i["category"],
                            i["keywords"], i["current_qty"], i["min_qty"], i["active"]])
        rows = self.conn.execute(
            """
            SELECT t.*, u.name AS user_name, i.name AS item_name FROM transactions t
            JOIN users u ON u.id = t.user_id LEFT JOIN items i ON i.id = t.item_id
            ORDER BY t.id
            """
        ).fetchall()
        with open(paths["transactions"], "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "created_at", "batch_id", "user", "item", "free_text", "tray", "action",
                        "qty", "needs_review", "reverses_id", "note"])
            for t in rows:
                w.writerow([t["id"], t["created_at"], t["batch_id"], t["user_name"],
                            t["item_name"] or "", t["free_text"] or "",
                            "" if t["tray_number"] is None else t["tray_number"], t["action"], t["qty"],
                            t["needs_review"], t["reverses_id"] or "", t["note"]])
        log.info("Exported CSV to %s", dest_dir)
        return paths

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
