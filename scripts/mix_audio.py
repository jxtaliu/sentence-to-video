# -*- coding: utf-8 -*-
"""三层混音：人声 + BGM + 音效层，输出可直接封装进成片的音轨。

用法:
    python mix_audio.py --project .                       # 标准三层混音
    python mix_audio.py --project . --no-bgm              # 只混人声+音效
    python mix_audio.py --project . --no-sfx              # 只混人声+BGM
    python mix_audio.py --project . --bgm-level -20       # 覆盖 BGM 目标电平

产出: <project>/assets/audio_mix.m4a（立体声 48kHz）
     并可选重封装成片：--compose

【混音铁律 —— 2026-12-16/17 连续踩坑两次后总结】
1. **相对 dB 衰减 ≠ 目标电平**。
   必须先测源的实际 LUFS，再反算绝对增益。
   错误示范：BGM 原始 -12.3 LUFS，设 volume=-21dB（相对衰减21dB），
             实际只降了 9dB -> 落到 -14.7 LUFS，**比人声(-23.8)还高9dB**，人声被淹没。
2. **整体响度调整要分流处理**。
   末端 loudnorm 作用在整条混音上会把已经偏小的旁白二次压下去。
   正确做法：只对**人声流**做 loudnorm，BGM 用绝对增益，末端只加 alimiter 限峰。
3. **配乐让路优先用 EQ 频段避让，不要用侧链**。
   侧链 ducking 依赖人声间隙让 BGM 浮起，但连续播报的口播视频
   （本项目实测 -45dB 门限下**全程零静音间隙**）会让侧链一直压住 BGM，
   实测压低 20–40dB -> BGM 等于被静音。
   EQ 避让：挖掉人声共振区（200–3500Hz），保留低频厚度与高频空气感，
   BGM 在**任何时刻**都可闻，且不遮蔽人声关键信息。
4. **BGM 必须明显低于人声 4–6dB**（影视惯例 4–10dB）。
   低于 9dB 基本听不见 —— 管弦乐动态范围大，固定增益压低后
   安静段落会落到人声以下 15dB 以上。
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SR = 48000


def measure(path, seg=None):
    """测量整条或某时间段的 LUFS / 真实峰值。"""
    cmd = ["ffmpeg", "-hide_banner"]
    if seg:
        cmd += ["-ss", str(seg[0]), "-t", str(seg[1])]
    cmd += ["-i", str(path), "-af", "loudnorm=print_format=json", "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"\{[^{}]*input_i[^{}]*\}", p.stderr, re.S)
    if not m:
        raise SystemExit(f"[ERROR] 无法测量响度: {path}")
    j = json.loads(m.group(0))
    return float(j["input_i"]), float(j["input_tp"])


def env_expr(points):
    """(时间,dB 相对量) 折线 -> ffmpeg volume 表达式。"""
    parts = []
    for i in range(len(points) - 1):
        t0, v0 = points[i]
        t1, v1 = points[i + 1]
        if t1 - t0 < 1e-6:
            continue
        slope = (v1 - v0) / (t1 - t0)
        parts.append(f"if(between(t,{t0:.3f},{t1:.3f}),{v0:.2f}+({slope:.6f})*(t-{t0:.3f}),0)")
    return "+".join(parts)


def main():
    ap = argparse.ArgumentParser(description="三层混音（人声 + BGM + 音效）")
    ap.add_argument("--project", default=".")
    ap.add_argument("--narr", default="", help="旁白音频（默认 assets/narration.mp3）")
    ap.add_argument("--bgm", default="", help="BGM 文件（默认 assets/bgm_raw.mp3）")
    ap.add_argument("--bgm-mood", default="arc",
                    choices=["arc", "calm", "tense", "rise", "flat"],
                    help="自动生成配乐时的情绪曲线")
    ap.add_argument("--sfx", default="", help="音效文件（默认 assets/sfx.wav）")
    ap.add_argument("--narr-target", type=float, default=-16.0, help="人声归一化目标 LUFS")
    ap.add_argument("--bgm-level", type=float, default=-20.0, help="BGM 目标 LUFS（低于人声 4dB）")
    ap.add_argument("--bgm-tail", type=float, default=-17.5, help="收尾段 BGM 目标 LUFS")
    ap.add_argument("--tail-start", type=float, default=-1.0, help="收尾抬升起点秒（<=0 则用总长的 88%）")
    ap.add_argument("--sfx-gain", type=float, default=3.0, help="音效层增益 dB")
    ap.add_argument("--tp-ceil", type=float, default=-1.5, help="峰值上限 dBTP")
    ap.add_argument("--no-bgm", action="store_true")
    ap.add_argument("--no-sfx", action="store_true")
    ap.add_argument("--compose", action="store_true", help="混完后重封装成片")
    args = ap.parse_args()

    base = Path(args.project).resolve()
    assets = base / "assets"
    tl = json.loads((assets / "timeline.json").read_text(encoding="utf-8"))
    total = float(tl["total_duration"])

    narr = Path(args.narr) if args.narr else assets / "narration.mp3"
    if not narr.exists():
        raise SystemExit(f"[ERROR] 找不到旁白 {narr}")

    bgm = Path(args.bgm) if args.bgm else assets / "bgm_raw.mp3"
    if not bgm.exists() and not args.no_bgm and not args.bgm:
        # 缺配乐时自动生成一份程序化垫底（零成本、零外部依赖），
        # 保证横屏路线在没有现成 BGM 时也能出带配乐的成片。
        print("[BGM] 缺失，正在自动生成程序化配乐 ...", flush=True)
        subprocess.run([sys.executable, str(Path(__file__).parent / "make_bgm.py"),
                        "--project", str(base), "--mood", args.bgm_mood,
                        "--duration", str(total)], check=True)
        bgm = assets / "bgm_raw.mp3"
    use_bgm = bgm.exists() and not args.no_bgm
    sfx = Path(args.sfx) if args.sfx else assets / "sfx.wav"
    use_sfx = sfx.exists() and not args.no_sfx

    tail_start = args.tail_start if args.tail_start > 0 else total * 0.88

    fc = [f"[0:a]loudnorm=I={args.narr_target}:TP={args.tp_ceil}:LRA=11[nar];"]
    inputs = ["-i", str(narr)]

    if use_bgm:
        bg_dur = float(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=nw=1:nk=1", str(bgm)], text=True).strip())
        tempo = bg_dur / total          # >1 加速压缩，保证音乐高潮不被裁掉
        bg_lufs = measure(bgm, (10.0, 30.0))[0]
        gain_base = args.bgm_level - bg_lufs
        gain_tail = args.bgm_tail - bg_lufs
        pts = [(0.0, -30.0), (2.5, 0.0), (tail_start, 0.0), (total, gain_tail - gain_base)]
        env = env_expr(pts)
        print(f"BGM: {bg_dur:.1f}s -> {total:.1f}s (atempo {tempo:.4f}) | "
              f"实测 {bg_lufs:.1f} LUFS | 增益 {gain_base:+.1f} dB（收尾 {gain_tail:+.1f}）")
        fc.append(
            f"[1:a]atempo={tempo:.6f},"
            f"highpass=f=60,"
            f"equalizer=f=250:t=q:w=1.2:g=-12,"     # 挖人声共振区
            f"equalizer=f=800:t=q:w=1.0:g=-10,"
            f"equalizer=f=1800:t=q:w=1.0:g=-8,"
            f"equalizer=f=3200:t=q:w=1.4:g=-6,"
            f"equalizer=f=7000:t=q:w=2.0:g=+4,"      # 保留高频空气感
            f"volume={gain_base:.3f}dB,volume='{env}':eval=frame[bg];"
        )
        inputs += ["-i", str(bgm)]

    if use_sfx:
        # 输入文件序号：0=narration, 1=bgm(可选), 2=sfx(可选)
        sfx_idx = 2 if use_bgm else 1
        fc.append(f"[{sfx_idx}:a]volume={args.sfx_gain:.1f}dB[sfx];")
        inputs += ["-i", str(sfx)]

    labels = "[nar]" + ("[bg]" if use_bgm else "") + ("[sfx]" if use_sfx else "")
    fc.append(f"{labels}amix=inputs={1 + int(use_bgm) + int(use_sfx)}:duration=first:"
              f"dropout_transition=0:normalize=0[mix];")
    fc.append(f"[mix]alimiter=limit={10 ** (args.tp_ceil / 20):.4f}:level=false[out]")

    mix = assets / "audio_mix.m4a"
    cmd = ["ffmpeg", "-y", "-v", "error"] + inputs + [
        "-filter_complex", "".join(fc), "-map", "[out]",
        "-t", f"{total}", "-ar", str(SR), "-ac", "2", str(mix),
    ]
    print(f"mixing: 人声 + {'BGM ' if use_bgm else ''}{'音效' if use_sfx else ''}", flush=True)
    subprocess.run(cmd, check=True)

    lufs, tp = measure(mix)
    print(f"  结果: {lufs:.1f} LUFS / TP {tp:.1f} dBTP")
    for t in [5, 30, 75, 115, 150]:
        if t + 8 > total:
            continue
        n = measure(mix, (t, 8.0))[0]
        print(f"    {t:4d}s 混音 {n:6.1f} LUFS")

    if args.compose:
        meta = json.loads((base / "segments.json").read_text(encoding="utf-8"))["meta"]
        silent = assets / "video_silent.mp4"
        if not silent.exists():
            raise SystemExit(f"[ERROR] 找不到 {silent}（先运行 compose_video.py 生成画面母版）")
        final = base.parent / f"{meta.get('date', '')}-{meta.get('title', '')}-口播视频.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-v", "error",
            "-i", str(silent), "-i", str(mix),
            "-vf", "ass=subs.ass",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
            "-t", f"{total}", str(final),
        ], check=True, cwd=str(base))
        print(f"FINAL={final}")

    print("MIX_DONE")


if __name__ == "__main__":
    main()
