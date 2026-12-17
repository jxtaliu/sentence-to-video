# -*- coding: utf-8 -*-
"""程序化配乐生成：零成本、零依赖、确定性合成纪录片风格垫底音乐。

【为什么需要它】
竖屏电影风路线（compose_vertical.py）强依赖 assets/bgm_raw.mp3，
缺文件会直接退出，导致技能无法独立出片。本脚本关闭这个缺口：
无现成配乐时，一条命令即可生成可用垫底。

【设计原则 —— 必须与铁律 12 的 EQ 避让兼容】
配乐的能量分布刻意做成：
    60–250Hz（低音根音，厚重）  强
    250–800Hz（人声共振区）      弱（主动挖空）
    800–3200Hz（人声主要区）     很弱
    5kHz+（镲片/弓弦亮光）       中等（空间感）
这样即使混音时再挖 250–3200Hz，BGM 的"低频厚度"与"高频空气感"依然完整，
人声永远清晰，BGM 在任何时刻都可闻（铁律 12 的硬要求）。

【合成手法】
1. 弦乐垫底：多组失谐正弦（sawtooth 近似）+ 低通特性，模拟大提琴/中提琴长音。
2. 低音脉冲：慢速包络的三角波，给段落节奏锚点。
3. 高频空气感：稀疏的高频正弦泛音（模拟弓弦摩擦/镲片）。
4. 情绪曲线：支持"紧张 -> 宏大收尾"这类分段能量包络。
5. 整体做淡入淡出，避免与画面切换突兀。

【用法】
    python make_bgm.py --project .                          # 默认生成到 assets/bgm_raw.mp3
    python make_bgm.py --project . --duration 60 --mood arc  # 指定时长与情绪曲线
    python make_bgm.py --project . --out assets/bgm_custom.mp3 --seed 42
"""
import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np

SR = 44100


# ---------------------------------------------------------------- 基础工具

def _env(freq, sr, dur):
    """指数衰减包络（模拟乐器自然衰减）。"""
    t = np.arange(int(dur * sr), dtype=np.float32) / sr
    return np.exp(-t * freq * 0.12).astype(np.float32)


def _normalize(x, peak=0.85):
    m = float(np.max(np.abs(x))) or 1.0
    return (x / m * peak).astype(np.float32)


def _smoothstep(a, b, x):
    t = np.clip((x - a) / max(1e-6, (b - a)), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _adsr(n, sr, attack=0.6, release=1.5):
    """整体淡入淡出包络（秒）。"""
    a = max(1, int(attack * sr))
    r = max(1, int(release * sr))
    env = np.ones(n, dtype=np.float32)
    a = min(a, n // 2)
    r = min(r, n // 2)
    env[:a] = np.linspace(0, 1, a, dtype=np.float32)
    env[-r:] = np.linspace(1, 0, r, dtype=np.float32)
    return env


# ---------------------------------------------------------------- 声部

def _onepole_lp(x, sr=44100, fc=900.0):
    """一阶低通滤波（FFT 域实现，向量化且快，无需 scipy）。"""
    n = len(x)
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1.0 / sr)
    h = 1.0 / np.sqrt(1.0 + (f / fc) ** 2)
    return np.fft.irfft(spec * h, n).astype(np.float32)


def _onepole_hp(x, sr=44100, fc=45.0):
    """一阶高通（去掉直流与极低频浑浊），FFT 域实现。"""
    n = len(x)
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1.0 / sr)
    h = (f / fc) / np.sqrt(1.0 + (f / fc) ** 2)
    return np.fft.irfft(spec * h, n).astype(np.float32)


def _string_pad(dur, sr, base_hz, detune=0.008, harmonics=6, sr_factor=1.0):
    """弦乐长音垫底：多个失谐谐波叠加，模拟锯齿波的柔和音色。

    谐波按 1/n^1.4 衰减，高次谐波更弱 => 整体偏暗，天然让出中高频。
    额外做一阶低通（模拟弦乐被琴腔与人身自然衰减）与颤音调制，
    避免听起来像电子锯齿波。
    """
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float32) / sr
    out = np.zeros(n, dtype=np.float32)
    rng = np.random.default_rng(0)
    for h in range(1, harmonics + 1):
        f = base_hz * h
        if f > sr * 0.45:
            break
        amp = 1.0 / (h ** 1.4)
        # 每个谐波两个失谐副本，形成合唱般的厚度
        for sign in (-1, 1):
            det = f * (1 + detune * sign * rng.uniform(0.6, 1.4))
            phase = rng.uniform(0, 2 * np.pi)
            out += amp * np.sin(2 * np.pi * det * t + phase).astype(np.float32)
    # 一阶低通：削弱高频谐波，让音色更接近弦乐
    out = _onepole_lp(out, sr, fc=780.0)
    # 弓压/呼吸调制 + 轻微颤音
    lfo = 0.86 + 0.14 * np.sin(2 * np.pi * 0.11 * t + rng.uniform(0, 6.28))
    vib = 0.97 + 0.03 * np.sin(2 * np.pi * 4.6 * t)
    return (out * lfo * vib).astype(np.float32)


def _low_pulse(dur, sr, base_hz=55.0, period=3.2, depth=0.28):
    """低音脉冲：慢速包络的三角波，给段落一个稳定节奏锚点。"""
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float32) / sr
    # 三角波（用 asin 近似）
    tri = (2 / np.pi) * np.arcsin(np.sin(2 * np.pi * base_hz * t)).astype(np.float32)
    env = 0.5 + 0.5 * np.cos(2 * np.pi * t / period)
    env = env ** 1.6
    return (tri * env * (1 - depth) + tri * depth).astype(np.float32)


def _air(dur, sr, rng, density=0.055):
    """高频空气感：稀疏的高频泛音，模拟镲片/弓弦摩擦。"""
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float32) / sr
    out = np.zeros(n, dtype=np.float32)
    count = max(1, int(dur * density))
    for _ in range(count):
        f = rng.uniform(5200, 11000)
        start = rng.uniform(0, max(0.1, dur - 0.8))
        length = rng.uniform(0.35, 1.4)
        i0 = int(start * sr)
        i1 = min(n, int((start + length) * sr))
        if i1 <= i0:
            continue
        seg_t = t[i0:i1] - t[i0]
        amp = rng.uniform(0.12, 0.4) * np.exp(-seg_t * rng.uniform(2.0, 5.0))
        out[i0:i1] += np.sin(2 * np.pi * f * seg_t).astype(np.float32) * amp
    return out


# ---------------------------------------------------------------- 情绪曲线

def _mood_curve(n, sr, mood, dur):
    """返回逐样本能量包络（0..1），刻画情绪走向。"""
    t = np.arange(n, dtype=np.float32) / sr
    u = t / max(dur, 1e-6)

    if mood == "arc":
        # 紧张起 -> 中段推进 -> 宏大收尾
        e = 0.45 + 0.28 * _smoothstep(0.0, 0.35, u) + 0.27 * _smoothstep(0.55, 1.0, u)
        e = e * (1 + 0.06 * np.sin(2 * np.pi * 0.07 * t))
    elif mood == "calm":
        # 平稳克制，适合口播知识类
        e = 0.62 + 0.10 * np.sin(2 * np.pi * 0.05 * t) + 0.05 * np.sin(2 * np.pi * 0.13 * t)
    elif mood == "tense":
        # 持续紧张，压低整体能量让位给人声
        e = 0.40 + 0.16 * np.sin(2 * np.pi * 0.17 * t + 0.8) + 0.08 * u
    elif mood == "rise":
        # 单调上升
        e = 0.38 + 0.5 * _smoothstep(0.0, 0.95, u)
    else:
        e = np.full(n, 0.55, dtype=np.float32)
    return np.clip(e, 0.15, 1.0).astype(np.float32)


# ---------------------------------------------------------------- 主流程

def build_bgm(dur, sr=SR, mood="arc", seed=20261217, target_rms_db=-14.0):
    """合成一条 dur 秒的配乐，返回 float32 单声道波形。"""
    rng = np.random.default_rng(seed)
    dur = float(dur)

    # 1) 弦乐垫底：两个八度层的和声（A 小调色彩：根音 + 大三度/五度）
    root = 55.0                       # A1
    chord = [1.0, 1.5, 1.25]          # 根音 / 三度 / 五度（用比值近似小调色彩）
    pad = np.zeros(int(dur * sr), dtype=np.float32)
    for i, ratio in enumerate(chord):
        base = root * ratio * 2 ** (i % 2)
        pad += _string_pad(dur, sr, base, detune=0.006 + 0.004 * i,
                           harmonics=6, sr_factor=sr)
    pad /= max(1, len(chord))

    # 2) 低音脉冲
    bass = _low_pulse(dur, sr, base_hz=root / 2, period=3.6)

    # 3) 高频空气感
    air = _air(dur, sr, rng)

    # 4) 混合（各自归一化后按目标比例混合）
    pad_n = _normalize(pad, 0.66)
    bass_n = _normalize(bass, 0.40)
    air_n = _normalize(air, 0.11)
    mix = pad_n + bass_n + air_n
    # 去掉极低频浑浊（保留 60Hz 以上，低频更干净不糊）
    mix = _onepole_hp(mix, sr, fc=42.0)

    # 5) 情绪曲线 + 整体淡入淡出
    n = len(mix)
    mix *= _mood_curve(n, sr, mood, dur)
    mix *= _adsr(n, sr, attack=1.2, release=2.2)

    # 6) 轻压缩：降低波峰因数（避免动态过宽导致混音时难控）
    mix = _soft_compress(mix, threshold=0.35, ratio=2.4)
    # 7) 轻度限幅，避免峰值过高影响后续增益计算
    mix = _normalize(mix, 0.78)
    # 8) 电平对齐：把整体 RMS 归一到目标值。
    #    为什么要对齐：compose_vertical.py 的混音链对 BGM 用的是固定增益
    #    （volume=-11dB + EQ 避让），这套参数是按"常见管弦配乐"的源电平标定的。
    #    若本脚本输出的电平偏大，配乐会在低频区压过人声（铁律 12 要求
    #    BGM 低于人声 4–6dB）。对齐后同一条混音链对两种配乐都成立。
    rms = float(np.sqrt((mix ** 2).mean())) or 1.0
    target_rms = 10 ** (target_rms_db / 20.0)
    mix = (mix / rms * target_rms).astype(np.float32)
    # 对齐后重新限幅，防止超峰
    mix = _normalize(mix, 0.78)
    return mix.astype(np.float32)


def _soft_compress(x, threshold=0.35, ratio=2.4):
    """软压缩（FFT 域不可用时用向量化的近似包络跟随器）。

    用滑动最大近似包络 -> 分段增益 -> 平滑增益曲线，避免逐样本 Python 循环。
    目的是把过大的波峰因数压到 ~10dB 以内，便于后续混音增益可控。
    """
    n = len(x)
    absx = np.abs(x)
    # 包络：指数滑动平均，用 lfilter 的向量化近似（cumsum + 差分）
    win = max(1, int(0.012 * 44100))  # 12ms 窗
    # 简单做法：分块取最大值再保持（peak hold），块长 = win
    blocks = int(np.ceil(n / win))
    pad = np.zeros(blocks * win, dtype=np.float32)
    pad[:n] = absx
    env = pad.reshape(blocks, win).max(axis=1)
    # 释放：指数衰减
    rel = np.ones(blocks, dtype=np.float32)
    for i in range(1, blocks):
        rel[i] = max(env[i], rel[i - 1] * 0.86)
    env = rel
    # 增益曲线
    g = np.ones(blocks, dtype=np.float32)
    over = env > threshold
    g[over] = (threshold + (env[over] - threshold) / ratio) / env[over]
    # 展开到样本级并平滑
    gain = np.repeat(g, win)[:n]
    # 平滑增益曲线（避免块边界突变）
    k = max(3, int(0.03 * 44100))
    kernel = np.hanning(k)
    kernel /= kernel.sum()
    gain = np.convolve(gain, kernel, mode="same").astype(np.float32)
    return (x * gain).astype(np.float32)


def write_wav(path, x, sr=SR):
    """写 16bit PCM WAV（不依赖第三方库）。"""
    import struct
    data = np.clip(x, -1.0, 1.0)
    pcm = (data * 32767.0).astype("<i2").tobytes()
    with open(path, "wb") as f:
        f.write(b"RIFF")
        f.write(struct.pack("<I", 36 + len(pcm)))
        f.write(b"WAVEfmt ")
        f.write(struct.pack("<IHHIIHH", 16, 1, 1, sr, sr * 2, 2, 16))
        f.write(b"data")
        f.write(struct.pack("<I", len(pcm)))
        f.write(pcm)


def to_mp3(wav_path, mp3_path, bitrate="192k"):
    """转 MP3（ffmpeg）；失败则保留 wav 并提示。"""
    try:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav_path),
                        "-codec:a", "libmp3lame", "-b:a", bitrate, str(mp3_path)],
                       check=True, capture_output=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


def normalize_lufs(path, target_lufs=-11.5):
    """把音频的 K 加权响度归一到目标 LUFS。

    为什么必须按 LUFS 而不是 RMS 对齐：compose_vertical.py 的混音链用固定
    增益处理 BGM，这套参数是按真实管弦配乐的 LUFS 标定的（实测 -11.3 LUFS）。
    程序化配乐的 K 加权响度与 RMS 差约 3dB，只对齐 RMS 会导致混音后
    配乐偏轻 6dB（听不见）或偏响（压人声）。必须统一到 LUFS 口径。
    """
    tmp = str(path) + ".lnorm.m4a"
    try:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path),
                        "-af", f"loudnorm=I={target_lufs}:TP=-1.0:LRA=11",
                        "-ar", "44100", "-ac", "2", tmp], check=True, capture_output=True)
        Path(tmp).replace(path)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        Path(tmp).unlink(missing_ok=True)
        return False


def ensure_bgm(project_dir, duration, mood="arc", seed=20261217, out=None,
                force=False, target_lufs=-11.5):
    """确保项目里有可用配乐；没有就生成一份。

    返回 (配乐路径, 是否新建)。
    """
    assets = Path(project_dir) / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    target = Path(out) if out else (assets / "bgm_raw.mp3")
    if target.exists() and not force:
        return target, False

    print(f"[BGM] 未找到配乐，正在生成 {duration:.1f}s / mood={mood} ...", flush=True)
    x = build_bgm(duration, mood=mood, seed=seed)

    wav_tmp = assets / "bgm_generated.wav"
    write_wav(wav_tmp, x)
    ok = to_mp3(wav_tmp, target)
    if ok:
        wav_tmp.unlink(missing_ok=True)
        # 响度归一到与真实管弦配乐同一口径（LUFS -11.5），确保混音链表现一致
        normalize_lufs(target, target_lufs=target_lufs)
        print(f"[BGM] 生成完成: {target}", flush=True)
    else:
        # ffmpeg 转码失败时保留 wav（compose_vertical 也接受任意音频路径）
        target = wav_tmp
        normalize_lufs(target, target_lufs=target_lufs)
        print(f"[BGM] mp3 转码失败，已保留 wav: {target}", flush=True)
    return target, True


def main():
    ap = argparse.ArgumentParser(description="程序化配乐生成（零成本纪录片风格垫底）")
    ap.add_argument("--project", default=".", help="项目 video 目录")
    ap.add_argument("--duration", type=float, default=0.0, help="时长秒；默认读 assets/timeline.json")
    ap.add_argument("--mood", default="arc",
                    choices=["arc", "calm", "tense", "rise", "flat"],
                    help="情绪曲线：arc 递进宏大 / calm 平稳克制 / tense 持续紧张 / rise 单调上升")
    ap.add_argument("--seed", type=int, default=20261217)
    ap.add_argument("--out", default="", help="输出路径（默认 assets/bgm_raw.mp3）")
    ap.add_argument("--force", action="store_true", help="已存在也重新生成")
    ap.add_argument("--target-lufs", type=float, default=-11.5,
                    help="输出目标响度 LUFS（默认 -11.5，与常见管弦配乐源电平一致）")
    ap.add_argument("--wav", action="store_true", help="输出 wav 而非 mp3")
    args = ap.parse_args()

    project = Path(args.project)
    assets = project / "assets"

    duration = args.duration
    if duration <= 0:
        tl = assets / "timeline.json"
        if tl.exists():
            import json
            duration = float(json.loads(tl.read_text(encoding="utf-8")).get("total_duration", 60))
        else:
            duration = 60.0
    # 多生成 20% 余量，供 atempo 压缩时有余量
    gen_dur = duration * 1.2

    if args.wav:
        out = Path(args.out) if args.out else (assets / "bgm_generated.wav")
        x = build_bgm(gen_dur, mood=args.mood, seed=args.seed)
        write_wav(out, x)
        print(f"[BGM] 生成完成: {out} ({len(x)/SR:.1f}s)", flush=True)
        return

    path, created = ensure_bgm(project, gen_dur, mood=args.mood, seed=args.seed,
                                out=args.out or None, force=args.force,
                                target_lufs=args.target_lufs)
    print(f"[BGM] {'新建' if created else '复用已有'}: {path}", flush=True)


if __name__ == "__main__":
    main()
