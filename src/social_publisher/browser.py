"""向后兼容层：保留旧版 browser.py 导出符号，内部统一委托至 platforms.xhs。"""

from __future__ import annotations

from social_publisher.platforms.base import ImagePublishTask as PublishRequest
from social_publisher.platforms.base import VideoPublishTask as PublishVideoRequest
from social_publisher.platforms.xhs import (
    DEFAULT_XHS_PROFILE_DIR as DEFAULT_PROFILE_DIR,
    PUBLISH_IMAGE_URL,
    PUBLISH_VIDEO_URL,
    XhsPublisher,
)

_DEFAULT_XHS = XhsPublisher()


def login_persistent(profile_dir: str = DEFAULT_PROFILE_DIR, cdp_url: str = "", timeout_sec: int = 180) -> int:
    return _DEFAULT_XHS.login(profile_dir=profile_dir, cdp_url=cdp_url, timeout_sec=timeout_sec)


def check_auth(profile_dir: str = DEFAULT_PROFILE_DIR, cdp_url: str = "") -> int:
    return _DEFAULT_XHS.check_auth(profile_dir=profile_dir, cdp_url=cdp_url)


def publish_note(req: PublishRequest) -> int:
    return _DEFAULT_XHS.publish_images(req)


def publish_video(req: PublishVideoRequest) -> int:
    return _DEFAULT_XHS.publish_video(req)
