#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SDK="${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}"
BUILD_TOOLS="$SDK/build-tools/35.0.0"
PLATFORM="$SDK/platforms/android-35/android.jar"

JAVA_HOME_CANDIDATE="${JAVA_HOME:-}"
for cand in \
  "$JAVA_HOME_CANDIDATE" \
  "/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home" \
  "/opt/homebrew/opt/openjdk@17" \
  "$HOME/.cache/temurin-17/Contents/Home"; do
  if [ -n "$cand" ] && [ -x "$cand/bin/javac" ]; then
    JAVA_HOME_CANDIDATE="$cand"
    break
  fi
done
export JAVA_HOME="$JAVA_HOME_CANDIDATE"
export PATH="$JAVA_HOME/bin:$BUILD_TOOLS:$PATH"

if ! command -v javac >/dev/null 2>&1; then
  echo "ERROR: javac not found" >&2
  exit 1
fi
if [ ! -f "$PLATFORM" ]; then
  echo "ERROR: android.jar not found at $PLATFORM" >&2
  exit 1
fi

echo "[album-apk] 1. Generating crisp AgentOS相册 launcher & notification icons..."
mkdir -p "$ROOT/android/res/drawable"
python3 - <<PY
import pathlib, struct, zlib
from PIL import Image, ImageDraw

# 192x192 Launcher icon: warm festive cinnabar-coral rounded square + clean white camera/album aperture glyph
w = h = 192
img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)

# Gradient rounded rect
mask = Image.new("L", (w, h), 0)
ImageDraw.Draw(mask).rounded_rectangle([6, 6, w - 6, h - 6], radius=42, fill=255)
grad = Image.new("RGBA", (w, h))
px = grad.load()
for y in range(h):
    for x in range(w):
        t = (x * 0.45 + y * 0.55) / w
        r = int(196 + (228 - 196) * t)
        g = int(52 + (116 - 52) * t)
        b = int(48 + (68 - 48) * t)
        px[x, y] = (r, g, b, 255)
img.paste(grad, (0, 0), mask)

# Crisp white polaroid / photo frame with mountain + sun
draw.rounded_rectangle([38, 42, 154, 150], radius=22, fill=(255, 252, 248, 255))
draw.rounded_rectangle([50, 54, 142, 124], radius=12, fill=(196, 56, 50, 255))
# Sun circle
draw.ellipse([106, 64, 128, 86], fill=(254, 226, 162, 255))
# Mountains
draw.polygon([(52, 122), (82, 84), (108, 122)], fill=(255, 248, 240, 255))
draw.polygon([(90, 122), (116, 94), (140, 122)], fill=(252, 224, 200, 255))
# Small bottom caption bar on polaroid
draw.rounded_rectangle([68, 134, 124, 141], radius=3, fill=(208, 188, 178, 255))

img.save("$ROOT/android/res/drawable/ic_launcher.png", "PNG")

# 72x72 monochrome white notification icon
nimg = Image.new("RGBA", (72, 72), (0, 0, 0, 0))
nd = ImageDraw.Draw(nimg)
nd.rounded_rectangle([10, 12, 62, 60], radius=10, outline=(255, 255, 255, 255), width=5)
nd.ellipse([40, 21, 51, 32], fill=(255, 255, 255, 255))
nd.polygon([(17, 52), (31, 33), (45, 52)], fill=(255, 255, 255, 255))
nd.polygon([(36, 52), (47, 39), (56, 52)], fill=(255, 255, 255, 255))
nimg.save("$ROOT/android/res/drawable/ic_notif_album.png", "PNG")
PY

BUILD="$ROOT/android/build"
rm -rf "$BUILD"
mkdir -p "$BUILD/gen" "$BUILD/obj" "$BUILD/dex" "$BUILD/compiled_res" "$ROOT/dist"

echo "[album-apk] 2. Compiling Android resources with aapt2..."
"$BUILD_TOOLS/aapt2" compile --dir "$ROOT/android/res" -o "$BUILD/compiled_res/res.zip"
"$BUILD_TOOLS/aapt2" link \
  -o "$BUILD/unsigned.apk" \
  -I "$PLATFORM" \
  --manifest "$ROOT/android/AndroidManifest.xml" \
  -A "$ROOT/android/assets" \
  --java "$BUILD/gen" \
  --auto-add-overlay \
  "$BUILD/compiled_res/res.zip"

echo "[album-apk] 2b. Generating build-time BuildConfigToken.java from local Mac family_token.txt..."
FAMILY_TOKEN_VAL="$(python3 -c '
import sys
sys.path.insert(0, "'"$ROOT"'/server")
from auth_config import load_or_create_family_token
print(load_or_create_family_token())
')"
mkdir -p "$BUILD/gen/com/charlie/agentos/album"
cat > "$BUILD/gen/com/charlie/agentos/album/BuildConfigToken.java" <<EOF
package com.charlie.agentos.album;
final class BuildConfigToken {
    static final String FAMILY_TOKEN = "$FAMILY_TOKEN_VAL";
}
EOF

echo "[album-apk] 3. Compiling Java sources..."
javac -source 11 -target 11 \
  -classpath "$PLATFORM" \
  -d "$BUILD/obj" \
  "$BUILD/gen/com/charlie/agentos/album/R.java" \
  "$BUILD/gen/com/charlie/agentos/album/BuildConfigToken.java" \
  "$ROOT/android/src/com/charlie/agentos/album/"*.java

echo "[album-apk] 4. Dexing with d8..."
"$BUILD_TOOLS/d8" --min-api 26 --lib "$PLATFORM" --output "$BUILD/dex" "$BUILD/obj/com/charlie/agentos/album/"*.class

echo "[album-apk] 5. Packing classes.dex & zipaligning..."
python3 - <<PY
import zipfile
with zipfile.ZipFile("$BUILD/unsigned.apk", "a", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    zf.write("$BUILD/dex/classes.dex", "classes.dex")
PY
"$BUILD_TOOLS/zipalign" -f 4 "$BUILD/unsigned.apk" "$BUILD/aligned.apk"

KEYSTORE="$ROOT/android/agentos-album.keystore"
ENV_FILE="$ROOT/.env.local"
APK_KEYSTORE_PASS="${APK_KEYSTORE_PASS:-}"
if [ -z "$APK_KEYSTORE_PASS" ] && [ -f "$ENV_FILE" ]; then
  APK_KEYSTORE_PASS="$(python3 -c '
import pathlib, sys
for line in pathlib.Path(sys.argv[1]).read_text().splitlines():
    s = line.strip()
    if s.startswith("APK_KEYSTORE_PASS="):
        v = s.split("=", 1)[1].strip().strip("\"\x27")
        if v:
            print(v)
            break
' "$ENV_FILE" 2>/dev/null || true)"
fi
if [ -z "$APK_KEYSTORE_PASS" ]; then
  APK_KEYSTORE_PASS="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  umask 077
  printf 'APK_KEYSTORE_PASS=%s\n' "$APK_KEYSTORE_PASS" > "$ENV_FILE"
fi

if [ ! -f "$KEYSTORE" ]; then
  echo "[album-apk] 6. Creating persistent signing keystore..."
  keytool -genkeypair -v \
    -keystore "$KEYSTORE" \
    -storepass "$APK_KEYSTORE_PASS" \
    -keypass "$APK_KEYSTORE_PASS" \
    -alias agentos_album \
    -keyalg RSA -keysize 2048 -validity 3650 \
    -dname "CN=AgentOS Album, O=CharlieLZ, C=CN" >/dev/null 2>&1
fi

APP_VER="$(python3 -c "import re; m=re.search(r'versionName=\"([^\"]+)\"', open('$ROOT/android/AndroidManifest.xml').read()); print(m.group(1) if m else '1.0.0')")"
OUT_APK="$ROOT/dist/AgentOS相册-v${APP_VER}.apk"
rm -f "$ROOT/dist/"*.apk "$ROOT/dist/"*.apk.idsig

echo "[album-apk] 7. Signing & verifying APK..."
"$BUILD_TOOLS/apksigner" sign \
  --ks "$KEYSTORE" \
  --ks-pass "pass:$APK_KEYSTORE_PASS" \
  --key-pass "pass:$APK_KEYSTORE_PASS" \
  --ks-key-alias agentos_album \
  --out "$OUT_APK" \
  "$BUILD/aligned.apk"

"$BUILD_TOOLS/apksigner" verify --verbose "$OUT_APK"
"$BUILD_TOOLS/aapt2" dump badging "$OUT_APK" | head -n 6
rm -f "${OUT_APK}.idsig"
ls -lh "$OUT_APK"
