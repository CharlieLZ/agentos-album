#!/usr/bin/env python3
"""
AgentOS相册 · Mac 本地高速同步与 AI 制片服务端（v1.0.2 安全与 SRP 加固版）
- 默认 HTTP :8793 + UDP :48793 局域网零配置发现
- 持久化随机家庭口令（chmod 0600，绝不硬编码/不内联公网 HTML）
- 同源策略（移除 CORS *）+ 全响应安全头 + 访问日志 Token 脱敏
- 每日 SQLite VACUUM INTO 一致性热备 + PRAGMA integrity_check 校验
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from email.parser import BytesParser
from email.policy import default as email_default_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

from agi_chat import handle_agi_chat
from auth_config import load_or_create_family_token
from db_backup import create_verified_db_backup
from editorial_book import find_weasyprint_bin
from ios_web_ui import generate_apple_touch_icon_png, render_family_hub_html, render_ios_pwa_html
from photo_store import AlbumStore, DEFAULT_ARCHIVE_ROOT
from vision_pipeline import analyze_pending_batch

CST = timezone(timedelta(hours=8))
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = PROJECT_ROOT / "dist"
APPLE_ICON_BYTES = generate_apple_touch_icon_png()

DEFAULT_PORT = int(os.environ.get("AGENTOS_ALBUM_PORT", "8793"))
DISCOVERY_PORT = int(os.environ.get("AGENTOS_ALBUM_UDP_PORT", "48793"))
TOKEN_QUERY_RE = re.compile(r"(token=)[^&\s]+", re.IGNORECASE)


def _is_usable_lan_ip(ip: str) -> bool:
    if not ip or ip.startswith(("127.", "169.254.", "198.18.", "198.19.")):
        return False
    return ip.startswith(("192.168.", "10.", "172."))


def get_lan_ip() -> str:
    for iface in ("en0", "en1", "en2", "en3"):
        try:
            out = subprocess.check_output(
                ["/usr/sbin/ipconfig", "getifaddr", iface],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2,
            ).strip()
            if _is_usable_lan_ip(out):
                return out
        except subprocess.CalledProcessError:
            continue
        except Exception as exc:
            print(f"[album_server] ipconfig {iface} error: {exc}", file=sys.stderr, flush=True)
    return "127.0.0.1"


def start_udp_discovery(port: int, udp_port: int = DISCOVERY_PORT) -> threading.Thread:
    hostname = socket.gethostname()

    def _listen() -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind(("", udp_port))
            sock.settimeout(3.0)
            while True:
                try:
                    data, addr = sock.recvfrom(1024)
                    if "AGENTOS_ALBUM_DISCOVER" in data.decode("utf-8", errors="ignore"):
                        ip = get_lan_ip()
                        reply = json.dumps(
                            {"service": "agentos-album-mac", "ip": ip, "port": port, "url": f"http://{ip}:{port}", "host": hostname},
                            ensure_ascii=False,
                        ).encode("utf-8")
                        sock.sendto(reply, addr)
                except socket.timeout:
                    continue
                except Exception as exc:
                    print(f"[album_server] UDP recv error: {exc}", file=sys.stderr, flush=True)
                    time.sleep(0.5)
        except Exception as exc:
            print(f"[album_server] UDP discovery unavailable: {exc}", file=sys.stderr, flush=True)
        finally:
            sock.close()

    t = threading.Thread(target=_listen, name="udp-discovery", daemon=True)
    t.start()
    return t


def start_background_maintenance(store: AlbumStore) -> threading.Thread:
    """Runs incremental vision analysis and daily verified SQLite hot backup."""
    last_backup_day = {"day": ""}

    def _loop() -> None:
        while True:
            try:
                if store.get_stats().get("pendingVision", 0) > 0:
                    analyze_pending_batch(store, limit=12)
                today = datetime.now(CST).strftime("%Y%m%d")
                if last_backup_day["day"] != today:
                    res = create_verified_db_backup(store.db_path)
                    last_backup_day["day"] = today
                    print(f"[album_server] Verified daily DB backup: {res['backupPath']} ({res['sizeBytes']}B)", flush=True)
            except Exception as exc:
                print(f"[album_server] maintenance tick error: {exc}", file=sys.stderr, flush=True)
            time.sleep(15)

    t = threading.Thread(target=_loop, name="album-maint", daemon=True)
    t.start()
    return t


def _extract_shortcut_image(raw_body: bytes, content_type: str, fallback_name: str) -> tuple[bytes, str]:
    if not content_type.lower().startswith("multipart/form-data"):
        return raw_body, fallback_name
    msg = BytesParser(policy=email_default_policy).parsebytes(
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8") + raw_body
    )
    for part in msg.iter_parts():
        payload = part.get_payload(decode=True)
        if payload and len(payload) > 64:
            return payload, part.get_filename() or fallback_name
    raise ValueError("Multipart upload did not contain any valid image part")


def make_handler(store: AlbumStore, token: str, port: int) -> type[BaseHTTPRequestHandler]:
    hostname = socket.gethostname()

    class AlbumHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            rendered = TOKEN_QUERY_RE.sub(r"\1***", fmt % args)
            print(f"[album_server] {self.address_string()} - {rendered}", flush=True)

        def _write_security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")

        def _send_bytes(self, code: int, body: bytes, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._write_security_headers()
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(code, raw, "application/json; charset=utf-8")

        def _is_loopback_client(self) -> bool:
            client_ip = (self.client_address[0] or "").strip()
            return client_ip in ("127.0.0.1", "::1", "localhost")

        def _is_authed(self, qs: dict[str, list[str]] | None = None) -> bool:
            if not token:
                return True
            auth = (self.headers.get("Authorization") or "").strip()
            if auth in (f"Bearer {token}", token):
                return True
            if qs and (qs.get("token") or [""])[0].strip() == token:
                return True
            return False

        def _read_json(self, max_bytes: int = 2 * 1024 * 1024) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > max_bytes:
                raise ValueError(f"Invalid JSON Content-Length: {length}")
            parsed = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("Expected JSON object body")
            return parsed

        def _latest_apk(self) -> Path | None:
            if not DIST_DIR.exists():
                return None
            apks = sorted(DIST_DIR.glob("*.apk"), key=lambda p: p.stat().st_mtime, reverse=True)
            return apks[0] if apks else None

        # --- GET Route Handlers (SRP) ---
        def _handle_health(self) -> None:
            ip = get_lan_ip()
            self._send_json(200, {
                "ok": True,
                "service": "agentos-album-mac",
                "version": "2.0.0",
                "pdfEngine": "weasyprint" if find_weasyprint_bin() else "pil",
                "host": hostname,
                "lanIp": ip,
                "port": port,
                "url": f"http://{ip}:{port}",
                "iosUrl": f"http://{ip}:{port}/ios",
                "familyHubUrl": f"http://{ip}:{port}/family",
                "archiveRoot": str(store.root),
            })

        def _handle_ios_page(self) -> None:
            ip = get_lan_ip()
            self._send_bytes(200, render_ios_pwa_html(ip, port).encode("utf-8"), "text/html; charset=utf-8")

        def _handle_family_hub(self) -> None:
            ip = get_lan_ip()
            apk = self._latest_apk()
            apk_name = apk.name if apk else "AgentOS相册-v1.0.2.apk"
            html_doc = render_family_hub_html(ip, port, apk_name, family_token=token, show_secret=self._is_loopback_client())
            self._send_bytes(200, html_doc.encode("utf-8"), "text/html; charset=utf-8")

        def _handle_manifest(self) -> None:
            manifest = json.dumps({
                "name": "AgentOS相册",
                "short_name": "AgentOS相册",
                "start_url": "/ios",
                "display": "standalone",
                "background_color": "#F8F7F4",
                "theme_color": "#C83E37",
                "icons": [{"src": "/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"}],
            }, ensure_ascii=False).encode("utf-8")
            self._send_bytes(200, manifest, "application/manifest+json; charset=utf-8")

        def _handle_apk_download(self) -> None:
            apk = self._latest_apk()
            if not apk:
                self._send_json(404, {"ok": False, "error": "APK 暂未构建"})
                return
            self._send_bytes(
                200,
                apk.read_bytes(),
                "application/vnd.android.package-archive",
                {"Content-Disposition": f"attachment; filename=\"agentos-album.apk\"; filename*=UTF-8''{quote(apk.name, safe='')}"},
            )

        def _handle_file_download(self, qs: dict[str, list[str]]) -> None:
            rel = unquote((qs.get("rel") or [""])[0]).strip().lstrip("/")
            if not rel or ".." in rel.split("/"):
                self._send_json(400, {"ok": False, "error": "非法文件路径"})
                return
            target = (store.root / rel).resolve()
            try:
                target.relative_to(store.root.resolve())
            except ValueError:
                self._send_json(403, {"ok": False, "error": "禁止访问目录外文件"})
                return
            if not target.exists() or not target.is_file():
                self._send_json(404, {"ok": False, "error": "文件不存在"})
                return
            ctype, _ = mimetypes.guess_type(str(target))
            ext_map = {".html": "text/html; charset=utf-8", ".mp4": "video/mp4", ".pdf": "application/pdf"}
            final_ct = ext_map.get(target.suffix.lower()) or ctype or "application/octet-stream"
            disp = f"inline; filename=\"album-file{target.suffix}\"; filename*=UTF-8''{quote(target.name, safe='')}"
            self._send_bytes(200, target.read_bytes(), final_ct, {"Content-Disposition": disp})

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            public_routes = {
                "/health": self._handle_health,
                "/": self._handle_ios_page,
                "/ios": self._handle_ios_page,
                "/family": self._handle_family_hub,
                "/manifest.webmanifest": self._handle_manifest,
                "/apple-touch-icon.png": lambda: self._send_bytes(200, APPLE_ICON_BYTES, "image/png"),
                "/download/apk": self._handle_apk_download,
            }
            if parsed.path in public_routes:
                public_routes[parsed.path]()
                return
            if not self._is_authed(qs):
                self._send_json(401, {"ok": False, "error": "配对口令不匹配，请在 Mac 本机 /family 核对配对码"})
                return
            if parsed.path == "/api/status":
                st = store.get_stats()
                st.update({"lanIp": get_lan_ip(), "port": port, "host": hostname})
                self._send_json(200, {"ok": True, "stats": st})
            elif parsed.path == "/api/chat/history":
                self._send_json(200, {"ok": True, "messages": store.get_chat_history(50)})
            elif parsed.path == "/api/file":
                self._handle_file_download(qs)
            else:
                self._send_json(404, {"ok": False, "error": "Not found"})

        # --- POST Route Handlers (SRP) ---
        def _handle_photo_upload(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > 60 * 1024 * 1024:
                self._send_json(400, {"ok": False, "error": f"无效图片大小: {length}"})
                return
            body = self.rfile.read(length)
            orig_name = unquote(self.headers.get("X-Photo-Name") or f"photo_{int(time.time())}.jpg")
            rel_path = unquote(self.headers.get("X-Photo-Relpath") or "")
            raw_taken = (self.headers.get("X-Photo-Taken-Ms") or "0").strip()
            taken_ms = int(raw_taken) if raw_taken.isdigit() else 0
            res = store.ingest_photo(
                raw_bytes=body,
                original_name=orig_name,
                rel_path=rel_path,
                taken_ts_ms=taken_ms,
                device_id=unquote(self.headers.get("X-Device-Id") or ""),
                device_label=unquote(self.headers.get("X-Device-Label") or "家人手机"),
                device_model=unquote(self.headers.get("X-Device-Model") or "Android"),
            )
            self._send_json(200, res)

        def _handle_shortcut_upload(self, qs: dict[str, list[str]]) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > 60 * 1024 * 1024:
                self._send_json(400, {"ok": False, "error": f"无效图片大小: {length}"})
                return
            raw_body = self.rfile.read(length)
            fallback_name = unquote((qs.get("name") or [self.headers.get("X-Photo-Name") or f"ios_{int(time.time()*1000)}.jpg"])[0])
            photo_bytes, orig_name = _extract_shortcut_image(raw_body, (self.headers.get("Content-Type") or "").strip(), fallback_name)
            dev_label = unquote((qs.get("label") or ["家人iPhone"])[0]).strip() or "家人iPhone"
            dev_model = unquote((qs.get("model") or ["iPhone"])[0]).strip() or "iPhone"
            dev_id = unquote((qs.get("deviceId") or [f"ios_{dev_label}"])[0]).strip()
            res = store.ingest_photo(
                raw_bytes=photo_bytes,
                original_name=orig_name,
                rel_path="iPhone/Shortcuts",
                taken_ts_ms=int(time.time() * 1000),
                device_id=dev_id,
                device_label=dev_label,
                device_model=dev_model,
            )
            self._send_json(200, res)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            if not self._is_authed(qs):
                self._send_json(401, {"ok": False, "error": "配对口令不匹配"})
                return
            try:
                if parsed.path == "/api/device/register":
                    data = self._read_json(64 * 1024)
                    info = store.register_device(str(data.get("deviceId") or ""), str(data.get("deviceLabel") or "家人手机"), str(data.get("deviceModel") or "Android"))
                    self._send_json(200, {"ok": True, "device": info})
                elif parsed.path == "/api/photos/check":
                    data = self._read_json(2 * 1024 * 1024)
                    self._send_json(200, {"ok": True, "existing": store.check_existing([str(x) for x in (data.get("hashes") or []) if x])})
                elif parsed.path == "/api/photos/upload":
                    self._handle_photo_upload()
                elif parsed.path == "/api/ios/shortcut-upload":
                    self._handle_shortcut_upload(qs)
                elif parsed.path == "/api/vision/scan":
                    limit = int(self._read_json(32 * 1024).get("limit") or 50) if int(self.headers.get("Content-Length") or 0) > 0 else 50
                    self._send_json(200, {"ok": True, "result": analyze_pending_batch(store, limit=limit), "stats": store.get_stats()})
                elif parsed.path == "/api/people/rename":
                    data = self._read_json(32 * 1024)
                    res = store.rename_person(data.get("personId") or data.get("from") or "", str(data.get("name") or data.get("to") or ""))
                    self._send_json(200 if res.get("ok") else 400, res)
                elif parsed.path == "/api/chat":
                    res = handle_agi_chat(store, str(self._read_json(64 * 1024).get("message") or "").strip())
                    self._send_json(200 if res.get("ok") else 400, res)
                elif parsed.path == "/api/backup/run":
                    self._send_json(200, create_verified_db_backup(store.db_path))
                else:
                    self._send_json(404, {"ok": False, "error": "Not found"})
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)[:240]})
            except Exception as exc:
                print(f"[album_server] POST {parsed.path} failed: {exc}", file=sys.stderr, flush=True)
                self._send_json(500, {"ok": False, "error": f"服务端异常: {str(exc)[:200]}"})

    return AlbumHandler


def run_server(
    host: str = "0.0.0.0",
    port: int = DEFAULT_PORT,
    archive_root: Path | None = None,
    token: str | None = None,
    enable_udp: bool = True,
    enable_bg_vision: bool = True,
) -> ThreadingHTTPServer:
    root = Path(archive_root or DEFAULT_ARCHIVE_ROOT).expanduser().resolve()
    store = AlbumStore(root)
    active_token = token if token is not None else load_or_create_family_token(root)
    if enable_udp:
        start_udp_discovery(port)
    if enable_bg_vision:
        start_background_maintenance(store)
    httpd = ThreadingHTTPServer((host, port), make_handler(store, active_token, port))
    ip = get_lan_ip()
    print(f"[album_server] AgentOS相册 Mac 服务端 v2.0.0 已启动: http://{ip}:{port} (UDP发现:{DISCOVERY_PORT})", flush=True)
    print(f"[album_server] 固定相册归档目录: {store.root}", flush=True)
    return httpd


if __name__ == "__main__":
    srv = run_server()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()
