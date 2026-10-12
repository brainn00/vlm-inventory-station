"""Drive the real screens against an in-memory database.

These tests need a display. They are skipped where tkinter cannot open a
window (for example, a headless build server).
"""

import tkinter as tk
import unittest

from station import db, seed
from station.config import Settings
from station.services import InventoryService


class FakeNotifier:
    def __init__(self):
        self.sent = []

    def send_low_stock(self, items):
        self.sent.append([i["name"] for i in items])

    def check(self):
        return False, "not configured"


def make_root():
    try:
        root = tk.Tk()
    except tk.TclError as e:
        raise unittest.SkipTest(f"no display: {e}")
    root.withdraw()
    return root


class UITestCase(unittest.TestCase):
    def setUp(self):
        from station.ui.core import StationApp
        self.root = make_root()
        self.conn = db.connect(":memory:")
        seed.load(self.conn)
        self.svc = InventoryService(self.conn, FakeNotifier())
        self.settings = Settings(undo_seconds=10, idle_timeout_seconds=60)
        self.app = StationApp(self.root, self.settings, self.svc)
        self.pump()

    def tearDown(self):
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", job)
        self.root.destroy()
        self.conn.close()

    def pump(self):
        self.root.update_idletasks()
        self.root.update()

    def screen_name(self):
        return type(self.app.screen).__name__

    def qty(self, name):
        return self.conn.execute("SELECT current_qty FROM items WHERE name = ?", (name,)).fetchone()[0]

    def login(self, badge):
        self.app.screen.submit_badge(badge)
        self.pump()


class BadgeTest(UITestCase):
    def test_unknown_badge(self):
        self.login("9999")
        self.assertEqual(self.screen_name(), "IdleScreen")
        self.assertIn("not recognized", self.app.screen.message.cget("text"))

    def test_operator_sees_no_admin(self):
        self.login("1002")
        self.assertEqual(self.screen_name(), "HomeScreen")
        texts = [w.cget("text") for w in self.app.screen.winfo_children()[2].winfo_children()]
        self.assertFalse(any("Admin" in t for t in texts))

    def test_admin_sees_admin(self):
        self.login("1001")
        texts = [w.cget("text") for w in self.app.screen.winfo_children()[2].winfo_children()]
        self.assertTrue(any("Admin" in t for t in texts))

    def test_idle_timeout_logs_out_and_closes_dialogs(self):
        self.login("1002")
        self.app.alert("hello")
        self.assertEqual(len(self.app.dialogs), 1)
        self.app.idle_timeout()
        self.pump()
        self.assertEqual(self.screen_name(), "IdleScreen")
        self.assertIsNone(self.app.user)
        self.assertEqual(self.app.dialogs, [])
        self.assertIn("no activity", self.app.screen.message.cget("text"))

    def test_font_change(self):
        before = self.app.font_size
        self.app.change_font(+2)
        self.assertEqual(self.app.font_size, before + 2)
        self.assertEqual(self.app.fonts["body"].cget("size"), before + 2)


class CheckOutFlowTest(UITestCase):
    def start_cart(self, mode="check_out"):
        from station.ui.screens import CartScreen
        self.login("1002")
        self.app.show(CartScreen, mode=mode)
        self.pump()
        return self.app.screen

    def test_search_add_save_confirm_undo(self):
        cart = self.start_cart()
        cart.search.var.set("drll cordles")          # typos on purpose
        self.pump()
        self.assertEqual(cart.results.rows[0]["name"], "Drill, cordless 20V")
        cart.add_top_result()
        cart.search.var.set("gloves")
        cart.add_top_result()
        cart.change_qty(+1)                            # gloves line is selected
        self.assertEqual([(l["item"]["name"], l["qty"]) for l in cart.cart],
                         [("Drill, cordless 20V", 1), ("Nitrile gloves, size L (box)", 2)])
        cart.save()
        self.pump()
        self.assertEqual(self.screen_name(), "ConfirmScreen")
        self.assertEqual(self.qty("Drill, cordless 20V"), 2)
        self.assertEqual(self.qty("Nitrile gloves, size L (box)"), 8)
        self.app.screen.undo()
        self.pump()
        self.assertEqual(self.screen_name(), "CartScreen")     # undo brings the cart back
        self.assertEqual(self.qty("Drill, cordless 20V"), 3)
        self.assertEqual(self.qty("Nitrile gloves, size L (box)"), 10)

    def test_other_line_goes_to_review(self):
        cart = self.start_cart()
        cart.search.var.set("purple widget")
        cart.add_top_result()                          # no match: opens Other form
        self.assertEqual(len(self.app.dialogs), 1)
        dialog = self.app.dialogs[0]
        dialog.buttons[0].invoke()                     # buttons reversed: [0] is "Add to cart"
        self.assertEqual(cart.cart[0]["free_text"], "purple widget")
        cart.save()
        self.pump()
        self.assertEqual([t["free_text"] for t in self.svc.review_queue()], ["purple widget"])

    def test_short_stock_asks_first(self):
        cart = self.start_cart()
        cart.search.var.set("heat gun")
        cart.add_top_result()
        cart.change_qty(+5)                            # 6 wanted, 2 on hand
        cart.save()
        self.assertEqual(self.screen_name(), "CartScreen")
        self.assertEqual(len(self.app.dialogs), 1)
        self.app.dialogs[0].buttons[0].invoke()        # "Save anyway"
        self.pump()
        self.assertEqual(self.screen_name(), "ConfirmScreen")
        self.assertEqual(self.qty("Heat gun"), -4)

    def test_confirm_countdown_logs_out(self):
        cart = self.start_cart()
        cart.search.var.set("flux")
        cart.add_top_result()
        cart.save()
        self.pump()
        confirm = self.app.screen
        confirm.remaining = 0
        confirm._tick()
        self.pump()
        self.assertEqual(self.screen_name(), "IdleScreen")
        self.assertEqual(self.qty("Flux pen"), 19)

    def test_check_in_ticks_items_out(self):
        drill = self.conn.execute("SELECT id FROM items WHERE name LIKE 'Drill%'").fetchone()[0]
        from station.services import CartLine
        op = self.svc.user_by_badge("1002")["id"]
        self.svc.check_out(op, [CartLine(2, drill)])
        cart = self.start_cart("check_in")
        self.assertIn(drill, cart.out_vars)
        cart.out_vars[drill].set(True)
        cart.toggle_out(cart.items_out[0], True)
        self.assertEqual(cart.cart[0]["qty"], 2)
        cart.save()
        self.pump()
        self.assertEqual(self.qty("Drill, cordless 20V"), 3)
        self.assertEqual(self.svc.items_out(op), [])

    def test_empty_save_does_nothing(self):
        cart = self.start_cart()
        self.assertEqual(str(cart.save_btn.cget("state")), "disabled")
        cart.save()
        self.assertEqual(self.screen_name(), "CartScreen")


class AdminFlowTest(UITestCase):
    def open_admin(self):
        from station.ui.admin import AdminScreen
        self.login("1001")
        self.app.show(AdminScreen)
        self.pump()
        return self.app.screen

    def test_all_tabs_render(self):
        admin = self.open_admin()
        for i in range(len(admin.tabs)):
            admin.nb.select(i)
            self.pump()
        self.assertEqual(self.app.dialogs, [])

    def test_review_link(self):
        from station.services import CartLine
        op = self.svc.user_by_badge("1002")["id"]
        self.svc.check_out(op, [CartLine(2, free_text="orange tape")])
        admin = self.open_admin()
        review = admin.tabs[0]
        self.assertEqual(review.queue.rows[0]["free_text"], "orange tape")
        review.search.var.set("kapton")
        self.pump()
        review.items.select_first()
        review.link()
        self.assertEqual(self.svc.review_queue(), [])
        self.assertEqual(self.qty("Kapton tape, 1 in"), 13)

    def test_count_item(self):
        admin = self.open_admin()
        items = admin.tabs[1]
        items.search.var.set("flux")
        self.pump()
        items.list.select_first()
        items.count()
        dialog = self.app.dialogs[0]
        entry = [w for w in dialog.body.winfo_children() if isinstance(w, tk.Entry) or w.winfo_class() == "TEntry"][0]
        entry.insert(0, "3")
        dialog.buttons[0].invoke()
        self.assertEqual(self.qty("Flux pen"), 3)
        self.assertEqual(self.svc.notifier.sent, [["Flux pen"]])

    def test_form_error_keeps_dialog_open(self):
        admin = self.open_admin()
        from station.ui.admin import open_item_form
        open_item_form(admin.tabs[1])
        dialog = self.app.dialogs[0]
        dialog.buttons[0].invoke()                     # Save with blank name
        self.assertIn(dialog, self.app.dialogs)
        self.assertIn("name is required", dialog.error.cget("text").lower())


class ReviewFindingsUITest(UITestCase):
    """Regression tests for the independent code review."""

    def test_badge_tapped_into_search_switches_user(self):
        from station.ui.screens import CartScreen
        self.login("1002")
        self.app.show(CartScreen, mode="check_out")
        cart = self.app.screen
        cart.search.var.set("1001")
        cart.search._enter(self.app, cart.add_top_result)
        self.pump()
        self.assertEqual(self.app.user["name"], "Test Admin")
        self.assertEqual(self.screen_name(), "HomeScreen")
        self.assertEqual(self.svc.review_queue(), [])

    def test_badge_tap_on_home_screen_switches_user(self):
        self.login("1002")
        home = self.app.screen
        for ch in "1001":
            self.app._badge_keys(type("E", (), {"widget": home, "keysym": ch, "char": ch})())
        self.app._badge_keys(type("E", (), {"widget": home, "keysym": "Return", "char": ""})())
        self.pump()
        self.assertEqual(self.app.user["name"], "Test Admin")

    def test_same_badge_again_keeps_session(self):
        from station.ui.screens import CartScreen
        self.login("1002")
        self.app.show(CartScreen, mode="check_out")
        cart = self.app.screen
        cart.search.var.set("1002")
        cart.search._enter(self.app, cart.add_top_result)
        self.assertIs(self.app.screen, cart)

    def test_badge_rejected_in_other_dialog(self):
        from station.ui.screens import CartScreen
        self.login("1002")
        self.app.show(CartScreen, mode="check_out")
        self.app.screen.add_other(prefill="1001")
        dialog = self.app.dialogs[0]
        dialog.buttons[0].invoke()
        self.assertIn("badge", dialog.error.cget("text"))
        self.assertEqual(self.app.screen.cart, [])

    def test_confirm_screen_countdown_starts_after_show(self):
        from station.services import CartLine
        from station.ui.screens import ConfirmScreen
        self.login("1002")
        op = self.app.user["id"]
        r = self.svc.check_out(op, [CartLine(1, 1)])
        self.app.settings.undo_seconds = 0
        self.app.show(ConfirmScreen, receipt=r, cart=[], mode="check_out")
        self.pump()
        self.assertEqual(self.screen_name(), "IdleScreen")
        self.assertEqual(len(self.app.body.winfo_children()), 1)

    def test_undo_failure_message_stays_visible(self):
        from station.services import CartLine
        from station.ui.screens import ConfirmScreen
        self.login("1002")
        r = self.svc.check_out(self.app.user["id"], [CartLine(1, 1)])
        self.app.show(ConfirmScreen, receipt=r, cart=[], mode="check_out")
        self.svc.undo(r.batch_id, self.app.user["id"])     # undone elsewhere first
        self.app.screen.undo()
        self.assertEqual(self.screen_name(), "HomeScreen")
        self.assertEqual(len(self.app.dialogs), 1)


def form_entries(dialog):
    """Text boxes in a form dialog, top to bottom."""
    return [w for w in dialog.body.winfo_children() if w.winfo_class() == "TEntry"]


class WaterBottleStoryTest(UITestCase):
    """A user stocks a new item in tray 4; the admin adds it to the catalog."""

    def test_user_adds_other_line_with_tray_then_admin_creates_item(self):
        from station.ui.admin import AdminScreen
        from station.ui.screens import CartScreen
        self.login("1002")
        self.app.show(CartScreen, mode="check_in")
        cart = self.app.screen
        cart.search.var.set("water bottles")
        cart.add_top_result()                      # nothing found: Other popup
        dialog = self.app.dialogs[0]
        text, qty, tray = form_entries(dialog)
        qty.delete(0, "end")
        qty.insert(0, "6")
        tray.insert(0, "4")
        dialog.buttons[0].invoke()                 # Add to cart
        self.assertEqual(cart.cart[0]["tray"], 4)
        self.assertEqual(cart.cart_table.tree.item("0", "values")[0], "Other: water bottles (tray 4)")
        cart.save()
        self.pump()
        self.assertEqual(self.screen_name(), "ConfirmScreen")

        self.app.logout()
        self.login("1001")
        self.app.show(AdminScreen)
        review = self.app.screen.tabs[0]
        self.assertIn("1 of 1 this week", review.trend.cget("text"))
        self.assertEqual(review.queue.tree.item("0", "values")[4], "4")
        review.new_item()
        dialog = self.app.dialogs[0]
        labels = [w.cget("text") for w in dialog.body.winfo_children() if w.winfo_class() == "TLabel"]
        self.assertNotIn("On hand now", labels)    # no double count
        self.assertIn("starts with the 6 put in", dialog.winfo_children()[1].cget("text"))
        dialog.buttons[0].invoke()                 # Create and link
        self.assertEqual(self.app.dialogs, [])
        item = self.conn.execute("SELECT * FROM items WHERE name = 'Water bottles'").fetchone()
        self.assertEqual((item["current_qty"], item["tray_number"]), (6, 4))
        self.assertEqual(self.svc.review_queue(), [])

    def test_bad_tray_keeps_dialog_open(self):
        from station.ui.screens import CartScreen
        self.login("1002")
        self.app.show(CartScreen, mode="check_in")
        self.app.screen.add_other(prefill="water bottles")
        dialog = self.app.dialogs[0]
        form_entries(dialog)[2].insert(0, "0")
        dialog.buttons[0].invoke()
        self.assertIn("Tray must be 1 or more", dialog.error.cget("text"))
        self.assertEqual(self.app.screen.cart, [])

    def test_new_item_from_check_out_line_explains_start(self):
        from station.services import CartLine
        from station.ui.admin import AdminScreen
        self.svc.check_out(self.svc.user_by_badge("1002")["id"],
                           [CartLine(3, free_text="zip ties")])
        self.login("1001")
        self.app.show(AdminScreen)
        self.app.screen.tabs[0].new_item()
        text = self.app.dialogs[0].winfo_children()[1].cget("text")
        self.assertNotIn("starts with the 3", text)
        self.assertIn("starts at -3", text)

    def test_check_in_label(self):
        self.login("1002")
        self.assertEqual(self.app.screen.in_btn.cget("text"), "Check In\nreturn or add items")


class ConfigGuardTest(unittest.TestCase):
    def test_minimums(self):
        import tempfile
        from pathlib import Path
        from station import config
        path = Path(tempfile.mkdtemp()) / "c.ini"
        path.write_text("[station]\nundo_seconds = 0\nidle_timeout_seconds = 1\n", encoding="utf-8")
        s = config.load(path)
        self.assertEqual((s.undo_seconds, s.idle_timeout_seconds), (3, 15))


if __name__ == "__main__":
    unittest.main()
