#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# Optional: export DEEPSEEK_API_KEY="sk-..." for enhanced text-only intent parsing (0 photos ever uploaded)
exec python3 "$ROOT/server/album_server.py"
