#!/usr/bin/env python3
"""End-to-end contract tests for AgentOS相册 Mac server, Vision pipeline, and AGI Album Maker."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER_DIR))

from album_server import run_server  # noqa: E402


def make_jpeg(color: tuple[int, int, int], text: str) -> bytes:
    im = Image.new("RGB", (800, 600), color)
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, 760, 560], outline=(255, 255, 255), width=8)
    d.text((120, 260), text, fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return buf.getvalue()


class TestAgentOSAlbumE2E(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="agentos_album_test_")
        self.root = Path(self.tmp.name)
        self.token = "test-family-token"
        self.httpd = run_server(
            host="127.0.0.1",
            port=0,
            archive_root=self.root,
            token=self.token,
            enable_udp=False,
            enable_bg_vision=False,
        )
        self.port = self.httpd.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.th = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.th.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def _req(self, method: str, path: str, body: bytes | None = None, headers: dict[str, str] | None = None) -> tuple[int, bytes]:
        hdrs = {"Authorization": f"Bearer {self.token}"}
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(self.base + path, data=body, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            body = e.read()
            e.close()
            return e.code, body

    def test_full_sync_vision_and_agi_album_pipeline(self) -> None:
        # 1. Health check (unauthenticated)
        with urllib.request.urlopen(self.base + "/health", timeout=5) as resp:
            h = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(h["ok"])
        self.assertEqual(h["service"], "agentos-album-mac")

        # 2. Upload 4 photos from 2 different family devices (labeled + model)
        samples = [
            ("mom_01", "妈妈", "HUAWEI ALN-AL00", "IMG_2026_01.jpg", (180, 50, 45), "Spring Dinner 1"),
            ("mom_01", "妈妈", "HUAWEI ALN-AL00", "IMG_2026_02.jpg", (50, 120, 175), "Family Trip 2"),
            ("dad_02", "爸爸", "Xiaomi 24129PN74C", "IMG_2026_03.jpg", (60, 145, 90), "Hometown 3"),
            ("dad_02", "爸爸", "Xiaomi 24129PN74C", "IMG_2026_04.jpg", (195, 130, 55), "New Year Eve 4"),
        ]
        for dev_id, label, model, fname, rgb, txt in samples:
            raw = make_jpeg(rgb, txt)
            code, resp = self._req(
                "POST",
                "/api/photos/upload",
                body=raw,
                headers={
                    "Content-Type": "application/octet-stream",
                    "X-Photo-Name": urllib.parse.quote(fname),
                    "X-Photo-Relpath": urllib.parse.quote("DCIM/Camera"),
                    "X-Photo-Taken-Ms": "1765872000000",
                    "X-Device-Id": urllib.parse.quote(dev_id),
                    "X-Device-Label": urllib.parse.quote(label),
                    "X-Device-Model": urllib.parse.quote(model),
                },
            )
            self.assertEqual(code, 200)
            j = json.loads(resp.decode("utf-8"))
            self.assertTrue(j["ok"])
            self.assertFalse(j["existed"])
            self.assertIn(label, j["relFile"])

        # Verify exact folder structure by device label + model
        self.assertTrue((self.root / "按手机归档" / "妈妈__HUAWEI_ALN-AL00").is_dir())
        self.assertTrue((self.root / "按手机归档" / "爸爸__Xiaomi_24129PN74C").is_dir())

        # 3. Duplicate upload should dedupe cleanly
        dup_raw = make_jpeg((180, 50, 45), "Spring Dinner 1")
        code, resp = self._req(
            "POST",
            "/api/photos/upload",
            body=dup_raw,
            headers={
                "X-Photo-Name": "IMG_2026_01.jpg",
                "X-Device-Id": "mom_01",
                "X-Device-Label": urllib.parse.quote("妈妈"),
                "X-Device-Model": "HUAWEI ALN-AL00",
            },
        )
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(resp.decode("utf-8"))["existed"])

        # 4. Run local Apple Vision scan via AGI chat
        code, resp = self._req(
            "POST",
            "/api/chat",
            body=json.dumps({"message": "识别所有照片里的人物和场景"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(code, 200)
        scan_j = json.loads(resp.decode("utf-8"))
        self.assertTrue(scan_j["ok"])
        self.assertEqual(scan_j["stats"]["analyzedPhotos"], 4)

        # 5. AGI Chat -> Make 2026 Spring PDF Album (filtered by 妈妈)
        code, resp = self._req(
            "POST",
            "/api/chat",
            body=json.dumps({"message": "用妈妈手机的照片帮我做一个2026春节家庭团圆PDF相册"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(code, 200)
        pdf_j = json.loads(resp.decode("utf-8"))
        pdf_c = pdf_j["meta"]["creation"]
        self.assertEqual(pdf_c["kind"], "pdf")
        self.assertEqual(pdf_c["photoCount"], 2)
        dl_code, dl_bytes = self._req("GET", "/api/file?rel=" + urllib.parse.quote(pdf_c["relFile"]))
        self.assertEqual(dl_code, 200)
        self.assertTrue(dl_bytes.startswith(b"%PDF"))

        # 6. AGI Chat -> Make Collage PNG
        code, resp = self._req(
            "POST",
            "/api/chat",
            body=json.dumps({"message": "精选照片做朋友圈九宫格拼图"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(code, 200)
        col_c = json.loads(resp.decode("utf-8"))["meta"]["creation"]
        self.assertEqual(col_c["kind"], "image")
        dl_code, dl_bytes = self._req("GET", "/api/file?rel=" + urllib.parse.quote(col_c["relFile"]))
        self.assertEqual(dl_code, 200)
        self.assertTrue(dl_bytes.startswith(b"\x89PNG"))

        # 7. AGI Chat -> Make 1080p MP4 Video Album
        code, resp = self._req(
            "POST",
            "/api/chat",
            body=json.dumps({"message": "把照片做成家庭回忆短视频"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(code, 200)
        vid_c = json.loads(resp.decode("utf-8"))["meta"]["creation"]
        self.assertEqual(vid_c["kind"], "video")
        self.assertGreater(vid_c["sizeBytes"], 10_000)

        # 8. AGI Chat -> Make Interactive Web Album HTML
        code, resp = self._req(
            "POST",
            "/api/chat",
            body=json.dumps({"message": "做一个互动网页相册"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(code, 200)
        web_c = json.loads(resp.decode("utf-8"))["meta"]["creation"]
        self.assertEqual(web_c["kind"], "html")

        # 9. Security & Contract checks for v1.0.2 hardening:
        # 9a. /ios HTML MUST NOT leak family token and MUST include security headers without CORS '*'
        with urllib.request.urlopen(self.base + "/ios", timeout=5) as resp:
            ios_html = resp.read().decode("utf-8")
            self.assertNotIn(self.token, ios_html)
            self.assertIsNone(resp.headers.get("Access-Control-Allow-Origin"))
            self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
        self.assertIn("AgentOS相册", ios_html)

        # 9b. Unauthenticated API call returns 401
        try:
            with urllib.request.urlopen(self.base + "/api/status", timeout=5) as _:
                self.fail("Expected 401 for unauthenticated /api/status")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 401)
            e.close()

        # 9c. Fake/corrupted image disguised as .jpg MUST be rejected with 400 (Fail Fast)
        bad_code, _ = self._req(
            "POST",
            "/api/photos/upload",
            body=b"<html><script>alert(1)</script>not an image at all padding bytes 1234567890</html>",
            headers={
                "X-Photo-Name": "evil.jpg",
                "X-Device-Id": "evil_01",
                "X-Device-Label": "test",
                "X-Device-Model": "Android",
            },
        )
        self.assertEqual(bad_code, 400)

        # 9d. iOS Family Hub + iOS Shortcuts raw binary AND multipart/form-data upload
        with urllib.request.urlopen(self.base + "/family", timeout=5) as resp:
            fam_html = resp.read().decode("utf-8")
        self.assertIn("/download/apk", fam_html)

        ios_raw = make_jpeg((140, 80, 190), "iPhone Shortcut Auto Sync")
        qs = urllib.parse.urlencode({
            "token": self.token,
            "label": "老婆",
            "model": "iPhone16Pro",
            "name": "IMG_IOS_01.jpg",
        })
        sc_req = urllib.request.Request(
            f"{self.base}/api/ios/shortcut-upload?{qs}",
            data=ios_raw,
            headers={"Content-Type": "application/octet-stream"},
            method="POST",
        )
        with urllib.request.urlopen(sc_req, timeout=10) as resp:
            sc_j = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(sc_j["ok"])
        self.assertTrue((self.root / "按手机归档" / "老婆__iPhone16Pro").is_dir())

        # 9e. Verified SQLite hot backup via VACUUM INTO + integrity_check
        bk_code, bk_raw = self._req("POST", "/api/backup/run", body=b"{}", headers={"Content-Type": "application/json"})
        self.assertEqual(bk_code, 200)
        bk_j = json.loads(bk_raw.decode("utf-8"))
        self.assertTrue(bk_j["ok"])
        self.assertEqual(bk_j["integrity"], "ok")
        self.assertTrue(Path(bk_j["backupPath"]).exists())

        # 10. Security: path traversal must be blocked
        code, _ = self._req("GET", "/api/file?rel=../../etc/passwd")
        self.assertIn(code, (400, 403))


if __name__ == "__main__":
    unittest.main(verbosity=2)
