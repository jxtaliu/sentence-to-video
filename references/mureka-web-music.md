# Mureka 网页自动生成音乐（用户默认平台，2026-12-16 起）

## 默认规则
- 所有音乐 / 歌曲生成（含 Rap）**默认走 Mureka 国内站 `https://www.mureka.cn`**，不再用 Flova 的 Suno 5。
- 原因：用户已是 Mureka **Pro 会员**，订阅制额度充足、付费档商用授权清晰、中文说唱质量好；Flova Suno 5 按积分扣费（每版 5 积分）且余额有限。
- 生成方式：**浏览器自动化操作 Mureka 网页**（非 API）。用户已登录，通常无需其再操作；仅在登录态失效时请用户在浏览器里完成登录。

## 环境
- 用 `mcp__browser__*` 工具族（WorkBuddy Browser Use skill）。
- 优先复用用户浏览器已有的登录态：先 `browsers_list` → 找用户的 Edge（extension，profile Default）→ `user_open_tabs` 找标题含 Mureka 的标签 → `tabs_claim` 接管。若没有则 `tabs_new` 打开 `https://www.mureka.cn/create` 并请用户登录。
- 创作页：`https://www.mureka.cn/create`（左侧表单 + 右侧「我的工作区」）。

## 端到端流程（2026-12-16 实测通过）
1. **接管标签页**：`tabs_claim(browser_id, tab_id)`（首次可能超时，重试一次）。
2. **读表单**：`dom_cua_get_visible_dom`。每次输入后 DOM 会重建、`node_id` 会变，**重新读取再用**。
3. **填歌词**：点 placeholder「在此输入歌词」的 textarea → `dom_cua_type`。带段落标记 `[Verse]` `[Chorus]` 效果更好；中文说唱建议每段 4–8 行短句、押韵。
4. **填风格**：点 placeholder「输入风格、情绪、乐器等来控制生成的音乐」的 textarea → 输入英文风格提示词（见下方模板）。
5. **填歌名**：点 aria-label「歌名」的 input → 输入歌名。
6. **确认纯音乐开关为关**（要人声时）：aria-label「纯音乐」的 switch，默认关即可，不要误开。
7. **点「创作」**：填完歌词后按钮从 disabled 变可用。点击后工作区顶部出现任务转圈。
8. **等待**：约 60–90 秒生成完成（V9.5）。用 `sleep 40` 分段等待 + `tab_screenshot` 查看，顶部任务从转圈变为带封面的成品即完成。
9. **下载**：目标歌曲行的「more」按钮（aria-label「more」）→ 弹出菜单点「下载」（DOM 里常无独立 node_id，用 `cua_click` 坐标点）→ 子菜单选 **MP3**。
10. **取文件**：见下方「下载路径」。

## 关键事实（实测）
- **计费**：Pro 档创作一次（默认出 **2 版**）扣 **60 金币**。订阅制仍按次扣金币，非无限。实测余额 4480 → 4420。
- **一次出 2 版**：符合用户「先出 1–2 版」成本策略，无需额外操作；不够好再重新创作或 Remix。
- **下载路径**：Edge 下载目录是 **`D:\Download\Edge`**（来自 Edge `Preferences` 的 `download.default_directory`，**不是**默认的 `C:\Users\ThinkPad\Downloads`）。文件名＝歌名。
- **档位权益**：Pro 可下 MP3；WAV / 分轨 / MIDI / 工程文件 / 权属证明是 **Premier 专属**（菜单里带 Premier 标）。做视频 MP3 够用。
- **模型**：创作页右上角下拉选模型，默认 V9.5（最新最好）。
- **验证产物**：`D:\Download\Edge\欧姆定律Rap测试.mp3`（61.4s / 268kbps / ID3 正常）。

## 风格提示词模板（风格框内容）
- 中文说唱（理科 Rap 场景）：
  `Mandarin Chinese Rap, upbeat tempo, catchy melody, clear enunciation, electronic beat, bright and cheerful, male vocal`
- 需要更硬核：`Chinese hip hop, boom bap beat, aggressive flow, clear male vocal`
- 需要抒情：`Mandarin pop ballad, emotional female vocal, piano, slow tempo`
- 提示词用英文效果好；风格词放在文本里即可，不必选「模板」。

## 验证下载的文件
```bash
ffprobe -v error -show_entries format=duration,size,bit_rate -of default=nw=1 "D:/Download/Edge/<歌名>.mp3"
```
确认有 duration、size 合理、ID3 头正常（`xxd -l 16` 应以 `4944 3303` = ID3 开头）。

## 生成后的衔接（做视频时）
拿到 MP3 后按 SKILL 铁律 8 处理：词级转写定位真实人声边界 → 裁前奏与纯音乐间奏 → 紧凑拼接 → 按新时间轴重排镜头与字幕 → `silencedetect` 验证无空白。详见 `troubleshooting.md` 第 8/9 节。

## 收尾
- 用 `tabs_finalize(browser_id, keep=[{tab_id, status:"handoff"}])` 保留 Mureka 标签页，方便下次复用登录态。
- **不要**关闭用户原有标签页。
