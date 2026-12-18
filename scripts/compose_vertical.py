# -*- coding: utf-8 -*-
"""竖屏电影风 · 成片合成器（1080x1920 通用版）。

用法:
    python compose_vertical.py --project <video目录> [--total 38.0]
    python compose_vertical.py --project . --total 40 --loudness -14

流程:
  1. 每镜：背景运镜 -> 叠加标题层 ->（可选）叠加信息图卡片 -> 拼接
  2. 烧 ASS 竖屏字幕（字号88 / 折行8字 / 安全区内）
  3. 混音：人声 loudnorm + BGM(EQ避让+绝对增益) + 音效 -> 整体标准化
  4. 输出 mp4

【竖屏关键参数（与横屏不同）】
  字幕 88px（横屏48）/ 折行 8 字（横屏24）/ MarginV 690 → 基线约 Y1150
  响度 -14 LUFS（抖音外放比横屏 -16 略响）

【时长锚点】
  语音时长是唯一锚点。--total 默认读 assets/timeline.json 的 total_duration，
  未传且无 timeline 时报错。绝不用稿件字数估算，也不做 atempo 变速
  （双重加速会把语速推到 6+ 字/秒，毁掉完播率——踩坑记录见 retention-playbook）。

【混音电平铁律（铁律12）】
  只对 human 人声 loudnorm；BGM 先测时长用 atempo 压到片长，再绝对增益+EQ避让
  （挖 250–3200Hz 人声共振区），音效压到 -16dB；末端整体 loudnorm 限峰。
  不依赖侧链 ducking（云健配音全程零静音间隙，侧链会误压 BGM）。

【依赖素材】
  assets/bg/<shots.img>  背景图（ImageGen 生成，需先去水印+归一化1080×1920）
  assets/overlays/ovNN.png   由 render_vertical.py 产出
  assets/charts/<name>.png   有 chart 字段的镜头需要
  assets/narration.mp3 / narration.vtt   配音与字幕
  assets/bgm_raw.mp3  配乐（缺省可从 --bgm 指定）
  assets/sfx_vertical.wav  音效（缺省自动调用 sfx_vertical.py 生成）
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

W, H, FPS = 1080, 1920, 25


def motion_vf(kind, frames):
    """竖屏运镜：画面窄，幅度比横屏略大，保证看得出移动。"""
    n = max(2, frames)
    if kind == "out":
        z, x, y = "max(zoom-0.00045,1.0)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif kind == "left":
        z, y = "min(zoom+0.00035,1.10)", "ih/2-(ih/zoom/2)"
        x = f"(iw-iw/zoom)*(on/{n})"
    elif kind == "right":
        z, y = "min(zoom+0.00035,1.10)", "ih/2-(ih/zoom/2)"
        x = f"(iw-iw/zoom)*(1-on/{n})"
    else:
        z, x, y = "min(zoom+0.00045,1.12)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    return f"zoompan=z='{z}':d={frames}:x='{x}':y='{y}':s={W}x{H}:fps={FPS}"


def conv_time(a):
    a = a.strip().replace(",", ".")
    h, m, sec = a.split(":")
    return f"{int(h)}:{int(m):02d}:{float(sec):05.2f}"


def to_seconds(t):
    """'0:00:12.34' -> 12.34"""
    h, m, s = t.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def add_seconds(t, delta):
    """时间戳字符串加秒数，输出 'h:mm:ss.xx'"""
    total = to_seconds(t) + delta
    h = int(total // 3600)
    m = int((total % 3600) // 60)
    s = total % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _is_ascii_word(ch):
    """是否 ASCII 字母（中文不属于英文单词，不能参与英文单词边界判断）。"""
    return ch.isascii() and ch.isalpha()


def _safe_cut(s, cut):
    """把切点回退到安全边界：不拆散数字串、英文串、词组。

    2026-12-18 实测踩坑（三个）：
      1. 硬切把「2018年」切成「201」+「8年」，字幕显示成「九十年后，201\\N8年」。
         这里向前回退到数字/英文串起点。
      2. **回退可能返回 0** —— 当整串都是数字（如「2018」）且 cut=4 时，
         回退到串首得 0；若 cut=0，`wrap_text` 的 while 会吃掉 0 个字符、
         字符串长度不变 —— **死循环**（实测合成卡死 22 分钟）。
         因此：回退结果必须保证 >= 1，否则不退回、保持原切点。
      3. **中文被误判为英文单词** —— `str.isalpha()` 对中文返回 True，
         导致「宇宙膨胀是」被当成一个"英文单词"整体回退，折行变成每字一行
         （实测输出「宇\\N宙\\N膨胀是谁算出来的？」）。
         因此英文单词判断必须用 `isascii() and isalpha()`。
    """
    if cut <= 0 or cut >= len(s):
        return cut
    # 切点两侧都是数字 => 数字被拆开，回退到串首
    if s[cut - 1].isdigit() and s[cut].isdigit():
        new_cut = cut
        while new_cut > 1 and s[new_cut - 1].isdigit() and s[new_cut].isdigit():
            new_cut -= 1
        # 关键保护：不允许回退到 0（会死循环）
        return new_cut if new_cut >= 1 else cut
    # 切点左侧是 ASCII 字母、右侧也是 ASCII 字母/数字 => 英文单词被拆开
    if _is_ascii_word(s[cut - 1]) and (s[cut].isascii() and (s[cut].isalpha() or s[cut].isdigit())):
        new_cut = cut
        while new_cut > 1 and s[new_cut - 1].isascii() and s[new_cut - 1].isalnum():
            new_cut -= 1
        return new_cut if new_cut >= 1 else cut
    return cut


def wrap_text(s, limit):
    """按折行宽度切分，尽量在标点处断开，标点不落单行。

    2026-12-18 实测修正：
      1. 标点不落单行（「特，」「导。」这类尾块很难看）；
      2. **末行平衡** —— 若按标点/长度切完后末行不足 3 字，
         把切点前移到「让末行 >= 3 字」的位置，避免「来的？」这种孤字行；
      3. 数字/英文串不被拆开（见 _safe_cut）。
    """
    out = []
    guard = 0
    while len(s) > limit:
        guard += 1
        if guard > 200:          # 死循环保护
            out.append(s[:limit])
            s = s[limit:]
            continue
        window = s[:limit + 1]
        cut = -1
        for p in ("；", "，", "。", "：", "、", "？", "！"):
            idx = window.rfind(p)
            if idx >= limit * 0.55:
                cut = idx + 1
                break
        if cut < 0:
            cut = limit
        cut = _safe_cut(s, cut)
        # 标点不能单独成行：若切点落在行尾且下一行会以标点开头，
        # 把标点回退到上一行
        if cut < len(s) and s[cut - 1] in "，。；：、？！" and cut == limit:
            cut = max(1, cut - 1)
        # 末行平衡：末行有效字数 < 3 时，把切点前移到能让末行 >= 3 的位置
        rest = s[cut:]
        if len(rest.strip("，。；：、？！")) < 3 and len(rest) > 0:
            shift = min(3, limit - 1)
            for back in range(1, shift + 1):
                cand = cut - back
                if cand < 1:
                    break
                # 前移时不能把标点留在行首
                if s[cand] in "，。；：、？！":
                    continue
                if len(s[cand:].strip("，。；：、？！")) >= 3:
                    cut = cand
                    break
        # 最终保证：切点必须推进，否则硬切
        if cut <= 0:
            cut = limit
        out.append(s[:cut])
        s = s[cut:]
    if s:
        out.append(s)
    return "\\N".join(out)


def split_long_cue(start, end, text, max_chars=14):
    """超长字幕拆成多条短字幕，按字符比例分配时间。

    竖屏字幕 88px 折行 8 字时，单条 3 行以上会顶到画面中部压住标题/要点条/图表。
    此处把超过 max_chars 的句子在标点处切开，按字符数比例分配时间段，
    使每条字幕最多 2 行。

    2026-12-18 实测修正（字幕出现「201\\N8年」「投票，」「。」独立成条）：
      1. 断句标点必须包含 ？！（否则问号会掉到下一条单独成句）；
      2. 数字串不可被硬切拆开（2018 → "201"+"8"）；
      3. 切出来的块若只剩标点，合并回上一块（禁止标点独立成条）。
    """
    plain = text.replace("\\N", "")
    if len(plain) <= max_chars:
        # 2026-12-18 实测修正：必须返回**未折行**的原文。
        # 若直接返回带 \N 的 text，下游再调 wrap_text 会二次折行，
        # 产生「宇宙膨胀是谁算\\NN出来的？」这种双 \\N（多一个空行）。
        return [(start, end, plain)]

    # 在标点处切成语义块（标点跟随前块）
    chunks, cur = [], ""
    for ch in plain:
        cur += ch
        if ch in "。！？；，：":
            chunks.append(cur)
            cur = ""
    if cur:
        chunks.append(cur)

    # 合并过短的相邻块；禁止只剩标点的块独立存在
    merged = []
    for c in chunks:
        if merged and (len(merged[-1]) + len(c) <= max_chars
                       or len(c.strip("。！？；，：、")) == 0):
            merged[-1] += c
        else:
            merged.append(c)

    # 2026-12-18 实测修正：避免产生「来的？」「特，」「胀。」这类过短尾块。
    # 规则：若最后一块有效字数 < 4，则把它回填给前一块
    # （允许前一块超出 max_chars —— 后续 wrap_text 会折成 2 行，不会压画面）。
    if len(merged) >= 2:
        tail = merged[-1]
        if len(tail.strip("。！？；，：、")) < 4:
            merged[-2] += tail
            merged.pop()

    # 单块仍超长则硬切，但避开拆散数字/英文串
    final = []
    for c in merged:
        while len(c) > max_chars:
            # 优先在标点处切（不早于 max_chars*0.55），其次才按长度硬切
            cut = -1
            for p in ("，", "。", "；", "：", "、", "？", "！"):
                idx = c.rfind(p, int(max_chars * 0.55), max_chars + 1)
                if idx > 0:
                    cut = idx + 1
                    break
            if cut < 0:
                cut = max_chars
            cut = _safe_cut(c, cut)
            if cut <= 0:
                cut = max_chars
            final.append(c[:cut])
            c = c[cut:]
        if c:
            final.append(c)

    # 兜底：合并掉只剩标点的尾块
    cleaned = []
    for c in final:
        if cleaned and len(c.strip("。！？；，：、")) == 0:
            cleaned[-1] += c
        else:
            cleaned.append(c)

    # 2026-12-18 实测修正：硬切后仍会产生「来的？」「特，」「胀。」这类过短尾块。
    # 规则：尾块有效字数 < 4 时回填给前一块（允许前块超长，
    # 后续 wrap_text 折成 2 行即可，不会压画面）。
    if len(cleaned) >= 2:
        tail = cleaned[-1]
        if len(tail.strip("。！？；，：、")) < 4:
            cleaned[-2] += tail
            cleaned.pop()

    if not cleaned:
        return [(start, end, plain)]

    total = sum(len(c) for c in cleaned) or 1
    span = to_seconds(end) - to_seconds(start)
    out, t = [], start
    for c in cleaned:
        dur = span * len(c) / total
        out.append((t, add_seconds(t, dur), c))
        t = add_seconds(t, dur)
    return out


def parse_vtt(vtt_text, wrap):
    """兼容 VTT(2行块) 与 SRT(3行块)，并消除边界重叠。"""
    vtt = vtt_text
    if vtt.startswith("WEBVTT"):
        vtt = "\n".join(vtt.splitlines()[1:]).lstrip("\n")
    cues = []
    for block in re.split(r"\n\s*\n", vtt.strip()):
        lines = block.strip().splitlines()
        if len(lines) < 2:
            continue
        ts_line, text_start = None, None
        if "-->" in lines[0]:
            ts_line, text_start = lines[0], 1
        elif "-->" in lines[1]:
            ts_line, text_start = lines[1], 2
        if ts_line is None:
            continue
        a, b = ts_line.split("-->")
        text = "".join(lines[text_start:]).replace("\n", "")
        if not text.strip():
            continue
        cues.append((conv_time(a), conv_time(b), wrap_text(text, wrap)))

    def to_sec(t):
        h, m, r = t.split(":")
        sec, cs = r.split(".")
        return int(h) * 3600 + int(m) * 60 + int(sec) + int(cs) / 100

    gap = 0.03
    fixed = []
    for i, (st, en, tx) in enumerate(cues):
        if i + 1 < len(cues):
            ns = to_sec(cues[i + 1][0])
            es = to_sec(en)
            nes = min(es, ns - gap)
            if nes <= to_sec(st):
                nes = es
            en = f"{int(nes // 3600)}:{int((nes % 3600) // 60):02d}:{nes % 60:05.2f}"
        fixed.append((st, en, tx))
    return fixed


def write_ass(fixed, root, font_size, wrap, margin_v, margin_lr):
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Microsoft YaHei,{font_size},&H00FFFFFF,&H000000FF,&H00101010,&H80000000,1,0,0,0,100,100,0,0,1,6,0,2,{margin_lr},{margin_lr},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    with (root / "subs.ass").open("w", encoding="utf-8", newline="\n") as f:
        f.write(header)
        for st, en, tx in fixed:
            f.write(f"Dialogue: 0,{st},{en},Default,,0,0,0,,{tx}\n")
    return len(fixed)


def main():
    ap = argparse.ArgumentParser(description="竖屏电影风成片合成器")
    ap.add_argument("--project", default=".")
    ap.add_argument("--total", type=float, default=0.0, help="片长秒；默认读 timeline.json")
    ap.add_argument("--loudness", type=float, default=-14.0, help="目标响度 LUFS")
    ap.add_argument("--bgm", default="", help="配乐路径；缺省 assets/bgm_raw.mp3")
    ap.add_argument("--bgm-mood", default="arc",
                    choices=["arc", "calm", "tense", "rise", "flat"],
                    help="自动生成配乐时的情绪曲线")
    ap.add_argument("--no-sfx", action="store_true", help="不生成/混入音效层")
    args = ap.parse_args()

    base = Path(args.project).resolve()
    assets = base / "assets"
    root = base
    bg, ov, charts = assets / "bg", assets / "overlays", assets / "charts"
    segdir = assets / "segments_video"
    segdir.mkdir(exist_ok=True)

    cfg = json.loads((assets / "shots.json").read_text(encoding="utf-8"))
    shots = cfg["shots"]

    total = args.total
    if not total:
        tl_path = assets / "timeline.json"
        if tl_path.exists():
            total = float(json.loads(tl_path.read_text(encoding="utf-8"))["total_duration"])
        else:
            sys.exit("[ERROR] 请传 --total 或提供 assets/timeline.json")
    print(f"  total={total}s loudness={args.loudness}LUFS", flush=True)

    # --- 1. 每镜渲染 ---
    seg_files = []
    for s in shots:
        sid = int(s["id"])
        img = bg / s["img"]
        overlay = ov / f"ov{sid:02d}.png"
        if not img.exists() or not overlay.exists():
            sys.exit(f"[ERROR] 缺少素材 {img} / {overlay}（先跑 render_vertical.py）")
        start, cut = float(s["start"]), float(s["cut"])
        dur = cut - start
        frames = max(2, int(round(dur * FPS)))
        out = segdir / f"seg{sid:02d}.mp4"

        chart = s.get("chart") or s.get("safe")
        # PNG 单帧输入必须 -loop，否则 overlay 流提前结束
        inputs = ["-loop", "1", "-framerate", str(FPS), "-i", str(img),
                  "-loop", "1", "-framerate", str(FPS), "-i", str(overlay)]
        if chart:
            cpath = charts / f"{chart}.png"
            if not cpath.exists():
                sys.exit(f"[ERROR] 缺少图表 {cpath}")
            inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(cpath)]
            pre = ("[0:v][1:v]overlay=0:0:format=auto:shortest=1[ov1];"
                   "[ov1][2:v]overlay=0:0:format=auto:shortest=1,scale=1080:1920,")
        else:
            pre = "[0:v][1:v]overlay=0:0:format=auto:shortest=1,scale=1080:1920,"
        # 先 overlay 再 zoompan：标题一起参与运镜；zoompan 后不能接 format 再接标签
        vf = pre + motion_vf(s.get("motion", "in"), frames) + ",format=yuv420p[bgf]"
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", *inputs,
            "-filter_complex", vf, "-map", "[bgf]", "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-an", str(out),
        ], check=True)
        seg_files.append(out)
        print(f"  shot {sid:02d} ({dur:5.2f}s) {s.get('motion','in'):5} {s['img']}"
              + (f" + {chart}" if chart else ""), flush=True)

    # --- 2. 拼接 ---
    concat_txt = assets / "video_concat.txt"
    concat_txt.write_text("\n".join(f"file 'segments_video/{p.name}'" for p in seg_files),
                          encoding="utf-8")
    silent = assets / "video_silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
                    "-i", str(concat_txt), "-c", "copy", str(silent)], check=True)

    # --- 3. 字幕：VTT -> ASS（竖屏规格）---
    # 折行 7 字（更窄的行宽 => 更少的行数与更小的字块高度）；
    # MarginV 690 => 基线约 Y1150。要点条位于 Y712–770，故字幕顶行需低于 Y800。
    vtt = (assets / "narration.vtt").read_text(encoding="utf-8")

    def n_lines(cues):
        """ASS 换行用 \\N 分隔，按实际换行数统计。"""
        return max((len(c[2].split("\\N")) for c in cues), default=1)

    wrap = 8
    max_chars = 14          # 单条字幕字数上限（<=14 字 => 最多 2 行）
    fixed = parse_vtt(vtt, wrap)
    # 1) 超长字幕按标点拆成多条短字幕（时间按字符比例分配）
    split_cues = []
    for a, b, t in fixed:
        split_cues.extend(split_long_cue(a, b, t, max_chars))
    # 2) 对每条再做折行
    fixed = [(a, b, wrap_text(t, wrap)) for a, b, t in split_cues]
    max_lines = n_lines(fixed)
    font_px = 88
    line_h = font_px + 18
    # 字幕顶行 = 基线 - (行数-1)*行高；要求 >= 800（避开要点条与图表）
    base_y = 1150
    top_y = base_y - (max_lines - 1) * line_h
    if top_y < 800:
        # 仍偏高则收紧折行（行宽变窄 => 行数增加，但总高度反而可能上升，故配合拆句）
        wrap = 7
        fixed = [(a, b, wrap_text(t, wrap)) for a, b, t in split_cues]
        max_lines = n_lines(fixed)
        top_y = base_y - (max_lines - 1) * line_h
    margin_v = int(1920 - base_y)
    n = write_ass(fixed, root, font_px, wrap, margin_v, 90)
    print(f"  ASS written: {n} cues (wrap={wrap}字, max_lines={max_lines}, "
          f"top_y≈{top_y})", flush=True)

    # --- 4. 混音 ---
    narr = assets / "narration.mp3"
    bgm_src = Path(args.bgm) if args.bgm else assets / "bgm_raw.mp3"
    if not bgm_src.exists():
        # 缺配乐时自动生成一份程序化垫底（零成本、零外部依赖），
        # 保证竖屏路线在没有现成 BGM 时也能独立出片。
        print("  BGM 缺失，正在自动生成程序化配乐 ...", flush=True)
        subprocess.run([sys.executable, str(Path(__file__).parent / "make_bgm.py"),
                        "--project", str(root), "--mood", args.bgm_mood,
                        "--duration", str(total)], check=True)
        bgm_src = assets / "bgm_raw.mp3"
        if not bgm_src.exists():
            sys.exit(f"[ERROR] 配乐自动生成失败：{bgm_src}，可用 --bgm <路径> 指定")

    sfx_wav = assets / "sfx_vertical.wav"
    if not args.no_sfx:
        if not sfx_wav.exists():
            subprocess.run([sys.executable, str(Path(__file__).parent / "sfx_vertical.py"),
                            "--project", str(root), "--out", str(sfx_wav)], check=True)
        sfx_filter = "[2:a]volume=-16.0dB[sfx];[nar][bg][sfx]amix=inputs=3"
    else:
        sfx_filter = "[nar][bg]amix=inputs=2"
    sfx_input = [] if args.no_sfx else ["-i", str(sfx_wav)]

    bg_dur = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", str(bgm_src)], text=True).strip())
    tempo = bg_dur / total if bg_dur > 0 else 1.0

    fc = (
        "[0:a]loudnorm=I=-15.0:TP=-2.0:LRA=11[nar];"
        f"[1:a]atempo={tempo:.6f},highpass=f=60,"
        "equalizer=f=250:t=q:w=1.2:g=-12,"
        "equalizer=f=800:t=q:w=1.0:g=-10,"
        "equalizer=f=1800:t=q:w=1.0:g=-8,"
        "equalizer=f=3200:t=q:w=1.4:g=-6,"
        "equalizer=f=7000:t=q:w=2.0:g=+4,"
        "volume=-11.0dB[bg];"
        + sfx_filter
        + f":duration=first:dropout_transition=0:normalize=0[mix];"
        + f"[mix]loudnorm=I={args.loudness}:TP=-1.5:LRA=11[out]"
    )
    audio = assets / "audio_mix.m4a"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(narr), "-i", str(bgm_src), *sfx_input,
        "-filter_complex", fc, "-map", "[out]", "-t", f"{total}",
        "-ar", "48000", "-ac", "2", str(audio),
    ], check=True)
    print("  audio mixed", flush=True)

    # --- 5. 成片 ---
    title = cfg.get("title") or (shots[0].get("title", "成片") if shots else "成片")
    date = cfg.get("date", "")
    final = root.parent / f"{date}-{title}.mp4" if date else root.parent / f"{title}.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(silent), "-i", str(audio), "-vf", "ass=subs.ass",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{total}", str(final),
    ], check=True, cwd=str(root))
    print(f"FINAL={final}\nVERTICAL_DONE", flush=True)


if __name__ == "__main__":
    main()
