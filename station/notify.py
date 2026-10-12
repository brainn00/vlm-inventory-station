"""Low-stock email through the company SMTP relay.

If email is not configured, messages go to the log file instead. The station
keeps working either way: a failed email never blocks a checkout.
"""

import logging
import smtplib
from email.message import EmailMessage

log = logging.getLogger(__name__)


class Notifier:
    def __init__(self, settings):
        self.s = settings

    def send(self, subject, body):
        if not self.s.email_enabled:
            log.info("Email not configured. Would send: %s | %s", subject, body)
            return False
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.s.from_addr
        msg["To"] = ", ".join(self.s.to_addrs)
        msg.set_content(body)
        try:
            with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=10) as smtp:
                smtp.send_message(msg)
            log.info("Email sent: %s", subject)
            return True
        except (OSError, smtplib.SMTPException):
            log.exception("Email failed: %s", subject)
            return False

    def send_low_stock(self, items):
        if not items:
            return False
        if len(items) == 1:
            subject = f"Low stock: {items[0]['name']}"
        else:
            subject = f"Low stock: {len(items)} items"
        lines = [
            f"- {i['name']} (tray {i['tray_number']}): {i['current_qty']} left, minimum {i['min_qty']}"
            for i in items
        ]
        body = "These VLM items dropped below their minimum:\n\n" + "\n".join(lines) + "\n\nPlease reorder."
        return self.send(subject, body)

    def check(self):
        """Return (ok, detail) for the --check command."""
        if not self.s.email_enabled:
            return False, "not configured (low-stock alerts go to the log)"
        try:
            with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=10) as smtp:
                code, _ = smtp.noop()
            return code == 250, f"{self.s.smtp_host}:{self.s.smtp_port} answered {code}"
        except (OSError, smtplib.SMTPException) as e:
            return False, f"{self.s.smtp_host}:{self.s.smtp_port} unreachable ({e})"
