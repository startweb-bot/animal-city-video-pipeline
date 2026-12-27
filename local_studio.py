#!/usr/bin/env python3
"""
聊斋志异 · 国漫 2D 水墨皮影骨骼动画 & AI 图生视频抖音工作室（Local Douyin Studio）。

在你自己电脑上运行：
  python local_studio.py
浏览器将自动打开 http://127.0.0.1:8787 ：
  1) 60fps 浏览器实时预演 2D 水墨骨骼动画（无需等渲染即可先看角色动作）
  2) 选择「国漫 2D 水墨骨骼动画 (puppet)」或「AI 图生视频 (i2v)」一键出片
  3) 一键启动独立真实 Chrome（CDP 模式）扫码登录抖音，避免二维码异常
  4) 预览 demos/ 与 output/ 成品，编辑文案话题并一键上传到抖音创作者后台
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent
BUNDLE_ROOTS = [ROOT_DIR / "demos", ROOT_DIR / "output"]
STAGE_HTML = ROOT_DIR / "pipeline" / "puppet_stage.html"

JOB_LOCK = threading.Lock()
CURRENT_PROC: Any = None
CURRENT_JOB: Dict[str, Any] = {
    "running": False,
    "name": "",
    "status": "idle",
    "exit_code": None,
    "logs": [],
}


def stop_current_job() -> bool:
    global CURRENT_PROC
    with JOB_LOCK:
        proc = CURRENT_PROC
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
            CURRENT_JOB["logs"].append("🛑 已手动停止当前任务。")
        CURRENT_PROC = None
        CURRENT_JOB["running"] = False
        CURRENT_JOB["status"] = "stopped"
    return True


def scan_bundles() -> List[Dict[str, Any]]:
    bundles: List[Dict[str, Any]] = []
    for base in BUNDLE_ROOTS:
        if not base.exists():
            continue
        for meta_file in sorted(base.glob("*/meta.json")):
            bdir = meta_file.parent
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            rel = bdir.relative_to(ROOT_DIR).as_posix()
            video_file = bdir / meta.get("video_file", "video.mp4")
            cover_file = bdir / meta.get("cover_file", "cover.jpg")
            if not video_file.exists():
                continue
            bundles.append(
                {
                    "id": rel,
                    "source": base.name,
                    "slug": meta.get("slug", bdir.name),
                    "story_name": meta.get("story_name", bdir.name),
                    "title": meta.get("title", bdir.name),
                    "caption": meta.get("caption", ""),
                    "hashtags": meta.get("hashtags", []),
                    "duration_seconds": meta.get("duration_seconds", 0),
                    "resolution": meta.get("resolution", "1080x1920"),
                    "aigc_declared": meta.get("aigc_declared", True),
                    "size_mb": round(video_file.stat().st_size / (1024 * 1024), 2),
                    "video_url": f"/files/{urllib.parse.quote(rel + '/' + video_file.name)}",
                    "cover_url": f"/files/{urllib.parse.quote(rel + '/' + cover_file.name)}"
                    if cover_file.exists()
                    else "",
                }
            )
    return bundles


def list_episodes() -> List[str]:
    ep_dir = ROOT_DIR / "episodes"
    return sorted(p.stem for p in ep_dir.glob("*.json")) if ep_dir.exists() else []


def build_preview_timeline(episode_name: str) -> Dict[str, Any]:
    from pipeline.image_generator import resolve_cover_image, resolve_scene_images
    from pipeline.puppet_renderer import _file_to_data_uri
    from pipeline.script_generator import load_episode_from_file
    from pipeline.tts_engine import allocate_caption_timings, split_chinese_captions

    ep = load_episode_from_file(episode_name)
    art_dir = ROOT_DIR / "output" / ep.slug / "storyboard_art"
    scene_images = resolve_scene_images(ep, art_dir, offline_art=True)
    cover_src = resolve_cover_image(ep, scene_images)

    scenes_out = []
    cursor = 0.0
    for sc in ep.scenes:
        dur = max(6.0, min(14.0, len(sc.narration) / 4.6 + 1.0))
        chunks = split_chinese_captions(sc.narration)
        caps = allocate_caption_timings(chunks, dur)
        scenes_out.append(
            {
                "spec": {
                    "id": sc.id,
                    "chapter_tag": sc.chapter_tag,
                    "animation_type": sc.animation_type,
                    "image_url": _file_to_data_uri(scene_images.get(sc.id)),
                    "layout": sc.layout,
                    "atmosphere": sc.atmosphere,
                    "mood": sc.mood,
                    "accent_color": sc.accent_color,
                    "overlay": sc.overlay,
                },
                "start": round(cursor, 3),
                "duration": round(dur, 3),
                "captions": [
                    {"text": c.text, "start": round(c.start, 3), "end": round(c.end, 3)}
                    for c in caps
                ],
            }
        )
        cursor += dur
    return {
        "episode": {
            "slug": ep.slug,
            "series_tag": ep.series_tag,
            "story_name": ep.story_name,
            "seal_text": ep.seal_text,
            "title": ep.title,
            "cover_title": ep.cover_title,
            "cover_subtitle": ep.cover_subtitle,
            "cover_badge": ep.cover_badge,
            "cover_image_url": _file_to_data_uri(cover_src),
        },
        "total_duration": round(cursor, 3),
        "scenes": scenes_out,
    }


def start_background_job(name: str, cmd: List[str]) -> bool:
    with JOB_LOCK:
        if CURRENT_JOB["running"]:
            return False
        CURRENT_JOB["running"] = True
        CURRENT_JOB["name"] = name
        CURRENT_JOB["status"] = "running"
        CURRENT_JOB["exit_code"] = None
        CURRENT_JOB["logs"] = [f"$ {' '.join(cmd)}"]

    def _worker() -> None:
        global CURRENT_PROC
        try:
            import os

            env = dict(os.environ)
            env["PYTHONUNBUFFERED"] = "1"
            proc = subprocess.Popen(
                cmd,
                cwd=str(ROOT_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
            )
            with JOB_LOCK:
                CURRENT_PROC = proc
            assert proc.stdout is not None
            for line in proc.stdout:
                with JOB_LOCK:
                    CURRENT_JOB["logs"].append(line.rstrip("\n"))
                    if len(CURRENT_JOB["logs"]) > 400:
                        CURRENT_JOB["logs"] = CURRENT_JOB["logs"][-400:]
            rc = proc.wait()
            with JOB_LOCK:
                CURRENT_PROC = None
                CURRENT_JOB["running"] = False
                CURRENT_JOB["exit_code"] = rc
                CURRENT_JOB["status"] = "done" if rc == 0 else "error"
        except Exception as exc:
            with JOB_LOCK:
                CURRENT_PROC = None
                CURRENT_JOB["logs"].append(f"[ERROR] {exc}")
                CURRENT_JOB["running"] = False
                CURRENT_JOB["exit_code"] = 1
                CURRENT_JOB["status"] = "error"

    threading.Thread(target=_worker, daemon=True).start()
    return True


STUDIO_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>聊斋志异 · 国漫水墨皮影动画工作室</title>
  <style>
    :root { --bg:#0a0e14; --card:#111720; --border:#2a3542; --crimson:#c83e37; --gold:#d8b882; --jade:#5fb6b8; --text:#f4eee2; --muted:#9aa5b1; }
    * { box-sizing: border-box; }
    body { margin:0; font-family:"Noto Serif SC","Songti SC","PingFang SC","Microsoft YaHei",serif; background:radial-gradient(circle at 18% 8%, #16222c 0%, var(--bg) 52%); color:var(--text); min-height:100vh; }
    header { padding:20px 28px; border-bottom:1px solid var(--border); display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:14px; background:rgba(12,16,22,.92); backdrop-filter:blur(8px); }
    h1 { margin:0; font-size:21px; display:flex; align-items:center; gap:12px; letter-spacing:1px; }
    .seal { display:inline-block; background:var(--crimson); color:#faf2e6; font-size:12px; padding:3px 8px; border-radius:4px; border:1px solid rgba(244,198,146,.55); font-weight:700; }
    .pill { font-size:12px; padding:3px 10px; border-radius:99px; background:rgba(95,182,184,.12); color:var(--jade); border:1px solid rgba(95,182,184,.4); font-family:sans-serif; }
    .toolbar { display:flex; flex-wrap:wrap; gap:10px; align-items:center; }
    input, select, textarea { background:#0b1017; color:var(--text); border:1px solid var(--border); border-radius:8px; padding:8px 12px; font-size:13px; font-family:sans-serif; }
    button { cursor:pointer; border:none; border-radius:8px; padding:9px 15px; font-weight:600; font-size:13px; transition:.15s; font-family:sans-serif; }
    .btn-primary { background:var(--crimson); color:#fcf5ea; border:1px solid rgba(244,198,146,.35); }
    .btn-primary:hover { filter:brightness(1.1); }
    .btn-secondary { background:#18212c; color:var(--text); border:1px solid var(--border); }
    .btn-secondary:hover { border-color:var(--gold); }
    main { max-width:1280px; margin:22px auto; padding:0 22px 60px; display:grid; grid-template-columns: 1fr 390px; gap:20px; }
    @media (max-width: 980px) { main { grid-template-columns: 1fr; } }
    .panel { background:var(--card); border:1px solid var(--border); border-radius:14px; padding:18px; box-shadow:0 12px 32px rgba(0,0,0,.35); }
    .panel h2 { margin:0 0 14px; font-size:16px; display:flex; justify-content:space-between; align-items:center; color:var(--gold); letter-spacing:.5px; }
    .bundles { display:grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap:16px; }
    .bcard { background:#0d131b; border:1px solid var(--border); border-radius:12px; padding:14px; display:flex; flex-direction:column; gap:10px; }
    .bhead { display:flex; gap:12px; }
    .bhead video { width:126px; height:224px; border-radius:8px; background:#000; object-fit:cover; flex-shrink:0; border:1px solid #354150; }
    .bmeta { flex:1; display:flex; flex-direction:column; gap:8px; min-width:0; }
    .bmeta label { font-size:11px; color:var(--muted); display:block; margin-bottom:2px; font-family:sans-serif; }
    .bmeta input, .bmeta textarea { width:100%; font-size:12px; padding:6px 8px; }
    .bmeta textarea { resize:vertical; min-height:54px; }
    .bactions { display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin-top:4px; }
    .tag { font-size:11px; color:var(--muted); font-family:sans-serif; }
    .logbox { background:#070a0f; border:1px solid var(--border); border-radius:10px; padding:12px; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; line-height:1.5; height:420px; overflow:auto; white-space:pre-wrap; color:#d2dce6; }
    .tip { font-size:12px; color:var(--muted); line-height:1.65; margin-top:10px; font-family:sans-serif; }
    .row { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:10px; }
  </style>
</head>
<body>
<header>
  <h1><span class="seal">聊斋志异</span> 国漫 2D 水墨皮影骨骼动画工作室 <span id="cdpBadge" class="pill">真实 Chrome 未启动</span></h1>
  <div class="toolbar">
    <input id="account" value="default" style="width:95px" title="账号别名" placeholder="账号别名" />
    <button class="btn-primary" onclick="launchRealChrome()">🌐 1. 打开真实 Chrome 登录抖音</button>
    <input id="cdpUrl" value="" style="width:190px" placeholder="CDP: http://127.0.0.1:9222" />
    <select id="channel" title="备选浏览器通道">
      <option value="chrome">本机 Chrome</option>
      <option value="msedge">本机 Edge</option>
      <option value="">Playwright Chromium</option>
    </select>
    <button class="btn-secondary" onclick="runCheck()">检查登录态</button>
  </div>
</header>

<main>
  <div style="display:flex;flex-direction:column;gap:18px;">
    <section class="panel">
      <h2>🎭 一键生成水墨骨骼动画 / AI 图生视频</h2>
      <div class="row">
        <select id="episodeSelect"></select>
        <select id="modeSelect" title="渲染引擎模式">
          <option value="puppet">国漫 2D 水墨皮影骨骼动画（推荐 · 零额外API）</option>
          <option value="i2v">AI 图生视频 I2V（需 VIDEO_API_KEY: Wan2.1/即梦/可灵）</option>
          <option value="storybook">2.5D 静态原画推拉绘本</option>
        </select>
        <select id="voiceSelect" title="说书人配音音色">
          <option value="zh-CN-YunjianNeural">云健（深沉说书男声）</option>
          <option value="zh-CN-YunxiNeural">云希（叙事男声）</option>
          <option value="zh-CN-XiaoxiaoNeural">晓晓（细腻女声）</option>
        </select>
      </div>
      <div class="row">
        <button class="btn-primary" onclick="runGenerate('episode')">🎬 渲染导出 MP4 成品</button>
        <button class="btn-secondary" onclick="openLivePreview()">⚡ 浏览器 60fps 实时动画预演</button>
      </div>
      <div class="row">
        <input id="topicInput" style="flex:1" placeholder="或输入任意聊斋篇目（需配置 LLM_API_KEY），如：画壁 / 聂小倩 / 促织" />
        <button class="btn-secondary" onclick="runGenerate('topic')">AI 自动编剧+动画出片</button>
      </div>
    </section>

    <section class="panel">
      <h2>🏮 成品视频库（可直接预览并一键上传到抖音） <button class="btn-secondary" onclick="loadBundles()">刷新列表</button></h2>
      <div id="bundles" class="bundles"></div>
    </section>
  </div>

  <aside class="panel" style="height:fit-content;position:sticky;top:18px;">
    <h2>📜 实时运行日志 <span style="display:flex;gap:8px;align-items:center;"><span id="jobStatus" class="pill">空闲</span><button class="btn-secondary" style="padding:4px 10px;font-size:12px;" onclick="stopJob()">停止</button></span></h2>
    <div id="logs" class="logbox">点击「⚡ 浏览器 60fps 实时动画预演」可立刻观看 2D 水墨骨骼动画；点击右上角启动真实 Chrome 登录抖音后即可一键上传《画皮》成品！</div>
    <div class="tip">
      <b>双模式动画说明：</b><br/>
      • <b>2D 水墨皮影骨骼动画 (puppet)</b>：角色行走、提灯摆动、美人回眸鬼影、破窗推镜动态画皮、拂尘碎门桃木剑斩妖，完全本地零成本运行。<br/>
      • <b>AI 图生视频 (i2v)</b>：设置环境变量 <code>VIDEO_API_KEY</code> 与 <code>VIDEO_API_PROVIDER</code>（<code>siliconflow</code> / <code>volcengine</code> / <code>kling</code>）即可切换真实 AI 视频模型。
    </div>
  </aside>
</main>

<script>
async function api(path, body=null) {
  const opts = body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {};
  const r = await fetch(path, opts);
  return r.json();
}

function getAuthOpts() {
  return {
    account: document.getElementById('account').value.trim() || 'default',
    channel: document.getElementById('channel').value,
    cdp_url: document.getElementById('cdpUrl').value.trim()
  };
}

function openLivePreview() {
  const ep = document.getElementById('episodeSelect').value || 'huapi';
  window.open(`/preview?preview=1&episode=${encodeURIComponent(ep)}`, '_blank');
}

async function launchRealChrome() {
  const res = await api('/api/launch_chrome', {account: document.getElementById('account').value.trim() || 'default', port: 9222});
  if (res.ok) {
    document.getElementById('cdpUrl').value = res.cdp_url;
    document.getElementById('logs').textContent = '✅ ' + res.message;
    pollCdp();
  } else {
    alert('❌ ' + res.error);
  }
}

async function pollCdp() {
  try {
    const r = await api('/api/cdp_status');
    const b = document.getElementById('cdpBadge');
    if (r.alive) {
      b.textContent = '🟢 真实 Chrome 已就绪 (9222)';
      if (!document.getElementById('cdpUrl').value.trim()) {
        document.getElementById('cdpUrl').value = r.cdp_url;
      }
    } else {
      b.textContent = '⚪ 真实 Chrome 未启动';
    }
  } catch (e) {}
}

async function loadEpisodes() {
  const data = await api('/api/episodes');
  const sel = document.getElementById('episodeSelect');
  sel.innerHTML = data.episodes.map(e => `<option value="${e}">内置聊斋剧本：${e}</option>`).join('');
}

async function loadBundles() {
  const data = await api('/api/bundles');
  const box = document.getElementById('bundles');
  if (!data.bundles.length) {
    box.innerHTML = '<div class="tag">暂无成品视频，请先点击上方按钮生成。</div>';
    return;
  }
  box.innerHTML = data.bundles.map((b, i) => `
    <div class="bcard" data-id="${b.id}">
      <div class="bhead">
        <video src="${b.video_url}" poster="${b.cover_url}" controls preload="metadata"></video>
        <div class="bmeta">
          <div class="tag">${b.id} · ${b.duration_seconds}s · ${b.size_mb} MB</div>
          <div>
            <label>作品标题（≤30字）</label>
            <input id="t_${i}" value="${b.title.replace(/"/g,'&quot;')}" />
          </div>
          <div>
            <label>作品简介</label>
            <textarea id="c_${i}">${b.caption}</textarea>
          </div>
          <div>
            <label>话题标签（逗号分隔）</label>
            <input id="h_${i}" value="${(b.hashtags||[]).join(', ')}" />
          </div>
          <div>
            <label>定时发布（可选，如 2026-12-28 20:00）</label>
            <input id="s_${i}" placeholder="留空则默认草稿/手动发布" />
          </div>
        </div>
      </div>
      <div class="bactions">
        <button class="btn-secondary" onclick="saveMeta('${b.id}', ${i})">保存文案修改</button>
        <button class="btn-primary" onclick="uploadBundle('${b.id}', ${i})">🚀 上传到抖音创作者后台</button>
      </div>
    </div>
  `).join('');
}

async function saveMeta(bundleId, i, silent=false) {
  const payload = {
    bundle_id: bundleId,
    title: document.getElementById('t_'+i).value,
    caption: document.getElementById('c_'+i).value,
    hashtags: document.getElementById('h_'+i).value.split(/[,，]/).map(s=>s.trim()).filter(Boolean)
  };
  const res = await api('/api/save_meta', payload);
  if (!silent) alert(res.ok ? '✅ 已保存文案配置' : ('❌ 保存失败: ' + res.error));
}

async function runCheck() {
  const res = await api('/api/check', getAuthOpts());
  if (!res.ok) alert(res.error);
}

async function stopJob() {
  await api('/api/stop_job', {});
  pollStatus();
}

async function runGenerate(modeType) {
  const voice = document.getElementById('voiceSelect').value;
  const renderMode = document.getElementById('modeSelect').value;
  const payload = modeType === 'episode'
    ? {episode: document.getElementById('episodeSelect').value, voice, mode: renderMode}
    : {topic: document.getElementById('topicInput').value.trim(), voice, mode: renderMode};
  if (modeType === 'topic' && !payload.topic) return alert('请先输入聊斋篇目或志怪主题');
  const res = await api('/api/generate', payload);
  if (!res.ok) alert(res.error);
}

async function uploadBundle(bundleId, i) {
  await saveMeta(bundleId, i, true);
  const res = await api('/api/upload', {
    ...getAuthOpts(),
    bundle_id: bundleId,
    schedule: document.getElementById('s_'+i).value.trim()
  });
  if (!res.ok) alert(res.error);
}

let wasRunning = false;
async function pollStatus() {
  try {
    const s = await api('/api/job');
    const st = document.getElementById('jobStatus');
    st.textContent = s.running ? `运行中: ${s.name}` : (s.status === 'done' ? '完成' : s.status === 'error' ? '异常' : '空闲');
    const lb = document.getElementById('logs');
    if (s.logs && s.logs.length) {
      lb.textContent = s.logs.join('\\n');
      lb.scrollTop = lb.scrollHeight;
    }
    if (wasRunning && !s.running) loadBundles();
    wasRunning = s.running;
  } catch (e) {}
}

loadEpisodes();
loadBundles();
pollCdp();
setInterval(pollStatus, 1200);
setInterval(pollCdp, 3000);
</script>
</body>
</html>
"""


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, obj: Dict[str, Any], code: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            body = STUDIO_HTML.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/preview":
            body = STAGE_HTML.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/preview_timeline":
            qs = urllib.parse.parse_qs(parsed.query)
            ep = (qs.get("episode") or ["huapi"])[0]
            try:
                tl = build_preview_timeline(ep)
                self._send_json({"ok": True, "timeline": tl})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
            return

        if path == "/api/bundles":
            self._send_json({"ok": True, "bundles": scan_bundles()})
            return

        if path == "/api/episodes":
            self._send_json({"ok": True, "episodes": list_episodes()})
            return

        if path == "/api/job":
            with JOB_LOCK:
                self._send_json(dict(CURRENT_JOB))
            return

        if path == "/api/cdp_status":
            alive = False
            try:
                with urllib.request.urlopen("http://127.0.0.1:9222/json/version", timeout=0.8) as resp:
                    alive = resp.status == 200
            except Exception:
                alive = False
            self._send_json({"ok": True, "alive": alive, "cdp_url": "http://127.0.0.1:9222"})
            return

        if path.startswith("/files/"):
            rel = urllib.parse.unquote(path[len("/files/") :])
            target = (ROOT_DIR / rel).resolve()
            allowed = any(str(target).startswith(str(r.resolve())) for r in BUNDLE_ROOTS)
            if not allowed or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            ctype, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            self.wfile.write(data)
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        data = self._read_json()
        py = sys.executable

        if path == "/api/stop_job":
            stop_current_job()
            self._send_json({"ok": True})
            return

        if path == "/api/launch_chrome":
            from uploader.douyin_uploader import launch_real_chrome

            port = int(data.get("port", 9222))
            ok, msg = launch_real_chrome(port=port, account=data.get("account", "default"))
            if ok:
                self._send_json({"ok": True, "cdp_url": f"http://127.0.0.1:{port}", "message": msg})
            else:
                self._send_json({"ok": False, "error": msg})
            return

        if path == "/api/save_meta":
            bid = data.get("bundle_id", "")
            bdir = (ROOT_DIR / bid).resolve()
            meta_file = bdir / "meta.json"
            if not meta_file.exists():
                self._send_json({"ok": False, "error": "找不到 meta.json"}, 404)
                return
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            meta["title"] = data.get("title", meta.get("title", ""))
            meta["caption"] = data.get("caption", meta.get("caption", ""))
            meta["hashtags"] = data.get("hashtags", meta.get("hashtags", []))
            meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            self._send_json({"ok": True})
            return

        if path in ("/api/login", "/api/check"):
            flag = "--login" if path == "/api/login" else "--check"
            cmd = [py, "uploader/douyin_uploader.py", flag, "--account", data.get("account", "default")]
            if data.get("channel"):
                cmd += ["--chrome-channel", data["channel"]]
            if data.get("cdp_url"):
                cmd += ["--cdp-url", data["cdp_url"]]
            ok = start_background_job("抖音扫码登录" if flag == "--login" else "检查抖音登录态", cmd)
            self._send_json({"ok": ok, "error": "" if ok else "已有任务正在运行，请等待当前任务完成。"})
            return

        if path == "/api/generate":
            cmd = [py, "run_pipeline.py", "--mode", data.get("mode", "puppet")]
            if data.get("topic"):
                cmd += ["--topic", data["topic"]]
            else:
                cmd += ["--episode", data.get("episode", "huapi")]
            if data.get("voice"):
                cmd += ["--voice", data["voice"]]
            ok = start_background_job("渲染聊斋动画", cmd)
            self._send_json({"ok": ok, "error": "" if ok else "已有任务正在运行，请等待当前任务完成。"})
            return

        if path == "/api/upload":
            bid = data.get("bundle_id", "")
            cmd = [
                py,
                "uploader/douyin_uploader.py",
                "--upload",
                bid,
                "--account",
                data.get("account", "default"),
                "--draft",
                "--non-interactive",
            ]
            if data.get("channel"):
                cmd += ["--chrome-channel", data["channel"]]
            if data.get("cdp_url"):
                cmd += ["--cdp-url", data["cdp_url"]]
            if data.get("schedule"):
                cmd += ["--schedule", data["schedule"]]
            ok = start_background_job(f"上传抖音: {bid}", cmd)
            self._send_json({"ok": ok, "error": "" if ok else "已有任务正在运行，请等待当前任务完成。"})
            return

        self.send_error(HTTPStatus.NOT_FOUND)


def main() -> int:
    parser = argparse.ArgumentParser(description="启动聊斋志异水墨动画本机抖音工作室")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}"
    server = ThreadingHTTPServer(("127.0.0.1", args.port), StudioHandler)
    print(f"🏮 聊斋志异水墨皮影动画工作室已启动: {url}")
    print("   按 Ctrl+C 停止服务。")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止服务。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
