# 新平台接入扩展指南（Platform Plugin Guide）

本工程通过 `PlatformPublisher` 抽象基类与 `platforms/__init__.py` 注册表解耦平台逻辑。接入任意新平台（如 **B站专栏/视频、微信视频号、快手、微信公众号、知乎**）只需 3 步，核心 CLI、预检与渲染管线全部自动生效。

## 第 1 步：新建平台适配器

在 `src/social_publisher/platforms/` 下新建 `<platform>.py`（如 `bilibili.py` / `channels.py`），继承 `PlatformPublisher` 并复用 `browser_common.py` 的公共能力：

```python
import os
from social_publisher.browser_common import close_browser_context, open_browser_context, save_screenshot
from social_publisher.platforms.base import (
    ImagePublishTask,
    PlatformPublisher,
    PlatformSpec,
    VideoPublishTask,
)

BILIBILI_SPEC = PlatformSpec(
    name="bilibili",
    display_name="B站",
    default_profile_dir=os.path.join(os.path.expanduser("~"), ".social-publisher", "bilibili-profile"),
    max_title_len=80,
    max_content_len=2000,
    recommended_content_len=1000,
    max_images=20,
    default_video_composition="XhsDeck916",
    supports_animated_webp=False,
    title_count_mode="chars",
)

class BilibiliPublisher(PlatformPublisher):
    @property
    def spec(self) -> PlatformSpec:
        return BILIBILI_SPEC

    def login(self, profile_dir: str = "", cdp_url: str = "", timeout_sec: int = 180) -> int: ...
    def check_auth(self, profile_dir: str = "", cdp_url: str = "") -> int: ...
    def publish_images(self, task: ImagePublishTask) -> int: ...
    def publish_video(self, task: VideoPublishTask) -> int: ...
```

## 第 2 步：在注册表中注册 1 行

打开 `src/social_publisher/platforms/__init__.py`，引入并注册：

```python
from social_publisher.platforms.bilibili import BilibiliPublisher
register_platform(BilibiliPublisher())
```

## 第 3 步：立即可用

无需改动 `cli.py`、`linter.py`、`renderer.py` 或 `audio_pipeline.py`，以下所有命令自动支持新平台：

```powershell
social-pub platforms
social-pub login --platform bilibili
social-pub lint --spec posts\demo.spec.json --platform bilibili
social-pub run posts\demo.spec.json --platform bilibili --action preview
social-pub run posts\demo.spec.json --platform all --action preview
```

## 平台适配器安全红线

1. 每个平台必须使用**独立 Chrome Profile 目录**（位于 `~/.social-publisher/<platform>-profile`），避免跨平台 Cookie 串号与风控联动。
2. 严禁自动输入密码或绕过滑块/短信验证码，遇到安全校验必须调用 `has_captcha_or_verify()` 暂停并返回 `manual_verify_required`（退出码 `4`）。
