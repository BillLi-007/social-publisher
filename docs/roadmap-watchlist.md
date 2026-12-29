# 外部技术观察清单（Roadmap Watchlist）

用于记录暂未直接引入本工程、但具备长期战略价值的外部开源项目，明确**暂缓原因、成熟引入触发条件与未来零侵入接入方案**，避免工程过早背负不稳定重依赖。

---

## 1. Bloodshot（`anomalyco/bloodshot`）— 代码优先 3D / 物理仿真电影引擎

- **记录时间**：2026-12-27
- **项目仓库**：<https://github.com/anomalyco/bloodshot>
- **官方 Skill**：<https://github.com/anomalyco/bloodshot/tree/dev/skills/bloodshot>
- **协议**：MIT
- **记录时版本**：`0.1.0`（依赖自研系统语言 `Blood 0.0.23`）
- **核心优势**：
  - 单个 ~5MB 原生二进制整合 3D 建模（稀疏 SDF 雕刻至 `1024³`、glTF/GLB）、光线追踪、流体/火焰/烟雾/破碎/毛发仿真、2D 动效与 BS.1770-4 音频母带；
  - 非常适合高端电商 360° 产品结构拆解、硬核物理/机械原理 3D 科普与电影级特效镜头。

### 已提前吸收进 `social-publisher` 的工程思想（2026-12-27 已落地）

1. **BS.1770-4 响度母带归一 & 离线成品 QA**：`social-pub qa-video` 与 `--normalize-loudness`（`-14 LUFS / -1.5 dBTP`、音画同步差、黑帧、画面冻结与长静音检测）；
2. **`--stills` 秒级关键帧预审**：跳过全片 MP4 编码，调用 Remotion `still` 渲染每镜黄金帧并拼合成审核大图；
3. **`--set key=value` / `--params-json` 模板参数化覆盖**：不改母版 `spec.json` 即可批量替换标题、主题、音频参数与分镜字段；
4. **`BeatGrid` 音画节拍网格**：`audio.bpm` + `audio.beatDivision` 自动将镜长与 SFX 触发点吸附至最近拍点。

### 当前暂缓引入引擎本体的原因

1. **版本极早期**：官方明确标注 `0.1.0` 在 `1.0` 之前不保证向后兼容，API 变动频繁；
2. **Windows 平台与硬件限制**：官方预编译 CLI 仅提供 `macOS arm64` 与 `Linux x86_64`，Windows 需从源码配工具链，且 MetalRT 核心高级 3D 特性在 Windows/Linux 上会被跳过；
3. **LLM 编写门槛**：底层为全新自研语言 `Blood`，模型先验知识极少，高频日更稳定性不如现有声明式 `spec.json` + Remotion。

### 成熟后触发引入的条件（满足任意 2~3 条即可启动接入）

- [ ] 发布稳定版本（`>= 0.5` 或 `1.0`）且脚本 API 趋于稳定；
- [ ] 提供官方开箱即用的 **Windows x64 预编译 CLI** 或成熟的 Vulkan/WGPU 跨平台 GPU 光追支持（不再跳过核心 3D 材质/介质特性）；
- [ ] 社区沉淀出稳定的可复用 3D 科普/产品拆解模板库，且官方 Skill 稳定可用。

### 未来零侵入接入蓝图（复用现有架构）

无需重写 `social-publisher` 渲染核心，直接作为 **外部 3D 镜头生成后端** 接入现有 `video_clip` 分镜：

1. 在 `src/social_publisher/video_gen.py` 新增可选 provider `"bloodshot"`（或先直接通过现有 `provider: "command"` 调用 `bloodshot render <template> <out.mp4> --set ...`）；
2. 由 Bloodshot 生成 3~8 秒 3D 拆解/物理仿真素材片段并命中本地内容哈希缓存；
3. 由 `social-publisher` 负责编排整片时间轴、中文口播 TTS、词级高亮字幕、BeatGrid 节拍 SFX、BS.1770-4 响度母带、`qa-video` 质检、双平台合规预检与人机协同草稿上传。

---

## 2. Meta Muse Video 引擎本体 & `anhao/ai-pose-gallery-zh` 角色参考生态

- **记录时间**：2026-12-28
- **参考来源**：
  - `@LiEvancool` 实战长文与可执行技能整理：<https://github.com/Jasper1277/muse-video-replica>
  - AI 角色参考工作台与公开 Remote MCP：<https://github.com/anhao/ai-pose-gallery-zh>（远程端点 `https://ai-pose-gallery.anhao.app/mcp`）

### 已吸收进 `social-publisher` 的通用工程能力（2026-12-28 已落地）

1. **参考视频机器取证（`social-pub analyze-video`）**：`ffprobe` 硬数、自动切镜检测、纯 Python 音轨 BPM/强拍峰值分析、纯 ASCII 干净首帧（避黑屏 + ±0.08s 避眨眼备选帧）、2fps Contact Sheet、10% 百分比刻度坐标网格总览图与 `--emit-spec` 一键草案；
2. **双视频同秒对比定向返工（`social-pub compare-video`）**：上下并排抽取参考原片与生成成片同秒对比帧并叠 10% 网格，辅助定位构图/机位/锚点/光影漂移后只改 1–2 段；
3. **可控多段 AI 视频与角色设定卡支持（`video_gen.py` / `video_presets.py` / `audio_pipeline.py`）**：
   - 新增 `realistic_micro_portrait`（写实微生理档）与 `realistic_action_beat`（写实强动词档）两套模型无关预设，支持 `cameraLock` / `soundLayer` / `characterSheet`（防网格与防拆解约束） / `referenceImages`；
   - 支持远程参考图 URL 自动下载缓存与中文路径纯 ASCII 中转（规避上游 HTTP 400）；
   - `video_clip` 的 `clips[]` 支持子片段级 `videoGen`、跨段角色锁逐字继承与 `chainFromPrevTail: true` 自动尾帧接续；
4. **视频 Prompt 空洞词质检（`linter.py`）**：拦截“高级感 / 绝美 / 电影级画质 / 氛围感拉满 / 超写实 8K”等空词并给出物理摄影替换建议，同时对超长单段与缺少跨段锁给出告警；
5. **零侵入挂载 `ai-pose-gallery` Remote MCP**：通过 `~/.gemini/config/mcp_config.json` 接入只读 SFW 检索与角色设定卡模板，绝不向工程拷入 6.8GB 外部图库，且严禁将第三方参考原图直接发布。

### 暂缓直接硬编码接入 Meta Muse Video 本体的原因与触发条件

- **暂缓原因**：Meta Muse Video 暂无官方稳定公开 API，且 `720p/24fps/10s` 等能力边界属强时效产品特性，不宜在 `video_gen.py` 内硬编码。
- **未来触发条件**：
  - [ ] Meta 开放官方稳定 HTTP/SDK API 且支持标准 Key 鉴权与长连接轮询；
  - [ ] 届时直接通过 `video_gen.py` 新增可选 provider 或 `openai_compat` / `command` 零侵入接入即可。

---

## 3. Wiki3D（`pshenok/Wiki3D`）— 开源 3D 交互科普百科（已完整吸收落地）

- **落地时间**：2026-12-29
- **项目仓库**：<https://github.com/pshenok/Wiki3D>（`v0.10.0`，623 模型 / 2158 词条 / 69 导览路线 / 17 学科）
- **协议分层**：622 个程序化 Three.js 场景与代码为 **MIT**；英文词条文本为 **CC BY 4.0**；`human` 解剖网格（`model.bin` / `female.bin`）为 **CC BY-SA 4.0**（工程默认屏蔽，防止同协议传染与医疗解剖审核风险）。
- **已吸收落地能力（精准填补 Bloodshot 暂缓后的 Windows 零算力 3D 拆解镜头空位）**：
  1. **外置缓存与 ESM 目录检索（`wiki3d_catalog.py` + `social-pub wiki3d`）**：按需同步至 `~/.social-publisher/wiki3d`（支持 git 浅克隆 + HTTPS ZIP 代理回退，零污染主仓库），毫秒级检索 17 学科模型、部件锚点与 69 条跨学科 Journeys；
  2. **确定性 3D 导演渲染引擎（`wiki3d_engine.py`）**：自建纯净中文 WebGL2 导演壳（不录原英文 UI、优先启用硬件 GPU 防止 SwiftShader 降级），支持多机位平滑运镜（对数变焦 + 最短弧偏航）、中文 3D 锚点 SVG 引线标注与 4 套主题底色；
  3. **视频 / 图卡 / 动图全管线融合**：`video_gen.py` 新增 `provider: "wiki3d"`（自动继承平台 3:4 / 9:16 / 16:9 画幅与 Edge-TTS 口播精确秒数），`renderer.py` 新增 `wiki3d_card` 与 `wiki3d_webp`，`spec_scaffold.py` 支持 `init-spec --from-wiki3d <topic|journey:id>`，`linter.py` 内置受限主题拦截、部件 ID 核验与开源署名检查。
