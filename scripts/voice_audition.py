# -*- coding: utf-8 -*-
"""音色试听样本生成：同一句话用多个候选音色各生成一条 mp3，供用户试听后选定。

用法:
  python voice_audition.py --project .                      # 默认用第 1 段前两句做样本
  python voice_audition.py --project . --text "自定义样本句子。"
  python voice_audition.py --project . --seg 2              # 指定用第 2 段文本

输出: <project>/assets/voice_test/*.mp3，并打印每条时长（秒）。
"""
import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import load_project, setup_console  # noqa: E402

# (文件名前缀, voice, 相对当前语速的覆盖, 一句话特点)
CANDIDATES = [
    ("01-云健-沉稳解说", "zh-CN-YunjianNeural", None, "解说腔，沉稳有力（历史/观点/深度常用）"),
    ("02-云扬-新闻播音", "zh-CN-YunyangNeural", None, "新闻播音腔，端正清晰"),
    ("03-云希-年轻男声", "zh-CN-YunxiNeural", None, "年轻柔和，偏现代"),
    ("04-晓晓-温暖女声", "zh-CN-XiaoxiaoNeural", None, "温暖女声，亲和力强"),
    ("05-云健-原速对照", "zh-CN-YunjianNeural", "+0%", "同云健，语速降到 0% 供对比"),
]


def sample_text(data, seg_id=None):
    segs = data["segments"]
    seg = segs[0]
    if seg_id is not None:
        hit = [s for s in segs if int(s["id"]) == seg_id]
        if not hit:
            sys.exit(f"[ERROR] 找不到段 id={seg_id}")
        seg = hit[0]
    # 取前两句，约 8 秒听感长度
    parts = [p for p in seg["text"].replace("？", "。").replace("！", "。").split("。") if p.strip()]
    return "。".join(parts[:2]) + "。"


def main():
    setup_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=".")
    ap.add_argument("--text", default="")
    ap.add_argument("--seg", type=int, default=None)
    args = ap.parse_args()

    base, data = load_project(args.project)
    meta = data["meta"]
    rate = meta["rate"]
    text = args.text or sample_text(data, args.seg)
    outdir = base / "assets" / "voice_test"
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"SAMPLE: {text}")

    for prefix, voice, rate_override, note in CANDIDATES:
        r = rate_override or rate
        mp3 = outdir / f"{prefix}.mp3"
        cmd = [
            sys.executable, "-m", "edge_tts",
            "--voice", voice, "--rate", r, "--text", text,
            "--write-media", str(mp3), "--no-progress",
        ]
        subprocess.run(cmd, check=True)
        dur = subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=nw=1:nk=1", str(mp3)
        ], text=True).strip()
        print(f"  {mp3.name}  {float(dur):.2f}s  [{voice} {r}]  {note}")

    print(f"VOICE_TEST_DONE -> {outdir}")


if __name__ == "__main__":
    main()
