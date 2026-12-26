"""小红书动画短视频音频编排模块（AI 中文口播旁白 + 自动对齐时长 + 免版权 BGM 铺底）。

支持 4 种按需切换的音频模式（可通过 spec.json 的 audio.mode 或 CLI --audio-mode 指定）：
- silent    : 纯静音画面（适合发小红书后直接叠加平台官方热门音乐）
- bgm       : 仅铺底背景音乐（内置无版权轻音乐或自定义 MP3，带淡入淡出）
- voiceover : 仅 AI 中文口播旁白（无 BGM，最适合口播+小红书官方热歌组合）
- full      : AI 中文口播旁白 + BGM 自动闪避（有口播自动压低 BGM，且画面时长自动对齐口播）
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import shutil
import struct
import subprocess
import uuid
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
VIDEO_STUDIO_DIR = PROJECT_ROOT / "video-studio"
PUBLIC_DIR = VIDEO_STUDIO_DIR / "public"
BUILTIN_BGM_DIR = PUBLIC_DIR / "bgm"
RENDER_AUDIO_ROOT = PUBLIC_DIR / "_render_audio"

VALID_AUDIO_MODES = ("silent", "bgm", "voiceover", "full")
SUPPORTED_SLIDE_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"
DEFAULT_RATE = "+6%"


@dataclass(frozen=True)
class PreparedAudioJob:
    """一次 Remotion 渲染的音频与插画素材预处理产物与清理句柄。"""

    resolved_props_path: Path
    temp_audio_dir: Path
    audio_mode: str
    total_duration_sec: float
    voice_clips: list[str]
    bgm_src: str
    image_clips: list[str] = field(default_factory=list)

    def cleanup(self) -> None:
        """渲染完成后清理临时音频与 props 目录，保持工程干净。"""
        if self.temp_audio_dir.exists():
            shutil.rmtree(self.temp_audio_dir, ignore_errors=True)
        if self.resolved_props_path.exists():
            try:
                self.resolved_props_path.unlink()
            except OSError:
                pass


def find_bundled_binary(name: str) -> str:
    """定位系统 PATH 或 Remotion 内置的 ffmpeg / ffprobe 可执行文件。"""
    direct = shutil.which(name) or shutil.which(f"{name}.exe")
    if direct:
        return direct

    remotion_root = VIDEO_STUDIO_DIR / "node_modules" / "@remotion"
    if remotion_root.is_dir():
        for exe in remotion_root.rglob(f"{name}.exe"):
            if exe.is_file():
                return str(exe)
        for exe in remotion_root.rglob(name):
            if exe.is_file():
                return str(exe)
    raise FileNotFoundError(f"未找到 {name}，请确认已安装 video-studio 依赖或系统 ffmpeg")


def probe_audio_duration(audio_path: Path) -> float:
    """使用 ffprobe 精确读取 MP3/WAV 音频时长（秒）。"""
    ffprobe = find_bundled_binary("ffprobe")
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"读取音频时长失败 ({audio_path}): {proc.stderr.strip()}")
    return float(proc.stdout.strip())


def _synth_ambient_wav(wav_path: Path, *, style: str, duration_sec: float = 16.0, sample_rate: int = 44100) -> None:
    """合成柔和、干净、零版权的循环轻音乐纯音轨 WAV（无需外部素材）。"""
    total_samples = int(duration_sec * sample_rate)
    # 四小节和弦进行（温暖现代电钢 / 轻科技合成器）
    if style == "lofi":
        chords = [
            (261.63, 329.63, 392.00, 493.88),  # Cmaj7
            (220.00, 261.63, 329.63, 392.00),  # Am7
            (174.61, 220.00, 261.63, 329.63),  # Fmaj7
            (196.00, 246.94, 293.66, 392.00),  # G6
        ]
        bpm = 84.0
    else:
        # tech-pulse：轻科技感清爽脉动和弦
        chords = [
            (220.00, 261.63, 329.63, 440.00),  # Am
            (174.61, 261.63, 349.23, 440.00),  # F
            (261.63, 329.63, 392.00, 523.25),  # C
            (196.00, 246.94, 392.00, 493.88),  # G
        ]
        bpm = 104.0

    beat_sec = 60.0 / bpm
    bar_sec = duration_sec / len(chords)

    frames = bytearray()
    for i in range(total_samples):
        t = i / sample_rate
        chord_idx = int(t / bar_sec) % len(chords)
        local_t = t % bar_sec
        freqs = chords[chord_idx]

        # 柔和和弦包络（起音圆润，绝无爆音）
        attack = min(1.0, local_t / 0.12)
        release = min(1.0, (bar_sec - local_t) / 0.18)
        env = attack * release

        pad = 0.0
        for fi, f in enumerate(freqs):
            # 基频 + 极淡二次泛音，柔和温暖
            weight = 0.22 if fi < 2 else 0.15
            pad += weight * (math.sin(2.0 * math.pi * f * t) + 0.18 * math.sin(4.0 * math.pi * f * t))

        # 轻柔节拍脉动（每拍一个极轻的高音点缀或柔和底鼓）
        beat_pos = t % beat_sec
        pulse_env = math.exp(-beat_pos * (14.0 if style == "tech" else 9.0))
        root_bass = freqs[0] * 0.5
        bass = 0.18 * pulse_env * math.sin(2.0 * math.pi * root_bass * t)

        # 轻盈分解琶音（每半拍换一个和弦音）
        arp_step = int(t / (beat_sec * 0.5)) % len(freqs)
        arp_pos = t % (beat_sec * 0.5)
        arp_env = math.exp(-arp_pos * 10.0)
        arp = (0.12 if style == "tech" else 0.08) * arp_env * math.sin(2.0 * math.pi * (freqs[arp_step] * 2.0) * t)

        # 循环首尾 0.08s 交叉淡变防接缝咔哒声
        loop_fade = min(1.0, t / 0.08, (duration_sec - t) / 0.08)
        sample = max(-0.92, min(0.92, (pad * env * 0.65 + bass + arp) * loop_fade * 0.55))
        pcm = int(sample * 32767)
        frames.extend(struct.pack("<hh", pcm, pcm))

    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(frames)


def ensure_builtin_bgm() -> dict[str, Path]:
    """确保内置 2 首免版权纯音乐 BGM（tech-pulse.mp3 / lofi-chill.mp3）已就绪。"""
    BUILTIN_BGM_DIR.mkdir(parents=True, exist_ok=True)
    tracks = {
        "tech-pulse.mp3": "tech",
        "lofi-chill.mp3": "lofi",
    }
    ffmpeg = find_bundled_binary("ffmpeg")
    result: dict[str, Path] = {}
    for filename, style in tracks.items():
        mp3_path = BUILTIN_BGM_DIR / filename
        if not mp3_path.is_file():
            tmp_wav = BUILTIN_BGM_DIR / f".tmp_{style}.wav"
            _synth_ambient_wav(tmp_wav, style=style, duration_sec=16.0)
            proc = subprocess.run(
                [ffmpeg, "-y", "-i", str(tmp_wav), "-codec:a", "libmp3lame", "-b:a", "128k", str(mp3_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            tmp_wav.unlink(missing_ok=True)
            if proc.returncode != 0:
                raise RuntimeError(f"内置 BGM 转码失败 ({filename}): {proc.stderr.strip()}")
        result[filename] = mp3_path
    return result


async def _synthesize_edge_tts_batch(
    tasks: list[tuple[str, Path]],
    *,
    voice: str,
    rate: str,
    pitch: str,
) -> None:
    import edge_tts

    async def _one(text: str, out_file: Path) -> None:
        comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
        await comm.save(str(out_file))

    await asyncio.gather(*(_one(text, path) for text, path in tasks))


def _resolve_bgm_file(bgm_name: str, spec_dir: Path, temp_audio_dir: Path, job_id: str) -> str:
    """解析 BGM 名称或路径，返回 Remotion staticFile() 可直接读取的相对路径。"""
    ensure_builtin_bgm()
    key = (bgm_name or "tech-pulse.mp3").strip()

    # 1. 内置 BGM 简写支持：tech / lofi / 文件名
    alias = {"tech": "tech-pulse.mp3", "lofi": "lofi-chill.mp3"}
    key = alias.get(key.lower(), key)
    builtin = BUILTIN_BGM_DIR / key
    if builtin.is_file():
        return f"bgm/{builtin.name}"

    # 2. 用户自定义本地路径（绝对或相对于 spec.json）
    raw = Path(key)
    src = raw if raw.is_absolute() else (spec_dir / raw).resolve()
    if not src.is_file():
        available = ", ".join(sorted(p.name for p in BUILTIN_BGM_DIR.glob("*.mp3")))
        raise FileNotFoundError(f"找不到 BGM 文件 '{bgm_name}'（内置曲库可用：{available}）")

    dst = temp_audio_dir / f"bgm{src.suffix.lower()}"
    shutil.copy2(src, dst)
    return f"_render_audio/{job_id}/{dst.name}"


def _resolve_slide_media(
    slides: list[dict[str, Any]],
    spec_dir: Path,
    temp_dir: Path,
    job_id: str,
) -> list[str]:
    """解析并暂存视频分镜中的本地插画素材，供 Remotion 通过 staticFile() 安全加载。"""
    staged: list[str] = []
    for idx, slide in enumerate(slides):
        raw_img = str(slide.get("image") or "").strip()
        kind = str(slide.get("kind") or "").strip().lower()

        if not raw_img:
            if kind == "illustration" and not slide.get("imageSrc") and not slide.get("imageUrl"):
                raise ValueError(f"第 {idx + 1} 页为 illustration 插画分镜，但未配置 image 路径")
            continue

        if raw_img.lower().startswith(("http://", "https://")):
            slide["imageUrl"] = raw_img
            slide.pop("imageSrc", None)
            staged.append(raw_img)
            continue

        p = Path(raw_img)
        src = p if p.is_absolute() else (spec_dir / p).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"第 {idx + 1} 页插画文件不存在：{src}")
        ext = src.suffix.lower()
        if ext not in SUPPORTED_SLIDE_IMAGE_EXTS:
            raise ValueError(f"第 {idx + 1} 页不支持的插画格式 '{ext}'，可选：{sorted(SUPPORTED_SLIDE_IMAGE_EXTS)}")

        dst = temp_dir / f"slide-{idx + 1:02d}-img{ext}"
        shutil.copy2(src, dst)
        slide["imageSrc"] = f"_render_audio/{job_id}/{dst.name}"
        slide.pop("imageUrl", None)
        staged.append(str(dst))
    return staged


def prepare_audio_props(
    spec: dict[str, Any],
    spec_path: Path,
    *,
    audio_mode_override: str = "",
) -> PreparedAudioJob:
    """根据 spec.json 的 audio 与插画配置生成 AI 口播、对齐画面时长并暂存插画/BGM，输出给 Remotion 的 props JSON。"""
    resolved = copy.deepcopy(spec)
    audio_cfg = dict(resolved.get("audio") or {})
    mode = (audio_mode_override or str(audio_cfg.get("mode", "silent"))).strip().lower()
    if mode not in VALID_AUDIO_MODES:
        raise ValueError(f"不支持的音频模式 '{mode}'，可选：{VALID_AUDIO_MODES}")

    job_id = uuid.uuid4().hex[:10]
    temp_audio_dir = RENDER_AUDIO_ROOT / job_id
    temp_audio_dir.mkdir(parents=True, exist_ok=True)
    props_path = temp_audio_dir / "resolved.props.json"

    slides: list[dict[str, Any]] = resolved.get("slides") or []
    image_clips = _resolve_slide_media(slides, spec_path.parent, temp_audio_dir, job_id)
    voice = str(audio_cfg.get("voice") or DEFAULT_VOICE)
    rate = str(audio_cfg.get("rate") or DEFAULT_RATE)
    pitch = str(audio_cfg.get("pitch") or "+0Hz")
    pad_sec = float(audio_cfg.get("slidePadSec", 0.75))
    lead_in_sec = float(audio_cfg.get("leadInSec", 0.25))
    min_slide_sec = float(audio_cfg.get("minSlideSec", 2.2))

    voice_clips: list[str] = []

    # 1. 若需要 AI 口播（voiceover / full），批量合成每页 narration 并自动对齐 durationSec
    if mode in ("voiceover", "full"):
        tts_tasks: list[tuple[str, Path]] = []
        slide_clip_map: dict[int, Path] = {}
        for idx, slide in enumerate(slides):
            # 允许用户直接指定现成录音文件 audioFile，否则根据 narration 合成
            if slide.get("audioFile"):
                raw_a = Path(str(slide["audioFile"]))
                src_a = raw_a if raw_a.is_absolute() else (spec_path.parent / raw_a).resolve()
                if not src_a.is_file():
                    raise FileNotFoundError(f"第 {idx + 1} 页音频文件不存在：{src_a}")
                dst_a = temp_audio_dir / f"slide-{idx + 1:02d}{src_a.suffix.lower()}"
                shutil.copy2(src_a, dst_a)
                slide_clip_map[idx] = dst_a
                continue

            narration = str(slide.get("narration") or "").strip()
            if narration:
                out_mp3 = temp_audio_dir / f"slide-{idx + 1:02d}.mp3"
                tts_tasks.append((narration, out_mp3))
                slide_clip_map[idx] = out_mp3

        if tts_tasks:
            asyncio.run(_synthesize_edge_tts_batch(tts_tasks, voice=voice, rate=rate, pitch=pitch))

        for idx, clip_path in slide_clip_map.items():
            dur = probe_audio_duration(clip_path)
            slides[idx]["audioSrc"] = f"_render_audio/{job_id}/{clip_path.name}"
            slides[idx]["audioLeadInSec"] = lead_in_sec
            # 自动对齐画面时长 = 开场呼吸留白 + 真实口播时长 + 收尾阅读缓冲
            slides[idx]["durationSec"] = round(max(min_slide_sec, lead_in_sec + dur + pad_sec), 2)
            voice_clips.append(str(clip_path))
    else:
        # silent / bgm 模式下确保移除可能残留的音频字段
        for slide in slides:
            slide.pop("audioSrc", None)

    # 2. 若需要 BGM（bgm / full），解析内置或自定义音乐并写入音量与闪避参数
    bgm_src = ""
    if mode in ("bgm", "full"):
        bgm_src = _resolve_bgm_file(str(audio_cfg.get("bgm") or "tech-pulse.mp3"), spec_path.parent, temp_audio_dir, job_id)

    resolved["audioResolved"] = {
        "mode": mode,
        "bgmSrc": bgm_src,
        "bgmVolume": float(audio_cfg.get("bgmVolume", 0.30)),
        "bgmDuckVolume": float(audio_cfg.get("bgmDuckVolume", 0.13)),
        "voiceVolume": float(audio_cfg.get("voiceVolume", 1.0)),
        "showCaptions": bool(audio_cfg.get("showCaptions", mode in ("voiceover", "full"))),
    }
    resolved["slides"] = slides
    total_dur = round(sum(float(s.get("durationSec", 3.5)) for s in slides), 2)
    props_path.write_text(json.dumps(resolved, ensure_ascii=False, indent=2), encoding="utf-8")

    return PreparedAudioJob(
        resolved_props_path=props_path,
        temp_audio_dir=temp_audio_dir,
        audio_mode=mode,
        total_duration_sec=total_dur,
        voice_clips=voice_clips,
        bgm_src=bgm_src,
        image_clips=image_clips,
    )
