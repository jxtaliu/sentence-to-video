# -*- coding: utf-8 -*-
"""成片质检：规格、时长一致性、响度、峰值，并可选抽 QA 帧。

用法:
  python check_delivery.py --project .
  python check_delivery.py --project . --shots 20,100

输出每项 [PASS]/[WARN]/[FAIL]，全部通过时退出码 0。
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import dims, final_video_path, load_project, measure_loudness, setup_console  # noqa: E402


def resolve_final(base: Path, meta: dict, explicit: str = "") -> Path:
    """定位成片文件。

    两条画面路线的输出命名不同：
      - 横屏 compose_video.py  -> <日期>-<meta.title>-口播视频.mp4
      - 竖屏 compose_vertical.py -> <日期>-<shots.title>.mp4
    这里按优先级依次尝试：显式指定 > shots.json 命名 > segments.json 命名 > 目录扫描兜底。
    """
    if explicit:
        return Path(explicit)

    candidates = []
    # 1) 竖屏路线：shots.json 的 title/date
    shots_path = base / "assets" / "shots.json"
    if shots_path.exists():
        try:
            scfg = json.loads(shots_path.read_text(encoding="utf-8"))
            stitle = scfg.get("title") or ""
            sdate = scfg.get("date") or meta.get("date") or ""
            if stitle:
                candidates.append(
                    base.parent / (f"{sdate}-{stitle}.mp4" if sdate else f"{stitle}.mp4"))
        except (json.JSONDecodeError, OSError):
            pass
    # 2) 横屏路线：segments.json 的 meta
    candidates.append(final_video_path(base, meta))
    # 3) 目录扫描兜底
    for c in candidates:
        if c.exists():
            return c
    mp4s = sorted(base.parent.glob("*.mp4"))
    return mp4s[0] if mp4s else candidates[0]


def main():
    setup_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=".")
    ap.add_argument("--shots", default="", help="抽帧时间点（秒，逗号分隔），如 20,100")
    ap.add_argument("--video", default="", help="直接指定成片路径（默认自动识别）")
    args = ap.parse_args()

    base, data = load_project(args.project)
    meta = data["meta"]
    W, H = dims(meta)
    final = resolve_final(base, meta, args.video)
    if not final.exists():
        sys.exit(f"[ERROR] 找不到成片 {final}，请先运行 compose_video.py")

    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(final)
    ], text=True, encoding="utf-8"))
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    dur = float(info["format"]["duration"])
    size_mb = int(info["format"]["size"]) / 1024 / 1024

    results = []

    def check(name, ok, detail):
        results.append(ok)
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

    check("video stream", v is not None and v["codec_name"] == "h264",
          f"{v['codec_name']} {v['width']}x{v['height']} {v['r_frame_rate']}fps" if v else "missing")
    check("resolution", v is not None and (v["width"], v["height"]) == (W, H), f"expect {W}x{H}")
    check("audio stream", a is not None and a["codec_name"] == "aac",
          f"{a['codec_name']} {a['sample_rate']}Hz {a['channels']}ch" if a else "missing")
    print(f"[INFO] duration={dur:.2f}s  size={size_mb:.2f}MB")

    # 时长一致性：视频 vs 时间轴总长
    tl_path = base / "assets" / "timeline.json"
    if tl_path.exists():
        tl = json.loads(tl_path.read_text(encoding="utf-8"))
        diff = abs(dur - tl["total_duration"])
        check("duration sync", diff <= 0.35, f"video {dur:.2f}s vs timeline {tl['total_duration']:.2f}s (diff {diff:.2f}s)")

    # 响度 & 峰值
    lufs, tp = measure_loudness(final)
    target = float(meta.get("loudness", -16.0))
    check("loudness", abs(lufs - target) <= 2.0, f"{lufs:.1f} LUFS (target {target:.0f} ± 2)")
    check("true peak", tp <= -1.0, f"{tp:.1f} dBTP (limit -1.0)")

    # QA 抽帧
    if args.shots:
        frames = base / "assets" / "frames"
        for t in [x.strip() for x in args.shots.split(",") if x.strip()]:
            out = frames / f"qa_{t}s.png"
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-i", str(final),
                "-ss", t, "-frames:v", "1", str(out)
            ], check=True)
            print(f"[INFO] shot extracted: {out}")

    ok = all(results)
    print("QA_PASS" if ok else "QA_FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
