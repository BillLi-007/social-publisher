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
import re
import shutil
import struct
import subprocess
import uuid
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .sfx_library import resolve_slide_sfx_tracks
from .video_gen import ensure_generated_clip, extract_tail_frame, probe_video_meta

PROJECT_ROOT = Path(__file__).resolve().parents[2]
VIDEO_STUDIO_DIR = PROJECT_ROOT / "video-studio"
PUBLIC_DIR = VIDEO_STUDIO_DIR / "public"
BUILTIN_BGM_DIR = PUBLIC_DIR / "bgm"
RENDER_AUDIO_ROOT = PUBLIC_DIR / "_render_audio"

VALID_AUDIO_MODES = ("silent", "bgm", "voiceover", "full")
VALID_CAPTION_STYLES = ("karaoke", "word_flash", "handwritten", "classic")
SUPPORTED_SLIDE_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
SUPPORTED_SLIDE_VIDEO_EXTS = {".mp4", ".mov", ".webm", ".m4v"}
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
    sfx_count: int = 0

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


@dataclass(frozen=True)
class _TtsItem:
    """单条 Edge-TTS 语音合成任务（支持多角色差异化音色、语速与音调）。"""

    text: str
    out_file: Path
    voice: str
    rate: str
    pitch: str


async def _synthesize_edge_tts_items(items: list[_TtsItem]) -> dict[Path, list[dict[str, Any]]]:
    """并发批量合成多条口播语音，并同步采集 Edge-TTS WordBoundary 词级时间轴。"""
    import edge_tts

    word_timings: dict[Path, list[dict[str, Any]]] = {}

    async def _one(item: _TtsItem) -> None:
        comm = edge_tts.Communicate(
            text=item.text,
            voice=item.voice,
            rate=item.rate,
            pitch=item.pitch,
            boundary="WordBoundary",
        )
        words: list[dict[str, Any]] = []
        audio_buf = bytearray()
        async for chunk in comm.stream():
            c_type = chunk.get("type")
            if c_type == "audio":
                data = chunk.get("data")
                if data:
                    audio_buf.extend(data)
            elif c_type in ("WordBoundary", "SentenceBoundary"):
                w_text = str(chunk.get("text") or "").strip()
                if not w_text:
                    continue
                start_sec = round(float(chunk.get("offset", 0)) / 10_000_000.0, 3)
                dur_sec = round(float(chunk.get("duration", 0)) / 10_000_000.0, 3)
                words.append(
                    {
                        "text": w_text,
                        "startSec": start_sec,
                        "endSec": round(start_sec + max(0.05, dur_sec), 3),
                        "_kind": c_type,
                    }
                )

        item.out_file.parent.mkdir(parents=True, exist_ok=True)
        item.out_file.write_bytes(bytes(audio_buf))
        # 优先使用更细粒度的 WordBoundary，若当前音色未输出则保留 SentenceBoundary
        fine = [{k: v for k, v in w.items() if k != "_kind"} for w in words if w.get("_kind") == "WordBoundary"]
        if fine:
            word_timings[item.out_file] = fine
        else:
            word_timings[item.out_file] = [{k: v for k, v in w.items() if k != "_kind"} for w in words]

    await asyncio.gather(*(_one(item) for item in items))
    return word_timings


_PHRASE_BREAK_RE = re.compile(r"[，。！？；：、,.!?;:\n]+")
_TOKEN_SPLIT_RE = re.compile(r"[A-Za-z0-9]+(?:[._'-][A-Za-z0-9]+)*|[\u4e00-\u9fff]|[^\s]")


def _visual_width(text: str) -> float:
    """估算中英文混排文本的视觉全角宽度，用于竖屏字幕防溢出断行。"""
    width = 0.0
    for ch in text:
        width += 0.56 if ord(ch) < 128 else 1.0
    return width


def _join_tokens_display(tokens: list[str]) -> str:
    """智能拼接词列表：相邻英文/数字自动补空格，中文紧凑相连。"""
    out: list[str] = []
    for tok in tokens:
        if out and out[-1] and tok:
            prev_ascii = out[-1][-1].isalnum() and ord(out[-1][-1]) < 128
            curr_ascii = tok[0].isalnum() and ord(tok[0]) < 128
            if prev_ascii and curr_ascii:
                out.append(" ")
        out.append(tok)
    return "".join(out)


def _split_word_into_display_tokens(word: dict[str, Any]) -> list[dict[str, Any]]:
    """将长句块（如仅返回 SentenceBoundary 时）进一步拆分为可读子词并按字宽分配时间。"""
    text = str(word.get("text") or "").strip()
    s_sec = float(word.get("startSec") or 0.0)
    e_sec = max(s_sec + 0.05, float(word.get("endSec") or (s_sec + 0.2)))
    if _visual_width(text) <= 5.5:
        return [{"text": text, "startSec": round(s_sec, 3), "endSec": round(e_sec, 3)}]

    raw_tokens = _TOKEN_SPLIT_RE.findall(text)
    if len(raw_tokens) <= 1:
        return [{"text": text, "startSec": round(s_sec, 3), "endSec": round(e_sec, 3)}]

    # 将相邻汉字每 2~3 字合并为一个自然词群，英文单词保持完整，避免逐字过于碎裂
    grouped: list[str] = []
    buf = ""
    for tok in raw_tokens:
        is_cjk = len(tok) == 1 and "\u4e00" <= tok <= "\u9fff"
        if is_cjk:
            buf += tok
            if len(buf) >= 2:
                grouped.append(buf)
                buf = ""
        else:
            if buf:
                grouped.append(buf)
                buf = ""
            grouped.append(tok)
    if buf:
        grouped.append(buf)

    weights = [max(0.4, _visual_width(g)) for g in grouped]
    total_w = sum(weights) or 1.0
    span = e_sec - s_sec
    cursor = s_sec
    result: list[dict[str, Any]] = []
    for g, w in zip(grouped, weights):
        seg = span * (w / total_w)
        result.append({"text": g, "startSec": round(cursor, 3), "endSec": round(cursor + seg, 3)})
        cursor += seg
    return result


def _build_caption_cues(
    narration: str,
    duration_sec: float,
    raw_words: list[dict[str, Any]] | None = None,
    *,
    max_line_width: float = 16.5,
) -> list[dict[str, Any]]:
    """将词级时间戳（或纯文本兜底）聚合为适合竖屏阅读的语义短句字幕数组。"""
    clean_text = narration.strip()
    if not clean_text and not raw_words:
        return []

    words: list[dict[str, Any]] = []
    if raw_words:
        for w in raw_words:
            words.extend(_split_word_into_display_tokens(w))
    else:
        # 兜底策略：无 WordBoundary（如现成 audioFile）时按语义标点分段并按字宽线性分配时间
        segments = [seg.strip() for seg in _PHRASE_BREAK_RE.split(clean_text) if seg.strip()]
        if not segments:
            segments = [clean_text]
        total_w = sum(max(1.0, _visual_width(seg)) for seg in segments)
        safe_dur = max(0.5, float(duration_sec))
        cursor = 0.0
        for seg in segments:
            seg_dur = safe_dur * (max(1.0, _visual_width(seg)) / total_w)
            words.extend(
                _split_word_into_display_tokens(
                    {"text": seg, "startSec": round(cursor, 3), "endSec": round(cursor + seg_dur, 3)}
                )
            )
            cursor += seg_dur

    if not words:
        return []

    phrases: list[dict[str, Any]] = []
    cur_words: list[dict[str, Any]] = []
    cur_width = 0.0

    def _flush() -> None:
        nonlocal cur_words, cur_width
        if not cur_words:
            return
        display_words: list[dict[str, Any]] = []
        for idx, item in enumerate(cur_words):
            t_str = str(item["text"])
            if idx > 0 and display_words:
                prev_t = str(display_words[-1]["text"])
                prev_ascii = prev_t[-1].isalnum() and ord(prev_t[-1]) < 128
                curr_ascii = t_str[0].isalnum() and ord(t_str[0]) < 128
                if prev_ascii and curr_ascii:
                    t_str = f" {t_str}"
            display_words.append(
                {
                    "text": t_str,
                    "startSec": round(float(item["startSec"]), 3),
                    "endSec": round(float(item["endSec"]), 3),
                }
            )
        phrases.append(
            {
                "text": _join_tokens_display([str(w["text"]) for w in cur_words]),
                "startSec": display_words[0]["startSec"],
                "endSec": display_words[-1]["endSec"],
                "words": display_words,
            }
        )
        cur_words = []
        cur_width = 0.0

    for idx, w in enumerate(words):
        w_text = str(w["text"])
        w_width = _visual_width(w_text)
        prev_end = float(cur_words[-1]["endSec"]) if cur_words else float(w["startSec"])
        gap = float(w["startSec"]) - prev_end

        # 遇到自然停顿（>=0.38s）或超出单行宽度阈值时平滑换句
        if cur_words and (cur_width + w_width > max_line_width or gap >= 0.38):
            _flush()

        cur_words.append(w)
        cur_width += w_width

        # 强标点结尾直接断句，保持语义完整
        if w_text and w_text[-1] in "。！？；!?;，," and cur_width >= 7.0:
            _flush()
        elif idx == len(words) - 1:
            _flush()

    _flush()
    return phrases


def _decode_audio_to_pcm16(audio_path: Path, sample_rate: int = 24000) -> bytes:
    """使用 ffmpeg 将任意音频解码为单声道 16-bit PCM 字节流（经标准 WAV 中转以兼容精简版 ffmpeg）。"""
    ffmpeg = find_bundled_binary("ffmpeg")
    tmp_wav = audio_path.with_suffix(".dec.wav")
    try:
        proc = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-v",
                "error",
                "-i",
                str(audio_path),
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                str(tmp_wav),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 or not tmp_wav.is_file():
            raise RuntimeError(f"音频解码 WAV 失败 ({audio_path}): {proc.stderr.strip()}")
        with wave.open(str(tmp_wav), "rb") as wf:
            return wf.readframes(wf.getnframes())
    finally:
        tmp_wav.unlink(missing_ok=True)


def _compute_envelope_from_pcm16(
    pcm_bytes: bytes,
    sample_rate: int = 24000,
    fps: int = 30,
) -> list[float]:
    """按视频帧率计算归一化 RMS 响度包络（0.00~1.00），用于 2D 角色精准口型同步。"""
    total_samples = len(pcm_bytes) // 2
    if total_samples <= 0:
        return []

    samples_per_frame = max(1, sample_rate // fps)
    rms_values: list[float] = []
    for start in range(0, total_samples, samples_per_frame):
        end = min(total_samples, start + samples_per_frame)
        chunk = pcm_bytes[start * 2 : end * 2]
        count = len(chunk) // 2
        if count <= 0:
            continue
        vals = struct.unpack(f"<{count}h", chunk)
        mean_sq = sum(v * v for v in vals) / count
        rms_values.append(math.sqrt(mean_sq) / 32768.0)

    if not rms_values:
        return []

    # 采用 95 分位数作自适应参考峰值，避免偶发爆音压扁整体口型幅度
    sorted_rms = sorted(rms_values)
    ref_peak = max(sorted_rms[int(len(sorted_rms) * 0.95)], 0.04)
    envelope: list[float] = []
    for val in rms_values:
        norm = min(1.0, val / ref_peak)
        # 轻度噪声门控，确保句间停顿时彻底闭嘴
        envelope.append(0.0 if norm < 0.09 else round(norm, 2))
    return envelope


def _stitch_beats_audio(
    beat_clips: list[Path],
    out_mp3: Path,
    *,
    sample_rate: int = 24000,
    gap_sec: float = 0.22,
) -> tuple[float, list[tuple[float, float]], list[float]]:
    """拼接多角色台词片段为单条 MP3，并返回总时长、各句起止秒及 30fps 响度包络。"""
    gap_samples = int(sample_rate * gap_sec)
    gap_bytes = b"\x00\x00" * gap_samples

    stitched = bytearray()
    timings: list[tuple[float, float]] = []
    cursor_samples = 0

    for idx, clip_path in enumerate(beat_clips):
        pcm = _decode_audio_to_pcm16(clip_path, sample_rate=sample_rate)
        n_samples = len(pcm) // 2
        start_sec = round(cursor_samples / sample_rate, 3)
        stitched.extend(pcm)
        cursor_samples += n_samples
        end_sec = round(cursor_samples / sample_rate, 3)
        timings.append((start_sec, end_sec))

        if idx < len(beat_clips) - 1:
            stitched.extend(gap_bytes)
            cursor_samples += gap_samples

    tmp_wav = out_mp3.with_suffix(".wav")
    with wave.open(str(tmp_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(stitched)

    ffmpeg = find_bundled_binary("ffmpeg")
    proc = subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-i", str(tmp_wav), "-codec:a", "libmp3lame", "-b:a", "128k", str(out_mp3)],
        capture_output=True,
        text=True,
        check=False,
    )
    tmp_wav.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(f"拼接多角色音轨转码失败 ({out_mp3}): {proc.stderr.strip()}")

    total_sec = cursor_samples / sample_rate
    envelope = _compute_envelope_from_pcm16(bytes(stitched), sample_rate=sample_rate, fps=30)
    return total_sec, timings, envelope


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


@dataclass(frozen=True)
class _MediaStageContext:
    """单次视频渲染任务的图片暂存上下文。"""

    spec_dir: Path
    temp_dir: Path
    job_id: str


@dataclass(frozen=True)
class _ImageFieldMapping:
    """图片字段映射规则（原始路径键、暂存路径键、远程 URL 键及后缀/中文描述）。"""

    raw_key: str
    src_key: str
    url_key: str
    suffix: str
    desc: str


def _stage_image_ref(
    target: dict[str, Any],
    mapping: _ImageFieldMapping,
    ctx: _MediaStageContext,
    stem: str,
    label: str,
) -> str | None:
    """将单张图片引用（远程 URL 或本地相对/绝对路径）解析并暂存至 Remotion public 临时目录。"""
    raw_img = str(target.get(mapping.raw_key) or "").strip()
    if not raw_img:
        return None

    if raw_img.lower().startswith(("http://", "https://")):
        target[mapping.url_key] = raw_img
        target.pop(mapping.src_key, None)
        return raw_img

    p = Path(raw_img)
    src = p if p.is_absolute() else (ctx.spec_dir / p).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"{label}文件不存在：{src}")
    ext = src.suffix.lower()
    if ext not in SUPPORTED_SLIDE_IMAGE_EXTS:
        raise ValueError(f"{label}不支持的图片格式 '{ext}'，可选：{sorted(SUPPORTED_SLIDE_IMAGE_EXTS)}")

    dst = ctx.temp_dir / f"{stem}{ext}"
    shutil.copy2(src, dst)
    target[mapping.src_key] = f"_render_audio/{ctx.job_id}/{dst.name}"
    target.pop(mapping.url_key, None)
    return str(dst)


def _stage_video_ref(
    target: dict[str, Any],
    ctx: _MediaStageContext,
    stem: str,
    label: str,
) -> str | None:
    """将单段视频引用（本地 MP4/MOV/WEBM 或远程 URL）暂存至 Remotion 目录并探测真实时长。"""
    raw_vid = str(target.get("video") or "").strip()
    if not raw_vid:
        return None

    if raw_vid.lower().startswith(("http://", "https://")):
        target["videoUrl"] = raw_vid
        target.pop("videoSrc", None)
        return raw_vid

    p = Path(raw_vid)
    src = p if p.is_absolute() else (ctx.spec_dir / p).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"{label}视频文件不存在：{src}")
    ext = src.suffix.lower()
    if ext not in SUPPORTED_SLIDE_VIDEO_EXTS:
        raise ValueError(f"{label}不支持的视频格式 '{ext}'，可选：{sorted(SUPPORTED_SLIDE_VIDEO_EXTS)}")

    dst = ctx.temp_dir / f"{stem}{ext}"
    shutil.copy2(src, dst)

    # 支持在 video_clip 分镜中通过 trimSilence 自动裁剪口播静音气口
    trim_raw = target.get("trimSilence")
    if trim_raw:
        from .silence_trimmer import parse_trim_silence_config, trim_media_silence

        trim_cfg = parse_trim_silence_config(trim_raw)
        trimmed_dst = ctx.temp_dir / f"{stem}-trimmed{ext}"
        trim_res = trim_media_silence(dst, trimmed_dst, trim_cfg)
        dst = Path(trim_res.output_path)

    target["videoSrc"] = f"_render_audio/{ctx.job_id}/{dst.name}"
    target.pop("videoUrl", None)

    # 探测视频真实时长，供 Remotion 自动无缝循环与无口播时对齐镜长
    meta = probe_video_meta(dst, find_bundled_binary("ffprobe"))
    target["clipDurationSec"] = meta.duration_sec
    return str(dst)


def _aspect_ratio_from_composition(composition: str) -> str:
    """按 Remotion composition 名称推断默认视频画幅，便于 wiki3d 一稿多发自动匹配 3:4 / 9:16 / 16:9。"""
    comp = str(composition or "").strip().lower()
    if "34" in comp:
        return "3:4"
    if "169" in comp or "landscape" in comp:
        return "16:9"
    if "916" in comp:
        return "9:16"
    return "9:16"


def _resolve_slide_media(
    slides: list[dict[str, Any]],
    spec_dir: Path,
    temp_dir: Path,
    job_id: str,
    *,
    composition: str = "",
) -> list[str]:
    """解析并暂存视频分镜中的单图、2.5D 多层素材（背景/人物/前景）及多格漫画分格图。"""
    ctx = _MediaStageContext(spec_dir=spec_dir, temp_dir=temp_dir, job_id=job_id)
    layer_mappings = (
        _ImageFieldMapping("image", "imageSrc", "imageUrl", "img", "插画"),
        _ImageFieldMapping("bgImage", "bgImageSrc", "bgImageUrl", "bg", "背景层"),
        _ImageFieldMapping("charImage", "charImageSrc", "charImageUrl", "char", "人物层"),
        _ImageFieldMapping("fgImage", "fgImageSrc", "fgImageUrl", "fg", "前景层"),
        _ImageFieldMapping("accentMask1", "accentMask1Src", "accentMask1Url", "mask1", "局部显色主层"),
        _ImageFieldMapping("accentMask2", "accentMask2Src", "accentMask2Url", "mask2", "局部显色次层"),
        _ImageFieldMapping("accentMask3", "accentMask3Src", "accentMask3Url", "mask3", "局部显色第三层"),
    )
    panel_mapping = _ImageFieldMapping("image", "imageSrc", "imageUrl", "panel", "分格插画")
    staged: list[str] = []

    for idx, slide in enumerate(slides):
        kind = str(slide.get("kind") or "").strip().lower()
        page_label = f"第 {idx + 1} 页"

        # 1. 解析顶层单图及 2.5D 分层图（image / bgImage / charImage / fgImage）
        for mapping in layer_mappings:
            saved = _stage_image_ref(
                slide,
                mapping,
                ctx,
                f"slide-{idx + 1:02d}-{mapping.suffix}",
                f"{page_label}{mapping.desc}",
            )
            if saved:
                staged.append(saved)

        # 2. 解析多格漫画分镜（comic_panels）中的各格插画
        panels = slide.get("panels")
        if isinstance(panels, list):
            for p_idx, panel in enumerate(panels):
                if not isinstance(panel, dict):
                    continue
                saved = _stage_image_ref(
                    panel,
                    panel_mapping,
                    ctx,
                    f"slide-{idx + 1:02d}-panel-{p_idx + 1:02d}",
                    f"{page_label}第 {p_idx + 1} 格",
                )
                if saved:
                    staged.append(saved)

        # 2.5 解析 2D 角色剧场（puppet_stage）的白板配图与自定义角色部件贴图
        board = slide.get("board")
        if isinstance(board, dict):
            board_mapping = _ImageFieldMapping("image", "imageSrc", "imageUrl", "board", "白板插图")
            saved = _stage_image_ref(board, board_mapping, ctx, f"slide-{idx + 1:02d}-board", f"{page_label}白板插图")
            if saved:
                staged.append(saved)

        actors = slide.get("actors")
        if isinstance(actors, list):
            part_mappings = (
                _ImageFieldMapping("bodyImage", "bodyImageSrc", "bodyImageUrl", "body", "角色主体"),
                _ImageFieldMapping("mouthClosedImage", "mouthClosedImageSrc", "mouthClosedImageUrl", "mclosed", "闭嘴部件"),
                _ImageFieldMapping("mouthOpenImage", "mouthOpenImageSrc", "mouthOpenImageUrl", "mopen", "张嘴部件"),
                _ImageFieldMapping("eyesClosedImage", "eyesClosedImageSrc", "eyesClosedImageUrl", "eclosed", "闭眼部件"),
            )
            for a_idx, actor in enumerate(actors):
                custom_parts = actor.get("customParts") if isinstance(actor, dict) else None
                if not isinstance(custom_parts, dict):
                    continue
                for pm in part_mappings:
                    saved = _stage_image_ref(
                        custom_parts,
                        pm,
                        ctx,
                        f"slide-{idx + 1:02d}-actor-{a_idx + 1:02d}-{pm.suffix}",
                        f"{page_label}角色 {a_idx + 1} {pm.desc}",
                    )
                    if saved:
                        staged.append(saved)

        # 2.8 解析路线 A（video_clip）视频片段：支持单段及 clips[] 子片段级 videoGen + 尾帧自动接续
        default_ratio = _aspect_ratio_from_composition(composition)
        video_gen_cfg = slide.get("videoGen")
        if isinstance(video_gen_cfg, dict) and not slide.get("video") and not slide.get("clips"):
            merged_top_cfg = dict(video_gen_cfg)
            for shared_key in ("characterLock", "characterSheet", "stylePreset"):
                if not merged_top_cfg.get(shared_key) and slide.get(shared_key):
                    merged_top_cfg[shared_key] = slide[shared_key]
            # Wiki3D 确定性镜头：未显式指定画幅或时长时，自动继承当前平台画幅与口播对齐时长
            if str(merged_top_cfg.get("provider") or "").strip().lower() == "wiki3d":
                if not merged_top_cfg.get("aspectRatio") and not (merged_top_cfg.get("width") and merged_top_cfg.get("height")):
                    merged_top_cfg["aspectRatio"] = default_ratio
                if not merged_top_cfg.get("durationSec") and slide.get("durationSec"):
                    merged_top_cfg["durationSec"] = round(float(slide["durationSec"]), 2)
            gen_path = ensure_generated_clip(merged_top_cfg, spec_dir, f"slide-{idx + 1:02d}")
            slide["video"] = str(gen_path)

        saved_vid = _stage_video_ref(slide, ctx, f"slide-{idx + 1:02d}-clip", f"{page_label}主视频")
        if saved_vid:
            staged.append(saved_vid)

        sub_clips = slide.get("clips")
        if isinstance(sub_clips, list):
            # 收集顶层可跨段继承的一致性字段（确保同一角色锁或 Wiki3D 主题在多段间复用）
            inherited_defaults: dict[str, Any] = {}
            if isinstance(video_gen_cfg, dict):
                for k in (
                    "provider",
                    "model",
                    "aspectRatio",
                    "resolution",
                    "stylePreset",
                    "characterLock",
                    "characterSheet",
                    "baseUrl",
                    "apiKeyEnv",
                    "command",
                    "topic",
                    "theme",
                    "labels",
                    "fps",
                    "allowRestricted",
                    "wiki3dDir",
                ):
                    if video_gen_cfg.get(k):
                        inherited_defaults[k] = video_gen_cfg[k]
            for k in ("stylePreset", "characterLock", "characterSheet"):
                if slide.get(k) and not inherited_defaults.get(k):
                    inherited_defaults[k] = slide[k]

            prev_clip_local_path: Path | None = None
            for c_idx, sub in enumerate(sub_clips):
                if not isinstance(sub, dict):
                    continue
                sub_gen = sub.get("videoGen")
                if isinstance(sub_gen, dict) and not sub.get("video"):
                    merged_sub_cfg = {**inherited_defaults, **sub_gen}
                    if str(merged_sub_cfg.get("provider") or "").strip().lower() == "wiki3d":
                        if not merged_sub_cfg.get("aspectRatio") and not (
                            merged_sub_cfg.get("width") and merged_sub_cfg.get("height")
                        ):
                            merged_sub_cfg["aspectRatio"] = default_ratio
                    # 开启 chainFromPrevTail 时，自动抽取上一段清晰末帧作为当前段首帧（纯 ASCII 名）
                    if bool(sub.get("chainFromPrevTail") or merged_sub_cfg.get("chainFromPrevTail")):
                        if not merged_sub_cfg.get("image") and prev_clip_local_path and prev_clip_local_path.is_file():
                            tail_png = (
                                spec_dir
                                / "assets"
                                / "generated_clips"
                                / f"tail_s{idx + 1:02d}_c{c_idx:02d}.png"
                            ).resolve()
                            extract_tail_frame(
                                prev_clip_local_path,
                                tail_png,
                                find_bundled_binary("ffprobe"),
                                find_bundled_binary("ffmpeg"),
                            )
                            merged_sub_cfg["image"] = str(tail_png)
                    gen_sub_path = ensure_generated_clip(
                        merged_sub_cfg,
                        spec_dir,
                        f"slide-{idx + 1:02d}-clip-{c_idx + 1:02d}",
                    )
                    sub["video"] = str(gen_sub_path)

                saved_sub = _stage_video_ref(
                    sub,
                    ctx,
                    f"slide-{idx + 1:02d}-clip-{c_idx + 1:02d}",
                    f"{page_label}第 {c_idx + 1} 段视频",
                )
                if saved_sub:
                    staged.append(saved_sub)
                    if not saved_sub.lower().startswith(("http://", "https://")):
                        prev_clip_local_path = Path(saved_sub)

        # 3. 强约束校验：避免渲染空白分镜
        if kind == "illustration" and not slide.get("imageSrc") and not slide.get("imageUrl"):
            raise ValueError(f"{page_label}为 illustration 插画分镜，但未配置 image 路径")
        if kind == "cedar_bloom" and not slide.get("imageSrc") and not slide.get("imageUrl"):
            raise ValueError(f"{page_label}为 cedar_bloom 局部显色分镜，但未配置 image 路径")
        if kind == "video_clip":
            has_single = bool(slide.get("videoSrc") or slide.get("videoUrl"))
            has_multi = isinstance(sub_clips, list) and any(
                isinstance(c, dict) and (c.get("videoSrc") or c.get("videoUrl")) for c in sub_clips
            )
            if not has_single and not has_multi:
                raise ValueError(f"{page_label}为 video_clip 视频分镜，请配置 video、clips 或 videoGen")
            # 若未显式指定 durationSec 且无口播，自动采用片段有效时长
            if not slide.get("durationSec") and not slide.get("narration") and not slide.get("beats"):
                rate = max(0.25, float(slide.get("playbackRate") or 1.0))
                if has_multi:
                    total_sub = sum(
                        max(0.5, (float(c.get("endSec") or c.get("clipDurationSec") or 3.0) - float(c.get("startSec") or 0.0)) / max(0.25, float(c.get("playbackRate") or rate)))
                        for c in sub_clips
                        if isinstance(c, dict) and (c.get("videoSrc") or c.get("videoUrl"))
                    )
                    slide["durationSec"] = round(max(1.5, total_sub), 2)
                elif slide.get("clipDurationSec"):
                    s_sec = max(0.0, float(slide.get("clipStartSec") or 0.0))
                    e_sec = float(slide.get("clipEndSec") or slide["clipDurationSec"])
                    slide["durationSec"] = round(max(1.5, (e_sec - s_sec) / rate), 2)
        if kind == "comic_stage":
            has_any_layer = any(
                slide.get(k)
                for k in ("bgImageSrc", "bgImageUrl", "imageSrc", "imageUrl", "charImageSrc", "charImageUrl")
            )
            if not has_any_layer:
                raise ValueError(f"{page_label}为 comic_stage 动态漫分镜，请至少配置 bgImage / image / charImage 之一")
        if kind == "comic_panels":
            if not isinstance(panels, list) or len(panels) == 0:
                raise ValueError(f"{page_label}为 comic_panels 多格漫画分镜，但未配置 panels 列表")
            for p_idx, panel in enumerate(panels):
                if not isinstance(panel, dict) or (not panel.get("imageSrc") and not panel.get("imageUrl")):
                    raise ValueError(f"{page_label} comic_panels 第 {p_idx + 1} 格未配置 image 路径")
    return staged


def prepare_audio_props(
    spec: dict[str, Any],
    spec_path: Path,
    *,
    audio_mode_override: str = "",
    composition: str = "",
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
    voice = str(audio_cfg.get("voice") or DEFAULT_VOICE)
    rate = str(audio_cfg.get("rate") or DEFAULT_RATE)
    pitch = str(audio_cfg.get("pitch") or "+0Hz")
    pad_sec = float(audio_cfg.get("slidePadSec", 0.75))
    lead_in_sec = float(audio_cfg.get("leadInSec", 0.25))
    min_slide_sec = float(audio_cfg.get("minSlideSec", 2.2))

    voice_clips: list[str] = []

    # 1. 若需要 AI 口播（voiceover / full），批量合成每页 narration / 多角色 beats 并提取 30fps 口型包络
    if mode in ("voiceover", "full"):
        tts_items: list[_TtsItem] = []
        slide_clip_map: dict[int, Path] = {}
        # 记录包含多角色分句台词 beats 的页面：slide_idx -> [(beat_idx, temp_mp3)]
        slide_beat_clips: dict[int, list[tuple[int, Path]]] = {}

        for idx, slide in enumerate(slides):
            # 允许用户直接指定现成录音文件 audioFile
            if slide.get("audioFile"):
                raw_a = Path(str(slide["audioFile"]))
                src_a = raw_a if raw_a.is_absolute() else (spec_path.parent / raw_a).resolve()
                if not src_a.is_file():
                    raise FileNotFoundError(f"第 {idx + 1} 页音频文件不存在：{src_a}")
                dst_a = temp_audio_dir / f"slide-{idx + 1:02d}{src_a.suffix.lower()}"
                shutil.copy2(src_a, dst_a)
                slide_clip_map[idx] = dst_a
                continue

            # 分角色多句对话 beats 优先：每个角色可用独立 voice/rate/pitch 并发合成后再拼接
            beats = slide.get("beats")
            if isinstance(beats, list) and len(beats) > 0:
                actor_map = {
                    str(a.get("id")): a
                    for a in (slide.get("actors") or [])
                    if isinstance(a, dict) and a.get("id")
                }
                beat_list: list[tuple[int, Path]] = []
                for b_idx, beat in enumerate(beats):
                    if not isinstance(beat, dict):
                        continue
                    b_text = str(beat.get("text") or "").strip()
                    if not b_text:
                        continue
                    actor_cfg = actor_map.get(str(beat.get("actorId") or ""), {})
                    b_voice = str(actor_cfg.get("voice") or voice)
                    b_rate = str(actor_cfg.get("rate") or rate)
                    b_pitch = str(actor_cfg.get("pitch") or pitch)
                    beat_mp3 = temp_audio_dir / f"slide-{idx + 1:02d}-beat-{b_idx + 1:02d}.mp3"
                    tts_items.append(_TtsItem(b_text, beat_mp3, b_voice, b_rate, b_pitch))
                    beat_list.append((b_idx, beat_mp3))
                if beat_list:
                    slide_beat_clips[idx] = beat_list
                    continue

            narration = str(slide.get("narration") or "").strip()
            if narration:
                out_mp3 = temp_audio_dir / f"slide-{idx + 1:02d}.mp3"
                tts_items.append(_TtsItem(narration, out_mp3, voice, rate, pitch))
                slide_clip_map[idx] = out_mp3

        tts_word_map: dict[Path, list[dict[str, Any]]] = {}
        if tts_items:
            tts_word_map = asyncio.run(_synthesize_edge_tts_items(tts_items))

        # 1a. 拼接多角色 beats 音轨，精确回填每句 startSec/endSec、30fps 口型包络与词级字幕时间轴
        for idx, beat_entries in slide_beat_clips.items():
            stitched_mp3 = temp_audio_dir / f"slide-{idx + 1:02d}.mp3"
            dur, timings, envelope = _stitch_beats_audio([p for _, p in beat_entries], stitched_mp3)
            beats_ref = slides[idx].get("beats") or []
            merged_words: list[dict[str, Any]] = []
            merged_texts: list[str] = []
            for (b_idx, beat_path), (s_sec, e_sec) in zip(beat_entries, timings):
                if 0 <= b_idx < len(beats_ref) and isinstance(beats_ref[b_idx], dict):
                    beats_ref[b_idx]["startSec"] = s_sec
                    beats_ref[b_idx]["endSec"] = e_sec
                    b_text = str(beats_ref[b_idx].get("text") or "").strip()
                    if b_text:
                        merged_texts.append(b_text)
                    raw_bw = tts_word_map.get(beat_path) or []
                    if raw_bw:
                        for w in raw_bw:
                            merged_words.append(
                                {
                                    "text": w["text"],
                                    "startSec": round(s_sec + float(w["startSec"]), 3),
                                    "endSec": round(s_sec + float(w["endSec"]), 3),
                                }
                            )
                    elif b_text:
                        merged_words.append({"text": b_text, "startSec": s_sec, "endSec": e_sec})

            slides[idx]["audioSrc"] = f"_render_audio/{job_id}/{stitched_mp3.name}"
            slides[idx]["audioLeadInSec"] = lead_in_sec
            slides[idx]["audioEnvelope"] = envelope
            slides[idx]["captionCues"] = _build_caption_cues(" ".join(merged_texts), dur, merged_words)
            slides[idx]["durationSec"] = round(max(min_slide_sec, lead_in_sec + dur + pad_sec), 2)
            voice_clips.append(str(stitched_mp3))

        # 1b. 处理单音轨 narration / audioFile（提取词级字幕时间轴；puppet_stage / stickman_sketch 同步提取口型包络）
        for idx, clip_path in slide_clip_map.items():
            dur = probe_audio_duration(clip_path)
            slides[idx]["audioSrc"] = f"_render_audio/{job_id}/{clip_path.name}"
            slides[idx]["audioLeadInSec"] = lead_in_sec
            kind_lower = str(slides[idx].get("kind") or "").strip().lower()
            if kind_lower in ("puppet_stage", "stickman_sketch"):
                pcm = _decode_audio_to_pcm16(clip_path, sample_rate=24000)
                slides[idx]["audioEnvelope"] = _compute_envelope_from_pcm16(pcm, sample_rate=24000, fps=30)
            slides[idx]["captionCues"] = _build_caption_cues(
                str(slides[idx].get("narration") or ""),
                dur,
                tts_word_map.get(clip_path),
            )
            # 自动对齐画面时长 = 开场呼吸留白 + 真实口播时长 + 收尾阅读缓冲
            slides[idx]["durationSec"] = round(max(min_slide_sec, lead_in_sec + dur + pad_sec), 2)
            voice_clips.append(str(clip_path))
    else:
        # silent / bgm 模式下确保移除可能残留的音频字段；若分镜显式携带了预计算的低频律动包络（cedar_bloom）则保留！
        for slide in slides:
            slide.pop("audioSrc", None)
            if str(slide.get("kind") or "").strip().lower() != "cedar_bloom":
                slide.pop("audioEnvelope", None)
            if slide.get("narration") and bool(audio_cfg.get("showCaptions", False)):
                slide["captionCues"] = _build_caption_cues(
                    str(slide.get("narration") or ""),
                    max(1.5, float(slide.get("durationSec") or 3.5) - 0.5),
                    None,
                )
            else:
                slide.pop("captionCues", None)

    # 1.5 在口播精确时长确定后再解析与生成视频/插画素材（使 Wiki3D 确定性镜头可按口播时长严丝合缝渲染）
    image_clips = _resolve_slide_media(
        slides,
        spec_path.parent,
        temp_audio_dir,
        job_id,
        composition=composition,
    )

    # 2. 解析动作点位 SFX 音效轨（silent 模式下保持纯静音，其余模式自动支持内置/自定义 SFX 混音）
    auto_sfx = bool(audio_cfg.get("autoSfx", False))
    sfx_volume_scale = float(audio_cfg.get("sfxVolume", 1.0))
    total_sfx_count = 0
    if mode != "silent" and sfx_volume_scale > 0:
        for idx, slide in enumerate(slides):
            tracks = resolve_slide_sfx_tracks(
                slide,
                idx,
                spec_path.parent,
                temp_audio_dir,
                job_id,
                auto_sfx=auto_sfx,
                sfx_volume_scale=sfx_volume_scale,
            )
            if tracks:
                slide["sfxTracks"] = tracks
                total_sfx_count += len(tracks)
            else:
                slide.pop("sfxTracks", None)
    else:
        for slide in slides:
            slide.pop("sfxTracks", None)

    # 2.5 BeatGrid 音画节拍网格量化（可选 audio.bpm）：向上吸附分镜时长与 SFX 触发点，兼顾口播不截断与抖音卡点节奏
    bpm = float(audio_cfg.get("bpm") or 0.0)
    beat_division = max(1, min(8, int(audio_cfg.get("beatDivision") or 2)))
    if bpm > 0:
        grid_step = 60.0 / bpm / beat_division
        for slide in slides:
            raw_dur = max(min_slide_sec, float(slide.get("durationSec") or 3.5))
            snapped_dur = math.ceil(raw_dur / grid_step - 1e-6) * grid_step
            slide["durationSec"] = round(max(raw_dur, snapped_dur), 3)
            tracks = slide.get("sfxTracks")
            if isinstance(tracks, list):
                max_offset = max(0.0, slide["durationSec"] - 0.15)
                for tr in tracks:
                    if isinstance(tr, dict) and tr.get("offsetSec") is not None:
                        snapped_off = round(round(float(tr["offsetSec"]) / grid_step) * grid_step, 3)
                        tr["offsetSec"] = max(0.0, min(max_offset, snapped_off))

    # 3. 若需要 BGM（bgm / full），解析内置或自定义音乐并写入音量、闪避与动态字幕风格参数
    bgm_src = ""
    if mode in ("bgm", "full"):
        bgm_src = _resolve_bgm_file(str(audio_cfg.get("bgm") or "tech-pulse.mp3"), spec_path.parent, temp_audio_dir, job_id)

    theme_name = str(resolved.get("theme") or "").strip().lower()
    default_caption_style = "handwritten" if theme_name in ("whiteboard_sketch", "chalkboard_dark") else "karaoke"
    caption_style = str(audio_cfg.get("captionStyle") or default_caption_style).strip().lower()
    if caption_style not in VALID_CAPTION_STYLES:
        raise ValueError(f"不支持的 captionStyle '{caption_style}'，可选：{VALID_CAPTION_STYLES}")

    resolved["audioResolved"] = {
        "mode": mode,
        "bgmSrc": bgm_src,
        "bgmVolume": float(audio_cfg.get("bgmVolume", 0.30)),
        "bgmDuckVolume": float(audio_cfg.get("bgmDuckVolume", 0.13)),
        "voiceVolume": float(audio_cfg.get("voiceVolume", 1.0)),
        "showCaptions": bool(audio_cfg.get("showCaptions", mode in ("voiceover", "full"))),
        "captionStyle": caption_style,
        "bpm": bpm if bpm > 0 else 0.0,
        "beatDivision": beat_division if bpm > 0 else 0,
        "loudnessTargetLufs": float(audio_cfg.get("loudnessTargetLufs", -14.0)),
        "loudnessTruePeak": float(audio_cfg.get("loudnessTruePeak", -1.5)),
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
        sfx_count=total_sfx_count,
    )
