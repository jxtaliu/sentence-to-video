# -*- coding: utf-8 -*-
"""「科学史人物对决」系列封面生成器：人物 VS 条 + 主标 + 副标 三层结构。

【设计依据（2026-12-18）】

抖音信息流里封面只有约 200px 宽，这是封面的真正考场。
实测缩略图可读性后确定三层信息结构：

    ┌─────────────────────────────────┐
    │      牛顿  ◇VS  莱布尼茨        │  中上部，人物对立条
    │      （金色 vs 青色，双色区分）   │
    │                                 │
    │         （画面主体）             │
    │                                 │
    │    微积分是谁发明的              │  下部主标（问句）
    │  一个人赢了官司，一个人输了一生  │  副标（冲突）
    └─────────────────────────────────┘

**为什么是「名字」而不是「头像」**：
- 小脸在 200px 缩略图下几乎无法辨识，观众第一反应是"不认识这谁"；
- 文字名字在同尺寸下 100% 可读，且中文人名辨识度高；
- 头像只给"已经知道这两人是谁"的观众看，名字是给"不知道"的观众看——
  冷启动阶段要的是后者。
- 若要在视频内用头像（如交锋镜两人对峙），那是视频素材问题，不影响封面。

**为什么主副标字号要比现状略大**：
三层信息在 200px 下会互相挤压，主副标必须保持可读。

【系列一致性】
同一系列所有封面共用此结构，只换人物名、底图与文案。
左人固定金色、右人固定青色、VS 固定白色菱形徽章——视觉识别统一。

【用法】
    python cover_vs.py --image <底图.png> --ratio 3:4 --top 240 \
        --left 牛顿 --right 莱布尼茨 \
        --title 微积分是谁发明的 \
        --subtitle 一个人赢了官司，一个人输了一生 \
        --out <输出.png> [--brand-config <brand_config.py>]

    python cover_vs.py --image <底图.png> --ratio 4:3 --top 480 ...
"""
import argparse
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    sys.exit("[ERROR] 需要 Pillow，请用已装依赖的 Python 解释器")

# 主副标规格与 make_cover.py 完全一致——本脚本不改动主副标的任何参数
sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_cover import SPECS, font, shade, glow_text  # noqa: E402

# 颜色：左人金、右人青（系列固定）
LEFT_COLOR = (255, 205, 90, 255)
RIGHT_COLOR = (0, 229, 255, 255)
BAR_FILL = (12, 14, 18, 225)
BAR_OUTLINE = (255, 205, 90, 110)
PANEL_FILL = (10, 12, 16, 200)
TEXT_MAIN = (255, 255, 255, 255)
TEXT_SUB = (255, 205, 90, 255)

FONT_BD = "C:/Windows/Fonts/msyhbd.ttc"
FONT_RG = "C:/Windows/Fonts/msyh.ttc"


def font(size, bold=True):
    return ImageFont.truetype(FONT_BD if bold else FONT_RG, size)


def resolve_font(bold=True, override=None):
    if override:
        return ImageFont.truetype(override, bold and 58 or 34)
    for p in ([FONT_BD, FONT_RG] if bold else [FONT_RG, FONT_BD]):
        if Path(p).exists():
            return ImageFont.truetype(p, bold and 58 or 34)
    return ImageFont.load_default()


def load_brand(brand_config):
    """从统一配置读品牌字样；读不到返回空（不加角标）。"""
    if not brand_config:
        return ""
    try:
        sys.path.insert(0, str(Path(brand_config).resolve().parent))
        import importlib.util
        spec = importlib.util.spec_from_file_location("brand_config", brand_config)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return getattr(mod, "BRAND", "")
    except Exception:
        return ""


def crop_to(img, ratio, top):
    """按目标比例从 top 处裁切并缩放。"""
    W, H = img.size
    if ratio == "3:4":
        tw, th = 1080, 1440
    elif ratio == "4:3":
        tw, th = 1440, 1080
    else:
        tw, th = 1920, 1080
    if top + th <= H and W >= tw:
        out = img.crop((0, top, min(W, tw), top + th))
        if out.size[0] < tw:
            out = img.crop(((W - tw) // 2, top, (W - tw) // 2 + tw, top + th))
    else:
        out = img.resize((tw, th), Image.LANCZOS)
    return out.resize((tw, th), Image.LANCZOS)


def draw_vs_bar(d, W, cy, fs):
    """人物 VS 条：深底衬 + 左人金 / 右人青 + 中间白色菱形 VS。"""
    vsf = font(int(fs * 0.72))
    d.rounded_rectangle((60, cy - 78, W - 60, cy + 78), radius=14,
                        fill=BAR_FILL, outline=BAR_OUTLINE, width=3)
    cx = W // 2
    s = int(fs * 0.95)
    d.polygon([(cx, cy - s), (cx + s, cy), (cx, cy + s), (cx - s, cy)],
              fill=(255, 255, 255, 252), outline=(12, 14, 18, 255))
    d.text((cx, cy + 2), "VS", font=vsf, fill=(16, 16, 16, 255), anchor="mm")


def build(image, ratio, top, left, right, title, subtitle, brand, out):
    """完全复用 make_cover.py 的主副标绘制（参数一字不改），
    仅在画面中上部（主副标面板之上）叠加一条人物 VS 条。"""
    spec = SPECS[ratio]
    W, H = spec["W"], spec["H"]
    img = Image.open(image).convert("RGBA")
    # 裁切：与 make_cover 一致（crop_h 高度，top 起点）
    if ratio == "3:4":
        im = img.crop((0, top, W, top + spec["crop_h"]))
    else:
        im = img.crop((0, top, W, top + spec["crop_h"])).resize((W, H), Image.LANCZOS)

    # ↓↓↓ 主副标：以下完全照搬 make_cover.py，原样保留 ↓↓↓
    px = (int(W * spec["panel"][0]), int(H * spec["panel"][1]),
          int(W * spec["panel"][2]), int(H * spec["panel"][3]))
    im = shade(im, px, spec["panel_alpha"])
    d = ImageDraw.Draw(im)
    glow_text(d, (W // 2, int(H * spec["main_y"])), title,
              font(spec["main"]), (255, 255, 255, 255), (0, 150, 180, 190), stroke=2)
    if subtitle:
        glow_text(d, (W // 2, int(H * spec["sub_y"])), subtitle,
                  font(spec["sub"], False), (255, 214, 102, 255), None, stroke=1)
    # ↑↑↑ 主副标结束 ↑↑↑

    # 品牌角标：与 make_cover 一致
    if brand:
        fs = int(30 * spec["brand_scale"])
        bf = font(fs, True)
        bb = d.textbbox((0, 0), brand, font=bf)
        tw = bb[2] - bb[0]
        x, y = W - tw - int(36 * spec["brand_scale"]), int(30 * spec["brand_scale"])
        d.rounded_rectangle((x - 14, y - 6, x + tw + 14, y + fs + 10), radius=8,
                            fill=(0, 0, 0, 150), outline=(57, 255, 136, 180), width=2)
        d.text((x, y), brand, font=bf, fill=(120, 255, 255, 255))

    # 人物 VS 条：画在主副标面板上方的空白区，不改动原有内容
    ny = int(H * 0.30)          # 中上部
    fs = 58 if ratio == "3:4" else 46
    vsf = font(int(fs * 0.72))
    d.rounded_rectangle((60, ny - 78, W - 60, ny + 78), radius=14,
                        fill=BAR_FILL, outline=BAR_OUTLINE, width=3)
    d.text((int(W * 0.235), ny), left, font=font(fs), fill=LEFT_COLOR, anchor="mm")
    d.text((int(W * 0.765), ny), right, font=font(fs), fill=RIGHT_COLOR, anchor="mm")
    cx = W // 2
    s = int(fs * 0.95)
    d.polygon([(cx, ny - s), (cx + s, ny), (cx, ny + s), (cx - s, ny)],
              fill=(255, 255, 255, 252), outline=(12, 14, 18, 255))
    d.text((cx, ny + 2), "VS", font=vsf, fill=(16, 16, 16, 255), anchor="mm")

    im.convert("RGB").save(out)
    return (W, H)


def main():
    ap = argparse.ArgumentParser(description="科学史人物对决系列封面生成器（人物 VS 条三层结构）")
    ap.add_argument("--image", required=True, help="底图（原始背景图，不用成片抽帧）")
    ap.add_argument("--ratio", default="3:4", choices=["3:4", "4:3", "16:9"])
    ap.add_argument("--top", type=int, default=240, help="裁切起点 Y")
    ap.add_argument("--left", required=True, help="左侧人物名")
    ap.add_argument("--right", required=True, help="右侧人物名")
    ap.add_argument("--title", default="", help="主标")
    ap.add_argument("--subtitle", default="", help="副标")
    ap.add_argument("--out", required=True)
    ap.add_argument("--brand-config", default="", help="brand_config.py 路径")
    args = ap.parse_args()

    brand = load_brand(args.brand_config)
    size = build(args.image, args.ratio, args.top, args.left, args.right,
                 args.title, args.subtitle, brand, args.out)
    print(f"saved {args.out} {size}")


if __name__ == "__main__":
    main()
