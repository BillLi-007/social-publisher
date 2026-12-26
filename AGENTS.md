# social-publisher 工程 Agent 工作规范（多平台：小红书 / 抖音 / 可扩展）

当用户在 `social-publisher` 工程工作区给出「选题 + 目标平台 + 期望产出形式」时，Agent **严禁临场编写 HTML/CSS 渲染脚本或 Playwright 浏览器发布脚本**，严格按以下 4 步执行：

1. **检索与核验内容**：先做事实检索与口径校验，遵守 `docs/copywriting-guide.md`（小红书标题 ≤ 20、抖音标题 ≤ 30、正文 ≤ 920 UTF-16、严禁外链与限流词、数据标清口径），并结合选题提炼与内容强相关的**平台热门话题标签**（小红书 4–8 个、抖音 3–5 个；优先选用平台高频热词而非冷门造词）。
2. **产出声明式 Spec**：按 `docs/spec-schema.md` 在 `posts/YYYY-MM-DD-<slug>.spec.json` 生成 1 份配置，推荐显式填写 `"tags": [...]`（及按需在 `"platforms": { "douyin": { "tags": [...] } }` 针对平台定制 3–5 个高热垂类词；发布时适配器会自动触发平台 `#` 话题联想菜单，按相关性与播放/浏览热度点选官方蓝标热门话题），按需选用：
   - **图文卡片**：`cover` / `timeline` / `matrix` / `chart` / `list`
   - **专业统计图表**：`echarts`（离线内置 `assets/echarts.min.js`，分类轴记得配 `"interval": 0`）
   - **插画/漫画/信息图混排**：先调内置 `image-generator` 或全局 `baoyu-*` 技能出图，再用 `illustration`（`split` / `poster`）或 `image` 合入
   - **类 PPT 动态图（小红书图文）**：`animated_webp`（22 FPS 缓动补间，≤ 10MB；发抖音图文时适配器会自动提取清晰静帧转 PNG 兜底）
   - **竖屏 / 横屏动画视频（MP4）**：设 `"mode": "video"`（小红书默认 `XhsDeck34` 3:4，抖音默认 `XhsDeck916` 9:16，横屏可选 `Landscape169` 16:9），支持 7 大类视频分镜自由混排：
     - **类 PPT 数据分镜**：`cover`（可选背景插画）/ `bullets` / `bars` / `outro`
     - **动态插画绘本分镜**：`illustration`（`split` / `poster` / `card` 版式 + `ken_burns` / `zoom_in` / `zoom_out` / `pan_left` / `pan_right` / `float` 运镜；可先用 `image-generator` 或 `baoyu-*` 技能生图后通过 `image` 字段引用）
     - **扁平矢量 MG 科普动画**：`mg_flow`（矢量流程图生长）/ `mg_compare`（双栏 VS 对比）/ `mg_chat`（气泡对话演绎）/ `mg_rings`（SVG 环形仪表盘扫弧）
     - **2.5D 分层动态漫**：`comic_stage`（背景 `bgImage` + 透明人物 `charImage` + 前景 `fgImage` 三层视差 + 集中线/震屏/闪白/粒子/半调网点 + 拟声词 `sfx` + 对白气泡 `bubbles`）/ `comic_panels`（`vertical_2` / `vertical_3` / `grid_2x2` / `hero_plus_2` / `diagonal_2` 多格漫画按权重逐格聚光推进），配套 `manga_ink` 漫画主题与 `slash` / `impact` / `wipe_left` 漫画转场
     - **2D 角色部件动画与对口型剧场**：`puppet_stage`（内置 `coder_boy` / `anime_girl` / `chibi_bot` / `mentor_cat` 4 套矢量分层角色或 `customParts` 自定义贴图 + 30fps 音频包络驱动精准对口型 + 自动眨眼 + 7 情绪/7 动作状态机 + `beats` 多角色分音色对话自动拼接 + `presenter` 科普白板 / `dialogue` 双人剧场 / `stage_full` 全屏演绎）
     - **AI 动漫 / 番剧视频片段合成**：`video_clip`（`<OffthreadVideo>` 拼接本地/云端 MP4/MOV/WEBM + `full` 全幅 / `letterbox` 16:9 宽银幕信箱 / `split` 解说分屏 + `clips` 多镜串联 + 裁切/变速/短片无缝循环 + `clipAudio` 原声静音/保留/闪避 + 可选 `videoGen` 自动对接 `gemini` / `openai_compat` / 本地 `command` 生成与缓存，支持 `stylePreset` 8 套 Character DNA 角色防漂移预设）
     - **火柴人与白板一笔画科普动画**：`stickman_sketch`（纯矢量程序化火柴人 11 动作姿态 + 5 种角色 IP 配饰 + 白板 SVG 路径逐笔描边生长与笔尖跟随 + `whiteboard` / `minimal_dark` / `retro_crt` 3 种画风与 `split` / `stage` / `compare` 版式 + 音频包络口型同步，配套 `whiteboard_sketch` / `chalkboard_dark` / `retro_crt` 主题，零视频模型算力费）
     - **词级动态字幕与零版权 SFX 音效**：`audio.captionStyle` 支持 `karaoke`（默认）/ `word_flash` / `handwritten` / `classic`（Edge-TTS 自动采集词级时间轴）；内置 12 种零版权程序化 SFX（`social-pub assets` 查看全量清单），支持 `slide.sound` / `slide.sfxCues` / `beats[].sound` 与 `audio.autoSfx`
     - **20s 样片快审与抽帧质检**：`render-video` / `run` 支持 `--preview-sec 20 --contact-sheet`，先审前 20 秒样片与关键帧拼图再渲染全片
     - 音频模式按需选 `full`（AI 口播 + 自动对齐时长 + BGM 闪避）/ `voiceover`（仅口播，去平台叠热歌）/ `bgm`（仅配乐）/ `silent`（纯静音选热歌）
   - 如需区分各平台标题/音频/画幅，在顶层添加 `"platforms": { "douyin": { ... } }` 覆盖即可。
3. **固定 CLI 渲染与多平台预检**：
   ```powershell
   social-pub run posts\<file>.spec.json --platform xhs|douyin|all --action render-only --out-dir outputs\<slug>
   ```
   确认 `lint.ok == true` 且无错误；图文类肉眼核验成图无溢出，视频类确认流信息与抽帧正常。如需微调只改 `spec.json` 重跑同一命令。
4. **确认后发布**（小红书复用 `~/.social-publisher/xhs-profile`，抖音使用 `~/.social-publisher/douyin-profile`，严禁擅自发布）：
   ```powershell
   social-pub run posts\<file>.spec.json --platform xhs|douyin|all --action preview|draft|publish --out-dir outputs\<slug> --no-render
   ```
   首次发新平台前先执行 `social-pub check-auth --platform douyin`（未登录则执行 `social-pub login --platform douyin` 交由用户本人扫码）。
