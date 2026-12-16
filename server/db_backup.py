#!/usr/bin/env python3
"""
Consistent SQLite hot backup (VACUUM INTO) + verified integrity restore check.
Keeps the latest 14 daily snapshots inside <archive_root>/.index/backups/.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

CST = timezone(timedelta(hours=8))


def create_verified_db_backup(db_path: Path, keep_last: int = 14) -> dict[str, Any]:
    if not db_path.exists():
        raise FileNotFoundError(f"Album database not found: {db_path}")

    backups_dir = db_path.parent / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)

    day_tag = datetime.now(CST).strftime("%Y%m%d")
    target = backups_dir / f"album-{day_tag}.sqlite"
    tmp_target = backups_dir / f"album-{day_tag}.tmp.sqlite"
    if tmp_target.exists():
        tmp_target.unlink()

    src_conn = sqlite3.connect(str(db_path), timeout=30.0)
    try:
        escaped_path = str(tmp_target).replace("'", "''")
        src_conn.execute(f"VACUUM INTO '{escaped_path}'")
    finally:
        src_conn.close()

    # Verify the backup file can actually be opened and passes SQLite integrity_check
    verify_conn = sqlite3.connect(str(tmp_target), timeout=15.0)
    try:
        row = verify_conn.execute("PRAGMA integrity_check").fetchone()
        integrity = str(row[0]) if row else "unknown"
        if integrity.lower() != "ok":
            tmp_target.unlink(missing_ok=True)
            raise RuntimeError(f"Backup integrity check failed for {tmp_target}: {integrity}")
    finally:
        verify_conn.close()

    tmp_target.replace(target)

    # Rotate older backups beyond keep_last
    existing = sorted(backups_dir.glob("album-*.sqlite"), key=lambda p: p.name, reverse=True)
    for stale in existing[keep_last:]:
        stale.unlink(missing_ok=True)

    return {
        "ok": True,
        "backupPath": str(target),
        "sizeBytes": target.stat().st_size,
        "integrity": "ok",
    }
