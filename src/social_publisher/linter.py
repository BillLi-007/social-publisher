"""多平台离线合规与字数预检模块。

支持按不同内容平台的 PlatformSpec 规则自动校验（默认兼容小红书规则）：
- 小红书（xhs）  ：标题 ≤ 20 字（半角0.5全角1），正文 ≤ 1000（UTF-16，推荐 ≤ 920），图片 ≤ 18 张。
- 抖音（douyin） ：标题 ≤ 30 字，正文 ≤ 1000 字（推荐 ≤ 800），图文 ≤ 30 张。
- 通用防限流扫描 ：拦截外链 URL、网络/代理敏感词、私域导流词及绝对化营销词。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Sequence

from social_publisher.topics import compose_content_with_tags, resolve_effective_tags, split_body_and_tags

if TYPE_CHECKING:
    from social_publisher.platforms.base import PlatformSpec

MAX_TITLE_LEN = 20
MAX_CONTENT_UTF16 = 1000
RECOMMENDED_CONTENT_UTF16 = 920
MAX_IMAGES = 18
SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
SUPPORTED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}
MAX_ANIMATED_WEBP_BYTES = 10 * 1024 * 1024

RISK_RULES: tuple[tuple[str, str, str], ...] = (
    (
        r"https?://\S+",
        "正文包含完整外部链接 URL（极易触发导流限流）",
        "改为写仓库名或平台检索词，如 'GitHub 搜索：Owner/repo'",
    ),
    (
        r"翻墙|梯子|科学上网|魔法上网",
        "包含网络敏感词",
        "改为 '海外开发测试 / 地区化调试 / 境外网络环境'",
    ),
    (
        r"机场|卖节点|白嫖节点",
        "包含代理交易/敏感词",
        "改为 '境外前置通道 / 公开开源脚本'",
    ),
    (
        r"(?i)\bvpn\b",
        "直接出现 VPN 字样易受审",
        "改为 '原生住宅 IP / 家庭宽带出口'",
    ),
    (
        r"(?i)加微信|加v|v信|vx[:：\s]|进群领|私信发链接",
        "包含私域导流词",
        "改为 '评论区交流 / GitHub README 查看教程'",
    ),
    (
        r"永久免费|100%防封|绝对不死|全网最强",
        "包含绝对化营销词",
        "改为 'MIT 免费开源 / 实测参考数据'",
    ),
)


@dataclass(frozen=True)
class LintReport:
    """离线文案与素材预检报告。"""

    title_len: int
    content_utf16_len: int
    image_count: int
    platform: str = "xhs"
    max_title_len: int = MAX_TITLE_LEN
    max_content_len: int = MAX_CONTENT_UTF16
    tags: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0

    def to_dict(self, strict: bool = False) -> dict[str, object]:
        return {
            "platform": self.platform,
            "ok": self.ok and (not strict or len(self.warnings) == 0),
            "title_len": f"{self.title_len}/{self.max_title_len}",
            "content_utf16_len": f"{self.content_utf16_len}/{self.max_content_len}",
            "image_count": self.image_count,
            "tag_count": len(self.tags),
            "tags": list(self.tags),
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


def _scan_risk_words(combined: str, warnings: list[str]) -> None:
    for pattern, desc, advice in RISK_RULES:
        hits = re.findall(pattern, combined)
        if hits:
            sample = ", ".join(dict.fromkeys(hits[:3]))
            warnings.append(f"[{desc}] 命中：{sample} -> 建议：{advice}")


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


def run_lint(
    title: str,
    content: str,
    images: list[str],
    *,
    tags: Sequence[str] = (),
    check_image_files: bool = True,
    platform_spec: PlatformSpec | None = None,
) -> LintReport:
    """执行多平台图文预检（含热门话题标签规范检查）。"""
    p_name = platform_spec.name if platform_spec else "xhs"
    max_t = platform_spec.max_title_len if platform_spec else MAX_TITLE_LEN
    max_c = platform_spec.max_content_len if platform_spec else MAX_CONTENT_UTF16
    rec_c = platform_spec.recommended_content_len if platform_spec else RECOMMENDED_CONTENT_UTF16
    max_img = platform_spec.max_images if platform_spec else MAX_IMAGES
    t_mode = platform_spec.title_count_mode if platform_spec else "xhs"
    allow_anim_webp = platform_spec.supports_animated_webp if platform_spec else True
    min_tags = platform_spec.min_tags if platform_spec else 4
    max_tags = platform_spec.max_tags if platform_spec else 8

    errors: list[str] = []
    warnings: list[str] = []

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

    if not images:
        errors.append("至少需要 1 张图片")
    elif len(images) > max_img:
        errors.append(f"[{p_name}] 图片数量超限：{len(images)}/{max_img}")

    if check_image_files:
        for img in images:
            if not os.path.isfile(img):
                errors.append(f"图片文件不存在：{img}")
                continue
            ext = Path(img).suffix.lower()
            if ext not in SUPPORTED_IMAGE_EXTS:
                errors.append(f"不支持的图片格式 '{ext}'：{img}")
            elif ext == ".webp" and not allow_anim_webp:
                warnings.append(
                    f"[{p_name}] 检测到 WEBP 文件 '{Path(img).name}'：该平台图文对动态 WEBP 兼容有限，发布器会自动转静图 PNG 或建议改用视频模式"
                )

    _scan_risk_words(f"{clean_title}\n{full_content}", warnings)
    return LintReport(
        title_len=t_len,
        content_utf16_len=c_len,
        image_count=len(images),
        platform=p_name,
        max_title_len=max_t,
        max_content_len=max_c,
        tags=effective_tags,
        errors=errors,
        warnings=warnings,
    )


def run_video_lint(
    title: str,
    content: str,
    video_path: str,
    cover_path: str = "",
    *,
    tags: Sequence[str] = (),
    check_files: bool = True,
    platform_spec: PlatformSpec | None = None,
) -> LintReport:
    """执行多平台视频笔记（MP4/MOV）预检（含热门话题标签规范检查）。"""
    p_name = platform_spec.name if platform_spec else "xhs"
    max_t = platform_spec.max_title_len if platform_spec else MAX_TITLE_LEN
    max_c = platform_spec.max_content_len if platform_spec else MAX_CONTENT_UTF16
    rec_c = platform_spec.recommended_content_len if platform_spec else RECOMMENDED_CONTENT_UTF16
    t_mode = platform_spec.title_count_mode if platform_spec else "xhs"
    min_tags = platform_spec.min_tags if platform_spec else 4
    max_tags = platform_spec.max_tags if platform_spec else 8

    errors: list[str] = []
    warnings: list[str] = []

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

    if not video_path:
        errors.append("视频文件路径不能为空")
    elif check_files:
        if not os.path.isfile(video_path):
            errors.append(f"视频文件不存在：{video_path}")
        elif Path(video_path).suffix.lower() not in SUPPORTED_VIDEO_EXTS:
            errors.append(f"不支持的视频格式：{video_path}")

    if cover_path and check_files:
        if not os.path.isfile(cover_path):
            errors.append(f"封面图片不存在：{cover_path}")
        elif Path(cover_path).suffix.lower() not in SUPPORTED_IMAGE_EXTS:
            errors.append(f"不支持的封面图片格式：{cover_path}")

    _scan_risk_words(f"{clean_title}\n{full_content}", warnings)
    return LintReport(
        title_len=t_len,
        content_utf16_len=c_len,
        image_count=1 if video_path else 0,
        platform=p_name,
        max_title_len=max_t,
        max_content_len=max_c,
        tags=effective_tags,
        errors=errors,
        warnings=warnings,
    )
