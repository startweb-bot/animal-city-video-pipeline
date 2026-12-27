#!/usr/bin/env python3
"""Parallel batch renderer for Animal City Kids Animation episodes.

Usage:
  python batch_render.py --episodes ep02_brush_teeth ep03_stranger_candy --workers 4 --out-dir demos
  python batch_render.py --all-missing --workers 4 --out-dir demos
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parent


def _run_one(ep: str, out_dir: str, mode: str) -> Tuple[str, int, float, str]:
    t0 = time.perf_counter()
    cmd = [sys.executable, "-u", str(ROOT / "run_pipeline.py"), "--episode", ep, "--mode", mode, "--out-dir", out_dir]
    res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
    dt = time.perf_counter() - t0
    tail = "\n".join((res.stdout + "\n" + res.stderr).strip().splitlines()[-6:])
    return ep, res.returncode, dt, tail


def main() -> int:
    parser = argparse.ArgumentParser(description="多进程并行批量渲染动物城儿童动画剧集")
    parser.add_argument("--episodes", nargs="*", default=[], help="指定要渲染的剧本名列表")
    parser.add_argument("--all-missing", action="store_true", help="自动渲染 out-dir 下尚未生成 video.mp4 的所有剧本")
    parser.add_argument("--out-dir", default="demos", help="输出根目录（默认: demos）")
    parser.add_argument("--mode", default="auto", choices=["auto", "ai_video", "cartoon_preview"])
    parser.add_argument("--workers", type=int, default=4, help="并行进程数（默认: 4）")
    args = parser.parse_args()

    ep_dir = ROOT / "episodes"
    targets: List[str] = list(args.episodes)
    if args.all_missing or not targets:
        all_eps = sorted(p.stem for p in ep_dir.glob("*.json"))
        if args.all_missing:
            targets = [e for e in all_eps if not (ROOT / args.out_dir / e / "video.mp4").exists()]
        else:
            targets = all_eps

    if not targets:
        print("✅ 所有目标剧集均已渲染完成，无需重复处理。")
        return 0

    print(f"🚀 开始并行渲染 {len(targets)} 集动物城动画（并发数: {args.workers}，输出: {args.out_dir}/）")
    t_all = time.perf_counter()
    failed = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(_run_one, ep, args.out_dir, args.mode): ep for ep in targets}
        for fut in as_completed(futs):
            ep, rc, dt, tail = fut.result()
            if rc == 0:
                print(f"  ✅ [{ep}] 完成 ({dt:.1f}s)")
            else:
                print(f"  ❌ [{ep}] 失败 (rc={rc}, {dt:.1f}s):\n{tail}")
                failed.append(ep)

    total_dt = time.perf_counter() - t_all
    print(f"\n🏁 批量渲染结束！共 {len(targets)} 集，成功 {len(targets) - len(failed)} 集，总耗时 {total_dt:.1f}s。")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
