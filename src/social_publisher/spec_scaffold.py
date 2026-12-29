"""上游热点导入与外部生成图片目录打包脚手架（弱耦合对接 TrendRadar 与 baoyu-skills）。

核心职责：
1. TrendRadar 上游热榜导入（init-spec）：解析 TrendRadar 导出的 JSON / Markdown（或直接输入单条选题），
   自动生成符合小红书/抖音合规红线的声明式 spec.json 骨架（严禁把外链写入正文）。
2. baoyu-skills 等外部图卡目录打包（import-cards）：扫描外部生成的 PNG/JPG/WEBP 图集目录，
   按封面优先 + 自然序号编排为标准 spec.json，一键接入本工程的合规预检、话题拾取与双平台发布。
"""

from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Sequence

from .topics import infer_fallback_tags_from_text, normalize_tags

SUPPORTED_IMPORT_IMG_EXTS: set[str] = {".png", ".jpg", ".jpeg", ".webp"}
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")
_RAW_URL_RE = re.compile(r"https?://\S+")
_LIST_PREFIX_RE = re.compile(r"^(?:[-*+]\s+|\d+[.)、]\s+)")
_NATURAL_TOKEN_RE = re.compile(r"(\d+)")


@dataclass(frozen=True)
class TrendItem:
    """标准化的上游热点条目（源自 TrendRadar 或人工选题）。"""

    title: str
    platform: str = ""
    heat: str = ""
    summary: str = ""


def _clean_text_no_url(raw: Any) -> str:
    """清理文本并移除任何完整外链，避免生成带站外导流风险的草稿。"""
    text = str(raw or "").strip()
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _RAW_URL_RE.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_trend_items_from_json(data: Any, default_platform: str = "") -> list[TrendItem]:
    """兼容解析 TrendRadar 多种 JSON 导出结构（列表、聚合对象、按平台分组字典）。"""
    items: list[TrendItem] = []

    if isinstance(data, list):
        for entry in data:
            if isinstance(entry, str):
                cleaned = _clean_text_no_url(entry)
                if cleaned:
                    items.append(TrendItem(title=cleaned, platform=default_platform))
            elif isinstance(entry, dict):
                title = _clean_text_no_url(
                    entry.get("title") or entry.get("name") or entry.get("topic") or entry.get("word")
                )
                if not title:
                    continue
                plat = _clean_text_no_url(
                    entry.get("platform") or entry.get("source") or entry.get("channel") or default_platform
                )
                heat = _clean_text_no_url(
                    entry.get("heat") or entry.get("hot") or entry.get("score") or entry.get("rank") or ""
                )
                summary = _clean_text_no_url(entry.get("summary") or entry.get("desc") or entry.get("snippet") or "")
                items.append(TrendItem(title=title, platform=plat, heat=heat, summary=summary))
        return items

    if isinstance(data, dict):
        for container_key in ("items", "trends", "data", "results", "hot_list", "news", "topics"):
            if container_key in data:
                sub = _extract_trend_items_from_json(data[container_key], default_platform=default_platform)
                if sub:
                    return sub

        # 按平台名分组字典：{ "weibo": [...], "zhihu": [...] }
        for key, val in data.items():
            if isinstance(val, (list, dict)):
                items.extend(_extract_trend_items_from_json(val, default_platform=str(key)))
    return items


def _extract_trend_items_from_markdown(text: str) -> list[TrendItem]:
    """解析 TrendRadar 推送的 Markdown 热点清单，忽略标题壳与纯分隔符。"""
    items: list[TrendItem] = []
    current_platform = ""

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("---", "===", "```", ">")):
            continue
        if line.startswith("#"):
            heading = _clean_text_no_url(line.lstrip("#").strip())
            if heading and len(heading) <= 24:
                current_platform = heading
            continue

        stripped = _LIST_PREFIX_RE.sub("", line).strip()
        if not stripped:
            continue
        cleaned = _clean_text_no_url(stripped.strip("*_` "))
        if len(cleaned) >= 4:
            items.append(TrendItem(title=cleaned, platform=current_platform))
    return items


def parse_trend_source(source_path: str | Path, *, top_k: int = 5) -> list[TrendItem]:
    """从 TrendRadar 导出的 JSON 或 Markdown 文件解析前 top_k 条热点（绝不返回 None）。"""
    path = Path(source_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"热点源文件不存在：{path}")

    raw_text = path.read_text(encoding="utf-8-sig", errors="replace").strip()
    if not raw_text:
        return []

    items: list[TrendItem] = []
    if path.suffix.lower() == ".json" or raw_text.startswith(("{", "[")):
        try:
            payload = json.loads(raw_text)
            items = _extract_trend_items_from_json(payload)
        except json.JSONDecodeError:
            items = _extract_trend_items_from_markdown(raw_text)
    else:
        items = _extract_trend_items_from_markdown(raw_text)

    # 按标题去重并截断至 top_k
    deduped: list[TrendItem] = []
    seen: set[str] = set()
    for item in items:
        key = item.title.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= max(1, int(top_k)):
            break
    return deduped


def _clip_xhs_title(raw_title: str, max_chars: int = 19) -> str:
    """将草案标题安全裁剪到小红书 20 字上限以内。"""
    cleaned = _clean_text_no_url(raw_title)
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(1, max_chars - 1)].rstrip("，。：:、 ") + "…"


def _natural_sort_key(path: Path) -> tuple[int, list[Any]]:
    """排序键：封面文件（cover / 00 / 01）优先置顶，其余按自然数字序排列。"""
    stem_lower = path.stem.lower()
    is_cover = 0 if ("cover" in stem_lower or stem_lower.startswith(("00", "01-cover"))) else 1
    parts = [int(tok) if tok.isdigit() else tok for tok in _NATURAL_TOKEN_RE.split(stem_lower)]
    return (is_cover, parts)


def _format_rel_path(target: Path, base_dir: Path) -> str:
    """计算跨盘符安全的相对路径（优先相对路径，不同盘符时回退绝对路径），统一 POSIX 斜杠。"""
    try:
        rel = os.path.relpath(target.resolve(), base_dir.resolve())
        return Path(rel).as_posix()
    except ValueError:
        return target.resolve().as_posix()


def build_spec_from_trends(
    items: Sequence[TrendItem],
    *,
    topic: str = "",
    theme: str = "swiss_editorial",
    mode: str = "cards",
    tags: Sequence[str] = (),
    ai_disclosure: str = "ai_assisted",
) -> dict[str, Any]:
    """根据上游热点条目或主题快速构建小红书 + 抖音声明式 spec.json 草案骨架。"""
    lead_topic = _clean_text_no_url(topic) or (items[0].title if items else f"{date.today().isoformat()} 热点速览")
    xhs_title = _clip_xhs_title(lead_topic, max_chars=19)
    dy_title = _clip_xhs_title(lead_topic, max_chars=28)

    summary_blob = "\n".join(f"{it.title} {it.summary}" for it in items)
    effective_tags = list(normalize_tags(tags)) if tags else infer_fallback_tags_from_text(lead_topic, summary_blob, max_tags=6)
    dy_tags = effective_tags[:4]

    bullet_lines = [
        f"{idx}. {it.title}" + (f"（来源：{it.platform}）" if it.platform else "")
        for idx, it in enumerate(items[:5], start=1)
    ]
    if not bullet_lines:
        bullet_lines = [
            "1. 补充核心事实与实测数字（避开宏大空话）",
            "2. 拆解对普通创作者/开发者的直接影响",
            "3. 给出今天就能落地的具体动作建议",
        ]

    content = (
        f"刚刷完今日热榜，挑出最值得关注的 {max(1, len(items[:5]))} 条一线信号，直接说结论和实操影响：\n\n"
        + "\n".join(bullet_lines)
        + "\n\n以上整理自公开热点榜单，具体细节建议结合自身场景实测验证。\n"
        + "你今天最关注哪一条？评论区聊聊你的实际判断。"
    )

    if mode == "video":
        slides: list[dict[str, Any]] = [
            {
                "kind": "cover",
                "pill": "今日热点速拆 · 实测观察",
                "title": xhs_title,
                "subtitle": "30 秒抓重点，不绕弯子直接讲结论",
                "narration": f"今天最值得盯紧的一个信号：{xhs_title}。直接拆核心干货。",
                "sound": "whoosh",
            },
            {
                "kind": "bullets",
                "badge": "01 · 核心动态",
                "title": "三条关键事实",
                "items": [
                    {
                        "title": it.title[:22],
                        "desc": it.summary[:46] or f"热度来源：{it.platform or '多平台热榜'}，建议补充一线实测数据",
                    }
                    for it in (items[:3] or [TrendItem(title=lead_topic)])
                ],
                "narration": "先看最硬的三条变化，每一条都直接关系到接下来怎么选工具和排内容。",
                "sound": "pop",
            },
            {
                "kind": "outro",
                "title": "怎么落地最划算",
                "summary": "先拿一个小选题实测跑通，再决定要不要全面跟进。",
                "cta": "评论区聊聊你的实操看法",
                "narration": "建议别一口气全上，挑最卡手的一环先跑通。评论区聊聊你的看法。",
                "sound": "ding",
            },
        ]
        return {
            "mode": "video",
            "composition": "XhsDeck34",
            "theme": theme,
            "brand": "热点速拆笔记",
            "title": xhs_title,
            "content": content,
            "tags": effective_tags,
            "ai_disclosure": ai_disclosure,
            "audio": {
                "mode": "full",
                "voice": "zh-CN-XiaoxiaoNeural",
                "rate": "+8%",
                "captionStyle": "karaoke",
                "autoSfx": True,
            },
            "platforms": {
                "douyin": {
                    "title": dy_title,
                    "tags": dy_tags,
                    "composition": "XhsDeck916",
                    "audio_mode": "voiceover",
                }
            },
            "slides": slides,
        }

    # 默认图文模式（swiss_editorial 杂志编辑风，专攻小红书 3:4 组图）
    grid_items = [
        {
            "label": f"0{idx}",
            "badge": it.platform or "热榜信号",
            "theme": it.title[:16],
            "lines": [
                it.summary[:30] or "补充实测口径与具体数字",
                "给出普通用户可直接落地的动作",
            ],
        }
        for idx, it in enumerate(items[:4], start=1)
    ]
    if not grid_items:
        grid_items = [
            {"label": "01", "badge": "痛点", "theme": "现状卡点", "lines": ["写清最具体的效率瓶颈", "避免空洞宏观铺垫"]},
            {"label": "02", "badge": "方案", "theme": "核心拆解", "lines": ["列出可直接复用的步骤", "附真实耗时与效果数据"]},
        ]

    list_rows = [
        {
            "num": f"{idx:02d}",
            "title": it.title[:22],
            "tag": it.platform or f"信号 #{idx}",
            "desc": it.summary[:68] or "在此补充具体数据、真实案例与边界条件（避开 AI 腔套话）",
        }
        for idx, it in enumerate(items[:4], start=1)
    ]
    if not list_rows:
        list_rows = [
            {
                "num": "01",
                "title": lead_topic[:22],
                "tag": "实测要点",
                "desc": "直接写实测数据与踩坑结论，少用空洞形容词。",
            }
        ]

    return {
        "theme": theme,
        "title": xhs_title,
        "content": content,
        "tags": effective_tags,
        "ai_disclosure": ai_disclosure,
        "platforms": {
            "douyin": {
                "title": dy_title,
                "tags": dy_tags,
            }
        },
        "cards": [
            {
                "type": "cover",
                "pill": f"HOT RADAR · {date.today().strftime('%Y.%m.%d')}",
                "kicker": "多平台热榜精选 · 一线实测拆解",
                "title_line1": xhs_title[:9],
                "title_line2": xhs_title[9:] or "核心信号速拆",
                "subtitle": "筛掉重复噪音，只留今天最值得关注的变化与落地动作",
                "chips": [f"#{t}" for t in effective_tags[:3]],
                "grid": grid_items,
                "footer_left": "公开热榜整理 · 人工核验要点",
                "footer_right": "SWIPE →",
            },
            {
                "type": "list",
                "accent": "red",
                "badge": "SIGNALS",
                "heading": "核心热榜速拆清单",
                "subtitle": "按影响优先级排序，直奔可落地信息",
                "items": list_rows,
                "callout": "发布前建议跑一遍 social-pub lint --strict 检查合规红线与 AI 腔表达。",
                "footer_left": "可继续混排 chart / echarts / subtitle_quote 卡片",
                "footer_right": "02 / 02",
            },
        ],
    }


def build_spec_from_image_dir(
    images_dir: str | Path,
    *,
    out_spec_path: str | Path,
    title: str = "",
    content: str = "",
    tags: Sequence[str] = (),
    ai_disclosure: str = "ai_assisted",
) -> dict[str, Any]:
    """将 baoyu-xhs-images / baoyu-cover-image 等外部技能生成的图集目录打包为声明式 spec.json。"""
    src_dir = Path(images_dir).resolve()
    if not src_dir.is_dir():
        raise FileNotFoundError(f"外部图片目录不存在：{src_dir}")

    spec_dir = Path(out_spec_path).resolve().parent
    found = [
        p
        for p in src_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_IMPORT_IMG_EXTS
    ]
    found.sort(key=_natural_sort_key)
    if not found:
        raise ValueError(f"目录 {src_dir} 中未找到支持的图片文件（{sorted(SUPPORTED_IMPORT_IMG_EXTS)}）")

    xhs_title = _clip_xhs_title(title or src_dir.name.replace("-", " ").replace("_", " "), max_chars=19)
    dy_title = _clip_xhs_title(title or src_dir.name.replace("-", " ").replace("_", " "), max_chars=28)
    body = content.strip() or (
        f"把这套关于「{xhs_title}」的 {len(found)} 张信息图卡整理成一版速览，"
        "建议先收藏再按顺序翻看：\n\n"
        + "\n".join(f"▫️图{i}｜补充该页核心要点" for i in range(1, min(len(found), 6) + 1))
        + "\n\n部分配图含 AI 辅助生成，观点与关键信息经人工核验。欢迎在评论区交流你的实践经验。"
    )
    effective_tags = list(normalize_tags(tags)) if tags else infer_fallback_tags_from_text(xhs_title, body, max_tags=6)

    cards = [
        {
            "type": "image",
            "path": _format_rel_path(img_path, spec_dir),
        }
        for img_path in found
    ]

    return {
        "theme": "swiss_editorial",
        "title": xhs_title,
        "content": body,
        "tags": effective_tags,
        "ai_disclosure": ai_disclosure,
        "platforms": {
            "douyin": {
                "title": dy_title,
                "tags": effective_tags[:4],
            }
        },
        "cards": cards,
    }


def _collect_wiki3d_sources(parts: Sequence[dict[str, Any]]) -> list[dict[str, str]]:
    """去重整理 Wiki3D 词条上游权威来源引用（存入 _wiki3d_meta 供人工核验，不写入正文 URL）。"""
    seen: set[str] = set()
    refs: list[dict[str, str]] = []
    for p in parts:
        src = str(p.get("source") or "").strip()
        url = str(p.get("url") or "").strip()
        key = f"{src}|{url}"
        if (src or url) and key not in seen:
            seen.add(key)
            refs.append({"source": src, "url": url})
    return refs


def build_spec_from_wiki3d(
    target: str,
    *,
    topic_title: str = "",
    mode: str = "video",
    theme: str = "swiss_editorial",
    tags: Sequence[str] = (),
    ai_disclosure: str = "ai_assisted",
    allow_restricted: bool = False,
    wiki3d_dir: str | Path | None = None,
) -> dict[str, Any]:
    """根据 Wiki3D 主题 ID（如 lockchamber / jet）或导览路线（如 journey:hearing）生成声明式 spec.json 草案。"""
    from .wiki3d_catalog import get_journey_info, get_topic_info

    raw_target = target.strip()
    if not raw_target:
        raise ValueError("--from-wiki3d 必须指定主题 ID（如 lockchamber）或路线（如 journey:hearing）")

    is_journey = raw_target.lower().startswith("journey:")
    effective_mode = mode if mode in ("cards", "video") else "video"

    if is_journey:
        jid = raw_target.split(":", 1)[1].strip()
        jinfo = get_journey_info(jid, allow_restricted=allow_restricted, wiki3d_dir=wiki3d_dir)
        stops = jinfo.get("stops") or []
        subject_zh = str(jinfo.get("subjectZh") or "硬核科普")
        raw_title = topic_title.strip() or f"3D拆解：{jinfo.get('title', jid)}"
        xhs_title = _clip_xhs_title(raw_title, max_chars=19)
        dy_title = _clip_xhs_title(raw_title, max_chars=28)
        default_tags = [t for t in ("3D科普", "硬核科普", subject_zh, "原理拆解", "涨知识") if t]
        effective_tags = list(normalize_tags(tags)) if tags else default_tags[:5]
        sources = _collect_wiki3d_sources(stops)
        quiz = jinfo.get("quiz") if isinstance(jinfo.get("quiz"), dict) else None
        quiz_line = f"\n\n互动小测：{quiz.get('ask', '')}（欢迎在评论区留下你的判断）" if quiz and quiz.get("ask") else ""
        content = (
            f"把这条 3D 跨学科科普路线拆给你看（共 {len(stops)} 站）：\n\n"
            + "\n".join(
                f"▫️第{s['index']}站｜{s.get('topicTitle', s['topic'])} · {s.get('partName', s['part'])}"
                for s in stops[:6]
            )
            + quiz_line
            + "\n\n3D 结构模型开源自 Wiki3D（MIT），图文/口播经中文化二次创作整理，示意动画侧重演示核心工作原理。"
        )
        meta = {
            "kind": "journey",
            "id": jinfo["id"],
            "titleEn": jinfo.get("title", ""),
            "descriptionEn": jinfo.get("description", ""),
            "stops": [
                {
                    "ref": s.get("ref"),
                    "partName": s.get("partName"),
                    "promptEn": s.get("prompt"),
                    "bodyEn": s.get("partBody"),
                }
                for s in stops
            ],
            "quiz": quiz,
            "sources": sources,
        }

        if effective_mode == "video":
            slides: list[dict[str, Any]] = [
                {
                    "kind": "cover",
                    "tag": f"3D 原理路线 · {subject_zh}",
                    "title": xhs_title,
                    "subtitle": f"{len(stops)} 站全三维透视拆解 · 建议先收藏",
                    "badge": "Wiki3D 开源建模",
                    "narration": f"用3D透视动画，带你一口气看懂{xhs_title}背后的完整原理。",
                }
            ]
            for s in stops[:6]:
                tid = str(s.get("topic") or "")
                pid = str(s.get("part") or "")
                pname = str(s.get("partName") or pid)
                slides.append(
                    {
                        "kind": "video_clip",
                        "clipLayout": "full",
                        "tag": f"第 {s['index']} 站 · {s.get('topicTitle', tid)}",
                        "title": pname,
                        "videoGen": {
                            "provider": "wiki3d",
                            "topic": tid,
                            "theme": "dark_lab",
                            "allowRestricted": allow_restricted,
                            "shots": [
                                {"weight": 1.0, "focus": "", "orbitDeg": 18},
                                {
                                    "weight": 2.2,
                                    "focus": pid,
                                    "orbitDeg": 14,
                                    "callout": {"partId": pid, "label": pname, "sub": str(s.get("partSubtitle") or "")[:24]},
                                },
                            ],
                        },
                        "narration": f"第{s['index']}站我们来看{pname}，请结合 _wiki3d_meta 英文原稿改写为自然中文口播。",
                    }
                )
            slides.append(
                {
                    "kind": "outro",
                    "tag": "原理收官",
                    "title": "转一圈就看懂结构原理",
                    "subtitle": "3D 模型开源自 Wiki3D (MIT)",
                    "cta": "评论区说说下期想拆什么机械或自然结构",
                    "narration": "这就是整套机制的完整三维拆解，3D模型开源自Wiki3D，下期你想看哪个原理拆解，评论区告诉我。",
                }
            )
            return {
                "mode": "video",
                "theme": "cyber_tech" if theme == "swiss_editorial" else theme,
                "title": xhs_title,
                "content": content,
                "tags": effective_tags,
                "ai_disclosure": ai_disclosure,
                "audio": {
                    "mode": "full",
                    "bgm": "tech-pulse.mp3",
                    "captionStyle": "karaoke",
                    "autoSfx": True,
                    "normalizeLoudness": True,
                },
                "platforms": {
                    "xhs": {"composition": "XhsDeck34", "tags": effective_tags[:6]},
                    "douyin": {"title": dy_title, "composition": "XhsDeck916", "tags": effective_tags[:4]},
                },
                "slides": slides,
                "_wiki3d_meta": meta,
            }

        cards: list[dict[str, Any]] = [
            {
                "type": "cover",
                "badge": f"3D 原理路线 · {subject_zh}",
                "title_line1": xhs_title,
                "title_line2": "从头到尾一镜拆透",
                "subtitle": f"串联 {len(stops)} 个关键 3D 结构部件 · 建议收藏慢看",
                "footer_left": "3D 交互百科原理图解",
                "footer_right": "Wiki3D (MIT)",
            }
        ]
        for s in stops[:5]:
            tid = str(s.get("topic") or "")
            pid = str(s.get("part") or "")
            pname = str(s.get("partName") or pid)
            cards.append(
                {
                    "type": "wiki3d_card",
                    "badge": f"STEP 0{s['index']}",
                    "heading": pname,
                    "subtitle": str(s.get("partSubtitle") or s.get("topicTitle") or tid),
                    "topic": tid,
                    "focus": pid,
                    "allowRestricted": allow_restricted,
                    "callouts": [{"partId": pid, "label": pname, "sub": str(s.get("partSubtitle") or "")[:20]}],
                    "summary": f"关键结构：{pname}（请参考 _wiki3d_meta 改写为简明中文要点）",
                    "points": [
                        f"所属模型：{s.get('topicTitle', tid)}",
                        "建议补充：该部件如何承接上一站动作并推动下一站运转",
                    ],
                    "footer_left": f"参考口径：{s.get('source') or '公开科普资料'}",
                    "footer_right": "3D 模型开源自 Wiki3D (MIT)",
                }
            )
        return {
            "theme": theme,
            "title": xhs_title,
            "content": content,
            "tags": effective_tags,
            "ai_disclosure": ai_disclosure,
            "platforms": {"douyin": {"title": dy_title, "tags": effective_tags[:4]}},
            "cards": cards,
            "_wiki3d_meta": meta,
        }

    # 单主题模式
    tinfo = get_topic_info(raw_target, allow_restricted=allow_restricted, wiki3d_dir=wiki3d_dir)
    tid = str(tinfo["id"])
    parts = tinfo.get("parts") or []
    subject_zh = str(tinfo.get("subjectZh") or "硬核科普")
    raw_title = topic_title.strip() or f"3D拆解：{tinfo.get('title', tid)}"
    xhs_title = _clip_xhs_title(raw_title, max_chars=19)
    dy_title = _clip_xhs_title(raw_title, max_chars=28)
    default_tags = [t for t in ("3D科普", "硬核科普", subject_zh, "原理拆解", "结构图解") if t]
    effective_tags = list(normalize_tags(tags)) if tags else default_tags[:5]
    sources = _collect_wiki3d_sources(parts)

    content = (
        f"把「{tinfo.get('title', tid)}」切开转两圈，内部 {len(parts)} 个核心结构一眼看清：\n\n"
        + "\n".join(f"▫️{p['name']}｜{p.get('subtitle') or '待补充中文解析'}" for p in parts[:6])
        + "\n\n3D 结构模型开源自 Wiki3D（MIT），图文/口播经中文化整理，教学示意模型重点呈现工作原理。"
    )
    meta = {
        "kind": "topic",
        "id": tid,
        "titleEn": tinfo.get("title", ""),
        "subject": tinfo.get("subject", ""),
        "subjectZh": subject_zh,
        "phases": tinfo.get("phases") or [],
        "parts": [
            {"id": p["id"], "name": p["name"], "subtitle": p.get("subtitle", ""), "bodyEn": p.get("body", "")}
            for p in parts
        ],
        "sources": sources,
    }

    featured_parts = parts[:4]
    if effective_mode == "video":
        shots: list[dict[str, Any]] = [
            {"weight": 1.3, "focus": "", "orbitDeg": 26, "badge": f"总览 · {tinfo.get('title', tid)}"}
        ]
        for idx_p, p in enumerate(featured_parts, start=1):
            shots.append(
                {
                    "weight": 1.8,
                    "focus": p["id"],
                    "orbitDeg": 14,
                    "badge": f"结构 0{idx_p} · {p['name']}",
                    "callout": {"partId": p["id"], "label": p["name"], "sub": str(p.get("subtitle") or "")[:24]},
                }
            )
        slides = [
            {
                "kind": "cover",
                "tag": f"3D 剖面科普 · {subject_zh}",
                "title": xhs_title,
                "subtitle": f"{len(featured_parts)} 大核心结构逐帧拆解",
                "badge": "Wiki3D 开源建模",
                "narration": f"用3D剖面模型，带你30秒看懂{xhs_title}的内部运转原理。",
            },
            {
                "kind": "video_clip",
                "clipLayout": "full",
                "tag": f"3D 内部透视 · {tid}",
                "title": xhs_title,
                "videoGen": {
                    "provider": "wiki3d",
                    "topic": tid,
                    "theme": "dark_lab",
                    "allowRestricted": allow_restricted,
                    "shots": shots,
                },
                "narration": (
                    "先看整体三维布局，再依次推进拆解核心部件："
                    + "、".join(p["name"] for p in featured_parts)
                    + "。请结合 _wiki3d_meta 中的英文参考资料润色为顺口中文解说。"
                ),
            },
            {
                "kind": "outro",
                "tag": "原理收官",
                "title": "看图不如3D转两圈",
                "subtitle": "3D 模型开源自 Wiki3D (MIT)",
                "cta": "下期想看哪种机械或自然原理拆解，评论区点题",
                "narration": "3D模型开源自Wiki3D，你还想看哪种硬核结构拆解，评论区点题。",
            },
        ]
        return {
            "mode": "video",
            "theme": "cyber_tech" if theme == "swiss_editorial" else theme,
            "title": xhs_title,
            "content": content,
            "tags": effective_tags,
            "ai_disclosure": ai_disclosure,
            "audio": {
                "mode": "full",
                "bgm": "tech-pulse.mp3",
                "captionStyle": "karaoke",
                "autoSfx": True,
                "normalizeLoudness": True,
            },
            "platforms": {
                "xhs": {"composition": "XhsDeck34", "tags": effective_tags[:6]},
                "douyin": {"title": dy_title, "composition": "XhsDeck916", "tags": effective_tags[:4]},
            },
            "slides": slides,
            "_wiki3d_meta": meta,
        }

    # 图文拆解卡草案（封面 + 总览多点标注卡 + 核心部件特写卡 + 3:4 旋转动图）
    overview_callouts = [
        {"partId": p["id"], "label": p["name"], "sub": str(p.get("subtitle") or "")[:18]}
        for p in featured_parts[:3]
    ]
    cards = [
        {
            "type": "cover",
            "badge": f"3D 结构图解 · {subject_zh}",
            "title_line1": xhs_title,
            "title_line2": "切开看清每个核心结构",
            "subtitle": f"收录 {len(parts)} 个关键部位拆解 · 建议收藏",
            "footer_left": f"学科：{subject_zh}",
            "footer_right": "Wiki3D (MIT)",
        },
        {
            "type": "wiki3d_card",
            "badge": "3D 总览",
            "heading": f"{tinfo.get('title', tid)} 整体结构",
            "subtitle": "三大核心功能区空间关系一览",
            "topic": tid,
            "focus": "",
            "allowRestricted": allow_restricted,
            "callouts": overview_callouts,
            "summary": "先建立整体空间感，后面逐个放大看内部运作细节。",
            "points": [f"{p['name']}：{p.get('subtitle') or '待补充中文作用说明'}" for p in featured_parts[:3]],
            "footer_left": f"参考口径：{sources[0]['source'] if sources else '公开科普资料'}",
            "footer_right": "3D 模型开源自 Wiki3D (MIT)",
        },
    ]
    for idx_p, p in enumerate(featured_parts[:3], start=1):
        cards.append(
            {
                "type": "wiki3d_card",
                "badge": f"拆解 0{idx_p}",
                "heading": p["name"],
                "subtitle": str(p.get("subtitle") or ""),
                "topic": tid,
                "focus": p["id"],
                "allowRestricted": allow_restricted,
                "callouts": [{"partId": p["id"], "label": p["name"], "sub": str(p.get("subtitle") or "")[:20]}],
                "summary": f"局部特写：{p['name']}",
                "points": [
                    "请参考 _wiki3d_meta 对应英文词条提炼 2-3 条大白话原理解析",
                    f"参考来源：{p.get('source') or '公开科普资料'}",
                ],
                "footer_left": f"Wiki3D 部件：{tid}/{p['id']}",
                "footer_right": "3D 模型开源自 Wiki3D (MIT)",
            }
        )
    cards.append(
        {
            "type": "wiki3d_webp",
            "topic": tid,
            "durationSec": 4.5,
            "fps": 16,
            "orbitDeg": 32,
            "allowRestricted": allow_restricted,
            "attributionText": "3D 模型开源自 Wiki3D (MIT)",
        }
    )
    return {
        "theme": theme,
        "title": xhs_title,
        "content": content,
        "tags": effective_tags,
        "ai_disclosure": ai_disclosure,
        "platforms": {"douyin": {"title": dy_title, "tags": effective_tags[:4]}},
        "cards": cards,
        "_wiki3d_meta": meta,
    }


def _parse_override_value(raw: str) -> Any:
    """解析 --set key=value 中的字面值（支持 JSON 数字/布尔/数组/对象，否则保留原字符串）。"""
    text = raw.strip()
    if not text:
        return ""
    if text.lower() in ("true", "false", "null") or text[0] in ("{", "[", '"') or re.match(r"^-?\d+(?:\.\d+)?$", text):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return raw
    return raw


def _deep_merge_dict(base: dict[str, Any], patch: dict[str, Any]) -> None:
    """递归就地合并嵌套字典覆盖项。"""
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge_dict(base[k], v)
        else:
            base[k] = copy.deepcopy(v)


def _set_dotted_path(root: dict[str, Any], dotted_key: str, value: Any) -> None:
    """按点路径（如 'audio.bpm' 或 'cards.0.title_line1'）覆写嵌套 dict/list 字段。"""
    parts = [p for p in dotted_key.strip().split(".") if p]
    if not parts:
        raise ValueError("空的 --set 键名")
    cursor: Any = root
    for idx, part in enumerate(parts[:-1]):
        nxt = parts[idx + 1]
        if isinstance(cursor, list):
            pos = int(part)
            if pos < 0 or pos >= len(cursor):
                raise IndexError(f"--set 路径下标越界：{dotted_key}（长度 {len(cursor)}）")
            cursor = cursor[pos]
            continue
        if not isinstance(cursor, dict):
            raise TypeError(f"--set 路径 '{dotted_key}' 在 '{part}' 处不是容器对象")
        if part not in cursor or cursor[part] is None:
            cursor[part] = [] if nxt.isdigit() else {}
        cursor = cursor[part]

    last = parts[-1]
    if isinstance(cursor, list):
        pos = int(last)
        if pos < 0 or pos >= len(cursor):
            raise IndexError(f"--set 路径下标越界：{dotted_key}（长度 {len(cursor)}）")
        cursor[pos] = value
    elif isinstance(cursor, dict):
        cursor[last] = value
    else:
        raise TypeError(f"--set 路径 '{dotted_key}' 的父节点不可写入")


def apply_spec_overrides(
    spec: dict[str, Any],
    set_items: Sequence[str] = (),
    *,
    params_json: str = "",
) -> dict[str, Any]:
    """返回应用了 --params-json 与 --set path=value 覆盖后的新 spec 副本（不修改原文件）。"""
    if not set_items and not params_json:
        return spec

    cloned = copy.deepcopy(spec)
    if params_json and params_json.strip():
        raw_p = params_json.strip()
        p_file = Path(raw_p)
        if p_file.is_file():
            patch = json.loads(p_file.read_text(encoding="utf-8-sig"))
        else:
            patch = json.loads(raw_p)
        if not isinstance(patch, dict):
            raise ValueError("--params-json 必须是 JSON 对象（或指向 JSON 对象文件）")
        _deep_merge_dict(cloned, patch)

    for entry in set_items:
        if "=" not in entry:
            raise ValueError(f"--set 参数格式错误 '{entry}'，请使用 key=value（如 theme=swiss_editorial）")
        key, raw_val = entry.split("=", 1)
        _set_dotted_path(cloned, key, _parse_override_value(raw_val))
    return cloned
