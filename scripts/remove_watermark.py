# -*- coding: utf-8 -*-
"""去除 AI 生成图片右下角的「AI生成 / WORKBUDDY>」水印（用户默认规则）。

用法:
    python remove_watermark.py <图片目录> [更多目录...]
    python remove_watermark.py . --glob "*.png"

方法（调和插值修补 / Laplace inpainting）：
  1. 备份原图到 <目录>/_wm_orig/，脚本每次从备份读取，避免重复运行累积损坏；
  2. **自动检测**右下角水印的亮像素包围盒（不依赖固定坐标，兼容任意分辨率）；
  3. 在补丁区外扩一圈已知像素作 Dirichlet 边界条件；
  4. 迭代求解补丁区内的离散 Laplace 方程，使色块与四周无缝衔接；
  5. 叠加与邻域同强度的高频颗粒噪声，匹配画面胶片质感。

关键坑（2026-12-17 实测）：
  - 噪声强度基准必须用**高频残差 std**（`ref - blur(radius=2)`），不能用区域整体 std。
    水印区整体 std 可能高达 50，而真实背景 std 仅约 2 —— 用整体 std 会炸出明显噪声块。
  - 不要用「取左邻像素块横向拉伸」：那会留下明显色块（2026-12-16 实测失败）。
  - 自相关/迭代求解时必须显式保证边界条件有效，否则会算出伪值。
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ITER = 1200
SEED = 20261217
PAD = 6
# 自动检测：水印是右下角区域里的**近白/浅灰**文字，用亮度阈值提取
# 阈值取「该区域亮度 99 分位」与固定下限的较大者，避免把正常高光误判为水印
DETECT_REGION = (0.72, 0.72)   # (x 起始比例, y 起始比例) -> 右下角扫描区起点
                                # 注意：y 起点必须 < 1.0，否则 int(h*1.0)=h 使切片为空
MIN_LUM = 105.0               # 下限：水印主体亮度下限
MAX_LUM = 165.0               # 上限：略高于水印实测峰值(147~157)，排除强高光


def detect_wm_bbox(rgb: np.ndarray) -> tuple:
    """自动检测右下角水印的亮像素包围盒，返回 (x0,y0,x1,y1) 或 None。

    阈值逻辑（2026-12-17 调试要点）：
      - 水印实测亮度峰值 ~147–157（随分辨率缩放略变），而区域 99 分位可达 ~123–138。
      - **不能用 max(下限, p99)** —— 那会把水印主体（105–145）全滤掉，检测直接失败。
      - **上限也不能用 p99 + 余量** —— p99 已接近水印亮度，加余量后仍可能切掉水印峰值。
      - 正确做法：固定下限 MIN_LUM 筛候选，固定上限 MAX_LUM 封顶（略高于水印实测峰值），
        再用「三通道亮度接近」（spread 小）排除彩色高光。
      - 候选可能包含背景高光，故再按「右下角 + 靠边 + 集中成块」过滤。
    """
    h, w, _ = rgb.shape
    x0s = int(w * DETECT_REGION[0])
    y0s = int(h * DETECT_REGION[1])
    reg = rgb[y0s:, x0s:]
    if reg.size == 0:
        return None
    g = reg.mean(axis=2)
    spread = reg.max(axis=2) - reg.min(axis=2)
    cand = (g > MIN_LUM) & (g < MAX_LUM) & (spread < 60)
    ys, xs = np.where(cand)
    if len(ys) < 30:
        return None
    x0 = x0s + int(xs.min())
    x1 = x0s + int(xs.max())
    y0 = y0s + int(ys.min())
    y1 = y0s + int(ys.max())

    # 约束 1：跨度超限时说明背景高光把候选撑开了（如现代电网夜景）。
    # 此时**不做猜测性修补** —— 宁可跳过并明确报告，
    # 也不能产出"处理了但没处理干净"的半成品（实测会残留半个字 + 彩色噪点）。
    if (x1 - x0) > w * 0.22 or (y1 - y0) > h * 0.16:
        return None

    # 约束 2：补丁面积不能超过图幅的 2%
    # （实测水印面积占比约 0.49%；放宽到 6% 时会把大片背景高光误判为水印）
    area = (x1 - x0) * (y1 - y0)
    if area > w * h * 0.02:
        return None

    # 水印两行「AI生成 / WORKBUDDY>」延伸到画布边缘，
    # 贴边处可能因抗锯齿导致亮度不足而漏检 —— 直接把框延伸到右下角。
    x1 = w
    y1 = h

    return x0, y0, x1, y1


def _corner_density_box(cand: np.ndarray, x0s: int, y0s: int, w: int, h: int):
    """保留供调试用：找出右下角候选密度最高的网格块。

    注意：本函数**不参与**自动修补流程 —— 实测在背景高光复杂的图上
    （如现代电网夜景）它会定位到错误的块，产出"处理了但没处理干净"的半成品
    （残留半个字 + 彩色噪点）。宁可不处理，也不能留半成品。
    """
    grid = 24
    rw, rh = w - x0s, h - y0s
    if rw <= 0 or rh <= 0:
        return None
    bw, bh = max(1, rw // grid), max(1, rh // grid)
    best = None
    best_score = -1.0
    for gy in range(grid):
        for gx in range(grid):
            blk = cand[gy * bh:(gy + 1) * bh, gx * bw:(gx + 1) * bw]
            if blk.size == 0:
                continue
            dens = blk.mean()
            if dens < 0.05:
                continue
            ccx = (gx + 0.5) / grid
            ccy = (gy + 0.5) / grid
            dist = ((1 - ccx) ** 2 + (1 - ccy) ** 2) ** 0.5
            score = dens / (0.25 + dist)
            if score > best_score:
                best_score = score
                bx = x0s + gx * bw
                by = y0s + gy * bh
                best = (bx, by, bx + bw, by + bh)
    if best is None:
        return None
    bx0, by0, bx1, by1 = best
    return bx0, by0, min(w, bx1 + bw), min(h, by1 + bh)


def inpaint_region(rgb: np.ndarray, x0: int, y0: int, x1: int, y1: int,
                   iterations: int = ITER) -> np.ndarray:
    """对矩形区域做调和插值修补（局部求解，向量化）。"""
    h, w, _ = rgb.shape
    m = 6
    wx0, wy0 = max(0, x0 - m), max(0, y0 - m)
    wx1, wy1 = min(w, x1 + m), min(h, y1 + m)
    win = rgb[wy0:wy1, wx0:wx1].astype(np.float32).copy()

    unknown = np.zeros(win.shape[:2], dtype=bool)
    unknown[y0 - wy0:y1 - wy0, x0 - wx0:x1 - wx0] = True

    # 初值：逐行线性插值（由该行已知像素向内插值）
    tmp = win.copy()
    for c in range(3):
        col = tmp[:, :, c]
        for r in range(win.shape[0]):
            row_known = ~unknown[r]
            if not row_known.any():
                continue
            idx = np.where(row_known)[0]
            vals = col[r, idx]
            full = np.interp(np.arange(win.shape[1]), idx, vals)
            col[r, unknown[r]] = full[unknown[r]]
        tmp[:, :, c] = col
    win = tmp

    for _ in range(iterations):
        up = np.empty_like(win); dn = np.empty_like(win)
        lf = np.empty_like(win); rt = np.empty_like(win)
        up[1:] = win[:-1]; up[0] = win[0]
        dn[:-1] = win[1:]; dn[-1] = win[-1]
        lf[:, 1:] = win[:, :-1]; lf[:, 0] = win[:, 0]
        rt[:, :-1] = win[:, 1:]; rt[:, -1] = win[:, -1]
        avg = (up + dn + lf + rt) / 4.0
        win[unknown] = avg[unknown]

    out = rgb.astype(np.float32).copy()
    out[y0:y1, x0:x1] = win[y0 - wy0:y1 - wy0, x0 - wx0:x1 - wx0]
    return out


def remove_one(path: Path, bak: Path) -> bool:
    """处理单张图。返回 True 表示已去水印。"""
    orig_path = bak / path.name
    if not orig_path.exists():
        Image.open(path).convert("RGB").save(orig_path)
    im = Image.open(orig_path).convert("RGB")
    rgb = np.asarray(im).astype(np.float32)

    bbox = detect_wm_bbox(rgb)
    if bbox is None:
        print(f"  ⚠ skip (未可靠检出水印，背景可能过亮) {path.name} —— 需人工确认", flush=True)
        return False
    x0, y0, x1, y1 = bbox
    # 向右下外扩，覆盖水印两行的完整范围
    x0 = max(0, x0 - PAD)
    y0 = max(0, y0 - PAD)
    x1 = min(rgb.shape[1], x1 + PAD)
    y1 = min(rgb.shape[0], y1 + PAD)

    out = inpaint_region(rgb, x0, y0, x1, y1)

    # 匹配邻域颗粒感：取补丁左侧邻域的**高频残差**标准差
    ref = rgb[y0:y1, max(0, x0 - 160):x0]
    if ref.size:
        blur = np.asarray(
            Image.fromarray(ref.astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius=2)),
            dtype=np.float32,
        )
        noise = float(np.std(ref - blur))
    else:
        noise = 1.5
    rng = np.random.default_rng(SEED)
    out[y0:y1, x0:x1] += rng.normal(0, max(noise, 0.6), (y1 - y0, x1 - x0, 3))

    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(path)

    # 验收：覆盖区残余亮像素数应为 0
    resid = out[y0:y1, x0:x1].mean(axis=2)
    left = int((resid > MIN_LUM).sum())
    print(f"  dewatermarked {path.name} region=({x0},{y0},{x1},{y1}) "
          f"noise={noise:.2f} residual_bright={left}", flush=True)
    return True


def main():
    ap = argparse.ArgumentParser(description="去除 AI 生成图片水印（自动检测包围盒）")
    ap.add_argument("dirs", nargs="+", help="图片目录（可多个）")
    ap.add_argument("--glob", default="*.png", help="匹配的文件名模式（默认 *.png）")
    args = ap.parse_args()

    total = 0
    for d in args.dirs:
        folder = Path(d).resolve()
        if not folder.is_dir():
            print(f"[WARN] 目录不存在: {folder}", file=sys.stderr)
            continue
        bak = folder / "_wm_orig"
        bak.mkdir(exist_ok=True)
        for p in sorted(folder.glob(args.glob)):
            if p.parent.name == "_wm_orig":
                continue
            if remove_one(p, bak):
                total += 1
    print(f"WM_DONE processed={total}", flush=True)


if __name__ == "__main__":
    main()
