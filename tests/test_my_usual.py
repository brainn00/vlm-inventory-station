"""My usual: the items a person checks out most, and the buttons that show them."""

import unittest

from station.services import CartLine
from tests.test_services import ServiceTestCase
from tests.test_ui import UITestCase


class FrequentItemsTest(ServiceTestCase):
    def out(self, name, times=1, user=None):
        for _ in range(times):
            self.svc.check_out(user or self.op, [CartLine(1, self.item(name)["id"])])

    def names(self, **kw):
        return [i["name"] for i in self.svc.frequent_items(self.op, **kw)]

    def old_line(self, name, user=None, days=40):
        """A check out dated days ago. Written directly, as history is append-only."""
        self.conn.execute(
            "INSERT INTO transactions (batch_id, user_id, item_id, action, qty, created_at)"
            " VALUES ('old', ?, ?, 'check_out', 1, datetime('now', 'localtime', ?))",
            (user or self.op, self.item(name)["id"], f"-{days} days"),
        )

    def test_empty_for_new_user(self):
        self.assertEqual(self.svc.frequent_items(self.op), [])

    def test_ordered_by_count_then_name(self):
        self.out("Heat gun", 1)
        self.out("Multimeter", 3)
        self.out("Flux pen", 2)
        self.out("Calipers, digital 6 in", 2)
        rows = self.svc.frequent_items(self.op)
        self.assertEqual([(r["name"], r["times"]) for r in rows],
                         [("Multimeter", 3), ("Calipers, digital 6 in", 2),
                          ("Flux pen", 2), ("Heat gun", 1)])

    def test_rows_have_item_columns(self):
        self.out("Heat gun")
        row = self.svc.frequent_items(self.op)[0]
        self.assertEqual(row["tray_number"], 1)
        self.assertEqual(row["kind"], "returnable")
        self.assertIn("id", row)

    def test_thirty_day_window(self):
        self.out("Heat gun")
        for _ in range(5):
            self.old_line("Multimeter")
        self.assertEqual(self.names(), ["Heat gun"])
        self.assertEqual(self.names(days=60), ["Multimeter", "Heat gun"])

    def test_undone_lines_excluded(self):
        r = self.svc.check_out(self.op, [CartLine(1, self.item("Heat gun")["id"])])
        self.svc.undo(r.batch_id, self.op)
        self.out("Flux pen")
        self.assertEqual(self.names(), ["Flux pen"])

    def test_check_in_not_counted(self):
        self.svc.check_in(self.op, [CartLine(1, self.item("Heat gun")["id"])])
        self.assertEqual(self.names(), [])

    def test_free_text_excluded(self):
        self.svc.check_out(self.op, [CartLine(2, free_text="orange tape")])
        self.out("Heat gun")
        self.assertEqual(self.names(), ["Heat gun"])

    def test_inactive_excluded(self):
        self.out("Heat gun")
        self.out("Flux pen")
        self.conn.execute("UPDATE items SET active = 0 WHERE name = 'Heat gun'")
        self.assertEqual(self.names(), ["Flux pen"])

    def test_limit(self):
        for name in ("Heat gun", "Flux pen", "Multimeter", "Safety glasses"):
            self.out(name)
        self.assertEqual(len(self.names()), 4)
        self.assertEqual(len(self.names(limit=2)), 2)
        self.assertEqual(len(self.svc.frequent_items(self.op)), 4)

    def test_default_limit_is_six(self):
        for row in self.conn.execute("SELECT name FROM items LIMIT 8").fetchall():
            self.out(row["name"])
        self.assertEqual(len(self.names()), 6)

    def test_per_user(self):
        self.out("Heat gun", 2)
        self.out("Flux pen", 1, user=self.admin)
        self.assertEqual(self.names(), ["Heat gun"])
        self.assertEqual([i["name"] for i in self.svc.frequent_items(self.admin)], ["Flux pen"])


class MyUsualFitTest(unittest.TestCase):
    def test_six_long_names_fit_at_1280(self):
        import tkinter as tk
        from tests.test_ui import make_root
        from station import db, seed
        from station.config import Settings
        from station.services import CartLine, InventoryService
        from station.ui.core import StationApp
        from station.ui.screens import CartScreen
        root = make_root()
        try:
            root.deiconify()
            root.geometry("1280x800+0+0")
            conn = db.connect(":memory:")
            seed.load(conn)
            svc = InventoryService(conn)
            app = StationApp(root, Settings(), svc)
            root.update()
            op = svc.user_by_badge("1002")
            ids = [r["id"] for r in sorted(svc.list_items(), key=lambda r: -len(r["name"]))[:6]]
            for i in ids:
                svc.check_out(op["id"], [CartLine(1, i)])
            app.login(op)
            app.show(CartScreen, mode="check_out")
            root.update()
            row = app.screen.usual_row
            self.assertEqual(len(app.screen.usual_buttons), 6)
            last = app.screen.usual_buttons[-1]
            right_edge = last.winfo_rootx() + last.winfo_width() - root.winfo_rootx()
            self.assertLessEqual(right_edge, root.winfo_width())
            for b in app.screen.usual_buttons:
                self.assertGreaterEqual(b.winfo_width(), b.winfo_reqwidth() - 2)
            conn.close()
        finally:
            for job in root.tk.splitlist(root.tk.call("after", "info")):
                root.tk.call("after", "cancel", job)
            root.destroy()


class MyUsualScreenTest(UITestCase):
    def start_cart(self, badge="1002", mode="check_out"):
        from station.ui.screens import CartScreen
        self.login(badge)
        self.app.show(CartScreen, mode=mode)
        self.pump()
        return self.app.screen

    def history(self, badge="1002"):
        from station.services import CartLine
        uid = self.svc.user_by_badge(badge)["id"]
        heat = self.conn.execute("SELECT id FROM items WHERE name = 'Heat gun'").fetchone()[0]
        flux = self.conn.execute("SELECT id FROM items WHERE name = 'Flux pen'").fetchone()[0]
        self.svc.check_out(uid, [CartLine(1, heat), CartLine(1, flux)])
        self.svc.check_out(uid, [CartLine(1, flux)])

    def test_buttons_appear_in_order(self):
        self.history()
        cart = self.start_cart()
        self.assertIsNotNone(cart.usual_row)
        texts = [b.cget("text") for b in cart.usual_buttons]
        self.assertEqual(texts, ["Flux pen\ntray 3", "Heat gun\ntray 1"])

    def test_tap_adds_to_cart(self):
        self.history()
        cart = self.start_cart()
        cart.usual_buttons[1].invoke()
        self.pump()
        self.assertEqual([(l["item"]["name"], l["qty"]) for l in cart.cart], [("Heat gun", 1)])
        cart.usual_buttons[1].invoke()
        self.assertEqual(cart.cart[0]["qty"], 2)

    def test_row_hidden_for_new_user(self):
        self.history("1002")
        cart = self.start_cart("1001")
        self.assertIsNone(cart.usual_row)
        self.assertEqual(cart.usual_buttons, [])

    def test_row_hidden_in_check_in_mode(self):
        self.history()
        cart = self.start_cart(mode="check_in")
        self.assertIsNone(cart.usual_row)

    def test_long_names_truncated(self):
        from station.ui.screens import CartScreen
        text = CartScreen._usual_text({"name": "Nitrile gloves, size L (box)", "tray_number": 5})
        self.assertEqual(text, "Nitrile gloves, size…\ntray 5")
        first = text.split("\n")[0]
        self.assertLessEqual(len(first), 22)

    def test_save_button_stays_on_screen_at_1280x800(self):
        self.history()
        self.root.geometry("1280x800")
        cart = self.start_cart()
        self.root.geometry("1280x800")
        self.pump()
        bottom = cart.save_btn.winfo_rooty() + cart.save_btn.winfo_height()
        self.assertLessEqual(bottom, self.root.winfo_rooty() + 800)
        self.assertGreater(cart.save_btn.winfo_height(), 1)


if __name__ == "__main__":
    unittest.main()
