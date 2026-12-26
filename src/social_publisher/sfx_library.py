"""零版权程序化短视频 SFX 音效库与触发点解析模块。

设计目标：
1. 纯数学波形合成 12 种短视频高频叙事音效（缓存至 video-studio/public/sfx/*.wav），
   零外部版权争议、零仓库大文件体积膨胀、完全离线可用。
2. 同时兼容用户传入自定义本地 .wav/.mp3/.ogg 音效路径，统一暂存至 Remotion public 临时目录。
3. 支持在 spec.json 中通过 slide.sfxCues / slide.sound / beats[].sound 或 audio.autoSfx 声明式触发。
"""

from __future__ import annotations

import math
import random
import shutil
import struct
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BUILTIN_SFX_DIR = PROJECT_ROOT / "video-studio" / "public" / "sfx"
SUPPORTED_SFX_EXTS = {".wav", ".mp3", ".ogg", ".m4a"}
SAMPLE_RATE = 44100


@dataclass(frozen=True)
class BuiltinSfxSpec:
    """内置程序化 SFX 元信息。"""

    name: str
    description: str
    default_volume: float


BUILTIN_SFX_SPECS: tuple[BuiltinSfxSpec, ...] = (
    BuiltinSfxSpec("pop", "轻快气泡弹出音（卡片/要点/气泡入场）", 0.50),
    BuiltinSfxSpec("tap", "清脆白板轻敲/点击音（步骤推进/打勾）", 0.48),
    BuiltinSfxSpec("chime", "明快双音叮声（关键结论/数据高亮）", 0.52),
    BuiltinSfxSpec("whoosh", "丝滑镜头扫风声（场景转场/大幅动作）", 0.45),
    BuiltinSfxSpec("paper", "手绘纸张翻页摩擦声（白板翻页/手绘切换）", 0.46),
    BuiltinSfxSpec("sketch", "白板马克笔短促书写声（一笔画入场）", 0.40),
    BuiltinSfxSpec("ding", "高音灵感叮咚（灯泡点亮/灵光一现）", 0.55),
    BuiltinSfxSpec("impact", "低沉重击强调音（反转/冲击转场）", 0.62),
    BuiltinSfxSpec("boing", "轻喜剧弹簧弹跳音（搞笑/火柴人反转）", 0.52),
    BuiltinSfxSpec("buzz", "反面提示低嗡声（踩坑/对比叉号）", 0.44),
    BuiltinSfxSpec("tick", "清脆时钟滴答声（倒计时/紧迫节奏）", 0.45),
    BuiltinSfxSpec("success", "温暖上升和弦（总结/成功达成）", 0.52),
)

BUILTIN_SFX_MAP: dict[str, BuiltinSfxSpec] = {spec.name: spec for spec in BUILTIN_SFX_SPECS}

# 常用中文拟声词或语义别名到内置 SFX 名称的映射
SFX_ALIAS_MAP: dict[str, str] = {
    "叮": "ding",
    "叮!": "ding",
    "叮！": "ding",
    "咚": "impact",
    "轰": "impact",
    "砰": "impact",
    "唰": "whoosh",
    "嗖": "whoosh",
    "咔": "tap",
    "哒": "tap",
    "啵": "pop",
    "哇": "chime",
    "duang": "boing",
    "flip": "paper",
    "draw": "sketch",
    "click": "tap",
    "error": "buzz",
}


def list_builtin_sfx() -> list[dict[str, Any]]:
    """返回所有内置程序化 SFX 的清单字典，供 CLI 与 Agent 查阅。"""
    return [
        {"name": spec.name, "description": spec.description, "default_volume": spec.default_volume}
        for spec in BUILTIN_SFX_SPECS
    ]


def _write_mono_wav(wav_path: Path, samples: list[float], sample_rate: int = SAMPLE_RATE) -> None:
    """将归一化单声道浮点波形 [-1.0, 1.0] 写入 16-bit PCM WAV 文件。"""
    frames = bytearray()
    for s in samples:
        clamped = max(-0.95, min(0.95, s))
        frames.extend(struct.pack("<h", int(clamped * 32767)))
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(frames)


def _synth_sfx_samples(name: str, sample_rate: int = SAMPLE_RATE) -> list[float]:
    """按音效名称合成短促干净、无爆音的程序化音频波形。"""
    rng = random.Random(f"social-pub-sfx-{name}")

    if name == "pop":
        dur = 0.14
        n = int(dur * sample_rate)
        phase = 0.0
        out: list[float] = []
        for i in range(n):
            t = i / sample_rate
            freq = 320.0 + 540.0 * math.exp(-t * 28.0)
            phase += 2.0 * math.pi * freq / sample_rate
            env = min(1.0, t / 0.006) * math.exp(-t * 26.0)
            out.append(0.75 * env * math.sin(phase))
        return out

    if name == "tap":
        dur = 0.09
        n = int(dur * sample_rate)
        out = []
        lp = 0.0
        for i in range(n):
            t = i / sample_rate
            env = math.exp(-t * 58.0)
            noise = rng.uniform(-1.0, 1.0)
            lp = lp * 0.55 + noise * 0.45
            tone = math.sin(2.0 * math.pi * 1350.0 * t) * 0.5 + math.sin(2.0 * math.pi * 2400.0 * t) * 0.25
            out.append(0.78 * env * (tone * 0.72 + lp * 0.35))
        return out

    if name == "chime":
        dur = 0.55
        n = int(dur * sample_rate)
        out = []
        for i in range(n):
            t = i / sample_rate
            s1 = math.exp(-t * 7.5) * math.sin(2.0 * math.pi * 880.0 * t)
            t2 = max(0.0, t - 0.09)
            s2 = (math.exp(-t2 * 6.0) * math.sin(2.0 * math.pi * 1318.51 * t2)) if t >= 0.09 else 0.0
            fade_in = min(1.0, t / 0.008)
            out.append(0.55 * fade_in * (s1 * 0.65 + s2 * 0.80))
        return out

    if name == "whoosh":
        dur = 0.36
        n = int(dur * sample_rate)
        out = []
        lp1 = 0.0
        lp2 = 0.0
        for i in range(n):
            t = i / sample_rate
            p = t / dur
            # 先快升后柔降的带通扫风感
            env = math.sin(math.pi * p) ** 1.4
            alpha = 0.04 + 0.28 * math.sin(math.pi * p)
            white = rng.uniform(-1.0, 1.0)
            lp1 += alpha * (white - lp1)
            lp2 += (alpha * 0.45) * (lp1 - lp2)
            band = lp1 - lp2
            out.append(min(0.9, band * env * 2.8))
        return out

    if name == "paper":
        dur = 0.28
        n = int(dur * sample_rate)
        out = []
        prev = 0.0
        lp = 0.0
        for i in range(n):
            t = i / sample_rate
            p = t / dur
            env = (math.sin(math.pi * p) ** 1.2) * (0.75 + 0.25 * math.sin(2.0 * math.pi * 24.0 * t))
            white = rng.uniform(-1.0, 1.0)
            hp = white - prev * 0.82
            prev = white
            lp = lp * 0.65 + hp * 0.35
            out.append(lp * env * 0.85)
        return out

    if name == "sketch":
        dur = 0.34
        n = int(dur * sample_rate)
        out = []
        prev = 0.0
        lp = 0.0
        for i in range(n):
            t = i / sample_rate
            p = t / dur
            # 模拟马克笔在白板上连续起落两小笔的轻沙沙声
            stroke_mod = 0.55 + 0.45 * abs(math.sin(math.pi * p * 2.5))
            env = min(1.0, t / 0.02, (dur - t) / 0.04) * stroke_mod
            white = rng.uniform(-1.0, 1.0)
            hp = white - prev * 0.72
            prev = white
            lp = lp * 0.72 + hp * 0.28
            squeak = 0.07 * math.sin(2.0 * math.pi * (2150.0 + 380.0 * math.sin(18.0 * t)) * t)
            out.append((lp * 0.62 + squeak) * env)
        return out

    if name == "ding":
        dur = 0.65
        n = int(dur * sample_rate)
        out = []
        for i in range(n):
            t = i / sample_rate
            fade_in = min(1.0, t / 0.005)
            val = (
                math.exp(-t * 5.2) * math.sin(2.0 * math.pi * 1567.98 * t)
                + 0.42 * math.exp(-t * 8.5) * math.sin(2.0 * math.pi * 3135.96 * t)
                + 0.16 * math.exp(-t * 14.0) * math.sin(2.0 * math.pi * 4703.94 * t)
            )
            out.append(0.55 * fade_in * val)
        return out

    if name == "impact":
        dur = 0.42
        n = int(dur * sample_rate)
        phase = 0.0
        out = []
        lp = 0.0
        for i in range(n):
            t = i / sample_rate
            freq = 44.0 + 135.0 * math.exp(-t * 18.0)
            phase += 2.0 * math.pi * freq / sample_rate
            body = math.exp(-t * 8.0) * math.sin(phase)
            white = rng.uniform(-1.0, 1.0)
            lp = lp * 0.75 + white * 0.25
            punch = math.exp(-t * 34.0) * lp * 0.7
            out.append(min(0.92, (body * 0.85 + punch) * min(1.0, t / 0.003)))
        return out

    if name == "boing":
        dur = 0.42
        n = int(dur * sample_rate)
        phase = 0.0
        out = []
        for i in range(n):
            t = i / sample_rate
            freq = 210.0 + 260.0 * (1.0 - math.exp(-t * 9.0)) + 48.0 * math.sin(2.0 * math.pi * 19.0 * t) * math.exp(-t * 4.5)
            phase += 2.0 * math.pi * freq / sample_rate
            env = min(1.0, t / 0.008) * math.exp(-t * 5.8)
            out.append(0.72 * env * math.sin(phase))
        return out

    if name == "buzz":
        dur = 0.28
        n = int(dur * sample_rate)
        out = []
        for i in range(n):
            t = i / sample_rate
            env = min(1.0, t / 0.01, (dur - t) / 0.04) * math.exp(-t * 3.5)
            # 柔和方波式双频低嗡（不刺耳）
            s = (
                math.sin(2.0 * math.pi * 165.0 * t)
                + 0.45 * math.sin(2.0 * math.pi * 233.0 * t)
                + 0.25 * math.sin(2.0 * math.pi * 495.0 * t)
            )
            out.append(0.45 * env * s)
        return out

    if name == "tick":
        dur = 0.07
        n = int(dur * sample_rate)
        out = []
        for i in range(n):
            t = i / sample_rate
            env = math.exp(-t * 90.0)
            val = math.sin(2.0 * math.pi * 2200.0 * t) + 0.5 * math.sin(2.0 * math.pi * 3900.0 * t)
            out.append(0.60 * env * val)
        return out

    # 默认 success：C5-E5-G5 明快上升三音和弦
    dur = 0.68
    n = int(dur * sample_rate)
    notes = ((0.0, 523.25), (0.08, 659.25), (0.16, 783.99))
    out = []
    for i in range(n):
        t = i / sample_rate
        val = 0.0
        for onset, freq in notes:
            if t >= onset:
                dt = t - onset
                env = min(1.0, dt / 0.01) * math.exp(-dt * 4.8)
                val += 0.36 * env * (math.sin(2.0 * math.pi * freq * dt) + 0.2 * math.sin(4.0 * math.pi * freq * dt))
        out.append(val)
    return out


def ensure_builtin_sfx(name: str) -> Path:
    """确保指定名称的内置 SFX WAV 文件已生成并缓存，返回其绝对路径。"""
    norm = SFX_ALIAS_MAP.get(name.strip().lower(), name.strip().lower())
    if norm not in BUILTIN_SFX_MAP:
        raise ValueError(f"未知内置 SFX '{name}'，可选：{sorted(BUILTIN_SFX_MAP.keys())}")
    wav_path = BUILTIN_SFX_DIR / f"{norm}.wav"
    if not wav_path.is_file():
        samples = _synth_sfx_samples(norm)
        _write_mono_wav(wav_path, samples)
    return wav_path


def resolve_sfx_src(
    raw_sound: str,
    spec_dir: Path,
    temp_dir: Path,
    job_id: str,
    stem: str,
) -> tuple[str, float] | None:
    """解析音效名或本地音频文件路径，返回 (Remotion staticFile 相对路径, 默认音量)。"""
    key = raw_sound.strip()
    if not key:
        return None

    mapped = SFX_ALIAS_MAP.get(key.lower(), key.lower())
    if mapped in BUILTIN_SFX_MAP:
        wav_path = ensure_builtin_sfx(mapped)
        return f"sfx/{wav_path.name}", BUILTIN_SFX_MAP[mapped].default_volume

    raw_path = Path(key)
    src = raw_path if raw_path.is_absolute() else (spec_dir / raw_path).resolve()
    if not src.is_file():
        return None
    ext = src.suffix.lower()
    if ext not in SUPPORTED_SFX_EXTS:
        raise ValueError(f"不支持的自定义 SFX 格式 '{ext}'，可选：{sorted(SUPPORTED_SFX_EXTS)}")
    dst = temp_dir / f"{stem}{ext}"
    shutil.copy2(src, dst)
    return f"_render_audio/{job_id}/{dst.name}", 0.55


def resolve_slide_sfx_tracks(
    slide: dict[str, Any],
    slide_idx: int,
    spec_dir: Path,
    temp_dir: Path,
    job_id: str,
    *,
    auto_sfx: bool = False,
    sfx_volume_scale: float = 1.0,
) -> list[dict[str, Any]]:
    """汇总并解析单页分镜的全部 SFX 触发轨（显式 sfxCues / sound + beats[].sound + 可选 autoSfx）。"""
    tracks: list[dict[str, Any]] = []
    scale = max(0.0, min(2.0, float(sfx_volume_scale)))

    def _append_cue(raw_sound: Any, at_sec: float, vol_override: Any, tag: str) -> None:
        if not raw_sound:
            return
        resolved = resolve_sfx_src(
            str(raw_sound),
            spec_dir,
            temp_dir,
            job_id,
            f"slide-{slide_idx + 1:02d}-sfx-{tag}",
        )
        if not resolved:
            return
        src, default_vol = resolved
        vol = float(vol_override) if vol_override is not None else default_vol
        tracks.append(
            {
                "src": src,
                "atSec": round(max(0.0, float(at_sec)), 3),
                "volume": round(max(0.0, min(1.0, vol * scale)), 3),
            }
        )

    # 1. 简写字段 slide.sound（支持字符串 "whoosh" 或对象 {"sound": "ding", "atSec": 0.2}）
    raw_single = slide.get("sound")
    if isinstance(raw_single, str) and raw_single.strip():
        _append_cue(raw_single, 0.08, None, "main")
    elif isinstance(raw_single, dict):
        _append_cue(
            raw_single.get("sound") or raw_single.get("name"),
            float(raw_single.get("atSec") or 0.08),
            raw_single.get("volume"),
            "main",
        )

    # 2. 显式多点位音效列表 slide.sfxCues
    cues = slide.get("sfxCues")
    if isinstance(cues, list):
        for c_idx, cue in enumerate(cues):
            if isinstance(cue, str) and cue.strip():
                _append_cue(cue, 0.1 + c_idx * 0.4, None, f"c{c_idx + 1}")
            elif isinstance(cue, dict):
                _append_cue(
                    cue.get("sound") or cue.get("name") or cue.get("file"),
                    float(cue.get("atSec") if cue.get("atSec") is not None else 0.1),
                    cue.get("volume"),
                    f"c{c_idx + 1}",
                )

    # 3. 对话/节拍级音效 beats[].sound 或中文拟声词自动匹配（同时兼容 puppet_stage / stickman_sketch）
    lead_in = float(slide.get("audioLeadInSec") or 0.25)
    beats = slide.get("beats")
    if isinstance(beats, list):
        for b_idx, beat in enumerate(beats):
            if not isinstance(beat, dict):
                continue
            b_sound = beat.get("sound") or (beat.get("sfx") if auto_sfx else None)
            if not b_sound:
                continue
            start_sec = float(beat.get("startSec") or 0.0)
            _append_cue(b_sound, lead_in + start_sec, beat.get("soundVolume"), f"b{b_idx + 1}")

    # 4. 可选 autoSfx 智能补全：仅当本页未显式配任何音效时，按分镜类型与转场补足克制的拟真声效
    if auto_sfx and not tracks:
        kind = str(slide.get("kind") or "bullets").strip().lower()
        transition = str(slide.get("transition") or "fade").strip().lower()
        if transition in ("slash", "impact"):
            _append_cue("impact", 0.04, 0.45, "auto-tr")
        elif transition in ("slide_up", "wipe_left", "zoom"):
            _append_cue("whoosh", 0.04, 0.36, "auto-tr")

        if kind == "stickman_sketch":
            _append_cue("sketch", 0.16, 0.34, "auto-kind")
            steps = slide.get("sketchSteps")
            if isinstance(steps, list) and len(steps) >= 2:
                dur = float(slide.get("durationSec") or 4.0)
                for s_idx in range(1, min(len(steps), 4)):
                    ratio = s_idx / len(steps)
                    _append_cue("tap", max(0.3, dur * ratio * 0.85), 0.30, f"auto-step-{s_idx}")
        elif kind in ("mg_flow", "mg_compare", "mg_chat", "mg_rings"):
            _append_cue("pop", 0.18, 0.38, "auto-kind")
        elif kind == "outro":
            _append_cue("success", 0.15, 0.42, "auto-kind")
        elif kind == "cover":
            _append_cue("chime", 0.12, 0.40, "auto-kind")

    return tracks
