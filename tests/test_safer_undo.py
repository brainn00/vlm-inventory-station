"""Safer Undo (keeps the cart) and Enter submitting popups."""

import re
import tkinter as tk
import unittest

from station.services import CartLine
from tests.test_ui import UITestCase, form_entries


def press_enter(testcase, dialog, key="<Return>"):
    """Fire the dialog's real Enter binding.

    Synthetic key events need window focus, which a test display may not
    give us, so run the Tcl binding script with fake event fields.
    """
    script = dialog.bind(key)
    testcase.assertTrue(script, f"{key} is not bound on the dialog")
    keysym = key.strip("<>")
    fields = {"%K": keysym, "%W": str(dialog), "%A": "{}", "%d": "{}", "%T": "2"}
    script = re.sub(r"%[#a-zA-Z]", lambda m: fields.get(m.group(0), "0"), script)
    broke = False
    try:
        dialog.tk.eval(script)
    except tk.TclError as e:
        # Outside a real event, a "break" result shows up as this error.
        if "break" not in str(e):
            raise
        broke = True
    testcase.pump()
    return broke


class SaferUndoTest(UITestCase):
    def confirm_for(self, mode, lines):
        """Save lines for the operator and return the ConfirmScreen."""
        from station.ui.screens import ConfirmScreen
        self.login("1002")
        user = self.app.user["id"]
        fn = self.svc.check_out if mode == "check_out" else self.svc.check_in
        receipt = fn(user, [CartLine(qty=l["qty"], item_id=l["item"]["id"]) for l in lines])
        self.app.show(ConfirmScreen, receipt=receipt, cart=lines, mode=mode)
        self.pump()
        return self.app.screen

    def item(self, name):
        row = self.conn.execute("SELECT id FROM items WHERE name = ?", (name,)).fetchone()
        return dict(self.conn.execute("SELECT * FROM items WHERE id = ?", (row[0],)).fetchone())

    def test_done_is_packed_first(self):
        confirm = self.confirm_for("check_out", [{"item": self.item("Flux pen"), "free_text": None, "qty": 1}])
        buttons = confirm.done_btn.master.pack_slaves()
        self.assertIs(buttons[0], confirm.done_btn)
        self.assertIs(buttons[1], confirm.undo_btn)
        self.assertEqual(str(confirm.done_btn.cget("style")), "BigGood.TButton")
        self.assertNotIn("Big", str(confirm.undo_btn.cget("style")))
        self.assertEqual(confirm.undo_btn.cget("text"), "Undo and fix (10)")

    def test_undo_restores_check_out_cart(self):
        lines = [{"item": self.item("Flux pen"), "free_text": None, "qty": 2},
                 {"item": self.item("Heat gun"), "free_text": None, "qty": 1}]
        flux, gun = self.qty("Flux pen"), self.qty("Heat gun")
        confirm = self.confirm_for("check_out", lines)
        self.assertEqual(self.qty("Flux pen"), flux - 2)
        confirm.undo()
        self.pump()
        self.assertEqual(self.screen_name(), "CartScreen")
        cart = self.app.screen
        self.assertEqual(cart.mode, "check_out")
        self.assertEqual([(l["item"]["name"], l["qty"]) for l in cart.cart],
                         [("Flux pen", 2), ("Heat gun", 1)])
        self.assertIsNot(cart.cart[0], lines[0])           # copies, not the same dicts
        self.assertEqual(self.qty("Flux pen"), flux)
        self.assertEqual(self.qty("Heat gun"), gun)
        self.assertIn("Save check out (3 items)", cart.save_btn.cget("text"))
        self.assertEqual(len(self.app.dialogs), 1)

    def test_undo_alert_text(self):
        confirm = self.confirm_for("check_out", [{"item": self.item("Flux pen"), "free_text": None, "qty": 1}])
        confirm.undo()
        self.pump()
        texts = [w.cget("text") for w in self.app.dialogs[0].winfo_children() if w.winfo_class() == "TLabel"]
        self.assertIn("Undone. Your cart is back. Fix it and save again.", texts)

    def test_undo_restores_check_in_cart_and_ticks(self):
        drill = self.item("Drill, cordless 20V")
        op = self.svc.user_by_badge("1002")["id"]
        self.svc.check_out(op, [CartLine(2, drill["id"])])
        self.login("1002")
        from station.ui.screens import CartScreen
        self.app.show(CartScreen, mode="check_in")
        self.pump()
        cart = self.app.screen
        cart.toggle_out(cart.items_out[0], True)
        qty_before = self.qty("Drill, cordless 20V")
        cart.save()
        self.pump()
        self.assertEqual(self.screen_name(), "ConfirmScreen")
        self.assertEqual(self.qty("Drill, cordless 20V"), qty_before + 2)
        self.app.screen.undo()
        self.pump()
        self.assertEqual(self.screen_name(), "CartScreen")
        cart = self.app.screen
        self.assertEqual(cart.mode, "check_in")
        self.assertEqual([(l["item"]["id"], l["qty"]) for l in cart.cart], [(drill["id"], 2)])
        self.assertTrue(cart.out_vars[drill["id"]].get())
        self.assertEqual(self.qty("Drill, cordless 20V"), qty_before)
        self.assertEqual(len(self.svc.items_out(op)), 1)

    def test_restored_cart_can_be_saved_again(self):
        confirm = self.confirm_for("check_out", [{"item": self.item("Flux pen"), "free_text": None, "qty": 1}])
        start = self.qty("Flux pen") + 1
        confirm.undo()
        self.pump()
        self.app.screen.cart[0]["qty"] = 3
        self.app.screen.save()
        self.pump()
        self.assertEqual(self.screen_name(), "ConfirmScreen")
        self.assertEqual(self.qty("Flux pen"), start - 3)

    def test_failed_undo_goes_home_with_message(self):
        lines = [{"item": self.item("Flux pen"), "free_text": None, "qty": 1}]
        confirm = self.confirm_for("check_out", lines)
        self.svc.undo(confirm.receipt.batch_id, self.app.user["id"])    # undone elsewhere first
        confirm.undo()
        self.pump()
        self.assertEqual(self.screen_name(), "HomeScreen")
        self.assertEqual(len(self.app.dialogs), 1)
        texts = [w.cget("text") for w in self.app.dialogs[0].winfo_children() if w.winfo_class() == "TLabel"]
        self.assertTrue(any(t.startswith("Undo did not work:") for t in texts))

    def test_countdown_label_starts_in_on_show(self):
        confirm = self.confirm_for("check_out", [{"item": self.item("Flux pen"), "free_text": None, "qty": 1}])
        self.assertEqual(confirm.remaining, 9)
        self.assertEqual(confirm.undo_btn.cget("text"), "Undo and fix (10)")


class EnterSubmitsPopupTest(UITestCase):
    def open_other(self, prefill="blue tape"):
        from station.ui.screens import CartScreen
        self.login("1002")
        self.app.show(CartScreen, mode="check_out")
        self.pump()
        self.app.screen.add_other(prefill=prefill)
        self.pump()
        return self.app.screen, self.app.dialogs[0]

    def test_enter_submits_form(self):
        cart, dialog = self.open_other()
        self.assertTrue(press_enter(self, dialog))       # returns "break"
        self.assertEqual(self.app.dialogs, [])
        self.assertEqual([l["free_text"] for l in cart.cart], ["blue tape"])

    def test_keypad_enter_submits_form(self):
        cart, dialog = self.open_other("green tape")
        press_enter(self, dialog, "<KP_Enter>")
        self.assertEqual(self.app.dialogs, [])
        self.assertEqual([l["free_text"] for l in cart.cart], ["green tape"])

    def test_enter_submits_once(self):
        cart, dialog = self.open_other()
        dialog._enter()
        dialog._enter()                                 # dialog is gone; must not add twice
        self.assertEqual(len(cart.cart), 1)

    def test_enter_closes_alert(self):
        self.login("1002")
        self.app.alert("hello")
        self.pump()
        self.assertEqual(len(self.app.dialogs), 1)
        press_enter(self, self.app.dialogs[0])
        self.assertEqual(self.app.dialogs, [])

    def test_enter_with_form_error_keeps_dialog_open(self):
        cart, dialog = self.open_other(prefill="")
        press_enter(self, dialog)
        self.assertIn(dialog, self.app.dialogs)
        self.assertIn("Describe the item", dialog.error.cget("text"))
        self.assertEqual(cart.cart, [])

    def test_enter_ignored_on_yes_no_question(self):
        # A badge tap ends with Enter. It must not answer someone else's question.
        called = []
        self.login("1002")
        self.app.confirm("Discard your cart?", lambda: called.append(1), danger=True)
        self.pump()
        press_enter(self, self.app.dialogs[0])
        self.assertEqual(called, [])
        self.assertEqual(len(self.app.dialogs), 1)

    def test_escape_still_closes(self):
        cart, dialog = self.open_other()
        press_enter(self, dialog, "<Escape>")
        self.assertEqual(self.app.dialogs, [])
        self.assertEqual(cart.cart, [])


if __name__ == "__main__":
    unittest.main()
