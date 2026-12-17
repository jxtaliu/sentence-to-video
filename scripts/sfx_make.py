# -*- coding: utf-8 -*-
"""合成纪录片质感的音效层（纯 numpy，零外部素材、零积分消耗）。

用法:
    python sfx_make.py --project .                       # 用默认音效配置
    python sfx_make.py --project . --config sfx.json     # 自定义配置
    python sfx_make.py --project . --out assets/sfx.wav

产出: <project>/assets/sfx.wav（单声道 48kHz，长度与时间轴一致）

音效类型（全部可配）：
  hum      电流嗡鸣底噪    正弦基频 + 谐波 + 缓慢调幅
  arc      电弧滋滋声      白噪声带通 + 随机门控 + 指数衰减
  whoosh   转场低频        噪声低频为主 + 正弦包络（落在镜头切点）
  thud     低频撞击        正弦下滑 + 指数衰减

关键技术要点：
  - **无 scipy 依赖**：滤波用 numpy FFT 域实现（band_filter），向量化，速度快。
  - 滤波器的边界条件要显式处理，否则迭代求解会算出伪值。
  - 转场音效位置应从**镜头表**读取，保证与画面切点严格对齐。
"""
import argparse
import json
import wave
from pathlib import Path

import numpy as np

SR = 48000
DEFAULT_CONFIG = {
    "hum": {
        "enabled": True,
        "level": 0.055,
        "f0": 50.0,
        "harmonics": [100.0, 150.0, 250.0],
        "harmonic_gains": [0.22, 0.14, 0.07],
        "am_freq": 0.13,
        "am_depth": 0.18,
        "fade_in": 1.2,
    },
    "arc": {
        "enabled": True,
        "level": 0.030,
        "band": [1600.0, 7000.0],
        "range": [58.0, 96.0],
        "interval": 3.7,
        "dur": [0.25, 0.7],
    },
    "whoosh": {
        "enabled": True,
        "level": 0.075,
        "dur": 0.75,
        "lead": 0.45,
    },
    "thud": {
        "enabled": True,
        "level": 0.22,
        "at": 47.94,
        "dur": 1.4,
        "f_start": 52.0,
        "f_end": 34.0,
        "decay": 5.5,
    },
    "air": {
        "enabled": True,
        "level": 0.016,
        "from": 136.7,
        "highpass": 5000.0,
    },
}


def band_filter(x: np.ndarray, lo: float, hi: float, sr: int = SR) -> np.ndarray:
    """FFT 域滤波（零相位）。

    hi<=0 -> 低通（保留 <lo）
    lo<=0 -> 高通（保留 >hi）
    否则   -> 带通（保留 lo~hi）
    """
    n = len(x)
    X = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n, 1 / sr)
    if hi <= 0:
        mask = freqs <= lo
    elif lo <= 0:
        mask = freqs >= hi
    else:
        mask = (freqs >= lo) & (freqs <= hi)
    X *= np.clip(mask.astype(np.float64), 0, 1)
    return np.fft.irfft(X, n)


def load_config(path: Path | None) -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))   # 深拷贝
    if path and path.exists():
        user = json.loads(path.read_text(encoding="utf-8"))
        for k, v in user.items():
            if k in cfg and isinstance(v, dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    return cfg


def build_sfx(total: float, cfg: dict, cuts: list, rng: np.random.Generator) -> np.ndarray:
    N = int(total * SR)
    t = np.arange(N) / SR
    mix = np.zeros(N, dtype=np.float64)

    # --- hum: 电流嗡鸣底噪 ---
    h = cfg["hum"]
    if h.get("enabled"):
        sig = np.sin(2 * np.pi * h["f0"] * t) * 0.55
        for f, g in zip(h["harmonics"], h["harmonic_gains"]):
            sig += np.sin(2 * np.pi * f * t) * g
        sig *= (1 - h["am_depth"] + h["am_depth"] * np.sin(2 * np.pi * h["am_freq"] * t))
        sig *= h["level"]
        fi = int(h["fade_in"] * SR)
        if fi > 0:
            sig[:fi] *= np.linspace(0, 1, fi)
        mix += sig

    # --- arc: 电弧滋滋声 ---
    a = cfg["arc"]
    if a.get("enabled"):
        noise = band_filter(rng.normal(0, 1, N), a["band"][0], a["band"][1])
        gate = np.zeros(N)
        for start in np.arange(a["range"][0], a["range"][1], a["interval"]):
            s = int(start * SR)
            d = int(rng.uniform(*a["dur"]) * SR)
            if s + d < N:
                env = np.exp(-np.linspace(0, 6, d))
                gate[s:s + d] = np.maximum(gate[s:s + d], env * rng.uniform(0.6, 1.0))
        mix += noise * gate * a["level"]

    # --- whoosh: 转场低频（位置来自镜头表） ---
    w = cfg["whoosh"]
    if w.get("enabled"):
        for c in cuts:
            if c >= total - 0.3:
                continue
            s0 = int((c - w["lead"]) * SR)
            d = int(w["dur"] * SR)
            if s0 < 0 or s0 + d > N:
                continue
            nz = rng.normal(0, 1, d)
            swept = band_filter(nz, 0, 400.0) * 0.7 + nz * 0.3
            env = np.sin(np.linspace(0, np.pi, d)) ** 1.6
            mix[s0:s0 + d] += swept * env * w["level"]

    # --- thud: 低频撞击 ---
    th = cfg["thud"]
    if th.get("enabled"):
        s0 = int(th["at"] * SR)
        d = int(th["dur"] * SR)
        if 0 <= s0 and s0 + d < N:
            f = np.linspace(th["f_start"], th["f_end"], d)
            sig = np.sin(2 * np.pi * np.cumsum(f) / SR)
            env = np.exp(-np.linspace(0, th["decay"], d))
            mix[s0:s0 + d] += sig * env * th["level"]

    # --- air: 收尾高频空气感 ---
    ai = cfg["air"]
    if ai.get("enabled"):
        s0 = int(ai["from"] * SR)
        d = N - s0
        if d > 0:
            air = band_filter(rng.normal(0, 1, d), ai["highpass"], 0)
            env = np.linspace(0, 1, d) ** 2
            mix[s0:] += air * env * ai["level"]

    peak = float(np.max(np.abs(mix))) if mix.size else 0.0
    if peak > 0:
        mix = mix / peak * 0.85
    return mix, peak


def main():
    ap = argparse.ArgumentParser(description="合成音效层")
    ap.add_argument("--project", default=".", help="项目 video 目录")
    ap.add_argument("--config", default="", help="音效配置 JSON（可选）")
    ap.add_argument("--out", default="", help="输出路径（默认 <project>/assets/sfx.wav）")
    ap.add_argument("--seed", type=int, default=20261217)
    args = ap.parse_args()

    base = Path(args.project).resolve()
    tl_path = base / "assets" / "timeline.json"
    if not tl_path.exists():
        raise SystemExit(f"[ERROR] 找不到 {tl_path}（先运行 build_audio_timeline.py）")
    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    total = float(tl["total_duration"])

    # 镜头切点（用于转场音效对齐）；没有 shots.json 则回退到段落边界
    cuts = []
    shots_path = base / "assets" / "shots.json"
    if shots_path.exists():
        shots = json.loads(shots_path.read_text(encoding="utf-8"))["shots"]
        cuts = [float(s["cut"]) for s in shots if "cut" in s]
    else:
        cuts = [float(s["start"]) for s in tl["segments"]]

    cfg = load_config(Path(args.config) if args.config else None)
    rng = np.random.default_rng(args.seed)
    mix, peak = build_sfx(total, cfg, cuts, rng)

    out = Path(args.out) if args.out else (base / "assets" / "sfx.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())

    rms = 20 * np.log10(float(np.sqrt(np.mean(mix ** 2))) + 1e-12)
    print(f"SFX written: {out}")
    print(f"  时长 {total:.1f}s | 转场点 {len(cuts)} | peak {peak:.3f} | RMS {rms:.1f} dBFS")
    print("  提示：混入时按需加增益（本层约在人声下 10dB，通常 +3dB 起步再微调）")


if __name__ == "__main__":
    main()
