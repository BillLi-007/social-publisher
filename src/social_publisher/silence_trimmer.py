"""音视频静音段自动剪辑模块（优先调用 auto-editor，未安装时自动回退至内置 FFmpeg silencedetect）。

核心能力：
- 自动去除口播视频或音频中的空白气口与长静音段，提升抖音/小红书口播节奏；
- 若本机已安装 `auto-editor` CLI，默认优先调用，并支持导出 Premiere / 达芬奇 / Final Cut Pro 剪辑工程；
- 若未安装 `auto-editor`，零额外依赖自动回退至内置 FFmpeg `silencedetect` + `concat` 精准裁剪。
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .audio_pipeline import find_bundled_binary

_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)")

VALID_TRIM_BACKENDS: tuple[str, ...] = ("auto", "auto-editor", "ffmpeg")
VALID_NLE_EXPORTS: tuple[str, ...] = ("", "premiere", "resolve", "final-cut-pro")


@dataclass(frozen=True)
class TrimSilenceConfig:
    """静音裁剪配置参数对象。"""

    threshold_db: float = -35.0
    min_silence_sec: float = 0.45
    margin_sec: float = 0.12
    backend: str = "auto"
    export_format: str = ""


@dataclass(frozen=True)
class TrimSilenceResult:
    """静音裁剪执行结果摘要。"""

    input_path: str
    output_path: str
    backend_used: str
    original_sec: float
    trimmed_sec: float
    removed_sec: float
    kept_segments: list[tuple[float, float]]

    def to_dict(self) -> dict[str, Any]:
        """转换为可 JSON 序列化的字典。"""
        data = asdict(self)
        data["kept_segments"] = [[round(s, 3), round(e, 3)] for s, e in self.kept_segments]
        return data


def _probe_media_streams(media_path: Path, ffprobe_bin: str) -> tuple[float, bool, bool]:
    """探测媒体总时长、是否含视频轨与音频轨。"""
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type",
        "-of",
        "json",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe 探测失败：{res.stderr.strip() or res.stdout.strip()}")

    payload = json.loads(res.stdout or "{}")
    duration = float((payload.get("format") or {}).get("duration") or 0.0)
    streams = payload.get("streams") or []
    has_video = any(s.get("codec_type") == "video" for s in streams)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return duration, has_video, has_audio


def _detect_silence_intervals(
    media_path: Path,
    ffmpeg_bin: str,
    threshold_db: float,
    min_silence_sec: float,
    total_duration: float,
) -> list[tuple[float, float]]:
    """使用 FFmpeg silencedetect 扫描静音区间列表（绝不返回 None）。"""
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-i",
        str(media_path),
        "-vn",
        "-af",
        f"silencedetect=noise={threshold_db:.1f}dB:d={min_silence_sec:.2f}",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg silencedetect 执行失败：{res.stderr.strip() or res.stdout.strip()}")
    # ffmpeg 将 silencedetect 日志输出到 stderr
    log_text = res.stderr or ""
    intervals: list[tuple[float, float]] = []
    pending_start: float | None = None

    for line in log_text.splitlines():
        m_start = _SILENCE_START_RE.search(line)
        if m_start:
            pending_start = float(m_start.group(1))
            continue
        m_end = _SILENCE_END_RE.search(line)
        if m_end and pending_start is not None:
            end_val = float(m_end.group(1))
            if end_val > pending_start:
                intervals.append((pending_start, end_val))
            pending_start = None

    if pending_start is not None and total_duration > pending_start:
        intervals.append((pending_start, total_duration))
    return intervals


def _compute_kept_segments(
    silences: list[tuple[float, float]],
    total_duration: float,
    margin_sec: float,
) -> list[tuple[float, float]]:
    """根据静音区间反推保留的有声片段，并扩展前后气口缓冲后合并重叠段。"""
    if total_duration <= 0.0:
        return []
    if not silences:
        return [(0.0, total_duration)]

    raw_keep: list[tuple[float, float]] = []
    cursor = 0.0
    for s_start, s_end in sorted(silences):
        if s_start > cursor:
            raw_keep.append((cursor, s_start))
        cursor = max(cursor, s_end)
    if cursor < total_duration:
        raw_keep.append((cursor, total_duration))

    if not raw_keep:
        return [(0.0, total_duration)]

    # 扩展前后缓冲并合并重叠段，避免切掉语尾辅音
    expanded = [
        (max(0.0, seg_s - margin_sec), min(total_duration, seg_e + margin_sec))
        for seg_s, seg_e in raw_keep
        if seg_e - seg_s >= 0.05
    ]
    if not expanded:
        return [(0.0, total_duration)]

    merged: list[tuple[float, float]] = [expanded[0]]
    for seg_s, seg_e in expanded[1:]:
        prev_s, prev_e = merged[-1]
        if seg_s <= prev_e + 0.04:
            merged[-1] = (prev_s, max(prev_e, seg_e))
        else:
            merged.append((seg_s, seg_e))
    return merged


def _run_auto_editor_backend(
    src: Path,
    dst: Path,
    cfg: TrimSilenceConfig,
    auto_editor_bin: str,
    ffprobe_bin: str,
    orig_sec: float,
) -> TrimSilenceResult:
    """调用外部 auto-editor CLI 完成静音裁剪或导出 NLE 工程文件。"""
    # 将 dB 阈值转换为线性振幅（如 -35dB -> 0.0178）
    linear_threshold = max(0.002, min(0.5, 10 ** (cfg.threshold_db / 20.0)))
    cmd = [
        auto_editor_bin,
        str(src),
        "--edit",
        f"audio:threshold={linear_threshold:.4f},mincut={cfg.min_silence_sec:.2f}s",
        "--margin",
        f"{cfg.margin_sec:.2f}s",
        "-o",
        str(dst),
    ]
    if cfg.export_format:
        cmd.extend(["--export", cfg.export_format])

    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"auto-editor 执行失败：{res.stderr.strip() or res.stdout.strip()}")

    trimmed_sec = orig_sec
    if not cfg.export_format and dst.is_file():
        trimmed_sec, _, _ = _probe_media_streams(dst, ffprobe_bin)
    removed = max(0.0, round(orig_sec - trimmed_sec, 3))
    return TrimSilenceResult(
        input_path=str(src),
        output_path=str(dst),
        backend_used="auto-editor",
        original_sec=round(orig_sec, 3),
        trimmed_sec=round(trimmed_sec, 3),
        removed_sec=removed,
        kept_segments=[(0.0, round(trimmed_sec, 3))],
    )


def _run_ffmpeg_backend(
    src: Path,
    dst: Path,
    cfg: TrimSilenceConfig,
    ffmpeg_bin: str,
    ffprobe_bin: str,
    orig_sec: float,
    has_video: bool,
    has_audio: bool,
) -> TrimSilenceResult:
    """使用内置 FFmpeg silencedetect + concat 完成零依赖静音裁剪。"""
    if not has_audio:
        shutil.copy2(src, dst)
        return TrimSilenceResult(
            input_path=str(src),
            output_path=str(dst),
            backend_used="ffmpeg(no-audio-copy)",
            original_sec=round(orig_sec, 3),
            trimmed_sec=round(orig_sec, 3),
            removed_sec=0.0,
            kept_segments=[(0.0, round(orig_sec, 3))],
        )

    silences = _detect_silence_intervals(
        src,
        ffmpeg_bin,
        cfg.threshold_db,
        cfg.min_silence_sec,
        orig_sec,
    )
    kept = _compute_kept_segments(silences, orig_sec, cfg.margin_sec)
    total_kept = sum(e - s for s, e in kept)

    # 若静音可削减不足 0.15 秒，直接复制避免重编码画质损失
    if len(kept) == 1 and (orig_sec - total_kept) < 0.15:
        shutil.copy2(src, dst)
        return TrimSilenceResult(
            input_path=str(src),
            output_path=str(dst),
            backend_used="ffmpeg(copy-unchanged)",
            original_sec=round(orig_sec, 3),
            trimmed_sec=round(orig_sec, 3),
            removed_sec=0.0,
            kept_segments=[(0.0, round(orig_sec, 3))],
        )

    # 使用分段精准切片 + concat demuxer 拼接：兼容 Remotion 精简版 FFmpeg（无需 setpts 滤镜）且避免长视频多路滤镜 OOM
    seg_ext = ".mp4" if has_video else (dst.suffix.lower() or ".wav")
    with tempfile.TemporaryDirectory(prefix="sp-trim-") as tmp_str:
        tmp_dir = Path(tmp_str)
        seg_files: list[Path] = []
        for idx, (seg_s, seg_e) in enumerate(kept):
            dur = max(0.05, seg_e - seg_s)
            seg_out = tmp_dir / f"seg_{idx:04d}{seg_ext}"
            if has_video:
                seg_cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{seg_s:.3f}",
                    "-i",
                    str(src),
                    "-t",
                    f"{dur:.3f}",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "20",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-avoid_negative_ts",
                    "make_zero",
                    str(seg_out),
                ]
            else:
                seg_cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{seg_s:.3f}",
                    "-i",
                    str(src),
                    "-t",
                    f"{dur:.3f}",
                    str(seg_out),
                ]
            seg_res = subprocess.run(seg_cmd, capture_output=True, text=True, check=False)
            if seg_res.returncode != 0 or not seg_out.is_file():
                raise RuntimeError(
                    f"FFmpeg 切片第 {idx + 1} 段失败：{seg_res.stderr.strip() or seg_res.stdout.strip()}"
                )
            seg_files.append(seg_out)

        concat_list = tmp_dir / "concat.txt"
        concat_lines = [
            "file '" + f.as_posix().replace("'", "'\\''") + "'"
            for f in seg_files
        ]
        concat_list.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

        merge_cmd = [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c",
            "copy",
        ]
        if has_video:
            merge_cmd.extend(["-movflags", "+faststart"])
        merge_cmd.append(str(dst))

        res = subprocess.run(merge_cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg 静音裁剪拼接失败：{res.stderr.strip() or res.stdout.strip()}")

    trimmed_sec, _, _ = _probe_media_streams(dst, ffprobe_bin)
    removed = max(0.0, round(orig_sec - trimmed_sec, 3))
    return TrimSilenceResult(
        input_path=str(src),
        output_path=str(dst),
        backend_used="ffmpeg",
        original_sec=round(orig_sec, 3),
        trimmed_sec=round(trimmed_sec, 3),
        removed_sec=removed,
        kept_segments=kept,
    )


def parse_trim_silence_config(raw: Any) -> TrimSilenceConfig | None:
    """将 spec 分镜中的 trimSilence 配置（bool 或 dict）规范化为 TrimSilenceConfig。"""
    if not raw:
        return None
    if isinstance(raw, bool):
        return TrimSilenceConfig()
    if isinstance(raw, dict):
        return TrimSilenceConfig(
            threshold_db=float(raw.get("thresholdDb", raw.get("threshold_db", -35.0))),
            min_silence_sec=float(raw.get("minSilenceSec", raw.get("min_silence_sec", 0.45))),
            margin_sec=float(raw.get("marginSec", raw.get("margin_sec", 0.12))),
            backend=str(raw.get("backend", "auto")).strip().lower(),
            export_format=str(raw.get("exportFormat", raw.get("export_format", ""))).strip().lower(),
        )
    raise ValueError(f"无效的 trimSilence 配置类型：{type(raw).__name__}")


def trim_media_silence(
    input_path: str | Path,
    output_path: str | Path,
    config: TrimSilenceConfig | None = None,
) -> TrimSilenceResult:
    """裁剪视频或音频中的静音气口段，自动优先使用 auto-editor 并在缺失时回退至内置 FFmpeg。"""
    cfg = config or TrimSilenceConfig()
    if cfg.backend not in VALID_TRIM_BACKENDS:
        raise ValueError(f"不支持的静音裁剪后端 '{cfg.backend}'，可选：{VALID_TRIM_BACKENDS}")
    if cfg.export_format not in VALID_NLE_EXPORTS:
        raise ValueError(f"不支持的工程导出格式 '{cfg.export_format}'，可选：{VALID_NLE_EXPORTS}")

    src = Path(input_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"待裁剪音视频文件不存在：{src}")

    dst = Path(output_path).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg_bin = find_bundled_binary("ffmpeg")
    ffprobe_bin = find_bundled_binary("ffprobe")
    orig_sec, has_video, has_audio = _probe_media_streams(src, ffprobe_bin)

    auto_editor_bin = shutil.which("auto-editor")
    if cfg.export_format and not auto_editor_bin:
        raise RuntimeError(
            f"导出 {cfg.export_format} 工程需要安装 auto-editor，请先执行 `pip install auto-editor`"
        )

    use_auto_editor = (
        cfg.backend == "auto-editor"
        or (cfg.backend == "auto" and bool(auto_editor_bin))
    )
    if use_auto_editor:
        if not auto_editor_bin:
            raise RuntimeError("已显式指定 backend='auto-editor'，但本机未找到 auto-editor 命令")
        return _run_auto_editor_backend(src, dst, cfg, auto_editor_bin, ffprobe_bin, orig_sec)

    return _run_ffmpeg_backend(src, dst, cfg, ffmpeg_bin, ffprobe_bin, orig_sec, has_video, has_audio)
