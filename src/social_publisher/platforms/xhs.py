"""小红书创作者服务平台发布适配器（支持图文 + 视频 + 封闭组件 <xhs-publish-btn> 兼容）。"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from typing import Any

from social_publisher.browser_common import (
    acquire_target_page,
    close_browser_context,
    guard_direct_publish,
    has_captcha_or_verify,
    human_click_point,
    human_fill_input,
    human_pause,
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
    XHS_TOPIC_CONTAINERS,
    XHS_TOPIC_ITEMS,
    resolve_effective_tags,
    type_tags_with_platform_hot_picker,
)

PUBLISH_IMAGE_URL = "https://creator.xiaohongshu.com/publish/publish?from=menu&target=image"
PUBLISH_VIDEO_URL = "https://creator.xiaohongshu.com/publish/publish?from=menu&target=video"
DEFAULT_XHS_PROFILE_DIR = os.path.join(os.path.expanduser("~"), ".social-publisher", "xhs-profile")

# 小红书网页端原生 AI 合成内容自主声明入口与选项文案（兼容不同版本前端）
XHS_AI_DISCLOSURE_ENTRIES: tuple[str, ...] = (
    "内容类型声明",
    "添加内容类型声明",
    "内容声明",
    "高级设置",
    "更多设置",
)
XHS_AI_DISCLOSURE_OPTIONS: tuple[str, ...] = (
    "笔记含AI合成内容",
    "包含AI合成内容",
    "AI合成内容",
    "AI合成",
    "AI生成",
)

XHS_SPEC = PlatformSpec(
    name="xhs",
    display_name="小红书",
    default_profile_dir=DEFAULT_XHS_PROFILE_DIR,
    max_title_len=20,
    max_content_len=1000,
    recommended_content_len=920,
    max_images=18,
    default_video_composition="XhsDeck34",
    supports_animated_webp=True,
    title_count_mode="xhs",
    min_tags=4,
    max_tags=8,
)


def _is_login_page(page: Any) -> bool:
    url = (page.url or "").lower()
    if "/login" in url:
        return True
    try:
        body_text = page.locator("body").inner_text(timeout=2000)
        if ("短信登录" in body_text or "扫码登录" in body_text) and "上传图文" not in body_text and "上传视频" not in body_text:
            return True
    except Exception:
        return False
    return False


def _wait_until_logged_in(page: Any, timeout_sec: int) -> bool:
    print(f"[小红书等待登录] 请在外部 Chrome 窗口扫码登录小红书创作者中心（最长 {timeout_sec}s）...", flush=True)
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if not _is_login_page(page) and "creator.xiaohongshu.com" in (page.url or "").lower():
            time.sleep(3)
            return True
        time.sleep(2)
    return False


def _ensure_tab(page: Any, target_url: str, tab_label: str, url_token: str) -> None:
    if url_token not in (page.url or ""):
        page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1500)

    for loc in (
        page.locator("span.title", has_text=tab_label),
        page.locator("div.creator-tab", has_text=tab_label),
        page.get_by_text(tab_label, exact=True),
    ):
        try:
            if loc.count() > 0 and loc.first.is_visible():
                loc.first.click(timeout=3000)
                page.wait_for_timeout(1200)
                return
        except Exception:
            continue


def _wait_title_input_ready(page: Any, timeout_sec: int, extra_wait_ms: int) -> None:
    selectors = (
        'input[placeholder*="填写标题"]',
        'input[placeholder*="标题"]',
        'input.d-text',
    )
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        for sel in selectors:
            loc = page.locator(sel)
            if loc.count() > 0 and loc.first.is_visible():
                page.wait_for_timeout(extra_wait_ms)
                return
        time.sleep(1.2)
    raise RuntimeError("小红书素材上传后等待编辑表单超时，请检查浏览器窗口中的上传状态")


def _fill_title(page: Any, title: str) -> None:
    for sel in ('input[placeholder*="填写标题"]', 'input[placeholder*="标题"]', 'input.d-text'):
        loc = page.locator(sel)
        if loc.count() > 0 and loc.first.is_visible():
            human_fill_input(page, loc.first, title)
            return
    raise RuntimeError("小红书页面未找到标题输入框")


def _fill_content(page: Any, title: str, content: str, tags: tuple[str, ...] = ()) -> list[str]:
    """填入小红书正文并逐个触发官方 `#` 热门话题联想菜单点选高热度相关标签。"""
    body_only, target_tags = resolve_effective_tags(
        title,
        content,
        tags,
        max_tags=XHS_SPEC.max_tags,
        auto_fallback=True,
    )
    for sel in (
        'div.tiptap.ProseMirror[contenteditable="true"]',
        'div.ql-editor[contenteditable="true"]',
        '[contenteditable="true"]',
    ):
        loc = page.locator(sel)
        if loc.count() > 0 and loc.first.is_visible():
            insert_multiline_text(page, loc.first, body_only)
            applied = type_tags_with_platform_hot_picker(
                page,
                target_tags,
                max_tags=XHS_SPEC.max_tags,
                container_selectors=XHS_TOPIC_CONTAINERS,
                item_selectors=XHS_TOPIC_ITEMS,
                ensure_leading_newline=bool(body_only),
            )
            page.wait_for_timeout(500)
            return applied
    raise RuntimeError("小红书页面未找到正文富文本编辑器")


def _dismiss_overlays(page: Any) -> None:
    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)
    except Exception:
        pass
    for label in ("我知道了", "知道了"):
        try:
            btn = page.get_by_text(label, exact=True)
            if btn.count() > 0 and btn.first.is_visible():
                btn.first.click(timeout=1500)
                page.wait_for_timeout(350)
        except Exception:
            continue


def _click_footer_action(page: Any, action: str) -> str:
    """兼容常规 DOM 按钮与小红书封闭 Shadow DOM 组件 <xhs-publish-btn>。"""
    _dismiss_overlays(page)

    if action == "draft":
        draft_btn = page.get_by_role("button", name="暂存离开")
        if draft_btn.count() > 0 and draft_btn.first.is_visible():
            draft_btn.first.click()
            return "dom:role_button_draft"
    else:
        for sel in ("button.publishBtn", "button:has-text('发布')", "button:has-text('发布笔记')"):
            loc = page.locator(sel)
            if loc.count() > 0 and loc.first.is_visible():
                loc.first.click()
                return f"dom:{sel}"

    host_box = page.evaluate(
        """() => {
            const host = document.querySelector('xhs-publish-btn');
            if (!host) return null;
            const r = host.getBoundingClientRect();
            if (r.width < 100 || r.height < 30) return null;
            return { x: r.x, y: r.y, w: r.width, h: r.height };
        }"""
    )
    if host_box:
        x_ratio = 0.41 if action == "draft" else 0.59
        cx = round(host_box["x"] + host_box["w"] * x_ratio, 1)
        cy = round(host_box["y"] + host_box["h"] * 0.50, 1)
        tx, ty = human_click_point(page, cx, cy, jitter_px=3.0)
        return f"web_component:xhs-publish-btn@({tx},{ty})"

    raise RuntimeError(f"小红书页面未找到底部「{'暂存离开' if action == 'draft' else '发布'}」按钮")


def _check_counter(page: Any) -> tuple[int, int] | None:
    try:
        text = page.locator("body").inner_text(timeout=2000)
        m = re.search(r"(\d+)\s*/\s*1000", text)
        if m:
            return int(m.group(1)), 1000
    except Exception:
        return None
    return None


def _try_upload_video_cover(page: Any, abs_cover: str) -> bool:
    if not abs_cover:
        return False
    try:
        for text in ("上传封面", "更换封面", "设置封面"):
            btn = page.get_by_text(text)
            if btn.count() > 0 and btn.first.is_visible():
                btn.first.click(timeout=3000)
                page.wait_for_timeout(1200)
                break
        img_input = page.locator('input[type="file"][accept*="image"]')
        if img_input.count() > 0:
            img_input.last.set_input_files(abs_cover)
            page.wait_for_timeout(2000)
            confirm = page.get_by_text("确定", exact=True)
            if confirm.count() > 0 and confirm.first.is_visible():
                confirm.first.click(timeout=2000)
                page.wait_for_timeout(1200)
            return True
    except Exception:
        return False
    return False


class XhsPublisher(PlatformPublisher):
    """小红书平台发布适配器。"""

    @property
    def spec(self) -> PlatformSpec:
        return XHS_SPEC

    def login(self, profile_dir: str = "", cdp_url: str = "", timeout_sec: int = 180) -> int:
        from playwright.sync_api import sync_playwright

        p_dir = self.resolve_profile_dir(profile_dir)
        with sync_playwright() as pw:
            browser, ctx, is_cdp = open_browser_context(pw, p_dir, cdp_url)
            try:
                page = acquire_target_page(ctx, is_cdp, "creator.xiaohongshu.com")
                page.goto(PUBLISH_IMAGE_URL, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(2000)
                if not _is_login_page(page):
                    print(f"LOGIN_OK[xhs]: 已处于登录态（profile={p_dir}）")
                    return 0
                if _wait_until_logged_in(page, timeout_sec):
                    print(f"LOGIN_OK[xhs]: 登录成功并已持久化保存至 {p_dir}")
                    return 0
                print("ERROR[xhs]: 登录等待超时", file=sys.stderr)
                return 2
            finally:
                close_browser_context(browser, ctx, is_cdp)

    def check_auth(self, profile_dir: str = "", cdp_url: str = "") -> int:
        from playwright.sync_api import sync_playwright

        p_dir = self.resolve_profile_dir(profile_dir)
        with sync_playwright() as pw:
            browser, ctx, is_cdp = open_browser_context(pw, p_dir, cdp_url)
            try:
                page = acquire_target_page(ctx, is_cdp, "creator.xiaohongshu.com")
                page.goto(PUBLISH_IMAGE_URL, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(2500)
                logged_in = not _is_login_page(page)
                print(json.dumps({"platform": "xhs", "logged_in": logged_in, "url": page.url, "profile_dir": p_dir}, ensure_ascii=False))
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
        counter = _check_counter(page)
        if counter and counter[0] > counter[1]:
            shot = save_screenshot(page, screenshot_path)
            print(f"ERROR[xhs]: 页面正文计数超限 ({counter[0]}/{counter[1]})，已拦截。截图={shot}", file=sys.stderr)
            return 3

        payload_meta = {
            "ai_disclosure": ai_disclosure or "none",
            "ai_disclosure_status": ai_disclosure_status,
            **extra,
        }

        # 强合规兜底：要求 AI 声明但未能在页面勾选成功时，严禁直接点击发布，强制降级交由人工勾选
        if action == "publish" and ai_disclosure in ("ai_assisted", "ai_generated") and ai_disclosure_status == "not_found":
            _dismiss_overlays(page)
            shot = save_screenshot(page, screenshot_path)
            print(
                json.dumps(
                    {
                        "platform": "xhs",
                        "status": "ai_disclosure_manual_required",
                        "url": page.url,
                        "counter": f"{counter[0]}/{counter[1]}" if counter else "unknown",
                        "screenshot": shot,
                        "tip": "已要求声明 AI 合成内容，但未自动定位到小红书官方声明控件，已阻止直接发布；请在浏览器中手动勾选「内容类型声明 → 笔记含AI合成内容」后再发布。",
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
            hit = _click_footer_action(page, "draft")
            human_pause(page, 1800, 2400)
            shot = save_screenshot(page, screenshot_path)
            record_publish_event(
                platform="xhs",
                action="draft",
                mode=mode,
                title=title,
                ai_disclosure=ai_disclosure,
                ai_disclosure_status=ai_disclosure_status,
            )
            print(json.dumps({"platform": "xhs", "status": "draft_saved", "click_via": hit, "url": page.url, "screenshot": shot, **payload_meta}, ensure_ascii=False))
            return 0

        if action == "publish":
            hit = _click_footer_action(page, "publish")
            human_pause(page, 3000, 4200)
            verify_triggered = has_captcha_or_verify(page)
            if verify_triggered:
                shot = save_screenshot(page, screenshot_path)
                print(
                    json.dumps(
                        {
                            "platform": "xhs",
                            "status": "waiting_manual_verify",
                            "click_via": hit,
                            "screenshot": shot,
                            "tip": "小红书触发安全校验，请在外部 Chrome 窗口完成验证（最长等待 240s）...",
                            **payload_meta,
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )

            deadline = time.time() + (240 if verify_triggered else 30)
            success = False
            while time.time() < deadline:
                cur_url = (page.url or "").lower()
                try:
                    body = page.locator("body").inner_text(timeout=2000)
                except Exception:
                    body = ""
                if "publish/success" in cur_url or "published=true" in cur_url or "发布成功" in body:
                    success = True
                    break
                time.sleep(1.2)

            shot = save_screenshot(page, screenshot_path)
            if not success and has_captcha_or_verify(page):
                print(json.dumps({"platform": "xhs", "status": "manual_verify_required", "click_via": hit, "screenshot": shot, **payload_meta}, ensure_ascii=False))
                return 4
            if success:
                record_publish_event(
                    platform="xhs",
                    action="publish",
                    mode=mode,
                    title=title,
                    ai_disclosure=ai_disclosure,
                    ai_disclosure_status=ai_disclosure_status,
                )
            print(
                json.dumps(
                    {
                        "platform": "xhs",
                        "status": "published" if success else "submitted_unconfirmed",
                        "click_via": hit,
                        "url": page.url,
                        "counter": f"{counter[0]}/{counter[1]}" if counter else "unknown",
                        "screenshot": shot,
                        **payload_meta,
                    },
                    ensure_ascii=False,
                )
            )
            return 0 if success else 5

        _dismiss_overlays(page)
        shot = save_screenshot(page, screenshot_path)
        print(
            json.dumps(
                {
                    "platform": "xhs",
                    "status": "preview_ready",
                    "url": page.url,
                    "counter": f"{counter[0]}/{counter[1]}" if counter else "unknown",
                    "screenshot": shot,
                    "tip": "小红书内容已填好并停留在发布页，请核对内容与官方 AI 声明后手动点击发布。",
                    **payload_meta,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        if sys.stdin.isatty():
            input("按 Enter 键关闭小红书浏览器窗口...")
        return 0

    def publish_images(self, task: ImagePublishTask) -> int:
        gate_err = guard_direct_publish("xhs", task.action, task.allow_direct_publish)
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

        from playwright.sync_api import sync_playwright

        p_dir = self.resolve_profile_dir(task.profile_dir)
        with sync_playwright() as pw:
            browser, ctx, is_cdp = open_browser_context(pw, p_dir, task.cdp_url)
            try:
                page = acquire_target_page(ctx, is_cdp, "creator.xiaohongshu.com")
                page.goto(PUBLISH_IMAGE_URL, wait_until="domcontentloaded", timeout=30000)
                human_pause(page, 1800, 2600)
                if _is_login_page(page) and not _wait_until_logged_in(page, task.login_timeout):
                    print("ERROR[xhs]: 未完成登录，已中止发布。", file=sys.stderr)
                    return 2

                _ensure_tab(page, PUBLISH_IMAGE_URL, "上传图文", "target=image")
                uploaded = False
                for sel in ('input[type="file"][accept*="image"]', 'input.upload-input[type="file"]', 'input[type="file"]'):
                    loc = page.locator(sel)
                    if loc.count() > 0:
                        loc.first.set_input_files(abs_images)
                        uploaded = True
                        break
                if not uploaded:
                    raise RuntimeError("小红书未找到图片上传控件 input[type=file]")

                _wait_title_input_ready(page, 45, min(1500 + len(abs_images) * 400, 6000))
                _fill_title(page, task.title.strip())
                applied_tags = _fill_content(page, task.title.strip(), task.content.strip(), task.tags)
                ai_status = try_apply_ai_disclosure(
                    page,
                    ai_disclosure=task.ai_disclosure,
                    entry_labels=XHS_AI_DISCLOSURE_ENTRIES,
                    option_labels=XHS_AI_DISCLOSURE_OPTIONS,
                )
                return self._finish_submit(
                    page,
                    task.action,
                    task.screenshot_path,
                    {"mode": "image", "applied_tags": applied_tags},
                    title=task.title.strip(),
                    mode="image",
                    ai_disclosure=task.ai_disclosure,
                    ai_disclosure_status=ai_status,
                )
            finally:
                close_browser_context(browser, ctx, is_cdp)

    def publish_video(self, task: VideoPublishTask) -> int:
        gate_err = guard_direct_publish("xhs", task.action, task.allow_direct_publish)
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
                page = acquire_target_page(ctx, is_cdp, "creator.xiaohongshu.com")
                page.goto(PUBLISH_VIDEO_URL, wait_until="domcontentloaded", timeout=30000)
                human_pause(page, 1800, 2600)
                if _is_login_page(page) and not _wait_until_logged_in(page, task.login_timeout):
                    print("ERROR[xhs]: 未完成登录，已中止发布。", file=sys.stderr)
                    return 2

                _ensure_tab(page, PUBLISH_VIDEO_URL, "上传视频", "target=video")
                uploaded = False
                for sel in ('input[type="file"][accept*="video"]', 'input.upload-input[type="file"]', 'input[type="file"]'):
                    loc = page.locator(sel)
                    if loc.count() > 0:
                        set_file_input_safe(page, loc.first, abs_video, is_cdp)
                        uploaded = True
                        break
                if not uploaded:
                    raise RuntimeError("小红书未找到视频上传控件 input[type=file]")

                _wait_title_input_ready(page, task.upload_timeout, 4000)
                cover_applied = _try_upload_video_cover(page, abs_cover)
                _fill_title(page, task.title.strip())
                applied_tags = _fill_content(page, task.title.strip(), task.content.strip(), task.tags)
                ai_status = try_apply_ai_disclosure(
                    page,
                    ai_disclosure=task.ai_disclosure,
                    entry_labels=XHS_AI_DISCLOSURE_ENTRIES,
                    option_labels=XHS_AI_DISCLOSURE_OPTIONS,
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
