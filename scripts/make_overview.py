# -*- coding: utf-8 -*-
"""封面总览图：把同批封面横向拼在一张，方便一眼比选。

用法:
    python make_overview.py --out <总览.png> --images <a.png> <b.png> ...
"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_BD = "C:/Windows/Fonts/msyhbd.ttc"
PAD = 24
LABEL_H = 52
BG = (16, 18, 22)


def main():
    ap = argparse.ArgumentParser(description="封面总览拼图")
    ap.add_argument("--out", required=True)
    ap.add_argument("--images", nargs="+", required=True)
    args = ap.parse_args()

    ims = [Image.open(p).convert("RGB") for p in args.images]
    tw = max(i.width for i in ims)
    th = max(i.height for i in ims)
    total_w = PAD + (tw + PAD) * len(ims)
    total_h = PAD * 2 + th + LABEL_H

    canvas = Image.new("RGB", (total_w, total_h), BG)
    d = ImageDraw.Draw(canvas)
    f = ImageFont.truetype(FONT_BD, 30)

    for k, (p, im) in enumerate(zip(args.images, ims)):
        x = PAD + k * (tw + PAD)
        y = PAD + LABEL_H
        canvas.paste(im, (x, y))
        d.rectangle((x, y, x + im.width, y + im.height), outline=(60, 64, 72), width=1)
        name = Path(p).stem.replace("20261218-短版", "")
        d.text((x + 4, PAD + 6), name, font=f, fill=(235, 235, 235))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    print(f"saved {out} ({total_w}, {total_h})")


if __name__ == "__main__":
    main()
