#!/usr/bin/env python3
"""
AgentOS相册 · iOS Safari 桌面版 App (PWA) & 过年全家装机页渲染模块
安全加固（v1.0.2）：
  - /ios 页面绝不在 HTML 源码中内联家庭配对口令，首次访问由家人输入一次配对码并存于 localStorage；
  - /family 仅在 Mac 本机回环地址 (127.0.0.1 / localhost) 打开时展示配对码，防止公用 Wi-Fi 旁人窥探。
"""

from __future__ import annotations

import html
import io
from PIL import Image, ImageDraw


def generate_apple_touch_icon_png() -> bytes:
    w = h = 180
    img = Image.new("RGB", (w, h), (196, 52, 48))
    px = img.load()
    for y in range(h):
        for x in range(w):
            t = (x * 0.45 + y * 0.55) / w
            px[x, y] = (
                int(196 + (228 - 196) * t),
                int(52 + (116 - 52) * t),
                int(48 + (68 - 48) * t),
            )
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([32, 36, 148, 144], radius=22, fill=(255, 252, 248))
    draw.rounded_rectangle([44, 48, 136, 116], radius=12, fill=(196, 56, 50))
    draw.ellipse([98, 58, 120, 80], fill=(254, 226, 162))
    draw.polygon([(46, 114), (76, 78), (102, 114)], fill=(255, 248, 240))
    draw.polygon([(84, 114), (110, 88), (134, 114)], fill=(252, 224, 200))
    draw.rounded_rectangle([62, 126, 118, 133], radius=3, fill=(208, 188, 178))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def render_ios_pwa_html(lan_ip: str, port: int) -> str:
    safe_url = html.escape(f"http://{lan_ip}:{port}")
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="AgentOS相册">
<meta name="theme-color" content="#F8F7F4">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<title>AgentOS相册 (iPhone版)</title>
<style>
:root {{
  --bg: #F8F7F4; --card: #FFFFFF; --ink: #1D1D1F; --muted: #6E6E73;
  --border: #E8E5DF; --accent: #C83E37; --accent-soft: #FDF1F0;
  --ok: #1E8E4F; --ok-soft: #ECF8F1; --warn: #B86B00; --warn-soft: #FFF6E6;
  --radius: 18px;
}}
* {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
html, body {{
  margin: 0; padding: 0; height: 100%; background: var(--bg); color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif;
  -webkit-font-smoothing: antialiased;
}}
body {{ display: flex; flex-direction: column; overflow: hidden; }}
.topbar {{
  background: rgba(248, 247, 244, 0.94); backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--border);
  padding: max(12px, env(safe-area-inset-top)) 16px 10px;
  display: flex; align-items: center; justify-content: space-between; flex-shrink: 0;
}}
.brand {{ display: flex; align-items: center; gap: 10px; }}
.brand-dot {{
  width: 32px; height: 32px; border-radius: 10px;
  background: linear-gradient(135deg, #C83E37, #E07A47);
  color: #fff; font-weight: 800; font-size: 16px;
  display: flex; align-items: center; justify-content: center;
}}
.brand-title {{ font-size: 17px; font-weight: 700; }}
.brand-sub {{ font-size: 11px; color: var(--muted); }}
.pill {{
  font-size: 12px; font-weight: 600; padding: 5px 10px; border-radius: 999px;
  background: var(--warn-soft); color: var(--warn); border: 1px solid #F3D9A4;
}}
.pill.ok {{ background: var(--ok-soft); color: var(--ok); border-color: #C7EAD5; }}
.main {{ flex: 1; overflow-y: auto; -webkit-overflow-scrolling: touch; }}
.page {{ display: none; padding: 14px 14px 28px; }}
.page.active {{ display: block; }}
.page-chat {{ display: none; height: 100%; flex-direction: column; }}
.page-chat.active {{ display: flex; }}
.card {{
  background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
  padding: 15px; margin-bottom: 12px; box-shadow: 0 2px 10px rgba(0,0,0,.025);
}}
.card-title {{ font-size: 15px; font-weight: 700; margin: 0 0 8px; display: flex; align-items: center; justify-content: space-between; }}
.card-sub {{ font-size: 12px; color: var(--muted); line-height: 1.55; }}
.a2hs {{
  background: var(--warn-soft); border: 1px solid #F3D9A4; border-radius: var(--radius);
  padding: 12px 14px; margin-bottom: 12px; font-size: 12px; color: #7C4700; line-height: 1.55;
}}
.chips {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0; }}
.chip {{
  padding: 7px 13px; border-radius: 999px; font-size: 13px; font-weight: 600;
  border: 1px solid var(--border); background: #FAF9F6; color: var(--ink); cursor: pointer;
}}
.chip.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
.input-row {{ display: flex; gap: 8px; margin-top: 8px; }}
input[type="text"], input[type="password"] {{
  flex: 1; min-width: 0; padding: 11px 13px; font-size: 14px;
  border: 1px solid #DDD8CF; border-radius: 12px; background: #FCFBF9; outline: none;
}}
.btn {{
  border: none; border-radius: 13px; padding: 12px 16px; font-size: 15px; font-weight: 700;
  cursor: pointer; display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  text-decoration: none;
}}
.btn-primary {{ width: 100%; background: var(--accent); color: #fff; box-shadow: 0 6px 16px rgba(200,62,55,.22); }}
.btn-secondary {{ background: #F1EFEA; color: var(--ink); font-size: 13px; padding: 9px 13px; }}
.btn-outline {{ background: #fff; color: var(--ink); border: 1px solid var(--border); font-size: 13px; padding: 9px 13px; }}
.btn-sm {{ padding: 7px 12px; font-size: 12px; border-radius: 10px; }}
.folder-preview {{
  margin-top: 10px; padding: 9px 11px; border-radius: 11px; background: #F5F3EE;
  font-size: 12px; color: #4A4A4F; word-break: break-all; font-family: ui-monospace, monospace;
}}
.progress-wrap {{ height: 8px; border-radius: 999px; background: #EFECE6; overflow: hidden; margin: 10px 0 8px; }}
.progress-bar {{ height: 100%; width: 0%; background: linear-gradient(90deg, #C83E37, #E68A4A); transition: width .25s; }}
.dev-item {{
  display: flex; align-items: center; justify-content: space-between;
  padding: 9px 10px; border-radius: 12px; background: #FAF9F6; margin-top: 8px; font-size: 13px;
}}
.chat-header-strip {{
  padding: 9px 14px; background: #fff; border-bottom: 1px solid var(--border);
  display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-shrink: 0;
}}
.people-bar {{
  display: flex; gap: 10px; overflow-x: auto; padding: 8px 14px;
  background: #FAF9F6; border-bottom: 1px solid var(--border); flex-shrink: 0;
}}
.people-bar:empty {{ display: none; }}
.person-pill {{
  display: flex; align-items: center; gap: 6px; background: #fff;
  border: 1px solid var(--border); border-radius: 999px; padding: 4px 10px 4px 4px;
  flex-shrink: 0; cursor: pointer; font-size: 12px; font-weight: 600;
}}
.person-pill img {{ width: 26px; height: 26px; border-radius: 50%; object-fit: cover; }}
.chat-list {{ flex: 1; overflow-y: auto; padding: 14px; display: flex; flex-direction: column; gap: 12px; }}
.bubble {{
  max-width: 88%; padding: 12px 14px; border-radius: 16px; font-size: 14px;
  line-height: 1.55; white-space: pre-wrap; word-break: break-word;
}}
.bubble.user {{ align-self: flex-end; background: var(--accent); color: #fff; border-bottom-right-radius: 4px; }}
.bubble.assistant {{ align-self: flex-start; background: #fff; border: 1px solid var(--border); border-bottom-left-radius: 4px; }}
.artifact-card {{ margin-top: 10px; padding: 12px; border-radius: 14px; background: var(--accent-soft); border: 1px solid #F1C9C6; }}
.artifact-head {{ font-size: 14px; font-weight: 700; color: #8C211C; margin-bottom: 4px; }}
.artifact-desc {{ font-size: 12px; color: #5C4746; margin-bottom: 10px; }}
.artifact-actions {{ display: flex; gap: 8px; }}
.artifact-actions a {{ flex: 1; text-align: center; padding: 9px 10px; font-size: 13px; }}
.photo-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-top: 10px; }}
.photo-grid img {{ width: 100%; aspect-ratio: 1; object-fit: cover; border-radius: 9px; }}
.quick-prompts {{ display: flex; gap: 8px; overflow-x: auto; padding: 8px 12px 4px; flex-shrink: 0; }}
.q-chip {{
  flex-shrink: 0; padding: 7px 12px; border-radius: 999px; background: #fff;
  border: 1px solid var(--border); font-size: 12px; font-weight: 600; cursor: pointer;
}}
.chat-composer {{
  display: flex; gap: 8px; padding: 8px 12px 10px; background: #fff;
  border-top: 1px solid var(--border); flex-shrink: 0;
}}
.chat-composer input {{ border-radius: 999px; padding: 10px 15px; }}
.chat-composer .btn {{ border-radius: 999px; padding: 10px 18px; background: var(--accent); color: #fff; }}
.tabbar {{
  display: grid; grid-template-columns: 1fr 1fr; background: #fff;
  border-top: 1px solid var(--border);
  padding: 6px 10px max(10px, env(safe-area-inset-bottom)); flex-shrink: 0;
}}
.tab-btn {{
  border: none; background: transparent; padding: 7px 6px; border-radius: 12px;
  display: flex; flex-direction: column; align-items: center; gap: 3px;
  font-size: 12px; font-weight: 700; color: var(--muted); cursor: pointer;
}}
.tab-btn .ico {{ font-size: 20px; line-height: 1; }}
.tab-btn.active {{ color: var(--accent); background: var(--accent-soft); }}
.code-box {{
  background: #1D1D1F; color: #F5F5F7; padding: 10px 12px; border-radius: 11px;
  font-family: ui-monospace, monospace; font-size: 11px; word-break: break-all; margin: 8px 0;
}}
.toast {{
  position: fixed; left: 50%; bottom: 86px; transform: translateX(-50%);
  background: rgba(29,29,31,.92); color: #fff; padding: 9px 16px; border-radius: 999px;
  font-size: 13px; z-index: 999; display: none; max-width: 88vw; text-align: center;
}}
.toast.show {{ display: block; }}
</style>
</head>
<body>
<header class="topbar">
  <div class="brand">
    <div class="brand-dot">相</div>
    <div>
      <div class="brand-title">AgentOS相册</div>
      <div class="brand-sub" id="subHeader">iPhone 家庭免签永不过期版</div>
    </div>
  </div>
  <span class="pill" id="connPill">待配对</span>
</header>

<div class="main">
  <!-- TAB 1: 相册同步 -->
  <section id="tabSync" class="page active">
    <div id="pairCard" class="card" style="border-color:#E5B5B2;background:#FFF9F8;">
      <div class="card-title"><span>🔐 首次安全配对（只输一次，防外人蹭网访问）</span></div>
      <div class="card-sub">请输入 Mac 电脑家庭配对码（可在 Mac 本机打开 <code>http://127.0.0.1:8793/family</code> 查看，或直接扫 Mac 上的专属链接）：</div>
      <div class="input-row">
        <input type="password" id="tokenInput" placeholder="输入家庭配对码（如 fam-xxxx-xxxx）">
        <button class="btn btn-secondary" onclick="saveTokenAndConnect()">保存配对</button>
      </div>
    </div>

    <div id="a2hsBanner" class="a2hs">
      <strong>📲 把它变成桌面 App（0 签名、永不过期）：</strong><br>
      点 Safari 底部中间的 <strong>「分享 ⬆️」</strong> 按钮 → 往下滑点 <strong>「添加到主屏幕」</strong>，桌面上就会出现红金色的「AgentOS相册」图标！
    </div>

    <div class="card">
      <div class="card-title"><span>1. 给这部 iPhone 打标签</span><span style="font-size:12px;color:var(--muted);">iPhone</span></div>
      <div class="card-sub">电脑会按「标签 + 手机型号」自动建立独立归档目录：</div>
      <div class="chips" id="labelChips">
        <span class="chip" onclick="pickLabel('妈妈')">妈妈</span>
        <span class="chip" onclick="pickLabel('爸爸')">爸爸</span>
        <span class="chip" onclick="pickLabel('爷爷')">爷爷</span>
        <span class="chip" onclick="pickLabel('奶奶')">奶奶</span>
        <span class="chip" onclick="pickLabel('老婆')">老婆</span>
        <span class="chip" onclick="pickLabel('Charlie')">Charlie</span>
        <span class="chip" onclick="pickLabel('姐姐')">姐姐</span>
        <span class="chip" onclick="pickLabel('哥哥')">哥哥</span>
      </div>
      <div class="input-row">
        <input type="text" id="labelInput" placeholder="输入自定义标签（如：妈妈的iPhone）" oninput="updatePreview()">
        <input type="text" id="modelInput" placeholder="型号（如 iPhone16Pro）" style="max-width:130px;" oninput="updatePreview()">
      </div>
      <div class="folder-preview" id="folderPreview">电脑归档目录：按手机归档/...</div>
    </div>

    <div class="card">
      <div class="card-title"><span>2. 同步照片到 Mac 电脑</span><span style="font-size:12px;color:var(--ok);">Wi-Fi 直传</span></div>
      <div class="card-sub" style="margin-bottom:10px;">第一次连接可点下方按钮手动选照片直传 Mac（自动 SHA-256 去重，绝不重复保存）：</div>
      <input type="file" id="filePicker" accept="image/*" multiple style="display:none" onchange="uploadSelectedFiles(this.files)">
      <button class="btn btn-primary" id="uploadBtn" onclick="document.getElementById('filePicker').click()">选择手机照片同步到电脑</button>
      <div class="progress-wrap"><div class="progress-bar" id="progressBar"></div></div>
      <div class="card-sub" id="syncStatus">就绪：输入配对码后即可高速局域网直传 Mac。</div>
    </div>

    <div class="card">
      <div class="card-title"><span>⚡ 进阶：iPhone 每周固定一天连 Wi-Fi 自动同步（免签永不过期）</span></div>
      <div class="card-sub">
        第一次连接点上方红色按钮手动同步，之后用苹果官方自带的 <strong>「快捷指令」App → 自动化</strong>，设为<strong>每周固定一天（如每周日 21:00）</strong>连上家里 Wi-Fi 自动把近 8 天新照片发到下面专属接口：
      </div>
      <div class="code-box" id="shortcutUrlBox">完成上方配对后自动显示本机专属自动同步地址</div>
      <button class="btn btn-outline btn-sm" onclick="copyShortcutUrl()">复制本机专属自动同步地址</button>
      <div class="card-sub" style="margin-top:8px;">
        配置 3 步：打开「快捷指令」→ 点「+」→ ①「查找照片」（最近 8 天）→ ②「重复执行每一项」→ ③ 内放「获取 URL 内容」（粘贴上面地址，方法 <strong>POST</strong>，请求体选 <strong>文件 → 重复项目</strong>）→ 底部「自动化」选 <strong>每周日 21:00 · 立即运行</strong>！
      </div>
    </div>

    <div class="card">
      <div class="card-title"><span>3. 电脑家庭相册库状态</span><button class="btn btn-outline btn-sm" onclick="loadMacStatus()">刷新</button></div>
      <div class="card-sub" id="macSummary">等待配对验证…</div>
      <div id="devicesList"></div>
    </div>
  </section>

  <!-- TAB 2: 制作相册 (AGI对话) -->
  <section id="tabAlbum" class="page-chat">
    <div class="chat-header-strip">
      <div style="font-size:12px;color:var(--muted);" id="agiStats">Mac 本地 AI 视觉引擎就绪</div>
      <div style="display:flex;gap:6px;">
        <button class="btn btn-outline btn-sm" onclick="sendQuick('识别所有照片里的人物和场景')">AI 识人</button>
        <button class="btn btn-outline btn-sm" onclick="showCreations()">成品库</button>
      </div>
    </div>
    <div class="people-bar" id="peopleBar"></div>
    <div class="chat-list" id="chatList"></div>
    <div class="quick-prompts">
      <span class="q-chip" onclick="sendQuick('帮我做一个2026春节家庭团圆PDF相册')">🧧 2026春节团圆PDF</span>
      <span class="q-chip" onclick="sendQuick('把精选照片做成家庭回忆短视频')">🎬 回忆短视频MP4</span>
      <span class="q-chip" onclick="sendQuick('精选最清晰的9张做朋友圈九宫格拼图')">🖼️ 九宫格拼图</span>
      <span class="q-chip" onclick="sendQuick('识别所有照片里的人物和场景')">👨‍👩‍👧 识别人物场景</span>
      <span class="q-chip" onclick="sendQuick('做一个互动网页相册')">🌐 互动网页相册</span>
    </div>
    <div class="chat-composer">
      <input type="text" id="chatInput" placeholder="告诉 AGI 你想做什么相册…" onkeydown="if(event.key==='Enter')sendChat()">
      <button class="btn" id="sendBtn" onclick="sendChat()">发送</button>
    </div>
  </section>
</div>

<nav class="tabbar">
  <button class="tab-btn active" id="navSync" onclick="switchTab('sync')"><span class="ico">📲</span><span>相册同步</span></button>
  <button class="tab-btn" id="navAlbum" onclick="switchTab('album')"><span class="ico">✨</span><span>制作相册</span></button>
</nav>
<div class="toast" id="toast"></div>

<script>
const BASE = window.location.origin;
let macStats = null;
let chatLoaded = false;
let sending = false;

// Allow one-time pairing via URL hash (#code=xxx) without sending secret in HTTP query logs
(function consumeHashCode() {{
  const m = (window.location.hash || '').match(/code=([^&]+)/);
  if (m && m[1]) {{
    localStorage.setItem('agentos_ios_token', decodeURIComponent(m[1]));
    history.replaceState(null, '', window.location.pathname);
  }}
}})();

if (window.navigator.standalone) {{
  document.getElementById('a2hsBanner').style.display = 'none';
}}

function getToken() {{
  return (localStorage.getItem('agentos_ios_token') || '').trim();
}}

function saveTokenAndConnect() {{
  const val = document.getElementById('tokenInput').value.trim();
  if (!val) {{ toast('请输入家庭配对码'); return; }}
  localStorage.setItem('agentos_ios_token', val);
  updatePreview();
  loadMacStatus();
}}

function toast(msg) {{
  const el = document.getElementById('toast');
  el.textContent = msg; el.classList.add('show');
  clearTimeout(window._tt); window._tt = setTimeout(() => el.classList.remove('show'), 2800);
}}

function getDeviceId() {{
  let id = localStorage.getItem('agentos_ios_devid');
  if (!id) {{
    id = 'ios_' + Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
    localStorage.setItem('agentos_ios_devid', id);
  }}
  return id;
}}

function safeSeg(s) {{
  return (s || '').trim().replace(/[\\\\/:*?"<>|\\s]+/g, '_').replace(/^_+|_+$/g, '') || '家人iPhone';
}}

function pickLabel(lbl) {{
  document.getElementById('labelInput').value = lbl;
  updatePreview();
  toast('已设本机标签：' + lbl);
}}

function updatePreview() {{
  const label = document.getElementById('labelInput').value.trim() || '家人iPhone';
  const model = document.getElementById('modelInput').value.trim() || 'iPhone';
  const tok = getToken();
  localStorage.setItem('agentos_ios_label', label);
  localStorage.setItem('agentos_ios_model', model);
  const folder = `${{safeSeg(label)}}__${{safeSeg(model)}}`;
  document.getElementById('folderPreview').textContent = `电脑归档目录：按手机归档/${{folder}}/YYYY/YYYY-MM/`;
  document.getElementById('subHeader').textContent = `${{label}} · ${{model}}`;
  document.getElementById('shortcutUrlBox').textContent = tok
    ? `${{BASE}}/api/ios/shortcut-upload?token=${{encodeURIComponent(tok)}}&label=${{encodeURIComponent(label)}}&model=${{encodeURIComponent(model)}}&deviceId=${{encodeURIComponent(getDeviceId())}}`
    : '请先在顶部输入家庭配对码';
  document.querySelectorAll('#labelChips .chip').forEach(c => c.classList.toggle('active', c.textContent === label));
}}

function copyShortcutUrl() {{
  const tok = getToken();
  if (!tok) {{ toast('请先输入并保存家庭配对码'); return; }}
  const txt = document.getElementById('shortcutUrlBox').textContent;
  navigator.clipboard?.writeText(txt).then(() => toast('已复制快捷指令自动同步地址')).catch(() => toast('请长按黑框文字复制'));
}}

async function api(path, opts = {{}}) {{
  const tok = getToken();
  const headers = Object.assign({{ 'Authorization': 'Bearer ' + tok }}, opts.headers || {{}});
  const resp = await fetch(BASE + path, Object.assign({{}}, opts, {{ headers }}));
  return resp.json();
}}

async function uploadSelectedFiles(fileList) {{
  const tok = getToken();
  if (!tok) {{ toast('请先输入家庭配对码'); return; }}
  const files = Array.from(fileList || []);
  if (!files.length) return;
  const label = document.getElementById('labelInput').value.trim() || '家人iPhone';
  const model = document.getElementById('modelInput').value.trim() || 'iPhone';
  const devId = getDeviceId();
  const btn = document.getElementById('uploadBtn');
  btn.disabled = true;
  let okCnt = 0, dupCnt = 0, failCnt = 0;

  for (let i = 0; i < files.length; i++) {{
    const f = files[i];
    document.getElementById('syncStatus').textContent = `正在直传 Mac：${{i + 1}} / ${{files.length}}（${{f.name}}）…`;
    document.getElementById('progressBar').style.width = Math.round(((i + 1) / files.length) * 100) + '%';
    try {{
      const buf = await f.arrayBuffer();
      const resp = await fetch(BASE + '/api/photos/upload', {{
        method: 'POST',
        headers: {{
          'Authorization': 'Bearer ' + tok,
          'Content-Type': 'application/octet-stream',
          'X-Photo-Name': encodeURIComponent(f.name || ('ios_' + Date.now() + '.jpg')),
          'X-Photo-Relpath': encodeURIComponent('iPhone/Photos'),
          'X-Photo-Taken-Ms': String(f.lastModified || Date.now()),
          'X-Device-Id': encodeURIComponent(devId),
          'X-Device-Label': encodeURIComponent(label),
          'X-Device-Model': encodeURIComponent(model)
        }},
        body: buf
      }});
      const j = await resp.json();
      if (j.ok) {{ if (j.existed) dupCnt++; else okCnt++; }} else failCnt++;
    }} catch (e) {{
      failCnt++;
    }}
  }}
  btn.disabled = false;
  document.getElementById('filePicker').value = '';
  document.getElementById('syncStatus').textContent =
    `同步完成！新增 ${{okCnt}} 张，自动去重跳过 ${{dupCnt}} 张${{failCnt ? '，失败 ' + failCnt + ' 张' : ''}}。`;
  toast(`已同步 ${{okCnt}} 张新照片到 Mac`);
  loadMacStatus();
}}

function switchTab(tab) {{
  const isSync = tab === 'sync';
  document.getElementById('tabSync').classList.toggle('active', isSync);
  document.getElementById('tabAlbum').classList.toggle('active', !isSync);
  document.getElementById('navSync').classList.toggle('active', isSync);
  document.getElementById('navAlbum').classList.toggle('active', !isSync);
  if (!isSync) {{
    loadMacStatus();
    if (!chatLoaded) loadChat();
  }}
}}

async function loadMacStatus() {{
  const pill = document.getElementById('connPill');
  if (!getToken()) {{
    pill.className = 'pill'; pill.textContent = '待配对';
    document.getElementById('pairCard').style.display = 'block';
    return;
  }}
  try {{
    const res = await api('/api/status');
    if (!res.ok) {{
      pill.className = 'pill'; pill.textContent = '配对码错误';
      document.getElementById('pairCard').style.display = 'block';
      document.getElementById('macSummary').textContent = res.error || '配对码错误，请重新输入';
      return;
    }}
    macStats = res.stats;
    pill.className = 'pill ok'; pill.textContent = '已连 Mac';
    document.getElementById('pairCard').style.display = 'none';
    document.getElementById('macSummary').textContent =
      `固定目录：${{macStats.archiveRoot}}（共 ${{macStats.totalPhotos}} 张 · ${{macStats.totalMb}} MB）`;
    const devs = macStats.devices || [];
    document.getElementById('devicesList').innerHTML = devs.length
      ? devs.map(d => `<div class="dev-item"><div><strong style="color:var(--accent);">${{esc(d.deviceLabel)}}</strong> <span style="font-size:12px;color:var(--muted);">(${{esc(d.deviceModel)}})</span><div style="font-size:11px;color:var(--muted);">${{esc(d.folderName)}}</div></div><strong>${{d.photoCount}} 张</strong></div>`).join('')
      : '<div class="card-sub" style="margin-top:8px;">还没有照片同步过来，选几张试试吧！</div>';
    document.getElementById('agiStats').textContent =
      `Mac已存 ${{macStats.totalPhotos}} 张 · 识别 ${{macStats.analyzedPhotos}} 张 · ${{(macStats.people || []).length}} 位人物`;
    renderPeople(macStats.people || []);
  }} catch (e) {{
    pill.className = 'pill'; pill.textContent = '连接断开';
  }}
}}

function fileUrl(path) {{
  return BASE + path + (path.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(getToken());
}}

function renderPeople(people) {{
  const bar = document.getElementById('peopleBar');
  bar.innerHTML = people.slice(0, 12).map(p => {{
    const img = p.avatarUrl ? `<img src="${{fileUrl(p.avatarUrl)}}">` : '<span>👤</span>';
    return `<div class="person-pill" onclick="tapPerson('${{escAttr(p.name)}}')">${{img}}<span>${{esc(p.name)}} (${{p.faceCount}})</span></div>`;
  }}).join('');
}}

function tapPerson(name) {{
  const input = document.getElementById('chatInput');
  if (/^人物\\d+$/.test(name)) {{
    input.value = `把${{name}}命名为`; input.focus();
  }} else {{
    sendQuick(`用${{name}}的照片制作一本温情PDF相册`);
  }}
}}

async function loadChat() {{
  chatLoaded = true;
  const list = document.getElementById('chatList');
  list.innerHTML = '';
  try {{
    const res = await api('/api/chat/history');
    const msgs = (res.ok && res.messages && res.messages.length) ? res.messages : [{{
      role: 'assistant',
      content: '你好！我是 AgentOS相册 AGI ✨\\n照片同步到 Mac 本地后，点下方按钮即可在 iPhone 上直接指挥 Mac 制作春节 PDF 相册、回忆短视频 MP4、朋友圈九宫格拼图或识别人物场景！',
      meta: {{}}
    }}];
    msgs.forEach(appendBubble);
    list.scrollTop = list.scrollHeight;
  }} catch (e) {{}}
}}

function appendBubble(m) {{
  const list = document.getElementById('chatList');
  const div = document.createElement('div');
  div.className = 'bubble ' + (m.role === 'user' ? 'user' : 'assistant');
  div.textContent = m.content || '';
  const meta = m.meta || {{}};
  if (meta.photos && meta.photos.length) {{
    const g = document.createElement('div'); g.className = 'photo-grid';
    meta.photos.slice(0, 9).forEach(p => {{ const i = document.createElement('img'); i.src = fileUrl(p.thumbUrl); g.appendChild(i); }});
    div.appendChild(g);
  }}
  if (meta.creation) div.appendChild(buildCard(meta.creation));
  list.appendChild(div);
}}

function buildCard(c) {{
  const card = document.createElement('div'); card.className = 'artifact-card';
  const badge = c.kind === 'pdf' ? '📕 PDF相册' : c.kind === 'video' ? '🎬 回忆短视频' : c.kind === 'image' ? '🖼️ 高清拼图' : '🌐 互动网页';
  const url = fileUrl(c.downloadUrl);
  card.innerHTML = `<div class="artifact-head">${{badge}} · ${{esc(c.title)}}</div>
    <div class="artifact-desc">${{esc(c.summary)}}（${{c.sizeMb}} MB）</div>
    <div class="artifact-actions">
      <a class="btn btn-primary" href="${{url}}" target="_blank">预览打开</a>
      <a class="btn btn-outline" href="${{url}}" download="${{escAttr(c.filename)}}">下载保存</a>
    </div>`;
  return card;
}}

function showCreations() {{
  const list = document.getElementById('chatList');
  const cs = (macStats && macStats.creations) || [];
  const div = document.createElement('div'); div.className = 'bubble assistant';
  if (!cs.length) div.textContent = '成品库暂无文件，点下面按钮立刻生成第一本相册吧！';
  else {{ div.textContent = `电脑成品库（共 ${{cs.length}} 份）：`; cs.slice(0, 8).forEach(c => div.appendChild(buildCard(c))); }}
  list.appendChild(div); list.scrollTop = list.scrollHeight;
}}

function sendQuick(t) {{ document.getElementById('chatInput').value = t; sendChat(); }}

async function sendChat() {{
  if (sending) return;
  const input = document.getElementById('chatInput');
  const msg = input.value.trim();
  if (!msg) return;
  input.value = ''; sending = true;
  document.getElementById('sendBtn').textContent = '制作中…';
  appendBubble({{ role: 'user', content: msg, meta: {{}} }});
  const wait = document.createElement('div'); wait.className = 'bubble assistant';
  wait.textContent = '正在调用 Mac 本地视觉引擎与 AI 相册制作中…';
  const list = document.getElementById('chatList'); list.appendChild(wait); list.scrollTop = list.scrollHeight;
  try {{
    const res = await api('/api/chat', {{
      method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{ message: msg }})
    }});
    wait.remove();
    if (res.ok) {{
      appendBubble({{ role: 'assistant', content: res.reply, meta: res.meta || {{}} }});
      if (res.stats) {{ macStats = res.stats; renderPeople(macStats.people || []); }}
    }} else appendBubble({{ role: 'assistant', content: '失败：' + (res.error || '请确认已输入正确家庭配对码'), meta: {{}} }});
  }} catch (e) {{
    wait.remove(); appendBubble({{ role: 'assistant', content: '网络中断，请确认和 Mac 在同一 Wi-Fi', meta: {{}} }});
  }}
  sending = false; document.getElementById('sendBtn').textContent = '发送';
  list.scrollTop = list.scrollHeight;
}}

function esc(s) {{ return String(s || '').replace(/[&<>"']/g, c => ({{ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;' }}[c])); }}
function escAttr(s) {{ return String(s || '').replace(/\\\\/g, '\\\\\\\\').replace(/'/g, "\\\\'"); }}

document.getElementById('labelInput').value = localStorage.getItem('agentos_ios_label') || '妈妈';
document.getElementById('modelInput').value = localStorage.getItem('agentos_ios_model') || 'iPhone';
document.getElementById('tokenInput').value = getToken();
updatePreview();
loadMacStatus();
</script>
</body>
</html>"""


def render_family_hub_html(lan_ip: str, port: int, apk_filename: str, family_token: str = "", show_secret: bool = False) -> str:
    ios_url = f"http://{lan_ip}:{port}/ios"
    ios_direct_pair = f"{ios_url}#code={family_token}" if (show_secret and family_token) else ios_url
    apk_url = f"http://{lan_ip}:{port}/download/apk"
    secret_banner = (
        f"<div class='secret-box'><strong>🔐 本机家庭配对码（仅 Mac 本机可见）：</strong><code>{html.escape(family_token)}</code>"
        f"<br><small>iPhone 一键免输配对链接（用 Safari 打开自动配对，不经过日志）：<code>{html.escape(ios_direct_pair)}</code></small></div>"
        if (show_secret and family_token)
        else "<div class='secret-box'><strong>🔐 隐私保护已开启：</strong>为防止公共 Wi-Fi 旁人窥探，家庭配对码仅在 Mac 本机打开 <code>http://127.0.0.1:8793/family</code> 时显示。</div>"
    )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AgentOS相册 · 过年全家装机中心</title>
<style>
body{{margin:0;background:#F8F7F4;color:#1D1D1F;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;padding:24px 16px}}
.wrap{{max-width:760px;margin:0 auto}}
h1{{font-size:26px;margin:0 0 8px}}p.sub{{color:#6E6E73;margin:0 0 16px;font-size:14px}}
.secret-box{{background:#FFF6E6;border:1px solid #F3D9A4;border-radius:14px;padding:12px 14px;margin-bottom:16px;font-size:13px;line-height:1.6;word-break:break-all}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}}
.card{{background:#fff;border:1px solid #E8E5DF;border-radius:20px;padding:20px;box-shadow:0 4px 16px rgba(0,0,0,.04)}}
.card h2{{margin:0 0 8px;font-size:18px}}.card p{{color:#555;font-size:13px;line-height:1.6}}
.btn{{display:inline-block;margin-top:12px;background:#C83E37;color:#fff;text-decoration:none;font-weight:700;padding:12px 18px;border-radius:12px}}
.url{{margin-top:10px;padding:8px 10px;border-radius:10px;background:#F5F3EE;font-family:ui-monospace,monospace;font-size:12px;word-break:break-all}}
</style></head><body><div class="wrap">
<h1>🏮 AgentOS相册 · 全家手机一键装机</h1>
<p class="sub">只要家人手机与你的 Mac 连在同一个 Wi-Fi，打开对应入口即可自动归档照片并 AI 制作全家相册。</p>
{secret_banner}
<div class="grid">
  <div class="card">
    <h2>🍎 苹果 iPhone（免签名 · 永不过期）</h2>
    <p>用 iPhone 自带 <strong>Safari</strong> 打开下方链接，输入一次配对码后点「分享 ⬆️ → 添加到主屏幕」即变成桌面 App。</p>
    <a class="btn" href="{html.escape(ios_direct_pair)}">打开 iPhone 桌面版</a>
    <div class="url">{html.escape(ios_url)}</div>
  </div>
  <div class="card">
    <h2>🤖 安卓手机（华为/小米/OPPO/vivo）</h2>
    <p>安卓手机下载安装 <strong>{html.escape(apk_filename)}</strong>（已内置本机配对码，装好选标签即可首次手动同步 + 每周自动同步）。</p>
    <a class="btn" href="{html.escape(apk_url)}">下载安卓 APK</a>
    <div class="url">{html.escape(apk_url)}</div>
  </div>
</div>
</div></body></html>"""
