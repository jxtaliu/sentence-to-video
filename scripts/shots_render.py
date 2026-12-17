# -*- coding: utf-8 -*-
"""镜头表驱动的画面渲染与合成（多镜 + 多运镜）。

用法:
    python shots_render.py --project .              # 渲染全部镜头并合成画面母版
    python shots_render.py --project . --shots 3 5  # 只渲染指定镜头
    python shots_render.py --project . --compose    # 渲染后直接重封装成片（用已混好的 audio_mix）

【为什么需要它】
主线 `gen_frames.py` 是「一段文案 = 一张静止画面 + 缓慢推近」。
短视频留存要求更细的画面节奏（经验值：镜头密度 ≥ 1 个/10 秒，前 20 秒至少切 4 次），
本脚本用「镜头表」把画面拆成多镜，并支持 4 种运镜破除单调。

【镜头表 shots.json 结构】
{
  "shots": [
    { "id": 1, "start": 0.0, "cut": 3.0, "img": "bg01.png",
      "label": "第一幕 · 开场", "title": "主标题", "subtitle": "副标题",
      "bullet": "底部要点", "accent": "右下角亮点",
      "motion": "in" }          # in 推近 / out 拉远 / left 左移 / right 右移
  ],
  "logo": "理科Rap社"
}
- `cut` = 该镜结束时刻（秒），应对齐 narration.vtt 的句子边界，保证音画同步换镜。
- `img` 位于 <project>/assets/bg/ 目录。
- `logo` 右上角 Logo 字样（留空则不加）。

【叠加层样式】
默认走「赛博朋克电影」风格（故障艺术错位标题 + 霓虹标签 + 描边大字）。
其他风格可扩展 PALETTE。
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 25

PALETTE = {
    "cyber": dict(
        font_bold="C:/Windows/Fonts/msyhbd.ttc",
        font_reg="C:/Windows/Fonts/msyh.ttc",
        accent=(57, 255, 136, 255),
        accent2=(0, 229, 255, 255),
        title=(255, 255, 255, 255),
        stroke=(0, 0, 0, 255),
        glitch=True,
        title_size=104, sub_size=44, bullet_size=34,
        label_size=30, logo_size=32, footer_size=24, pageno_size=26,
        kicker_pos=(64, 52), logo_right=64,
    ),
}


def font(path, size):
    return ImageFont.truetype(path, size)


def draw_center(d, text, y, fnt, fill, stroke_w=0, stroke_fill=None,
                glitch=False, glitch_c=(255, 0, 80, 120), glitch_b=(0, 200, 255, 120)):
    box = d.textbbox((0, 0), text, font=fnt, stroke_width=stroke_w)
    tw = box[2] - box[0]
    x = (W - tw) // 2
    if glitch:
        d.text((x - 4, y + 2), text, font=fnt, fill=glitch_c)
        d.text((x + 4, y - 2), text, font=fnt, fill=glitch_b)
    d.text((x, y), text, font=fnt, fill=fill, stroke_width=stroke_w, stroke_fill=stroke_fill)


def fit(text, fnt_size, max_w, p, bold=True):
    """字号自适应：超出宽度则等比缩小。"""
    path = p["font_bold"] if bold else p["font_reg"]
    size = fnt_size
    while size > 24:
        f = font(path, size)
        if f.getbbox(text)[2] - f.getbbox(text)[0] <= max_w:
            return f
        size -= 4
    return font(path, 24)


def render_overlay(shot, total, logo, footer, p, out_path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    kicker = shot.get("label", "")
    if kicker:
        kf = font(p["font_reg"], p["label_size"])
        kb = d.textbbox((0, 0), kicker, font=kf)
        kw = kb[2] - kb[0]
        x, y = p["kicker_pos"]
        d.rounded_rectangle((x, y, x + kw + 40, y + 56), radius=8,
                            fill=(0, 0, 0, 160), outline=p["accent"], width=2)
        d.text((x + 20, y + 12), kicker, font=kf, fill=p["accent"])

    if logo:
        lf = font(p["font_bold"], p["logo_size"])
        lw = d.textbbox((0, 0), logo, font=lf)[2]
        lx = W - p["logo_right"] - lw
        d.rounded_rectangle((lx - 20, 50, W - 44, 110), radius=10,
                            fill=(0, 0, 0, 180), outline=p["accent"], width=2)
        d.text((lx, 62), logo, font=lf, fill=p["accent2"])

    title = shot.get("title", "")
    if title:
        tf = fit(title, p["title_size"], 1700, p, bold=True)
        draw_center(d, title, 470, tf, p["title"], stroke_w=8, stroke_fill=p["stroke"],
                    glitch=p["glitch"])

    subtitle = shot.get("subtitle", "")
    if subtitle:
        sf = fit(subtitle, p["sub_size"], 1500, p, bold=False)
        draw_center(d, subtitle, 600, sf, p["accent2"], stroke_w=5, stroke_fill=p["stroke"],
                    glitch=False)

    d.line((W // 2 - 110, 672, W // 2 + 110, 672), fill=p["accent"], width=4)

    bullet = shot.get("bullet", "")
    if bullet:
        bf = fit(bullet, p["bullet_size"], 1300, p, bold=False)
        bb = d.textbbox((0, 0), bullet, font=bf)
        bw = bb[2] - bb[0]
        bx = (W - bw) // 2
        d.rounded_rectangle((bx - 30, 706, bx + bw + 30, 772), radius=8,
                            fill=(0, 0, 0, 150), outline=(57, 255, 136, 120), width=2)
        d.text((bx, 720), bullet, font=bf, fill=(225, 255, 235, 255))

    if footer:
        d.text((70, H - 92), footer, font=font(p["font_reg"], p["footer_size"]),
               fill=(57, 255, 136, 170))
    sid = int(shot["id"])
    pno = f"{sid:02d} / {total:02d}"
    pf = font(p["font_bold"], p["pageno_size"])
    pw = d.textbbox((0, 0), pno, font=pf)[2]
    d.text((W - 70 - pw, H - 92), pno, font=pf, fill=(0, 229, 255, 190))

    img.save(out_path)


def motion_vf(kind, frames, w=W, h=H):
    """按运镜类型生成 zoompan 表达式。"""
    n = max(2, frames)
    if kind == "out":
        z, x, y = "max(zoom-0.00030,1.0)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif kind == "left":
        z, y = "min(zoom+0.00018,1.06)", "ih/2-(ih/zoom/2)"
        x = f"(iw-iw/zoom)*(on/{n})"
    elif kind == "right":
        z, y = "min(zoom+0.00018,1.06)", "ih/2-(ih/zoom/2)"
        x = f"(iw-iw/zoom)*(1-on/{n})"
    else:
        z, x, y = "min(zoom+0.00030,1.08)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    return f"zoompan=z='{z}':d={frames}:x='{x}':y='{y}':s={w}x{h}:fps={FPS}"


def main():
    ap = argparse.ArgumentParser(description="镜头表驱动的画面渲染")
    ap.add_argument("--project", default=".")
    ap.add_argument("--shots", nargs="*", type=int, help="只渲染指定镜头 id")
    ap.add_argument("--style", default="cyber", choices=list(PALETTE.keys()))
    ap.add_argument("--compose", action="store_true", help="渲染后用 assets/audio_mix.m4a 重封装成片")
    args = ap.parse_args()

    base = Path(args.project).resolve()
    assets = base / "assets"
    shots_path = assets / "shots.json"
    if not shots_path.exists():
        raise SystemExit(f"[ERROR] 找不到 {shots_path}")
    cfg = json.loads(shots_path.read_text(encoding="utf-8"))
    shots = cfg["shots"]
    logo = cfg.get("logo", "")

    meta = json.loads((base / "segments.json").read_text(encoding="utf-8"))["meta"]
    footer = meta.get("footer", "")

    bg_dir = assets / "bg"
    ov_dir = assets / "overlays"
    seg_dir = assets / "segments_video"
    for d in (ov_dir, seg_dir):
        d.mkdir(parents=True, exist_ok=True)

    p = PALETTE[args.style]
    total = len(shots)
    only = set(args.shots) if args.shots else None

    # 1) 叠加层
    for s in shots:
        sid = int(s["id"])
        if only is not None and sid not in only:
            continue
        render_overlay(s, total, logo, footer, p, ov_dir / f"ov{sid:02d}.png")
    print(f"overlays rendered: {total if not only else len(only)}", flush=True)

    # 2) 镜头片段
    seg_files = []
    for s in shots:
        sid = int(s["id"])
        if only is not None and sid not in only:
            continue
        img = bg_dir / s["img"]
        ov = ov_dir / f"ov{sid:02d}.png"
        if not img.exists():
            raise SystemExit(f"[ERROR] 缺少背景图 {img}")
        start = float(s["start"])
        dur = float(s["cut"]) - start
        if dur <= 0.05:
            raise SystemExit(f"[ERROR] 镜头 {sid} 时长异常 {dur:.3f}s")
        frames = max(2, int(round(dur * FPS)))
        out = seg_dir / f"seg{sid:02d}.mp4"
        vf = (motion_vf(s.get("motion", "in"), frames)
              + ",format=yuv420p[bg];[bg][1:v]overlay=0:0:format=auto,format=yuv420p")
        subprocess.run([
            "ffmpeg", "-y", "-v", "error",
            "-loop", "1", "-framerate", str(FPS), "-i", str(img),
            "-i", str(ov), "-filter_complex", vf, "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-an", str(out),
        ], check=True)
        seg_files.append(out)
        print(f"  shot {sid:02d} ({dur:5.2f}s) {s.get('motion','in'):5} <- {s['img']}", flush=True)

    if only is not None:
        print("PARTIAL_RENDER_DONE（未拼接，需全量渲染后再拼接）")
        return

    # 3) 拼接
    concat_txt = assets / "video_concat.txt"
    concat_txt.write_text("\n".join(f"file 'segments_video/{p.name}'" for p in seg_files),
                          encoding="utf-8")
    silent = assets / "video_silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
                    "-i", str(concat_txt), "-c", "copy", str(silent)], check=True)
    print("  concatenated silent video", flush=True)

    # 4) 字幕
    raw = (assets / "narration.vtt").read_text(encoding="utf-8")
    if raw.startswith("WEBVTT"):
        raw = "\n".join(raw.splitlines()[1:]).lstrip("\n")
    (base / "subs_clean.srt").write_text(raw, encoding="utf-8")
    make_ass = Path(__file__).resolve().parent / "make_ass.py"
    subprocess.run([sys.executable, str(make_ass), "--project", str(base)], check=True)

    # 5) 成片
    tl = json.loads((assets / "timeline.json").read_text(encoding="utf-8"))
    total_dur = float(tl["total_duration"])
    audio = assets / "audio_mix.m4a"
    if not audio.exists():
        audio = assets / "narration.mp3"
    final = base.parent / f"{meta.get('date', '')}-{meta.get('title', '')}-口播视频.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(silent), "-i", str(audio),
        "-vf", "ass=subs.ass",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-t", f"{total_dur}", str(final),
    ], check=True, cwd=str(base))
    print(f"FINAL={final}")
    print("SHOTS_RENDER_DONE")


if __name__ == "__main__":
    main()
