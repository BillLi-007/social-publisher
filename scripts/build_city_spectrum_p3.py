"""《中国城市色谱》第三弹（21–30 城）9B 精出底图 + 1:3 纯净原图批量生成脚本。

特性：
- 复用 scripts/cf_image_gen.py 调用 Cloudflare Workers AI FLUX.2 Klein 9B；
- 22 敦煌直接复用已验收的 9B 底图，零额消耗；
- 支持 --skip-existing 断点续跑，若途中触及免费每日 10,000 Neurons 上限，
  会优雅保存已完成城市并立即为全部已有底图渲染 1:3 纯净原图。
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from cf_image_gen import GenerateRequest, generate_image, load_credentials  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("build_p3_1x3")


@dataclass(frozen=True)
class CitySpec:
    num: str
    city: str
    color_name: str
    c0_fallback: str
    c1_hex: str
    c2_hex: str
    c3_fallback: str
    prompt: str
    photo_top: int = 280
    force_c0: str | None = None
    force_c3: str | None = None


CITIES: tuple[CitySpec, ...] = (
    CitySpec(
        num="21",
        city="香港",
        color_name="维港霓金",
        c0_fallback="#E4EBF4",
        c1_hex="#8FA3C7",
        c2_hex="#C68B3C",
        c3_fallback="#17223B",
        prompt=(
            "Monumental eye-level 85mm telephoto architectural photography of Hong Kong Victoria Harbour skyline "
            "at blue hour twilight, featuring the iconic geometric Bank of China Tower, IFC Tower, and Central waterfront "
            "skyscrapers towering large and filling the entire horizontal width of the middle frame with refined warm amber "
            "and champagne gold architectural lights (NOT aerial, NOT tiny distant buildings). A classic green-and-white "
            "Star Ferry glides across the deep navy harbour in the lower mid-ground, casting rich shimmering golden ripples. "
            "Upper 30 percent is clean, serene, uncluttered pale mist silver-blue twilight sky (#E4EBF4 fading into #8FA3C7); "
            "bottom 22 percent is deep calm midnight indigo water shadow (#17223B). National Geographic editorial quality, "
            "crisp architectural geometry, cohesive Oriental blue-gold color grading, strictly no text, no watermark, no logos, no borders."
        ),
    ),
    CitySpec(
        num="22",
        city="敦煌",
        color_name="大漠飞天赭",
        c0_fallback="#FFD2B3",
        c1_hex="#E8BE8E",
        c2_hex="#B26532",
        c3_fallback="#3F1F01",
        prompt=(
            "Monumental eye-level 85mm telephoto architectural landscape photography of the grand traditional Chinese "
            "pavilion complex (Yuequange) beside Crescent Lake in Dunhuang, with towering Mingsha Mountain golden sand dunes "
            "rising directly behind it at golden sunset. Grand multi-story Tang-style classical Chinese architecture fills "
            "the horizontal width of the middle frame, large and richly detailed, reflected in calm turquoise-amber spring water. "
            "Upper 28 percent clean warm pale apricot sky (#FFD2B3 to #E8BE8E); bottom 22 percent deep warm umber shadow (#3F1F01). "
            "Strictly no text, no watermark, no people, no borders."
        ),
    ),
    CitySpec(
        num="23",
        city="桂林",
        color_name="漓江青黛",
        c0_fallback="#EBF3F0",
        c1_hex="#A8CCC2",
        c2_hex="#46766D",
        c3_fallback="#193431",
        prompt=(
            "Monumental eye-level 85mm telephoto landscape photography of Guilin Li River karst mountains at misty dawn, "
            "featuring dramatic towering jade-green limestone karst peaks filling the entire horizontal width of the middle frame, "
            "veiled in delicate silver morning mist (NOT aerial, monumental steep peaks close and majestic). In the calm glass-like "
            "river foreground, a traditional wooden bamboo raft with a silhouetted fisherman glides across crisp dark teal water "
            "reflecting the ink-painting mountains. Upper 32 percent is clean, luminous pale celadon-white morning mist sky "
            "(#EBF3F0 fading into #A8CCC2); bottom 22 percent fades smoothly into deep pine-teal river shadow (#193431). "
            "Fine-art editorial photography, poetic Chinese ink-wash atmosphere, restrained cohesive teal-jade color grading, "
            "strictly no text, no watermark, no borders."
        ),
    ),
    CitySpec(
        num="24",
        city="大理",
        color_name="洱海苍蓝",
        c0_fallback="#EBF4FC",
        c1_hex="#A2CBEB",
        c2_hex="#3C75A6",
        c3_fallback="#16324E",
        force_c0="#DCEEFB",
        prompt=(
            "Monumental eye-level 85mm telephoto architectural landscape photography of Dali Three Pagodas of Chongsheng Temple "
            "with traditional Bai white-walled grey-tiled lakeside courtyards and majestic snow-capped Cangshan Mountains rising "
            "directly behind them at clear morning light. The iconic tall tiered white pagodas and Bai architectural roofs stand "
            "heroic, large, and sharply detailed across the middle frame (NOT aerial, NOT tiny buildings), mirrored cleanly in "
            "crystalline sapphire Erhai Lake water in the lower foreground. Upper 30 percent is clean, luminous pale sky-blue "
            "(#EBF4FC fading into #A2CBEB); bottom 22 percent deepens smoothly into serene deep cobalt-navy lake water (#16324E). "
            "National Geographic editorial photography, crisp architectural clarity, cohesive cerulean-indigo color grading, "
            "strictly no text, no watermark, no people, no borders."
        ),
    ),
    CitySpec(
        num="25",
        city="福州",
        color_name="三坊茉莉白",
        c0_fallback="#F4F3EE",
        c1_hex="#D5D8D1",
        c2_hex="#646E6A",
        c3_fallback="#252C2A",
        prompt=(
            "Monumental eye-level 85mm telephoto architectural photography of Fuzhou Sanfang Qixiang historic quarter after light rain, "
            "showcasing the iconic sweeping whitewashed Ming-Qing Min-style saddle-shaped gable walls (ma'anqiang), layered charcoal-grey "
            "curved tile roofs, carved wooden doorways, and cascading emerald aerial roots of an ancient banyan tree filling the entire "
            "horizontal width of the middle frame, large and richly detailed (NOT aerial, NOT distant). Wet dark bluestone alley "
            "paving in the lower foreground softly reflects warm doorway lantern light and fades smoothly into deep slate-charcoal "
            "shadow (#252C2A) at the bottom 22 percent. Upper 30 percent is clean soft jasmine-ivory misty sky (#F4F3EE to #D5D8D1). "
            "Fine-art architectural editorial photography, refined low-saturation monochrome-sage Oriental palette, strictly no text, "
            "no watermark, no people, no borders."
        ),
    ),
    CitySpec(
        num="26",
        city="济南",
        color_name="泉城柳青",
        c0_fallback="#ECF5EE",
        c1_hex="#B2D4BC",
        c2_hex="#3A6C55",
        c3_fallback="#173127",
        force_c0="#E3F0E6",
        prompt=(
            "Monumental eye-level 85mm telephoto architectural landscape photography of Chaoran Pavilion (Chaoranlou) on Daming Lake "
            "in Jinan at dusk just as its warm golden architectural lights illuminate the grand seven-story multi-eave traditional "
            "Chinese tower. The heroic illuminated pavilion fills the center horizontal frame, large, crisp, and richly detailed "
            "with gracefully curved upturned eaves and carved timber galleries (NOT aerial, NOT distant), framed lightly on the edges "
            "by delicate weeping willow branches and reflected cleanly in tranquil jade-green lake water below. Upper 30 percent is "
            "clean luminous pale willow-celadon twilight sky (#ECF5EE to #B2D4BC); bottom 22 percent fades smoothly into deep dark "
            "emerald-pine lake shadow (#173127). Editorial architectural photography, cohesive celadon-emerald Oriental color grading, "
            "strictly no text, no watermark, no people, no borders."
        ),
    ),
    CitySpec(
        num="27",
        city="沈阳",
        color_name="盛京枫红",
        c0_fallback="#FBECE4",
        c1_hex="#E2A284",
        c2_hex="#A43826",
        c3_fallback="#3E140E",
        prompt=(
            "Monumental eye-level 85mm telephoto architectural photography of Dazheng Hall (Dazhengdian) of the Shenyang Imperial "
            "Palace in late autumn golden sunlight. The iconic octagonal double-eave Qing imperial pavilion with glittering yellow "
            "and emerald glazed roof tiles, vermilion pillars, intricate carved brackets, and white marble terrace stands heroic, "
            "large, and fills the entire horizontal width of the middle frame (NOT aerial, NOT distant), framed gracefully by vivid "
            "crimson autumn maple foliage along the sides. Upper 30 percent is clean luminous pale warm peach-apricot autumn sky "
            "(#FBECE4 to #E2A284); bottom 22 percent transitions smoothly into deep dark vermilion-burgundy courtyard shadow (#3E140E). "
            "National Geographic editorial quality, cohesive crimson-ochre Oriental color grading, strictly no text, no watermark, "
            "no people, no borders."
        ),
    ),
    CitySpec(
        num="28",
        city="泉州",
        color_name="刺桐砖红",
        c0_fallback="#F9EFE5",
        c1_hex="#E1B292",
        c2_hex="#A64C30",
        c3_fallback="#421C12",
        photo_top=350,
        prompt=(
            "Monumental eye-level 85mm telephoto architectural photography of Quanzhou Kaiyuan Temple's iconic tall octagonal "
            "five-story granite stone pagoda (Zhenguo Pagoda) rising directly behind sweeping layered traditional Minnan red-brick "
            "ancient courtyard houses with dramatic upturned swallowtail roof ridges (yanweiji) in warm golden morning sunlight. "
            "Both the majestic carved stone pagoda and the richly textured terracotta red-brick rooftops fill the entire horizontal "
            "width of the middle frame, large, crisp, and architecturally detailed (NOT aerial, NOT distant). Upper 30 percent is "
            "clean luminous warm cream-apricot morning sky (#F9EFE5 to #E1B292); bottom 22 percent deepens smoothly into dark rich "
            "terracotta-mahogany brick wall shadow (#421C12). Editorial architectural photography, cohesive brick-terracotta Oriental "
            "color grading, strictly no text, no watermark, no people, no borders."
        ),
    ),
    CitySpec(
        num="29",
        city="乌鲁木齐",
        color_name="天山雪青",
        c0_fallback="#ECF4FA",
        c1_hex="#B2D1E8",
        c2_hex="#897763",
        c3_fallback="#273140",
        force_c0="#DCEBF7",
        prompt=(
            "Monumental eye-level 85mm telephoto compressed architectural landscape photography of Urumqi Xinjiang International "
            "Grand Bazaar's iconic intricately patterned warm ochre-gold brick Islamic minaret tower and domed pavilion architecture "
            "standing large and crisp across the middle frame, with the massive snow-covered Bogda Peak of the Tianshan Mountains "
            "towering majestically directly behind the domes under crisp morning sunlight (NOT aerial, powerful telephoto scale). "
            "Upper 30 percent is clean luminous pale glacial ice-blue sky (#ECF4FA to #B2D1E8); bottom 22 percent transitions smoothly "
            "into calm deep slate-navy and warm stone plaza shadow (#273140). National Geographic editorial photography, razor-sharp "
            "architectural stonework and snow peaks, cohesive glacial-blue and warm-sand palette, strictly no text, no watermark, "
            "no people, no borders."
        ),
    ),
    CitySpec(
        num="30",
        city="台北",
        color_name="淡水橘暮",
        c0_fallback="#FBECE3",
        c1_hex="#EEB18A",
        c2_hex="#B65748",
        c3_fallback="#361B2B",
        photo_top=330,
        force_c0="#FCE6E0",
        force_c3="#3D1E2E",
        prompt=(
            "Monumental eye-level 85mm telephoto architectural skyline photography of Taipei at glowing pink-tangerine sunset dusk, "
            "featuring the iconic bamboo-segmented Taipei 101 skyscraper rising heroic and large in the center flanked by warm-lit "
            "city towers across the horizontal frame (NOT aerial, NOT distant). In the lower foreground, tranquil Tamsui riverside "
            "water reflects vibrant warm coral-orange sunset clouds and shimmering golden city lights, deepening smoothly into rich "
            "plum-twilight water shadow (#361B2B) at the bottom 22 percent. Upper 30 percent is clean luminous pastel peach-rose "
            "evening sky (#FBECE3 fading into #EEB18A). Cinematic medium-format editorial photography, cohesive sunset coral-plum "
            "color grading, crisp architectural geometry, strictly no text, no watermark, no logos, no borders."
        ),
    ),
)


def sample_avg_rgb(img: Image.Image, y0_frac: float, y1_frac: float) -> tuple[int, int, int]:
    w, h = img.size
    crop = img.crop((int(w * 0.1), int(h * y0_frac), int(w * 0.9), int(h * y1_frac))).resize((32, 32))
    pixels = list(crop.get_flattened_data())
    r = round(sum(p[0] for p in pixels) / len(pixels))
    g = round(sum(p[1] for p in pixels) / len(pixels))
    b = round(sum(p[2] for p in pixels) / len(pixels))
    return r, g, b


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_str(rgb: tuple[int, int, int]) -> str:
    return f"RGB {rgb[0]}, {rgb[1]}, {rgb[2]}"


def blend_rgb(a: tuple[int, int, int], b: tuple[int, int, int], weight_b: float) -> tuple[int, int, int]:
    return (
        round(a[0] * (1 - weight_b) + b[0] * weight_b),
        round(a[1] * (1 - weight_b) + b[1] * weight_b),
        round(a[2] * (1 - weight_b) + b[2] * weight_b),
    )


def luma(rgb: tuple[int, int, int]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def build_ruler_svg(color: str = "#1C1917") -> str:
    ticks = []
    total = 44
    for i in range(total + 1):
        x = round(i * (548 / total), 2)
        if i % 11 == 0:
            h, sw = 16, 1.6
        elif i % 2 == 0:
            h, sw = 10, 1.1
        else:
            h, sw = 6, 0.9
        ticks.append(
            f'<line x1="{x}" y1="0" x2="{x}" y2="{h}" stroke="{color}" stroke-width="{sw}" stroke-opacity="0.72"/>'
        )
    return f'<svg viewBox="0 0 548 18" width="100%" height="18" preserveAspectRatio="none">{"".join(ticks)}</svg>'


def render_1x3_poster(page, spec: CitySpec, raw_path: Path, out_path: Path) -> dict[str, str]:
    """将 9B 竖图无缝融合渲染为 640x1920 1:3 纯净原图海报。"""
    img = Image.open(raw_path).convert("RGB")
    top_rgb = sample_avg_rgb(img, 0.0, 0.05)
    bot_rgb = sample_avg_rgb(img, 0.94, 1.0)

    # 顶部优先保证 0% 明确浅于 22%，且对黑色文字保持高可读性
    c1_rgb = hex_to_rgb(spec.c1_hex)
    if spec.force_c0:
        c0_rgb = hex_to_rgb(spec.force_c0)
    elif luma(top_rgb) < max(185, luma(c1_rgb) + 12):
        c0_rgb = blend_rgb(top_rgb, hex_to_rgb(spec.c0_fallback), 0.65)
    else:
        c0_rgb = top_rgb

    # 底部优先保证 100% 明确深邃，承托白色大字与色卡
    if spec.force_c3:
        c3_rgb = hex_to_rgb(spec.force_c3)
    elif luma(bot_rgb) > 85:
        c3_rgb = blend_rgb(bot_rgb, hex_to_rgb(spec.c3_fallback), 0.65)
    else:
        c3_rgb = bot_rgb

    c0_hex = rgb_to_hex(c0_rgb)
    c2_rgb = hex_to_rgb(spec.c2_hex)
    c3_hex = rgb_to_hex(c3_rgb)

    photo_top = spec.photo_top
    photo_height = 1920 - photo_top - 260

    img_b64 = base64.b64encode(raw_path.read_bytes()).decode("ascii")
    ruler_svg = build_ruler_svg("#1A1614")
    color_title_size = "80px" if len(spec.color_name) <= 5 else "68px"
    city_name_size = "118px" if len(spec.city) <= 2 else ("96px" if len(spec.city) == 3 else "82px")

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 640px;
    height: 1920px;
    overflow: hidden;
    font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Segoe UI", sans-serif;
    background: linear-gradient(180deg, {c0_hex} 0%, {spec.c1_hex} 28%, {spec.c2_hex} 72%, {c3_hex} 100%);
    position: relative;
  }}
  .photo-layer {{
    position: absolute;
    left: 0;
    top: {photo_top}px;
    width: 640px;
    height: {photo_height}px;
    background-image: url("data:image/jpeg;base64,{img_b64}");
    background-size: cover;
    background-position: center 50%;
    background-repeat: no-repeat;
    -webkit-mask-image: linear-gradient(180deg, transparent 0%, rgba(0,0,0,0.4) 11%, #000 23%, #000 72%, rgba(0,0,0,0.4) 86%, transparent 100%);
    mask-image: linear-gradient(180deg, transparent 0%, rgba(0,0,0,0.4) 11%, #000 23%, #000 72%, rgba(0,0,0,0.4) 86%, transparent 100%);
  }}
  .top-block {{
    position: relative;
    z-index: 2;
    padding: 46px 46px 0 46px;
    color: #1A1614;
  }}
  .eyebrow {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    font-size: 32px;
    font-weight: 700;
    letter-spacing: 2px;
    margin-bottom: 14px;
  }}
  .eyebrow .num {{
    font-family: "Bahnschrift", "DIN Alternate", "Segoe UI", sans-serif;
    font-size: 34px;
    font-weight: 700;
  }}
  .ruler {{ margin-bottom: 24px; }}
  .city-name {{
    font-size: {city_name_size};
    font-weight: 900;
    line-height: 1.05;
    letter-spacing: 8px;
    margin-bottom: 34px;
    color: #161311;
  }}
  .bracket-group {{
    display: flex;
    align-items: stretch;
    gap: 18px;
    margin-left: 4px;
  }}
  .bracket-line {{
    width: 24px;
    border-left: 2.2px solid currentColor;
    border-top: 2.2px solid currentColor;
    border-bottom: 2.2px solid currentColor;
    margin: 14px 0 22px 0;
    opacity: 0.78;
  }}
  .stops {{ display: flex; flex-direction: column; gap: 26px; }}
  .stop-row {{ display: flex; align-items: flex-start; gap: 30px; }}
  .pct {{
    width: 82px;
    font-size: 28px;
    font-weight: 600;
    font-family: "Bahnschrift", "Segoe UI", sans-serif;
    line-height: 1.15;
  }}
  .codes .hex {{
    font-size: 28px;
    font-weight: 700;
    font-family: "Bahnschrift", "Consolas", sans-serif;
    letter-spacing: 0.8px;
    line-height: 1.15;
  }}
  .codes .rgb {{
    font-size: 21px;
    font-family: "Segoe UI", "Consolas", sans-serif;
    opacity: 0.82;
    margin-top: 4px;
  }}
  .bottom-block {{
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    z-index: 2;
    padding: 0 46px 46px 46px;
    color: #FAF6F0;
  }}
  .color-title {{
    font-size: {color_title_size};
    font-weight: 800;
    letter-spacing: 4px;
    margin-top: 32px;
    margin-bottom: 24px;
    line-height: 1.05;
    text-shadow: 0 2px 14px rgba(0,0,0,0.22);
  }}
  .swatches {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 10px;
  }}
  .swatch {{
    height: 92px;
    border: 2px solid rgba(255, 255, 255, 0.78);
  }}
</style>
</head>
<body>
  <div class="photo-layer"></div>
  <div class="top-block">
    <div class="eyebrow">
      <span>中国城市色谱</span>
      <span class="num">{spec.num}</span>
    </div>
    <div class="ruler">{ruler_svg}</div>
    <div class="city-name">{spec.city}</div>
    <div class="bracket-group">
      <div class="bracket-line"></div>
      <div class="stops">
        <div class="stop-row">
          <div class="pct">0%</div>
          <div class="codes">
            <div class="hex">{c0_hex}</div>
            <div class="rgb">{rgb_str(c0_rgb)}</div>
          </div>
        </div>
        <div class="stop-row">
          <div class="pct">22%</div>
          <div class="codes">
            <div class="hex">{spec.c1_hex}</div>
            <div class="rgb">{rgb_str(c1_rgb)}</div>
          </div>
        </div>
      </div>
    </div>
  </div>
  <div class="bottom-block">
    <div class="bracket-group">
      <div class="bracket-line"></div>
      <div class="stops">
        <div class="stop-row">
          <div class="pct">80%</div>
          <div class="codes">
            <div class="hex">{spec.c2_hex}</div>
            <div class="rgb">{rgb_str(c2_rgb)}</div>
          </div>
        </div>
        <div class="stop-row">
          <div class="pct">100%</div>
          <div class="codes">
            <div class="hex">{c3_hex}</div>
            <div class="rgb">{rgb_str(c3_rgb)}</div>
          </div>
        </div>
      </div>
    </div>
    <div class="color-title">{spec.color_name}</div>
    <div class="swatches">
      <div class="swatch" style="background:{c0_hex};"></div>
      <div class="swatch" style="background:{spec.c1_hex};"></div>
      <div class="swatch" style="background:{spec.c2_hex};"></div>
      <div class="swatch" style="background:{c3_hex};"></div>
    </div>
  </div>
</body>
</html>"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    page.set_content(html, wait_until="load")
    page.screenshot(path=str(out_path), type="jpeg", quality=95)
    return {"c0": c0_hex, "c1": spec.c1_hex, "c2": spec.c2_hex, "c3": c3_hex}


def main() -> int:
    parser = argparse.ArgumentParser(description="第三弹 10 城 9B 精出 + 1:3 纯净原图生成")
    parser.add_argument("--model", default="9b", help="生图模型（默认 9b）")
    parser.add_argument("--only", help="仅生成指定城市编号，逗号分隔，如 21,23,24")
    parser.add_argument("--force-gen", action="store_true", help="强制重新生成已存在的底图")
    parser.add_argument("--render-only", action="store_true", help="跳过生图，仅渲染已有底图")
    parser.add_argument("--delay", type=float, default=1.2, help="每张生图间隔秒数")
    args = parser.parse_args()

    base_dir = PROJECT_ROOT / "posts/assets/2026-12-28-china-city-color-spectrum-p3"
    raw_dir = base_dir / "raw_9b"
    out_dir = base_dir / "poster_1x3"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 复用已验收的 22 敦煌 9B 底图，节省 1,364 Neurons
    accepted_dunhuang = base_dir / "test_samples/22-dunhuang-grand-9b.jpg"
    dunhuang_target = raw_dir / "22-敦煌-大漠飞天赭.jpg"
    if accepted_dunhuang.exists() and not dunhuang_target.exists():
        shutil.copy2(accepted_dunhuang, dunhuang_target)
        logger.info("复用已验收 9B 底图: %s", dunhuang_target.name)

    selected = set(args.only.split(",")) if args.only else None
    targets = [c for c in CITIES if selected is None or c.num in selected]

    quota_stopped = False
    quota_error = ""
    generated: list[str] = []
    skipped_raw: list[str] = []
    pending_raw: list[str] = []

    if not args.render_only:
        account_id, api_token = load_credentials()
        for idx, spec in enumerate(targets):
            raw_path = raw_dir / f"{spec.num}-{spec.city}-{spec.color_name}.jpg"
            if raw_path.exists() and not args.force_gen:
                logger.info("已有 9B 底图，跳过生图: %s", raw_path.name)
                skipped_raw.append(f"{spec.num}-{spec.city}")
                continue
            if quota_stopped:
                pending_raw.append(f"{spec.num}-{spec.city}")
                continue

            req = GenerateRequest(
                prompt=spec.prompt,
                out_path=raw_path,
                model=args.model,
                width=640,
                height=1280,
            )
            try:
                generate_image(req, account_id, api_token, max_retries=2)
                generated.append(f"{spec.num}-{spec.city}")
                if idx < len(targets) - 1 and args.delay > 0:
                    time.sleep(args.delay)
            except Exception as exc:
                err_msg = str(exc)
                logger.error("生图中断 [%s-%s]: %s", spec.num, spec.city, err_msg)
                pending_raw.append(f"{spec.num}-{spec.city}")
                # 若遇到额度耗尽/429/402/neuron limit，立即停止后续生图避免无效请求
                if any(k in err_msg.lower() for k in ("429", "402", "quota", "neuron", "limit", "exceeded", "4006")):
                    quota_stopped = True
                    quota_error = err_msg
                else:
                    # 其它偶发异常记录后继续尝试下一城
                    quota_error = err_msg

    # 为所有已落盘的底图渲染 1:3 纯净原图海报
    rendered: list[dict[str, str]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 640, "height": 1920}, device_scale_factor=1)
        for spec in targets:
            raw_path = raw_dir / f"{spec.num}-{spec.city}-{spec.color_name}.jpg"
            if not raw_path.exists():
                continue
            out_path = out_dir / f"{spec.num}-{spec.city}-{spec.color_name}.jpg"
            palette = render_1x3_poster(page, spec, raw_path, out_path)
            logger.info("1:3 原图已合成 -> %s %s", out_path.name, palette)
            rendered.append({"city": f"{spec.num}-{spec.city}", "out": str(out_path), **palette})
        browser.close()

    summary = {
        "model": args.model,
        "generated_now": generated,
        "reused_existing": skipped_raw,
        "rendered_1x3_count": len(rendered),
        "pending_cities": pending_raw,
        "quota_stopped": quota_stopped,
        "last_error": quota_error,
        "out_dir": str(out_dir),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
