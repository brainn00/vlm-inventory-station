"""Developer tool: capture each screen to docs/screenshots/ for the guide.

Not part of the station. Needs Pillow (ImageGrab), which the station itself
does not use. Runs on fake data in memory and never touches data/station.db.

    python scripts/capture_screenshots.py
"""

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from ctypes import windll
    windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

import tkinter as tk  # noqa: E402

from PIL import ImageGrab  # noqa: E402

from station import db, seed  # noqa: E402
from station.config import Settings  # noqa: E402
from station.services import CHECK_IN, CHECK_OUT, CartLine, InventoryService  # noqa: E402
from station.ui.admin import AdminScreen  # noqa: E402
from station.ui.core import StationApp  # noqa: E402
from station.ui.screens import CartScreen, ConfirmScreen  # noqa: E402

OUT = ROOT / "docs" / "screenshots"


class LogNotifier:
    def send_low_stock(self, items):
        pass

    def check(self):
        return False, "not configured"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    conn = db.connect(":memory:")
    seed.load(conn)
    svc = InventoryService(conn, LogNotifier())
    admin = svc.user_by_badge("1001")
    op = svc.user_by_badge("1002")
    item = {r["name"]: r["id"] for r in svc.list_items()}
    # Some history so the screens have something to show.
    svc.check_out(op["id"], [CartLine(1, item["Drill, cordless 20V"]), CartLine(1, item["Multimeter"])])
    svc.check_out(admin["id"], [CartLine(1, item["Heat gun"])])
    svc.check_out(op["id"], [CartLine(9, item["Solder, 63/37 rosin core"])])
    svc.check_out(op["id"], [CartLine(2, free_text="orange high temp tape")])
    svc.check_in(op["id"], [CartLine(6, free_text="water bottles", tray_number=4)])

    root = tk.Tk()
    root.attributes("-topmost", True)
    app = StationApp(root, Settings(undo_seconds=10, idle_timeout_seconds=600), svc)
    root.geometry("1280x800+40+40")

    def snap(name):
        for _ in range(5):
            root.update()
            time.sleep(0.1)
        x, y = root.winfo_rootx(), root.winfo_rooty()
        w, h = root.winfo_width(), root.winfo_height()
        ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(OUT / f"{name}.png")
        print("saved", name)

    snap("01-badge")
    app.screen.submit_badge("9999")
    snap("02-unknown-badge")
    app.login(op)
    snap("03-home")
    app.show(CartScreen, mode=CHECK_OUT)
    cart = app.screen
    cart.search.var.set("glove")
    cart.add_top_result()
    cart.change_qty(1)
    cart.cart.append({"item": None, "free_text": "blue painter's tape", "qty": 1})
    cart.refresh_cart()
    cart.search.var.set("drll")
    snap("04-check-out-cart")
    cart.add_other(prefill="blue painter's tape")
    snap("05-other-dialog")
    app.close_dialogs()
    lines = [l for l in cart.cart if l["item"]]
    receipt = svc.check_out(op["id"], [CartLine(l["qty"], l["item"]["id"]) for l in lines])
    app.show(ConfirmScreen, receipt=receipt, cart=lines, mode=CHECK_OUT)
    snap("06-confirm-undo")
    app.show(CartScreen, mode=CHECK_IN)
    app.screen.toggle_out(app.screen.items_out[0], True)
    snap("07-check-in")
    app.logout()
    app.login(admin)
    snap("08-admin-home")
    for i, name in enumerate(["review", "items", "who-has-what", "users", "low-stock", "history", "system"]):
        app.show(AdminScreen, tab=i)
        if name == "review":
            app.screen.tabs[0].search.var.set("kapton")
        snap(f"{9 + i:02d}-admin-{name}")
    # New UX features.
    app.logout()
    app.login(op)
    longest = ["Nitrile gloves, size L (box)", "Solder, 63/37 rosin core", "Zip ties, 8 in (bag)",
               "Calipers, digital 6 in", "Torque wrench, 3/8 in", "Impact driver, cordless"]
    for n_times, name in zip((6, 5, 4, 3, 2, 1), longest):
        for _ in range(n_times):
            svc.check_out(op["id"], [CartLine(1, item[name])])
    app.show(CartScreen, mode=CHECK_OUT)
    snap("18-my-usual")
    app.screen.add_other(prefill="solder wire")
    snap("19-did-you-mean")
    app.close_dialogs()
    cart = app.screen
    cart.add_item(dict(svc.search("flux")[0]))
    lines = list(cart.cart)
    receipt = svc.check_out(op["id"], [CartLine(l["qty"], l["item"]["id"]) for l in lines])
    app.show(ConfirmScreen, receipt=receipt, cart=lines, mode=CHECK_OUT)
    snap("20-confirm-done-first")
    app.screen.undo()
    snap("21-undo-cart-back")
    app.close_dialogs()
    app._show_idle_warning()
    snap("22-idle-warning")
    app.close_dialogs()
    app.logout()
    app.login(admin)
    # Large text: buttons must stay on screen.
    app.change_font(+8)
    app.show(AdminScreen, tab=1)
    snap("16-large-text-admin-items")
    app.show(CartScreen, mode=CHECK_IN)
    snap("17-large-text-check-in")
    root.destroy()


if __name__ == "__main__":
    main()
