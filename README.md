# AgentOS Album（本地隐私家庭照片无线同步 + 本地 AI 相册引擎）

> **100% 本地离线、零第三方商业云盘、几乎零成本**——把家人手机里几千上万张照片通过局域网 Wi-Fi（或自建内网穿透 / 私有中转）自动同步回自己的电脑，并用 Apple Silicon 本地 Vision 引擎自动挑图、分人、生成可打印过塑 PDF 相册、九宫格拼图、回忆短视频与互动 H5 相册。
>
> 📖 配套完整实战文章（《我用 AI 做的 100 件事 · 02》）：https://liangchenmei.com/blog/ai-family-photobook-timeline-workflow

## 为什么做这个开源项目？

每次想给家里人整理手机里攒了好几年的几千张照片，痛点几乎一模一样：
- **插数据线连电脑太慢、软件折腾烦人**，过年回家帮长辈导一次手机照片更是大工程；
- **上传商业云盘或公网 AI 相册有隐私顾虑**，家里老人、小孩的照片和证件绝不想上别人服务器；
- **人工挑图排版几乎不可能**，而交给本地 AI，不仅免费，不满意还能随时重跑、想换什么风格就换什么风格。

这个仓库把我自己手机上调试了很久、天天在用的 **Android 自动同步 APK + Mac 本地接收与 AI 制片服务端 + 实验性 iOS SwiftUI 源码** 完整脱敏开源出来，任何人都可以直接下载或丢给你的 AI Agent（Claude Code / Cursor / Antigravity / Codex）按需二开！

---

## 平台支持现状（坦诚说明）

| 端 | 目录 | 当前状态 | 说明 |
| --- | --- | --- | --- |
| **Mac 本地服务端 + AI 视觉制片** | `server/` | ✅ 作者日常稳定运行 | Python 标准库 HTTP 接收（`8793`）+ UDP 局域网零配置发现（`48793`）+ Apple Silicon 原生 Swift Vision + PDF/拼图/短视频/H5 渲染 |
| **Android 无线同步 APK** | `android/` | ✅ 作者手机长期实测调优 | 自动发现局域网 Mac、增量防重复上传、每周 Wi-Fi 定时同步、手机端直接对话生成多风格相册 |
| **iPhone 免签浏览器版** | `server/ios_web_ui.py` (`/ios`) | ✅ 开箱即用 | iPhone 浏览器打开 `http://<你的Mac局域网IP>:8793/ios` 即可传图、选模板出相册，可添加到主屏幕 |
| **原生 iOS SwiftUI + PhotoKit 源码** | `ios/` | 🧪 实验版（**尚未真机实测**） | 已提供完整工程骨架（`project.yml` + SwiftUI + PhotoKit），**作者本人目前没有用真机完整跑测，欢迎各位用 AI 辅助真机调试并提 Issue / PR！** |

---

## 核心特性

1. **隐私优先（Zero Cloud Lock-in）**：默认走家里局域网 Wi-Fi 直传你的本地电脑（也可自行配合 Tailscale / 私有服务器 / 自有 Cloudflare R2 做远程中转），所有照片和配对码（`chmod 0600`）只存在你自己机器上。
2. **专为长辈和家人设计的极简同步**：手机端打开 App 自动扫描局域网发现电脑，首次配对后增量自动去重同步，过年回家把爸妈手机连上家里的 Wi-Fi 就能批量备份。
3. **本机免费 AI 制片**：
   - `server/vision_analyzer.swift`：调用 Apple Silicon Neural Engine 本地做人脸检测、清晰度/美学评估、场景分类与中英 OCR；
   - `server/album_maker.py`：一键生成 A4 打印级 PDF 相册（新春红金 / 暖白杂志 / 拍立得 / 极简美术馆）、九宫格拼图 PNG、1080×1920 回忆短视频 MP4 和离线互动网页相册。
4. **AI Agent 友好**：把本仓库地址丢给你的 AI Agent，就能让它帮你改端口、加 R2/私有服务器中转、定制新的相册排版风格，或者帮你一起把 `ios/` 原生端在真机上跑通。

---

## 3 分钟本地快速启动（macOS）

```bash
# 1. 克隆仓库
git clone https://github.com/CharlieLZ/agentos-album.git
cd agentos-album

# 2. 编译本机 Apple Vision 二进制（约 2 秒）
bash scripts/build-vision.sh

# 3. 跑通服务端单测确认环境正常
python3 tests/test_album_server.py

# 4. 启动本地接收与 AI 制片服务（默认归档到 ~/Pictures/FamilyAlbumArchive，可用 AGENTOS_ALBUM_DIR 覆盖）
bash scripts/run-server.sh
```

启动后，在 Mac 浏览器打开 `http://127.0.0.1:8793/family` 查看自动生成的本机家庭配对码与扫码引导页。

### 自行打包 Android APK（需安装 JDK 17 与 Android SDK）

```bash
export ANDROID_SDK_ROOT="$HOME/Library/Android/sdk"
bash scripts/build-apk.sh
# 产物输出在 dist/AgentOS相册-v*.apk（首次运行会在本地自动生成独立签名 keystore，不会上传仓库）
```

### iOS 端（实验性，欢迎社区 & AI 一起完善）

- **零配置立即可用**：iPhone Safari 打开 `http://<你的Mac局域网IP>:8793/ios`。
- **原生 SwiftUI 工程**：位于 `ios/`，需安装 Xcode 与 XcodeGen 后运行 `bash scripts/build-ios-ipa.sh`。如在真机编译或后台上传遇到任何问题，**直接把报错丢给你的 AI Agent 排查，也欢迎来这里提 Issue 或 PR**！

---

## 欢迎提需求 / 提 Issue / 一起共建

- 想加 **WebDAV / Tailscale / Cloudflare R2 / NAS 中转模块**？欢迎提 Issue！
- 用你的 AI 帮 `ios/` 真机跑通了 PhotoKit 后台静默同步？非常欢迎直接提 PR！
- 开源协议：**MIT License**，自由自用、二开、给家里老人和朋友做相册。
