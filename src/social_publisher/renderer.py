"""声明式 3:4 (1080x1440) 小红书全媒体卡片渲染引擎（基于 Playwright + ECharts + Pillow）。

支持 8 种声明式页面类型（AI 只产出 spec.json，零临场代码）：
  1. cover         : 杂志大字封面 + 标签行 + 2x2 摘要网格
  2. timeline      : 阶段/月度时间轴卡片
  3. matrix        : 左右双栏对比矩阵（工具/竞品/阵营速查）
  4. chart         : 顶部 3 KPI + 2x2 条形图/分层面板
  5. list          : 通用干货要点清单卡片
  6. echarts       : 离线 ECharts 专业统计图表卡片（折线/柱状/饼图/雷达/桑基等任意 option）
  7. illustration  : 插画/漫画视觉混排卡片（支持 split 上图下文 / poster 全幅毛玻璃两种版式）
  8. animated_webp : 类 PPT 逐页推进/淡入的动态 WEBP 动图（720x960，≤10MB，适配小红书图文）
  9. image         : 直接混排已有静态/动态图片路径
"""

from __future__ import annotations

import base64
import html
import io
import json
import mimetypes
from pathlib import Path
from typing import Any

from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ECHARTS_JS_PATH = PROJECT_ROOT / "assets" / "echarts.min.js"

THEMES: dict[str, dict[str, str]] = {
    "editorial_light": {
        "bg": "#F5F7FB",
        "glow1": "rgba(59, 130, 246, 0.10)",
        "glow2": "rgba(239, 68, 68, 0.08)",
        "grid": "rgba(15, 23, 42, 0.03)",
        "primary_grad": "linear-gradient(135deg, #2563EB 0%, #4F46E5 100%)",
        "primary": "#2563EB",
    },
    "warm_paper": {
        "bg": "#FAF7F2",
        "glow1": "rgba(234, 88, 12, 0.09)",
        "glow2": "rgba(217, 119, 6, 0.08)",
        "grid": "rgba(120, 53, 15, 0.03)",
        "primary_grad": "linear-gradient(135deg, #EA580C 0%, #D97706 100%)",
        "primary": "#EA580C",
    },
    "mint_tech": {
        "bg": "#F2FBF8",
        "glow1": "rgba(16, 185, 129, 0.11)",
        "glow2": "rgba(14, 165, 233, 0.09)",
        "grid": "rgba(6, 78, 59, 0.03)",
        "primary_grad": "linear-gradient(135deg, #059669 0%, #0284C7 100%)",
        "primary": "#059669",
    },
    "cyber_tech": {
        "bg": "#060B18",
        "glow1": "rgba(6, 182, 212, 0.24)",
        "glow2": "rgba(139, 92, 246, 0.22)",
        "grid": "rgba(56, 189, 248, 0.08)",
        "primary_grad": "linear-gradient(135deg, #06B6D4 0%, #3B82F6 52%, #8B5CF6 100%)",
        "primary": "#38BDF8",
        "dark": "1",
    },
    "glass_aurora": {
        "bg": "#F7F9FF",
        "glow1": "rgba(56, 189, 248, 0.24)",
        "glow2": "rgba(167, 139, 250, 0.22)",
        "grid": "rgba(99, 102, 241, 0.035)",
        "primary_grad": "linear-gradient(135deg, #0EA5E9 0%, #6366F1 52%, #A855F7 100%)",
        "primary": "#4F46E5",
        "aurora": "1",
    },
    "swiss_editorial": {
        "bg": "#F6F4EE",
        "glow1": "rgba(217, 56, 30, 0.03)",
        "glow2": "rgba(20, 20, 20, 0.02)",
        "grid": "rgba(20, 20, 20, 0.048)",
        "primary_grad": "linear-gradient(135deg, #141414 0%, #292524 100%)",
        "primary": "#D9381E",
        "swiss": "1",
    },
}

CYBER_THEME_COLORS: tuple[str, ...] = ("#FB7185", "#38BDF8", "#C084FC", "#34D399")

ACCENT_MAP: dict[str, tuple[str, str]] = {
    "red": ("#DC2626", "#FEF2F2"),
    "blue": ("#2563EB", "#EFF6FF"),
    "purple": ("#7C3AED", "#F5F3FF"),
    "green": ("#059669", "#ECFDF5"),
    "indigo": ("#4F46E5", "#EEF2FF"),
    "teal": ("#0D9488", "#F0FDFA"),
    "orange": ("#EA580C", "#FFF7ED"),
}

BAR_GRADIENTS: dict[str, str] = {
    "red": "linear-gradient(90deg, #EF4444, #F97316)",
    "blue": "linear-gradient(90deg, #2563EB, #38BDF8)",
    "indigo": "linear-gradient(90deg, #4F46E5, #818CF8)",
    "purple": "linear-gradient(90deg, #7C3AED, #A78BFA)",
    "teal": "linear-gradient(90deg, #0D9488, #2DD4BF)",
    "green": "linear-gradient(90deg, #059669, #34D399)",
    "slate": "linear-gradient(90deg, #64748B, #94A3B8)",
}

CARD_TOP_GRADIENTS: tuple[str, ...] = (
    "linear-gradient(90deg, #EF4444, #F97316)",
    "linear-gradient(90deg, #2563EB, #06B6D4)",
    "linear-gradient(90deg, #7C3AED, #EC4899)",
    "linear-gradient(90deg, #059669, #10B981)",
)
CARD_THEME_COLORS: tuple[str, ...] = ("#DC2626", "#2563EB", "#7C3AED", "#059669")


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _esc_multiline(val: Any) -> str:
    return _esc(val).replace("\n", "<br/>")


def _image_to_data_uri(img_path: Path) -> str:
    """将本地图片转为 Base64 Data URI，保证 Playwright set_content 离线零权限问题。"""
    if not img_path.is_file():
        raise FileNotFoundError(f"插画/配图文件不存在: {img_path}")
    mime, _ = mimetypes.guess_type(str(img_path))
    mime = mime or "image/png"
    b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _load_echarts_js() -> str:
    if not ECHARTS_JS_PATH.is_file():
        raise FileNotFoundError(
            f"缺少离线 ECharts 脚本：{ECHARTS_JS_PATH}，请下载 echarts.min.js 至该路径"
        )
    return ECHARTS_JS_PATH.read_text(encoding="utf-8")


def _common_css(theme_name: str, width: int = 1080, height: int = 1440) -> str:
    t = THEMES.get(theme_name, THEMES["editorial_light"])
    return f"""
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  width: {width}px;
  height: {height}px;
  overflow: hidden;
  font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans SC", "Segoe UI", sans-serif;
  background-color: {t["bg"]};
  background-image:
    radial-gradient(circle at 12% 8%, {t["glow1"]} 0%, transparent 42%),
    radial-gradient(circle at 90% 92%, {t["glow2"]} 0%, transparent 40%),
    linear-gradient({t["grid"]} 1px, transparent 1px),
    linear-gradient(90deg, {t["grid"]} 1px, transparent 1px);
  background-size: 100% 100%, 100% 100%, 36px 36px, 36px 36px;
  color: #0F172A;
  -webkit-font-smoothing: antialiased;
}}
.canvas {{
  width: {width}px;
  height: {height}px;
  padding: 54px 52px 46px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}}
.pill {{
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 10px 22px;
  border-radius: 999px;
  background: #0F172A;
  color: #FFFFFF;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: 1px;
}}
.pill-dot {{ width: 10px; height: 10px; border-radius: 50%; background: #38BDF8; }}
.page-num {{
  font-size: 24px; font-weight: 800; color: #64748B; letter-spacing: 2px;
  padding-top: 8px; white-space: nowrap;
}}
.top-bar {{ display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 20px; }}
.q-badge {{ display: inline-flex; align-items: center; gap: 14px; margin-bottom: 8px; }}
.q-range {{ font-size: 32px; font-weight: 900; color: #0F172A; }}
.q-theme {{ font-size: 22px; font-weight: 700; color: #475569; }}
.badge {{
  display: inline-flex; align-items: center; justify-content: center;
  padding: 4px 12px; border-radius: 8px; font-size: 18px; font-weight: 700;
  flex-shrink: 0; line-height: 1.25; white-space: nowrap;
}}
.badge-cn {{ background: #FEF2F2; color: #DC2626; border: 1.5px solid #FECACA; }}
.badge-intl {{ background: #EFF6FF; color: #2563EB; border: 1.5px solid #BFDBFE; }}
.badge-green {{ background: #ECFDF5; color: #059669; border: 1.5px solid #A7F3D0; }}
.badge-purple {{ background: #F5F3FF; color: #7C3AED; border: 1.5px solid #DDD6FE; }}
.badge-neutral {{ background: #F1F5F9; color: #334155; border: 1.5px solid #CBD5E1; }}
.tag-cat {{
  display: inline-flex; align-items: center; padding: 3px 10px; border-radius: 6px;
  background: #F1F5F9; color: #475569; font-size: 17px; font-weight: 600;
  margin-left: 8px; white-space: nowrap;
}}
.date-chip {{
  font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
  font-size: 18px; font-weight: 700; color: #64748B; margin-left: 8px; white-space: nowrap;
}}
.footer {{
  margin-top: 18px; display: flex; justify-content: space-between; align-items: center;
  padding: 15px 24px; border-radius: 18px; background: #0F172A; color: #FFFFFF; gap: 14px;
}}
.footer-left {{
  font-size: 18.5px; font-weight: 600; color: #E2E8F0;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}}
.footer-right {{ font-size: 19.5px; font-weight: 800; color: #38BDF8; flex-shrink: 0; white-space: nowrap; }}
""" + (
        _cyber_dark_override_css()
        if t.get("dark")
        else (
            _glass_aurora_override_css()
            if t.get("aurora")
            else (_swiss_editorial_override_css() if t.get("swiss") else "")
        )
    )


def _swiss_editorial_override_css() -> str:
    """瑞士网格与杂志编辑风高优先级覆写样式（克制纸感底色 + 国际朱红点缀 + 利落印刷边框）。"""
    return """
html body {
  background-color: #F6F4EE !important;
  background-image:
    linear-gradient(rgba(20, 20, 20, 0.048) 1px, transparent 1px),
    linear-gradient(90deg, rgba(20, 20, 20, 0.048) 1px, transparent 1px) !important;
  background-size: 32px 32px, 32px 32px !important;
  color: #141414 !important;
  font-family: "Noto Serif SC", "Source Han Serif SC", "Microsoft YaHei", "PingFang SC", sans-serif !important;
}
html body .canvas {
  padding: 50px 54px 44px !important;
}
html body .top-bar {
  padding-bottom: 16px !important;
  border-bottom: 2px solid #141414 !important;
  margin-bottom: 22px !important;
}
html body .pill {
  background: transparent !important;
  color: #141414 !important;
  border: 1.5px solid #141414 !important;
  border-radius: 2px !important;
  padding: 7px 16px !important;
  font-size: 19px !important;
  font-weight: 800 !important;
  letter-spacing: 2.2px !important;
  text-transform: uppercase !important;
  box-shadow: none !important;
}
html body .pill-dot {
  width: 9px !important;
  height: 9px !important;
  border-radius: 0 !important;
  background: #D9381E !important;
}
html body .page-num {
  font-family: "Consolas", "SFMono-Regular", "Segoe UI", monospace !important;
  color: #D9381E !important;
  font-size: 22px !important;
  letter-spacing: 2.5px !important;
}
html body .q-range {
  color: #141414 !important;
  letter-spacing: -0.5px !important;
}
html body .q-theme {
  color: #57534E !important;
}
html body .highlight-line {
  background: #141414 !important;
  color: #FAF8F4 !important;
  border-radius: 3px !important;
  border-left: 8px solid #D9381E !important;
  box-shadow: 6px 6px 0 rgba(20, 20, 20, 0.14) !important;
}
html body .topic-chip {
  background: #FAF8F4 !important;
  color: #1C1917 !important;
  border: 1.5px solid #1C1917 !important;
  border-radius: 2px !important;
  box-shadow: none !important;
}
html body .q-card, html body .month-card, html body .col-box, html body .kpi-card,
html body .panel, html body .list-card, html body .chart-wrap, html body .caption-card,
html body .art-frame {
  background: #FCFBF8 !important;
  border: 1.5px solid #292524 !important;
  border-radius: 4px !important;
  box-shadow: 4px 4px 0 rgba(20, 20, 20, 0.08) !important;
}
html body .q-card::before {
  height: 4px !important;
  background: #D9381E !important;
}
html body .ag-item, html body .tier-card, html body .panel-note, html body .chart-note {
  background: #F4F1EA !important;
  border: 1px solid #D6D3CD !important;
  border-radius: 3px !important;
}
html body .month-header, html body .col-head, html body .panel-head {
  border-bottom: 1.5px solid #292524 !important;
}
html body .q-months, html body .col-sub, html body .panel-src, html body .tag-cat {
  background: #EAE5DA !important;
  color: #292524 !important;
  border-radius: 2px !important;
  border: 1px solid #C7C1B5 !important;
}
html body .badge {
  border-radius: 2px !important;
  font-weight: 800 !important;
}
html body .badge-cn {
  background: #D9381E !important;
  color: #FFFFFF !important;
  border-color: #D9381E !important;
}
html body .badge-intl {
  background: #141414 !important;
  color: #FAF8F4 !important;
  border-color: #141414 !important;
}
html body .q-code {
  background: #141414 !important;
  color: #FAF8F4 !important;
  border-radius: 2px !important;
  border-left: 5px solid #D9381E !important;
  font-family: "Consolas", "SFMono-Regular", "Microsoft YaHei", monospace !important;
}
html body .list-num {
  background: #141414 !important;
  color: #FAF8F4 !important;
  border-radius: 3px !important;
  font-family: "Consolas", "SFMono-Regular", monospace !important;
}
html body .item-tag {
  background: #EAE5DA !important;
  color: #141414 !important;
  border: 1px solid #C7C1B5 !important;
  border-radius: 2px !important;
}
html body .tip-box {
  background: #FDF4F2 !important;
  border: 1.5px solid #D9381E !important;
  border-left: 6px solid #D9381E !important;
  border-radius: 3px !important;
  color: #1C1917 !important;
}
html body .footer {
  background: transparent !important;
  color: #141414 !important;
  border-top: 2px solid #141414 !important;
  border-radius: 0 !important;
  padding: 14px 4px 0 !important;
  box-shadow: none !important;
}
html body .footer-left {
  color: #44403C !important;
  font-weight: 700 !important;
}
html body .footer-right {
  color: #D9381E !important;
  font-family: "Consolas", "SFMono-Regular", "Microsoft YaHei", monospace !important;
  letter-spacing: 1px !important;
}
"""


def _glass_aurora_override_css() -> str:
    """浅色极光玻璃风覆写样式（珍珠白弥散极光 + 磨砂毛玻璃卡片 + 柔和晶体描边）。"""
    return """
html body {
  background-color: #F7F9FF !important;
  background-image:
    radial-gradient(circle at 12% 8%, rgba(56, 189, 248, 0.26) 0%, transparent 44%),
    radial-gradient(circle at 88% 14%, rgba(167, 139, 250, 0.22) 0%, transparent 42%),
    radial-gradient(circle at 18% 88%, rgba(45, 212, 191, 0.18) 0%, transparent 42%),
    radial-gradient(circle at 86% 90%, rgba(244, 114, 182, 0.15) 0%, transparent 40%),
    linear-gradient(rgba(99, 102, 241, 0.032) 1px, transparent 1px),
    linear-gradient(90deg, rgba(99, 102, 241, 0.032) 1px, transparent 1px) !important;
  background-size: 100% 100%, 100% 100%, 100% 100%, 100% 100%, 36px 36px, 36px 36px !important;
  color: #0F172A !important;
}
html body .pill {
  background: rgba(255, 255, 255, 0.80) !important;
  backdrop-filter: blur(16px) !important;
  color: #1E293B !important;
  border: 1.5px solid rgba(255, 255, 255, 0.95) !important;
  box-shadow: 0 8px 24px rgba(99, 102, 241, 0.12), 0 0 0 1px rgba(148, 163, 184, 0.16) !important;
}
html body .pill-dot {
  background: linear-gradient(135deg, #0EA5E9, #8B5CF6) !important;
  box-shadow: 0 0 8px rgba(99, 102, 241, 0.45) !important;
}
html body .highlight-line {
  box-shadow: 0 18px 40px rgba(99, 102, 241, 0.26), inset 0 1px 0 rgba(255, 255, 255, 0.35) !important;
}
html body .topic-chip {
  background: rgba(255, 255, 255, 0.78) !important;
  backdrop-filter: blur(12px) !important;
  border: 1.5px solid rgba(255, 255, 255, 0.92) !important;
  box-shadow: 0 6px 18px rgba(99, 102, 241, 0.08), 0 0 0 1px rgba(199, 210, 254, 0.45) !important;
  color: #1E293B !important;
}
html body .q-card, html body .month-card, html body .col-box, html body .kpi-card,
html body .panel, html body .list-card, html body .chart-wrap, html body .caption-card,
html body .art-frame {
  background: rgba(255, 255, 255, 0.76) !important;
  backdrop-filter: blur(18px) !important;
  border: 1.5px solid rgba(255, 255, 255, 0.94) !important;
  box-shadow: 0 14px 36px rgba(99, 102, 241, 0.08), 0 0 0 1px rgba(199, 210, 254, 0.48), inset 0 1px 0 rgba(255, 255, 255, 0.96) !important;
}
html body .ag-item, html body .tier-card, html body .panel-note, html body .chart-note {
  background: rgba(248, 250, 255, 0.74) !important;
  border: 1.5px solid rgba(199, 210, 254, 0.55) !important;
}
html body .month-header, html body .col-head, html body .panel-head {
  border-bottom: 1.5px solid rgba(148, 163, 184, 0.24) !important;
}
html body .q-months, html body .col-sub, html body .panel-src {
  background: rgba(238, 242, 255, 0.85) !important;
  color: #4338CA !important;
  border: 1px solid rgba(199, 210, 254, 0.65) !important;
}
html body .tip-box {
  background: linear-gradient(135deg, rgba(224, 242, 254, 0.82) 0%, rgba(237, 233, 254, 0.82) 100%) !important;
  backdrop-filter: blur(14px) !important;
  border: 1.5px solid rgba(129, 140, 248, 0.55) !important;
  box-shadow: 0 10px 26px rgba(99, 102, 241, 0.10) !important;
}
html body .footer {
  background: linear-gradient(135deg, rgba(15, 23, 42, 0.90) 0%, rgba(30, 41, 59, 0.90) 100%) !important;
  backdrop-filter: blur(16px) !important;
  border: 1.5px solid rgba(199, 210, 254, 0.35) !important;
  box-shadow: 0 12px 30px rgba(15, 23, 42, 0.16) !important;
}
html body .footer-right { color: #7DD3FC !important; }
"""


def _cyber_dark_override_css() -> str:
    """暗黑赛博科技风全局高优先级覆写样式，保证暗底玻璃拟态、发光分隔线与高对比可读性。"""
    return """
html body { color: #F8FAFC !important; background-size: 100% 100%, 100% 100%, 32px 32px, 32px 32px !important; }
html body .pill {
  background: rgba(14, 165, 233, 0.16) !important;
  color: #7DD3FC !important;
  border: 1.5px solid rgba(56, 189, 248, 0.50) !important;
  box-shadow: 0 0 22px rgba(14, 165, 233, 0.22) !important;
}
html body .pill-dot { background: #38BDF8 !important; box-shadow: 0 0 10px #38BDF8 !important; }
html body .page-num, html body .date-chip { color: #94A3B8 !important; }
html body .hero-title, html body .q-range, html body .q-label, html body .month-name,
html body .company, html body .ag-name, html body .kpi-label, html body .panel-title,
html body .bar-name, html body .bar-val, html body .tier-name, html body .list-title,
html body .cap-summary { color: #F8FAFC !important; }
html body .hero-sub, html body .q-theme, html body .q-list, html body .event-desc,
html body .ag-desc, html body .tier-desc, html body .list-desc, html body .pt-item { color: #CBD5E1 !important; }
html body .highlight-line {
  box-shadow: 0 18px 44px rgba(14, 165, 233, 0.36), inset 0 1px 0 rgba(255, 255, 255, 0.25) !important;
}
html body .topic-chip {
  background: rgba(15, 23, 42, 0.82) !important;
  border: 1.5px solid rgba(56, 189, 248, 0.30) !important;
  color: #E0F2FE !important;
  box-shadow: 0 6px 18px rgba(2, 6, 23, 0.40) !important;
}
html body .q-card, html body .month-card, html body .col-box, html body .kpi-card,
html body .panel, html body .list-card, html body .chart-wrap, html body .caption-card,
html body .art-frame {
  background: rgba(13, 21, 38, 0.86) !important;
  border: 1.5px solid rgba(56, 189, 248, 0.26) !important;
  box-shadow: 0 14px 36px rgba(2, 6, 23, 0.56), inset 0 1px 0 rgba(125, 211, 252, 0.14) !important;
}
html body .q-months, html body .col-sub, html body .panel-src {
  background: rgba(56, 189, 248, 0.14) !important;
  color: #7DD3FC !important;
  border: 1px solid rgba(56, 189, 248, 0.28) !important;
}
html body .month-header, html body .col-head, html body .panel-head {
  border-bottom: 1.5px solid rgba(56, 189, 248, 0.28) !important;
}
html body .month-num { color: #38BDF8 !important; text-shadow: 0 0 16px rgba(56, 189, 248, 0.40) !important; }
html body .month-sub {
  background: rgba(56, 189, 248, 0.14) !important;
  color: #7DD3FC !important;
  border: 1px solid rgba(56, 189, 248, 0.32) !important;
}
html body .badge-cn { background: rgba(244, 63, 94, 0.20) !important; color: #FDA4AF !important; border: 1.5px solid rgba(251, 113, 133, 0.45) !important; }
html body .badge-intl { background: rgba(56, 189, 248, 0.18) !important; color: #7DD3FC !important; border: 1.5px solid rgba(56, 189, 248, 0.45) !important; }
html body .badge-green { background: rgba(16, 185, 129, 0.20) !important; color: #6EE7B7 !important; border: 1.5px solid rgba(52, 211, 153, 0.45) !important; }
html body .badge-purple { background: rgba(168, 85, 247, 0.20) !important; color: #D8B4FE !important; border: 1.5px solid rgba(192, 132, 252, 0.45) !important; }
html body .badge-neutral { background: rgba(148, 163, 184, 0.16) !important; color: #CBD5E1 !important; border: 1.5px solid rgba(148, 163, 184, 0.35) !important; }
html body .tag-cat {
  background: rgba(30, 41, 59, 0.90) !important;
  color: #93C5FD !important;
  border: 1px solid rgba(56, 189, 248, 0.22) !important;
}
html body .ag-item, html body .tier-card, html body .panel-note, html body .chart-note {
  background: rgba(22, 33, 58, 0.78) !important;
  border: 1.5px solid rgba(56, 189, 248, 0.20) !important;
}
html body .intl-title { color: #38BDF8 !important; }
html body .cn-title { color: #FB7185 !important; }
html body .ag-meta-intl, html body .tag-intl {
  background: rgba(56, 189, 248, 0.18) !important;
  color: #7DD3FC !important;
  border: 1px solid rgba(56, 189, 248, 0.35) !important;
}
html body .ag-meta-cn, html body .tag-cn {
  background: rgba(244, 63, 94, 0.20) !important;
  color: #FDA4AF !important;
  border: 1px solid rgba(251, 113, 133, 0.38) !important;
}
html body .tag-mix { background: rgba(168, 85, 247, 0.22) !important; color: #D8B4FE !important; }
html body .bar-track { background: rgba(30, 41, 59, 0.90) !important; }
html body .list-num {
  background: rgba(56, 189, 248, 0.16) !important;
  color: #38BDF8 !important;
  border: 1.5px solid rgba(56, 189, 248, 0.42) !important;
}
html body .item-tag {
  background: rgba(139, 92, 246, 0.22) !important;
  color: #C4B5FD !important;
  border: 1px solid rgba(167, 139, 250, 0.38) !important;
}
html body .tip-box {
  background: linear-gradient(135deg, rgba(14, 165, 233, 0.16) 0%, rgba(99, 102, 241, 0.18) 100%) !important;
  border: 1.5px solid rgba(56, 189, 248, 0.50) !important;
  color: #F8FAFC !important;
}
html body .footer {
  background: rgba(10, 17, 34, 0.94) !important;
  border: 1.5px solid rgba(56, 189, 248, 0.36) !important;
  box-shadow: 0 10px 28px rgba(2, 6, 23, 0.55), 0 0 18px rgba(14, 165, 233, 0.15) !important;
}
"""


def _badge_cls(tone: str) -> str:
    mapping = {
        "cn": "badge-cn",
        "red": "badge-cn",
        "intl": "badge-intl",
        "blue": "badge-intl",
        "green": "badge-green",
        "purple": "badge-purple",
    }
    return mapping.get((tone or "").lower(), "badge-neutral")


def _render_cover_html(card: dict[str, Any], page_label: str, theme_name: str, _base_dir: Path) -> str:
    t = THEMES.get(theme_name, THEMES["editorial_light"])
    chips = "".join(f'<div class="topic-chip">{_esc(c)}</div>' for c in card.get("chips", []))
    grid_cards_html: list[str] = []
    palette_colors = CYBER_THEME_COLORS if t.get("dark") else CARD_THEME_COLORS
    for idx, box in enumerate(card.get("grid", [])[:4]):
        top_grad = CARD_TOP_GRADIENTS[idx % len(CARD_TOP_GRADIENTS)]
        theme_color = palette_colors[idx % len(palette_colors)]
        lines = box.get("lines", [])
        lines_html = "<br/>".join(_esc(line) for line in lines) if isinstance(lines, list) else _esc_multiline(lines)
        grid_cards_html.append(
            f"""
            <div class="q-card" style="--bar:{top_grad}; --c:{theme_color};">
              <div class="q-head">
                <span class="q-label">{_esc(box.get("label", ""))}</span>
                <span class="q-months">{_esc(box.get("badge", ""))}</span>
              </div>
              <div class="q-theme-sm">{_esc(box.get("theme", ""))}</div>
              <div class="q-list">{lines_html}</div>
            </div>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" /><style>
{_common_css(theme_name)}
.cover-top {{ display: flex; justify-content: space-between; align-items: center; }}
.hero {{ margin-top: 34px; }}
.hero-kicker {{ font-size: 27px; font-weight: 700; color: {t["primary"]}; letter-spacing: 1.5px; margin-bottom: 16px; }}
.hero-title {{ font-size: 90px; font-weight: 900; line-height: 1.16; letter-spacing: -2px; color: #0F172A; }}
.highlight-line {{
  display: inline-block; margin-top: 12px; padding: 6px 24px 12px; border-radius: 22px;
  background: {t["primary_grad"]}; color: #FFFFFF; box-shadow: 0 18px 40px rgba(37, 99, 235, 0.24);
}}
.hero-sub {{ margin-top: 26px; font-size: 30px; font-weight: 600; color: #475569; line-height: 1.5; }}
.tags-row {{ margin-top: 24px; display: flex; flex-wrap: wrap; gap: 12px; }}
.topic-chip {{
  padding: 9px 18px; border-radius: 14px; background: #FFFFFF; border: 2px solid #E2E8F0;
  font-size: 21px; font-weight: 700; color: #1E293B; box-shadow: 0 4px 12px rgba(15, 23, 42, 0.04);
}}
.grid-q {{ margin-top: 34px; display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
.q-card {{
  background: #FFFFFF; border: 2px solid #E2E8F0; border-radius: 24px; padding: 25px 26px 23px;
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.05); position: relative; overflow: hidden;
}}
.q-card::before {{ content: ""; position: absolute; top: 0; left: 0; right: 0; height: 8px; background: var(--bar); }}
.q-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }}
.q-label {{ font-size: 30px; font-weight: 900; color: #0F172A; }}
.q-months {{ font-size: 20px; font-weight: 700; color: #64748B; background: #F1F5F9; padding: 4px 13px; border-radius: 999px; white-space: nowrap; }}
.q-theme-sm {{ font-size: 23px; font-weight: 800; color: var(--c); margin-bottom: 10px; }}
.q-list {{ font-size: 21px; font-weight: 600; color: #334155; line-height: 1.52; }}
</style></head><body>
  <div class="canvas">
    <div>
      <div class="cover-top">
        <div class="pill"><span class="pill-dot"></span>{_esc(card.get("pill", "ANNUAL BRIEF"))}</div>
        <div class="page-num">{_esc(page_label)}</div>
      </div>
      <div class="hero">
        <div class="hero-kicker">{_esc(card.get("kicker", ""))}</div>
        <div class="hero-title">{_esc(card.get("title_line1", ""))}<br/><span class="highlight-line">{_esc(card.get("title_line2", ""))}</span></div>
        <div class="hero-sub">{_esc_multiline(card.get("subtitle", ""))}</div>
        <div class="tags-row">{chips}</div>
      </div>
      <div class="grid-q">{''.join(grid_cards_html)}</div>
    </div>
    <div class="footer">
      <div class="footer-left">{_esc(card.get("footer_left", ""))}</div>
      <div class="footer-right">{_esc(card.get("footer_right", ""))}</div>
    </div>
  </div>
</body></html>
"""


def _render_timeline_html(card: dict[str, Any], page_label: str, theme_name: str, _base_dir: Path) -> str:
    accent, accent_soft = ACCENT_MAP.get(str(card.get("accent", "blue")).lower(), ACCENT_MAP["blue"])
    sections_html: list[str] = []
    for sec in card.get("sections", []):
        items_html: list[str] = []
        for item in sec.get("items", []):
            badge_html = f'<span class="badge {_badge_cls(item.get("tone", "intl"))}">{_esc(item.get("badge", ""))}</span>' if item.get("badge") else ""
            cat_html = f'<span class="tag-cat">{_esc(item.get("category", ""))}</span>' if item.get("category") else ""
            date_html = f'<span class="date-chip">{_esc(item.get("date", ""))}</span>' if item.get("date") else ""
            items_html.append(
                f"""<div class="event-row">
                  <div class="event-head">{badge_html}<span class="company">{_esc(item.get("title", ""))}</span>{cat_html}{date_html}</div>
                  <div class="event-desc">{_esc(item.get("desc", ""))}</div>
                </div>"""
            )
        sections_html.append(
            f"""<div class="month-card">
              <div class="month-header">
                <div class="month-left"><span class="month-num">{_esc(sec.get("code", ""))}</span><span class="month-name">{_esc(sec.get("label", ""))}</span></div>
                <div class="month-sub">{_esc(sec.get("subtitle", ""))}</div>
              </div>
              <div class="events">{''.join(items_html)}</div>
            </div>"""
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" /><style>
{_common_css(theme_name)}
.q-code {{ padding: 6px 20px; border-radius: 14px; background: {accent}; color: #FFFFFF; font-size: 30px; font-weight: 900; letter-spacing: 1px; white-space: nowrap; }}
.months-stack {{ display: flex; flex-direction: column; gap: 18px; flex: 1; }}
.month-card {{ background: #FFFFFF; border: 2px solid #E2E8F0; border-radius: 24px; padding: 18px 24px 20px; box-shadow: 0 8px 24px rgba(15, 23, 42, 0.045); }}
.month-header {{ display: flex; justify-content: space-between; align-items: center; padding-bottom: 11px; margin-bottom: 12px; border-bottom: 2px dashed #E2E8F0; gap: 12px; }}
.month-left {{ display: flex; align-items: baseline; gap: 10px; white-space: nowrap; }}
.month-num {{ font-size: 33px; font-weight: 900; color: {accent}; line-height: 1; }}
.month-name {{ font-size: 25px; font-weight: 800; color: #0F172A; }}
.month-sub {{ font-size: 18.5px; font-weight: 700; color: {accent}; background: {accent_soft}; padding: 4px 13px; border-radius: 999px; white-space: nowrap; }}
.events {{ display: flex; flex-direction: column; gap: 12px; }}
.event-row {{ display: flex; flex-direction: column; gap: 4px; }}
.event-head {{ display: flex; align-items: center; flex-wrap: nowrap; }}
.company {{ font-size: 21px; font-weight: 800; color: #0F172A; margin-left: 10px; }}
.event-desc {{ font-size: 20px; font-weight: 500; color: #334155; line-height: 1.4; padding-left: 2px; }}
</style></head><body>
  <div class="canvas">
    <div class="top-bar">
      <div>
        <div class="q-badge"><span class="q-code">{_esc(card.get("badge", ""))}</span><span class="q-range">{_esc(card.get("heading", ""))}</span></div>
        <div class="q-theme">{_esc(card.get("subtitle", ""))}</div>
      </div>
      <div class="page-num">{_esc(page_label)}</div>
    </div>
    <div class="months-stack">{''.join(sections_html)}</div>
    <div class="footer">
      <div class="footer-left">{_esc(card.get("footer_left", ""))}</div>
      <div class="footer-right">{_esc(card.get("footer_right", ""))}</div>
    </div>
  </div>
</body></html>
"""


def _render_matrix_html(card: dict[str, Any], page_label: str, theme_name: str, _base_dir: Path) -> str:
    cols_html: list[str] = []
    for idx, col in enumerate(card.get("columns", [])[:2]):
        tone = str(col.get("tone", "intl" if idx == 0 else "cn")).lower()
        title_cls = "intl-title" if tone in ("intl", "blue") else "cn-title"
        meta_cls = "ag-meta-intl" if tone in ("intl", "blue") else "ag-meta-cn"
        items_html = [
            f"""<div class="ag-item">
              <div class="ag-top"><span class="ag-name">{_esc(it.get("name", ""))}</span>{f'<span class="ag-meta {meta_cls}">{_esc(it.get("meta", ""))}</span>' if it.get("meta") else ''}</div>
              <div class="ag-desc">{_esc(it.get("desc", ""))}</div>
            </div>"""
            for it in col.get("items", [])
        ]
        cols_html.append(
            f"""<div class="col-box">
              <div class="col-head"><span class="col-title {title_cls}">{_esc(col.get("title", ""))}</span><span class="col-sub">{_esc(col.get("subtitle", ""))}</span></div>
              <div class="col-items">{''.join(items_html)}</div>
            </div>"""
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" /><style>
{_common_css(theme_name)}
.q-code {{ padding: 6px 18px; border-radius: 14px; background: linear-gradient(135deg, #0F172A 0%, #334155 100%); color: #38BDF8; font-size: 26px; font-weight: 900; letter-spacing: 1px; white-space: nowrap; }}
.cols {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; flex: 1; }}
.col-box {{ background: #FFFFFF; border: 2px solid #E2E8F0; border-radius: 24px; padding: 22px; box-shadow: 0 8px 24px rgba(15, 23, 42, 0.045); display: flex; flex-direction: column; justify-content: space-between; }}
.col-head {{ display: flex; align-items: center; justify-content: space-between; padding-bottom: 12px; border-bottom: 2px dashed #E2E8F0; gap: 8px; }}
.col-title {{ font-size: 25px; font-weight: 900; white-space: nowrap; }}
.intl-title {{ color: #2563EB; }} .cn-title {{ color: #DC2626; }}
.col-sub {{ font-size: 16px; font-weight: 700; color: #64748B; background: #F1F5F9; padding: 4px 10px; border-radius: 999px; white-space: nowrap; }}
.col-items {{ display: flex; flex-direction: column; gap: 16px; flex: 1; justify-content: space-between; margin-top: 14px; }}
.ag-item {{ padding: 15px 16px; border-radius: 16px; background: #F8FAFC; border: 1.5px solid #E2E8F0; flex: 1; display: flex; flex-direction: column; justify-content: center; }}
.ag-top {{ display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; }}
.ag-name {{ font-size: 20px; font-weight: 900; color: #0F172A; white-space: nowrap; }}
.ag-meta {{ font-size: 15.5px; font-weight: 700; padding: 3px 9px; border-radius: 6px; white-space: nowrap; flex-shrink: 0; }}
.ag-meta-intl {{ background: #DBEAFE; color: #1D4ED8; }} .ag-meta-cn {{ background: #FEE2E2; color: #B91C1C; }}
.ag-desc {{ font-size: 18px; font-weight: 500; color: #334155; line-height: 1.44; }}
</style></head><body>
  <div class="canvas">
    <div class="top-bar">
      <div>
        <div class="q-badge"><span class="q-code">{_esc(card.get("badge", "MATRIX"))}</span><span class="q-range">{_esc(card.get("heading", ""))}</span></div>
        <div class="q-theme">{_esc(card.get("subtitle", ""))}</div>
      </div>
      <div class="page-num">{_esc(page_label)}</div>
    </div>
    <div class="cols">{''.join(cols_html)}</div>
    <div class="footer">
      <div class="footer-left">{_esc(card.get("footer_left", ""))}</div>
      <div class="footer-right">{_esc(card.get("footer_right", ""))}</div>
    </div>
  </div>
</body></html>
"""


def _render_panel(panel: dict[str, Any]) -> str:
    kind = str(panel.get("kind", "bars")).lower()
    src_html = f'<span class="panel-src">{_esc(panel.get("source", ""))}</span>' if panel.get("source") else ""
    note_html = f'<div class="panel-note">{_esc(panel.get("note", ""))}</div>' if panel.get("note") else ""

    if kind == "tiers":
        cards = []
        for item in panel.get("items", []):
            tone = str(item.get("tone", "intl")).lower()
            tag_cls = "tag-cn" if tone in ("cn", "red") else ("tag-mix" if tone in ("mix", "purple") else "tag-intl")
            cards.append(
                f"""<div class="tier-card">
                  <div class="tier-head"><span class="tier-name">{_esc(item.get("name", ""))}</span><span class="tier-tag {tag_cls}">{_esc(item.get("tag", ""))}</span></div>
                  <div class="tier-desc">{_esc(item.get("desc", ""))}</div>
                </div>"""
            )
        body_html = f'<div class="tier-list">{"".join(cards)}</div>'
    else:
        bars = []
        for item in panel.get("items", []):
            pct = max(5, min(100, int(item.get("percent", 50))))
            grad = BAR_GRADIENTS.get(str(item.get("color", "blue")).lower(), BAR_GRADIENTS["blue"])
            bars.append(
                f"""<div class="bar-item">
                  <div class="bar-top"><span class="bar-name">{_esc(item.get("name", ""))}</span><span class="bar-val">{_esc(item.get("value", ""))}</span></div>
                  <div class="bar-track"><div class="bar-fill" style="width:{pct}%; background:{grad};"></div></div>
                </div>"""
            )
        body_html = f'<div class="bars">{"".join(bars)}</div>'

    return f"""<div class="panel"><div><div class="panel-head"><span class="panel-title">{_esc(panel.get("title", ""))}</span>{src_html}</div>{body_html}</div>{note_html}</div>"""


def _render_chart_html(card: dict[str, Any], page_label: str, theme_name: str, _base_dir: Path) -> str:
    kpis_html = []
    for kpi in card.get("kpis", [])[:3]:
        color_hex = ACCENT_MAP.get(str(kpi.get("color", "blue")).lower(), ACCENT_MAP["blue"])[0]
        kpis_html.append(
            f"""<div class="kpi-card">
              <div class="kpi-num" style="color:{color_hex};">{_esc(kpi.get("value", ""))}</div>
              <div class="kpi-label">{_esc(kpi.get("label", ""))}</div>
              <div class="kpi-sub">{_esc(kpi.get("sub", ""))}</div>
            </div>"""
        )

    left_panels = "".join(_render_panel(p) for p in card.get("left_panels", []))
    right_panels = "".join(_render_panel(p) for p in card.get("right_panels", []))

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" /><style>
{_common_css(theme_name)}
.q-code {{ padding: 6px 18px; border-radius: 14px; background: linear-gradient(135deg, #2563EB 0%, #4F46E5 100%); color: #FFFFFF; font-size: 25px; font-weight: 900; letter-spacing: 1px; white-space: nowrap; }}
.kpi-row {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-bottom: 18px; }}
.kpi-card {{ background: #FFFFFF; border: 2px solid #E2E8F0; border-radius: 20px; padding: 16px 18px; box-shadow: 0 6px 18px rgba(15, 23, 42, 0.04); }}
.kpi-num {{ font-size: 38px; font-weight: 900; line-height: 1.1; margin-bottom: 5px; }}
.kpi-label {{ font-size: 18px; font-weight: 800; color: #0F172A; margin-bottom: 3px; }}
.kpi-sub {{ font-size: 15px; font-weight: 600; color: #64748B; line-height: 1.35; }}
.grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; flex: 1; }}
.panel-col {{ display: flex; flex-direction: column; gap: 18px; }}
.panel {{ background: #FFFFFF; border: 2px solid #E2E8F0; border-radius: 22px; padding: 20px 22px; box-shadow: 0 8px 22px rgba(15, 23, 42, 0.045); display: flex; flex-direction: column; justify-content: space-between; flex: 1; }}
.panel-head {{ display: flex; align-items: center; justify-content: space-between; gap: 8px; padding-bottom: 10px; margin-bottom: 12px; border-bottom: 2px dashed #E2E8F0; }}
.panel-title {{ font-size: 19.5px; font-weight: 900; color: #0F172A; white-space: nowrap; }}
.panel-src {{ font-size: 14.5px; font-weight: 700; color: #475569; background: #F1F5F9; padding: 3px 10px; border-radius: 999px; white-space: nowrap; }}
.bars {{ display: flex; flex-direction: column; gap: 12px; flex: 1; justify-content: center; }}
.bar-item {{ display: flex; flex-direction: column; gap: 5px; }}
.bar-top {{ display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }}
.bar-name {{ font-size: 18px; font-weight: 800; color: #1E293B; }}
.bar-val {{ font-size: 18px; font-weight: 900; color: #0F172A; white-space: nowrap; }}
.bar-track {{ width: 100%; height: 15px; border-radius: 999px; background: #F1F5F9; overflow: hidden; }}
.bar-fill {{ height: 100%; border-radius: 999px; }}
.panel-note {{ margin-top: 12px; padding: 9px 12px; border-radius: 12px; background: #F8FAFC; border: 1.5px solid #E2E8F0; font-size: 15.5px; font-weight: 600; color: #475569; line-height: 1.4; }}
.tier-list {{ display: flex; flex-direction: column; gap: 11px; flex: 1; justify-content: center; }}
.tier-card {{ padding: 11px 14px; border-radius: 14px; background: #F8FAFC; border: 1.5px solid #E2E8F0; }}
.tier-head {{ display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 4px; }}
.tier-name {{ font-size: 17.5px; font-weight: 900; color: #0F172A; white-space: nowrap; }}
.tier-tag {{ font-size: 14px; font-weight: 800; padding: 2px 9px; border-radius: 6px; white-space: nowrap; flex-shrink: 0; }}
.tag-cn {{ background: #FEE2E2; color: #B91C1C; }} .tag-intl {{ background: #DBEAFE; color: #1D4ED8; }} .tag-mix {{ background: #EDE9FE; color: #6D28D9; }}
.tier-desc {{ font-size: 16px; font-weight: 500; color: #334155; line-height: 1.42; }}
</style></head><body>
  <div class="canvas">
    <div class="top-bar">
      <div>
        <div class="q-badge"><span class="q-code">{_esc(card.get("badge", "DATA"))}</span><span class="q-range">{_esc(card.get("heading", ""))}</span></div>
        <div class="q-theme">{_esc(card.get("subtitle", ""))}</div>
      </div>
      <div class="page-num">{_esc(page_label)}</div>
    </div>
    <div class="kpi-row">{''.join(kpis_html)}</div>
    <div class="grid-2"><div class="panel-col">{left_panels}</div><div class="panel-col">{right_panels}</div></div>
    <div class="footer">
      <div class="footer-left">{_esc(card.get("footer_left", ""))}</div>
      <div class="footer-right">{_esc(card.get("footer_right", ""))}</div>
    </div>
  </div>
</body></html>
"""


def _render_list_html(card: dict[str, Any], page_label: str, theme_name: str, _base_dir: Path) -> str:
    accent, accent_soft = ACCENT_MAP.get(str(card.get("accent", "blue")).lower(), ACCENT_MAP["blue"])
    rows_html = [
        f"""<div class="list-card">
          <div class="list-num">{_esc(item.get("num", f"{idx:02d}"))}</div>
          <div class="list-body">
            <div class="list-head"><span class="list-title">{_esc(item.get("title", ""))}</span>{f'<span class="item-tag">{_esc(item.get("tag", ""))}</span>' if item.get("tag") else ''}</div>
            <div class="list-desc">{_esc(item.get("desc", ""))}</div>
          </div>
        </div>"""
        for idx, item in enumerate(card.get("items", []), start=1)
    ]
    tip_html = f'<div class="tip-box"><strong>核心结论：</strong>{_esc(card.get("callout", ""))}</div>' if card.get("callout") else ""
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" /><style>
{_common_css(theme_name)}
.q-code {{ padding: 6px 20px; border-radius: 14px; background: {accent}; color: #FFFFFF; font-size: 28px; font-weight: 900; letter-spacing: 1px; white-space: nowrap; }}
.list-stack {{ display: flex; flex-direction: column; gap: 18px; flex: 1; justify-content: center; }}
.list-card {{ background: #FFFFFF; border: 2px solid #E2E8F0; border-radius: 22px; padding: 22px 24px; box-shadow: 0 8px 22px rgba(15, 23, 42, 0.045); display: flex; gap: 20px; align-items: flex-start; }}
.list-num {{ width: 56px; height: 56px; border-radius: 16px; background: {accent_soft}; color: {accent}; font-size: 26px; font-weight: 900; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }}
.list-body {{ flex: 1; display: flex; flex-direction: column; gap: 8px; }}
.list-head {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
.list-title {{ font-size: 24px; font-weight: 900; color: #0F172A; }}
.item-tag {{ font-size: 16px; font-weight: 700; color: {accent}; background: {accent_soft}; padding: 4px 12px; border-radius: 999px; white-space: nowrap; }}
.list-desc {{ font-size: 20.5px; font-weight: 500; color: #334155; line-height: 1.48; }}
.tip-box {{ margin-top: 16px; padding: 18px 22px; border-radius: 18px; background: {accent_soft}; border: 2px solid {accent}; font-size: 20px; font-weight: 600; color: #0F172A; line-height: 1.45; }}
</style></head><body>
  <div class="canvas">
    <div class="top-bar">
      <div>
        <div class="q-badge"><span class="q-code">{_esc(card.get("badge", "GUIDE"))}</span><span class="q-range">{_esc(card.get("heading", ""))}</span></div>
        <div class="q-theme">{_esc(card.get("subtitle", ""))}</div>
      </div>
      <div class="page-num">{_esc(page_label)}</div>
    </div>
    <div class="list-stack">{''.join(rows_html)}</div>
    {tip_html}
    <div class="footer">
      <div class="footer-left">{_esc(card.get("footer_left", ""))}</div>
      <div class="footer-right">{_esc(card.get("footer_right", ""))}</div>
    </div>
  </div>
</body></html>
"""


def _render_echarts_html(card: dict[str, Any], page_label: str, theme_name: str, _base_dir: Path) -> str:
    """离线 ECharts 专业统计图表卡片：支持折线、柱状、饼/环图、雷达、桑基等任意 ECharts option。"""
    accent, _ = ACCENT_MAP.get(str(card.get("accent", "indigo")).lower(), ACCENT_MAP["indigo"])
    echarts_js = _load_echarts_js()

    # 强制关闭动画并设置清晰字体，保证无头截图首帧即完整呈现
    option = dict(card.get("option", {}))
    option["animation"] = False
    option.setdefault("textStyle", {"fontFamily": "Microsoft YaHei, PingFang SC, sans-serif"})
    option_json = json.dumps(option, ensure_ascii=False)

    kpis_html = ""
    kpis = card.get("kpis", [])[:3]
    if kpis:
        kpi_cards = []
        for k in kpis:
            c_hex = ACCENT_MAP.get(str(k.get("color", "blue")).lower(), ACCENT_MAP["blue"])[0]
            kpi_cards.append(
                f"""<div class="kpi-card">
                  <div class="kpi-num" style="color:{c_hex};">{_esc(k.get("value", ""))}</div>
                  <div class="kpi-label">{_esc(k.get("label", ""))}</div>
                </div>"""
            )
        kpis_html = f'<div class="kpi-row" style="grid-template-columns: repeat({len(kpi_cards)}, 1fr);">{"".join(kpi_cards)}</div>'

    note_html = f'<div class="chart-note">{_esc(card.get("note", ""))}</div>' if card.get("note") else ""

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" /><style>
{_common_css(theme_name)}
.q-code {{ padding: 6px 18px; border-radius: 14px; background: {accent}; color: #FFFFFF; font-size: 26px; font-weight: 900; letter-spacing: 1px; white-space: nowrap; }}
.kpi-row {{ display: grid; gap: 16px; margin-bottom: 18px; }}
.kpi-card {{ background: #FFFFFF; border: 2px solid #E2E8F0; border-radius: 18px; padding: 16px 20px; box-shadow: 0 6px 16px rgba(15,23,42,0.04); }}
.kpi-num {{ font-size: 36px; font-weight: 900; line-height: 1.1; margin-bottom: 4px; }}
.kpi-label {{ font-size: 18px; font-weight: 700; color: #334155; }}
.chart-wrap {{
  flex: 1; background: #FFFFFF; border: 2px solid #E2E8F0; border-radius: 26px;
  padding: 24px 24px 20px; box-shadow: 0 10px 28px rgba(15, 23, 42, 0.05);
  display: flex; flex-direction: column;
}}
#echarts-box {{ width: 100%; flex: 1; min-height: 520px; }}
.chart-note {{
  margin-top: 14px; padding: 12px 16px; border-radius: 14px;
  background: #F8FAFC; border: 1.5px solid #E2E8F0;
  font-size: 17px; font-weight: 600; color: #475569; line-height: 1.45;
}}
</style></head><body>
  <div class="canvas">
    <div class="top-bar">
      <div>
        <div class="q-badge"><span class="q-code">{_esc(card.get("badge", "CHART"))}</span><span class="q-range">{_esc(card.get("heading", ""))}</span></div>
        <div class="q-theme">{_esc(card.get("subtitle", ""))}</div>
      </div>
      <div class="page-num">{_esc(page_label)}</div>
    </div>
    {kpis_html}
    <div class="chart-wrap">
      <div id="echarts-box"></div>
      {note_html}
    </div>
    <div class="footer">
      <div class="footer-left">{_esc(card.get("footer_left", ""))}</div>
      <div class="footer-right">{_esc(card.get("footer_right", ""))}</div>
    </div>
  </div>
  <script>{echarts_js}</script>
  <script>
    const chart = echarts.init(document.getElementById('echarts-box'), null, {{ renderer: 'canvas' }});
    chart.setOption({option_json});
    window.__ECHARTS_READY__ = true;
  </script>
</body></html>
"""


def _render_illustration_html(card: dict[str, Any], page_label: str, theme_name: str, base_dir: Path) -> str:
    """插画/视觉图 + 高级排版混排模板（支持 split 上图下文 / poster 全幅毛玻璃两种版式）。"""
    accent, accent_soft = ACCENT_MAP.get(str(card.get("accent", "blue")).lower(), ACCENT_MAP["blue"])
    raw_img = Path(str(card.get("image", "")))
    img_path = raw_img if raw_img.is_absolute() else (base_dir / raw_img).resolve()
    data_uri = _image_to_data_uri(img_path)
    layout = str(card.get("layout", "split")).lower()

    points = card.get("points", [])
    points_html = "".join(
        f'<div class="pt-item"><span class="pt-dot"></span><span>{_esc(p)}</span></div>' for p in points
    )

    if layout == "poster":
        return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" /><style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  width: 1080px; height: 1440px; overflow: hidden; position: relative;
  font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans SC", "Segoe UI", sans-serif;
  background: #0F172A;
}}
.bg-img {{
  position: absolute; inset: 0; width: 1080px; height: 1440px; object-fit: cover;
}}
.scrim {{
  position: absolute; inset: 0;
  background: linear-gradient(180deg, rgba(15,23,42,0.35) 0%, rgba(15,23,42,0.05) 38%, rgba(15,23,42,0.84) 100%);
}}
.layer {{
  position: relative; z-index: 2; width: 1080px; height: 1440px;
  padding: 52px; display: flex; flex-direction: column; justify-content: space-between;
}}
.top-row {{ display: flex; justify-content: space-between; align-items: center; }}
.pill {{
  display: inline-flex; align-items: center; gap: 10px; padding: 10px 22px; border-radius: 999px;
  background: rgba(15,23,42,0.78); backdrop-filter: blur(12px); color: #FFFFFF;
  font-size: 22px; font-weight: 800; border: 1.5px solid rgba(255,255,255,0.22);
}}
.page-num {{ font-size: 24px; font-weight: 800; color: rgba(255,255,255,0.9); letter-spacing: 2px; }}
.glass-card {{
  background: rgba(255,255,255,0.92); backdrop-filter: blur(16px);
  border-radius: 28px; padding: 34px 36px; border: 2px solid rgba(255,255,255,0.7);
  box-shadow: 0 24px 48px rgba(0,0,0,0.28);
}}
.card-title {{ font-size: 48px; font-weight: 900; color: #0F172A; line-height: 1.2; margin-bottom: 14px; }}
.card-sub {{ font-size: 24px; font-weight: 600; color: #475569; line-height: 1.5; margin-bottom: 18px; }}
.pt-item {{ display: flex; align-items: flex-start; gap: 12px; font-size: 22px; font-weight: 700; color: #1E293B; line-height: 1.48; margin-top: 10px; }}
.pt-dot {{ width: 11px; height: 11px; border-radius: 50%; background: {accent}; margin-top: 11px; flex-shrink: 0; }}
.foot-row {{
  margin-top: 22px; padding-top: 16px; border-top: 2px dashed #CBD5E1;
  display: flex; justify-content: space-between; align-items: center;
  font-size: 20px; font-weight: 800; color: {accent};
}}
</style></head><body>
  <img class="bg-img" src="{data_uri}" />
  <div class="scrim"></div>
  <div class="layer">
    <div class="top-row">
      <div class="pill">{_esc(card.get("badge", "ILLUSTRATION"))}</div>
      <div class="page-num">{_esc(page_label)}</div>
    </div>
    <div class="glass-card">
      <div class="card-title">{_esc(card.get("heading", ""))}</div>
      <div class="card-sub">{_esc_multiline(card.get("subtitle", ""))}</div>
      {points_html}
      <div class="foot-row">
        <span>{_esc(card.get("footer_left", ""))}</span>
        <span>{_esc(card.get("footer_right", ""))}</span>
      </div>
    </div>
  </div>
</body></html>
"""

    # 默认 split 版式：上半部高清插画画框 + 下半部白底要点卡片
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" /><style>
{_common_css(theme_name)}
.q-code {{ padding: 6px 18px; border-radius: 14px; background: {accent}; color: #FFFFFF; font-size: 26px; font-weight: 900; white-space: nowrap; }}
.art-frame {{
  width: 100%; height: 670px; border-radius: 26px; overflow: hidden;
  border: 2px solid #E2E8F0; background: #FFFFFF;
  box-shadow: 0 12px 30px rgba(15,23,42,0.08); margin-bottom: 20px;
}}
.art-frame img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.caption-card {{
  flex: 1; background: #FFFFFF; border: 2px solid #E2E8F0; border-radius: 24px;
  padding: 24px 28px; box-shadow: 0 8px 22px rgba(15,23,42,0.045);
  display: flex; flex-direction: column; justify-content: center; gap: 12px;
}}
.cap-summary {{ font-size: 23px; font-weight: 800; color: #0F172A; line-height: 1.45; }}
.pt-item {{ display: flex; align-items: flex-start; gap: 12px; font-size: 20.5px; font-weight: 600; color: #334155; line-height: 1.45; }}
.pt-dot {{ width: 10px; height: 10px; border-radius: 50%; background: {accent}; margin-top: 10px; flex-shrink: 0; }}
</style></head><body>
  <div class="canvas">
    <div class="top-bar">
      <div>
        <div class="q-badge"><span class="q-code">{_esc(card.get("badge", "VISUAL"))}</span><span class="q-range">{_esc(card.get("heading", ""))}</span></div>
        <div class="q-theme">{_esc(card.get("subtitle", ""))}</div>
      </div>
      <div class="page-num">{_esc(page_label)}</div>
    </div>
    <div class="art-frame"><img src="{data_uri}" /></div>
    <div class="caption-card">
      {f'<div class="cap-summary">{_esc(card.get("summary", ""))}</div>' if card.get("summary") else ''}
      {points_html}
    </div>
    <div class="footer">
      <div class="footer-left">{_esc(card.get("footer_left", ""))}</div>
      <div class="footer-right">{_esc(card.get("footer_right", ""))}</div>
    </div>
  </div>
</body></html>
"""


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1 = 1.35
    c3 = c1 + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


def _animate_metric_text(raw: str, progress: float) -> str:
    """对含数字的指标（如 '>60%'、'2.26 亿'）按进度平滑滚动递增。"""
    import re

    m = re.search(r"(\d+(?:\.\d+)?)", raw)
    if not m:
        return raw
    num_str = m.group(1)
    target = float(num_str)
    cur = target * _ease_out_cubic(progress)
    formatted = f"{cur:.2f}" if "." in num_str and len(num_str.split(".")[1]) == 2 else (
        f"{cur:.1f}" if "." in num_str else str(int(round(cur)))
    )
    return raw[: m.start(1)] + formatted + raw[m.end(1) :]


def _render_ppt_slide_html(
    slide: dict[str, Any],
    slide_idx: int,
    slide_total: int,
    *,
    header_p: float,
    bullet_ps: list[float],
    slide_progress: float,
    exit_p: float,
    theme_name: str,
    width: int = 720,
    height: int = 960,
) -> str:
    """渲染单帧带真实缓动补间的类 PPT 幻灯片（用于 20+ FPS 丝滑动态 WEBP）。"""
    accent, accent_soft = ACCENT_MAP.get(str(slide.get("accent", "blue")).lower(), ACCENT_MAP["blue"])
    bullets = slide.get("bullets", [])

    # 页首与整页淡出缓动参数
    hp = _ease_out_cubic(header_p)
    ep = _ease_out_cubic(exit_p)
    page_opacity = 1.0 - ep
    page_shift_y = -28.0 * ep
    head_y = 26.0 * (1.0 - hp)
    metric_scale = 0.94 + 0.06 * _ease_out_back(header_p)

    bullets_html: list[str] = []
    for i, b in enumerate(bullets):
        raw_p = bullet_ps[i] if i < len(bullet_ps) else 0.0
        bp = _ease_out_cubic(raw_p)
        b_scale = 0.95 + 0.05 * _ease_out_back(raw_p)
        b_y = 30.0 * (1.0 - bp)
        bullets_html.append(
            f"""<div class="ppt-bullet" style="opacity:{bp:.3f}; transform:translate3d(0,{b_y:.1f}px,0) scale({b_scale:.4f});">
              <span class="ppt-num">{i + 1:02d}</span>
              <span class="ppt-txt">{_esc(b)}</span>
            </div>"""
        )

    overall_pct = ((slide_idx + max(0.0, min(1.0, slide_progress))) / max(slide_total, 1)) * 100.0
    metric_raw = str(slide.get("metric", ""))
    metric_display = _animate_metric_text(metric_raw, header_p) if metric_raw else ""
    metric_html = (
        f"""<div class="ppt-metric" style="opacity:{hp:.3f}; transform:translate3d(0,{head_y * 0.7:.1f}px,0) scale({metric_scale:.4f});">
          <div class="m-val">{_esc(metric_display)}</div>
          <div class="m-lbl">{_esc(slide.get("metric_label", ""))}</div>
        </div>"""
        if metric_raw
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" /><style>
{_common_css(theme_name, width=width, height=height)}
.canvas {{ width: {width}px; height: {height}px; padding: 38px 36px 34px; }}
.stage {{
  display: flex; flex-direction: column; justify-content: space-between; height: 100%;
  opacity: {page_opacity:.3f}; transform: translate3d(0,{page_shift_y:.1f}px,0);
}}
.ppt-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; }}
.ppt-tag {{ padding: 6px 16px; border-radius: 999px; background: {accent}; color: #FFFFFF; font-size: 16px; font-weight: 800; }}
.ppt-idx {{ font-size: 17px; font-weight: 800; color: #64748B; }}
.ppt-head-block {{ opacity: {hp:.3f}; transform: translate3d(0,{head_y:.1f}px,0); }}
.ppt-title {{ font-size: 42px; font-weight: 900; color: #0F172A; line-height: 1.22; margin-bottom: 10px; }}
.ppt-sub {{ font-size: 20px; font-weight: 600; color: #475569; line-height: 1.45; margin-bottom: 22px; }}
.ppt-metric {{
  background: {accent_soft}; border: 2px solid {accent}; border-radius: 20px;
  padding: 18px 22px; margin-bottom: 20px; display: flex; align-items: baseline; justify-content: space-between;
}}
.m-val {{ font-size: 44px; font-weight: 900; color: {accent}; }}
.m-lbl {{ font-size: 18px; font-weight: 800; color: #1E293B; }}
.ppt-list {{ display: flex; flex-direction: column; gap: 14px; flex: 1; }}
.ppt-bullet {{
  background: #FFFFFF; border: 2px solid #E2E8F0; border-radius: 18px;
  padding: 16px 18px; display: flex; align-items: center; gap: 14px;
  box-shadow: 0 6px 18px rgba(15,23,42,0.045);
}}
.ppt-num {{
  width: 38px; height: 38px; border-radius: 10px; background: {accent_soft}; color: {accent};
  font-size: 18px; font-weight: 900; display: flex; align-items: center; justify-content: center; flex-shrink: 0;
}}
.ppt-txt {{ font-size: 19px; font-weight: 700; color: #1E293B; line-height: 1.4; }}
.ppt-foot {{ margin-top: 16px; }}
.prog-bar {{ width: 100%; height: 8px; border-radius: 999px; background: #E2E8F0; overflow: hidden; margin-bottom: 10px; }}
.prog-fill {{ width: {overall_pct:.2f}%; height: 100%; background: {accent}; border-radius: 999px; }}
.foot-meta {{ display: flex; justify-content: space-between; font-size: 15px; font-weight: 700; color: #64748B; }}
</style></head><body>
  <div class="canvas">
    <div class="stage">
      <div>
        <div class="ppt-top">
          <span class="ppt-tag">{_esc(slide.get("tag", "SLIDE"))}</span>
          <span class="ppt-idx">SLIDE {slide_idx + 1:02d} / {slide_total:02d}</span>
        </div>
        <div class="ppt-head-block">
          <div class="ppt-title">{_esc(slide.get("title", ""))}</div>
          <div class="ppt-sub">{_esc(slide.get("subtitle", ""))}</div>
        </div>
        {metric_html}
      </div>
      <div class="ppt-list">{''.join(bullets_html)}</div>
      <div class="ppt-foot">
        <div class="prog-bar"><div class="prog-fill"></div></div>
        <div class="foot-meta">
          <span>{_esc(slide.get("footer_left", "动态演示 · 建议收藏"))}</span>
          <span>{_esc(slide.get("footer_right", "自动播放中 ▶"))}</span>
        </div>
      </div>
    </div>
  </div>
</body></html>
"""


def _render_animated_webp(
    browser: Any,
    card: dict[str, Any],
    out_path: Path,
    theme_name: str,
) -> str:
    """采用“22 FPS 缓动补间 + 变时长停留帧”策略渲染丝滑动态 WEBP（≤ 10MB）。"""
    slides = card.get("slides", [])
    if not slides:
        raise ValueError("animated_webp 类型卡片必须提供非空 slides 数组")

    width = int(card.get("width", 720))
    height = int(card.get("height", 960))
    fps = max(12, min(30, int(card.get("fps", 22))))
    frame_ms = max(33, round(1000 / fps))
    hold_ms = int(card.get("hold_ms", 1600))
    quality = int(card.get("quality", 80))

    page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
    frames: list[Image.Image] = []
    durations: list[int] = []
    try:
        total = len(slides)
        for idx, slide in enumerate(slides):
            bullets = slide.get("bullets", [])
            n_bullets = len(bullets)

            # 1) 入场 + 交错弹簧滑入时间轴（每条 bullet 动画 7 帧，间隔 4 帧启动）
            head_frames = 8
            bullet_dur = 7
            bullet_stagger = 4
            anim_frames = head_frames + (bullet_dur + max(0, n_bullets - 1) * bullet_stagger if n_bullets else 0)
            exit_frames = 6

            for f in range(anim_frames + 1):
                hp = min(1.0, f / max(head_frames, 1))
                bps = []
                for bi in range(n_bullets):
                    start_f = head_frames - 2 + bi * bullet_stagger
                    bps.append(max(0.0, min(1.0, (f - start_f) / bullet_dur)))
                prog = f / max(anim_frames + exit_frames, 1)

                html_doc = _render_ppt_slide_html(
                    slide,
                    idx,
                    total,
                    header_p=hp,
                    bullet_ps=bps,
                    slide_progress=prog,
                    exit_p=0.0,
                    theme_name=theme_name,
                    width=width,
                    height=height,
                )
                page.set_content(html_doc, wait_until="load")
                im = Image.open(io.BytesIO(page.screenshot(full_page=False))).convert("RGB")
                frames.append(im)
                # 完整入场后的最后一帧设为长停留（变时长关键帧：丝滑且极致省体积）
                durations.append(hold_ms if f == anim_frames else frame_ms)

            # 2) 页尾平滑淡出上移转场
            for ef in range(1, exit_frames + 1):
                ep = ef / exit_frames
                prog = (anim_frames + ef) / max(anim_frames + exit_frames, 1)
                html_doc = _render_ppt_slide_html(
                    slide,
                    idx,
                    total,
                    header_p=1.0,
                    bullet_ps=[1.0] * n_bullets,
                    slide_progress=prog,
                    exit_p=ep,
                    theme_name=theme_name,
                    width=width,
                    height=height,
                )
                page.set_content(html_doc, wait_until="load")
                im = Image.open(io.BytesIO(page.screenshot(full_page=False))).convert("RGB")
                frames.append(im)
                durations.append(frame_ms)
    finally:
        page.close()

    for q in (quality, 72, 62, 50):
        frames[0].save(
            out_path,
            format="WEBP",
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=0,
            quality=q,
            method=4,
        )
        if out_path.stat().st_size <= int(9.5 * 1024 * 1024):
            break

    return str(out_path)


def _render_wiki3d_card_html(card: dict[str, Any], page_label: str, theme_name: str, base_dir: Path) -> str:
    """Wiki3D 3D 剖面原理拆解卡（3:4 高清 3D 渲染视口 + 中文结构引线标注 + 杂志风要点解析）。"""
    accent, _ = ACCENT_MAP.get(str(card.get("accent", "blue")).lower(), ACCENT_MAP["blue"])
    raw_img = Path(str(card.get("_wiki3d_still_path") or card.get("image") or ""))
    img_path = raw_img if raw_img.is_absolute() else (base_dir / raw_img).resolve()
    data_uri = _image_to_data_uri(img_path)

    points = card.get("points", [])
    points_html = "".join(
        f'<div class="pt-item"><span class="pt-dot"></span><span>{_esc(p)}</span></div>' for p in points
    )
    footer_right = str(card.get("footer_right") or "3D 模型开源自 Wiki3D (MIT)")

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" /><style>
{_common_css(theme_name)}
.q-code {{ padding: 6px 18px; border-radius: 14px; background: {accent}; color: #FFFFFF; font-size: 26px; font-weight: 900; white-space: nowrap; }}
.art-frame {{
  width: 100%; height: 780px; border-radius: 26px; overflow: hidden;
  border: 2px solid #E2E8F0; background: #0B1528;
  box-shadow: 0 14px 32px rgba(15,23,42,0.12); margin-bottom: 20px;
}}
.art-frame img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.caption-card {{
  flex: 1; background: #FFFFFF; border: 2px solid #E2E8F0; border-radius: 24px;
  padding: 26px 30px; box-shadow: 0 8px 22px rgba(15,23,42,0.045);
  display: flex; flex-direction: column; justify-content: center; gap: 14px;
}}
.cap-summary {{ font-size: 25px; font-weight: 800; color: #0F172A; line-height: 1.45; }}
.pt-item {{ display: flex; align-items: flex-start; gap: 12px; font-size: 22px; font-weight: 600; color: #334155; line-height: 1.48; }}
.pt-dot {{ width: 10px; height: 10px; border-radius: 50%; background: {accent}; margin-top: 10px; flex-shrink: 0; }}
</style></head><body>
  <div class="canvas">
    <div class="top-bar">
      <div>
        <div class="q-badge"><span class="q-code">{_esc(card.get("badge", "3D 拆解"))}</span><span class="q-range">{_esc(card.get("heading", ""))}</span></div>
        <div class="q-theme">{_esc(card.get("subtitle", ""))}</div>
      </div>
      <div class="page-num">{_esc(page_label)}</div>
    </div>
    <div class="art-frame"><img src="{data_uri}" /></div>
    <div class="caption-card">
      {f'<div class="cap-summary">{_esc(card.get("summary", ""))}</div>' if card.get("summary") else ''}
      {points_html}
    </div>
    <div class="footer">
      <div class="footer-left">{_esc(card.get("footer_left", ""))}</div>
      <div class="footer-right">{_esc(footer_right)}</div>
    </div>
  </div>
</body></html>
"""


TEMPLATE_DISPATCH = {
    "cover": _render_cover_html,
    "timeline": _render_timeline_html,
    "matrix": _render_matrix_html,
    "chart": _render_chart_html,
    "list": _render_list_html,
    "echarts": _render_echarts_html,
    "illustration": _render_illustration_html,
    "wiki3d_card": _render_wiki3d_card_html,
}


_LAYOUT_CHECK_JS = """
([vw, vh]) => {
  const issues = [];
  const docEl = document.documentElement;
  const body = document.body;
  const canvas = document.querySelector('.canvas') || body;

  const rootOverflowY = Math.max(docEl.scrollHeight, body.scrollHeight, canvas.scrollHeight) - vh;
  const rootOverflowX = Math.max(docEl.scrollWidth, body.scrollWidth, canvas.scrollWidth) - vw;
  if (rootOverflowY > 6) {
    issues.push({
      kind: 'canvas_overflow_y',
      severity: 'error',
      detail: `整页内容纵向超出画布 ${Math.round(rootOverflowY)}px（可用高度 ${vh}px）`,
      sample: '',
    });
  }
  if (rootOverflowX > 6) {
    issues.push({
      kind: 'canvas_overflow_x',
      severity: 'error',
      detail: `整页内容横向超出画布 ${Math.round(rootOverflowX)}px（可用宽度 ${vw}px）`,
      sample: '',
    });
  }

  const selectors = [
    '.q-card', '.month-card', '.col-box', '.kpi-card', '.panel',
    '.list-card', '.caption-card', '.footer', '.tip-box', '.highlight-line',
    '.item', '.ag-item', '.tier-card', 'h1', 'h2'
  ];
  const seen = new Set();
  for (const sel of selectors) {
    const nodes = document.querySelectorAll(sel);
    for (const el of nodes) {
      if (seen.has(el)) continue;
      seen.add(el);
      const rect = el.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) continue;
      const text = (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 28);
      if (rect.bottom > vh + 4) {
        issues.push({
          kind: 'element_clipped_bottom',
          severity: 'error',
          detail: `元素底部超出画布 ${Math.round(rect.bottom - vh)}px（${sel}）`,
          sample: text,
        });
      }
      if (rect.right > vw + 4 || rect.left < -4) {
        issues.push({
          kind: 'element_clipped_x',
          severity: 'error',
          detail: `元素左右超出画布边界（${sel}）`,
          sample: text,
        });
      }
      const style = window.getComputedStyle(el);
      const isHiddenY = style.overflowY === 'hidden' || style.overflowY === 'clip';
      if (isHiddenY && el.scrollHeight > el.clientHeight + 6) {
        issues.push({
          kind: 'text_truncated_y',
          severity: 'warning',
          detail: `容器内文本纵向被截断 ${Math.round(el.scrollHeight - el.clientHeight)}px（${sel}）`,
          sample: text,
        });
      }
      if (issues.length >= 8) break;
    }
    if (issues.length >= 8) break;
  }
  return issues;
}
"""


def inspect_page_layout(page: Any, *, width: int = 1080, height: int = 1440) -> list[dict[str, Any]]:
    """通过 Playwright DOM 测量自动检测页面溢出、边界裁切与容器文本截断，绝不返回 None。"""
    raw = page.evaluate(_LAYOUT_CHECK_JS, [width, height])
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _pre_render_wiki3d_cards(
    cards: list[dict[str, Any]],
    *,
    target_dir: Path,
    resolve_base: Path,
    theme_name: str,
) -> tuple[dict[int, str], dict[int, str]]:
    """在开启常规图文 Playwright 前预渲染全部 wiki3d_card 静图与 wiki3d_webp 动图，避免嵌套 Sync API 冲突。"""
    still_map: dict[int, str] = {}
    webp_map: dict[int, str] = {}
    has_wiki3d = any(str(c.get("type", "")).lower() in ("wiki3d_card", "wiki3d_webp") for c in cards)
    if not has_wiki3d:
        return still_map, webp_map

    import hashlib
    import json as _json

    from .wiki3d_engine import render_wiki3d_still, render_wiki3d_webp

    default_3d_theme = "swiss_paper" if theme_name in ("swiss_editorial", "editorial_light", "warm_cream") else "dark_lab"
    cache_dir = (resolve_base / "assets" / "wiki3d_stills").resolve()

    for idx, card in enumerate(cards, start=1):
        c_type = str(card.get("type", "")).lower()
        if c_type == "wiki3d_card":
            topic = str(card.get("topic") or "").strip()
            if not topic:
                raise ValueError(f"第 {idx} 页 wiki3d_card 必须指定 topic 字段")
            w3d_theme = str(card.get("wiki3dTheme") or default_3d_theme)
            digest = hashlib.sha256(
                _json.dumps(
                    {
                        "topic": topic,
                        "focus": card.get("focus"),
                        "timeSec": card.get("timeSec"),
                        "yawOffset": card.get("yawOffset"),
                        "pitchOffset": card.get("pitchOffset"),
                        "zoom": card.get("zoom"),
                        "callouts": card.get("callouts"),
                        "labels": card.get("labels"),
                        "wiki3dTheme": w3d_theme,
                        "stageBadge": card.get("stageBadge"),
                        "viewport": "1020x780",
                    },
                    sort_keys=True,
                    ensure_ascii=False,
                ).encode("utf-8")
            ).hexdigest()[:10]
            still_path = cache_dir / f"{topic}-{digest}.png"
            if not still_path.is_file() or bool(card.get("force", False)):
                render_wiki3d_still(
                    topic=topic,
                    output_png=still_path,
                    width=1020,
                    height=780,
                    focus=str(card.get("focus") or ""),
                    time_sec=float(card.get("timeSec") or 0.0),
                    yaw_offset=float(card.get("yawOffset") or 0.0),
                    pitch_offset=float(card.get("pitchOffset") or 0.0),
                    zoom=float(card.get("zoom") or 1.0),
                    callouts=card.get("callouts") if isinstance(card.get("callouts"), list) else None,
                    labels=card.get("labels") if isinstance(card.get("labels"), dict) else None,
                    theme=w3d_theme,
                    badge=str(card.get("stageBadge") or ""),
                    allow_restricted=bool(card.get("allowRestricted", False)),
                    wiki3d_dir=card.get("wiki3dDir") or None,
                )
            still_map[idx] = str(still_path)
        elif c_type == "wiki3d_webp":
            topic = str(card.get("topic") or "").strip()
            if not topic:
                raise ValueError(f"第 {idx} 页 wiki3d_webp 必须指定 topic 字段")
            filename = str(card.get("filename") or f"{idx:02d}-wiki3d.webp")
            out_webp = target_dir / filename
            res = render_wiki3d_webp(
                topic=topic,
                output_webp=out_webp,
                duration_sec=float(card.get("durationSec") or 4.5),
                width=int(card.get("width") or 720),
                height=int(card.get("height") or 960),
                fps=int(card.get("fps") or 16),
                shots=card.get("shots") if isinstance(card.get("shots"), list) else None,
                focus=str(card.get("focus") or ""),
                labels=card.get("labels") if isinstance(card.get("labels"), dict) else None,
                theme=str(card.get("wiki3dTheme") or default_3d_theme),
                orbit_deg=float(card.get("orbitDeg") if card.get("orbitDeg") is not None else 36.0),
                initial_model_time=float(card.get("initialModelTime") or 0.0),
                attribution_text=str(card.get("attributionText") or "3D 模型开源自 Wiki3D (MIT)"),
                allow_restricted=bool(card.get("allowRestricted", False)),
                wiki3d_dir=card.get("wiki3dDir") or None,
            )
            webp_map[idx] = res.output_path

    return still_map, webp_map


def render_cards_from_spec(
    spec: dict[str, Any],
    out_dir: str | Path,
    *,
    base_dir: Path | None = None,
    layout_report: list[dict[str, Any]] | None = None,
    strict_layout: bool = False,
) -> list[str]:
    """根据声明式 spec 字典渲染全部卡片（静图 PNG / ECharts / 插画 / Wiki3D 3D拆解卡与动图 / 字幕金句长图 / 动态 WEBP），并自动执行 DOM 布局溢出质检。"""
    cards = spec.get("cards", [])
    if not cards:
        return []

    theme_name = str(spec.get("theme", "editorial_light"))
    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    resolve_base = (base_dir or target_dir).resolve()
    total = len(cards)
    rendered_paths: list[str] = []
    strict_failures: list[str] = []

    wiki3d_stills, wiki3d_webps = _pre_render_wiki3d_cards(
        cards,
        target_dir=target_dir,
        resolve_base=resolve_base,
        theme_name=theme_name,
    )

    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1080, "height": 1440}, device_scale_factor=1)
            for idx, card in enumerate(cards, start=1):
                card_type = str(card.get("type", "")).lower()
                if card_type == "image":
                    raw_p = Path(str(card.get("path", "")))
                    src_img = raw_p if raw_p.is_absolute() else (resolve_base / raw_p).resolve()
                    if not src_img.is_file():
                        raise FileNotFoundError(f"第 {idx} 页引用图片不存在: {src_img}")
                    rendered_paths.append(str(src_img))
                    continue

                if card_type == "subtitle_quote":
                    from .quote_card import render_subtitle_quote_card

                    filename = str(card.get("filename") or f"{idx:02d}-subtitle-quote.png")
                    out_path = target_dir / filename
                    saved = render_subtitle_quote_card(card, out_path, base_dir=resolve_base)
                    rendered_paths.append(saved)
                    continue

                if card_type == "animated_webp":
                    filename = str(card.get("filename") or f"{idx:02d}-animated.webp")
                    out_path = target_dir / filename
                    saved = _render_animated_webp(browser, card, out_path, theme_name)
                    rendered_paths.append(saved)
                    continue

                if card_type == "wiki3d_webp":
                    rendered_paths.append(wiki3d_webps[idx])
                    continue

                builder = TEMPLATE_DISPATCH.get(card_type)
                if builder is None:
                    supported = list(TEMPLATE_DISPATCH) + ["subtitle_quote", "animated_webp", "wiki3d_webp", "image"]
                    raise ValueError(f"第 {idx} 页不支持的卡片类型 '{card_type}'，支持: {supported}")

                card_payload = dict(card)
                if card_type == "wiki3d_card" and idx in wiki3d_stills:
                    card_payload["_wiki3d_still_path"] = wiki3d_stills[idx]

                page_label = str(card_payload.get("page_label") or f"{idx:02d} / {total:02d}")
                html_doc = builder(card_payload, page_label, theme_name, resolve_base)
                filename = str(card.get("filename") or f"{idx:02d}-{card_type}.png")
                out_path = target_dir / filename
                page.set_content(html_doc, wait_until="load")
                if card_type == "echarts":
                    page.wait_for_function("window.__ECHARTS_READY__ === true", timeout=10000)

                issues = inspect_page_layout(page, width=1080, height=1440)
                if layout_report is not None:
                    layout_report.append(
                        {
                            "page": idx,
                            "type": card_type,
                            "file": str(out_path),
                            "ok": not any(i.get("severity") == "error" for i in issues),
                            "issues": issues,
                        }
                    )
                if strict_layout and any(i.get("severity") == "error" for i in issues):
                    summary = "; ".join(str(i.get("detail") or "") for i in issues if i.get("severity") == "error")
                    strict_failures.append(f"第 {idx} 页({filename}): {summary}")

                page.screenshot(path=str(out_path), full_page=False)
                rendered_paths.append(str(out_path))
        finally:
            browser.close()

    if strict_failures:
        raise ValueError("卡片布局溢出校验未通过（--strict-layout）：\n" + "\n".join(strict_failures))

    return rendered_paths
