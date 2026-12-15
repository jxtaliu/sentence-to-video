# -*- coding: utf-8 -*-
"""拼接音频 + 合并字幕，生成全局时间轴 timeline.json 与 narration.vtt。

用法:
  python build_audio_timeline.py --project .

读:  assets/audio/segNN.mp3 + segNN.vtt（由 gen_audio.py 生成）
写:  assets/narration.mp3、assets/narration.vtt、assets/timeline.json
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import load_project, setup_console  # noqa: E402


def main():
    setup_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=".")
    args = ap.parse_args()

    base, data = load_project(args.project)
    meta = data["meta"]
    GAP = float(meta.get("gap", 0.35))
    AUD = base / "assets" / "audio"
    segs = data["segments"]
    n = len(segs)

    # 每段文件编号以 2 位 id 命名；支持 id 不连续（按 01..NN 顺序约定需连续）
    ids = [int(s["id"]) for s in segs]
    expect = list(range(1, n + 1))
    if ids != expect:
        sys.exit(f"[ERROR] segments 的 id 必须从 1 连续递增，当前为 {ids}")

    def dur_of(p: Path) -> float:
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=nw=1:nk=1", str(p)
        ], text=True)
        return float(out.strip())

    missing = [f"seg{i:02d}.mp3" for i in range(1, n + 1) if not (AUD / f"seg{i:02d}.mp3").exists()]
    if missing:
        sys.exit(f"[ERROR] 缺少音频文件 {missing}，请先运行 gen_audio.py")
    durs = [dur_of(AUD / f"seg{i:02d}.mp3") for i in range(1, n + 1)]

    # 段间静音
    gapf = AUD / "gap.mp3"
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
        "-t", str(GAP), "-c:a", "libmp3lame", "-q:a", "9", str(gapf)
    ], check=True, capture_output=True)

    # 拼接音频
    concat_txt = AUD / "concat.txt"
    lines = []
    for i in range(1, n + 1):
        lines.append(f"file 'seg{i:02d}.mp3'")
        if i < n:
            lines.append("file 'gap.mp3'")
    concat_txt.write_text("\n".join(lines), encoding="utf-8")

    narration = AUD.parent / "narration.mp3"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", str(concat_txt), "-c", "copy", str(narration)
    ], check=True, capture_output=True)

    # 每段全局起始时间
    starts, t = [], 0.0
    for i in range(n):
        starts.append(t)
        t += durs[i] + (GAP if i < n - 1 else 0)
    total = dur_of(narration)

    # 合并字幕并平移时间戳
    TIME_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})")

    def shift_ts(line: str, offset: float) -> str:
        def repl(m):
            h, mi, s, ms = map(int, m.groups())
            sec = h * 3600 + mi * 60 + s + ms / 1000.0 + offset
            h2 = int(sec // 3600)
            mi2 = int((sec % 3600) // 60)
            s2 = int(sec % 60)
            ms2 = int(round((sec - int(sec)) * 1000))
            if ms2 == 1000:
                s2 += 1
                ms2 = 0
            return f"{h2:02d}:{mi2:02d}:{s2:02d},{ms2:03d}"
        return TIME_RE.sub(repl, line)

    all_cues = []
    for i in range(1, n + 1):
        vtt = (AUD / f"seg{i:02d}.vtt").read_text(encoding="utf-8")
        off = starts[i - 1]
        for b in re.split(r"\n\s*\n", vtt.strip()):
            bl = b.strip().splitlines()
            if not bl or bl[0].strip().upper().startswith("WEBVTT"):
                continue
            for idx, ln in enumerate(bl):
                if "-->" in ln:
                    text = "\n".join(bl[idx + 1:]).strip()
                    if text:
                        all_cues.append((shift_ts(ln, off), text))
                    break

    vtt_out = AUD.parent / "narration.vtt"
    with vtt_out.open("w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        for j, (ts, tx) in enumerate(all_cues, 1):
            f.write(f"{j}\n{ts}\n{tx}\n\n")

    timeline = {
        "gap": GAP,
        "total_duration": round(total, 3),
        "audio": str(narration),
        "vtt": str(vtt_out),
        "segments": [
            {"id": int(s["id"]), "label": s.get("label", ""), "start": round(starts[i], 3),
             "duration": round(durs[i], 3), "end": round(starts[i] + durs[i], 3)}
            for i, s in enumerate(segs)
        ],
    }
    (AUD.parent / "timeline.json").write_text(
        json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"TOTAL_AUDIO={total:.2f}s  CUES={len(all_cues)}")
    for s in timeline["segments"]:
        print(f"  seg{s['id']:02d} {s['label']}: {s['start']:.2f} -> {s['end']:.2f} ({s['duration']:.2f}s)")
    print("TIMELINE_DONE")


if __name__ == "__main__":
    main()
