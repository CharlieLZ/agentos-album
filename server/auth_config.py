#!/usr/bin/env python3
"""
Persistent per-Mac family pairing token management (L1_private, chmod 0600).
Avoids hardcoded default credentials in source code or public LAN HTML pages.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

DEFAULT_ARCHIVE_ROOT = Path(
    os.path.expanduser(os.environ.get("AGENTOS_ALBUM_DIR", "~/Pictures/FamilyAlbumArchive"))
)


def _generate_readable_family_code() -> str:
    alphabet = "23456789abcdefghjkmnpqrstuvwxyz"
    part1 = "".join(secrets.choice(alphabet) for _ in range(4))
    part2 = "".join(secrets.choice(alphabet) for _ in range(4))
    return f"fam-{part1}-{part2}"


def load_or_create_family_token(archive_root: Path | None = None) -> str:
    env_tok = os.environ.get("AGENTOS_ALBUM_TOKEN", "").strip()
    if env_tok:
        return env_tok

    root = Path(archive_root or DEFAULT_ARCHIVE_ROOT).expanduser().resolve()
    token_file = root / ".index" / "family_token.txt"
    token_file.parent.mkdir(parents=True, exist_ok=True)

    if token_file.exists():
        saved = token_file.read_text(encoding="utf-8").strip()
        if len(saved) >= 8:
            return saved

    new_token = _generate_readable_family_code()
    fd = os.open(str(token_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (new_token + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    return new_token
