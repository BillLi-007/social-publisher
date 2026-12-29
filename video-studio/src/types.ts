/**
 * Remotion 竖屏动画视频公共类型、主题调色板与常量定义。
 *
 * 兼容 6 大类分镜：
 * 1. 基础类 PPT 数据分镜：cover / bullets / bars / outro
 * 2. 方案 1 动态插画绘本分镜：illustration（支持 split / poster / card 版式 + 6 种运镜）
 * 3. 方案 2 扁平矢量 MG 科普动画分镜：mg_flow / mg_compare / mg_chat / mg_rings
 * 4. 方案 3 2.5D 分层动态漫分镜：comic_stage（多层视差 + 拟声词/震屏/速度线/气泡）/ comic_panels（多格漫画聚焦推进）
 * 5. 路线 B 2D 角色部件动画分镜：puppet_stage（内置 4 套矢量部件角色 + 自动眨眼 + 音频包络驱动对口型 + 7 情绪/7 动作状态机 + 多角色分音色剧场）
 * 6. 路线 A AI 视频 / 番剧片段合成：video_clip（OffthreadVideo 拼接 + 裁切/变速/无缝循环 + 全屏/宽银幕信箱/解说分屏 + 原声控制 + 可插拔 AI 生视频适配 + A1-A10 风格预设锁）
 * 7. 方案 B 火柴人与白板一笔画科普：stickman_sketch（程序化矢量火柴人 10 姿态 + 白板路径生长一笔画 + 复古 CRT 滤镜 + 音频包络口型同步）
 */

export type VideoThemeName =
  | "editorial_light"
  | "warm_paper"
  | "mint_tech"
  | "storybook_dark"
  | "cyber_tech"
  | "manga_ink"
  | "glass_aurora"
  | "whiteboard_sketch"
  | "chalkboard_dark"
  | "retro_crt";

export type SlideKind =
  | "cover"
  | "bullets"
  | "bars"
  | "outro"
  | "illustration"
  | "mg_flow"
  | "mg_compare"
  | "mg_chat"
  | "mg_rings"
  | "comic_stage"
  | "comic_panels"
  | "puppet_stage"
  | "video_clip"
  | "stickman_sketch"
  | "cedar_bloom";

/** 词级动态字幕风格 */
export type CaptionStyleName = "karaoke" | "word_flash" | "handwritten" | "classic";

/** 单个词/短词群的精确时间轴节点 */
export interface CaptionWord {
  text: string;
  startSec: number;
  endSec: number;
}

/** 单句语义聚合字幕（含内部逐词时间轴） */
export interface CaptionPhrase {
  text: string;
  startSec: number;
  endSec: number;
  words?: CaptionWord[];
}

/** 预处理解析后的 SFX 音效触发轨 */
export interface ResolvedSfxTrack {
  src: string;
  atSec: number;
  volume: number;
}

/** 声明式 SFX 音效触发配置 */
export interface SfxCueConfig {
  sound: string;
  atSec?: number;
  volume?: number;
}

/** 火柴人与白板一笔画视觉风格 */
export type StickmanSketchStyle = "whiteboard" | "minimal_dark" | "retro_crt";

/** 火柴人与白板版式 */
export type StickmanSketchLayout = "split" | "stage" | "compare";

/** 火柴人程序化动作姿态 */
export type StickmanPose =
  | "stand"
  | "wave"
  | "think"
  | "point_right"
  | "point_up"
  | "walk"
  | "run"
  | "eureka"
  | "stressed"
  | "celebrate"
  | "desk";

/** 火柴人极简线条表情 */
export type StickmanExpression = "neutral" | "happy" | "surprised" | "think" | "stressed";

/** 火柴人可选频道 IP 标识配饰 */
export type StickmanAccessory = "none" | "red_beanie" | "glasses" | "tie" | "crown" | "cape";

/** 白板一笔画图解步骤节点 */
export interface StickmanSketchStep {
  label: string;
  detail?: string;
  icon?: MgIconName;
  highlight?: boolean;
  /** 可选自定义出现进度比例（0~1） */
  atRatio?: number;
  color?: string;
}

export type IllustrationLayout = "split" | "poster" | "full" | "card";

export type KenBurnsMotion =
  | "zoom_in"
  | "zoom_out"
  | "pan_left"
  | "pan_right"
  | "ken_burns"
  | "float"
  | "none";

export type SceneTransition = "fade" | "slide_up" | "zoom" | "slash" | "impact" | "wipe_left";

/** 2.5D 动态漫内置视觉特效类型 */
export type ComicEffectName =
  | "speed_lines"
  | "action_lines"
  | "shake"
  | "flash"
  | "vignette"
  | "halftone"
  | "sparks"
  | "petals"
  | "rain"
  | "snow"
  | "cyber";

/** 角色层入场动效 */
export type ComicCharEnter = "pop" | "slide_left" | "slide_right" | "slide_up" | "drop" | "zoom_burst" | "none";

/** 角色层持续微动效 */
export type ComicCharIdle = "breathe" | "float" | "tremble" | "bounce" | "none";

/** 拟声词（SFX）字效风格 */
export type ComicSfxStyle = "impact" | "slash" | "tremble" | "neon";

/** 漫画对白气泡风格 */
export type ComicBubbleStyle = "speech" | "shout" | "thought" | "narration" | "whisper";

/** 多格漫画版式 */
export type ComicPanelLayout = "vertical_2" | "vertical_3" | "grid_2x2" | "hero_plus_2" | "diagonal_2";

/** 2D 部件化角色内置预设 */
export type PuppetPreset = "coder_boy" | "anime_girl" | "chibi_bot" | "mentor_cat";

/** 2D 角色表情状态机 */
export type PuppetExpression = "neutral" | "happy" | "surprised" | "angry" | "thinking" | "cool" | "sweat";

/** 2D 角色全身动作状态机 */
export type PuppetAction = "idle" | "talk" | "wave" | "point" | "cheer" | "think" | "shock";

/** 2D 角色剧场舞台版式 */
export type PuppetStageLayout = "presenter" | "dialogue" | "stage_full";

/** 2D 剧场内置矢量舞台背景 */
export type PuppetBackdropPreset = "studio_warm" | "classroom" | "cyber_lab" | "night_cafe" | "none";

export interface PuppetCustomParts {
  /** 基础身体/头部透明立绘 */
  bodyImage?: string;
  bodyImageSrc?: string;
  bodyImageUrl?: string;
  /** 可选：闭嘴状态叠加/替换图 */
  mouthClosedImage?: string;
  mouthClosedImageSrc?: string;
  mouthClosedImageUrl?: string;
  /** 可选：张嘴状态叠加/替换图（音频包络超过阈值自动切换） */
  mouthOpenImage?: string;
  mouthOpenImageSrc?: string;
  mouthOpenImageUrl?: string;
  /** 可选：闭眼眨眼帧叠加/替换图 */
  eyesClosedImage?: string;
  eyesClosedImageSrc?: string;
  eyesClosedImageUrl?: string;
}

export interface PuppetActor {
  id: string;
  name: string;
  preset?: PuppetPreset;
  /** 角色专属 TTS 音色（如 zh-CN-YunxiNeural / zh-CN-XiaoxiaoNeural） */
  voice?: string;
  rate?: string;
  pitch?: string;
  primaryColor?: string;
  accentColor?: string;
  hairColor?: string;
  skinColor?: string;
  expression?: PuppetExpression;
  action?: PuppetAction;
  /** 站位：left | center | right */
  slot?: "left" | "center" | "right";
  scale?: number;
  flipX?: boolean;
  customParts?: PuppetCustomParts;
}

export interface PuppetBeat {
  /** 本句台词所属角色 id（匹配 actors[].id） */
  actorId: string;
  text: string;
  expression?: PuppetExpression;
  action?: PuppetAction;
  /** stickman_sketch 场景下本句对应的火柴人姿态 */
  pose?: StickmanPose;
  bubbleStyle?: ComicBubbleStyle;
  /** 本句触发的拟声词（可选，如 "哇!" / "叮!"） */
  sfx?: string;
  /** 本句同步触发的真实 SFX 音效名或本地路径（如 "ding" / "pop" / "boing"） */
  sound?: string;
  soundVolume?: number;
  /** presenter / stickman_sketch 模式下本句高亮的要点索引（0-based） */
  boardHighlight?: number;
  /** 预处理自动回填的精确起止时间（秒，相对音频起点） */
  startSec?: number;
  endSec?: number;
}

export interface PuppetBoard {
  badge?: string;
  title: string;
  subtitle?: string;
  metric?: string;
  metricLabel?: string;
  points?: string[];
  image?: string;
  imageSrc?: string;
  imageUrl?: string;
}

/** 路线 A：AI 动漫视频片段版式 */
export type VideoClipLayout = "full" | "letterbox" | "split";

/** 路线 A：原片音频混音策略 */
export type VideoClipAudioMode = "mute" | "keep" | "duck";

/** 单镜内可串联的子视频片段（适合长口播自动切多段 4~6s AI 镜头） */
export interface VideoSubClip {
  video?: string;
  videoSrc?: string;
  videoUrl?: string;
  startSec?: number;
  endSec?: number;
  playbackRate?: number;
  /** 由 Python ffprobe 自动探测写入的源片段总时长（秒） */
  clipDurationSec?: number;
}

/** 可插拔 AI 视频生成配置（由 Python video_gen.py 在渲染前按需生成并缓存 MP4） */
export interface VideoGenConfig {
  /** 生成后端：gemini（Veo/google-genai）| openai_compat（通用 REST 网关）| command（本地 ComfyUI/自定义命令） */
  provider: "gemini" | "openai_compat" | "command";
  /** 文生视频 / 图生视频提示词 */
  prompt: string;
  /** 可选首帧参考图路径（保持多镜角色一致性，I2V） */
  image?: string;
  /** 输出缓存路径（相对于 spec.json 或绝对路径；已存在时自动复用不重复计费） */
  output?: string;
  /** 期望片段时长（秒，如 5 / 6 / 8） */
  durationSec?: number;
  /** 期望画幅（如 9:16 / 16:9） */
  aspectRatio?: string;
  /** 期望分辨率（Gemini Omni 1.2 Flash 支持 360p / 720p / 1080p / 4k，默认 720p） */
  resolution?: "360p" | "720p" | "1080p" | "4k";
  /** 模型名（默认 gemini-omni-1.2-flash，亦兼容 veo-3.1-generate-001） */
  model?: string;
  /** openai_compat 自定义接口地址 */
  baseUrl?: string;
  /** 读取 API Key 的环境变量名（默认 GEMINI_API_KEY / VIDEO_GEN_API_KEY） */
  apiKeyEnv?: string;
  /** command 后端执行的命令模板，支持 {prompt} {image} {output} {duration} {aspect_ratio} */
  command?: string;
  /** 可选内置 AI 视频风格预设（自动注入 Character DNA 冻结锚点与负向约束） */
  stylePreset?: string;
  /** 可选自定义角色一致锁定句（覆盖 stylePreset 默认角色 DNA） */
  characterLock?: string;
  /** 是否忽略本地缓存强制重新生成 */
  force?: boolean;
}

export interface ComicSfx {
  text: string;
  /** 相对画布水平位置（0~100 百分比，默认 74） */
  x?: number;
  /** 相对画布垂直位置（0~100 百分比，默认 24） */
  y?: number;
  /** 倾角（度，默认 -12） */
  rotate?: number;
  color?: string;
  strokeColor?: string;
  /** 缩放倍率（默认 1.0） */
  scale?: number;
  style?: ComicSfxStyle;
  /** 相对本镜开头的弹出延迟（秒，默认 0.25） */
  delaySec?: number;
}

export interface ComicBubble {
  text: string;
  speaker?: string;
  style?: ComicBubbleStyle;
  /** 相对画布水平位置（0~100 百分比，默认 50） */
  x?: number;
  /** 相对画布垂直位置（0~100 百分比，默认 26） */
  y?: number;
  /** 气泡最大宽度（像素，默认 680） */
  maxWidth?: number;
  /** 气泡尖角朝向 */
  tail?: "left" | "right" | "bottom-left" | "bottom-right" | "none";
  color?: string;
  /** 相对本镜开头的弹出延迟（秒，默认 0.35） */
  delaySec?: number;
}

export interface ComicPanel {
  /** 格内插画/漫画图路径（Python 预处理解析为 imageSrc / imageUrl） */
  image?: string;
  imageSrc?: string;
  imageUrl?: string;
  /** 格内旁白或对话文案 */
  caption?: string;
  /** 格内角色名（可选） */
  speaker?: string;
  /** 格内气泡风格（默认 narration） */
  bubbleStyle?: ComicBubbleStyle;
  /** 格内炸裂拟声词（可选，如 "唰!"） */
  sfx?: string;
  /** 格内局部运镜 */
  motion?: KenBurnsMotion | "shake";
  /** 格内特效（speed_lines / halftone / flash / vignette） */
  effect?: ComicEffectName;
  /** 聚焦时的高亮边框色 */
  accent?: string;
  /** 本格占用的时长权重（默认 1） */
  weight?: number;
}

export type MgIconName =
  | "brain"
  | "robot"
  | "code"
  | "spark"
  | "bolt"
  | "chart"
  | "cloud"
  | "shield"
  | "book"
  | "rocket"
  | "layers"
  | "search"
  | "check"
  | "cross"
  | "warning"
  | "target"
  | "gear"
  | "user"
  | "message";

export interface BarMetric {
  name: string;
  valueLabel: string;
  percent: number;
  color?: string;
}

export interface MgFlowStep {
  title: string;
  desc?: string;
  badge?: string;
  icon?: MgIconName;
  color?: string;
}

export interface MgCompareSide {
  title: string;
  subtitle?: string;
  icon?: MgIconName;
  color?: string;
  positive?: boolean;
  points: string[];
}

export interface MgChatMessage {
  role: "left" | "right";
  sender: string;
  text: string;
  icon?: MgIconName;
  color?: string;
}

export interface MgRingItem {
  label: string;
  percent: number;
  valueLabel?: string;
  sub?: string;
  color?: string;
  icon?: MgIconName;
}

export interface VideoSlide {
  kind?: SlideKind;
  tag?: string;
  title: string;
  subtitle?: string;
  accent?: string;
  footer?: string;

  // --- 基础数据分镜字段 ---
  metricNumber?: number;
  metricSuffix?: string;
  metricLabel?: string;
  bullets?: string[];
  bars?: BarMetric[];

  // --- 方案 1：插画绘本分镜字段 ---
  /** 原始 spec.json 中的本地路径或 URL（由 Python 预处理解析为 imageSrc / imageUrl） */
  image?: string;
  /** Remotion staticFile() 相对路径（预处理自动填充） */
  imageSrc?: string;
  /** 外部 HTTPS 图片 URL（可选） */
  imageUrl?: string;
  /** 插画排版模式：split(上画下字) | poster/full(全幅毛玻璃) | card(画框装裱) */
  layout?: IllustrationLayout;
  /** 镜头运镜效果：zoom_in | zoom_out | pan_left | pan_right | ken_burns | float | none */
  motion?: KenBurnsMotion;
  /** 插画下方一句核心高亮金句（可选） */
  summary?: string;
  /** 插画要点列表（与 bullets 兼容，便于复用图文 spec 写法） */
  points?: string[];

  // --- 方案 2：扁平矢量 MG 科普动画字段 ---
  /** 封面/收尾/辅助装饰矢量图标 */
  icon?: MgIconName;
  /** mg_flow: 流程图步骤列表（建议 3~4 步） */
  steps?: MgFlowStep[];
  /** mg_compare: 左右对比双栏配置 */
  left?: MgCompareSide;
  right?: MgCompareSide;
  vsLabel?: string;
  /** mg_chat: 气泡对话演绎列表（建议 3~4 条） */
  messages?: MgChatMessage[];
  /** mg_rings: 环形进度仪表盘列表（建议 2~4 项） */
  rings?: MgRingItem[];

  // --- 方案 3：2.5D 分层动态漫分镜字段（comic_stage / comic_panels） ---
  /** 远景背景图路径（未填写时回退到 image） */
  bgImage?: string;
  bgImageSrc?: string;
  bgImageUrl?: string;
  /** 中景人物透明立绘路径（PNG/WEBP/SVG，支持视差与独立入场/微动效） */
  charImage?: string;
  charImageSrc?: string;
  charImageUrl?: string;
  /** 前景装饰/特效层透明图路径（如飞溅火花/花瓣/栏杆，反向高速视差） */
  fgImage?: string;
  fgImageSrc?: string;
  fgImageUrl?: string;
  /** 人物层水平对齐：left | center | right */
  charAlign?: "left" | "center" | "right";
  /** 人物层缩放倍率（默认 1.0） */
  charScale?: number;
  /** 人物层垂直偏移（百分比，正数向下，默认 0） */
  charOffsetY?: number;
  /** 人物层入场动效 */
  charEnter?: ComicCharEnter;
  /** 人物层持续微动效 */
  charIdle?: ComicCharIdle;
  /** 2.5D 镜头视差幅度（0~2，默认 1.0） */
  parallaxStrength?: number;
  /** 镜头视觉特效列表（支持 speed_lines / action_lines / shake / flash / vignette / halftone / sparks / petals / rain / snow / cyber） */
  effects?: ComicEffectName[];
  /** 震屏/闪白触发时刻（秒，默认 0.18） */
  impactAtSec?: number;
  /** 震屏强度：light | medium | heavy */
  shakeIntensity?: "light" | "medium" | "heavy";
  /** 漫画拟声词特效列表 */
  sfx?: ComicSfx[];
  /** 漫画对白气泡 / 旁白框列表 */
  bubbles?: ComicBubble[];
  /** 是否开启纯净全屏漫剧模式（隐藏默认顶部进度栏与底部品牌条，只保留字幕与画面） */
  cleanStage?: boolean;
  /** comic_panels: 多格漫画版式 */
  panelLayout?: ComicPanelLayout;
  /** comic_panels: 漫画分格列表（2~4 格） */
  panels?: ComicPanel[];

  // --- 路线 B：2D 角色部件动画与自动对口型分镜字段（puppet_stage） ---
  /** 剧场版式：presenter(科普主讲+信息板) | dialogue(双人情景剧) | stage_full(全屏剧场) */
  stageLayout?: PuppetStageLayout;
  /** 内置矢量舞台背景（未配置 bgImage 时生效） */
  stageBackdrop?: PuppetBackdropPreset;
  /** 登场的 2D 角色列表（1~2 位） */
  actors?: PuppetActor[];
  /** 多轮对话/讲解台词节拍（支持分角色不同 TTS 音色与精确口型同步） */
  beats?: PuppetBeat[];
  /** presenter 模式下的科普白板/知识黑板卡片 */
  board?: PuppetBoard;
  /** 30fps 归一化人声响度包络数组（0~1，由 Python 管线自动提取，用于精准口型同步） */
  audioEnvelope?: number[];

  // --- 路线 A：AI 视频 / 番剧片段合成字段（video_clip） ---
  /** 本地 MP4/MOV/WEBM 路径或远程 URL（由 Python 自动暂存为 videoSrc / videoUrl） */
  video?: string;
  videoSrc?: string;
  videoUrl?: string;
  /** 可选：同一镜内按顺序串联的多段短 AI 镜头（解决长口播单镜头过短问题） */
  clips?: VideoSubClip[];
  /** 可选：AI 视频生成配置（若本地 video 不存在则自动调用对应 provider 生成并缓存） */
  videoGen?: VideoGenConfig;
  /** 片段排版版式：full(全幅沉浸) | letterbox(宽银幕电影信箱) | split(上视频下要点卡) */
  clipLayout?: VideoClipLayout;
  /** 可选：letterbox 视窗画幅比（默认 "16 / 9"，4:3 复古电影素材可设 "4 / 3" 满宽零黑边） */
  clipAspectRatio?: string;
  /** 视频填充模式（默认 full 为 cover，letterbox 为 contain） */
  clipFit?: "cover" | "contain";
  /** 截取视频片段起始秒（默认 0） */
  clipStartSec?: number;
  /** 截取视频片段结束秒（可选） */
  clipEndSec?: number;
  /** 播放倍速（默认 1.0，支持 0.5~2.0 慢动作/快放） */
  playbackRate?: number;
  /** 源片段真实时长（秒，由 Python ffprobe 自动探测写入） */
  clipDurationSec?: number;
  /** 当口播时长大于片段有效时长时是否无缝循环（默认 true） */
  loop?: boolean;
  /** 原片音频控制：mute(默认静音) | keep(保留原声) | duck(口播时压低原声) */
  clipAudio?: VideoClipAudioMode;
  /** 原片音量（0~1，默认 keep=0.85, duck=0.22） */
  clipVolume?: number;

  // --- 方案 B：火柴人与白板一笔画分镜字段（stickman_sketch） ---
  sketchStyle?: StickmanSketchStyle;
  sketchLayout?: StickmanSketchLayout;
  stickmanPose?: StickmanPose;
  stickmanExpression?: StickmanExpression;
  stickmanAccessory?: StickmanAccessory;
  sketchSteps?: StickmanSketchStep[];
  /** 火柴人旁边的手绘旁白气泡或金句卡片 */
  callout?: string;

  // --- 方案 C：Cedar Shed 局部显色卡点分镜字段（cedar_bloom） ---
  /** 第 1 拍局部显色透明 PNG 层（像素级语义抠出，如樱花/红枫/鱼灯/金穹） */
  accentMask1?: string;
  accentMask1Src?: string;
  accentMask1Url?: string;
  /** 第 2 拍次级局部显色透明 PNG 层（倒影/暖光/天际霞色） */
  accentMask2?: string;
  accentMask2Src?: string;
  accentMask2Url?: string;
  /** 第 3 拍第三独立物体显色透明 PNG 层（如红枫/大殿/右岸灯笼/晚霞等逐物点亮） */
  accentMask3?: string;
  accentMask3Src?: string;
  accentMask3Url?: string;
  /** 第 1 拍局部显色触发时刻（秒，默认 0.34） */
  beat1Sec?: number;
  /** 第 2 拍次级显色触发时刻（秒，默认 0.76） */
  beat2Sec?: number;
  /** 第 3 拍第三物体显色触发时刻（秒，可选） */
  beat3Sec?: number;
  /** 第 3 拍全彩弧光漫延触发时刻（秒，默认 1.20） */
  fullBloomAtSec?: number;
  /** 全彩弧光扩张时长（秒，默认 0.62） */
  bloomDurationSec?: number;
  /** 弧光漫延焦点坐标（百分比 0~100） */
  focalX?: number;
  focalY?: number;
  /** 显色流光与分隔细线主色调 */
  bloomColor?: string;
  /** 中上部极简双语排版：英文全大写副标题 */
  englishTitle?: string;
  /** 双语文字明暗极性（默认 light） */
  textPolarity?: "light" | "dark";
  /** 是否绘制「城市弧度」极细光弧线（默认 true） */
  showArcAccent?: boolean;
  /** 是否作为结尾大字定格尾幕（默认 false） */
  isOutro?: boolean;
  /** 全彩完全点亮后的亮度增益（默认 1.08，夜景/深林可温和提升至 1.12~1.18 确保明亮通透） */
  litBrightness?: number;
  /** 背景图裁切焦点（如 "50% 42%"） */
  objectPosition?: string;

  // --- 动效、口播、词级字幕、SFX 音效与时长控制 ---
  transition?: SceneTransition;
  narration?: string;
  audioFile?: string;
  audioSrc?: string;
  audioLeadInSec?: number;
  durationSec?: number;
  /** 预处理采集的语义分句与逐词时间轴 */
  captionCues?: CaptionPhrase[];
  /** 声明式单条 SFX 简写（如 "whoosh" 或 { sound: "ding", atSec: 0.2 }） */
  sound?: string | SfxCueConfig;
  /** 声明式多点位 SFX 触发列表 */
  sfxCues?: Array<string | SfxCueConfig>;
  /** 预处理解析后的 SFX 音频轨列表 */
  sfxTracks?: ResolvedSfxTrack[];
}

export interface AudioResolvedConfig {
  mode: "silent" | "bgm" | "voiceover" | "full";
  bgmSrc?: string;
  bgmVolume?: number;
  bgmDuckVolume?: number;
  voiceVolume?: number;
  showCaptions?: boolean;
  captionStyle?: CaptionStyleName;
}

export type DeckVideoProps = {
  brand?: string;
  theme?: VideoThemeName;
  slides?: VideoSlide[];
  audioResolved?: AudioResolvedConfig;
};

export interface VideoThemePalette {
  isDark: boolean;
  bgColor: string;
  bgImage: string;
  textPrimary: string;
  textSecondary: string;
  textMuted: string;
  surfaceBg: string;
  surfaceBorder: string;
  surfaceShadow: string;
  pillBg: string;
  pillText: string;
  trackBg: string;
  footerBg: string;
  footerText: string;
  captionBg: string;
  captionText: string;
  defaultAccent: string;
}

export const VIDEO_THEMES: Record<VideoThemeName, VideoThemePalette> = {
  editorial_light: {
    isDark: false,
    bgColor: "#F5F7FB",
    bgImage:
      "radial-gradient(circle at 15% 10%, rgba(59,130,246,0.12) 0%, transparent 45%), radial-gradient(circle at 85% 90%, rgba(239,68,68,0.10) 0%, transparent 45%), linear-gradient(rgba(15,23,42,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(15,23,42,0.03) 1px, transparent 1px)",
    textPrimary: "#0F172A",
    textSecondary: "#475569",
    textMuted: "#64748B",
    surfaceBg: "#FFFFFF",
    surfaceBorder: "#E2E8F0",
    surfaceShadow: "0 12px 30px rgba(15,23,42,0.06)",
    pillBg: "#0F172A",
    pillText: "#FFFFFF",
    trackBg: "#E2E8F0",
    footerBg: "#0F172A",
    footerText: "#E2E8F0",
    captionBg: "rgba(15, 23, 42, 0.90)",
    captionText: "#FFFFFF",
    defaultAccent: "#2563EB",
  },
  warm_paper: {
    isDark: false,
    bgColor: "#FAF7F2",
    bgImage:
      "radial-gradient(circle at 18% 12%, rgba(234,88,12,0.11) 0%, transparent 46%), radial-gradient(circle at 84% 88%, rgba(217,119,6,0.09) 0%, transparent 46%), linear-gradient(rgba(120,53,15,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(120,53,15,0.03) 1px, transparent 1px)",
    textPrimary: "#1C1917",
    textSecondary: "#57534E",
    textMuted: "#78716C",
    surfaceBg: "#FFFDF9",
    surfaceBorder: "#E7E5E4",
    surfaceShadow: "0 12px 30px rgba(120,53,15,0.07)",
    pillBg: "#292524",
    pillText: "#FFFBEB",
    trackBg: "#E7E5E4",
    footerBg: "#292524",
    footerText: "#F5F5F4",
    captionBg: "rgba(28, 25, 23, 0.90)",
    captionText: "#FFFBEB",
    defaultAccent: "#EA580C",
  },
  mint_tech: {
    isDark: false,
    bgColor: "#F2FBF8",
    bgImage:
      "radial-gradient(circle at 16% 10%, rgba(16,185,129,0.12) 0%, transparent 46%), radial-gradient(circle at 85% 90%, rgba(14,165,233,0.10) 0%, transparent 46%), linear-gradient(rgba(6,78,59,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(6,78,59,0.03) 1px, transparent 1px)",
    textPrimary: "#064E3B",
    textSecondary: "#334155",
    textMuted: "#64748B",
    surfaceBg: "#FFFFFF",
    surfaceBorder: "#D1FAE5",
    surfaceShadow: "0 12px 30px rgba(6,78,59,0.07)",
    pillBg: "#064E3B",
    pillText: "#ECFDF5",
    trackBg: "#D1FAE5",
    footerBg: "#064E3B",
    footerText: "#D1FAE5",
    captionBg: "rgba(6, 78, 59, 0.92)",
    captionText: "#FFFFFF",
    defaultAccent: "#059669",
  },
  storybook_dark: {
    isDark: true,
    bgColor: "#0B1120",
    bgImage:
      "radial-gradient(circle at 18% 12%, rgba(56,189,248,0.16) 0%, transparent 48%), radial-gradient(circle at 84% 88%, rgba(129,140,248,0.15) 0%, transparent 48%), linear-gradient(rgba(148,163,184,0.05) 1px, transparent 1px), linear-gradient(90deg, rgba(148,163,184,0.05) 1px, transparent 1px)",
    textPrimary: "#F8FAFC",
    textSecondary: "#CBD5E1",
    textMuted: "#94A3B8",
    surfaceBg: "rgba(30, 41, 59, 0.86)",
    surfaceBorder: "rgba(148, 163, 184, 0.24)",
    surfaceShadow: "0 16px 38px rgba(2, 6, 23, 0.45)",
    pillBg: "#38BDF8",
    pillText: "#0B1120",
    trackBg: "rgba(148, 163, 184, 0.22)",
    footerBg: "rgba(15, 23, 42, 0.92)",
    footerText: "#E2E8F0",
    captionBg: "rgba(2, 6, 23, 0.88)",
    captionText: "#F8FAFC",
    defaultAccent: "#38BDF8",
  },
  cyber_tech: {
    isDark: true,
    bgColor: "#060B18",
    bgImage:
      "radial-gradient(circle at 14% 10%, rgba(6,182,212,0.24) 0%, transparent 46%), radial-gradient(circle at 86% 90%, rgba(139,92,246,0.22) 0%, transparent 46%), linear-gradient(rgba(56,189,248,0.08) 1px, transparent 1px), linear-gradient(90deg, rgba(56,189,248,0.08) 1px, transparent 1px)",
    textPrimary: "#F8FAFC",
    textSecondary: "#CBD5E1",
    textMuted: "#94A3B8",
    surfaceBg: "rgba(13, 21, 38, 0.88)",
    surfaceBorder: "rgba(56, 189, 248, 0.34)",
    surfaceShadow: "0 16px 40px rgba(2, 6, 23, 0.62)",
    pillBg: "#0EA5E9",
    pillText: "#04101E",
    trackBg: "rgba(56, 189, 248, 0.20)",
    footerBg: "rgba(10, 17, 34, 0.94)",
    footerText: "#E0F2FE",
    captionBg: "rgba(6, 11, 24, 0.92)",
    captionText: "#F8FAFC",
    defaultAccent: "#38BDF8",
  },
  manga_ink: {
    isDark: true,
    bgColor: "#09090B",
    bgImage:
      "radial-gradient(circle at 20% 15%, rgba(239,68,68,0.22) 0%, transparent 45%), radial-gradient(circle at 82% 88%, rgba(250,204,21,0.16) 0%, transparent 48%), radial-gradient(rgba(255,255,255,0.07) 1.5px, transparent 1.5px)",
    textPrimary: "#FAFAFA",
    textSecondary: "#E4E4E7",
    textMuted: "#A1A1AA",
    surfaceBg: "rgba(24, 24, 27, 0.92)",
    surfaceBorder: "#FAFAFA",
    surfaceShadow: "6px 6px 0px #000000",
    pillBg: "#EF4444",
    pillText: "#FFFFFF",
    trackBg: "rgba(255, 255, 255, 0.20)",
    footerBg: "#18181B",
    footerText: "#FAFAFA",
    captionBg: "rgba(9, 9, 11, 0.92)",
    captionText: "#FEF08A",
    defaultAccent: "#EF4444",
  },
  glass_aurora: {
    isDark: false,
    bgColor: "#F7F9FF",
    bgImage:
      "radial-gradient(circle at 12% 10%, rgba(56,189,248,0.26) 0%, transparent 45%), radial-gradient(circle at 88% 16%, rgba(167,139,250,0.22) 0%, transparent 42%), radial-gradient(circle at 18% 88%, rgba(45,212,191,0.18) 0%, transparent 44%), radial-gradient(circle at 86% 90%, rgba(244,114,182,0.14) 0%, transparent 40%), linear-gradient(rgba(99,102,241,0.032) 1px, transparent 1px), linear-gradient(90deg, rgba(99,102,241,0.032) 1px, transparent 1px)",
    textPrimary: "#0F172A",
    textSecondary: "#334155",
    textMuted: "#64748B",
    surfaceBg: "rgba(255, 255, 255, 0.80)",
    surfaceBorder: "rgba(199, 210, 254, 0.72)",
    surfaceShadow: "0 14px 36px rgba(99, 102, 241, 0.10)",
    pillBg: "#4F46E5",
    pillText: "#FFFFFF",
    trackBg: "rgba(199, 210, 254, 0.45)",
    footerBg: "rgba(15, 23, 42, 0.90)",
    footerText: "#E2E8F0",
    captionBg: "rgba(15, 23, 42, 0.88)",
    captionText: "#FFFFFF",
    defaultAccent: "#4F46E5",
  },
  whiteboard_sketch: {
    isDark: false,
    bgColor: "#FEFEFC",
    bgImage: "radial-gradient(rgba(15,23,42,0.065) 1.2px, transparent 1.2px)",
    textPrimary: "#18181B",
    textSecondary: "#475569",
    textMuted: "#64748B",
    surfaceBg: "#FFFFFF",
    surfaceBorder: "#18181B",
    surfaceShadow: "5px 5px 0px rgba(24, 24, 27, 0.14)",
    pillBg: "#18181B",
    pillText: "#FEFEFC",
    trackBg: "#E4E4E7",
    footerBg: "#18181B",
    footerText: "#FAFAFA",
    captionBg: "rgba(24, 24, 27, 0.90)",
    captionText: "#FEFEFC",
    defaultAccent: "#EA580C",
  },
  chalkboard_dark: {
    isDark: true,
    bgColor: "#0D1117",
    bgImage: "radial-gradient(rgba(255,255,255,0.06) 1.2px, transparent 1.2px)",
    textPrimary: "#F8FAFC",
    textSecondary: "#CBD5E1",
    textMuted: "#94A3B8",
    surfaceBg: "rgba(22, 27, 34, 0.92)",
    surfaceBorder: "rgba(248, 250, 252, 0.55)",
    surfaceShadow: "0 12px 28px rgba(0, 0, 0, 0.45)",
    pillBg: "#F8FAFC",
    pillText: "#0D1117",
    trackBg: "rgba(248, 250, 252, 0.22)",
    footerBg: "rgba(22, 27, 34, 0.95)",
    footerText: "#E2E8F0",
    captionBg: "rgba(13, 17, 23, 0.92)",
    captionText: "#F8FAFC",
    defaultAccent: "#38BDF8",
  },
  retro_crt: {
    isDark: true,
    bgColor: "#071318",
    bgImage:
      "radial-gradient(circle at 50% 42%, rgba(34,211,238,0.14) 0%, rgba(4,12,16,0.96) 82%)",
    textPrimary: "#E0F7FA",
    textSecondary: "#99E2EA",
    textMuted: "#67C3CF",
    surfaceBg: "rgba(8, 30, 38, 0.84)",
    surfaceBorder: "rgba(56, 189, 248, 0.45)",
    surfaceShadow: "0 0 24px rgba(34, 211, 238, 0.16)",
    pillBg: "#0EA5E9",
    pillText: "#04131A",
    trackBg: "rgba(56, 189, 248, 0.22)",
    footerBg: "rgba(6, 22, 28, 0.94)",
    footerText: "#CFFAFE",
    captionBg: "rgba(4, 15, 20, 0.92)",
    captionText: "#E0F7FA",
    defaultAccent: "#22D3EE",
  },
};

export const resolveTheme = (name?: string): VideoThemePalette => {
  if (name && name in VIDEO_THEMES) {
    return VIDEO_THEMES[name as VideoThemeName];
  }
  return VIDEO_THEMES.editorial_light;
};
