# -*- coding: utf-8 -*-
"""平台封面生成器：从竖屏底图裁出 3:4（抖音竖封面）或 4:3（横封面位）。

依赖：Pillow（用已装 edge-tts 的那个 Python 解释器即可）。
品牌字样从 --brand-config 指向的文件读取 BRAND；不传则用脚本内默认值。

示例：
  python make_cover.py --image bg/v05_arc.png --ratio 3:4 --top 210 \
      --title "电流战争" --subtitle "你家插座里的电，是赢来的" \
      --out cover_3x4.png --brand-config ./brand_config.py
  python make_cover.py --image bg/v05_arc.png --ratio 4:3 --top 300 \
      --title "电流战争" --subtitle "你家插座里的电，是赢来的" \
      --out cover_4x3.png
"""
import argparse, importlib.util
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

FONT_BD = "C:/Windows/Fonts/msyhbd.ttc"
FONT_RG = "C:/Windows/Fonts/msyh.ttc"
DEFAULT_BRAND = "理科Rap社"

SPECS = {
    "3:4": dict(W=1080, H=1440, crop_h=1440, main=132, sub=44,
                main_y=0.795, sub_y=0.905, panel=(0.05, 0.68, 0.95, 0.96),
                panel_alpha=185, brand_scale=1.2),
    "4:3": dict(W=1440, H=1080, crop_h=810,  main=116, sub=42,
                main_y=0.755, sub_y=0.875, panel=(0.05, 0.63, 0.95, 0.96),
                panel_alpha=190, brand_scale=1.3),
}

def load_brand(path):
    if not path:
        return DEFAULT_BRAND
    spec = importlib.util.spec_from_file_location("_brand_cfg", Path(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "BRAND", DEFAULT_BRAND)

def font(size, bold=True):
    return ImageFont.truetype(FONT_BD if bold else FONT_RG, size)

def shade(img, box, alpha):
    layer = Image.new("RGBA", img.size, (0,0,0,0))
    ImageDraw.Draw(layer).rounded_rectangle(box, radius=16, fill=(4,10,12,alpha))
    return Image.alpha_composite(img, layer)

def glow_text(d, xy, text, fnt, fill, glow, stroke=2):
    x, y = xy
    if glow:
        for dx, dy in [(0,3),(0,-3),(3,0),(-3,0),(2,2),(-2,-2)]:
            d.text((x+dx,y+dy), text, font=fnt, fill=glow, anchor="mm")
    d.text((x,y), text, font=fnt, fill=fill, anchor="mm",
           stroke_width=stroke, stroke_fill=(0,0,0))

def build(args):
    s = SPECS[args.ratio]
    W, H = s["W"], s["H"]
    im = Image.open(args.image).convert("RGBA")
    crop = im.crop((0, args.top, im.width, args.top + s["crop_h"]))
    if crop.size != (W, H):
        crop = crop.resize((W, H), Image.Resampling.LANCZOS)

    px = (int(W*s["panel"][0]), int(H*s["panel"][1]),
          int(W*s["panel"][2]), int(H*s["panel"][3]))
    im = shade(crop, px, s["panel_alpha"])
    d = ImageDraw.Draw(im)

    glow_text(d, (W//2, int(H*s["main_y"])), args.title, font(s["main"]),
              (255,255,255,255), (0,150,180,190))
    glow_text(d, (W//2, int(H*s["sub_y"])), args.subtitle, font(s["sub"], False),
              (255,214,102,255), None, stroke=1)

    brand = load_brand(args.brand_config)
    fs = int(30*s["brand_scale"]); bf = font(fs, True)
    tw = d.textbbox((0,0), brand, font=bf)[2]
    x, y = W - tw - int(36*s["brand_scale"]), int(30*s["brand_scale"])
    d.rounded_rectangle((x-14, y-6, x+tw+14, y+fs+10), radius=8,
                        fill=(0,0,0,150), outline=(57,255,136,180), width=2)
    d.text((x, y), brand, font=bf, fill=(120,255,255,255))

    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    im.convert("RGB").save(out, quality=95)
    print("saved", out, im.size)

def main():
    ap = argparse.ArgumentParser(description="平台封面生成器（3:4 / 4:3）")
    ap.add_argument("--image", required=True, help="竖屏底图 PNG（1080×1920 等）")
    ap.add_argument("--ratio", choices=SPECS.keys(), required=True)
    ap.add_argument("--top", type=int, required=True, help="从底图顶部裁掉的像素数，先拼对比图选定")
    ap.add_argument("--title", required=True, help="主标大字")
    ap.add_argument("--subtitle", default="", help="副标小字")
    ap.add_argument("--out", required=True, help="输出 PNG 路径")
    ap.add_argument("--brand-config", default="", help="含 BRAND 变量的配置文件路径")
    build(ap.parse_args())

if __name__ == "__main__":
    main()
