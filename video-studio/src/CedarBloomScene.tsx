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
 * 计算紧贴瞬态鼓点的干脆微震脉冲（第 0 帧瞬间弹起、5 帧内干脆回稳，赋予电闸式点亮真实的听觉冲击力）。
 */
const computeSmoothBeatPulse = (frame: number, hitFrame: number, amplitude: number): number => {
  const df = frame - hitFrame;
  if (df < 0 || df > 7) {
    return 0;
  }
  const rise = df === 0 ? 0.72 : 1.0;
  return amplitude * rise * Math.exp(-Math.max(0, df - 1) * 0.58);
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

  const mainImgSrc = resolveSlideImageSrc(slide);
  const mask1Src = resolveMaskSrc(slide.accentMask1Src, slide.accentMask1Url);
  const mask2Src = resolveMaskSrc(slide.accentMask2Src, slide.accentMask2Url);
  const mask3Src = resolveMaskSrc(slide.accentMask3Src, slide.accentMask3Url);

  const beat1Sec = slide.beat1Sec ?? 0.43;
  const fullBloomAtSec = slide.fullBloomAtSec ?? 0.86;
  const hasDistinctBeat2 =
    typeof slide.beat2Sec === "number" &&
    slide.beat2Sec > beat1Sec + 0.06 &&
    slide.beat2Sec < fullBloomAtSec - 0.06;
  const beat2Sec = hasDistinctBeat2 ? (slide.beat2Sec as number) : fullBloomAtSec;
  const hasDistinctBeat3 =
    hasDistinctBeat2 &&
    typeof slide.beat3Sec === "number" &&
    slide.beat3Sec > beat2Sec + 0.06 &&
    slide.beat3Sec < fullBloomAtSec - 0.06;
  const beat3Sec = hasDistinctBeat3 ? (slide.beat3Sec as number) : fullBloomAtSec;
  const litBrightness = Math.max(1.0, Math.min(1.24, slide.litBrightness ?? 1.09));
  const focalX = slide.focalX ?? 50;
  const focalY = slide.focalY ?? 52;
  const bloomColor = slide.bloomColor || accent || "#F59E0B";
  const textPolarity = slide.textPolarity || "light";
  const showArcAccent = slide.showArcAccent !== false;
  const isOutro = Boolean(slide.isOutro);
  const objectPosition = slide.objectPosition || "50% 50%";

  // 0. 刀锋级 1 帧干脆切镜（无模糊重影拖尾，仅 4 帧干脆微推落位，切镜瞬态 100% 咬死鼓点）
  const entryOpacity =
    index === 0
      ? interpolate(frame, [0, 2], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        })
      : 1;

  const entryZoomBoost =
    index === 0
      ? 1.0
      : interpolate(frame, [0, 4], [1.046, 1.0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.poly(4)),
        });

  // 尾幕全彩盛放后充分保持明亮定格，仅在最末尾 4 帧（0.13s）干脆收尾
  const outroFadeOut =
    index === total - 1
      ? interpolate(frame, [Math.max(0, durationFrames - 4), durationFrames], [1, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.in(Easing.quad),
        })
      : 1.0;

  // 1. 精确帧索引锁死鼓点瞬态（所有视觉开关都在对应鼓点那 1 帧立刻翻开，绝不慢爬滞后！）
  const mask1Start = Math.max(1, Math.round(beat1Sec * fps));
  const mask2Start = Math.max(mask1Start + 2, Math.round(beat2Sec * fps));
  const mask3Start = Math.max(mask2Start + 2, Math.round(beat3Sec * fps));
  const bloomStartFrame = Math.max(mask1Start + 2, Math.round(fullBloomAtSec * fps));

  // 像素锁定运镜 + 精准踩在每个逐物点亮鼓点上的干脆镜头弹跳
  const baseMotion = computeMotionTransform(slide.motion || "zoom_in", frame, durationFrames);
  const bassEnergy = sampleSmoothedEnvelope(slide.audioEnvelope, frame);
  const pulseScale =
    1 +
    bassEnergy * 0.0055 +
    computeSmoothBeatPulse(frame, mask1Start, 0.017) +
    (hasDistinctBeat2 ? computeSmoothBeatPulse(frame, mask2Start, 0.016) : 0) +
    (hasDistinctBeat3 ? computeSmoothBeatPulse(frame, mask3Start, 0.018) : 0) +
    computeSmoothBeatPulse(frame, bloomStartFrame, 0.030);
  const finalScale = entryZoomBoost * pulseScale;
  const lockedTransform = `${baseMotion} scale(${finalScale.toFixed(4)})`;

  // 2. 第 1 物体点亮（电闸式 2 帧瞬亮 + 独立点亮光泽脉冲）
  const mask1Opacity =
    frame < mask1Start
      ? 0
      : interpolate(frame, [mask1Start, mask1Start + 2], [0.74, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.quad),
        });
  const mask1Flash =
    frame >= mask1Start && frame <= mask1Start + 4
      ? interpolate(frame, [mask1Start, mask1Start + 4], [0.14, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        })
      : 0;

  // 3. 第 2 物体点亮（2 帧电闸式瞬亮 + 独立点亮光泽脉冲）
  const mask2Opacity =
    !hasDistinctBeat2 || frame < mask2Start
      ? 0
      : interpolate(frame, [mask2Start, mask2Start + 2], [0.74, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.quad),
        });
  const mask2Flash =
    hasDistinctBeat2 && frame >= mask2Start && frame <= mask2Start + 4
      ? interpolate(frame, [mask2Start, mask2Start + 4], [0.14, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        })
      : 0;

  // 3b. 第 3 物体点亮（2 帧电闸式瞬亮 + 独立点亮光泽脉冲）
  const mask3Opacity =
    !hasDistinctBeat3 || frame < mask3Start
      ? 0
      : interpolate(frame, [mask3Start, mask3Start + 2], [0.74, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.quad),
        });
  const mask3Flash =
    hasDistinctBeat3 && frame >= mask3Start && frame <= mask3Start + 4
      ? interpolate(frame, [mask3Start, mask3Start + 4], [0.14, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        })
      : 0;

  // 4. 全屏全部点亮（电闸开大灯式 2 帧瞬亮：全画幅同步 0 -> 0.72 -> 1.00，绝不从角落慢爬拖后腿！）
  const rawBloomT =
    frame < bloomStartFrame
      ? 0
      : interpolate(frame, [bloomStartFrame, bloomStartFrame + 2], [0.72, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.quad),
        });
  const bloomEndFrame = bloomStartFrame + 3;
  // 点亮瞬间伴随一记 5 帧自然衰减的「灯火骤亮」光泽脉冲（+0.14 -> 0），让鼓点落点肉眼极度爽脆
  const bloomFlashLift =
    frame >= bloomStartFrame && frame <= bloomStartFrame + 5
      ? interpolate(frame, [bloomStartFrame, bloomStartFrame + 5], [0.14, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.quad),
        })
      : 0;
  const activeFullBrightness = litBrightness + bloomFlashLift;
  const activeMask1Brightness = Math.min(1.24, litBrightness + 0.05 + mask1Flash);
  const activeMask2Brightness = Math.min(1.24, litBrightness + 0.05 + mask2Flash);
  const activeMask3Brightness = Math.min(1.24, litBrightness + 0.05 + mask3Flash);

  // 全屏瞬亮时扩散一圈极轻 5 帧弧光冲击波增强视觉踩拍感
  const ringT =
    frame >= bloomStartFrame && frame <= bloomStartFrame + 6
      ? interpolate(frame, [bloomStartFrame, bloomStartFrame + 6], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.cubic),
        })
      : 0;
  const bloomRadiusPct = ringT * 165;
  const waveRingOpacity = frame >= bloomStartFrame && frame <= bloomStartFrame + 5 ? (1 - ringT) * 0.28 : 0;
  const waveRingInner = Math.max(0, bloomRadiusPct - 20);
  const waveRingMid = Math.max(0, bloomRadiusPct - 8);

  // 5. 极简高级双语排版动画（随 1 帧切镜干脆浮现）
  const titleIn = interpolate(frame, [0, 5], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const titleOut = 1;
  const titleOpacity = titleIn * titleOut;
  const titleY = interpolate(titleIn, [0, 1], [8, 0]);
  const lineGlow = frame >= mask1Start ? 1 : 0.42;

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
      {/* Layer 0：通透干净的银盐电影黑白底图（brightness 0.92 明快不发黑，同时保留鲜明的色彩跃升空间） */}
      {mainImgSrc && (
        <Img
          src={mainImgSrc}
          style={{
            ...imgCommonStyle,
            filter: "grayscale(100%) contrast(1.06) brightness(0.92)",
          }}
        />
      )}

      {/* 极轻黑白暗角（10% 轻压边缘，全彩点亮瞬间彻底归零 opacity=0） */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background:
            "radial-gradient(ellipse at 50% 48%, rgba(2, 6, 23, 0.0) 45%, rgba(2, 6, 23, 0.12) 100%)",
          opacity: Math.max(0, 1 - rawBloomT),
          pointerEvents: "none",
        }}
      />

      {/* Layer 1：第 1 独立物体局部点亮层（2 帧瞬亮 + 独立点亮光泽，在银盐黑白中如宝石跃出） */}
      {mask1Src && mask1Opacity > 0.01 && (
        <Img
          src={mask1Src}
          style={{
            ...imgCommonStyle,
            opacity: mask1Opacity,
            filter: `brightness(${activeMask1Brightness.toFixed(3)}) saturate(1.16)`,
          }}
        />
      )}

      {/* Layer 2：第 2 独立物体局部点亮层（2 帧瞬亮 + 独立点亮光泽） */}
      {mask2Src && mask2Opacity > 0.01 && (
        <Img
          src={mask2Src}
          style={{
            ...imgCommonStyle,
            opacity: mask2Opacity,
            filter: `brightness(${activeMask2Brightness.toFixed(3)}) saturate(1.14)`,
          }}
        />
      )}

      {/* Layer 3：第 3 独立物体局部点亮层（2 帧瞬亮 + 独立点亮光泽） */}
      {mask3Src && mask3Opacity > 0.01 && (
        <Img
          src={mask3Src}
          style={{
            ...imgCommonStyle,
            opacity: mask3Opacity,
            filter: `brightness(${activeMask3Brightness.toFixed(3)}) saturate(1.14)`,
          }}
        />
      )}

      {/* Layer 3：终极鼓点全屏高亮瞬亮层（2 帧全画幅同步开灯，零暗幕遮挡） */}
      {mainImgSrc && rawBloomT > 0.01 && (
        <Img
          src={mainImgSrc}
          style={{
            ...imgCommonStyle,
            opacity: rawBloomT,
            filter: `brightness(${activeFullBrightness.toFixed(3)}) contrast(1.02) saturate(1.06)`,
          }}
        />
      )}

      {/* 全彩扩散前沿的柔和暖金弧光 */}
      {waveRingOpacity > 0.005 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            background: `radial-gradient(ellipse at ${focalX}% ${focalY}%, transparent ${waveRingInner.toFixed(1)}%, ${bloomColor}55 ${waveRingMid.toFixed(1)}%, transparent ${bloomRadiusPct.toFixed(1)}%)`,
            mixBlendMode: "screen",
            opacity: waveRingOpacity,
            pointerEvents: "none",
          }}
        />
      )}

      {/* 极小范围文字局部柔光托底（仅覆于标题字背后 <4% 面积，彻底取消全幅上下黑幕与中心大黑斑，绝不压暗风景！） */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: isOutro
            ? "radial-gradient(ellipse 22% 14% at 50% 50%, rgba(2,6,23,0.28) 0%, rgba(2,6,23,0.0) 100%)"
            : isLightText
              ? "radial-gradient(ellipse 28% 10% at 50% 11.5%, rgba(2,6,23,0.34) 0%, rgba(2,6,23,0.0) 100%)"
              : "radial-gradient(ellipse 28% 10% at 50% 11.5%, rgba(248,250,252,0.34) 0%, rgba(248,250,252,0.0) 100%)",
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
