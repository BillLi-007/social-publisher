"""Cloudflare Workers AI 生图客户端（支持 FLUX.2 Klein 4B/9B、FLUX.2 Dev 等模型）。

使用方式：
  单张生图：
    python scripts/cf_image_gen.py --model 4b --width 768 --height 1344 --prompt "..." --out out.jpg
  图生图/编辑：
    python scripts/cf_image_gen.py --model 4b --input-image ref.jpg --prompt "..." --out out.jpg
  批量生图（JSON 数组，每项含 prompt/out，可选 model/width/height/steps/seed/input_images）：
    python scripts/cf_image_gen.py --batch jobs.json --delay 1.5
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import logging
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from PIL import Image

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("cf_image_gen")

MODEL_ALIASES: dict[str, str] = {
    "4b": "@cf/black-forest-labs/flux-2-klein-4b",
    "9b": "@cf/black-forest-labs/flux-2-klein-9b",
    "dev": "@cf/black-forest-labs/flux-2-dev",
    "schnell": "@cf/black-forest-labs/flux-1-schnell",
}

MULTIPART_MODELS: set[str] = {
    "@cf/black-forest-labs/flux-2-klein-4b",
    "@cf/black-forest-labs/flux-2-klein-9b",
    "@cf/black-forest-labs/flux-2-dev",
}


@dataclass(frozen=True)
class GenerateRequest:
    """单次生图请求参数。"""

    prompt: str
    out_path: Path
    model: str = "4b"
    width: int = 768
    height: int = 1344
    steps: int | None = None
    seed: int | None = None
    input_images: tuple[Path, ...] = ()
    quality: int = 94


def resolve_model_id(model: str) -> str:
    """将模型简写解析为 Cloudflare Workers AI 完整模型 ID。"""
    key = model.strip().lower()
    return MODEL_ALIASES.get(key, model.strip())


def load_credentials(env_path: Path | None = None) -> tuple[str, str]:
    """从 .env 与环境变量加载 Cloudflare Account ID 和 API Token。"""
    dotenv_file = env_path or (Path(__file__).resolve().parent.parent / ".env")
    if dotenv_file.exists():
        load_dotenv(dotenv_file, override=False)

    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        raise RuntimeError(
            "缺少 Cloudflare 凭据：请在 .env 中配置 CLOUDFLARE_ACCOUNT_ID 与 CLOUDFLARE_API_TOKEN"
        )
    return account_id, api_token


def _decode_image_bytes(resp: requests.Response) -> bytes:
    """从 Workers AI 响应中提取原始图像字节（兼容 JSON base64 与直接二进制返回）。"""
    content_type = resp.headers.get("Content-Type", "").lower()
    if content_type.startswith("image/"):
        return resp.content

    payload = resp.json()
    if not payload.get("success", True):
        raise RuntimeError(f"Cloudflare API 返回失败: {payload.get('errors') or payload}")

    result = payload.get("result")
    b64_image = result.get("image") if isinstance(result, dict) else None
    if not b64_image or not isinstance(b64_image, str):
        raise RuntimeError(f"响应中未找到 image 字段: {list(payload.keys())}")
    return base64.b64decode(b64_image)


def _save_image(raw_bytes: bytes, out_path: Path, quality: int = 94) -> tuple[int, int]:
    """校验并保存图像到目标路径，返回 (width, height)。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(io.BytesIO(raw_bytes)) as img:
        width, height = img.size
        suffix = out_path.suffix.lower()
        if suffix in {".jpg", ".jpeg"}:
            img.convert("RGB").save(out_path, format="JPEG", quality=quality, subsampling=0)
        elif suffix == ".webp":
            img.save(out_path, format="WEBP", quality=quality)
        else:
            img.save(out_path, format="PNG")
    return width, height


def generate_image(
    req: GenerateRequest,
    account_id: str,
    api_token: str,
    timeout_sec: int = 120,
    max_retries: int = 3,
) -> dict[str, Any]:
    """调用 Cloudflare Workers AI 生成单张图像并落盘。"""
    model_id = resolve_model_id(req.model)
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model_id}"
    headers = {"Authorization": f"Bearer {api_token}"}

    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        started = time.perf_counter()
        try:
            if model_id in MULTIPART_MODELS:
                # Workers AI 的 FLUX.2 系列要求使用 multipart/form-data 提交
                files: list[tuple[str, Any]] = [
                    ("prompt", (None, req.prompt)),
                    ("width", (None, str(req.width))),
                    ("height", (None, str(req.height))),
                ]
                if req.steps is not None:
                    files.append(("steps", (None, str(req.steps))))
                if req.seed is not None:
                    files.append(("seed", (None, str(req.seed))))

                opened_handles = []
                try:
                    for idx, img_path in enumerate(req.input_images):
                        fh = img_path.open("rb")
                        opened_handles.append(fh)
                        files.append((f"input_image_{idx}", (img_path.name, fh, "application/octet-stream")))
                    resp = requests.post(url, headers=headers, files=files, timeout=timeout_sec)
                finally:
                    for fh in opened_handles:
                        fh.close()
            else:
                body: dict[str, Any] = {
                    "prompt": req.prompt,
                    "width": req.width,
                    "height": req.height,
                }
                if req.steps is not None:
                    body["steps"] = req.steps
                if req.seed is not None:
                    body["seed"] = req.seed
                resp = requests.post(url, headers=headers, json=body, timeout=timeout_sec)

            if resp.status_code in {429, 500, 502, 503, 504}:
                snippet = resp.text[:300]
                raise RuntimeError(f"HTTP {resp.status_code} 暂时不可用: {snippet}")

            if resp.status_code >= 400:
                raise ValueError(f"HTTP {resp.status_code} 请求被拒绝: {resp.text[:500]}")

            raw_bytes = _decode_image_bytes(resp)
            actual_w, actual_h = _save_image(raw_bytes, req.out_path, quality=req.quality)
            elapsed = round(time.perf_counter() - started, 2)
            size_kb = round(req.out_path.stat().st_size / 1024, 1)
            logger.info(
                "生成成功 [%s] %dx%d (%.1f KB, %.2fs) -> %s",
                model_id.split("/")[-1],
                actual_w,
                actual_h,
                size_kb,
                elapsed,
                req.out_path,
            )
            return {
                "ok": True,
                "model": model_id,
                "out": str(req.out_path),
                "width": actual_w,
                "height": actual_h,
                "size_kb": size_kb,
                "elapsed_sec": elapsed,
            }
        except ValueError:
            # 4xx 业务/参数错误不重试，直接抛出
            raise
        except Exception as exc:
            last_error = exc
            if attempt < max_retries:
                backoff = min(2**attempt, 10)
                logger.warning("第 %d/%d 次调用失败（%s），%ds 后重试...", attempt, max_retries, exc, backoff)
                time.sleep(backoff)

    raise RuntimeError(f"生图失败（已重试 {max_retries} 次）: {last_error}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Cloudflare Workers AI 生图脚本")
    parser.add_argument("--model", default="4b", help="模型简写（4b/9b/dev/schnell）或完整模型 ID")
    parser.add_argument("--prompt", help="单张生图提示词")
    parser.add_argument("--out", help="单张输出文件路径")
    parser.add_argument("--width", type=int, default=768, help="输出宽度（像素）")
    parser.add_argument("--height", type=int, default=1344, help="输出高度（像素）")
    parser.add_argument("--steps", type=int, default=None, help="采样步数（可选）")
    parser.add_argument("--seed", type=int, default=None, help="随机种子（可选）")
    parser.add_argument(
        "--input-image",
        action="append",
        default=[],
        help="参考图路径（可重复传多个用于图生图编辑）",
    )
    parser.add_argument("--batch", help="批量任务 JSON 文件路径")
    parser.add_argument("--delay", type=float, default=1.5, help="批量模式每张间隔秒数")
    parser.add_argument("--skip-existing", action="store_true", help="输出文件已存在时跳过")
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    account_id, api_token = load_credentials()

    jobs: list[GenerateRequest] = []
    if args.batch:
        raw_jobs = json.loads(Path(args.batch).read_text(encoding="utf-8"))
        if not isinstance(raw_jobs, list):
            raise ValueError("批量 JSON 顶层必须是数组")
        for item in raw_jobs:
            jobs.append(
                GenerateRequest(
                    prompt=item["prompt"],
                    out_path=Path(item["out"]),
                    model=item.get("model", args.model),
                    width=int(item.get("width", args.width)),
                    height=int(item.get("height", args.height)),
                    steps=item.get("steps", args.steps),
                    seed=item.get("seed", args.seed),
                    input_images=tuple(Path(p) for p in item.get("input_images", [])),
                )
            )
    else:
        if not args.prompt or not args.out:
            raise ValueError("单张模式必须提供 --prompt 和 --out")
        jobs.append(
            GenerateRequest(
                prompt=args.prompt,
                out_path=Path(args.out),
                model=args.model,
                width=args.width,
                height=args.height,
                steps=args.steps,
                seed=args.seed,
                input_images=tuple(Path(p) for p in args.input_image),
            )
        )

    results: list[dict[str, Any]] = []
    for idx, job in enumerate(jobs):
        if args.skip_existing and job.out_path.exists():
            logger.info("已存在，跳过: %s", job.out_path)
            results.append({"ok": True, "skipped": True, "out": str(job.out_path)})
            continue
        res = generate_image(job, account_id, api_token)
        results.append(res)
        if idx < len(jobs) - 1 and args.delay > 0:
            time.sleep(args.delay)

    print(json.dumps({"total": len(results), "results": results}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as err:
        logger.error("%s", err)
        raise SystemExit(1)
