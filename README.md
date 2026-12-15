# sentence-to-video

> 把一份口播稿或一个题目，做成带配音、字幕、动态信息图画面的口播视频（MP4）。
> 一条命令跑一段，全程确定性渲染，可按段落精修返修。

`sentence-to-video` 是一套面向 **AI 口播/知识讲解类短视频** 的生产流水线：
不依赖 AI 抽卡式生成视频，而是用「脚本结构化 → 逐段语音合成 → HTML 渲染画面 → ffmpeg 合成」四步，产出文字精准、风格统一、成本可控的成片。

本仓库同时是一个 **WorkBuddy / Claude Code 风格的 Agent Skill**：`SKILL.md` 定义了完整的 6 阶段工作流与交互规范，`scripts/` 是可直接命令行调用的实现。

---

## 能力一览

| 环节 | 方案 | 说明 |
|---|---|---|
| 口播稿 | 人工审校卡点 | 写稿规则内建（口语化、字数换算、防连读），**未通过审校不进入生成** |
| 配音 | edge-tts | 逐段合成，支持单段重配；音色/语速可配，可生成试听样本 |
| 字幕 | 自生成 ASS | 句级时间轴来自 TTS 词边界，长句按标点自动折行，样式精确可控 |
| 画面 | HTML/CSS + Chrome headless | 4 套视觉风格 × 2 种画幅，长文本自动缩字号 |
| 运镜 | ffmpeg zoompan | 每镜头缓慢推近，段间停顿与音频严格对齐 |
| 响度 | ffmpeg loudnorm / limiter | 自动测量并标准化到 -16 LUFS，真峰值 ≤ -1.5 dBTP |
| 质检 | ffprobe + 抽帧 | 规格/时长/响度核验，不合格退出码非 0 |

**4 套风格**

| key | 名称 | 主色 | 适合题材 |
|---|---|---|---|
| `dark` | 深色质感 | 金 `#c6a366` | 历史、深度、个人品牌 |
| `techblue` | 科技蓝 | 亮蓝 `#38bdf8` | AI、技术、趋势 |
| `minimal` | 极简白 | 橙红 `#e2542c` | 知识、课程、观点 |
| `warm` | 暖色卡片 | 暖橙 `#c8722e` | 成长、故事、陪伴 |

**2 种画幅**：`16:9`（1920×1080，公众号/B 站/电脑端）、`9:16`（1080×1920，视频号/抖音/小红书，字幕字号与折行宽度自动适配）。

---

## 流水线

```
题目/脚本
   │
   ▼
[1] 写口播稿 ──► 用户审校（硬卡点）──► 通过
   │
   ▼
[2] segments.json（唯一数据源：文案 + 画面字段 + 全局配置）
   │
   ├─► gen_audio.py            逐段配音 mp3 + vtt
   ├─► check_boundary.py       词级停顿校验（抓「人名+动词」连读）
   ├─► build_audio_timeline.py 拼音频、合并字幕、算全局时间轴
   │
   ▼
[3] gen_frames.py              每镜头渲染 HTML → PNG（1920×1080 / 1080×1920）
   │
   ▼
[4] compose_video.py           zoompan 运镜 → concat → make_ass → 烧字幕 + 混音 + 响度标准化 → mp4
   │
   ▼
[5] check_delivery.py          规格 / 时长 / 响度 / 峰值 / 抽帧 → QA_PASS
```

核心设计原则：**时间轴以音频实际时长为准**。先配音、量出每段真实时长，再排画面与字幕，因此不会出现「话说完了画面早切走」的错位。

---

## 环境要求

- **操作系统**：Windows（浏览器路径、中文字体路径、控制台编码按 Windows 约定实现；macOS/Linux 需自行适配 `check_env.py` 与 `gen_frames.py` 中的字体/浏览器路径）
- **Python**：3.8+
- **依赖**：
  - `edge-tts`（`pip install edge-tts`，需联网调用微软 TTS 接口）
  - `ffmpeg` + `ffprobe`（需在 `PATH` 中，带 `libx264`、`aac`、`zoompan`、`subtitles`/`ass`、`loudnorm` 滤镜）
- **浏览器**：Chrome 或 Edge（用于 headless 截图渲染画面）
- **字体**：微软雅黑 `msyh.ttc`、宋体/华文宋体等系统中文字体

安装依赖并自检：

```bash
pip install edge-tts
python scripts/check_env.py
# 全部就绪时输出 ENV_READY，退出码 0
```

> 如果你在 WorkBuddy 中使用本 skill，`SKILL.md` 约定的 `$PY` 是 WorkBuddy 自带解释器（edge-tts 装在那里）；独立使用时换成你自己的、已安装 `edge-tts` 的 python 即可。

---

## 快速开始（命令行）

以「约 2 分钟、横屏、深色质感」为例：

```bash
# 0. 建工程：生成 segments.json 骨架
python scripts/new_project.py --title "西汉六帝" --out ./output \
  --aspect 16:9 --style dark --voice zh-CN-YunjianNeural --rate "+10%"

# 1. 编辑 segments.json：填写每段的 label/title/subtitle/bullet/accent/text
#    （字段含义与长度上限见 references/schema-and-commands.md）

# 2. 配音 + 时间轴
python scripts/gen_audio.py            --project "./output/<日期>-西汉六帝/video"
python scripts/build_audio_timeline.py --project "./output/<日期>-西汉六帝/video"

# 3. 渲染画面
python scripts/gen_frames.py           --project "./output/<日期>-西汉六帝/video"

# 4. 合成成片
python scripts/compose_video.py        --project "./output/<日期>-西汉六帝/video"

# 5. 质检（退出码 0 = QA_PASS）
python scripts/check_delivery.py       --project "./output/<日期>-西汉六帝/video" --shots 20,100
```

成片输出到 `<输出>/<YYYYMMDD>-<主题>/<YYYYMMDD>-<主题>-口播视频.mp4`。

### 常用返修命令

```bash
# 只有某段读错/改稿：单段重配（只需重跑该段）
python scripts/gen_audio.py --project . 3

# 校验「人名 + 动词」是否连读（--expect 里给出必须独立成词的词）
python scripts/check_boundary.py --project . 3 --expect "陈平,周勃"

# 全片扫描上述词
python scripts/check_boundary.py --project . --all --expect "陈平,周勃"

# 生成 5 条音色试听样本（assets/voice_test/*.mp3）
python scripts/voice_audition.py --project .
```

单段重配后，重跑 `build_audio_timeline.py` → `compose_video.py` 即可（画面帧不动，时间轴自动重算并平移后续段落）。

---

## 目录结构

```
sentence-to-video/
├── SKILL.md                          # Agent Skill 主文件：6 阶段流程、交互规范、话术模板
├── README.md
├── references/
│   ├── schema-and-commands.md        # segments.json 字段、命令、产物、时长换算速查
│   └── troubleshooting.md            # 踩坑记录与根因（字幕/路径/连读/响度等）
└── scripts/
    ├── _common.py                    # 公共工具：路径、meta 默认值、字体、编码
    ├── check_env.py                  # 环境自检
    ├── new_project.py                # 建工程 + segments.json 骨架
    ├── gen_audio.py                  # 逐段配音（支持指定段号）
    ├── check_boundary.py             # 词级停顿校验
    ├── voice_audition.py             # 音色试听样本
    ├── build_audio_timeline.py       # 拼接音频 + 全局字幕时间轴
    ├── gen_frames.py                 # HTML 模板 + Chrome headless 渲染 PNG
    ├── make_ass.py                   # 字幕转 ASS（含长句折行）
    ├── compose_video.py              # 运镜 + concat + 烧字幕 + 混音 + 响度标准化
    └── check_delivery.py             # 成片质检
```

所有脚本均为独立 CLI，支持 `--project <目录>`；在工程 `video/` 目录下可写 `--project .`。

---

## 产物目录

```
<workspace>/output/<YYYYMMDD>-<主题>/
├── <YYYYMMDD>-<主题>-口播稿定稿.md       # 审校后定稿
├── <YYYYMMDD>-<主题>-口播视频.mp4        # 成片（H.264 + AAC 48kHz，25fps）
└── video/
    ├── segments.json                     # 唯一数据源
    └── assets/
        ├── audio/                        # segNN.mp3 / segNN.vtt
        ├── narration.mp3 / narration.vtt # 整轨旁白与全局字幕
        ├── timeline.json                 # 每段 start / duration / end
        ├── html/shotNN.html              # 每镜头渲染页
        ├── frames/shotNN.png             # 每镜头画面
        ├── segments_video/segNN.mp4      # 每镜头运镜片段
        ├── subs.ass / video_silent.mp4   # 字幕与无声中间产物
        └── voice_test/                   # 音色试听样本（可选）
```

---

## 已验证的实测参数

首条实测成片（2026-12-15，「西汉六帝」2 分钟横屏深色质感）的指标，可作为产出质量的基准：

| 指标 | 实测值 |
|---|---|
| 成片时长 | 139.04 s（脚本约 620 字） |
| 口播语速 | 252 字/分（`+10%`，`zh-CN-YunjianNeural`） |
| 视频规格 | 1920×1080 / 25fps / H.264 + AAC 48kHz |
| 响度 | -16.4 LUFS，真峰值 -1.2 dBTP |
| 生成耗时 | 首条约 18 分钟（含模板开发）；同风格复用约 5–8 分钟 |

---

## 已知限制

- **口播稿必须人工审校**。这是流程的强制卡点，不是自动化缺陷：史实、措辞、详略的判断不应交给模型。
- **Rap / 唱歌不在范围内**。本项目只做旁白口播，不做音乐演唱。
- **画面是动态信息图，不是电影级实拍**。收益是文字精准、风格统一、确定性可复现。
- **字幕烧录走自生成 ASS**，不经过 `force_style`（带空格字体名会解析失败）；相关根因见 `references/troubleshooting.md`。
- **尚未做跨平台适配**（Linux/macOS 需改字体与浏览器路径）。
- **成片音频的自动转写校验未内置**。`SKILL.md` 提到的 faster-whisper 转写复检在当前环境中受依赖版本冲突影响不可用，现阶段用「词级边界校验 + 多点抽帧 + 时长比对」替代。

---

## License

MIT
