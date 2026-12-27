"""多平台发布适配器抽象契约与统一任务 DTO。

新增任意平台（如 B站、微信视频号、快手、公众号等）只需：
1. 在 platforms/ 下新建模块并继承 PlatformPublisher；
2. 实现 spec() / login() / check_auth() / publish_images() / publish_video()；
3. 在 platforms/__init__.py 中注册，CLI 与预检引擎自动全部生效。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class PlatformSpec:
    """平台能力与约束元数据（用于自动预检、画幅选择与 CLI 展示）。"""

    name: str                        # 唯一平台标识，如 xhs / douyin
    display_name: str                # 中文显示名，如 小红书 / 抖音
    default_profile_dir: str         # 独立持久化 Chrome 目录（防多平台串 Cookie）
    max_title_len: int               # 标题最大字数
    max_content_len: int             # 正文最大长度
    recommended_content_len: int     # 正文安全推荐长度
    max_images: int                  # 图文最多图片张数
    default_video_composition: str   # 默认 Remotion 视频画幅（XhsDeck34 / XhsDeck916）
    supports_animated_webp: bool     # 图文通道是否原生支持动态 WEBP
    supports_images: bool = True
    supports_video: bool = True
    title_count_mode: str = "xhs"    # xhs(半角0.5全角1) | chars(按字符计数)
    min_tags: int = 3                # 推荐最少热门话题数
    max_tags: int = 8                # 推荐最多热门话题数（发布器按上限截断防堆砌）
    max_image_bytes: int = 20 * 1024 * 1024
    max_video_bytes: int = 4 * 1024 * 1024 * 1024
    max_video_duration_sec: float = 900.0
    cooldown_minutes: int = 60       # 同平台直发建议冷却间隔（防高频自动化风控）
    daily_publish_limit: int = 5     # 单日直发建议上限


@dataclass(frozen=True)
class ImagePublishTask:
    """跨平台统一的图文发布任务对象。"""

    title: str
    content: str
    images: list[str]
    tags: tuple[str, ...] = ()
    profile_dir: str = ""
    cdp_url: str = ""
    action: str = "preview"  # preview | draft | publish
    login_timeout: int = 180
    screenshot_path: str = ""
    strict_lint: bool = False
    skip_lint: bool = False
    ai_disclosure: str = ""          # "" | "none" | "ai_assisted" | "ai_generated"
    allow_direct_publish: bool = False  # 必须显式确认才放行 publish 直发，默认防无人值守托管风控
    extra_texts: tuple[tuple[str, str], ...] = ()  # 图卡文案等扩展扫描源


@dataclass(frozen=True)
class VideoPublishTask:
    """跨平台统一的视频发布任务对象。"""

    title: str
    content: str
    video_path: str
    cover_path: str = ""
    tags: tuple[str, ...] = ()
    profile_dir: str = ""
    cdp_url: str = ""
    action: str = "preview"  # preview | draft | publish
    login_timeout: int = 180
    upload_timeout: int = 180
    screenshot_path: str = ""
    strict_lint: bool = False
    skip_lint: bool = False
    ai_disclosure: str = ""          # "" | "none" | "ai_assisted" | "ai_generated"
    allow_direct_publish: bool = False  # 必须显式确认才放行 publish 直发，默认防无人值守托管风控
    extra_texts: tuple[tuple[str, str], ...] = ()  # 分镜字幕与口播旁白等扩展扫描源


class PlatformPublisher(ABC):
    """内容平台发布适配器抽象基类。"""

    @property
    @abstractmethod
    def spec(self) -> PlatformSpec:
        """返回平台规格与元数据。"""

    def resolve_profile_dir(self, override: str = "") -> str:
        return override.strip() or self.spec.default_profile_dir

    @abstractmethod
    def login(self, profile_dir: str = "", cdp_url: str = "", timeout_sec: int = 180) -> int:
        """打开外部 Chrome 供用户扫码登录并持久化保存会话。"""

    @abstractmethod
    def check_auth(self, profile_dir: str = "", cdp_url: str = "") -> int:
        """检测该平台持久化登录态是否有效（0=已登录，1=未登录）。"""

    @abstractmethod
    def publish_images(self, task: ImagePublishTask) -> int:
        """执行图文上传、填表与预览/存草稿/发布。"""

    @abstractmethod
    def publish_video(self, task: VideoPublishTask) -> int:
        """执行视频上传、封面设置、填表与预览/存草稿/发布。"""
