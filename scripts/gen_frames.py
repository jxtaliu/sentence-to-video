# -*- coding: utf-8 -*-
"""渲染画面帧：segments.json（含 meta.style / meta.aspect）-> HTML -> 无头浏览器截图 PNG。

用法:
  python gen_frames.py --project .            # 渲染全部段
  python gen_frames.py --project . 3          # 只重渲染第 3 段

输出: assets/html/shotNN.html、assets/frames/shotNN.png
支持 4 种风格: dark(深色质感) / techblue(科技蓝) / minimal(极简白) / warm(暖色卡片)
支持 2 种画幅: 16:9 (1920x1080) / 9:16 (1080x1920)
"""
import argparse
import html
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import dims, load_project, setup_console  # noqa: E402

BROWSERS = [
    os.environ.get("S2V_BROWSER", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

FONT_SANS = '"Noto Sans SC","Microsoft YaHei","PingFang SC",sans-serif'
FONT_SERIF = '"STSong","华文宋体","SimSun",serif'

# 只放与布局无关的视觉参数：颜色 + 字体
PALETTES = {
    "dark": dict(
        bg="#101319", fg="#f2efe9", accent="#c6a366",
        glow="rgba(198,163,102,0.10)", grid="rgba(255,255,255,0.018)",
        frame="rgba(198,163,102,0.16)", label_border="rgba(198,163,102,0.45)",
        brand="rgba(242,239,233,0.35)", sub="#c6a366",
        bullet="rgba(242,239,233,0.72)", acc="rgba(198,163,102,0.85)",
        footer="rgba(242,239,233,0.28)", pageno="rgba(198,163,102,0.6)",
        deco="rgba(198,163,102,0.05)", title_color="#f3e8cf",
        font_body=FONT_SANS, font_title=FONT_SERIF, font_acc=FONT_SERIF,
        title_weight=600, title_ls_add=0, title_ls_max=0,
    ),
    "techblue": dict(
        bg="#0a1628", fg="#e6f0ff", accent="#38bdf8",
        glow="rgba(56,189,248,0.14)", grid="rgba(125,180,255,0.045)",
        frame="rgba(56,189,248,0.22)", label_border="rgba(56,189,248,0.5)",
        brand="rgba(230,240,255,0.32)", sub="#38bdf8",
        bullet="rgba(230,240,255,0.78)", acc="rgba(56,189,248,0.9)",
        footer="rgba(230,240,255,0.3)", pageno="rgba(56,189,248,0.65)",
        deco="rgba(56,189,248,0.06)", title_color="#ffffff",
        font_body=FONT_SANS, font_title=FONT_SANS, font_acc=FONT_SANS,
        title_weight=800, title_ls_add=-1, title_ls_max=2,
    ),
    "minimal": dict(
        bg="#faf9f6", fg="#161616", accent="#e2542c",
        glow="rgba(226,84,44,0.06)", grid="rgba(0,0,0,0.02)",
        frame="rgba(0,0,0,0.10)", label_border="rgba(0,0,0,0.25)",
        brand="rgba(0,0,0,0.35)", sub="#e2542c",
        bullet="#333333", acc="#8a8a8a",
        footer="rgba(0,0,0,0.35)", pageno="rgba(0,0,0,0.45)",
        deco="rgba(0,0,0,0.04)", title_color="#141414",
        font_body=FONT_SANS, font_title=FONT_SANS, font_acc=FONT_SANS,
        title_weight=800, title_ls_add=-1, title_ls_max=2,
    ),
    "warm": dict(
        bg="#f7f0e3", fg="#3a2e28", accent="#c8722e",
        glow="rgba(200,114,46,0.14)", grid="rgba(120,80,40,0.035)",
        frame="rgba(200,114,46,0.25)", label_border="rgba(200,114,46,0.5)",
        brand="rgba(58,46,40,0.4)", sub="#c8722e",
        bullet="rgba(58,46,40,0.75)", acc="rgba(200,114,46,0.9)",
        footer="rgba(58,46,40,0.4)", pageno="rgba(200,114,46,0.7)",
        deco="rgba(200,114,46,0.08)", title_color="#3a2e28",
        font_body=FONT_SANS, font_title=FONT_SERIF, font_acc=FONT_SERIF,
        title_weight=600, title_ls_add=0, title_ls_max=0,
    ),
}

# 画幅 -> 全套排版尺寸
LAYOUTS = {
    "16:9": dict(
        fx=96, ft=96, fb=150, cx=150, tb_top=150, content_top=330, content_w=1500,
        label_size=30, label_pad="10px 26px", brand_size=24, brand_ls=6,
        title_size=112, title_lh=1.15, title_ls=4,
        sub_size=46, sub_mt=34, sub_ls=6, rule_mt=52, rule_w=240,
        bul_mt=44, bul_size=38, acc_mt=26, acc_size=34,
        footer_bottom=78, footer_size=22, pageno_size=24,
        deco_size=300, deco_pos="right:170px; top:300px;",
        soft=dict(title=8, sub=18, bullet=22, acc=20),
        use_topright_pageno=False,
    ),
    "9:16": dict(
        fx=56, ft=110, fb=330, cx=92, tb_top=150, content_top=600, content_w=896,
        label_size=26, label_pad="8px 20px", brand_size=20, brand_ls=4,
        title_size=100, title_lh=1.2, title_ls=3,
        sub_size=40, sub_mt=28, sub_ls=3, rule_mt=40, rule_w=180,
        bul_mt=36, bul_size=32, acc_mt=22, acc_size=30,
        footer_bottom=60, footer_size=20, pageno_size=22,
        deco_size=240, deco_pos="right:12px; top:200px;",
        soft=dict(title=7, sub=15, bullet=20, acc=18),
        use_topright_pageno=True,
    ),
}

TPL = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<style>
  * { margin:0; padding:0; box-sizing:border-box; }
  html,body { width:__W__px; height:__H__px; }
  body { background:__BG__; color:__FG__; font-family:__FONT_BODY__; position:relative; overflow:hidden; }
  .bg-glow { position:absolute; right:-260px; top:-220px; width:1100px; height:1100px; border-radius:50%;
             background:radial-gradient(circle, __GLOW__ 0%, rgba(0,0,0,0) 68%); }
  .bg-grid { position:absolute; inset:0;
             background-image:linear-gradient(__GRID__ 1px, transparent 1px),linear-gradient(90deg, __GRID__ 1px, transparent 1px);
             background-size:96px 96px; }
  .frame-line { position:absolute; left:__FX__px; right:__FX__px; top:__FT__px; bottom:__FB__px; border:1px solid __FRAME__; }
  .corner { position:absolute; width:34px; height:34px; border-color:__ACCENT__; border-style:solid; }
  .c1 { left:__FX__px; top:__FT__px; border-width:2px 0 0 2px; }
  .c2 { right:__FX__px; top:__FT__px; border-width:2px 2px 0 0; }
  .c3 { left:__FX__px; bottom:__FB__px; border-width:0 0 2px 2px; }
  .c4 { right:__FX__px; bottom:__FB__px; border-width:0 2px 2px 0; }
  .topbar { position:absolute; left:__CX__px; top:__TB_TOP__px; display:flex; align-items:center; gap:24px; }
  .label { font-size:__LABEL_SIZE__px; letter-spacing:4px; color:__ACCENT__; font-weight:500;
           padding:__LABEL_PAD__; border:1px solid __LABEL_BORDER__; border-radius:2px; }
  .brand { font-size:__BRAND_SIZE__px; letter-spacing:__BRAND_LS__px; color:__BRAND_COLOR__; }
  .content { position:absolute; left:__CX__px; top:__CONTENT_TOP__px; width:__CONTENT_W__px; }
  .title { font-family:__FONT_TITLE__; font-size:__TITLE_SIZE__px; line-height:__TITLE_LH__; font-weight:__TITLE_WEIGHT__;
           letter-spacing:__TITLE_LS__px; color:__TITLE_COLOR__; }
  .subtitle { margin-top:__SUB_MT__px; font-size:__SUB_SIZE__px; color:__SUB_COLOR__; letter-spacing:__SUB_LS__px; font-weight:400; }
  .rule { margin-top:__RULE_MT__px; width:__RULE_W__px; height:3px; background:__ACCENT__; }
  .bullet { margin-top:__BUL_MT__px; font-size:__BUL_SIZE__px; color:__BUL_COLOR__; letter-spacing:2px;
            display:flex; align-items:center; gap:20px; }
  .bullet::before { content:""; display:inline-block; width:10px; height:10px; background:__ACCENT__; transform:rotate(45deg); flex:none; }
  .accent { margin-top:__ACC_MT__px; font-size:__ACC_SIZE__px; color:__ACC_COLOR__; letter-spacing:2px; font-family:__FONT_ACC__; }
  .footer { position:absolute; left:__CX__px; right:__CX__px; bottom:__FOOTER_BOTTOM__px;
            display:flex; justify-content:space-between; align-items:center;
            font-size:__FOOTER_SIZE__px; color:__FOOTER_COLOR__; letter-spacing:3px; }
  .pageno { color:__PAGENO_COLOR__; font-size:__PAGENO_SIZE__px; }
  .topright { position:absolute; right:__CX__px; top:__TB_TOP__px; color:__PAGENO_COLOR__; font-size:__PAGENO_SIZE__px; letter-spacing:2px; }
  .deco-num { position:absolute; __DECO_POS__; font-family:__FONT_TITLE__; font-size:__DECO_SIZE__px; line-height:1;
              color:__DECO_COLOR__; font-weight:600; }
</style>
</head>
<body>
  <div class="bg-glow"></div>
  <div class="bg-grid"></div>
  <div class="frame-line"></div>
  <div class="corner c1"></div><div class="corner c2"></div>
  <div class="corner c3"></div><div class="corner c4"></div>
  <div class="deco-num">__NUM__</div>
  <div class="topbar">
    __LABEL_HTML__
    __BRAND_HTML__
  </div>
  <div class="content">
    <div class="title">__TITLE__</div>
    <div class="subtitle">__SUBTITLE__</div>
    <div class="rule"></div>
    <div class="bullet">__BULLET__</div>
    <div class="accent">__ACCENT_TXT__</div>
  </div>
  __FOOTER_HTML__
</body>
</html>
"""


def pick_browser():
    for b in BROWSERS:
        if b and Path(b).exists():
            return b
    sys.exit("[ERROR] 未找到 Chrome/Edge，无法渲染画面（可用环境变量 S2V_BROWSER 指定浏览器路径）")


def fit_size(size: int, text: str, soft: int) -> int:
    """文本过长时自动缩小字号，避免溢出：<=soft 原尺寸，<=soft+4 缩小 18%，更长缩小 32%。"""
    n = len(text)
    if n <= soft:
        return size
    if n <= soft + 4:
        return int(size * 0.82)
    return int(size * 0.68)


def render_one(seg: dict, total: int, meta: dict, tpl: str, pal: dict, lay: dict, dims_wh) -> str:
    W, H = dims_wh
    v = {}
    # 布局参数（尺寸/边距类）统一大写注入 CSS 占位符
    for k, val in lay.items():
        if isinstance(val, (str, int, float)):
            v[k.upper()] = val
    v.update(
        W=W, H=H,
        BG=pal["bg"], FG=pal["fg"], ACCENT=pal["accent"], GLOW=pal["glow"], GRID=pal["grid"],
        FRAME=pal["frame"], LABEL_BORDER=pal["label_border"], BRAND_COLOR=pal["brand"],
        SUB_COLOR=pal["sub"], BUL_COLOR=pal["bullet"], ACC_COLOR=pal["acc"],
        FOOTER_COLOR=pal["footer"], PAGENO_COLOR=pal["pageno"], DECO_COLOR=pal["deco"],
        TITLE_COLOR=pal["title_color"],
        FONT_BODY=pal["font_body"], FONT_TITLE=pal["font_title"], FONT_ACC=pal["font_acc"],
        TITLE_WEIGHT=pal["title_weight"],
    )
    title = seg.get("title", "")
    subtitle = seg.get("subtitle", "")
    bullet = seg.get("bullet", "")
    accent = seg.get("accent", "")
    label = seg.get("label", "")
    brand = meta.get("brand", "")
    footer = meta.get("footer", "")

    tl = max(1, lay["title_ls"] + pal.get("title_ls_add", 0))
    v.update(
        TITLE_SIZE=fit_size(lay["title_size"], title, lay["soft"]["title"]),
        SUB_SIZE=fit_size(lay["sub_size"], subtitle, lay["soft"]["sub"]),
        BUL_SIZE=fit_size(lay["bul_size"], bullet, lay["soft"]["bullet"]),
        ACC_SIZE=fit_size(lay["acc_size"], accent, lay["soft"]["acc"]),
        TITLE_LS=tl,
        TITLE_LH=lay["title_lh"],
    )
    v["NUM"] = f"{int(seg['id']):02d}"
    v["TOTAL"] = f"{total:02d}"
    v["TITLE"] = html.escape(title)
    v["SUBTITLE"] = html.escape(subtitle)
    v["BULLET"] = html.escape(bullet)
    v["ACCENT_TXT"] = html.escape(accent)
    v["LABEL_HTML"] = f'<div class="label">{html.escape(label)}</div>' if label else ""
    v["BRAND_HTML"] = f'<div class="brand">{html.escape(brand)}</div>' if brand else ""
    if lay["use_topright_pageno"]:
        v["FOOTER_HTML"] = f'<div class="topright">{v["NUM"]} / {v["TOTAL"]}</div>'
    else:
        v["FOOTER_HTML"] = (
            f'<div class="footer"><div>{html.escape(footer)}</div>'
            f'<div class="pageno">{v["NUM"]} / {v["TOTAL"]}</div></div>'
        )

    out = tpl
    for k, val in v.items():
        out = out.replace(f"__{k}__", str(val))
    return out


def main():
    setup_console()
    ap = argparse.ArgumentParser(description="渲染画面帧")
    ap.add_argument("--project", default=".")
    ap.add_argument("ids", nargs="*", type=int, help="只渲染这些段 id；缺省=全部")
    args = ap.parse_args()

    base, data = load_project(args.project)
    meta = data["meta"]
    segs = data["segments"]
    W, H = dims(meta)
    pal = PALETTES[meta["style"]]
    lay = LAYOUTS[meta["aspect"]]
    browser = pick_browser()

    html_dir = base / "assets" / "html"
    frames = base / "assets" / "frames"
    html_dir.mkdir(parents=True, exist_ok=True)
    frames.mkdir(parents=True, exist_ok=True)

    only = set(args.ids) if args.ids else None
    total = len(segs)
    for seg in segs:
        sid = int(seg["id"])
        if only is not None and sid not in only:
            continue
        page = render_one(seg, total, meta, TPL, pal, lay, (W, H))
        hp = html_dir / f"shot{sid:02d}.html"
        hp.write_text(page, encoding="utf-8")

        png = frames / f"shot{sid:02d}.png"
        cmd = [
            browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
            "--force-device-scale-factor=1", f"--window-size={W},{H}",
            f"--screenshot={png}", hp.as_uri(),
        ]
        subprocess.run(cmd, check=True, capture_output=True, timeout=90)
        print(f"  shot{sid:02d}.png generated ({W}x{H}, {meta['style']})", flush=True)

    print("FRAMES_DONE")


if __name__ == "__main__":
    main()
