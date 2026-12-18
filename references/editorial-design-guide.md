# Editorial Photobook Design Guide

Design principles, palette tokens, layout math, and print specifications baked into `server/editorial_book.py`.

## 1. Core Philosophy (Anti-Template, Zero-Crop Editorial)

Inspired by *Kinfolk*, *Artifact Uprising*, and open-source photobook layout research (`rega-album-maker`, `Enso album_designer`, `fotobuch`):

1. **Respect the Original Frame (Zero Crop)**: Never force a 3:4 portrait or 16:9 landscape into a rigid square box. Every row's height is solved analytically in millimeters so every photo displays 100% of its natural frame.
2. **External Minimalist Captions**: Never overlay dark pills, badges, or timestamps on top of faces, clothes, or skies. Place a crisp 5.5mm caption strip *below* each plate (left: tabular-numeral date in accent color; right: people/scene note in muted ink).
3. **Rhythmic Spread Pacing**: Use dynamic programming (`plan_editorial_spreads`) to vary row density naturally (`1` S-tier hero landscape, `2`-photo dialogue rows, `3`-photo editorial strips) while keeping total vertical height balanced on every A4 sheet.
4. **Gentle Darkroom Polish**: Slightly lift underexposed indoor photos (`mean_l < 98`), add micro contrast (`1.05`), gentle color warmth (`1.04`), and crisp print sharpness (`1.06`) — never artificial HDR or heavy filters.

## 2. Four Curated Themes

| Style Key | Legacy Alias | Mood & Best Use | Cover Background | Paper Tone | Accent |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `crimson_archive` | `spring` | Family reunions, Lunar New Year, elder & heritage volumes | `#4E1B1A` | `#FAF6F0` | `#9A342E` |
| `kinfolk_linen` | `magazine` | Portrait monographs, quiet everyday journals, couple books | `#21201E` | `#FAF8F4` | `#A67C52` |
| `nordic_sage` | `minimal` | Travel, outdoors, multi-generation calm gallery albums | `#22342D` | `#F7F8F5` | `#46755E` |
| `sunlit_apricot` | `polaroid` | Children's growth albums, milestones, bright family trips | `#283347` | `#FCF8F2` | `#C9753E` |

## 3. A4 Page Geometry & Zero-Overflow CSS Rules

- **Physical Sheet**: A4 `210mm × 297mm`, `@page { margin: 0 }`.
- **Interior Margins**: `11mm` top, `12mm` left/right, `9mm` bottom → usable content box **`186mm × 248mm`**.
- **Row Packing Math**:
  - Horizontal gutter `GAP_X = 4.2mm`, row gap `ROW_GAP = 5.5mm`, caption strip `CAP_H = 6.2mm`, month divider ribbon `RIBBON_H = 8.5mm`.
  - For a row of `k` photos with aspect ratios `a_1 ... a_k`, exact zero-crop row height is:
    `rh = (186.0 - (k - 1) * 4.2) / sum(a_i)`
  - Clamped to `[52mm, 145mm]` and scaled proportionally if a page's total height exceeds `248mm`.
- **Mandatory WeasyPrint Flexbox Overflow Guardrails**:
  - `.row { width: 100%; display: flex; justify-content: center; overflow: hidden; }`
  - `.plate { width: <iw>mm; max-width: <iw>mm; flex: 0 0 auto; min-width: 0; overflow: hidden; }`
  - `.cap-p { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; }`

## 4. Print & Physical Binding Recommendations

- **Dual Output Strategy**:
  - **Print PDF** (`max_side=1700`, `jpeg_quality=88`): Ideal for home/shop A4 color laser or inkjet printing.
  - **Mobile PDF** (`max_side=1050`, `jpeg_quality=76`): Typically 1–5 MB per volume for instant sharing in WeChat / Feishu / iMessage / WhatsApp.
- **Recommended Physical Spec**:
  - Paper: 200g–250g matte coated art paper (哑粉纸) or textured linen stock (avoid glossy paper which reflects glare on warm tones).
  - Binding: Lay-flat butterfly binding (蝴蝶装) or spiral/lamination (过塑) for gifts to elders and kids.
  - Printer Setting: "Actual Size / 100%" (do not add extra printer margins, since 12mm editorial margins are already built into every page).
