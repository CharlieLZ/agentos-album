#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
swiftc -O \
  -framework Foundation \
  -framework Vision \
  -framework AppKit \
  -framework CoreGraphics \
  "$ROOT/server/vision_analyzer.swift" \
  -o "$ROOT/server/vision_analyzer"
chmod +x "$ROOT/server/vision_analyzer"
echo "[vision] Compiled $ROOT/server/vision_analyzer"
