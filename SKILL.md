---
name: sentence-to-video
display_name: 口播视频生产线
description: "把视频脚本/口播稿/主题做成带配音、字幕、动态信息图画面的口播视频（MP4）。覆盖：口播稿撰写与审校卡点 → edge-tts 逐段配音（云健/云扬/云希/晓晓等音色，可调语速）→ HTML+无头浏览器渲染 4 风格（深色质感/科技蓝/极简白/暖色卡片）× 2 画幅（16:9 / 9:16）画面 → ffmpeg 合成（字幕烧录、响度标准化 -16 LUFS）→ 质检交付；支持单段重配、换音色、换风格、换画幅等返修。当用户要求「把脚本做成视频」「生成口播视频」「给个题目做条 X 分钟的视频」「把 PPT/文章 变口播视频」「改配音/改画面/重新生成视频」时使用。"
agent_created: true
---

# 口播视频生产线（sentence-to-video）

## 概述
输入：主题或脚本 + 几个选择题（时长 / 画幅 / 风格）。输出：`<workspace>/output/<YYYYMMDD>-<主题>/video/` 下的成片 mp4、定稿脚本 md、全套可复用资产（分段音频、字幕、画面帧、时间轴）。
整条管线脚本化、确定性：同样输入生成同样画面与字幕，可按段落精修返修。

## 铁律（每次执行前先读）
1. **审校卡点是强制的**：口播稿未经用户明确通过（"通过 / 没问题 / 可以 / 确认"），不得执行配音与画面生成。
2. **需要用户做选择时，一律用 AskUserQuestion 给结构化选项**（2–4 项，推荐项放第一位并在末尾标"（推荐）"，description 写清适用场景与代价）；不要开放式提问。用户消息里已明确给出的参数不再重复问。
3. **对用户说人话**：不对用户说 ffmpeg / ASS / zoompan / VTT / Python 等技术名词；只讲"我在做什么、需要你做什么、你需要看什么"。技术报错自己消化，只把结论与选项告诉用户。
4. **改已有成片或文件的任一字段，先说明影响面再动手**（例：改一句文案 → 该段重配 + 重新合成约 2 分钟，画面不动）。
5. **交付前必须跑 `check_delivery.py` 并全部 PASS**，并抽 1–2 帧亲眼看字幕渲染。
6. 交付文件一律 `YYYYMMDD-` 前缀目录；同主题的稿、成片、资产放在同一目录下。
7. 如实告知限制（哪步只能抽检、未自动校验），不夸大。
8. **Rap / 说唱类视频默认规则（用户 2026-12-16 定为默认，不可忘记）**：
   - 不要前奏，视频第一帧必须直接进入说唱人声；
   - 中间不得出现无人声的空白段；
   - 各片段衔接必须紧凑。
   - **歌曲生成先只出 1–2 版，不够好再逐版补生成，不要一次生成 4 版备选。**
   - **歌曲生成默认走 Mureka 国内站（`mureka.cn`，用户 2026-12-16 定为默认）**：用浏览器自动化操作网页（用户 Pro 会员，已登录，通常无需其操作）。一次创作默认出 2 版、扣 60 金币，符合上述成本策略。完整操作流程见 `references/mureka-web-music.md`。不再用 Flova 的 Suno 5。
   - 落地方法：拿到 MP3 后用 faster-whisper 词级转写定位真实人声边界（传 numpy 数组绕开 av 的 `metadata_errors` 冲突），裁掉前奏与纯音乐间奏后紧凑拼接，再按新时间轴重排镜头与字幕；用 `silencedetect` 验证全片无 >0.3s 静音。详见 `references/troubleshooting.md`。
9. **画面不得出现「AI生成」字样（用户 2026-12-16 定为默认）**：AI 生成图片右下角的平台水印（"AI生成 / WORKBUDDY>"）必须在合成前抹除；叠加层也禁止写"AI 生成"角标。抹除方法见 `references/troubleshooting.md`。
10. **所有视频右上角必须加 Logo（用户 2026-12-16 定为默认）**：默认字样「理科Rap社」，每条视频单独存自己的配置里（口播＝`segments.json` 的 `meta.brand`；Rap＝`assets/shots.json` 的 `logo` 字段）。用户要换字样时，只改那一条视频的这一个字段即可，不要全局改脚本。生成时读该字段渲染右上角；留空则不加。

## 环境与约定
- `$PY` = 已安装 `edge-tts` 的 Python 解释器。WorkBuddy 环境中为自带解释器（`%USERPROFILE%/.workbuddy/binaries/python/envs/default/Scripts/python.exe`；系统默认 python 通常没装 edge-tts）；其他环境用装了 `edge-tts` 的 `python` 即可。
- `$SD` = 本 skill 目录下的 `scripts/`（= 本 SKILL.md 所在目录 + `/scripts`）。
- 所有脚本用 `--project <项目 video 目录>` 指定工程，或先 `cd` 到该目录后用 `--project .`。
- 首次使用 / 换机器：先跑 `"$PY" "$SD/check_env.py"`；若 `ENV_NOT_READY`，用用户能懂的语言告知缺什么、有什么替代。

## 流程总览（6 个阶段）

| 阶段 | 你做什么 | 用户做什么 | 耗时 |
|---|---|---|---|
| 0 收集参数 | 一次 AskUserQuestion 问清缺失参数 | 点选 | 1 分钟 |
| 1 写稿 + 审校 | 写口播稿 → 展示 → **等通过** | 审校改稿（唯一硬等待） | 用户决定 |
| 2 配音 + 时间轴 | 建工程 → 写 segments → 配音 → 时间轴 → 时长核对 | 无 | 约 3 分钟 |
| 3 画面 | 渲染帧 → 自检 1–2 帧 | 无 | 约 1 分钟 |
| 4 合成 | 烧字幕 + 响度标准化 + 输出 mp4 | 无 | 1–2 分钟 |
| 5 质检 + 交付 | check_delivery → present_files → 交付话术 | 看成片、提意见 | 1 分钟 |

## 阶段 0：收集参数（交互要点）

用户只给题目时，用**一次** AskUserQuestion 问 4 题（已给出的跳过）：

| 问题 header | 选项（第一项推荐） |
|---|---|
| 内容来源 | ① 我给你题目，你来写稿（推荐） ② 我直接给脚本/文案 ③ 我给 PPT/文章，你先提炼 |
| 时长 | ① 约 2 分钟（推荐） ② 1 分钟以内 ③ 3–5 分钟 ④（用户可自由输入） |
| 画幅 | ① 横屏 16:9（推荐：公众号/B站/电脑端） ② 竖屏 9:16（视频号/抖音/小红书） ③ 两版都要 |
| 风格 | ① 深色质感（历史/深度/个人品牌） ② 科技蓝（AI/技术/趋势） ③ 极简白（知识/课程/观点） ④ 暖色卡片（成长/故事/陪伴） |

- 风格推荐按题材自动给：历史人文→深色质感；AI/科技→科技蓝；课程知识→极简白；成长陪伴→暖色卡片。
- 音色与语速**默认**：云健 `zh-CN-YunjianNeural` + `+10%`。仅当用户主动提到"声音/音色/语速/男声/女声"时才问，见「音色与语速」节。
- 右上角 Logo **默认**「理科Rap社」，每条视频单独存（`meta.brand` / Rap 的 `shots.json.logo`），不需逐条问；用户说"换 Logo / 改字样"时，只改对应视频的那一个字段再重渲。
- 用户说"你定 / 随便 / 按推荐"：直接用推荐值，回复里一句话列明（"已按推荐配置：横屏 16:9 + 深色质感 + 云健男声 + 约 2 分钟"）。
- 用户给 PPT：先解包提文字（PPTX 即 zip，解 `ppt/slides/slideN.xml`），逐页转要点、不逐字念；本机无 PowerPoint，无法原样截图，写稿前要告知"画面会重新排版，不是页面 1:1 复刻"。
- 用户给现成脚本：直接进入阶段 1 的"审校呈现"（把用户稿分段整理成稿交其确认，或直接问是否照稿执行）。

## 阶段 1：写口播稿 + 审校卡点

### 写稿规则（直接决定是否返工）
- 总字数 ≈ 目标秒数 × 4.2（+10% 语速约 250 字/分）。120 秒 ≈ 500–520 字；中文与数字都算 1 字。
- 口播化：短句，单句 ≤ 25 字；书面词改口语（"却"→"但"、"其"→"他的"）；少用分号长句。
- 数字直接写阿拉伯数字（"公元前180年""210年""54年"），TTS 会读对。
- **防连读（重点坑）**：人名/专名与相邻动词、名词直接相连时，在中间加逗号。
  - 反例："周勃、陈平平定诸吕之乱" → TTS 把"陈平"拆成"陈/平平"，连读成"陈平平定"。
  - 正解："周勃、陈平，平定诸吕之乱"。
  - 同类风险：两字人名 + 两字动词（"张良劝说""韩信率军""卫青出击"）、易混词（"西安安全"）。
  - 成稿后跑 `check_boundary.py --all --expect "人名1,人名2,..."` 抽查（见阶段 2）。
- 段落 = 镜头：每段 40–120 字（约 12–25 秒），开场与结尾各 1 段；id 从 1 连续递增。

### 每段的 6 个字段（写入 segments.json）
| 字段 | 含义 | 建议长度 | 上限 |
|---|---|---|---|
| label | 小标签（如 ① 开国 / 开场） | ≤ 6 字 | 8 |
| title | 主标题 | ≤ 8 字 | 12（再长自动缩字号） |
| subtitle | 副标题 | ≤ 14 字 | 20 |
| bullet | 一条要点 | ≤ 18 字 | 26 |
| accent | 底部数字/亮点 | ≤ 14 字 | 22 |
| text | 该段口播台词 | 40–120 字 | — |

### 审校呈现模板（照此输出）
```
## 口播稿（约 XXX 字 / X 分 XX 秒）

**开场（约 12 秒）**
> 台词……

**① 小节名（约 20 秒）**
> 台词……

**请审校三件事：**
1. 事实/史实是否有出入
2. 有没有别扭、不像"说给用户听"的句子
3. 详略：哪段想多讲、哪段想删

直接回"通过"即可开做；要改的地方直接指出。
```
- 用户给修改稿：**以用户稿为准**，一句话复述采纳要点，无需再确认，直接定稿。
- 用户说"通过 / 没问题 / 确认"：进入阶段 2。
- 用户说"先改 XX"：改完重新输出完整稿（标"第 N 版"）再等通过。

### 定稿落盘
1. 写 `output/<YYYYMMDD>-<主题>/<YYYYMMDD>-<主题>-口播稿定稿.md`：每段小节（标题 + 预估时长 + 台词），文末可附「修订记录」表（原稿 / 修订后 / 原因）。
2. 按阶段 2 写 `segments.json`。

## 阶段 2：配音 + 时间轴

```bash
# 2.1 建工程骨架（目录 + segments.json 的 meta + assets 子目录）
"$PY" "$SD/new_project.py" --title "<主题>" --out "<workspace>/output" \
  --aspect 16:9 --style dark --voice zh-CN-YunjianNeural --rate +10% \
  --brand "<页眉品牌字>" --footer "<页脚文字>"
# 2.2 把每段 6 字段写入 <输出>/<日期>-<主题>/video/segments.json 的 segments 数组
# 2.3 逐段配音（mp3 + vtt）
"$PY" "$SD/gen_audio.py" --project .
# 2.4 拼接音频 + 合并字幕 + 全局时间轴
"$PY" "$SD/build_audio_timeline.py" --project .
```
- 2.4 打印每段起止与总时长。**语音时长是唯一锚点**（画面切点由它决定，不是稿件估算）。
- 总时长偏离目标 > 15%：AskUserQuestion 问用户 ① 按目标增删文案（推荐） ② 接受当前时长。选 ① 回阶段 1；选 ② 继续。
- 可选预检：`"$PY" "$SD/check_boundary.py" --project . --all --expect "可疑人名1,人名2"` → 有 FAIL 按防连读规则加逗号 → `gen_audio.py --project . <seg_id>` 单段重配 → 重跑 2.4。

## 阶段 3：画面渲染

```bash
"$PY" "$SD/gen_frames.py" --project .
```
- 产出 `assets/frames/shotNN.png`。**自检**：ViewImage 看第 1 帧和标题最长的一帧，确认无文字溢出、无占位符残留（`grep "__" assets/html/shot01.html` 应为 0）、风格符合预期。
- 改画面文字：只改 segments.json 的 label/title/subtitle/bullet/accent → `gen_frames.py --project . [id...]` → 重新 `compose_video.py`。

## 阶段 4：合成

```bash
"$PY" "$SD/compose_video.py" --project .
```
自动完成：逐段缓慢推近运镜 → 拼接 → 字幕转 ASS（自动折行）→ 烧录字幕 → 自动测量响度并标准化到 `meta.loudness`（默认 -16 LUFS，峰值 ≤ -1.5 dBTP）→ 输出 `<输出>/<日期>-<主题>/<日期>-<主题>-口播视频.mp4`。约 1–3 分钟。

## 阶段 5：质检 + 交付

```bash
"$PY" "$SD/check_delivery.py" --project . --shots <t1>,<t2>   # 取成片约 1/4 与 3/4 处
```
- 必须 `QA_PASS`；ViewImage 看 `assets/frames/qa_<t>s.png`，确认字幕已烧录、位置合适、未溢出。
- present_files 交付：成片 mp4 第一，定稿 md 第二。
- 交付消息模板（照此结构，≤ 30 行）：
```
## 成片信息
| 项目 | 结果 |
|---|---|
| 时长 | X 分 XX 秒 |
| 规格 | 1920×1080 横屏 / 25fps / H.264+AAC / X MB |
| 风格 | 深色质感 |
| 配音 | 云健，+10%（约 250 字/分） |
| 字幕 | 逐句烧录、自动折行 |
| 响度 | -16.x LUFS（平台主流区间） |
**实际耗时约 N 分钟。**

## 请重点看这 5 项
① 配音 ② 画面 ③ 字幕 ④ 节奏 ⑤ 内容 —— 任一项不满意直接说、指出具体位置即可（只改那一处，不用重来）

## 下一步可选
① 竖屏版 ② 换风格 ③ 下一个题目 ④ 微调某处
```

## 阶段 6：返修指引（用户反馈后按情况处理）

| 用户反馈 | 处理 | 耗时 |
|---|---|---|
| 某句读错 / 连读 | 改 segments.json 该段 text（加逗号断句）→ `gen_audio.py --project . <id>` → `build_audio_timeline.py` → `compose_video.py` | 约 2 分钟 |
| 换音色 / 换语速 | 改 meta.voice / meta.rate（可先 `voice_audition.py` 试听）→ 全量 `gen_audio` → `build_audio_timeline` → `compose_video`（画面不用重渲） | 约 4 分钟 |
| 换风格 / 换画幅 | 改 meta.style / meta.aspect → `gen_frames.py` → `compose_video.py`（9:16 时字幕字号与折行自动适配） | 约 3 分钟 |
| 改画面文字 | 改 segments.json 对应字段 → `gen_frames.py --project . <id>` → `compose_video.py` | 约 2 分钟 |
| 文案增删 | 改 segments.json（保持 id 从 1 连续）→ `gen_audio.py --project . <id...>` → `build_audio_timeline.py` → `compose_video.py` | 约 3 分钟 |

- 任何文案变化都会改变该段时长与后续所有段起点：**一律重跑 `build_audio_timeline.py` 重算，不手改时间**。
- 用户说"不对 / 重来"但说不清哪里：用 AskUserQuestion 给选项定位（配音 / 画面 / 字幕 / 节奏 / 内容）。
- 改完任何东西都要重跑 `check_delivery.py`，再交付。

## 音色与语速

| 音色 id | 名称 | 特点 | 适合 |
|---|---|---|---|
| zh-CN-YunjianNeural | 云健（默认） | 沉稳解说腔 | 历史、观点、深度、个人品牌 |
| zh-CN-YunyangNeural | 云扬 | 新闻播音腔，语速天然偏快 | 资讯、科普 |
| zh-CN-YunxiNeural | 云希 | 年轻柔和 | 年轻向、职场 |
| zh-CN-XiaoxiaoNeural | 晓晓 | 温暖女声 | 成长、情感、陪伴 |
| zh-CN-XiaoyiNeural | 晓伊 | 活泼女声 | 轻松科普 |

- 语速：`+10%` 推荐（约 250 字/分）；`+0%` 更从容但总时长约 +10%。
- 用户要试听：`"$PY" "$SD/voice_audition.py" --project .` → 5 条样本到 `assets/voice_test/`（含一条 +0% 对照），present_files 让用户听并选；选后改 meta 重跑（阶段 6 第 2 行）。
- 用户想要 Rap / 唱歌 / 背景音乐：本 skill 主线只做旁白口播，直接说明不支持，不要假装能做。若确需 Rap 视频（用户 2026-12-16 有成功先例），走独立流程：**Mureka 网页自动生成歌曲（见 `references/mureka-web-music.md`）** → 词级转写定位人声 → 按铁律 8 去前奏与空白、紧凑拼接 → AI 背景图并按铁律 9 去水印 → 镜头/字幕按新时间轴重排 → ffmpeg 合成。

## 画幅与风格

- 画幅：`16:9`（1920×1080）或 `9:16`（1080×1920）。同主题两版：复制项目目录 → 改 meta.aspect → `gen_frames.py` + `compose_video.py`（音频与时间轴可直接复制复用）。
- 风格 key：`dark` 深色质感 / `techblue` 科技蓝 / `minimal` 极简白 / `warm` 暖色卡片。
- meta 其他项：`brand`（右上角 Logo 字样，默认「理科Rap社」；每条视频单独存，换字样只改此项后重渲画面）、`footer`（左下页脚字；9:16 不显示页脚，仅右上页码）、`gap`（段间停顿秒，默认 0.35）、`loudness`（目标响度，默认 -16）。
- Rap 视频的 Logo 不在 meta，改 `assets/shots.json` 的 `logo` 字段（`make_overlays.py` 读取渲染；默认「理科Rap社」，留空则不加）。

## 排错速查（详细原理见 references/troubleshooting.md）

| 现象 | 原因 / 处置 |
|---|---|
| edge_tts 导入失败 / 找不到包 | 没用 `$PY` 解释器；所有命令统一 `$PY` |
| 画面错位 / 挤压 / 占位符没替换 | `grep "__" assets/html/shot01.html` 应为 0；检查 gen_frames.py |
| 字幕没出现 | 不要走 ffmpeg force_style；确认 `subs.ass` 存在、时间戳 `0:00:00.10` 格式、UTF-8 无 BOM |
| 字幕超长被裁 | `make_ass.py` 折行宽度（16:9→24 字，9:16→15 字） |
| 音画差 1–3 秒 | 视频片段时长须 = 下一段 start − 本段 start（含段间停顿） |
| 声音偏小 / 忽大忽小 | 必须经 `compose_video.py` 响度标准化，不要手调 |
| concat 报 No such file | concat 列表相对路径基于 cwd（项目目录）：`assets/segments_video/segNN.mp4` |

## 参考文档（按需读取）
- `references/troubleshooting.md`：各踩坑根因、原理、修复方式（字幕、拼接、响度、词级停顿、edge-tts API）。
- `references/schema-and-commands.md`：`segments.json` 全字段、脚本参数速查、交付物目录结构。
- `references/mureka-web-music.md`：**歌曲/Rap 音乐生成默认平台**——Mureka 网页自动化的完整操作流程、计费、下载路径、风格提示词模板。凡要生成音乐先读此文档。
