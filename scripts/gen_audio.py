# -*- coding: utf-8 -*-
"""逐段生成配音 mp3 与 WebVTT 字幕（edge-tts）。

用法:
  python gen_audio.py --project .            # 生成/重生成全部段
  python gen_audio.py --project . 3          # 只重生成第 3 段（改稿返修）
  python gen_audio.py --project . 3 5        # 只重生成第 3、5 段

音色与语速取自 segments.json 的 meta.voice / meta.rate。
"""
import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import load_project, setup_console  # noqa: E402


def main():
    setup_console()
    ap = argparse.ArgumentParser(description="逐段生成配音 mp3 + vtt")
    ap.add_argument("--project", default=".")
    ap.add_argument("ids", nargs="*", type=int, help="只重生成这些段 id；缺省=全部")
    args = ap.parse_args()

    base, data = load_project(args.project)
    meta = data["meta"]
    voice, rate = meta["voice"], meta["rate"]
    aud = base / "assets" / "audio"
    aud.mkdir(parents=True, exist_ok=True)

    only = set(args.ids) if args.ids else None
    all_ids = {int(s["id"]) for s in data["segments"]}
    if only:
        missing = only - all_ids
        if missing:
            sys.exit(f"[ERROR] segments.json 中不存在段 id: {sorted(missing)}")

    for seg in data["segments"]:
        sid = int(seg["id"])
        if only is not None and sid not in only:
            continue
        mp3 = aud / f"seg{sid:02d}.mp3"
        vtt = aud / f"seg{sid:02d}.vtt"
        cmd = [
            sys.executable, "-m", "edge_tts",
            "--voice", voice,
            "--rate", rate,
            "--text", seg["text"],
            "--write-media", str(mp3),
            "--write-subtitles", str(vtt),
            "--no-progress",
        ]
        print(f"[{sid}] {seg.get('label', '')} -> {mp3.name}", flush=True)
        subprocess.run(cmd, check=True)
    print("ALL_AUDIO_DONE")


if __name__ == "__main__":
    main()
