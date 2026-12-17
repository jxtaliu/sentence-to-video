# -*- coding: utf-8 -*-
"""竖屏电影风 · 音效层合成（纯 numpy，零成本，通用版）。

用法:
    python sfx_vertical.py --project <video目录> [--out assets/sfx_vertical.wav]
    python sfx_vertical.py --project . --seed 42 --pulse-gap 4

音效成分（默认全开，可用开关关闭）：
  1. 电流嗡鸣底噪（全片轻铺底）
  2. 转场 whoosh：读 shots.json 每个切点 cut，自动对齐画面切镜
  3. 低频脉冲：每 pulse-gap 秒一次，给知识点段落制造节奏锚点
  4. 可配置音效事件（accent）：在指定时间段叠加带通噪声，用于"反转/高潮"镜
     —— 从 shots.json 的 accents 字段读取，不再硬编码"第5镜电弧"

【shots.json accents 结构（可选）】
{
  "accents": [
    {"start": 19.0, "end": 23.1, "lo": 1600, "hi": 7000,
     "density": 1.1, "level": 0.055, "burst": [0.2, 0.55]}
  ]
}
  start/end 秒；lo/hi 带通频率；density 脉冲间隔秒；level 音量；burst 单次时长随机区间。

音量铁律（铁律14）：音效层整体低于人声 10dB 以上；本脚本产出后
compose_vertical.py 会以 volume=-16dB 混入，不会盖住旁白。
"""
import argparse
import json
import wave
from pathlib import Path

import numpy as np

SR = 48000


def band_filter(x, lo, hi, sr=SR):
    """FFT 域滤波（零相位）。hi<=0 低通，lo<=0 高通，否则带通。"""
    n = len(x)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / sr)
    if hi <= 0:
        mask = f <= lo
    elif lo <= 0:
        mask = f >= hi
    else:
        mask = (f >= lo) & (f <= hi)
    X *= np.clip(mask.astype(np.float64), 0, 1)
    return np.fft.irfft(X, n)


def main():
    ap = argparse.ArgumentParser(description="竖屏音效层（配置驱动）")
    ap.add_argument("--project", default=".")
    ap.add_argument("--out", default="")
    ap.add_argument("--seed", type=int, default=20261217)
    ap.add_argument("--pulse-gap", type=float, default=4.0, help="低频脉冲间隔秒；0关闭")
    ap.add_argument("--hum", type=float, default=0.040, help="嗡鸣底噪电平；0关闭")
    ap.add_argument("--whoosh", type=float, default=0.070, help="转场音效电平；0关闭")
    args = ap.parse_args()

    base = Path(args.project).resolve()
    assets = base / "assets"
    tl = json.loads((assets / "timeline.json").read_text(encoding="utf-8"))
    total = float(tl["total_duration"])

    shots = json.loads((assets / "shots.json").read_text(encoding="utf-8"))
    cuts = [float(s["cut"]) for s in shots.get("shots", []) if "cut" in s]
    accents = shots.get("accents", [])

    N = int(total * SR)
    t = np.arange(N) / SR
    rng = np.random.default_rng(args.seed)
    mix = np.zeros(N)

    # 1) 嗡鸣底噪
    if args.hum > 0:
        hum = (np.sin(2 * np.pi * 50 * t) * 0.55
               + np.sin(2 * np.pi * 100 * t) * 0.22
               + np.sin(2 * np.pi * 150 * t) * 0.12)
        hum *= (0.85 + 0.15 * np.sin(2 * np.pi * 0.11 * t)) * args.hum
        fi = int(1.0 * SR)
        hum[:fi] *= np.linspace(0, 1, fi)
        mix += hum

    # 2) 转场 whoosh（自动对齐镜头切点）
    if args.whoosh > 0:
        for c in cuts:
            if c >= total - 0.3:
                continue
            s0 = int((c - 0.35) * SR)
            d = int(0.6 * SR)
            if s0 < 0 or s0 + d > N:
                continue
            nz = rng.normal(0, 1, d)
            swept = band_filter(nz, 0, 450.0) * 0.7 + nz * 0.3
            env = np.sin(np.linspace(0, np.pi, d)) ** 1.6
            mix[s0:s0 + d] += swept * env * args.whoosh

    # 3) 低频脉冲（节奏锚点）
    if args.pulse_gap > 0:
        for k in np.arange(0, total, args.pulse_gap):
            s = int(k * SR)
            d = int(0.5 * SR)
            if s + d > N:
                break
            idx = np.arange(d)
            pulse = np.sin(2 * np.pi * (58 - 16 * (idx / d)) * idx / SR)
            mix[s:s + d] += pulse * np.exp(-np.linspace(0, 7, d)) * 0.075

    # 4) 可配置音效事件（高潮/反转镜）
    for ev in accents:
        lo, hi = float(ev.get("lo", 1600)), float(ev.get("hi", 7000))
        noise = band_filter(rng.normal(0, 1, N), lo, hi)
        gate = np.zeros(N)
        start, end = float(ev.get("start", 0)), float(ev.get("end", total))
        density = float(ev.get("density", 1.1))
        bmin, bmax = ev.get("burst", [0.2, 0.55])
        for bs in np.arange(start, end, density):
            s = int(bs * SR)
            d = int(rng.uniform(float(bmin), float(bmax)) * SR)
            if s + d < N and s >= 0:
                env = np.exp(-np.linspace(0, 6, d))
                gate[s:s + d] = np.maximum(gate[s:s + d], env * rng.uniform(0.7, 1.0))
        mix += noise * gate * float(ev.get("level", 0.055))

    # 归一化
    peak = float(np.max(np.abs(mix))) if mix.size else 0.0
    if peak > 0:
        mix = mix / peak * 0.80

    out = Path(args.out) if args.out else (assets / "sfx_vertical.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())

    rms = 20 * np.log10(float(np.sqrt(np.mean(mix ** 2))) + 1e-12)
    print(f"SFX written: {out.name} | {total:.1f}s | 转场 {len(cuts)} "
          f"| 事件 {len(accents)} | peak {peak:.2f} | RMS {rms:.1f} dBFS")


if __name__ == "__main__":
    main()
