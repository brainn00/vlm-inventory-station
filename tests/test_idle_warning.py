"""Idle warning, cart grace, and the related settings.

Timers are driven by calling the app's methods directly, not by waiting.
"""

import os
import tempfile
import unittest

from station import config
from tests.test_ui import UITestCase


def warning_text(app):
    return app._warning._count.cget("text")


class IdleWarningTest(UITestCase):
    def fill_cart(self, login=True):
        from station.ui.screens import CartScreen
        if login:
            self.login("1002")
        self.app.show(CartScreen, mode="check_out")
        self.pump()
        cart = self.app.screen
        cart.search.var.set("gloves")
        self.pump()
        cart.add_top_result()
        self.pump()
        self.assertTrue(cart.cart)
        return cart

    def test_warning_shows_countdown(self):
        self.login("1002")
        self.app._show_idle_warning()
        self.pump()
        self.assertIsNotNone(self.app._warning)
        self.assertEqual(self.app.dialogs, [self.app._warning])
        self.assertEqual(warning_text(self.app), "You will be logged out in 15 seconds.")
        self.assertEqual(self.app._warning.buttons[0].cget("text"), "I'm still here")
        self.app._warning._tick()
        self.assertEqual(warning_text(self.app), "You will be logged out in 14 seconds.")

    def test_countdown_stops_at_zero_and_singular(self):
        self.login("1002")
        self.app._show_idle_warning()
        w = self.app._warning
        for _ in range(14):
            w._tick()
        self.assertEqual(warning_text(self.app), "You will be logged out in 1 second.")
        w._tick()
        self.assertEqual(warning_text(self.app), "You will be logged out in 0 seconds.")
        self.assertIsNone(w._tick_job)

    def test_no_warning_when_logged_out(self):
        self.app._show_idle_warning()
        self.assertIsNone(self.app._warning)
        self.assertEqual(self.app.dialogs, [])
        self.assertIsNone(self.app._warn_job)

    def test_second_call_does_not_stack_dialogs(self):
        self.login("1002")
        self.app._show_idle_warning()
        self.app._show_idle_warning()
        self.assertEqual(len(self.app.dialogs), 1)

    def test_touch_closes_warning_and_reschedules(self):
        self.login("1002")
        old_idle = self.app._idle_job
        self.assertIsNotNone(old_idle)
        self.assertIsNotNone(self.app._warn_job)
        self.app._show_idle_warning()
        w = self.app._warning
        self.app.touch()
        self.pump()
        self.assertIsNone(self.app._warning)
        self.assertEqual(self.app.dialogs, [])
        self.assertIsNone(w._tick_job)
        self.assertIsNotNone(self.app._idle_job)
        self.assertNotEqual(self.app._idle_job, old_idle)
        self.assertIsNotNone(self.app._warn_job)

    def test_button_press_event_closes_warning(self):
        self.login("1002")
        self.app._show_idle_warning()
        self.pump()
        self.app._warning.buttons[0].event_generate("<Button-1>", x=5, y=5)
        self.pump()
        self.assertIsNone(self.app._warning)
        self.assertEqual(self.app.dialogs, [])
        self.assertEqual(self.screen_name(), "HomeScreen")

    def test_key_anywhere_closes_warning(self):
        self.login("1002")
        self.app._show_idle_warning()
        self.pump()
        # The window is withdrawn, so a real key event has no focus to land on.
        # Check the app-wide binding exists, then call it the way Tk would.
        self.assertTrue(self.root.bind_all("<Key>"))
        self.app.touch(object())
        self.pump()
        self.assertIsNone(self.app._warning)

    def test_logout_closes_warning(self):
        self.login("1002")
        self.app._show_idle_warning()
        w = self.app._warning
        self.app.idle_timeout()
        self.pump()
        self.assertEqual(self.screen_name(), "IdleScreen")
        self.assertIsNone(self.app._warning)
        self.assertEqual(self.app.dialogs, [])
        self.assertIsNone(w._tick_job)
        self.assertIsNone(self.app._idle_job)
        self.assertIsNone(self.app._warn_job)

    def test_warning_due_shows_warning_inside_window(self):
        self.login("1002")
        self.app._last_touch -= 50     # 10 seconds left of 60, inside the 15 second window
        self.app._warning_due()
        self.pump()
        self.assertIsNotNone(self.app._warning)

    def test_warning_due_early_rearms(self):
        self.login("1002")
        self.app._warning_due()
        self.assertIsNone(self.app._warning)
        self.assertIsNotNone(self.app._warn_job)

    def test_logout_due_early_rearms(self):
        self.login("1002")
        self.app._logout_due()
        self.assertEqual(self.screen_name(), "HomeScreen")
        self.assertIsNotNone(self.app._idle_job)

    def test_plain_timeout_message(self):
        self.login("1002")
        self.assertEqual(self.app._timeout_seconds(), 60)
        self.app.idle_timeout()
        self.pump()
        msg = self.app.screen.message.cget("text")
        self.assertEqual(msg, "Logged out after 1 minute with no activity.")
        self.assertNotIn("cart", msg)

    def test_cart_timeout_used_when_cart_has_lines(self):
        self.login("1002")
        self.assertEqual(self.app._timeout_seconds(), 60)
        self.fill_cart(login=False)
        self.assertEqual(self.app._timeout_seconds(), 120)
        self.assertEqual(self.app._warning_seconds(120), 15)

    def test_empty_cart_uses_normal_timeout(self):
        from station.ui.screens import CartScreen
        self.login("1002")
        self.app.show(CartScreen, mode="check_out")
        self.pump()
        self.assertEqual(self.app.screen.cart, [])
        self.assertEqual(self.app._timeout_seconds(), 60)

    def test_cart_timeout_rearms_after_first_line(self):
        self.fill_cart()
        self.app._last_touch -= 50     # touch ran before the line was added
        self.app._warning_due()        # 120 second timeout: 55 seconds to the warning
        self.assertIsNone(self.app._warning)
        self.app._logout_due()
        self.assertEqual(self.screen_name(), "CartScreen")

    def test_message_says_cart_not_saved(self):
        self.fill_cart()
        self.app._show_idle_warning()
        self.app.idle_timeout()
        self.pump()
        self.assertEqual(self.screen_name(), "IdleScreen")
        self.assertEqual(self.app.screen.message.cget("text"),
                         "Logged out after 2 minutes with no activity. Your cart was not saved.")
        self.assertEqual(self.app.dialogs, [])

    def test_warning_off_with_zero(self):
        self.settings.idle_warning_seconds = 0
        self.login("1002")
        self.assertIsNone(self.app._warn_job)
        self.assertIsNotNone(self.app._idle_job)
        self.app._show_idle_warning()
        self.assertIsNone(self.app._warning)
        self.assertEqual(self.app.dialogs, [])

    def test_badge_switch_still_works_after_warning(self):
        self.login("1002")
        self.app._show_idle_warning()
        self.pump()
        self.app.touch()
        self.assertTrue(self.app.try_badge_switch("1001"))
        self.pump()
        self.assertEqual(self.app.user["name"], self.svc.user_by_badge("1001")["name"])
        self.assertIsNone(self.app._warning)


class ConfigTest(unittest.TestCase):
    def load(self, station_lines):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "config.ini")
            with open(path, "w", encoding="utf-8") as f:
                f.write("[station]\n" + station_lines + "\n")
            return config.load(path)

    def test_defaults(self):
        s = config.Settings()
        self.assertEqual((s.idle_timeout_seconds, s.idle_warning_seconds, s.idle_timeout_cart_seconds),
                         (60, 15, 120))
        s = config.load(os.path.join(tempfile.gettempdir(), "no-such-config.ini"))
        self.assertEqual((s.idle_warning_seconds, s.idle_timeout_cart_seconds), (15, 120))

    def test_values_are_read(self):
        s = self.load("idle_timeout_seconds = 90\nidle_warning_seconds = 20\nidle_timeout_cart_seconds = 300")
        self.assertEqual((s.idle_timeout_seconds, s.idle_warning_seconds, s.idle_timeout_cart_seconds),
                         (90, 20, 300))

    def test_cart_timeout_at_least_idle_timeout(self):
        s = self.load("idle_timeout_seconds = 90\nidle_timeout_cart_seconds = 30")
        self.assertEqual(s.idle_timeout_cart_seconds, 90)

    def test_warning_zero_is_kept(self):
        self.assertEqual(self.load("idle_warning_seconds = 0").idle_warning_seconds, 0)

    def test_negative_warning_becomes_zero(self):
        self.assertEqual(self.load("idle_warning_seconds = -5").idle_warning_seconds, 0)

    def test_warning_clamped_below_timeout(self):
        s = self.load("idle_timeout_seconds = 40\nidle_warning_seconds = 40")
        self.assertEqual(s.idle_warning_seconds, 20)
        s = self.load("idle_timeout_seconds = 5\nidle_warning_seconds = 100")
        self.assertEqual(s.idle_timeout_seconds, 15)
        self.assertEqual(s.idle_warning_seconds, 7)


if __name__ == "__main__":
    unittest.main()
