#!/usr/bin/env python3
"""
End-to-end tests for AgentOS Album v2.0:
  - Mean-centered semantic clustering (no transitive chaining, burst twins collapse cleanly)
  - Document / screenshot filtering guardrails
  - 4x5 Art-Director contact sheet generation
  - Full scan -> selection -> WeasyPrint Print + Mobile editorial PDF pipeline
  - album_maker.build_pdf_album WeasyPrint auto-upgrade + PIL fallback
Uses only synthetic PIL images in temporary directories (zero external assets, zero PII).
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))

from album_maker import build_pdf_album  # noqa: E402
from curate_engine import (  # noqa: E402
    build_from_selection,
    cluster_semantic_moments,
    is_document_or_screenshot,
    render_contact_sheets,
    render_pdf_qa_pages,
    run_doctor,
    scan_and_curate,
)
from editorial_book import build_editorial_book, find_weasyprint_bin  # noqa: E402
from photo_store import AlbumStore  # noqa: E402


def _make_scene_image(path: Path, size: tuple[int, int], sky: tuple[int, int, int], ground: tuple[int, int, int], seed: int) -> None:
    """Create natural-looking sky/horizon gradient landscape so Apple Vision treats it as a real photo, not a diagram."""
    w, h = size
    rng = np.random.default_rng(seed)
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    horizon = 0.45 + 0.08 * np.sin(xx * (3.0 + seed % 3) + seed)
    mask = (yy > horizon).astype(np.float32)[..., None]
    sky_arr = np.array(sky, dtype=np.float32)[None, None, :] * (0.75 + 0.25 * (1.0 - yy[..., None]))
    gnd_arr = np.array(ground, dtype=np.float32)[None, None, :] * (0.7 + 0.3 * yy[..., None])
    img = sky_arr * (1.0 - mask) + gnd_arr * mask + rng.normal(0.0, 6.0, size=(h, w, 3)).astype(np.float32)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(im)
    cx = int(w * (0.25 + 0.5 * ((seed * 37) % 100) / 100.0))
    cy = int(h * 0.24)
    r = max(24, min(w, h) // 10)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(250, 232, 180))
    im.save(path, "JPEG", quality=92)


class TestEditorialCuratorV2(unittest.TestCase):
    def test_mean_centered_clustering_prevents_chaining_and_collapses_bursts(self) -> None:
        rng = np.random.default_rng(42)
        # Simulate ReLU-positive VNFeaturePrint vectors with high shared positive baseline (~0.65 raw cosine)
        baseline = np.abs(rng.normal(2.0, 0.2, size=(1, 256))).astype(np.float32)
        s1 = rng.normal(0.0, 0.8, size=(256,)).astype(np.float32)
        s2 = rng.normal(0.0, 0.8, size=(256,)).astype(np.float32)
        s3 = rng.normal(0.0, 0.8, size=(256,)).astype(np.float32)

        def make_vec(scene: np.ndarray, noise: float = 0.04) -> np.ndarray:
            v = np.maximum(0.05, baseline[0] + scene + rng.normal(0.0, noise, size=(256,)).astype(np.float32))
            return v / np.linalg.norm(v)

        items = [
            {"sha": "a1", "originalName": "a1.jpg", "takenAt": "2026-05-01 10:00:00", "aestheticScore": 1.2, "maxFQ": 0.4, "sharpness": 100.0},
            {"sha": "a2", "originalName": "a2.jpg", "takenAt": "2026-05-01 10:00:02", "aestheticScore": 2.9, "maxFQ": 0.8, "sharpness": 240.0},
            {"sha": "b1", "originalName": "b1.jpg", "takenAt": "2026-05-01 14:00:00", "aestheticScore": 2.1, "maxFQ": 0.6, "sharpness": 180.0},
            {"sha": "c1", "originalName": "c1.jpg", "takenAt": "2026-05-02 09:00:00", "aestheticScore": 2.4, "maxFQ": 0.7, "sharpness": 200.0},
        ]
        vecs = np.stack([make_vec(s1), make_vec(s1), make_vec(s2), make_vec(s3)], axis=0)
        reps = cluster_semantic_moments(items, vecs)

        self.assertEqual(len(reps), 3, "Two burst shots should merge into 1 while distinct scenes stay separate")
        shas = {r["sha"] for r in reps}
        self.assertIn("a2", shas, "Highest aestheticScore frame must win the burst cluster")
        self.assertNotIn("a1", shas)
        a_rep = next(r for r in reps if r["sha"] == "a2")
        self.assertEqual(a_rep["clusterSize"], 2)
        self.assertEqual(a_rep["takenAt"], "2026-05-01 10:00:00")

    def test_document_and_screenshot_filter(self) -> None:
        self.assertTrue(is_document_or_screenshot("Screenshot_2026.png", False, 0, 0.0))
        self.assertTrue(is_document_or_screenshot("IMG_001.jpg", True, 45, 0.01))
        self.assertFalse(is_document_or_screenshot("IMG_002.jpg", True, 45, 0.14), "Close portrait near a sign must be kept")
        self.assertFalse(is_document_or_screenshot("IMG_003.jpg", False, 12, 0.0))

    def test_full_scan_contact_sheet_and_editorial_pdf_pipeline(self) -> None:
        with tempfile.TemporaryDirectory(prefix="agentos_v2_test_") as td:
            root = Path(td)
            in_dir = root / "photos"
            in_dir.mkdir()
            work_dir = root / "work"
            out_dir = root / "out"

            # Create 5 varied natural-gradient synthetic photos + 1 exact duplicate + 1 screenshot
            _make_scene_image(in_dir / "photo_01.jpg", (900, 600), (130, 178, 225), (85, 130, 72), 11)
            (in_dir / "photo_01_copy.jpg").write_bytes((in_dir / "photo_01.jpg").read_bytes())
            _make_scene_image(in_dir / "photo_02.jpg", (600, 900), (235, 158, 112), (96, 74, 58), 23)
            _make_scene_image(in_dir / "photo_03.jpg", (800, 600), (102, 145, 198), (190, 165, 120), 37)
            _make_scene_image(in_dir / "photo_04.jpg", (640, 860), (168, 185, 210), (70, 108, 86), 53)
            _make_scene_image(in_dir / "photo_05.jpg", (960, 640), (218, 175, 140), (88, 110, 138), 71)
            _make_scene_image(in_dir / "Screenshot_2026_01.jpg", (800, 600), (245, 245, 245), (220, 220, 220), 99)

            scan_res = scan_and_curate(str(in_dir), str(work_dir), min_face_quality=0.0)
            self.assertTrue(scan_res["ok"], f"scan_and_curate failed: {scan_res}")
            self.assertEqual(scan_res["dropped"].get("exact_file_duplicate", 0), 1)
            self.assertGreaterEqual(scan_res["uniqueMoments"], 3)
            self.assertGreaterEqual(scan_res["dropped"].get("doc_or_screenshot", 0), 1)
            self.assertTrue(Path(scan_res["selectionTemplateJson"]).exists())
            self.assertTrue(scan_res["contactSheets"])
            self.assertTrue(Path(scan_res["contactSheets"][0]).exists())

            cands = json.loads(Path(scan_res["candidatesJson"]).read_text(encoding="utf-8"))
            self.assertNotIn("Screenshot_2026_01.jpg", {c["originalName"] for c in cands})
            cids = [int(c["cid"]) for c in cands]
            sel_path = work_dir / "selection.json"
            sel_path.write_text(
                json.dumps({
                    "S": [cids[0]],
                    "A": cids[1:],
                    "notes": {str(cids[0]): "Synthetic Hero Caption That Is Deliberately Long To Verify Zero Overflow"},
                }),
                encoding="utf-8",
            )

            if find_weasyprint_bin():
                out_print = str(out_dir / "book_print.pdf")
                out_mobile = str(out_dir / "book_mobile.pdf")
                build_res = build_from_selection(
                    candidates_json=scan_res["candidatesJson"],
                    selection_json=str(sel_path),
                    out_print_pdf=out_print,
                    out_mobile_pdf=out_mobile,
                    title="测试典藏画册",
                    style="kinfolk_linen",
                )
                self.assertTrue(build_res["ok"], f"build_from_selection failed: {build_res}")
                self.assertGreaterEqual(build_res["pages"], 2)
                self.assertTrue(Path(out_print).read_bytes().startswith(b"%PDF-"))
                self.assertTrue(Path(out_mobile).read_bytes().startswith(b"%PDF-"))

    def test_album_maker_editorial_and_pil_fallback(self) -> None:
        with tempfile.TemporaryDirectory(prefix="agentos_maker_test_") as td:
            root = Path(td)
            store = AlbumStore(root / "archive")
            photos = []
            for idx, (w, h, col) in enumerate([
                (900, 600, (190, 120, 100)),
                (600, 880, (100, 150, 180)),
                (820, 620, (130, 170, 120)),
            ], start=1):
                fp = root / f"img_{idx}.jpg"
                _make_scene_image(fp, (w, h), col, (82, 118, 86), idx * 17)
                photos.append({
                    "sha": f"sha_{idx}",
                    "fullPath": str(fp),
                    "originalName": fp.name,
                    "takenAt": f"2026-06-0{idx} 12:00:00",
                    "qualityScore": 0.6 + idx * 0.1,
                    "faceCount": 1,
                    "deviceLabel": "TestPhone",
                    "tagsZh": ["户外", "晴天"],
                })

            res_auto = build_pdf_album(store, photos, title="自动引擎相册", style="magazine", engine="auto")
            self.assertTrue(res_auto["ok"])
            self.assertEqual(res_auto["engine"], "editorial" if find_weasyprint_bin() else "pil")
            self.assertTrue((store.root / res_auto["creation"]["relFile"]).read_bytes().startswith(b"%PDF-"))

            res_pil = build_pdf_album(store, photos, title="经典PIL相册", style="spring", engine="pil")
            self.assertTrue(res_pil["ok"])
            self.assertEqual(res_pil["engine"], "pil")
            self.assertTrue((store.root / res_pil["creation"]["relFile"]).read_bytes().startswith(b"%PDF-"))

    def test_doctor_bilingual_and_single_photo_edge_case(self) -> None:
        doc = run_doctor()
        self.assertTrue(doc["ok"])
        self.assertIn("heicSupport", doc)
        if not find_weasyprint_bin():
            return
        with tempfile.TemporaryDirectory(prefix="agentos_en_edge_") as td:
            root = Path(td)
            img_path = root / "solo.jpg"
            _make_scene_image(img_path, (960, 640), (110, 160, 210), (92, 125, 76), 77)
            pdf_out = str(root / "solo_en.pdf")
            res = build_editorial_book(
                photos=[{
                    "sha": "solo1",
                    "fullPath": str(img_path),
                    "originalName": "solo.jpg",
                    "takenAt": "2026-10-18 15:30:00",
                    "tier": "S",
                    "peopleLabels": ["Kyoto", "Autumn"],
                    "curatorNote": "Golden hour walk by the river with an intentionally very long editorial caption",
                }],
                out_print_pdf=pdf_out,
                title="Autumn in Kyoto",
                style="nordic_sage",
                lang="auto",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["lang"], "en")
            self.assertEqual(res["pages"], 2)
            self.assertTrue(Path(pdf_out).read_bytes().startswith(b"%PDF-"))
            if doc.get("pdftoppm"):
                qa = render_pdf_qa_pages(pdf_out, str(root / "qa"), max_pages=2)
                self.assertTrue(qa["ok"])
                self.assertEqual(len(qa["pages"]), 2)


if __name__ == "__main__":
    unittest.main()
