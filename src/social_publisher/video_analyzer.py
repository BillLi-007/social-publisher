"""参考视频机器取证与拉片分析引擎（analyze-video）。

吸收“先量硬数，再写提示词/编排时间轴”的工程方法论，服务任意视频模型与本地 Remotion 卡点：
1. ffprobe 精测画幅、帧率、精确时长与音视频流规格；
2. ffmpeg 自动切镜检测（scene > threshold）与按单段上限（如 8s / 10s / 15s）智能拆段；
3. 提取纯 ASCII 安全命名的干净首帧（自动跳过黑屏）及每段起点 ±0.08s 候选帧（避开眨眼与运动糊）；
4. 输出 2fps 带时间戳 Contact Sheet + 叠加 10% 百分比刻度坐标网格的关键帧图与总览图；
5. 导出 16k 单声道 WAV 音轨，纯 Python 零额外依赖估算 BPM 与强拍能量峰值时间戳；
6. 可选一键输出带节拍与分段骨架的声明式 spec.json，并附版权与肖像合规红线提醒。
"""

from __future__ import annotations

import array
import json
import math
import re
import subprocess
import wave
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from .audio_pipeline import find_bundled_binary
from .video_qa import (
    draw_percent_grid,
    extract_frame_image,
    format_timestamp,
    generate_contact_sheet,
    is_dark_frame,
    load_font,
    probe_streams_detail,
)

_SCENE_PTS_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")

COMPLIANCE_NOTICE = (
    "合规提醒：本取证报告仅用于镜头结构/节奏/运镜学习、自有素材优化或原创角色/产品结构迁移。"
    "严禁去平台水印搬运或未经授权复刻他人肖像商用；对外发布前请确认素材与肖像授权并如实勾选 ai_disclosure。"
)


def _detect_scene_cuts(
    video_path: Path,
    ffmpeg_bin: str,
    *,
    threshold: float = 0.35,
    min_gap_sec: float = 0.45,
) -> list[float]:
    """用 ffmpeg scene 滤镜探测硬切镜头切换时间点（秒），并过滤过近误报。"""
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-i",
            str(video_path),
            "-vf",
            f"select='gt(scene,{threshold:.3f})',showinfo",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    raw_times = [round(float(m.group(1)), 3) for m in _SCENE_PTS_RE.finditer(proc.stderr or "")]
    cuts: list[float] = []
    for ts in sorted(raw_times):
        if ts < min_gap_sec:
            continue
        if cuts and ts - cuts[-1] < min_gap_sec:
            continue
        cuts.append(ts)
    return cuts


def _plan_segments(
    duration_sec: float,
    scene_cuts: list[float],
    *,
    max_seg_sec: float = 10.0,
) -> list[dict[str, Any]]:
    """根据切镜点与单段时长上限规划拆段方案（优先沿切镜点拆分，单镜超长则均分并标记尾帧接续）。"""
    safe_dur = max(0.1, round(duration_sec, 3))
    limit = max(2.0, float(max_seg_sec))
    valid_cuts = [c for c in scene_cuts if 0.4 <= c <= safe_dur - 0.4]

    # 先按自然切镜点形成原子镜头区间
    boundaries = [0.0, *valid_cuts, safe_dur]
    raw_shots: list[tuple[float, float, bool]] = []
    for idx in range(len(boundaries) - 1):
        start_s = boundaries[idx]
        end_s = boundaries[idx + 1]
        is_hard_cut_start = idx > 0
        raw_shots.append((start_s, end_s, is_hard_cut_start))

    segments: list[dict[str, Any]] = []
    for start_s, end_s, is_hard_cut_start in raw_shots:
        shot_dur = end_s - start_s
        if shot_dur <= limit + 0.05:
            segments.append(
                {
                    "index": len(segments) + 1,
                    "start_sec": round(start_s, 3),
                    "end_sec": round(end_s, 3),
                    "duration_sec": round(shot_dur, 3),
                    "boundary_type": "hard_cut" if is_hard_cut_start else "video_start",
                    "chain_from_prev_tail": False,
                }
            )
            continue

        # 单一连续镜头超过单段上限时均匀拆分，第 2 子段起建议用上段末帧接续防漂移
        parts = max(2, int(math.ceil(shot_dur / limit)))
        part_dur = shot_dur / parts
        for sub_idx in range(parts):
            sub_start = start_s + sub_idx * part_dur
            sub_end = end_s if sub_idx == parts - 1 else start_s + (sub_idx + 1) * part_dur
            segments.append(
                {
                    "index": len(segments) + 1,
                    "start_sec": round(sub_start, 3),
                    "end_sec": round(sub_end, 3),
                    "duration_sec": round(sub_end - sub_start, 3),
                    "boundary_type": (
                        "same_shot_split"
                        if sub_idx > 0
                        else ("hard_cut" if is_hard_cut_start else "video_start")
                    ),
                    "chain_from_prev_tail": sub_idx > 0,
                }
            )

    return segments


def _extract_clean_frame_near(
    video_path: Path,
    target_sec: float,
    duration_sec: float,
    out_png: Path,
    ffmpeg_bin: str,
    *,
    max_shift_sec: float = 1.2,
    step_sec: float = 0.15,
) -> tuple[float, bool]:
    """在目标时间点附近提取非黑屏清晰帧并保存为纯 ASCII PNG，返回 (实际秒数, 是否规避了黑屏)。"""
    clamped = min(max(0.0, target_sec), max(0.0, duration_sec - 0.04))
    probe_offsets = [0.0]
    offset = step_sec
    while offset <= max_shift_sec + 1e-6:
        probe_offsets.append(offset)
        offset += step_sec

    fallback_img: Image.Image | None = None
    fallback_ts = clamped
    for idx, delta in enumerate(probe_offsets):
        cand_ts = round(min(max(0.0, clamped + delta), max(0.0, duration_sec - 0.04)), 3)
        img = extract_frame_image(video_path, cand_ts, ffmpeg_bin)
        if img is None:
            continue
        if fallback_img is None:
            fallback_img = img
            fallback_ts = cand_ts
        if not is_dark_frame(img):
            out_png.parent.mkdir(parents=True, exist_ok=True)
            img.save(out_png, format="PNG")
            return cand_ts, idx > 0

    if fallback_img is not None:
        out_png.parent.mkdir(parents=True, exist_ok=True)
        fallback_img.save(out_png, format="PNG")
    return fallback_ts, False


def _extract_audio_and_analyze_rhythm(
    video_path: Path,
    wav_path: Path,
    ffmpeg_bin: str,
    *,
    has_audio: bool,
) -> dict[str, Any]:
    """导出 16k 单声道 WAV 并用纯 Python 能量包络自相关估算 BPM 与强拍峰值秒数。"""
    empty_res: dict[str, Any] = {
        "has_audio": False,
        "wav_path": "",
        "estimated_bpm": None,
        "beat_interval_sec": None,
        "audio_peaks": [],
        "mean_rms_db": -90.0,
    }
    if not has_audio:
        return empty_res

    wav_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(wav_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not wav_path.is_file():
        return empty_res

    with wave.open(str(wav_path), "rb") as wf:
        sample_rate = wf.getframerate() or 16000
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if len(raw) < 4:
        return {**empty_res, "has_audio": True, "wav_path": str(wav_path)}

    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
    if not samples:
        return {**empty_res, "has_audio": True, "wav_path": str(wav_path)}

    # 25ms 滑窗（40 fps 包络分辨率）计算 RMS 能量与 dB 序列
    hop = max(1, int(sample_rate * 0.025))
    rms_vals: list[float] = []
    db_vals: list[float] = []
    for start in range(0, len(samples), hop):
        chunk = samples[start : start + hop]
        if not chunk:
            continue
        sq_sum = 0.0
        for s in chunk:
            norm = s / 32768.0
            sq_sum += norm * norm
        rms = math.sqrt(sq_sum / len(chunk))
        rms_vals.append(rms)
        db_vals.append(20.0 * math.log10(max(rms, 1e-6)))

    if not rms_vals:
        return {**empty_res, "has_audio": True, "wav_path": str(wav_path)}

    mean_rms = sum(rms_vals) / len(rms_vals)
    mean_db = round(20.0 * math.log10(max(mean_rms, 1e-6)), 2)

    # 1. 检测强拍能量峰值（局部极大 + 高于全局均值 >= 3.5 dB + 最小间距 0.35s）
    hop_sec = hop / float(sample_rate)
    min_peak_gap_frames = max(1, int(round(0.35 / hop_sec)))
    peaks: list[dict[str, float]] = []
    last_peak_idx = -min_peak_gap_frames
    for idx in range(1, len(db_vals) - 1):
        boost = db_vals[idx] - mean_db
        if boost < 3.5 or db_vals[idx] < -42.0:
            continue
        if db_vals[idx] >= db_vals[idx - 1] and db_vals[idx] >= db_vals[idx + 1]:
            if idx - last_peak_idx >= min_peak_gap_frames:
                peaks.append(
                    {
                        "time_sec": round(idx * hop_sec, 2),
                        "rms_db": round(db_vals[idx], 2),
                        "boost_db": round(boost, 2),
                    }
                )
                last_peak_idx = idx

    # 2. 基于正能量增量（onset strength）做自相关，估算 [70, 180] BPM 主节拍
    estimated_bpm: int | None = None
    beat_interval: float | None = None
    if len(rms_vals) >= 40 and mean_rms > 0.005:
        onsets = [max(0.0, rms_vals[i] - rms_vals[i - 1]) for i in range(1, len(rms_vals))]
        energy_sum = sum(onsets)
        if energy_sum > 1e-4:
            min_lag = max(4, int(round((60.0 / 180.0) / hop_sec)))
            max_lag = min(len(onsets) // 2, int(round((60.0 / 70.0) / hop_sec)))
            best_score = -1.0
            best_lag = 0
            for lag in range(min_lag, max_lag + 1):
                corr = 0.0
                limit_i = len(onsets) - lag
                for i in range(limit_i):
                    corr += onsets[i] * onsets[i + lag]
                norm_corr = corr / max(1, limit_i)
                if norm_corr > best_score:
                    best_score = norm_corr
                    best_lag = lag
            if best_lag > 0 and best_score > 0:
                raw_bpm = 60.0 / (best_lag * hop_sec)
                estimated_bpm = int(round(raw_bpm))
                beat_interval = round(60.0 / estimated_bpm, 3)

    # 只保留最强前 24 个峰值按时间排序，避免长视频 JSON 膨胀
    if len(peaks) > 24:
        top_peaks = sorted(peaks, key=lambda item: item["boost_db"], reverse=True)[:24]
        peaks = sorted(top_peaks, key=lambda item: item["time_sec"])

    return {
        "has_audio": True,
        "wav_path": str(wav_path),
        "estimated_bpm": estimated_bpm,
        "beat_interval_sec": beat_interval,
        "audio_peaks": peaks,
        "mean_rms_db": mean_db,
    }


def _build_grid_keyframe_pack(
    video_path: Path,
    out_dir: Path,
    *,
    duration_sec: float,
    segments: list[dict[str, Any]],
    grid_frames: int,
    ffmpeg_bin: str,
) -> tuple[list[dict[str, Any]], str]:
    """抽取关键帧叠加 10% 坐标网格，分别落盘单帧 PNG 并合成总览图 grid_overview.png。"""
    target_count = max(2, min(8, int(grid_frames)))
    candidate_ts: list[float] = [0.05]
    for seg in segments:
        start_s = float(seg["start_sec"])
        if start_s > 0.2:
            candidate_ts.append(round(min(duration_sec - 0.08, start_s + 0.08), 2))
    # 若切镜点较少，均匀补足时间节点以便读取前中后段构图位移
    if len(candidate_ts) < target_count:
        for idx in range(1, target_count):
            t = round(min(duration_sec - 0.1, duration_sec * idx / target_count), 2)
            if all(abs(t - prev) >= 0.35 for prev in candidate_ts):
                candidate_ts.append(t)
    selected_ts = sorted(candidate_ts)[:target_count]

    grid_items: list[dict[str, Any]] = []
    overview_tiles: list[tuple[float, Image.Image]] = []
    for idx, ts in enumerate(selected_ts, start=1):
        img = extract_frame_image(video_path, ts, ffmpeg_bin)
        if img is None:
            continue
        gridded = draw_percent_grid(img, divisions=10, show_labels=True)
        fname = f"grid_{idx:02d}_{ts:.2f}s.png"
        fpath = out_dir / fname
        gridded.save(fpath, format="PNG")
        grid_items.append({"index": idx, "timestamp_sec": ts, "path": str(fpath)})

        # 生成总览拼图缩略块
        tile_w = 420
        tile_h = max(160, int(round(tile_w * gridded.height / max(1, gridded.width))))
        overview_tiles.append((ts, gridded.resize((tile_w, tile_h), Image.Resampling.LANCZOS)))

    overview_path_str = ""
    if overview_tiles:
        cols = min(4, len(overview_tiles))
        rows = int(math.ceil(len(overview_tiles) / cols))
        tile_w, tile_h = overview_tiles[0][1].size
        pad = 16
        header_h = 62
        bar_h = 34
        sheet_w = pad + cols * (tile_w + pad)
        sheet_h = header_h + pad + rows * (tile_h + bar_h + pad)
        sheet = Image.new("RGB", (sheet_w, sheet_h), (15, 23, 42))
        draw = ImageDraw.Draw(sheet)
        title_font = load_font(20)
        badge_font = load_font(16)
        draw.text(
            (pad, 18),
            f"10% Coordinate Grid Keyframes  |  {video_path.name}  |  Viewer's Left/Right Perspective",
            fill=(248, 250, 252),
            font=title_font,
        )
        for idx, (ts, tile) in enumerate(overview_tiles):
            r = idx // cols
            c = idx % cols
            x = pad + c * (tile_w + pad)
            y = header_h + pad + r * (tile_h + bar_h + pad)
            sheet.paste(tile, (x, y))
            draw.rectangle((x, y, x + tile_w - 1, y + tile_h + bar_h - 1), outline=(71, 85, 105), width=2)
            draw.rectangle((x + 1, y + tile_h, x + tile_w - 2, y + tile_h + bar_h - 2), fill=(30, 41, 59))
            draw.text((x + 10, y + tile_h + 6), f"Grid #{idx + 1:02d}   {format_timestamp(ts)}", fill=(56, 189, 248), font=badge_font)
        ov_path = out_dir / "grid_overview.png"
        sheet.save(ov_path, format="PNG")
        overview_path_str = str(ov_path)

    return grid_items, overview_path_str


def _recommend_prompt_tier(duration_sec: float, scene_cuts: list[float], audio_peaks: list[dict[str, float]]) -> dict[str, Any]:
    """根据时长、切镜密度与强拍密度推荐写实提示词预设档位（微生理档 vs 强动词档）。"""
    if duration_sec <= 10.5 and len(scene_cuts) == 0 and len(audio_peaks) <= 4:
        return {
            "style_preset": "realistic_micro_portrait",
            "tier_label": "微生理档（近景/特写一镜到底，1200–3500 字）",
            "reason": "单镜无硬切且时长 ≤10s，适合把词权留给构图坐标、恒定锚点、光影微瑕疵与生理动作滞后链。",
        }
    return {
        "style_preset": "realistic_action_beat",
        "tier_label": "强动词档（多镜/卡点/全身动作/分段片，500–1200 字/段）",
        "reason": f"检出 {len(scene_cuts)} 处切镜、{len(audio_peaks)} 个强拍峰值、总长 {duration_sec:.2f}s，建议压紧单段字数，把词权留给肢体轨迹、切镜与节拍。",
    }


def _build_draft_spec(
    video_path: Path,
    streams: dict[str, Any],
    segments: list[dict[str, Any]],
    rhythm: dict[str, Any],
    tier_info: dict[str, Any],
    first_frame_rel: str,
    *,
    spec_template: str = "video_clip",
) -> dict[str, Any]:
    """基于机器取证结果自动生成可编辑的声明式 spec.json 骨架（支持 video_clip 与 cedar_bloom）。"""
    width = int(streams.get("width") or 1080)
    height = int(streams.get("height") or 1920)
    aspect_ratio = "16:9" if width > height else "9:16"
    composition = "Landscape169" if width > height else "XhsDeck916"
    bpm = rhythm.get("estimated_bpm")

    audio_cfg: dict[str, Any] = {
        "mode": "bgm" if rhythm.get("has_audio") else "silent",
        "bgmVolume": 0.65,
    }
    if bpm:
        audio_cfg["bpm"] = bpm
        audio_cfg["beatDivision"] = 1

    if spec_template == "cedar_bloom":
        slides = [
            {
                "kind": "cedar_bloom",
                "title": f"第 {seg['index']:02d} 幕",
                "subtitle": f"{seg['start_sec']:.2f}s - {seg['end_sec']:.2f}s",
                "image": first_frame_rel,
                "durationSec": round(max(1.2, float(seg["duration_sec"])), 2),
                "transition": "cut",
            }
            for seg in segments
        ]
    else:
        clips: list[dict[str, Any]] = []
        for idx, seg in enumerate(segments):
            clip_item: dict[str, Any] = {
                "durationSec": round(max(2.0, float(seg["duration_sec"])), 2),
                "chainFromPrevTail": bool(seg["chain_from_prev_tail"]),
                "videoGen": {
                    "provider": "gemini",
                    "stylePreset": tier_info["style_preset"],
                    "aspectRatio": aspect_ratio,
                    "durationSec": max(3, min(15, int(round(float(seg["duration_sec"]))))),
                    "cameraLock": "固定机位，禁数字变焦；所有左右方位以观看者视角为准；请结合 grid_overview.png 填入 10% 网格坐标",
                    "soundLayer": (
                        f"同风格 {bpm} BPM 纯节拍与真实环境底噪，无对白不对口型"
                        if bpm
                        else "轻柔真实环境底噪与细微呼吸声，明确无配乐、无对白"
                    ),
                    "prompt": f"第 {seg['index']} 段（{seg['start_sec']:.2f}s–{seg['end_sec']:.2f}s）：请结合 contact_sheet.png 补全逐秒物理动作时间轴，避免空洞形容词。",
                },
            }
            if idx == 0:
                clip_item["videoGen"]["image"] = first_frame_rel
            clips.append(clip_item)

        slides = [
            {
                "kind": "video_clip",
                "clipLayout": "full",
                "clipAudio": "mute",
                "characterLock": "请填入跨段逐字复用的原创角色外观、穿搭版型与 2~3 个恒定锚点（或搭配 characterSheet 角色设定卡）",
                "clips": clips,
            }
        ]

    return {
        "mode": "video",
        "title": f"参考拆解草案_{video_path.stem[:10]}",
        "content": "基于机器拉片取证生成的原创二创视频草案（请替换为合规原创文案并核对 ai_disclosure）。",
        "tags": ["AI视频创作", "分镜拆解", "视觉创意"],
        "ai_disclosure": "ai_generated",
        "video": {
            "composition": composition,
            "theme": "swiss_editorial",
            "audio": audio_cfg,
        },
        "slides": slides,
        "_analysis_meta": {
            "source_video": str(video_path),
            "compliance_notice": COMPLIANCE_NOTICE,
            "recommended_tier": tier_info,
        },
    }


def _render_markdown_report(result: dict[str, Any]) -> str:
    """将机器取证 JSON 渲染为供人类与 Agent 快速阅读的 Markdown 拆解速览。"""
    s = result["streams"]
    rhythm = result["rhythm"]
    tier = result["recommended_tier"]
    lines = [
        f"# 参考视频机器取证报告：{Path(result['source_video']).name}",
        "",
        f"> {COMPLIANCE_NOTICE}",
        "",
        "## 1. 实测硬数据（ffprobe）",
        f"- **画幅与帧率**：`{s['width']}×{s['height']}` / `{s['fps']} fps`（编码：`{s['video_codec']}`）",
        f"- **精确时长**：`{s['duration_sec']:.3f} s`（大小：`{s['size_mb']} MB`）",
        f"- **音频流**：`{'有 (' + s['audio_codec'] + ')' if s['has_audio'] else '无'}`",
        f"- **估算节拍**：`{rhythm['estimated_bpm']} BPM`（每拍约 `{rhythm['beat_interval_sec']} s`）"
        if rhythm.get("estimated_bpm")
        else "- **估算节拍**：未检出明显周期节拍（可能为安静人声/环境音或无音轨）",
        f"- **检出硬切镜点**：`{result['scene_cuts']}`（共 {len(result['scene_cuts'])} 处）",
        "",
        "## 2. 推荐提示词档位",
        f"- **推荐预设**：`{tier['style_preset']}`（{tier['tier_label']}）",
        f"- **判定依据**：{tier['reason']}",
        "",
        "## 3. 分段规划（单段上限 ≤ " + f"{result['max_seg_sec']}s）",
        "| 段号 | 起止秒数 | 时长 | 边界类型 | 建议尾帧接续 | 纯 ASCII 首帧 |",
        "|---:|---|---:|---|---|---|",
    ]
    for seg in result["segments"]:
        lines.append(
            f"| #{seg['index']:02d} | `{seg['start_sec']:.2f}s–{seg['end_sec']:.2f}s` | "
            f"`{seg['duration_sec']:.2f}s` | `{seg['boundary_type']}` | "
            f"`{'是' if seg['chain_from_prev_tail'] else '否'}` | `{Path(seg['start_frame']).name}` |"
        )

    peaks = rhythm.get("audio_peaks") or []
    if peaks:
        lines.extend(["", "## 4. 音频强拍能量峰值（卡点参考）"])
        peak_str = ", ".join(f"`{p['time_sec']:.2f}s (+{p['boost_db']:.1f}dB)`" for p in peaks[:12])
        lines.append(f"- 前 {min(12, len(peaks))} 处强拍：{peak_str}")

    lines.extend(
        [
            "",
            "## 5. 输出取证产物（均为纯 ASCII 文件名）",
            f"- 干净首帧：`{result['artifacts']['first_frame_clean']}`（黑屏自动规避：`{result['first_frame_shifted_from_black']}`）",
            f"- 抽帧 Contact Sheet：`{result['artifacts']['contact_sheet']}`",
            f"- 10% 百分比坐标网格总览：`{result['artifacts']['grid_overview']}`",
            f"- 16k 单声道音轨 WAV：`{result['artifacts']['audio_wav'] or '无'}`",
        ]
    )
    if result["artifacts"].get("draft_spec"):
        lines.append(f"- 声明式草案 Spec：`{result['artifacts']['draft_spec']}`")

    lines.extend(
        [
            "",
            "## 6. 下一步实操检查清单",
            "- [ ] 肉眼核验 `first_frame_clean.png` 与各段 `seg_XX_start.png`：无水印、无贴纸、无眨眼模糊（如有眨眼可改用同目录 `seg_XX_alt_minus/plus.png` 或用原创角色卡重新出干净首帧）；",
            "- [ ] 对照 `grid_overview.png` 读出头顶、眼线、肩线百分比坐标，区分「人在动」还是「相机在动」；",
            "- [ ] 方位描述统一声明「以观看者视角为准」，写清恒定锚点与显式声音层，杜绝“高级感/绝美/8K”等空词。",
        ]
    )
    return "\n".join(lines) + "\n"


def analyze_reference_video(
    video_path: str | Path,
    out_dir: str | Path,
    *,
    max_seg_sec: float = 10.0,
    scene_threshold: float = 0.35,
    sample_fps: float = 2.0,
    grid_frames: int = 4,
    emit_spec: bool = False,
    spec_template: str = "video_clip",
) -> dict[str, Any]:
    """对参考视频执行全量机器取证（流规格/切镜/BPM/10%网格/纯ASCII首帧/分段建议/可选spec草案）。"""
    vid = Path(video_path).resolve()
    if not vid.is_file():
        raise FileNotFoundError(f"待分析参考视频不存在：{vid}")

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    ffmpeg = find_bundled_binary("ffmpeg")
    ffprobe = find_bundled_binary("ffprobe")

    # 1. 流规格探测
    streams = probe_streams_detail(vid, ffprobe)
    duration = max(0.1, float(streams["duration_sec"] or 0.1))

    # 2. 切镜点探测与智能分段规划
    scene_cuts = _detect_scene_cuts(vid, ffmpeg, threshold=float(scene_threshold))
    segments = _plan_segments(duration, scene_cuts, max_seg_sec=float(max_seg_sec))

    # 3. 提取纯 ASCII 干净首帧（自动避开 0.00s 黑场）及各段起点/备选帧（避眨眼）
    first_frame_path = out_root / "first_frame_clean.png"
    first_ts, shifted_black = _extract_clean_frame_near(vid, 0.0, duration, first_frame_path, ffmpeg)

    frames_dir = out_root / "segment_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for seg in segments:
        idx = int(seg["index"])
        base_ts = float(seg["start_sec"])
        seg_png = frames_dir / f"seg_{idx:02d}_start.png"
        actual_ts, seg_shifted = _extract_clean_frame_near(vid, base_ts, duration, seg_png, ffmpeg, max_shift_sec=0.6)
        seg["start_frame"] = str(seg_png)
        seg["start_frame_ts"] = actual_ts
        seg["start_frame_shifted"] = seg_shifted

        # 导出 ±0.08s 备选帧，便于人工在眨眼或运动模糊时一键替换
        alt_frames: list[str] = []
        for label, delta in (("minus", -0.08), ("plus", 0.08)):
            alt_ts = round(min(max(0.0, actual_ts + delta), max(0.0, duration - 0.04)), 3)
            if abs(alt_ts - actual_ts) < 0.02:
                continue
            alt_img = extract_frame_image(vid, alt_ts, ffmpeg)
            if alt_img is not None:
                alt_path = frames_dir / f"seg_{idx:02d}_alt_{label}.png"
                alt_img.save(alt_path, format="PNG")
                alt_frames.append(str(alt_path))
        seg["alt_frames"] = alt_frames

    # 4. 生成 2fps Contact Sheet（复用 video_qa）
    contact_sheet_path = out_root / "contact_sheet.png"
    max_cs_frames = min(24, max(12, int(math.ceil(duration * max(0.5, sample_fps)))))
    generate_contact_sheet(
        vid,
        contact_sheet_path,
        cols=4,
        max_frames=max_cs_frames,
        tile_width=360,
        sample_fps=float(sample_fps),
        header_prefix="Reference Analysis Contact Sheet",
    )

    # 5. 生成 10% 百分比刻度网格关键帧图与总览图
    grid_dir = out_root / "grid_frames"
    grid_dir.mkdir(parents=True, exist_ok=True)
    grid_items, grid_overview_path = _build_grid_keyframe_pack(
        vid,
        grid_dir,
        duration_sec=duration,
        segments=segments,
        grid_frames=int(grid_frames),
        ffmpeg_bin=ffmpeg,
    )

    # 6. 导出 16k WAV 并估算 BPM 与强拍峰值
    wav_path = out_root / "audio_16k.wav"
    rhythm = _extract_audio_and_analyze_rhythm(
        vid,
        wav_path,
        ffmpeg,
        has_audio=bool(streams.get("has_audio")),
    )

    # 7. 自动推荐提示词档位 & 可选输出声明式 spec.json 草案
    tier_info = _recommend_prompt_tier(duration, scene_cuts, rhythm.get("audio_peaks") or [])
    draft_spec_path_str = ""
    if emit_spec:
        draft_spec = _build_draft_spec(
            vid,
            streams,
            segments,
            rhythm,
            tier_info,
            first_frame_rel="first_frame_clean.png",
            spec_template=spec_template,
        )
        draft_spec_path = out_root / "draft.spec.json"
        draft_spec_path.write_text(json.dumps(draft_spec, ensure_ascii=False, indent=2), encoding="utf-8")
        draft_spec_path_str = str(draft_spec_path)

    result: dict[str, Any] = {
        "ok": True,
        "source_video": str(vid),
        "out_dir": str(out_root),
        "max_seg_sec": float(max_seg_sec),
        "streams": streams,
        "scene_cuts": scene_cuts,
        "segments": segments,
        "first_frame_ts": first_ts,
        "first_frame_shifted_from_black": shifted_black,
        "rhythm": rhythm,
        "recommended_tier": tier_info,
        "grid_frames": grid_items,
        "artifacts": {
            "first_frame_clean": str(first_frame_path),
            "contact_sheet": str(contact_sheet_path),
            "grid_overview": grid_overview_path,
            "audio_wav": rhythm.get("wav_path") or "",
            "draft_spec": draft_spec_path_str,
        },
        "compliance_notice": COMPLIANCE_NOTICE,
    }

    analysis_json = out_root / "analysis.json"
    analysis_json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    report_md = out_root / "report.md"
    report_md.write_text(_render_markdown_report(result), encoding="utf-8")
    result["artifacts"]["analysis_json"] = str(analysis_json)
    result["artifacts"]["report_md"] = str(report_md)
    return result
