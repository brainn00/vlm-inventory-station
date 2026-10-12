"""VLM inventory station entry point.

    python app.py                 start the station screen
    python app.py --seed          load fake demo data into an empty database
    python app.py --check         self-test: database, backup folder, email
    python app.py --backup        copy the database to the backup folder
    python app.py --export DIR    write items and transactions CSV files
    python app.py --add-admin "Name"   enroll an admin (asks for the badge)
    python app.py --config FILE   use a different config file (any command)
"""

import argparse
import getpass
import logging
import logging.handlers
import sys
from pathlib import Path

from station import __version__, config, db, seed
from station.notify import BackgroundNotifier, Notifier
from station.services import InventoryService, ValidationError, self_check

log = logging.getLogger("station")


def setup_logging(log_dir, console=True, filename="station.log"):
    """Log to logs/<filename> (5 files of 1 MB, oldest dropped) and the console.

    The station and one-shot commands (like the nightly --backup) use
    different files. On Windows, two processes rolling over the same log
    file collide.
    """
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in list(root.handlers):
        root.removeHandler(h)
        h.close()
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    fh = logging.handlers.RotatingFileHandler(
        log_dir / filename, maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if console and sys.stderr is not None:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)


class SingleInstance:
    """Hold a lock file so a second copy of the station refuses to start.

    Task Scheduler restarts the app if it stops. Without this lock, a restart
    that fires while the app is still running would open a second window.
    """

    def __init__(self, path):
        self.path = Path(path)
        self.fh = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a+")
        try:
            if sys.platform == "win32":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.fh.close()
            self.fh = None
            return False
        return True

    def release(self):
        if self.fh:
            self.fh.close()
            self.fh = None


def build_parser():
    p = argparse.ArgumentParser(prog="app.py", description="VLM inventory station")
    p.add_argument("--config", help="path to config.ini (default: config.ini next to app.py)")
    p.add_argument("--check", action="store_true", help="run the self-test and exit")
    p.add_argument("--backup", action="store_true", help="back up the database and exit")
    p.add_argument("--seed", action="store_true", help="load fake demo data and exit")
    p.add_argument("--export", metavar="DIR", help="write CSV files to DIR and exit")
    p.add_argument("--add-admin", metavar="NAME",
                   help="enroll an admin and exit; asks for the badge (needed on a new database)")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    settings = config.load(args.config)
    command = args.check or args.backup or args.seed or args.export or args.add_admin
    setup_logging(settings.log_dir, filename="commands.log" if command else "station.log")

    try:
        conn = db.connect(settings.db_path)
    except Exception as e:
        log.exception("Cannot open database %s", settings.db_path)
        print(f"Cannot open database {settings.db_path}: {e}", file=sys.stderr)
        return 2

    try:
        return _run(args, settings, conn, command)
    finally:
        conn.close()


def _run(args, settings, conn, command):
    notifier = Notifier(settings)
    # Commands run to completion, so they can send email on this thread.
    svc = InventoryService(conn, notifier if command else BackgroundNotifier(notifier))

    if args.seed:
        if seed.load(conn):
            print(f"Loaded fake demo data into {settings.db_path}")
            print("Demo badges: 1001 (admin), 1002 (operator)")
        else:
            print("Database already has items or users. Seed skipped.")
    if args.add_admin:
        # Hidden input: the badge number never shows on screen or in shell history.
        badge = getpass.getpass("Tap the badge now (input is hidden), then press Enter: ")
        try:
            svc.enroll_user(badge, args.add_admin, role="admin")
        except ValidationError as e:
            print(f"Not enrolled: {e}", file=sys.stderr)
            return 1
        print(f"Enrolled {args.add_admin.strip()} as admin.")
    if args.check:
        failed = False
        for name, ok, detail in self_check(settings, conn, notifier):
            # Email that is simply not set up is a warning, not a failure.
            warn = name == "email" and not settings.email_enabled
            mark = "OK  " if ok else ("WARN" if warn else "FAIL")
            failed = failed or not (ok or warn)
            print(f"[{mark}] {name}: {detail}")
        if failed:
            return 1
    if args.backup:
        target = svc.backup(settings.backup_dir, settings.backup_keep)
        print(f"Backup written to {target}")
    if args.export:
        for path in svc.export_csv(args.export).values():
            print(f"Wrote {path}")
    if command:
        return 0

    lock = SingleInstance(settings.log_dir / "station.lock")
    if not lock.acquire():
        log.warning("Station already running. Exiting.")
        print("The station is already running.", file=sys.stderr)
        return 3
    try:
        from station.ui import run
        log.info("Station %s starting. Database %s", __version__, settings.db_path)
        run(settings, svc)
        log.info("Station closed")
    finally:
        lock.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
