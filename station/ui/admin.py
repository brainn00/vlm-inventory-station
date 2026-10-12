"""Admin screen: review queue, items, users, low stock, history, system."""

from tkinter import ttk

from ..services import self_check
from .core import COLORS, Dialog
from .widgets import Screen, SearchBox, Table, form_dialog

KINDS = ["returnable", "consumable"]
ROLES = ["operator", "admin"]
ACTION_LABELS = {"check_out": "Check out", "check_in": "Check in", "count": "Count"}


def trend_text(t):
    """'Other lines: 4 of 20 this week (20%), 9 of 25 last week (36%). ...'"""
    def part(other, total, label):
        pct = f" ({round(100 * other / total)}%)" if total else ""
        return f"{other} of {total} {label}{pct}"
    return ("Other lines: " + part(t["this_week_other"], t["this_week_total"], "this week") + ", "
            + part(t["last_week_other"], t["last_week_total"], "last week")
            + ". When this stays low, the catalog covers what people use.")


def tray_text(row):
    return "" if row["tray_number"] is None else str(row["tray_number"])


class AdminScreen(Screen):
    def __init__(self, parent, app, tab=0):
        super().__init__(parent, app)
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="Admin", style="Title.TLabel").pack(side="left")
        ttk.Button(top, text="Log out", command=lambda: app.logout()).pack(side="right")
        from .screens import HomeScreen
        ttk.Button(top, text="Back", command=lambda: app.show(HomeScreen)).pack(side="right", padx=8)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, pady=(12, 0))
        self.tabs = [
            ReviewTab(self.nb, self),
            ItemsTab(self.nb, self),
            OutTab(self.nb, self),
            UsersTab(self.nb, self),
            LowStockTab(self.nb, self),
            HistoryTab(self.nb, self),
            SystemTab(self.nb, self),
        ]
        for t in self.tabs:
            self.nb.add(t, text=t.title)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.current_tab().refresh())
        self.nb.select(tab)
        self.refresh_titles()

    def current_tab(self):
        return self.tabs[self.nb.index(self.nb.select())]

    def refresh_titles(self):
        n = len(self.svc.review_queue())
        self.nb.tab(0, text=f"Review ({n})" if n else "Review")
        low = len(self.svc.low_stock())
        self.nb.tab(4, text=f"Low stock ({low})" if low else "Low stock")

    def refresh_all(self):
        self.current_tab().refresh()
        self.refresh_titles()

    def on_fonts_changed(self):
        for t in self.tabs:
            for tbl in getattr(t, "tables", ()):
                tbl.resize()


class Tab(ttk.Frame):
    title = ""

    def __init__(self, nb, screen):
        super().__init__(nb, padding=14)
        self.screen = screen
        self.app = screen.app
        self.svc = screen.svc
        self.tables = []

    def refresh(self):
        pass

    def table(self, parent, columns, **kw):
        t = Table(parent, self.app, columns, **kw)
        self.tables.append(t)
        return t

    def need(self, table, what="a row"):
        row = table.selected()
        if row is None:
            self.app.alert(f"Select {what} first.")
        return row


def item_fields(item=None, name=""):
    item = item or {}
    fields = [
        {"key": "name", "label": "Name", "value": item.get("name", name)},
        {"key": "kind", "label": "Type", "kind": "choice", "options": KINDS,
         "value": item.get("kind", "consumable"),
         "help": "returnable: tracked by person. consumable: tracked by count."},
        {"key": "tray_number", "label": "Tray", "kind": "int", "value": item.get("tray_number")},
        {"key": "category", "label": "Category", "value": item.get("category", "")},
        {"key": "keywords", "label": "Search words", "value": item.get("keywords", ""),
         "help": "Other names people use."},
        {"key": "min_qty", "label": "Reorder below", "kind": "int", "value": item.get("min_qty", 0),
         "help": "0 = no low-stock alert."},
    ]
    if not item:
        fields.append({"key": "current_qty", "label": "On hand now", "kind": "int", "value": 0})
    return fields


def open_item_form(tab, item=None, name="", after=None):
    """Add or edit an item. after(item_id) runs once the save succeeds."""
    svc, app = tab.svc, tab.app

    def submit(v):
        v["min_qty"] = v["min_qty"] or 0
        ok, result = _try(lambda: (
            svc.update_item(item["id"], **{k: v[k] for k in
                                           ("name", "kind", "tray_number", "category", "keywords", "min_qty")})
            if item else
            svc.create_item(v["name"], v["kind"], tray_number=v["tray_number"], category=v["category"],
                            keywords=v["keywords"], current_qty=v["current_qty"] or 0, min_qty=v["min_qty"])
        ))
        if not ok:
            return result
        if after:
            after(item["id"] if item else result)
        tab.screen.refresh_all()
        return None

    form_dialog(app, "Edit item" if item else "New item", item_fields(dict(item) if item else None, name), submit)


def _try(fn):
    """Run fn. Return (True, result) or (False, message) for form dialogs."""
    from ..services import BusyError, ValidationError
    try:
        return True, fn()
    except (ValidationError, BusyError) as e:
        return False, str(e)


# ------------------------------------------------------------------ review

class ReviewTab(Tab):
    title = "Review"

    def __init__(self, nb, screen):
        super().__init__(nb, screen)
        ttk.Label(self, text="Lines typed under \"Other\". Link each one to a catalog item. "
                             "Its quantity then counts, and its words become search words.",
                  style="Muted.TLabel", wraplength=1100).pack(anchor="w")
        self.trend = ttk.Label(self, style="Bold.TLabel", wraplength=1100)
        self.trend.pack(anchor="w", pady=(2, 8))
        row = ttk.Frame(self, padding=(0, 10, 0, 0))
        row.pack(side="bottom", fill="x")
        self.queue = self.table(self, [
            ("when", "When", 17, "w"), ("who", "Who", 14, "w"), ("action", "Action", 10, "w"),
            ("qty", "Qty", 5, "center"), ("tray", "Tray", 6, "center"),
            ("text", "What they typed", 30, "w"),
        ], height=4)
        self.queue.pack(fill="both", expand=True)
        self.queue.tree.bind("<<TreeviewSelect>>", lambda e: self._prefill())

        pick = ttk.Frame(self, padding=(0, 12, 0, 0))
        pick.pack(fill="both", expand=True)
        ttk.Label(pick, text="Match to catalog item:", style="Bold.TLabel").pack(anchor="w")
        self.search = SearchBox(pick, self.app, self._search)
        self.search.pack(fill="x", pady=(4, 6))
        self.items = self.table(pick, [("name", "Item", 30, "w"), ("tray", "Tray", 6, "center"),
                                       ("kind", "Type", 11, "w")], height=3)
        self.items.pack(fill="both", expand=True)
        self.keywords = ttk.Checkbutton(row, text="Add the typed words as search words")
        self.keywords.state(["selected", "!alternate"])
        self.keywords.pack(side="left")
        ttk.Button(row, text="Dismiss (not inventory)", command=self.dismiss).pack(side="right")
        ttk.Button(row, text="New item from this line...", command=self.new_item).pack(side="right", padx=8)
        ttk.Button(row, text="Link to selected item", style="Primary.TButton",
                   command=self.link).pack(side="right")
        self.refresh()

    def refresh(self):
        self.queue.fill(self.svc.review_queue(), lambda t: (
            t["created_at"][:16], t["user_name"], ACTION_LABELS[t["action"]], t["qty"],
            "" if t["tray_number"] is None else t["tray_number"], t["free_text"]))
        self.trend.configure(text=trend_text(self.svc.other_line_trend()))
        self.queue.select_first()
        self._prefill()

    def _prefill(self):
        t = self.queue.selected()
        self.search.var.set(t["free_text"] if t else "")

    def _search(self, text):
        # Match on any word, so "orange high temp tape" still suggests Kapton tape.
        found = self.svc.catalog().search_any(text, limit=200) if text.strip() else self.svc.search("", 500)
        self.items.fill(found, lambda i: (i["name"], tray_text(i), i["kind"]))
        self.items.select_first()

    def link(self, item_id=None):
        t = self.need(self.queue, "a line to review")
        if t is None:
            return
        if item_id is None:
            item = self.need(self.items, "the matching catalog item")
            if item is None:
                return
            item_id = item["id"]
        ok, _ = self.app.call(self.svc.resolve_review, t["id"], item_id,
                              add_keywords=self.keywords.instate(["selected"]))
        if ok:
            self.screen.refresh_all()

    def new_item(self):
        t = self.need(self.queue, "a line to review")
        if t is None:
            return
        add_keywords = self.keywords.instate(["selected"])
        if t["action"] == "check_out":
            # The item starts at 0, so a line that took items leaves it below 0.
            text = (f"This line took {t['qty']}, so the item starts at -{t['qty']}. "
                    "Use Items > Count to enter what is in the tray now.")
        else:
            text = (f"The item starts with the {t['qty']} put in on this line. "
                    "Use Items > Count later if the tray holds a different number.")

        def submit(v):
            ok, msg = _try(lambda: self.svc.create_item_from_review(
                t["id"], v["name"], v["kind"], tray_number=v["tray_number"], category=v["category"],
                keywords=v["keywords"], min_qty=v["min_qty"] or 0, add_keywords=add_keywords))
            if not ok:
                return msg
            self.screen.refresh_all()
            return None

        # No "On hand now" box: the line's quantity sets the starting count.
        fields = [f for f in item_fields(name=t["free_text"].capitalize()) if f["key"] != "current_qty"]
        for f in fields:
            if f["key"] == "tray_number":
                f["value"] = t["tray_number"]
        form_dialog(self.app, "New item from this line", fields, submit, submit_label="Create and link",
                    text=text)

    def dismiss(self):
        t = self.need(self.queue, "a line to review")
        if t is not None:
            def apply():
                ok, _ = self.app.call(self.svc.dismiss_review, t["id"])
                if ok:
                    self.screen.refresh_all()

            self.app.confirm(f"Dismiss \"{t['free_text']}\"? It stays in the history but changes no count.",
                             apply, yes="Dismiss")


# ------------------------------------------------------------------- items

class ItemsTab(Tab):
    title = "Items"

    def __init__(self, nb, screen):
        super().__init__(nb, screen)
        self.show_inactive = False
        self.search = SearchBox(self, self.app, lambda t: self.refresh(),
                                hint="Filter by name, search words, tray:N or cat:NAME")
        self.search.pack(fill="x")
        self.list = self.table(self, [
            ("name", "Name", 28, "w"), ("kind", "Type", 11, "w"), ("tray", "Tray", 6, "center"),
            ("cat", "Category", 18, "w"), ("qty", "On hand", 10, "center"),
            ("min", "Reorder below", 15, "center"), ("active", "Active", 8, "center"),
        ], height=6, on_activate=self.edit)
        row = ttk.Frame(self)
        row.pack(side="bottom", fill="x")
        self.list.pack(fill="both", expand=True, pady=10)
        ttk.Button(row, text="New item...", style="Primary.TButton", command=lambda: open_item_form(self)).pack(side="left")
        ttk.Button(row, text="Edit...", command=self.edit).pack(side="left", padx=8)
        ttk.Button(row, text="Count...", command=self.count).pack(side="left")
        ttk.Button(row, text="Who has it?", command=self.who).pack(side="left", padx=8)
        ttk.Button(row, text="Activate / Deactivate", command=self.toggle).pack(side="left")
        self.inactive_btn = ttk.Checkbutton(row, text="Show inactive", command=self._toggle_inactive)
        self.inactive_btn.state(["!alternate"])
        self.inactive_btn.pack(side="right")
        self.refresh()

    def _toggle_inactive(self):
        self.show_inactive = self.inactive_btn.instate(["selected"])
        self.refresh()

    def refresh(self):
        text = self.search.get().strip()
        if text:
            from ..search import Catalog
            rows = Catalog(self.svc.list_items(include_inactive=self.show_inactive)).search(text)
        else:
            rows = [dict(r) for r in self.svc.list_items(include_inactive=self.show_inactive)]
        self.list.fill(rows, lambda i: (
            i["name"], i["kind"], tray_text(i), i["category"], i["current_qty"],
            i["min_qty"] or "", "yes" if i["active"] else "no"),
            tags=lambda i: ("warn",) if (i["kind"] == "consumable" and i["min_qty"]
                                         and i["current_qty"] < i["min_qty"]) else
            (("muted",) if not i["active"] else ()))

    def edit(self):
        item = self.need(self.list, "an item")
        if item:
            open_item_form(self, item)

    def count(self):
        item = self.need(self.list, "an item")
        if item is None:
            return

        def submit(v):
            if v["counted"] is None:
                return "Enter the number you counted."
            ok, msg = _try(lambda: self.svc.count_item(item["id"], v["counted"], self.app.user["id"]))
            if not ok:
                return msg
            self.screen.refresh_all()
            return None

        form_dialog(self.app, f"Count: {item['name']}", [
            {"key": "counted", "label": "Counted in tray", "kind": "int"},
        ], submit, text=f"Records say {item['current_qty']}. Count what is physically in tray "
                        f"{tray_text(item) or '?'} and enter it. The record is kept.")

    def who(self):
        item = self.need(self.list, "an item")
        if item is None:
            return
        rows = self.svc.who_has(item["id"])
        text = "\n".join(f"{r['name']}: {r['out_qty']}" for r in rows) or "Nobody has this checked out."
        self.app.alert(text, title=f"Who has: {item['name']}")

    def toggle(self):
        item = self.need(self.list, "an item")
        if item is None:
            return
        if item["active"]:
            self.app.confirm(f"Deactivate \"{item['name']}\"? It disappears from search. History is kept.",
                             lambda: self._set_active(item, 0), yes="Deactivate", danger=True)
        else:
            self._set_active(item, 1)

    def _set_active(self, item, active):
        ok, _ = self.app.call(self.svc.update_item, item["id"], active=active)
        if ok:
            self.screen.refresh_all()


# --------------------------------------------------------------- who has what

class OutTab(Tab):
    title = "Who has what"

    def __init__(self, nb, screen):
        super().__init__(nb, screen)
        ttk.Label(self, text="Returnable items checked out right now.", style="Muted.TLabel").pack(anchor="w")
        self.list = self.table(self, [
            ("who", "Who", 18, "w"), ("item", "Item", 28, "w"), ("tray", "Tray", 6, "center"),
            ("qty", "Qty", 5, "center"), ("since", "Last activity", 17, "w"),
        ], height=8)
        self.list.pack(fill="both", expand=True, pady=10)
        self.refresh()

    def refresh(self):
        self.list.fill(self.svc.all_items_out(), lambda r: (
            r["user_name"], r["item_name"], tray_text(r), r["out_qty"], r["last_activity"][:16]))


# ------------------------------------------------------------------- users

class UsersTab(Tab):
    title = "Users"

    def __init__(self, nb, screen):
        super().__init__(nb, screen)
        self.list = self.table(self, [
            ("name", "Name", 22, "w"), ("role", "Role", 10, "w"), ("email", "Email", 26, "w"),
            ("badge", "Badge", 10, "center"), ("active", "Active", 7, "center"),
        ], height=6, on_activate=self.edit)
        ttk.Label(self, text="Badge numbers are hidden. Only the last 2 digits show.",
                  style="Muted.TLabel").pack(side="bottom", anchor="w", pady=(10, 0))
        row = ttk.Frame(self)
        row.pack(side="bottom", fill="x")
        ttk.Button(row, text="Enroll new user...", style="Primary.TButton", command=self.enroll).pack(side="left")
        ttk.Button(row, text="Edit...", command=self.edit).pack(side="left", padx=8)
        ttk.Button(row, text="Activate / Deactivate", command=self.toggle).pack(side="left")
        self.list.pack(fill="both", expand=True, pady=(0, 10))
        self.refresh()

    def refresh(self):
        self.list.fill(self.svc.list_users(), lambda u: (
            u["name"], u["role"], u["email"], "••" + u["badge_id"][-2:],
            "yes" if u["active"] else "no"),
            tags=lambda u: () if u["active"] else ("muted",))

    def enroll(self):
        def submit(v):
            ok, msg = _try(lambda: self.svc.enroll_user(v["badge"], v["name"], v["email"], v["role"]))
            if not ok:
                return msg
            self.refresh()
            return None

        form_dialog(self.app, "Enroll new user", [
            {"key": "name", "label": "Name"},
            {"key": "email", "label": "Email (optional)"},
            {"key": "role", "label": "Role", "kind": "choice", "options": ROLES, "value": "operator"},
            {"key": "badge", "label": "Badge", "kind": "secret", "help": "Click here, then tap their badge."},
        ], submit, submit_label="Enroll")

    def edit(self):
        user = self.need(self.list, "a user")
        if user is None:
            return

        def submit(v):
            ok, msg = _try(lambda: self.svc.update_user(
                user["id"], name=v["name"], email=v["email"], role=v["role"],
                badge_id=v["badge"] or None))
            if not ok:
                return msg
            self.app.refresh_user()
            if self.app.user is None or self.app.user["role"] != "admin":
                self.app.logout("Your admin access changed. Please log in again.")
                return None
            self.refresh()
            return None

        form_dialog(self.app, f"Edit user: {user['name']}", [
            {"key": "name", "label": "Name", "value": user["name"]},
            {"key": "email", "label": "Email", "value": user["email"]},
            {"key": "role", "label": "Role", "kind": "choice", "options": ROLES, "value": user["role"]},
            {"key": "badge", "label": "New badge", "kind": "secret", "help": "Leave blank to keep the current badge."},
        ], submit)

    def toggle(self):
        user = self.need(self.list, "a user")
        if user is None:
            return

        def apply():
            ok, _ = self.app.call(self.svc.set_user_active, user["id"], not user["active"])
            if ok:
                self.app.refresh_user()
                if self.app.user is None:
                    self.app.logout("Your account was deactivated.")
                    return
                self.refresh()

        if user["active"]:
            self.app.confirm(f"Deactivate {user['name']}? Their badge will stop working. History is kept.",
                             apply, yes="Deactivate", danger=True)
        else:
            apply()


# --------------------------------------------------------------- low stock

class LowStockTab(Tab):
    title = "Low stock"

    def __init__(self, nb, screen):
        super().__init__(nb, screen)
        ttk.Label(self, text="Consumables below their reorder level.", style="Muted.TLabel").pack(anchor="w")
        self.list = self.table(self, [
            ("name", "Item", 30, "w"), ("tray", "Tray", 6, "center"), ("qty", "On hand", 10, "center"),
            ("min", "Reorder below", 15, "center"),
        ], height=6)
        ttk.Button(self, text="Email this list now", command=self.email).pack(side="bottom", anchor="w")
        self.list.pack(fill="both", expand=True, pady=10)
        self.refresh()

    def refresh(self):
        self.list.fill(self.svc.low_stock(), lambda i: (i["name"], tray_text(i), i["current_qty"], i["min_qty"]))

    def email(self):
        rows = [dict(r) for r in self.svc.low_stock()]
        if not rows:
            self.app.alert("Nothing is low right now.")
            return
        if not self.app.settings.email_enabled:
            self.app.alert("Email is not set up in config.ini. The list was written to the log instead.")
        self.svc.notifier.send_low_stock(rows)
        if self.app.settings.email_enabled:
            self.app.alert("Sending. Check logs/station.log if it does not arrive.")


# ----------------------------------------------------------------- history

class HistoryTab(Tab):
    title = "History"

    def __init__(self, nb, screen):
        super().__init__(nb, screen)
        ttk.Label(self, text="Last 300 records, newest first. Records are never deleted.",
                  style="Muted.TLabel").pack(anchor="w")
        self.list = self.table(self, [
            ("when", "When", 17, "w"), ("who", "Who", 14, "w"), ("action", "Action", 10, "w"),
            ("qty", "Qty", 5, "center"), ("item", "Item", 28, "w"), ("note", "Note", 18, "w"),
        ], height=8)
        self.list.pack(fill="both", expand=True, pady=10)

    def refresh(self):
        def note(t):
            parts = []
            if t["reverses_id"]:
                parts.append("undo")
            elif t["note"]:
                parts.append(t["note"])
            if t["needs_review"]:
                parts.append("needs review")
            elif t["free_text"] and t["item_id"]:
                parts.append(f"typed: {t['free_text']}")
            return ", ".join(parts)

        self.list.fill(self.svc.history(300), lambda t: (
            t["created_at"][:16], t["user_name"], ACTION_LABELS[t["action"]], t["qty"],
            t["item_label"] if t["item_id"] else f"Other: {t['item_label']}", note(t)))


# ------------------------------------------------------------------ system

class _NoEmailCheck:
    def check(self):
        return True, "skipped"


class SystemTab(Tab):
    title = "System"

    def __init__(self, nb, screen):
        super().__init__(nb, screen)
        s = self.app.settings
        info = [
            ("Database", s.db_path), ("Backups", f"{s.backup_dir} (keep {s.backup_keep})"),
            ("Logs", s.log_dir), ("Email", ", ".join(s.to_addrs) if s.email_enabled else "not set up"),
            ("Idle logout", f"{s.idle_timeout_seconds} s"), ("Undo window", f"{s.undo_seconds} s"),
        ]
        grid = ttk.Frame(self)
        grid.pack(anchor="w")
        for r, (k, v) in enumerate(info):
            ttk.Label(grid, text=k, style="Bold.TLabel").grid(row=r, column=0, sticky="w", padx=(0, 16), pady=3)
            ttk.Label(grid, text=str(v)).grid(row=r, column=1, sticky="w", pady=3)
        row = ttk.Frame(self, padding=(0, 20, 0, 0))
        row.pack(anchor="w")
        ttk.Button(row, text="Run self-check", command=self.check).pack(side="left")
        ttk.Button(row, text="Back up now", command=self.backup).pack(side="left", padx=8)
        ttk.Button(row, text="Export CSV", command=self.export).pack(side="left")
        ttk.Button(row, text="Toggle full screen", command=self.fullscreen).pack(side="left", padx=8)
        ttk.Button(row, text="Exit app", style="Danger.TButton", command=self.exit_app).pack(side="left", padx=(24, 0))

    def check(self):
        """Run the self-check. The email test can take 10 s, so it runs on a
        worker thread and the screen stays responsive."""
        import threading
        results = [r for r in self_check(self.app.settings, self.svc.conn, _NoEmailCheck())
                   if r[0] != "email"]
        box = {}
        worker = threading.Thread(target=lambda: box.update(email=self.svc.notifier.check()), daemon=True)
        worker.start()
        self.app.alert("Checking email...", title="Self-check")

        def finish():
            if not self.winfo_exists():
                return
            if worker.is_alive():
                self.after(200, finish)
                return
            ok, detail = box.get("email", (False, "check failed"))
            lines = results + [("email", ok, detail)]
            self.app.close_dialogs()
            self.app.alert("\n".join(f"{'OK  ' if o else 'FAIL'}  {n}: {d}" for n, o, d in lines),
                           title="Self-check")

        self.after(200, finish)

    def backup(self):
        s = self.app.settings
        try:
            target = self.svc.backup(s.backup_dir, s.backup_keep)
        except OSError as e:
            self.app.alert(f"Backup failed: {e}", kind="error")
            return
        self.app.alert(f"Backup written to\n{target}")

    def export(self):
        try:
            paths = self.svc.export_csv(self.app.settings.export_dir)
        except OSError as e:
            self.app.alert(f"Export failed: {e}", kind="error")
            return
        self.app.alert("Wrote:\n" + "\n".join(str(p) for p in paths.values()))

    def fullscreen(self):
        root = self.app.root
        root.attributes("-fullscreen", not root.attributes("-fullscreen"))

    def exit_app(self):
        self.app.confirm("Close the station? Task Scheduler restarts it at the next trigger.",
                         self.app.root.destroy, yes="Exit", danger=True)
