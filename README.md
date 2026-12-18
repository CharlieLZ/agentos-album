# AgentOS Album v2.0（本地隐私家庭照片无线同步 + Apple Silicon 语义策展 + 杂志级 AI 相册引擎）

> **100% 本地离线、零第三方商业云盘、零云端 AI 费用**——把家人手机里几千上万张照片通过局域网 Wi-Fi 自动同步回自己的电脑，用 **Apple Silicon Neural Engine 语义聚类 + 艺术总监联系表精筛 + WeasyPrint 零裁剪杂志画册引擎** 生成媲美实体独立杂志的 A4 打印/过塑 PDF 相册、九宫格拼图、1080p 回忆短视频与离线 H5 相册。
>
> 🤖 **内置标准 Agent Skill（`SKILL.md`）**：可直接安装到 **Claude Code / Cursor / Antigravity / Codex**，让你的 AI 像专业画册艺术总监一样帮你自动挑图、去重、修旋转并排版出书！
>
> 📖 配套实战文章（《我用 AI 做的 100 件事 · 02》）：https://liangchenmei.com/blog/ai-family-photobook-timeline-workflow

---

## v2.0 重大升级亮点

1. **Apple Silicon ANE 语义微瞬间聚类（`server/vision_curator.swift` + `server/curate_engine.py`）**：
   - 不再依赖脆弱的哈希去重！调用 macOS 原生 `VNGenerateImageFeaturePrintRequest`（2048 维语义向量）+ `VNDetectFaceCaptureQualityRequest`（苹果神经网络人像美学分）+ 中英 OCR 文档/截屏识别，在 M 系列芯片上以 **~17–20 张/秒** 本地批量分析。
   - 采用 **均值中心化 + L2 归一化 + 贪心质心聚类**，彻底避免 ReLU 特征向量余弦偏高与 Union-Find 传递链合并误杀，自动将同一场景的连拍/微调角度/微信重存归并为单一“微瞬间”并只留最佳一帧。
2. **艺术总监 4×5 编号联系表精筛（Human / Multimodal AI-in-the-Loop）**：
   - 自动渲染带 `#001..#NNN` 编号与 `Q00..Q99` 人像质量徽章的 4×5 高清联系表，直接交给多模态 AI（或你自己）快速挑出 `S 级封面大片 / A 级保留 / X 级淘汰`（剔除闭眼、表情不佳、模糊、杂乱背景与跨日重复），把 600+ 张杂乱原图精炼到最惊艳的 **15%–25% 典藏画幅**。
3. **WeasyPrint 高定杂志画册引擎（`server/editorial_book.py`）**：
   - 彻底告别老式固定四宫格裁切人头与遮脸黑条！基于 HTML5 + CSS Paged Media 与动态规划行高算法，在 A4（`186mm × 248mm`）版心内实现 **100% 零裁剪原比例拼版**、自然杂志跨页节奏、图外极简宋体/黑体注脚、轻度暗房色调提亮，以及 **打印高清版 + 手机分享轻量版** 双 PDF 输出。
   - 内置 4 套高定主题：`crimson_archive`（岁华赤金）、`kinfolk_linen`（Kinfolk 亚麻）、`nordic_sage`（北欧森境）、`sunlit_apricot`（暖阳绘本）；并无缝升级 `server/album_maker.py`（装有 WeasyPrint 自动启用杂志引擎，未安装则自动回退 PIL，零破坏兼容）。
4. **标准开源 Agent Skill（`SKILL.md` + `references/editorial-design-guide.md`）**：
   - 符合 AgentSkills 规范，支持一键装进 Claude Code / Cursor / Antigravity / Codex，随时对任意本地照片文件夹说出「帮我按艺术总监标准挑图做一本杂志级 PDF 相册」。
5. **可选离线人脸识别 & 去 EXIF 歪图自动扶正**：
   - 若本机安装 `insightface` + `onnxruntime`，支持传入 `--id-ref-dir` 本地离线比对家人参考照/证件照分人（绝不上传任何云端），并用 5 点眼口几何自动检测并无损扶正微信/网盘导出的横倒人像。

---

## 一键作为 Agent Skill 使用（Claude Code / Cursor / Antigravity / Codex）

```bash
# 方式 1：使用 skills CLI 安装（推荐）
npx skills add CharlieLZ/agentos-album

# 方式 2：手动复制到你的 Agent Skills 目录
git clone https://github.com/CharlieLZ/agentos-album.git ~/.claude/skills/agentos-album-curator
# 或放到工作区 .agents/skills/agentos-album-curator
```

安装后直接对你的 AI Agent 说：
> 「用 `agentos-album-curator` 帮我整理 `~/Pictures/家庭照片`，去掉模糊、截屏和连拍重复，先出联系表审图，再生成打印版和手机版杂志 PDF 相册。」

---

## 平台与模块一览

| 模块 / 端 | 路径 | 当前状态 | 说明 |
| :--- | :--- | :--- | :--- |
| **Apple Vision 语义策展 + 联系表** | `server/vision_curator.swift` + `server/curate_engine.py` | ✅ v2.0 实盘验证 | 2048 维语义去重、人像美学分、截屏/文档过滤、4×5 艺术总监联系表 |
| **WeasyPrint 高定杂志 PDF 引擎** | `server/editorial_book.py` | ✅ v2.0 实盘验证 | 4 套杂志主题、100% 零裁剪动态规划拼版、打印+手机双 PDF、暗房微调 |
| **标准 Agent Skill 说明书** | `SKILL.md` + `references/editorial-design-guide.md` | ✅ v2.0 新增 | 5-Pass 本地艺术总监标准 SOP，开箱即用 |
| **Mac 本地无线接收服务端** | `server/` | ✅ 日常稳定运行 | Python 标准库 HTTP（`8793`）+ UDP 局域网发现（`48793`）+ PDF/拼图/短视频/H5 |
| **Android 无线同步 APK** | `android/` | ✅ 真机长期实测 | 自动发现局域网 Mac、增量防重复上传、每周 Wi-Fi 定时同步 |
| **iPhone 免签浏览器版** | `server/ios_web_ui.py` (`/ios`) | ✅ 开箱即用 | Safari 打开 `http://<Mac局域网IP>:8793/ios` 传图出相册 |
| **原生 iOS SwiftUI 源码** | `ios/` | 🧪 实验版（未真机实测） | 完整 SwiftUI + PhotoKit 工程骨架，欢迎社区 PR |

---

## 3 分钟本地快速启动（macOS）

```bash
# 1. 克隆仓库
git clone https://github.com/CharlieLZ/agentos-album.git
cd agentos-album

# 2. 安装 Python 依赖与杂志排版引擎（WeasyPrint + PDF 质检工具）
python3 -m pip install -r requirements.txt
brew install weasyprint poppler

# 3. 编译本机 Apple Vision 双二进制（vision_analyzer + vision_curator，约 2 秒）
bash scripts/build-vision.sh

# 4. 运行环境体检与全套单测确认全绿
python3 server/curate_engine.py doctor
python3 tests/test_album_server.py
python3 tests/test_editorial_curator.py

# 5. 启动本地无线同步与 AI 制片服务（默认归档到 ~/Pictures/FamilyAlbumArchive）
bash scripts/run-server.sh
```

### 命令行独立策展与出书（无需启动服务器）

```bash
# Step 1: 内容级去重 + 原生 .HEIC 支持 + 语义去重 + 生成 4x5 艺术总监联系表与选图模板
python3 server/curate_engine.py scan \
  --input-dir ~/Pictures/MyTrip \
  --work-dir ./work_trip \
  --min-fq 0.20

# Step 2: 打开 ./work_trip/contact_sheets/sheet_*.jpg 审图，编辑 selection_template.json -> selection.json
# Step 3: 生成 A4 打印高清版 + 手机分享轻量版双 PDF（支持 --lang auto|zh|en 自动中英双语版式）
python3 server/curate_engine.py build \
  --candidates ./work_trip/candidates.json \
  --selection ./work_trip/selection.json \
  --out-print ./output/MyTrip_Print.pdf \
  --out-mobile ./output/MyTrip_Mobile.pdf \
  --title "秋日漫游 · 影像志" \
  --style kinfolk_linen \
  --lang auto

# Step 4: 一键栅格化封面与内页做视觉质检
python3 server/curate_engine.py qa \
  --pdf ./output/MyTrip_Mobile.pdf \
  --out-dir ./work_trip/qa_pages \
  --pages 4
```

### 自行打包 Android APK（需安装 JDK 17 与 Android SDK）

```bash
export ANDROID_SDK_ROOT="$HOME/Library/Android/sdk"
bash scripts/build-apk.sh
# 产物输出在 dist/AgentOS相册-v*.apk（首次运行本地独立生成 keystore，绝不入库）
```

---

## 隐私承诺与开源协议

- **零云端锁定**：所有照片、参考人像、配对码（`chmod 0600`）与模型推理全部留在你自己的设备本地。
- **MIT License**：自由自用、二开、作为 Agent Skill 分发或给家人朋友制作实体过塑相册。欢迎提 Issue / PR！
