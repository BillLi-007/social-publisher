# social-publisher 工程 Agent 工作规范（多平台：小红书 / 抖音 / 可扩展）

当用户在 `social-publisher` 工程工作区给出「选题 + 目标平台 + 期望产出形式」时，Agent **严禁临场编写 HTML/CSS 渲染脚本或 Playwright 浏览器发布脚本**，严格按以下 4 步执行：

1. **检索与核验内容**：先做事实检索与口径校验（也可先用 `social-pub init-spec --from-trend <TrendRadar导出文件> --out posts/<slug>.spec.json` 从上游热榜快速生成草案），严格遵守 `docs/copywriting-guide.md`（小红书标题 ≤ 20、抖音标题 ≤ 30、正文 ≤ 920 UTF-16、严禁外链/私域导流/限流词、**严禁在正文/图卡/口播中写“由 AI 自动发布 / AI 托管”**、非新闻资质避免强时政领导人对抗标题、数据标清口径、**对照第 6 节去 AI 腔清单降味**），并结合选题提炼与内容强相关的**平台热门话题标签**（小红书 4–8 个、抖音 3–5 个；优先选用平台高频热词而非冷门造词）。
2. **产出声明式 Spec**：按 `docs/spec-schema.md` 在 `posts/YYYY-MM-DD-<slug>.spec.json` 生成 1 份配置，推荐显式填写 `"tags": [...]` 及 `"ai_disclosure": "ai_assisted" | "ai_generated" | "none"`（若含 AI 配音/生图/视频务必配置，发布器将自动勾选平台原生「包含 AI 合成内容」声明开关；及按需在 `"platforms": { "douyin": { "tags": [...], "ai_disclosure": "..." } }` 针对平台定制 3–5 个高热垂类词；发布时适配器会自动触发平台 `#` 话题联想菜单，按相关性与播放/浏览热度点选官方蓝标热门话题），按需选用：
   - **图文卡片**：`cover` / `timeline` / `matrix` / `chart` / `list` / `wiki3d_card`（内置 `swiss_editorial` 瑞士网格杂志风、`glass_aurora`、`cyber_tech` 等 6 套主题，渲染时自动执行 DOM 溢出/裁切检测）
   - **Wiki3D 3D 交互科普引擎（零算力费）**：先通过 `social-pub wiki3d sync` 同步外置 622 个 MIT 程序化 3D 科普模型至 `~/.social-publisher/wiki3d`（默认屏蔽 CC BY-SA 4.0 受限主题 `human`，使用 Wiki3D 时建议在正文或片尾注明“3D 模型开源自 Wiki3D”）；支持 `social-pub wiki3d search / info / journeys` 检索 17 学科与 69 条导览路线，`social-pub init-spec --from-wiki3d <topic|journey:id> --mode video|cards` 一键出草案，并在图文中用 `wiki3d_card` / `wiki3d_webp`、在视频 `video_clip` 中用 `videoGen.provider: "wiki3d"` 自动按平台画幅与口播时长逐帧渲染多机位中文标注 3D 镜头
   - **视频原生字幕金句长图**：`subtitle_quote`（或命令行 `social-pub quote-card`），从视频 + SRT/时间戳精确抽帧并保留原画面字幕像素无缝拼接，不做 OCR 重绘
   - **专业统计图表**：`echarts`（离线内置 `assets/echarts.min.js`，分类轴记得配 `"interval": 0`）
   - **插画/漫画/信息图混排**：先调内置 `image-generator` 或全局 `baoyu-*` 技能出图，再用 `illustration`（`split` / `poster`）或 `image` 合入；若 `baoyu-xhs-images` 生成了整组目录，可用 `social-pub import-cards <目录> --out posts/<slug>.spec.json` 一键打包
   - **静音气口自动剪辑**：口播视频或外部实拍素材可先运行 `social-pub trim-silence <视频>`，或在 `video_clip` 分镜配置 `"trimSilence": true`（优先 `auto-editor`，未装时自动回退内置 FFmpeg）
   - **类 PPT 动态图（小红书图文）**：`animated_webp`（22 FPS 缓动补间，≤ 10MB；发抖音图文时适配器会自动提取清晰静帧转 PNG 兜底）
   - **竖屏 / 横屏动画视频（MP4）**：设 `"mode": "video"`（小红书默认 `XhsDeck34` 3:4，抖音默认 `XhsDeck916` 9:16，横屏可选 `Landscape169` 16:9），支持 7 大类视频分镜自由混排：
     - **类 PPT 数据分镜**：`cover`（可选背景插画）/ `bullets` / `bars` / `outro`
     - **动态插画绘本分镜**：`illustration`（`split` / `poster` / `card` 版式 + `ken_burns` / `zoom_in` / `zoom_out` / `pan_left` / `pan_right` / `float` 运镜；可先用 `image-generator` 或 `baoyu-*` 技能生图后通过 `image` 字段引用）
     - **扁平矢量 MG 科普动画**：`mg_flow`（矢量流程图生长）/ `mg_compare`（双栏 VS 对比）/ `mg_chat`（气泡对话演绎）/ `mg_rings`（SVG 环形仪表盘扫弧）
     - **2.5D 分层动态漫**：`comic_stage`（背景 `bgImage` + 透明人物 `charImage` + 前景 `fgImage` 三层视差 + 集中线/震屏/闪白/粒子/半调网点 + 拟声词 `sfx` + 对白气泡 `bubbles`）/ `comic_panels`（`vertical_2` / `vertical_3` / `grid_2x2` / `hero_plus_2` / `diagonal_2` 多格漫画按权重逐格聚光推进），配套 `manga_ink` 漫画主题与 `slash` / `impact` / `wipe_left` 漫画转场
     - **2D 角色部件动画与对口型剧场**：`puppet_stage`（内置 `coder_boy` / `anime_girl` / `chibi_bot` / `mentor_cat` 4 套矢量分层角色或 `customParts` 自定义贴图 + 30fps 音频包络驱动精准对口型 + 自动眨眼 + 7 情绪/7 动作状态机 + `beats` 多角色分音色对话自动拼接 + `presenter` 科普白板 / `dialogue` 双人剧场 / `stage_full` 全屏演绎）
     - **AI 动漫 / 番剧 / 写实视频片段合成**：`video_clip`（`<OffthreadVideo>` 拼接本地/云端 MP4/MOV/WEBM + `full` 全幅 / `letterbox` 16:9 宽银幕信箱 / `split` 解说分屏 + `clips` 多镜串联 + 裁切/变速/短片无缝循环 + `clipAudio` 原声静音/保留/闪避 + 可选 `videoGen` 自动对接 `gemini` / `openai_compat` / 本地 `command` 生成与缓存，支持 `clips[]` 逐段生成与 `chainFromPrevTail: true` 尾帧自动接续、远程参考图缓存与纯 ASCII 路径清洗、角色三视图设定卡 `characterSheet` 多图参考，以及 10 套 `stylePreset` 预设含 `realistic_micro_portrait` 微生理档与 `realistic_action_beat` 强动词档）
     - **参考视频机器取证、角色参考 MCP 与同秒对比返工**：拆解参考视频或对齐音乐卡点时先运行 `social-pub analyze-video <mp4> --emit-spec`（自动量取流规格、切镜点、BPM/强拍峰值、纯 ASCII 干净首帧、2fps Contact Sheet 与 10% 百分比坐标网格总览）；需要统一原创角色/姿势/穿搭参考时可调用已挂载的 `ai-pose-gallery` 远程 MCP（**默认保持 `include_preview: false` 防主上下文膨胀、严禁开启 `include_nsfw: true`、严禁将参考原图直接发布**，优先用白模/Depth 或 `build_character_sheet_prompt` 生成自有原创角色卡存于 `posts/assets/characters/`）；成片跑偏时用 `social-pub compare-video <ref.mp4> <gen.mp4>` 抽同秒 10% 网格对比图定向改 1–2 段
     - **火柴人与白板一笔画科普动画**：`stickman_sketch`（纯矢量程序化火柴人 11 动作姿态 + 5 种角色 IP 配饰 + 白板 SVG 路径逐笔描边生长与笔尖跟随 + `whiteboard` / `minimal_dark` / `retro_crt` 3 种画风与 `split` / `stage` / `compare` 版式 + 音频包络口型同步，配套 `whiteboard_sketch` / `chalkboard_dark` / `retro_crt` 主题，零视频模型算力费）
     - **词级动态字幕与零版权 SFX 音效**：`audio.captionStyle` 支持 `karaoke`（默认）/ `word_flash` / `handwritten` / `classic`（Edge-TTS 自动采集词级时间轴）；内置 12 种零版权程序化 SFX（`social-pub assets` 查看全量清单），支持 `slide.sound` / `slide.sfxCues` / `beats[].sound`、`audio.autoSfx` 与 **BeatGrid 音画节拍网格**（`audio.bpm` + `audio.beatDivision` 自动将镜长与 SFX 吸附到最近拍点）
     - **关键帧秒审、样片快审、响度母带与离线 QA**：`render-video` 支持 `--stills` 秒级直出每镜黄金帧审核大图（跳过全片编码）；支持 `--preview-sec 20 --contact-sheet` 与 `--normalize-loudness`（BS.1770-4 `-14 LUFS` 无损视频透传母带归一）；成品可用 `social-pub qa-video <mp4>` 检查响度/削波/音画同步/黑帧/长静音；`run` / `render` / `render-video` / `lint` 均支持 `--set key=value` 与 `--params-json` 不改母版批量覆写参数
     - 音频模式按需选 `full`（AI 口播 + 自动对齐时长 + BGM 闪避）/ `voiceover`（仅口播，去平台叠热歌）/ `bgm`（仅配乐）/ `silent`（纯静音选热歌）
   - 如需区分各平台标题/音频/画幅，在顶层添加 `"platforms": { "douyin": { ... } }` 覆盖即可。
3. **固定 CLI 渲染与多平台全量合规预检**：
   ```powershell
   social-pub run posts\<file>.spec.json --platform xhs|douyin|all --action render-only --out-dir outputs\<slug> --strict-lint --strict-layout
   ```
   `lint` 会全量扫描标题、正文、图卡文本、视频分镜与口播旁白、AI 声明一致性、AI 腔表达质量、媒体规格及本地发布频控；`--strict-layout` 会在 Playwright 渲染前自动拦截溢出/裁切卡片；确认 `lint.ok == true` 且全部硬拦截/高风险警告已清理后再进入发布阶段。如需微调只改 `spec.json` 重跑同一命令。
4. **仅做上传、内容创建与暂存草稿，严禁自动发布（强制复用专属工作浏览器）**：
   - **浏览器硬性约束**：所有登录校验、上传填表、预览与暂存草稿操作**必须统一复用本机专属「自媒体工作 Chrome」**（桌面快捷方式 `自媒体工作 Chrome.lnk`，独立目录 `~/.social-publisher/work-chrome`，固定调试端口 `http://127.0.0.1:9223`）；**严禁另开独立隔离 Chrome 窗口，严禁改用 IDE 内置浏览器执行登录或上传**。
   - **自动接管与保活**：`browser_common.open_browser_context` 已自动探测并免弹窗直连 `http://127.0.0.1:9223`（且通过 `acquire_target_page` 仅复用对应创作者标签页或新开标签页，不覆盖用户其它标签页）。执行上传/鉴权命令前，若 `127.0.0.1:9223` 未监听，先通过 `explorer.exe "$env:USERPROFILE\Desktop\自媒体工作 Chrome.lnk"` 启动该工作 Chrome 并等待端口就绪后再执行命令。
   - **合规发布硬约束（严禁程序点击发布）**：为了严格遵守平台合规风控要求，工程与 Agent **全面禁止调用 `--action publish` 或以任何方式由程序自动点击平台「发布」按钮**（代码层 `guard_direct_publish` 已做硬阻断）。自动化流程仅限执行**素材上传、内容/表单创建、话题与 AI 声明预填，以及 `--action preview`（停在发布页预览）或 `--action draft`（暂存草稿）**；最终点击「发布」**必须 100% 由人工在「自媒体工作 Chrome」中核对后手动完成**：
   ```powershell
   social-pub run posts\<file>.spec.json --platform xhs|douyin|all --action preview|draft --out-dir outputs\<slug> --no-render
   ```
   首次发新平台前先执行 `social-pub check-auth --platform douyin`（未登录则引导用户在已打开的「自媒体工作 Chrome」对应标签页中扫码登录）。
