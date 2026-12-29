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
from social_publisher.browser_common import guard_direct_publish
from social_publisher.compliance import (
    VALID_AI_DISCLOSURES,
    extract_spec_texts,
    normalize_ai_disclosure,
    resolve_ai_disclosure,
    spec_uses_ai_synthesis,
)
from social_publisher.cover_stitcher import StitchCardSpec, StitchCoverConfig, parse_crop, render_stitched_cover
from social_publisher.linter import run_lint, run_video_lint
from social_publisher.platforms import list_platforms, resolve_platforms
from social_publisher.platforms.base import ImagePublishTask, PlatformPublisher, VideoPublishTask
from social_publisher.quote_card import build_subtitle_quote_image
from social_publisher.renderer import PROJECT_ROOT, THEMES, render_cards_from_spec
from social_publisher.sfx_library import list_builtin_sfx
from social_publisher.silence_trimmer import (
    VALID_NLE_EXPORTS,
    VALID_TRIM_BACKENDS,
    TrimSilenceConfig,
    trim_media_silence,
)
from social_publisher.spec_scaffold import (
    TrendItem,
    apply_spec_overrides,
    build_spec_from_image_dir,
    build_spec_from_trends,
    build_spec_from_wiki3d,
    parse_trend_source,
)
from social_publisher.topics import normalize_tags, parse_cli_tags
from social_publisher.video_analyzer import analyze_reference_video
from social_publisher.video_presets import list_video_style_presets
from social_publisher.video_qa import (
    compose_stills_sheet,
    generate_comparison_sheet,
    generate_contact_sheet,
    inspect_video_delivery,
    normalize_video_loudness,
    slice_spec_for_preview,
)
from social_publisher.wiki3d_catalog import (
    get_journey_info,
    get_topic_info,
    get_wiki3d_status,
    list_journeys,
    search_topics,
    sync_wiki3d_repo,
)
from social_publisher.wiki3d_engine import (
    VALID_WIKI3D_THEMES,
    render_wiki3d_clip,
    render_wiki3d_still,
    render_wiki3d_webp,
)

VIDEO_STUDIO_DIR = PROJECT_ROOT / "video-studio"


def _load_spec(
    spec_path: str,
    *,
    set_items: list[str] | tuple[str, ...] = (),
    params_json: str = "",
) -> tuple[dict[str, Any], Path]:
    path = Path(spec_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"spec 文件不存在: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if set_items or params_json:
        data = apply_spec_overrides(data, set_items, params_json=params_json)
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


def _resolve_images_from_spec(
    spec: dict[str, Any],
    spec_path: Path,
    out_dir: str,
    *,
    render_now: bool,
    layout_report: list[dict[str, Any]] | None = None,
    strict_layout: bool = False,
) -> list[str]:
    if spec.get("cards"):
        target_dir = Path(out_dir).resolve() if out_dir else (spec_path.parent / f"{spec_path.stem}_cards")
        if render_now:
            return render_cards_from_spec(
                spec,
                target_dir,
                base_dir=spec_path.parent,
                layout_report=layout_report,
                strict_layout=strict_layout,
            )
        resolved: list[str] = []
        for idx, card in enumerate(spec["cards"], start=1):
            c_type = str(card.get("type", "")).lower()
            if c_type == "image":
                p = Path(str(card.get("path", "")))
                resolved.append(str(p if p.is_absolute() else (spec_path.parent / p).resolve()))
            elif c_type == "subtitle_quote":
                fname = str(card.get("filename") or f"{idx:02d}-subtitle-quote.png")
                resolved.append(str(target_dir / fname))
            else:
                ext = "webp" if c_type in ("animated_webp", "wiki3d_webp") else "png"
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


def render_remotion_stills(
    video_spec_path: Path,
    out_dir: Path,
    *,
    composition: str = "XhsDeck34",
    audio_mode_override: str = "",
    spec_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """秒级关键帧静图预审：复用单次 bundle 与单个浏览器实例直出每镜黄金帧并拼合成审核大图。"""
    if not VIDEO_STUDIO_DIR.is_dir():
        raise FileNotFoundError(f"Remotion 工程目录不存在：{VIDEO_STUDIO_DIR}")
    node_bin = shutil.which("node") or shutil.which("node.exe")
    if not node_bin:
        raise RuntimeError("未找到 node，请确认已安装 Node.js")
    stills_script = VIDEO_STUDIO_DIR / "scripts" / "render-stills.mjs"
    if not stills_script.is_file():
        raise FileNotFoundError(f"缺少 Remotion 批量关键帧脚本：{stills_script}")

    resolved_spec_path = video_spec_path.resolve()
    spec = spec_override if spec_override is not None else _load_spec(str(resolved_spec_path))[0]
    # 静图预审默认用 silent 跳过耗时 TTS 合成（若用户显式传了 audio_mode 则尊重用户选择）
    effective_mode = audio_mode_override or "silent"
    audio_job = prepare_audio_props(
        spec,
        resolved_spec_path,
        audio_mode_override=effective_mode,
        composition=composition,
    )
    manifest_path = audio_job.resolved_props_path.with_name(f"{audio_job.resolved_props_path.stem}_stills.json")
    try:
        props = json.loads(audio_job.resolved_props_path.read_text(encoding="utf-8"))
        slides = props.get("slides") or []
        fps = 30
        out_dir.mkdir(parents=True, exist_ok=True)

        stills_entries: list[tuple[str, Path]] = []
        still_paths: list[str] = []
        targets: list[dict[str, Any]] = []
        cursor_frame = 0
        for idx, slide in enumerate(slides, start=1):
            dur_sec = max(1.0, float(slide.get("durationSec") or 3.5))
            slide_frames = max(15, int(round(dur_sec * fps)))
            # 取该分镜 55% 处作为黄金帧，避开开场入场过渡与收尾退场
            target_frame = cursor_frame + max(1, int(round(slide_frames * 0.55)))
            cursor_frame += slide_frames

            kind = str(slide.get("kind") or "slide")
            png_path = (out_dir / f"still-{idx:02d}-{kind}-f{target_frame}.png").resolve()
            targets.append({"frame": target_frame, "output": str(png_path)})
            stills_entries.append((f"#{idx:02d} {kind} · f{target_frame}", png_path))
            still_paths.append(str(png_path))

        manifest_path.write_text(
            json.dumps(
                {
                    "composition": composition,
                    "propsPath": str(audio_job.resolved_props_path.resolve()),
                    "targets": targets,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [node_bin, str(stills_script), str(manifest_path)],
            cwd=str(VIDEO_STUDIO_DIR),
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Remotion 批量关键帧渲染失败，退出码={proc.returncode}")

        sheet_path = ""
        if stills_entries:
            sheet_out = (out_dir / f"{resolved_spec_path.stem}_{composition}_stills_sheet.png").resolve()
            compose_stills_sheet(
                stills_entries,
                sheet_out,
                header_title=f"Stills Preview  |  {resolved_spec_path.name}  |  {composition}",
            )
            sheet_path = str(sheet_out)

        return {
            "mode": "stills",
            "composition": composition,
            "still_count": len(still_paths),
            "stills": still_paths,
            "stills_sheet": sheet_path,
            "estimated_duration_sec": audio_job.total_duration_sec,
        }
    finally:
        manifest_path.unlink(missing_ok=True)
        audio_job.cleanup()


def render_remotion_video(
    video_spec_path: Path,
    output_mp4: Path,
    *,
    composition: str = "XhsDeck34",
    audio_mode_override: str = "",
    preview_sec: float = 0.0,
    contact_sheet: bool = False,
    normalize_loudness: bool = False,
    spec_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """调用音频编排 + Remotion video-studio 渲染竖屏/横屏动画 MP4（支持样片快速裁剪、Contact Sheet 质检与 BS.1770-4 响度母带）。"""
    if not VIDEO_STUDIO_DIR.is_dir():
        raise FileNotFoundError(f"Remotion 工程目录不存在：{VIDEO_STUDIO_DIR}")
    npx_bin = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx_bin:
        raise RuntimeError("未找到 npx，请确认已安装 Node.js")

    resolved_spec_path = video_spec_path.resolve()
    spec = spec_override if spec_override is not None else _load_spec(str(resolved_spec_path))[0]
    sliced_spec, preview_meta = slice_spec_for_preview(spec, preview_sec)
    audio_job = prepare_audio_props(
        sliced_spec,
        resolved_spec_path,
        audio_mode_override=audio_mode_override,
        composition=composition,
    )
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

        # 可选 BS.1770-4 响度母带归一（无损透传视频流，标准化音频至 -14 LUFS / -1.5 dBTP）
        audio_cfg = spec.get("audio") if isinstance(spec.get("audio"), dict) else {}
        should_master = bool(normalize_loudness or audio_cfg.get("normalizeLoudness", False))
        loudness_master: dict[str, Any] | None = None
        if should_master and audio_job.audio_mode != "silent":
            loudness_master = normalize_video_loudness(
                output_mp4.resolve(),
                target_lufs=float(audio_cfg.get("loudnessTargetLufs", -14.0)),
                true_peak=float(audio_cfg.get("loudnessTruePeak", -1.5)),
            )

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
        if loudness_master is not None:
            result["loudness_master"] = loudness_master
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
    spec, spec_path = _load_spec(args.spec, set_items=args.set_items, params_json=args.params_json)
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (spec_path.parent / f"{spec_path.stem}_cards")
    layout_report: list[dict[str, Any]] = []
    images = render_cards_from_spec(
        spec,
        out_dir,
        base_dir=spec_path.parent,
        layout_report=layout_report,
        strict_layout=bool(args.strict_layout),
    )
    layout_ok = all(item.get("ok", True) for item in layout_report)
    print(
        json.dumps(
            {
                "ok": layout_ok,
                "out_dir": str(out_dir),
                "images": images,
                "layout_validation": layout_report,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _cmd_assets(_args: argparse.Namespace) -> int:
    payload = {
        "card_themes": list(THEMES.keys()),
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
        "trim_silence": {
            "backends": list(VALID_TRIM_BACKENDS),
            "auto_editor_installed": bool(shutil.which("auto-editor")),
            "nle_exports": [x for x in VALID_NLE_EXPORTS if x],
        },
        "wiki3d": get_wiki3d_status(),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _cmd_render_video(args: argparse.Namespace) -> int:
    spec, spec_path = _load_spec(args.spec, set_items=args.set_items, params_json=args.params_json)
    if args.stills:
        stills_dir = Path(args.out).resolve() if args.out else (spec_path.parent / f"{spec_path.stem}_stills")
        if stills_dir.suffix.lower() in (".mp4", ".mov", ".png"):
            stills_dir = stills_dir.parent / f"{stills_dir.stem}_stills"
        info = render_remotion_stills(
            spec_path,
            stills_dir,
            composition=args.composition,
            audio_mode_override=args.audio_mode,
            spec_override=spec,
        )
        print(json.dumps({"ok": True, **info}, ensure_ascii=False, indent=2))
        return 0

    out_mp4 = Path(args.out).resolve() if args.out else (spec_path.parent / f"{spec_path.stem}.mp4")
    info = render_remotion_video(
        spec_path,
        out_mp4,
        composition=args.composition,
        audio_mode_override=args.audio_mode,
        preview_sec=float(args.preview_sec or 0.0),
        contact_sheet=bool(args.contact_sheet),
        normalize_loudness=bool(args.normalize_loudness),
        spec_override=spec,
    )
    print(json.dumps({"ok": True, **info}, ensure_ascii=False, indent=2))
    return 0


def _cmd_lint(args: argparse.Namespace) -> int:
    publishers = resolve_platforms(args.platform)
    reports: list[dict[str, Any]] = []
    all_ok = True

    for pub in publishers:
        if args.spec:
            spec, spec_path = _load_spec(args.spec, set_items=args.set_items, params_json=args.params_json)
            ov = _platform_override(spec, pub.spec.name)
            title = str(ov.get("title") or spec.get("title", ""))
            content = str(ov.get("content") or _resolve_content_from_spec(spec, spec_path))
            tags = _resolve_tags_from_spec(spec, ov)
            extra_texts = extract_spec_texts(spec)
            ai_disclosure = resolve_ai_disclosure(spec, ov, args.ai_disclosure)
            uses_ai = spec_uses_ai_synthesis(spec)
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
                    extra_texts=extra_texts,
                    ai_disclosure=ai_disclosure,
                    uses_ai_synthesis=uses_ai,
                    slides=spec.get("slides") or (),
                    spec=spec,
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
                    extra_texts=extra_texts,
                    ai_disclosure=ai_disclosure,
                    uses_ai_synthesis=uses_ai,
                    spec=spec,
                )
        else:
            if not args.title or not args.images:
                print("ERROR: 非 --spec 模式下必须同时提供 --title 与 --images", file=sys.stderr)
                return 1
            content = _resolve_cli_content(args.content, args.content_file)
            cli_tags = parse_cli_tags(args.tags)
            ai_disclosure = normalize_ai_disclosure(args.ai_disclosure) if args.ai_disclosure else ""
            report = run_lint(
                args.title,
                content,
                args.images,
                tags=cli_tags,
                platform_spec=pub.spec,
                ai_disclosure=ai_disclosure,
            )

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
    extra_texts = tuple(extract_spec_texts(spec))
    ai_disclosure = resolve_ai_disclosure(spec, ov, args.ai_disclosure)
    uses_ai = spec_uses_ai_synthesis(spec)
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
                normalize_loudness=bool(args.normalize_loudness),
                spec_override=spec,
            )

    cover_raw = ov.get("cover") or (vid_cfg.get("cover") if isinstance(vid_cfg, dict) else "")
    cover_path = ""
    if cover_raw:
        rc = Path(str(cover_raw))
        cover_path = str(rc if rc.is_absolute() else (spec_path.parent / rc).resolve())

    report = run_video_lint(
        title,
        content,
        str(video_path),
        cover_path,
        tags=tags,
        platform_spec=pub.spec,
        extra_texts=extra_texts,
        ai_disclosure=ai_disclosure,
        uses_ai_synthesis=uses_ai,
        slides=spec.get("slides") or (),
        spec=spec,
    )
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
            ai_disclosure=ai_disclosure,
            allow_direct_publish=bool(args.confirm_direct_publish),
            extra_texts=extra_texts,
        )
    )


def _cmd_run(args: argparse.Namespace) -> int:
    spec, spec_path = _load_spec(args.spec, set_items=args.set_items, params_json=args.params_json)
    publishers = resolve_platforms(args.platform)

    # 在耗时渲染前优先执行直发合规门禁，避免渲染完才因缺少二次确认中止
    for pub in publishers:
        gate_err = guard_direct_publish(pub.spec.name, args.action, bool(args.confirm_direct_publish))
        if gate_err:
            print(gate_err, file=sys.stderr)
            return 6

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
    layout_report: list[dict[str, Any]] = []
    images = _resolve_images_from_spec(
        spec,
        spec_path,
        str(out_dir),
        render_now=not args.no_render,
        layout_report=layout_report,
        strict_layout=bool(args.strict_layout),
    )
    extra_texts = tuple(extract_spec_texts(spec))
    uses_ai = spec_uses_ai_synthesis(spec)
    rc_final = 0
    for pub in publishers:
        ov = _platform_override(spec, pub.spec.name)
        title = str(ov.get("title") or spec.get("title", "")).strip()
        content = str(ov.get("content") or _resolve_content_from_spec(spec, spec_path)).strip()
        tags = _resolve_tags_from_spec(spec, ov)
        ai_disclosure = resolve_ai_disclosure(spec, ov, args.ai_disclosure)
        # 允许 platforms.<name>.images 按平台独立覆盖配图（如 9:16 抖音 vs 3:4 小红书）
        ov_images = ov.get("images")
        if isinstance(ov_images, list) and ov_images:
            pub_images = [
                str(Path(str(p)) if Path(str(p)).is_absolute() else (spec_path.parent / str(p)).resolve())
                for p in ov_images
            ]
        else:
            pub_images = images
        report = run_lint(
            title,
            content,
            pub_images,
            tags=tags,
            platform_spec=pub.spec,
            extra_texts=extra_texts,
            ai_disclosure=ai_disclosure,
            uses_ai_synthesis=uses_ai,
            spec=spec,
        )
        print(
            json.dumps(
                {
                    "stage": "render_and_lint",
                    "platform": pub.spec.name,
                    "images": pub_images,
                    "layout_validation": layout_report,
                    "lint": report.to_dict(args.strict_lint),
                },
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
                images=pub_images,
                tags=tags,
                profile_dir=args.profile_dir,
                cdp_url=args.cdp_url,
                action=args.action,
                login_timeout=args.login_timeout,
                screenshot_path=screenshot,
                strict_lint=args.strict_lint,
                skip_lint=True,
                ai_disclosure=ai_disclosure,
                allow_direct_publish=bool(args.confirm_direct_publish),
                extra_texts=extra_texts,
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


def _cmd_init_spec(args: argparse.Namespace) -> int:
    """从 TrendRadar 热点导出、Wiki3D 3D 科普主题/路线或手工主题一键生成声明式 spec.json 草案。"""
    cli_tags = parse_cli_tags(args.tags) if args.tags else []
    if args.from_wiki3d:
        spec = build_spec_from_wiki3d(
            args.from_wiki3d,
            topic_title=args.topic,
            mode=args.mode,
            theme=args.theme,
            tags=cli_tags,
            ai_disclosure=args.ai_disclosure,
            allow_restricted=bool(args.allow_restricted),
        )
        out_path = Path(args.out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(
            json.dumps(
                {
                    "ok": True,
                    "source": "wiki3d",
                    "target": args.from_wiki3d,
                    "spec": str(out_path),
                    "mode": args.mode,
                    "theme": spec.get("theme", args.theme),
                    "title": spec.get("title", ""),
                    "tags": spec.get("tags", []),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    items: list[TrendItem] = []
    if args.from_trend:
        items = parse_trend_source(args.from_trend, top_k=int(args.top_k))
    spec = build_spec_from_trends(
        items,
        topic=args.topic,
        theme=args.theme,
        mode=args.mode,
        tags=cli_tags,
        ai_disclosure=args.ai_disclosure,
    )
    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "spec": str(out_path),
                "mode": args.mode,
                "theme": args.theme,
                "trend_count": len(items),
                "title": spec.get("title", ""),
                "tags": spec.get("tags", []),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _cmd_wiki3d(args: argparse.Namespace) -> int:
    """Wiki3D 外置 3D 科普资产管理、目录检索与独立渲染子命令。"""
    act = args.wiki3d_action
    wdir = getattr(args, "wiki3d_dir", "") or None

    if act == "sync":
        res = sync_wiki3d_repo(wdir, update=bool(args.update), prefer_zip=bool(args.zip))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if act == "search":
        rows = search_topics(
            args.query,
            subject=args.subject,
            include_restricted=bool(args.include_restricted),
            limit=int(args.limit),
            wiki3d_dir=wdir,
        )
        print(json.dumps({"ok": True, "count": len(rows), "items": rows}, ensure_ascii=False, indent=2))
        return 0

    if act == "info":
        info = get_topic_info(
            args.topic,
            allow_restricted=bool(args.allow_restricted),
            wiki3d_dir=wdir,
        )
        print(json.dumps({"ok": True, "topic": info}, ensure_ascii=False, indent=2))
        return 0

    if act == "journeys":
        if args.journey_id:
            jinfo = get_journey_info(
                args.journey_id,
                allow_restricted=bool(args.allow_restricted),
                wiki3d_dir=wdir,
            )
            print(json.dumps({"ok": True, "journey": jinfo}, ensure_ascii=False, indent=2))
            return 0
        rows = list_journeys(
            args.query,
            subject=args.subject,
            include_restricted=bool(args.include_restricted),
            limit=int(args.limit),
            wiki3d_dir=wdir,
        )
        print(json.dumps({"ok": True, "count": len(rows), "items": rows}, ensure_ascii=False, indent=2))
        return 0

    if act == "render-clip":
        shots = json.loads(args.shots_json) if args.shots_json else None
        labels = json.loads(args.labels_json) if args.labels_json else None
        res = render_wiki3d_clip(
            topic=args.topic,
            output_mp4=args.out,
            duration_sec=float(args.duration),
            aspect_ratio=args.aspect,
            fps=int(args.fps),
            shots=shots,
            focus=args.focus,
            labels=labels,
            theme=args.theme,
            orbit_deg=float(args.orbit),
            show_phase_badge=bool(args.show_phase_badge),
            attribution_text=args.attribution,
            allow_restricted=bool(args.allow_restricted),
            wiki3d_dir=wdir,
        )
        print(json.dumps({"ok": True, **asdict(res)}, ensure_ascii=False, indent=2))
        return 0

    if act == "render-still":
        callouts = json.loads(args.callouts_json) if args.callouts_json else None
        res = render_wiki3d_still(
            topic=args.topic,
            output_png=args.out,
            width=int(args.width),
            height=int(args.height),
            focus=args.focus,
            time_sec=float(args.time),
            yaw_offset=float(args.yaw),
            pitch_offset=float(args.pitch),
            zoom=float(args.zoom),
            callouts=callouts,
            theme=args.theme,
            transparent=bool(args.transparent),
            badge=args.badge,
            attribution_text=args.attribution,
            allow_restricted=bool(args.allow_restricted),
            wiki3d_dir=wdir,
        )
        print(json.dumps({"ok": True, **asdict(res)}, ensure_ascii=False, indent=2))
        return 0

    if act == "render-webp":
        res = render_wiki3d_webp(
            topic=args.topic,
            output_webp=args.out,
            duration_sec=float(args.duration),
            width=int(args.width),
            height=int(args.height),
            fps=int(args.fps),
            focus=args.focus,
            theme=args.theme,
            orbit_deg=float(args.orbit),
            allow_restricted=bool(args.allow_restricted),
            wiki3d_dir=wdir,
        )
        print(json.dumps({"ok": True, **asdict(res)}, ensure_ascii=False, indent=2))
        return 0

    return 1


def _cmd_import_cards(args: argparse.Namespace) -> int:
    """将 baoyu-xhs-images 等外部生成的图片目录一键打包为 spec.json。"""
    out_path = Path(args.out).resolve()
    body = _resolve_cli_content(args.content, args.content_file)
    cli_tags = parse_cli_tags(args.tags) if args.tags else []
    spec = build_spec_from_image_dir(
        args.images_dir,
        out_spec_path=out_path,
        title=args.title,
        content=body,
        tags=cli_tags,
        ai_disclosure=args.ai_disclosure,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "spec": str(out_path),
                "card_count": len(spec.get("cards", [])),
                "title": spec.get("title", ""),
                "tags": spec.get("tags", []),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _cmd_trim_silence(args: argparse.Namespace) -> int:
    """裁剪视频或口播音频中的静音段（优先 auto-editor，未装时自动回退 FFmpeg）。"""
    src = Path(args.input).resolve()
    out_p = Path(args.out).resolve() if args.out else src.with_name(f"{src.stem}_trimmed{src.suffix}")
    cfg = TrimSilenceConfig(
        threshold_db=float(args.threshold_db),
        min_silence_sec=float(args.min_silence),
        margin_sec=float(args.margin),
        backend=args.backend,
        export_format=args.export,
    )
    res = trim_media_silence(src, out_p, cfg)
    print(json.dumps({"ok": True, **res.to_dict()}, ensure_ascii=False, indent=2))
    return 0


def _cmd_quote_card(args: argparse.Namespace) -> int:
    """基于原视频精准抽帧拼接电影感原生字幕金句长图（不做 OCR 重绘）。"""
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()] if args.keywords else []
    line_indices = [int(x.strip()) for x in args.lines.split(",") if x.strip()] if args.lines else []
    res = build_subtitle_quote_image(
        args.video,
        args.out,
        timestamps=args.timestamps or (),
        subtitle_file=args.srt or None,
        keywords=keywords,
        line_indices=line_indices,
        start_sec=args.start_sec,
        end_sec=args.end_sec,
        max_frames=int(args.max_frames),
        subtitle_band_ratio=float(args.band_ratio),
        target_width=int(args.width),
        header_title=args.title,
        footer_note=args.footer,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def _cmd_qa_video(args: argparse.Namespace) -> int:
    """对成片执行 BS.1770-4 响度、音画同步、黑帧与长静音离线 QA 质检，可选一键响度母带归一。"""
    vid = Path(args.video).resolve()
    master_info: dict[str, Any] | None = None
    target_video = vid
    if args.normalize_loudness:
        out_p = Path(args.out).resolve() if args.out else vid
        master_info = normalize_video_loudness(
            vid,
            out_p,
            target_lufs=float(args.target_lufs),
            true_peak=float(args.true_peak),
        )
        target_video = Path(master_info["output"])

    report = inspect_video_delivery(
        target_video,
        target_lufs=float(args.target_lufs),
        max_true_peak=float(args.max_true_peak),
        max_silence_sec=float(args.max_silence),
        sample_frames=int(args.sample_frames),
    )
    if master_info is not None:
        report["loudness_master"] = master_info
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["ok"] or (args.strict and not report["clean"]):
        return 1
    return 0


def _cmd_analyze_video(args: argparse.Namespace) -> int:
    """对参考视频执行机器取证（流规格、切镜点、BPM/强拍、纯 ASCII 首帧、10% 网格与可选 spec 草案）。"""
    vid = Path(args.video).resolve()
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (PROJECT_ROOT / "outputs" / f"analyze-{vid.stem}").resolve()
    report = analyze_reference_video(
        vid,
        out_dir,
        max_seg_sec=float(args.max_seg_sec),
        scene_threshold=float(args.scene_threshold),
        sample_fps=float(args.fps),
        grid_frames=int(args.grid_frames),
        emit_spec=bool(args.emit_spec),
        spec_template=str(args.spec_template),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def _cmd_compare_video(args: argparse.Namespace) -> int:
    """抽取参考原片与生成成片在相同秒数节点的对比帧（叠 10% 网格），辅助定向返工调优。"""
    ref_vid = Path(args.ref_video).resolve()
    gen_vid = Path(args.gen_video).resolve()
    out_png = Path(args.out).resolve() if args.out else (gen_vid.parent / f"{gen_vid.stem}-compare.png").resolve()

    times: list[float] | None = None
    raw_times = str(args.times or "").strip()
    if raw_times:
        parts = [p.strip() for p in raw_times.replace("，", ",").replace(" ", ",").split(",") if p.strip()]
        times = [float(p) for p in parts]

    report = generate_comparison_sheet(
        ref_vid,
        gen_vid,
        out_png,
        timestamps=times,
        max_frames=int(args.max_frames),
        tile_width=int(args.tile_width),
        draw_grid=not bool(args.no_grid),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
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
    p_run.add_argument("--normalize-loudness", action="store_true", help="视频渲染后执行 BS.1770-4 响度母带归一（-14 LUFS）")
    p_run.add_argument("--set", dest="set_items", action="append", default=[], help="模板参数覆盖（可重复）：如 --set theme=swiss_editorial --set audio.bpm=120")
    p_run.add_argument("--params-json", default="", help="可选：批量参数覆盖 JSON 字符串或 JSON 文件路径")
    p_run.add_argument("--profile-dir", default="", help="可选：覆盖平台默认持久化 Chrome 目录")
    p_run.add_argument("--cdp-url", default="")
    p_run.add_argument("--login-timeout", type=int, default=180)
    p_run.add_argument("--screenshot", default="")
    p_run.add_argument("--strict-lint", action="store_true")
    p_run.add_argument("--strict-layout", action="store_true", help="图卡 DOM 检测到溢出/裁切时直接阻断")
    p_run.add_argument(
        "--ai-disclosure",
        choices=("", *VALID_AI_DISCLOSURES),
        default="",
        help="覆盖官方 AI 合成自主声明：none | ai_assisted | ai_generated",
    )
    p_run.add_argument(
        "--confirm-direct-publish",
        action="store_true",
        help="显式二次确认放行 --action publish 直发（默认禁止无人值守直发，建议先用 draft 或 preview）",
    )

    # 2) 渲染图文/图表/插画/动态WEBP
    p_ren = sub.add_parser("render", help="根据 spec.json 渲染全部 3:4 PNG / ECharts / 插画 / 字幕金句长图 / 动态 WEBP")
    p_ren.add_argument("spec")
    p_ren.add_argument("--out-dir", default="")
    p_ren.add_argument("--strict-layout", action="store_true", help="图卡 DOM 检测到溢出/裁切时直接报错退出")
    p_ren.add_argument("--set", dest="set_items", action="append", default=[], help="模板参数覆盖：如 --set theme=swiss_editorial")
    p_ren.add_argument("--params-json", default="", help="可选：批量参数覆盖 JSON 字符串或 JSON 文件路径")

    # 3) 渲染 Remotion 类 PPT / 火柴人动画短视频
    p_rv = sub.add_parser("render-video", help="调用 Remotion 渲染竖屏/横屏动画 MP4（支持关键帧秒审、样片、响度母带与抽帧质检）")
    p_rv.add_argument("spec")
    p_rv.add_argument("--out", default="")
    p_rv.add_argument("--composition", choices=("XhsDeck34", "XhsDeck916", "Landscape169"), default="XhsDeck34")
    p_rv.add_argument("--audio-mode", choices=("", *VALID_AUDIO_MODES), default="")
    p_rv.add_argument("--preview-sec", type=float, default=0.0, help="可选：仅渲染前 N 秒样片（如 20）")
    p_rv.add_argument("--stills", action="store_true", help="秒级关键帧预审：跳过 MP4 编码，仅渲染每镜黄金静帧并拼合审核大图")
    p_rv.add_argument("--contact-sheet", action="store_true", help="渲染完成后自动生成 Contact Sheet 质检拼图")
    p_rv.add_argument("--normalize-loudness", action="store_true", help="成片音频执行 BS.1770-4 响度母带归一（-14 LUFS）")
    p_rv.add_argument("--set", dest="set_items", action="append", default=[], help="模板参数覆盖：如 --set audio.bpm=120")
    p_rv.add_argument("--params-json", default="", help="可选：批量参数覆盖 JSON 字符串或 JSON 文件路径")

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
    p_lint.add_argument("--ai-disclosure", choices=("", *VALID_AI_DISCLOSURES), default="", help="可选：覆盖 AI 合成声明级别")
    p_lint.add_argument("--set", dest="set_items", action="append", default=[], help="模板参数覆盖（配合 --spec 使用）")
    p_lint.add_argument("--params-json", default="", help="批量参数覆盖 JSON（配合 --spec 使用）")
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
    p_pub.add_argument("--ai-disclosure", choices=("", *VALID_AI_DISCLOSURES), default="", help="官方 AI 合成声明级别")
    p_pub.add_argument("--confirm-direct-publish", action="store_true", help="显式二次确认放行 --action publish 直发")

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
    p_pv.add_argument("--ai-disclosure", choices=("", *VALID_AI_DISCLOSURES), default="", help="官方 AI 合成声明级别")
    p_pv.add_argument("--confirm-direct-publish", action="store_true", help="显式二次确认放行 --action publish 直发")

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

    # 9) 上游热榜或 Wiki3D 3D 科普导入（TrendRadar / Wiki3D -> spec.json 骨架）
    p_init = sub.add_parser("init-spec", help="从 TrendRadar 热点导出、Wiki3D 3D 主题/路线或主题词生成 spec.json 草案")
    p_init.add_argument("--from-trend", default="", help="TrendRadar 导出的 JSON 或 Markdown 文件路径")
    p_init.add_argument("--from-wiki3d", default="", help="Wiki3D 主题 ID（如 lockchamber / jet）或路线（如 journey:hearing）")
    p_init.add_argument("--allow-restricted", action="store_true", help="显式放行受限 Wiki3D 主题（如 human，CC BY-SA 4.0）")
    p_init.add_argument("--topic", default="", help="可选：自定义选题标题（覆盖默认标题）")
    p_init.add_argument("--top-k", type=int, default=5, help="最多提取前 K 条热点（默认 5）")
    p_init.add_argument("--mode", choices=("cards", "video"), default="cards", help="草案形态：cards(默认) | video")
    p_init.add_argument("--theme", default="swiss_editorial", help="默认主题（默认 swiss_editorial 瑞士杂志风）")
    p_init.add_argument("--tags", default="", help="可选：逗号或空格分隔的话题标签")
    p_init.add_argument("--ai-disclosure", choices=("none", "ai_assisted", "ai_generated"), default="ai_assisted")
    p_init.add_argument("--out", required=True, help="输出 spec.json 路径")

    # 10) 外部图卡目录打包（baoyu-xhs-images / baoyu-cover-image -> spec.json）
    p_imp = sub.add_parser("import-cards", help="将 baoyu-* 等外部生成的图集目录打包为可发布 spec.json")
    p_imp.add_argument("images_dir", help="包含多张 PNG/JPG/WEBP 图卡的目录")
    p_imp.add_argument("--out", required=True, help="输出 spec.json 路径")
    p_imp.add_argument("--title", default="", help="笔记标题（小红书 ≤20 字）")
    p_imp.add_argument("--content", default="", help="笔记正文（可选）")
    p_imp.add_argument("--content-file", default="", help="正文文本文件路径（可选）")
    p_imp.add_argument("--tags", default="", help="逗号或空格分隔的话题标签")
    p_imp.add_argument("--ai-disclosure", choices=("none", "ai_assisted", "ai_generated"), default="ai_assisted")

    # 11) 音视频静音段自动剪辑（auto-editor 优先 + 内置 FFmpeg 回退）
    p_trim = sub.add_parser("trim-silence", help="自动剪掉口播视频/音频静音气口（支持 auto-editor / FFmpeg）")
    p_trim.add_argument("input", help="输入视频或音频文件路径")
    p_trim.add_argument("--out", default="", help="输出路径（默认 <stem>_trimmed.<ext>）")
    p_trim.add_argument("--threshold-db", type=float, default=-35.0, help="静音判定阈值 dB（默认 -35.0）")
    p_trim.add_argument("--min-silence", type=float, default=0.45, help="最小静音段时长秒数（默认 0.45）")
    p_trim.add_argument("--margin", type=float, default=0.12, help="保留片段前后气口缓冲秒数（默认 0.12）")
    p_trim.add_argument("--backend", choices=VALID_TRIM_BACKENDS, default="auto", help="auto(默认) | auto-editor | ffmpeg")
    p_trim.add_argument("--export", choices=VALID_NLE_EXPORTS, default="", help="导出 NLE 工程（需装 auto-editor）：premiere | resolve | final-cut-pro")

    # 12) 视频原生字幕金句长图（精确抽帧 + 原生像素拼接）
    p_qc = sub.add_parser("quote-card", help="从视频精确抽帧拼接电影感原生字幕金句长图（不做 OCR 重绘）")
    p_qc.add_argument("video", help="源视频文件路径")
    p_qc.add_argument("--out", required=True, help="输出 PNG 路径")
    p_qc.add_argument("--timestamps", nargs="+", default=[], help="抽帧时间点列表（如 12.4 16.2 或 00:12.4）")
    p_qc.add_argument("--srt", default="", help="可选：SRT 字幕文件路径（自动取字幕中点抽帧）")
    p_qc.add_argument("--keywords", default="", help="配合 --srt 使用：逗号分隔的台词关键词")
    p_qc.add_argument("--lines", default="", help="配合 --srt 使用：逗号分隔的字幕序号（如 10,11,12）")
    p_qc.add_argument("--start-sec", type=float, default=None, help="配合 --srt 使用：起始秒数过滤")
    p_qc.add_argument("--end-sec", type=float, default=None, help="配合 --srt 使用：结束秒数过滤")
    p_qc.add_argument("--max-frames", type=int, default=8, help="最多拼接帧数（默认 8）")
    p_qc.add_argument("--band-ratio", type=float, default=0.16, help="底部原生字幕裁切高度占比（默认 0.16）")
    p_qc.add_argument("--width", type=int, default=1080, help="输出宽度像素（默认 1080）")
    p_qc.add_argument("--title", default="", help="可选：顶部片名/金句抬头")
    p_qc.add_argument("--footer", default="", help="可选：底部出处注释")

    # 13) 成片离线 QA 质检与 BS.1770-4 响度母带归一
    p_qa = sub.add_parser("qa-video", help="对视频执行 BS.1770-4 响度/削波、音画同步、黑帧与异常静音 QA 质检")
    p_qa.add_argument("video", help="待质检视频 MP4/MOV 文件路径")
    p_qa.add_argument("--normalize-loudness", action="store_true", help="质检前先执行两遍 BS.1770-4 响度母带归一（无损透传视频流）")
    p_qa.add_argument("--out", default="", help="配合 --normalize-loudness 使用：输出新文件路径（默认原地覆盖）")
    p_qa.add_argument("--target-lufs", type=float, default=-14.0, help="目标综合响度 LUFS（默认 -14.0）")
    p_qa.add_argument("--true-peak", type=float, default=-1.5, help="母带归一真峰值上限 dBTP（默认 -1.5）")
    p_qa.add_argument("--max-true-peak", type=float, default=-0.8, help="QA 削波告警阈值 dBTP（默认 -0.8）")
    p_qa.add_argument("--max-silence", type=float, default=3.0, help="异常长静音告警阈值秒数（默认 3.0）")
    p_qa.add_argument("--sample-frames", type=int, default=8, help="黑帧与冻结抽样帧数（默认 8）")
    p_qa.add_argument("--strict", action="store_true", help="存在任何 warning 时返回非零退出码")

    # 14) 参考视频机器取证（切镜、BPM/强拍、纯 ASCII 首帧、10% 坐标网格与可选 spec 草案）
    p_an = sub.add_parser("analyze-video", help="对参考视频执行机器取证拆解（切镜点/BPM/强拍/10%%网格/干净首帧/可选草案spec）")
    p_an.add_argument("video", help="参考视频 MP4/MOV 文件路径")
    p_an.add_argument("--out-dir", default="", help="取证产物输出目录（默认 outputs/analyze-<stem>）")
    p_an.add_argument("--max-seg-sec", type=float, default=10.0, help="单段最长秒数上限（默认 10.0，Gemini Omni 可设 15）")
    p_an.add_argument("--scene-threshold", type=float, default=0.35, help="硬切镜检测敏感度阈值（默认 0.35）")
    p_an.add_argument("--fps", type=float, default=2.0, help="Contact Sheet 抽帧帧率（默认 2.0 fps）")
    p_an.add_argument("--grid-frames", type=int, default=4, help="叠加 10%% 坐标网格的关键帧张数（默认 4）")
    p_an.add_argument("--emit-spec", action="store_true", help="同时生成可编辑的声明式 draft.spec.json 骨架")
    p_an.add_argument("--spec-template", choices=("video_clip", "cedar_bloom"), default="video_clip", help="草案分镜模板（默认 video_clip）")

    # 15) 双视频同秒对比图（定向返工定位构图/机位/锚点/动作/光影漂移）
    p_cmp = sub.add_parser("compare-video", help="抽取参考原片与生成成片同秒对比帧并叠 10%% 坐标网格，辅助定向返工")
    p_cmp.add_argument("ref_video", help="参考原片路径")
    p_cmp.add_argument("gen_video", help="生成成片路径")
    p_cmp.add_argument("--out", default="", help="输出对比大图 PNG 路径")
    p_cmp.add_argument("--times", default="", help="可选：逗号分隔的指定秒数节点（如 0.1,2.0,4.0,5.8）")
    p_cmp.add_argument("--max-frames", type=int, default=6, help="自动均匀采样帧数（默认 6）")
    p_cmp.add_argument("--tile-width", type=int, default=360, help="单帧缩略宽度像素（默认 360）")
    p_cmp.add_argument("--no-grid", action="store_true", help="关闭 10%% 百分比坐标网格叠加")

    # 16) Wiki3D 3D 交互科普模型外置缓存、检索与确定性渲染
    p_w3d = sub.add_parser("wiki3d", help="管理外置 Wiki3D 620+ 开源 3D 科普模型缓存、检索目录与渲染片段/拆解图")
    p_w3d.add_argument("--dir", dest="wiki3d_dir", default="", help="可选：自定义 Wiki3D 本地目录（默认 ~/.social-publisher/wiki3d）")
    w3d_sub = p_w3d.add_subparsers(dest="wiki3d_action", required=True)

    p_ws = w3d_sub.add_parser("sync", help="浅克隆或拉取更新 Wiki3D 仓库至 ~/.social-publisher/wiki3d 并建索引")
    p_ws.add_argument("--update", action="store_true", help="已存在时拉取最新版本")
    p_ws.add_argument("--zip", action="store_true", help="优先走 HTTPS 归档压缩包同步（国内代理环境更稳更快）")

    p_wq = w3d_sub.add_parser("search", help="按关键词/学科检索 620+ 开源 3D 科普模型")
    p_wq.add_argument("query", nargs="?", default="", help="检索关键词（支持英文 ID/标题/中文学科名）")
    p_wq.add_argument("--subject", default="", help="按学科过滤（如 tech / space / physics / 工程 / 航天）")
    p_wq.add_argument("--limit", type=int, default=20, help="返回条数上限（默认 20）")
    p_wq.add_argument("--include-restricted", action="store_true", help="包含默认受限主题（如 human）")

    p_wi = w3d_sub.add_parser("info", help="查看单个 Wiki3D 主题的完整部件清单、来源引用与关联路线")
    p_wi.add_argument("topic", help="主题 ID（如 lockchamber / jet / ear）")
    p_wi.add_argument("--allow-restricted", action="store_true", help="允许查看受限主题")

    p_wj = w3d_sub.add_parser("journeys", help="浏览或检索 69 条跨学科导览路线（可直接作科普连载脚本大纲）")
    p_wj.add_argument("query", nargs="?", default="", help="路线搜索关键词")
    p_wj.add_argument("--id", dest="journey_id", default="", help="查看单条路线完整分站与互动题（如 hearing / flight）")
    p_wj.add_argument("--subject", default="", help="按学科过滤")
    p_wj.add_argument("--limit", type=int, default=30, help="返回条数上限（默认 30）")
    p_wj.add_argument("--include-restricted", action="store_true", help="包含涉及受限主题的路线")
    p_wj.add_argument("--allow-restricted", action="store_true", help="查看详情时允许受限主题")

    p_wc = w3d_sub.add_parser("render-clip", help="独立渲染一段 Wiki3D 确定性 3D 科普视频 MP4")
    p_wc.add_argument("topic", help="主题 ID（如 lockchamber / jet）")
    p_wc.add_argument("--out", required=True, help="输出 MP4 路径")
    p_wc.add_argument("--duration", type=float, default=6.0, help="视频时长秒数（默认 6.0）")
    p_wc.add_argument("--aspect", default="9:16", help="画幅比例：9:16 | 3:4 | 16:9 | 1:1（默认 9:16）")
    p_wc.add_argument("--fps", type=int, default=30, help="帧率（默认 30）")
    p_wc.add_argument("--focus", default="", help="默认聚焦部件 ID（空为总览）")
    p_wc.add_argument("--theme", choices=VALID_WIKI3D_THEMES, default="dark_lab", help="背景风格（默认 dark_lab）")
    p_wc.add_argument("--orbit", type=float, default=24.0, help="默认镜头环绕角度（默认 24°）")
    p_wc.add_argument("--shots-json", default="", help="可选：JSON 数组自定义多机位 shots")
    p_wc.add_argument("--labels-json", default="", help="可选：JSON 对象映射部件英文 ID -> 中文标签")
    p_wc.add_argument("--show-phase-badge", action="store_true", help="启用模型内置阶段状态徽章")
    p_wc.add_argument("--attribution", default="", help="可选：右下角极淡来源文字")
    p_wc.add_argument("--allow-restricted", action="store_true")

    p_wst = w3d_sub.add_parser("render-still", help="渲染单张 Wiki3D 高清 3D 剖面静图 PNG（支持透明底与中文标注）")
    p_wst.add_argument("topic", help="主题 ID")
    p_wst.add_argument("--out", required=True, help="输出 PNG 路径")
    p_wst.add_argument("--width", type=int, default=1080)
    p_wst.add_argument("--height", type=int, default=800)
    p_wst.add_argument("--focus", default="")
    p_wst.add_argument("--time", type=float, default=0.0, help="定格模型动画秒数（默认 0）")
    p_wst.add_argument("--yaw", type=float, default=0.0, help="偏航偏移角度")
    p_wst.add_argument("--pitch", type=float, default=0.0, help="俯仰偏移角度")
    p_wst.add_argument("--zoom", type=float, default=1.0, help="缩放倍率")
    p_wst.add_argument("--callouts-json", default="", help="可选：JSON 数组多点中文标注 [{partId,label,sub}]")
    p_wst.add_argument("--theme", choices=VALID_WIKI3D_THEMES, default="swiss_paper")
    p_wst.add_argument("--transparent", action="store_true", help="输出透明背景 PNG")
    p_wst.add_argument("--badge", default="")
    p_wst.add_argument("--attribution", default="")
    p_wst.add_argument("--allow-restricted", action="store_true")

    p_ww = w3d_sub.add_parser("render-webp", help="渲染 3:4 Wiki3D 动态 3D 运转/旋转拆解 WEBP（≤9.5MB，适配小红书图文）")
    p_ww.add_argument("topic", help="主题 ID")
    p_ww.add_argument("--out", required=True, help="输出 WEBP 路径")
    p_ww.add_argument("--duration", type=float, default=4.5)
    p_ww.add_argument("--width", type=int, default=720)
    p_ww.add_argument("--height", type=int, default=960)
    p_ww.add_argument("--fps", type=int, default=16)
    p_ww.add_argument("--focus", default="")
    p_ww.add_argument("--theme", choices=VALID_WIKI3D_THEMES, default="dark_lab")
    p_ww.add_argument("--orbit", type=float, default=36.0)
    p_ww.add_argument("--allow-restricted", action="store_true")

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
        ai_disclosure = normalize_ai_disclosure(args.ai_disclosure) if args.ai_disclosure else ""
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
                    ai_disclosure=ai_disclosure,
                    allow_direct_publish=bool(args.confirm_direct_publish),
                )
            )
            if code != 0:
                rc = code
        return rc
    if args.cmd == "publish-video":
        body = _resolve_cli_content(args.content, args.content_file)
        cli_tags = tuple(parse_cli_tags(args.tags))
        ai_disclosure = normalize_ai_disclosure(args.ai_disclosure) if args.ai_disclosure else ""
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
                    ai_disclosure=ai_disclosure,
                    allow_direct_publish=bool(args.confirm_direct_publish),
                )
            )
            if code != 0:
                rc = code
        return rc
    if args.cmd == "stitch-cover":
        return _cmd_stitch_cover(args)
    if args.cmd == "init-spec":
        return _cmd_init_spec(args)
    if args.cmd == "import-cards":
        return _cmd_import_cards(args)
    if args.cmd == "trim-silence":
        return _cmd_trim_silence(args)
    if args.cmd == "quote-card":
        return _cmd_quote_card(args)
    if args.cmd == "qa-video":
        return _cmd_qa_video(args)
    if args.cmd == "analyze-video":
        return _cmd_analyze_video(args)
    if args.cmd == "compare-video":
        return _cmd_compare_video(args)
    if args.cmd == "wiki3d":
        return _cmd_wiki3d(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
