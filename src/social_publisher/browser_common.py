"""多平台共享的外部持久化 Chrome 基础设施（严格 DRY，所有平台适配器共用）。

包含：
- 真实本机 Chrome 持久化上下文与 CDP 接管；
- 合规人机协同门禁（默认拦截无人值守直发，推荐草稿/预览终审）；
- 平台原生「包含 AI 合成内容」自主声明控件勾选器；
- 自然化草稿预填交互（平滑滚动、温和分段输入、轨迹趋近点击），仅用于合规填表提效，绝不绕过任何安全验证。
"""

from __future__ import annotations

import os
import random
import time
import urllib.request
from typing import Any, Sequence

DEFAULT_WORK_CDP_URL = "http://127.0.0.1:9223"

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


def _probe_cdp_endpoint(cdp_url: str, timeout: float = 0.6) -> bool:
    """快速探测本地 CDP 调试端口是否已启动并可直连。"""
    base = cdp_url.rstrip("/")
    if not base.startswith(("http://", "https://")):
        return False
    try:
        with urllib.request.urlopen(f"{base}/json/version", timeout=timeout) as resp:
            return getattr(resp, "status", 0) == 200
    except Exception:
        return False


def open_browser_context(pw: Any, profile_dir: str, cdp_url: str = "") -> tuple[Any, Any, bool]:
    """启动独立持久化真实 Chrome，或通过 CDP 接管已开启调试端口的外部浏览器。

    优先级：显式 cdp_url > 环境变量 SOCIAL_PUB_CDP_URL > 本机已运行的专属工作 Chrome(9223) > 独立持久化 Profile。
    """
    effective_cdp = (cdp_url or "").strip() or os.environ.get("SOCIAL_PUB_CDP_URL", "").strip()
    if not effective_cdp and _probe_cdp_endpoint(DEFAULT_WORK_CDP_URL):
        effective_cdp = DEFAULT_WORK_CDP_URL

    if effective_cdp:
        browser = pw.chromium.connect_over_cdp(effective_cdp, timeout=120000)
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


def acquire_target_page(ctx: Any, is_cdp: bool, target_host: str = "") -> Any:
    """选择目标标签页：CDP 接管日常 Chrome 时优先复用已打开的目标站标签页或新开标签页，严禁覆盖用户其它标签页。"""
    pages = list(ctx.pages)
    if is_cdp:
        if target_host:
            for existing in pages:
                if target_host in (existing.url or ""):
                    try:
                        existing.bring_to_front()
                    except Exception:
                        pass
                    return existing
        return ctx.new_page()
    return pages[0] if pages else ctx.new_page()


def set_file_input_safe(page: Any, locator: Any, files: str | Sequence[str], is_cdp: bool) -> None:
    """向文件上传控件注入本地文件；CDP 接管本机浏览器且文件超过 45MB 时改走原生 DOM.setFileInputFiles，突破 Playwright 50MB 上限。"""
    file_list = [os.path.abspath(files)] if isinstance(files, str) else [os.path.abspath(p) for p in files]
    total_bytes = sum(os.path.getsize(p) for p in file_list if os.path.isfile(p))
    if not is_cdp or total_bytes < 45 * 1024 * 1024:
        locator.set_input_files(file_list if len(file_list) > 1 else file_list[0])
        return

    marker = f"sp-upload-{random.randint(100000, 999999)}"
    locator.evaluate("(el, tag) => el.setAttribute('data-sp-upload', tag)", marker)
    cdp = page.context.new_cdp_session(page)
    try:
        cdp.send("DOM.enable")
        doc = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
        root_id = doc["root"]["nodeId"]
        queried = cdp.send("DOM.querySelector", {"nodeId": root_id, "selector": f'[data-sp-upload="{marker}"]'})
        node_id = queried.get("nodeId", 0)
        if not node_id:
            raise RuntimeError("CDP 未定位到目标文件上传控件 input[type=file]")
        cdp.send("DOM.setFileInputFiles", {"nodeId": node_id, "files": file_list})
    finally:
        try:
            locator.evaluate("(el) => el.removeAttribute('data-sp-upload')")
        except Exception:
            pass
        try:
            cdp.detach()
        except Exception:
            pass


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


def human_pause(page: Any, min_ms: int, max_ms: int) -> None:
    """在指定毫秒区间内执行随机停顿，避免机械化固定毫秒间隔。"""
    low = max(10, int(min_ms))
    high = max(low, int(max_ms))
    page.wait_for_timeout(random.randint(low, high))


def _insert_text_in_chunks(page: Any, text: str, *, min_chunk: int = 12, max_chunk: int = 24) -> None:
    """分段温和写入中文/Emoji 文本（避免 0ms 瞬时全量灌入导致前端状态未同步或机器特征过强）。"""
    idx = 0
    total = len(text)
    while idx < total:
        step = random.randint(min_chunk, max_chunk)
        piece = text[idx : idx + step]
        page.keyboard.insert_text(piece)
        idx += step
        if idx < total:
            human_pause(page, 25, 65)


def human_fill_input(page: Any, locator: Any, text: str) -> None:
    """温和填写单行输入框（如标题框），替代 0ms 瞬填 fill()。"""
    locator.scroll_into_view_if_needed()
    locator.click()
    human_pause(page, 120, 240)
    page.keyboard.press("Control+A")
    human_pause(page, 50, 110)
    page.keyboard.press("Backspace")
    human_pause(page, 120, 220)
    _insert_text_in_chunks(page, text, min_chunk=6, max_chunk=14)
    human_pause(page, 280, 520)


def insert_multiline_text(page: Any, editor: Any, content: str) -> None:
    """向富文本编辑器温和注入多行正文（保留换行与 Emoji），并校验防前端刷新吞字。"""
    normalized = content.replace("\r\n", "\n")
    expected_non_ws = len("".join(normalized.split()))

    for attempt in range(3):
        editor.scroll_into_view_if_needed()
        editor.click()
        human_pause(page, 180, 320)
        page.keyboard.press("Control+A")
        page.keyboard.press("Backspace")
        human_pause(page, 200, 340)

        lines = normalized.split("\n")
        for idx, line in enumerate(lines):
            if line:
                _insert_text_in_chunks(page, line, min_chunk=14, max_chunk=28)
            if idx < len(lines) - 1:
                page.keyboard.press("Enter")
                human_pause(page, 55, 130)
        human_pause(page, 600, 950)

        try:
            actual_text = editor.inner_text() or ""
            actual_non_ws = len("".join(actual_text.split()))
            if expected_non_ws == 0 or actual_non_ws >= int(expected_non_ws * 0.9):
                return
        except Exception:
            return
        if attempt < 2:
            human_pause(page, 1200, 1800)


def human_click_point(page: Any, cx: float, cy: float, *, jitter_px: float = 2.5) -> tuple[float, float]:
    """先平滑移动光标至目标附近（附微小自然偏移）再点击，替代零轨迹瞬移点击。"""
    tx = round(cx + random.uniform(-jitter_px, jitter_px), 1)
    ty = round(cy + random.uniform(-jitter_px, jitter_px), 1)
    steps = random.randint(6, 11)
    page.mouse.move(tx, ty, steps=steps)
    human_pause(page, 70, 160)
    page.mouse.click(tx, ty)
    return tx, ty


def human_scroll_to_bottom(page: Any) -> None:
    """分步平滑滚动至页面底部，让表单底部设置区与提交按钮自然进入视口。"""
    steps = random.randint(3, 5)
    for _ in range(steps):
        page.evaluate("window.scrollBy({ top: Math.round(window.innerHeight * 0.65), behavior: 'smooth' })")
        human_pause(page, 180, 340)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    human_pause(page, 350, 620)


def guard_direct_publish(platform_name: str, action: str, allow_direct_publish: bool) -> str | None:
    """平台合规硬门禁：全面禁止程序自动点击发布，仅允许上传、内容创建、预览与暂存草稿，发布必须由人工完成。"""
    _ = allow_direct_publish
    if action != "publish":
        return None
    return (
        f"ERROR[{platform_name}]: 工程合规硬约束已全面禁止程序自动发布（--action publish）。"
        "当前仅允许执行内容上传、表单创建、预填预览（--action preview）与暂存草稿（--action draft）；"
        "最终点击「发布」必须由人工在「自媒体工作 Chrome」中核对后手动完成。"
    )


def _try_toggle_visible_disclosure_option(
    page: Any,
    option_labels: Sequence[str],
    confirm_labels: Sequence[str],
) -> str | None:
    """尝试在当前可见 DOM 中定位并勾选平台官方 AI 合成声明选项。"""
    script = """([labels]) => {
        const isVisible = (el) => {
            if (!el) return false;
            const st = window.getComputedStyle(el);
            if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') < 0.1) return false;
            const r = el.getBoundingClientRect();
            return r.width >= 10 && r.height >= 10;
        };
        const isChecked = (el) => {
            if (!el) return false;
            if (el.getAttribute && el.getAttribute('aria-checked') === 'true') return true;
            const input = el.matches && el.matches('input[type="checkbox"],input[type="radio"]')
                ? el
                : (el.querySelector && el.querySelector('input[type="checkbox"],input[type="radio"]'));
            if (input && input.checked) return true;
            const cls = (el.className || '').toString().toLowerCase();
            return cls.includes('checked') || cls.includes('is-active') || cls.includes('selected');
        };

        const candidates = document.querySelectorAll(
            'label, [role="checkbox"], [role="option"], [role="menuitem"], li, div, span, button'
        );
        for (const targetLabel of labels) {
            for (const el of candidates) {
                if (!isVisible(el)) continue;
                const txt = (el.innerText || el.textContent || '').replace(/\\s+/g, '');
                if (!txt || txt.length > 36 || !txt.includes(targetLabel)) continue;
                // 优先取最内层或直接承载 checkbox 的节点，避免点到大容器
                const container = el.closest('label, [role="checkbox"], [role="option"], li') || el;
                if (!isVisible(container)) continue;
                if (isChecked(container) || isChecked(el)) {
                    return { state: 'already_checked', label: targetLabel };
                }
                const box = container.getBoundingClientRect();
                return {
                    state: 'click',
                    label: targetLabel,
                    cx: box.x + Math.min(box.width * 0.25, 24),
                    cy: box.y + box.height / 2,
                };
            }
        }
        return null;
    }"""
    try:
        hit = page.evaluate(script, [list(option_labels)])
    except Exception:
        return None

    if not isinstance(hit, dict):
        return None
    if hit.get("state") == "already_checked":
        return "already_checked"
    if hit.get("state") == "click":
        human_click_point(page, float(hit["cx"]), float(hit["cy"]), jitter_px=2.0)
        human_pause(page, 350, 620)
        # 若平台声明位于二级弹窗内，自动点击弹窗确认按钮落盘
        for ok_txt in confirm_labels:
            try:
                ok_btn = page.get_by_role("button", name=ok_txt)
                if ok_btn.count() > 0 and ok_btn.first.is_visible():
                    ok_btn.first.click(timeout=1500)
                    human_pause(page, 300, 500)
                    break
            except Exception:
                continue
        return "checked"
    return None


def try_apply_ai_disclosure(
    page: Any,
    *,
    ai_disclosure: str,
    entry_labels: Sequence[str],
    option_labels: Sequence[str],
    confirm_labels: Sequence[str] = ("确定", "确认", "完成", "保存"),
) -> str:
    """按平台 UI 路径自动勾选「包含 AI 合成内容 / 内容由 AI 生成」官方自主声明。

    返回状态枚举：
    - "skipped"         : 当前未要求声明（ai_disclosure 为空或 none）
    - "checked"         : 本次已定位并成功勾选平台官方 AI 声明
    - "already_checked" : 页面已处于勾选状态
    - "not_found"       : 平台改版或页面折叠未能定位控件（上层在 publish 模式下应阻断直发并交人工处理）
    """
    if ai_disclosure not in ("ai_assisted", "ai_generated"):
        return "skipped"

    human_scroll_to_bottom(page)

    # 先直接检查声明勾选项是否已直接展开在发布页中
    direct = _try_toggle_visible_disclosure_option(page, option_labels, confirm_labels)
    if direct:
        return direct

    # 若折叠在「内容类型声明 / 自主声明 / 高级设置」中，依次尝试展开后再勾选
    for entry in entry_labels:
        try:
            loc = page.get_by_text(entry, exact=False)
            for idx in range(min(loc.count(), 4)):
                el = loc.nth(idx)
                if not el.is_visible():
                    continue
                txt = (el.inner_text() or "").strip()
                if len(txt) > 24:
                    continue
                el.scroll_into_view_if_needed()
                human_pause(page, 180, 320)
                el.click(timeout=2000)
                human_pause(page, 450, 750)
                after = _try_toggle_visible_disclosure_option(page, option_labels, confirm_labels)
                if after:
                    return after
        except Exception:
            continue

    return "not_found"


def wait_until_condition(check_fn: Any, timeout_sec: int, interval_sec: float = 1.5) -> bool:
    """通用轮询等待工具函数。"""
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if check_fn():
            return True
        time.sleep(interval_sec)
    return False
