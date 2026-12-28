"""AI 视频生成风格预设库（Character DNA 冻结锁 + 画风开场词 + 负向防漂移约束）。

借鉴 doorlessai/stickman-video-director (MIT) 的 Model Engine 提示词合同经验，
将高频无脸科普/故事短片画风沉淀为声明式 stylePreset，避免跨镜头角色变形、多肢与杂乱背景。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class VideoStylePreset:
    """单套 AI 视频风格预设合同。"""

    name: str
    label: str
    opener: str
    character_dna: str
    environment: str
    negative: str


VIDEO_STYLE_PRESETS: tuple[VideoStylePreset, ...] = (
    VideoStylePreset(
        name="stickman_bw_dark",
        label="经典黑底白线极简火柴人（高对比认知科普）",
        opener="2D minimalist white-line stickman animation video on a flat, uniform pitch-black canvas.",
        character_dna=(
            "Show the same consistent white stick figure with a hollow circular head, occasional simple line expressions, "
            "no detailed facial features, no hair, no clothing, stable proportions, connected line limbs, and uniform medium line weight. "
            "Exactly two arms and two legs are visible per figure; each limb appears only in its current pose without ghost arms."
        ),
        environment="Pitch-black flat background with at most three vivid accent colors reserved strictly for props and graphic highlights.",
        negative="no 3D depth, no fog, no gradients, no extra limbs, no photorealistic skin, no speech bubbles, no watermarks.",
    ),
    VideoStylePreset(
        name="stickman_bw_light",
        label="经典白底黑线极简火柴人（极简逻辑解说）",
        opener="2D minimalist black-line stickman animation video on a flat, digitally pure-white canvas.",
        character_dna=(
            "Show the same consistent black stick figure with a hollow circular head, occasional simple line expressions, "
            "no detailed facial features, no hair, no clothing, stable proportions, connected line limbs, and uniform medium line weight. "
            "Exactly two arms and two legs are visible per figure; each limb appears only in its current pose."
        ),
        environment="Flat pure-white canvas with clean accent colors used only for key props and diagrams.",
        negative="no paper tint, no gray shadows, no bloom, no 3D CGI, no extra limbs, no speech bubbles, no dialogue text boxes.",
    ),
    VideoStylePreset(
        name="modern_beanie_tech",
        label="红帽黄衣极简科技棚（AI 工具 / 方法论解说）",
        opener="2D stickman vector-animated video with smooth clean lines and vibrant colors.",
        character_dna=(
            "A minimalist 2D animated stick figure wearing a bright red ribbed beanie (smooth rounded knit, no pom-pom) "
            "and a yellow t-shirt, with a round white head, minimal dot eyes, and slender black stick limbs and shorts."
        ),
        environment=(
            "In a bright high-key white minimalist studio space with subtle light-gray perspective floor grid lines "
            "and sleek glowing cyan and electric-blue glass holographic UI elements."
        ),
        negative=(
            "strictly minimalist studio aesthetic, no circuit board textures, no sci-fi wall panels, no spaceship corridors, "
            "no cracked concrete, no photorealistic faces, no bug-eyes, no pom-pom, no speech bubbles."
        ),
    ),
    VideoStylePreset(
        name="modern_beanie_story",
        label="红帽黄衣彩色故事短片（个人成长 / 叙事钩子）",
        opener="2D stickman vector-animated storytelling video with flat cel-shaded cartoon scenery.",
        character_dna=(
            "A minimalist 2D animated stick figure wearing a bright red ribbed beanie (smooth rounded knit, no pom-pom) "
            "and a yellow t-shirt, with a round white head, simple expressive dot eyes, and slender black stick limbs."
        ),
        environment=(
            "Flat 2D cel-shaded vector scenery with clean black ink outlines, solid color blocks, "
            "and warm expressive environmental lighting suited to the story location."
        ),
        negative="no photorealistic live-action footage, no 3D CGI uncanny models, no chaotic line glitches, no speech bubbles.",
    ),
    VideoStylePreset(
        name="cozy_story",
        label="治愈系卡通故事风（职场 / 日常共鸣叙事）",
        opener="Warm 2D hand-crafted cartoon storytelling animation video with gentle atmospheric lighting.",
        character_dna=(
            "Minimalist expressive character with a white filled round head, slim torso, dark stick limbs, "
            "and simple warm cartoon facial expressions with consistent proportions across shots."
        ),
        environment="Colorful cozy 2D illustrated everyday location with readable foreground props and clean composition.",
        negative="no photorealistic human skin, no horror distortion, no extra limbs, no text overlays or speech bubbles.",
    ),
    VideoStylePreset(
        name="historical_cartoon",
        label="历史手绘卡通风（历史科普 / 文明故事）",
        opener="2D painterly historical cartoon animation video with clean cel shading and crisp ink outlines.",
        character_dna=(
            "Expressive stick-figure character with a white filled round head, short white neck, solid black oval eyes, "
            "thin black exposed limbs, small solid black mitten-shaped palms, wearing era-accurate historical costume."
        ),
        environment="Rich painted historical architecture and landscape matching the story era with readable wide-to-medium framing.",
        negative="no individual realistic fingers, no white gloves, no modern anachronisms, no photorealistic CGI, no speech bubbles.",
    ),
    VideoStylePreset(
        name="rubber_hose",
        label="1930s 复古橡皮管动画风（趣味节奏 / 复古创意）",
        opener="1930s vintage rubber-hose 2D ink-and-paint animation video with bouncy squash-and-stretch motion.",
        character_dna=(
            "Thin-line retro cartoon hero with expressive pie-cut eyes, flexible curved rubber-hose arms and legs, "
            "consistent silhouette and playful rhythmic acting."
        ),
        environment="Hand-painted 1930s watercolor cartoon background with subtle vintage film grain and warm sepia-cream palette.",
        negative="no modern 3D plastic shading, no stiff static poses, no photorealism, no UI text boxes.",
    ),
    VideoStylePreset(
        name="paper_stop_motion",
        label="手工剪纸定格动画风（温暖哲思 / 创意手作）",
        opener="Tactile 2D layered paper-cutout stop-motion animation video at charming stepped frame cadence.",
        character_dna=(
            "Hand-cut textured paper character figure with crisp paper edges, soft real drop shadows between paper layers, "
            "and consistent miniature craft proportions."
        ),
        environment="Layered craft-paper diorama stage lit by soft overhead tabletop studio light with visible matte paper fibers.",
        negative="no glossy digital 3D metal, no smooth CGI motion blur, no photorealistic human actors, no text watermarks.",
    ),
    VideoStylePreset(
        name="realistic_micro_portrait",
        label="写实微生理档（10s 内近景特写 / 自拍 / 微表情）",
        opener=(
            "Photorealistic single-take continuous live-action video shot on natural handheld or tripod 24mm–35mm lens, "
            "real-time 1x speed, all left/right directions described strictly from viewer's perspective."
        ),
        character_dna=(
            "Preserve consistent bone structure, natural skin pores, subtle under-eye shadow, and fixed wardrobe anchor details "
            "throughout the shot; animate natural human motion order (eyes move first, eyelids follow slightly behind, head turns next, "
            "hair and fabric settle last with slight physical lag) with irregular natural blink intervals."
        ),
        environment=(
            "Authentic practical lighting with clear key-light direction and color temperature, preserved shadow detail, "
            "subtle low-light sensor grain, and mild motion blur on fast gestures without artificial HDR sharpening."
        ),
        negative=(
            "no face drift, no plastic airbrushed wax skin, no extra fingers, no disappearing wardrobe anchors, "
            "no unrequested jump cuts, no digital zoom, no slow motion, no text, no subtitles, no watermarks, no logos, no borders."
        ),
    ),
    VideoStylePreset(
        name="realistic_action_beat",
        label="写实强动词档（全身动作 / 变装卡点 / 产品展示 / 多段接续）",
        opener=(
            "Photorealistic high-energy live-action video at strict real-time 1x speed (no accidental slow motion), "
            "prioritizing clear physical body trajectory, beat-accurate transitions, and full subject framing from viewer's perspective."
        ),
        character_dna=(
            "Strictly lock the same subject identity, hairstyle, garment silhouette, fabric texture, and 2–3 fixed wardrobe anchors "
            "across all segments; keep head-to-toe framing intact without accidental cropping during dynamic movement."
        ),
        environment=(
            "Clean clutter-free real-world backdrop without large corner mirrors that cause unsynchronized reflections, "
            "consistent directional practical light, authentic smartphone/cinema sensor grain, and crisp motion blur on fast turns."
        ),
        negative=(
            "no face swapping, no extra limbs or fingers, no floating or morphing small handbags/props, no mirror clone artifacts, "
            "no foot sliding, no head/feet cropping, no plastic over-smoothing, no slow motion, no text, no subtitles, no watermarks, no logos."
        ),
    ),
)

VIDEO_STYLE_PRESET_MAP: dict[str, VideoStylePreset] = {p.name: p for p in VIDEO_STYLE_PRESETS}

# 角色三视图设定卡防污染约束（使用 characterSheet 多图参考时自动注入）
CHARACTER_SHEET_ANTI_GRID_CONSTRAINT = (
    "Use the character reference sheet strictly for identity, hairstyle, outfit construction, and color palette consistency; "
    "render one seamless single live scene ONLY—never reproduce turnaround grid lines, split panels, floating invisible mannequins, "
    "color swatch bars, or text annotations from the sheet."
)

# 抽象空洞词 -> 物理/摄影可执行指令翻译对照表（供 linter 质检与 Agent 改写）
VAGUE_VIDEO_PROMPT_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("高级感", "电影级画质", "电影质感", "cinematic quality", "high-end look"),
        "建议替换为具体摄影参数：如「35mm 景深衰减、单侧柔窗光、中性略冷白平衡、暗部保留细节与轻微高感颗粒」",
    ),
    (
        ("氛围感十足", "氛围感拉满", "唯美动人", "唯美画面", "stunning atmosphere"),
        "建议替换为具体光色与物理细节：如「黄昏蓝灰窗光叠加 3200K 暖黄灯、微风带起颊边碎发、背景浅散景光斑」",
    ),
    (
        ("绝美", "精致五官", "网红脸", "盛世美颜", "gorgeous face"),
        "建议替换为具体骨相/特征锚点：如「柔和鹅蛋脸、自然卧蚕、直窄鼻梁、保留自然毛孔与固定穿搭小锚点」",
    ),
    (
        ("动作流畅", "张力很强", "丝滑动作", "smooth motion"),
        "建议替换为具体动词与倍速：如「实时 1 倍速无慢放、跨步重心落地、干脆顿点接转身甩发、快动作带轻动态拖影」",
    ),
    (
        ("超写实8k", "超写实 8k", "8k画质", "8k超清", "真实感强", "ultra realistic 8k", "4k 60fps"),
        "勿盲堆超出视频模型原生上限的画质词，建议改为「自然直出质感、可见皮肤/材质微纹理、轻高感颗粒、禁 HDR 过度锐化」",
    ),
)


def list_video_style_presets() -> list[dict[str, str]]:
    """返回所有内置 AI 视频风格预设的摘要列表，供 CLI 与 Agent 查阅。"""
    return [{"name": p.name, "label": p.label} for p in VIDEO_STYLE_PRESETS]


def detect_vague_video_prompt_terms(prompt: str) -> list[dict[str, str]]:
    """检出视频提示词中模型难以执行的抽象夸奖词，并返回物理摄影替换建议。"""
    text = str(prompt or "").strip()
    if not text:
        return []
    lowered = text.lower()
    hits: list[dict[str, str]] = []
    for keywords, suggestion in VAGUE_VIDEO_PROMPT_RULES:
        matched = [kw for kw in keywords if kw.lower() in lowered]
        if matched:
            hits.append({"matched": ", ".join(matched), "suggestion": suggestion})
    return hits


def resolve_video_prompt(
    prompt: str,
    *,
    style_preset: str = "",
    character_lock: str = "",
    camera_lock: str = "",
    sound_layer: str = "",
    has_character_sheet: bool = False,
    negative_extra: str = "",
) -> str:
    """将镜头描述与风格预设、角色锁、机位坐标锁、声音层、设定卡防网格约束拼装为完整提示词。"""
    base_prompt = prompt.strip()
    preset_key = style_preset.strip().lower()
    custom_lock = character_lock.strip()
    cam_lock = camera_lock.strip()
    snd_layer = sound_layer.strip()
    extra_neg = negative_extra.strip()

    if not any((preset_key, custom_lock, cam_lock, snd_layer, has_character_sheet, extra_neg)):
        return base_prompt

    parts: list[str] = []
    negative_parts: list[str] = []

    if preset_key:
        preset = VIDEO_STYLE_PRESET_MAP.get(preset_key)
        if preset is None:
            raise ValueError(
                f"不支持的 videoGen.stylePreset '{style_preset}'，可选：{sorted(VIDEO_STYLE_PRESET_MAP.keys())}"
            )
        parts.append(preset.opener)
        parts.append(f"Character lock: {custom_lock or preset.character_dna}")
        parts.append(f"Setting style: {preset.environment}")
        negative_parts.append(preset.negative)
    elif custom_lock:
        parts.append(f"Character lock: {custom_lock}")

    if has_character_sheet:
        parts.append(f"Character sheet rule: {CHARACTER_SHEET_ANTI_GRID_CONSTRAINT}")
    if cam_lock:
        parts.append(f"Camera & framing lock: {cam_lock}")
    if base_prompt:
        parts.append(f"Scene & action: {base_prompt}")
    if snd_layer:
        parts.append(f"Audio & rhythm layer: {snd_layer}")

    if extra_neg:
        negative_parts.append(extra_neg)
    if negative_parts:
        parts.append(f"Negative constraints: {'; '.join(negative_parts)}")

    return "\n".join(parts)
