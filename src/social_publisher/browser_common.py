"""多平台共享的外部持久化 Chrome 基础设施（严格 DRY，所有平台适配器共用）。"""

from __future__ import annotations

import os
import time
from typing import Any

FALLBACK_CHROME_PATHS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
)

CAPTCHA_KEYWORDS = (
    "请完成安全验证",
    "拖动滑块",
    "点选",
    "人机验证",
    "短信验证",
    "身份验证",
    "验证一下",
    "滑块验证",
    "完成拼图",
)


def find_chrome_executable() -> str:
    """查找本机真实 Google Chrome 路径。"""
    for path in FALLBACK_CHROME_PATHS:
        if path and os.path.isfile(path):
            return path
    return ""


def open_browser_context(pw: Any, profile_dir: str, cdp_url: str = "") -> tuple[Any, Any, bool]:
    """启动独立持久化真实 Chrome，或通过 CDP 接管已开启调试端口的外部浏览器。"""
    if cdp_url:
        browser = pw.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        return browser, context, True

    os.makedirs(profile_dir, exist_ok=True)
    launch_args = [
        "--disable-blink-features=AutomationControlled",
        "--start-maximized",
    ]
    try:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            channel="chrome",
            headless=False,
            no_viewport=True,
            args=launch_args,
        )
        return None, ctx, False
    except Exception:
        chrome_bin = find_chrome_executable()
        if chrome_bin:
            ctx = pw.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                executable_path=chrome_bin,
                headless=False,
                no_viewport=True,
                args=launch_args,
            )
            return None, ctx, False
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            channel="msedge",
            headless=False,
            no_viewport=True,
            args=launch_args,
        )
        return None, ctx, False


def close_browser_context(browser: Any, ctx: Any, is_cdp: bool) -> None:
    """安全释放上下文或 CDP 连接。"""
    if not is_cdp:
        ctx.close()
    elif browser is not None:
        browser.close()


def has_captcha_or_verify(page: Any, extra_keywords: tuple[str, ...] = ()) -> bool:
    """检测页面是否触发滑块/图形/短信安全校验（严禁自动绕过）。"""
    try:
        text = page.locator("body").inner_text(timeout=1500)
        return any(kw in text for kw in (*CAPTCHA_KEYWORDS, *extra_keywords))
    except Exception:
        return False


def save_screenshot(page: Any, path: str) -> str:
    """保存页面截图并返回绝对路径。"""
    if not path:
        return ""
    out_dir = os.path.dirname(os.path.abspath(path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    page.screenshot(path=path, full_page=False)
    return os.path.abspath(path)


def insert_multiline_text(page: Any, editor: Any, content: str) -> None:
    """向富文本编辑器注入多行正文（保留换行与 Emoji）。"""
    editor.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.wait_for_timeout(200)

    lines = content.replace("\r\n", "\n").split("\n")
    for idx, line in enumerate(lines):
        if line:
            page.keyboard.insert_text(line)
        if idx < len(lines) - 1:
            page.keyboard.press("Enter")
    page.wait_for_timeout(800)


def wait_until_condition(check_fn: Any, timeout_sec: int, interval_sec: float = 1.5) -> bool:
    """通用轮询等待工具函数。"""
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if check_fn():
            return True
        time.sleep(interval_sec)
    return False
