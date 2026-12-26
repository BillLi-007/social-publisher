# 声明式笔记规范（spec.json Schema）

AI 只需检索核验事实并产出 1 份 `spec.json`，交给 `social-pub run spec.json` 自动渲染、预检与发布，无需手写任何 HTML/CSS 或自动化代码。

## 顶层结构

```json
{
  "title": "建议收藏！2025中外AI大事件盘点",
  "content": "正文内容（支持 \\n 换行，建议 750~900 UTF-16 字符）",
  "tags": ["人工智能", "大模型", "AIAgent", "AI编程", "DeepSeek", "科技前沿"],
  "theme": "editorial_light",
  "platforms": {
    "douyin": {
      "tags": ["人工智能", "大模型", "AIAgent", "科技改变生活"]
    }
  },
  "cards": [ ... ]
}
```

- `title`：必填，≤ 20 字（小红书口径）；抖音可在 `platforms.douyin.title` 覆盖（≤ 30 字）。
- `content` 或 `content_file`：二选一必填，含标签总长 ≤ 1000 UTF-16（小红书推荐 ≤ 920，抖音推荐 ≤ 800）。
- `tags`（推荐必填）：内容相关热门话题词数组（可不带 `#`），支持在 `platforms.<name>.tags` 按平台定制（**小红书建议 4–8 个，抖音建议 3–5 个高热垂类词**）。发布器会自动剥离正文末尾重复 `#话题` 并逐个键入 `#` 触发平台官方联想弹窗，按「相关性 + 播放/浏览热度」自动点选官方热门蓝标话题。
- `theme`：可选，支持 `editorial_light`（默认浅灰蓝网格）、`warm_paper`（米白暖杂志）、`mint_tech`（清新青绿科技）、`cyber_tech`（暗黑赛博科技风）。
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

### 9. `image` — 混排已有图片

```json
{ "type": "image", "path": "path/to/existing-screenshot.png" }
```

---

## 视频模式规范（`mode: "video"`，Remotion 竖屏类 PPT / 插画绘本 / MG 科普动画 MP4）

当 `spec.json` 顶层包含 `"mode": "video"` 时，`social-pub run` 会自动调用项目根目录下的 `video-studio/` 渲染 1080P 30FPS MP4，并按 `--platform` 上传到小红书或抖音视频通道。

- **画幅（`video.composition`）**：`XhsDeck34`（1080×1440 竖版 3:4，小红书默认）或 `XhsDeck916`（1080×1920 全屏 9:16，抖音默认）。
- **主题（顶层 `theme`）**：支持 `editorial_light`（默认浅灰蓝网格）、`warm_paper`（米白暖杂志）、`mint_tech`（清新青绿科技）、`storybook_dark`（暗调电影绘本）、`cyber_tech`（暗黑赛博科技风）。
- **场景转场（`slide.transition`）**：支持 `fade`（默认淡入淡出）、`slide_up`（上滑切入）、`zoom`（缩放切入）。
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

