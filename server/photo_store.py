#!/usr/bin/env python3
"""
AgentOS相册 · 本地相册固定文件夹归档与 SQLite 索引库（L1_private 本地隔离）

固定目录结构：
  ~/Pictures/FamilyAlbumArchive/
    ├── 按手机归档/<手机标签>__<手机型号>/YYYY/YYYY-MM/<原图>
    ├── AI制作成品/
    │   ├── PDF相册/
    │   ├── 拼图海报/
    │   ├── 回忆短视频/
    │   └── 互动网页相册/
    └── .index/
        ├── album.sqlite
        ├── thumbs/
        └── face_thumbs/
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
import sys

from PIL import Image, ImageOps

CST = timezone(timedelta(hours=8))

DEFAULT_ARCHIVE_ROOT = Path(
    os.path.expanduser(os.environ.get("AGENTOS_ALBUM_DIR", "~/Pictures/FamilyAlbumArchive"))
)

ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".gif"}
SCREENSHOT_HINTS = (
    "screenshot",
    "screenshots",
    "screen_shot",
    "截屏",
    "截图",
    "miui/screenshot",
    "dcim/screenshots",
    "pictures/screenshots",
)
SAVED_HINTS = (
    "weixin",
    "wechat",
    "micromsg",
    "qq_images",
    "tencent",
    "download",
    "downloads",
    "browser",
    "xhs",
    "xiaohongshu",
    "douyin",
    "weibo",
)


def now_iso() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


def sanitize_segment(raw: str, fallback: str = "未命名") -> str:
    text = (raw or "").strip()
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", text)
    text = re.sub(r"\s+", "_", text)
    text = re.sub(r"_+", "_", text).strip("._")
    return text[:60] or fallback


HEIC_BRANDS = (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1")


def validate_uploaded_image(raw_bytes: bytes, original_name: str) -> None:
    """Fail-fast server-side validation: verify real image magic bytes / Pillow integrity."""
    if not raw_bytes or len(raw_bytes) < 64:
        raise ValueError(f"Empty or truncated image payload for '{original_name}' ({len(raw_bytes)} bytes)")
    # Allow iOS HEIC/HEIF ISO BMFF container even when Pillow lacks libheif plugin
    if len(raw_bytes) >= 12 and raw_bytes[4:8] == b"ftyp" and any(b in raw_bytes[8:32] for b in HEIC_BRANDS):
        return
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
    except Exception as exc:
        raise ValueError(f"Invalid image payload for '{original_name}': {exc}") from exc


def sanitize_filename(raw: str, fallback: str = "photo.jpg") -> str:
    base = Path(raw or fallback).name
    cleaned = re.sub(r"[^a-zA-Z0-9._\-\u4e00-\u9fff]", "_", base).strip("._")
    return cleaned[:120] or fallback


class AlbumStore:
    def __init__(self, archive_root: Path | None = None) -> None:
        self.root = Path(archive_root or DEFAULT_ARCHIVE_ROOT).expanduser().resolve()
        self.devices_dir = self.root / "按手机归档"
        self.outputs_dir = self.root / "AI制作成品"
        self.pdf_dir = self.outputs_dir / "PDF相册"
        self.collage_dir = self.outputs_dir / "拼图海报"
        self.video_dir = self.outputs_dir / "回忆短视频"
        self.web_dir = self.outputs_dir / "互动网页相册"
        self.index_dir = self.root / ".index"
        self.thumbs_dir = self.index_dir / "thumbs"
        self.face_thumbs_dir = self.index_dir / "face_thumbs"
        self.db_path = self.index_dir / "album.sqlite"
        self._lock = threading.RLock()
        self._ensure_dirs()
        self._init_db()

    def _ensure_dirs(self) -> None:
        for d in (
            self.devices_dir,
            self.pdf_dir,
            self.collage_dir,
            self.video_dir,
            self.web_dir,
            self.index_dir,
            self.thumbs_dir,
            self.face_thumbs_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS devices (
                    device_id TEXT PRIMARY KEY,
                    device_label TEXT NOT NULL,
                    device_model TEXT NOT NULL,
                    folder_name TEXT NOT NULL,
                    photo_count INTEGER NOT NULL DEFAULT 0,
                    last_seen_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS photos (
                    sha256 TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    device_label TEXT NOT NULL,
                    device_model TEXT NOT NULL,
                    folder_name TEXT NOT NULL,
                    original_name TEXT NOT NULL,
                    phone_rel_path TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'photo',
                    taken_at TEXT NOT NULL,
                    year TEXT NOT NULL,
                    month TEXT NOT NULL,
                    width INTEGER NOT NULL DEFAULT 0,
                    height INTEGER NOT NULL DEFAULT 0,
                    camera TEXT NOT NULL DEFAULT '',
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    rel_file TEXT NOT NULL,
                    thumb_rel TEXT NOT NULL DEFAULT '',
                    synced_at TEXT NOT NULL,
                    vision_done INTEGER NOT NULL DEFAULT 0,
                    face_count INTEGER NOT NULL DEFAULT 0,
                    tags_zh_json TEXT NOT NULL DEFAULT '[]',
                    tags_en_json TEXT NOT NULL DEFAULT '[]',
                    ocr_text TEXT NOT NULL DEFAULT '',
                    quality_score REAL NOT NULL DEFAULT 0.5
                );
                CREATE INDEX IF NOT EXISTS idx_photos_device ON photos(device_label, device_model);
                CREATE INDEX IF NOT EXISTS idx_photos_taken ON photos(taken_at DESC);
                CREATE INDEX IF NOT EXISTS idx_photos_vision ON photos(vision_done);

                CREATE TABLE IF NOT EXISTS people (
                    person_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    avatar_rel TEXT NOT NULL DEFAULT '',
                    centroid_b64 TEXT NOT NULL DEFAULT '',
                    face_count INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS photo_faces (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    photo_sha TEXT NOT NULL,
                    person_id INTEGER,
                    x REAL NOT NULL,
                    y REAL NOT NULL,
                    w REAL NOT NULL,
                    h REAL NOT NULL,
                    quality REAL NOT NULL DEFAULT 0.5,
                    feature_b64 TEXT NOT NULL DEFAULT '',
                    thumb_rel TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_photo_faces_sha ON photo_faces(photo_sha);
                CREATE INDEX IF NOT EXISTS idx_photo_faces_person ON photo_faces(person_id);

                CREATE TABLE IF NOT EXISTS creations (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    style TEXT NOT NULL DEFAULT '',
                    filename TEXT NOT NULL,
                    rel_file TEXT NOT NULL,
                    photo_count INTEGER NOT NULL DEFAULT 0,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    summary TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                """
            )

    def make_device_folder(self, device_label: str, device_model: str) -> str:
        safe_label = sanitize_segment(device_label, "家人手机")
        safe_model = sanitize_segment(device_model, "Android")
        if safe_label.lower() == safe_model.lower():
            return safe_model
        return f"{safe_label}__{safe_model}"

    def register_device(self, device_id: str, device_label: str, device_model: str) -> dict[str, Any]:
        dev_id = sanitize_segment(device_id or f"{device_label}_{device_model}", "phone")
        label = (device_label or "").strip()[:32] or "家人手机"
        model = (device_model or "").strip()[:60] or "Android"
        folder = self.make_device_folder(label, model)
        ts = now_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT photo_count FROM devices WHERE device_id = ?", (dev_id,)).fetchone()
            count = int(row["photo_count"]) if row else 0
            conn.execute(
                """
                INSERT INTO devices(device_id, device_label, device_model, folder_name, photo_count, last_seen_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    device_label = excluded.device_label,
                    device_model = excluded.device_model,
                    folder_name = excluded.folder_name,
                    last_seen_at = excluded.last_seen_at
                """,
                (dev_id, label, model, folder, count, ts),
            )
            # Keep photos table device_label synced when user updates this phone's tag
            conn.execute(
                "UPDATE photos SET device_label = ? WHERE device_id = ?",
                (label, dev_id),
            )
        return {
            "deviceId": dev_id,
            "deviceLabel": label,
            "deviceModel": model,
            "folderName": folder,
            "archiveSubdir": str(self.devices_dir / folder),
        }

    def check_existing(self, sha_list: list[str]) -> list[str]:
        clean = [str(s).strip() for s in sha_list if s][:500]
        if not clean:
            return []
        placeholders = ",".join("?" for _ in clean)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"SELECT sha256 FROM photos WHERE sha256 IN ({placeholders})",
                clean,
            ).fetchall()
            return [str(r["sha256"]) for r in rows]

    def _extract_meta(self, raw_bytes: bytes, fallback_date: str) -> dict[str, Any]:
        meta: dict[str, Any] = {
            "width": 0,
            "height": 0,
            "takenAt": fallback_date,
            "camera": "",
            "hasExifCamera": False,
        }
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                meta["width"], meta["height"] = img.size
                exif = img.getexif()
                if exif:
                    dt_raw = exif.get(36867) or exif.get(306) or ""
                    make = str(exif.get(271) or "").strip()
                    model = str(exif.get(272) or "").strip()
                    cam = f"{make} {model}".strip()
                    if cam:
                        meta["camera"] = cam[:80]
                        meta["hasExifCamera"] = True
                    if isinstance(dt_raw, str):
                        m = re.match(r"(\d{4}):(\d{2}):(\d{2})\s+(\d{2}:\d{2}:\d{2})", dt_raw.strip())
                        if m:
                            meta["takenAt"] = f"{m.group(1)}-{m.group(2)}-{m.group(3)} {m.group(4)}"
        except Exception as exc:
            print(f"[photo_store] EXIF metadata skipped ({fallback_date}): {exc}", file=sys.stderr, flush=True)
        return meta

    def _classify_category(self, rel_path: str, name: str, meta: dict[str, Any]) -> str:
        low = f"{rel_path}/{name}".lower().replace("\\", "/")
        if any(h in low for h in SCREENSHOT_HINTS):
            return "screenshot"
        if any(h in low for h in SAVED_HINTS) and not meta.get("hasExifCamera"):
            return "saved"
        return "photo"

    def _save_thumbnail(self, raw_bytes: bytes, sha: str) -> str:
        out_path = self.thumbs_dir / f"{sha[:20]}.jpg"
        if out_path.exists():
            return f".index/thumbs/{out_path.name}"
        try:
            with Image.open(io.BytesIO(raw_bytes)) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((420, 420), Image.Resampling.LANCZOS)
                tmp = out_path.with_suffix(".tmp.jpg")
                im.save(tmp, "JPEG", quality=82, optimize=True)
                tmp.replace(out_path)
            return f".index/thumbs/{out_path.name}"
        except Exception as exc:
            print(f"[photo_store] Thumbnail generation failed for sha={sha[:12]}: {exc}", file=sys.stderr, flush=True)
            return ""

    def ingest_photo(
        self,
        raw_bytes: bytes,
        original_name: str,
        rel_path: str = "",
        taken_ts_ms: int = 0,
        device_id: str = "",
        device_label: str = "家人手机",
        device_model: str = "Android",
    ) -> dict[str, Any]:
        validate_uploaded_image(raw_bytes, original_name)
        self._ensure_dirs()
        sha = hashlib.sha256(raw_bytes).hexdigest()

        dev_info = self.register_device(device_id, device_label, device_model)
        dev_id = dev_info["deviceId"]
        label = dev_info["deviceLabel"]
        model = dev_info["deviceModel"]
        folder = dev_info["folderName"]

        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT sha256, rel_file, category, device_label FROM photos WHERE sha256 = ?",
                (sha,),
            ).fetchone()
            if existing:
                return {
                    "ok": True,
                    "existed": True,
                    "sha256": sha,
                    "category": existing["category"],
                    "relFile": existing["rel_file"],
                    "deviceLabel": existing["device_label"],
                }

        if taken_ts_ms > 1_000_000_000_000:
            dt = datetime.fromtimestamp(taken_ts_ms / 1000.0, tz=CST)
        elif taken_ts_ms > 1_000_000_000:
            dt = datetime.fromtimestamp(taken_ts_ms, tz=CST)
        else:
            dt = datetime.now(CST)
        fallback_date = dt.strftime("%Y-%m-%d %H:%M:%S")
        meta = self._extract_meta(raw_bytes, fallback_date)
        category = self._classify_category(rel_path, original_name, meta)
        taken_at = str(meta.get("takenAt") or fallback_date)
        year = taken_at[:4] if re.match(r"^\d{4}", taken_at) else dt.strftime("%Y")
        ym = taken_at[:7] if re.match(r"^\d{4}-\d{2}", taken_at) else dt.strftime("%Y-%m")

        base_device_dir = self.devices_dir / folder
        if category in ("screenshot", "saved"):
            dest_dir = base_device_dir / "截图与保存" / ym
        else:
            dest_dir = base_device_dir / year / ym
        dest_dir.mkdir(parents=True, exist_ok=True)

        safe_name = sanitize_filename(original_name, f"img_{sha[:10]}.jpg")
        if Path(safe_name).suffix.lower() not in ALLOWED_EXTS:
            safe_name = f"{safe_name}.jpg"
        dest_file = dest_dir / safe_name
        if dest_file.exists():
            dest_file = dest_dir / f"{dest_file.stem}_{sha[:6]}{dest_file.suffix}"

        tmp = dest_file.with_suffix(dest_file.suffix + ".part")
        tmp.write_bytes(raw_bytes)
        tmp.replace(dest_file)

        rel_saved = str(dest_file.relative_to(self.root))
        thumb_rel = self._save_thumbnail(raw_bytes, sha)
        synced_at = now_iso()

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO photos(
                    sha256, device_id, device_label, device_model, folder_name,
                    original_name, phone_rel_path, category, taken_at, year, month,
                    width, height, camera, size_bytes, rel_file, thumb_rel, synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sha, dev_id, label, model, folder,
                    original_name, rel_path, category, taken_at, year, ym,
                    int(meta["width"]), int(meta["height"]), str(meta["camera"]),
                    len(raw_bytes), rel_saved, thumb_rel, synced_at,
                ),
            )
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM photos WHERE device_id = ?", (dev_id,)
            ).fetchone()["c"]
            conn.execute(
                "UPDATE devices SET photo_count = ?, last_seen_at = ? WHERE device_id = ?",
                (int(cnt), synced_at, dev_id),
            )

        return {
            "ok": True,
            "existed": False,
            "sha256": sha,
            "category": category,
            "relFile": rel_saved,
            "folderName": folder,
            "deviceLabel": label,
            "deviceModel": model,
        }

    def list_devices(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT device_id, device_label, device_model, folder_name, photo_count, last_seen_at "
                "FROM devices ORDER BY last_seen_at DESC"
            ).fetchall()
            return [
                {
                    "deviceId": r["device_id"],
                    "deviceLabel": r["device_label"],
                    "deviceModel": r["device_model"],
                    "folderName": r["folder_name"],
                    "photoCount": int(r["photo_count"]),
                    "lastSeenAt": r["last_seen_at"],
                }
                for r in rows
            ]

    def list_people(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT person_id, name, avatar_rel, face_count, updated_at "
                "FROM people WHERE face_count > 0 ORDER BY face_count DESC, person_id ASC"
            ).fetchall()
            return [
                {
                    "personId": int(r["person_id"]),
                    "name": r["name"],
                    "avatarUrl": f"/api/file?rel={r['avatar_rel']}" if r["avatar_rel"] else "",
                    "faceCount": int(r["face_count"]),
                    "updatedAt": r["updated_at"],
                }
                for r in rows
            ]

    def rename_person(self, person_id_or_name: str | int, new_name: str) -> dict[str, Any]:
        clean_name = (new_name or "").strip()[:30]
        if not clean_name:
            return {"ok": False, "error": "名字不能为空"}
        with self._lock, self._connect() as conn:
            row = None
            if isinstance(person_id_or_name, int) or str(person_id_or_name).isdigit():
                row = conn.execute(
                    "SELECT person_id, name FROM people WHERE person_id = ?",
                    (int(person_id_or_name),),
                ).fetchone()
            if row is None:
                row = conn.execute(
                    "SELECT person_id, name FROM people WHERE name = ?",
                    (str(person_id_or_name).strip(),),
                ).fetchone()
            if row is None:
                return {"ok": False, "error": f"未找到人物 {person_id_or_name}"}
            old_name = row["name"]
            pid = int(row["person_id"])
            conn.execute(
                "UPDATE people SET name = ?, updated_at = ? WHERE person_id = ?",
                (clean_name, now_iso(), pid),
            )
            return {"ok": True, "personId": pid, "oldName": old_name, "newName": clean_name}

    def list_creations(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, kind, title, style, filename, rel_file, photo_count, size_bytes, summary, created_at "
                "FROM creations ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            out = []
            for r in rows:
                full = self.root / r["rel_file"]
                if not full.exists():
                    continue
                out.append({
                    "id": r["id"],
                    "kind": r["kind"],
                    "title": r["title"],
                    "style": r["style"],
                    "filename": r["filename"],
                    "relFile": r["rel_file"],
                    "downloadUrl": f"/api/file?rel={r['rel_file']}",
                    "photoCount": int(r["photo_count"]),
                    "sizeBytes": int(r["size_bytes"]),
                    "sizeMb": round(int(r["size_bytes"]) / (1024 * 1024), 2),
                    "summary": r["summary"],
                    "createdAt": r["created_at"],
                })
            return out

    def record_creation(
        self,
        creation_id: str,
        kind: str,
        title: str,
        style: str,
        file_path: Path,
        photo_count: int,
        summary: str,
    ) -> dict[str, Any]:
        rel = str(file_path.resolve().relative_to(self.root))
        sz = file_path.stat().st_size if file_path.exists() else 0
        ts = now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO creations(
                    id, kind, title, style, filename, rel_file, photo_count, size_bytes, summary, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (creation_id, kind, title, style, file_path.name, rel, photo_count, sz, summary, ts),
            )
        return {
            "id": creation_id,
            "kind": kind,
            "title": title,
            "style": style,
            "filename": file_path.name,
            "relFile": rel,
            "downloadUrl": f"/api/file?rel={rel}",
            "photoCount": photo_count,
            "sizeBytes": sz,
            "sizeMb": round(sz / (1024 * 1024), 2),
            "summary": summary,
            "createdAt": ts,
        }

    def query_photos(
        self,
        device_label: str = "",
        person_name: str = "",
        tag_keyword: str = "",
        month: str = "",
        category: str = "",
        limit: int = 80,
        order_by_quality: bool = False,
    ) -> list[dict[str, Any]]:
        clauses = ["1=1"]
        params: list[Any] = []
        if device_label:
            clauses.append("(p.device_label LIKE ? OR p.folder_name LIKE ?)")
            params.extend([f"%{device_label}%", f"%{device_label}%"])
        if month:
            clauses.append("p.month LIKE ?")
            params.append(f"{month}%")
        if category:
            clauses.append("p.category = ?")
            params.append(category)
        if tag_keyword:
            clauses.append("(p.tags_zh_json LIKE ? OR p.tags_en_json LIKE ? OR p.ocr_text LIKE ? OR p.original_name LIKE ?)")
            kw = f"%{tag_keyword}%"
            params.extend([kw, kw, kw, kw])

        join_sql = ""
        if person_name:
            join_sql = (
                " INNER JOIN photo_faces pf ON pf.photo_sha = p.sha256 "
                " INNER JOIN people pe ON pe.person_id = pf.person_id "
            )
            clauses.append("pe.name LIKE ?")
            params.append(f"%{person_name}%")

        order_sql = "p.quality_score DESC, p.taken_at DESC" if order_by_quality else "p.taken_at DESC"
        sql = (
            f"SELECT DISTINCT p.* FROM photos p {join_sql} "
            f"WHERE {' AND '.join(clauses)} ORDER BY {order_sql} LIMIT ?"
        )
        params.append(max(1, min(limit, 300)))

        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            out = []
            for r in rows:
                full = self.root / r["rel_file"]
                if not full.exists():
                    continue
                tags_zh = []
                try:
                    tags_zh = json.loads(r["tags_zh_json"] or "[]")
                except Exception:
                    pass
                out.append({
                    "sha256": r["sha256"],
                    "deviceLabel": r["device_label"],
                    "deviceModel": r["device_model"],
                    "folderName": r["folder_name"],
                    "originalName": r["original_name"],
                    "category": r["category"],
                    "takenAt": r["taken_at"],
                    "month": r["month"],
                    "width": int(r["width"]),
                    "height": int(r["height"]),
                    "camera": r["camera"],
                    "relFile": r["rel_file"],
                    "fullPath": str(full),
                    "thumbUrl": f"/api/file?rel={r['thumb_rel']}" if r["thumb_rel"] else f"/api/file?rel={r['rel_file']}",
                    "faceCount": int(r["face_count"]),
                    "tagsZh": tags_zh,
                    "ocrText": r["ocr_text"],
                    "qualityScore": float(r["quality_score"]),
                })
            return out

    def append_chat(self, role: str, content: str, meta: dict[str, Any] | None = None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO chat_messages(role, content, meta_json, created_at) VALUES (?, ?, ?, ?)",
                (role, content, json.dumps(meta or {}, ensure_ascii=False), now_iso()),
            )

    def get_chat_history(self, limit: int = 40) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, role, content, meta_json, created_at FROM chat_messages ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            out = []
            for r in reversed(rows):
                meta = {}
                try:
                    meta = json.loads(r["meta_json"] or "{}")
                except Exception:
                    pass
                out.append({
                    "id": int(r["id"]),
                    "role": r["role"],
                    "content": r["content"],
                    "meta": meta,
                    "createdAt": r["created_at"],
                })
            return out

    def get_stats(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN category = 'photo' THEN 1 ELSE 0 END) AS camera_count,
                    SUM(CASE WHEN vision_done = 1 THEN 1 ELSE 0 END) AS analyzed_count,
                    COALESCE(SUM(size_bytes), 0) AS total_bytes,
                    COALESCE(SUM(face_count), 0) AS total_faces
                FROM photos
                """
            ).fetchone()
            months_rows = conn.execute(
                "SELECT month, COUNT(*) AS c FROM photos GROUP BY month ORDER BY month DESC LIMIT 18"
            ).fetchall()
            tag_rows = conn.execute(
                "SELECT tags_zh_json FROM photos WHERE vision_done = 1 LIMIT 800"
            ).fetchall()

        tag_counts: dict[str, int] = {}
        for tr in tag_rows:
            try:
                for t in json.loads(tr["tags_zh_json"] or "[]"):
                    tag_counts[t] = tag_counts.get(t, 0) + 1
            except Exception:
                pass
        top_tags = sorted(tag_counts.items(), key=lambda kv: kv[1], reverse=True)[:16]

        return {
            "archiveRoot": str(self.root),
            "totalPhotos": int(row["total"] or 0),
            "cameraPhotos": int(row["camera_count"] or 0),
            "analyzedPhotos": int(row["analyzed_count"] or 0),
            "pendingVision": max(0, int(row["total"] or 0) - int(row["analyzed_count"] or 0)),
            "totalFaces": int(row["total_faces"] or 0),
            "totalMb": round(int(row["total_bytes"] or 0) / (1024 * 1024), 1),
            "devices": self.list_devices(),
            "people": self.list_people(),
            "months": [[r["month"], int(r["c"])] for r in months_rows],
            "topTags": [[k, v] for k, v in top_tags],
            "creations": self.list_creations(20),
            "updatedAt": now_iso(),
        }
