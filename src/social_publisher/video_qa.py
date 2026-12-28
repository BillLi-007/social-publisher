"""视频样片快速裁剪与 Contact Sheet 抽帧质检拼图工具（方案 B · P3）。

吸收先审 20s 样片 + Contact Sheet 抽帧大图核验排版/字幕/静帧的工程质检闭环：
1. slice_spec_for_preview : 按 --preview-sec 无损裁剪 spec.slides，仅合成与渲染前 N 秒样片，加速迭代。
2. generate_contact_sheet : 用 ffmpeg 均匀抽取关键帧并经 Pillow 拼装带时间戳与视频元信息的质检大图。
"""

from __future__ import annotations

import copy
import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

from .audio_pipeline import find_bundled_binary
from .video_gen import probe_video_meta

_LOUDNORM_JSON_RE = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.DOTALL)
_SILENCE_DUR_RE = re.compile(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)")


def _estimate_slide_duration(slide: dict[str, Any]) -> float:
    """估算单页分镜的近似时长（优先显式 durationSec，否则按口播中文字数估算）。"""
    if slide.get("durationSec") is not None:
        try:
            val = float(slide["durationSec"])
            if val > 0:
                return val
        except (TypeError, ValueError):
            pass

    narration = str(slide.get("narration") or "").strip()
    beats = slide.get("beats")
    if isinstance(beats, list) and beats:
        narration = "".join(str(b.get("text") or "") for b in beats if isinstance(b, dict))
    if narration:
        # 中文口播（含默认 +6% 语速）约 5.2 字/秒 + 1.0 秒头尾缓冲
        return max(2.2, round(len(narration) / 5.2 + 1.0, 2))
    return 3.5


def slice_spec_for_preview(spec: dict[str, Any], preview_sec: float) -> tuple[dict[str, Any], dict[str, Any]]:
    """按目标样片时长（秒）裁剪 spec.slides，仅保留覆盖前 preview_sec 的开头分镜。"""
    if preview_sec <= 0:
        slides = spec.get("slides") or []
        return spec, {"preview_applied": False, "kept_slides": len(slides), "total_slides": len(slides)}

    cloned = copy.deepcopy(spec)
    slides = list(cloned.get("slides") or [])
    if not slides:
        return cloned, {"preview_applied": False, "kept_slides": 0, "total_slides": 0}

    kept: list[dict[str, Any]] = []
    acc = 0.0
    for slide in slides:
        est = _estimate_slide_duration(slide)
        if not kept:
            # 至少保留首镜，避免空样片
            kept.append(slide)
            acc += est
            continue
        if acc + est <= preview_sec + 3.0 or acc < preview_sec * 0.72:
            kept.append(slide)
            acc += est
        else:
            break

    cloned["slides"] = kept
    return cloned, {
        "preview_applied": True,
        "preview_target_sec": round(preview_sec, 2),
        "kept_slides": len(kept),
        "total_slides": len(slides),
    }


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """优先加载系统清晰中英文字体，缺失时平滑回退默认字体。"""
    candidates = (
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/arial.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    )
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


# 保持历史内部命名兼容
_load_font = load_font


def format_timestamp(sec: float) -> str:
    """将秒数格式化为 MM:SS.d 时间戳角标。"""
    mins = int(sec // 60)
    rem = sec - mins * 60
    return f"{mins:02d}:{rem:04.1f}"


_format_timestamp = format_timestamp


def is_dark_frame(img: Image.Image, *, mean_threshold: float = 8.0, std_threshold: float = 6.0) -> bool:
    """判断单帧画面是否为纯黑/极暗废帧（用于避开 0.00s 黑场与 QA 黑帧检测）。"""
    gray = img.convert("L").resize((160, 160), Image.Resampling.BILINEAR)
    stat = ImageStat.Stat(gray)
    return stat.mean[0] < mean_threshold and stat.stddev[0] < std_threshold


def draw_percent_grid(
    img: Image.Image,
    *,
    divisions: int = 10,
    show_labels: bool = True,
) -> Image.Image:
    """在图像上叠加 10% 百分比坐标网格线与边缘刻度数字，辅助精确读取主体构图坐标。"""
    base = img.convert("RGBA")
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    divs = max(2, int(divisions))

    font_size = max(11, min(18, int(min(w, h) * 0.022)))
    label_font = load_font(font_size)

    for idx in range(1, divs):
        pct = int(round(idx * 100 / divs))
        x = int(round(w * idx / divs))
        y = int(round(h * idx / divs))
        is_mid = pct == 50
        line_color = (56, 189, 248, 175) if is_mid else (255, 255, 255, 120)
        line_width = 2 if is_mid else 1

        draw.line([(x, 0), (x, h)], fill=line_color, width=line_width)
        draw.line([(0, y), (w, y)], fill=line_color, width=line_width)

        if show_labels and (pct % 20 == 0 or is_mid or min(w, h) >= 540):
            # 顶部横向百分比刻度（X 轴）
            x_label = f"{pct}%"
            draw.rectangle((max(0, x - 16), 2, min(w - 1, x + 22), 2 + font_size + 4), fill=(15, 23, 42, 165))
            draw.text((max(2, x - 14), 3), x_label, fill=(248, 250, 252, 235), font=label_font)
            # 左侧纵向百分比刻度（Y 轴）
            y_label = f"{pct}%"
            draw.rectangle((2, max(0, y - font_size // 2 - 2), 40, min(h - 1, y + font_size // 2 + 3)), fill=(15, 23, 42, 165))
            draw.text((4, max(2, y - font_size // 2 - 1)), y_label, fill=(248, 250, 252, 235), font=label_font)

    return Image.alpha_composite(base, overlay).convert("RGB")


def extract_frame_image(video_path: Path, ts: float, ffmpeg_bin: str) -> Image.Image | None:
    """用 ffmpeg 在指定时间点（秒）精确抽取单帧并返回 RGB Image（失败返回 None）。"""
    with tempfile.TemporaryDirectory(prefix="social_pub_fr_") as tmp_str:
        fp = Path(tmp_str) / "frame.png"
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-v",
                "error",
                "-ss",
                f"{max(0.0, ts):.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(fp),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 or not fp.is_file():
            return None
        with Image.open(fp) as im:
            return im.convert("RGB")


def generate_contact_sheet(
    video_path: Path,
    out_png: Path,
    *,
    cols: int = 4,
    max_frames: int = 12,
    tile_width: int = 360,
    sample_fps: float | None = None,
    timestamps: list[float] | None = None,
    header_prefix: str = "QA Contact Sheet",
) -> Path:
    """从 MP4 按指定时间戳/帧率或均匀间隔抽取关键帧，拼装带时间戳与规格的高清 Contact Sheet。"""
    if not video_path.is_file():
        raise FileNotFoundError(f"无法生成 Contact Sheet，视频文件不存在：{video_path}")

    ffmpeg = find_bundled_binary("ffmpeg")
    ffprobe = find_bundled_binary("ffprobe")
    meta = probe_video_meta(video_path, ffprobe)
    duration = max(0.5, meta.duration_sec)

    if timestamps:
        resolved_ts = [round(min(max(0.0, float(t)), max(0.0, duration - 0.04)), 2) for t in timestamps[: max(1, max_frames)]]
    elif sample_fps and sample_fps > 0:
        step = 1.0 / float(sample_fps)
        count = max(1, min(max_frames, int(math.floor(duration * sample_fps)) + 1))
        resolved_ts = [round(min(max(0.0, duration - 0.04), idx * step), 2) for idx in range(count)]
    else:
        frame_count = max(1, min(max_frames, max(4, int(math.ceil(duration / 2.5)))))
        # 均匀分布采样点（避开 0.00s 黑场与最后一帧淡出）
        resolved_ts = [
            round(min(duration - 0.12, max(0.12, duration * (idx + 0.5) / frame_count)), 2)
            for idx in range(frame_count)
        ]

    with tempfile.TemporaryDirectory(prefix="social_pub_cs_") as tmp_dir:
        tmp_root = Path(tmp_dir)
        tiles: list[tuple[float, Image.Image]] = []
        for idx, ts in enumerate(resolved_ts):
            frame_png = tmp_root / f"frame-{idx + 1:02d}.png"
            proc = subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-v",
                    "error",
                    "-ss",
                    f"{ts:.2f}",
                    "-i",
                    str(video_path),
                    "-frames:v",
                    "1",
                    "-q:v",
                    "2",
                    str(frame_png),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode == 0 and frame_png.is_file():
                with Image.open(frame_png) as img:
                    rgb = img.convert("RGB")
                    aspect = rgb.height / max(1, rgb.width)
                    tile_h = max(120, int(round(tile_width * aspect)))
                    tiles.append((ts, rgb.resize((tile_width, tile_h), Image.Resampling.LANCZOS)))

        if not tiles:
            raise RuntimeError(f"ffmpeg 抽帧失败，未能从 {video_path} 提取任何有效画面")

        tile_h = tiles[0][1].height
        actual_cols = min(max(1, cols), len(tiles))
        rows = int(math.ceil(len(tiles) / actual_cols))
        pad = 16
        header_h = 64
        footer_bar_h = 34

        sheet_w = pad + actual_cols * (tile_width + pad)
        sheet_h = header_h + pad + rows * (tile_h + footer_bar_h + pad)
        sheet = Image.new("RGB", (sheet_w, sheet_h), (15, 23, 42))
        draw = ImageDraw.Draw(sheet)

        title_font = load_font(22)
        badge_font = load_font(18)

        header_text = (
            f"{header_prefix}  |  {video_path.name}  |  "
            f"{meta.width}x{meta.height}  |  {duration:.2f}s  |  {len(tiles)} frames"
        )
        draw.text((pad, 20), header_text, fill=(248, 250, 252), font=title_font)

        for idx, (ts, tile) in enumerate(tiles):
            r = idx // actual_cols
            c = idx % actual_cols
            x = pad + c * (tile_width + pad)
            y = header_h + pad + r * (tile_h + footer_bar_h + pad)
            sheet.paste(tile, (x, y))
            draw.rectangle((x, y, x + tile_width - 1, y + tile_h + footer_bar_h - 1), outline=(71, 85, 105), width=2)
            draw.rectangle((x + 1, y + tile_h, x + tile_width - 2, y + tile_h + footer_bar_h - 2), fill=(30, 41, 59))

            label = f"#{idx + 1:02d}   {format_timestamp(ts)}"
            draw.text((x + 12, y + tile_h + 6), label, fill=(56, 189, 248), font=badge_font)

        out_png.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(out_png, format="PNG")
    return out_png


def compose_stills_sheet(
    stills: list[tuple[str, Path]],
    out_png: Path,
    *,
    header_title: str = "Key Stills Preview",
    cols: int = 3,
    tile_width: int = 380,
) -> Path:
    """将多张关键帧静图拼装为审核 Contact Sheet（供 --stills 秒级预审使用）。"""
    if not stills:
        raise ValueError("stills 列表为空，无法拼装审核图")

    tiles: list[tuple[str, Image.Image]] = []
    for label, img_path in stills:
        if not img_path.is_file():
            continue
        with Image.open(img_path) as img:
            rgb = img.convert("RGB")
            aspect = rgb.height / max(1, rgb.width)
            tile_h = max(120, int(round(tile_width * aspect)))
            tiles.append((label, rgb.resize((tile_width, tile_h), Image.Resampling.LANCZOS)))

    if not tiles:
        raise RuntimeError("未能读取任何有效关键帧图片")

    tile_h = tiles[0][1].height
    actual_cols = min(max(1, cols), len(tiles))
    rows = int(math.ceil(len(tiles) / actual_cols))
    pad = 16
    header_h = 64
    footer_bar_h = 34

    sheet_w = pad + actual_cols * (tile_width + pad)
    sheet_h = header_h + pad + rows * (tile_h + footer_bar_h + pad)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (15, 23, 42))
    draw = ImageDraw.Draw(sheet)

    title_font = _load_font(22)
    badge_font = _load_font(18)
    draw.text((pad, 20), f"{header_title}  |  {len(tiles)} slides", fill=(248, 250, 252), font=title_font)

    for idx, (label, tile) in enumerate(tiles):
        r = idx // actual_cols
        c = idx % actual_cols
        x = pad + c * (tile_width + pad)
        y = header_h + pad + r * (tile_h + footer_bar_h + pad)
        sheet.paste(tile, (x, y))
        draw.rectangle((x, y, x + tile_width - 1, y + tile_h + footer_bar_h - 1), outline=(71, 85, 105), width=2)
        draw.rectangle((x + 1, y + tile_h, x + tile_width - 2, y + tile_h + footer_bar_h - 2), fill=(30, 41, 59))
        draw.text((x + 12, y + tile_h + 6), label, fill=(56, 189, 248), font=badge_font)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png, format="PNG")
    return out_png


def _safe_float(raw: Any, default: float = -99.0) -> float:
    """将 FFmpeg loudnorm 输出的数值字符串（含 -inf/inf）安全转为浮点。"""
    try:
        val = float(raw)
        return val if math.isfinite(val) else default
    except (TypeError, ValueError):
        return default


def measure_audio_loudness(
    media_path: str | Path,
    *,
    target_lufs: float = -14.0,
    true_peak: float = -1.5,
    lra: float = 11.0,
) -> dict[str, Any]:
    """使用内置 FFmpeg loudnorm 执行 ITU-R BS.1770-4 响度与真峰值测量。"""
    src = Path(media_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"待测媒体文件不存在：{src}")

    ffmpeg = find_bundled_binary("ffmpeg")
    filt = f"loudnorm=I={target_lufs:.1f}:TP={true_peak:.1f}:LRA={lra:.1f}:print_format=json"
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(src), "-vn", "-af", filt, "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"BS.1770-4 响度测量失败：{proc.stderr.strip() or proc.stdout.strip()}")

    matches = _LOUDNORM_JSON_RE.findall(proc.stderr or "")
    if not matches:
        raise RuntimeError("FFmpeg loudnorm 未返回有效 JSON 测量结果（可能无音频轨）")

    raw_json = json.loads(matches[-1])
    return {
        "integrated_lufs": round(_safe_float(raw_json.get("input_i")), 2),
        "true_peak_dbtp": round(_safe_float(raw_json.get("input_tp")), 2),
        "lra_lu": round(_safe_float(raw_json.get("input_lra"), 0.0), 2),
        "threshold_lufs": round(_safe_float(raw_json.get("input_thresh")), 2),
        "target_offset_lu": round(_safe_float(raw_json.get("target_offset"), 0.0), 2),
        "raw": raw_json,
    }


def normalize_video_loudness(
    video_path: str | Path,
    out_path: str | Path | None = None,
    *,
    target_lufs: float = -14.0,
    true_peak: float = -1.5,
    lra: float = 11.0,
) -> dict[str, Any]:
    """对成片执行两遍 BS.1770-4 响度母带归一（视频流 -c:v copy 无损透传，仅音频标准化至目标 LUFS）。"""
    src = Path(video_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"待母带处理视频不存在：{src}")

    ffprobe = find_bundled_binary("ffprobe")
    stream_info = _probe_streams_detail(src, ffprobe)
    if not stream_info["has_audio"]:
        return {
            "applied": False,
            "reason": "no_audio_stream",
            "output": str(src),
        }

    measured = measure_audio_loudness(src, target_lufs=target_lufs, true_peak=true_peak, lra=lra)
    if measured["integrated_lufs"] <= -70.0:
        return {
            "applied": False,
            "reason": "silent_audio_track",
            "before": {k: v for k, v in measured.items() if k != "raw"},
            "output": str(src),
        }

    raw = measured["raw"]
    in_place = out_path is None or Path(out_path).resolve() == src
    dst = src if in_place else Path(out_path).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = dst.with_name(f"{dst.stem}.loudnorm_tmp{dst.suffix}")

    ffmpeg = find_bundled_binary("ffmpeg")
    filt = (
        f"loudnorm=I={target_lufs:.1f}:TP={true_peak:.1f}:LRA={lra:.1f}"
        f":measured_I={raw['input_i']}:measured_TP={raw['input_tp']}"
        f":measured_LRA={raw['input_lra']}:measured_thresh={raw['input_thresh']}"
        f":offset={raw['target_offset']}:linear=true:print_format=summary"
    )
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src),
        "-c:v",
        "copy",
        "-af",
        filt,
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(tmp_out),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not tmp_out.is_file():
        tmp_out.unlink(missing_ok=True)
        raise RuntimeError(f"BS.1770-4 音频母带归一失败：{proc.stderr.strip() or proc.stdout.strip()}")

    shutil.move(str(tmp_out), str(dst))
    after = measure_audio_loudness(dst, target_lufs=target_lufs, true_peak=true_peak, lra=lra)
    return {
        "applied": True,
        "output": str(dst),
        "target_lufs": target_lufs,
        "target_true_peak": true_peak,
        "before": {k: v for k, v in measured.items() if k != "raw"},
        "after": {k: v for k, v in after.items() if k != "raw"},
    }


def probe_streams_detail(video_path: Path, ffprobe_bin: str) -> dict[str, Any]:
    """用 ffprobe 解析视频轨、音频轨时长与基础编码规格。"""
    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration,bit_rate,size:stream=codec_type,codec_name,width,height,r_frame_rate,duration,sample_rate,channels",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 探测视频流失败：{proc.stderr.strip() or proc.stdout.strip()}")

    payload = json.loads(proc.stdout or "{}")
    fmt = payload.get("format") or {}
    streams = payload.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    fmt_dur = _safe_float(fmt.get("duration"), 0.0)
    v_dur = _safe_float(v_stream.get("duration"), fmt_dur) if v_stream else 0.0
    a_dur = _safe_float(a_stream.get("duration"), fmt_dur) if a_stream else 0.0

    fps = 0.0
    if v_stream and v_stream.get("r_frame_rate"):
        parts = str(v_stream["r_frame_rate"]).split("/")
        if len(parts) == 2 and float(parts[1]) > 0:
            fps = round(float(parts[0]) / float(parts[1]), 2)

    return {
        "duration_sec": round(fmt_dur, 3),
        "size_mb": round(_safe_float(fmt.get("size"), 0.0) / (1024 * 1024), 2),
        "has_video": v_stream is not None,
        "has_audio": a_stream is not None,
        "width": int(v_stream.get("width") or 0) if v_stream else 0,
        "height": int(v_stream.get("height") or 0) if v_stream else 0,
        "fps": fps,
        "video_codec": str(v_stream.get("codec_name") or "") if v_stream else "",
        "audio_codec": str(a_stream.get("codec_name") or "") if a_stream else "",
        "video_duration_sec": round(v_dur, 3),
        "audio_duration_sec": round(a_dur, 3),
        "av_sync_diff_sec": round(abs(v_dur - a_dur), 3) if (v_stream and a_stream) else 0.0,
    }


_probe_streams_detail = probe_streams_detail


def _detect_long_silences(video_path: Path, ffmpeg_bin: str, min_silence_sec: float) -> list[dict[str, float]]:
    """通过 FFmpeg silencedetect 检出超过阈值的异常长静音段。"""
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-i",
            str(video_path),
            "-vn",
            "-af",
            f"silencedetect=noise=-45dB:d={max(0.5, min_silence_sec):.2f}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []
    hits: list[dict[str, float]] = []
    for m in _SILENCE_DUR_RE.finditer(proc.stderr or ""):
        end_s = float(m.group(1))
        dur_s = float(m.group(2))
        hits.append({"start_sec": round(max(0.0, end_s - dur_s), 2), "end_sec": round(end_s, 2), "duration_sec": round(dur_s, 2)})
    return hits


def _inspect_sampled_frames(video_path: Path, ffmpeg_bin: str, duration: float, sample_frames: int) -> tuple[list[float], bool]:
    """均匀抽帧并用 Pillow 统计亮度与帧间差分，识别黑屏帧与全片画面冻结。"""
    count = max(3, min(16, int(sample_frames)))
    timestamps = [round(min(max(0.05, duration - 0.1), duration * (i + 0.5) / count), 2) for i in range(count)]
    black_frames: list[float] = []
    grays: list[Image.Image] = []

    with tempfile.TemporaryDirectory(prefix="social_pub_qa_") as tmp_str:
        tmp_dir = Path(tmp_str)
        for idx, ts in enumerate(timestamps, start=1):
            fp = tmp_dir / f"f_{idx:02d}.png"
            proc = subprocess.run(
                [ffmpeg_bin, "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(video_path), "-frames:v", "1", str(fp)],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0 or not fp.is_file():
                continue
            with Image.open(fp) as im:
                gray = im.convert("L").resize((160, 160), Image.Resampling.BILINEAR)
                stat = ImageStat.Stat(gray)
                if stat.mean[0] < 8.0 and stat.stddev[0] < 6.0:
                    black_frames.append(ts)
                grays.append(gray)

    frozen = False
    if len(grays) >= 3:
        diffs = [
            ImageStat.Stat(ImageChops.difference(grays[i], grays[i + 1])).mean[0]
            for i in range(len(grays) - 1)
        ]
        frozen = all(d < 0.8 for d in diffs)
    return black_frames, frozen


def inspect_video_delivery(
    video_path: str | Path,
    *,
    target_lufs: float = -14.0,
    max_true_peak: float = -0.8,
    max_silence_sec: float = 3.0,
    sample_frames: int = 8,
) -> dict[str, Any]:
    """执行交付前离线成片 QA 质检（流规格 / 音画同步 / BS.1770-4 响度与削波 / 黑帧 / 画面冻结 / 异常静音）。"""
    vid = Path(video_path).resolve()
    if not vid.is_file():
        raise FileNotFoundError(f"待质检视频不存在：{vid}")

    ffmpeg = find_bundled_binary("ffmpeg")
    ffprobe = find_bundled_binary("ffprobe")
    streams = _probe_streams_detail(vid, ffprobe)

    errors: list[str] = []
    warnings: list[str] = []

    if not streams["has_video"] or streams["width"] <= 0 or streams["height"] <= 0:
        errors.append("缺少有效视频画面轨或分辨率异常")
    if streams["duration_sec"] < 0.5:
        errors.append(f"视频时长过短（{streams['duration_sec']}s）")
    if streams["av_sync_diff_sec"] > 0.45:
        warnings.append(
            f"音画轨时长偏差 {streams['av_sync_diff_sec']}s（视频 {streams['video_duration_sec']}s vs 音频 {streams['audio_duration_sec']}s）"
        )

    loudness: dict[str, Any] = {}
    long_silences: list[dict[str, float]] = []
    if streams["has_audio"]:
        measured = measure_audio_loudness(vid, target_lufs=target_lufs)
        loudness = {k: v for k, v in measured.items() if k != "raw"}
        lufs = loudness["integrated_lufs"]
        tp = loudness["true_peak_dbtp"]
        if lufs <= -60.0:
            warnings.append("音频轨近似纯静音（<-60 LUFS）；若非刻意 silent 模式请检查配音/BGM")
        else:
            if lufs < target_lufs - 6.0:
                warnings.append(f"综合响度偏低（{lufs} LUFS，短视频推荐 {target_lufs} LUFS），建议开启 --normalize-loudness")
            elif lufs > target_lufs + 3.0:
                warnings.append(f"综合响度偏高（{lufs} LUFS，推荐 ≤ {target_lufs + 3.0} LUFS），易被平台强压失真")
            if tp > max_true_peak:
                warnings.append(f"音频真峰值过高（{tp} dBTP > {max_true_peak} dBTP），存在削波破音风险")
        long_silences = _detect_long_silences(vid, ffmpeg, max_silence_sec)
        if long_silences:
            warnings.append(f"检出 {len(long_silences)} 段超过 {max_silence_sec}s 的长静音（首段 {long_silences[0]['start_sec']}s~{long_silences[0]['end_sec']}s）")

    black_frames, frozen = _inspect_sampled_frames(vid, ffmpeg, max(0.5, streams["duration_sec"]), sample_frames)
    if black_frames:
        warnings.append(f"检出 {len(black_frames)} 处疑似纯黑帧（时间点：{black_frames[:4]}s）")
    if frozen and streams["duration_sec"] >= 3.0:
        warnings.append("采样帧间画面几乎无变化，疑似渲染静帧卡死，请复查动效或 Contact Sheet")

    return {
        "ok": len(errors) == 0,
        "clean": len(errors) == 0 and len(warnings) == 0,
        "video": str(vid),
        "streams": streams,
        "loudness": loudness,
        "black_frames": black_frames,
        "frozen_suspected": frozen,
        "long_silences": long_silences,
        "errors": errors,
        "warnings": warnings,
    }


def generate_comparison_sheet(
    ref_video: str | Path,
    gen_video: str | Path,
    out_png: str | Path,
    *,
    timestamps: list[float] | None = None,
    max_frames: int = 6,
    tile_width: int = 360,
    draw_grid: bool = True,
) -> dict[str, Any]:
    """抽取参考原片与生成成片在相同秒数节点的对比帧，拼装上下对齐的定向返工对比图。

    上排展示 REF 参考原片、下排展示 GEN 生成成片，默认叠加 10% 百分比坐标网格，
    便于快速定位构图坐标、机位位移、恒定锚点、动作幅度或光影肤质哪一维发生漂移。
    """
    ref_path = Path(ref_video).resolve()
    gen_path = Path(gen_video).resolve()
    if not ref_path.is_file():
        raise FileNotFoundError(f"参考原片不存在：{ref_path}")
    if not gen_path.is_file():
        raise FileNotFoundError(f"生成成片不存在：{gen_path}")

    ffmpeg = find_bundled_binary("ffmpeg")
    ffprobe = find_bundled_binary("ffprobe")
    ref_streams = probe_streams_detail(ref_path, ffprobe)
    gen_streams = probe_streams_detail(gen_path, ffprobe)

    ref_dur = max(0.2, float(ref_streams["duration_sec"] or 0.2))
    gen_dur = max(0.2, float(gen_streams["duration_sec"] or 0.2))
    common_dur = min(ref_dur, gen_dur)
    frame_limit = max(2, min(10, int(max_frames)))

    if timestamps:
        resolved_ts = [round(max(0.0, float(t)), 2) for t in timestamps[:frame_limit]]
    else:
        # 覆盖首帧附近 + 均匀时间点 + 尾段附近，便于一眼定位前中后段漂移
        if frame_limit == 2:
            resolved_ts = [round(min(0.15, common_dur * 0.1), 2), round(max(0.15, common_dur - 0.15), 2)]
        else:
            start_t = min(0.1, common_dur * 0.05)
            end_t = max(start_t + 0.1, common_dur - 0.12)
            step = (end_t - start_t) / (frame_limit - 1)
            resolved_ts = [round(start_t + idx * step, 2) for idx in range(frame_limit)]

    pairs: list[dict[str, Any]] = []
    ref_aspect = (ref_streams["height"] or 16) / max(1, ref_streams["width"] or 9)
    tile_h = max(140, int(round(tile_width * ref_aspect)))

    for ts in resolved_ts:
        ref_ts = min(ts, max(0.0, ref_dur - 0.04))
        gen_ts = min(ts, max(0.0, gen_dur - 0.04))
        ref_img = extract_frame_image(ref_path, ref_ts, ffmpeg)
        gen_img = extract_frame_image(gen_path, gen_ts, ffmpeg)
        if ref_img is None or gen_img is None:
            continue

        ref_resized = ref_img.resize((tile_width, tile_h), Image.Resampling.LANCZOS)
        gen_resized = gen_img.resize((tile_width, tile_h), Image.Resampling.LANCZOS)

        # 计算像素级平均绝对差（仅作参考指标，辅助快速定位漂移最大的节点）
        diff_img = ImageChops.difference(
            ref_resized.convert("L").resize((128, 128), Image.Resampling.BILINEAR),
            gen_resized.convert("L").resize((128, 128), Image.Resampling.BILINEAR),
        )
        luma_diff = round(float(ImageStat.Stat(diff_img).mean[0]), 2)

        if draw_grid:
            ref_resized = draw_percent_grid(ref_resized, show_labels=True)
            gen_resized = draw_percent_grid(gen_resized, show_labels=True)

        pairs.append(
            {
                "timestamp_sec": ts,
                "ref_img": ref_resized,
                "gen_img": gen_resized,
                "luma_diff": luma_diff,
            }
        )

    if not pairs:
        raise RuntimeError("未能从对比视频中抽取任何有效帧，请检查输入文件是否完整")

    pad = 16
    row_label_w = 52
    header_h = 84
    col_bar_h = 34
    cols = len(pairs)

    canvas_w = pad + row_label_w + cols * (tile_width + pad)
    canvas_h = header_h + col_bar_h + pad + tile_h + pad + tile_h + pad
    sheet = Image.new("RGB", (canvas_w, canvas_h), (15, 23, 42))
    draw = ImageDraw.Draw(sheet)

    title_font = load_font(20)
    sub_font = load_font(15)
    badge_font = load_font(16)

    draw.text(
        (pad, 14),
        f"Side-by-Side Frame Diff  |  REF: {ref_path.name}  vs  GEN: {gen_path.name}",
        fill=(248, 250, 252),
        font=title_font,
    )
    dur_diff = round(gen_dur - ref_dur, 3)
    draw.text(
        (pad, 46),
        (
            f"REF {ref_streams['width']}x{ref_streams['height']} @{ref_streams['fps']}fps ({ref_dur:.2f}s)   |   "
            f"GEN {gen_streams['width']}x{gen_streams['height']} @{gen_streams['fps']}fps ({gen_dur:.2f}s)   |   "
            f"Duration Delta: {dur_diff:+.2f}s   |   Grid: {'10%' if draw_grid else 'OFF'}"
        ),
        fill=(148, 163, 184),
        font=sub_font,
    )

    ref_y = header_h + col_bar_h
    gen_y = ref_y + tile_h + pad

    # 左侧 REF / GEN 行标签条
    draw.rectangle((pad, ref_y, pad + row_label_w - 8, ref_y + tile_h - 1), fill=(30, 58, 138))
    draw.text((pad + 8, ref_y + tile_h // 2 - 10), "REF", fill=(224, 242, 254), font=badge_font)
    draw.rectangle((pad, gen_y, pad + row_label_w - 8, gen_y + tile_h - 1), fill=(21, 94, 117))
    draw.text((pad + 6, gen_y + tile_h // 2 - 10), "GEN", fill=(207, 250, 254), font=badge_font)

    frame_metrics: list[dict[str, Any]] = []
    for idx, item in enumerate(pairs):
        x = pad + row_label_w + idx * (tile_width + pad)
        ts = float(item["timestamp_sec"])
        luma_diff = float(item["luma_diff"])

        # 顶部时间节点与亮度差角标
        draw.rectangle((x, header_h, x + tile_width - 1, header_h + col_bar_h - 4), fill=(30, 41, 59))
        draw.text(
            (x + 10, header_h + 6),
            f"#{idx + 1:02d}  {format_timestamp(ts)}   (ΔL={luma_diff:.1f})",
            fill=(56, 189, 248),
            font=badge_font,
        )

        sheet.paste(item["ref_img"], (x, ref_y))
        draw.rectangle((x, ref_y, x + tile_width - 1, ref_y + tile_h - 1), outline=(96, 165, 250), width=2)

        sheet.paste(item["gen_img"], (x, gen_y))
        draw.rectangle((x, gen_y, x + tile_width - 1, gen_y + tile_h - 1), outline=(34, 211, 238), width=2)

        frame_metrics.append({"index": idx + 1, "timestamp_sec": ts, "luma_diff": luma_diff})

    out_path = Path(out_png).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")

    return {
        "ok": True,
        "output": str(out_path),
        "ref_video": str(ref_path),
        "gen_video": str(gen_path),
        "ref_streams": ref_streams,
        "gen_streams": gen_streams,
        "duration_delta_sec": dur_diff,
        "draw_grid": draw_grid,
        "frames": frame_metrics,
        "rework_tip": "请对照上下两排 10% 坐标网格定位漂移维度（构图坐标/机位位移/恒定锚点/动作幅度/光影肤质/卡点），每次只改 1~2 个提示词段落。",
    }
