"""Main window: screen switching, fonts, idle logout, dialogs.

Only one screen shows at a time. Screens call app.show(OtherScreen) to move
on. Screens call the services layer for everything and never write SQL.

Popups are drawn by the app (Dialog below), not native Windows message boxes.
A native box runs its own event loop, so the idle logout could fire under it
and leave a box open for the next person. App dialogs close on logout.
"""

import logging
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..services import BusyError, ValidationError

log = logging.getLogger(__name__)

COLORS = {
    "bg": "#f4f5f7",
    "panel": "#ffffff",
    "header": "#1f2a37",
    "header_fg": "#ffffff",
    "text": "#111827",
    "muted": "#4b5563",
    "primary": "#1d4ed8",
    "primary_active": "#1e40af",
    "good": "#15803d",
    "good_active": "#166534",
    "danger": "#b91c1c",
    "danger_active": "#991b1b",
    "warn_bg": "#fef3c7",
    "error_bg": "#fee2e2",
    "info_bg": "#dbeafe",
    "ok_bg": "#dcfce7",
}

MIN_FONT, MAX_FONT = 10, 24


class StationApp:
    def __init__(self, root, settings, svc):
        self.root = root
        self.settings = settings
        self.svc = svc
        self.user = None
        self.screen = None
        self.dialogs = []
        self._idle_job = None
        self._warn_job = None
        self._warning = None
        self._last_touch = time.monotonic()
        self._keys = ""
        self._last_key = 0.0
        self.font_size = max(MIN_FONT, min(MAX_FONT, settings.font_size))

        root.title("VLM Inventory Station")
        root.configure(bg=COLORS["bg"])
        root.geometry("1280x800")
        root.minsize(980, 640)
        root.protocol("WM_DELETE_WINDOW", self.on_close_request)
        root.report_callback_exception = self.on_error
        if settings.fullscreen:
            root.attributes("-fullscreen", True)

        self.fonts = {
            "body": tkfont.Font(root=root, family="Segoe UI"),
            "bold": tkfont.Font(root=root, family="Segoe UI", weight="bold"),
            "big": tkfont.Font(root=root, family="Segoe UI", weight="bold"),
            "title": tkfont.Font(root=root, family="Segoe UI", weight="bold"),
            "huge": tkfont.Font(root=root, family="Segoe UI", weight="bold"),
        }
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        self._build_header()
        self.body = tk.Frame(root, bg=COLORS["bg"])
        self.body.pack(fill="both", expand=True)
        self.apply_fonts()

        # Any key or tap counts as activity and restarts the idle timer.
        root.bind_all("<Key>", self.touch, add="+")
        root.bind_all("<Key>", self._badge_keys, add="+")
        root.bind_all("<Button>", self.touch, add="+")
        self._tick_clock()

        from .screens import IdleScreen
        self.show(IdleScreen)

    # ----------------------------------------------------------- appearance

    def apply_fonts(self):
        s = self.font_size
        self.fonts["body"].configure(size=s)
        self.fonts["bold"].configure(size=s)
        self.fonts["big"].configure(size=s + 4)
        self.fonts["title"].configure(size=s + 10)
        self.fonts["huge"].configure(size=s + 20)
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont"):
            # Font(name=..., exists=True) works on Python 3.9. nametofont(root=...) needs 3.10.
            tkfont.Font(root=self.root, name=name, exists=True).configure(family="Segoe UI", size=s)

        st, c = self.style, COLORS
        row = self.fonts["body"].metrics("linespace") + 12
        st.configure(".", background=c["bg"], foreground=c["text"], font=self.fonts["body"])
        st.configure("TFrame", background=c["bg"])
        st.configure("Panel.TFrame", background=c["panel"])
        st.configure("TLabel", background=c["bg"], foreground=c["text"])
        st.configure("Panel.TLabel", background=c["panel"])
        st.configure("Muted.TLabel", foreground=c["muted"])
        st.configure("Title.TLabel", font=self.fonts["title"])
        st.configure("Huge.TLabel", font=self.fonts["huge"])
        st.configure("Big.TLabel", font=self.fonts["big"])
        st.configure("Bold.TLabel", font=self.fonts["bold"])
        st.configure("TCheckbutton", background=c["bg"], font=self.fonts["body"],
                     indicatorsize=self.fonts["body"].metrics("linespace") - 4, padding=4)
        st.configure("Panel.TCheckbutton", background=c["panel"])
        st.configure("TButton", padding=(14, 8), font=self.fonts["body"])
        st.configure("Big.TButton", padding=(28, 22), font=self.fonts["big"])
        for name, base in (("Primary", "primary"), ("Good", "good"), ("Danger", "danger")):
            for size, pad, fnt in (("", (14, 8), "body"), ("Big", (28, 22), "big")):
                style = f"{size}{name}.TButton" if size else f"{name}.TButton"
                st.configure(style, padding=pad, font=self.fonts[fnt],
                             background=c[base], foreground="#ffffff", bordercolor=c[base])
                st.map(style, background=[("disabled", "#9ca3af"), ("active", c[base + "_active"])],
                       foreground=[("disabled", "#f3f4f6")])
        st.configure("Treeview", rowheight=row, font=self.fonts["body"], background=c["panel"],
                     fieldbackground=c["panel"])
        st.configure("Treeview.Heading", font=self.fonts["bold"], padding=(6, 6))
        st.map("Treeview", background=[("selected", c["primary"])],
               foreground=[("selected", "#ffffff")])
        st.configure("TNotebook.Tab", padding=(16, 8), font=self.fonts["bold"])
        st.configure("TEntry", padding=6)
        st.configure("TCombobox", padding=6)
        self.root.option_add("*TCombobox*Listbox.font", self.fonts["body"])
        if self.screen is not None:
            self.screen.on_fonts_changed()

    def change_font(self, step):
        new = max(MIN_FONT, min(MAX_FONT, self.font_size + step))
        if new != self.font_size:
            self.font_size = new
            self.apply_fonts()

    def _build_header(self):
        c = COLORS
        bar = tk.Frame(self.root, bg=c["header"])
        bar.pack(fill="x")
        self.header_title = tk.Label(bar, text="VLM Inventory Station", bg=c["header"],
                                     fg=c["header_fg"], padx=16, pady=10)
        self.header_title.pack(side="left")
        self.clock = tk.Label(bar, bg=c["header"], fg=c["header_fg"], padx=16)
        self.clock.pack(side="right")
        for text, step in (("A+", 1), ("A-", -1)):
            tk.Button(bar, text=text, command=lambda s=step: self.change_font(s), relief="flat",
                      bg="#374151", fg="#ffffff", activebackground="#4b5563",
                      activeforeground="#ffffff", padx=10, takefocus=0).pack(side="right", padx=4, pady=6)
        self.header_user = tk.Label(bar, bg=c["header"], fg=c["header_fg"], padx=16)
        self.header_user.pack(side="right")
        self._header = bar

    def _refresh_header(self):
        for w in (self.header_title, self.header_user, self.clock):
            w.configure(font=self.fonts["bold"])
        if self.user:
            role = " (admin)" if self.user["role"] == "admin" else ""
            self.header_user.configure(text=f"{self.user['name']}{role}")
        else:
            self.header_user.configure(text="")

    def _tick_clock(self):
        self.clock.configure(text=time.strftime("%a %b %d  %I:%M %p").replace(" 0", " "))
        self.root.after(15000, self._tick_clock)

    # -------------------------------------------------------------- screens

    def show(self, screen_cls, **kwargs):
        self.close_dialogs()
        if self.screen is not None:
            self.screen.destroy()
        self.screen = screen_cls(self.body, self, **kwargs)
        self.screen.pack(fill="both", expand=True)
        self._refresh_header()
        self.touch()
        self.screen.on_show()

    def login(self, user):
        self.user = user
        log.info("Login: %s", user["name"])
        from .screens import HomeScreen
        self.show(HomeScreen)

    def logout(self, message=None):
        if self.user:
            log.info("Logout: %s%s", self.user["name"], f" ({message})" if message else "")
        self.user = None
        from .screens import IdleScreen
        self.show(IdleScreen, message=message)

    def try_badge_switch(self, text):
        """If text is an enrolled badge, switch to that user and return True.

        A badge reader types into whatever has focus. If someone taps while
        the last person's session is still open, this logs the last person
        out and the new person in, and the digits never stay on screen.
        """
        text = (text or "").strip()
        if not text:
            return False
        user = self.svc.user_by_badge(text)
        if user is None:
            return False
        if self.user is None or user["id"] != self.user["id"]:
            if self.user is not None:
                log.info("Badge tap by another user; switching sessions")
                self.user = None
            self.login(user)
        return True

    def _badge_keys(self, event):
        """Catch badge taps on screens where no text box has focus."""
        cls = event.widget.winfo_class() if hasattr(event.widget, "winfo_class") else ""
        if cls in ("Entry", "TEntry", "TCombobox"):
            self._keys = ""
            return
        now = time.monotonic()
        if now - self._last_key > 1.0:
            self._keys = ""
        self._last_key = now
        if event.keysym in ("Return", "KP_Enter"):
            keys, self._keys = self._keys, ""
            if keys and not self.dialogs:
                self.try_badge_switch(keys)
        elif event.char and event.char.isprintable():
            self._keys += event.char

    def refresh_user(self):
        """Reload the logged-in user, for example after an admin edits them."""
        if self.user:
            rows = [u for u in self.svc.list_users() if u["id"] == self.user["id"]]
            self.user = rows[0] if rows and rows[0]["active"] else None
            self._refresh_header()

    # ----------------------------------------------------------- idle timer

    def _cart_has_lines(self):
        return bool(getattr(self.screen, "cart", None))

    def _timeout_seconds(self):
        """Idle timeout now. A cart with lines gets the longer cart timeout."""
        if self._cart_has_lines():
            return max(self.settings.idle_timeout_seconds, self.settings.idle_timeout_cart_seconds)
        return self.settings.idle_timeout_seconds

    def _warning_seconds(self, timeout):
        warn = self.settings.idle_warning_seconds
        if warn <= 0:
            return 0
        return warn if warn < timeout else timeout // 2

    def _cancel_idle_jobs(self):
        for name in ("_idle_job", "_warn_job"):
            job = getattr(self, name)
            if job is not None:
                self.root.after_cancel(job)
                setattr(self, name, None)

    def touch(self, _event=None):
        """Any key or tap. Closes the warning and restarts both timers."""
        self._last_touch = time.monotonic()
        if self._warning is not None:
            self._warning.close()
        self._arm_idle_jobs()

    def _arm_idle_jobs(self):
        """Schedule the warning and the logout, counted from the last touch.

        The timeout depends on the cart, and a tap can add the first line
        after touch() ran. So both jobs check the clock when they fire and
        re-arm if the timeout moved.
        """
        self._cancel_idle_jobs()
        if self.user is None or self.settings.idle_timeout_seconds <= 0:
            return
        timeout = self._timeout_seconds()
        warn = self._warning_seconds(timeout)
        elapsed = time.monotonic() - self._last_touch
        self._idle_job = self.root.after(max(0, int((timeout - elapsed) * 1000)), self._logout_due)
        if warn and self._warning is None:
            self._warn_job = self.root.after(max(0, int((timeout - warn - elapsed) * 1000)),
                                             self._warning_due)

    def _warning_due(self):
        self._warn_job = None
        timeout = self._timeout_seconds()
        left = timeout - self._warning_seconds(timeout) - (time.monotonic() - self._last_touch)
        if left > 1.0:
            self._arm_idle_jobs()
        else:
            self._show_idle_warning()

    def _logout_due(self):
        self._idle_job = None
        if self._timeout_seconds() - (time.monotonic() - self._last_touch) > 1.0:
            self._arm_idle_jobs()
        else:
            self.idle_timeout()

    def _show_idle_warning(self):
        if self.user is None or self._warning is not None:
            return
        warn = self._warning_seconds(self._timeout_seconds())
        if warn:
            self._warning = IdleWarning(self, warn)

    def idle_timeout(self):
        self._idle_job = None
        if self.user is None:
            return
        timeout = self._timeout_seconds()
        saved = "" if not self._cart_has_lines() else " Your cart was not saved."
        if timeout % 60 == 0:
            span = f"{timeout // 60} minute{'s' if timeout > 60 else ''}"
        else:
            span = f"{timeout} seconds"
        self.logout(f"Logged out after {span} with no activity.{saved}")

    # -------------------------------------------------------------- dialogs

    def close_dialogs(self):
        for d in list(self.dialogs):
            d.close()

    def call(self, fn, *args, **kwargs):
        """Run a service call. Show rule errors to the user instead of crashing.

        Returns (True, result) or (False, None).
        """
        try:
            return True, fn(*args, **kwargs)
        except (ValidationError, BusyError) as e:
            self.alert(str(e), kind="error")
            return False, None

    def alert(self, text, kind="info", title=None):
        Dialog(self, title or {"error": "Cannot do that", "info": "Note"}.get(kind, "Note"),
               text, buttons=[("OK", "Primary.TButton", None)])

    def confirm(self, text, on_yes, yes="Yes", no="No", title="Please confirm", danger=False):
        Dialog(self, title, text, buttons=[
            (no, "TButton", None),
            (yes, "Danger.TButton" if danger else "Primary.TButton", on_yes),
        ])

    # ------------------------------------------------------------- failures

    def on_error(self, exc, val, tb):
        """Last line of defense for bugs in a screen. Log, then go back to
        the badge screen so the station stays usable."""
        log.error("Unhandled error in screen", exc_info=(exc, val, tb))
        try:
            self.user = None
            from .screens import IdleScreen
            self.show(IdleScreen, message="Something went wrong and was logged. Please tap your badge again.")
        except Exception:
            log.exception("Could not recover to the badge screen")

    def on_close_request(self):
        # On the kiosk, closing goes through Admin > System > Exit app.
        if self.settings.fullscreen:
            return
        self.root.destroy()


class Dialog(tk.Toplevel):
    """App-drawn popup with a message, optional body widget, and buttons.

    buttons: list of (label, style, callback). A callback of None just closes.
    A callback that returns a string keeps the dialog open and shows that
    string as an error (used by forms).
    """

    def __init__(self, app, title, text="", buttons=None, build_body=None):
        super().__init__(app.root)
        self.app = app
        self.withdraw()
        self.title(title)
        self.configure(bg=COLORS["panel"], padx=24, pady=20)
        self.transient(app.root)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.close)
        app.dialogs.append(self)

        ttk.Label(self, text=title, style="Big.TLabel", background=COLORS["panel"]).pack(anchor="w")
        if text:
            ttk.Label(self, text=text, wraplength=self.app.font_size * 40, justify="left",
                      background=COLORS["panel"]).pack(anchor="w", pady=(10, 0))
        self.body = ttk.Frame(self, style="Panel.TFrame")
        self.body.pack(fill="both", expand=True, pady=(10, 0))
        if build_body:
            build_body(self, self.body)
        self.error = ttk.Label(self, text="", foreground=COLORS["danger"], background=COLORS["panel"],
                               wraplength=self.app.font_size * 40)
        self.error.pack(anchor="w", pady=(8, 0))
        row = ttk.Frame(self, style="Panel.TFrame")
        row.pack(fill="x", pady=(10, 0))
        self.buttons = []
        for label, style, cb in reversed(buttons or [("OK", "Primary.TButton", None)]):
            b = ttk.Button(row, text=label, style=style, command=lambda cb=cb: self._press(cb))
            b.pack(side="right", padx=(8, 0))
            self.buttons.append(b)
        self.bind("<Escape>", lambda e: self.close())
        # Enter acts like the primary (rightmost) button.
        self.bind("<Return>", self._enter)
        self.bind("<KP_Enter>", self._enter)

        self.update_idletasks()
        x = app.root.winfo_rootx() + (app.root.winfo_width() - self.winfo_reqwidth()) // 2
        y = app.root.winfo_rooty() + (app.root.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.deiconify()
        self.lift()
        try:
            self.grab_set()
        except tk.TclError:
            pass  # another grab is active; the dialog still works
        (self.first_input or self.buttons[0]).focus_set()

    first_input = None

    def _enter(self, event=None):
        """Enter presses the primary button, but only in forms and plain alerts.

        A badge reader types the number and then presses Enter. If a Yes/No
        question were left open, the next person's badge tap would answer it
        ("Save anyway", "Discard"). So a question with no text box ignores
        Enter and needs a tap.
        """
        if not (self.winfo_exists() and self.buttons):
            return "break"
        if self.first_input is None and len(self.buttons) > 1:
            return "break"
        # The primary button is the last one passed in, so it is buttons[0].
        self.buttons[0].invoke()
        return "break"

    def _press(self, cb):
        if cb is None:
            self.close()
            return
        result = cb()
        if isinstance(result, str):
            self.error.configure(text=result)
        else:
            self.close()

    def close(self):
        if self in self.app.dialogs:
            self.app.dialogs.remove(self)
        try:
            self.grab_release()
            self.destroy()
        except tk.TclError:
            pass


class IdleWarning(Dialog):
    """The "Still there?" popup. Counts down once a second until it closes.

    Any key or tap reaches app.touch(), which closes it. Closing cancels the
    countdown job, so nothing runs on a destroyed widget.
    """

    def __init__(self, app, seconds):
        self.left = seconds
        self._tick_job = None
        self._count = None
        super().__init__(app, "Still there?", buttons=[("I'm still here", "BigPrimary.TButton", None)],
                         build_body=self._build)
        self._tick_job = self.after(1000, self._tick)

    def _build(self, dialog, body):
        self._count = ttk.Label(body, text=self._text(), wraplength=self.app.font_size * 40,
                                background=COLORS["panel"])
        self._count.pack(anchor="w")

    def _text(self):
        return f"You will be logged out in {self.left} second{'' if self.left == 1 else 's'}."

    def _tick(self):
        self._tick_job = None
        self.left = max(0, self.left - 1)
        self._count.configure(text=self._text())
        if self.left > 0:
            self._tick_job = self.after(1000, self._tick)

    def close(self):
        if self._tick_job is not None:
            try:
                self.after_cancel(self._tick_job)
            except tk.TclError:
                pass
            self._tick_job = None
        if self.app._warning is self:
            self.app._warning = None
        super().close()


def run(settings, svc):
    try:
        # Sharp text on high-DPI screens. Must happen before the window exists.
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    StationApp(root, settings, svc)
    root.mainloop()
