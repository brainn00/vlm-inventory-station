import contextlib
import io
import logging
import shutil
import tempfile
import unittest
from pathlib import Path

import app
from station import config


class AppCommandTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.ini = self.dir / "config.ini"
        self.ini.write_text(
            "[paths]\n"
            f"database = {self.dir / 'data' / 'station.db'}\n"
            f"logs = {self.dir / 'logs'}\n"
            f"backups = {self.dir / 'backups'}\n"
            "backup_keep = 2\n",
            encoding="utf-8",
        )

    def tearDown(self):
        # Release the log file so Windows lets us delete the folder.
        for h in list(logging.getLogger().handlers):
            logging.getLogger().removeHandler(h)
            h.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_app(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = app.main(["--config", str(self.ini), *args])
        return code, out.getvalue()

    def test_seed_then_seed_again(self):
        code, out = self.run_app("--seed")
        self.assertEqual(code, 0)
        self.assertIn("Loaded fake demo data", out)
        code, out = self.run_app("--seed")
        self.assertIn("Seed skipped", out)

    def test_check_passes_without_email(self):
        self.run_app("--seed")
        code, out = self.run_app("--check")
        self.assertEqual(code, 0, out)
        self.assertIn("[OK  ] database", out)
        self.assertIn("[OK  ] backup folder", out)
        self.assertIn("[WARN] email", out)

    def test_backup_keeps_n_copies(self):
        self.run_app("--seed")
        for _ in range(3):
            code, out = self.run_app("--backup")
            self.assertEqual(code, 0)
        # Same-second backups share a name, so expect 1 or 2 files, never 3.
        self.assertLessEqual(len(list((self.dir / "backups").glob("station-*.db"))), 2)

    def test_export(self):
        self.run_app("--seed")
        code, out = self.run_app("--export", str(self.dir / "exports"))
        self.assertEqual(code, 0)
        self.assertEqual(len(list((self.dir / "exports").glob("*.csv"))), 2)

    def test_log_file_written(self):
        self.run_app("--seed")
        # Commands log to their own file so they never collide with the station's log.
        self.assertTrue((self.dir / "logs" / "commands.log").exists())
        self.assertFalse((self.dir / "logs" / "station.log").exists())

    def test_add_admin_on_empty_database(self):
        from unittest import mock
        with mock.patch("getpass.getpass", return_value=" 5005 "):
            code, out = self.run_app("--add-admin", "First Admin")
        self.assertEqual(code, 0)
        self.assertIn("Enrolled First Admin as admin", out)
        self.assertNotIn("5005", out)
        with mock.patch("getpass.getpass", return_value="5005"):
            code, _ = self.run_app("--add-admin", "Someone Else")
        self.assertEqual(code, 1)

    def test_config_loads_values(self):
        s = config.load(self.ini)
        self.assertEqual(s.backup_keep, 2)
        self.assertFalse(s.email_enabled)

    def test_example_config_parses(self):
        s = config.load(Path(app.__file__).parent / "config.example.ini")
        self.assertEqual(s.idle_timeout_seconds, 60)
        self.assertFalse(s.fullscreen)


class SingleInstanceTest(unittest.TestCase):
    def test_second_lock_refused(self):
        d = Path(tempfile.mkdtemp())
        try:
            a, b = app.SingleInstance(d / "x.lock"), app.SingleInstance(d / "x.lock")
            self.assertTrue(a.acquire())
            self.assertFalse(b.acquire())
            a.release()
            self.assertTrue(b.acquire())
            b.release()
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
