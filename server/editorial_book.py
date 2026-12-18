#!/usr/bin/env python3
"""
AgentOS Album v2.0 · Collector's Magazine Editorial Photobook Engine (WeasyPrint HTML5 + CSS Paged Media)

Features:
  - 100% Zero-Crop exact mm aspect-ratio DP row & spread planner on A4 (210mm x 297mm)
  - 4 curated editorial themes: crimson_archive, kinfolk_linen, nordic_sage, sunlit_apricot
  - Native iPhone HEIC/HEIF support (pillow-heif if installed, or macOS native `sips` fallback)
  - Bilingual (auto-detects Chinese vs English from title, or explicit --lang zh|en)
  - External minimalist serif/sans captions below each plate (never stamps text boxes onto faces)
  - Zero-overflow flexbox guardrails so long captions never push photos past page margins
  - Gentle darkroom tone polish (soft shadow lift + subtle contrast/color/sharpness refinement)
  - Supports single PDF or dual Print (high-res) + Mobile (compact sharing) PDFs
"""

from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageEnhance, ImageOps

try:
    import pillow_heif  # type: ignore

    pillow_heif.register_heif_opener()
    HAS_PILLOW_HEIF = True
except Exception:
    HAS_PILLOW_HEIF = False

EDITORIAL_THEMES: dict[str, dict[str, str]] = {
    "crimson_archive": {
        "name": "岁华典藏 · 杂志赤金版",
        "name_en": "Crimson Archive Edition",
        "paper": "#FAF6F0",
        "ink": "#231B18",
        "muted": "#826F64",
        "accent": "#9A342E",
        "rule": "#E4D7C8",
        "cover_bg": "#4E1B1A",
        "cover_ink": "#F6E5C8",
        "cover_sub": "#D5B692",
        "tag_bg": "#F2E7DA",
    },
    "kinfolk_linen": {
        "name": "暖白画册 · Kinfolk 亚麻版",
        "name_en": "Kinfolk Linen Edition",
        "paper": "#FAF8F4",
        "ink": "#1F1D1A",
        "muted": "#7A7368",
        "accent": "#A67C52",
        "rule": "#E4DDD2",
        "cover_bg": "#21201E",
        "cover_ink": "#F7F3EC",
        "cover_sub": "#BFB6A7",
        "tag_bg": "#EFEAE1",
    },
    "nordic_sage": {
        "name": "北欧森境 · 极简画廊版",
        "name_en": "Nordic Sage Gallery Edition",
        "paper": "#F7F8F5",
        "ink": "#1D2622",
        "muted": "#6B7870",
        "accent": "#46755E",
        "rule": "#DCE3DC",
        "cover_bg": "#22342D",
        "cover_ink": "#EDF2EE",
        "cover_sub": "#AFC0B6",
        "tag_bg": "#E7EEE9",
    },
    "sunlit_apricot": {
        "name": "暖阳童趣 · 成长绘本版",
        "name_en": "Sunlit Apricot Monograph",
        "paper": "#FCF8F2",
        "ink": "#222733",
        "muted": "#777B86",
        "accent": "#C9753E",
        "rule": "#E9DDD0",
        "cover_bg": "#283347",
        "cover_ink": "#FDF3E6",
        "cover_sub": "#C7CEDA",
        "tag_bg": "#F5E9DC",
    },
}

LEGACY_STYLE_TO_EDITORIAL: dict[str, str] = {
    "spring": "crimson_archive",
    "magazine": "kinfolk_linen",
    "minimal": "nordic_sage",
    "polaroid": "sunlit_apricot",
}

MONTH_ABBR_EN = ["", "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def find_weasyprint_bin() -> str | None:
    """Locate the weasyprint CLI executable if installed."""
    found = shutil.which("weasyprint")
    if found:
        return found
    for candidate in ("/opt/homebrew/bin/weasyprint", "/usr/local/bin/weasyprint", "/usr/bin/weasyprint"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def resolve_editorial_style(style: str) -> str:
    key = (style or "").strip().lower()
    if key in EDITORIAL_THEMES:
        return key
    return LEGACY_STYLE_TO_EDITORIAL.get(key, "kinfolk_linen")


def resolve_lang(lang: str, title: str) -> str:
    low = (lang or "auto").strip().lower()
    if low in ("zh", "en"):
        return low
    return "zh" if CJK_RE.search(title or "") else "en"


def open_image_safe(path: str, auto_rotate: int = 0) -> Image.Image:
    """
    Open any supported image (including iPhone .HEIC/.HEIF on macOS via native `sips`
    when pillow-heif is not installed), apply EXIF transpose + non-destructive CW rotation.
    """
    ext = Path(path).suffix.lower()
    im: Image.Image | None = None
    try:
        with Image.open(path) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGB").copy()
    except Exception:
        if ext in (".heic", ".heif") and os.path.isfile("/usr/bin/sips"):
            with tempfile.TemporaryDirectory(prefix="agentos_heic_") as td:
                tmp_jpg = os.path.join(td, "converted.jpg")
                proc = subprocess.run(
                    ["/usr/bin/sips", "-s", "format", "jpeg", path, "--out", tmp_jpg],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if proc.returncode == 0 and os.path.exists(tmp_jpg):
                    with Image.open(tmp_jpg) as raw:
                        im = ImageOps.exif_transpose(raw).convert("RGB").copy()
        if im is None:
            raise

    if auto_rotate == 90:
        im = im.transpose(Image.Transpose.ROTATE_270)
    elif auto_rotate == 180:
        im = im.transpose(Image.Transpose.ROTATE_180)
    elif auto_rotate == 270:
        im = im.transpose(Image.Transpose.ROTATE_90)
    return im


def open_and_polish(
    path: str,
    auto_rotate: int,
    max_side: int,
    jpeg_quality: int,
    out_jpg: str,
    polish: bool = True,
) -> tuple[int, int]:
    """Open upright photo (EXIF + HEIC-safe + CW rotation) and apply gentle darkroom polish."""
    im = open_image_safe(path, auto_rotate=auto_rotate)
    w, h = im.size
    if max(w, h) > max_side:
        sc = max_side / float(max(w, h))
        im = im.resize((max(32, int(w * sc)), max(32, int(h * sc))), Image.Resampling.LANCZOS)
    if polish:
        gray = im.convert("L")
        hist = gray.histogram()
        total_px = max(1, im.width * im.height)
        mean_l = sum(i * c for i, c in enumerate(hist)) / total_px
        if mean_l < 98.0:
            im = ImageEnhance.Brightness(im).enhance(min(1.16, 108.0 / max(55.0, mean_l)))
        im = ImageEnhance.Contrast(im).enhance(1.05)
        im = ImageEnhance.Color(im).enhance(1.04)
        im = ImageEnhance.Sharpness(im).enhance(1.06)
    im.save(out_jpg, "JPEG", quality=jpeg_quality, optimize=True)
    return im.width, im.height


def _aspect_ratio(photo: dict[str, Any]) -> float:
    return max(0.55, min(2.1, float(photo["_w"]) / max(1.0, float(photo["_h"]))))


def _caption_html(photo: dict[str, Any]) -> str:
    d = str(photo.get("takenAt") or "")[:10].replace("-", ".").replace(":", ".")
    labels = photo.get("peopleLabels") or photo.get("tagsZh") or []
    note = str(photo.get("curatorNote") or "").strip()
    left = html.escape(d)
    right = html.escape(" · ".join(str(x) for x in labels[:3] if x))
    if note:
        right = f"{right} — {html.escape(note)}" if right else html.escape(note)
    return f'<div class="cap"><span class="cap-d">{left}</span><span class="cap-p">{right}</span></div>'


def _format_month_ribbon(ym: str, lang: str) -> str:
    parts = ym.replace(":", "-").split("-")
    if len(parts) == 2 and parts[1].isdigit():
        m_int = int(parts[1])
        if 1 <= m_int <= 12:
            if lang == "en":
                return f"{MONTH_ABBR_EN[m_int]} {parts[0]}"
            return f"{parts[0]}年{m_int}月"
    return ym


def plan_editorial_spreads(photos: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """
    Mathematically partition photos into zero-crop justified magazine rows (1..3 photos/row)
    using dynamic programming, then pack rows onto A4 pages (186mm x 248mm usable box).
    """
    content_w = 186.0
    content_h = 248.0
    gap_x = 4.2
    cap_h = 6.2
    row_gap = 5.5
    ribbon_h = 8.5

    n = len(photos)
    if n == 0:
        return []
    ars = [_aspect_ratio(p) for p in photos]
    tiers = [str(p.get("tier") or "A").upper() for p in photos]

    inf = 1e18
    dp = [inf] * (n + 1)
    prev = [-1] * (n + 1)
    dp[0] = 0.0

    for i in range(n):
        if dp[i] >= inf:
            continue
        for k in (1, 2, 3):
            j = i + k
            if j > n:
                break
            sum_ar = sum(ars[i:j])
            rh = (content_w - (k - 1) * gap_x) / sum_ar
            if (rh < 48.0 or rh > 165.0) and k > 1:
                continue
            if k == 1:
                if tiers[i] == "S" and ars[i] >= 1.15:
                    cost = 0.25
                elif ars[i] >= 1.32:
                    cost = 0.9
                else:
                    cost = 6.0
            elif k == 2:
                cost = ((rh - 98.0) / 28.0) ** 2
                if rh > 132.0:
                    cost += 2.8
            else:
                cost = ((rh - 76.0) / 24.0) ** 2 + 0.15
                if rh < 55.0:
                    cost += 3.0
            months = {str(p.get("takenAt") or "")[:7] for p in photos[i:j]}
            if len(months) > 1:
                cost += 0.35
            if dp[i] + cost < dp[j]:
                dp[j] = dp[i] + cost
                prev[j] = i

    spans: list[tuple[int, int]] = []
    cur = n
    while cur > 0:
        p = prev[cur]
        if p < 0:
            p = max(0, cur - 2)
        spans.append((p, cur))
        cur = p
    spans.reverse()

    rows: list[dict[str, Any]] = []
    last_ym = ""
    for a, b in spans:
        batch = photos[a:b]
        b_ars = ars[a:b]
        k = len(batch)
        rh = (content_w - (k - 1) * gap_x) / sum(b_ars)
        rh = min(145.0, max(52.0, rh))
        ym = str(batch[0].get("takenAt") or "")[:7]
        show_rib = bool(ym and ym != last_ym)
        if ym:
            last_ym = ym
        rows.append({
            "photos": batch,
            "ars": b_ars,
            "rh": rh,
            "ym": ym,
            "show_rib": show_rib,
        })

    pages: list[list[dict[str, Any]]] = []
    cur_p: list[dict[str, Any]] = []
    cur_h = 0.0
    for r in rows:
        extra = (ribbon_h + 2.5) if r["show_rib"] else 0.0
        need = r["rh"] + cap_h + extra + (row_gap if cur_p else 0.0)
        if cur_p and cur_h + need > content_h * 1.18:
            pages.append(cur_p)
            cur_p = [r]
            cur_h = r["rh"] + cap_h + extra
        elif cur_p and cur_h + need > content_h * 1.03 and cur_h >= content_h * 0.84:
            pages.append(cur_p)
            cur_p = [r]
            cur_h = r["rh"] + cap_h + extra
        else:
            cur_p.append(r)
            cur_h += need
    if cur_p:
        pages.append(cur_p)

    if len(pages) >= 2 and len(pages[-1]) == 1 and len(pages[-2]) >= 3:
        pages[-1].insert(0, pages[-2].pop())

    return pages


def _render_single_pdf(
    ordered: list[dict[str, Any]],
    out_pdf: str,
    title: str,
    subtitle: str,
    epigraph: str,
    edition_tag: str,
    theme: dict[str, str],
    lang: str,
    date_span: str,
    max_side: int,
    jpeg_quality: int,
    polish: bool,
    weasyprint_bin: str,
) -> tuple[int, float]:
    with tempfile.TemporaryDirectory(prefix="agentos_editorial_") as td:
        img_dir = Path(td) / "imgs"
        img_dir.mkdir()
        prepped: list[dict[str, Any]] = []
        for idx, p in enumerate(ordered):
            src_path = p.get("fullPath") or p.get("path") or ""
            if not src_path or not os.path.exists(src_path):
                continue
            dst = str(img_dir / f"p_{idx:04d}.jpg")
            w, h = open_and_polish(
                src_path,
                int(p.get("autoRotate") or 0),
                max_side,
                jpeg_quality,
                dst,
                polish=polish,
            )
            cp = dict(p)
            cp["_img"] = f"file://{dst}"
            cp["_w"] = w
            cp["_h"] = h
            cp.setdefault("sha", f"idx_{idx}")
            prepped.append(cp)

        if not prepped:
            raise ValueError("No readable images available for editorial rendering")

        s_pool = [p for p in prepped if str(p.get("tier") or "").upper() == "S"] or prepped
        cover_hero = max(
            s_pool,
            key=lambda p: (
                1 if str(p.get("tier") or "").upper() == "S" else 0,
                float(p.get("aestheticScore") or p.get("qualityScore") or 0.0)
                + (0.4 if 0.72 <= _aspect_ratio(p) <= 1.55 else 0.0),
            ),
        )
        cover_pair = [cover_hero]
        if _aspect_ratio(cover_hero) < 0.88 and len(prepped) >= 2:
            others = [
                p for p in s_pool
                if p["sha"] != cover_hero["sha"]
                and str(p.get("takenAt") or "")[:10] != str(cover_hero.get("takenAt") or "")[:10]
            ] or [p for p in prepped if p["sha"] != cover_hero["sha"]]
            if others:
                p2 = max(
                    others,
                    key=lambda p: (
                        1 if _aspect_ratio(p) < 1.0 else 0,
                        float(p.get("aestheticScore") or p.get("qualityScore") or 0.0),
                    ),
                )
                if _aspect_ratio(p2) < 1.05:
                    cover_pair.append(p2)

        pages_plan = plan_editorial_spreads(prepped)
        total_inner = len(pages_plan)

        content_w = 186.0
        content_h = 248.0
        gap_x = 4.2
        cap_h = 6.2
        row_gap = 5.5
        ribbon_h = 8.5

        if len(cover_pair) == 2:
            s_ar = _aspect_ratio(cover_pair[0]) + _aspect_ratio(cover_pair[1])
            ch = min(158.0, (182.0 - 4.5) / s_ar)
            w1, w2 = ch * _aspect_ratio(cover_pair[0]), ch * _aspect_ratio(cover_pair[1])
            cover_media = (
                '<div class="cover-duo" style="gap:4.5mm">'
                f'<img src="{cover_pair[0]["_img"]}" style="width:{w1:.2f}mm;height:{ch:.2f}mm" />'
                f'<img src="{cover_pair[1]["_img"]}" style="width:{w2:.2f}mm;height:{ch:.2f}mm" />'
                "</div>"
            )
        else:
            hero_ar = _aspect_ratio(cover_hero)
            cw = min(182.0, 158.0 * hero_ar)
            ch = cw / hero_ar
            cover_media = (
                '<div class="cover-solo">'
                f'<img src="{cover_hero["_img"]}" style="width:{cw:.2f}mm;height:{ch:.2f}mm" />'
                "</div>"
            )

        footer_theme_label = theme["name_en"] if lang == "en" else theme["name"]
        html_lang = "en" if lang == "en" else "zh-CN"

        cover_html = f"""
        <section class="page cover-page">
          <div class="cover-top">
            <span class="cover-ed">{html.escape(edition_tag)}</span>
            <span class="cover-ed">{html.escape(date_span)}</span>
          </div>
          <div class="cover-stage">{cover_media}</div>
          <div class="cover-meta">
            <h1 class="cover-title">{html.escape(title)}</h1>
            <div class="cover-rule"></div>
            <p class="cover-sub">{html.escape(subtitle)}</p>
            <p class="cover-epi">{html.escape(epigraph)}</p>
          </div>
          <div class="cover-foot">
            <span>AGENTOS ALBUM · CURATED PHOTOBOOK</span>
            <span>{len(prepped)} CURATED PLATES · ZERO CROP</span>
          </div>
        </section>
        """

        inner_html_parts: list[str] = []
        for pidx, prows in enumerate(pages_plan, 1):
            p_dates = [
                str(p.get("takenAt") or "")[:10].replace("-", ".").replace(":", ".")
                for r in prows
                for p in r["photos"]
                if p.get("takenAt")
            ]
            p_span = (
                f"{p_dates[0]} — {p_dates[-1]}"
                if len(p_dates) >= 2 and p_dates[0] != p_dates[-1]
                else (p_dates[0] if p_dates else "")
            )

            overhead = 0.0
            sum_rh = 0.0
            for ri, r in enumerate(prows):
                overhead += cap_h
                if r["show_rib"]:
                    overhead += ribbon_h + 2.5
                if ri > 0:
                    overhead += row_gap
                sum_rh += r["rh"]

            avail = content_h - overhead
            scale_h = min(1.0, avail / max(1.0, sum_rh))
            used_h = sum_rh * scale_h + overhead
            slack = max(0.0, content_h - used_h)
            extra_row_gap = (slack / max(1, len(prows) - 1)) if (len(prows) > 1 and slack < 28.0) else 0.0
            top_pad = (slack * 0.25) if (extra_row_gap == 0.0 and pidx == total_inner and slack < 60.0) else 0.0

            rows_html: list[str] = []
            for ri, r in enumerate(prows):
                if r["show_rib"] and r["ym"]:
                    m_lbl = _format_month_ribbon(r["ym"], lang)
                    rows_html.append(f'<div class="month-rib"><span>{html.escape(m_lbl)}</span><i class="rib-line"></i></div>')
                rh = r["rh"] * scale_h
                batch = r["photos"]
                b_ars = r["ars"]
                ws = [rh * a for a in b_ars]
                tot_w = sum(ws) + (len(batch) - 1) * gap_x
                if abs(tot_w - content_w) <= 1.2 and len(ws) >= 1:
                    ws[-1] += content_w - tot_w
                cards: list[str] = []
                for p, iw in zip(batch, ws):
                    cards.append(
                        f'<figure class="plate" style="width:{iw:.2f}mm;max-width:{iw:.2f}mm">'
                        f'<img src="{p["_img"]}" style="width:{iw:.2f}mm;height:{rh:.2f}mm" />'
                        f"{_caption_html(p)}"
                        "</figure>"
                    )
                mb = (row_gap + extra_row_gap) if ri < len(prows) - 1 else 0.0
                rows_html.append(f'<div class="row" style="gap:{gap_x:.2f}mm;margin-bottom:{mb:.2f}mm">{"".join(cards)}</div>')

            inner_html_parts.append(f"""
            <section class="page inner-page">
              <header class="p-hdr">
                <span class="p-title">{html.escape(title)}</span>
                <span class="p-span">{html.escape(p_span)}</span>
              </header>
              <div class="p-body" style="padding-top:{top_pad:.2f}mm">
                {"".join(rows_html)}
              </div>
              <footer class="p-ftr">
                <span>{html.escape(footer_theme_label)}</span>
                <span class="p-num">{pidx:02d} / {total_inner:02d}</span>
              </footer>
            </section>
            """)

        doc = f"""<!doctype html>
<html lang="{html_lang}"><head><meta charset="utf-8" />
<style>
  @page {{
    size: 210mm 297mm;
    margin: 0;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: "Hiragino Sans GB", "Noto Sans CJK SC", "STHeiti", -apple-system, sans-serif;
    background: {theme['paper']};
    color: {theme['ink']};
    -webkit-print-color-adjust: exact;
  }}
  .page {{
    width: 210mm;
    height: 297mm;
    position: relative;
    overflow: hidden;
    page-break-after: always;
    break-after: page;
  }}
  .page:last-child {{
    page-break-after: auto;
    break-after: auto;
  }}
  .cover-page {{
    background: {theme['cover_bg']};
    color: {theme['cover_ink']};
    padding: 14mm 14mm 12mm 14mm;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .cover-top {{
    display: flex;
    justify-content: space-between;
    font-size: 8.5pt;
    letter-spacing: 0.14em;
    color: {theme['cover_sub']};
    border-bottom: 0.35pt solid rgba(255,255,255,0.18);
    padding-bottom: 3.5mm;
  }}
  .cover-stage {{
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 8mm 0;
  }}
  .cover-solo img, .cover-duo img {{
    display: block;
    border: 0.6pt solid rgba(255,255,255,0.28);
    box-shadow: 0 5mm 14mm rgba(0,0,0,0.34);
  }}
  .cover-duo {{
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .cover-meta {{ padding: 2mm 0 4mm 0; }}
  .cover-title {{
    font-family: "Songti SC", "STSong", "Noto Serif CJK SC", "Hiragino Mincho ProN", Georgia, serif;
    font-size: 27pt;
    font-weight: 600;
    letter-spacing: 0.06em;
    line-height: 1.25;
    color: {theme['cover_ink']};
  }}
  .cover-rule {{
    width: 26mm;
    height: 0.9mm;
    background: {theme['accent']};
    margin: 4.5mm 0 4.5mm 0;
  }}
  .cover-sub {{
    font-size: 11.5pt;
    color: {theme['cover_ink']};
    opacity: 0.92;
    margin-bottom: 2.2mm;
    letter-spacing: 0.04em;
  }}
  .cover-epi {{
    font-family: "Songti SC", "STSong", "Noto Serif CJK SC", Georgia, serif;
    font-size: 9.8pt;
    color: {theme['cover_sub']};
    letter-spacing: 0.04em;
  }}
  .cover-foot {{
    display: flex;
    justify-content: space-between;
    font-size: 7.5pt;
    letter-spacing: 0.12em;
    color: {theme['cover_sub']};
    opacity: 0.78;
    border-top: 0.35pt solid rgba(255,255,255,0.18);
    padding-top: 3.5mm;
  }}
  .inner-page {{
    background: {theme['paper']};
    padding: 11mm 12mm 9mm 12mm;
    display: flex;
    flex-direction: column;
  }}
  .p-hdr {{
    height: 8.5mm;
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    border-bottom: 0.45pt solid {theme['rule']};
    margin-bottom: 4.5mm;
  }}
  .p-title {{
    font-family: "Songti SC", "STSong", "Noto Serif CJK SC", Georgia, serif;
    font-size: 10.2pt;
    font-weight: 600;
    letter-spacing: 0.06em;
    color: {theme['ink']};
  }}
  .p-span {{
    font-size: 8.2pt;
    letter-spacing: 0.08em;
    color: {theme['muted']};
  }}
  .p-body {{
    flex: 1;
    display: flex;
    flex-direction: column;
  }}
  .month-rib {{
    height: 7.5mm;
    display: flex;
    align-items: center;
    gap: 3.5mm;
    margin-bottom: 2.5mm;
  }}
  .month-rib span {{
    font-family: "Songti SC", "STSong", "Noto Serif CJK SC", Georgia, serif;
    font-size: 9.5pt;
    font-weight: 600;
    letter-spacing: 0.08em;
    color: {theme['accent']};
    background: {theme['tag_bg']};
    padding: 0.8mm 3.2mm;
    border-radius: 1.2mm;
  }}
  .month-rib .rib-line {{
    flex: 1;
    height: 0.4pt;
    background: {theme['rule']};
    display: block;
  }}
  .row {{
    width: 100%;
    display: flex;
    justify-content: center;
    align-items: flex-start;
    overflow: hidden;
  }}
  .plate {{
    display: flex;
    flex-direction: column;
    flex: 0 0 auto;
    min-width: 0;
    overflow: hidden;
  }}
  .plate img {{
    display: block;
    border: 0.35pt solid rgba(30, 26, 22, 0.10);
    box-shadow: 0 1.2mm 3.2mm rgba(26, 22, 18, 0.08);
  }}
  .cap {{
    width: 100%;
    height: 5.5mm;
    margin-top: 1.2mm;
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    font-size: 7.4pt;
    color: {theme['muted']};
    overflow: hidden;
    white-space: nowrap;
  }}
  .cap-d {{
    flex: 0 0 auto;
    font-variant-numeric: tabular-nums;
    letter-spacing: 0.04em;
    color: {theme['accent']};
    margin-right: 2mm;
  }}
  .cap-p {{
    flex: 1 1 auto;
    min-width: 0;
    text-align: right;
    color: {theme['muted']};
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .p-ftr {{
    height: 7mm;
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    border-top: 0.35pt solid {theme['rule']};
    margin-top: 3mm;
    padding-top: 1.8mm;
    font-size: 7.4pt;
    letter-spacing: 0.08em;
    color: {theme['muted']};
  }}
  .p-num {{
    font-variant-numeric: tabular-nums;
    color: {theme['ink']};
  }}
</style>
</head><body>
{cover_html}
{"".join(inner_html_parts)}
</body></html>"""

        html_path = os.path.join(td, "book.html")
        Path(html_path).write_text(doc, encoding="utf-8")
        out_dir = os.path.dirname(os.path.abspath(out_pdf))
        os.makedirs(out_dir, exist_ok=True)
        tmp_pdf = out_pdf + ".tmp.pdf"
        proc = subprocess.run([weasyprint_bin, html_path, tmp_pdf], capture_output=True, text=True, timeout=180)
        if proc.returncode != 0 or not os.path.exists(tmp_pdf):
            raise RuntimeError(f"WeasyPrint error: {(proc.stderr or '')[-400:]}")
        os.replace(tmp_pdf, out_pdf)
        return 1 + total_inner, os.path.getsize(out_pdf) / (1024 * 1024)


def build_editorial_book(
    photos: list[dict[str, Any]],
    out_print_pdf: str,
    out_mobile_pdf: str | None = None,
    title: str = "家庭典藏画册",
    subtitle: str = "",
    epigraph: str = "",
    edition_tag: str = "CURATED EDITION",
    style: str = "kinfolk_linen",
    lang: str = "auto",
    polish: bool = True,
    print_max_side: int = 1700,
    print_quality: int = 88,
    mobile_max_side: int = 1050,
    mobile_quality: int = 76,
) -> dict[str, Any]:
    """Render one (print) or two (print + mobile) A4 collector's magazine PDFs via WeasyPrint."""
    if not photos:
        return {"ok": False, "error": "empty photo list"}
    weasy_bin = find_weasyprint_bin()
    if not weasy_bin:
        return {"ok": False, "error": "weasyprint CLI not found (install via `brew install weasyprint`)"}

    theme_key = resolve_editorial_style(style)
    theme = EDITORIAL_THEMES[theme_key]
    resolved_lang = resolve_lang(lang, title)

    ordered = sorted(
        photos,
        key=lambda p: (str(p.get("takenAt") or "9999"), str(p.get("originalName") or p.get("fullPath") or "")),
    )
    dates = [str(p.get("takenAt") or "")[:10].replace("-", ".").replace(":", ".") for p in ordered if p.get("takenAt")]
    date_span = (
        f"{dates[0]} — {dates[-1]}"
        if len(dates) >= 2 and dates[0] != dates[-1]
        else (dates[0] if dates else "ARCHIVE")
    )

    if resolved_lang == "en":
        final_sub = subtitle or f"{len(ordered)} Curated Plates · {date_span}"
        final_epi = epigraph or "Moments pass quickly; the frames we keep stay warm forever."
    else:
        final_sub = subtitle or f"共精选 {len(ordered)} 张典藏画幅 · {date_span}"
        final_epi = epigraph or "时间会流逝，但被珍藏的瞬间永远发光。"

    p_pages, p_mb = _render_single_pdf(
        ordered=ordered,
        out_pdf=out_print_pdf,
        title=title,
        subtitle=final_sub,
        epigraph=final_epi,
        edition_tag=edition_tag,
        theme=theme,
        lang=resolved_lang,
        date_span=date_span,
        max_side=print_max_side,
        jpeg_quality=print_quality,
        polish=polish,
        weasyprint_bin=weasy_bin,
    )

    result: dict[str, Any] = {
        "ok": True,
        "title": title,
        "lang": resolved_lang,
        "style": theme_key,
        "themeName": theme["name_en"] if resolved_lang == "en" else theme["name"],
        "photoCount": len(ordered),
        "pages": p_pages,
        "dateSpan": date_span,
        "printPdf": out_print_pdf,
        "printMb": round(p_mb, 2),
    }

    if out_mobile_pdf:
        _, m_mb = _render_single_pdf(
            ordered=ordered,
            out_pdf=out_mobile_pdf,
            title=title,
            subtitle=final_sub,
            epigraph=final_epi,
            edition_tag=edition_tag,
            theme=theme,
            lang=resolved_lang,
            date_span=date_span,
            max_side=mobile_max_side,
            jpeg_quality=mobile_quality,
            polish=polish,
            weasyprint_bin=weasy_bin,
        )
        result["mobilePdf"] = out_mobile_pdf
        result["mobileMb"] = round(m_mb, 2)

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="AgentOS Editorial Photobook Engine (WeasyPrint)")
    parser.add_argument("--input", required=True, help="JSON list of photo objects (fullPath, takenAt, tier, peopleLabels, autoRotate, curatorNote)")
    parser.add_argument("--out-print", required=True, help="Output path for print-quality A4 PDF")
    parser.add_argument("--out-mobile", default="", help="Optional output path for compact mobile PDF")
    parser.add_argument("--title", default="家庭典藏画册", help="Photobook cover title")
    parser.add_argument("--subtitle", default="", help="Optional cover subtitle")
    parser.add_argument("--epigraph", default="", help="Optional cover epigraph")
    parser.add_argument("--edition", default="CURATED EDITION", help="Cover header tag")
    parser.add_argument("--style", default="kinfolk_linen", choices=sorted(list(EDITORIAL_THEMES.keys()) + list(LEGACY_STYLE_TO_EDITORIAL.keys())))
    parser.add_argument("--lang", default="auto", choices=["auto", "zh", "en"], help="Typography & ribbon language")
    parser.add_argument("--no-polish", action="store_true", help="Disable gentle darkroom tone polish")
    args = parser.parse_args()

    photos = json.loads(Path(args.input).read_text(encoding="utf-8"))
    res = build_editorial_book(
        photos=photos,
        out_print_pdf=args.out_print,
        out_mobile_pdf=args.out_mobile or None,
        title=args.title,
        subtitle=args.subtitle,
        epigraph=args.epigraph,
        edition_tag=args.edition,
        style=args.style,
        lang=args.lang,
        polish=not args.no_polish,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not res.get("ok"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
