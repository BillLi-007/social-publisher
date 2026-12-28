"""抖音创作者服务平台（creator.douyin.com）发布适配器。

核心能力：
1. 独立持久化 Chrome 目录 ~/.social-publisher/douyin-profile，与小红书彻底隔离防串 Cookie。
2. 同时支持抖音「发布图文」（最多 30 张，自动将不兼容的动态 WEBP 转为高质量静态 PNG 兜底）与
   「发布视频」（默认推荐 9:16 竖屏 MP4/MOV + 可选自定义封面）。
3. 严守风控与合规底线：绝不索要密码；遇滑块/拼图/短信二次校验自动暂停交人工完成。
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from PIL import Image

from social_publisher.browser_common import (
    acquire_target_page,
    close_browser_context,
    guard_direct_publish,
    has_captcha_or_verify,
    human_fill_input,
    human_pause,
    human_scroll_to_bottom,
    insert_multiline_text,
    open_browser_context,
    save_screenshot,
    set_file_input_safe,
    try_apply_ai_disclosure,
)
from social_publisher.compliance import record_publish_event
from social_publisher.linter import run_lint, run_video_lint
from social_publisher.platforms.base import (
    ImagePublishTask,
    PlatformPublisher,
    PlatformSpec,
    VideoPublishTask,
)
from social_publisher.topics import (
    DOUYIN_TOPIC_CONTAINERS,
    DOUYIN_TOPIC_ITEMS,
    resolve_effective_tags,
    type_tags_with_platform_hot_picker,
)

DOUYIN_HOME_URL = "https://creator.douyin.com/creator-micro/home"
DOUYIN_UPLOAD_VIDEO_URL = "https://creator.douyin.com/creator-micro/content/upload"
DOUYIN_UPLOAD_IMAGE_URL = "https://creator.douyin.com/creator-micro/content/upload?default-tab=3"
DEFAULT_DOUYIN_PROFILE_DIR = os.path.join(os.path.expanduser("~"), ".social-publisher", "douyin-profile")

# 抖音创作者服务平台网页端原生 AI 自主声明入口与选项文案
DOUYIN_AI_DISCLOSURE_ENTRIES: tuple[str, ...] = (
    "添加声明",
    "自主声明",
    "发文助手自主声明",
    "高级设置",
    "更多设置",
)
DOUYIN_AI_DISCLOSURE_OPTIONS: tuple[str, ...] = (
    "内容由AI生成",
    "包含AI合成内容",
    "由AI生成",
    "AI生成",
)

DOUYIN_SPEC = PlatformSpec(
    name="douyin",
    display_name="抖音",
    default_profile_dir=DEFAULT_DOUYIN_PROFILE_DIR,
    max_title_len=30,
    max_content_len=1000,
    recommended_content_len=800,
    max_images=30,
    default_video_composition="XhsDeck916",
    supports_animated_webp=False,
    title_count_mode="chars",
    min_tags=3,
    max_tags=5,
)


def _is_login_page(page: Any) -> bool:
    url = (page.url or "").lower()
    if "creator.douyin.com" not in url:
        return True
    if any(k in url for k in ("/login", "passport", "auth")):
        return True
    try:
        body = page.locator("body").inner_text(timeout=2000)
        # 抖音未登录落地页宣传文案本身可能包含“发布视频/作品管理”等字样，
        # 因此出现明确的登录面板组合时直接判定为未登录，避免误判。
        strong_login_combos = (
            ("扫码登录", "我是创作者"),
            ("扫码登录", "打开「抖音APP」"),
            ("验证码登录", "密码登录"),
            ("扫码登录", "获取验证码"),
        )
        if any(a in body and b in body for a, b in strong_login_combos):
            return True
        login_markers = ("扫码登录", "验证码登录", "我是创作者", "立即登录", "抖音扫码登录")
        logged_markers = ("发布视频", "发布图文", "作品管理", "数据总览", "高清发布")
        if any(m in body for m in login_markers) and not any(m in body for m in logged_markers):
            return True
    except Exception:
        return False
    return False


def _wait_until_logged_in(page: Any, timeout_sec: int) -> bool:
    print(f"[抖音等待登录] 请在外部 Chrome 窗口扫码登录抖音创作者服务平台（最长 {timeout_sec}s）...", flush=True)
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if not _is_login_page(page):
            time.sleep(3)
            return True
        time.sleep(2)
    return False


def _dismiss_douyin_popups(page: Any) -> None:
    """清理抖音后台偶发的新手引导或功能提示弹窗。"""
    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)
    except Exception:
        pass
    for label in ("我知道了", "知道了", "跳过", "暂不"):
        try:
            loc = page.get_by_text(label, exact=True)
            if loc.count() > 0 and loc.first.is_visible():
                loc.first.click(timeout=1500)
                page.wait_for_timeout(300)
        except Exception:
            continue


def _switch_upload_tab(page: Any, tab_label: str) -> None:
    """确保停留在「发布视频」或「发布图文」对应标签页。"""
    _dismiss_douyin_popups(page)
    for loc in (
        page.get_by_role("tab", name=tab_label),
        page.locator("div.tab-item, span, div", has_text=re.compile(rf"^{re.escape(tab_label)}$")),
        page.get_by_text(tab_label, exact=True),
    ):
        try:
            if loc.count() > 0 and loc.first.is_visible():
                loc.first.click(timeout=3000)
                page.wait_for_timeout(1200)
                return
        except Exception:
            continue


def _prepare_douyin_images(abs_images: list[str]) -> tuple[list[str], list[Path]]:
    """抖音图文若混入动态 WEBP，自动提取完整末帧（或高质量帧）转为 PNG，避免平台上传失败。"""
    ready: list[str] = []
    temp_files: list[Path] = []
    for img in abs_images:
        p = Path(img)
        if p.suffix.lower() == ".webp":
            with Image.open(p) as im:
                # 若是动态 WebP，优先取信息最完整的一帧（中间偏后帧）转 PNG
                if getattr(im, "n_frames", 1) > 1:
                    im.seek(max(0, im.n_frames // 2))
                rgb = im.convert("RGB")
                tmp = Path(tempfile.gettempdir()) / f"douyin_img_{p.stem}_{int(time.time() * 1000)}.png"
                rgb.save(tmp, format="PNG")
                ready.append(str(tmp))
                temp_files.append(tmp)
        else:
            ready.append(img)
    return ready, temp_files


def _wait_douyin_editor_ready(page: Any, timeout_sec: int, *, wait_upload_done: bool) -> None:
    """等待标题/描述编辑框出现，视频场景下同时等待上传完成。"""
    editor_selectors = (
        'input[placeholder*="填写作品标题"]',
        'input[placeholder*="作品标题"]',
        'input[placeholder*="添加标题"]',
        'div.zone-container[contenteditable="true"]',
        '[contenteditable="true"]',
    )
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        found = False
        for sel in editor_selectors:
            loc = page.locator(sel)
            if loc.count() > 0 and loc.first.is_visible():
                found = True
                break
        if found:
            if not wait_upload_done:
                page.wait_for_timeout(2000)
                return
            try:
                body = page.locator("body").inner_text(timeout=2000)
                # 抖音视频上传完成后通常显示「重新上传」且不再出现「上传中」
                if ("重新上传" in body or "上传成功" in body) and "上传中" not in body:
                    page.wait_for_timeout(1500)
                    return
            except Exception:
                pass
        time.sleep(1.5)
    if not found:
        raise RuntimeError("抖音素材上传后等待编辑表单超时，请检查浏览器窗口状态")


def _fill_douyin_title(page: Any, title: str) -> bool:
    """填入抖音作品标题（兼容不同版本 placeholder，找不到时返回 False 由正文承接）。"""
    for sel in (
        'input[placeholder*="填写作品标题"]',
        'input[placeholder*="作品标题"]',
        'input[placeholder*="添加标题"]',
        'input[placeholder*="标题"]',
    ):
        loc = page.locator(sel)
        if loc.count() > 0 and loc.first.is_visible():
            human_fill_input(page, loc.first, title)
            return True
    return False


def _fill_douyin_description(page: Any, title: str, content: str, tags: tuple[str, ...] = ()) -> list[str]:
    """填入抖音作品简介，并逐个触发抖音官方 `#` 热门话题联想列表按播放热度点选标签。"""
    editor = None
    for sel in (
        'div.zone-container[contenteditable="true"]',
        'div[data-placeholder*="作品简介"][contenteditable="true"]',
        'div[data-placeholder*="添加作品简介"][contenteditable="true"]',
        '[contenteditable="true"]',
    ):
        loc = page.locator(sel)
        if loc.count() > 0 and loc.first.is_visible():
            editor = loc.first
            break
    if editor is None:
        raise RuntimeError("抖音页面未找到作品简介/正文编辑器")

    body_only, target_tags = resolve_effective_tags(
        title,
        content,
        tags,
        max_tags=DOUYIN_SPEC.max_tags,
        auto_fallback=True,
    )
    insert_multiline_text(page, editor, body_only)
    applied = type_tags_with_platform_hot_picker(
        page,
        target_tags,
        max_tags=DOUYIN_SPEC.max_tags,
        container_selectors=DOUYIN_TOPIC_CONTAINERS,
        item_selectors=DOUYIN_TOPIC_ITEMS,
        ensure_leading_newline=bool(body_only),
    )
    page.wait_for_timeout(600)
    return applied


def _close_douyin_cover_modal(page: Any) -> None:
    """确保抖音封面编辑弹窗完全关闭，避免遮挡后续标题/简介输入。"""
    modal = page.locator(".dy-creator-content-modal-wrap, .dy-creator-content-portal")
    try:
        if modal.count() == 0 or not modal.first.is_visible():
            return
    except Exception:
        return

    for sel in (
        ".dy-creator-content-portal .semi-modal-close",
        ".dy-creator-content-portal button[aria-label='close']",
        ".dy-creator-content-portal button[aria-label='Close']",
        ".dy-creator-content-modal-wrap [class*='close']",
    ):
        try:
            btn = page.locator(sel)
            if btn.count() > 0 and btn.first.is_visible():
                btn.first.click(timeout=2000)
                page.wait_for_timeout(600)
                break
        except Exception:
            continue

    try:
        if modal.count() > 0 and modal.first.is_visible():
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
    except Exception:
        pass


def _upload_cover_in_modal(page: Any, modal_scope: Any, abs_cover: str) -> bool:
    """在抖音封面弹窗中通过原生文件选择器或 input[type=file] 注入封面图片。"""
    up_tab = modal_scope.get_by_text("上传封面")
    if up_tab.count() > 0 and up_tab.first.is_visible():
        try:
            with page.expect_file_chooser(timeout=2500) as fc_info:
                up_tab.first.click(timeout=2500)
            fc_info.value.set_files(abs_cover)
            return True
        except Exception:
            page.wait_for_timeout(800)

    for sel in (
        'input[type="file"][accept*="image"]',
        '.dy-creator-content-portal input[type="file"]',
    ):
        img_in = page.locator(sel)
        if img_in.count() > 0:
            img_in.last.set_input_files(abs_cover)
            return True
    return False


def _confirm_douyin_cover_modal(page: Any, modal_scope: Any) -> bool:
    """点击封面弹窗内确认按钮并等待弹窗关闭。"""
    for ok_txt in ("完成", "确定", "保存"):
        for loc in (
            modal_scope.get_by_role("button", name=ok_txt, exact=True),
            modal_scope.get_by_text(ok_txt, exact=True),
        ):
            try:
                if loc.count() > 0 and loc.first.is_visible():
                    loc.first.click(timeout=3000)
                    page.wait_for_timeout(1200)
                    if modal_scope.count() == 0 or not modal_scope.first.is_visible():
                        return True
            except Exception:
                continue
    return False


def _try_upload_douyin_cover(page: Any, abs_cover: str) -> bool:
    """尝试上传并应用抖音视频自定义封面；无论成败均保证关闭封面模态框不遮挡表单。"""
    if not abs_cover:
        return False
    opened = False
    try:
        for text in ("选择封面", "上传封面", "更换封面"):
            btn = page.get_by_text(text)
            if btn.count() > 0 and btn.first.is_visible():
                btn.first.click(timeout=3000)
                page.wait_for_timeout(1200)
                opened = True
                break
        if not opened:
            return False

        modal_scope = page.locator(".dy-creator-content-portal")
        scope = modal_scope.first if modal_scope.count() > 0 else page
        if not _upload_cover_in_modal(page, scope, abs_cover):
            return False

        page.wait_for_timeout(2500)
        return _confirm_douyin_cover_modal(page, scope)
    except Exception:
        return False
    finally:
        if opened:
            _close_douyin_cover_modal(page)


def _click_douyin_action(page: Any, action: str) -> str:
    """点击抖音底部「发布」或「暂存离开 / 存草稿」按钮。"""
    _dismiss_douyin_popups(page)
    human_scroll_to_bottom(page)

    if action == "draft":
        for label in ("暂存离开", "存草稿", "保存草稿"):
            for loc in (page.get_by_role("button", name=label), page.get_by_text(label, exact=True)):
                if loc.count() > 0 and loc.first.is_visible():
                    loc.first.click()
                    return f"dom:draft:{label}"
        raise RuntimeError("抖音页面未找到「存草稿 / 暂存离开」按钮")

    # 等待「发布」按钮从禁用态变为可点击态
    deadline = time.time() + 20
    while time.time() < deadline:
        for sel in (
            "button:has-text('发布')",
            "button:has-text('高清发布')",
            "div[role='button']:has-text('发布')",
        ):
            loc = page.locator(sel)
            for i in range(loc.count()):
                el = loc.nth(i)
                try:
                    if not el.is_visible():
                        continue
                    txt = (el.inner_text() or "").strip()
                    if txt not in ("发布", "高清发布", "发布作品"):
                        continue
                    disabled = el.is_disabled() or el.get_attribute("aria-disabled") == "true"
                    if not disabled:
                        el.scroll_into_view_if_needed()
                        el.click()
                        return f"dom:{sel}:{txt}"
                except Exception:
                    continue
        time.sleep(1)
    raise RuntimeError("抖音页面未找到可用的「发布」按钮（可能仍在上传或页面结构有变化）")


class DouyinPublisher(PlatformPublisher):
    """抖音创作者服务平台发布适配器（支持图文 + 视频）。"""

    @property
    def spec(self) -> PlatformSpec:
        return DOUYIN_SPEC

    def login(self, profile_dir: str = "", cdp_url: str = "", timeout_sec: int = 180) -> int:
        from playwright.sync_api import sync_playwright

        p_dir = self.resolve_profile_dir(profile_dir)
        with sync_playwright() as pw:
            browser, ctx, is_cdp = open_browser_context(pw, p_dir, cdp_url)
            try:
                page = acquire_target_page(ctx, is_cdp, "creator.douyin.com")
                page.goto(DOUYIN_HOME_URL, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(2500)
                if not _is_login_page(page):
                    print(f"LOGIN_OK[douyin]: 已处于登录态（profile={p_dir}）")
                    return 0
                if _wait_until_logged_in(page, timeout_sec):
                    print(f"LOGIN_OK[douyin]: 登录成功并已持久化保存至 {p_dir}")
                    return 0
                print("ERROR[douyin]: 登录等待超时", file=sys.stderr)
                return 2
            finally:
                close_browser_context(browser, ctx, is_cdp)

    def check_auth(self, profile_dir: str = "", cdp_url: str = "") -> int:
        from playwright.sync_api import sync_playwright

        p_dir = self.resolve_profile_dir(profile_dir)
        with sync_playwright() as pw:
            browser, ctx, is_cdp = open_browser_context(pw, p_dir, cdp_url)
            try:
                page = acquire_target_page(ctx, is_cdp, "creator.douyin.com")
                page.goto(DOUYIN_HOME_URL, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(2500)
                logged_in = not _is_login_page(page)
                print(json.dumps({"platform": "douyin", "logged_in": logged_in, "url": page.url, "profile_dir": p_dir}, ensure_ascii=False))
                return 0 if logged_in else 1
            finally:
                close_browser_context(browser, ctx, is_cdp)

    def _finish_submit(
        self,
        page: Any,
        action: str,
        screenshot_path: str,
        extra: dict[str, Any],
        *,
        title: str = "",
        mode: str = "image",
        ai_disclosure: str = "",
        ai_disclosure_status: str = "skipped",
    ) -> int:
        payload_meta = {
            "ai_disclosure": ai_disclosure or "none",
            "ai_disclosure_status": ai_disclosure_status,
            **extra,
        }

        # 强合规兜底：要求 AI 声明但未能自动勾选成功时，阻止直发并交由人工核对勾选
        if action == "publish" and ai_disclosure in ("ai_assisted", "ai_generated") and ai_disclosure_status == "not_found":
            _dismiss_douyin_popups(page)
            shot = save_screenshot(page, screenshot_path)
            print(
                json.dumps(
                    {
                        "platform": "douyin",
                        "status": "ai_disclosure_manual_required",
                        "url": page.url,
                        "screenshot": shot,
                        "tip": "已要求声明 AI 生成内容，但未自动定位到抖音官方声明控件，已阻止直接发布；请在浏览器中手动勾选「自主声明 → 内容由AI生成」后再发布。",
                        **payload_meta,
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
            if sys.stdin.isatty():
                input("请在浏览器手动完成 AI 声明勾选与发布后，按 Enter 键关闭窗口...")
            return 7

        if action == "draft":
            hit = _click_douyin_action(page, "draft")
            human_pause(page, 1800, 2400)
            shot = save_screenshot(page, screenshot_path)
            record_publish_event(
                platform="douyin",
                action="draft",
                mode=mode,
                title=title,
                ai_disclosure=ai_disclosure,
                ai_disclosure_status=ai_disclosure_status,
            )
            print(json.dumps({"platform": "douyin", "status": "draft_saved", "click_via": hit, "url": page.url, "screenshot": shot, **payload_meta}, ensure_ascii=False))
            return 0

        if action == "publish":
            hit = _click_douyin_action(page, "publish")
            human_pause(page, 3000, 4200)
            verify_triggered = has_captcha_or_verify(page, ("接收短信验证码", "安全验证"))
            if verify_triggered:
                shot = save_screenshot(page, screenshot_path)
                print(
                    json.dumps(
                        {
                            "platform": "douyin",
                            "status": "waiting_manual_verify",
                            "click_via": hit,
                            "screenshot": shot,
                            "tip": "抖音触发了短信验证码/原设备扫码二次校验，请在外部 Chrome 窗口完成验证（最长等待 240s）...",
                            **payload_meta,
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )

            wait_sec = 240 if verify_triggered else 30
            deadline = time.time() + wait_sec
            success = False
            while time.time() < deadline:
                cur_url = (page.url or "").lower()
                try:
                    body = page.locator("body").inner_text(timeout=2000)
                except Exception:
                    body = ""
                if (
                    "content/manage" in cur_url
                    or "发布成功" in body
                    or ("作品管理" in body and "upload" not in cur_url)
                ):
                    success = True
                    break
                time.sleep(1.5)

            shot = save_screenshot(page, screenshot_path)
            if not success and has_captcha_or_verify(page, ("接收短信验证码", "安全验证")):
                print(json.dumps({"platform": "douyin", "status": "manual_verify_required", "click_via": hit, "screenshot": shot, **payload_meta}, ensure_ascii=False))
                return 4
            if success:
                record_publish_event(
                    platform="douyin",
                    action="publish",
                    mode=mode,
                    title=title,
                    ai_disclosure=ai_disclosure,
                    ai_disclosure_status=ai_disclosure_status,
                )
            print(
                json.dumps(
                    {
                        "platform": "douyin",
                        "status": "published" if success else "submitted_unconfirmed",
                        "click_via": hit,
                        "url": page.url,
                        "screenshot": shot,
                        **payload_meta,
                    },
                    ensure_ascii=False,
                )
            )
            return 0 if success else 5

        _dismiss_douyin_popups(page)
        shot = save_screenshot(page, screenshot_path)
        print(
            json.dumps(
                {
                    "platform": "douyin",
                    "status": "preview_ready",
                    "url": page.url,
                    "screenshot": shot,
                    "tip": "抖音内容已填好并停留在发布页，请核对内容与官方 AI 声明后手动点击发布。",
                    **payload_meta,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        if sys.stdin.isatty():
            input("按 Enter 键关闭抖音浏览器窗口...")
        return 0

    def publish_images(self, task: ImagePublishTask) -> int:
        gate_err = guard_direct_publish("douyin", task.action, task.allow_direct_publish)
        if gate_err:
            print(gate_err, file=sys.stderr)
            return 6

        abs_images = [os.path.abspath(p) for p in task.images]
        if not task.skip_lint:
            report = run_lint(
                task.title,
                task.content,
                abs_images,
                tags=task.tags,
                platform_spec=self.spec,
                extra_texts=task.extra_texts,
                ai_disclosure=task.ai_disclosure,
            )
            if not report.ok or (task.strict_lint and report.warnings):
                print(json.dumps(report.to_dict(task.strict_lint), ensure_ascii=False, indent=2), file=sys.stderr)
                return 1

        ready_images, temp_files = _prepare_douyin_images(abs_images)
        from playwright.sync_api import sync_playwright

        p_dir = self.resolve_profile_dir(task.profile_dir)
        try:
            with sync_playwright() as pw:
                browser, ctx, is_cdp = open_browser_context(pw, p_dir, task.cdp_url)
                try:
                    page = acquire_target_page(ctx, is_cdp, "creator.douyin.com")
                    if "/content/upload" not in (page.url or ""):
                        page.goto(DOUYIN_UPLOAD_IMAGE_URL, wait_until="domcontentloaded", timeout=30000)
                    human_pause(page, 1800, 2600)
                    if _is_login_page(page):
                        if not _wait_until_logged_in(page, task.login_timeout):
                            print("ERROR[douyin]: 未完成登录，已中止发布。", file=sys.stderr)
                            return 2
                        if "/content/upload" not in (page.url or ""):
                            page.goto(DOUYIN_UPLOAD_IMAGE_URL, wait_until="domcontentloaded", timeout=30000)
                            human_pause(page, 2100, 3000)

                    _switch_upload_tab(page, "发布图文")
                    try:
                        page.wait_for_selector('input[type="file"]', state="attached", timeout=15000)
                    except Exception:
                        pass
                    uploaded = False
                    for sel in ('input[type="file"][accept*="image"]', 'input[type="file"]'):
                        loc = page.locator(sel)
                        if loc.count() > 0:
                            loc.first.set_input_files(ready_images)
                            uploaded = True
                            break
                    if not uploaded:
                        raise RuntimeError("抖音未找到图文上传控件 input[type=file]")

                    _wait_douyin_editor_ready(page, 60, wait_upload_done=False)
                    has_title_field = _fill_douyin_title(page, task.title.strip())
                    body_text = task.content.strip() if has_title_field else f"{task.title.strip()}\n\n{task.content.strip()}"
                    applied_tags = _fill_douyin_description(page, task.title.strip(), body_text, task.tags)
                    ai_status = try_apply_ai_disclosure(
                        page,
                        ai_disclosure=task.ai_disclosure,
                        entry_labels=DOUYIN_AI_DISCLOSURE_ENTRIES,
                        option_labels=DOUYIN_AI_DISCLOSURE_OPTIONS,
                    )
                    return self._finish_submit(
                        page,
                        task.action,
                        task.screenshot_path,
                        {"mode": "image", "converted_webp": len(temp_files), "applied_tags": applied_tags},
                        title=task.title.strip(),
                        mode="image",
                        ai_disclosure=task.ai_disclosure,
                        ai_disclosure_status=ai_status,
                    )
                finally:
                    close_browser_context(browser, ctx, is_cdp)
        finally:
            for tf in temp_files:
                tf.unlink(missing_ok=True)

    def publish_video(self, task: VideoPublishTask) -> int:
        gate_err = guard_direct_publish("douyin", task.action, task.allow_direct_publish)
        if gate_err:
            print(gate_err, file=sys.stderr)
            return 6

        abs_video = os.path.abspath(task.video_path)
        abs_cover = os.path.abspath(task.cover_path) if task.cover_path else ""
        if not task.skip_lint:
            report = run_video_lint(
                task.title,
                task.content,
                abs_video,
                abs_cover,
                tags=task.tags,
                platform_spec=self.spec,
                extra_texts=task.extra_texts,
                ai_disclosure=task.ai_disclosure,
            )
            if not report.ok or (task.strict_lint and report.warnings):
                print(json.dumps(report.to_dict(task.strict_lint), ensure_ascii=False, indent=2), file=sys.stderr)
                return 1

        from playwright.sync_api import sync_playwright

        p_dir = self.resolve_profile_dir(task.profile_dir)
        with sync_playwright() as pw:
            browser, ctx, is_cdp = open_browser_context(pw, p_dir, task.cdp_url)
            try:
                page = acquire_target_page(ctx, is_cdp, "creator.douyin.com")
                if "/content/upload" not in (page.url or ""):
                    page.goto(DOUYIN_UPLOAD_VIDEO_URL, wait_until="domcontentloaded", timeout=30000)
                human_pause(page, 1800, 2600)
                if _is_login_page(page):
                    if not _wait_until_logged_in(page, task.login_timeout):
                        print("ERROR[douyin]: 未完成登录，已中止发布。", file=sys.stderr)
                        return 2
                    if "/content/upload" not in (page.url or ""):
                        page.goto(DOUYIN_UPLOAD_VIDEO_URL, wait_until="domcontentloaded", timeout=30000)
                        human_pause(page, 2100, 3000)

                _switch_upload_tab(page, "发布视频")
                try:
                    page.wait_for_selector('input[type="file"]', state="attached", timeout=15000)
                except Exception:
                    pass
                uploaded = False
                for sel in ('input[type="file"][accept*="video"]', 'input[type="file"]'):
                    loc = page.locator(sel)
                    if loc.count() > 0:
                        set_file_input_safe(page, loc.first, abs_video, is_cdp)
                        uploaded = True
                        break
                if not uploaded:
                    raise RuntimeError("抖音未找到视频上传控件 input[type=file]")

                _wait_douyin_editor_ready(page, task.upload_timeout, wait_upload_done=True)
                cover_applied = _try_upload_douyin_cover(page, abs_cover)
                has_title_field = _fill_douyin_title(page, task.title.strip())
                body_text = task.content.strip() if has_title_field else f"{task.title.strip()}\n\n{task.content.strip()}"
                applied_tags = _fill_douyin_description(page, task.title.strip(), body_text, task.tags)
                ai_status = try_apply_ai_disclosure(
                    page,
                    ai_disclosure=task.ai_disclosure,
                    entry_labels=DOUYIN_AI_DISCLOSURE_ENTRIES,
                    option_labels=DOUYIN_AI_DISCLOSURE_OPTIONS,
                )
                return self._finish_submit(
                    page,
                    task.action,
                    task.screenshot_path,
                    {"mode": "video", "cover_applied": cover_applied, "applied_tags": applied_tags},
                    title=task.title.strip(),
                    mode="video",
                    ai_disclosure=task.ai_disclosure,
                    ai_disclosure_status=ai_status,
                )
            finally:
                close_browser_context(browser, ctx, is_cdp)
