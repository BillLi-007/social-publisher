import React from "react";
import { Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import {
  ComicBubbleOverlay,
  ComicEffectsOverlay,
  ComicSfxOverlay,
  computeShakeTransform,
} from "./ComicEffects";
import { computeMotionTransform } from "./IllustrationScene";
import {
  ComicCharEnter,
  ComicCharIdle,
  ComicPanel,
  ComicPanelLayout,
  KenBurnsMotion,
  VideoSlide,
  VideoThemePalette,
} from "./types";

interface ComicSceneProps {
  slide: VideoSlide;
  accent: string;
  theme: VideoThemePalette;
  durationFrames: number;
  headerNode: React.ReactNode;
  footerNode: React.ReactNode;
  showCaptions: boolean;
}

/**
 * 解析任意图片字段（优先 Remotion staticFile，其次远程 URL）。
 */
const resolveMediaSrc = (localSrc?: string, remoteUrl?: string): string | null => {
  if (localSrc) {
    return staticFile(localSrc);
  }
  if (remoteUrl) {
    return remoteUrl;
  }
  return null;
};

/**
 * 计算 2.5D 分层视差变换矩阵：不同景深层以不同倍率和方向响应同一虚拟镜头运动。
 */
const computeParallaxTransform = (
  motion: KenBurnsMotion,
  depth: number,
  strength: number,
  frame: number,
  durationFrames: number,
): string => {
  const progress = interpolate(frame, [0, Math.max(durationFrames, 1)], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const s = strength * depth;

  switch (motion) {
    case "none":
      return "scale(1.04)";
    case "zoom_out": {
      const scale = 1.04 + interpolate(progress, [0, 1], [0.14 * Math.abs(s), 0.01]);
      return `scale(${scale.toFixed(4)})`;
    }
    case "pan_left": {
      const tx = interpolate(progress, [0, 1], [3.6 * s, -3.6 * s]);
      return `scale(${(1.08 + Math.abs(s) * 0.06).toFixed(4)}) translateX(${tx.toFixed(2)}%)`;
    }
    case "pan_right": {
      const tx = interpolate(progress, [0, 1], [-3.6 * s, 3.6 * s]);
      return `scale(${(1.08 + Math.abs(s) * 0.06).toFixed(4)}) translateX(${tx.toFixed(2)}%)`;
    }
    case "float": {
      const waveX = Math.sin(progress * Math.PI * 2) * 1.8 * s;
      const waveY = Math.cos(progress * Math.PI * 2) * 1.5 * s;
      const scale = 1.06 + Math.abs(s) * 0.04;
      return `scale(${scale.toFixed(4)}) translate(${waveX.toFixed(2)}%, ${waveY.toFixed(2)}%)`;
    }
    case "zoom_in": {
      const scale = 1.02 + interpolate(progress, [0, 1], [0, 0.13 * Math.abs(s)]);
      const ty = interpolate(progress, [0, 1], [0.8 * s, -1.2 * s]);
      return `scale(${scale.toFixed(4)}) translateY(${ty.toFixed(2)}%)`;
    }
    case "ken_burns":
    default: {
      const scale = 1.03 + interpolate(progress, [0, 1], [0, 0.12 * Math.abs(s)]);
      const tx = interpolate(progress, [0, 1], [-2.5 * s, 2.5 * s]);
      const ty = interpolate(progress, [0, 1], [1.4 * s, -1.4 * s]);
      return `scale(${scale.toFixed(4)}) translate(${tx.toFixed(2)}%, ${ty.toFixed(2)}%)`;
    }
  }
};

/**
 * 计算角色立绘的独立入场动效与持续微动效（呼吸 / 漂浮 / 抖动 / 轻跳）。
 */
const computeCharacterMotion = (
  enter: ComicCharEnter,
  idle: ComicCharIdle,
  frame: number,
  fps: number,
): { opacity: number; transform: string } => {
  const enterSpring = spring({
    frame: Math.max(0, frame - 3),
    fps,
    config: enter === "zoom_burst" || enter === "pop" ? { damping: 11, stiffness: 180 } : { damping: 15, stiffness: 130 },
  });

  let enterTx = 0;
  let enterTy = 0;
  let enterScale = 1;
  let opacity = 1;

  switch (enter) {
    case "slide_left":
      enterTx = interpolate(enterSpring, [0, 1], [-240, 0]);
      opacity = Math.min(1, enterSpring * 1.6);
      break;
    case "slide_right":
      enterTx = interpolate(enterSpring, [0, 1], [240, 0]);
      opacity = Math.min(1, enterSpring * 1.6);
      break;
    case "slide_up":
      enterTy = interpolate(enterSpring, [0, 1], [220, 0]);
      opacity = Math.min(1, enterSpring * 1.6);
      break;
    case "drop":
      enterTy = interpolate(enterSpring, [0, 1], [-260, 0]);
      opacity = Math.min(1, enterSpring * 1.6);
      break;
    case "zoom_burst":
      enterScale = interpolate(enterSpring, [0, 1], [1.55, 1]);
      opacity = Math.min(1, enterSpring * 1.8);
      break;
    case "pop":
      enterScale = interpolate(enterSpring, [0, 1], [0.68, 1]);
      opacity = Math.min(1, enterSpring * 1.6);
      break;
    case "none":
    default:
      break;
  }

  let idleTx = 0;
  let idleTy = 0;
  let idleScale = 1;
  let idleRot = 0;

  switch (idle) {
    case "breathe":
      idleScale = 1 + Math.sin(frame * 0.11) * 0.018;
      idleTy = Math.sin(frame * 0.11) * 5;
      break;
    case "float":
      idleTy = Math.sin(frame * 0.09) * 14;
      idleRot = Math.sin(frame * 0.07) * 1.2;
      break;
    case "tremble":
      idleTx = Math.sin(frame * 2.7) * 4.5;
      idleTy = Math.cos(frame * 3.3) * 3.5;
      break;
    case "bounce":
      idleTy = -Math.abs(Math.sin(frame * 0.16)) * 18;
      break;
    case "none":
    default:
      break;
  }

  const totalScale = enterScale * idleScale;
  return {
    opacity,
    transform: `translate(${(enterTx + idleTx).toFixed(1)}px, ${(enterTy + idleTy).toFixed(1)}px) rotate(${idleRot.toFixed(2)}deg) scale(${totalScale.toFixed(4)})`,
  };
};

/**
 * 纯净漫剧模式下的极简字幕条（避免传统 PPT 顶底栏破坏动漫沉浸感）。
 */
const CleanCaptionBar: React.FC<{
  slide: VideoSlide;
  accent: string;
  theme: VideoThemePalette;
  showCaptions: boolean;
}> = ({ slide, accent, theme, showCaptions }) => {
  if (!showCaptions || !slide.narration) {
    return null;
  }
  return (
    <div
      style={{
        padding: "16px 26px",
        borderRadius: 16,
        background: "rgba(9, 9, 11, 0.86)",
        border: `3px solid ${accent}`,
        boxShadow: "0 10px 28px rgba(0,0,0,0.55)",
        color: theme.captionText,
        fontSize: 26,
        fontWeight: 800,
        lineHeight: 1.42,
        textAlign: "center",
      }}
    >
      {slide.narration}
    </div>
  );
};

/**
 * 方案 3A：2.5D 多层视差动态漫单镜（comic_stage）。
 *
 * 画面按景深叠加 5 层：
 * 1. 远景背景层（bgImage / image）：低速视差（0.4x）
 * 2. 中景人物层（charImage）：独立入场 + 呼吸/漂浮/抖动 + 中高速视差（1.0x）
 * 3. 前景特效层（fgImage）：高速反向视差（-1.45x），营造强烈 2.5D 景深
 * 4. 漫画特效层（速度线 / 粒子 / 半调网点 / 闪白 / 暗角 / 震屏）
 * 5. 漫画拟声词（SFX）+ 对白气泡（Bubbles）+ 底部字幕/旁白
 */
export const ComicStageScene: React.FC<ComicSceneProps> = ({
  slide,
  accent,
  theme,
  durationFrames,
  headerNode,
  footerNode,
  showCaptions,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const bgSrc = resolveMediaSrc(slide.bgImageSrc || slide.imageSrc, slide.bgImageUrl || slide.imageUrl);
  const charSrc = resolveMediaSrc(slide.charImageSrc, slide.charImageUrl);
  const fgSrc = resolveMediaSrc(slide.fgImageSrc, slide.fgImageUrl);

  const motion = slide.motion || "ken_burns";
  const parallax = slide.parallaxStrength ?? 1.0;
  const effects = slide.effects || [];
  const hasShake = effects.includes("shake");
  const shakeTransform = hasShake
    ? computeShakeTransform(frame, fps, slide.impactAtSec ?? 0.18, slide.shakeIntensity ?? "medium")
    : "";

  const bgTransform = computeParallaxTransform(motion, 0.42, parallax, frame, durationFrames);
  const charParallax = computeParallaxTransform(motion, 1.0, parallax, frame, durationFrames);
  const fgTransform = computeParallaxTransform(motion, -1.45, parallax, frame, durationFrames);

  const charMotion = computeCharacterMotion(slide.charEnter || "slide_up", slide.charIdle || "breathe", frame, fps);
  const charAlign = slide.charAlign || "center";
  const charScale = slide.charScale ?? 1.0;
  const charOffsetY = slide.charOffsetY ?? 0;

  const justifyChar = charAlign === "left" ? "flex-start" : charAlign === "right" ? "flex-end" : "center";
  const cleanStage = slide.cleanStage ?? true;

  const titleEnter = spring({ frame: Math.max(0, frame - 4), fps, config: { damping: 15, stiffness: 150 } });

  return (
    <div style={{ position: "relative", width: "100%", height: "100%", overflow: "hidden", background: "#09090B" }}>
      {/* 镜头震屏容器（包裹画面三层 + 特效层，不抖动底部阅读字幕） */}
      <div
        style={{
          position: "absolute",
          inset: -24,
          transform: shakeTransform || "none",
          transformOrigin: "center center",
        }}
      >
        {/* 第 1 层：远景背景层 */}
        {bgSrc ? (
          <Img
            src={bgSrc}
            style={{
              position: "absolute",
              inset: 0,
              width: "100%",
              height: "100%",
              objectFit: "cover",
              transform: bgTransform,
              transformOrigin: "center center",
            }}
          />
        ) : (
          <div
            style={{
              position: "absolute",
              inset: 0,
              background: `radial-gradient(circle at 50% 38%, ${accent}44 0%, #09090B 82%)`,
            }}
          />
        )}

        {/* 漫画氛围柔暗角，保证角色立体突出 */}
        <div
          style={{
            position: "absolute",
            inset: 0,
            background:
              "linear-gradient(180deg, rgba(9,9,11,0.44) 0%, rgba(9,9,11,0.04) 24%, rgba(9,9,11,0.08) 65%, rgba(9,9,11,0.78) 100%)",
          }}
        />

        {/* 第 2 层：中景人物透明立绘层（2.5D 视差 + 独立入场/微动效） */}
        {charSrc && (
          <div
            style={{
              position: "absolute",
              inset: 0,
              display: "flex",
              alignItems: "flex-end",
              justifyContent: justifyChar,
              paddingLeft: charAlign === "left" ? 36 : 0,
              paddingRight: charAlign === "right" ? 36 : 0,
              transform: charParallax,
              transformOrigin: "center bottom",
              pointerEvents: "none",
            }}
          >
            <div
              style={{
                height: `${Math.round(80 * charScale)}%`,
                maxWidth: "96%",
                opacity: charMotion.opacity,
                transform: `translateY(${charOffsetY}%) ${charMotion.transform}`,
                transformOrigin: "center bottom",
                display: "flex",
                alignItems: "flex-end",
                justifyContent: "center",
              }}
            >
              <Img
                src={charSrc}
                style={{
                  maxHeight: "100%",
                  maxWidth: "100%",
                  objectFit: "contain",
                  filter: "drop-shadow(0 24px 36px rgba(0,0,0,0.62))",
                }}
              />
            </div>
          </div>
        )}

        {/* 第 3 层：前景装饰/粒子层（反向高速视差拉出纵深） */}
        {fgSrc && (
          <Img
            src={fgSrc}
            style={{
              position: "absolute",
              inset: 0,
              width: "100%",
              height: "100%",
              objectFit: "cover",
              transform: fgTransform,
              transformOrigin: "center center",
              pointerEvents: "none",
            }}
          />
        )}

        {/* 第 4 层：动态漫视觉特效层 */}
        <ComicEffectsOverlay effects={effects} accent={accent} impactAtSec={slide.impactAtSec} />
      </div>

      {/* 第 5 层：漫画拟声词（SFX）与对白气泡 */}
      {(slide.sfx || []).map((sfxItem, i) => (
        <ComicSfxOverlay key={`sfx-${i}`} item={sfxItem} accent={accent} />
      ))}
      {(slide.bubbles || []).map((bubble, i) => (
        <ComicBubbleOverlay key={`bubble-${i}`} item={bubble} accent={accent} />
      ))}

      {/* 前景 UI 覆盖层：纯净漫剧模式 vs 完整卡片模式 */}
      <div
        style={{
          position: "relative",
          zIndex: 22,
          height: "100%",
          padding: cleanStage ? "42px 44px 42px" : "56px 52px 48px",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          pointerEvents: "none",
        }}
      >
        {cleanStage ? (
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
            {slide.tag ? (
              <div
                style={{
                  padding: "8px 18px",
                  background: "#09090B",
                  border: `3px solid ${accent}`,
                  boxShadow: "4px 4px 0 #09090B",
                  color: "#FFFFFF",
                  fontSize: 22,
                  fontWeight: 900,
                  letterSpacing: 1.5,
                }}
              >
                {slide.tag}
              </div>
            ) : (
              <div />
            )}
          </div>
        ) : (
          headerNode
        )}

        {/* 底部漫画章节标题/金句与口播字幕 */}
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          {slide.title && (
            <div
              style={{
                opacity: titleEnter,
                transform: `translateY(${interpolate(titleEnter, [0, 1], [28, 0]).toFixed(1)}px)`,
                alignSelf: "flex-start",
                maxWidth: "92%",
                padding: "14px 22px",
                background: "rgba(9, 9, 11, 0.84)",
                borderLeft: `8px solid ${accent}`,
                boxShadow: "6px 6px 0 rgba(0,0,0,0.65)",
              }}
            >
              <div
                style={{
                  fontSize: 40,
                  fontWeight: 900,
                  color: "#FFFFFF",
                  lineHeight: 1.2,
                  whiteSpace: "pre-line",
                }}
              >
                {slide.title}
              </div>
              {slide.subtitle && (
                <div style={{ fontSize: 22, fontWeight: 600, color: "#E4E4E7", marginTop: 6, lineHeight: 1.35 }}>
                  {slide.subtitle}
                </div>
              )}
            </div>
          )}

          {cleanStage ? (
            <CleanCaptionBar slide={slide} accent={accent} theme={theme} showCaptions={showCaptions} />
          ) : (
            footerNode
          )}
        </div>
      </div>
    </div>
  );
};

/**
 * 单个漫画分格渲染单元（含激活聚焦、边框高亮、局部运镜、格内拟声词与气泡）。
 */
const ComicPanelCell: React.FC<{
  panel: ComicPanel;
  panelIndex: number;
  isActive: boolean;
  isRevealed: boolean;
  localFrame: number;
  panelDurationFrames: number;
  defaultAccent: string;
  clipPath?: string;
  extraStyle?: React.CSSProperties;
  badgeTop?: string | number;
  captionPlacement?: "top" | "bottom";
  sfxY?: number;
}> = ({
  panel,
  panelIndex,
  isActive,
  isRevealed,
  localFrame,
  panelDurationFrames,
  defaultAccent,
  clipPath,
  extraStyle,
  badgeTop = 12,
  captionPlacement = "bottom",
  sfxY = 26,
}) => {
  const { fps } = useVideoConfig();
  const imgSrc = resolveMediaSrc(panel.imageSrc, panel.imageUrl);
  const accent = panel.accent || defaultAccent;

  const revealSpring = spring({
    frame: Math.max(0, localFrame),
    fps,
    config: { damping: 14, stiffness: 170 },
  });

  const motion = panel.motion || "zoom_in";
  const imgMotion =
    motion === "shake"
      ? `scale(1.1) ${computeShakeTransform(Math.max(0, localFrame), fps, 0.08, "medium")}`
      : isActive
        ? computeMotionTransform(motion, Math.max(0, localFrame), panelDurationFrames)
        : "scale(1.03)";

  const dimOpacity = !isRevealed ? 0.22 : isActive ? 1 : 0.62;
  const boxScale = isActive ? interpolate(revealSpring, [0, 1], [0.95, 1.015]) : 1;

  return (
    <div
      style={{
        position: "relative",
        overflow: "hidden",
        background: "#111114",
        border: `6px solid ${isActive ? accent : "#09090B"}`,
        boxShadow: isActive ? `0 0 0 3px #09090B, 0 14px 36px ${accent}55` : "5px 5px 0 #09090B",
        transform: `scale(${boxScale.toFixed(4)})`,
        opacity: isRevealed ? 1 : 0.45,
        zIndex: isActive ? 6 : 2,
        clipPath,
        ...extraStyle,
      }}
    >
      {imgSrc ? (
        <Img
          src={imgSrc}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
            transform: imgMotion,
            filter: isActive ? "contrast(1.06) saturate(1.08)" : "grayscale(0.35) brightness(0.68)",
            opacity: dimOpacity,
          }}
        />
      ) : (
        <div
          style={{
            position: "absolute",
            inset: 0,
            background: `linear-gradient(135deg, ${accent}33, #18181B)`,
          }}
        />
      )}

      {/* 格内激活特效（仅在当前聚焦格播放） */}
      {isActive && panel.effect && (
        <ComicEffectsOverlay effects={[panel.effect]} accent={accent} impactAtSec={0.08} />
      )}

      {/* 分格序号小角标 */}
      <div
        style={{
          position: "absolute",
          top: badgeTop,
          left: 12,
          padding: "4px 11px",
          background: isActive ? accent : "#09090B",
          border: "2.5px solid #09090B",
          color: "#FFFFFF",
          fontSize: 18,
          fontWeight: 900,
          zIndex: 10,
        }}
      >
        #{panelIndex + 1}
      </div>

      {/* 格内拟声词 */}
      {isActive && panel.sfx && (
        <ComicSfxOverlay
          item={{
            text: panel.sfx,
            x: 76,
            y: sfxY,
            rotate: -10,
            style: "impact",
            delaySec: 0.08,
          }}
          accent={accent}
          compact
        />
      )}

      {/* 格内旁白条 / 对话气泡（支持顶部/底部放置以适配斜切分格） */}
      {isRevealed && panel.caption && (
        <div
          style={{
            position: "absolute",
            left: captionPlacement === "top" ? 74 : 14,
            right: 14,
            top: captionPlacement === "top" ? 12 : "auto",
            bottom: captionPlacement === "bottom" ? 14 : "auto",
            padding: "10px 16px",
            background:
              (panel.bubbleStyle || "narration") === "narration" ? "#FEF08A" : "#FFFFFF",
            border: "3px solid #09090B",
            borderRadius: (panel.bubbleStyle || "narration") === "narration" ? 6 : 16,
            boxShadow: "4px 4px 0 #09090B",
            opacity: isActive ? Math.min(1, revealSpring * 1.4) : 0.82,
            transform: isActive ? `translateY(${interpolate(revealSpring, [0, 1], [14, 0]).toFixed(1)}px)` : "none",
            zIndex: 12,
          }}
        >
          {panel.speaker && (
            <span
              style={{
                display: "inline-block",
                marginRight: 8,
                padding: "2px 8px",
                background: accent,
                color: "#FFFFFF",
                fontSize: 16,
                fontWeight: 900,
                borderRadius: 4,
              }}
            >
              {panel.speaker}
            </span>
          )}
          <span style={{ fontSize: 21, fontWeight: 800, color: "#09090B", lineHeight: 1.32 }}>
            {panel.caption}
          </span>
        </div>
      )}
    </div>
  );
};

/**
 * 方案 3B：多格漫画聚焦推进分镜（comic_panels）。
 *
 * 按时间轴权重依次点亮并聚焦 2~4 个漫画分格，支持：
 * - vertical_2（上下双格）
 * - vertical_3（经典三行条漫）
 * - grid_2x2（四格漫画）
 * - hero_plus_2（上 1 大格 + 下 2 小格）
 * - diagonal_2（斜切对决双格）
 */
export const ComicPanelsScene: React.FC<ComicSceneProps> = ({
  slide,
  accent,
  theme,
  durationFrames,
  headerNode,
  footerNode,
  showCaptions,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const panels = (slide.panels || []).slice(0, 4);
  const layout: ComicPanelLayout =
    slide.panelLayout ||
    (panels.length >= 4 ? "grid_2x2" : panels.length === 3 ? "hero_plus_2" : "vertical_2");
  const cleanStage = slide.cleanStage ?? false;

  // 按每格权重切分当前场景的时间段
  const totalWeight = panels.reduce((sum, p) => sum + Math.max(0.2, p.weight ?? 1), 0) || 1;
  const segments: Array<{ start: number; end: number }> = [];
  let cursor = 0;
  for (let i = 0; i < panels.length; i++) {
    const w = Math.max(0.2, panels[i].weight ?? 1);
    const segFrames = i === panels.length - 1 ? durationFrames - cursor : Math.round((w / totalWeight) * durationFrames);
    segments.push({ start: cursor, end: cursor + segFrames });
    cursor += segFrames;
  }

  const effects = slide.effects || [];
  const hasShake = effects.includes("shake");
  const shakeTransform = hasShake
    ? computeShakeTransform(frame, fps, slide.impactAtSec ?? 0.18, slide.shakeIntensity ?? "light")
    : "";

  const renderPanel = (
    panel: ComicPanel,
    i: number,
    extraStyle?: React.CSSProperties,
    clipPath?: string,
    cellOpts?: { badgeTop?: string | number; captionPlacement?: "top" | "bottom"; sfxY?: number },
  ) => {
    const seg = segments[i] || { start: 0, end: durationFrames };
    const isActive = frame >= seg.start && frame < seg.end;
    const isRevealed = frame >= seg.start;
    return (
      <ComicPanelCell
        key={i}
        panel={panel}
        panelIndex={i}
        isActive={isActive}
        isRevealed={isRevealed}
        localFrame={frame - seg.start}
        panelDurationFrames={Math.max(1, seg.end - seg.start)}
        defaultAccent={accent}
        clipPath={clipPath}
        extraStyle={extraStyle}
        badgeTop={cellOpts?.badgeTop}
        captionPlacement={cellOpts?.captionPlacement}
        sfxY={cellOpts?.sfxY}
      />
    );
  };

  return (
    <div
      style={{
        position: "relative",
        width: "100%",
        height: "100%",
        padding: cleanStage ? "34px 36px 36px" : "52px 46px 44px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        gap: 18,
        overflow: "hidden",
        transform: shakeTransform || "none",
      }}
    >
      {!cleanStage && headerNode}

      {/* 漫画页眉标题栏 */}
      {slide.title && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "12px 20px",
            background: "#09090B",
            border: `3px solid ${accent}`,
            boxShadow: "5px 5px 0 rgba(0,0,0,0.45)",
          }}
        >
          <div style={{ fontSize: 34, fontWeight: 900, color: "#FFFFFF", lineHeight: 1.15 }}>
            {slide.title}
          </div>
          {slide.tag && (
            <div
              style={{
                padding: "5px 14px",
                background: accent,
                color: "#FFFFFF",
                fontSize: 18,
                fontWeight: 900,
                flexShrink: 0,
              }}
            >
              {slide.tag}
            </div>
          )}
        </div>
      )}

      {/* 漫画分格主体网格 */}
      <div style={{ flex: 1, position: "relative", minHeight: 0 }}>
        {layout === "diagonal_2" && panels.length >= 2 ? (
          <div style={{ position: "relative", width: "100%", height: "100%" }}>
            {renderPanel(
              panels[0],
              0,
              { position: "absolute", inset: 0 },
              "polygon(0 0, 100% 0, 100% 46%, 0 56%)",
              { badgeTop: 14, captionPlacement: "top", sfxY: 34 },
            )}
            {renderPanel(
              panels[1],
              1,
              { position: "absolute", inset: 0 },
              "polygon(0 58%, 100% 48%, 100% 100%, 0 100%)",
              { badgeTop: "59%", captionPlacement: "bottom", sfxY: 68 },
            )}
            {/* 漫画锋利斜切分割光带 */}
            <svg
              width="100%"
              height="100%"
              viewBox="0 0 100 100"
              preserveAspectRatio="none"
              style={{ position: "absolute", inset: 0, pointerEvents: "none", zIndex: 14 }}
            >
              <line x1="0" y1="57" x2="100" y2="47" stroke="#09090B" strokeWidth="2.4" />
              <line x1="0" y1="57" x2="100" y2="47" stroke={accent} strokeWidth="0.9" />
            </svg>
          </div>
        ) : layout === "hero_plus_2" && panels.length >= 3 ? (
          <div
            style={{
              width: "100%",
              height: "100%",
              display: "grid",
              gridTemplateColumns: "1fr 1fr",
              gridTemplateRows: "1.18fr 1fr",
              gap: 18,
            }}
          >
            {renderPanel(panels[0], 0, { gridColumn: "1 / span 2" })}
            {renderPanel(panels[1], 1)}
            {renderPanel(panels[2], 2)}
          </div>
        ) : layout === "grid_2x2" ? (
          <div
            style={{
              width: "100%",
              height: "100%",
              display: "grid",
              gridTemplateColumns: "1fr 1fr",
              gridTemplateRows: "1fr 1fr",
              gap: 18,
            }}
          >
            {panels.map((p, i) => renderPanel(p, i))}
          </div>
        ) : (
          <div
            style={{
              width: "100%",
              height: "100%",
              display: "grid",
              gridTemplateColumns: "1fr",
              gridTemplateRows: `repeat(${Math.max(panels.length, 1)}, 1fr)`,
              gap: 18,
            }}
          >
            {panels.map((p, i) => renderPanel(p, i))}
          </div>
        )}
      </div>

      {/* 全局特效叠加与全局拟声词 */}
      <ComicEffectsOverlay effects={effects} accent={accent} impactAtSec={slide.impactAtSec} />
      {(slide.sfx || []).map((sfxItem, i) => (
        <ComicSfxOverlay key={`panel-sfx-${i}`} item={sfxItem} accent={accent} />
      ))}

      {cleanStage ? (
        <CleanCaptionBar slide={slide} accent={accent} theme={theme} showCaptions={showCaptions} />
      ) : (
        footerNode
      )}
    </div>
  );
};
