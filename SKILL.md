---
name: agentos-album-curator
description: Local-first AI photo curation and collector's magazine photobook designer for macOS (Apple Silicon) and cross-platform folders. Use when the user asks to organize family/travel photos, deduplicate bursts, filter blurry/ugly/screenshot images, match people offline against local reference portraits, inspect contact sheets visually like an art director, or generate print-ready and mobile A4 editorial PDF photobooks without uploading private photos to any cloud service.
---

# AgentOS Album Curator (`agentos-album-curator`)

Turn hundreds or thousands of messy phone photos (including iPhone `.HEIC`) into **collector-grade, zero-crop A4 magazine photobooks** — 100% locally, with zero cloud uploads and zero paid API fees.

This skill encodes a battle-tested **5-Pass Local-First Art-Director Pipeline** backed by the scripts in this repository (`server/vision_curator.swift`, `server/curate_engine.py`, `server/editorial_book.py`).

## Path Resolution (Important When Installed as a Global Skill)

All scripts and reference guides live relative to the directory containing this `SKILL.md` file. Before running commands from an arbitrary user photo folder, set `SKILL_DIR` to the parent directory of this `SKILL.md` (for example `~/.claude/skills/agentos-album-curator` or the cloned repo root):

```bash
export SKILL_DIR="<path-to-directory-containing-this-SKILL.md>"
```

## Privacy & Safety Guardrails (Always Enforce)

1. **100% Local Processing**: Never upload raw family photos, children's photos, or ID/reference portraits to external cloud APIs or public hosts.
2. **Non-Destructive Originals**: Never overwrite, rotate in-place, or delete original camera files. Record orientation fixes as metadata (`autoRotate: 0 | 90 | 180 | 270`) and apply them only when rendering contact sheets or final PDFs.
3. **Zero Fabrication**: If face recognition cannot confidently identify a person, surface the ambiguous cluster to the user for human confirmation before labeling.

## Prerequisites & Environment Doctor

Run the built-in environment doctor first:

```bash
python3 "$SKILL_DIR/server/curate_engine.py" doctor
```

If anything is missing on macOS:

```bash
python3 -m pip install -r "$SKILL_DIR/requirements.txt"
brew install weasyprint poppler
bash "$SKILL_DIR/scripts/build-vision.sh"   # Note: `scan` also auto-compiles vision_curator on macOS if swiftc exists
# Optional local offline face ID & stripped-EXIF landmark rotation repair:
# python3 -m pip install -r "$SKILL_DIR/requirements-face-id.txt"
```

## The 5-Pass Art-Director Workflow

### Pass 1 & 2: Scan, Exact Dedup, HEIC Handling & Apple Neural Engine Analysis

Run `curate_engine.py scan` on the source photo folder. It automatically performs:
- **Exact File Content Dedup**: Computes file SHA-256 before inference so identical copies across subfolders are collapsed cleanly.
- **Native `.HEIC` Support**: Uses `pillow-heif` if installed, or macOS built-in `/usr/bin/sips` fallback seamlessly.
- **Document & Screenshot Culling**: Filters screenshots, receipts, IDs, and text-heavy cards via Vision scene tags + fast zh/en OCR while keeping portraits that happen to have background signs.
- **Apple Silicon Neural Engine Analysis (`vision_curator`)**: Extracts `VNGenerateImageFeaturePrintRequest` (2048-dim semantic scene embeddings), `VNDetectFaceCaptureQualityRequest` (aesthetic portrait quality `0.00–1.00`), scene tags, and OCR counts at ~17–20 img/s.
- **Optional Offline Face Matching & Rotation Repair**: Pass `--id-ref-dir` (`<dir>/<PersonName>/*.jpg`) and `--auto-orient` to match family members locally via InsightFace `buffalo_l` and detect stripped-EXIF sideways/upside-down portraits (common from messaging apps).

### Pass 3: Mean-Centered Semantic Micro-Moment Clustering & Contact Sheets

Inside `scan`, `cluster_semantic_moments()` runs **mean-centered, L2-normalized greedy centroid clustering** (never raw cosine + Union-Find, which causes transitive chaining on ReLU feature prints):
- Collapses multi-shot bursts, slight camera shifts, zooms, and re-saved messaging copies into a single micro-moment cluster.
- Elects the highest-aesthetic frame per micro-moment (`maxFaceQuality` + sharpness + group balance).
- Renders numbered **4×5 Art-Director Contact Sheets** (`#001..#NNN`, `Q00..Q99`, date, cluster size, people labels) and generates a starter `selection_template.json`.

```bash
python3 "$SKILL_DIR/server/curate_engine.py" scan \
  --input-dir ~/Pictures/MyPhotos \
  --work-dir ./work_curate \
  --min-fq 0.22
```

*(Add `--id-ref-dir ~/Pictures/RefPortraits --auto-orient --require-identified` when building per-person family albums.)*

### Pass 4: Multimodal Visual Art-Director Curation (Mandatory Before Rendering!)

**Never skip visual inspection.** Metric scores alone cannot catch unflattering expressions, half-closed eyes, awkward angles, cluttered backgrounds, or repetitive poses across adjacent days.

1. Open every generated contact sheet (`./work_curate/contact_sheets/sheet_01.jpg`, `sheet_02.jpg`, ...) using your image viewer / multimodal file read tool.
2. Inspect each numbered tile (`#001..#NNN`) and grade it into 3 buckets:
   - **`S` (Hero / Cover-worthy)**: Warm expression, flattering lighting, clean framing, strong emotional story — prioritized for covers and solo/large spreads.
   - **`A` (Keeper)**: Clear, pleasant, distinct scene that advances the timeline.
   - **`X` (Reject)**: Closed eyes, unflattering candid face, motion blur, dark/grainy indoor smear, messy background, near-duplicate of another keeper on the same day, or accidental screenshot/document.
3. **Target Elite Keeper Rate**: Aim for **15%–25%** of raw input photos (e.g., 600 raw photos → 100–150 unique moments → 70–100 elite plates). Be ruthless: a tight 18-plate magazine feels priceless; a bloated 90-plate dump feels cheap.
4. Edit `./work_curate/selection_template.json` into `./work_curate/selection.json`:

```json
{
  "S": [1, 7, 14, 22],
  "A": [3, 5, 9, 12, 18, 25],
  "notes": {
    "1": "Autumn park walk",
    "14": "Birthday dinner"
  },
  "rotate_overrides": {}
}
```

*(If any tile in the contact sheet still looks sideways, add its ID to `"rotate_overrides": {"12": 90}` — clockwise degrees `90`, `180`, or `270`.)*

### Pass 5: Collector's Magazine Editorial Render & Visual QA

Compile **Print-Quality A4 PDF** (`1700px @ Q88`) + **Compact Mobile Sharing PDF** (`1050px @ Q76`) in one command. Language (`--lang auto|zh|en`) auto-detects Chinese vs. English month ribbons and captions from `--title`:

```bash
python3 "$SKILL_DIR/server/curate_engine.py" build \
  --candidates ./work_curate/candidates.json \
  --selection ./work_curate/selection.json \
  --out-print ./output/Family_Archive_Print.pdf \
  --out-mobile ./output/Family_Archive_Mobile.pdf \
  --title "时光典藏 · 家庭影像志" \
  --subtitle "精选典藏画幅 · 零裁剪原比例排版" \
  --edition "VOL. 01 · ARCHIVE EDITION" \
  --style kinfolk_linen \
  --lang auto
```

Available editorial themes (see [references/editorial-design-guide.md](references/editorial-design-guide.md) for palettes and typography):
- `crimson_archive`: Deep burgundy & warm gold (family reunions, elders, heritage volumes)
- `kinfolk_linen`: Charcoal cover + warm linen paper (editorial life journals, portraits)
- `nordic_sage`: Deep forest cover + sage-tinted gallery paper (nature, travel, minimalist archives)
- `sunlit_apricot`: Slate navy cover + sunlit cream paper (kids' growth books, bright everyday moments)

#### Mandatory Visual Page-by-Page QA

After generating the PDF, rasterize key pages with the built-in `qa` command and inspect the PNGs visually before delivering to the user:

```bash
python3 "$SKILL_DIR/server/curate_engine.py" qa \
  --pdf ./output/Family_Archive_Mobile.pdf \
  --out-dir ./work_curate/qa_pages \
  --pages 4
```

Verify every checked page passes all 5 Art-Director gates:
1. **Zero Clipping / Zero Overflow**: Every photo sits cleanly inside the A4 margins; captions never push images rightward.
2. **Zero Cropped Faces**: Original aspect ratios are preserved mathematically (`0%` head/chin slicing).
3. **100% Upright**: No sideways or upside-down photos.
4. **Clean Captions**: Date and labels sit *outside below* each plate — never stamped as dark bars over faces or clothes.
5. **Balanced Whitespace**: No awkward half-empty pages or crushed gaps.

## Common Pitfalls & Built-in Safeguards

- **Why raw cosine on Apple `VNFeaturePrint` fails**: Apple's feature print vectors are non-negative, giving ~0.62 cosine even for unrelated photos. Always use `cluster_semantic_moments()` which mean-centers and L2-normalizes vectors before greedy centroid clustering.
- **Why PIL fixed grids feel outdated**: Fixed 2×2 boxes crop portraits and waste margins. `editorial_book.py` uses WeasyPrint HTML5 + CSS Paged Media with DP row packing on an exact `186mm × 248mm` A4 content grid.
- **WeasyPrint Flexbox overflow trap**: Always keep `width` + `max-width` + `min-width: 0` + `flex: 0 0 auto` + `overflow: hidden` on `.plate` and `text-overflow: ellipsis` on `.cap-p` (already baked into `server/editorial_book.py`).
