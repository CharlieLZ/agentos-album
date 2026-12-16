#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IOS_DIR="$ROOT/ios"

if [ ! -d "/Applications/Xcode.app" ]; then
  echo "ERROR: 本机尚未安装完整版 Xcode.app（当前仅有 CommandLineTools）。" >&2
  echo "请先在 Mac App Store 安装 Xcode，或直接使用已上线的 iPhone 免签桌面版：http://$(ipconfig getifaddr en0 2>/dev/null || echo 192.168.1.100):8793/ios" >&2
  exit 1
fi

if ! command -v xcodegen >/dev/null 2>&1; then
  echo "[ios] Installing xcodegen via Homebrew..."
  brew install xcodegen
fi

cd "$IOS_DIR"
xcodegen generate
echo "[ios] 已生成 Xcode 工程：$IOS_DIR/AgentOSAlbum.xcodeproj"
echo "[ios] 下一步：用 Xcode 打开 AgentOSAlbum.xcodeproj → Signing & Capabilities 选你的 Apple ID → 数据线连 iPhone 点 ▶ Run 即可安装授权！"
open "$IOS_DIR/AgentOSAlbum.xcodeproj"
