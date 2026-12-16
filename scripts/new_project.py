# -*- coding: utf-8 -*-
"""新建口播视频项目骨架。

用法:
  python new_project.py --title "西汉六帝" --out "D:/.../output" \
      [--date 20261215] [--aspect 16:9|9:16] [--style dark|techblue|minimal|warm] \
      [--voice zh-CN-YunjianNeural] [--rate +10%] [--brand "西 汉 六 帝"] \
      [--footer "中国历史 · 西汉"] [--loudness -16]

产出:
  <out>/<日期>-<标题>/video/
      segments.json                    （meta 已填好，segments 为空数组待写入）
      assets/{audio,frames,html,segments_video}/
"""
import argparse
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import setup_console  # noqa: E402

BAD_CHARS = '<>:"/\\|?*'


def safe_name(s: str) -> str:
    return "".join(c for c in s.strip() if c not in BAD_CHARS).strip()


def main():
    setup_console()
    ap = argparse.ArgumentParser(description="新建口播视频项目骨架")
    ap.add_argument("--title", required=True, help="主题名，用于目录与成片文件名，如 西汉六帝")
    ap.add_argument("--out", default="output", help="输出根目录（默认 ./output）")
    ap.add_argument("--date", default="", help="日期前缀 YYYYMMDD（默认今天）")
    ap.add_argument("--aspect", default="16:9", choices=["16:9", "9:16"])
    ap.add_argument("--style", default="dark", choices=["dark", "techblue", "minimal", "warm"])
    ap.add_argument("--voice", default="zh-CN-YunjianNeural")
    ap.add_argument("--rate", default="+10%")
    ap.add_argument("--brand", default="理科Rap社", help="画面右上角 Logo 字样（默认理科Rap社；每条视频单独设，换字样改项目 segments.json 的 meta.brand）")
    ap.add_argument("--footer", default="", help="画面左下角页脚字，如 中国历史 · 西汉")
    ap.add_argument("--loudness", type=float, default=-16.0, help="目标响度 LUFS（默认 -16）")
    args = ap.parse_args()

    date = args.date or datetime.datetime.now().strftime("%Y%m%d")
    title = safe_name(args.title)
    proj = Path(args.out).resolve() / f"{date}-{title}" / "video"
    assets = proj / "assets"
    for sub in ("audio", "frames", "html", "segments_video"):
        (assets / sub).mkdir(parents=True, exist_ok=True)

    meta = {
        "title": title,
        "brand": args.brand,
        "footer": args.footer,
        "aspect": args.aspect,
        "style": args.style,
        "voice": args.voice,
        "rate": args.rate,
        "gap": 0.35,
        "loudness": args.loudness,
        "date": date,
    }
    seg_file = proj / "segments.json"
    if seg_file.exists():
        print(f"[WARN] segments.json 已存在，未覆盖：{seg_file}")
    else:
        seg_file.write_text(
            json.dumps({"meta": meta, "segments": []}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    print(f"PROJECT={proj}")
    print("NEXT=把口播稿分段写入 segments.json 的 segments 数组，然后运行 gen_audio.py")


if __name__ == "__main__":
    main()
