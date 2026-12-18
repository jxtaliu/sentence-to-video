# -*- coding: utf-8 -*-
"""竖屏叠字区局部压暗（为标题/副标/字幕带腾出可读背景）。

用法:
    python darken_bands.py <图片目录> [--out 输出目录]

【为什么用「钟形包络 + 二分逼近」】
2026-12-18 实测踩坑记录：
  1. 纯渐变压不住「上亮下暗」的画面（v05 梵蒂冈穹顶光柱）；
  2. 加「恒定底压」后，带边界出现**可见水平硬边** ——
     因为 alpha 在带边缘是 0 → 常数的阶跃，
     smoothstep 只平滑了渐变项、没平滑底压项，边界照样跳。
  3. 正确解法：整条 alpha 曲线用**钟形包络**（两端归零、中间峰值），
     保证 y0/y1 处 alpha=0 且一阶导为0，视觉完全无缝；
     再用**二分法**自动放大整体系数，直到带内均亮达标。

原理：
  alpha(y) = peak(y) * env(y)，env 为 smoothstep 上升 × smoothstep 下降；
  向纯黑按 alpha 插值（即乘以 1-alpha）。
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image

W, H = 1080, 1920

# (y_start, y_end, 目标均亮上限, 峰值压暗强度)
BANDS = [
    (380, 700, 62.0, 0.62),     # 标题+副标带
    (960, 1270, 70.0, 0.50),    # 字幕带
]

# 特殊处理：这些图整体过亮（星云亮区、台灯等高光构图），
# 需要比全局系数更强的额外压制，否则带内均值压不到 62。
HARD_PUSH = {
    "v02_paper.png": 0.22,
    "v07_ending.png": 0.20,
}


def smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def envelope(y: int, y0: int, y1: int, up: float = 0.32) -> float:
    """钟形包络：两端为 0，中间接近 1，一阶导在两端为 0。"""
    if y < y0 or y >= y1:
        return 0.0
    t = (y - y0) / max(1, (y1 - y0))
    rise = smoothstep(t / up)
    fall = smoothstep((1.0 - t) / (1.0 - up))
    return rise * fall


def band_peak(y: int, y0: int, y1: int, strength: float) -> float:
    """带内峰值分布：上重下轻（叠字带上部要压得更狠）。"""
    t = (y - y0) / max(1, (y1 - y0))
    return strength * (0.72 + 0.28 * (1.0 - t))


def apply_darken(a: np.ndarray, sx: float, sy: float, coef: float):
    """按系数 coef 施加一次压暗，返回结果与各带达成情况。"""
    out = a.copy()
    lum = a.mean(axis=2)
    achieved = []
    for y0, y1, target, strength in BANDS:
        py0, py1 = int(y0 * sy), int(y1 * sy)
        x0, x1 = int(60 * sx), int(885 * sx)
        region = lum[py0:py1, x0:x1]
        if region.size == 0:
            continue
        cur = float(region.mean())
        for y in range(py0, py1):
            env = envelope(y, py0, py1)
            if env <= 0.0005:
                continue
            alpha = band_peak(y, py0, py1, strength) * env * coef
            alpha = min(0.93, alpha)
            out[y, :, :] = out[y, :, :] * (1.0 - alpha)
        achieved.append((y0, y1, target, cur))
    return out, achieved


def process(src: Path, dst: Path):
    im = Image.open(src).convert("RGB")
    a = np.asarray(im).astype(np.float32)
    h, w, _ = a.shape
    sy, sx = h / H, w / W

    # 先用 coef=1 试跑，看哪些带超标
    _, probe = apply_darken(a, sx, sy, 1.0)
    need = {}
    for y0, y1, target, cur in probe:
        if cur > target:
            need[(y0, y1)] = (cur - target) / cur   # 需要额外压掉的相对量

    # 副标带单独判定：标题带达标但副标带超标时也要处理
    # （标题 Y520±70 / 副标 Y630±45，两个区间会互相掩盖亮度问题）
    def sub_mean(arr):
        r = arr[int(585 * sy):int(675 * sy), int(60 * sx):int(885 * sx)]
        return float(r.mean()) if r.size else 0.0

    if not need and sub_mean(a) <= 62.0:
        out, _ = apply_darken(a, sx, sy, 1.0)
        report = "no-op"
    else:
        # 二分：找最小系数使所有带达标
        lo, hi = 1.0, 6.0
        best = None
        for _ in range(24):
            mid = (lo + hi) / 2
            out, ach = apply_darken(a, sx, sy, mid)
            ok = True
            for y0, y1, target, cur in ach:
                # ach 里存的是施加前的 cur，需重测
                pass
            lum2 = out.mean(axis=2)
            ok = True
            for y0, y1, target, _ in BANDS:
                r = lum2[int(y0 * sy):int(y1 * sy), int(60 * sx):int(885 * sx)]
                if r.size and r.mean() > target:
                    ok = False
                    break
            # 副标带单独判定
            if ok and sub_mean(out) > 62.0:
                ok = False
            if ok:
                best = (mid, out)
                hi = mid
            else:
                lo = mid
        if best is None:
            out, _ = apply_darken(a, sx, sy, hi)
            best = (hi, out)
        out = best[1]
        report = f"coef={best[0]:.3f}"

    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(dst)

    lum2 = np.asarray(Image.open(dst).convert("RGB")).astype(np.float32).mean(axis=2)
    res = []
    for y0, y1, target, _ in BANDS:
        r = lum2[int(y0 * sy):int(y1 * sy), int(60 * sx):int(885 * sx)]
        res.append(f"Y{y0}-{y1}={r.mean():.1f}(≤{target:.0f})")
    res.append(f"副标={sub_mean(lum2):.1f}(≤62)")
    return f"{report} " + " ".join(res)


def main():
    ap = argparse.ArgumentParser(description="竖屏叠字区局部压暗")
    ap.add_argument("src", help="源图片目录")
    ap.add_argument("--out", default=None, help="输出目录（默认覆盖源目录）")
    ap.add_argument("--glob", default="*.png")
    args = ap.parse_args()

    src_dir = Path(args.src).resolve()
    out_dir = Path(args.out).resolve() if args.out else src_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    for p in sorted(src_dir.glob(args.glob)):
        if p.parent.name.startswith("_"):
            continue
        dst = out_dir / p.name
        r = process(p, dst)
        print(f"  darkened {p.name}  {r}", flush=True)
    print("DARKEN_DONE", flush=True)


if __name__ == "__main__":
    main()
