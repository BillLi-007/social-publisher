# 声明式笔记规范（spec.json Schema）

AI 只需检索核验事实并产出 1 份 `spec.json`，交给 `social-pub run spec.json` 自动渲染、预检与发布，无需手写任何 HTML/CSS 或自动化代码。

## 顶层结构

```json
{
  "title": "建议收藏！2025中外AI大事件盘点",
  "content": "正文内容（支持 \\n 换行，建议 750~900 UTF-16 字符）",
  "tags": ["人工智能", "大模型", "AIAgent", "AI编程", "DeepSeek", "科技前沿"],
  "ai_disclosure": "ai_assisted",
  "theme": "editorial_light",
  "platforms": {
    "douyin": {
      "tags": ["人工智能", "大模型", "AIAgent", "科技改变生活"],
      "ai_disclosure": "ai_assisted"
    }
  },
  "cards": [ ... ]
}
```

- `title`：必填，≤ 20 字（小红书口径）；抖音可在 `platforms.douyin.title` 覆盖（≤ 30 字）。
- `content` 或 `content_file`：二选一必填，含标签总长 ≤ 1000 UTF-16（小红书推荐 ≤ 920，抖音推荐 ≤ 800）。
- `tags`（推荐必填）：内容相关热门话题词数组（可不带 `#`），支持在 `platforms.<name>.tags` 按平台定制（**小红书建议 4–8 个，抖音建议 3–5 个高热垂类词**）。发布器会自动剥离正文末尾重复 `#话题` 并逐个键入 `#` 触发平台官方联想弹窗，按「相关性 + 播放/浏览热度」自动点选官方热门蓝标话题。
- `ai_disclosure`（合规推荐）：官方 AI 合成内容自主声明级别，可选 `"none"` / `"ai_assisted"` / `"ai_generated"`（支持在 `platforms.<name>.ai_disclosure` 覆盖）。设为 `ai_assisted` 或 `ai_generated` 时，发布器将自动勾选小红书「内容类型声明 → 笔记含AI合成内容」或抖音「自主声明 → 内容由AI生成」；若页面控件未定位成功且处于直发模式，发布器将强制阻止裸发并转交人工勾选。
- **合规预检与直发门禁**：`social-pub lint` / `run` 会同时扫描标题、正文、全部 `cards[]` 图卡文字、`slides[]` 分镜与 `narration` 口播稿以及媒体规格与本地发布频控（外链、自曝 AI 自动发布/托管、私域导流、翻墙等硬红线直接阻断）；`--action publish` 默认受合规门禁保护，需显式追加 `--confirm-direct-publish` 才允许程序直接点击发布，日常强烈推荐 `--action draft` 或 `--action preview` 人机协同终审。
- `theme`：可选，支持 `editorial_light`（默认浅灰蓝网格）、`warm_paper`（米白暖杂志）、`mint_tech`（清新青绿科技）、`cyber_tech`（暗黑赛博科技风）、`glass_aurora`（浅色极光玻璃风）、`swiss_editorial`（瑞士网格杂志编辑风：纸感底色 + 朱红点缀 + 利落印刷边框，专攻小红书 3:4 组图）。
- **DOM 布局溢出自检**：`render` / `run` 渲染每张 HTML 卡片时自动执行 Playwright DOM 溢出/边界裁切/文本截断检测并在 JSON 结果输出 `layout_validation`；追加 `--strict-layout` 可在发现溢出错误时直接阻断输出。
- **视频原生字幕金句长图（`type: "subtitle_quote"`）**：可在 `cards[]` 中声明 `{ "type": "subtitle_quote", "video": "demo.mp4", "timestamps": [12.4, 15.8, 19.2], "subtitle_band_ratio": 0.16, "title": "访谈金句", "footer": "出处说明" }`（亦支持 `"subtitle_file": "demo.srt"` 搭配 `"keywords"` 或 `"line_indices"`），直接从原片精确抽帧拼接原生字幕像素。
- **口播静音自动剪辑（`trimSilence`）**：在 `video_clip` 分镜或 `clips[]` 子项中可配置 `"trimSilence": true` 或对象 `{ "thresholdDb": -35, "minSilenceSec": 0.45, "marginSec": 0.12, "backend": "auto" }`，优先调用本机 `auto-editor`，未安装时自动回退内置 FFmpeg 静音裁剪。
- **BeatGrid 音画节拍网格与 BS.1770-4 响度母带**：在视频 `audio` 配置中可选 `"bpm": 120`、` "beatDivision": 2`（将镜长与 SFX 触发点吸附到最近拍点/半拍），以及 `"normalizeLoudness": true`、`"loudnessTargetLufs": -14.0`、`"loudnessTruePeak": -1.5`（亦可通过 CLI `--normalize-loudness` 或 `social-pub qa-video` 执行交付前响度归一与黑帧/静音/同步 QA）。
- **模板参数化批量覆写（`--set` / `--params-json`）**：`run` / `render` / `render-video` / `lint` 均支持不改原模板文件直接覆写任意点路径字段（如 `--set theme=swiss_editorial --set title="新标题" --set audio.bpm=120`），视频支持 `--stills` 秒级直出关键帧审核拼图。
- `cards`：有序页面数组（1~18 页），自动生成 `01 / NN` 页码。也支持 `images` 字段直接引用现成图片列表。

---

## 内置 5 套卡片模板（`card.type`）

### 1. `cover` — 杂志大字封面

```json
{
  "type": "cover",
  "filename": "01-cover.png",
  "pill": "2025 ANNUAL AI TIMELINE",
  "kicker": "主流大厂精选 · 模型 / 编程 Agent / 市场占有率",
  "title_line1": "2025 中外 AI",
  "title_line2": "年度大事件全盘点",
  "subtitle": "第一行副标题\n第二行副标题",
  "chips": ["OpenAI · Anthropic · Google", "DeepSeek · 阿里 · 字节 · 腾讯"],
  "grid": [
    { "label": "Q1", "badge": "1–3 月", "theme": "开源破局", "lines": ["要点1", "要点2", "要点3"] }
  ],
  "footer_left": "7 页干货 · 含速查表与市占率",
  "footer_right": "右滑看完整内容 →"
}
```

### 2. `timeline` — 阶段/月度时间轴（每页建议 3 组）

```json
{
  "type": "timeline",
  "filename": "02-q1.png",
  "accent": "red",
  "badge": "Q1",
  "heading": "2025 年 1–3 月",
  "subtitle": "开年核爆：开源推理破局",
  "sections": [
    {
      "code": "01",
      "label": "1 月",
      "subtitle": "月度小标题",
      "items": [
        { "tone": "cn", "badge": "国内", "title": "DeepSeek", "category": "模型", "date": "1.20", "desc": "一句话核心看点" }
      ]
    }
  ],
  "footer_left": "本季主线总结（控制在 28 字内保证单行）",
  "footer_right": "右滑看下一季 →"
}
```

`accent` 可选：`red` / `blue` / `purple` / `green` / `indigo` / `teal` / `orange`。
`tone` 可选：`cn`（红）/ `intl`（蓝）/ `green` / `purple` / `neutral`。

### 3. `matrix` — 双栏对比矩阵（工具/竞品/阵营速查表）

```json
{
  "type": "matrix",
  "filename": "06-agents.png",
  "badge": "BONUS",
  "heading": "2025 中外大厂 Agent 全景速查",
  "subtitle": "一图看懂对标 Claude Code / Codex 的编程与通用智能体",
  "columns": [
    {
      "tone": "intl",
      "title": "海外主流阵营",
      "subtitle": "CLI · 云端 · IDE",
      "items": [
        { "name": "Anthropic · Claude Code", "meta": "2月 / 5月GA", "desc": "一句话定位说明" }
      ]
    },
    {
      "tone": "cn",
      "title": "国内主流阵营",
      "subtitle": "CLI · IDE · 通用",
      "items": [
        { "name": "阿里 · Qwen Code / Qoder", "meta": "7月CLI / 8月IDE", "desc": "一句话定位说明" }
      ]
    }
  ],
  "footer_left": "底部单行总结",
  "footer_right": "右滑看下一页 →"
}
```

*(提示：条目 `name` 与 `meta` 已内置防折行，建议 `name ≤ 16 字符`、`meta ≤ 12 字符` 视觉最均衡。)*

### 4. `chart` — 3 KPI + 2×2 数据面板（条形图 `bars` + 分层卡 `tiers`）

```json
{
  "type": "chart",
  "filename": "07-market-share.png",
  "badge": "DATA",
  "heading": "2025 中国使用中外 AI & Agent 市占率",
  "subtitle": "基于权威机构公开口径的多维度格局统计",
  "kpis": [
    { "color": "red", "value": ">90%", "label": "国内大众首选国产", "sub": "CNNIC 2025 报告" }
  ],
  "left_panels": [
    {
      "kind": "bars",
      "title": "C 端原生 AI App 月活格局",
      "source": "QuestMobile 25.12",
      "items": [
        { "name": "1. 字节 · 豆包", "value": "2.26 亿 MAU", "percent": 100, "color": "red" }
      ],
      "note": "底部口径说明"
    }
  ],
  "right_panels": [
    {
      "kind": "tiers",
      "title": "国内用海外编程 AI/Agent 实况",
      "source": "开发者社区调研",
      "items": [
        { "name": "Cursor（AI IDE）", "tag": "25初 ~28% → 10–16%", "tone": "intl", "desc": "一句话现状描述" }
      ]
    }
  ],
  "footer_left": "来源：CNNIC · QuestMobile · 沙利文 · IDC",
  "footer_right": "点赞收藏 · 评论区聊聊"
}
```

### 5. `list` — 通用干货要点卡片（教程/避坑/拆解/合集）

```json
{
  "type": "list",
  "filename": "02-guide.png",
  "accent": "green",
  "badge": "STEP",
  "heading": "核心避坑要点",
  "subtitle": "一句话副标题",
  "items": [
    { "num": "01", "title": "要点标题", "tag": "高频踩坑", "desc": "详细说明文案" }
  ],
  "callout": "底部高亮总结框文案（可选）",
  "footer_left": "底部左侧文案",
  "footer_right": "右滑继续 →"
}
```

### 6. `echarts` — 离线 ECharts 专业统计图表（折线/柱状/饼图/雷达/桑基）

```json
{
  "type": "echarts",
  "filename": "01-echarts.png",
  "accent": "indigo",
  "badge": "ECHARTS",
  "heading": "图表主标题",
  "subtitle": "副标题说明",
  "kpis": [
    { "color": "indigo", "value": "47.6%", "label": "第一名占比" }
  ],
  "option": {
    "xAxis": { "type": "category", "data": ["A", "B", "C"], "axisLabel": { "interval": 0 } },
    "yAxis": { "type": "value" },
    "series": [{ "type": "bar", "data": [47.6, 11.5, 10.5] }]
  },
  "note": "统计口径与数据来源说明",
  "footer_left": "底部左侧文案",
  "footer_right": "右滑继续 →"
}
```

### 7. `illustration` — 插画/漫画视觉混排卡片

支持 `layout: "split"`（默认：上半部高清画框 + 下半部精排要点卡片）与 `layout: "poster"`（全幅插画背景 + 底部毛玻璃杂志卡片）：

```json
{
  "type": "illustration",
  "filename": "02-art.png",
  "layout": "split",
  "accent": "blue",
  "badge": "VISUAL",
  "heading": "页面主标题",
  "subtitle": "副标题",
  "image": "path/to/illustration.png",
  "summary": "一句核心总结",
  "points": ["要点一", "要点二"],
  "footer_left": "底部左栏",
  "footer_right": "右滑继续 →"
}
```

### 8. `animated_webp` — 类 PPT 逐项弹出动态图片（适配小红书图文通道）

输出 `720×960` 动态 WEBP，自动控制文件体积 ≤ 10MB（无需 ffmpeg）：

```json
{
  "type": "animated_webp",
  "filename": "03-motion.webp",
  "width": 720,
  "height": 960,
  "step_ms": 550,
  "hold_ms": 1600,
  "slides": [
    {
      "accent": "blue",
      "tag": "SLIDE 01",
      "title": "主标题",
      "subtitle": "副标题",
      "metric": ">60%",
      "metric_label": "核心指标说明",
      "bullets": ["要点1", "要点2", "要点3"]
    }
  ]
}
```

### 9. `wiki3d_card` / `wiki3d_webp` — Wiki3D 开源 3D 交互科普拆解卡与旋转动图

基于外置缓存 `~/.social-publisher/wiki3d`（运行 `social-pub wiki3d sync` 一键同步，收录 622 个 MIT 程序化 Three.js 3D 科普模型，默认屏蔽 CC BY-SA 4.0 受限主题 `human`），零视频模型费用直出 3:4 高清 3D 剖面图卡与动态旋转拆解图：

- `wiki3d_card`（3:4 静态拆解图卡，自动适配 `swiss_paper` / `dark_lab` 底色并通过 DOM 溢出质检）：

```json
{
  "type": "wiki3d_card",
  "badge": "3D 拆解",
  "heading": "涡扇发动机剖面总览",
  "subtitle": "为什么大涵道涡扇 80% 推力并不靠核心喷火？",
  "topic": "jet",
  "focus": "",
  "timeSec": 1.2,
  "yawOffset": -12,
  "wiki3dTheme": "swiss_paper",
  "callouts": [
    { "partId": "fan", "label": "前风扇", "sub": "推动大量外涵道冷空气" },
    { "partId": "combustor", "label": "燃烧室", "sub": "高压燃油持续燃烧做功" }
  ],
  "summary": "外涵道冷空气流量巨大，才是客机安静又省油的核心秘密。",
  "points": [
    "前风扇把进气分成外涵道冷气流与内涵道核心机两路",
    "高温燃气先驱动尾部涡轮，再经同心轴反带前风扇高速旋转"
  ],
  "footer_left": "参考口径：NASA Glenn 科普资料",
  "footer_right": "3D 模型开源自 Wiki3D (MIT)"
}
```

- `wiki3d_webp`（3:4 3D 运转/旋转动态图，自动控体 ≤ 9.5MB，适配小红书图文通道；发抖音时适配器自动提取静帧兜底）：

```json
{
  "type": "wiki3d_webp",
  "topic": "jet",
  "durationSec": 4.5,
  "fps": 16,
  "orbitDeg": 36,
  "wiki3dTheme": "dark_lab",
  "attributionText": "3D 模型开源自 Wiki3D (MIT)"
}
```

### 10. `image` — 混排已有图片

```json
{ "type": "image", "path": "path/to/existing-screenshot.png" }
```

---

## 视频模式规范（`mode: "video"`，Remotion 竖屏类 PPT / 插画绘本 / MG 科普动画 / 2.5D 分层动态漫 MP4）

当 `spec.json` 顶层包含 `"mode": "video"` 时，`social-pub run` 会自动调用项目根目录下的 `video-studio/` 渲染 1080P 30FPS MP4，并按 `--platform` 上传到小红书或抖音视频通道。

- **画幅（`video.composition`）**：`XhsDeck34`（1080×1440 竖版 3:4，小红书默认）或 `XhsDeck916`（1080×1920 全屏 9:16，抖音默认）。
- **主题（顶层 `theme`）**：支持 `editorial_light`（默认浅灰蓝网格）、`warm_paper`（米白暖杂志）、`mint_tech`（清新青绿科技）、`storybook_dark`（暗调电影绘本）、`cyber_tech`（暗黑赛博科技风）、`manga_ink`（高对比漫画墨线风）、`glass_aurora`（浅色极光玻璃风）。
- **场景转场（`slide.transition`）**：支持 `fade`（淡入淡出）、`slide_up`（上滑切入）、`zoom`（缩放切入）、`slash`（漫画斜切扫屏）、`impact`（高燃冲击砸入+震屏）、`wipe_left`（漫画横向翻页）。
- **内置 19 种扁平矢量图标（`icon` 字段，纯 SVG 离线渲染）**：`brain`、`robot`、`code`、`spark`、`bolt`、`chart`、`cloud`、`shield`、`book`、`rocket`、`layers`、`search`、`check`、`cross`、`warning`、`target`、`gear`、`user`、`message`。

### 基础类 PPT 数据分镜（`cover` / `bullets` / `bars` / `outro`）

```json
{
  "mode": "video",
  "theme": "editorial_light",
  "title": "30秒看懂2025中外AI大事件！",
  "content": "视频笔记正文...",
  "video": {
    "composition": "XhsDeck34",
    "cover": "可选自定义封面路径"
  },
  "audio": {
    "mode": "full",
    "voice": "zh-CN-XiaoxiaoNeural",
    "rate": "+8%",
    "bgm": "tech-pulse.mp3",
    "bgmVolume": 0.30,
    "bgmDuckVolume": 0.13,
    "showCaptions": true
  },
  "brand": "2025 ANNUAL AI BRIEF",
  "slides": [
    {
      "kind": "cover",
      "tag": "年度复盘",
      "icon": "spark",
      "image": "可选：全幅背景插画路径（配合 motion 运镜）",
      "motion": "zoom_in",
      "title": "主标题",
      "subtitle": "副标题",
      "accent": "#2563EB",
      "narration": "可选：AI 中文口播解说词（填写后自动合成语音并自动对齐本页画面时长）",
      "durationSec": 2.5
    },
    {
      "kind": "bullets",
      "tag": "主线 01",
      "title": "滚动数字+逐条弹簧弹出",
      "metricNumber": 90,
      "metricSuffix": "%+",
      "metricLabel": "核心指标说明",
      "bullets": ["要点1", "要点2"],
      "durationSec": 3.5
    },
    {
      "kind": "bars",
      "tag": "主线 02",
      "title": "动态增长条形图",
      "bars": [{ "name": "阿里千问", "valueLabel": "17.7%", "percent": 100, "color": "#4F46E5" }],
      "durationSec": 3.5
    }
  ]
}
```

### 方案 1：动态插画绘本分镜（`kind: "illustration"`）

支持本地 PNG/JPG/WEBP/SVG 插画路径（相对于 `spec.json` 或绝对路径，流水线会自动暂存并在渲染后清理），提供 **3 种版式（`layout`）** 与 **6 种运镜（`motion`）**：
- `layout`：`split`（默认：上画下字卡片）、`poster` / `full`（全幅沉浸插画 + 底部暗角毛玻璃故事卡）、`card`（居中装裱绘本画框）。
- `motion`：`ken_burns`（默认：推进+斜移）、`zoom_in`（缓慢推进）、`zoom_out`（缓慢拉远）、`pan_left`（左移）、`pan_right`（右移）、`float`（轻柔呼吸）、`none`（静止）。

```json
{
  "kind": "illustration",
  "layout": "split",
  "motion": "ken_burns",
  "transition": "slide_up",
  "tag": "SCENE 01 · 插画绘本",
  "image": "assets/desk-ai-collab.jpg",
  "title": "把 AI 当团队，而不是搜索框",
  "subtitle": "拆清角色与标准流程",
  "summary": "一句核心高亮金句（可选）",
  "points": ["要点一", "要点二"],
  "accent": "#4F46E5",
  "narration": "口播解说词（自动对齐时长）",
  "durationSec": 4.2
}
```

### 方案 2：扁平矢量 MG 科普动画分镜（`mg_flow` / `mg_compare` / `mg_chat` / `mg_rings`）

1. **`mg_flow` — 矢量流程图生长动画**（节点依次弹入 + SVG 动态描边连线与流动光点）：
```json
{
  "kind": "mg_flow",
  "icon": "layers",
  "title": "三步跑通自动化创作流",
  "steps": [
    { "badge": "STEP 01", "icon": "search", "color": "#2563EB", "title": "检索定稿", "desc": "核验口径并生成脚本" },
    { "badge": "STEP 02", "icon": "spark", "color": "#7C3AED", "title": "视觉合成", "desc": "渲染插画与 MG 动效" },
    { "badge": "STEP 03", "icon": "rocket", "color": "#059669", "title": "多端分发", "desc": "自动适配小红书与抖音" }
  ]
}
```

2. **`mg_compare` — 双栏 VS 对比动效**（左右滑入 + 中央旋转 VS 徽章 + 勾/叉逐条显现）：
```json
{
  "kind": "mg_compare",
  "title": "传统手工 vs 声明式流水线",
  "vsLabel": "VS",
  "left": { "title": "传统方式", "subtitle": "耗时 2~3 小时", "icon": "warning", "color": "#DC2626", "positive": false, "points": ["逐页手调关键帧"] },
  "right": { "title": "升级方案", "subtitle": "耗时 5 分钟", "icon": "check", "color": "#059669", "positive": true, "points": ["改文案即自动重对齐"] }
}
```

3. **`mg_chat` — 气泡对话 / 问答演绎动画**（左右矢量角色头像 + 对话气泡依次弹出）：
```json
{
  "kind": "mg_chat",
  "title": "高频疑问一次讲透",
  "messages": [
    { "role": "left", "sender": "创作者", "icon": "user", "text": "插画和矢量动效能混排吗？" },
    { "role": "right", "sender": "AI 助手", "icon": "robot", "color": "#2563EB", "text": "支持在同一份 spec 中自由混排！" }
  ]
}
```

4. **`mg_rings` — SVG 环形仪表盘扫弧动效**（2~4 项圆环平滑扫弧 + 中心百分比滚动计数）：
```json
{
  "kind": "mg_rings",
  "title": "核心提效指标",
  "rings": [
    { "label": "制作耗时缩减", "percent": 82, "valueLabel": "82%", "sub": "排版字幕自动完成", "color": "#2563EB", "icon": "bolt" },
    { "label": "双平台复用率", "percent": 95, "valueLabel": "95%", "sub": "一稿输出 3:4 与 9:16", "color": "#059669", "icon": "layers" }
  ]
}
```

完整综合示例见 `examples/illustration-mg-video.spec.json`。

### 方案 3：2.5D 分层动态漫分镜（`comic_stage` / `comic_panels`）

适合制作“有声漫 / 漫剧 / 二次元科普动态漫”，支持三层 2.5D 视差、多格漫画聚焦推进、热血视觉特效、定时拟声词与漫画对白气泡：

- **通用漫画视觉特效（`effects` 数组）**：`speed_lines`（放射集中线）、`action_lines`（冲刺横线）、`shake`（阻尼震屏，支持 `impactAtSec` / `shakeIntensity`）、`flash`（闪白冲击帧）、`vignette`（戏剧暗角）、`halftone`（半调网点）、`sparks`（上升火星）、`petals`（樱花瓣）、`rain`（斜雨丝）、`snow`（飘雪）、`cyber`（赛博光粒）。
- **纯净全屏漫剧模式（`cleanStage: true`）**：隐藏默认顶部进度条与底部品牌栏，仅保留纯正漫画画面与口播字幕。

1. **`comic_stage` — 2.5D 三层视差动态漫单镜**（远景 `bgImage` 0.42x 慢移 + 中景透明立绘 `charImage` 独立入场/微动效 + 前景透明素材 `fgImage` -1.45x 反向高速视差）：
   - `charEnter`：`pop` / `slide_left` / `slide_right` / `slide_up` / `drop` / `zoom_burst` / `none`
   - `charIdle`：`breathe`（呼吸）/ `float`（漂浮）/ `tremble`（紧张抖动）/ `bounce`（轻跳）/ `none`
   - `sfx`：拟声词数组，支持 `style`（`impact` / `slash` / `tremble` / `neon`）与 `delaySec` 定时弹出
   - `bubbles`：对白气泡数组，支持 `style`（`speech` / `shout` / `thought` / `narration` / `whisper`）、`tail` 与 `delaySec`

```json
{
  "kind": "comic_stage",
  "tag": "EP.01 · 动态漫",
  "title": "一个人，就是一支漫剧团队",
  "accent": "#EF4444",
  "transition": "impact",
  "cleanStage": true,
  "bgImage": "assets/comic/bg-cyber-city.svg",
  "charImage": "assets/comic/char-coder-hero.svg",
  "fgImage": "assets/comic/fg-energy-sparks.svg",
  "charAlign": "center",
  "charEnter": "zoom_burst",
  "charIdle": "breathe",
  "motion": "ken_burns",
  "parallaxStrength": 1.25,
  "effects": ["speed_lines", "shake", "flash", "sparks", "vignette"],
  "sfx": [{ "text": "觉醒!!", "x": 78, "y": 19, "style": "impact", "delaySec": 0.22 }],
  "bubbles": [{ "speaker": "主角", "text": "开启 2.5D 漫剧模式！", "style": "shout", "x": 50, "y": 31, "delaySec": 0.55 }],
  "narration": "口播解说词（自动对齐时长）"
}
```

2. **`comic_panels` — 多格漫画聚焦推进**（按 `weight` 权重依次点亮放大各格并触发格内运镜、拟声词与气泡）：
   - `panelLayout`：`vertical_2`（上下双格）、`vertical_3`（三行条漫）、`grid_2x2`（四格漫）、`hero_plus_2`（上 1 大格 + 下 2 小格）、`diagonal_2`（斜切对决双格）。

```json
{
  "kind": "comic_panels",
  "tag": "VS 对决分格",
  "title": "斜切双格 · 节奏瞬间拉满",
  "transition": "slash",
  "panelLayout": "diagonal_2",
  "panels": [
    { "image": "assets/desk-ai-collab.jpg", "speaker": "传统剪辑", "caption": "手调关键帧到凌晨！", "sfx": "卡顿!", "motion": "pan_left", "weight": 1 },
    { "image": "assets/comic/bg-cyber-city.svg", "speaker": "漫剧引擎", "caption": "一键输出高燃成片！", "bubbleStyle": "shout", "sfx": "唰——", "motion": "shake", "effect": "speed_lines", "weight": 1.2 }
  ]
}
```

完整 2.5D 动态漫综合示例见 `examples/comic-25d-demo.spec.json`。

### 路线 B：2D 角色部件动画与自动对口型剧场（`kind: "puppet_stage"`）

本地零 API 费用、人物跨镜 100% 一致的 2D 科普动画与情景剧分镜，支持 30fps 真实人声响度包络驱动对口型、自动自然眨眼、多角色分音色 TTS 自动拼接与情绪/动作状态机：

- **舞台版式（`stageLayout`）**：`presenter`（顶部科普信息黑板 + 底部角色主讲联动高亮要点）、`dialogue`（双人同台飙戏对话剧场）、`stage_full`（全屏角色演绎）。
- **内置 4 套矢量舞台背景（`stageBackdrop`）**：`studio_warm`、`classroom`、`cyber_lab`、`night_cafe`（也可直接用 `bgImage` 自定义背景图）。
- **内置 4 套矢量分层角色（`actors[].preset`）**：`coder_boy`（赛博少年）、`anime_girl`（二次元少女）、`chibi_bot`（声波 LED 机器人）、`mentor_cat`（西装黑猫导师）；也可在 `actors[].customParts` 中传入 `bodyImage` / `mouthClosedImage` / `mouthOpenImage` / `eyesClosedImage` 使用自有透明部件立绘。
- **7 情绪 & 7 动作状态机**：
  - `expression`：`neutral` / `happy` / `surprised` / `angry` / `thinking` / `cool` / `sweat`
  - `action`：`idle` / `talk` / `wave` / `point` / `cheer` / `think` / `shock`
- **多角色分音色对话节拍（`beats`）**：每句可指定 `actorId`、`text`、`expression`、`action`、`bubbleStyle`、`sfx`、`boardHighlight`；Python 管线会按 `actors[].voice` 并发合成各句独立音色并无缝拼接为整镜音轨，自动回填每句精确 `startSec`/`endSec` 及 30fps `audioEnvelope`。

```json
{
  "kind": "puppet_stage",
  "stageLayout": "dialogue",
  "stageBackdrop": "cyber_lab",
  "tag": "EP.01 · 双人情景剧",
  "actors": [
    { "id": "boy", "name": "阿码", "preset": "coder_boy", "voice": "zh-CN-YunxiNeural", "slot": "left" },
    { "id": "girl", "name": "小漫", "preset": "anime_girl", "voice": "zh-CN-XiaoxiaoNeural", "slot": "right" }
  ],
  "beats": [
    { "actorId": "boy", "text": "做2D科普动画光对口型就要熬一晚！", "expression": "surprised", "action": "shock", "bubbleStyle": "shout", "sfx": "崩溃!" },
    { "actorId": "girl", "text": "写脚本就能自动眨眼和真实音频对口型啦！", "expression": "happy", "action": "wave", "sfx": "叮咚!" }
  ]
}
```

完整 2D 角色动画综合示例见 `examples/puppet-anime-demo.spec.json`。

### 路线 A：AI 动漫 / 番剧视频片段合成（`kind: "video_clip"`）

基于 Remotion `<OffthreadVideo>` 拼接本地或云端 AI 生成的连续动漫视频片段（支持可灵 / 即梦 / Sora / Runway / Veo / 本地 ComfyUI 导出的 MP4/MOV/WEBM），并可选通过 `videoGen` 自动调用模型生成与本地缓存：

- **3 种版式（`clipLayout`）**：
  - `full`（默认）：全幅沉浸竖屏播放，支持无缝叠加漫画 `effects`、拟声词 `sfx`、对白气泡 `bubbles` 与中文口播字幕。
  - `letterbox`：16:9 电影宽银幕信箱模式（横屏 AI 动漫片段零裁切上竖屏，上下黑边放番剧标题、金句与字幕）。
  - `split`：上视频视窗 + 下标题/金句/要点逐条弹入解说卡。
- **剪辑级参数**：`clipStartSec` / `clipEndSec`（精准裁切）、`playbackRate`（0.25~4.0 变速）、`loop`（默认 `true`，短片段自动无缝循环对齐较长口播）、`clipAudio`（`mute` / `keep` / `duck`）与 `clipVolume`；单镜还支持 `clips: [{ video, videoGen, chainFromPrevTail, startSec, endSec, playbackRate }]` 首尾串联多个短镜头（支持逐段独立 AI 生成，开启 `chainFromPrevTail: true` 自动抽上一段清晰尾帧作下一段首帧，并默认逐字继承顶层 `characterLock` / `characterSheet` / `stylePreset`）。
- **可选自动生成后端（`videoGen`）**：未手填本地 `video` 时，可声明 `videoGen`（带本地哈希缓存防重复计费，参考图自动支持远程 HTTP(S) URL 缓存与非 ASCII/中文路径纯 ASCII 中转以防上游 HTTP 400）：
  - `provider: "gemini"`：调用官方 `google-genai` SDK（默认最新 **`gemini-omni-1.2-flash`** Interactions API，支持 3~15 秒、`360p`/`720p`/`1080p`/`4k`、`9:16`/`16:9` 以及首帧 `image` + 角色三视图设定卡 `characterSheet` + `referenceImages` 多图参考；若填 `veo-3.1-generate-001` 等 `veo-*` 模型自动切至 `models.generate_videos`；读取 `GEMINI_API_KEY`）
  - `provider: "openai_compat"`：调用自定义 HTTP JSON 网关（配置 `baseUrl` 与 `apiKeyEnv`，多参考图同步透传 `reference_images_base64`）
  - `provider: "command"`：调用任意本地脚本/ComfyUI 命令模板（支持 `{prompt}` `{image}` `{character_sheet}` `{output}` `{duration}` `{aspect_ratio}` 占位符）
  - `provider: "wiki3d"`：**本地确定性 Three.js 3D 科普导演引擎**（零 API 费用、零机械穿模幻觉；需先执行 `social-pub wiki3d sync` 同步外置 622 个 MIT 3D 模型至 `~/.social-publisher/wiki3d`）。配置 `topic`（如 `"lockchamber"` / `"jet"` / `"ear"`）、`theme`（`dark_lab` / `swiss_paper` / `midnight` / `transparent`）、`shots[]`（多机位总览/部件特写平滑运镜，支持 `focus` / `weight` / `duration` / `orbitDeg` / `zoom` / `timeStart` / `timeScale` / `transitionSec` / `callout` / `badge`）、`labels`（部件 ID 中文映射）与 `showPhaseBadge` / `phaseLabels`。若省略 `aspectRatio` 或 `durationSec`，管线会自动继承当前发布平台画幅（3:4 / 9:16 / 16:9）与 Edge-TTS 口播精确秒数，实现一稿多发逐帧严丝合缝对齐。
  - `stylePreset`（可选）：内置 10 套 Character DNA 与写实控镜预设（含 8 套动画/火柴人风 + **`realistic_micro_portrait` 写实微生理档** + **`realistic_action_beat` 写实强动词档**），并支持 `characterLock`（跨段逐字角色锁）、`characterSheet`（三视图角色设定卡，自动注入防网格/防拆解约束）、`cameraLock`（机位与 10% 网格坐标锁）、`soundLayer`（显式声音层与 BPM）及 `negativeExtra`。
- **上游参考取证与定向返工工具**：
  - `social-pub analyze-video <ref.mp4> --emit-spec`：机器精测画幅/帧率/精确秒数、硬切镜点、16k WAV 音轨与估算 BPM/强拍峰值，输出纯 ASCII 干净首帧（避黑屏 + ±0.08s 避眨眼备选帧）、2fps Contact Sheet、10% 百分比刻度网格总览图与草案 `draft.spec.json`；
  - `social-pub compare-video <ref.mp4> <gen.mp4>`：抽取双片同秒上下对齐对比帧（叠 10% 网格），用于定位漂移维度后定向微调 1–2 段提示词。

```json
{
  "kind": "video_clip",
  "clipLayout": "letterbox",
  "tag": "CUT 01 · 16:9 番剧",
  "title": "横屏 AI 番剧零裁切上竖屏",
  "video": "assets/clips/anime-mecha-wide.mp4",
  "playbackRate": 0.9,
  "loop": true,
  "clipAudio": "mute",
  "effects": ["flash"],
  "sfx": [{ "text": "超燃!", "x": 84, "y": 24, "style": "neon" }],
  "narration": "直接切换宽银幕信箱版式，完整保留构图细节，电影感瞬间拉满！"
}
```

完整 AI 视频片段合成与三大动画路线混排示例见 `examples/ai-clip-anime-demo.spec.json`。

### 方案 B：火柴人与白板一笔画科普（`kind: "stickman_sketch"`）+ 词级字幕 + SFX 音效 + 样片质检

专为无脸科普、财经解说、方法论拆解与效率干货设计，**零外部图片/视频模型费用**，完全本地声明式渲染，天然自适应 `XhsDeck34` (3:4)、`XhsDeck916` (9:16) 与 `Landscape169` (16:9)：

- **3 套专属主题（`theme`）**：`whiteboard_sketch`（纯白手绘白板）、`chalkboard_dark`（黑板白线火柴人）、`retro_crt`（复古 CRT 电视扫描线荧光屏）。
- **分镜字段（`kind: "stickman_sketch"`）**：
  - `sketchStyle`：`whiteboard` / `minimal_dark` / `retro_crt`
  - `sketchLayout`：`split`（白板一笔画步骤 + 火柴人互动）/ `stage`（火柴人居中大特写 + 对话气泡）/ `compare`（左右手绘对比白板）
  - `stickmanPose`：`stand` / `wave` / `think` / `point_right` / `point_up` / `walk` / `run` / `eureka` / `stressed` / `celebrate` / `desk`
  - `stickmanExpression`：`neutral` / `happy` / `surprised` / `think` / `stressed`
  - `stickmanAccessory`：`none` / `red_beanie` / `glasses` / `tie` / `crown` / `cape`（固定频道 IP 形象）
  - `sketchSteps`：`[{ label, detail?, icon?, highlight?, atRatio?, color? }]`（随进度逐条 SVG 路径生长并带马克笔光标）
- **词级动态字幕（`audio.captionStyle`）**：
  - `karaoke`（默认，语义分句 + 逐词高亮）、`word_flash`（高冲击逐词弹跳大字）、`handwritten`（极简轻底手绘单行字幕，白板/黑板主题默认启用）、`classic`（传统整段字幕条）。
- **零版权程序化 SFX 音效（内置 12 种）**：
  - 可用名称：`pop` / `tap` / `chime` / `whoosh` / `paper` / `sketch` / `ding` / `impact` / `boing` / `buzz` / `tick` / `success`（亦支持自定义本地 `.wav/.mp3` 路径与中文拟声词别名）。
  - 支持在分镜配置 `sound`、`sfxCues: [{ sound, atSec, volume }]`、`beats[].sound`，或在 `audio` 中开启 `"autoSfx": true` 按转场/分镜自动补全克制音效。
- **20s 样片预演与 Contact Sheet 质检**：
  - `social-pub render-video examples/stickman-whiteboard-demo.spec.json --preview-sec 20 --contact-sheet`
  - `social-pub assets` 可随时列出全部内置 SFX、AI 视频风格预设、字幕风格与火柴人姿态。

完整火柴人白板一笔画综合示例见 `examples/stickman-whiteboard-demo.spec.json`。


