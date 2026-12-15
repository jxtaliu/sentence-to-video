# -*- coding: utf-8 -*-
"""词级时间边界校验：看某段配音的分词与停顿，验证「人名/专名」是否被连读。

用法:
  python check_boundary.py --project . 3                        # 打印第 3 段词时间线
  python check_boundary.py --project . 3 --expect "陈平,周勃"    # 校验这些词是独立词且有停顿
  python check_boundary.py --project . 3 --text "候选改写文本" --expect "陈平"
  python check_boundary.py --project . --all --expect "陈平"      # 全片扫描这些词

判定规则（--expect）:
  该词必须作为「独立词」出现在 WordBoundary 分词里，且其后停顿 >= 100ms 才算 OK。
  失败有两种：① 被拆碎/合并（如"陈平"被拆成"陈""平平"）② 独立成词但后面无停顿（<100ms）。
  失败时的标准修法：在该词后加逗号断句，再 gen_audio.py --project . <段id> 重配该段。

说明：edge-tts 的 WordBoundary 默认关闭，必须显式传 boundary="WordBoundary"。
"""
import argparse
import asyncio
import sys
from pathlib import Path

import edge_tts

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import load_project, setup_console  # noqa: E402

PAUSE_OK = 0.10  # 词后停顿达标阈值（秒）


async def word_times(text: str, voice: str, rate: str):
    c = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    out = []
    async for ev in c.stream():
        if ev["type"] == "WordBoundary":
            s = ev["offset"] / 1e7
            e = (ev["offset"] + ev["duration"]) / 1e7
            out.append((s, e, ev["text"]))
    return out


def print_timeline(words):
    for i, (s, e, w) in enumerate(words):
        gap = (words[i + 1][0] - e) if i + 1 < len(words) else 0.0
        print(f"{s:6.2f} -> {e:6.2f}  gap={gap * 1000:4.0f}ms  {w}")


def check_expect(words, name):
    """返回 (ok: bool, detail: str)"""
    idx = [i for i, (_, _, w) in enumerate(words) if w == name]
    if not idx:
        joined = "".join(w for _, _, w in words)
        if name in joined:
            return False, "被拆碎，未作为独立词出现（会被连读）-> 在该词紧跟处加逗号"
        return False, "未在分词中找到该词（文本里有这个词吗？）"
    i = idx[0]
    s, e, _ = words[i]
    gap = (words[i + 1][0] - e) if i + 1 < len(words) else 0.0
    if gap >= PAUSE_OK:
        return True, f"{s:.2f}-{e:.2f}s，词后停顿 {gap * 1000:.0f}ms OK"
    return False, f"{s:.2f}-{e:.2f}s，词后停顿仅 {gap * 1000:.0f}ms（<100ms 偏短）-> 在该词后加逗号"


def main():
    setup_console()
    ap = argparse.ArgumentParser(description="词级停顿校验")
    ap.add_argument("--project", default=".")
    ap.add_argument("sid", nargs="?", type=int, help="段 id")
    ap.add_argument("--text", default="", help="预检候选文本（不改 segments.json）")
    ap.add_argument("--expect", default="", help="要校验的独立词，逗号分隔，如 陈平,周勃")
    ap.add_argument("--all", action="store_true", help="对全部段执行 --expect 校验")
    args = ap.parse_args()

    base, data = load_project(args.project)
    meta = data["meta"]
    segs = data["segments"]
    expects = [x.strip() for x in args.expect.replace("，", ",").split(",") if x.strip()]
    fails = 0

    if args.all:
        if not expects:
            sys.exit("--all 需要配合 --expect \"词1,词2\" 使用")
        for seg in segs:
            words = asyncio.run(word_times(seg["text"], meta["voice"], meta["rate"]))
            for name in expects:
                if name not in seg["text"]:
                    continue  # 本段不含该词，跳过（--all 是跨段扫描）
                ok, detail = check_expect(words, name)
                if not ok:
                    fails += 1
                    print(f"[seg{int(seg['id']):02d}] {name}: FAIL {detail}")
                    print(f"    TEXT: {seg['text']}")
        print(f"EXPECT_SCAN_DONE fails={fails}")
        sys.exit(1 if fails else 0)

    if args.sid is None and not args.text:
        sys.exit("用法: check_boundary.py --project . <段id> [--expect 词1,词2] [--text 候选] | --all --expect ...")

    if args.text:
        text, tag = args.text, "(候选文本)"
    else:
        hit = [s for s in segs if int(s["id"]) == args.sid]
        if not hit:
            sys.exit(f"[ERROR] 找不到段 id={args.sid}")
        text, tag = hit[0]["text"], f"(seg{args.sid:02d})"

    print(f"TEXT {tag}: {text}")
    words = asyncio.run(word_times(text, meta["voice"], meta["rate"]))
    print_timeline(words)

    if expects:
        print("--- EXPECT ---")
        for name in expects:
            ok, detail = check_expect(words, name)
            print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
            if not ok:
                fails += 1
        print(f"EXPECT_DONE fails={fails}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
