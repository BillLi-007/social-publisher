"""小红书 3:4 (1080x1440) 实测截图拼图封面生成器（基于 Pillow）。

适用于用户提供 1~2 张现成实测截图/产品图时，自动拼装成带胶囊标签、双行大字标题、
投影卡片与底部落款的高清 3:4 封面图（向下兼容原 make_cover.py 全部参数）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

CANVAS_W = 1080
CANVAS_H = 1440

FONT_CANDIDATES_BOLD = (
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
)

FONT_CANDIDATES_REGULAR = (
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
)

FONT_CANDIDATES_MONO = (
    r"C:\Windows\Fonts\consolab.ttf",
    r"C:\Windows\Fonts\consola.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
)


@dataclass(frozen=True)
class StitchCardSpec:
    """单张实测截图卡片配置。"""

    image_path: str
    badge_text: str
    badge_color: tuple[int, int, int]
    crop_box: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)


@dataclass(frozen=True)
class StitchCoverConfig:
    """拼图封面全局排版配置。"""

    pill_text: str
    title_line1: str
    title_line2: str
    subtitle: str
    footer_text: str
    cards: tuple[StitchCardSpec, ...]
    output_path: str


def _load_font(candidates: Sequence[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def parse_crop(raw: str) -> tuple[float, float, float, float]:
    """解析 'left,top,right,bottom' 裁剪比例（0.0~0.45）。"""
    if not raw.strip():
        return (0.0, 0.0, 0.0, 0.0)
    parts = [float(p.strip()) for p in raw.split(",")]
    if len(parts) != 4 or any(p < 0.0 or p >= 0.45 for p in parts):
        raise ValueError(f"无效裁剪比例 '{raw}'，需为 4 个 0~0.45 之间的浮点数，如 0.08,0.08,0.14,0.04")
    return (parts[0], parts[1], parts[2], parts[3])


def _draw_vertical_gradient(
    img: Image.Image,
    top_rgb: tuple[int, int, int],
    bottom_rgb: tuple[int, int, int],
) -> None:
    draw = ImageDraw.Draw(img)
    w, h = img.size
    for y in range(h):
        ratio = y / max(h - 1, 1)
        r = int(top_rgb[0] + (bottom_rgb[0] - top_rgb[0]) * ratio)
        g = int(top_rgb[1] + (bottom_rgb[1] - top_rgb[1]) * ratio)
        b = int(top_rgb[2] + (bottom_rgb[2] - top_rgb[2]) * ratio)
        draw.line([(0, y), (w, y)], fill=(r, g, b))


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])


def _draw_card(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    spec: StitchCardSpec,
    box: tuple[int, int, int, int],
    badge_font: ImageFont.ImageFont,
) -> None:
    x, y, cw, ch = box
    header_h = 54
    pad = 12

    draw.rounded_rectangle([x + 6, y + 8, x + cw + 6, y + ch + 8], radius=14, fill=(215, 224, 232))
    draw.rounded_rectangle([x, y, x + cw, y + ch], radius=14, fill=(255, 255, 255), outline=(226, 232, 240), width=2)

    draw.rounded_rectangle([x, y, x + cw, y + header_h], radius=14, fill=spec.badge_color)
    draw.rectangle([x, y + header_h - 14, x + cw, y + header_h], fill=spec.badge_color)
    _, th = _text_size(draw, spec.badge_text, badge_font)
    draw.text((x + 20, y + max((header_h - th) // 2 - 2, 4)), spec.badge_text, font=badge_font, fill=(255, 255, 255))

    with Image.open(spec.image_path) as src:
        rgb = src.convert("RGB")
        cl, ct, cr, cb = spec.crop_box
        sx = int(rgb.width * cl)
        sy = int(rgb.height * ct)
        ex = int(rgb.width * (1.0 - cr))
        ey = int(rgb.height * (1.0 - cb))
        cropped = rgb.crop((sx, sy, max(ex, sx + 10), max(ey, sy + 10)))

        avail_w = cw - pad * 2
        avail_h = ch - header_h - pad * 2
        scale = min(avail_w / cropped.width, avail_h / cropped.height)
        dw = max(int(cropped.width * scale), 1)
        dh = max(int(cropped.height * scale), 1)
        resized = cropped.resize((dw, dh), Image.Resampling.LANCZOS)

        dx = x + pad + (avail_w - dw) // 2
        dy = y + header_h + pad + (avail_h - dh) // 2
        canvas.paste(resized, (dx, dy))


def render_stitched_cover(cfg: StitchCoverConfig) -> str:
    """渲染并保存 1080x1440 截图拼装封面图。"""
    if not cfg.cards or len(cfg.cards) > 2:
        raise ValueError("封面卡片数量必须为 1 或 2 张")
    for card in cfg.cards:
        if not os.path.exists(card.image_path):
            raise FileNotFoundError(f"图片文件不存在: {card.image_path}")

    canvas = Image.new("RGB", (CANVAS_W, CANVAS_H), (242, 249, 253))
    _draw_vertical_gradient(canvas, (240, 249, 255), (236, 253, 245))
    draw = ImageDraw.Draw(canvas)

    font_pill = _load_font(FONT_CANDIDATES_BOLD, 28)
    font_title = _load_font(FONT_CANDIDATES_BOLD, 56)
    font_sub = _load_font(FONT_CANDIDATES_REGULAR, 29)
    font_badge = _load_font(FONT_CANDIDATES_BOLD, 26)
    font_foot = _load_font(FONT_CANDIDATES_MONO, 28)

    cursor_y = 52
    if cfg.pill_text:
        pw, ph = _text_size(draw, cfg.pill_text, font_pill)
        pill_w = pw + 44
        pill_h = ph + 22
        draw.rounded_rectangle([56, cursor_y, 56 + pill_w, cursor_y + pill_h], radius=10, fill=(16, 185, 129))
        draw.text((56 + 22, cursor_y + 8), cfg.pill_text, font=font_pill, fill=(255, 255, 255))
        cursor_y += pill_h + 20

    if cfg.title_line1:
        draw.text((54, cursor_y), cfg.title_line1, font=font_title, fill=(15, 23, 42))
        cursor_y += 72
    if cfg.title_line2:
        draw.text((54, cursor_y), cfg.title_line2, font=font_title, fill=(5, 150, 105))
        cursor_y += 74
    if cfg.subtitle:
        draw.text((56, cursor_y + 4), cfg.subtitle, font=font_sub, fill=(71, 85, 105))
        cursor_y += 56

    content_top = max(cursor_y + 12, 326)
    footer_zone_h = 84
    avail_total_h = CANVAS_H - content_top - footer_zone_h
    card_x = 56
    card_w = CANVAS_W - card_x * 2

    if len(cfg.cards) == 1:
        _draw_card(canvas, draw, cfg.cards[0], (card_x, content_top, card_w, avail_total_h), font_badge)
    else:
        gap = 26
        each_h = (avail_total_h - gap) // 2
        _draw_card(canvas, draw, cfg.cards[0], (card_x, content_top, card_w, each_h), font_badge)
        _draw_card(canvas, draw, cfg.cards[1], (card_x, content_top + each_h + gap, card_w, each_h), font_badge)

    if cfg.footer_text:
        fw, _ = _text_size(draw, cfg.footer_text, font_foot)
        draw.text(((CANVAS_W - fw) // 2, CANVAS_H - 64), cfg.footer_text, font=font_foot, fill=(30, 41, 59))

    out_dir = os.path.dirname(os.path.abspath(cfg.output_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    canvas.save(cfg.output_path, format="JPEG", quality=94, optimize=True)
    return os.path.abspath(cfg.output_path)
