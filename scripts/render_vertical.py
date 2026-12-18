# -*- coding: utf-8 -*-
"""竖屏电影风 · 叠加层与信息图卡片渲染器（1080x1920 通用版）。

用法:
    python render_vertical.py --project <video目录> [--logo 理科Rap社]
    python render_vertical.py --project . --no-ai-label

产出:
    assets/overlays/ovNN.png   每镜叠加层（Logo + 标题 + 副标题 + 要点条）
    assets/charts/<name>.png   信息图卡片（若 assets/charts.json 存在）

【竖屏安全区（TikTok/Reels/抖音 公共安全框交集）】
    顶部 270px / 底部 672px / 左侧 60px / 右侧 195px 被平台 UI 遮挡。
    所有文字与图表必须落在 X 60–885、Y 270–1248 核心区内。
    Logo 右上角但右边界压到 885 以内，避开点赞栏。

【画面信息层级】
    只保留：Logo + 主标题 + 副标题 + 要点条 + 口播字幕。
    禁止幕次标签（钩子/反转）、段号、页脚、AI 生成角标等制作术语（铁律 17）。
    AI 合规改用发布页勾选「内容由 AI 生成」，不在画面写字（铁律 9）。

【信息图卡片 charts.json 结构（可选）】
{
  "charts": [
    {"name":"chart_dc", "title":"直流输电", "subtitle":"电压一路掉，处处要建站",
     "type":"decay", "accent":"amber", "footer":"送得越远，电压掉得越多"},
    {"name":"chart_ac", "title":"交流输电", "subtitle":"一次升压，送到几百公里外",
     "type":"flow", "accent":"cyan", "footer":"一次升压，全程输送"}
  ]
}
  type: decay 衰减曲线 / flow 直线流程 / bars 柱状对比 / compare 左右对比
  accent: amber / cyan / green / red
  卡片固定在 CHART_Y（默认450），与字幕区（约 Y1020+）错开，避免重叠（铁律 18）。

【镜头表 shots.json】
  每镜 title/subtitle/bullet/logo 字段驱动叠加层；chart 字段指向 charts.json 里的 name，
  有 chart 的镜头不画标题与要点条，避免与卡片打架。兼容旧字段名 safe。
"""
import argparse
import json
import math
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    sys.exit("[ERROR] 需要 Pillow，请用已装依赖的 Python 解释器")

W, H = 1080, 1920
SAFE_L, SAFE_R = 60, 885
SAFE_T, SAFE_B = 270, 1248
CHART_Y = 450       # 卡片顶部；字幕约 Y1020 起，留足余量
SUB_TOP = 1020      # 字幕区上界（供自检参考，实际字幕由合成脚本烧录）

COLORS = {
    "amber": (255, 176, 46, 255),
    "cyan": (0, 229, 255, 255),
    "green": (57, 255, 136, 255),
    "red": (255, 80, 90, 255),
}
WHITE = (255, 255, 255, 255)
BLACK = (0, 0, 0, 255)


def resolve_font(bold=False, override=None):
    """跨平台字体解析；可用 --font-bold/--font-reg 覆盖。"""
    if override:
        return override
    candidates = (
        ["C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc"] if bold
        else ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc"]
    ) + [
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in candidates:
        if Path(p).exists():
            return p
    return None  # PIL 默认字体


def font(path, size):
    try:
        return ImageFont.truetype(path, size) if path else ImageFont.load_default()
    except OSError:
        return ImageFont.load_default()


def fit(text, size, max_w, bold=True, fp=None):
    path = fp or resolve_font(bold)
    while size > 20:
        f = font(path, size)
        bb = f.getbbox(text)
        if bb[2] - bb[0] <= max_w:
            return f
        size -= 4
    return font(path, 20)


def draw_center(d, text, y, fnt, fill, stroke_w=0, stroke_fill=None,
                glitch=False, x_center=None):
    bb = d.textbbox((0, 0), text, font=fnt, stroke_width=stroke_w)
    tw = bb[2] - bb[0]
    x = (x_center if x_center else (SAFE_L + SAFE_R) // 2) - tw // 2
    if glitch:
        d.text((x - 5, y + 3), text, font=fnt, fill=(255, 0, 80, 130))
        d.text((x + 5, y - 3), text, font=fnt, fill=(0, 200, 255, 130))
    d.text((x, y), text, font=fnt, fill=fill,
           stroke_width=stroke_w, stroke_fill=stroke_fill)


def draw_multiline(d, xy, text, fnt, fill, max_w=None, line_gap=8):
    """绘制多行文本（PIL 的 text() 不支持 \\n，需逐行 draw）。

    返回实际占用高度。max_w 为**像素**宽度，按字符实际像素宽折行
    （中文按字号算，西文按 0.55 倍字号算），与 card_compare 的行数预估口径一致。
    空行按一个行高计（与预估口径一致）。
    """
    x, y = xy
    line_h = fnt.size + line_gap

    def w_of(s):
        return sum((1.0 if ord(ch) > 0x2E80 else 0.55) * fnt.size for ch in s)

    for para in str(text).split("\n"):
        if not para:
            y += line_h
            continue
        if max_w:
            lines, buf = [], ""
            for ch in para:
                if w_of(buf + ch) > max_w and buf:
                    lines, buf = lines + [buf], ch
                else:
                    buf += ch
            lines = lines + [buf]
        else:
            lines = [para]
        for ln in lines:
            d.text((x, y), ln, font=fnt, fill=fill)
            y += line_h
    return y - xy[1]


def count_multiline_lines(text, fnt, max_w=None):
    """统计 draw_multiline 会渲染多少行（与绘制口径完全一致）。"""
    line_h = fnt.size + 8

    def w_of(s):
        return sum((1.0 if ord(ch) > 0x2E80 else 0.55) * fnt.size for ch in s)

    n = 0
    for para in str(text).split("\n"):
        if not para:
            n += 1
            continue
        if max_w:
            lines, buf = 0, ""
            for ch in para:
                if w_of(buf + ch) > max_w and buf:
                    lines += 1
                    buf = ch
                else:
                    buf += ch
            lines += 1
            n += lines
        else:
            n += 1
    return n, line_h


def card_base(title, subtitle, accent, footer, height=330):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = COLORS.get(accent, COLORS["cyan"])
    panel = (SAFE_L + 20, CHART_Y, SAFE_R - 20, CHART_Y + height)
    d.rounded_rectangle(panel, radius=24, fill=(8, 14, 18, 235), outline=c, width=3)
    d.text((panel[0] + 28, panel[1] + 22), title, font=font(resolve_font(True), 48), fill=c)
    if subtitle:
        d.text((panel[0] + 28, panel[1] + 80), subtitle,
               font=font(resolve_font(False), 30), fill=(235, 235, 235, 225))
    return img, d, panel, c


def card_decay(cfg):
    """衰减曲线：量值沿线下降，沿途多个节点（典型：直流输电）。"""
    img, d, panel, c = card_base(cfg["title"], cfg.get("subtitle", ""),
                                 cfg.get("accent", "amber"), cfg.get("footer", ""))
    x0, x1 = panel[0] + 40, panel[2] - 40
    y_line = panel[1] + 200
    pts = []
    for i in range(41):
        t = i / 40
        x = x0 + (x1 - x0) * t
        y = y_line - 70 * math.exp(-3.2 * t) + 52 * t
        pts.append((x, y))
    d.line(pts, fill=c, width=8)
    for i in range(4):
        t = i / 3
        x = x0 + (x1 - x0) * t
        y = y_line - 70 * math.exp(-3.2 * t) + 52 * t
        d.rectangle((x - 16, y + 14, x + 16, y + 54),
                    fill=(120, 80, 20, 255), outline=c, width=3)
        nlabel = cfg.get("node_label", "节点")
        nf = font(resolve_font(False), 18)
        nw = d.textbbox((0, 0), nlabel, font=nf)[2]
        # 末节点贴面板右缘，标签整体钳制在面板内（末尾留 12px）
        nx = min(max(x - nw // 2, panel[0] + 8), panel[2] - nw - 12)
        d.text((nx, y + 60), nlabel, font=nf, fill=(255, 210, 140, 235))
    if cfg.get("footer"):
        d.text((x0, panel[3] - 46), cfg["footer"],
               font=font(resolve_font(False), 28), fill=(255, 200, 120, 240))
    return img


def card_flow(cfg):
    """直线流程：起点->终点，中段标注（典型：交流升压输电）。

    端点标签做宽度钳制，保证不越出面板左右边界。
    """
    img, d, panel, c = card_base(cfg["title"], cfg.get("subtitle", ""),
                                 cfg.get("accent", "cyan"), cfg.get("footer", ""))
    x0, x1 = panel[0] + 60, panel[2] - 60
    y_line = panel[1] + 205
    d.line((x0, y_line, x1, y_line), fill=c, width=9)

    def clamp_text(x, y, text, fnt, fill, right_limit=None, left_limit=None):
        """绘制文本并按边界钳制 x，保证不越界。"""
        tw = d.textbbox((0, 0), text, font=fnt)[2]
        if right_limit is not None:
            x = min(x, right_limit - tw)
        if left_limit is not None:
            x = max(x, left_limit)
        d.text((x, y), text, font=fnt, fill=fill)
        return x

    d.rectangle((x0 - 10, y_line - 58, x0 + 56, y_line + 8),
                fill=(10, 60, 70, 255), outline=c, width=4)
    clamp_text(x0 - 20, y_line + 16, cfg.get("start_label", "起点"),
               font(resolve_font(True), 26), c,
               right_limit=panel[2] - 20, left_limit=panel[0] + 10)
    # 中段标注：放在箭头上方，避免与箭头重叠
    mid = cfg.get("mid_label", "高压")
    mf = font(resolve_font(True), 30)
    mw = d.textbbox((0, 0), mid, font=mf)[2]
    mid_x = min(max((x0 + x1) // 2 - mw // 2, x0 + 100), x1 - mw - 10)
    for i in range(4):
        xx = x0 + 140 + i * 72
        if xx + 36 > mid_x - 12:
            break
        d.text((xx, y_line - 68), "↑", font=font(resolve_font(True), 36),
               fill=(120, 255, 255, 230))
    d.text((mid_x, y_line - 100), mid, font=mf, fill=(120, 255, 255, 235))
    d.rectangle((x1 - 56, y_line - 18, x1 + 8, y_line + 48),
                fill=(10, 60, 70, 255), outline=c, width=4)
    clamp_text(x1 - 66, y_line + 56, cfg.get("end_label", "终点"),
               font(resolve_font(True), 26), c,
               right_limit=panel[2] - 12, left_limit=panel[0] + 10)
    if cfg.get("footer"):
        fw = d.textbbox((0, 0), cfg["footer"], font=font(resolve_font(False), 30))[2]
        clamp_text(x0 + 100, panel[3] - 50, cfg["footer"],
                   font(resolve_font(False), 30), (150, 245, 255, 245),
                   right_limit=panel[2] - 20, left_limit=panel[0] + 10)
    return img


def card_bars(cfg):
    """柱状对比：多个柱子的相对高低。

    布局：标题/副标题在上 -> 数值标签 -> 柱子 -> 底部类别名 -> footer。
    柱子高度上限受面板可用高度约束，避免数值标签撞进标题区。
    """
    items = cfg.get("items", [])
    if not items:
        img, d, panel, c = card_base(cfg["title"], cfg.get("subtitle", ""),
                                     cfg.get("accent", "green"), cfg.get("footer", ""))
        return img
    # 面板高度：随柱子数与标签需求适度增高
    height = 330 if len(items) <= 3 else 380
    img, d, panel, c = card_base(cfg["title"], cfg.get("subtitle", ""),
                                 cfg.get("accent", "green"), cfg.get("footer", ""),
                                 height=height)
    n = len(items)
    gap = (panel[2] - panel[0] - 120) / n
    # 底部留：类别名 34 + footer 56；顶部留：标题/副标题区 130 + 数值标签 40
    base_y = panel[3] - 96
    top_limit = panel[1] + 170
    max_h = base_y - top_limit
    max_v = max(float(i.get("value", 1)) for i in items) or 1
    # 2026-12-18 新增：数值单位（默认空，不影响既有卡片）。
    # 投票类图表用 "%" 让「78」读成「78%」而不是一个裸数字。
    unit = cfg.get("unit", "")
    for k, it in enumerate(items):
        x = panel[0] + 60 + k * gap
        h = int(max_h * float(it.get("value", 1)) / max_v)
        d.rectangle((x, base_y - h, x + gap * 0.55, base_y), fill=c)
        d.text((x, base_y - h - 36), f"{it.get('value', '')}{unit}",
               font=font(resolve_font(True), 30), fill=WHITE)
        d.text((x, base_y + 8), str(it.get("label", "")),
               font=font(resolve_font(False), 24), fill=(235, 235, 235, 230))
    if cfg.get("footer"):
        d.text((panel[0] + 40, panel[3] - 46), cfg["footer"],
               font=font(resolve_font(False), 26), fill=(235, 235, 235, 235))
    return img


def card_compare(cfg):
    """左右对比：两列并排文字，正文支持多行。

    面板高度按两侧正文实际行数自适应，避免长正文撑破面板与 footer 重叠。
    """
    left = cfg.get("left", {})
    right = cfg.get("right", {})
    # 预估正文行数（与 draw_multiline 口径完全一致），决定面板高度
    body_font = font(resolve_font(False), 26)
    col_w = (SAFE_R - 20 - (SAFE_L + 20)) // 2 - 40

    lines_l, line_h = count_multiline_lines(left.get("body", ""), body_font, col_w)
    lines_r, _ = count_multiline_lines(right.get("body", ""), body_font, col_w)
    lines = max(lines_l, lines_r)
    body_h = lines * line_h
    # 正文起点 = head 区之后（210），footer 占底部 46+16
    BODY_TOP = 210
    height = max(330, BODY_TOP + body_h + 76)
    img, d, panel, c = card_base(cfg["title"], cfg.get("subtitle", ""),
                                 cfg.get("accent", "amber"), cfg.get("footer", ""),
                                 height=height)
    half = (panel[2] - panel[0]) // 2
    for col, data, xoff in ((0, left, panel[0] + 30), (1, right, panel[0] + half + 10)):
        cc = COLORS.get(data.get("accent", "amber" if col == 0 else "cyan"))
        d.text((xoff, panel[1] + 150), str(data.get("head", "")),
               font=font(resolve_font(True), 40), fill=cc)
        draw_multiline(d, (xoff, panel[1] + 210), data.get("body", ""),
                       body_font, (235, 235, 235, 230), max_w=col_w)
    if cfg.get("footer"):
        d.text((panel[0] + 30, panel[3] - 46), cfg["footer"],
               font=font(resolve_font(False), 26), fill=(235, 235, 235, 235))
    return img


def card_quote(cfg):
    """引文卡片：展示文献原句（大引号 + 出处），适合《原理》原文、判词、名言。

    面板高度按引文行数自适应；引文下方标注出处与补充说明。
    """
    quote = str(cfg.get("quote", ""))
    source = cfg.get("source", "")
    note = cfg.get("note", "")
    qf = font(resolve_font(True), 34)
    qw = SAFE_R - SAFE_L - 80

    def wrapped_lines(text, fnt, width):
        lines = []
        for para in str(text).split("\n"):
            if not para:
                continue
            cur = ""
            for ch in para:
                w = 1.0 if ord(ch) > 0x2E80 else 0.55
                cur_w = sum(1.0 if ord(o) > 0x2E80 else 0.55 for o in cur)
                if cur_w + w > width and cur:
                    lines.append(cur)
                    cur = ch
                else:
                    cur += ch
            if cur:
                lines.append(cur)
        return lines

    qlines = wrapped_lines(quote, qf, qw / 34.0)
    q_h = len(qlines) * (34 + 14)
    # 大引号占位 + 引文 + 出处 + 补充
    height = max(330, 120 + q_h + (60 if source else 0) + (56 if note else 0) + 90)
    img, d, panel, c = card_base(cfg["title"], cfg.get("subtitle", ""),
                                 cfg.get("accent", "amber"), "", height=height)

    # 左侧竖线（引文装饰）
    d.rounded_rectangle((panel[0] + 18, panel[1] + 130, panel[0] + 24, panel[3] - 60),
                        radius=3, fill=c)
    # 大引号
    d.text((panel[0] + 36, panel[1] + 118), "“", font=font(resolve_font(True), 76),
           fill=c)
    # 引文正文
    y = panel[1] + 200
    for ln in qlines:
        d.text((panel[0] + 40, y), ln, font=qf, fill=(245, 245, 245, 240))
        y += 34 + 14
    # 出处
    if source:
        d.text((panel[0] + 40, y + 10), source,
               font=font(resolve_font(False), 28), fill=c)
        y += 10 + 40
    # 补充说明
    if note:
        d.text((panel[0] + 40, y + 6), note,
               font=font(resolve_font(False), 26), fill=(235, 235, 235, 230))
    return img


CARD_BUILDERS = {"decay": card_decay, "flow": card_flow,
                 "bars": card_bars, "compare": card_compare,
                 "quote": card_quote}


def render_charts(assets, fp_bold):
    cfg_path = assets / "charts.json"
    if not cfg_path.exists():
        return 0
    charts = json.loads(cfg_path.read_text(encoding="utf-8")).get("charts", [])
    out = assets / "charts"
    out.mkdir(exist_ok=True)
    for c in charts:
        builder = CARD_BUILDERS.get(c.get("type", "decay"))
        if not builder:
            print(f"  [WARN] 未知卡片类型 {c.get('type')}，跳过 {c.get('name')}")
            continue
        builder(c).save(out / f"{c['name']}.png")
    print(f"  charts rendered: {len(charts)}", flush=True)
    return len(charts)


def render_overlay(shot, logo, ai_label, fp_bold, fp_reg, out_path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # AI 标识：默认不写画面（铁律 9）；仅在显式传入 ai_label 时渲染
    if ai_label:
        af = font(fp_bold, 30)
        aw = d.textbbox((0, 0), ai_label, font=af)[2]
        d.rounded_rectangle((SAFE_L, SAFE_T - 6, SAFE_L + aw + 34, SAFE_T + 56),
                            radius=8, fill=(255, 255, 255, 235))
        d.text((SAFE_L + 17, SAFE_T + 6), ai_label, font=af, fill=(0, 0, 0, 255))

    # Logo 右上角，右边界压进 SAFE_R
    if logo:
        lf = font(fp_bold, 34)
        lw = d.textbbox((0, 0), logo, font=lf)[2]
        lx = min(SAFE_R, W - 80) - lw
        d.rounded_rectangle((lx - 18, SAFE_T - 4, lx + lw + 18, SAFE_T + 58),
                            radius=10, fill=(0, 0, 0, 175), outline=COLORS["green"], width=2)
        d.text((lx, SAFE_T + 8), logo, font=lf, fill=COLORS["cyan"])

    has_chart = bool(shot.get("chart") or shot.get("safe"))
    if not has_chart:
        title = shot.get("title", "")
        if title:
            tf = fit(title, 92, SAFE_R - SAFE_L - 20, bold=True, fp=fp_bold)
            draw_center(d, title, 520, tf, WHITE, stroke_w=7, stroke_fill=BLACK, glitch=True)
        subtitle = shot.get("subtitle", "")
        if subtitle:
            sf = fit(subtitle, 48, SAFE_R - SAFE_L - 20, bold=False, fp=fp_reg)
            draw_center(d, subtitle, 630, sf, COLORS["cyan"], stroke_w=5, stroke_fill=BLACK)
        bullet = shot.get("bullet", "")
        if bullet:
            # 要点条放在字幕区之上（字幕基线约 Y1150，最长 6 行可上探到 Y760）。
            # 固定 Y930 会与长句字幕相撞，故按字幕最大占位动态下移到 Y700 之上。
            bf = fit(bullet, 32, SAFE_R - SAFE_L - 60, bold=False, fp=fp_reg)
            bw = d.textbbox((0, 0), bullet, font=bf)[2]
            bx = (SAFE_L + SAFE_R) // 2 - bw // 2
            by = 712
            d.rounded_rectangle((bx - 26, by, bx + bw + 26, by + 58), radius=10,
                                fill=(0, 0, 0, 185), outline=(57, 255, 136, 140), width=2)
            d.text((bx, by + 10), bullet, font=bf, fill=(228, 255, 238, 255))

    img.save(out_path)


def main():
    ap = argparse.ArgumentParser(description="竖屏叠加层与信息图渲染器")
    ap.add_argument("--project", default=".")
    ap.add_argument("--logo", default=None, help="覆盖 shots.json 的 logo")
    ap.add_argument("--ai-label", default=None,
                    help="画面 AI 角标文字；默认取 shots.json，通常留空")
    ap.add_argument("--no-ai-label", action="store_true", help="强制不写 AI 角标")
    ap.add_argument("--font-bold", default=None)
    ap.add_argument("--font-reg", default=None)
    args = ap.parse_args()

    base = Path(args.project).resolve()
    assets = base / "assets"
    cfg = json.loads((assets / "shots.json").read_text(encoding="utf-8"))
    shots = cfg["shots"]
    logo = args.logo if args.logo is not None else cfg.get("logo", "")
    ai_label = cfg.get("ai_label", "")
    if args.no_ai_label:
        ai_label = ""
    elif args.ai_label is not None:
        ai_label = args.ai_label

    fp_bold = resolve_font(True, args.font_bold)
    fp_reg = resolve_font(False, args.font_reg)

    ov_dir = assets / "overlays"
    ov_dir.mkdir(exist_ok=True)
    render_charts(assets, fp_bold)

    for s in shots:
        render_overlay(s, logo, ai_label, fp_bold, fp_reg,
                       ov_dir / f"ov{int(s['id']):02d}.png")
    print(f"OVERLAY_DONE overlays={len(shots)}", flush=True)


if __name__ == "__main__":
    main()
