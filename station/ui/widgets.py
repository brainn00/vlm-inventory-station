"""Small building blocks shared by the screens."""

import tkinter as tk
from tkinter import ttk

from .core import COLORS, Dialog


class Screen(ttk.Frame):
    """Base class for one full-window screen."""

    def __init__(self, parent, app):
        super().__init__(parent, padding=20)
        self.app = app
        self.svc = app.svc

    def on_show(self):
        """Called after the screen is packed. Set focus here."""

    def on_fonts_changed(self):
        """Called after A- or A+. Most widgets follow the named fonts on their own."""


class Table(ttk.Frame):
    """A Treeview with a scrollbar.

    columns: list of (key, heading, width, anchor). Width is in characters.
    Rows are inserted with an iid so callers can map a row back to a record.
    """

    def __init__(self, parent, app, columns, height=10, on_activate=None):
        super().__init__(parent)
        self.app = app
        self.columns = columns
        self.tree = ttk.Treeview(self, columns=[c[0] for c in columns], show="headings",
                                 height=height, selectmode="browse")
        sb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("warn", background=COLORS["warn_bg"])
        self.tree.tag_configure("muted", foreground=COLORS["muted"])
        self.resize()
        if on_activate:
            self.tree.bind("<Double-1>", lambda e: on_activate())
            self.tree.bind("<Return>", lambda e: on_activate())

    def resize(self):
        char = self.app.fonts["body"].measure("0")
        for key, heading, width, anchor in self.columns:
            self.tree.heading(key, text=heading, anchor=anchor)
            self.tree.column(key, width=int(width * char), anchor=anchor,
                             stretch=(width >= 20))

    def fill(self, rows, values, tags=None):
        """rows: records. values(row) -> tuple. tags(row) -> tuple of tag names."""
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(rows):
            self.tree.insert("", "end", iid=str(i), values=values(row),
                             tags=tags(row) if tags else ())
        self.rows = list(rows)

    rows = ()

    def selected(self):
        sel = self.tree.selection()
        return self.rows[int(sel[0])] if sel else None

    def select_first(self):
        kids = self.tree.get_children()
        if kids:
            self.tree.selection_set(kids[0])
            self.tree.focus(kids[0])
            self.tree.see(kids[0])


class SearchBox(ttk.Frame):
    """Entry with a hint underneath. Calls on_change(text) on every keystroke."""

    def __init__(self, parent, app, on_change, hint="", on_enter=None, style=None):
        super().__init__(parent, style=style or "TFrame")
        self.var = tk.StringVar()
        self.entry = ttk.Entry(self, textvariable=self.var, font=app.fonts["big"])
        self.entry.pack(fill="x")
        if hint:
            lbl_style = "Muted.TLabel"
            ttk.Label(self, text=hint, style=lbl_style).pack(anchor="w", pady=(2, 0))
        self.var.trace_add("write", lambda *a: on_change(self.var.get()))
        self.entry.bind("<Return>", lambda e: self._enter(app, on_enter))

    def _enter(self, app, on_enter):
        # A badge tapped into the search box switches users instead of searching.
        if app.try_badge_switch(self.get()):
            return "break"
        if on_enter:
            on_enter()
        return None

    def get(self):
        return self.var.get()

    def clear(self):
        self.var.set("")

    def focus(self):
        self.entry.focus_set()


def form_dialog(app, title, fields, on_submit, submit_label="Save", text="",
                after_build=None):
    """Show a form. fields: list of dicts with key, label, and optional
    kind ("text", "int", "choice", "secret"), options, value.

    on_submit(values) runs the save. Return an error string to keep the form
    open, or None to close it.

    after_build(dialog, body, holders) runs once the fields exist. holders maps
    each field key to (StringVar, kind, label). Callers use it to add extras
    below the fields, such as suggestions.
    """
    holders = {}

    def build(dialog, body):
        for r, f in enumerate(fields):
            ttk.Label(body, text=f["label"], style="Panel.TLabel").grid(
                row=r, column=0, sticky="w", padx=(0, 12), pady=6)
            kind = f.get("kind", "text")
            var = tk.StringVar(value="" if f.get("value") is None else str(f["value"]))
            if kind == "choice":
                w = ttk.Combobox(body, textvariable=var, values=f["options"], state="readonly",
                                 width=28, font=app.fonts["body"])
            else:
                w = ttk.Entry(body, textvariable=var, width=30, font=app.fonts["body"],
                              show="•" if kind == "secret" else "")
            w.grid(row=r, column=1, sticky="ew", pady=6)
            if f.get("help"):
                ttk.Label(body, text=f["help"], style="Muted.TLabel", background=COLORS["panel"]).grid(
                    row=r, column=2, sticky="w", padx=(10, 0))
            holders[f["key"]] = (var, kind, f["label"])
            if dialog.first_input is None and kind != "choice":
                dialog.first_input = w
        body.columnconfigure(1, weight=1)
        if after_build:
            after_build(dialog, body, holders)

    def submit():
        values = {}
        for key, (var, kind, label) in holders.items():
            raw = var.get().strip()
            if kind == "int":
                if raw == "":
                    values[key] = None
                    continue
                try:
                    values[key] = int(raw)
                except ValueError:
                    return f"{label} must be a whole number."
            else:
                values[key] = raw
        return on_submit(values)

    return Dialog(app, title, text, build_body=build, buttons=[
        ("Cancel", "TButton", None),
        (submit_label, "Primary.TButton", submit),
    ])
