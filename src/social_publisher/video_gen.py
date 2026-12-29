"""路线 A：可插拔视频生成适配器与视频流元信息探测模块。

支持 4 种可插拔视频生成后端（在 spec.json 的 slide.videoGen 中声明，带本地缓存防重复计费/渲染）：
1. gemini        : 调用 Google Gemini / Veo 视频生成 SDK（google-genai，支持 T2V 与首帧 I2V）
2. openai_compat : 调用标准 HTTP JSON 兼容网关（返回 video_url / data[0].url / b64_json）
3. command       : 调用任意本地命令或脚本（如本地 ComfyUI、Wan2.1、自定义 CLI，支持模板变量）
4. wiki3d        : 调用本地确定性 Three.js 3D 科普导演引擎（622 个 MIT 程序化 3D 模型，零算力费）

若用户已有现成的本地 MP4/MOV/WEBM 素材（可灵 / 即梦 / Sora / Runway / ComfyUI 导出），
直接配置 slide.video 即可跳过生成步骤，零 API Key 开箱合成。
"""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import shlex
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat

from .video_presets import resolve_video_prompt

DEFAULT_GEMINI_VIDEO_MODEL = "gemini-omni-1.2-flash"
DEFAULT_POLL_INTERVAL_SEC = 8.0
DEFAULT_POLL_TIMEOUT_SEC = 600.0
VALID_GEMINI_RESOLUTIONS = ("360p", "720p", "1080p", "4k")
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv_files() -> None:
    """按优先级静默加载项目根目录 .env 与 ~/.social-publisher/.env（不覆盖已有进程环境变量）。"""
    candidates = (
        PROJECT_ROOT / ".env",
        Path.home() / ".social-publisher" / ".env",
    )
    for env_file in candidates:
        if not env_file.is_file():
            continue
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and val:
                os.environ.setdefault(key, val)


@dataclass(frozen=True)
class VideoMeta:
    """ffprobe 探测得到的视频流基础元信息。"""

    duration_sec: float
    width: int = 0
    height: int = 0


def probe_video_meta(video_path: Path, ffprobe_bin: str) -> VideoMeta:
    """使用 ffprobe 精确读取视频时长与分辨率，用于 Remotion 自动循环与画幅适配。"""
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height:format=duration",
        "-of",
        "json",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"读取视频元信息失败 ({video_path}): {proc.stderr.strip()}")

    payload = json.loads(proc.stdout)
    fmt = payload.get("format") or {}
    streams = payload.get("streams") or []
    stream0 = streams[0] if streams else {}

    duration = float(fmt.get("duration") or 0.0)
    width = int(stream0.get("width") or 0)
    height = int(stream0.get("height") or 0)
    if duration <= 0:
        raise RuntimeError(f"视频文件时长异常 ({video_path})：duration={duration}")
    return VideoMeta(duration_sec=round(duration, 3), width=width, height=height)


def _resolve_output_path(cfg: dict[str, Any], spec_dir: Path, fallback_stem: str) -> Path:
    """解析 AI 生成视频的本地缓存保存路径（相同提示词与参考图自动命中缓存避免重复计费）。"""
    raw_out = str(cfg.get("output") or "").strip()
    if raw_out:
        p = Path(raw_out)
        out_path = p if p.is_absolute() else (spec_dir / p).resolve()
    else:
        digest = hashlib.sha256(
            json.dumps(
                {
                    "provider": cfg.get("provider"),
                    "prompt": cfg.get("prompt"),
                    "stylePreset": cfg.get("stylePreset"),
                    "characterLock": cfg.get("characterLock"),
                    "cameraLock": cfg.get("cameraLock"),
                    "soundLayer": cfg.get("soundLayer"),
                    "negativeExtra": cfg.get("negativeExtra"),
                    "image": cfg.get("image"),
                    "characterSheet": cfg.get("characterSheet"),
                    "referenceImages": cfg.get("referenceImages"),
                    "model": cfg.get("model"),
                    "aspectRatio": cfg.get("aspectRatio"),
                    "durationSec": cfg.get("durationSec"),
                    "resolution": cfg.get("resolution"),
                    "width": cfg.get("width"),
                    "height": cfg.get("height"),
                    "fps": cfg.get("fps"),
                    "topic": cfg.get("topic"),
                    "focus": cfg.get("focus"),
                    "shots": cfg.get("shots"),
                    "labels": cfg.get("labels"),
                    "theme": cfg.get("theme"),
                    "orbitDeg": cfg.get("orbitDeg"),
                    "initialModelTime": cfg.get("initialModelTime"),
                    "globalZoom": cfg.get("globalZoom"),
                    "offsetX": cfg.get("offsetX"),
                    "offsetY": cfg.get("offsetY"),
                    "showPhaseBadge": cfg.get("showPhaseBadge"),
                    "phaseLabels": cfg.get("phaseLabels"),
                    "attributionText": cfg.get("attributionText"),
                    "allowRestricted": cfg.get("allowRestricted"),
                },
                sort_keys=True,
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()[:10]
        # 缓存文件名统一纯 ASCII，避免下游工具链编码问题
        safe_stem = "".join(ch if (ch.isascii() and (ch.isalnum() or ch in "-_")) else "_" for ch in fallback_stem).strip("_") or "clip"
        out_path = (spec_dir / "assets" / "generated_clips" / f"{safe_stem}-{digest}.mp4").resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    return out_path


def _ensure_ascii_cached_image(src: Path, cache_dir: Path) -> Path:
    """若参考图路径含中文/非 ASCII 字符，自动镜像为纯 ASCII 文件名副本以规避上游 API HTTP 400。"""
    src_str = str(src)
    if src_str.isascii() and src.name.isascii():
        return src
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
    ext = src.suffix.lower() if (src.suffix and src.suffix.isascii()) else ".png"
    dst = (cache_dir / f"ref_{digest}{ext}").resolve()
    if not dst.is_file() or dst.stat().st_size == 0:
        shutil.copy2(src, dst)
    return dst


def _materialize_image_ref(raw_ref: str, spec_dir: Path, cache_dir: Path, label: str) -> Path:
    """解析单个参考图引用：支持 HTTP(S) URL 自动下载缓存及本地非 ASCII 路径安全中转。"""
    ref_str = raw_ref.strip()
    if ref_str.lower().startswith(("http://", "https://")):
        cache_dir.mkdir(parents=True, exist_ok=True)
        parsed = urllib.parse.urlparse(ref_str)
        raw_ext = Path(parsed.path).suffix.lower()
        ext = raw_ext if raw_ext in (".png", ".jpg", ".jpeg", ".webp") else ".png"
        digest = hashlib.sha256(ref_str.encode("utf-8")).hexdigest()[:12]
        dst = (cache_dir / f"url_{digest}{ext}").resolve()
        if not dst.is_file() or dst.stat().st_size == 0:
            req = urllib.request.Request(ref_str, headers={"User-Agent": "social-publisher/1.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
                if not data:
                    raise RuntimeError(f"下载 {label} 远程参考图为空：{ref_str}")
                dst.write_bytes(data)
        return dst

    p = Path(ref_str)
    src = p if p.is_absolute() else (spec_dir / p).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"videoGen {label}不存在：{src}")
    return _ensure_ascii_cached_image(src, cache_dir)


def _resolve_all_ref_images(cfg: dict[str, Any], spec_dir: Path) -> tuple[Path | None, Path | None, list[Path]]:
    """统一解析首帧参考图（image）、角色三视图设定卡（characterSheet）及附加参考图（referenceImages）。"""
    cache_dir = (spec_dir / "assets" / "ref_cache").resolve()

    first_frame: Path | None = None
    raw_img = str(cfg.get("image") or "").strip()
    if raw_img:
        first_frame = _materialize_image_ref(raw_img, spec_dir, cache_dir, "首帧参考图")

    char_sheet: Path | None = None
    raw_sheet = str(cfg.get("characterSheet") or "").strip()
    if raw_sheet:
        char_sheet = _materialize_image_ref(raw_sheet, spec_dir, cache_dir, "角色设定卡")

    extra_refs: list[Path] = []
    raw_list = cfg.get("referenceImages")
    if isinstance(raw_list, list):
        for idx, item in enumerate(raw_list, start=1):
            item_str = str(item or "").strip()
            if item_str:
                extra_refs.append(_materialize_image_ref(item_str, spec_dir, cache_dir, f"附加参考图#{idx}"))

    return first_frame, char_sheet, extra_refs


def extract_tail_frame(
    video_path: Path,
    out_png: Path,
    ffprobe_bin: str,
    ffmpeg_bin: str,
) -> Path:
    """从已完成片段精确提取清晰非黑末帧 PNG（纯 ASCII 路径），供下一段 I2V 尾帧接续防漂移。"""
    meta = probe_video_meta(video_path, ffprobe_bin)
    duration = max(0.2, meta.duration_sec)
    out_png.parent.mkdir(parents=True, exist_ok=True)

    # 优先倒数 0.08s，如撞上淡出黑屏则逐步前移试探最多 0.6s
    offsets = (0.08, 0.16, 0.28, 0.42, 0.60)
    fallback_written = False
    for back in offsets:
        ts = round(max(0.0, duration - back), 3)
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-v",
                "error",
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(out_png),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 or not out_png.is_file():
            continue
        fallback_written = True
        with Image.open(out_png) as im:
            gray = im.convert("L").resize((128, 128), Image.Resampling.BILINEAR)
            stat = ImageStat.Stat(gray)
            if not (stat.mean[0] < 8.0 and stat.stddev[0] < 6.0):
                return out_png

    if not fallback_written or not out_png.is_file():
        raise RuntimeError(f"提取上一段尾帧失败：{video_path}")
    return out_png


def _build_resolved_prompt(cfg: dict[str, Any], *, has_character_sheet: bool) -> str:
    """统一拼装 videoGen 完整结构化提示词（含预设、角色锁、机位锁、声音层与设定卡约束）。"""
    return resolve_video_prompt(
        str(cfg.get("prompt") or ""),
        style_preset=str(cfg.get("stylePreset") or ""),
        character_lock=str(cfg.get("characterLock") or ""),
        camera_lock=str(cfg.get("cameraLock") or ""),
        sound_layer=str(cfg.get("soundLayer") or ""),
        has_character_sheet=has_character_sheet,
        negative_extra=str(cfg.get("negativeExtra") or ""),
    )


def _upload_file_and_wait(client: Any, file_path: Path, timeout_sec: float) -> tuple[str, str]:
    """上传参考图至 Gemini Files API 并轮询至 ACTIVE，返回 (uri, mime_type)。"""
    uploaded = client.files.upload(file=str(file_path))
    deadline = time.monotonic() + min(timeout_sec, 180.0)
    while getattr(uploaded, "state", None) and getattr(uploaded.state, "name", str(uploaded.state)) == "PROCESSING":
        if time.monotonic() > deadline:
            raise TimeoutError(f"上传参考图至 Gemini Files API 超时：{file_path}")
        time.sleep(2.0)
        uploaded = client.files.get(name=uploaded.name)
    state_name = getattr(getattr(uploaded, "state", None), "name", str(getattr(uploaded, "state", "")))
    if state_name == "FAILED":
        raise RuntimeError(f"上传参考图至 Gemini Files API 失败：{file_path}")
    mime_type = getattr(uploaded, "mime_type", None) or mimetypes.guess_type(str(file_path))[0] or "image/png"
    return str(uploaded.uri), str(mime_type)


def _generate_via_gemini(
    cfg: dict[str, Any],
    out_path: Path,
    ref_image: Path | None,
    character_sheet: Path | None = None,
    extra_refs: list[Path] | None = None,
) -> Path:
    """通过官方 google-genai SDK 调用 Google 视频模型（默认 gemini-omni-1.2-flash，支持多图参考，兼容 veo-*）。"""
    _load_dotenv_files()
    api_key_env = str(cfg.get("apiKeyEnv") or "GEMINI_API_KEY").strip()
    api_key = os.environ.get(api_key_env, "").strip() or os.environ.get("GOOGLE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            f"使用 provider='gemini' 需要配置 {api_key_env}（可在项目根目录 .env 文件或系统环境变量中设置）"
        )

    try:
        from google import genai  # type: ignore[import-not-found]
        from google.genai import types  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("未安装官方 google-genai SDK，请执行：pip install -U google-genai") from exc

    model = str(cfg.get("model") or DEFAULT_GEMINI_VIDEO_MODEL).strip()
    prompt = _build_resolved_prompt(cfg, has_character_sheet=character_sheet is not None)
    aspect_ratio = str(cfg.get("aspectRatio") or "9:16").strip()
    duration_sec = int(cfg.get("durationSec") or 8)
    resolution = str(cfg.get("resolution") or "720p").strip().lower()
    timeout_sec = float(cfg.get("timeoutSec") or DEFAULT_POLL_TIMEOUT_SEC)

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=int(timeout_sec * 1000)))

    # 分支 1：Veo 系列模型（如 veo-3.1-generate-001）走 models.generate_videos
    if model.lower().startswith("veo"):
        source_kwargs: dict[str, Any] = {"prompt": prompt}
        if ref_image is not None:
            source_kwargs["image"] = types.Image.from_file(location=str(ref_image))
        operation = client.models.generate_videos(
            model=model,
            source=types.GenerateVideosSource(**source_kwargs),
            config=types.GenerateVideosConfig(
                number_of_videos=1,
                aspect_ratio=aspect_ratio,
                duration_seconds=duration_sec,
            ),
        )
        deadline = time.monotonic() + timeout_sec
        while not operation.done:
            if time.monotonic() > deadline:
                raise TimeoutError(f"Google Veo 视频生成超时（>{timeout_sec}s）")
            time.sleep(DEFAULT_POLL_INTERVAL_SEC)
            operation = client.operations.get(operation)
        resp = getattr(operation, "response", None)
        videos = getattr(resp, "generated_videos", None) or []
        if not videos:
            raise RuntimeError(f"Google Veo 未返回视频对象：{operation}")
        video_obj = videos[0].video
        video_bytes = client.files.download(file=video_obj)
        out_path.write_bytes(video_bytes)
        return out_path

    # 分支 2：官方默认 Gemini Omni 1.2 Flash（Interactions API，支持 3s~15s、360p~4k、9:16/16:9 与多参考图）
    if resolution not in VALID_GEMINI_RESOLUTIONS:
        raise ValueError(f"不支持的 resolution '{resolution}'，可选：{VALID_GEMINI_RESOLUTIONS}")

    input_parts: list[dict[str, Any]] = []
    ref_notes: list[str] = []
    img_idx = 0
    if ref_image is not None:
        img_uri, img_mime = _upload_file_and_wait(client, ref_image, timeout_sec)
        input_parts.append({"type": "image", "uri": img_uri, "mime_type": img_mime})
        img_idx += 1
        ref_notes.append(f"Use image #{img_idx} strictly as the starting frame (frame 0).")

    if character_sheet is not None:
        sheet_uri, sheet_mime = _upload_file_and_wait(client, character_sheet, timeout_sec)
        input_parts.append({"type": "image", "uri": sheet_uri, "mime_type": sheet_mime})
        img_idx += 1
        ref_notes.append(
            f"Use image #{img_idx} strictly as a character identity/outfit turnaround sheet reference "
            "(do not render split panels, grids, or color swatches)."
        )

    for extra in extra_refs or []:
        ex_uri, ex_mime = _upload_file_and_wait(client, extra, timeout_sec)
        input_parts.append({"type": "image", "uri": ex_uri, "mime_type": ex_mime})
        img_idx += 1
        ref_notes.append(f"Use image #{img_idx} as visual pose/outfit/style reference.")

    prompt_text = prompt
    if ref_notes:
        prompt_text = "\n".join(ref_notes) + "\n" + prompt_text

    input_parts.append({"type": "text", "text": prompt_text})

    response_format: dict[str, Any] = {
        "type": "video",
        "delivery": "uri",
        "aspect_ratio": aspect_ratio if aspect_ratio in ("16:9", "9:16") else "9:16",
        "duration": max(3, min(15, duration_sec)),
        "resolution": resolution,
    }

    interaction = client.interactions.create(
        model=model,
        input=input_parts,
        response_format=response_format,
    )
    output_video = getattr(interaction, "output_video", None)
    video_uri = getattr(output_video, "uri", None) if output_video else None
    if not video_uri:
        raise RuntimeError(f"Gemini Omni 视频生成未返回有效视频 URI：{interaction}")

    video_bytes = client.files.download(file=video_uri)
    out_path.write_bytes(video_bytes)
    return out_path


def _generate_via_openai_compat(
    cfg: dict[str, Any],
    out_path: Path,
    ref_image: Path | None,
    character_sheet: Path | None = None,
    extra_refs: list[Path] | None = None,
) -> Path:
    """通过标准 HTTP JSON 接口调用第三方视频生成网关（支持返回 video_url 或 b64_json）。"""
    _load_dotenv_files()
    base_url = str(cfg.get("baseUrl") or "").strip()
    if not base_url:
        raise ValueError("provider='openai_compat' 必须配置 baseUrl")

    api_key_env = str(cfg.get("apiKeyEnv") or "VIDEO_GEN_API_KEY").strip()
    api_key = os.environ.get(api_key_env, "").strip()
    if not api_key:
        raise RuntimeError(f"使用 provider='openai_compat' 需要设置环境变量 {api_key_env}")

    resolved_prompt = _build_resolved_prompt(cfg, has_character_sheet=character_sheet is not None)
    payload: dict[str, Any] = {
        "model": str(cfg.get("model") or "video-gen"),
        "prompt": resolved_prompt,
        "duration": int(cfg.get("durationSec") or 5),
        "aspect_ratio": str(cfg.get("aspectRatio") or "9:16"),
    }
    if ref_image is not None:
        raw_b64 = base64.b64encode(ref_image.read_bytes()).decode("ascii")
        payload["image_base64"] = raw_b64

    ref_b64_list: list[str] = []
    if character_sheet is not None:
        ref_b64_list.append(base64.b64encode(character_sheet.read_bytes()).decode("ascii"))
    for extra in extra_refs or []:
        ref_b64_list.append(base64.b64encode(extra.read_bytes()).decode("ascii"))
    if ref_b64_list:
        payload["reference_images_base64"] = ref_b64_list

    req = urllib.request.Request(
        base_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    timeout = float(cfg.get("timeoutSec") or 180.0)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    video_url = data.get("video_url") or data.get("url")
    b64_data = data.get("b64_json")
    if not video_url and not b64_data and isinstance(data.get("data"), list) and data["data"]:
        first = data["data"][0]
        if isinstance(first, dict):
            video_url = first.get("url") or first.get("video_url")
            b64_data = first.get("b64_json")

    if video_url:
        urllib.request.urlretrieve(str(video_url), str(out_path))
        return out_path
    if b64_data:
        out_path.write_bytes(base64.b64decode(str(b64_data)))
        return out_path
    raise RuntimeError(f"视频生成网关未返回可用视频地址或 base64 数据：{data}")


def _generate_via_command(
    cfg: dict[str, Any],
    out_path: Path,
    ref_image: Path | None,
    spec_dir: Path,
    character_sheet: Path | None = None,
) -> Path:
    """通过自定义本地命令生成视频（适配本地 ComfyUI / Wan2.1 / 自定义脚本，全路径纯 ASCII）。"""
    template = str(cfg.get("command") or "").strip()
    if not template:
        raise ValueError("provider='command' 必须配置 command 模板字符串")

    prompt = _build_resolved_prompt(cfg, has_character_sheet=character_sheet is not None)
    aspect_ratio = str(cfg.get("aspectRatio") or "9:16").strip()
    duration = str(cfg.get("durationSec") or 5)
    image_arg = str(ref_image) if ref_image else ""
    sheet_arg = str(character_sheet) if character_sheet else ""

    # 使用参数安全替换，避免 prompt 中包含特殊引号破坏命令解析
    tokens = shlex.split(template, posix=(os.name != "nt"))
    resolved_cmd = [
        tok.replace("{prompt}", prompt)
        .replace("{image}", image_arg)
        .replace("{character_sheet}", sheet_arg)
        .replace("{output}", str(out_path))
        .replace("{duration}", duration)
        .replace("{aspect_ratio}", aspect_ratio)
        for tok in tokens
    ]
    proc = subprocess.run(resolved_cmd, cwd=str(spec_dir), capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"自定义视频生成命令失败 (exit={proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}")
    if not out_path.is_file():
        raise FileNotFoundError(f"自定义视频生成命令执行完成，但未在预期路径产出文件：{out_path}")
    return out_path


def _generate_via_wiki3d(cfg: dict[str, Any], out_path: Path) -> Path:
    """调用本地 Wiki3D 确定性 Three.js 3D 导演引擎生成高清科普拆解视频片段（零 API 费用）。"""
    from .wiki3d_engine import render_wiki3d_clip

    topic = str(cfg.get("topic") or "").strip()
    if not topic:
        raise ValueError("provider='wiki3d' 必须配置 topic 字段（如 lockchamber / jet / ear）")

    res = render_wiki3d_clip(
        topic=topic,
        output_mp4=out_path,
        duration_sec=float(cfg.get("durationSec") or 6.0),
        aspect_ratio=str(cfg.get("aspectRatio") or "9:16"),
        width=int(cfg["width"]) if cfg.get("width") else None,
        height=int(cfg["height"]) if cfg.get("height") else None,
        fps=int(cfg.get("fps") or 30),
        shots=cfg.get("shots") if isinstance(cfg.get("shots"), list) else None,
        focus=str(cfg.get("focus") or ""),
        labels=cfg.get("labels") if isinstance(cfg.get("labels"), dict) else None,
        theme=str(cfg.get("theme") or "dark_lab"),
        initial_model_time=float(cfg.get("initialModelTime") or 0.0),
        orbit_deg=float(cfg.get("orbitDeg") if cfg.get("orbitDeg") is not None else 24.0),
        global_zoom=float(cfg.get("globalZoom") or 1.0),
        offset_x=float(cfg.get("offsetX") or 0.0),
        offset_y=float(cfg["offsetY"]) if cfg.get("offsetY") is not None else None,
        show_phase_badge=bool(cfg.get("showPhaseBadge", False)),
        phase_labels=cfg.get("phaseLabels") if isinstance(cfg.get("phaseLabels"), list) else None,
        attribution_text=str(cfg.get("attributionText") or ""),
        allow_restricted=bool(cfg.get("allowRestricted", False)),
        wiki3d_dir=cfg.get("wiki3dDir") or None,
    )
    return Path(res.output_path)


def ensure_generated_clip(cfg: dict[str, Any], spec_dir: Path, fallback_stem: str) -> Path:
    """按 videoGen 配置确保本地 MP4 片段就绪（优先命中本地缓存，未命中时调用对应后端生成）。"""
    provider = str(cfg.get("provider") or "").strip().lower()
    if provider not in ("gemini", "openai_compat", "command", "wiki3d"):
        raise ValueError(
            f"不支持的 videoGen.provider '{provider}'，可选：gemini / openai_compat / command / wiki3d"
        )

    prompt = str(cfg.get("prompt") or "").strip()
    if not prompt and provider not in ("command", "wiki3d"):
        raise ValueError("videoGen.prompt 不能为空")

    out_path = _resolve_output_path(cfg, spec_dir, fallback_stem)
    force = bool(cfg.get("force", False))
    if out_path.is_file() and out_path.stat().st_size > 0 and not force:
        return out_path

    if provider == "wiki3d":
        return _generate_via_wiki3d(cfg, out_path)

    ref_image, character_sheet, extra_refs = _resolve_all_ref_images(cfg, spec_dir)
    if provider == "gemini":
        return _generate_via_gemini(cfg, out_path, ref_image, character_sheet=character_sheet, extra_refs=extra_refs)
    if provider == "openai_compat":
        return _generate_via_openai_compat(cfg, out_path, ref_image, character_sheet=character_sheet, extra_refs=extra_refs)
    return _generate_via_command(cfg, out_path, ref_image, spec_dir, character_sheet=character_sheet)
