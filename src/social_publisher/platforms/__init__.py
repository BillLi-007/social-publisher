"""多平台发布适配器注册表（插件化扩展点）。

未来接入 B站、微信视频号、快手、公众号等新平台时，只需新建平台模块继承 PlatformPublisher，
并在此调用 register_platform(NewPublisher()) 即可自动接入全部 CLI 与预检流程。
"""

from __future__ import annotations

from social_publisher.platforms.base import PlatformPublisher
from social_publisher.platforms.douyin import DouyinPublisher
from social_publisher.platforms.xhs import XhsPublisher

_REGISTRY: dict[str, PlatformPublisher] = {}


def register_platform(publisher: PlatformPublisher) -> None:
    """向全局平台表注册一个内容平台适配器。"""
    key = publisher.spec.name.strip().lower()
    if not key:
        raise ValueError("平台标识名不能为空")
    _REGISTRY[key] = publisher


def get_platform(name: str) -> PlatformPublisher:
    """按标识名获取已注册平台适配器（支持常用别名）。"""
    aliases = {
        "xiaohongshu": "xhs",
        "rednote": "xhs",
        "小红书": "xhs",
        "dy": "douyin",
        "抖音": "douyin",
    }
    key = aliases.get(name.strip().lower(), name.strip().lower())
    if key not in _REGISTRY:
        raise ValueError(f"未注册的平台 '{name}'，当前已接入：{list(_REGISTRY)}")
    return _REGISTRY[key]


def list_platforms() -> list[PlatformPublisher]:
    """返回所有已注册平台适配器列表。"""
    return list(_REGISTRY.values())


def resolve_platforms(raw: str) -> list[PlatformPublisher]:
    """解析 --platform 参数（支持单平台 'xhs'/'douyin'、逗号列表 'xhs,douyin' 或 'all'）。"""
    token = (raw or "xhs").strip().lower()
    if token == "all":
        return list_platforms()
    seen: set[str] = set()
    resolved: list[PlatformPublisher] = []
    for part in token.split(","):
        p_str = part.strip()
        if not p_str:
            continue
        pub = get_platform(p_str)
        if pub.spec.name not in seen:
            seen.add(pub.spec.name)
            resolved.append(pub)
    if not resolved:
        raise ValueError("未指定有效平台")
    return resolved


# 注册内置平台（新增平台只需在此追加一行）
register_platform(XhsPublisher())
register_platform(DouyinPublisher())
