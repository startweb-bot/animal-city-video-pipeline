#!/usr/bin/env python3
"""
动物城儿童动画 · 本地可视化创作与抖音一键上传工作室（Local Studio）。

在你自己电脑上运行：
  python local_studio.py
浏览器将自动打开 http://127.0.0.1:8787 ：
  1) 查看原创动物城角色圣经（小兔米粒 / 小狐狸阿橘 / 大熊咚咚大叔）
  2) 60fps 浏览器实时预演动物城动画，或一键导出 1080x1920 成品（自动接入即梦/可灵/Wan2.1）
  3) 一键启动独立真实 Chrome（CDP 9222 端口）扫码登录抖音
  4) 预览成品视频、修改抖音标题/简介/话题/定时发布，一键上传到抖音创作者后台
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
STAGE_HTML = ROOT_DIR / "pipeline" / "kids_stage.html"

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
                    "lesson_topic": meta.get("lesson_topic", bdir.name),
                    "title": meta.get("title", bdir.name),
                    "caption": meta.get("caption", ""),
                    "hashtags": meta.get("hashtags", []),
                    "duration_seconds": meta.get("duration_seconds", 0),
                    "render_mode": meta.get("render_mode", "cartoon_preview"),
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
    from pipeline.compositor import _file_to_data_uri
    from pipeline.image_generator import resolve_pixar_keyframes
    from pipeline.schema import load_cast_bible
    from pipeline.script_generator import load_episode_from_file
    from pipeline.tts_engine import split_kids_captions

    ep = load_episode_from_file(episode_name)
    cast = load_cast_bible()
    chars = cast.get("characters", {})
    scene_images = resolve_pixar_keyframes(ep, cast, ROOT_DIR / "output" / ep.slug / "pixar_keyframes")

    scenes_out = []
    cursor = 0.0
    for sc in ep.scenes:
        caps = []
        l_cur = 0.0
        for line in sc.dialogues:
            cinfo = chars.get(line.speaker, chars.get("narrator", {}))
            dur = max(2.2, len(line.text) / 4.4 + 0.55)
            chunks = split_kids_captions(line.text)
            w_tot = sum(max(2, len(c)) for c in chunks)
            u_cur = l_cur + 0.05
            usable = max(0.5, dur - 0.35)
            for ch in chunks:
                sd = usable * (max(2, len(ch)) / w_tot)
                caps.append(
                    {
                        "speaker": line.speaker,
                        "speaker_name": cinfo.get("name", "旁白"),
                        "badge_emoji": cinfo.get("badge_emoji", "✨"),
                        "badge_color": cinfo.get("badge_color", "#2EA3F2"),
                        "text": ch,
                        "start": round(u_cur, 3),
                        "end": round(u_cur + sd, 3),
                    }
                )
                u_cur += sd
            l_cur += dur
        scene_dur = max(5.0, l_cur)
        scenes_out.append(
            {
                "spec": {
                    "id": sc.id,
                    "chapter_tag": sc.chapter_tag,
                    "scene_action": sc.scene_action,
                    "characters": sc.characters,
                    "image_url": _file_to_data_uri(scene_images.get(sc.id)),
                    "accent_color": sc.accent_color,
                    "overlay": sc.overlay,
                },
                "start": round(cursor, 3),
                "duration": round(scene_dur, 3),
                "captions": caps,
            }
        )
        cursor += scene_dur
    return {
        "episode": {
            "slug": ep.slug,
            "series_tag": ep.series_tag,
            "episode_num": ep.episode_num,
            "lesson_topic": ep.lesson_topic,
            "title": ep.title,
            "cover_title": ep.cover_title,
            "cover_subtitle": ep.cover_subtitle,
            "cover_badge": ep.cover_badge,
            "safety_tips": ep.safety_tips,
            "cta_text": ep.cta_text,
            "cover_image_url": "",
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
  <title>🐾 动物城儿童动画工作室 · Local Studio</title>
  <style>
    :root { --bg:#eef7ff; --card:#ffffff; --border:#d4e6f8; --primary:#ff7a33; --sky:#2ea3f2; --mint:#2ec4b6; --text:#183252; --muted:#5f7896; }
    * { box-sizing: border-box; }
    body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif; background:linear-gradient(160deg,#dff1ff 0%,#fff9ee 100%); color:var(--text); min-height:100vh; }
    header { padding:18px 28px; border-bottom:2px solid var(--border); display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:14px; background:rgba(255,255,255,.92); backdrop-filter:blur(8px); }
    h1 { margin:0; font-size:20px; display:flex; align-items:center; gap:10px; }
    .badge { background:var(--primary); color:#fff; font-size:12px; padding:4px 10px; border-radius:99px; font-weight:700; }
    .pill { font-size:12px; padding:4px 11px; border-radius:99px; background:#e7f6ff; color:#1875b8; border:1px solid #b5e0ff; font-weight:600; }
    .toolbar { display:flex; flex-wrap:wrap; gap:10px; align-items:center; }
    input, select, textarea { background:#f8fbff; color:var(--text); border:1.5px solid var(--border); border-radius:10px; padding:8px 12px; font-size:13px; }
    button { cursor:pointer; border:none; border-radius:10px; padding:9px 16px; font-weight:700; font-size:13px; transition:.15s; }
    .btn-primary { background:var(--primary); color:#fff; }
    .btn-primary:hover { filter:brightness(1.06); }
    .btn-sky { background:var(--sky); color:#fff; }
    .btn-secondary { background:#eef5fc; color:var(--text); border:1.5px solid var(--border); }
    main { max-width:1280px; margin:22px auto; padding:0 22px 60px; display:grid; grid-template-columns: 1fr 390px; gap:20px; }
    @media (max-width: 980px) { main { grid-template-columns: 1fr; } }
    .panel { background:var(--card); border:1.5px solid var(--border); border-radius:18px; padding:18px; box-shadow:0 10px 28px rgba(24,50,82,.07); }
    .panel h2 { margin:0 0 14px; font-size:16px; display:flex; justify-content:space-between; align-items:center; }
    .cast-row { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:10px; margin-bottom:14px; }
    .cast-card { background:#f8fbff; border:1.5px solid var(--border); border-radius:12px; padding:10px 12px; font-size:12px; }
    .cast-card b { font-size:14px; display:block; margin-bottom:3px; }
    .bundles { display:grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap:16px; }
    .bcard { background:#f9fcff; border:1.5px solid var(--border); border-radius:14px; padding:14px; display:flex; flex-direction:column; gap:10px; }
    .bhead { display:flex; gap:12px; }
    .bhead video { width:126px; height:224px; border-radius:10px; background:#000; object-fit:cover; flex-shrink:0; border:2px solid #ffd88a; }
    .bmeta { flex:1; display:flex; flex-direction:column; gap:8px; min-width:0; }
    .bmeta label { font-size:11px; color:var(--muted); display:block; margin-bottom:2px; font-weight:600; }
    .bmeta input, .bmeta textarea { width:100%; font-size:12px; padding:6px 8px; }
    .bmeta textarea { resize:vertical; min-height:54px; }
    .bactions { display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin-top:4px; }
    .tag { font-size:11px; color:var(--muted); }
    .logbox { background:#112238; border:1.5px solid #264266; border-radius:12px; padding:12px; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; line-height:1.5; height:420px; overflow:auto; white-space:pre-wrap; color:#d9ebff; }
    .tip { font-size:12px; color:var(--muted); line-height:1.65; margin-top:10px; }
    .row { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:10px; }
  </style>
</head>
<body>
<header>
  <h1><span class="badge">🐾 动物城动画</span> 儿童安全与好习惯 9:16 抖音工作室 <span id="cdpBadge" class="pill">真实 Chrome 未启动</span></h1>
  <div class="toolbar">
    <input id="account" value="default" style="width:95px" placeholder="账号别名" />
    <button class="btn-primary" onclick="launchRealChrome()">🌐 1. 打开真实 Chrome 登录抖音</button>
    <input id="cdpUrl" value="" style="width:190px" placeholder="CDP: http://127.0.0.1:9222" />
    <select id="channel">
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
      <h2>🎬 动物城角色档案 & 一键出片</h2>
      <div class="cast-row">
        <div class="cast-card"><b>🐰 米粒（小兔安全官）</b>音色：晓伊卡通女声<br/>天蓝安全背心 · 热情温柔</div>
        <div class="cast-card"><b>🦊 阿橘（机灵小狐狸）</b>音色：云夏卡通男童<br/>薄荷绿卫衣 · 好奇爱玩</div>
        <div class="cast-card"><b>🐻 咚咚大叔（大熊司机）</b>音色：云健温暖大叔<br/>黄色双层动物城巴士</div>
      </div>
      <div class="row">
        <select id="episodeSelect"></select>
        <select id="modeSelect">
          <option value="auto">智能双轨（有AI视频/Key自动走3D视频，否则走卡通动态预演）</option>
          <option value="ai_video">3D 皮克斯 AI 视频模式（即梦 Seedance / 可灵 / Wan2.1）</option>
          <option value="cartoon_preview">零成本卡通动态预演（眨眼+口型同步）</option>
        </select>
      </div>
      <div class="row">
        <button class="btn-primary" onclick="runGenerate('episode')">🎬 生成 9:16 动画成品</button>
        <button class="btn-sky" onclick="openLivePreview()">⚡ 浏览器 60fps 实时预演</button>
      </div>
      <div class="row">
        <input id="topicInput" style="flex:1" placeholder="输入任意儿童安全/好习惯主题（需 LLM_API_KEY），如：不跟陌生人走 / 学会垃圾分类 / 乖乖吃蔬菜" />
        <button class="btn-secondary" onclick="runGenerate('topic')">AI 自动编剧+出片</button>
      </div>
    </section>

    <section class="panel">
      <h2>📦 成品视频库（可直接预览并一键上传到抖音） <button class="btn-secondary" onclick="loadBundles()">刷新列表</button></h2>
      <div id="bundles" class="bundles"></div>
    </section>
  </div>

  <aside class="panel" style="height:fit-content;position:sticky;top:18px;">
    <h2>🖥️ 实时运行日志 <span style="display:flex;gap:8px;align-items:center;"><span id="jobStatus" class="pill">空闲</span><button class="btn-secondary" style="padding:4px 10px;font-size:12px;" onclick="stopJob()">停止</button></span></h2>
    <div id="logs" class="logbox">点击「⚡ 浏览器 60fps 实时预演」立即观看小兔米粒与小狐狸阿橘动画！如需电影级 3D 皮克斯画质，配置 IMAGE_API_KEY + VIDEO_API_KEY，或直接将即梦/可灵生成的 MP4 放入 assets/&lt;slug&gt;/clips/ 目录后点击生成。</div>
    <div class="tip">
      <b>3D 电影级画质最省心工作流：</b><br/>
      1. 每次生成都会在成品目录自动导出 <code>prompts_for_jimeng_kling.txt</code>（含全系列统一角色提示词）。<br/>
      2. 配置 <code>VIDEO_API_KEY</code>（火山即梦 Seedance / 可灵 / 硅基流动 Wan2.1）可全自动生图+生视频；或者在网页端生成 4 段 MP4 丢进 <code>assets/&lt;slug&gt;/clips/</code>，一键自动多角色配音+字幕+上传抖音！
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
  const ep = document.getElementById('episodeSelect').value || 'ep01_cross_road';
  window.open(`/preview?preview=1&episode=${encodeURIComponent(ep)}`, '_blank');
}
async function launchRealChrome() {
  const res = await api('/api/launch_chrome', {account: document.getElementById('account').value.trim() || 'default', port: 9222});
  if (res.ok) {
    document.getElementById('cdpUrl').value = res.cdp_url;
    document.getElementById('logs').textContent = '✅ ' + res.message;
    pollCdp();
  } else alert('❌ ' + res.error);
}
async function pollCdp() {
  try {
    const r = await api('/api/cdp_status');
    const b = document.getElementById('cdpBadge');
    if (r.alive) {
      b.textContent = '🟢 真实 Chrome 已就绪 (9222)';
      if (!document.getElementById('cdpUrl').value.trim()) document.getElementById('cdpUrl').value = r.cdp_url;
    } else b.textContent = '⚪ 真实 Chrome 未启动';
  } catch (e) {}
}
async function loadEpisodes() {
  const data = await api('/api/episodes');
  const sel = document.getElementById('episodeSelect');
  sel.innerHTML = data.episodes.map(e => `<option value="${e}">内置剧集：${e}</option>`).join('');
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
          <div class="tag">${b.id} · ${b.duration_seconds}s · ${b.size_mb} MB · [${b.render_mode}]</div>
          <div><label>作品标题（≤30字）</label><input id="t_${i}" value="${b.title.replace(/"/g,'&quot;')}" /></div>
          <div><label>作品简介</label><textarea id="c_${i}">${b.caption}</textarea></div>
          <div><label>话题标签（逗号分隔）</label><input id="h_${i}" value="${(b.hashtags||[]).join(', ')}" /></div>
          <div><label>定时发布（可选，如 2026-12-28 19:00）</label><input id="s_${i}" placeholder="留空则默认草稿/手动发布" /></div>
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
async function stopJob() { await api('/api/stop_job', {}); pollStatus(); }
async function runGenerate(modeType) {
  const renderMode = document.getElementById('modeSelect').value;
  const payload = modeType === 'episode'
    ? {episode: document.getElementById('episodeSelect').value, mode: renderMode}
    : {topic: document.getElementById('topicInput').value.trim(), mode: renderMode};
  if (modeType === 'topic' && !payload.topic) return alert('请先输入儿童安全或好习惯主题');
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
    if (s.logs && s.logs.length) { lb.textContent = s.logs.join('\\n'); lb.scrollTop = lb.scrollHeight; }
    if (wasRunning && !s.running) loadBundles();
    wasRunning = s.running;
  } catch (e) {}
}
loadEpisodes(); loadBundles(); pollCdp();
setInterval(pollStatus, 1200); setInterval(pollCdp, 3000);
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
            ep = (qs.get("episode") or ["ep01_cross_road"])[0]
            try:
                self._send_json({"ok": True, "timeline": build_preview_timeline(ep)})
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
            cmd = [py, "run_pipeline.py", "--mode", data.get("mode", "auto")]
            if data.get("topic"):
                cmd += ["--topic", data["topic"]]
            else:
                cmd += ["--episode", data.get("episode", "ep01_cross_road")]
            ok = start_background_job("生成动物城儿童动画", cmd)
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
    parser = argparse.ArgumentParser(description="启动动物城儿童动画本机抖音工作室")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}"
    server = ThreadingHTTPServer(("127.0.0.1", args.port), StudioHandler)
    print(f"🐾 动物城儿童动画工作室已启动: {url}")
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
