"""Settings, read from config.ini.

Nothing site-specific lives in the code. Copy config.example.ini to
config.ini and edit it. config.ini is ignored by Git, so real addresses and
paths never get committed.
"""

import configparser
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

APP_DIR = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    db_path: Path = APP_DIR / "data" / "station.db"
    log_dir: Path = APP_DIR / "logs"
    backup_dir: Path = APP_DIR / "backups"
    backup_keep: int = 14
    export_dir: Path = APP_DIR / "exports"
    smtp_host: str = ""
    smtp_port: int = 25
    from_addr: str = ""
    to_addrs: List[str] = field(default_factory=list)
    idle_timeout_seconds: int = 60
    idle_warning_seconds: int = 15
    idle_timeout_cart_seconds: int = 120
    undo_seconds: int = 10
    fullscreen: bool = False
    font_size: int = 14

    @property
    def email_enabled(self):
        return bool(self.smtp_host and self.from_addr and self.to_addrs)


def _path(value):
    p = Path(value).expanduser()
    return p if p.is_absolute() else APP_DIR / p


def load(path=None):
    """Load settings. A missing file gives the defaults."""
    s = Settings()
    path = Path(path) if path else APP_DIR / "config.ini"
    if not path.exists():
        return s
    cp = configparser.ConfigParser()
    cp.read(path, encoding="utf-8")
    if cp.has_section("paths"):
        sec = cp["paths"]
        s.db_path = _path(sec.get("database", str(s.db_path)))
        s.log_dir = _path(sec.get("logs", str(s.log_dir)))
        s.backup_dir = _path(sec.get("backups", str(s.backup_dir)))
        s.backup_keep = sec.getint("backup_keep", s.backup_keep)
        s.export_dir = _path(sec.get("exports", str(s.export_dir)))
    if cp.has_section("email"):
        sec = cp["email"]
        s.smtp_host = sec.get("smtp_host", "").strip()
        s.smtp_port = sec.getint("smtp_port", s.smtp_port)
        s.from_addr = sec.get("from_addr", "").strip()
        s.to_addrs = [a.strip() for a in sec.get("to_addrs", "").split(";") if a.strip()]
    if cp.has_section("station"):
        sec = cp["station"]
        s.idle_timeout_seconds = sec.getint("idle_timeout_seconds", s.idle_timeout_seconds)
        s.idle_warning_seconds = sec.getint("idle_warning_seconds", s.idle_warning_seconds)
        s.idle_timeout_cart_seconds = sec.getint("idle_timeout_cart_seconds", s.idle_timeout_cart_seconds)
        s.undo_seconds = sec.getint("undo_seconds", s.undo_seconds)
        s.fullscreen = sec.getboolean("fullscreen", s.fullscreen)
        s.font_size = sec.getint("font_size", s.font_size)
    # Guard against settings that would break the kiosk. 0 seconds of Undo
    # or idle time would log people out before they could act.
    s.undo_seconds = max(3, s.undo_seconds)
    s.idle_timeout_seconds = max(15, s.idle_timeout_seconds)
    # A cart never times out sooner than an empty screen. The warning has to fit
    # inside the timeout; 0 turns it off.
    s.idle_timeout_cart_seconds = max(s.idle_timeout_seconds, s.idle_timeout_cart_seconds)
    s.idle_warning_seconds = max(0, s.idle_warning_seconds)
    if s.idle_warning_seconds >= s.idle_timeout_seconds:
        s.idle_warning_seconds = s.idle_timeout_seconds // 2
    s.backup_keep = max(1, s.backup_keep)
    return s
