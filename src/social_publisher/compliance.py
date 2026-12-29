"""多平台内容与发布合规引擎（2026 小红书 / 抖音双平台合规规则库与审计设施）。

核心职责：
1. 分层敏感词与平台红线规则库（blocker 硬阻断 + warning 软预警），覆盖：
   - 站外导流 URL、私域引流、翻墙/代理节点、灰产批量自动化词；
   - 2026 平台高压红线：严禁文案自曝“由 AI 自动发布/AI 托管代运营”；
   - 时政/国际新闻资质预警、广告法极限词、诱导互动词、财经医疗无资质预警。
2. 全量 Spec 文本提取：递归抽取 cards[] 图卡文本、slides[] 分镜字幕/气泡与 narration 口播稿，
   弥补平台审核 OCR（图文识别）与 ASR（语音转文字）带来的漏检盲区。
3. 媒体技术规格校验：补齐动态 WEBP 体积上限、单图分辨率/宽高比/体积、视频时长/体积/分辨率检查。
4. 本地发布频控与重复标题审计日志（~/.social-publisher/publish_history.jsonl），防止短时连发触发风控。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from PIL import Image

VALID_AI_DISCLOSURES: tuple[str, ...] = ("none", "ai_assisted", "ai_generated")
DEFAULT_AUDIT_LOG_PATH = Path.home() / ".social-publisher" / "publish_history.jsonl"

# 媒体技术规格安全阈值（兼容小红书 / 抖音公开规格）
MAX_ANIMATED_WEBP_BYTES = 10 * 1024 * 1024
DEFAULT_MAX_IMAGE_BYTES = 20 * 1024 * 1024
WARN_IMAGE_BYTES = 10 * 1024 * 1024
MIN_IMAGE_EDGE_PX = 360
MAX_IMAGE_ASPECT_RATIO = 3.0
MIN_VIDEO_DURATION_SEC = 2.0
WARN_VIDEO_DURATION_SEC = 900.0
DEFAULT_MAX_VIDEO_BYTES = 4 * 1024 * 1024 * 1024
WARN_VIDEO_BYTES = 500 * 1024 * 1024
MIN_VIDEO_EDGE_PX = 540

# 递归提取 Spec 文案时忽略纯技术/样式键，避免把颜色色值、文件名、路径误报为合规命中
_IGNORED_SPEC_KEYS: frozenset[str] = frozenset(
    {
        "type",
        "kind",
        "filename",
        "path",
        "image",
        "bgImage",
        "charImage",
        "fgImage",
        "video",
        "cover",
        "theme",
        "accent",
        "tone",
        "color",
        "bg",
        "icon",
        "layout",
        "motion",
        "transition",
        "composition",
        "voice",
        "bgm",
        "sound",
        "pose",
        "accessory",
        "emotion",
        "character",
        "stylePreset",
        "captionStyle",
        "mode",
        "provider",
        "model",
        "resolution",
        "output",
        "ai_disclosure",
        "videoGen",
        "characterLock",
        "characterSheet",
        "referenceImages",
        "cameraLock",
        "soundLayer",
        "negativeExtra",
        "baseUrl",
        "apiKeyEnv",
        "command",
        "aspectRatio",
        "_analysis_meta",
        "_wiki3d_meta",
        "topic",
        "focus",
        "partId",
        "wiki3dDir",
        "wiki3dTheme",
        "allowRestricted",
    }
)


@dataclass(frozen=True)
class ComplianceRule:
    """单条内容合规检测规则定义。"""

    rule_id: str
    category: str
    severity: str  # "blocker"（硬拦截，直接阻断发布）| "warning"（软预警，strict 模式下阻断）
    pattern: str
    desc: str
    advice: str
    platforms: tuple[str, ...] = ()  # 空元组表示全平台生效


@dataclass(frozen=True)
class ComplianceHit:
    """单次合规规则命中记录。"""

    rule_id: str
    category: str
    severity: str
    source: str
    samples: tuple[str, ...]
    desc: str
    advice: str

    def format_message(self) -> str:
        """格式化为可读的预检告警/错误文本。"""
        sample_str = ", ".join(self.samples)
        prefix = f"[{self.source} | {self.desc}]" if self.source else f"[{self.desc}]"
        return f"{prefix} 命中：{sample_str} -> 建议：{self.advice}"


# 2026 双平台分层合规规则库：硬红线默认直接阻断，避免带病提交触发平台处罚
COMPLIANCE_RULES: tuple[ComplianceRule, ...] = (
    # --- Blocker（硬阻断红线）---
    ComplianceRule(
        rule_id="external_url",
        category="diversion",
        severity="blocker",
        pattern=r"https?://\S+",
        desc="包含完整外部链接 URL（极易触发站外导流限流或违规警告）",
        advice="删除完整 URL，改为写项目/仓库检索词（如 'GitHub 搜索：Owner/repo'）",
    ),
    ComplianceRule(
        rule_id="ai_autopublish_claim",
        category="ai_custody",
        severity="blocker",
        pattern=(
            r"(?:全程|完全|全自动|自动)[\u4e00-\u9fa5A-Za-z0-9\s]{0,8}AI[\u4e00-\u9fa5A-Za-z0-9\s]{0,8}(?:发布|代发|托管|运营)"
            r"|AI\s*(?:生成并发布|自动发布|全自动发布|托管运营|代运营|无人值守)"
            r"|由\s*AI\s*(?:自动|全程)?(?:生成并)?发布"
            r"|脚本自动发布|全自动矩阵发布"
        ),
        desc="自曝 AI 自动发布/AI 托管运营（直接踩中 2026 小红书/抖音严打 AI 托管账号封禁红线）",
        advice="改为合规声明如「部分素材/配音含 AI 辅助创作，内容与数据经人工核验」，并配合勾选平台原生 AI 合成声明",
    ),
    ComplianceRule(
        rule_id="proxy_circumvention",
        category="network_policy",
        severity="blocker",
        pattern=r"翻墙|梯子|科学上网|魔法上网|破网工具|过墙",
        desc="包含网络翻墙违禁敏感词",
        advice="改为 '海外开发测试 / 地区化调试 / 境外网络环境'",
    ),
    ComplianceRule(
        rule_id="proxy_trade",
        category="network_policy",
        severity="blocker",
        pattern=r"卖节点|白嫖节点|免费节点|买机场|机场推荐|ssr节点|v2ray节点",
        desc="包含代理节点交易或违规网络服务词",
        advice="删除代理交易相关词，改为 '跨境开发测试 / 开源网络配置'",
    ),
    ComplianceRule(
        rule_id="private_domain_diversion",
        category="diversion",
        severity="blocker",
        pattern=r"(?i)加微信|加v\b|v信|vx[:：\s]|进群领|私信发链接|扫码加我|公众号回复领取|拉群领资料",
        desc="包含站外私域导流违禁词",
        advice="改为 '评论区交流讨论'，严禁引导站外加好友/进群",
    ),
    ComplianceRule(
        rule_id="grey_automation_terms",
        category="anti_abuse",
        severity="blocker",
        pattern=r"养号神器|矩阵批量起号|批量起号|过审神技|绕过风控|防封脚本|全自动刷流|脚本养号",
        desc="包含灰产自动化/绕过风控违规词",
        advice="删除灰产自动化表述，改为合规工程自检或本地测试描述",
    ),
    # --- Warning（风险预警，strict-lint 下阻断）---
    ComplianceRule(
        rule_id="vpn_or_airport_mention",
        category="network_policy",
        severity="warning",
        pattern=r"(?i)\bvpn\b|(?<!首都)(?<!国际)(?<!浦东)(?<!白云)(?<!宝安)(?<!双流)(?<!天府)机场(?!大巴|快线|航站|高速|航班|安检)",
        desc="出现 VPN/代理歧义词易触发人工复审",
        advice="确认非交通场景时改为 '原生住宅 IP / 海外测试网络'",
    ),
    ComplianceRule(
        rule_id="geopolitics_news_qualification",
        category="news_qualification",
        severity="warning",
        pattern=(
            r"特朗普|拜登|白宫|美国国会|参议院|众议院|总统签署|中美摊牌|中美谁赢"
            r"|制裁法案|出口管制法案|出口管制现代化法案|关税战|地缘政治|外交博弈|台海|南海"
        ),
        desc="涉及时政/国际政治/国家领导人实体（个人非新闻资质号极易触发无资质时政警告或限流）",
        advice="弱化政治对抗与领导人点名，改为客观技术架构、开源生态与工程实测视角；标题避免煽动性对比",
    ),
    ComplianceRule(
        rule_id="ad_law_superlative",
        category="ad_law",
        severity="warning",
        pattern=r"永久免费|100%防封|绝对不死|全网最强|全网第一|全网最全|全网首发|史无前例|史上最严|最严|唯一首选|绝对靠谱|国家级",
        desc="包含广告法极限词或绝对化承诺",
        advice="替换为客观限定表述，如 'MIT 开源免费 / 实测参考 / 近期重要变化'",
    ),
    ComplianceRule(
        rule_id="engagement_bait",
        category="engagement_bait",
        severity="warning",
        pattern=r"评论区聊爆|评论区扣|评论区打\d|不看后悔|不转后悔|马上删|即将下架|被删前快看|转发抽奖|点赞必发",
        desc="包含诱导互动或夸张标题党表达（易触发平台降权警告）",
        advice="改为自然开放式提问，如 '欢迎在评论区分享你的实际体验'",
    ),
    ComplianceRule(
        rule_id="finance_medical_unlicensed",
        category="professional_qualification",
        severity="warning",
        pattern=r"稳赚不赔|翻倍牛股|内幕消息|必涨暴涨|包治百病|彻底根治|祖传秘方|零副作用",
        desc="涉及无资质财经荐股或医疗功效承诺",
        advice="删除收益/疗效保证，增加客观免责声明并聚焦科普事实",
    ),
)

# 识别文本中提及 AI 生成/制作特征，用于提示用户显式配置平台官方 ai_disclosure 开关
_AI_CONTENT_HINT_RE = re.compile(
    r"AI\s*(?:生成|合成|制作|辅助|配音|绘图|视频|动画)|AIGC|人工智能生成|大模型生成",
    re.IGNORECASE,
)

# 去 AI 腔（Anti-AI-Slop）表达质量扫描词库：与平台合规红线隔离，仅输出软提醒提升小红书/抖音“活人感”
_AI_SLOP_BUZZWORD_RE = re.compile(
    r"综上所述|总而言之|值得注意的是|不可否认|毋庸置疑|显而易见|毫无疑问"
    r"|深度赋能|全面赋能|生态闭环|重塑格局|弯道超车|颠覆性革命|降维打击"
    r"|拉开序幕|画上句号|不仅如此[，, ]?更在于|从本质上讲|总括而言"
)
_AI_SLOP_OPENING_RE = re.compile(
    r"随着(?:人工智能|AI|科技|大模型|数字化)技术的?飞速发展"
    r"|在当今(?:这个)?瞬息万变的时代"
    r"|在数字化(?:浪潮|转型)的?大背景下"
    r"|让我们一起(?:来看看|深入探索|揭开|走进)"
    r"|希望这篇(?:文章|分享|笔记)能对你有所帮助"
)
_AI_SLOP_CONTRAST_RE = re.compile(r"不是[^，。！？\n]{1,18}[，, ]?而是")
_AI_SLOP_ENUM_RE = re.compile(r"首先[\s\S]{0,160}其次[\s\S]{0,160}(?:最后|再者)")


def normalize_ai_disclosure(raw: Any) -> str:
    """规范化 AI 合成内容自主声明枚举值（无效值抛出明确 ValueError）。"""
    if raw is None:
        return ""
    val = str(raw).strip().lower()
    if not val:
        return ""
    aliases = {
        "false": "none",
        "no": "none",
        "off": "none",
        "assisted": "ai_assisted",
        "assist": "ai_assisted",
        "generated": "ai_generated",
        "aigc": "ai_generated",
        "true": "ai_assisted",
        "yes": "ai_assisted",
    }
    normalized = aliases.get(val, val)
    if normalized not in VALID_AI_DISCLOSURES:
        raise ValueError(
            f"无效的 ai_disclosure 值 '{raw}'，允许值：{', '.join(VALID_AI_DISCLOSURES)}"
        )
    return normalized


def resolve_ai_disclosure(
    spec: dict[str, Any],
    platform_override: dict[str, Any] | None = None,
    cli_override: str = "",
) -> str:
    """按优先级解析生效的 AI 声明级别：CLI 覆盖 > platforms.<name> > spec 顶层 > 空（未显式声明）。"""
    if cli_override:
        return normalize_ai_disclosure(cli_override)
    if platform_override and "ai_disclosure" in platform_override:
        return normalize_ai_disclosure(platform_override.get("ai_disclosure"))
    if "ai_disclosure" in spec:
        return normalize_ai_disclosure(spec.get("ai_disclosure"))
    return ""


def spec_uses_ai_synthesis(spec: dict[str, Any]) -> bool:
    """推断该 Spec 是否明显使用了 AI 语音合成或 AI 视频生成能力，用于提醒勾选官方 AI 声明。"""
    audio = spec.get("audio")
    if not isinstance(audio, dict) and isinstance(spec.get("video"), dict):
        audio = spec["video"].get("audio")
    if isinstance(audio, dict):
        mode = str(audio.get("mode") or "").strip().lower()
        if mode in ("voiceover", "full"):
            return True

    slides = spec.get("slides")
    if isinstance(slides, list):
        for slide in slides:
            if not isinstance(slide, dict):
                continue
            top_vg = slide.get("videoGen")
            if isinstance(top_vg, dict) and str(top_vg.get("provider") or "").strip().lower() != "wiki3d":
                return True
            sub_clips = slide.get("clips")
            if isinstance(sub_clips, list) and any(
                isinstance(c, dict)
                and isinstance(c.get("videoGen"), dict)
                and str(c["videoGen"].get("provider") or "").strip().lower() != "wiki3d"
                for c in sub_clips
            ):
                return True
            if slide.get("narration") or slide.get("beats"):
                return True
    return False


def _collect_nested_strings(node: Any, out: list[str]) -> None:
    """递归提取卡片/分镜中的展示文案字符串，自动跳过样式/路径/配置键。"""
    if isinstance(node, str):
        cleaned = node.strip()
        if cleaned and not cleaned.startswith("#") and not re.fullmatch(r"[\w./\\-]+\.(?:png|jpe?g|webp|mp4|mov|mp3|wav|svg)", cleaned, re.IGNORECASE):
            out.append(cleaned)
        return
    if isinstance(node, list):
        for item in node:
            _collect_nested_strings(item, out)
        return
    if isinstance(node, dict):
        for key, value in node.items():
            if key in _IGNORED_SPEC_KEYS:
                continue
            _collect_nested_strings(value, out)


def extract_spec_texts(spec: dict[str, Any]) -> list[tuple[str, str]]:
    """提取 Spec 中除 title/content 外全部图卡文案、分镜字幕与口播旁白，用于防 OCR/ASR 漏检。"""
    blocks: list[tuple[str, str]] = []

    brand = str(spec.get("brand") or "").strip()
    if brand:
        blocks.append(("品牌角标", brand))

    cards = spec.get("cards")
    if isinstance(cards, list):
        for idx, card in enumerate(cards, start=1):
            if not isinstance(card, dict):
                continue
            c_type = str(card.get("type") or "card")
            texts: list[str] = []
            _collect_nested_strings(card, texts)
            if texts:
                blocks.append((f"图卡#{idx}({c_type})", "\n".join(texts)))

    slides = spec.get("slides")
    if isinstance(slides, list):
        for idx, slide in enumerate(slides, start=1):
            if not isinstance(slide, dict):
                continue
            s_kind = str(slide.get("kind") or "slide")
            narration = str(slide.get("narration") or "").strip()
            if narration:
                blocks.append((f"分镜#{idx}口播", narration))
            # 排除 narration 后再抽取画面文字，避免同一句在画面与口播重复告警
            visual_copy = {k: v for k, v in slide.items() if k != "narration"}
            texts = []
            _collect_nested_strings(visual_copy, texts)
            if texts:
                blocks.append((f"分镜#{idx}({s_kind})", "\n".join(texts)))

    return blocks


def scan_compliance_blocks(
    text_blocks: Sequence[tuple[str, str]],
    *,
    platform: str = "xhs",
) -> list[ComplianceHit]:
    """对多个命名文本块执行分层合规扫描，返回全部命中列表（绝不返回 None）。"""
    hits: list[ComplianceHit] = []
    p_lower = (platform or "").strip().lower()

    for rule in COMPLIANCE_RULES:
        if rule.platforms and p_lower not in rule.platforms:
            continue
        for source, text in text_blocks:
            if not text:
                continue
            found = re.findall(rule.pattern, text)
            if not found:
                continue
            samples = tuple(dict.fromkeys(str(m).strip() for m in found if str(m).strip()))[:3]
            if not samples:
                continue
            hits.append(
                ComplianceHit(
                    rule_id=rule.rule_id,
                    category=rule.category,
                    severity=rule.severity,
                    source=source,
                    samples=samples,
                    desc=rule.desc,
                    advice=rule.advice,
                )
            )
    return hits


def scan_ai_tone_blocks(text_blocks: Sequence[tuple[str, str]]) -> list[ComplianceHit]:
    """扫描小红书/抖音文案与口播稿中的高频 AI 腔表达（软告警，不替代合规红线，绝不返回 None）。

    采用阈值触发以减少误报：
    - 空洞套话开头/结尾命中即提醒；
    - AI 腔高频词单块命中 ≥2 个不同词（或跨全文 ≥3 次）触发提醒；
    - 机械“首先…其次…最后…”或连续 3 次以上“不是…而是…”句式触发提醒。
    """
    hits: list[ComplianceHit] = []
    global_buzzwords: list[str] = []

    for source, text in text_blocks:
        if not text or not text.strip():
            continue

        openings = tuple(dict.fromkeys(m.strip() for m in _AI_SLOP_OPENING_RE.findall(text) if m.strip()))[:3]
        if openings:
            hits.append(
                ComplianceHit(
                    rule_id="ai_tone_filler_opening",
                    category="ai_tone",
                    severity="warning",
                    source=source,
                    samples=openings,
                    desc="存在模板化 AI 腔开场/收尾（易降低真实感与完读率）",
                    advice="直接从具体痛点、反常识结论或实测数字切入，删掉宏观背景铺垫与客套结尾",
                )
            )

        block_buzz = list(dict.fromkeys(m.strip() for m in _AI_SLOP_BUZZWORD_RE.findall(text) if m.strip()))
        global_buzzwords.extend(block_buzz)
        if len(block_buzz) >= 2:
            hits.append(
                ComplianceHit(
                    rule_id="ai_tone_buzzwords",
                    category="ai_tone",
                    severity="warning",
                    source=source,
                    samples=tuple(block_buzz[:4]),
                    desc="单段高频出现 AI 腔空洞套话（书面连接词/宏大动词堆积）",
                    advice="改为口语化短句与具体动作结果（例：删掉‘值得注意的是/赋能/重塑’，直接写实测现象）",
                )
            )

        contrasts = _AI_SLOP_CONTRAST_RE.findall(text)
        has_enum = bool(_AI_SLOP_ENUM_RE.search(text))
        if has_enum or len(contrasts) >= 3:
            samples = ("首先…其次…最后…",) if has_enum else tuple(c.strip() for c in contrasts[:3])
            hits.append(
                ComplianceHit(
                    rule_id="ai_tone_mechanical_structure",
                    category="ai_tone",
                    severity="warning",
                    source=source,
                    samples=samples,
                    desc="段落出现机械 AI 排比/总分总结构（‘首先/其次/最后’或高频‘不是…而是…’）",
                    advice="改用自然因果叙事或带具体场景的数字要点，打散对称排比节奏",
                )
            )

    # 跨块分散命中多个 AI 腔套话时也给一条温和总提示
    unique_global = tuple(dict.fromkeys(global_buzzwords))
    if len(unique_global) >= 3 and not any(h.rule_id == "ai_tone_buzzwords" for h in hits):
        hits.append(
            ComplianceHit(
                rule_id="ai_tone_buzzwords",
                category="ai_tone",
                severity="warning",
                source="全文综合",
                samples=unique_global[:4],
                desc="全文累计出现多处 AI 腔高频套话",
                advice="通读一遍把书面连接词替换为真实口语与具体案例，增强活人感",
            )
        )

    return hits


def check_ai_disclosure_consistency(
    text_blocks: Sequence[tuple[str, str]],
    ai_disclosure: str,
    *,
    uses_ai_synthesis: bool = False,
) -> list[str]:
    """校验 AI 合成自主声明配置是否与内容特征匹配，防止漏勾平台官方 AI 标识被警告。"""
    warnings: list[str] = []
    if ai_disclosure in ("ai_assisted", "ai_generated"):
        return warnings

    combined = "\n".join(text for _, text in text_blocks if text)
    mentions_ai = bool(_AI_CONTENT_HINT_RE.search(combined))

    if ai_disclosure == "":
        if uses_ai_synthesis or mentions_ai:
            warnings.append(
                "[未配置官方 AI 合成声明] 检测到内容含 AI 语音/合成制作特征或文本提及 AI 生成，"
                "强烈建议在 spec.json 显式配置 \"ai_disclosure\": \"ai_assisted\" 或 \"ai_generated\"，"
                "以便发布器自动勾选平台原生「包含 AI 合成内容」声明开关，避免被平台判定隐瞒 AIGC"
            )
    elif ai_disclosure == "none" and (uses_ai_synthesis or mentions_ai):
        warnings.append(
            "[AI 声明配置疑似冲突] 当前显式设置了 ai_disclosure=\"none\"，但检测到 AI 配音/合成特征；"
            "若核心视觉或音频含 AI 合成，建议改为 \"ai_assisted\" 或 \"ai_generated\" 以符合《人工智能生成合成内容标识办法》"
        )
    return warnings


def check_image_media_compliance(
    images: Sequence[str],
    *,
    platform: str,
    max_image_bytes: int = DEFAULT_MAX_IMAGE_BYTES,
    allow_animated_webp: bool = True,
) -> tuple[list[str], list[str]]:
    """校验图片体积、动态 WEBP 10MB 硬限、分辨率与宽高比，返回 (errors, warnings)。"""
    errors: list[str] = []
    warnings: list[str] = []

    for img in images:
        p = Path(img)
        if not p.is_file():
            continue
        size = p.stat().st_size
        ext = p.suffix.lower()

        if size == 0:
            errors.append(f"[{platform}] 图片文件为空：{p.name}")
            continue

        if ext == ".webp":
            try:
                with Image.open(p) as im:
                    is_animated = getattr(im, "n_frames", 1) > 1
            except Exception as exc:
                errors.append(f"[{platform}] 无法解码 WEBP 图片 '{p.name}'：{exc}")
                continue
            if is_animated and size > MAX_ANIMATED_WEBP_BYTES:
                mb = size / (1024 * 1024)
                errors.append(
                    f"[{platform}] 动态 WEBP '{p.name}' 体积 {mb:.2f}MB 超过 10MB 平台硬上限，请降低帧率或时长"
                )
            elif is_animated and not allow_animated_webp:
                warnings.append(
                    f"[{platform}] 检测到动态 WEBP '{p.name}'：该平台图文不原生支持动态 WEBP，发布器将提取静帧 PNG 兜底"
                )

        if size > max_image_bytes:
            mb = size / (1024 * 1024)
            limit_mb = max_image_bytes / (1024 * 1024)
            errors.append(f"[{platform}] 图片 '{p.name}' 体积 {mb:.2f}MB 超过上限 {limit_mb:.0f}MB")
        elif size > WARN_IMAGE_BYTES:
            mb = size / (1024 * 1024)
            warnings.append(f"[{platform}] 图片 '{p.name}' 体积较大（{mb:.2f}MB），平台二次压缩可能影响清晰度")

        try:
            with Image.open(p) as im:
                width, height = im.size
        except Exception as exc:
            errors.append(f"[{platform}] 图片损坏或无法读取 '{p.name}'：{exc}")
            continue

        if min(width, height) < MIN_IMAGE_EDGE_PX:
            warnings.append(
                f"[{platform}] 图片 '{p.name}' 分辨率偏低（{width}x{height}），建议短边 ≥ 1080px 防模糊限流"
            )
        if width > 0 and height > 0:
            ratio = max(width / height, height / width)
            if ratio > MAX_IMAGE_ASPECT_RATIO:
                warnings.append(
                    f"[{platform}] 图片 '{p.name}' 宽高比过于极端（{width}x{height}），在信息流中易被大幅裁切"
                )

    return errors, warnings


def check_video_media_compliance(
    video_path: str,
    *,
    platform: str,
    max_video_bytes: int = DEFAULT_MAX_VIDEO_BYTES,
    max_duration_sec: float = WARN_VIDEO_DURATION_SEC,
) -> tuple[list[str], list[str]]:
    """校验视频文件体积、时长与分辨率规格（复用内置 ffprobe 探测），返回 (errors, warnings)。"""
    errors: list[str] = []
    warnings: list[str] = []

    p = Path(video_path)
    if not p.is_file():
        return errors, warnings

    size = p.stat().st_size
    if size == 0:
        errors.append(f"[{platform}] 视频文件为空：{p.name}")
        return errors, warnings

    if size > max_video_bytes:
        mb = size / (1024 * 1024)
        limit_mb = max_video_bytes / (1024 * 1024)
        errors.append(f"[{platform}] 视频 '{p.name}' 体积 {mb:.1f}MB 超过平台上限 {limit_mb:.0f}MB")
    elif size > WARN_VIDEO_BYTES:
        mb = size / (1024 * 1024)
        warnings.append(f"[{platform}] 视频 '{p.name}' 体积较大（{mb:.1f}MB），上传耗时较长且易触发平台重编码")

    try:
        from social_publisher.audio_pipeline import find_bundled_binary
        from social_publisher.video_gen import probe_video_meta

        ffprobe = find_bundled_binary("ffprobe")
        meta = probe_video_meta(p, ffprobe)
    except Exception:
        # 仅在探测环境缺失 ffprobe 时跳过流级检查，不阻断离线文本预检
        return errors, warnings

    if meta.duration_sec < MIN_VIDEO_DURATION_SEC:
        errors.append(
            f"[{platform}] 视频时长过短（{meta.duration_sec:.1f}s < {MIN_VIDEO_DURATION_SEC:.0f}s），易被平台拒审"
        )
    elif meta.duration_sec > max_duration_sec:
        warnings.append(
            f"[{platform}] 视频时长较长（{meta.duration_sec:.1f}s > {max_duration_sec:.0f}s），请注意平台单视频时长限制"
        )

    if meta.width > 0 and meta.height > 0 and min(meta.width, meta.height) < MIN_VIDEO_EDGE_PX:
        warnings.append(
            f"[{platform}] 视频分辨率偏低（{meta.width}x{meta.height}），建议短边 ≥ 720px 或 1080px"
        )

    return errors, warnings


def _title_fingerprint(title: str) -> str:
    """计算标题标准化指纹，用于检测短时间内同平台重复提交。"""
    normalized = re.sub(r"\s+", "", title.strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def _read_audit_entries(log_path: Path = DEFAULT_AUDIT_LOG_PATH) -> list[dict[str, Any]]:
    """读取本地发布审计日志（容忍损坏行，始终返回列表）。"""
    if not log_path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    try:
        for line in log_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    entries.append(obj)
            except json.JSONDecodeError:
                continue
    except OSError:
        return []
    return entries


def check_publish_rate_limit(
    platform: str,
    title: str,
    *,
    cooldown_minutes: int = 60,
    daily_limit: int = 5,
    log_path: Path = DEFAULT_AUDIT_LOG_PATH,
) -> list[str]:
    """检查同平台发布冷却间隔、24 小时发帖频次及近期重复标题，返回风控警告列表。"""
    warnings: list[str] = []
    entries = _read_audit_entries(log_path)
    if not entries:
        return warnings

    now = time.time()
    p_name = platform.strip().lower()
    fp = _title_fingerprint(title) if title.strip() else ""
    recent_24h = 0
    latest_ts = 0.0
    duplicate_recent = False

    for item in entries:
        if str(item.get("platform") or "").lower() != p_name:
            continue
        action = str(item.get("action") or "").lower()
        # 仅统计真实提交类行为（publish 强计入；draft 仅计重复检测，不计高频直发）
        ts = float(item.get("ts") or 0.0)
        if action == "publish" and now - ts <= 86400:
            recent_24h += 1
            if ts > latest_ts:
                latest_ts = ts
        if fp and item.get("title_fp") == fp and now - ts <= 72 * 3600:
            duplicate_recent = True

    if latest_ts > 0 and cooldown_minutes > 0:
        elapsed_min = (now - latest_ts) / 60.0
        if elapsed_min < cooldown_minutes:
            wait_min = max(1, int(round(cooldown_minutes - elapsed_min)))
            warnings.append(
                f"[{platform} 发布频率预警] 距上次直发仅 {elapsed_min:.0f} 分钟（安全冷却建议 ≥ {cooldown_minutes} 分钟），"
                f"高频连续发布易触发自动化风控，建议等待约 {wait_min} 分钟或先存草稿"
            )

    if daily_limit > 0 and recent_24h >= daily_limit:
        warnings.append(
            f"[{platform} 24h 发布量预警] 近 24 小时已直发 {recent_24h} 篇（建议 ≤ {daily_limit} 篇/日），"
            "单日高频发文易被判定为矩阵批量托管账号"
        )

    if duplicate_recent:
        warnings.append(
            f"[{platform} 重复标题预警] 近 72 小时内已提交过相同标题作品，重复搬运/重发极易触发平台限流警告"
        )

    return warnings


def record_publish_event(
    *,
    platform: str,
    action: str,
    mode: str,
    title: str,
    ai_disclosure: str = "",
    ai_disclosure_status: str = "",
    log_path: Path = DEFAULT_AUDIT_LOG_PATH,
) -> None:
    """将成功执行的发布/存草稿事件追加写入本地审计日志，便于频控与复盘。"""
    entry = {
        "ts": round(time.time(), 3),
        "iso_time": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "platform": platform.strip().lower(),
        "action": action,
        "mode": mode,
        "title": title.strip()[:80],
        "title_fp": _title_fingerprint(title) if title.strip() else "",
        "ai_disclosure": ai_disclosure or "none",
        "ai_disclosure_status": ai_disclosure_status or "skipped",
    }
    try:
        os.makedirs(log_path.parent, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        # 审计日志写入失败不应导致已完成的发布流程崩溃
        return
