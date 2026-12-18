#!/usr/bin/env python3
"""
AgentOS Album v2.0 · Apple Silicon Semantic Curator & Art-Director Contact Sheet Engine

Implements the 5-Pass Local-First Curation Workflow:
  1. Scan photo folder (+ content SHA-256 exact-copy dedup + HEIC support + optional offline ID/orientation pass)
  2. Run compiled Apple Neural Engine `vision_curator` (auto-compiles on macOS if swiftc is present)
  3. Mean-centered L2-normalized greedy centroid semantic clustering (zero transitive chaining!)
  4. Render numbered 4x5 Art-Director contact sheets (#001..#NNN, Q00..Q99) + starter selection_template.json
  5. Compile final S/A selections into Print + Mobile editorial magazine PDFs & rasterize QA PNGs via `pdftoppm`

100% local & privacy-first. Works with only Pillow + NumPy (+ macOS Vision); optionally uses InsightFace if installed.
"""

from __future__ import annotations

import argparse
import base64
import collections
import datetime
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

try:
    from editorial_book import HAS_PILLOW_HEIF, build_editorial_book, find_weasyprint_bin, open_image_safe
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from editorial_book import HAS_PILLOW_HEIF, build_editorial_book, find_weasyprint_bin, open_image_safe

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}


def open_upright_rgb(path: str, auto_rotate: int = 0) -> Image.Image:
    return open_image_safe(path, auto_rotate=auto_rotate)


def compute_file_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        while True:
            chunk = fp.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()[:16]


def ensure_vision_curator_bin(auto_compile: bool = True) -> Path | None:
    """Return path to compiled vision_curator binary, auto-compiling on macOS if swiftc is available."""
    server_dir = Path(__file__).resolve().parent
    curator_bin = server_dir / "vision_curator"
    curator_src = server_dir / "vision_curator.swift"
    if curator_bin.is_file() and os.access(curator_bin, os.X_OK):
        return curator_bin
    if auto_compile and platform.system() == "Darwin" and curator_src.is_file() and shutil.which("swiftc"):
        cmd = [
            "swiftc", "-O",
            "-framework", "Foundation",
            "-framework", "Vision",
            "-framework", "AppKit",
            "-framework", "CoreGraphics",
            "-framework", "CoreImage",
            str(curator_src),
            "-o", str(curator_bin),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode == 0 and curator_bin.is_file():
            os.chmod(curator_bin, 0o755)
            return curator_bin
    return None


def load_ui_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        ("/System/Library/Fonts/Hiragino Sans GB.ttc", 2 if bold else 0),
        ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
        ("/Library/Fonts/Arial Unicode.ttf", 0),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
    ]
    for path, idx in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size, index=idx)
            except Exception:
                try:
                    return ImageFont.truetype(path, size=size)
                except Exception:
                    continue
    return ImageFont.load_default()


def compute_sharpness_and_brightness(im: Image.Image) -> tuple[float, float]:
    """Pure-NumPy 3x3 Laplacian variance (sharpness) and mean luminance (brightness)."""
    w, h = im.size
    sc = min(1.0, 420.0 / max(1, max(w, h)))
    small = im.resize((max(16, int(w * sc)), max(16, int(h * sc))), Image.Resampling.BILINEAR).convert("L")
    arr = np.asarray(small, dtype=np.float64)
    lap = (
        -4.0 * arr[1:-1, 1:-1]
        + arr[:-2, 1:-1]
        + arr[2:, 1:-1]
        + arr[1:-1, :-2]
        + arr[1:-1, 2:]
    )
    return float(lap.var()), float(arr.mean())


def decode_feature_print(b64: str) -> np.ndarray | None:
    if not b64:
        return None
    raw = base64.b64decode(b64)
    if len(raw) % 4 != 0 or len(raw) < 128:
        return None
    vec = np.frombuffer(raw, dtype=np.float32).copy()
    norm = float(np.linalg.norm(vec))
    if norm <= 1e-6 or not np.isfinite(norm):
        return None
    return vec / norm


def is_document_or_screenshot(
    filename: str,
    is_doc_scene: bool,
    ocr_char_count: int,
    max_face_area: float = 0.0,
) -> bool:
    """Filter out screenshots, ID cards, receipts, and text cards while keeping portraits with background signs."""
    low = (filename or "").lower()
    if "screenshot" in low or "截屏" in low or "screen shot" in low:
        return True
    if is_doc_scene and max_face_area < 0.08:
        return True
    if ocr_char_count >= 60 and max_face_area < 0.05:
        return True
    return False


def extract_taken_at(path: Path) -> str:
    """Read EXIF DateTimeOriginal if available, falling back to file mtime."""
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            for tag_id in (36867, 36868, 306):
                raw = exif.get(tag_id)
                if raw:
                    s = str(raw).strip()
                    if len(s) >= 19 and s[4] == ":" and s[7] == ":":
                        return f"{s[:4]}-{s[5:7]}-{s[8:10]} {s[11:19]}"
    except Exception:
        pass
    st = path.stat()
    dt = datetime.datetime.fromtimestamp(st.st_mtime)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def cluster_semantic_moments(
    items: list[dict[str, Any]],
    vectors: np.ndarray,
    cross_date_thresh: float = 0.72,
    same_day_thresh: float = 0.46,
    same_people_day_thresh: float = 0.36,
    same_people_cross_thresh: float = 0.56,
) -> list[dict[str, Any]]:
    """
    Mean-centered L2-normalized greedy centroid clustering on Apple VNFeaturePrint vectors.
    """
    n = len(items)
    if n == 0:
        return []
    if n == 1:
        rep = dict(items[0])
        rep["clusterSize"] = 1
        rep["cid"] = 1
        return [rep]

    mat = np.asarray(vectors, dtype=np.float32)
    if mat.shape[0] != n:
        raise ValueError(f"Vector count ({mat.shape[0]}) != item count ({n})")

    centered = mat - mat.mean(axis=0, keepdims=True)
    norms = np.linalg.norm(centered, axis=1, keepdims=True)
    zero_mask = norms[:, 0] < 1e-6
    if np.any(zero_mask):
        centered[zero_mask] = mat[zero_mask]
        norms = np.linalg.norm(centered, axis=1, keepdims=True)
    centered = centered / (norms + 1e-9)

    order_by_q = sorted(
        range(n),
        key=lambda idx: (
            float(items[idx].get("aestheticScore") or 0.0),
            float(items[idx].get("maxFQ") or 0.0),
            float(items[idx].get("sharpness") or 0.0),
        ),
        reverse=True,
    )

    clusters: list[dict[str, Any]] = []
    for idx in order_by_q:
        vec = centered[idx]
        day = str(items[idx].get("takenAt") or "")[:10]
        pi = set(items[idx].get("peopleKeys") or [])

        best_ci, best_sim = -1, -1.0
        for ci, cl in enumerate(clusters):
            s = float(np.dot(vec, cl["centroid"]))
            if s > best_sim:
                best_sim, best_ci = s, ci

        joined = False
        if best_ci >= 0:
            cl = clusters[best_ci]
            same_day = bool(day and day in cl["days"])
            same_p = bool(pi) and (pi == cl["people"])
            if best_sim >= cross_date_thresh:
                joined = True
            elif same_day and (best_sim >= same_day_thresh or (same_p and best_sim >= same_people_day_thresh)):
                joined = True
            elif same_p and best_sim >= same_people_cross_thresh:
                joined = True

        if joined:
            cl = clusters[best_ci]
            cl["indices"].append(idx)
            if day:
                cl["days"].add(day)
            cvec = centered[cl["indices"]].mean(axis=0)
            cl["centroid"] = cvec / (np.linalg.norm(cvec) + 1e-9)
        else:
            clusters.append({
                "centroid": vec.copy(),
                "indices": [idx],
                "days": {day} if day else set(),
                "people": pi,
            })

    representatives: list[dict[str, Any]] = []
    for cl in clusters:
        grp = [items[i] for i in cl["indices"]]
        best = max(
            grp,
            key=lambda x: (
                float(x.get("aestheticScore") or 0.0),
                float(x.get("maxFQ") or 0.0),
                float(x.get("sharpness") or 0.0),
            ),
        )
        earliest = min((str(x.get("takenAt") or "") for x in grp if x.get("takenAt")), default=str(best.get("takenAt") or ""))
        rep = dict(best)
        rep["takenAt"] = earliest
        rep["clusterSize"] = len(grp)
        representatives.append(rep)

    representatives.sort(key=lambda x: (str(x.get("takenAt") or "9999"), str(x.get("originalName") or x.get("sha") or "")))
    for cid, rep in enumerate(representatives, 1):
        rep["cid"] = cid
    return representatives


def render_contact_sheets(
    candidates: list[dict[str, Any]],
    out_dir: str | Path,
    cols: int = 4,
    rows: int = 5,
    tile_size: int = 310,
) -> list[str]:
    """Render high-contrast 4x5 numbered Art-Director contact sheets for rapid visual grading."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    font_b = load_ui_font(22, bold=True)
    font_s = load_ui_font(14, bold=False)

    per_sheet = cols * rows
    cap_h = 44
    gap = 12
    pad = 20
    sw = pad * 2 + cols * tile_size + (cols - 1) * gap
    sh = 52 + pad + rows * (tile_size + cap_h) + (rows - 1) * gap

    sheet_paths: list[str] = []
    total_sheets = max(1, (len(candidates) + per_sheet - 1) // per_sheet)

    for sidx in range(0, len(candidates), per_sheet):
        batch = candidates[sidx : sidx + per_sheet]
        sheet_num = sidx // per_sheet + 1
        canvas = Image.new("RGB", (sw, sh), (242, 240, 236))
        draw = ImageDraw.Draw(canvas)
        first_cid = int(batch[0].get("cid") or (sidx + 1))
        last_cid = int(batch[-1].get("cid") or (sidx + len(batch)))
        draw.text(
            (pad, 14),
            f"Art-Director Curation Sheet {sheet_num}/{total_sheets}  (#{first_cid:03d} - #{last_cid:03d})",
            fill=(20, 20, 20),
            font=font_b,
        )

        for bi, rep in enumerate(batch):
            r = bi // cols
            c = bi % cols
            x = pad + c * (tile_size + gap)
            y = 52 + r * (tile_size + cap_h + gap)
            draw.rectangle([x, y, x + tile_size, y + tile_size + cap_h], fill=(255, 255, 255), outline=(210, 206, 200), width=1)
            try:
                im = open_upright_rgb(rep["fullPath"], int(rep.get("autoRotate") or 0))
                im.thumbnail((tile_size - 4, tile_size - 4), Image.Resampling.LANCZOS)
                ox = x + (tile_size - im.width) // 2
                oy = y + (tile_size - im.height) // 2
                canvas.paste(im, (ox, oy))
            except Exception:
                pass

            cid = int(rep.get("cid") or (sidx + bi + 1))
            draw.rectangle([x + 2, y + 2, x + 76, y + 32], fill=(18, 22, 28))
            draw.text((x + 8, y + 4), f"#{cid:03d}", fill=(255, 230, 120), font=font_b)

            fq = float(rep.get("maxFQ") or 0.0)
            qtxt = f"Q{int(fq * 100)}"
            qcol = (40, 90, 60) if fq >= 0.45 else (130, 70, 40)
            draw.rectangle([x + tile_size - 54, y + 2, x + tile_size - 2, y + 24], fill=qcol)
            draw.text((x + tile_size - 48, y + 4), qtxt, fill=(255, 255, 255), font=font_s)

            d_str = str(rep.get("takenAt") or "")[:10]
            p_str = "·".join(str(p) for p in (rep.get("peopleLabels") or [])[:3])
            csize = int(rep.get("clusterSize") or 1)
            draw.text((x + 6, y + tile_size + 4), f"{d_str} (x{csize})", fill=(60, 60, 60), font=font_s)
            draw.text((x + 6, y + tile_size + 23), p_str[:22], fill=(20, 20, 20), font=font_s)

        sp = str(out_path / f"sheet_{sheet_num:02d}.jpg")
        canvas.save(sp, "JPEG", quality=84)
        sheet_paths.append(sp)

    return sheet_paths


def _optional_face_analysis(
    photo_records: list[dict[str, Any]],
    id_ref_dir: str | None = None,
    match_threshold: float = 0.36,
    auto_orient: bool = False,
) -> tuple[dict[str, int], dict[str, list[str]], dict[str, float]]:
    if not id_ref_dir and not auto_orient:
        return {}, {}, {}
    try:
        import cv2  # type: ignore
        from insightface.app import FaceAnalysis  # type: ignore
    except Exception:
        print("[curate_engine] insightface/cv2 not installed; skipping optional face/orientation pass.", file=sys.stderr)
        return {}, {}, {}

    app = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
    app.prepare(ctx_id=-1, det_size=(640, 640))

    id_vecs: dict[str, list[np.ndarray]] = collections.defaultdict(list)
    if id_ref_dir and os.path.isdir(id_ref_dir):
        ref_root = Path(id_ref_dir)
        for fp in sorted(ref_root.rglob("*")):
            if not fp.is_file() or fp.suffix.lower() not in IMAGE_EXTS:
                continue
            person = fp.parent.name if fp.parent != ref_root else fp.stem
            try:
                rgb = np.asarray(open_upright_rgb(str(fp)))
                bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                faces = app.get(bgr)
                if faces:
                    best_f = max(faces, key=lambda f: float((f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1])))
                    emb = best_f.normed_embedding.astype(np.float32)
                    id_vecs[person].append(emb)
            except Exception:
                continue

    rotations: dict[str, int] = {}
    people_map: dict[str, list[str]] = {}
    max_area_map: dict[str, float] = {}

    def upright_score(faces: list[Any]) -> tuple[int, float]:
        good = 0
        conf = 0.0
        for f in faces:
            if getattr(f, "kps", None) is None or len(f.kps) < 5:
                continue
            eye_x = float((f.kps[0][0] + f.kps[1][0]) * 0.5)
            eye_y = float((f.kps[0][1] + f.kps[1][1]) * 0.5)
            mouth_x = float((f.kps[3][0] + f.kps[4][0]) * 0.5)
            mouth_y = float((f.kps[3][1] + f.kps[4][1]) * 0.5)
            dy = mouth_y - eye_y
            dx = abs(mouth_x - eye_x)
            if dy > 1.15 * dx and dy > 4.0:
                good += 1
                conf += float(f.det_score)
        return good, conf

    for rec in photo_records:
        sha = rec["sha"]
        try:
            pil_im = open_upright_rgb(rec["fullPath"])
            pil_im.thumbnail((1024, 1024), Image.Resampling.BILINEAR)
            bgr0 = cv2.cvtColor(np.asarray(pil_im), cv2.COLOR_RGB2BGR)
            faces0 = app.get(bgr0)
            best_rot = 0
            best_faces = faces0
            if auto_orient:
                g0, c0 = upright_score(faces0)
                if g0 == 0:
                    best_pair = (g0, c0)
                    for rot, code in ((90, cv2.ROTATE_90_CLOCKWISE), (270, cv2.ROTATE_90_COUNTERCLOCKWISE), (180, cv2.ROTATE_180)):
                        cand_faces = app.get(cv2.rotate(bgr0, code))
                        pair = upright_score(cand_faces)
                        if pair > best_pair:
                            best_pair = pair
                            best_rot = rot
                            best_faces = cand_faces
            if best_rot:
                rotations[sha] = best_rot

            img_area = float(max(1, bgr0.shape[0] * bgr0.shape[1]))
            max_area = 0.0
            matched: dict[str, float] = {}
            for f in best_faces:
                area = max(0.0, float((f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))) / img_area
                max_area = max(max_area, area)
                if id_vecs:
                    emb = f.normed_embedding.astype(np.float32)
                    bn, bs = None, -1.0
                    for name, vecs in id_vecs.items():
                        s = max(float(np.dot(emb, v)) for v in vecs)
                        if s > bs:
                            bs, bn = s, name
                    if bn and bs >= match_threshold and bs > matched.get(bn, -1.0):
                        matched[bn] = bs
            max_area_map[sha] = max_area
            if matched:
                people_map[sha] = sorted(matched.keys())
        except Exception:
            continue

    return rotations, people_map, max_area_map


def _fallback_color_embedding(im: Image.Image) -> np.ndarray:
    tiny = im.resize((16, 16), Image.Resampling.BILINEAR)
    vec = np.asarray(tiny, dtype=np.float32).reshape(-1) / 255.0
    norm = float(np.linalg.norm(vec))
    return vec / max(1e-6, norm)


def _write_starter_selection_template(representatives: list[dict[str, Any]], out_path: Path) -> str:
    ranked = sorted(
        representatives,
        key=lambda r: (float(r.get("aestheticScore") or 0.0), float(r.get("maxFQ") or 0.0)),
        reverse=True,
    )
    n = len(ranked)
    s_count = max(1, min(6, round(n * 0.2)))
    s_ids = sorted(int(r["cid"]) for r in ranked[:s_count])
    a_ids = sorted(int(r["cid"]) for r in ranked[s_count:])
    tpl = {
        "_readme": "Starter template only! Visually inspect contact_sheets/sheet_*.jpg and remove blurry, blinking, ugly, or redundant IDs before running `build`.",
        "S": s_ids,
        "A": a_ids,
        "notes": {},
        "rotate_overrides": {},
    }
    out_path.write_text(json.dumps(tpl, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(out_path)


def scan_and_curate(
    input_dir: str,
    work_dir: str,
    id_ref_dir: str | None = None,
    auto_orient: bool = False,
    min_face_quality: float = 0.0,
    require_identified: bool = False,
) -> dict[str, Any]:
    """Run Pass 1–3: scan folder, exact byte dedup, Apple Vision ANE, semantic clustering, and 4x5 contact sheets."""
    in_root = Path(input_dir).expanduser().resolve()
    work = Path(work_dir).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)

    files = sorted(p for p in in_root.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS)
    if not files:
        return {"ok": False, "error": f"No images found in {in_root}"}

    dropped = collections.Counter()
    seen_shas: dict[str, dict[str, Any]] = {}
    for p in files:
        try:
            content_sha = compute_file_sha256(p)
        except Exception:
            dropped["unreadable"] += 1
            continue
        taken_at = extract_taken_at(p)
        if content_sha in seen_shas:
            dropped["exact_file_duplicate"] += 1
            if taken_at and taken_at < seen_shas[content_sha]["takenAt"]:
                seen_shas[content_sha]["takenAt"] = taken_at
            continue
        seen_shas[content_sha] = {
            "sha": content_sha,
            "fullPath": str(p),
            "originalName": p.name,
            "takenAt": taken_at,
        }

    photo_records = list(seen_shas.values())
    rotations, people_map, max_area_map = _optional_face_analysis(
        photo_records, id_ref_dir=id_ref_dir, auto_orient=auto_orient
    )

    curator_bin = ensure_vision_curator_bin(auto_compile=True)
    vis_map: dict[str, dict[str, Any]] = {}
    if curator_bin is not None:
        manifest_path = work / "vision_input.json"
        vis_out_path = work / "vision_output.json"
        manifest = [
            {"sha": r["sha"], "fullPath": r["fullPath"], "autoRotate": int(rotations.get(r["sha"], 0))}
            for r in photo_records
        ]
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run([str(curator_bin), str(manifest_path), str(vis_out_path)], capture_output=True, text=True)
        if proc.returncode == 0 and vis_out_path.exists():
            vis_list = json.loads(vis_out_path.read_text(encoding="utf-8"))
            vis_map = {v["sha"]: v for v in vis_list}

    kept_items: list[dict[str, Any]] = []
    vectors: list[np.ndarray] = []

    for rec in photo_records:
        sha = rec["sha"]
        v = vis_map.get(sha, {})
        max_face_area = float(max_area_map.get(sha, 0.0))
        if is_document_or_screenshot(
            rec["originalName"],
            bool(v.get("isDocumentOrScreen", False)),
            int(v.get("ocrCharCount") or 0),
            max_face_area=max_face_area,
        ):
            dropped["doc_or_screenshot"] += 1
            continue

        people = people_map.get(sha, [])
        if require_identified and not people:
            dropped["unidentified"] += 1
            continue

        max_fq = float(v.get("maxFaceQuality") or 0.0)
        avg_fq = float(v.get("avgFaceQuality") or 0.0)
        if min_face_quality > 0.0 and v and max_fq < min_face_quality:
            dropped["low_face_quality"] += 1
            continue

        rot = int(rotations.get(sha, 0))
        try:
            im = open_upright_rgb(rec["fullPath"], rot)
        except Exception:
            dropped["unreadable"] += 1
            continue

        w, h = im.size
        sharp, bright = compute_sharpness_and_brightness(im)
        if bright < 26.0:
            dropped["too_dark"] += 1
            continue

        fp_vec = decode_feature_print(str(v.get("featurePrintB64") or ""))
        if fp_vec is None:
            fp_vec = _fallback_color_embedding(im)

        group_bonus = 0.18 * min(4, len(people))
        aesthetic_score = max_fq * 3.0 + avg_fq * 1.2 + min(1.0, sharp / 220.0) * 0.8 + group_bonus

        kept_items.append({
            "sha": sha,
            "fullPath": rec["fullPath"],
            "originalName": rec["originalName"],
            "takenAt": rec["takenAt"],
            "origW": w,
            "origH": h,
            "autoRotate": rot,
            "peopleKeys": people,
            "peopleLabels": people,
            "maxFQ": round(max_fq, 3),
            "avgFQ": round(avg_fq, 3),
            "sharpness": round(sharp, 1),
            "brightness": round(bright, 1),
            "scenes": (v.get("topScenes") or [])[:4],
            "aestheticScore": round(aesthetic_score, 4),
        })
        vectors.append(fp_vec)

    if not kept_items:
        return {"ok": False, "error": "No photos remained after curation filters", "dropped": dict(dropped)}

    representatives = cluster_semantic_moments(kept_items, np.stack(vectors, axis=0))
    cand_path = work / "candidates.json"
    cand_path.write_text(json.dumps(representatives, ensure_ascii=False, indent=2), encoding="utf-8")

    sheets = render_contact_sheets(representatives, work / "contact_sheets")
    tpl_path = _write_starter_selection_template(representatives, work / "selection_template.json")
    return {
        "ok": True,
        "scannedFiles": len(files),
        "uniqueFiles": len(photo_records),
        "afterHardFilter": len(kept_items),
        "uniqueMoments": len(representatives),
        "dropped": dict(dropped),
        "candidatesJson": str(cand_path),
        "selectionTemplateJson": tpl_path,
        "contactSheets": sheets,
        "visionEngine": "apple_ane" if vis_map else "color_fallback",
        "usedAppleVision": bool(vis_map),
    }


def build_from_selection(
    candidates_json: str,
    selection_json: str,
    out_print_pdf: str,
    out_mobile_pdf: str | None = None,
    title: str = "家庭典藏画册",
    subtitle: str = "",
    epigraph: str = "",
    edition_tag: str = "CURATED EDITION",
    style: str = "kinfolk_linen",
    lang: str = "auto",
) -> dict[str, Any]:
    cands = json.loads(Path(candidates_json).read_text(encoding="utf-8"))
    by_cid = {int(c["cid"]): c for c in cands}
    sel = json.loads(Path(selection_json).read_text(encoding="utf-8"))

    s_set = {int(x) for x in (sel.get("S") or [])}
    a_set = {int(x) for x in (sel.get("A") or [])}
    notes = {int(k): str(v) for k, v in (sel.get("notes") or {}).items()}
    rot_ovr = {int(k): int(v) for k, v in (sel.get("rotate_overrides") or {}).items()}

    picked: list[dict[str, Any]] = []
    for cid in sorted(s_set | a_set):
        if cid not in by_cid:
            continue
        item = dict(by_cid[cid])
        item["tier"] = "S" if cid in s_set else "A"
        if cid in notes:
            item["curatorNote"] = notes[cid]
        if cid in rot_ovr:
            item["autoRotate"] = rot_ovr[cid]
        picked.append(item)

    if not picked:
        return {"ok": False, "error": "Selection matched 0 candidate IDs"}

    return build_editorial_book(
        photos=picked,
        out_print_pdf=out_print_pdf,
        out_mobile_pdf=out_mobile_pdf,
        title=title,
        subtitle=subtitle,
        epigraph=epigraph,
        edition_tag=edition_tag,
        style=style,
        lang=lang,
    )


def render_pdf_qa_pages(pdf_path: str, out_dir: str, max_pages: int = 4, dpi: int = 110) -> dict[str, Any]:
    """Rasterize PDF pages to PNG via pdftoppm for visual Art-Director QA."""
    pdftoppm = shutil.which("pdftoppm") or ("/opt/homebrew/bin/pdftoppm" if os.path.isfile("/opt/homebrew/bin/pdftoppm") else None)
    if not pdftoppm:
        return {"ok": False, "error": "pdftoppm not found (install via `brew install poppler`)"}
    pdf = Path(pdf_path).expanduser().resolve()
    if not pdf.is_file():
        return {"ok": False, "error": f"PDF not found: {pdf}"}
    out = Path(out_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    prefix = str(out / "qa_page")
    proc = subprocess.run(
        [pdftoppm, "-png", "-r", str(dpi), "-f", "1", "-l", str(max(1, max_pages)), str(pdf), prefix],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or "pdftoppm failed")[-300:]}
    pngs = sorted(str(p) for p in out.glob("qa_page*.png"))
    return {"ok": True, "pdf": str(pdf), "pages": pngs}


def run_doctor() -> dict[str, Any]:
    """Report local environment readiness for AgentOS Album Curator."""
    weasy = find_weasyprint_bin()
    pdftoppm = shutil.which("pdftoppm") or ("/opt/homebrew/bin/pdftoppm" if os.path.isfile("/opt/homebrew/bin/pdftoppm") else None)
    curator_bin = ensure_vision_curator_bin(auto_compile=False)
    has_sips = os.path.isfile("/usr/bin/sips")
    has_insightface = False
    try:
        import insightface  # type: ignore  # noqa: F401

        has_insightface = True
    except Exception:
        has_insightface = False

    return {
        "ok": True,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "visionCuratorBin": str(curator_bin) if curator_bin else None,
        "canAutoCompileVision": bool(platform.system() == "Darwin" and shutil.which("swiftc")),
        "weasyprint": weasy,
        "pdftoppm": pdftoppm,
        "heicSupport": "pillow-heif" if HAS_PILLOW_HEIF else ("macos-sips" if has_sips else "none"),
        "optionalInsightFace": has_insightface,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="AgentOS Album v2.0 Semantic Curator CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="Check local dependencies (Vision, WeasyPrint, HEIC, pdftoppm, InsightFace)")

    p_scan = sub.add_parser("scan", help="Scan folder -> exact dedup -> Apple ANE Vision -> semantic clustering -> 4x5 contact sheets")
    p_scan.add_argument("--input-dir", required=True, help="Directory of photos to curate")
    p_scan.add_argument("--work-dir", required=True, help="Directory for candidates.json and contact sheets")
    p_scan.add_argument("--id-ref-dir", default="", help="Optional local folder of portrait/ID references (never uploaded)")
    p_scan.add_argument("--auto-orient", action="store_true", help="Enable optional landmark-based auto-orientation fix")
    p_scan.add_argument("--min-fq", type=float, default=0.0, help="Minimum Apple FaceCaptureQuality (0.0..1.0)")
    p_scan.add_argument("--require-identified", action="store_true", help="Keep only photos matching --id-ref-dir")

    p_build = sub.add_parser("build", help="Render Print + Mobile editorial PDFs from candidates.json + selection.json")
    p_build.add_argument("--candidates", required=True, help="Path to candidates.json produced by `scan`")
    p_build.add_argument("--selection", required=True, help="Path to selection.json with S/A candidate IDs")
    p_build.add_argument("--out-print", required=True, help="Output path for print-quality A4 PDF")
    p_build.add_argument("--out-mobile", default="", help="Optional output path for compact mobile PDF")
    p_build.add_argument("--title", default="家庭典藏画册")
    p_build.add_argument("--subtitle", default="")
    p_build.add_argument("--epigraph", default="")
    p_build.add_argument("--edition", default="CURATED EDITION")
    p_build.add_argument("--style", default="kinfolk_linen")
    p_build.add_argument("--lang", default="auto", choices=["auto", "zh", "en"])

    p_qa = sub.add_parser("qa", help="Rasterize PDF pages to PNG via pdftoppm for visual QA")
    p_qa.add_argument("--pdf", required=True, help="Path to generated PDF")
    p_qa.add_argument("--out-dir", required=True, help="Directory for rendered qa_page-*.png")
    p_qa.add_argument("--pages", type=int, default=4, help="Number of pages from start to render")
    p_qa.add_argument("--dpi", type=int, default=110)

    args = parser.parse_args()
    if args.cmd == "doctor":
        res = run_doctor()
    elif args.cmd == "scan":
        res = scan_and_curate(
            input_dir=args.input_dir,
            work_dir=args.work_dir,
            id_ref_dir=args.id_ref_dir or None,
            auto_orient=args.auto_orient,
            min_face_quality=args.min_fq,
            require_identified=args.require_identified,
        )
    elif args.cmd == "build":
        res = build_from_selection(
            candidates_json=args.candidates,
            selection_json=args.selection,
            out_print_pdf=args.out_print,
            out_mobile_pdf=args.out_mobile or None,
            title=args.title,
            subtitle=args.subtitle,
            epigraph=args.epigraph,
            edition_tag=args.edition,
            style=args.style,
            lang=args.lang,
        )
    else:
        res = render_pdf_qa_pages(args.pdf, args.out_dir, max_pages=args.pages, dpi=args.dpi)

    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not res.get("ok"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
