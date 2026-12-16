#!/usr/bin/env python3
"""
本地视觉识别与人脸聚类管线（Apple Silicon Neural Engine · 零云端上传 · 保护家庭隐私）
- 人物检测 + 人脸质量打分 + 人脸 FeaturePrint 余弦相似度自动聚类
- 1000+ 场景/物体分类 → 自然中文标签
- 图片文字 OCR + 清晰度/美学综合评分
"""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from photo_store import AlbumStore, now_iso

SCRIPT_DIR = Path(__file__).resolve().parent
VISION_BIN = SCRIPT_DIR / "vision_analyzer"

VISION_LOCK = threading.Lock()

# Apple Vision 常见英文分类到自然中文标签的映射
EN_TO_ZH_TAGS: dict[str, str] = {
    "people": "人物",
    "person": "人像",
    "adult": "人物",
    "child": "儿童",
    "baby": "宝宝",
    "crowd": "合影",
    "group": "合影",
    "portrait": "人像",
    "selfie": "自拍",
    "smiling": "笑脸",
    "family": "家庭",
    "food": "美食",
    "meal": "聚餐",
    "dish": "菜肴",
    "tableware": "餐桌",
    "drink": "饮品",
    "fruit": "水果",
    "cake": "蛋糕",
    "dessert": "甜点",
    "restaurant": "餐厅",
    "outdoor": "户外",
    "indoor": "室内",
    "nature": "自然风景",
    "landscape": "风景",
    "mountain": "山川",
    "sky": "蓝天",
    "cloud": "云朵",
    "sunset": "日落",
    "sunrise": "日出",
    "water": "水景",
    "ocean": "大海",
    "beach": "海滩",
    "river": "江河",
    "lake": "湖泊",
    "tree": "树木",
    "forest": "森林",
    "flower": "花卉",
    "plant": "植物",
    "garden": "花园",
    "park": "公园",
    "cityscape": "城市",
    "building": "建筑",
    "architecture": "建筑",
    "street": "街景",
    "night": "夜景",
    "fireworks": "烟花",
    "lantern": "灯笼",
    "celebration": "节日庆典",
    "animal": "动物",
    "pet": "宠物",
    "dog": "狗狗",
    "cat": "猫咪",
    "bird": "鸟类",
    "vehicle": "交通工具",
    "car": "汽车",
    "train": "高铁火车",
    "airplane": "飞机旅行",
    "road": "旅途",
    "snow": "雪景",
    "winter": "冬日",
    "spring": "春日",
    "autumn": "秋色",
    "furniture": "居家",
    "room": "居家",
    "living_room": "客厅",
    "document": "文档",
    "screenshot": "截图",
    "text": "文字",
    "sign": "招牌",
    "sport": "运动",
    "clothing": "穿搭",
}


def decode_feature_vec(b64_str: str) -> np.ndarray | None:
    if not b64_str:
        return None
    try:
        raw = base64.b64decode(b64_str)
        if len(raw) < 16 or len(raw) % 4 != 0:
            return None
        vec = np.frombuffer(raw, dtype=np.float32).astype(np.float32)
        norm = float(np.linalg.norm(vec))
        if norm <= 1e-8 or not np.isfinite(norm):
            return None
        return vec / norm
    except Exception as exc:
        print(f"[vision_pipeline] decode_feature_vec failed: {exc}", file=sys.stderr, flush=True)
        return None


def encode_feature_vec(vec: np.ndarray) -> str:
    arr = np.asarray(vec, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if norm > 1e-8:
        arr = arr / norm
    return base64.b64encode(arr.tobytes()).decode("ascii")


def map_en_tags_to_zh(en_tags: list[dict[str, Any]], face_count: int) -> list[str]:
    zh_set: list[str] = []
    if face_count >= 3:
        zh_set.append("家庭合影")
    elif face_count == 2:
        zh_set.append("双人合影")
    elif face_count == 1:
        zh_set.append("人物特写")

    for item in en_tags:
        label = str(item.get("label") or "").lower().strip()
        if not label:
            continue
        matched = EN_TO_ZH_TAGS.get(label)
        if not matched:
            for k, v in EN_TO_ZH_TAGS.items():
                if k in label:
                    matched = v
                    break
        if matched and matched not in zh_set:
            zh_set.append(matched)
        if len(zh_set) >= 8:
            break
    return zh_set


def _compute_sharpness_score(image_path: Path) -> float:
    """Fast edge-variance sharpness heuristic (0..1) using grayscale numpy."""
    try:
        with Image.open(image_path) as im:
            im = ImageOps.exif_transpose(im).convert("L")
            im.thumbnail((320, 320))
            arr = np.asarray(im, dtype=np.float32)
            gx = np.diff(arr, axis=1)
            gy = np.diff(arr, axis=0)
            energy = float(np.mean(gx * gx) + np.mean(gy * gy))
            return float(min(1.0, max(0.1, energy / 650.0)))
    except Exception as exc:
        print(f"[vision_pipeline] sharpness fallback for {image_path.name}: {exc}", file=sys.stderr, flush=True)
        return 0.5


def _crop_face_thumb(image_path: Path, x: float, y: float, w: float, h: float, out_path: Path) -> bool:
    try:
        with Image.open(image_path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            iw, ih = im.size
            pad_x = w * 0.25
            pad_y = h * 0.30
            left = int(max(0, (x - pad_x) * iw))
            top = int(max(0, (y - pad_y) * ih))
            right = int(min(iw, (x + w + pad_x) * iw))
            bottom = int(min(ih, (y + h + pad_y) * ih))
            if right - left < 16 or bottom - top < 16:
                return False
            crop = im.crop((left, top, right, bottom))
            thumb = ImageOps.fit(crop, (160, 160), method=Image.Resampling.LANCZOS)
            tmp = out_path.with_suffix(".tmp.jpg")
            thumb.save(tmp, "JPEG", quality=85)
            tmp.replace(out_path)
            return True
    except Exception as exc:
        print(f"[vision_pipeline] face crop failed for {image_path.name}: {exc}", file=sys.stderr, flush=True)
        return False


def _assign_person_cluster(
    store: AlbumStore,
    face_vec: np.ndarray | None,
    thumb_rel: str,
    sim_threshold: float = 0.72,
) -> int:
    with store._lock, store._connect() as conn:
        rows = conn.execute(
            "SELECT person_id, name, centroid_b64, face_count, avatar_rel FROM people ORDER BY person_id ASC"
        ).fetchall()
        best_pid: int | None = None
        best_sim = -1.0
        best_centroid: np.ndarray | None = None
        best_count = 0

        if face_vec is not None:
            for r in rows:
                cvec = decode_feature_vec(r["centroid_b64"])
                if cvec is None or cvec.shape != face_vec.shape:
                    continue
                sim = float(np.dot(face_vec, cvec))
                if sim > best_sim:
                    best_sim = sim
                    best_pid = int(r["person_id"])
                    best_centroid = cvec
                    best_count = int(r["face_count"])

        ts = now_iso()
        if best_pid is not None and best_sim >= sim_threshold and best_centroid is not None and face_vec is not None:
            new_count = best_count + 1
            updated_vec = (best_centroid * best_count + face_vec) / float(new_count)
            conn.execute(
                "UPDATE people SET centroid_b64 = ?, face_count = ?, updated_at = ? WHERE person_id = ?",
                (encode_feature_vec(updated_vec), new_count, ts, best_pid),
            )
            return best_pid

        next_idx = len(rows) + 1
        name = f"人物{next_idx}"
        centroid_b64 = encode_feature_vec(face_vec) if face_vec is not None else ""
        cur = conn.execute(
            "INSERT INTO people(name, avatar_rel, centroid_b64, face_count, updated_at) VALUES (?, ?, ?, 1, ?)",
            (name, thumb_rel, centroid_b64, ts),
        )
        return int(cur.lastrowid)


def analyze_single_photo(store: AlbumStore, sha256: str) -> dict[str, Any]:
    with store._lock, store._connect() as conn:
        row = conn.execute("SELECT * FROM photos WHERE sha256 = ?", (sha256,)).fetchone()
        if not row:
            return {"ok": False, "error": "photo_not_found"}

    img_path = store.root / row["rel_file"]
    if not img_path.exists():
        return {"ok": False, "error": "file_missing"}

    vision_data: dict[str, Any] = {"ok": False, "faces": [], "tags": [], "ocrText": ""}
    if VISION_BIN.exists():
        try:
            proc = subprocess.run(
                [str(VISION_BIN), str(img_path)],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                vision_data = json.loads(proc.stdout.strip())
        except Exception as exc:
            print(f"[vision_pipeline] vision_analyzer error for {img_path.name}: {exc}", file=sys.stderr, flush=True)

    faces = vision_data.get("faces") or []
    tags_en = vision_data.get("tags") or []
    ocr_text = str(vision_data.get("ocrText") or "").strip()[:600]
    tags_zh = map_en_tags_to_zh(tags_en, len(faces))

    sharpness = _compute_sharpness_score(img_path)
    face_q = max((float(f.get("quality") or 0.5) for f in faces), default=0.55)
    res_bonus = 0.15 if (int(row["width"] or 0) * int(row["height"] or 0) >= 1_200_000) else 0.0
    quality_score = round(min(1.0, sharpness * 0.55 + face_q * 0.30 + res_bonus), 3)

    with store._lock, store._connect() as conn:
        conn.execute("DELETE FROM photo_faces WHERE photo_sha = ?", (sha256,))

    assigned_people: list[int] = []
    for idx_f, f in enumerate(faces[:12]):
        fx, fy, fw, fh = float(f.get("x", 0)), float(f.get("y", 0)), float(f.get("w", 0)), float(f.get("h", 0))
        fq = float(f.get("quality", 0.5))
        fb64 = str(f.get("featureB64") or "")
        fvec = decode_feature_vec(fb64)
        thumb_name = f"face_{sha256[:12]}_{idx_f}.jpg"
        thumb_path = store.face_thumbs_dir / thumb_name
        thumb_rel = f".index/face_thumbs/{thumb_name}" if _crop_face_thumb(img_path, fx, fy, fw, fh, thumb_path) else ""
        pid = _assign_person_cluster(store, fvec, thumb_rel)
        assigned_people.append(pid)
        with store._lock, store._connect() as conn:
            conn.execute(
                """
                INSERT INTO photo_faces(photo_sha, person_id, x, y, w, h, quality, feature_b64, thumb_rel)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (sha256, pid, fx, fy, fw, fh, fq, fb64, thumb_rel),
            )

    with store._lock, store._connect() as conn:
        conn.execute(
            """
            UPDATE photos
            SET vision_done = 1,
                face_count = ?,
                tags_zh_json = ?,
                tags_en_json = ?,
                ocr_text = ?,
                quality_score = ?
            WHERE sha256 = ?
            """,
            (
                len(faces),
                json.dumps(tags_zh, ensure_ascii=False),
                json.dumps([t.get("label") for t in tags_en[:10]], ensure_ascii=False),
                ocr_text,
                quality_score,
                sha256,
            ),
        )

    return {
        "ok": True,
        "sha256": sha256,
        "faceCount": len(faces),
        "personIds": assigned_people,
        "tagsZh": tags_zh,
        "qualityScore": quality_score,
    }


def analyze_pending_batch(store: AlbumStore, limit: int = 40) -> dict[str, Any]:
    if not VISION_LOCK.acquire(blocking=False):
        return {"ok": True, "busy": True, "processed": 0}
    try:
        with store._lock, store._connect() as conn:
            rows = conn.execute(
                "SELECT sha256 FROM photos WHERE vision_done = 0 ORDER BY synced_at DESC LIMIT ?",
                (max(1, min(limit, 200)),),
            ).fetchall()
        processed = 0
        faces_found = 0
        for r in rows:
            res = analyze_single_photo(store, str(r["sha256"]))
            if res.get("ok"):
                processed += 1
                faces_found += int(res.get("faceCount") or 0)
        return {
            "ok": True,
            "busy": False,
            "processed": processed,
            "facesFound": faces_found,
            "peopleCount": len(store.list_people()),
        }
    finally:
        VISION_LOCK.release()
