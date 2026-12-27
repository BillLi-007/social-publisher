# social-publisher

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](./LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](./pyproject.toml)

**多平台全媒体声明式创作与持久化自动发布 CLI 工程**——当前已原生支持 **小红书（`xhs`）** 与 **抖音（`douyin`）** 的**图文卡片 + 竖屏动画短视频**发布，内置热门话题自动联想拾取与防限流预检，并通过插件化平台注册表预留扩展，可零侵入接入 B站、微信视频号、快手、公众号等更多平台。

- **声明式驱动（Spec-as-Code）**：只需编写 1 份 `spec.json`（或通过 `init-spec` 导入 TrendRadar 热榜、`import-cards` 打包 `baoyu-*` 图集目录），即可产出多种视觉主题（含 `swiss_editorial` 瑞士网格杂志风、`glass_aurora` 极光玻璃、`cyber_tech` 暗黑赛博、`manga_ink` 漫画墨线、`whiteboard_sketch` 白板手绘等）的静态图文、DOM 溢出自动质检、视频原生字幕金句长图（`subtitle_quote`）、ECharts 统计图表、22fps 类 PPT 动图（WebP），以及基于 Remotion 的 3:4 / 9:16 / 16:9 播报/插画/MG 动画/**2.5D 分层动态漫**/**2D 角色自动对口型动画**/**火柴人白板一笔画科普**/**AI 视频片段合成**（MP4），配套词级高亮动态字幕、12 种零版权动作 SFX、口播静音自动剪辑（`trim-silence`）与 Contact Sheet 质检拼图。
- **一稿多发**：通过 `--platform xhs|douyin|all` 一条命令自动适配各平台画幅（3:4 / 9:16）、字数口径校验、热门话题官方联想点选与独立浏览器登录态分发。

## 工程架构

```text
social-publisher/
├── pub.py / social-pub.cmd               # 统一免安装入口与 Windows 命令包装
├── AGENTS.md                             # 工程级 AI Agent 自动工作规约
├── docs/
│   ├── copywriting-guide.md              # 多平台防限流文案与口径指南
│   ├── spec-schema.md                    # 图文/图表/插画/动图 + 视频 spec.json 完整规范
│   └── platform-extension.md             # 接入新平台（B站/视频号/快手等）扩展开发指南
├── examples/                             # 完整可运行示例（图文/ECharts+动图/类PPT/插画+MG/2.5D动态漫/2D对口型/AI视频片段合成）
├── posts/                                # 实战创作案例与声明式 spec.json 沉淀目录
├── video-studio/                         # Remotion 竖屏动画工作室（PPT/插画/MG/2.5D动态漫/2D对口型/AI视频合成 + 3:4 & 9:16 + BGM）
└── src/social_publisher/
    ├── cli.py                            # 多平台统一 CLI（含 init-spec / import-cards / trim-silence / quote-card）
    ├── compliance.py                     # 分层合规引擎 + AI 声明校验 + 发布频控 + 去 AI 腔表达质量扫描
    ├── linter.py                         # 按平台规则自动分流预检（xhs/douyin/...）
    ├── topics.py                         # 公共热门话题解析与平台官方联想拾取引擎
    ├── renderer.py                       # 3:4 全媒体卡片引擎（静图/瑞士杂志风/DOM溢出质检/ECharts/插画/动图）
    ├── quote_card.py                     # 视频原生字幕金句长图引擎（精准抽帧 + 原生像素拼接）
    ├── silence_trimmer.py                # 音视频静音气口自动剪辑（auto-editor 优先 + 内置 FFmpeg 回退）
    ├── spec_scaffold.py                  # TrendRadar 热榜导入与 baoyu-* 外部图集打包脚手架
    ├── audio_pipeline.py                 # 4 种音频模式 + Edge-TTS 词级时间轴 + 多角色分音色拼接 + 30fps 口型包络
    ├── sfx_library.py                    # 12 种零版权程序化短视频 SFX 音效合成与动作点位触发解析
    ├── video_gen.py                      # 可插拔 AI 视频生成适配器（Gemini / HTTP 网关 / 本地命令）与流探测
    ├── video_presets.py                  # 8 套 AI 视频风格预设（Character DNA 角色防漂移锁定 + 负向约束）
    ├── video_qa.py                       # 关键帧秒审拼图、20s 样片裁剪、Contact Sheet、BS.1770-4 响度母带与 qa-video 离线质检
    ├── browser_common.py                 # 多平台共享持久化 Chrome/CDP/验证码安全检测基建
    └── platforms/                        # 插件化平台适配器目录
        ├── __init__.py                   # 平台注册表（register_platform / resolve_platforms）
        ├── base.py                       # PlatformPublisher 抽象基类与统一 DTO
        ├── xhs.py                        # 小红书适配器（~/.social-publisher/xhs-profile）
        └── douyin.py                     # 抖音适配器（~/.social-publisher/douyin-profile，图文+视频）
```

## 快速开始

### 1. 环境准备

- **Python 3.10+**
- **Node.js 18+**（仅视频模式 `mode: "video"` 需要，用于驱动 `video-studio/` 下的 Remotion 渲染）
- **Chrome / Chromium**（用于 Playwright 渲染与持久化浏览器发布）

```bash
# 克隆仓库
git clone https://github.com/BillLi-007/social-publisher.git
cd social-publisher

# 安装 Python 包（注册全局命令 social-pub）
pip install -e .

# 安装 Playwright 浏览器内核（若未安装系统 Chrome）
playwright install chromium

# 如需使用视频渲染模式，安装 Remotion 依赖
cd video-studio && npm install && cd ..
```

> 也可免安装直接运行 `python pub.py <subcommand>`（Windows 下可使用项目根目录的 `social-pub.cmd`）。

### 2. 查看已接入平台与管理独立登录态

```bash
# 列出所有已注册平台、画幅、字数上限与独立 Chrome Profile
social-pub platforms

# 按平台扫码持久化登录（各平台 Profile 独立隔离于 ~/.social-publisher/，扫码一次长期免重登）
social-pub login --platform xhs
social-pub login --platform douyin

# 一次性检查双平台登录态
social-pub check-auth --platform all
```

### 3. 一稿多发声明式流水线

```bash
# 仅渲染并按双平台口径预检（不启动发布浏览器）
social-pub run examples/ai-2025-timeline.spec.json --platform all --action render-only --out-dir outputs/demo

# 发小红书（默认 preview，核验无误后可改为 draft 或 publish）
social-pub run examples/ai-2025-timeline.spec.json --platform xhs --action preview --out-dir outputs/demo --no-render

# 发抖音（图文自动转兼容格式；视频自动选用 9:16 竖屏 XhsDeck916）
social-pub run examples/ai-2025-ppt-video.spec.json --platform douyin --action preview --out-dir outputs/demo

# 一键双发小红书 + 抖音
social-pub run posts/2026-12-26-ai-2026-timeline.spec.json --platform all --action preview --out-dir outputs/ai-2026
```

### 4. 视频 4 种音频模式按需切换

- `full`：AI 中文口播（`edge-tts`）+ 自动对齐每页时长 + BGM 自动闪避 + 字幕条
- `voiceover`：仅 AI 口播（无 BGM，方便发布后叠加平台官方热歌）
- `bgm`：仅内置/自定义 BGM（内置 `tech-pulse.mp3` / `lofi-chill.mp3`）
- `silent`：纯静音画面（完全使用平台官方音乐库）

```bash
# 抖音 9:16 仅口播版（方便在抖音叠官方热歌）
social-pub run examples/ai-2025-ppt-video.spec.json --platform douyin --audio-mode voiceover --action preview

# 火柴人白板一笔画 20 秒样片预演 + 自动生成 Contact Sheet 抽帧质检图
social-pub render-video examples/stickman-whiteboard-demo.spec.json --out outputs/stickman-demo.mp4 --preview-sec 20 --contact-sheet

# 查看所有内置主题、SFX 音效、AI 视频风格预设、字幕风格、火柴人姿态与静音裁剪后端状态
social-pub assets

# 从 TrendRadar 导出的热榜 JSON/Markdown 一键生成瑞士杂志风 spec.json 草案
social-pub init-spec --from-trend trends.json --theme swiss_editorial --out posts/today-trends.spec.json

# 将 baoyu-xhs-images 等外部生成的图片目录一键打包为可发布 spec.json
social-pub import-cards outputs/baoyu-cards --title "AI 工作流实测复盘" --out posts/baoyu-pack.spec.json

# 自动剪掉口播视频/音频中的空白静音段（优先 auto-editor，未装自动回退内置 FFmpeg）
social-pub trim-silence raw_talk.mp4 --out clean_talk.mp4

# 从视频与 SRT 字幕精确抽帧拼接电影感原生字幕金句长图（保留原视频字幕像素，不做 OCR 重绘）
social-pub quote-card interview.mp4 --srt interview.srt --lines 12,13,14 --title "访谈金句" --out quote.png

# 关键帧秒级预审（跳过全片编码，直出每镜黄金帧审核大图）+ 模板参数覆写
social-pub render-video examples/stickman-whiteboard-demo.spec.json --stills --set audio.bpm=120

# 成片交付离线 QA 质检 + BS.1770-4 短视频标准响度母带归一（-14 LUFS / -1.5 dBTP）
social-pub qa-video outputs/demo.mp4 --normalize-loudness --out outputs/demo_mastered.mp4
```

### 5. 在 `spec.json` 中为不同平台微调差异与话题标签

```json
{
  "title": "建议收藏！2025中外AI大事件盘点",
  "tags": ["人工智能", "AI大事件", "科技趋势", "效率工具"],
  "platforms": {
    "douyin": {
      "title": "30秒看懂2025中外AI大事件！国产开源与编程Agent爆发",
      "tags": ["人工智能", "AI科技", "前沿科技"],
      "audio_mode": "voiceover",
      "composition": "XhsDeck916"
    }
  }
}
```

## 开源协议与免责声明

- 本项目基于 [Apache License 2.0](./LICENSE) 开源。
- 本工具仅面向创作者本人的内容排版渲染与辅助发布，浏览器登录态仅保存在本机用户目录 `~/.social-publisher/`，不上传任何账号凭证。使用时请严格遵守小红书、抖音等各目标平台的社区规范与服务条款，切勿用于批量刷量、垃圾营销或任何违规用途。
