"""Operator screens: badge, home, cart (check out and check in), confirmation."""

import tkinter as tk
from tkinter import ttk

from ..search import words as search_words
from ..services import CHECK_IN, CHECK_OUT, BusyError, CartLine, ValidationError
from .core import COLORS
from .widgets import Screen, SearchBox, Table, form_dialog

USUAL_NAME_MAX = 22
SEARCH_HINT = "Type to search. Try: drill, gloves, tray:3, cat:ppe. Press Enter to add the top match."


def item_label(item):
    return item["name"]


def other_label(line):
    """Cart text for an Other line: 'Other: water bottles (tray 4)'."""
    tray = f" (tray {line['tray']})" if line.get("tray") else ""
    return f"Other: {line['free_text']}{tray}"


def tray_label(item):
    return "" if item["tray_number"] is None else str(item["tray_number"])


# ------------------------------------------------------------------ badge

class IdleScreen(Screen):
    """Waits for a badge tap. The reader types the number and presses Enter."""

    def __init__(self, parent, app, message=None):
        super().__init__(parent, app)
        self._msg_job = None
        center = ttk.Frame(self)
        center.place(relx=0.5, rely=0.42, anchor="center")
        ttk.Label(center, text="VLM Inventory", style="Title.TLabel").pack()
        ttk.Label(center, text="Tap your badge", style="Huge.TLabel").pack(pady=(30, 20))
        self.badge_var = tk.StringVar()
        self.entry = ttk.Entry(center, textvariable=self.badge_var, show="•",
                               justify="center", width=18, font=app.fonts["big"])
        self.entry.pack(ipady=6)
        self.entry.bind("<Return>", lambda e: self.submit_badge())
        ttk.Label(center, text="No reader? Type your badge number and press Enter.",
                  style="Muted.TLabel").pack(pady=(8, 0))
        self.message = tk.Label(center, text="", bg=COLORS["bg"], fg=COLORS["text"],
                                font=app.fonts["big"], padx=20, pady=12, wraplength=900)
        self.message.pack(pady=(30, 0))
        if message:
            self.show_message(message, "info")

    def on_show(self):
        self.entry.focus_set()
        if self.app.settings.fullscreen:
            self.entry.focus_force()
        self._keep_focus()

    def _keep_focus(self):
        # A badge tap must always land in the entry, even if someone tapped
        # elsewhere on the screen first.
        if not self.winfo_exists():
            return
        if not self.app.dialogs and self.focus_get() is not self.entry:
            self.entry.focus_set()
        self.after(700, self._keep_focus)

    def show_message(self, text, kind="info"):
        bg = {"error": COLORS["error_bg"], "info": COLORS["info_bg"]}[kind]
        self.message.configure(text=text, bg=bg)
        if self._msg_job:
            self.after_cancel(self._msg_job)
        self._msg_job = self.after(8000, lambda: self.message.configure(text="", bg=COLORS["bg"]))

    def submit_badge(self, badge=None):
        badge = (self.badge_var.get() if badge is None else badge).strip()
        self.badge_var.set("")
        if not badge:
            return
        user = self.svc.user_by_badge(badge)
        if user is None:
            self.show_message("Badge not recognized. See an admin to enroll.", "error")
            return
        self.app.login(user)


# ------------------------------------------------------------------- home

class HomeScreen(Screen):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        user = app.user
        ttk.Label(self, text=f"Hi, {user['name'].split()[0]}", style="Title.TLabel").pack(anchor="w")
        ttk.Label(self, text="What do you need to do?", style="Big.TLabel").pack(anchor="w", pady=(4, 24))

        grid = ttk.Frame(self)
        grid.pack(fill="x")
        self.out_btn = ttk.Button(grid, text="Check Out\ntake items", style="BigPrimary.TButton",
                                  command=lambda: app.show(CartScreen, mode=CHECK_OUT))
        self.in_btn = ttk.Button(grid, text="Check In\nreturn or add items", style="BigGood.TButton",
                                 command=lambda: app.show(CartScreen, mode=CHECK_IN))
        self.out_btn.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        self.in_btn.grid(row=0, column=1, sticky="nsew", padx=(0, 16))
        col = 2
        if user["role"] == "admin":
            n = len(self.svc.review_queue())
            label = "Admin" + (f"\n{n} to review" if n else "\n")
            from .admin import AdminScreen
            ttk.Button(grid, text=label, style="Big.TButton",
                       command=lambda: app.show(AdminScreen)).grid(row=0, column=col, sticky="nsew", padx=(0, 16))
            col += 1
        ttk.Button(grid, text="Log out\n", style="Big.TButton",
                   command=lambda: app.logout()).grid(row=0, column=col, sticky="nsew")
        for c in range(col + 1):
            grid.columnconfigure(c, weight=1, uniform="home")

        out = self.svc.items_out(user["id"])
        box = ttk.Frame(self, padding=(0, 30, 0, 0))
        box.pack(fill="both", expand=True)
        if out:
            ttk.Label(box, text="You have these out:", style="Bold.TLabel").pack(anchor="w")
            for i in out:
                ttk.Label(box, text=f"  {i['out_qty']} x {i['name']}  (tray {tray_label(i) or '?'})").pack(anchor="w")
        else:
            ttk.Label(box, text="You have nothing checked out.", style="Muted.TLabel").pack(anchor="w")

    def on_show(self):
        self.out_btn.focus_set()


# ------------------------------------------------------------------- cart

class CartScreen(Screen):
    """Check out or check in. Search the catalog, build a cart, save once.

    Check in also lists the returnables this user has out, with a tick box
    for each, so returning the usual things takes one tap.
    """

    def __init__(self, parent, app, mode=CHECK_OUT, cart=None):
        super().__init__(parent, app)
        self.mode = mode
        self.cart = []          # dicts: item (dict or None), free_text, qty
        self.saving = False
        self.out_vars = {}
        checking_out = mode == CHECK_OUT

        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="Check Out" if checking_out else "Check In", style="Title.TLabel").pack(side="left")
        ttk.Button(top, text="Cancel", command=self.cancel).pack(side="right")
        ttk.Label(self, text=("Find each item you are taking and add it to your cart."
                              if checking_out else
                              "Tick what you are returning, or search for what you are putting in."),
                  style="Muted.TLabel").pack(anchor="w", pady=(2, 12))

        self.usual_row = None
        self.usual_buttons = []
        if checking_out:
            self._build_usual_row(app)

        main = ttk.Frame(self)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=3, uniform="cart")
        main.columnconfigure(1, weight=2, uniform="cart")
        main.rowconfigure(0, weight=1)

        left = ttk.Frame(main)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 20))

        if not checking_out:
            self.items_out = [dict(r) for r in self.svc.items_out(app.user["id"])]
            box = ttk.LabelFrame(left, text=" You have these out ", padding=10)
            box.pack(fill="x", pady=(0, 12))
            if self.items_out:
                for item in self.items_out:
                    var = tk.BooleanVar(value=False)
                    self.out_vars[item["id"]] = var
                    ttk.Checkbutton(
                        box, variable=var,
                        text=f"{item['out_qty']} x {item['name']}   (tray {tray_label(item) or '?'})",
                        command=lambda it=item, v=var: self.toggle_out(it, v.get()),
                    ).pack(anchor="w", pady=2)
            else:
                ttk.Label(box, text="Nothing checked out under your name.", style="Muted.TLabel").pack(anchor="w")

        self.search = SearchBox(left, app, self.update_results, hint=SEARCH_HINT,
                                on_enter=self.add_top_result)
        self.search.pack(fill="x")
        self.search.entry.bind("<Down>", lambda e: self._focus_results())
        self.results = Table(left, app, [
            ("name", "Item", 30, "w"),
            ("tray", "Tray", 6, "center"),
            ("kind", "Type", 11, "w"),
            ("qty", "On hand", 10, "center"),
        ], height=4, on_activate=self.add_selected_result)
        row = ttk.Frame(left)
        row.pack(side="bottom", fill="x")
        ttk.Button(row, text="Add selected", style="Primary.TButton",
                   command=self.add_selected_result).pack(side="left")
        ttk.Button(row, text="Not in the list? Add \"Other\"...",
                   command=self.add_other).pack(side="left", padx=10)
        self.results.pack(fill="both", expand=True, pady=(10, 8))

        right = ttk.Frame(main)
        right.grid(row=0, column=1, sticky="nsew")
        ttk.Label(right, text="Your cart", style="Big.TLabel").pack(anchor="w")
        self.cart_table = Table(right, app, [
            ("name", "Item", 26, "w"),
            ("qty", "Qty", 5, "center"),
        ], height=4)
        self.save_btn = ttk.Button(right, style="BigGood.TButton", command=self.save)
        self.save_btn.pack(side="bottom", fill="x", pady=(16, 0))
        qrow = ttk.Frame(right)
        qrow.pack(side="bottom", fill="x")
        ttk.Button(qrow, text="−  Less", command=lambda: self.change_qty(-1)).pack(side="left")
        ttk.Button(qrow, text="+  More", command=lambda: self.change_qty(1)).pack(side="left", padx=8)
        ttk.Button(qrow, text="Remove", command=self.remove_line).pack(side="right")
        self.cart_table.pack(fill="both", expand=True, pady=(6, 8))

        self.update_results("")
        if cart:
            self.cart = [dict(l) for l in cart]
        self.refresh_cart()

    def on_show(self):
        self.search.focus()

    # ------------------------------------------------------------- my usual

    @staticmethod
    def _usual_text(item, max_chars=USUAL_NAME_MAX):
        """Button text: the name cut to fit, then the tray."""
        name = item["name"]
        if len(name) > max_chars:
            name = name[:max_chars - 1].rstrip() + "\u2026"
        tray = tray_label(item)
        return f"{name}\ntray {tray}" if tray else name

    def _build_usual_row(self, app):
        """Buttons for the items this user takes most. Hidden when there are none.

        The buttons share the row width equally, and names are cut to fit
        that width, so six long names never push a button off the screen.
        """
        items = self.svc.frequent_items(app.user["id"])
        self.usual_buttons = []
        if not items:
            return
        ttk.Style(self).configure("Usual.TButton", padding=(8, 8), font=app.fonts["bold"])
        self.usual_row = ttk.Frame(self)
        self.usual_row.pack(fill="x", pady=(0, 10))
        label = ttk.Label(self.usual_row, text="My usual:", style="Big.TLabel")
        label.grid(row=0, column=0, padx=(0, 12), sticky="w")
        # The window may not be drawn yet (tests), so fall back to 1280.
        width = app.root.winfo_width() if app.root.winfo_width() > 200 else 1280
        free = width - 40 - app.fonts["big"].measure("My usual:") - 12 - 8 * len(items)
        per_button = free // len(items)
        max_chars = max(8, min(USUAL_NAME_MAX, per_button // app.fonts["bold"].measure("0") - 2))
        for col, item in enumerate(items, start=1):
            btn = ttk.Button(self.usual_row, text=self._usual_text(item, max_chars), style="Usual.TButton",
                             width=1, command=lambda it=item: self.add_item(it))
            btn.grid(row=0, column=col, sticky="ew", padx=(0, 8))
            self.usual_row.columnconfigure(col, weight=1, uniform="usual")
            self.usual_buttons.append(btn)

    # --------------------------------------------------------------- search

    def update_results(self, text):
        found = self.svc.search(text, limit=60)
        self.results.fill(
            found,
            lambda i: (i["name"], tray_label(i), i["kind"], i["current_qty"]),
            tags=lambda i: ("warn",) if self.mode == CHECK_OUT and i["current_qty"] <= 0 else (),
        )
        if found and text:
            self.results.select_first()

    def _focus_results(self):
        self.results.tree.focus_set()
        self.results.select_first()

    def add_top_result(self):
        if not self.search.get().strip():
            return
        item = self.results.selected() or (self.results.rows[0] if self.results.rows else None)
        if item is None:
            if self.search.get().strip():
                self.add_other(prefill=self.search.get().strip())
            return
        self.add_item(item)

    def add_selected_result(self):
        item = self.results.selected()
        if item is None:
            self.app.alert("Pick an item from the list first.")
            return
        self.add_item(item)

    # ----------------------------------------------------------------- cart

    def add_item(self, item, qty=1):
        item = dict(item)
        for line in self.cart:
            if line["item"] and line["item"]["id"] == item["id"]:
                line["qty"] += qty
                break
        else:
            self.cart.append({"item": item, "free_text": None, "qty": qty})
        self.search.clear()
        self.search.focus()
        self.refresh_cart(select_id=item["id"])

    def add_other(self, prefill=""):
        def submit(values):
            text, qty, tray = values["text"], values["qty"], values["tray"]
            if not text:
                return "Describe the item, for example \"blue painter's tape\"."
            if self.svc.is_badge(text):
                return "That looks like a badge number. Describe the item in words."
            if not qty or qty < 1:
                return "How many must be 1 or more."
            if tray is not None and tray < 1:
                return "Tray must be 1 or more, or leave it blank."
            self.cart.append({"item": None, "free_text": text, "qty": qty, "tray": tray})
            self.search.clear()
            self.refresh_cart()
            return None

        def after_build(dialog, body, holders):
            self._build_suggestions(dialog, body, holders)

        form_dialog(self.app, "Item not in the list", [
            {"key": "text", "label": "What is it?", "value": prefill},
            {"key": "qty", "label": "How many?", "kind": "int", "value": 1},
            {"key": "tray", "label": "Which tray?", "kind": "int",
             "help": "Optional. The tray number on the VLM screen."},
        ], submit, submit_label="Add to cart", after_build=after_build,
            text="Describe it in your own words. An admin will match it to the catalog later.")

    def other_suggestions(self, text):
        """Up to 3 catalog items the Other text may really mean.

        Every typed word matching wins. Otherwise an item must match at least
        half of the meaningful words: "solder wire" suggests solder, "blue
        tape" suggests tape, but one hit out of three words shows nothing.
        Words under 3 letters ("in", "of") are skipped, because they appear
        inside almost every name.
        """
        text = text.strip()
        if not text:
            return []
        catalog = self.svc.catalog()
        found = catalog.search(text, limit=3)
        if found:
            return found
        meaningful = list(dict.fromkeys(w for w in search_words(text) if len(w) >= 3))
        if not meaningful:
            return []
        need = (len(meaningful) + 1) // 2
        return catalog.search_any(" ".join(meaningful), limit=3, min_hits=need)

    def _build_suggestions(self, dialog, body, holders):
        """Add the "Did you mean:" tap targets under the Other fields."""
        area = ttk.Frame(body, style="Panel.TFrame")
        area.grid(row=len(holders), column=0, columnspan=3, sticky="ew")
        text_var, qty_var = holders["text"][0], holders["qty"][0]

        def pick(item):
            try:
                qty = int(qty_var.get().strip())
            except ValueError:
                qty = 1
            dialog.close()
            self.add_item(item, qty if qty >= 1 else 1)

        def refresh(*_):
            for child in area.winfo_children():
                child.destroy()
            items = self.other_suggestions(text_var.get())
            if not items:
                return
            ttk.Label(area, text="Did you mean:", style="Bold.TLabel",
                      background=COLORS["panel"]).pack(anchor="w", pady=(10, 4))
            for item in items:
                label = item["name"]
                if item.get("tray_number") is not None:
                    label += f"   (tray {item['tray_number']})"
                ttk.Button(area, text=label, command=lambda item=item: pick(item)).pack(
                    fill="x", pady=3, ipady=10)

        text_var.trace_add("write", refresh)
        refresh()

    def toggle_out(self, item, on):
        self.cart = [l for l in self.cart if not (l["item"] and l["item"]["id"] == item["id"])]
        if on:
            self.cart.append({"item": item, "free_text": None, "qty": item["out_qty"]})
        self.refresh_cart(select_id=item["id"] if on else None)

    def refresh_cart(self, select_id=None):
        self.cart_table.fill(
            self.cart,
            lambda l: (l["item"]["name"] if l["item"] else other_label(l), l["qty"]),
            tags=lambda l: () if l["item"] else ("muted",),
        )
        for i, line in enumerate(self.cart):
            if select_id is not None and line["item"] and line["item"]["id"] == select_id:
                self.cart_table.tree.selection_set(str(i))
                self.cart_table.tree.see(str(i))
        for item_id, var in self.out_vars.items():
            var.set(any(l["item"] and l["item"]["id"] == item_id for l in self.cart))
        n = sum(l["qty"] for l in self.cart)
        verb = "check out" if self.mode == CHECK_OUT else "check in"
        self.save_btn.configure(text=f"Save {verb} ({n} item{'s' if n != 1 else ''})",
                                state="normal" if self.cart and not self.saving else "disabled")

    def _selected_line(self):
        line = self.cart_table.selected()
        if line is None and len(self.cart) == 1:
            line = self.cart[0]
        if line is None:
            self.app.alert("Tap a line in your cart first.")
        return line

    def change_qty(self, step):
        line = self._selected_line()
        if line is None:
            return
        line["qty"] = max(1, line["qty"] + step)
        self.refresh_cart(select_id=line["item"]["id"] if line["item"] else None)

    def remove_line(self):
        line = self._selected_line()
        if line is None:
            return
        self.cart.remove(line)
        self.refresh_cart()

    # ----------------------------------------------------------------- save

    def cancel(self):
        if self.cart:
            self.app.confirm("Discard your cart? Nothing will be saved.",
                             lambda: self.app.show(HomeScreen), yes="Discard", no="Keep going",
                             danger=True)
        else:
            self.app.show(HomeScreen)

    def save(self):
        if self.saving or not self.cart:
            return
        if self.mode == CHECK_OUT:
            on_hand = {i["id"]: i for i in self.svc.list_items()}
            short = [l for l in self.cart if l["item"] and l["item"]["id"] in on_hand
                     and l["qty"] > on_hand[l["item"]["id"]]["current_qty"]]
            if short:
                names = "\n".join(
                    f"  {l['item']['name']}: taking {l['qty']}, records show "
                    f"{on_hand[l['item']['id']]['current_qty']}" for l in short)
                self.app.confirm(
                    "Records show fewer than you are taking:\n\n" + names +
                    "\n\nThe records are probably off. Save anyway? An admin will recount.",
                    self._do_save, yes="Save anyway", no="Go back")
                return
        self._do_save()

    def _do_save(self):
        # Double-tap guard: the button is disabled before the save runs.
        self.saving = True
        self.save_btn.configure(state="disabled")
        lines = [CartLine(qty=l["qty"], item_id=l["item"]["id"] if l["item"] else None,
                          free_text=l["free_text"], tray_number=l.get("tray")) for l in self.cart]
        fn = self.svc.check_out if self.mode == CHECK_OUT else self.svc.check_in
        ok, receipt = self.app.call(fn, self.app.user["id"], lines)
        if ok:
            self.app.show(ConfirmScreen, receipt=receipt, cart=list(self.cart), mode=self.mode)
        else:
            self.saving = False
            self.refresh_cart()


# ----------------------------------------------------------- confirmation

class ConfirmScreen(Screen):
    """Shows what was saved, with Undo for a few seconds, then logs out."""

    def __init__(self, parent, app, receipt, cart, mode):
        super().__init__(parent, app)
        self.receipt = receipt
        self.cart = cart
        self.mode = mode
        self.remaining = app.settings.undo_seconds
        self._job = None
        verb = "Checked out" if mode == CHECK_OUT else "Checked in"

        tk.Label(self, text=f"✓  Saved. {verb}:", font=app.fonts["title"], fg=COLORS["good"],
                 bg=COLORS["bg"]).pack(anchor="w")
        lst = ttk.Frame(self, padding=(10, 16))
        lst.pack(fill="x")
        for line in cart:
            name = line["item"]["name"] if line["item"] else other_label(line)
            tray = f"   (tray {tray_label(line['item'])})" if line["item"] and tray_label(line["item"]) else ""
            ttk.Label(lst, text=f"{line['qty']} x {name}{tray}", style="Big.TLabel").pack(anchor="w", pady=2)
        if any(l["item"] is None for l in cart):
            ttk.Label(self, text="Items under \"Other\" go to an admin for review. Thank you for adding them.",
                      style="Muted.TLabel").pack(anchor="w", pady=(4, 0))
        if receipt.low_stock:
            names = ", ".join(i["name"] for i in receipt.low_stock)
            tk.Label(self, text=f"Low stock reported for: {names}", bg=COLORS["warn_bg"],
                     font=app.fonts["body"], padx=12, pady=8).pack(anchor="w", pady=(12, 0))

        row = ttk.Frame(self, padding=(0, 30, 0, 0))
        row.pack(fill="x")
        # Done is first and big. Undo is small so a brushed glove cannot hit it.
        self.done_btn = ttk.Button(row, text="Done", style="BigGood.TButton",
                                   command=lambda: app.logout())
        self.done_btn.pack(side="left")
        self.undo_btn = ttk.Button(row, command=self.undo)
        self.undo_btn.pack(side="left", padx=24)

    def on_show(self):
        self.done_btn.focus_set()
        # Start here, not in __init__: a logout from inside __init__ would
        # run before app.show() finished and leave this screen behind.
        self._tick()

    def _tick(self):
        if self.remaining <= 0:
            self._job = None
            self.app.logout("Saved. You are logged out.")
            return
        self.undo_btn.configure(text=f"Undo and fix ({self.remaining})")
        self.remaining -= 1
        self._job = self.after(1000, self._tick)

    def undo(self):
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        try:
            self.svc.undo(self.receipt.batch_id, self.app.user["id"])
        except (ValidationError, BusyError) as e:
            # Show Home first: switching screens closes any open popup.
            self.app.show(HomeScreen)
            self.app.alert(f"Undo did not work: {e}", kind="error")
            return
        # Bring the cart back so the user can fix it and save again.
        self.app.show(CartScreen, mode=self.mode, cart=self.cart)
        self.app.alert("Undone. Your cart is back. Fix it and save again.")

    def destroy(self):
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        super().destroy()
