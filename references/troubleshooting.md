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

### 3.1 `check_boundary.py` 的误报（2026-12-17 试跑暴露）

**现象**：对「牛顿和莱布尼茨」「皇家学会把优先权判给了牛顿」这类**完全正常**的中文文本，`--expect` 全部报 FAIL（词后停顿 0–22ms < 100ms）。

**根因**：该脚本的判据是「词后停顿 ≥100ms」。但中文 TTS 在人名后接虚词/动词时（如「牛顿**躲**回乡下」）停顿本就只有 0–22ms，这是**正常语流**，不是连读。4 字专名被切成 2+2（如「皇家|学会」「汉诺|威」）也是**正确的中文语义切分**，与事故案例「陈|平平|定」的「人名被合并成别词」性质完全不同。

**判定真事故的可靠特征**：
1. 目标词**未作为独立 token 出现**，且拼接后能构成另一个词（「陈平平」→「陈|平平」）；
2. 误报形态：目标词**已是独立 token**，只是后接其他词时停顿短（「牛顿」已独立成词）。

**处理方式**：出现 FAIL 时，**先看分词时间线**（`check_boundary.py --project . <段id>` 打印每词边界），若目标词已是独立 token 即为误报，不必改稿。确需确认发音时用本地 faster-whisper 转写该段核对（模型已缓存于 `~/.cache/huggingface/hub`），转写文本正确即发音正确。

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
- faster-whisper 在本机可用，但有两个坑（2026-12-16 解决）：① HF 代理 502 → 设 `HF_HUB_OFFLINE=1` 用本地缓存模型（`Systran/faster-whisper-medium` 等）；② 传文件路径时 av 库报 `open() got an unexpected keyword argument 'metadata_errors'` → 用 `wave` + `numpy` 读 PCM 成 float32 数组传给 `model.transcribe(audio_array, ...)`，绕开 av 解码层。词级转写（`word_timestamps=True, vad_filter=False`）可精确给出每个字起止，是定位人声/空白的可靠手段。
- 时间轴：任何文案变化都会改变该段时长与后续段起点，必须重跑 `build_audio_timeline.py`，不要手改 timeline.json。

## 9. Rap 视频：去前奏 / 去空白 / 紧凑拼接（用户默认规则）
- 用户要求（2026-12-16 定为默认）：Rap 视频不要前奏、第一帧直接进说唱、中间无不出声片段、片段衔接紧凑。
- **不能用 `silencedetect` 定位**：前奏/间奏是纯音乐（有声音），静音检测只会报开头淡入的 0.5s，查不到无人声段。
- 正确做法：
  1. faster-whisper 词级转写（见第 8 节绕坑）→ 拿到每个字起止 → 找相邻词间隔 >1s 的 gap 即为无人声段；首个字之前是前奏。
  2. 实测案例（`电流战争`）：前奏 `0–5.6s`、间奏 `17.76–26.54s`（8.78s）；保留 `5.3–17.9` 与 `26.3–86` 两段。
  3. 用 ffmpeg `atrim` + `concat` 裁剪拼接：`[0:a]atrim=S:E,asetpts=PTS-STARTPTS[a1];[0:a]atrim=S2:E2,asetpts=PTS-STARTPTS[a2];[a1][a2]concat=n=2:v=0:a=1[aout]`。拼缝 RMS 连续、峰值 <0.99 即无爆音，无需额外 crossfade。
  4. 时间轴整体平移：段一 `新=旧−S`，段二 `新=旧−S−(S2−E)`；镜头 `shots.json` 与字幕 `subs.ass` 全部按此映射重算，**文案不变、只改时间戳**。
  5. 验收：`silencedetect=noise=-40dB:d=0.3` 应零输出（全片无 >0.3s 静音）；拼接点前后 0.05s RMS 连续。
- **歌曲生成成本控制（用户 2026-12-16 定）**：先只出 1–2 版，不够好再逐版补生成，不要一次生成 4 版备选。
  - **平台默认 Mureka（`mureka.cn`，用户 Pro 会员）**：网页自动化操作，一次创作出 2 版扣 60 金币（订阅制仍按次扣，非无限）。完整流程、DOM 节点、下载路径、风格模板见 `references/mureka-web-music.md`。
  - 历史：早期 `电流战争` 曾用 Flova 的 Suno 5（每版 5 积分、4 版扣 20 积分）；该渠道已不再是默认，仅作背景记录。做之前如金币偏紧，先告知用户预计消耗。

## 10. 去除 AI 生成水印（用户默认规则）
- 用户要求（2026-12-16 定为默认）：画面不得出现「AI生成」字样。
- 水印来源两处，**都要处理**：
  1. AI 生成图片右下角的平台水印「AI生成 / WORKBUDDY>」；
  2. 叠加层脚本里手写的角标（如 `make_overlays.py` 里的 `d.text(... "AI 生成 · ...")`）——直接删掉该行。
- **工具**：`scripts/remove_watermark.py`（调和插值修补 / Laplace inpainting，自动检测包围盒）
  ```bash
  python scripts/remove_watermark.py <图片目录> [更多目录...]
  ```
- 方法与坑（2026-12-17 实测）：
  - **调和插值修补**：备份原图到 `_wm_orig/` → 自动检测水印包围盒 → 取外扩一圈已知像素作 Dirichlet 边界 → 迭代求解补丁区内的离散 Laplace 方程 → 叠加与邻域同强度的高频颗粒噪声。
  - **不要用「取左邻像素块横向拉伸」**：那会留下明显色块（2026-12-16 实测失败）。
  - **噪声强度基准必须用高频残差 std**（`ref - blur(radius=2)`），不能用区域整体 std —— 水印区整体 std 可能高达 50，真实背景仅约 2，用整体 std 会炸出明显噪声块。
  - **自动检测阈值不能取 `max(下限, p99)`** —— p99 已接近水印亮度，会把水印主体（105–145）全滤掉导致检测失败。用固定上下限（实测水印峰值 147–157）。
  - **背景过亮的图宁可跳过**：现代电网夜景那种大量青色高光的图，候选像素会被背景撑开，强行修补会产出「处理了但没处理干净」的半成品（残留半个字 + 彩色噪点）。脚本会明确报告「需人工确认」。
  - **务必先备份原图到 `_wm_orig/`**，脚本每次从备份读取，避免重复运行累积损坏。
  - 验收：脚本会打印 `residual_bright`（覆盖区残余亮像素数，应为 0），再抽帧人眼确认无残影。
  - 检测区域起点比例不能取 1.0（`int(h*1.0)=h` 会让切片为空）。

## 11. 右上角 Logo（用户默认规则）
- 用户要求（2026-12-16 定为默认）：所有视频右上角加 Logo「理科Rap社」，且换字样要方便。
- 用户选择的实现方式：**每条视频单独存**，不用全局文件。两条流程各读自己的字段：
  - 口播：`segments.json` 的 `meta.brand`；`new_project.py --brand` 默认已是「理科Rap社」，`_common.DEFAULT_META.brand` 也补该默认；`gen_frames.py` 渲染 `.brand` 到右上角。换字样＝改该项目 `meta.brand` → 重跑 `gen_frames.py` + `compose_video.py`。
  - Rap：`assets/shots.json` 顶层 `logo` 字段；`make_overlays.py` 读 `_cfg.get("logo","理科Rap社")` 渲染右上角（圆角底 + 霓虹描边）。换字样＝改 `shots.json.logo` → 重跑 `make_overlays.py` + `compose.py`。
- 别把字样写死在脚本里；留空（`""`）则该条视频不加 Logo。
- Logo 必须放右上角、不遮挡主标题与底部字幕；字号约 34、带半透明深色底，深浅背景都看得清。
