"""多平台离线合规与字数预检模块。

支持按不同内容平台的 PlatformSpec 规则自动校验（默认兼容小红书规则）：
- 小红书（xhs）  ：标题 ≤ 20 字（半角0.5全角1），正文 ≤ 1000（UTF-16，推荐 ≤ 920），图片 ≤ 18 张。
- 抖音（douyin） ：标题 ≤ 30 字，正文 ≤ 1000 字（推荐 ≤ 800），图文 ≤ 30 张。
- 分层合规扫描   ：
  * 硬阻断（errors）  ：外链 URL、自曝 AI 自动发布/AI 托管、翻墙/节点、私域导流、灰产自动化词、超限媒体文件；
  * 软预警（warnings）：时政/领导人新闻资质、广告法极限词、诱导互动、财经医疗词、VPN 歧义词、AI 声明漏配与频控提醒；
  * 全量文本覆盖      ：同步扫描标题、正文、图卡文本（cards）、视频分镜（slides）及口播旁白（narration）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Sequence

from social_publisher.compliance import (
    COMPLIANCE_RULES,
    DEFAULT_MAX_IMAGE_BYTES,
    DEFAULT_MAX_VIDEO_BYTES,
    MAX_ANIMATED_WEBP_BYTES,
    WARN_VIDEO_DURATION_SEC,
    check_ai_disclosure_consistency,
    check_image_media_compliance,
    check_publish_rate_limit,
    check_video_media_compliance,
    normalize_ai_disclosure,
    scan_ai_tone_blocks,
    scan_compliance_blocks,
)
from social_publisher.topics import compose_content_with_tags, resolve_effective_tags, split_body_and_tags
from social_publisher.video_presets import detect_vague_video_prompt_terms

if TYPE_CHECKING:
    from social_publisher.platforms.base import PlatformSpec

MAX_TITLE_LEN = 20
MAX_CONTENT_UTF16 = 1000
RECOMMENDED_CONTENT_UTF16 = 920
MAX_IMAGES = 18
SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
SUPPORTED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}

# 保留向后兼容导出：由统一分层合规规则表投影生成
RISK_RULES: tuple[tuple[str, str, str], ...] = tuple(
    (rule.pattern, rule.desc, rule.advice) for rule in COMPLIANCE_RULES
)


@dataclass(frozen=True)
class LintReport:
    """离线文案、合规与素材预检报告。"""

    title_len: int
    content_utf16_len: int
    image_count: int
    platform: str = "xhs"
    max_title_len: int = MAX_TITLE_LEN
    max_content_len: int = MAX_CONTENT_UTF16
    tags: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    ai_disclosure: str = ""
    scanned_blocks: int = 2
    blocker_rule_ids: list[str] = field(default_factory=list)
    warning_rule_ids: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0

    def to_dict(self, strict: bool = False) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "ok": self.ok and (not strict or len(self.warnings) == 0),
            "title_len": f"{self.title_len}/{self.max_title_len}",
            "content_utf16_len": f"{self.content_utf16_len}/{self.max_content_len}",
            "image_count": self.image_count,
            "tag_count": len(self.tags),
            "tags": list(self.tags),
            "ai_disclosure": self.ai_disclosure or "unspecified",
            "scanned_blocks": self.scanned_blocks,
            "blocker_rules": list(self.blocker_rule_ids),
            "warning_rules": list(self.warning_rule_ids),
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


def utf16_len(text: str) -> int:
    """按浏览器 JS String.length (UTF-16 code units) 计算正文长度。"""
    normalized = text.replace("\r\n", "\n")
    return len(normalized.encode("utf-16-le")) // 2


def xhs_title_len(text: str) -> int:
    """按小红书标题计数口径计算字数（全角/中文/Emoji 计 1，半角 ASCII 计 0.5 向上取整）。"""
    half_units = 0
    for ch in text:
        half_units += 1 if ord(ch) < 128 else 2
    return (half_units + 1) // 2


def _measure_title(text: str, mode: str) -> int:
    if mode == "chars":
        return len(text)
    return xhs_title_len(text)


def _validate_tags(
    p_name: str,
    raw_tags: list[str],
    effective_tags: list[str],
    min_tags: int,
    max_tags: int,
    warnings: list[str],
) -> None:
    """校验热门话题标签数量与规范性（防无标签裸发、防标签堆砌与冷门长尾造词）。"""
    if not raw_tags:
        if effective_tags:
            warnings.append(
                f"[{p_name} 未显式配置热门标签] 已自动按内容兜底提炼 {len(effective_tags)} 个候选标签（{', '.join(effective_tags)}），建议在 spec.json 的 tags 字段中显式指定更精准的热门词"
            )
        else:
            warnings.append(
                f"[{p_name} 缺少热门话题标签] 未检测到任何 #话题，强烈建议补充 {min_tags}~{max_tags} 个内容相关热门标签以获取平台推荐流量"
            )
        return

    if len(raw_tags) < min_tags:
        warnings.append(
            f"[{p_name} 话题标签偏少] 当前仅 {len(raw_tags)} 个，建议配置 {min_tags}~{max_tags} 个内容相关热门标签"
        )
    elif len(raw_tags) > max_tags:
        warnings.append(
            f"[{p_name} 话题标签过多] 当前 {len(raw_tags)} 个超过平台最佳区间（{max_tags} 个），发布器将自动优选前 {max_tags} 个并触发官方热门联想"
        )

    long_tags = [t for t in effective_tags if len(t) > 16]
    if long_tags:
        warnings.append(
            f"[{p_name} 标签过长易冷门] {', '.join(long_tags[:3])} 超过 16 字，建议替换为平台高频热搜短词"
        )


def _run_common_text_compliance(
    *,
    title: str,
    content: str,
    tags: Sequence[str],
    platform_spec: PlatformSpec | None,
    extra_texts: Sequence[tuple[str, str]],
    ai_disclosure: str,
    uses_ai_synthesis: bool,
    check_rate_limit: bool,
) -> dict[str, Any]:
    """抽取图文与视频共用的字数、标签、全量文本合规扫描、AI 声明一致性及频控校验（严格 DRY）。"""
    p_name = platform_spec.name if platform_spec else "xhs"
    max_t = platform_spec.max_title_len if platform_spec else MAX_TITLE_LEN
    max_c = platform_spec.max_content_len if platform_spec else MAX_CONTENT_UTF16
    rec_c = platform_spec.recommended_content_len if platform_spec else RECOMMENDED_CONTENT_UTF16
    t_mode = platform_spec.title_count_mode if platform_spec else "xhs"
    min_tags = platform_spec.min_tags if platform_spec else 4
    max_tags = platform_spec.max_tags if platform_spec else 8
    cooldown_min = platform_spec.cooldown_minutes if platform_spec else 60
    daily_limit = platform_spec.daily_publish_limit if platform_spec else 5

    errors: list[str] = []
    warnings: list[str] = []
    blocker_ids: list[str] = []
    warning_ids: list[str] = []

    try:
        norm_ai = normalize_ai_disclosure(ai_disclosure)
    except ValueError as exc:
        errors.append(str(exc))
        norm_ai = ""

    clean_title = title.strip()
    _, raw_tags = split_body_and_tags(content, tags)
    body_only, effective_tags = resolve_effective_tags(
        clean_title,
        content,
        tags,
        max_tags=max_tags,
        auto_fallback=True,
    )
    full_content = compose_content_with_tags(body_only, effective_tags, max_tags=max_tags)
    t_len = _measure_title(clean_title, t_mode)
    c_len = utf16_len(full_content)

    if not clean_title:
        errors.append("标题不能为空")
    elif t_len > max_t:
        errors.append(f"[{p_name}] 标题超限：{t_len}/{max_t}（超出 {t_len - max_t} 字）")

    if not body_only.strip():
        errors.append("正文不能为空")
    elif c_len > max_c:
        errors.append(f"[{p_name}] 正文（含标签）超限：{c_len}/{max_c}（超出 {c_len - max_c} 字）")
    elif c_len > rec_c:
        warnings.append(f"[{p_name} 字数接近上限] 正文（含标签）当前 {c_len}/{max_c}，建议控制在 {rec_c} 以内")

    _validate_tags(p_name, raw_tags, effective_tags, min_tags, max_tags, warnings)

    # 构建全量文本块：标题 + 正文(含标签) + 图卡/分镜/口播扩展块，防止平台 OCR/ASR 漏检
    text_blocks: list[tuple[str, str]] = [("标题", clean_title), ("正文", full_content)]
    for src_label, txt in extra_texts:
        if txt and txt.strip():
            text_blocks.append((src_label, txt))

    hits = scan_compliance_blocks(text_blocks, platform=p_name)
    for hit in hits:
        msg = hit.format_message()
        if hit.severity == "blocker":
            errors.append(msg)
            if hit.rule_id not in blocker_ids:
                blocker_ids.append(hit.rule_id)
        else:
            warnings.append(msg)
            if hit.rule_id not in warning_ids:
                warning_ids.append(hit.rule_id)

    # 表达质量审稿（去 AI 腔软告警，仅提醒不替代合规红线）
    for tone_hit in scan_ai_tone_blocks(text_blocks):
        warnings.append(tone_hit.format_message())
        if tone_hit.rule_id not in warning_ids:
            warning_ids.append(tone_hit.rule_id)

    ai_warnings = check_ai_disclosure_consistency(
        text_blocks,
        norm_ai,
        uses_ai_synthesis=uses_ai_synthesis,
    )
    warnings.extend(ai_warnings)
    if ai_warnings and "ai_disclosure_missing" not in warning_ids:
        warning_ids.append("ai_disclosure_missing")

    if check_rate_limit:
        rate_warnings = check_publish_rate_limit(
            p_name,
            clean_title,
            cooldown_minutes=cooldown_min,
            daily_limit=daily_limit,
        )
        warnings.extend(rate_warnings)
        if rate_warnings and "publish_rate_limit" not in warning_ids:
            warning_ids.append("publish_rate_limit")

    return {
        "platform": p_name,
        "max_title_len": max_t,
        "max_content_len": max_c,
        "title_len": t_len,
        "content_utf16_len": c_len,
        "tags": effective_tags,
        "errors": errors,
        "warnings": warnings,
        "ai_disclosure": norm_ai,
        "scanned_blocks": len(text_blocks),
        "blocker_rule_ids": blocker_ids,
        "warning_rule_ids": warning_ids,
    }


def lint_wiki3d_usage(
    spec: dict[str, Any] | None,
    *,
    title: str,
    content: str,
    extra_texts: Sequence[tuple[str, str]] = (),
) -> tuple[list[str], list[str]]:
    """校验 spec.json 中的 Wiki3D 3D 模型引用：拦截未授权受限主题、核验部件 ID 与开源来源署名。"""
    if not isinstance(spec, dict):
        return [], []

    usages: list[tuple[str, dict[str, Any]]] = []
    for idx, slide in enumerate(spec.get("slides") or (), start=1):
        if not isinstance(slide, dict):
            continue
        top_vg = slide.get("videoGen")
        if isinstance(top_vg, dict) and str(top_vg.get("provider") or "").strip().lower() == "wiki3d":
            usages.append((f"第 {idx} 镜", top_vg))
        for c_idx, sub in enumerate(slide.get("clips") or (), start=1):
            if not isinstance(sub, dict):
                continue
            sub_vg = sub.get("videoGen")
            if isinstance(sub_vg, dict):
                eff_prov = str(sub_vg.get("provider") or (top_vg.get("provider") if isinstance(top_vg, dict) else "") or "").strip().lower()
                if eff_prov == "wiki3d":
                    merged = {**(top_vg if isinstance(top_vg, dict) else {}), **sub_vg}
                    usages.append((f"第 {idx} 镜第 {c_idx} 段", merged))

    for idx, card in enumerate(spec.get("cards") or (), start=1):
        if not isinstance(card, dict):
            continue
        c_type = str(card.get("type") or "").strip().lower()
        if c_type in ("wiki3d_card", "wiki3d_webp"):
            usages.append((f"第 {idx} 张图卡({c_type})", card))

    if not usages:
        return [], []

    from social_publisher.wiki3d_catalog import RESTRICTED_TOPICS, is_wiki3d_ready, load_catalog

    errors: list[str] = []
    warnings: list[str] = []
    catalog = load_catalog() if is_wiki3d_ready() else None
    topics_map = (catalog.get("topics") or {}) if isinstance(catalog, dict) else {}

    for label, cfg in usages:
        tid = str(cfg.get("topic") or "").strip().lower()
        if not tid:
            errors.append(f"[wiki3d_missing_topic] {label} 使用了 Wiki3D 但未配置 topic")
            continue

        if tid in RESTRICTED_TOPICS:
            if not bool(cfg.get("allowRestricted", False)):
                errors.append(
                    f"[wiki3d_restricted_topic] {label} 引用了受限主题 '{tid}'（{RESTRICTED_TOPICS[tid]}），"
                    "默认阻断以规避 CC BY-SA 4.0 与医疗画面限流风险"
                )
            else:
                warnings.append(
                    f"[wiki3d_restricted_notice] {label} 显式启用了受限主题 '{tid}'，请务必保留 BodyParts3D / HuBMAP / Z-Anatomy 完整署名并核验平台医疗审核资质"
                )
            continue

        if topics_map:
            tinfo = topics_map.get(tid)
            if not isinstance(tinfo, dict):
                errors.append(f"[wiki3d_unknown_topic] {label} 引用的 Wiki3D 主题 '{tid}' 不存在，请运行 social-pub wiki3d search 核对")
                continue
            valid_parts = {str(p.get("id")) for p in (tinfo.get("parts") or [])}
            # 核验顶层 focus、shots[].focus 以及 callouts[].partId
            check_parts: list[tuple[str, str]] = []
            top_focus = str(cfg.get("focus") or "").strip()
            if top_focus:
                check_parts.append(("focus", top_focus))
            for s_idx, shot in enumerate(cfg.get("shots") or (), start=1):
                if not isinstance(shot, dict):
                    continue
                sf = str(shot.get("focus") or "").strip()
                if sf:
                    check_parts.append((f"shots[{s_idx}].focus", sf))
                co = shot.get("callout")
                if isinstance(co, dict) and co.get("partId"):
                    check_parts.append((f"shots[{s_idx}].callout.partId", str(co["partId"]).strip()))
            for co_idx, co in enumerate(cfg.get("callouts") or (), start=1):
                if isinstance(co, dict) and co.get("partId"):
                    check_parts.append((f"callouts[{co_idx}].partId", str(co["partId"]).strip()))
            for field_name, pid in check_parts:
                if pid and pid not in valid_parts:
                    warnings.append(
                        f"[wiki3d_unknown_part] {label} 的 {field_name}='{pid}' 不在主题 '{tid}' 部件清单中（可选：{sorted(valid_parts)[:8]}）"
                    )

    # 校验来源署名提示（MIT / CC BY 4.0 推荐在正文或片尾注明 Wiki3D）
    combined_corpus = "\n".join([title, content, *(txt for _, txt in extra_texts)]).lower()
    if "wiki3d" not in combined_corpus:
        warnings.append(
            "[wiki3d_attribution_tip] 检测到内容使用了 Wiki3D 开源 3D 模型，建议在正文或片尾注明“3D 模型开源自 Wiki3D”，遵守 MIT / CC BY 4.0 署名规范"
        )

    return errors, warnings


def run_lint(
    title: str,
    content: str,
    images: list[str],
    *,
    tags: Sequence[str] = (),
    check_image_files: bool = True,
    platform_spec: PlatformSpec | None = None,
    extra_texts: Sequence[tuple[str, str]] = (),
    ai_disclosure: str = "",
    uses_ai_synthesis: bool = False,
    check_rate_limit: bool = True,
    spec: dict[str, Any] | None = None,
) -> LintReport:
    """执行多平台图文全量合规预检（字数 + 标签 + 分层风险词 + AI 声明 + Wiki3D 协议核验 + 媒体规格 + 频控）。"""
    max_img = platform_spec.max_images if platform_spec else MAX_IMAGES
    allow_anim_webp = platform_spec.supports_animated_webp if platform_spec else True
    max_img_bytes = platform_spec.max_image_bytes if platform_spec else DEFAULT_MAX_IMAGE_BYTES

    common = _run_common_text_compliance(
        title=title,
        content=content,
        tags=tags,
        platform_spec=platform_spec,
        extra_texts=extra_texts,
        ai_disclosure=ai_disclosure,
        uses_ai_synthesis=uses_ai_synthesis,
        check_rate_limit=check_rate_limit,
    )
    p_name = common["platform"]
    errors: list[str] = common["errors"]
    warnings: list[str] = common["warnings"]

    w3d_errs, w3d_warns = lint_wiki3d_usage(spec, title=title, content=content, extra_texts=extra_texts)
    errors.extend(w3d_errs)
    warnings.extend(w3d_warns)

    if not images:
        errors.append("至少需要 1 张图片")
    elif len(images) > max_img:
        errors.append(f"[{p_name}] 图片数量超限：{len(images)}/{max_img}")

    valid_existing_images: list[str] = []
    if check_image_files:
        for img in images:
            if not os.path.isfile(img):
                errors.append(f"图片文件不存在：{img}")
                continue
            ext = Path(img).suffix.lower()
            if ext not in SUPPORTED_IMAGE_EXTS:
                errors.append(f"不支持的图片格式 '{ext}'：{img}")
                continue
            valid_existing_images.append(img)

        media_errs, media_warns = check_image_media_compliance(
            valid_existing_images,
            platform=p_name,
            max_image_bytes=max_img_bytes,
            allow_animated_webp=allow_anim_webp,
        )
        errors.extend(media_errs)
        warnings.extend(media_warns)

    return LintReport(
        title_len=common["title_len"],
        content_utf16_len=common["content_utf16_len"],
        image_count=len(images),
        platform=p_name,
        max_title_len=common["max_title_len"],
        max_content_len=common["max_content_len"],
        tags=common["tags"],
        errors=errors,
        warnings=warnings,
        ai_disclosure=common["ai_disclosure"],
        scanned_blocks=common["scanned_blocks"],
        blocker_rule_ids=common["blocker_rule_ids"],
        warning_rule_ids=common["warning_rule_ids"],
    )


def lint_video_gen_configs(slides: Sequence[dict[str, Any]]) -> list[str]:
    """扫描所有分镜与子片段的 videoGen 提示词与分段参数，提示空洞形容词、超长单段与跨段漂移风险。"""
    warnings: list[str] = []
    for s_idx, slide in enumerate(slides, start=1):
        if not isinstance(slide, dict):
            continue
        top_lock = str(slide.get("characterLock") or "").strip()
        top_sheet = str(slide.get("characterSheet") or "").strip()

        def _check_one(vg: dict[str, Any], label: str) -> None:
            provider = str(vg.get("provider") or "").strip().lower()
            # Wiki3D 为本地确定性 Three.js 代码渲染，不受 AI 视频模型空洞词/10秒上限约束
            if provider == "wiki3d":
                return
            prompt = str(vg.get("prompt") or "").strip()
            for hit in detect_vague_video_prompt_terms(prompt):
                warnings.append(
                    f"[video_prompt_vague_terms] {label} videoGen.prompt 含抽象空词（{hit['matched']}）：{hit['suggestion']}"
                )
            dur = vg.get("durationSec")
            if dur is not None:
                try:
                    dur_val = float(dur)
                    model = str(vg.get("model") or "").strip().lower()
                    soft_cap = 15.0 if (provider == "gemini" and not model.startswith("veo")) else 10.0
                    if dur_val > soft_cap:
                        warnings.append(
                            f"[video_gen_duration_risk] {label} videoGen.durationSec={dur_val:g}s 超过常见单段上限（{soft_cap:g}s），建议按切镜点拆分为多段 clips[] 并开启 chainFromPrevTail"
                        )
                except (TypeError, ValueError):
                    pass

        top_vg = slide.get("videoGen")
        if isinstance(top_vg, dict) and not slide.get("clips"):
            _check_one(top_vg, f"第 {s_idx} 镜")

        sub_clips = slide.get("clips")
        if isinstance(sub_clips, list):
            gen_sub_count = 0
            has_any_lock = bool(
                top_lock
                or top_sheet
                or (isinstance(top_vg, dict) and (top_vg.get("characterLock") or top_vg.get("characterSheet")))
            )
            has_chain = False
            for c_idx, sub in enumerate(sub_clips, start=1):
                if not isinstance(sub, dict):
                    continue
                if sub.get("chainFromPrevTail"):
                    has_chain = True
                sub_vg = sub.get("videoGen")
                if isinstance(sub_vg, dict):
                    sub_prov = str(sub_vg.get("provider") or (top_vg.get("provider") if isinstance(top_vg, dict) else "") or "").strip().lower()
                    if sub_prov != "wiki3d":
                        gen_sub_count += 1
                    if sub_vg.get("characterLock") or sub_vg.get("characterSheet"):
                        has_any_lock = True
                    _check_one({**(top_vg if isinstance(top_vg, dict) else {}), **sub_vg}, f"第 {s_idx} 镜第 {c_idx} 段")
            if gen_sub_count >= 2 and not has_any_lock and not has_chain:
                warnings.append(
                    f"[video_gen_consistency_tip] 第 {s_idx} 镜包含 {gen_sub_count} 段连续 AI 生成子片段，建议在顶层配置 characterLock/characterSheet 或开启 chainFromPrevTail: true 防止跨段角色漂移"
                )
    return warnings


def run_video_lint(
    title: str,
    content: str,
    video_path: str,
    cover_path: str = "",
    *,
    tags: Sequence[str] = (),
    check_files: bool = True,
    platform_spec: PlatformSpec | None = None,
    extra_texts: Sequence[tuple[str, str]] = (),
    ai_disclosure: str = "",
    uses_ai_synthesis: bool = False,
    check_rate_limit: bool = True,
    slides: Sequence[dict[str, Any]] = (),
    spec: dict[str, Any] | None = None,
) -> LintReport:
    """执行多平台视频笔记（MP4/MOV）全量合规预检（含分镜字幕/口播扫描、videoGen 提示词质检、Wiki3D 协议核验与视频流规格校验）。"""
    max_vid_bytes = platform_spec.max_video_bytes if platform_spec else DEFAULT_MAX_VIDEO_BYTES
    max_vid_dur = platform_spec.max_video_duration_sec if platform_spec else WARN_VIDEO_DURATION_SEC
    max_img_bytes = platform_spec.max_image_bytes if platform_spec else DEFAULT_MAX_IMAGE_BYTES

    common = _run_common_text_compliance(
        title=title,
        content=content,
        tags=tags,
        platform_spec=platform_spec,
        extra_texts=extra_texts,
        ai_disclosure=ai_disclosure,
        uses_ai_synthesis=uses_ai_synthesis,
        check_rate_limit=check_rate_limit,
    )
    p_name = common["platform"]
    errors: list[str] = common["errors"]
    warnings: list[str] = common["warnings"]
    if slides:
        warnings.extend(lint_video_gen_configs(slides))
    w3d_errs, w3d_warns = lint_wiki3d_usage(
        spec if spec is not None else ({"slides": list(slides)} if slides else None),
        title=title,
        content=content,
        extra_texts=extra_texts,
    )
    errors.extend(w3d_errs)
    warnings.extend(w3d_warns)

    if not video_path:
        errors.append("视频文件路径不能为空")
    elif check_files:
        if not os.path.isfile(video_path):
            errors.append(f"视频文件不存在：{video_path}")
        elif Path(video_path).suffix.lower() not in SUPPORTED_VIDEO_EXTS:
            errors.append(f"不支持的视频格式：{video_path}")
        else:
            v_errs, v_warns = check_video_media_compliance(
                video_path,
                platform=p_name,
                max_video_bytes=max_vid_bytes,
                max_duration_sec=max_vid_dur,
            )
            errors.extend(v_errs)
            warnings.extend(v_warns)

    if cover_path and check_files:
        if not os.path.isfile(cover_path):
            errors.append(f"封面图片不存在：{cover_path}")
        elif Path(cover_path).suffix.lower() not in SUPPORTED_IMAGE_EXTS:
            errors.append(f"不支持的封面图片格式：{cover_path}")
        else:
            c_errs, c_warns = check_image_media_compliance(
                [cover_path],
                platform=p_name,
                max_image_bytes=max_img_bytes,
                allow_animated_webp=False,
            )
            errors.extend(c_errs)
            warnings.extend(c_warns)

    return LintReport(
        title_len=common["title_len"],
        content_utf16_len=common["content_utf16_len"],
        image_count=1 if video_path else 0,
        platform=p_name,
        max_title_len=common["max_title_len"],
        max_content_len=common["max_content_len"],
        tags=common["tags"],
        errors=errors,
        warnings=warnings,
        ai_disclosure=common["ai_disclosure"],
        scanned_blocks=common["scanned_blocks"],
        blocker_rule_ids=common["blocker_rule_ids"],
        warning_rule_ids=common["warning_rule_ids"],
    )
