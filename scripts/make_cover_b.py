# -*- coding: utf-8 -*-
"""封面 B 版：划掉「哈勃定律」→ 浮现「哈勃-勒梅特定律」+ 印章「2018 改名」。

与 A 版共用同一套版式（人物 VS 条 + 主标 + 副标 + 品牌角标），
区别是主视觉区多一组「划掉→浮现」的公式对照，以及一枚印章。

用法:
    python make_cover_b.py --image <底图> --ratio 3:4|4:3 --top <裁切起点> \
        --left 勒梅特 --right 哈勃 --title 被遗忘的神父 \
        --subtitle 哈勃定律改名了 --out <输出.png>
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

FONT_BD = "C:/Windows/Fonts/msyhbd.ttc"
FONT_RG = "C:/Windows/Fonts/msyh.ttc"

GOLD = (255, 205, 90, 255)
CYAN = (0, 229, 255, 255)
WHITE = (255, 255, 255, 255)
RED = (226, 62, 62, 255)


def font(size, bold=True):
    return ImageFont.truetype(FONT_BD if bold else FONT_RG, size)


def draw_stamp(d, cx, cy, r, text_top, text_bottom):
    """红色印章：圆环 + 内文（做旧效果：随机缺墨）。"""
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=RED, width=7)
    d.ellipse((cx - r + 14, cy - r + 14, cx + r - 14, cy + r - 14),
              outline=RED, width=3)
    f1 = font(int(r * 0.42), True)
    f2 = font(int(r * 0.24), True)
    d.text((cx, cy - r * 0.28), text_top, font=f1, fill=RED, anchor="mm")
    d.text((cx, cy + r * 0.34), text_bottom, font=f2, fill=RED, anchor="mm")


def build(args):
    if args.ratio == "3:4":
        W, H, crop_h = 1080, 1440, 1440
    else:
        W, H, crop_h = 1440, 1080, 810

    src = Image.open(args.image).convert("RGBA")
    im = src.crop((0, args.top, W, args.top + crop_h))
    if args.ratio != "3:4":
        im = im.resize((W, H), Image.LANCZOS)
    d = ImageDraw.Draw(im)

    # ---- 人物 VS 条（与 A 版完全一致的版式，保证系列统一）----
    vs_f = font(70 if args.ratio == "3:4" else 64, True)
    vs_font = font(int((70 if args.ratio == "3:4" else 64) * 0.72), True)
    bbL = d.textbbox((0, 0), args.left, font=vs_f, stroke_width=5)
    bbR = d.textbbox((0, 0), args.right, font=vs_f, stroke_width=5)
    lw, rw = bbL[2], bbR[2]
    s = int((70 if args.ratio == "3:4" else 64) * 0.93)
    gap = int((70 if args.ratio == "3:4" else 64) * 0.32)
    total = lw + gap + 2 * s + gap + rw
    x0 = (W - total) // 2
    ny = int(H * 0.155)
    d.text((x0 + lw, ny), args.left, font=vs_f, fill=GOLD, anchor="rm",
           stroke_width=5, stroke_fill=(0, 0, 0, 240))
    cx = x0 + lw + gap + s
    d.polygon([(cx, ny - s), (cx + s, ny), (cx, ny + s), (cx - s, ny)],
              fill=(255, 255, 255, 255), outline=(8, 8, 8, 255))
    d.text((cx, ny + 2), "VS", font=vs_font, fill=(12, 12, 12, 255), anchor="mm")
    d.text((cx + s + gap, ny), args.right, font=vs_f, fill=CYAN, anchor="lm",
           stroke_width=5, stroke_fill=(0, 0, 0, 240))

    # ---- 公式对照区（主视觉中部）----
    # 2026-12-18 用户反馈：「哈勃-勒梅特定律」这种连字合名读者看不明白
    # 「原来叫什么、加上去叫什么」。改为三步递进：
    #   ① 哈勃定律（划掉）  ② ＋ 勒梅特  ③ 哈勃-勒梅特定律
    big = 66 if args.ratio == "3:4" else 60
    mid = 52 if args.ratio == "3:4" else 48
    f_big = font(big, True)
    f_mid = font(mid, True)
    f_plus = font(big, True)

    # 行①：旧名（白字，划红线）
    old = "哈勃定律"
    bb = d.textbbox((0, 0), old, font=f_big, stroke_width=4)
    ox = (W - (bb[2] - bb[0])) // 2
    cy = int(H * 0.255)
    d.text((ox, cy), old, font=f_big, fill=(205, 205, 205, 235),
           stroke_width=4, stroke_fill=(0, 0, 0, 235))
    y_line = cy + (bb[3] - bb[1]) * 0.52
    d.line((ox - 10, y_line + 6, ox + (bb[2] - bb[0]) + 10, y_line - 8),
           fill=RED, width=9)

    # 行②：＋ 勒梅特（加号红色高亮，名字金色）—— 一眼看出"加的是谁"
    cy2 = cy + 92
    plus = "＋"
    added = "勒梅特"
    bbP = d.textbbox((0, 0), plus, font=f_plus, stroke_width=4)
    bbA = d.textbbox((0, 0), added, font=f_big, stroke_width=4)
    seg_w = bbP[2] + 26 + (bbA[2] - bbA[0])
    sx0 = (W - seg_w) // 2
    d.text((sx0, cy2), plus, font=f_plus, fill=RED,
           stroke_width=4, stroke_fill=(0, 0, 0, 235))
    d.text((sx0 + bbP[2] + 26, cy2), added, font=f_big, fill=GOLD,
           stroke_width=4, stroke_fill=(0, 0, 0, 240))

    # 行③：新名（青色，呼应封面右人色）
    cy3 = cy2 + 88
    new = "哈勃-勒梅特定律"
    bb2 = d.textbbox((0, 0), new, font=f_mid, stroke_width=4)
    nx = (W - (bb2[2] - bb2[0])) // 2
    d.text((nx, cy3), new, font=f_mid, fill=CYAN,
           stroke_width=4, stroke_fill=(0, 0, 0, 240))

    # ---- 印章：放在行①「哈勃定律」右上角，直接对应"这个名字被改了" ----
    r = int(W * 0.070)
    sx = int(W * 0.855)
    sy = cy + int(r * 0.15)
    draw_stamp(d, sx, sy, r, "2018", "IAU 改名")

    # ---- 品牌角标 ----
    bf = font(36, True)
    bb3 = d.textbbox((0, 0), "理科Rap社", font=bf)
    x = W - (bb3[2] - bb3[0]) - 40
    d.rounded_rectangle((x - 14, 28, x + (bb3[2] - bb3[0]) + 14, 28 + 36 + 16),
                        radius=10, fill=(0, 0, 0, 150), outline=(57, 255, 136, 180), width=2)
    d.text((x, 38), "理科Rap社", font=bf, fill=(120, 255, 255, 255))

    # ---- 主标 + 副标（与 A 版同规格：主标120 / 副标44，下半暗区）----
    # 底衬 panel：A 版 cover_vs.py 有半透明深色底，B 版必须对齐，
    # 否则主标会直接压在星系亮核上、对比度不足（2026-12-18 实测发现）。
    if args.ratio == "3:4":
        pbox = (int(W * 0.05), int(H * 0.68), int(W * 0.95), int(H * 0.96))
        p_alpha = 185
    else:
        pbox = (int(W * 0.05), int(H * 0.63), int(W * 0.95), int(H * 0.96))
        p_alpha = 190
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(pbox, radius=18,
                                             fill=(4, 10, 12, p_alpha))
    im = Image.alpha_composite(im.convert("RGBA"), layer)
    d = ImageDraw.Draw(im)

    main_f = font(120 if args.ratio == "3:4" else 110, True)
    sub_f = font(44 if args.ratio == "3:4" else 42, False)
    my = int(H * (0.795 if args.ratio == "3:4" else 0.755))
    sy2 = int(H * (0.905 if args.ratio == "3:4" else 0.875))
    d.text((W // 2, my), args.title, font=main_f, fill=WHITE, anchor="mm",
           stroke_width=3, stroke_fill=(0, 0, 0, 240))
    if args.subtitle:
        d.text((W // 2, sy2), args.subtitle, font=sub_f, fill=(255, 214, 102, 255),
               anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0, 220))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.convert("RGB").save(out)
    print(f"saved {out} ({W}, {H})")


def main():
    ap = argparse.ArgumentParser(description="封面B：划掉哈勃定律→浮现哈勃-勒梅特定律")
    ap.add_argument("--image", required=True)
    ap.add_argument("--ratio", default="3:4", choices=["3:4", "4:3"])
    ap.add_argument("--top", type=int, default=240)
    ap.add_argument("--left", default="勒梅特")
    ap.add_argument("--right", default="哈勃")
    ap.add_argument("--title", default="被遗忘的神父")
    ap.add_argument("--subtitle", default="哈勃定律改名了")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    build(args)


if __name__ == "__main__":
    main()
