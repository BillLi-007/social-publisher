"""视频原生字幕金句长图引擎（精确抽帧 + 原生像素字幕拼接，不做 OCR 重绘）。

灵感源自 native-subtitle-quote-image：
- 第 1 帧保留完整电影/访谈画面作为顶图；
- 后续第 2~N 帧仅裁剪底部原生字幕像素条（保留原片字体、阴影与质感）纵向无缝拼接；
- 支持显式时间戳列表，或直接解析 SRT 字幕文件按关键词 / 序号 / 时间区间自动定位中点抽帧。
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from PIL import Image, ImageDraw, ImageFont

from .audio_pipeline import find_bundled_binary

_SRT_TIME_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})"
)
_CLOCK_RE = re.compile(r"^(?:(\d+):)?(\d{1,2}):(\d{1,2}(?:\.\d+)?)$")


@dataclass(frozen=True)
class SrtCue:
    """单条 SRT 字幕时间轴与纯文本内容。"""

    index: int
    start_sec: float
    end_sec: float
    text: str

    @property
    def mid_sec(self) -> float:
        """返回字幕中点时刻，避开淡入淡出过渡帧。"""
        return round((self.start_sec + self.end_sec) / 2.0, 3)


def parse_timestamp_sec(raw: str | float | int) -> float:
    """将秒数或 HH:MM:SS(.mmm) / MM:SS(.mmm) 字符串解析为浮点秒数。"""
    if isinstance(raw, (int, float)):
        val = float(raw)
        if val < 0:
            raise ValueError(f"时间戳不能为负数：{raw}")
        return val

    text = str(raw).strip()
    if not text:
        raise ValueError("时间戳不能为空")
    try:
        val = float(text)
        if val < 0:
            raise ValueError(f"时间戳不能为负数：{raw}")
        return val
    except ValueError:
        pass

    m = _CLOCK_RE.match(text.replace(",", "."))
    if not m:
        raise ValueError(f"无法解析时间戳 '{raw}'，请使用秒数或 MM:SS / HH:MM:SS.mmm 格式")
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2))
    seconds = float(m.group(3))
    return round(hours * 3600 + minutes * 60 + seconds, 3)


def parse_srt_file(srt_path: str | Path) -> list[SrtCue]:
    """解析标准 SRT 字幕文件，返回全部有效 SrtCue 列表（绝不返回 None）。"""
    path = Path(srt_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"SRT 字幕文件不存在：{path}")

    raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
    blocks = re.split(r"\r?\n\s*\r?\n", raw_text.strip())
    cues: list[SrtCue] = []

    for fallback_idx, block in enumerate(blocks, start=1):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        time_idx = 0
        cue_index = fallback_idx
        if lines[0].isdigit() and len(lines) >= 3:
            cue_index = int(lines[0])
            time_idx = 1

        m = _SRT_TIME_RE.search(lines[time_idx])
        if not m:
            continue
        h1, m1, s1, ms1, h2, m2, s2, ms2 = (int(g) for g in m.groups())
        start_sec = h1 * 3600 + m1 * 60 + s1 + ms1 / 1000.0
        end_sec = h2 * 3600 + m2 * 60 + s2 + ms2 / 1000.0
        text = " ".join(re.sub(r"<[^>]+>", "", ln) for ln in lines[time_idx + 1 :]).strip()
        if text:
            cues.append(SrtCue(index=cue_index, start_sec=start_sec, end_sec=end_sec, text=text))
    return cues


def select_timestamps_from_srt(
    cues: Sequence[SrtCue],
    *,
    keywords: Sequence[str] = (),
    line_indices: Sequence[int] = (),
    start_sec: float | None = None,
    end_sec: float | None = None,
    max_frames: int = 8,
) -> list[tuple[float, str]]:
    """按序号、时间范围或关键词从 SRT 字幕中定位待抽帧时刻与台词文本。"""
    matched: list[SrtCue] = []
    if line_indices:
        idx_set = {int(i) for i in line_indices}
        matched = [c for c in cues if c.index in idx_set]
    elif keywords:
        lower_keys = [k.strip().lower() for k in keywords if k and k.strip()]
        for key in lower_keys:
            for cue in cues:
                if key in cue.text.lower() and cue not in matched:
                    matched.append(cue)
                    break
    else:
        for cue in cues:
            if start_sec is not None and cue.end_sec < start_sec:
                continue
            if end_sec is not None and cue.start_sec > end_sec:
                continue
            matched.append(cue)

    selected = matched[: max(1, int(max_frames))]
    return [(c.mid_sec, c.text) for c in selected]


def _extract_frame_png(ffmpeg_bin: str, video_path: Path, ts_sec: float, out_png: Path) -> None:
    """用 FFmpeg 在精确时间点抽取单帧无损 PNG。"""
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, ts_sec):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(out_png),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not out_png.is_file():
        raise RuntimeError(f"FFmpeg 抽取 {ts_sec:.2f}s 画面失败：{res.stderr.strip() or res.stdout.strip()}")


def _load_cjk_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """加载本机中文字体用于可选片名眉标，找不到时优雅回退默认字体。"""
    candidates = (
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    )
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size)
            except OSError:
                continue
    return ImageFont.load_default()


def build_subtitle_quote_image(
    video_path: str | Path,
    out_path: str | Path,
    *,
    timestamps: Sequence[str | float | int] = (),
    subtitle_file: str | Path | None = None,
    keywords: Sequence[str] = (),
    line_indices: Sequence[int] = (),
    start_sec: float | None = None,
    end_sec: float | None = None,
    max_frames: int = 8,
    subtitle_band_ratio: float = 0.16,
    target_width: int = 1080,
    divider_px: int = 2,
    header_title: str = "",
    footer_note: str = "",
) -> dict[str, Any]:
    """抽取视频原生字幕帧并纵向拼接电影感金句长图，保留原视频字幕像素质感。"""
    vid = Path(video_path).resolve()
    if not vid.is_file():
        raise FileNotFoundError(f"源视频文件不存在：{vid}")
    if not (0.06 <= subtitle_band_ratio <= 0.45):
        raise ValueError("subtitle_band_ratio 必须在 0.06 ~ 0.45 之间")

    chosen: list[tuple[float, str]] = []
    if timestamps:
        chosen = [(parse_timestamp_sec(t), "") for t in timestamps]
    elif subtitle_file:
        cues = parse_srt_file(subtitle_file)
        chosen = select_timestamps_from_srt(
            cues,
            keywords=keywords,
            line_indices=line_indices,
            start_sec=start_sec,
            end_sec=end_sec,
            max_frames=max_frames,
        )

    if not chosen:
        raise ValueError("请提供 timestamps 时间戳列表，或提供 subtitle_file（可配合 keywords / line_indices）")

    ffmpeg_bin = find_bundled_binary("ffmpeg")
    out = Path(out_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="sp-quote-") as tmp_str:
        tmp_dir = Path(tmp_str)
        frames: list[Image.Image] = []
        for idx, (ts_sec, _) in enumerate(chosen, start=1):
            frame_png = tmp_dir / f"frame_{idx:02d}.png"
            _extract_frame_png(ffmpeg_bin, vid, ts_sec, frame_png)
            with Image.open(frame_png) as im:
                rgb = im.convert("RGB")
                if target_width > 0 and rgb.width != target_width:
                    new_h = max(1, int(round(rgb.height * target_width / rgb.width)))
                    rgb = rgb.resize((target_width, new_h), Image.Resampling.LANCZOS)
                frames.append(rgb)

        w = frames[0].width
        hero = frames[0]
        band_h = max(36, int(round(hero.height * subtitle_band_ratio)))
        strips = [
            f.crop((0, max(0, f.height - band_h), w, f.height))
            for f in frames[1:]
        ]

        header_h = 74 if header_title.strip() else 0
        footer_h = 56 if footer_note.strip() else 0
        div = max(0, int(divider_px))
        total_h = header_h + hero.height + sum(s.height + div for s in strips) + footer_h

        canvas = Image.new("RGB", (w, total_h), (16, 16, 18))
        draw = ImageDraw.Draw(canvas)
        y = 0

        if header_h > 0:
            font_head = _load_cjk_font(28)
            draw.text((34, 21), header_title.strip(), fill=(238, 236, 230), font=font_head)
            draw.line([(0, header_h - 1), (w, header_h - 1)], fill=(45, 45, 50), width=1)
            y += header_h

        canvas.paste(hero, (0, y))
        y += hero.height

        for strip in strips:
            if div > 0:
                draw.rectangle([(0, y), (w, y + div - 1)], fill=(22, 22, 26))
                y += div
            canvas.paste(strip, (0, y))
            y += strip.height

        if footer_h > 0:
            font_foot = _load_cjk_font(21)
            draw.line([(0, y), (w, y)], fill=(45, 45, 50), width=1)
            draw.text((34, y + 16), footer_note.strip(), fill=(168, 166, 160), font=font_foot)

        canvas.save(out, format="PNG", optimize=True)

    return {
        "ok": True,
        "output": str(out),
        "width": canvas.width,
        "height": canvas.height,
        "frame_count": len(chosen),
        "timestamps": [ts for ts, _ in chosen],
        "matched_lines": [line for _, line in chosen if line],
    }


def render_subtitle_quote_card(
    card: dict[str, Any],
    out_path: str | Path,
    *,
    base_dir: Path | None = None,
) -> str:
    """将 spec.json 中 type='subtitle_quote' 的卡片节点渲染为原生字幕金句长图 PNG。"""
    resolve_base = (base_dir or Path.cwd()).resolve()

    def _resolve_file(raw_val: Any) -> Path | None:
        raw_str = str(raw_val or "").strip()
        if not raw_str:
            return None
        p = Path(raw_str)
        return p if p.is_absolute() else (resolve_base / p).resolve()

    video_p = _resolve_file(card.get("video"))
    if video_p is None:
        raise ValueError("subtitle_quote 卡片缺少必填字段 'video'")

    sub_p = _resolve_file(card.get("subtitle_file") or card.get("srt"))
    result = build_subtitle_quote_image(
        video_p,
        out_path,
        timestamps=card.get("timestamps") or (),
        subtitle_file=sub_p,
        keywords=card.get("keywords") or (),
        line_indices=card.get("line_indices") or (),
        start_sec=card.get("start_sec"),
        end_sec=card.get("end_sec"),
        max_frames=int(card.get("max_frames") or 8),
        subtitle_band_ratio=float(card.get("subtitle_band_ratio") or 0.16),
        target_width=int(card.get("width") or 1080),
        divider_px=int(card.get("divider_px") if card.get("divider_px") is not None else 2),
        header_title=str(card.get("title") or card.get("header") or ""),
        footer_note=str(card.get("footer") or card.get("source") or ""),
    )
    return str(result["output"])
