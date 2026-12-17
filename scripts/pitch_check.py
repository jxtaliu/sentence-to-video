# -*- coding: utf-8 -*-
"""多音字读音诊断：判定 TTS 把字读成了哪个音（阳平 cháng / 上声 zhǎng 等）。

用法:
    python pitch_check.py --project . --text "这是一场长达十年" --char 长
    python pitch_check.py --project . --segment 1 --char 长
    python pitch_check.py --project . --calibrate "长期|cháng,成长|zhǎng" --test "这是一场长达十年"

原理（F0 轮廓模板匹配）：
  1. 先合成两条「金标准」参考样本，确定 TTS 对不同读音的 F0 轮廓模板：
       - "他在这里长期工作。"  -> cháng（阳平，升调）
       - "他在这里慢慢成长。"  -> zhǎng（上声，降调）
  2. 把待测字区间的 F0 轨迹归一化（去均值 / 除标准差 / 重采样到固定长度），
     得到与音高绝对值无关的「调型形状」。
  3. 与各模板做皮尔逊相关，取相关最高者即判定读音。

优点：不受说话人基频、录音音量、上下文差异影响。

【踩坑记录】
  - 自相关法求 F0 必须**显式检查 lag>0** 且用**归一化自相关**，
    否则会算出百万 Hz 的伪值（除以零）。
  - 纯「首尾 ΔF0 绝对阈值」不够稳，会落进"持平"灰区；模板匹配更可靠。
  - 词边界用 edge-tts 的 WordBoundary 获取；若目标字被合并进多字词
    （如"场长"），需按字符比例切分该词的区间。
  - edge-tts 高频调用会抛 ConnectionClosedBeforeAudio，需退避重试。
"""
import argparse
import asyncio
import re
import sys
from pathlib import Path

import edge_tts
import numpy as np

SR = 16000
NORM_LEN = 24
WIN, HOP = int(0.040 * SR), int(0.005 * SR)

# 常用多音字对照（可按需扩充）
PRESETS = {
    "长": [("他在这里长期工作。", "cháng"), ("他在这里慢慢成长。", "zhǎng")],
    "场": [("他在这里长期工作。", "cháng"), ("一场比赛开始了。", "chǎng")],
}


async def synth(text, out):
    """合成音频，限流自动退避重试。"""
    last = None
    for attempt in range(5):
        try:
            c = edge_tts.Communicate(text, "zh-CN-YunjianNeural", rate="+10%")
            await c.save(out)
            return out
        except Exception as e:      # noqa: BLE001
            last = e
            await asyncio.sleep(3 + attempt * 3)
    raise RuntimeError(f"TTS 合成失败: {last}")


async def word_bounds(text):
    last = None
    for attempt in range(5):
        try:
            c = edge_tts.Communicate(text, "zh-CN-YunjianNeural", rate="+10%",
                                     boundary="WordBoundary")
            out = []
            async for ev in c.stream():
                if ev["type"] == "WordBoundary":
                    out.append((ev["offset"] / 1e7, (ev["offset"] + ev["duration"]) / 1e7,
                                ev["text"]))
            return out
        except Exception as e:      # noqa: BLE001
            last = e
            await asyncio.sleep(3 + attempt * 3)
    raise RuntimeError(f"WordBoundary 获取失败: {last}")


def load_wav(path):
    import subprocess
    import wave
    tmp = str(Path(path).with_suffix(".pc.wav"))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path),
                    "-ar", str(SR), "-ac", "1", tmp], check=True)
    w = wave.open(tmp)
    d = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768.0
    return d


def f0_track(x):
    """自相关法逐帧基频估计（归一化自相关 + lag>0 保护）。"""
    times, f0 = [], []
    for i in range(0, len(x) - WIN, HOP):
        seg = x[i:i + WIN]
        if np.sqrt(np.mean(seg ** 2)) < 0.012:
            times.append(i / SR); f0.append(0.0); continue
        seg = seg - seg.mean()
        ac = np.correlate(seg, seg, mode="full")[len(seg) - 1:]
        lo = max(1, int(SR / 400))
        hi = min(int(SR / 60), len(ac) - 1)
        if hi <= lo:
            times.append(i / SR); f0.append(0.0); continue
        acn = ac / (ac[0] + 1e-12)
        k = int(np.argmax(acn[lo:hi])) + lo
        if 0 < k < len(ac) - 1:
            a0, a1, a2 = acn[k - 1], acn[k], acn[k + 1]
            den = a0 - 2 * a1 + a2
            delta = 0.5 * (a0 - a2) / den if den != 0 else 0.0
        else:
            delta = 0.0
        lag = k + delta
        if lag <= 0:
            times.append(i / SR); f0.append(0.0); continue
        times.append(i / SR); f0.append(SR / lag)
    return np.array(times), np.array(f0)


def contour(x, t0, t1):
    """提取区间 F0 轮廓：去倍频 -> 平滑 -> 重采样 -> 归一化（只保留调型形状）。"""
    times, f0 = f0_track(x)
    m = (times >= t0) & (times <= t1) & (f0 > 60)
    if m.sum() < 4:
        return None
    ff = f0[m]
    med = np.median(ff)
    ff = ff[(ff > med * 0.65) & (ff < med * 1.5)]
    if len(ff) < 4:
        return None
    if len(ff) >= 5:
        ff = np.convolve(ff, np.array([0.15, 0.2, 0.3, 0.2, 0.15]), mode="same")
    old = np.linspace(0, 1, len(ff))
    rs = np.interp(np.linspace(0, 1, NORM_LEN), old, ff)
    sd = rs.std()
    if sd < 1e-6:
        return None
    return (rs - rs.mean()) / sd


def pearson(a, b):
    if a is None or b is None:
        return float("nan")
    return float(np.corrcoef(a, b)[0, 1])


def locate(ws, target):
    """定位目标字的时间区间；若该词含多个字，按字符比例切分。"""
    for s, e, w in ws:
        if target in w:
            if len(w) == 1:
                return s, e, w
            frac = w.index(target) / len(w)
            return s + (e - s) * frac, e, w
    return None


async def measure(sentence, target, workdir: Path, repeats=4):
    shapes, info = [], None
    for r in range(repeats):
        mp3 = workdir / f"_pc_{abs(hash(sentence + str(r))) % 999999}.mp3"
        try:
            await synth(sentence, str(mp3))
            x = load_wav(mp3)
            ws = await word_bounds(sentence)
            loc = locate(ws, target)
            if loc:
                t0, t1, w = loc
                info = w
                sh = contour(x, t0, t1)
                if sh is not None:
                    shapes.append(sh)
        finally:
            mp3.unlink(missing_ok=True)
        await asyncio.sleep(1.0)
    if not shapes:
        return None, info
    return np.median(np.array(shapes), axis=0), info


async def main():
    ap = argparse.ArgumentParser(description="多音字读音诊断（F0 轮廓模板匹配）")
    ap.add_argument("--project", default=".")
    ap.add_argument("--text", default="", help="待测文本")
    ap.add_argument("--segment", type=int, default=0, help="待测段 id（读 segments.json）")
    ap.add_argument("--char", default="长", help="待测字")
    ap.add_argument("--calibrate", default="", help="校准样本，格式 '句子|读音,句子|读音'")
    ap.add_argument("--test", default="", help="待测句子（可与 --calibrate 同用）")
    args = ap.parse_args()

    work = Path(args.project).resolve() / "assets" / "_pitch"
    work.mkdir(parents=True, exist_ok=True)

    # 1) 校准模板
    if args.calibrate:
        pairs = []
        for item in args.calibrate.split(","):
            s, r = item.split("|")
            pairs.append((s.strip(), r.strip()))
    else:
        pairs = PRESETS.get(args.char, PRESETS["长"])
    print(f"=== 校准模板（{len(pairs)} 个）===")
    templates = {}
    for sent, reading in pairs:
        sh, info = await measure(sent, args.char, work)
        if sh is None:
            print(f"  ✗ 「{sent}」提取失败")
            continue
        templates[reading] = sh
        print(f"  ✓ {reading:8} 「{sent}」分词「{info}」")
    if len(templates) < 2:
        print("[ERROR] 至少需要 2 个模板才能判定", file=sys.stderr)
        return

    # 模板自检：互相关系应明显低于 1
    keys = list(templates.keys())
    cross = pearson(templates[keys[0]], templates[keys[1]])
    print(f"  模板互相关系 {cross:+.3f}（越接近 0 越好）")

    # 2) 待测
    if args.test:
        targets = [(args.test, "待测")]
    elif args.segment:
        segs = json.loads((Path(args.project).resolve() / "segments.json").read_text(encoding="utf-8"))["segments"]
        hit = [s for s in segs if int(s["id"]) == args.segment]
        if not hit:
            print(f"[ERROR] 找不到段 id={args.segment}", file=sys.stderr)
            return
        targets = [(hit[0]["text"], f"seg{args.segment:02d}")]
    else:
        targets = [(args.text, "待测")]

    print("\n=== 判定 ===")
    for sentence, label in targets:
        if args.char not in sentence:
            print(f"[{label}] 文本中无「{args.char}」，跳过")
            continue
        sh, info = await measure(sentence, args.char, work)
        if sh is None:
            print(f"[{label}] 提取失败")
            continue
        scores = {r: pearson(sh, tpl) for r, tpl in templates.items()}
        best = max(scores, key=lambda k: scores[k])
        detail = "  ".join(f"{r}={scores[r]:+.3f}" for r in scores)
        print(f"[{label}] 分词「{info}」 {detail}")
        print(f"    => 判定为 {best}")
        if len(scores) > 1:
            margin = scores[best] - sorted(scores.values())[-2]
            print(f"    置信间隔 {margin:+.3f}" + ("（偏低，建议试听确认）" if margin < 0.15 else ""))


if __name__ == "__main__":
    import json  # noqa: E402
    asyncio.run(main())
