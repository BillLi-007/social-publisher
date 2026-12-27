"""多平台热门话题标签解析、热度排序与官方联想拾取公共引擎。

设计目标（严格 DRY，小红书 / 抖音 / 后续扩展平台共用）：
1. 统一规范化 `spec.tags`、`platforms.<name>.tags` 与正文末尾 `#话题` 行，完全向后兼容。
2. 当正文与配置均未显式提供话题时，按标题与正文内容自动兜底提炼内容相关热门标签，避免无标签裸发。
3. 在浏览器富文本编辑器中真实键入 `#关键词` 触发平台官方话题联想菜单，解析「亿/万次播放/浏览/讨论」
   热度指标，按「内容相关性 + 平台热度」综合排序自动点选官方热门蓝标话题，并在冷门词无联想时
   自动退避核心词根重试。
"""

from __future__ import annotations

import math
import re
import time
from typing import Any, Iterable, Sequence

from social_publisher.browser_common import human_click_point, human_pause

# 匹配单个 #话题 Token（支持中英文、数字、下划线、连字符）
HASH_TAG_RE = re.compile(r"#([^\s#]+)")

# 匹配平台联想列表中的热度数字（如 529.7亿次播放 / 128.4万浏览 / 3.2w次讨论）
HEAT_VALUE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(亿|万|w|W|千|k|K)?\s*(?:次)?(?:播放|浏览|讨论|参与|观看|阅读|热度|人)"
)

# 清理候选话题展示文本中的热度与徽标尾缀，还原纯净话题名称
HEAT_TAIL_STRIP_RE = re.compile(
    r"(?:\s*\d+(?:\.\d+)?\s*(?:亿|万|w|W|千|k|K)?\+?\s*(?:次)?(?:播放|浏览|讨论|参与|观看|阅读|热度|人).*$|\s*(?:热门|热|新|推荐|官方|精选|飙升)+$)"
)

# 忽略非话题的系统按钮文案，避免误点页面控件
IGNORED_POPUP_TEXTS = frozenset(
    {
        "发布",
        "高清发布",
        "发布笔记",
        "发布作品",
        "存草稿",
        "暂存离开",
        "保存草稿",
        "我知道了",
        "知道了",
        "取消",
        "确定",
        "完成",
        "上传封面",
        "选择封面",
        "公开",
        "仅自己可见",
        "好友可见",
        "定时发布",
        "立即发布",
    }
)

# 内容关键词 -> 平台高频热门话题兜底映射（仅在调用方完全未提供话题时启用）
CONTENT_HOT_TAG_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("agent", "智能体", "openclaw", "cowork", "codex", "antigravity", "workbuddy"), "AIAgent"),
    (("deepseek", "深度求索"), "DeepSeek"),
    (("gpt", "openai", "chatgpt"), "OpenAI"),
    (("claude", "anthropic"), "Claude"),
    (("gemini", "google"), "Gemini"),
    (("千问", "qwen", "阿里"), "通义千问"),
    (("豆包", "seedance", "trae", "扣子", "字节"), "豆包"),
    (("编程", "代码", "ide", "cli", "开发者", "程序员", "github"), "AI编程"),
    (("大模型", "llm", "模型", "推理", "多模态"), "大模型"),
    (("开源", "mit", "apache"), "开源项目"),
    (("效率", "自动化", "工作流", "办公", "提效"), "效率神器"),
    (("盘点", "年度", "大事件", "时间线", "复盘"), "年度盘点"),
    (("ai", "人工智能", "科技", "前沿"), "人工智能"),
)

# 小红书话题联想弹窗常见选择器
XHS_TOPIC_CONTAINERS: tuple[str, ...] = (
    "#creator-editor-topic-container",
    ".ql-mention-list-container",
    "[class*='topic-list']",
    "[class*='topicList']",
    "[class*='mention-list']",
    "[class*='MentionList']",
    "[role='listbox']",
)
XHS_TOPIC_ITEMS: tuple[str, ...] = (
    "#creator-editor-topic-container li",
    "#creator-editor-topic-container .item",
    ".ql-mention-list-item",
    "[class*='topic-item']",
    "[class*='topicItem']",
    "[class*='mention-item']",
    "[role='option']",
)

# 抖音话题联想弹窗常见选择器
DOUYIN_TOPIC_CONTAINERS: tuple[str, ...] = (
    "[class*='mention']",
    "[class*='hashtag']",
    "[class*='topic-list']",
    "[class*='topicList']",
    "[class*='suggest']",
    ".semi-popover",
    ".arco-trigger-popup",
    "[role='listbox']",
)
DOUYIN_TOPIC_ITEMS: tuple[str, ...] = (
    "[class*='mention-item']",
    "[class*='hashtag-item']",
    "[class*='topic-item']",
    "[class*='topicItem']",
    "[class*='suggest-item']",
    ".semi-popover li",
    ".semi-popover [class*='item']",
    "[role='option']",
)


def clean_tag(raw: str) -> str:
    """规范化单个话题词（去掉前导 #、两端空白及内部换行）。"""
    text = str(raw or "").strip()
    text = re.sub(r"^#+", "", text).strip()
    text = re.sub(r"[\r\n\t]+", "", text)
    # 去掉末尾多余的标点，避免破坏平台话题识别
    text = text.strip("，。、,;；!！?？")
    return text


def normalize_tags(raw_tags: Iterable[str]) -> list[str]:
    """清洗并按首次出现顺序去重（忽略英文大小写重复），绝不返回 None。"""
    result: list[str] = []
    seen: set[str] = set()
    for item in raw_tags or ():
        tag = clean_tag(item)
        if not tag:
            continue
        key = tag.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(tag)
    return result


def parse_cli_tags(raw: str | Sequence[str] | None) -> list[str]:
    """解析 CLI --tags 参数（兼容逗号、中文逗号、空格及重复传参）。"""
    if not raw:
        return []
    parts: list[str] = []
    items = [raw] if isinstance(raw, str) else list(raw)
    for item in items:
        for seg in re.split(r"[,，\s]+", str(item).strip()):
            if seg:
                parts.append(seg)
    return normalize_tags(parts)


def _is_pure_tag_line(line: str) -> bool:
    """判断该行是否仅由一个或多个 #话题 组成。"""
    stripped = line.strip()
    if not stripped:
        return False
    tokens = stripped.split()
    return all(tok.startswith("#") and len(clean_tag(tok)) > 0 for tok in tokens)


def split_body_and_tags(
    content: str,
    explicit_tags: Iterable[str] = (),
) -> tuple[str, list[str]]:
    """将正文拆分为「纯正文主体 + 生效话题列表」。

    - 若显式传入 `explicit_tags`（如 `spec.tags` 或 `platforms.<name>.tags`），以显式配置为准，
      并干净剥离正文末尾重复的纯 `#话题` 行（便于同一份正文在小红书/抖音按平台定制不同热门标签）；
    - 若未传入 `explicit_tags`，则自动沿用正文末尾纯 `#话题` 行中的标签，100% 向后兼容旧配置。
    """
    lines = content.replace("\r\n", "\n").split("\n")
    extracted_tail: list[str] = []

    end_idx = len(lines)
    # 跳过末尾空行并收集底部连续的纯 #话题 行
    while end_idx > 0 and not lines[end_idx - 1].strip():
        end_idx -= 1

    tag_start = end_idx
    while tag_start > 0 and _is_pure_tag_line(lines[tag_start - 1]):
        tag_start -= 1

    if tag_start < end_idx:
        for line in lines[tag_start:end_idx]:
            extracted_tail.extend(HASH_TAG_RE.findall(line))
        body_lines = lines[:tag_start]
    else:
        body_lines = lines[:end_idx]

    body = "\n".join(body_lines).rstrip()
    norm_explicit = normalize_tags(explicit_tags)
    final_tags = norm_explicit if norm_explicit else normalize_tags(extracted_tail)
    return body, final_tags


def infer_fallback_tags_from_text(
    title: str,
    body: str,
    *,
    max_tags: int = 5,
) -> list[str]:
    """当未提供任何标签时，基于标题与正文关键词自动兜底提炼内容相关热门标签。"""
    combined = f"{title}\n{body}".lower()
    inferred: list[str] = []
    for keywords, hot_tag in CONTENT_HOT_TAG_RULES:
        if any(kw in combined for kw in keywords):
            inferred.append(hot_tag)
            if len(inferred) >= max_tags:
                break
    return normalize_tags(inferred)


def resolve_effective_tags(
    title: str,
    content: str,
    explicit_tags: Iterable[str] = (),
    *,
    max_tags: int | None = None,
    auto_fallback: bool = True,
) -> tuple[str, list[str]]:
    """返回可直接用于预检与发布的 (正文主体, 生效热门标签列表)。"""
    body, tags = split_body_and_tags(content, explicit_tags)
    if not tags and auto_fallback:
        tags = infer_fallback_tags_from_text(title, body, max_tags=max_tags or 5)
    if max_tags is not None and max_tags > 0:
        tags = tags[:max_tags]
    return body, tags


def compose_content_with_tags(
    body: str,
    tags: Sequence[str],
    *,
    max_tags: int | None = None,
) -> str:
    """拼装正文与末尾 #话题 行（供离线字数预检准确核算总长）。"""
    clean_body = body.replace("\r\n", "\n").rstrip()
    norm = normalize_tags(tags)
    if max_tags is not None and max_tags > 0:
        norm = norm[:max_tags]
    if not norm:
        return clean_body
    tag_line = " ".join(f"#{t}" for t in norm)
    if not clean_body:
        return tag_line
    return f"{clean_body}\n\n{tag_line}"


def parse_heat_score(raw_text: str) -> float:
    """从平台联想文案中解析播放/浏览/讨论热度数值，无法识别返回 0.0。"""
    if not raw_text:
        return 0.0
    m = HEAT_VALUE_RE.search(raw_text)
    if not m:
        return 0.0
    num = float(m.group(1))
    unit = (m.group(2) or "").lower()
    multiplier = {
        "亿": 1e8,
        "万": 1e4,
        "w": 1e4,
        "千": 1e3,
        "k": 1e3,
    }.get(unit, 1.0)
    return num * multiplier


def extract_candidate_topic_name(raw_text: str) -> str:
    """从平台联想候选项的完整展示文本中提取纯净话题名称。"""
    lines = [ln.strip() for ln in str(raw_text or "").splitlines() if ln.strip()]
    first = lines[0] if lines else ""
    first = HEAT_TAIL_STRIP_RE.sub("", first).strip()
    return clean_tag(first)


def _char_overlap_ratio(a: str, b: str) -> float:
    sa = {ch for ch in a.lower() if ch.isalnum() or "\u4e00" <= ch <= "\u9fff"}
    sb = {ch for ch in b.lower() if ch.isalnum() or "\u4e00" <= ch <= "\u9fff"}
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa)


def rank_topic_candidates(
    query: str,
    candidates: Sequence[dict[str, Any]],
    used_lower: set[str],
) -> int | None:
    """综合「内容相关性 + 平台热度」从联想候选中挑选最优热门话题索引。

    排序原则：
    1. 跳过已使用话题、空话题及明显系统按钮；
    2. 要求候选话题与查询词存在一定字面相关性（防止选中无关热搜词）；
    3. 在相关候选中，兼顾匹配精准度与对数热度（log10(heat + 10)），优先高播放/高浏览官方热词。
    """
    q = clean_tag(query).lower()
    if not q:
        return None

    best_idx: int | None = None
    best_score = -1.0

    for idx, cand in enumerate(candidates):
        raw_text = str(cand.get("text", "")).strip()
        if not raw_text or raw_text in IGNORED_POPUP_TEXTS:
            continue

        name = extract_candidate_topic_name(raw_text)
        if not name or name in IGNORED_POPUP_TEXTS or len(name) > 28:
            continue
        name_l = name.lower()
        if name_l in used_lower:
            continue

        # 相关性打分：精准匹配 > 前缀/包含 > 字符重合
        if name_l == q:
            rel = 4.5
        elif name_l.startswith(q) or q.startswith(name_l):
            rel = 3.6
        elif q in name_l or name_l in q:
            rel = 3.0
        else:
            overlap = _char_overlap_ratio(q, name_l)
            if overlap < 0.45:
                continue
            rel = overlap * 2.2

        heat = parse_heat_score(raw_text)
        # 若显式带有“热/热门/推荐/飙升”标签额外给小幅加权
        hot_badge_bonus = 0.6 if any(k in raw_text for k in ("热门", "飙升", "推荐", "热")) else 0.0
        heat_bonus = math.log10(heat + 10.0) * 0.48 if heat > 0 else 0.0

        # 对高热但几乎等价的官方大词给予更高总分，同时避免选到冷门 0 播放自造词
        total = rel + heat_bonus + hot_badge_bonus
        if total > best_score:
            best_score = total
            best_idx = idx

    return best_idx


def extract_fallback_keywords(tag: str) -> list[str]:
    """当长尾/带年份标签无平台联想时，拆解出更高频的核心词根重试联想。"""
    clean = clean_tag(tag)
    fallbacks: list[str] = []

    # 1) 去除前导/尾随 4 位年份（如 2026AI大事件 -> AI大事件）
    no_year = re.sub(r"20\d{2}", "", clean).strip()
    if no_year and no_year.lower() != clean.lower() and len(no_year) >= 2:
        fallbacks.append(no_year)

    # 2) 提取中文核心词或英文核心词（如 2026AI大事件 -> AI / 大事件）
    zh_chunks = re.findall(r"[\u4e00-\u9fff]{2,}", no_year or clean)
    en_chunks = re.findall(r"[A-Za-z][A-Za-z0-9]{1,}", no_year or clean)
    for chunk in [*zh_chunks, *en_chunks]:
        if chunk.lower() != clean.lower() and chunk not in fallbacks:
            fallbacks.append(chunk)

    return fallbacks[:2]


def _collect_visible_topic_candidates(
    page: Any,
    container_selectors: Sequence[str],
    item_selectors: Sequence[str],
) -> list[dict[str, Any]]:
    """通过单次页面求值高效抓取当前可见的话题联想候选项及点击坐标。"""
    script = """([containerSels, itemSels]) => {
        const results = [];
        const seenRects = new Set();

        const pushEl = (el, fromExplicitContainer) => {
            if (!el) return;
            // 严禁把富文本编辑器自身内部已渲染的话题节点误判为联想菜单候选项
            if (el.closest('[contenteditable="true"]')) return;
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity || '1') < 0.1) return;
            const r = el.getBoundingClientRect();
            if (r.width < 40 || r.height < 18 || r.height > 120 || r.top < 0 || r.left < 0) return;
            const txt = (el.innerText || '').trim();
            if (!txt || txt.length > 90) return;
            const hasHeat = /\\d+(?:\\.\\d+)?\\s*(?:亿|万|w|W|千|k|K)?\\s*(?:次)?(?:播放|浏览|讨论|参与|观看|阅读|热度|人)/.test(txt);
            const looksLikeTopic = txt.startsWith('#') || hasHeat || fromExplicitContainer;
            if (!looksLikeTopic) return;
            const key = `${Math.round(r.x)}_${Math.round(r.y)}_${txt.slice(0, 24)}`;
            if (seenRects.has(key)) return;
            seenRects.add(key);
            results.push({
                text: txt,
                cx: Math.round((r.left + r.width * 0.45) * 10) / 10,
                cy: Math.round((r.top + r.height * 0.5) * 10) / 10,
            });
        };

        // 1) 优先扫描显式话题联想条目
        for (const sel of itemSels) {
            try {
                document.querySelectorAll(sel).forEach((el) => pushEl(el, true));
            } catch (e) {}
        }

        // 2) 若显式条目较少，再扫描浮层容器内的子行
        if (results.length === 0) {
            for (const cSel of containerSels) {
                try {
                    document.querySelectorAll(cSel).forEach((box) => {
                        const br = box.getBoundingClientRect();
                        if (br.width < 60 || br.height < 24) return;
                        const children = box.querySelectorAll('li, [role="option"], div');
                        children.forEach((child) => {
                            if (child.children.length <= 4) {
                                pushEl(child, true);
                            }
                        });
                    });
                } catch (e) {}
            }
        }
        return results.slice(0, 20);
    }"""
    try:
        items = page.evaluate(script, [list(container_selectors), list(item_selectors)])
        return items if isinstance(items, list) else []
    except Exception:
        return []


def _wait_and_pick_hot_topic(
    page: Any,
    query: str,
    container_selectors: Sequence[str],
    item_selectors: Sequence[str],
    used_lower: set[str],
    wait_ms: int = 1600,
) -> str | None:
    """等待平台话题联想列表浮现，按热度与相关性点选最优官方热门话题。"""
    deadline = time.time() + (wait_ms / 1000.0)
    candidates: list[dict[str, Any]] = []
    while time.time() < deadline:
        candidates = _collect_visible_topic_candidates(page, container_selectors, item_selectors)
        if candidates:
            break
        page.wait_for_timeout(180)

    if not candidates:
        return None

    best_idx = rank_topic_candidates(query, candidates, used_lower)
    if best_idx is None:
        return None

    chosen = candidates[best_idx]
    topic_name = extract_candidate_topic_name(str(chosen.get("text", "")))
    try:
        human_click_point(page, float(chosen["cx"]), float(chosen["cy"]), jitter_px=2.0)
        human_pause(page, 280, 480)
        return topic_name or clean_tag(query)
    except Exception:
        return None


def _erase_chars(page: Any, count: int) -> None:
    """精准回退指定字符数，用于更换核心词根重新触发平台话题联想。"""
    for _ in range(max(0, count)):
        page.keyboard.press("Backspace")
        human_pause(page, 18, 42)


def type_tags_with_platform_hot_picker(
    page: Any,
    tags: Sequence[str],
    *,
    max_tags: int,
    container_selectors: Sequence[str],
    item_selectors: Sequence[str],
    ensure_leading_newline: bool = True,
) -> list[str]:
    """逐个键入 `#关键词` 并自动在平台联想菜单中点选高热度相关话题。

    返回实际填入/选中的话题名称列表（不含 `#`），绝不返回 None。
    """
    norm_tags = normalize_tags(tags)[: max(0, max_tags)]
    if not norm_tags:
        return []

    if ensure_leading_newline:
        page.keyboard.press("Enter")
        page.keyboard.press("Enter")
        human_pause(page, 160, 300)

    applied: list[str] = []
    used_lower: set[str] = set()

    for raw_tag in norm_tags:
        if len(applied) >= max_tags:
            break
        if raw_tag.lower() in used_lower:
            continue

        # 使用 keyboard.type("#") 真实触发前端 keydown/input 监听器以拉起平台话题弹窗
        page.keyboard.type("#", delay=45)
        human_pause(page, 180, 320)
        page.keyboard.insert_text(raw_tag)
        human_pause(page, 240, 420)

        picked = _wait_and_pick_hot_topic(
            page,
            raw_tag,
            container_selectors,
            item_selectors,
            used_lower,
            wait_ms=1500,
        )

        # 若长尾词未命中平台联想库，则精准回退关键词并尝试核心词根重试联想
        if not picked:
            current_kw_len = len(raw_tag)
            for fb in extract_fallback_keywords(raw_tag):
                if fb.lower() in used_lower:
                    continue
                _erase_chars(page, current_kw_len)
                human_pause(page, 110, 210)
                page.keyboard.insert_text(fb)
                current_kw_len = len(fb)
                human_pause(page, 220, 380)
                picked = _wait_and_pick_hot_topic(
                    page,
                    fb,
                    container_selectors,
                    item_selectors,
                    used_lower,
                    wait_ms=1200,
                )
                if picked:
                    break
            else:
                # 兜底：若联想仍未命中，则恢复原标签并以空格结束该话题
                if current_kw_len != len(raw_tag):
                    _erase_chars(page, current_kw_len)
                    page.keyboard.insert_text(raw_tag)
                    human_pause(page, 120, 220)

        if picked:
            applied.append(picked)
            used_lower.add(picked.lower())
            # 部分编辑器点选后不自动补空格，额外轻敲空格确保与下个话题分隔
            page.keyboard.press("Space")
            human_pause(page, 160, 290)
        else:
            page.keyboard.press("Space")
            human_pause(page, 160, 290)
            applied.append(raw_tag)
            used_lower.add(raw_tag.lower())

    return applied
