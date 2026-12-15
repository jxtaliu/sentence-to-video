# -*- coding: utf-8 -*-
"""合成成片：静态帧 -> 缓慢推近片段 -> 拼接 -> ASS 字幕烧录 -> 响度标准化混入配音。

用法: python compose_video.py --project .
读:  assets/frames/shotNN.png、assets/timeline.json、assets/narration.vtt、assets/narration.mp3
写:  assets/segments_video/segNN.mp4、assets/subs.ass、<项目>/<日期>-<标题>-口播视频.mp4

响度策略：自动测量旁白响度 → 增益到 meta.loudness（默认 -16 LUFS）→ 若峰值可能超 -1.5 dBTP
则用 alimiter 限幅（level=false 关闭自动电平，不改变动态）。
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import dims, final_video_path, load_project, measure_loudness, setup_console  # noqa: E402

TP_CEIL = -1.5   # 峰值上限 dBTP


def main():
    setup_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=".")
    args = ap.parse_args()

    base, data = load_project(args.project)
    meta = data["meta"]
    W, H = dims(meta)
    tl_path = base / "assets" / "timeline.json"
    if not tl_path.exists():
        sys.exit(f"[ERROR] 找不到 {tl_path}，请先运行 build_audio_timeline.py")
    tl = json.loads(tl_path.read_text(encoding="utf-8"))

    frames = base / "assets" / "frames"
    segdir = base / "assets" / "segments_video"
    segdir.mkdir(parents=True, exist_ok=True)
    narration = base / "assets" / "narration.mp3"
    if not narration.exists():
        sys.exit(f"[ERROR] 找不到 {narration}，请先运行 build_audio_timeline.py")

    # --- 1) 每段：静态帧 + 缓慢推近运镜 -> 片段 ---------------
    seg_files = []
    segs = tl["segments"]
    for i, seg in enumerate(segs):
        num = int(seg["id"])
        png = frames / f"shot{num:02d}.png"
        if not png.exists():
            sys.exit(f"[ERROR] 缺少画面帧 {png}，请先运行 gen_frames.py")
        mp4 = segdir / f"seg{num:02d}.mp4"
        # 片段覆盖到下一段起点（含段间停顿），保证音画对齐
        if i < len(segs) - 1:
            d = segs[i + 1]["start"] - seg["start"]
        else:
            d = tl["total_duration"] - seg["start"]
        vf = (
            f"zoompan=z='min(zoom+0.00035,1.06)':d=1:x='iw/2-(iw/zoom/2)':"
            f"y='ih/2-(ih/zoom/2)':s={W}x{H}:fps=25,"
            f"format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-framerate", "25", "-i", str(png),
            "-vf", vf, "-t", f"{d:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-an", str(mp4),
        ]
        print(f"  segment {num:02d} ({d:.2f}s)", flush=True)
        subprocess.run(cmd, check=True, capture_output=True)
        seg_files.append(mp4)

    # --- 2) 拼接视频片段（concat 列表写相对路径，cwd=base） -------
    concat_txt = base / "video_concat.txt"
    concat_txt.write_text(
        "\n".join(f"file 'assets/segments_video/{p.name}'" for p in seg_files), encoding="utf-8"
    )
    video_silent = base / "video_silent.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", concat_txt.name, "-c", "copy", str(video_silent),
    ], check=True, capture_output=True, cwd=base)

    # --- 3) 字幕：VTT 去头 -> SRT -> ASS ------------------------
    raw = (base / "assets" / "narration.vtt").read_text(encoding="utf-8")
    if raw.startswith("WEBVTT"):
        raw = "\n".join(raw.splitlines()[1:]).lstrip("\n")
    (base / "subs_clean.srt").write_text(raw, encoding="utf-8")
    subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "make_ass.py"),
                    "--project", str(base)], check=True)

    # --- 4) 响度标准化参数 --------------------------------------
    target = float(meta.get("loudness", -16.0))
    lufs, tp = measure_loudness(narration)
    gain = target - lufs
    parts = ["apad", f"atrim=duration={tl['total_duration']}", f"volume={gain:.2f}dB"]
    limited = tp + gain > TP_CEIL
    if limited:
        parts.append(f"alimiter=limit={10 ** (TP_CEIL / 20):.4f}:level=false")
    parts.append("aresample=48000")
    af = ",".join(parts)
    print(f"  loudness: src {lufs:.1f} LUFS / TP {tp:.1f} dBTP -> gain {gain:+.2f} dB"
          f"{' + limiter' if limited else ''} (target {target:.0f} LUFS)", flush=True)

    # --- 5) 烧录 ASS 字幕 + 混入旁白 ----------------------------
    final = final_video_path(base, meta)
    cmd = [
        "ffmpeg", "-y",
        "-i", video_silent.name, "-i", str(narration),
        "-vf", "ass=subs.ass",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-af", af,
        str(final),
    ]
    print("  burn subtitles + mux audio", flush=True)
    subprocess.run(cmd, check=True, cwd=base)

    print(f"FINAL={final}")
    print("COMPOSE_DONE")


if __name__ == "__main__":
    main()
