"""Wiki3D 确定性 3D 导演渲染引擎（Three.js WebGL2 + Playwright + FFmpeg）。

核心设计理念：
1. 绝不直接录屏原站点英文 UI，而是启动本地静态 HTTP 服务挂载外置 `~/.social-publisher/wiki3d/docs/`，
   并注入纯净中文导演渲染壳 `/__director.html`，直接 ESM 加载 `docs/<topic>/index.js`；
2. 利用 Wiki3D 场景 `world.update(t, focus, aspect)` 与 `world.view(focus, aspect)` 的纯确定性时间契约，
   按 `frame / fps` 离线逐帧步进渲染，零掉帧、零音画漂移、零视频大模型算力费；
3. 支持多机位平滑运镜（对数缩放 + 最短弧偏航 + 三次缓动）、中文 3D 锚点引线标注（自动避碰防裁切）、
   多套视觉底色（科研暗蓝 / 瑞士杂志纸底 / 午夜黑 / 透明通道），同时赋能：
   - `render_wiki3d_clip` ：输出 9:16 / 3:4 / 16:9 高清 H.264 MP4（无缝接入 `video_gen.py`）；
   - `render_wiki3d_still`：输出高清 3D 剖面 PNG（支持透明底与多点中文标注，供图卡混排）；
   - `render_wiki3d_webp` ：输出 3:4 流畅 3D 旋转/运转拆解动图 WEBP（≤ 10MB，适配小红书图文）。
"""

from __future__ import annotations

import functools
import http.server
import io
import json
import math
import os
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from PIL import Image

from .wiki3d_catalog import RESTRICTED_TOPICS, get_topic_info, resolve_wiki3d_dir

# 画幅到默认像素尺寸映射（宽高均保持偶数满足 H.264 yuv420p）
ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "3:4": (1080, 1440),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
    "4:3": (1440, 1080),
}

VALID_WIKI3D_THEMES = ("dark_lab", "swiss_paper", "midnight", "transparent")
MAX_WEBP_BYTES = 9_500_000  # 预留缓冲，严格低于小红书 10MB 动态图硬上限


@dataclass(frozen=True)
class Wiki3DRenderResult:
    """Wiki3D 渲染产物与渲染器诊断信息。"""

    output_path: str
    topic: str
    width: int
    height: int
    fps: float
    duration_sec: float
    frames: int
    renderer_info: str
    is_software_renderer: bool


def resolve_wiki3d_dimensions(
    aspect_ratio: str = "9:16",
    *,
    width: int | None = None,
    height: int | None = None,
) -> tuple[int, int]:
    """解析目标输出宽高，确保为 >=64 的偶数像素尺寸。"""
    if width and height:
        w = max(64, int(width))
        h = max(64, int(height))
    else:
        ratio = str(aspect_ratio or "9:16").strip()
        w, h = ASPECT_DIMENSIONS.get(ratio, (1080, 1920))
    # H.264 yuv420p 强制要求偶数尺寸
    w = w if w % 2 == 0 else w + 1
    h = h if h % 2 == 0 else h + 1
    return w, h


def normalize_wiki3d_shots(
    shots: list[dict[str, Any]] | None,
    *,
    duration_sec: float,
    default_focus: str = "",
    default_orbit_deg: float = 24.0,
    labels: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """将用户声明的 shots 编排归一化为连续、精确铺满 duration_sec 的分镜时间线。"""
    total_dur = max(0.5, float(duration_sec))
    label_map = {str(k): str(v) for k, v in (labels or {}).items() if v}

    raw_shots: list[dict[str, Any]] = [dict(s) for s in (shots or []) if isinstance(s, dict)]
    if not raw_shots:
        focus = str(default_focus or "").strip()
        callout = None
        if focus and focus in label_map:
            callout = {"partId": focus, "label": label_map[focus], "sub": ""}
        raw_shots = [
            {
                "duration": total_dur,
                "focus": focus,
                "orbitDeg": default_orbit_deg,
                "zoom": 1.0,
                "timeScale": 1.0,
                "transitionSec": 0.0,
                "callout": callout,
            }
        ]

    # 计算权重并严格缩放铺满 total_dur，确保与口播时长逐帧对齐
    weights = [max(0.2, float(s.get("duration") or s.get("weight") or 1.0)) for s in raw_shots]
    sum_w = sum(weights) or 1.0
    scale = total_dur / sum_w

    normalized: list[dict[str, Any]] = []
    cursor = 0.0
    for idx, (src, w) in enumerate(zip(raw_shots, weights)):
        seg_dur = round(w * scale, 4) if idx < len(raw_shots) - 1 else round(max(0.1, total_dur - cursor), 4)
        start_sec = round(cursor, 4)
        end_sec = round(cursor + seg_dur, 4)
        cursor = end_sec

        focus = str(src.get("focus") or "").strip()
        raw_callout = src.get("callout")
        callout_obj: dict[str, str] | None = None
        if isinstance(raw_callout, dict) and (raw_callout.get("label") or raw_callout.get("title")):
            callout_obj = {
                "partId": str(raw_callout.get("partId") or focus),
                "label": str(raw_callout.get("label") or raw_callout.get("title") or ""),
                "sub": str(raw_callout.get("sub") or raw_callout.get("subtitle") or ""),
            }
        elif isinstance(raw_callout, str) and raw_callout.strip():
            callout_obj = {"partId": focus, "label": raw_callout.strip(), "sub": ""}
        elif raw_callout is not False and focus and focus in label_map:
            callout_obj = {"partId": focus, "label": label_map[focus], "sub": ""}

        default_trans = 0.0 if idx == 0 else min(0.65, seg_dur * 0.35)
        trans_sec = float(src.get("transitionSec", default_trans))
        trans_sec = max(0.0, min(trans_sec, seg_dur * 0.45))

        default_orb = 14.0 if focus else default_orbit_deg
        normalized.append(
            {
                "index": idx,
                "startSec": start_sec,
                "endSec": end_sec,
                "duration": seg_dur,
                "focus": focus,
                "yawOffsetDeg": float(src.get("yawOffset") or src.get("yawOffsetDeg") or 0.0),
                "pitchOffsetDeg": float(src.get("pitchOffset") or src.get("pitchOffsetDeg") or 0.0),
                "orbitDeg": float(src.get("orbitDeg", default_orb)),
                "zoom": max(0.35, min(3.0, float(src.get("zoom") or 1.0))),
                "timeStart": float(src["timeStart"]) if src.get("timeStart") is not None else None,
                "timeScale": float(src.get("timeScale", 1.0)),
                "transitionSec": round(trans_sec, 4),
                "callout": callout_obj,
                "callouts": src.get("callouts") if isinstance(src.get("callouts"), list) else [],
                "badge": str(src.get("badge") or ""),
            }
        )
    return normalized


# 纯净 3D 导演渲染壳（挂在本地 HTTP 服务 /__director.html，零改动 Wiki3D 上游源码）
_DIRECTOR_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Wiki3D Director</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 100%; height: 100%; overflow: hidden;
    font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans SC", "Segoe UI", sans-serif;
    background: transparent;
  }
  #stage {
    position: relative; width: 100%; height: 100%; overflow: hidden;
  }
  /* 4 套背景主题 */
  #stage.theme-dark_lab {
    background:
      radial-gradient(circle at 50% 44%, rgba(56, 189, 248, 0.16) 0%, rgba(15, 23, 42, 0.25) 45%, rgba(4, 9, 20, 0.98) 100%),
      radial-gradient(rgba(148, 163, 184, 0.14) 1px, transparent 1px),
      linear-gradient(160deg, #071122 0%, #0b1830 50%, #050a16 100%);
    background-size: 100% 100%, 34px 34px, 100% 100%;
  }
  #stage.theme-midnight {
    background:
      radial-gradient(circle at 50% 42%, rgba(99, 102, 241, 0.14) 0%, rgba(5, 8, 18, 0.96) 68%),
      #050811;
  }
  #stage.theme-swiss_paper {
    background:
      linear-gradient(90deg, rgba(15, 23, 42, 0.045) 1px, transparent 1px),
      linear-gradient(180deg, rgba(15, 23, 42, 0.045) 1px, transparent 1px),
      radial-gradient(circle at 50% 45%, #ffffff 0%, #f5f2ea 72%, #ebe6da 100%);
    background-size: 48px 48px, 48px 48px, 100% 100%;
  }
  #stage.theme-transparent {
    background: transparent;
  }

  #gl {
    position: absolute; inset: 0; width: 100%; height: 100%; display: block;
  }
  #overlay-svg {
    position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; z-index: 4;
  }
  #callout-layer {
    position: absolute; inset: 0; pointer-events: none; z-index: 5;
  }
  .callout-card {
    position: absolute;
    padding: 12px 18px;
    border-radius: 14px;
    backdrop-filter: blur(12px);
    max-width: 340px;
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.28);
    transition: none;
  }
  .theme-dark_lab .callout-card,
  .theme-midnight .callout-card,
  .theme-transparent .callout-card {
    background: rgba(10, 19, 36, 0.84);
    border: 1.5px solid rgba(56, 189, 248, 0.55);
    color: #F8FAFC;
  }
  .theme-swiss_paper .callout-card {
    background: rgba(255, 255, 255, 0.94);
    border: 2px solid #0F172A;
    color: #0F172A;
    box-shadow: 4px 4px 0 rgba(15, 23, 42, 0.14);
  }
  .callout-title {
    font-size: 24px; font-weight: 900; line-height: 1.25; letter-spacing: 0.3px;
  }
  .callout-sub {
    margin-top: 4px; font-size: 16px; font-weight: 600; line-height: 1.38; opacity: 0.82;
  }

  #hud-badge {
    position: absolute; top: 44px; left: 42px; z-index: 6;
    display: none; align-items: center; gap: 10px;
    padding: 10px 20px; border-radius: 999px;
    font-size: 22px; font-weight: 800; letter-spacing: 0.5px;
    backdrop-filter: blur(10px);
  }
  #stage.is-portrait #hud-badge {
    top: 126px;
  }
  .theme-dark_lab #hud-badge,
  .theme-midnight #hud-badge,
  .theme-transparent #hud-badge {
    background: rgba(12, 24, 44, 0.78);
    border: 1.5px solid rgba(56, 189, 248, 0.5);
    color: #E0F2FE;
  }
  .theme-swiss_paper #hud-badge {
    background: #0F172A;
    color: #F8FAFC;
    border: 1.5px solid #0F172A;
  }
  .badge-dot {
    width: 10px; height: 10px; border-radius: 50%; background: #38BDF8; flex-shrink: 0;
  }
  .theme-swiss_paper .badge-dot { background: #F97316; }

  #hud-attr {
    position: absolute; bottom: 20px; right: 24px; z-index: 6;
    display: none; font-size: 14px; font-weight: 600; letter-spacing: 0.4px;
    opacity: 0.52;
  }
  .theme-dark_lab #hud-attr, .theme-midnight #hud-attr { color: #CBD5E1; }
  .theme-swiss_paper #hud-attr { color: #334155; }
</style>
</head>
<body>
<div id="stage" class="theme-dark_lab">
  <canvas id="gl"></canvas>
  <svg id="overlay-svg" xmlns="http://www.w3.org/2000/svg"></svg>
  <div id="callout-layer"></div>
  <div id="hud-badge"><span class="badge-dot"></span><span id="hud-badge-text"></span></div>
  <div id="hud-attr"></div>
</div>
<script type="module">
import * as T from './lib/three.module.min.js';
import { RoomEnvironment } from './lib/RoomEnvironment.js';

const DEG = Math.PI / 180;
const easeInOutCubic = (u) => (u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const lerp = (a, b, u) => a + (b - a) * u;
const lerpAngle = (a, b, u) => {
  const diff = Math.atan2(Math.sin(b - a), Math.cos(b - a));
  return a + diff * u;
};

function locatePartScreen(point, topicId, target, camera, width, height) {
  if (!target) return null;
  if (topicId === 'molecules') {
    point.setFromMatrixPosition(target.matrixWorld);
  } else {
    point.fromArray(target.userData?.anchor || [0, 0, 0]).applyMatrix4(target.matrixWorld);
  }
  point.project(camera);
  const x = (1 + point.x) * width * 0.5;
  const y = (1 - point.y) * height * 0.5;
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
  return { x, y, visible: x >= 10 && x <= width - 10 && y >= 10 && y <= height - 10 };
}

class Wiki3DDirector {
  constructor() {
    this.scene = null;
    this.camera = null;
    this.renderer = null;
    this.world = null;
    this.config = null;
    this.keyLight = null;
    this.rendererInfo = 'unknown';
    this.isSoftwareRenderer = false;
    this.tmpPoint = new T.Vector3();
  }

  async init(cfg) {
    this.config = cfg;
    const stage = document.getElementById('stage');
    const theme = cfg.theme || 'dark_lab';
    const isPortrait = cfg.height > cfg.width * 1.45;
    stage.className = 'theme-' + theme + (isPortrait ? ' is-portrait' : '');

    const canvas = document.getElementById('gl');
    const width = cfg.width;
    const height = cfg.height;
    const aspect = width / height;

    const gl = canvas.getContext('webgl2', {
      alpha: true,
      antialias: true,
      preserveDrawingBuffer: true,
      powerPreference: 'high-performance',
    }) || canvas.getContext('webgl', {
      alpha: true,
      antialias: true,
      preserveDrawingBuffer: true,
    });
    if (!gl) {
      throw new Error('无法初始化 WebGL/WebGL2 上下文');
    }

    const dbg = gl.getExtension('WEBGL_debug_renderer_info');
    if (dbg) {
      this.rendererInfo = String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) || 'webgl');
      this.isSoftwareRenderer = /SwiftShader|llvmpipe|Software Rasterizer/i.test(this.rendererInfo);
    }

    this.renderer = new T.WebGLRenderer({ canvas, context: gl, alpha: true, antialias: true, preserveDrawingBuffer: true });
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(width, height, false);
    this.renderer.outputColorSpace = T.SRGBColorSpace;
    this.renderer.toneMapping = T.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = theme === 'swiss_paper' ? 1.08 : 1.03;

    this.scene = new T.Scene();
    this.camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.01, 300);

    const mod = await import(`./${cfg.topic}/index.js`);
    this.world = mod.create();
    this.scene.add(this.world.root);

    if (this.world.light !== false) {
      const studio = new RoomEnvironment();
      const pmrem = new T.PMREMGenerator(this.renderer);
      this.scene.environment = pmrem.fromScene(studio, 0.04).texture;
      this.scene.environmentIntensity = theme === 'swiss_paper' ? 0.78 : 0.69;
      pmrem.dispose();
      studio.dispose();

      const key = new T.DirectionalLight(0xfff4e4, 2.05);
      const rim = new T.DirectionalLight(0xb7e4ff, 2.5);
      key.position.set(-4, 7, 5);
      rim.position.set(4, 2, -4);
      this.keyLight = key;

      if (this.world.shadowExtent) {
        const size = this.world.shadowExtent;
        this.renderer.shadowMap.enabled = true;
        this.renderer.shadowMap.type = T.PCFShadowMap;
        key.castShadow = true;
        key.position.set(-4, 8, 4);
        key.intensity = 2.45;
        rim.intensity = 1.28;
        this.scene.environmentIntensity = theme === 'swiss_paper' ? 0.45 : 0.34;
        key.shadow.mapSize.setScalar(1024);
        Object.assign(key.shadow.camera, { left: -size, right: size, top: size, bottom: -size, near: 0.1, far: 20 });
        key.shadow.camera.updateProjectionMatrix();
        key.shadow.normalBias = 0.012;
        key.shadow.bias = -0.00018;
        key.shadow.radius = 2;
        this.world.root.traverse((o) => {
          if (!o.isMesh) return;
          o.castShadow = !o.material.transparent;
          o.receiveShadow = true;
        });
      }
      this.scene.add(key, rim, new T.HemisphereLight(0xd4e9ff, 0x526884, 0.72));
    }

    const attrEl = document.getElementById('hud-attr');
    if (cfg.attributionText) {
      attrEl.textContent = cfg.attributionText;
      attrEl.style.display = 'block';
    } else {
      attrEl.style.display = 'none';
    }

    // 预热一帧确保着色器编译完成
    this.renderAtTime(0);
    return {
      ok: true,
      topic: cfg.topic,
      targetKeys: Object.keys(this.world.targets || {}),
      rendererInfo: this.rendererInfo,
      isSoftwareRenderer: this.isSoftwareRenderer,
      aspect,
    };
  }

  _evalShotPose(shot, localProgress, aspect) {
    const base = this.world.view(shot.focus || '', aspect);
    const orbitRad = (shot.orbitDeg || 0) * DEG * (localProgress - 0.5);
    const yaw = base.yaw + (shot.yawOffsetDeg || 0) * DEG + orbitRad;
    const pitch = clamp(base.pitch + (shot.pitchOffsetDeg || 0) * DEG, -1.5, 1.5);
    const span = Math.max(0.05, base.span / (shot.zoom || 1.0));
    return {
      center: [base.center[0], base.center[1], base.center[2]],
      span,
      yaw,
      pitch,
    };
  }

  _resolveModelTime(shots, shotIdx, t) {
    // 累计前面片段的模型演进时间，若本段显式指定 timeStart 则以此为基准推进
    const shot = shots[shotIdx];
    const localT = Math.max(0, t - shot.startSec);
    if (shot.timeStart !== null && shot.timeStart !== undefined) {
      return shot.timeStart + localT * (shot.timeScale ?? 1.0);
    }
    let acc = Number(this.config.initialModelTime || 0);
    for (let i = 0; i < shotIdx; i++) {
      const prev = shots[i];
      if (prev.timeStart !== null && prev.timeStart !== undefined) {
        acc = prev.timeStart + prev.duration * (prev.timeScale ?? 1.0);
      } else {
        acc += prev.duration * (prev.timeScale ?? 1.0);
      }
    }
    return acc + localT * (shot.timeScale ?? 1.0);
  }

  _drawCallouts(items, width, height, theme) {
    const svg = document.getElementById('overlay-svg');
    const layer = document.getElementById('callout-layer');
    svg.innerHTML = '';
    layer.innerHTML = '';
    if (!items || !items.length) return;

    const lineColor = theme === 'swiss_paper' ? '#0F172A' : '#38BDF8';
    const dotFill = theme === 'swiss_paper' ? '#F97316' : '#38BDF8';
    const marginX = Math.max(30, Math.round(width * 0.04));
    const safeTop = Math.round(height * (this.config.safeTopRatio ?? 0.10));
    const safeBottom = Math.round(height * (1 - (this.config.safeBottomRatio ?? 0.16)));

    // 投影所有有效标注点
    const projected = [];
    for (const item of items) {
      const partId = item.partId || '';
      const target = this.world.targets?.[partId];
      if (!target) continue;
      const pt = locatePartScreen(this.tmpPoint, this.config.topic, target, this.camera, width, height);
      if (!pt || !pt.visible) continue;
      projected.push({ ...item, px: pt.x, py: pt.y });
    }
    if (!projected.length) return;

    // 单点自动放在目标点对侧留白区；多点按左右侧分组并防纵向碰撞
    const leftGroup = [];
    const rightGroup = [];
    for (const p of projected) {
      if (projected.length === 1) {
        // 单点放在水平对侧或上方留白，避免压住零件
        if (p.px > width * 0.52) leftGroup.push(p);
        else rightGroup.push(p);
      } else {
        if (p.px < width * 0.5) leftGroup.push(p);
        else rightGroup.push(p);
      }
    }

    const layoutSide = (group, side) => {
      group.sort((a, b) => a.py - b.py);
      const cardMaxW = Math.min(340, Math.round(width * 0.34));
      const minGap = 96;
      const placed = [];
      for (const item of group) {
        let cy = clamp(item.py - 34, safeTop, safeBottom - 84);
        if (placed.length > 0 && cy < placed[placed.length - 1].cy + minGap) {
          cy = placed[placed.length - 1].cy + minGap;
        }
        placed.push({ item, cy });
      }
      // 若底部溢出则整体向上回推
      if (placed.length > 0 && placed[placed.length - 1].cy > safeBottom - 84) {
        const overflow = placed[placed.length - 1].cy - (safeBottom - 84);
        for (const p of placed) p.cy = Math.max(safeTop, p.cy - overflow);
      }

      for (const { item, cy } of placed) {
        const card = document.createElement('div');
        card.className = 'callout-card';
        card.style.maxWidth = cardMaxW + 'px';
        card.style.top = Math.round(cy) + 'px';
        if (side === 'left') {
          card.style.left = marginX + 'px';
        } else {
          card.style.right = marginX + 'px';
        }
        const tEl = document.createElement('div');
        tEl.className = 'callout-title';
        tEl.textContent = item.label || item.partId;
        card.appendChild(tEl);
        if (item.sub) {
          const sEl = document.createElement('div');
          sEl.className = 'callout-sub';
          sEl.textContent = item.sub;
          card.appendChild(sEl);
        }
        layer.appendChild(card);

        // 若卡片水平覆盖了自己的目标锚点，则纵向错开 74px，确保引线与瞄准圆环始终清晰可见
        let rect = card.getBoundingClientRect();
        const overlapsX = item.px >= rect.left - 18 && item.px <= rect.right + 18;
        const overlapsY = item.py >= rect.top - 16 && item.py <= rect.bottom + 16;
        if (overlapsX && overlapsY) {
          const preferAbove = item.py > (safeTop + safeBottom) * 0.45;
          const shiftedY = preferAbove
            ? Math.max(safeTop, item.py - rect.height - 46)
            : Math.min(safeBottom - rect.height, item.py + 46);
          card.style.top = Math.round(shiftedY) + 'px';
          rect = card.getBoundingClientRect();
        }

        const stillOverlapsX = item.px >= rect.left - 10 && item.px <= rect.right + 10;
        let pointsAttr = '';
        if (stillOverlapsX) {
          const anchorX = clamp(item.px, rect.left + 20, rect.right - 20);
          const anchorY = item.py < rect.top ? rect.top : rect.bottom;
          pointsAttr = `${anchorX},${anchorY} ${item.px},${item.py}`;
        } else {
          const anchorX = side === 'left' ? rect.right : rect.left;
          const anchorY = rect.top + rect.height * 0.5;
          const elbowX = side === 'left'
            ? Math.min(item.px - 18, anchorX + 26)
            : Math.max(item.px + 18, anchorX - 26);
          pointsAttr = `${anchorX},${anchorY} ${elbowX},${anchorY} ${item.px},${item.py}`;
        }

        const polyline = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
        polyline.setAttribute('points', pointsAttr);
        polyline.setAttribute('fill', 'none');
        polyline.setAttribute('stroke', lineColor);
        polyline.setAttribute('stroke-width', '2.5');
        polyline.setAttribute('stroke-linecap', 'round');
        polyline.setAttribute('stroke-linejoin', 'round');
        svg.appendChild(polyline);

        const ring = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        ring.setAttribute('cx', String(item.px));
        ring.setAttribute('cy', String(item.py));
        ring.setAttribute('r', '10');
        ring.setAttribute('fill', 'none');
        ring.setAttribute('stroke', dotFill);
        ring.setAttribute('stroke-width', '2.5');
        ring.setAttribute('opacity', '0.75');
        svg.appendChild(ring);

        const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        dot.setAttribute('cx', String(item.px));
        dot.setAttribute('cy', String(item.py));
        dot.setAttribute('r', '4.5');
        dot.setAttribute('fill', dotFill);
        svg.appendChild(dot);
      }
    };

    layoutSide(leftGroup, 'left');
    layoutSide(rightGroup, 'right');
  }

  renderAtTime(t) {
    const cfg = this.config;
    const width = cfg.width;
    const height = cfg.height;
    const aspect = width / height;
    const shots = cfg.shots;

    let shotIdx = shots.length - 1;
    for (let i = 0; i < shots.length; i++) {
      if (t <= shots[i].endSec + 1e-6 || i === shots.length - 1) {
        shotIdx = i;
        break;
      }
    }
    const shot = shots[shotIdx];
    const localT = clamp(t - shot.startSec, 0, Math.max(0.001, shot.duration));
    const localProg = clamp(localT / Math.max(0.001, shot.duration), 0, 1);
    const modelTime = this._resolveModelTime(shots, shotIdx, t);

    // 调用场景确定性更新
    this.world.update(modelTime, shot.focus || '', aspect);

    let pose = this._evalShotPose(shot, localProg, aspect);
    if (shotIdx > 0 && shot.transitionSec > 0 && localT < shot.transitionSec) {
      const prevShot = shots[shotIdx - 1];
      const prevPose = this._evalShotPose(prevShot, 1.0, aspect);
      const u = easeInOutCubic(clamp(localT / shot.transitionSec, 0, 1));
      pose = {
        center: [
          lerp(prevPose.center[0], pose.center[0], u),
          lerp(prevPose.center[1], pose.center[1], u),
          lerp(prevPose.center[2], pose.center[2], u),
        ],
        span: Math.exp(lerp(Math.log(prevPose.span), Math.log(pose.span), u)),
        yaw: lerpAngle(prevPose.yaw, pose.yaw, u),
        pitch: lerp(prevPose.pitch, pose.pitch, u),
      };
    }

    const center = this.tmpPoint.fromArray(pose.center);
    this.camera.position.setFromSphericalCoords(100, Math.PI / 2 - pose.pitch, pose.yaw).add(center);
    this.camera.lookAt(center);

    const factor = (!shot.focus && cfg.topic === 'engine' && aspect < 0.88) ? Math.min(1.55, 0.92 / aspect) : 1;
    const zoom = (Math.min(width, height) * (cfg.globalZoom || 1.0) * factor) / pose.span;
    // 竖屏视频默认微向上偏移避开底部字幕栏
    const offsetY = Number(cfg.offsetY || 0);
    const offsetX = Number(cfg.offsetX || 0);
    this.camera.left = (-width / 2 - offsetX) / zoom;
    this.camera.right = (width / 2 - offsetX) / zoom;
    this.camera.top = (height / 2 + offsetY) / zoom;
    this.camera.bottom = (-height / 2 + offsetY) / zoom;
    this.camera.updateProjectionMatrix();
    this.camera.updateMatrixWorld();
    this.scene.updateMatrixWorld();

    if (this.keyLight && this.keyLight.castShadow) {
      this.keyLight.shadow.needsUpdate = true;
    }
    this.renderer.render(this.scene, this.camera);

    // 渲染中文 3D 标注层
    const callouts = [];
    if (Array.isArray(shot.callouts) && shot.callouts.length > 0) {
      callouts.push(...shot.callouts);
    } else if (shot.callout && shot.callout.partId) {
      callouts.push(shot.callout);
    }
    this._drawCallouts(callouts, width, height, cfg.theme || 'dark_lab');

    // 渲染左上角阶段徽章（手动 badge > 模型 status + phaseLabels）
    const badgeEl = document.getElementById('hud-badge');
    const badgeTextEl = document.getElementById('hud-badge-text');
    let badgeText = shot.badge || '';
    if (!badgeText && cfg.showPhaseBadge && typeof this.world.status === 'function') {
      const phaseIdx = this.world.status(modelTime);
      const customPhases = cfg.phaseLabels || [];
      if (customPhases[phaseIdx]) badgeText = String(customPhases[phaseIdx]);
    }
    if (badgeText) {
      badgeTextEl.textContent = badgeText;
      badgeEl.style.display = 'inline-flex';
    } else {
      badgeEl.style.display = 'none';
    }
  }

  renderFrame(frameIdx) {
    const fps = this.config.fps || 30;
    const t = frameIdx / fps;
    this.renderAtTime(t);
  }
}

window.__wiki3dDirector = new Wiki3DDirector();
window.__WIKI3D_DIRECTOR_LOADED__ = true;
</script>
</body>
</html>
"""


class _Wiki3DRequestHandler(http.server.SimpleHTTPRequestHandler):
    """本地只读静态服务器：挂载 Wiki3D docs/ 并虚拟响应 /__director.html，修复 Windows JS MIME。"""

    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "application/javascript; charset=utf-8",
        ".mjs": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".wasm": "application/wasm",
        ".svg": "image/svg+xml",
        ".webp": "image/webp",
    }

    def do_GET(self) -> None:
        clean_path = self.path.split("?", 1)[0]
        if clean_path == "/__director.html":
            payload = _DIRECTOR_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)
            return
        super().do_GET()

    def log_message(self, format: str, *args: Any) -> None:
        # 静默静态请求日志，保持 CLI JSON 输出纯净
        return


@contextmanager
def _serve_wiki3d_docs(wiki3d_dir: Path) -> Iterator[str]:
    """启动临时本地静态服务挂载 Wiki3D docs/ 目录，返回 base URL。"""
    docs_dir = (wiki3d_dir / "docs").resolve()
    if not docs_dir.is_dir():
        raise FileNotFoundError(f"Wiki3D docs 目录不存在：{docs_dir}，请先运行 social-pub wiki3d sync")

    handler = functools.partial(_Wiki3DRequestHandler, directory=str(docs_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


def _launch_webgl_browser(pw: Any) -> Any:
    """优先启用本机硬件 GPU WebGL2 启动浏览器，规避软件光栅化降级。"""
    gpu_args = [
        "--enable-webgl",
        "--ignore-gpu-blocklist",
        "--enable-unsafe-swiftshader",
    ]
    if os.name == "nt":
        gpu_args.extend(["--use-gl=angle", "--use-angle=d3d11"])

    try:
        return pw.chromium.launch(headless=True, channel="chrome", args=gpu_args)
    except Exception:
        return pw.chromium.launch(headless=True, args=gpu_args)


def _find_ffmpeg_binary() -> str:
    """复用项目内统一 FFmpeg 探测逻辑（优先 Remotion 内置二进制，回退系统 PATH）。"""
    from .audio_pipeline import find_bundled_binary

    return find_bundled_binary("ffmpeg")


def _validate_topic_access(topic_id: str, *, allow_restricted: bool, wiki3d_dir: Path) -> dict[str, Any]:
    """统一校验主题存在性与受限权限（禁止未授权使用 CC BY-SA 4.0 人体解剖模型）。"""
    tid = topic_id.strip().lower()
    if not tid:
        raise ValueError("Wiki3D 渲染必须指定非空 topic（例如 lockchamber / jet / ear）")
    if tid in RESTRICTED_TOPICS and not allow_restricted:
        raise PermissionError(
            f"Wiki3D 主题 '{tid}' 默认受限（{RESTRICTED_TOPICS[tid]}），"
            "请换选其它 622 个 MIT 3D 场景，或显式配置 allowRestricted: true。"
        )
    if tid == "human":
        raise NotImplementedError(
            "human 主题使用独立解剖网格解码管线且受 CC BY-SA 4.0 约束，当前导演引擎仅面向 622 个标准 MIT 程序化 3D 场景"
        )
    return get_topic_info(tid, allow_restricted=allow_restricted, wiki3d_dir=wiki3d_dir)


def _build_director_config(
    *,
    topic: str,
    width: int,
    height: int,
    fps: float,
    shots: list[dict[str, Any]],
    theme: str,
    initial_model_time: float,
    global_zoom: float,
    offset_x: float,
    offset_y: float | None,
    show_phase_badge: bool,
    phase_labels: list[str] | None,
    attribution_text: str,
) -> dict[str, Any]:
    """组装注入浏览器导演壳的完整配置对象。"""
    clean_theme = theme if theme in VALID_WIKI3D_THEMES else "dark_lab"
    # 9:16 竖屏视频默认轻微上移 3D 主体，避开底部口播字幕栏
    if offset_y is None:
        resolved_offset_y = round(height * 0.045) if (height > width * 1.45) else 0.0
    else:
        resolved_offset_y = float(offset_y)
    return {
        "topic": topic,
        "width": width,
        "height": height,
        "fps": fps,
        "shots": shots,
        "theme": clean_theme,
        "initialModelTime": float(initial_model_time),
        "globalZoom": max(0.4, min(2.5, float(global_zoom))),
        "offsetX": float(offset_x),
        "offsetY": resolved_offset_y,
        "showPhaseBadge": bool(show_phase_badge),
        "phaseLabels": list(phase_labels or []),
        "attributionText": attribution_text,
        "safeTopRatio": 0.11 if height > width * 1.45 else 0.07,
        "safeBottomRatio": 0.20 if height > width * 1.45 else 0.10,
    }


def render_wiki3d_clip(
    *,
    topic: str,
    output_mp4: str | Path,
    duration_sec: float = 8.0,
    aspect_ratio: str = "9:16",
    width: int | None = None,
    height: int | None = None,
    fps: int = 30,
    shots: list[dict[str, Any]] | None = None,
    focus: str = "",
    labels: dict[str, str] | None = None,
    theme: str = "dark_lab",
    initial_model_time: float = 0.0,
    orbit_deg: float = 24.0,
    global_zoom: float = 1.0,
    offset_x: float = 0.0,
    offset_y: float | None = None,
    show_phase_badge: bool = False,
    phase_labels: list[str] | None = None,
    attribution_text: str = "",
    allow_restricted: bool = False,
    wiki3d_dir: str | Path | None = None,
) -> Wiki3DRenderResult:
    """确定性逐帧渲染 Wiki3D 场景为高清 H.264 MP4 视频片段。"""
    repo_dir = resolve_wiki3d_dir(wiki3d_dir)
    topic_info = _validate_topic_access(topic, allow_restricted=allow_restricted, wiki3d_dir=repo_dir)
    tid = str(topic_info["id"])

    w, h = resolve_wiki3d_dimensions(aspect_ratio, width=width, height=height)
    resolved_fps = max(12, min(60, int(fps)))
    resolved_dur = max(0.8, float(duration_sec))
    total_frames = max(1, int(round(resolved_dur * resolved_fps)))
    norm_shots = normalize_wiki3d_shots(
        shots,
        duration_sec=resolved_dur,
        default_focus=focus,
        default_orbit_deg=orbit_deg,
        labels=labels,
    )
    resolved_phases = list(phase_labels) if phase_labels else list(topic_info.get("phases") or [])
    director_cfg = _build_director_config(
        topic=tid,
        width=w,
        height=h,
        fps=float(resolved_fps),
        shots=norm_shots,
        theme=theme,
        initial_model_time=initial_model_time,
        global_zoom=global_zoom,
        offset_x=offset_x,
        offset_y=offset_y,
        show_phase_badge=show_phase_badge,
        phase_labels=resolved_phases,
        attribution_text=attribution_text,
    )

    out_path = Path(output_mp4).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = _find_ffmpeg_binary()

    from playwright.sync_api import sync_playwright

    with _serve_wiki3d_docs(repo_dir) as base_url:
        with sync_playwright() as pw:
            browser = _launch_webgl_browser(pw)
            try:
                page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
                page.goto(f"{base_url}/__director.html", wait_until="domcontentloaded", timeout=20000)
                page.wait_for_function("window.__WIKI3D_DIRECTOR_LOADED__ === true", timeout=15000)
                init_meta = page.evaluate("(cfg) => window.__wiki3dDirector.init(cfg)", director_cfg)

                # 将 FFmpeg stderr 导向临时日志文件，彻底规避 stderr 管道写满死锁
                with tempfile.NamedTemporaryFile(prefix="wiki3d_ffmpeg_", suffix=".log", delete=False) as log_f:
                    ffmpeg_log_path = Path(log_f.name)

                cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "mjpeg",
                    "-framerate",
                    str(resolved_fps),
                    "-i",
                    "-",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "medium",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    str(out_path),
                ]
                with ffmpeg_log_path.open("wb") as err_fh:
                    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_fh)
                    assert proc.stdin is not None
                    try:
                        for frame_idx in range(total_frames):
                            page.evaluate("(idx) => window.__wiki3dDirector.renderFrame(idx)", frame_idx)
                            jpg_bytes = page.screenshot(type="jpeg", quality=94, full_page=False)
                            proc.stdin.write(jpg_bytes)
                        proc.stdin.close()
                    except Exception:
                        proc.kill()
                        raise
                    rc = proc.wait(timeout=180)

                err_tail = ""
                try:
                    if rc != 0:
                        err_tail = ffmpeg_log_path.read_text(encoding="utf-8", errors="replace")[-1200:]
                finally:
                    ffmpeg_log_path.unlink(missing_ok=True)

                if rc != 0 or not out_path.is_file():
                    raise RuntimeError(f"Wiki3D FFmpeg 编码失败 (exit={rc}): {err_tail}")
            finally:
                browser.close()

    return Wiki3DRenderResult(
        output_path=str(out_path),
        topic=tid,
        width=w,
        height=h,
        fps=float(resolved_fps),
        duration_sec=round(total_frames / resolved_fps, 3),
        frames=total_frames,
        renderer_info=str(init_meta.get("rendererInfo") or "unknown"),
        is_software_renderer=bool(init_meta.get("isSoftwareRenderer")),
    )


def render_wiki3d_still(
    *,
    topic: str,
    output_png: str | Path,
    width: int = 1080,
    height: int = 800,
    focus: str = "",
    time_sec: float = 0.0,
    yaw_offset: float = 0.0,
    pitch_offset: float = 0.0,
    zoom: float = 1.0,
    callouts: list[dict[str, Any]] | None = None,
    labels: dict[str, str] | None = None,
    theme: str = "dark_lab",
    transparent: bool = False,
    badge: str = "",
    attribution_text: str = "",
    allow_restricted: bool = False,
    wiki3d_dir: str | Path | None = None,
) -> Wiki3DRenderResult:
    """渲染单张高清 Wiki3D 3D 剖面/原理拆解静图（支持透明 PNG 与多点中文引线标注）。"""
    repo_dir = resolve_wiki3d_dir(wiki3d_dir)
    topic_info = _validate_topic_access(topic, allow_restricted=allow_restricted, wiki3d_dir=repo_dir)
    tid = str(topic_info["id"])

    w, h = resolve_wiki3d_dimensions(width=width, height=height)
    resolved_theme = "transparent" if transparent else theme

    resolved_callouts: list[dict[str, Any]] = []
    if callouts:
        for item in callouts:
            if isinstance(item, dict) and item.get("partId"):
                resolved_callouts.append(
                    {
                        "partId": str(item["partId"]),
                        "label": str(item.get("label") or item["partId"]),
                        "sub": str(item.get("sub") or ""),
                    }
                )
    elif labels:
        for pid, lbl in labels.items():
            if pid and lbl:
                resolved_callouts.append({"partId": str(pid), "label": str(lbl), "sub": ""})

    single_shot = [
        {
            "index": 0,
            "startSec": 0.0,
            "endSec": 1.0,
            "duration": 1.0,
            "focus": str(focus or "").strip(),
            "yawOffsetDeg": float(yaw_offset),
            "pitchOffsetDeg": float(pitch_offset),
            "orbitDeg": 0.0,
            "zoom": max(0.35, min(3.0, float(zoom))),
            "timeStart": float(time_sec),
            "timeScale": 0.0,
            "transitionSec": 0.0,
            "callout": None,
            "callouts": resolved_callouts,
            "badge": str(badge or ""),
        }
    ]
    director_cfg = _build_director_config(
        topic=tid,
        width=w,
        height=h,
        fps=30.0,
        shots=single_shot,
        theme=resolved_theme,
        initial_model_time=float(time_sec),
        global_zoom=1.0,
        offset_x=0.0,
        offset_y=0.0,
        show_phase_badge=False,
        phase_labels=None,
        attribution_text=attribution_text,
    )

    out_path = Path(output_png).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    from playwright.sync_api import sync_playwright

    with _serve_wiki3d_docs(repo_dir) as base_url:
        with sync_playwright() as pw:
            browser = _launch_webgl_browser(pw)
            try:
                page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
                page.goto(f"{base_url}/__director.html", wait_until="domcontentloaded", timeout=20000)
                page.wait_for_function("window.__WIKI3D_DIRECTOR_LOADED__ === true", timeout=15000)
                init_meta = page.evaluate("(cfg) => window.__wiki3dDirector.init(cfg)", director_cfg)
                page.evaluate("() => window.__wiki3dDirector.renderAtTime(0)")
                page.screenshot(path=str(out_path), type="png", omit_background=bool(transparent), full_page=False)
            finally:
                browser.close()

    return Wiki3DRenderResult(
        output_path=str(out_path),
        topic=tid,
        width=w,
        height=h,
        fps=1.0,
        duration_sec=0.0,
        frames=1,
        renderer_info=str(init_meta.get("rendererInfo") or "unknown"),
        is_software_renderer=bool(init_meta.get("isSoftwareRenderer")),
    )


def render_wiki3d_webp(
    *,
    topic: str,
    output_webp: str | Path,
    duration_sec: float = 4.5,
    width: int = 720,
    height: int = 960,
    fps: int = 16,
    shots: list[dict[str, Any]] | None = None,
    focus: str = "",
    labels: dict[str, str] | None = None,
    theme: str = "dark_lab",
    orbit_deg: float = 36.0,
    initial_model_time: float = 0.0,
    attribution_text: str = "3D 模型开源自 Wiki3D (MIT)",
    allow_restricted: bool = False,
    wiki3d_dir: str | Path | None = None,
) -> Wiki3DRenderResult:
    """渲染 3:4 动态 3D 运转/拆解 WEBP（自动控体 ≤ 9.5MB，兼容小红书图文动态图通道）。"""
    repo_dir = resolve_wiki3d_dir(wiki3d_dir)
    topic_info = _validate_topic_access(topic, allow_restricted=allow_restricted, wiki3d_dir=repo_dir)
    tid = str(topic_info["id"])

    w, h = resolve_wiki3d_dimensions(width=width, height=height)
    resolved_fps = max(8, min(24, int(fps)))
    resolved_dur = max(1.5, min(12.0, float(duration_sec)))
    total_frames = max(2, int(round(resolved_dur * resolved_fps)))
    norm_shots = normalize_wiki3d_shots(
        shots,
        duration_sec=resolved_dur,
        default_focus=focus,
        default_orbit_deg=orbit_deg,
        labels=labels,
    )
    director_cfg = _build_director_config(
        topic=tid,
        width=w,
        height=h,
        fps=float(resolved_fps),
        shots=norm_shots,
        theme=theme,
        initial_model_time=initial_model_time,
        global_zoom=1.0,
        offset_x=0.0,
        offset_y=0.0,
        show_phase_badge=False,
        phase_labels=list(topic_info.get("phases") or []),
        attribution_text=attribution_text,
    )

    out_path = Path(output_webp).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pil_frames: list[Image.Image] = []

    from playwright.sync_api import sync_playwright

    with _serve_wiki3d_docs(repo_dir) as base_url:
        with sync_playwright() as pw:
            browser = _launch_webgl_browser(pw)
            try:
                page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
                page.goto(f"{base_url}/__director.html", wait_until="domcontentloaded", timeout=20000)
                page.wait_for_function("window.__WIKI3D_DIRECTOR_LOADED__ === true", timeout=15000)
                init_meta = page.evaluate("(cfg) => window.__wiki3dDirector.init(cfg)", director_cfg)

                for frame_idx in range(total_frames):
                    page.evaluate("(idx) => window.__wiki3dDirector.renderFrame(idx)", frame_idx)
                    raw_png = page.screenshot(type="png", full_page=False)
                    pil_frames.append(Image.open(io.BytesIO(raw_png)).convert("RGB"))
            finally:
                browser.close()

    frame_ms = max(20, int(round(1000.0 / resolved_fps)))
    # 按质量梯度自动降档编码，确保严格低于 10MB 平台红线
    for quality in (84, 76, 68, 58):
        pil_frames[0].save(
            str(out_path),
            format="WEBP",
            save_all=True,
            append_images=pil_frames[1:],
            duration=frame_ms,
            loop=0,
            quality=quality,
            method=4,
        )
        if out_path.stat().st_size <= MAX_WEBP_BYTES:
            break

    return Wiki3DRenderResult(
        output_path=str(out_path),
        topic=tid,
        width=w,
        height=h,
        fps=float(resolved_fps),
        duration_sec=round(total_frames / resolved_fps, 3),
        frames=total_frames,
        renderer_info=str(init_meta.get("rendererInfo") or "unknown"),
        is_software_renderer=bool(init_meta.get("isSoftwareRenderer")),
    )
