#!/usr/bin/env python3
"""
AgentOS相册 · 开源本地相册制作引擎（零云端费用，全部在 Mac 本地高速渲染）
支持 4 种成品：
  1. A4 打印级精美 PDF 相册（春节红金 / 暖白杂志 / 拍立得 / 极简画廊）
  2. 高清九宫格 / 四宫格朋友圈拼图 PNG
  3. 1080p 流畅转场回忆短视频 MP4（ffmpeg H.264 yuv420p，微信直发）
  4. 单文件离线互动 HTML 翻页相册
"""

from __future__ import annotations

import base64
import html
import io
import os
import subprocess
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from editorial_book import EDITORIAL_THEMES, build_editorial_book, find_weasyprint_bin, resolve_editorial_style
from photo_store import AlbumStore, sanitize_filename

CST = timezone(timedelta(hours=8))
FFMPEG_BIN = "/opt/homebrew/bin/ffmpeg"

THEMES: dict[str, dict[str, Any]] = {
    "spring": {
        "name": "新春团圆红金风",
        "bg": (252, 245, 238),
        "cover_bg": (146, 26, 28),
        "cover_ink": (253, 232, 184),
        "cover_sub": (244, 206, 154),
        "ink": (46, 24, 22),
        "muted": (124, 88, 76),
        "accent": (196, 48, 43),
        "frame_bg": (255, 252, 248),
        "frame_border": (232, 205, 175),
    },
    "magazine": {
        "name": "暖白杂志画册风",
        "bg": (250, 248, 244),
        "cover_bg": (250, 248, 244),
        "cover_ink": (26, 32, 44),
        "cover_sub": (102, 112, 128),
        "ink": (26, 32, 44),
        "muted": (108, 117, 132),
        "accent": (182, 130, 82),
        "frame_bg": (255, 255, 255),
        "frame_border": (230, 224, 214),
    },
    "polaroid": {
        "name": "拍立得时光风",
        "bg": (244, 241, 236),
        "cover_bg": (34, 42, 54),
        "cover_ink": (250, 248, 244),
        "cover_sub": (196, 205, 218),
        "ink": (34, 40, 50),
        "muted": (110, 118, 130),
        "accent": (214, 118, 76),
        "frame_bg": (255, 255, 255),
        "frame_border": (222, 218, 212),
    },
    "minimal": {
        "name": "极简美术馆风",
        "bg": (255, 255, 255),
        "cover_bg": (248, 249, 250),
        "cover_ink": (17, 24, 39),
        "cover_sub": (107, 114, 128),
        "ink": (17, 24, 39),
        "muted": (107, 114, 128),
        "accent": (37, 99, 235),
        "frame_bg": (255, 255, 255),
        "frame_border": (229, 231, 235),
    },
}


def load_cn_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def fit_cover(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    im = ImageOps.exif_transpose(img).convert("RGB")
    return ImageOps.fit(im, (target_w, target_h), method=Image.Resampling.LANCZOS)


def fit_contain_canvas(img: Image.Image, target_w: int, target_h: int, bg_color: tuple[int, int, int]) -> Image.Image:
    im = ImageOps.exif_transpose(img).convert("RGB")
    im.thumbnail((target_w, target_h), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (target_w, target_h), bg_color)
    ox = (target_w - im.width) // 2
    oy = (target_h - im.height) // 2
    canvas.paste(im, (ox, oy))
    return canvas


def _pick_hero(photos: list[dict[str, Any]]) -> dict[str, Any]:
    return max(photos, key=lambda p: (float(p.get("qualityScore") or 0.5), int(p.get("faceCount") or 0)))


def build_pdf_album(
    store: AlbumStore,
    photos: list[dict[str, Any]],
    title: str = "家庭团圆记忆相册",
    subtitle: str = "",
    style: str = "spring",
    engine: str = "auto",
) -> dict[str, Any]:
    if not photos:
        return {"ok": False, "error": "没有找到符合条件的照片，请先在「相册同步」页把手机照片同步到电脑"}

    ordered = sorted(photos, key=lambda p: str(p.get("takenAt") or ""))[:60]
    stamp = datetime.now(CST).strftime("%Y%m%d_%H%M%S")
    safe_title = sanitize_filename(title, "家庭相册")[:28]
    pdf_path = store.pdf_dir / f"{safe_title}_{stamp}.pdf"

    # v2.0 Upgrade: Prefer WeasyPrint zero-crop editorial magazine engine when available
    if engine in ("auto", "editorial") and find_weasyprint_bin():
        try:
            ed_style = resolve_editorial_style(style)
            ed_photos: list[dict[str, Any]] = []
            best_sha = _pick_hero(ordered).get("sha")
            for p in ordered:
                cp = dict(p)
                if p.get("sha") == best_sha or float(p.get("qualityScore") or 0.0) >= 0.72:
                    cp.setdefault("tier", "S")
                else:
                    cp.setdefault("tier", "A")
                if not cp.get("peopleLabels"):
                    tags = cp.get("tagsZh") or []
                    dev = str(cp.get("deviceLabel") or "").strip()
                    cp["peopleLabels"] = tags[:2] or ([dev] if dev else [])
                ed_photos.append(cp)

            ed_res = build_editorial_book(
                photos=ed_photos,
                out_print_pdf=str(pdf_path),
                out_mobile_pdf=None,
                title=title,
                subtitle=subtitle,
                style=ed_style,
            )
            if ed_res.get("ok") and pdf_path.exists():
                ed_theme_name = EDITORIAL_THEMES[ed_style]["name"]
                creation = store.record_creation(
                    creation_id=f"pdf_{uuid.uuid4().hex[:10]}",
                    kind="pdf",
                    title=title,
                    style=ed_theme_name,
                    file_path=pdf_path,
                    photo_count=len(ordered),
                    summary=f"A4 零裁剪杂志画册 PDF（共 {ed_res['pages']} 页，收录 {len(ordered)} 张照片，{ed_theme_name}）",
                )
                return {"ok": True, "creation": creation, "engine": "editorial"}
        except Exception:
            if engine == "editorial":
                raise

    legacy_map = {
        "crimson_archive": "spring",
        "kinfolk_linen": "magazine",
        "nordic_sage": "minimal",
        "sunlit_apricot": "polaroid",
    }
    theme = THEMES.get(legacy_map.get(style, style), THEMES["spring"])
    hero_item = _pick_hero(ordered)

    W, H = 1240, 1754  # A4 @ 150 DPI
    font_h1 = load_cn_font(56)
    font_h2 = load_cn_font(28)
    font_meta = load_cn_font(22)
    font_cap = load_cn_font(19)

    pages: list[Image.Image] = []

    # 1. Cover Page
    cover = Image.new("RGB", (W, H), theme["cover_bg"])
    draw = ImageDraw.Draw(cover)
    draw.rectangle([54, 54, W - 54, H - 54], outline=theme["cover_sub"], width=3)

    try:
        with Image.open(hero_item["fullPath"]) as im:
            hero = fit_cover(im, W - 200, 920)
        draw.rectangle([92, 132, W - 92, 1068], fill=(255, 255, 255))
        cover.paste(hero, (100, 140))
    except Exception:
        pass

    dates = [str(p.get("takenAt") or "")[:10] for p in ordered if p.get("takenAt")]
    date_span = f"{dates[0]} 至 {dates[-1]}" if len(dates) >= 2 else (dates[0] if dates else datetime.now(CST).strftime("%Y-%m-%d"))
    devices_used = sorted({str(p.get("deviceLabel") or "") for p in ordered if p.get("deviceLabel")})
    auto_sub = subtitle or f"共精选 {len(ordered)} 张照片 · {date_span}"
    dev_line = "照片来源：" + " / ".join(devices_used[:6]) if devices_used else "AgentOS 本地家庭影像馆"

    draw.text((100, 1125), title[:22], fill=theme["cover_ink"], font=font_h1)
    draw.rectangle([100, 1212, 300, 1218], fill=theme["cover_sub"])
    draw.text((100, 1248), auto_sub[:46], fill=theme["cover_sub"], font=font_h2)
    draw.text((100, 1304), dev_line[:52], fill=theme["cover_sub"], font=font_meta)
    draw.text((100, 1600), f"AgentOS相册 AI 制作 · {theme['name']} · Mac 本地永久珍藏", fill=theme["cover_sub"], font=font_meta)
    pages.append(cover)

    # 2. Interior Pages (4 photos per page)
    margin_x = 76
    margin_top = 118
    gap_x = 40
    gap_y = 80
    cell_w = (W - margin_x * 2 - gap_x) // 2
    cell_h = 640
    total_inner = (len(ordered) + 3) // 4

    for idx in range(0, len(ordered), 4):
        batch = ordered[idx : idx + 4]
        page = Image.new("RGB", (W, H), theme["bg"])
        pdraw = ImageDraw.Draw(page)
        pdraw.text((margin_x, 46), title[:26], fill=theme["muted"], font=font_meta)
        pdraw.text((W - margin_x - 110, 46), f"{idx // 4 + 1} / {total_inner}", fill=theme["muted"], font=font_meta)
        pdraw.line([margin_x, 86, W - margin_x, 86], fill=theme["frame_border"], width=2)

        for slot, item in enumerate(batch):
            r = slot // 2
            c = slot % 2
            x = margin_x + c * (cell_w + gap_x)
            y = margin_top + r * (cell_h + gap_y)
            extra_bottom = 56 if style == "polaroid" else 46

            pdraw.rectangle(
                [x - 10, y - 10, x + cell_w + 10, y + cell_h + extra_bottom],
                fill=theme["frame_bg"],
                outline=theme["frame_border"],
                width=2,
            )
            try:
                with Image.open(item["fullPath"]) as im:
                    thumb = fit_cover(im, cell_w, cell_h)
                page.paste(thumb, (x, y))
            except Exception:
                pdraw.rectangle([x, y, x + cell_w, y + cell_h], fill=(230, 230, 230))

            tags = item.get("tagsZh") or []
            tag_str = " · ".join(tags[:2])
            cap = f"{str(item.get('takenAt') or '')[:16]}  [{item.get('deviceLabel', '手机')}]"
            if tag_str:
                cap += f"  {tag_str}"
            pdraw.text((x + 4, y + cell_h + 12), cap[:44], fill=theme["muted"], font=font_cap)

        pages.append(page)

    tmp_path = pdf_path.with_suffix(".tmp.pdf")
    pages[0].save(str(tmp_path), "PDF", resolution=150.0, save_all=True, append_images=pages[1:])
    tmp_path.replace(pdf_path)

    creation = store.record_creation(
        creation_id=f"pdf_{uuid.uuid4().hex[:10]}",
        kind="pdf",
        title=title,
        style=theme["name"],
        file_path=pdf_path,
        photo_count=len(ordered),
        summary=f"A4 打印级 PDF 相册（共 {len(pages)} 页，收录 {len(ordered)} 张照片，{theme['name']}）",
    )
    return {"ok": True, "creation": creation, "engine": "pil"}


def build_collage(
    store: AlbumStore,
    photos: list[dict[str, Any]],
    title: str = "家庭精选九宫格",
    style: str = "spring",
    grid: int = 3,
) -> dict[str, Any]:
    if not photos:
        return {"ok": False, "error": "暂无照片可制作拼图，请先同步手机照片"}

    theme = THEMES.get(style, THEMES["spring"])
    grid_n = 2 if (grid == 2 or len(photos) < 6) else 3
    need = grid_n * grid_n
    picked = sorted(photos, key=lambda p: (float(p.get("qualityScore") or 0.5), str(p.get("takenAt") or "")), reverse=True)[:need]

    W = 1620
    header_h = 220
    footer_h = 120
    pad = 54
    gap = 24
    cell = (W - pad * 2 - gap * (grid_n - 1)) // grid_n
    H = header_h + grid_n * cell + (grid_n - 1) * gap + footer_h

    canvas = Image.new("RGB", (W, H), theme["bg"])
    draw = ImageDraw.Draw(canvas)
    font_h1 = load_cn_font(54)
    font_sub = load_cn_font(26)

    if style == "spring":
        draw.rectangle([0, 0, W, header_h - 18], fill=theme["cover_bg"])
        draw.text((pad, 52), title[:20], fill=theme["cover_ink"], font=font_h1)
        draw.text((pad, 130), f"精选 {len(picked)} 张家庭瞬间 · AgentOS相册 AI 排版", fill=theme["cover_sub"], font=font_sub)
    else:
        draw.text((pad, 54), title[:20], fill=theme["ink"], font=font_h1)
        draw.text((pad, 132), f"精选 {len(picked)} 张家庭瞬间 · AgentOS相册 AI 排版", fill=theme["muted"], font=font_sub)
        draw.rectangle([pad, 184, pad + 180, 190], fill=theme["accent"])

    for idx in range(need):
        r = idx // grid_n
        c = idx % grid_n
        x = pad + c * (cell + gap)
        y = header_h + r * (cell + gap)
        item = picked[idx % len(picked)]
        draw.rectangle([x - 6, y - 6, x + cell + 6, y + cell + 6], fill=theme["frame_bg"], outline=theme["frame_border"], width=2)
        try:
            with Image.open(item["fullPath"]) as im:
                tile = fit_cover(im, cell, cell)
            canvas.paste(tile, (x, y))
        except Exception:
            draw.rectangle([x, y, x + cell, y + cell], fill=(228, 228, 228))

    today_str = datetime.now(CST).strftime("%Y.%m.%d")
    draw.text((pad, H - 72), f"AgentOS 家庭影像馆 · {today_str} · {theme['name']}", fill=theme["muted"], font=font_sub)

    stamp = datetime.now(CST).strftime("%Y%m%d_%H%M%S")
    safe_title = sanitize_filename(title, "家庭拼图")[:28]
    out_path = store.collage_dir / f"{safe_title}_{stamp}.png"
    tmp_path = out_path.with_suffix(".tmp.png")
    canvas.save(tmp_path, "PNG", optimize=True)
    tmp_path.replace(out_path)

    creation = store.record_creation(
        creation_id=f"col_{uuid.uuid4().hex[:10]}",
        kind="image",
        title=title,
        style=f"{grid_n}x{grid_n} · {theme['name']}",
        file_path=out_path,
        photo_count=len(picked),
        summary=f"高清 {grid_n}×{grid_n} 拼图海报（{W}×{H} PNG，适合直发微信朋友圈与家庭群）",
    )
    return {"ok": True, "creation": creation}


def build_video_album(
    store: AlbumStore,
    photos: list[dict[str, Any]],
    title: str = "家庭时光回忆视频",
    style: str = "spring",
    seconds_per_photo: float = 2.4,
) -> dict[str, Any]:
    if not photos:
        return {"ok": False, "error": "暂无照片可制作回忆视频，请先同步手机照片"}
    if not os.path.exists(FFMPEG_BIN):
        return {"ok": False, "error": "本机未找到 ffmpeg，请先安装 ffmpeg"}

    theme = THEMES.get(style, THEMES["spring"])
    picked = sorted(photos, key=lambda p: str(p.get("takenAt") or ""))[:24]
    W, H = 1080, 1920  # Vertical 9:16 perfect for WeChat / Phone viewing
    font_h1 = load_cn_font(62)
    font_sub = load_cn_font(30)
    font_cap = load_cn_font(26)

    with tempfile.TemporaryDirectory(prefix="agentos_vid_") as td:
        tdir = Path(td)
        frames: list[Path] = []

        # Frame 0: Opening Title Card
        cover = Image.new("RGB", (W, H), theme["cover_bg"])
        cdraw = ImageDraw.Draw(cover)
        cdraw.rectangle([48, 48, W - 48, H - 48], outline=theme["cover_sub"], width=3)
        try:
            hero = _pick_hero(picked)
            with Image.open(hero["fullPath"]) as im:
                pic = fit_cover(im, W - 160, 1020)
            cover.paste(pic, (80, 160))
        except Exception:
            pass
        cdraw.text((88, 1280), title[:14], fill=theme["cover_ink"], font=font_h1)
        cdraw.rectangle([88, 1380, 320, 1388], fill=theme["cover_sub"])
        cdraw.text((88, 1420), f"共收录 {len(picked)} 张家庭珍藏照片", fill=theme["cover_sub"], font=font_sub)
        cdraw.text((88, 1740), "AgentOS相册 AI 制作 · 家庭回忆录", fill=theme["cover_sub"], font=font_cap)
        f0 = tdir / "frame_000.jpg"
        cover.save(f0, "JPEG", quality=92)
        frames.append(f0)

        for idx, item in enumerate(picked, start=1):
            slide = Image.new("RGB", (W, H), theme["bg"])
            sdraw = ImageDraw.Draw(slide)
            sdraw.text((64, 72), title[:18], fill=theme["muted"], font=font_cap)
            sdraw.text((W - 180, 72), f"{idx:02d} / {len(picked):02d}", fill=theme["muted"], font=font_cap)
            try:
                with Image.open(item["fullPath"]) as im:
                    pic = fit_contain_canvas(im, W - 96, 1360, theme["frame_bg"])
                sdraw.rectangle([42, 150, W - 42, 1522], fill=theme["frame_bg"], outline=theme["frame_border"], width=2)
                slide.paste(pic, (48, 156))
            except Exception:
                pass
            tags = " · ".join((item.get("tagsZh") or [])[:3])
            meta_line = f"{str(item.get('takenAt') or '')[:16]}  ·  {item.get('deviceLabel', '家人手机')}"
            sdraw.text((64, 1590), meta_line[:40], fill=theme["ink"], font=font_sub)
            if tags:
                sdraw.text((64, 1650), f"AI识别：{tags[:32]}", fill=theme["muted"], font=font_cap)
            fp = tdir / f"frame_{idx:03d}.jpg"
            slide.save(fp, "JPEG", quality=92)
            frames.append(fp)

        concat_file = tdir / "list.txt"
        lines: list[str] = []
        for idx, fp in enumerate(frames):
            dur = 2.6 if idx == 0 else seconds_per_photo
            lines.append(f"file '{fp.as_posix()}'")
            lines.append(f"duration {dur:.2f}")
        lines.append(f"file '{frames[-1].as_posix()}'")
        concat_file.write_text("\n".join(lines), encoding="utf-8")

        stamp = datetime.now(CST).strftime("%Y%m%d_%H%M%S")
        safe_title = sanitize_filename(title, "家庭回忆视频")[:28]
        out_path = store.video_dir / f"{safe_title}_{stamp}.mp4"
        tmp_out = out_path.with_suffix(".tmp.mp4")

        cmd = [
            FFMPEG_BIN,
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_file),
            "-vf", "fps=25,format=yuv420p",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "23",
            "-movflags", "+faststart",
            str(tmp_out),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if proc.returncode != 0 or not tmp_out.exists():
            return {"ok": False, "error": f"视频合成失败: {(proc.stderr or '')[-240:]}"}
        tmp_out.replace(out_path)

    total_sec = round(2.6 + len(picked) * seconds_per_photo, 1)
    creation = store.record_creation(
        creation_id=f"vid_{uuid.uuid4().hex[:10]}",
        kind="video",
        title=title,
        style=f"1080p 竖屏 · {theme['name']}",
        file_path=out_path,
        photo_count=len(picked),
        summary=f"1080p 家庭回忆短视频 MP4（约 {total_sec} 秒，收录 {len(picked)} 张照片，微信可直接转发）",
    )
    return {"ok": True, "creation": creation}


def build_web_album(
    store: AlbumStore,
    photos: list[dict[str, Any]],
    title: str = "家庭互动云画册",
    style: str = "spring",
) -> dict[str, Any]:
    if not photos:
        return {"ok": False, "error": "暂无照片可制作互动网页相册，请先同步手机照片"}

    theme = THEMES.get(style, THEMES["spring"])
    picked = sorted(photos, key=lambda p: str(p.get("takenAt") or ""), reverse=True)[:48]

    cards_html: list[str] = []
    for item in picked:
        b64_img = ""
        try:
            with Image.open(item["fullPath"]) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((960, 960), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=82, optimize=True)
                b64_img = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        except Exception:
            continue
        cap = html.escape(f"{str(item.get('takenAt') or '')[:16]} · {item.get('deviceLabel', '家人手机')}")
        tags = "".join(f"<span class='tag'>{html.escape(t)}</span>" for t in (item.get("tagsZh") or [])[:3])
        cards_html.append(
            f"<figure class='card' onclick='openLight(this)'><img src='{b64_img}' loading='lazy' alt='{cap}'/>"
            f"<figcaption><div class='cap'>{cap}</div><div class='tags'>{tags}</div></figcaption></figure>"
        )

    bg_hex = "#%02x%02x%02x" % theme["bg"]
    hero_hex = "#%02x%02x%02x" % theme["cover_bg"]
    hero_ink = "#%02x%02x%02x" % theme["cover_ink"]
    safe_h_title = html.escape(title)

    doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_h_title} - AgentOS相册</title>
<style>
body{{margin:0;background:{bg_hex};color:#1d1d1f;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}}
header{{background:{hero_hex};color:{hero_ink};padding:40px 20px;text-align:center}}
header h1{{margin:0 0 8px;font-size:28px}}header p{{margin:0;opacity:.85;font-size:14px}}
.grid{{max-width:1080px;margin:20px auto;padding:0 14px 48px;display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:16px}}
.card{{margin:0;background:#fff;border-radius:16px;overflow:hidden;box-shadow:0 4px 16px rgba(0,0,0,.06);cursor:pointer}}
.card img{{width:100%;height:240px;object-fit:cover;display:block}}
figcaption{{padding:10px 12px}}.cap{{font-size:12px;color:#555;margin-bottom:6px}}
.tags{{display:flex;flex-wrap:wrap;gap:4px}}.tag{{font-size:11px;background:#f2f2f7;color:#444;padding:2px 8px;border-radius:999px}}
#lb{{position:fixed;inset:0;background:rgba(0,0,0,.92);display:none;align-items:center;justify-content:center;flex-direction:column;z-index:99;padding:16px}}
#lb img{{max-width:95vw;max-height:82vh;border-radius:10px}}#lb p{{color:#fff;font-size:13px;margin-top:10px}}
</style></head><body>
<header><h1>{safe_h_title}</h1><p>共收录 {len(cards_html)} 张家庭照片 · AgentOS相册 本地 AI 生成（可离线永久打开）</p></header>
<main class="grid">{"".join(cards_html)}</main>
<div id="lb" onclick="this.style.display='none'"><img id="lbi"/><p id="lbc"></p></div>
<script>function openLight(el){{document.getElementById('lbi').src=el.querySelector('img').src;document.getElementById('lbc').textContent=el.querySelector('.cap').textContent;document.getElementById('lb').style.display='flex';}}</script>
</body></html>"""

    stamp = datetime.now(CST).strftime("%Y%m%d_%H%M%S")
    safe_title = sanitize_filename(title, "家庭网页相册")[:28]
    out_path = store.web_dir / f"{safe_title}_{stamp}.html"
    out_path.write_text(doc, encoding="utf-8")

    creation = store.record_creation(
        creation_id=f"web_{uuid.uuid4().hex[:10]}",
        kind="html",
        title=title,
        style=theme["name"],
        file_path=out_path,
        photo_count=len(cards_html),
        summary=f"单文件互动网页相册（收录 {len(cards_html)} 张照片，发给家人点开即可沉浸翻看）",
    )
    return {"ok": True, "creation": creation}
