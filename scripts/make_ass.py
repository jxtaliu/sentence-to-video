# -*- coding: utf-8 -*-
"""把 subs_clean.srt 转成精确样式的 subs.ass（字号/位置/折行按画幅自动适配）。

用法: python make_ass.py --project .
读:  <project>/subs_clean.srt、segments.json（meta.aspect）
写:  <project>/subs.ass

注意（踩过的坑）：
- ASS 时间戳须为 H:MM:SS.cc（两位小数、小时不补零），否则 libass 报 Bad timestamp 跳过全部字幕；
- 写文件用 utf-8 无 BOM；
- 不要用 ffmpeg force_style + VTT 的组合（字体名带空格会解析失败），统一走本脚本生成的 ASS。
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import dims, load_project, setup_console  # noqa: E402


def conv_time(a: str) -> str:
    """SRT 时间 00:00:00,100 -> ASS 0:00:00.10"""
    a = a.strip().replace(",", ".")
    h, m, s = a.split(":")
    return f"{int(h)}:{int(m):02d}:{float(s):05.2f}"


def to_seconds(t: str) -> float:
    """ASS 时间戳 0:00:05.30 -> 5.30（秒），用于数值比较。"""
    h, m, s = t.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def wrap_text(s: str, limit: int) -> str:
    """按标点智能折行，每行不超过 limit 个字符。"""
    out = []
    while len(s) > limit:
        window = s[:limit + 1]
        cut = -1
        for p in ("；", "，", "。", "："):
            idx = window.rfind(p)
            if idx >= limit * 0.55:
                cut = idx + 1
                break
        if cut < 0:
            cut = limit
        out.append(s[:cut])
        s = s[cut:]
    if s:
        out.append(s)
    return "\\N".join(out)


def main():
    setup_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=".")
    args = ap.parse_args()

    base, data = load_project(args.project)
    meta = data["meta"]
    W, H = dims(meta)
    vertical = meta["aspect"] == "9:16"

    font_size = 52 if vertical else 48
    margin_v = 170 if vertical else 72
    margin_lr = 60 if vertical else 80
    wrap_limit = 15 if vertical else 24

    srt_path = base / "subs_clean.srt"
    if not srt_path.exists():
        sys.exit(f"[ERROR] 找不到 {srt_path}（应由 compose_video.py 生成）")
    srt = srt_path.read_text(encoding="utf-8")

    cues = []
    for block in re.split(r"\n\s*\n", srt.strip()):
        lines = block.strip().splitlines()
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        a, b = lines[1].split("-->")
        text = "".join(lines[2:]).replace("\n", "")
        cues.append((conv_time(a), conv_time(b), wrap_text(text, wrap_limit)))

    # 消除相邻字幕的时间重叠：edge-tts 输出的 VTT 边界会轻微交叠
    # （实测每段末尾约 50ms），两条字幕同时显示会出现叠影。
    # 规则：每条字幕的结束时间 = 下一条的开始时间 - GAP；若已不足 GAP 则保持原结束时间。
    GAP = 0.03
    fixed = []
    for i, (start, end, text) in enumerate(cues):
        if i + 1 < len(cues):
            next_start = to_seconds(cues[i + 1][0])
            start_s = to_seconds(start)
            end_s = to_seconds(end)
            new_end_s = min(end_s, next_start - GAP)
            if new_end_s <= start_s:   # 防止被压成零长度
                new_end_s = end_s
            hh = int(new_end_s // 3600)
            mm = int((new_end_s % 3600) // 60)
            ss = new_end_s % 60
            new_end = f"{hh}:{mm:02d}:{ss:05.2f}"
        else:
            new_end = end
        fixed.append((start, new_end, text))
    cues = fixed

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Microsoft YaHei,{font_size},&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,3,0,2,{margin_lr},{margin_lr},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    with (base / "subs.ass").open("w", encoding="utf-8", newline="\n") as f:
        f.write(header)
        for start, end, text in cues:
            f.write(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}\n")

    print(f"ASS written: {len(cues)} cues (font={font_size}, wrap={wrap_limit}, {W}x{H})")


if __name__ == "__main__":
    main()
