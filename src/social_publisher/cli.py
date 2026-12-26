"""social-publisher 多平台统一命令行入口（social-pub）。

支持平台：小红书（xhs）、抖音（douyin），通过 platforms/ 注册表可插件化接入更多平台。
核心子命令：
- platforms     : 查看已接入平台及其规格、画幅、独立 Chrome Profile
- run           : 声明式一键流水线（--platform xhs|douyin|all，自动按平台适配画幅与预检）
- render        : 根据 spec.json 渲染全部 3:4 PNG / ECharts / 插画 / 丝滑动态 WEBP
- render-video  : 调用 Remotion + 音频编排渲染 3:4 / 9:16 竖屏动画 MP4
- lint          : 多平台离线预检（支持 --spec 与 --platform）
- login         : 按平台扫码登录并独立持久化会话
- check-auth    : 按平台检查持久化登录态
- publish       : 直传模式发布图文（--platform xhs|douyin|all）
- publish-video : 直传模式发布 MP4/MOV 视频（--platform xhs|douyin|all）
- stitch-cover  : Pillow 实测截图拼装 3:4 封面
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from social_publisher.audio_pipeline import VALID_AUDIO_MODES, VALID_CAPTION_STYLES, prepare_audio_props
from social_publisher.cover_stitcher import StitchCardSpec, StitchCoverConfig, parse_crop, render_stitched_cover
from social_publisher.linter import run_lint, run_video_lint
from social_publisher.platforms import list_platforms, resolve_platforms
from social_publisher.platforms.base import ImagePublishTask, PlatformPublisher, VideoPublishTask
from social_publisher.renderer import PROJECT_ROOT, render_cards_from_spec
from social_publisher.sfx_library import list_builtin_sfx
from social_publisher.topics import normalize_tags, parse_cli_tags
from social_publisher.video_presets import list_video_style_presets
from social_publisher.video_qa import generate_contact_sheet, slice_spec_for_preview

VIDEO_STUDIO_DIR = PROJECT_ROOT / "video-studio"


def _load_spec(spec_path: str) -> tuple[dict[str, Any], Path]:
    path = Path(spec_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"spec 文件不存在: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    return data, path


def _resolve_content_from_spec(spec: dict[str, Any], spec_dir: Path) -> str:
    if spec.get("content_file"):
        cf = Path(str(spec["content_file"]))
        if not cf.is_absolute():
            cf = (spec_dir / cf).resolve()
        return cf.read_text(encoding="utf-8")
    return str(spec.get("content", ""))


def _platform_override(spec: dict[str, Any], platform_name: str) -> dict[str, Any]:
    """读取 spec.json 中针对特定平台的覆盖字段（platforms.<name>）。"""
    all_ov = spec.get("platforms")
    if isinstance(all_ov, dict) and isinstance(all_ov.get(platform_name), dict):
        return dict(all_ov[platform_name])
    return {}


def _resolve_tags_from_spec(spec: dict[str, Any], ov: dict[str, Any]) -> tuple[str, ...]:
    """解析声明式热门话题标签（优先使用 platforms.<name>.tags，未指定则继承顶层 tags）。"""
    raw = ov.get("tags") if "tags" in ov else spec.get("tags")
    if isinstance(raw, str):
        return tuple(parse_cli_tags(raw))
    if isinstance(raw, list):
        return tuple(normalize_tags(str(x) for x in raw))
    return ()


def _resolve_images_from_spec(spec: dict[str, Any], spec_path: Path, out_dir: str, *, render_now: bool) -> list[str]:
    if spec.get("cards"):
        target_dir = Path(out_dir).resolve() if out_dir else (spec_path.parent / f"{spec_path.stem}_cards")
        if render_now:
            return render_cards_from_spec(spec, target_dir, base_dir=spec_path.parent)
        resolved: list[str] = []
        for idx, card in enumerate(spec["cards"], start=1):
            c_type = str(card.get("type", "")).lower()
            if c_type == "image":
                p = Path(str(card.get("path", "")))
                resolved.append(str(p if p.is_absolute() else (spec_path.parent / p).resolve()))
            else:
                ext = "webp" if c_type == "animated_webp" else "png"
                fname = str(card.get("filename") or f"{idx:02d}-{c_type}.{ext}")
                resolved.append(str(target_dir / fname))
        return resolved

    raw_images = spec.get("images", [])
    resolved_imgs: list[str] = []
    for p in raw_images:
        img_path = Path(str(p))
        if not img_path.is_absolute():
            img_path = (spec_path.parent / img_path).resolve()
        resolved_imgs.append(str(img_path))
    return resolved_imgs


def _resolve_cli_content(content: str, content_file: str) -> str:
    if content_file:
        return Path(content_file).read_text(encoding="utf-8")
    return content


def render_remotion_video(
    video_spec_path: Path,
    output_mp4: Path,
    *,
    composition: str = "XhsDeck34",
    audio_mode_override: str = "",
    preview_sec: float = 0.0,
    contact_sheet: bool = False,
) -> dict[str, Any]:
    """调用音频编排 + Remotion video-studio 渲染竖屏/横屏动画 MP4（支持样片快速裁剪与 Contact Sheet 质检）。"""
    if not VIDEO_STUDIO_DIR.is_dir():
        raise FileNotFoundError(f"Remotion 工程目录不存在：{VIDEO_STUDIO_DIR}")
    npx_bin = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx_bin:
        raise RuntimeError("未找到 npx，请确认已安装 Node.js")

    spec, resolved_spec_path = _load_spec(str(video_spec_path))
    sliced_spec, preview_meta = slice_spec_for_preview(spec, preview_sec)
    audio_job = prepare_audio_props(sliced_spec, resolved_spec_path, audio_mode_override=audio_mode_override)
    try:
        output_mp4.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            npx_bin,
            "remotion",
            "render",
            "src/index.ts",
            composition,
            str(output_mp4.resolve()),
            f"--props={audio_job.resolved_props_path.resolve()}",
            "--overwrite",
        ]
        proc = subprocess.run(cmd, cwd=str(VIDEO_STUDIO_DIR), check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"Remotion 渲染失败，退出码={proc.returncode}")

        contact_sheet_path = ""
        if contact_sheet:
            cs_out = output_mp4.with_name(f"{output_mp4.stem}_contact_sheet.png")
            generate_contact_sheet(output_mp4.resolve(), cs_out)
            contact_sheet_path = str(cs_out.resolve())

        result: dict[str, Any] = {
            "video": str(output_mp4.resolve()),
            "composition": composition,
            "audio_mode": audio_job.audio_mode,
            "duration_sec": audio_job.total_duration_sec,
            "bgm": audio_job.bgm_src,
            "voice_clips": len(audio_job.voice_clips),
            "image_clips": len(audio_job.image_clips),
            "sfx_count": audio_job.sfx_count,
        }
        if preview_meta.get("preview_applied"):
            result["preview"] = preview_meta
        if contact_sheet_path:
            result["contact_sheet"] = contact_sheet_path
        return result
    finally:
        audio_job.cleanup()


def _cmd_platforms(_args: argparse.Namespace) -> int:
    rows = [asdict(pub.spec) for pub in list_platforms()]
    print(json.dumps({"platforms": rows}, ensure_ascii=False, indent=2))
    return 0


def _cmd_render(args: argparse.Namespace) -> int:
    spec, spec_path = _load_spec(args.spec)
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (spec_path.parent / f"{spec_path.stem}_cards")
    images = render_cards_from_spec(spec, out_dir, base_dir=spec_path.parent)
    print(json.dumps({"ok": True, "out_dir": str(out_dir), "images": images}, ensure_ascii=False, indent=2))
    return 0


def _cmd_assets(_args: argparse.Namespace) -> int:
    payload = {
        "sfx": list_builtin_sfx(),
        "video_style_presets": list_video_style_presets(),
        "caption_styles": list(VALID_CAPTION_STYLES),
        "compositions": ["XhsDeck34", "XhsDeck916", "Landscape169"],
        "stickman_themes": ["whiteboard_sketch", "chalkboard_dark", "retro_crt"],
        "stickman_poses": [
            "stand",
            "wave",
            "think",
            "point_right",
            "point_up",
            "walk",
            "run",
            "eureka",
            "stressed",
            "celebrate",
            "desk",
        ],
        "stickman_accessories": ["none", "red_beanie", "glasses", "tie", "crown", "cape"],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _cmd_render_video(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec).resolve()
    if not spec_path.is_file():
        raise FileNotFoundError(f"视频 spec 文件不存在: {spec_path}")
    out_mp4 = Path(args.out).resolve() if args.out else (spec_path.parent / f"{spec_path.stem}.mp4")
    info = render_remotion_video(
        spec_path,
        out_mp4,
        composition=args.composition,
        audio_mode_override=args.audio_mode,
        preview_sec=float(args.preview_sec or 0.0),
        contact_sheet=bool(args.contact_sheet),
    )
    print(json.dumps({"ok": True, **info}, ensure_ascii=False, indent=2))
    return 0


def _cmd_lint(args: argparse.Namespace) -> int:
    publishers = resolve_platforms(args.platform)
    reports: list[dict[str, Any]] = []
    all_ok = True

    for pub in publishers:
        if args.spec:
            spec, spec_path = _load_spec(args.spec)
            ov = _platform_override(spec, pub.spec.name)
            title = str(ov.get("title") or spec.get("title", ""))
            content = str(ov.get("content") or _resolve_content_from_spec(spec, spec_path))
            tags = _resolve_tags_from_spec(spec, ov)
            if spec.get("mode") == "video" or spec.get("video"):
                vid_cfg = spec.get("video", {})
                vid_path = str(vid_cfg.get("path", "") if isinstance(vid_cfg, dict) else vid_cfg)
                cov_path = str(vid_cfg.get("cover", "") if isinstance(vid_cfg, dict) else "")
                report = run_video_lint(
                    title,
                    content,
                    vid_path or "generated.mp4",
                    cov_path,
                    tags=tags,
                    check_files=bool(vid_path),
                    platform_spec=pub.spec,
                )
            else:
                has_cards = bool(spec.get("cards"))
                images = _resolve_images_from_spec(spec, spec_path, args.out_dir, render_now=False)
                report = run_lint(
                    title,
                    content,
                    images,
                    tags=tags,
                    check_image_files=not has_cards,
                    platform_spec=pub.spec,
                )
        else:
            if not args.title or not args.images:
                print("ERROR: 非 --spec 模式下必须同时提供 --title 与 --images", file=sys.stderr)
                return 1
            content = _resolve_cli_content(args.content, args.content_file)
            cli_tags = parse_cli_tags(args.tags)
            report = run_lint(args.title, content, args.images, tags=cli_tags, platform_spec=pub.spec)

        d = report.to_dict(strict=args.strict)
        reports.append(d)
        if not d["ok"]:
            all_ok = False

    output: Any = reports[0] if len(reports) == 1 else {"ok": all_ok, "reports": reports}
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


def _run_video_for_platform(
    pub: PlatformPublisher,
    spec: dict[str, Any],
    spec_path: Path,
    out_dir: Path,
    args: argparse.Namespace,
) -> int:
    ov = _platform_override(spec, pub.spec.name)
    title = str(ov.get("title") or spec.get("title", "")).strip()
    content = str(ov.get("content") or _resolve_content_from_spec(spec, spec_path)).strip()
    tags = _resolve_tags_from_spec(spec, ov)
    vid_cfg = spec.get("video", {}) if isinstance(spec.get("video"), dict) else {"path": spec.get("video")}

    # 未显式指定画幅时，自动按平台最佳比例渲染（xhs=3:4, douyin=9:16）
    composition = str(ov.get("composition") or vid_cfg.get("composition") or pub.spec.default_video_composition)
    audio_mode = args.audio_mode or str(ov.get("audio_mode") or "")

    render_info: dict[str, Any] = {}
    if vid_cfg.get("path"):
        raw_v = Path(str(vid_cfg["path"]))
        video_path = raw_v if raw_v.is_absolute() else (spec_path.parent / raw_v).resolve()
    else:
        suffix = f"-preview{int(args.preview_sec)}s" if float(args.preview_sec or 0.0) > 0 else ""
        video_path = out_dir / f"{spec_path.stem}-{pub.spec.name}-{composition}{suffix}.mp4"
        if not args.no_render:
            render_info = render_remotion_video(
                spec_path,
                video_path,
                composition=composition,
                audio_mode_override=audio_mode,
                preview_sec=float(args.preview_sec or 0.0),
                contact_sheet=bool(args.contact_sheet),
            )

    cover_raw = ov.get("cover") or (vid_cfg.get("cover") if isinstance(vid_cfg, dict) else "")
    cover_path = ""
    if cover_raw:
        rc = Path(str(cover_raw))
        cover_path = str(rc if rc.is_absolute() else (spec_path.parent / rc).resolve())

    report = run_video_lint(title, content, str(video_path), cover_path, tags=tags, platform_spec=pub.spec)
    print(
        json.dumps(
            {
                "stage": "render_and_lint_video",
                "platform": pub.spec.name,
                "video": str(video_path),
                "render_info": render_info,
                "lint": report.to_dict(args.strict_lint),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if not report.ok or (args.strict_lint and report.warnings):
        return 1
    if args.action == "render-only":
        return 0

    screenshot = args.screenshot or str(out_dir / f"{args.action}_{pub.spec.name}_video.png")
    return pub.publish_video(
        VideoPublishTask(
            title=title,
            content=content,
            video_path=str(video_path),
            cover_path=cover_path,
            tags=tags,
            profile_dir=args.profile_dir,
            cdp_url=args.cdp_url,
            action=args.action,
            login_timeout=args.login_timeout,
            screenshot_path=screenshot,
            strict_lint=args.strict_lint,
            skip_lint=True,
        )
    )


def _cmd_run(args: argparse.Namespace) -> int:
    spec, spec_path = _load_spec(args.spec)
    publishers = resolve_platforms(args.platform)
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (spec_path.parent / f"{spec_path.stem}_out")
    out_dir.mkdir(parents=True, exist_ok=True)

    # 视频模式：按平台分别匹配最佳画幅/音频覆盖并发布
    if spec.get("mode") == "video" or spec.get("video"):
        rc_final = 0
        for pub in publishers:
            rc = _run_video_for_platform(pub, spec, spec_path, out_dir, args)
            if rc != 0:
                rc_final = rc
        return rc_final

    # 图文模式：渲染一次高清卡片，按各平台规则分别预检并分发
    images = _resolve_images_from_spec(spec, spec_path, str(out_dir), render_now=not args.no_render)
    rc_final = 0
    for pub in publishers:
        ov = _platform_override(spec, pub.spec.name)
        title = str(ov.get("title") or spec.get("title", "")).strip()
        content = str(ov.get("content") or _resolve_content_from_spec(spec, spec_path)).strip()
        tags = _resolve_tags_from_spec(spec, ov)
        report = run_lint(title, content, images, tags=tags, platform_spec=pub.spec)
        print(
            json.dumps(
                {"stage": "render_and_lint", "platform": pub.spec.name, "images": images, "lint": report.to_dict(args.strict_lint)},
                ensure_ascii=False,
                indent=2,
            )
        )
        if not report.ok or (args.strict_lint and report.warnings):
            rc_final = 1
            continue
        if args.action == "render-only":
            continue

        screenshot = args.screenshot or str(out_dir / f"{args.action}_{pub.spec.name}_result.png")
        rc = pub.publish_images(
            ImagePublishTask(
                title=title,
                content=content,
                images=images,
                tags=tags,
                profile_dir=args.profile_dir,
                cdp_url=args.cdp_url,
                action=args.action,
                login_timeout=args.login_timeout,
                screenshot_path=screenshot,
                strict_lint=args.strict_lint,
                skip_lint=True,
            )
        )
        if rc != 0:
            rc_final = rc
    return rc_final


def _cmd_stitch_cover(args: argparse.Namespace) -> int:
    palette = ((5, 150, 105), (2, 132, 199))
    cards: list[StitchCardSpec] = []
    for idx, img_path in enumerate(args.image[:2]):
        badge = args.badge[idx] if idx < len(args.badge) else f"实测效果 #{idx + 1}"
        crop = parse_crop(args.crop[idx]) if idx < len(args.crop) else (0.0, 0.0, 0.0, 0.0)
        cards.append(StitchCardSpec(image_path=img_path, badge_text=badge, badge_color=palette[idx % len(palette)], crop_box=crop))

    cfg = StitchCoverConfig(
        pill_text=args.pill,
        title_line1=args.title1,
        title_line2=args.title2,
        subtitle=args.subtitle,
        footer_text=args.footer,
        cards=tuple(cards),
        output_path=args.out,
    )
    saved = render_stitched_cover(cfg)
    print(f"COVER_OK: {saved}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="social-publisher：多平台全媒体声明式创作与持久化发布 CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # 0) 查看已注册平台与内置视频资产
    sub.add_parser("platforms", help="列出所有已注册内容平台及其规格与独立 Profile 路径")
    sub.add_parser("assets", help="列出内置程序化 SFX 音效、AI 视频风格预设、字幕风格与火柴人姿态")

    # 1) 一键流水线：run
    p_run = sub.add_parser("run", help="读取 spec.json 一键完成：渲染 → 多平台预检 → 预览/存草稿/发布")
    p_run.add_argument("spec", help="声明式笔记 JSON 文件路径")
    p_run.add_argument("--platform", default="xhs", help="目标平台：xhs(默认) | douyin | all | xhs,douyin")
    p_run.add_argument("--action", choices=("render-only", "preview", "draft", "publish"), default="preview")
    p_run.add_argument("--out-dir", default="", help="输出目录")
    p_run.add_argument("--no-render", action="store_true", help="跳过重新渲染，复用已有产物")
    p_run.add_argument("--audio-mode", choices=("", *VALID_AUDIO_MODES), default="", help="视频音频模式覆盖：silent/bgm/voiceover/full")
    p_run.add_argument("--preview-sec", type=float, default=0.0, help="可选：仅渲染前 N 秒样片（如 20）用于快速审核")
    p_run.add_argument("--contact-sheet", action="store_true", help="渲染完成后自动输出关键帧 Contact Sheet 质检拼图")
    p_run.add_argument("--profile-dir", default="", help="可选：覆盖平台默认持久化 Chrome 目录")
    p_run.add_argument("--cdp-url", default="")
    p_run.add_argument("--login-timeout", type=int, default=180)
    p_run.add_argument("--screenshot", default="")
    p_run.add_argument("--strict-lint", action="store_true")

    # 2) 渲染图文/图表/插画/动态WEBP
    p_ren = sub.add_parser("render", help="根据 spec.json 渲染全部 3:4 PNG / ECharts / 插画 / 动态 WEBP")
    p_ren.add_argument("spec")
    p_ren.add_argument("--out-dir", default="")

    # 3) 渲染 Remotion 类 PPT / 火柴人动画短视频
    p_rv = sub.add_parser("render-video", help="调用 Remotion 渲染竖屏/横屏动画 MP4（支持样片与抽帧质检）")
    p_rv.add_argument("spec")
    p_rv.add_argument("--out", default="")
    p_rv.add_argument("--composition", choices=("XhsDeck34", "XhsDeck916", "Landscape169"), default="XhsDeck34")
    p_rv.add_argument("--audio-mode", choices=("", *VALID_AUDIO_MODES), default="")
    p_rv.add_argument("--preview-sec", type=float, default=0.0, help="可选：仅渲染前 N 秒样片（如 20）")
    p_rv.add_argument("--contact-sheet", action="store_true", help="渲染完成后自动生成 Contact Sheet 质检拼图")

    # 4) 多平台离线预检
    p_lint = sub.add_parser("lint", help="按目标平台口径离线校验标题/正文长度、素材与防限流词")
    p_lint.add_argument("--platform", default="xhs", help="校验平台：xhs(默认) | douyin | all")
    p_lint.add_argument("--spec", default="")
    p_lint.add_argument("--out-dir", default="")
    p_lint.add_argument("--title", default="")
    p_lint.add_argument("--content", default="")
    p_lint.add_argument("--content-file", default="")
    p_lint.add_argument("--images", nargs="+", default=[])
    p_lint.add_argument("--tags", default="", help="可选：逗号或空格分隔的热门话题标签")
    p_lint.add_argument("--strict", action="store_true")

    # 5) 平台登录与检测
    p_login = sub.add_parser("login", help="打开外部 Chrome 为指定平台扫码登录并独立持久化保存")
    p_login.add_argument("--platform", default="xhs", help="登录平台：xhs(默认) | douyin | all")
    p_login.add_argument("--profile-dir", default="")
    p_login.add_argument("--cdp-url", default="")
    p_login.add_argument("--timeout", type=int, default=180)

    p_chk = sub.add_parser("check-auth", help="检查指定平台持久化登录态")
    p_chk.add_argument("--platform", default="xhs", help="检查平台：xhs(默认) | douyin | all")
    p_chk.add_argument("--profile-dir", default="")
    p_chk.add_argument("--cdp-url", default="")

    # 6) 直传发布图文
    p_pub = sub.add_parser("publish", help="直接传入标题/正文/图片发布到指定平台")
    p_pub.add_argument("--platform", default="xhs", help="目标平台：xhs | douyin | all")
    p_pub.add_argument("--title", required=True)
    p_pub.add_argument("--content", default="")
    p_pub.add_argument("--content-file", default="")
    p_pub.add_argument("--images", nargs="+", required=True)
    p_pub.add_argument("--tags", default="", help="可选：逗号或空格分隔的热门话题标签")
    p_pub.add_argument("--action", choices=("preview", "draft", "publish"), default="preview")
    p_pub.add_argument("--profile-dir", default="")
    p_pub.add_argument("--cdp-url", default="")
    p_pub.add_argument("--login-timeout", type=int, default=180)
    p_pub.add_argument("--screenshot", default="")
    p_pub.add_argument("--strict-lint", action="store_true")
    p_pub.add_argument("--skip-lint", action="store_true")

    # 7) 直传发布视频
    p_pv = sub.add_parser("publish-video", help="直接上传 MP4/MOV 视频发布到指定平台")
    p_pv.add_argument("--platform", default="xhs", help="目标平台：xhs | douyin | all")
    p_pv.add_argument("--title", required=True)
    p_pv.add_argument("--content", default="")
    p_pv.add_argument("--content-file", default="")
    p_pv.add_argument("--video", required=True)
    p_pv.add_argument("--cover", default="")
    p_pv.add_argument("--tags", default="", help="可选：逗号或空格分隔的热门话题标签")
    p_pv.add_argument("--action", choices=("preview", "draft", "publish"), default="preview")
    p_pv.add_argument("--profile-dir", default="")
    p_pv.add_argument("--cdp-url", default="")
    p_pv.add_argument("--login-timeout", type=int, default=180)
    p_pv.add_argument("--upload-timeout", type=int, default=180)
    p_pv.add_argument("--screenshot", default="")
    p_pv.add_argument("--strict-lint", action="store_true")
    p_pv.add_argument("--skip-lint", action="store_true")

    # 8) 实测截图拼封面
    p_cov = sub.add_parser("stitch-cover", help="基于 1~2 张现成实测截图生成 3:4 高清封面")
    p_cov.add_argument("--pill", default="MIT 免费开源 · Python 零依赖")
    p_cov.add_argument("--title1", required=True)
    p_cov.add_argument("--title2", default="")
    p_cov.add_argument("--subtitle", default="")
    p_cov.add_argument("--footer", default="")
    p_cov.add_argument("--image", action="append", required=True)
    p_cov.add_argument("--badge", action="append", default=[])
    p_cov.add_argument("--crop", action="append", default=[])
    p_cov.add_argument("--out", required=True)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.cmd == "platforms":
        return _cmd_platforms(args)
    if args.cmd == "assets":
        return _cmd_assets(args)
    if args.cmd == "run":
        return _cmd_run(args)
    if args.cmd == "render":
        return _cmd_render(args)
    if args.cmd == "render-video":
        return _cmd_render_video(args)
    if args.cmd == "lint":
        return _cmd_lint(args)
    if args.cmd == "login":
        rc = 0
        for pub in resolve_platforms(args.platform):
            code = pub.login(args.profile_dir, args.cdp_url, args.timeout)
            if code != 0:
                rc = code
        return rc
    if args.cmd == "check-auth":
        rc = 0
        for pub in resolve_platforms(args.platform):
            code = pub.check_auth(args.profile_dir, args.cdp_url)
            if code != 0:
                rc = code
        return rc
    if args.cmd == "publish":
        body = _resolve_cli_content(args.content, args.content_file)
        cli_tags = tuple(parse_cli_tags(args.tags))
        rc = 0
        for pub in resolve_platforms(args.platform):
            code = pub.publish_images(
                ImagePublishTask(
                    title=args.title,
                    content=body,
                    images=args.images,
                    tags=cli_tags,
                    profile_dir=args.profile_dir,
                    cdp_url=args.cdp_url,
                    action=args.action,
                    login_timeout=args.login_timeout,
                    screenshot_path=args.screenshot,
                    strict_lint=args.strict_lint,
                    skip_lint=args.skip_lint,
                )
            )
            if code != 0:
                rc = code
        return rc
    if args.cmd == "publish-video":
        body = _resolve_cli_content(args.content, args.content_file)
        cli_tags = tuple(parse_cli_tags(args.tags))
        rc = 0
        for pub in resolve_platforms(args.platform):
            code = pub.publish_video(
                VideoPublishTask(
                    title=args.title,
                    content=body,
                    video_path=args.video,
                    cover_path=args.cover,
                    tags=cli_tags,
                    profile_dir=args.profile_dir,
                    cdp_url=args.cdp_url,
                    action=args.action,
                    login_timeout=args.login_timeout,
                    upload_timeout=args.upload_timeout,
                    screenshot_path=args.screenshot,
                    strict_lint=args.strict_lint,
                    skip_lint=args.skip_lint,
                )
            )
            if code != 0:
                rc = code
        return rc
    if args.cmd == "stitch-cover":
        return _cmd_stitch_cover(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
