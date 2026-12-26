"""路线 A：可插拔 AI 视频生成适配器与视频流元信息探测模块。

支持 3 种可插拔视频生成后端（在 spec.json 的 slide.videoGen 中声明，带本地缓存防重复计费）：
1. gemini        : 调用 Google Gemini / Veo 视频生成 SDK（google-genai，支持 T2V 与首帧 I2V）
2. openai_compat : 调用标准 HTTP JSON 兼容网关（返回 video_url / data[0].url / b64_json）
3. command       : 调用任意本地命令或脚本（如本地 ComfyUI、Wan2.1、自定义 CLI，支持模板变量）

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
import subprocess
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
    """解析 AI 生成视频的本地缓存保存路径（相同提示词自动命中缓存避免重复计费）。"""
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
                    "image": cfg.get("image"),
                    "model": cfg.get("model"),
                    "aspectRatio": cfg.get("aspectRatio"),
                    "durationSec": cfg.get("durationSec"),
                },
                sort_keys=True,
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()[:10]
        out_path = (spec_dir / "assets" / "generated_clips" / f"{fallback_stem}-{digest}.mp4").resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    return out_path


def _resolve_ref_image(cfg: dict[str, Any], spec_dir: Path) -> Path | None:
    """解析可选首帧参考图（用于图生视频 I2V 保持多镜头角色一致性）。"""
    raw_img = str(cfg.get("image") or "").strip()
    if not raw_img:
        return None
    p = Path(raw_img)
    src = p if p.is_absolute() else (spec_dir / p).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"videoGen 首帧参考图不存在：{src}")
    return src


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


def _generate_via_gemini(cfg: dict[str, Any], out_path: Path, ref_image: Path | None) -> Path:
    """通过官方 google-genai SDK 调用 Google 视频模型（默认 gemini-omni-1.2-flash，兼容 veo-*）。"""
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
    prompt = resolve_video_prompt(
        str(cfg.get("prompt") or ""),
        style_preset=str(cfg.get("stylePreset") or ""),
        character_lock=str(cfg.get("characterLock") or ""),
    )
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

    # 分支 2：官方默认 Gemini Omni 1.2 Flash（Interactions API，支持 3s~15s、360p~4k、9:16/16:9）
    if resolution not in VALID_GEMINI_RESOLUTIONS:
        raise ValueError(f"不支持的 resolution '{resolution}'，可选：{VALID_GEMINI_RESOLUTIONS}")

    input_parts: list[dict[str, Any]] = []
    prompt_text = prompt
    if ref_image is not None:
        img_uri, img_mime = _upload_file_and_wait(client, ref_image, timeout_sec)
        input_parts.append({"type": "image", "uri": img_uri, "mime_type": img_mime})
        if "first frame" not in prompt_text.lower() and "starting frame" not in prompt_text.lower():
            prompt_text = f"{prompt_text}. Use this image as the starting frame."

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


def _generate_via_openai_compat(cfg: dict[str, Any], out_path: Path, ref_image: Path | None) -> Path:
    """通过标准 HTTP JSON 接口调用第三方视频生成网关（支持返回 video_url 或 b64_json）。"""
    _load_dotenv_files()
    base_url = str(cfg.get("baseUrl") or "").strip()
    if not base_url:
        raise ValueError("provider='openai_compat' 必须配置 baseUrl")

    api_key_env = str(cfg.get("apiKeyEnv") or "VIDEO_GEN_API_KEY").strip()
    api_key = os.environ.get(api_key_env, "").strip()
    if not api_key:
        raise RuntimeError(f"使用 provider='openai_compat' 需要设置环境变量 {api_key_env}")

    resolved_prompt = resolve_video_prompt(
        str(cfg.get("prompt") or ""),
        style_preset=str(cfg.get("stylePreset") or ""),
        character_lock=str(cfg.get("characterLock") or ""),
    )
    payload: dict[str, Any] = {
        "model": str(cfg.get("model") or "video-gen"),
        "prompt": resolved_prompt,
        "duration": int(cfg.get("durationSec") or 5),
        "aspect_ratio": str(cfg.get("aspectRatio") or "9:16"),
    }
    if ref_image is not None:
        raw_b64 = base64.b64encode(ref_image.read_bytes()).decode("ascii")
        payload["image_base64"] = raw_b64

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


def _generate_via_command(cfg: dict[str, Any], out_path: Path, ref_image: Path | None, spec_dir: Path) -> Path:
    """通过自定义本地命令生成视频（适配本地 ComfyUI / Wan2.1 / 自定义脚本）。"""
    template = str(cfg.get("command") or "").strip()
    if not template:
        raise ValueError("provider='command' 必须配置 command 模板字符串")

    prompt = resolve_video_prompt(
        str(cfg.get("prompt") or ""),
        style_preset=str(cfg.get("stylePreset") or ""),
        character_lock=str(cfg.get("characterLock") or ""),
    )
    aspect_ratio = str(cfg.get("aspectRatio") or "9:16").strip()
    duration = str(cfg.get("durationSec") or 5)
    image_arg = str(ref_image) if ref_image else ""

    # 使用参数安全替换，避免 prompt 中包含特殊引号破坏命令解析
    tokens = shlex.split(template, posix=(os.name != "nt"))
    resolved_cmd = [
        tok.replace("{prompt}", prompt)
        .replace("{image}", image_arg)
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


def ensure_generated_clip(cfg: dict[str, Any], spec_dir: Path, fallback_stem: str) -> Path:
    """按 videoGen 配置确保本地 MP4 片段就绪（优先命中本地缓存，未命中时调用对应后端生成）。"""
    provider = str(cfg.get("provider") or "").strip().lower()
    if provider not in ("gemini", "openai_compat", "command"):
        raise ValueError(f"不支持的 videoGen.provider '{provider}'，可选：gemini / openai_compat / command")

    prompt = str(cfg.get("prompt") or "").strip()
    if not prompt and provider != "command":
        raise ValueError("videoGen.prompt 不能为空")

    out_path = _resolve_output_path(cfg, spec_dir, fallback_stem)
    force = bool(cfg.get("force", False))
    if out_path.is_file() and out_path.stat().st_size > 0 and not force:
        return out_path

    ref_image = _resolve_ref_image(cfg, spec_dir)
    if provider == "gemini":
        return _generate_via_gemini(cfg, out_path, ref_image)
    if provider == "openai_compat":
        return _generate_via_openai_compat(cfg, out_path, ref_image)
    return _generate_via_command(cfg, out_path, ref_image, spec_dir)
