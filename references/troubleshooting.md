# 踩坑与原理速查（troubleshooting）

本文件记录本管线在实战中踩过的坑、根因与标准解法。遇到异常先对照本表，不要盲试。

## 1. 解释器
- edge-tts 装在装有该包的 Python 解释器里；WorkBuddy 环境中是自带解释器 `%USERPROFILE%/.workbuddy/binaries/python/envs/default/Scripts/python.exe`。
- 系统 `python`（或别的 venv）里未必有 `edge_tts`，直接 import 会失败。所有命令统一用 `$PY`（= 装了 edge-tts 的解释器）；缺包时 `pip install edge-tts`。

## 2. edge-tts 词级时间戳
- `edge_tts.Communicate(text, voice, rate=..., boundary="WordBoundary")` 必须显式传 `boundary`（默认是 `SentenceBoundary`，不会产出词边界）。
- 事件 `offset` / `duration` 单位是 100ns，秒 = offset / 1e7。
- 用词边界可以判断「某个词是否被拆碎 / 后面有没有停顿」，不要靠听。

## 3. 中文连读（真实事故）
- 现象：「周勃、陈平平定诸吕之乱」被读成「陈平（chén píng）平（píng）定」连在一起。
- 分层证据（WordBoundary）：无逗号时被切成 `陈 | 平平 | 定诸吕`（「陈平」被拆碎）；加逗号后变成 `陈平 | 平定`，中间 205ms 停顿。
- 修法：文本里在人名后加逗号 → `gen_audio.py --project . <id>` 只重配该段 → 重跑时间轴与合成。
- 预防：成稿后用 `check_boundary.py --project . --all --expect "人名1,人名2"` 扫描（词必须是独立 token 且其后停顿 ≥100ms）。
- 教训：不要用「相邻词间隔 <45ms」做自动告警——正常语流（如「平定|诸吕」22ms）会大量误报；只对指定词做 expect 校验才可靠。

## 4. 字幕（最耗时的一环，已固化为 make_ass.py）
- 不要用 ffmpeg `subtitles=xx.vtt:force_style='FontName=...'`：
  - VTT 直接改后缀成 SRT 会因 `WEBVTT` 头被 libass 跳过全部 cue；
  - `force_style` 里字体名带空格（如 `Noto Sans SC`）会导致整个样式解析失败、字号位置错乱；
  - 不同参数组合下 libass 默认样式会跳变。
- 正确路线：`narration.vtt` → 去头成 `subs_clean.srt` → `make_ass.py` 生成 `subs.ass`（PlayResX/Y、字号、MarginV、折行宽度按画幅设置）→ `-vf ass=subs.ass` 烧录。
- ASS 要点：
  - 时间戳必须 `H:MM:SS.cc`（两位小数，小时不补零），例如 `0:00:45.77`；写成 `00:00:45.77` 会报 Bad timestamp。
  - 文件用 UTF-8 **无 BOM**（`encoding="utf-8"`，newline="\n"）。
  - 长字幕须按标点智能折行：16:9 每行 ≤24 字、9:16 ≤15 字，否则两端被画面裁切。
  - 字号/边距：16:9 用 48 号 + MarginV 72 + 左右 80；9:16 用 52 号 + MarginV 170 + 左右 60。
- 烧录时 cwd 设为项目目录，滤镜写相对文件名 `ass=subs.ass`，避开中文/冒号路径解析问题。

## 5. 视频片段拼接
- concat 列表里的路径相对 **ffmpeg 的 cwd**。`compose_video.py` 以项目 video 目录为 cwd，故写 `file 'assets/segments_video/segNN.mp4'`；写成 `segments_video/...` 或绝对路径都可能找不到。
- 片段时长必须覆盖段间停顿：`d = 下一段.start − 本段.start`（最后一段 = total − start）。否则成片比音频短 1–3 秒，音画错位。
- 运镜：`zoompan=z='min(zoom+0.00035,1.06)':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps=25`，配合 `-loop 1 -framerate 25 -t d`。

## 6. 响度
- edge-tts 原始旁白约 **-24 LUFS**，远低于平台常见 -14~-16，必须标准化。
- 实测：`volume=+8dB` 后真峰值会到 +4.4 dBTP 会削波 → 必须加限幅。
- `compose_video.py` 流程：loudnorm 测量 → `gain = target − measured_I` → `volume={gain}dB` → 若 `measured_TP + gain > -1.5` 则 `alimiter=limit=0.84:level=false`（-1.5 dBFS，level=false 关闭自动电平不改变动态）→ `aresample=48000`。
- 结果：-16.4 LUFS / TP -1.2 dBTP / LRA 2.9（未压缩动态）。注意 limit 阈值是绝对 dBFS，不是相对值。

## 7. 画面渲染
- 用 Chrome / Edge 无头：`--headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 --window-size=W,H --screenshot=out.png file:///...`。脚本按 BROWSERS 列表自动找，可用环境变量 `S2V_BROWSER` 覆盖。
- 模板不要用 Python `str.format`（CSS 大括号冲突），一律 `__TOKEN__` 字符串替换。
- 占位符命名不要重名：`__ACCENT__` 曾是颜色名，又被文本覆盖，导致 CSS 失效、排版塌掉。文本类占位符统一带 `_TXT` 后缀（`__ACCENT_TXT__`）。
- 渲染后自检：`grep "__" assets/html/shot01.html` 应为 0；再看一帧图确认无溢出。
- 字体：标题用 `STSong`/华文宋体（衬线）或 `Noto Sans SC`/微软雅黑（黑体）；字幕固定 `Microsoft YaHei`。

## 8. 其他
- Windows 控制台打印中文可能 GBK 报错：各脚本入口已 `sys.stdout.reconfigure(encoding="utf-8")`，新增脚本照做（`_common.setup_console()`）。
- faster-whisper 本机不可用（httpx 代理 502；离线模式又遇 av 库 `metadata_errors` 参数版本冲突），所以质检用「ffprobe 规格 + 响度 + 时长一致性 + 抽帧人眼」替代，**不要**在流程里依赖 whisper 转写。
- 时间轴：任何文案变化都会改变该段时长与后续段起点，必须重跑 `build_audio_timeline.py`，不要手改 timeline.json。
