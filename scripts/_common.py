# -*- coding: utf-8 -*-
"""sentence-to-video 共享工具：控制台编码、项目读取、meta 默认值、输出路径。"""
import json
import re
import subprocess
import sys
from pathlib import Path

ASPECTS = {"16:9": (1920, 1080), "9:16": (1080, 1920)}
STYLES = ("dark", "techblue", "minimal", "warm")

DEFAULT_META = {
    "title": "未命名",
    "brand": "理科Rap社",   # 右上角 Logo 默认字样（用户 2026-12-16 定；每条视频可单独改 meta.brand）
    "footer": "",
    "aspect": "16:9",
    "style": "dark",
    "voice": "zh-CN-YunjianNeural",
    "rate": "+10%",
    "gap": 0.35,
    "loudness": -16.0,
    "date": "",
}


def setup_console():
    """Windows 控制台强制 UTF-8，避免打印中文报 GBK 编码错误。"""
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def load_project(project="."):
    """读取 <project>/segments.json，返回 (base_dir, data)，meta 已补默认值。"""
    base = Path(project).resolve()
    f = base / "segments.json"
    if not f.exists():
        sys.exit(f"[ERROR] 找不到 {f}，请确认 --project 指向项目的 video 目录")
    data = json.loads(f.read_text(encoding="utf-8"))
    meta = dict(DEFAULT_META)
    meta.update(data.get("meta") or {})
    if meta["aspect"] not in ASPECTS:
        sys.exit(f"[ERROR] meta.aspect 只支持 {list(ASPECTS)}，当前为 {meta['aspect']!r}")
    if meta["style"] not in STYLES:
        sys.exit(f"[ERROR] meta.style 只支持 {list(STYLES)}，当前为 {meta['style']!r}")
    data["meta"] = meta
    if not data.get("segments"):
        sys.exit("[ERROR] segments 为空：请先把口播稿分段写入 segments.json")
    return base, data


def dims(meta):
    return ASPECTS[meta["aspect"]]


def final_video_path(base: Path, meta: dict) -> Path:
    """成片输出路径：<项目>/<日期>-<标题>-口播视频.mp4"""
    date = meta.get("date") or ""
    title = meta.get("title") or "未命名"
    name = f"{date}-{title}-口播视频.mp4" if date else f"{title}-口播视频.mp4"
    return base.parent / name


def measure_loudness(path) -> tuple:
    """用 ffmpeg loudnorm 测量音频响度，返回 (integrated LUFS, true peak dBTP)。"""
    p = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path),
         "-af", "loudnorm=print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr, re.S)
    if not m:
        sys.exit(f"[ERROR] 无法测量响度：{path}")
    j = json.loads(m.group(0))
    return float(j["input_i"]), float(j["input_tp"])
