from __future__ import annotations

import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path


BACKUP_PREFIX = "bm-shop-"
BACKUP_SUFFIX = ".sqlite3"
DEFAULT_RETENTION = 7


def create_sqlite_backup(database_path: str, backup_directory: str | Path,
                         retention: int = DEFAULT_RETENTION) -> Path:
    if not database_path or database_path == ":memory:":
        raise ValueError("Automatic backups require a file-backed SQLite database.")
    if retention < 1:
        raise ValueError("Backup retention must be at least one copy.")

    source_path = Path(database_path)
    if not source_path.is_file():
        raise FileNotFoundError(f"Database file not found: {source_path}")

    backup_dir = Path(backup_directory)
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(backup_dir, 0o700)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destination_path = backup_dir / f"{BACKUP_PREFIX}{timestamp}{BACKUP_SUFFIX}"
    fd, temporary_path = tempfile.mkstemp(prefix=".bm-shop-", suffix=".tmp", dir=backup_dir)
    os.close(fd)
    os.chmod(temporary_path, 0o600)

    try:
        with sqlite3.connect(source_path, timeout=30) as source:
            with sqlite3.connect(temporary_path, timeout=30) as destination:
                source.backup(destination)
                result = destination.execute("PRAGMA integrity_check").fetchone()
                if not result or result[0] != "ok":
                    raise sqlite3.DatabaseError("Backup failed SQLite integrity_check.")
        os.replace(temporary_path, destination_path)
        os.chmod(destination_path, 0o600)
        existing = sorted(
            backup_dir.glob(f"{BACKUP_PREFIX}*{BACKUP_SUFFIX}"),
            key=lambda path: path.name,
            reverse=True,
        )
        for expired in existing[retention:]:
            expired.unlink()
        return destination_path
    except Exception:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)
        if destination_path.exists():
            destination_path.unlink()
        raise
