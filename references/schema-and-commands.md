# 配置字段、命令与产物速查（schema-and-commands）

## 一、segments.json 结构

位于 `<输出>/<YYYYMMDD>-<主题>/video/segments.json`，是全流程唯一数据源。

```json
{
  "meta": {
    "title": "西汉六帝",            // 主题名：目录名与成片文件名的一部分
    "brand": "理科Rap社",            // 画面右上角 Logo 字样（默认；每条视频单独设，换字样只改此项后重渲）
    "footer": "中国历史 · 西汉",     // 画面左下页脚字（9:16 不显示页脚）
    "aspect": "16:9",               // "16:9" | "9:16"
    "style": "dark",                // "dark" | "techblue" | "minimal" | "warm"
    "voice": "zh-CN-YunjianNeural", // edge-tts 音色 id
    "rate": "+10%",                 // 语速，如 "+10%" / "+0%" / "-5%"
    "gap": 0.35,                    // 段间停顿（秒）
    "loudness": -16.0,              // 目标响度 LUFS
    "date": "20261215"              // 日期前缀 YYYYMMDD
  },
  "segments": [
    {
      "id": 1,                      // 从 1 连续递增（脚本会校验）
      "label": "开场",               // ≤6 字
      "title": "西汉六帝",           // ≤8 字；8–12 自动缩字号，>12 再缩
      "subtitle": "两百年兴衰 · 六位关键人物",  // ≤14 字
      "bullet": "公元前202年 — 公元9年",       // ≤18 字
      "accent": "210年 · 12位皇帝",            // ≤14 字
      "text": "该段口播台词（40–120 字）"
    }
  ]
}
```

- `meta` 缺失字段由 `_common.DEFAULT_META` 补全（title/voice/rate/aspect/style/date 等）。
- `title` / `brand` / `footer` 写入 HTML 前会做转义；文案里可出现 `《》""` 等标点，不要塞 HTML 标签。
- **右上角 Logo（默认规则）**：口播＝`meta.brand`（`new_project.py --brand` 默认「理科Rap社」）；Rap＝`assets/shots.json` 的顶层 `logo` 字段（`make_overlays.py` 读取渲染，留空则不加）。两者都是每条视频单独存，用户换字样时只改对应视频那一个字段，重渲画面即可，不动脚本。

## 二、风格 key 对照

| key | 名称 | 背景 | 主色 | 标题字体 | 适合 |
|---|---|---|---|---|---|
| dark | 深色质感 | #101319 | 金 #c6a366 | 华文宋体 | 历史、深度、个人品牌 |
| techblue | 科技蓝 | #0a1628 | 亮蓝 #38bdf8 | 黑体加粗 | AI、技术、趋势 |
| minimal | 极简白 | #faf9f6 | 橙红 #e2542c | 黑体特粗 | 知识、课程、观点 |
| warm | 暖色卡片 | #f7f0e3 | 暖橙 #c8722e | 华文宋体 | 成长、故事、陪伴 |

## 三、脚本参数速查（均位于 `scripts/`）

| 脚本 | 作用 | 常用调用 |
|---|---|---|
| `check_env.py` | 环境自检（python/edge-tts/ffmpeg/浏览器/字体） | `"$PY" "$SD/check_env.py"` |
| `new_project.py` | 建项目骨架 + 写 meta | `--title 主题 --out 输出根目录 [--date] [--aspect] [--style] [--voice] [--rate] [--brand] [--footer] [--loudness]` |
| `gen_audio.py` | 逐段配音 mp3+vtt | `--project .`（全部）或 `--project . 3`（只第 3 段） |
| `check_boundary.py` | 词级停顿校验 | `--project . 3 [--expect "陈平,周勃"] [--text 候选]` 或 `--project . --all --expect "词1,词2"` |
| `voice_audition.py` | 生成多音色试听样本 | `--project . [--text 自定义]` → `assets/voice_test/*.mp3` |
| `build_audio_timeline.py` | 拼音频、合并字幕、算全局时间轴 | `--project .` → `assets/narration.mp3/.vtt`、`assets/timeline.json` |
| `gen_frames.py` | 渲染画面 PNG | `--project .` 或 `--project . 3` |
| `make_ass.py` | SRT→ASS（compose 内部自动调用，也可单跑） | `--project .` |
| `compose_video.py` | 运镜剪辑+字幕烧录+响度标准化+输出 | `--project .` |
| `check_delivery.py` | 质检（规格/时长/响度/峰值）+ 抽帧 | `--project . --shots 20,100`（退出码 0 = QA_PASS） |

所有脚本支持 `--project <目录>`；在项目 video 目录下可写 `--project .`。

## 四、产物目录结构

```
<workspace>/output/<YYYYMMDD>-<主题>/
├── <YYYYMMDD>-<主题>-口播稿定稿.md      # 审校后定稿脚本
├── <YYYYMMDD>-<主题>-口播视频.mp4       # 成片（H.264+AAC 48kHz，25fps）
└── video/
    ├── segments.json                    # 文案与 meta 的唯一数据源
    ├── subs_clean.srt / subs.ass       # 字幕中间产物
    └── assets/
        ├── audio/     segNN.mp3、segNN.vtt（每段配音与句级字幕）
        ├── narration.mp3 / narration.vtt（拼接后的整轨旁白与字幕）
        ├── timeline.json                  # 每段 start/duration/end + total_duration
        ├── bg/bgNN.png                    # AI 电影级背景图（多镜模式）
        ├── html/shotNN.html               # 静态信息图渲染页（静态主线）
        ├── frames/shotNN.png              # 画面帧（静态主线 / 多镜模式）
        ├── overlays/ovNN.png              # 标题叠加层（多镜模式）
        ├── shots.json                     # 镜头表（多镜模式，见下）
        ├── segments_video/segNN.mp4       # 每镜头运镜片段
        ├── bgm_raw.mp3                    # 原始 BGM
        ├── sfx.wav                        # 合成音效层
        ├── audio_mix.m4a                  # 三层混音结果
        ├── video_silent.mp4 / video_concat.txt
        ├── voice_test/                    # 音色试听样本（可选）
        └── check_boundary 无产物（纯打印）
```

## 四之二、镜头表 shots.json 结构（多镜模式）

短视频用 `shots_render.py` 渲染时，画面数据来自 `assets/shots.json`：

```json
{
  "shots": [
    { "id": 1, "start": 0.0, "cut": 3.0, "img": "bg01_intro.png",
      "label": "第一幕 · 开场", "title": "主标题", "subtitle": "副标题",
      "bullet": "底部要点", "accent": "亮点文字",
      "motion": "in" }
  ],
  "logo": "理科Rap社"
}
```

| 字段 | 含义 | 约束 |
|---|---|---|
| `id` | 镜头序号（从 1 连续） | 用于文件名 `ovNN.png` / `segNN.mp4` |
| `start` | 起始秒 | 等于上一镜的 `cut` |
| `cut` | **结束秒** | 必须落在 `narration.vtt` 的句子边界上，保证音画同步换镜 |
| `img` | 背景图文件名 | 位于 `assets/bg/` |
| `label` | 左上角幕次标签 | ≤ 8 字 |
| `title` / `subtitle` / `bullet` / `accent` | 主标题 / 副标题 / 底部要点 / 亮点 | 超长自动缩字号 |
| `motion` | 运镜 | `in` 推近 / `out` 拉远 / `left` 左移 / `right` 右移 |
| `logo`（顶层） | 右上角 Logo 字样 | 留空则不加 |

**设计约束（铁律 11）**：平均每镜 ≤ 12 秒；前 20 秒至少切 4 次；
高潮段时长 ≥ 最长铺垫段。

## 五、时长与字数换算（写稿估算用）

- 语速 `+10%` ≈ 250 字/分 ≈ 4.2 字/秒；`+0%` ≈ 225–230 字/分。
- 目标字数 ≈ 目标秒数 × 4.2；段落时长 ≈ 该段字数 ÷ 4.2（视频里每段实际时长以生成音频为准）。
- 成片总时长 = Σ(各段音频时长) + 0.35 × (段数 − 1)。
- 每段时长变化会平移后续全部段，`timeline.json` 由脚本自动重算。
