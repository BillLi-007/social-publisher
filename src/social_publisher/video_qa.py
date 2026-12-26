"""视频样片快速裁剪与 Contact Sheet 抽帧质检拼图工具（方案 B · P3）。

吸收先审 20s 样片 + Contact Sheet 抽帧大图核验排版/字幕/静帧的工程质检闭环：
1. slice_spec_for_preview : 按 --preview-sec 无损裁剪 spec.slides，仅合成与渲染前 N 秒样片，加速迭代。
2. generate_contact_sheet : 用 ffmpeg 均匀抽取关键帧并经 Pillow 拼装带时间戳与视频元信息的质检大图。
"""

from __future__ import annotations

import copy
import math
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .audio_pipeline import find_bundled_binary
from .video_gen import probe_video_meta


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


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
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


def _format_timestamp(sec: float) -> str:
    """将秒数格式化为 MM:SS.d 时间戳角标。"""
    mins = int(sec // 60)
    rem = sec - mins * 60
    return f"{mins:02d}:{rem:04.1f}"


def generate_contact_sheet(
    video_path: Path,
    out_png: Path,
    *,
    cols: int = 4,
    max_frames: int = 12,
    tile_width: int = 360,
) -> Path:
    """从渲染完成的 MP4 均匀抽取关键帧并拼装带时间戳和元信息的高清 Contact Sheet 质检图。"""
    if not video_path.is_file():
        raise FileNotFoundError(f"无法生成 Contact Sheet，视频文件不存在：{video_path}")

    ffmpeg = find_bundled_binary("ffmpeg")
    ffprobe = find_bundled_binary("ffprobe")
    meta = probe_video_meta(video_path, ffprobe)
    duration = max(0.5, meta.duration_sec)
    frame_count = max(1, min(max_frames, max(4, int(math.ceil(duration / 2.5)))))

    # 均匀分布采样点（避开 0.00s 黑场与最后一帧淡出）
    timestamps = [
        round(min(duration - 0.12, max(0.12, duration * (idx + 0.5) / frame_count)), 2)
        for idx in range(frame_count)
    ]

    with tempfile.TemporaryDirectory(prefix="social_pub_cs_") as tmp_dir:
        tmp_root = Path(tmp_dir)
        tiles: list[tuple[float, Image.Image]] = []
        for idx, ts in enumerate(timestamps):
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

        title_font = _load_font(22)
        badge_font = _load_font(18)

        header_text = (
            f"QA Contact Sheet  |  {video_path.name}  |  "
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

            label = f"#{idx + 1:02d}   {_format_timestamp(ts)}"
            draw.text((x + 12, y + tile_h + 6), label, fill=(56, 189, 248), font=badge_font)

        out_png.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(out_png, format="PNG")
    return out_png
