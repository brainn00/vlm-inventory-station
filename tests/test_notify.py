import unittest
from unittest import mock

from station.config import Settings
from station.notify import BackgroundNotifier, Notifier

ITEM = {"name": "Flux pen", "tray_number": 3, "current_qty": 2, "min_qty": 6}


class NotifierTest(unittest.TestCase):
    def test_unconfigured_logs_instead(self):
        n = Notifier(Settings())
        with self.assertLogs("station.notify", "INFO") as logs:
            self.assertFalse(n.send_low_stock([ITEM]))
        self.assertIn("Low stock: Flux pen", logs.output[0])

    def test_sends_through_smtp(self):
        s = Settings(smtp_host="relay.example", from_addr="vlm@example.com",
                     to_addrs=["a@example.com", "b@example.com"])
        with mock.patch("smtplib.SMTP") as smtp:
            self.assertTrue(Notifier(s).send_low_stock([ITEM, dict(ITEM, name="Solder")]))
        msg = smtp.return_value.__enter__.return_value.send_message.call_args[0][0]
        self.assertEqual(msg["Subject"], "Low stock: 2 items")
        self.assertEqual(msg["To"], "a@example.com, b@example.com")
        self.assertIn("Flux pen (tray 3): 2 left, minimum 6", msg.get_content())

    def test_smtp_failure_returns_false(self):
        s = Settings(smtp_host="relay.example", from_addr="x@example.com", to_addrs=["a@example.com"])
        with mock.patch("smtplib.SMTP", side_effect=OSError("refused")):
            with self.assertLogs("station.notify", "ERROR"):
                self.assertFalse(Notifier(s).send_low_stock([ITEM]))

    def test_background_sends_on_thread(self):
        inner = mock.Mock()
        t = BackgroundNotifier(inner).send_low_stock([ITEM])
        t.join(2)
        inner.send_low_stock.assert_called_once_with([ITEM])


if __name__ == "__main__":
    unittest.main()
