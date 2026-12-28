import React from "react";
import { Easing, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { computeMotionTransform, resolveSlideImageSrc } from "./IllustrationScene";
import { VideoSlide } from "./types";

interface CedarBloomSceneProps {
  slide: VideoSlide;
  accent: string;
  /** 本幕在时间轴上的名义小节帧数（不含尾部叠化延展帧，用于精准对齐音乐小节线） */
  durationFrames: number;
  /** 场景间丝滑变速叠化重叠帧数（默认 8 帧 ≈ 0.27s） */
  overlapFrames?: number;
  index: number;
  total: number;
}

/**
 * 解析局部显色透明层 PNG 地址（优先 Remotion staticFile，其次远程 URL）。
 */
const resolveMaskSrc = (localSrc?: string, remoteUrl?: string): string | null => {
  if (localSrc) {
    return staticFile(localSrc);
  }
  if (remoteUrl) {
    return remoteUrl;
  }
  return null;
};

/**
 * 计算柔和且紧贴节拍的呼吸律动脉冲（平滑半正弦起音 + 柔顺衰减，杜绝生硬抖动）。
 */
const computeSmoothBeatPulse = (timeSec: number, beatSec: number, amplitude: number): number => {
  const dt = timeSec - beatSec;
  if (dt < 0 || dt > 0.42) {
    return 0;
  }
  const attack = Math.min(1, dt / 0.06);
  const smoothAttack = attack * attack * (3 - 2 * attack);
  return amplitude * smoothAttack * Math.exp(-dt * 8.5);
};

/**
 * 读取当前帧前后 3 帧平滑后的原曲低频鼓点能量（0~1），驱动画面随真实节奏细微呼吸。
 */
const sampleSmoothedEnvelope = (envelope: number[] | undefined, frame: number): number => {
  if (!envelope || envelope.length === 0) {
    return 0;
  }
  let acc = 0;
  let count = 0;
  for (let d = -2; d <= 2; d += 1) {
    const idx = Math.max(0, Math.min(envelope.length - 1, frame + d));
    acc += envelope[idx] || 0;
    count += 1;
  }
  return count > 0 ? acc / count : 0;
};

/**
 * Cedar Shed 局部显色 × 城市弧度丝滑电影感卡点分镜组件（kind: "cedar_bloom"）。
 *
 * 视觉编排：
 * - 切镜处采用 Speed-Ramp Match Cut（离场前 7 帧缓加速推进 + 入场前 8 帧匹配减速叠化落位 + 极轻光学动感柔焦）；
 * - 严格保持 1.0x 原片真实色彩与曝光（零过饱和、零高光爆闪）；
 * - 随 4/4 小节拍点依次呈现：细腻胶片黑白 → Beat 2 主体显色顺滑渐入 → Beat 2.7 次级色彩呼应 → Beat 3 柔边水墨弧光全彩漫染。
 */
export const CedarBloomScene: React.FC<CedarBloomSceneProps> = ({
  slide,
  accent,
  durationFrames,
  overlapFrames = 8,
  index,
  total,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const timeSec = frame / fps;

  const mainImgSrc = resolveSlideImageSrc(slide);
  const mask1Src = resolveMaskSrc(slide.accentMask1Src, slide.accentMask1Url);
  const mask2Src = resolveMaskSrc(slide.accentMask2Src, slide.accentMask2Url);

  const beat1Sec = slide.beat1Sec ?? 0.432;
  const beat2Sec = slide.beat2Sec ?? 0.72;
  const fullBloomAtSec = slide.fullBloomAtSec ?? 0.865;
  const bloomDurationSec = Math.max(0.36, slide.bloomDurationSec ?? 0.62);
  const focalX = slide.focalX ?? 50;
  const focalY = slide.focalY ?? 52;
  const bloomColor = slide.bloomColor || accent || "#F59E0B";
  const textPolarity = slide.textPolarity || "light";
  const showArcAccent = slide.showArcAccent !== false;
  const isOutro = Boolean(slide.isOutro);
  const objectPosition = slide.objectPosition || "50% 50%";

  // 0. 丝滑变速推镜叠化（Speed-Ramp Match Cut）：消除硬切生涩感，让连续 12 幕像一镜到底流动
  const entryOpacity =
    index === 0
      ? interpolate(frame, [0, 8], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.cubic),
        })
      : interpolate(frame, [0, overlapFrames], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.inOut(Easing.cubic),
        });

  const entryZoomBoost =
    index === 0
      ? 1.0
      : interpolate(frame, [0, overlapFrames + 4], [1.068, 1.0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.cubic),
        });

  const entryBlurPx =
    index === 0
      ? 0
      : interpolate(frame, [0, overlapFrames], [3.2, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.quad),
        });

  // 离场前 7 帧至叠化尾帧温和加速推进，与下一幕减速入场动势无缝衔接
  const exitRampStart = Math.max(0, durationFrames - 7);
  const exitRampEnd = durationFrames + overlapFrames;
  const exitZoomBoost =
    index < total - 1
      ? interpolate(frame, [exitRampStart, exitRampEnd], [1.0, 1.072], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.in(Easing.cubic),
        })
      : 1.0;

  const exitBlurPx =
    index < total - 1
      ? interpolate(frame, [durationFrames - 4, durationFrames + 4], [0, 2.4], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.in(Easing.quad),
        })
      : 0;

  // 尾幕结尾 0.45s 干脆收束（适配紧凑 20 秒节奏，零拖尾）
  const outroFadeOut =
    index === total - 1
      ? interpolate(frame, [Math.max(0, durationFrames - 13), durationFrames], [1, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.inOut(Easing.quad),
        })
      : 1.0;

  // 1. 统一像素锁定的连续运镜 + 原曲低频鼓点呼吸微动 + 变速推镜动势（保证黑白/显色/全彩 100% 像素对齐）
  const baseMotion = computeMotionTransform(slide.motion || "zoom_in", frame, durationFrames + overlapFrames);
  const bassEnergy = sampleSmoothedEnvelope(slide.audioEnvelope, frame);
  const pulseScale =
    1 +
    bassEnergy * 0.0085 +
    computeSmoothBeatPulse(timeSec, beat1Sec, 0.009) +
    computeSmoothBeatPulse(timeSec, fullBloomAtSec, 0.013);
  const finalScale = entryZoomBoost * exitZoomBoost * pulseScale;
  const lockedTransform = `${baseMotion} scale(${finalScale.toFixed(4)})`;
  const motionBlurPx = Math.max(entryBlurPx, exitBlurPx);

  // 2. 第 1 拍语义显色层（平滑立方缓出渐显，严禁生硬跳变与过曝）
  const mask1Start = Math.round(beat1Sec * fps);
  const mask1Opacity = interpolate(frame, [mask1Start, mask1Start + 9], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const mask1Sweep = interpolate(frame, [mask1Start, mask1Start + 12], [20, 145], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });

  // 3. 第 2 拍次级语义显色层（无缝承接主体显色过渡到全彩）
  const mask2Start = Math.round(beat2Sec * fps);
  const mask2Opacity = interpolate(frame, [mask2Start, mask2Start + 10], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });

  // 4. 第 3 拍全彩水墨漫染（36% 超宽柔边羽化 + 丝滑 S 型缓动，如水墨融彩毫无硬圆圈感）
  const bloomStartFrame = Math.round(fullBloomAtSec * fps);
  const bloomEndFrame = bloomStartFrame + Math.max(10, Math.round(bloomDurationSec * fps));
  const rawBloomT = interpolate(frame, [bloomStartFrame, bloomEndFrame], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });
  const bloomRadiusPct = rawBloomT * 176;
  const featherWidth = 36;
  const innerStop = Math.max(0, bloomRadiusPct - featherWidth);
  const fullColorMask =
    rawBloomT <= 0.001
      ? "radial-gradient(circle at 50% 50%, rgba(0,0,0,0) 0%, rgba(0,0,0,0) 100%)"
      : rawBloomT >= 0.995
        ? "none"
        : `radial-gradient(ellipse at ${focalX}% ${focalY}%, rgba(0,0,0,1) ${innerStop.toFixed(1)}%, rgba(0,0,0,0) ${bloomRadiusPct.toFixed(1)}%)`;

  const waveRingOpacity =
    rawBloomT > 0.03 && rawBloomT < 0.93 ? Math.sin(rawBloomT * Math.PI) * 0.16 : 0;
  const waveRingInner = Math.max(0, bloomRadiusPct - 18);
  const waveRingMid = Math.max(0, bloomRadiusPct - 8);

  // 5. 极简高级双语排版动画（与入场叠化同步丝滑浮现，离场前随叠化自然淡出避免双标题重叠）
  const titleIn = interpolate(frame, [2, 13], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const titleOut =
    index < total - 1
      ? interpolate(frame, [durationFrames - 5, durationFrames + 1], [1, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        })
      : 1;
  const titleOpacity = titleIn * titleOut;
  const titleY = interpolate(titleIn, [0, 1], [12, 0]);
  const lineGlow = interpolate(frame, [mask1Start - 2, mask1Start + 8], [0.35, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  // 6. 城市弧度极细穹顶光弧线
  const arcStrokeProgress = interpolate(frame, [2, Math.max(14, bloomEndFrame)], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const isVerticalTall = height >= 1600;
  const isLandscape = width > height;
  const arcBaseY = isLandscape ? height * 0.255 : isVerticalTall ? height * 0.275 : height * 0.29;
  const arcPeakY = arcBaseY - Math.round(height * (isLandscape ? 0.048 : 0.055));
  const arcPathLen = Math.round(width * 1.28);

  const isLightText = textPolarity === "light";
  const primaryTextColor = isLightText ? "#FFFFFF" : "#090D16";
  const subTextColor = isLightText ? "rgba(248, 250, 252, 0.96)" : "rgba(9, 13, 22, 0.90)";
  const textShadow = isLightText
    ? "0 2px 6px rgba(0, 0, 0, 0.95), 0 6px 20px rgba(0, 0, 0, 0.82), 0 0 38px rgba(0, 0, 0, 0.60)"
    : "0 1px 4px rgba(255, 255, 255, 0.95), 0 3px 16px rgba(255, 255, 255, 0.88), 0 0 28px rgba(255, 255, 255, 0.72)";
  const subTextShadow = isLightText
    ? "0 1px 5px rgba(0, 0, 0, 0.98), 0 3px 14px rgba(0, 0, 0, 0.88), 0 0 24px rgba(0, 0, 0, 0.65)"
    : "0 1px 4px rgba(255, 255, 255, 0.98), 0 2px 12px rgba(255, 255, 255, 0.90)";

  const blurFilterPart = motionBlurPx > 0.15 ? ` blur(${motionBlurPx.toFixed(2)}px)` : "";

  const imgCommonStyle: React.CSSProperties = {
    position: "absolute",
    inset: 0,
    width: "100%",
    height: "100%",
    objectFit: "cover",
    objectPosition,
    transform: lockedTransform,
    transformOrigin: `${focalX}% ${focalY}%`,
  };

  return (
    <div
      style={{
        position: "relative",
        width: "100%",
        height: "100%",
        overflow: "hidden",
        opacity: entryOpacity * outroFadeOut,
      }}
    >
      {/* Layer 0：暗部层次更扎实的胶片黑白底图（强化黑白与显色之间的明暗纵深对比） */}
      {mainImgSrc && (
        <Img
          src={mainImgSrc}
          style={{
            ...imgCommonStyle,
            filter: `grayscale(100%) contrast(1.18) brightness(0.89)${blurFilterPart}`,
          }}
        />
      )}

      {/* 电影景深暗角微调（随着全彩漫延柔和回退，保留自然压边层次） */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background:
            "radial-gradient(ellipse at 50% 48%, rgba(2, 6, 23, 0.0) 32%, rgba(2, 6, 23, 0.36) 100%)",
          opacity: 1 - rawBloomT * 0.62,
          pointerEvents: "none",
        }}
      />

      {/* Layer 1：第 1 拍像素级语义显色层（严格 1.0x 原片真实色彩与曝光） */}
      {mask1Src && frame >= mask1Start && (
        <Img
          src={mask1Src}
          style={{
            ...imgCommonStyle,
            opacity: mask1Opacity,
            filter: motionBlurPx > 0.15 ? `blur(${motionBlurPx.toFixed(2)}px)` : undefined,
            WebkitMaskImage:
              mask1Sweep < 140
                ? `radial-gradient(ellipse at ${focalX}% ${focalY}%, rgba(0,0,0,1) ${Math.max(0, mask1Sweep - 32).toFixed(1)}%, rgba(0,0,0,0) ${mask1Sweep.toFixed(1)}%)`
                : "none",
            maskImage:
              mask1Sweep < 140
                ? `radial-gradient(ellipse at ${focalX}% ${focalY}%, rgba(0,0,0,1) ${Math.max(0, mask1Sweep - 32).toFixed(1)}%, rgba(0,0,0,0) ${mask1Sweep.toFixed(1)}%)`
                : "none",
          }}
        />
      )}

      {/* Layer 2：第 2 拍次级语义显色层（严格 1.0x 原片色彩） */}
      {mask2Src && frame >= mask2Start && (
        <Img
          src={mask2Src}
          style={{
            ...imgCommonStyle,
            opacity: mask2Opacity,
            filter: motionBlurPx > 0.15 ? `blur(${motionBlurPx.toFixed(2)}px)` : undefined,
          }}
        />
      )}

      {/* Layer 3：第 3 拍全彩超柔羽化弧光漫染层（严格 1.0x 原片真实色彩与曝光） */}
      {mainImgSrc && rawBloomT > 0.001 && (
        <Img
          src={mainImgSrc}
          style={{
            ...imgCommonStyle,
            filter: motionBlurPx > 0.15 ? `blur(${motionBlurPx.toFixed(2)}px)` : undefined,
            WebkitMaskImage: fullColorMask,
            maskImage: fullColorMask,
          }}
        />
      )}

      {/* 全彩扩散前沿的极轻弧光边沿 */}
      {waveRingOpacity > 0.005 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            background: `radial-gradient(ellipse at ${focalX}% ${focalY}%, transparent ${waveRingInner.toFixed(1)}%, ${bloomColor}44 ${waveRingMid.toFixed(1)}%, transparent ${bloomRadiusPct.toFixed(1)}%)`,
            mixBlendMode: "screen",
            opacity: waveRingOpacity,
            pointerEvents: "none",
          }}
        />
      )}

      {/* 顶部/居中柔性暗场托底保护层（大幅提升亮背景与霞光区的文字阴影对比度，同时保持边缘通透无硬边框） */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: isOutro
            ? "radial-gradient(ellipse 46% 32% at 50% 50%, rgba(2,6,23,0.56) 0%, rgba(2,6,23,0.22) 55%, rgba(2,6,23,0.0) 100%), linear-gradient(180deg, rgba(2,6,23,0.34) 0%, rgba(2,6,23,0.0) 26%, rgba(2,6,23,0.0) 74%, rgba(2,6,23,0.42) 100%)"
            : isLightText
              ? "linear-gradient(180deg, rgba(2,6,23,0.68) 0%, rgba(2,6,23,0.36) 18%, rgba(2,6,23,0.06) 36%, rgba(2,6,23,0.0) 52%, rgba(2,6,23,0.08) 78%, rgba(2,6,23,0.44) 100%)"
              : "linear-gradient(180deg, rgba(248,250,252,0.60) 0%, rgba(248,250,252,0.28) 18%, rgba(248,250,252,0.0) 36%, rgba(2,6,23,0.0) 68%, rgba(2,6,23,0.34) 100%)",
          pointerEvents: "none",
        }}
      />

      {/* 城市弧度极细穹顶光弧线 */}
      {showArcAccent && (
        <svg
          width={width}
          height={height}
          viewBox={`0 0 ${width} ${height}`}
          style={{ position: "absolute", inset: 0, pointerEvents: "none", zIndex: 2, opacity: titleOut }}
        >
          <defs>
            <linearGradient id={`arc-grad-${index}`} x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor={bloomColor} stopOpacity="0" />
              <stop offset="28%" stopColor={isLightText ? "#FFFFFF" : "#334155"} stopOpacity="0.28" />
              <stop offset="50%" stopColor={bloomColor} stopOpacity="0.64" />
              <stop offset="72%" stopColor={isLightText ? "#FFFFFF" : "#334155"} stopOpacity="0.28" />
              <stop offset="100%" stopColor={bloomColor} stopOpacity="0" />
            </linearGradient>
          </defs>
          <path
            d={`M ${-Math.round(width * 0.08)},${arcBaseY.toFixed(1)} Q ${(width * 0.5).toFixed(1)},${arcPeakY.toFixed(1)} ${Math.round(width * 1.08)},${arcBaseY.toFixed(1)}`}
            fill="none"
            stroke={`url(#arc-grad-${index})`}
            strokeWidth={1.6}
            strokeDasharray={arcPathLen}
            strokeDashoffset={Math.round(arcPathLen * (1 - arcStrokeProgress))}
            opacity={0.72}
          />
        </svg>
      )}

      {/* 极简高级双语地标排版 */}
      {isOutro ? (
        <div
          style={{
            position: "absolute",
            inset: 0,
            zIndex: 4,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            padding: "0 72px",
            textAlign: "center",
            opacity: titleOpacity,
            transform: `translateY(${titleY.toFixed(1)}px)`,
          }}
        >
          <div
            style={{
              fontFamily: '"Songti SC", "STSong", "Noto Serif SC", "SimSun", Georgia, serif',
              fontSize: isLandscape ? 94 : isVerticalTall ? 104 : 88,
              fontWeight: 600,
              letterSpacing: "0.38em",
              textIndent: "0.38em",
              color: "#FFFFFF",
              textShadow: "0 3px 10px rgba(0, 0, 0, 0.96), 0 8px 30px rgba(0, 0, 0, 0.88), 0 0 48px rgba(0, 0, 0, 0.65)",
              lineHeight: 1.15,
            }}
          >
            {slide.title}
          </div>
          <div
            style={{
              width: 108,
              height: 2.5,
              marginTop: 18,
              marginBottom: 16,
              background: `linear-gradient(90deg, transparent, ${bloomColor}, transparent)`,
              boxShadow: `0 0 12px ${bloomColor}AA`,
              opacity: lineGlow,
            }}
          />
          {slide.englishTitle && (
            <div
              style={{
                fontFamily: '"Inter", "Helvetica Neue", "Segoe UI", Arial, sans-serif',
                fontSize: isLandscape ? 22 : isVerticalTall ? 24 : 21,
                fontWeight: 600,
                letterSpacing: "0.44em",
                textIndent: "0.44em",
                color: "#FFFFFF",
                textTransform: "uppercase",
                textShadow: "0 2px 8px rgba(0, 0, 0, 0.98), 0 4px 20px rgba(0, 0, 0, 0.90)",
              }}
            >
              {slide.englishTitle}
            </div>
          )}
          {slide.subtitle && (
            <div
              style={{
                marginTop: 20,
                fontFamily: '"Songti SC", "STSong", "Noto Serif SC", "Microsoft YaHei", serif',
                fontSize: isLandscape ? 25 : 28,
                fontWeight: 500,
                letterSpacing: "0.26em",
                textIndent: "0.26em",
                color: "rgba(255, 255, 255, 0.96)",
                textShadow: "0 2px 8px rgba(0, 0, 0, 0.96), 0 4px 18px rgba(0, 0, 0, 0.86)",
              }}
            >
              {slide.subtitle}
            </div>
          )}
        </div>
      ) : (
        <div
          style={{
            position: "absolute",
            top: isLandscape ? "7.2%" : isVerticalTall ? "10.8%" : "9.2%",
            left: 0,
            right: 0,
            zIndex: 4,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            padding: "0 56px",
            textAlign: "center",
            opacity: titleOpacity,
            transform: `translateY(${titleY.toFixed(1)}px)`,
          }}
        >
          <div
            style={{
              fontFamily: '"Songti SC", "STSong", "Noto Serif SC", "SimSun", Georgia, serif',
              fontSize: isLandscape ? 48 : isVerticalTall ? 56 : 48,
              fontWeight: 700,
              letterSpacing: "0.24em",
              textIndent: "0.24em",
              color: primaryTextColor,
              textShadow,
              lineHeight: 1.22,
            }}
          >
            {slide.title}
          </div>

          <div
            style={{
              width: isLandscape ? 48 : 52,
              height: 2.5,
              marginTop: isLandscape ? 10 : 14,
              marginBottom: isLandscape ? 9 : 12,
              borderRadius: 999,
              background: bloomColor,
              boxShadow: `0 0 12px ${bloomColor}AA`,
              opacity: lineGlow,
            }}
          />

          {(slide.englishTitle || slide.subtitle) && (
            <div
              style={{
                fontFamily: '"Inter", "Helvetica Neue", "Segoe UI", Arial, sans-serif',
                fontSize: isLandscape ? 17 : isVerticalTall ? 20 : 18,
                fontWeight: 600,
                letterSpacing: "0.32em",
                textIndent: "0.32em",
                color: subTextColor,
                textTransform: "uppercase",
                textShadow: subTextShadow,
              }}
            >
              {slide.englishTitle || slide.subtitle}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
