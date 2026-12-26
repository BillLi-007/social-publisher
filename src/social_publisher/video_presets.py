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
)

VIDEO_STYLE_PRESET_MAP: dict[str, VideoStylePreset] = {p.name: p for p in VIDEO_STYLE_PRESETS}


def list_video_style_presets() -> list[dict[str, str]]:
    """返回所有内置 AI 视频风格预设的摘要列表，供 CLI 与 Agent 查阅。"""
    return [{"name": p.name, "label": p.label} for p in VIDEO_STYLE_PRESETS]


def resolve_video_prompt(
    prompt: str,
    *,
    style_preset: str = "",
    character_lock: str = "",
) -> str:
    """将用户镜头描述与风格预设的 Character DNA 冻结锚点、环境规范及负向约束拼装为完整提示词。"""
    base_prompt = prompt.strip()
    preset_key = style_preset.strip().lower()
    custom_lock = character_lock.strip()

    if not preset_key and not custom_lock:
        return base_prompt

    parts: list[str] = []
    if preset_key:
        preset = VIDEO_STYLE_PRESET_MAP.get(preset_key)
        if preset is None:
            raise ValueError(
                f"不支持的 videoGen.stylePreset '{style_preset}'，可选：{sorted(VIDEO_STYLE_PRESET_MAP.keys())}"
            )
        parts.append(preset.opener)
        parts.append(f"Character lock: {custom_lock or preset.character_dna}")
        parts.append(f"Setting style: {preset.environment}")
        if base_prompt:
            parts.append(f"Scene & action: {base_prompt}")
        parts.append(f"Negative constraints: {preset.negative}")
        return "\n".join(parts)

    # 仅配置自定义 characterLock 时前置角色锁定句
    return f"Character lock: {custom_lock}\nScene & action: {base_prompt}" if base_prompt else f"Character lock: {custom_lock}"
