import React from "react";
import { Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { KenBurnsMotion, VideoSlide, VideoThemePalette } from "./types";

interface IllustrationSceneProps {
  slide: VideoSlide;
  accent: string;
  theme: VideoThemePalette;
  durationFrames: number;
  headerNode: React.ReactNode;
  footerNode: React.ReactNode;
}

/**
 * 计算插画镜头的平移与缩放变换矩阵（Ken Burns / 推进 / 拉远 / 横移 / 呼吸）。
 */
export const computeMotionTransform = (
  motion: KenBurnsMotion,
  frame: number,
  durationFrames: number,
): string => {
  const progress = interpolate(frame, [0, Math.max(durationFrames, 1)], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  switch (motion) {
    case "none":
      return "scale(1)";
    case "zoom_out": {
      const scale = interpolate(progress, [0, 1], [1.15, 1.01]);
      return `scale(${scale.toFixed(4)})`;
    }
    case "pan_left": {
      const tx = interpolate(progress, [0, 1], [3.5, -3.5]);
      return `scale(1.12) translateX(${tx.toFixed(2)}%)`;
    }
    case "pan_right": {
      const tx = interpolate(progress, [0, 1], [-3.5, 3.5]);
      return `scale(1.12) translateX(${tx.toFixed(2)}%)`;
    }
    case "ken_burns": {
      const scale = interpolate(progress, [0, 1], [1.03, 1.15]);
      const tx = interpolate(progress, [0, 1], [-2.2, 2.2]);
      const ty = interpolate(progress, [0, 1], [1.6, -1.6]);
      return `scale(${scale.toFixed(4)}) translate(${tx.toFixed(2)}%, ${ty.toFixed(2)}%)`;
    }
    case "float": {
      const wave = Math.sin(progress * Math.PI * 2);
      const scale = 1.05 + 0.03 * Math.sin(progress * Math.PI);
      const ty = wave * 1.4;
      return `scale(${scale.toFixed(4)}) translateY(${ty.toFixed(2)}%)`;
    }
    case "zoom_in":
    default: {
      const scale = interpolate(progress, [0, 1], [1.0, 1.13]);
      return `scale(${scale.toFixed(4)})`;
    }
  }
};

/**
 * 解析插画图片的最终加载地址（优先本地 staticFile，其次远程 URL）。
 */
export const resolveSlideImageSrc = (slide: VideoSlide): string | null => {
  if (slide.imageSrc) {
    return staticFile(slide.imageSrc);
  }
  if (slide.imageUrl) {
    return slide.imageUrl;
  }
  return null;
};

/**
 * 方案 1：动态绘本 / 插画分镜场景组件。
 *
 * 支持 3 种版式：
 * - split（默认）：上半部高清插画视窗（带运镜） + 下半部标题/金句/要点卡
 * - poster / full：全幅沉浸式插画运镜背景 + 底部渐变毛玻璃故事卡片
 * - card：装裱画框卡片（顶部标题 + 居中绘本画框 + 底部要点）
 */
export const IllustrationScene: React.FC<IllustrationSceneProps> = ({
  slide,
  accent,
  theme,
  durationFrames,
  headerNode,
  footerNode,
}) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const isTall = height >= 1700; // 9:16 竖屏 vs 3:4 竖屏

  const layout = slide.layout || "split";
  const motion = slide.motion || "ken_burns";
  const imgSrc = resolveSlideImageSrc(slide);
  const imgTransform = computeMotionTransform(motion, frame, durationFrames);
  const items = slide.points && slide.points.length > 0 ? slide.points : slide.bullets || [];

  const cardEnter = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const textEnter = spring({ frame: frame - 6, fps, config: { damping: 16, stiffness: 120 } });

  // 1. 全幅沉浸绘本 / 海报模式（poster / full）
  if (layout === "poster" || layout === "full") {
    return (
      <div style={{ position: "relative", width: "100%", height: "100%", overflow: "hidden" }}>
        {imgSrc ? (
          <Img
            src={imgSrc}
            style={{
              position: "absolute",
              inset: 0,
              width: "100%",
              height: "100%",
              objectFit: "cover",
              transform: imgTransform,
              transformOrigin: "center center",
            }}
          />
        ) : (
          <div
            style={{
              position: "absolute",
              inset: 0,
              background: `linear-gradient(155deg, ${accent}33 0%, #0F172A 100%)`,
            }}
          />
        )}

        {/* 顶部与底部柔光渐变暗角，确保文字绝对可读 */}
        <div
          style={{
            position: "absolute",
            inset: 0,
            background:
              "linear-gradient(180deg, rgba(15,23,42,0.52) 0%, rgba(15,23,42,0.08) 28%, rgba(15,23,42,0.22) 52%, rgba(15,23,42,0.88) 84%, rgba(15,23,42,0.96) 100%)",
          }}
        />

        <div
          style={{
            position: "relative",
            zIndex: 2,
            height: "100%",
            padding: "56px 52px 48px",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
          }}
        >
          <div>{headerNode}</div>

          <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
            <div
              style={{
                background: "rgba(15, 23, 42, 0.72)",
                backdropFilter: "blur(14px)",
                border: "1.5px solid rgba(255, 255, 255, 0.20)",
                borderRadius: 28,
                padding: "30px 32px",
                boxShadow: "0 20px 48px rgba(2, 6, 23, 0.42)",
                opacity: textEnter,
                transform: `translateY(${interpolate(textEnter, [0, 1], [36, 0])}px)`,
              }}
            >
              <div
                style={{
                  width: 56,
                  height: 6,
                  borderRadius: 999,
                  background: accent,
                  marginBottom: 16,
                }}
              />
              <div
                style={{
                  fontSize: 54,
                  fontWeight: 900,
                  lineHeight: 1.2,
                  color: "#FFFFFF",
                  whiteSpace: "pre-line",
                  marginBottom: slide.subtitle || slide.summary ? 14 : 0,
                }}
              >
                {slide.title}
              </div>
              {slide.subtitle && (
                <div style={{ fontSize: 26, fontWeight: 600, color: "#E2E8F0", lineHeight: 1.48 }}>
                  {slide.subtitle}
                </div>
              )}
              {slide.summary && (
                <div
                  style={{
                    marginTop: 16,
                    padding: "14px 20px",
                    borderRadius: 16,
                    background: "rgba(255, 255, 255, 0.12)",
                    borderLeft: `5px solid ${accent}`,
                    fontSize: 24,
                    fontWeight: 700,
                    color: "#F8FAFC",
                    lineHeight: 1.45,
                  }}
                >
                  {slide.summary}
                </div>
              )}
              {items.length > 0 && (
                <div style={{ marginTop: 18, display: "flex", flexDirection: "column", gap: 12 }}>
                  {items.slice(0, 3).map((pt, i) => {
                    const ptEnter = spring({
                      frame: frame - (12 + i * 7),
                      fps,
                      config: { damping: 15, stiffness: 130 },
                    });
                    return (
                      <div
                        key={i}
                        style={{
                          opacity: ptEnter,
                          transform: `translateX(${interpolate(ptEnter, [0, 1], [-20, 0])}px)`,
                          display: "flex",
                          alignItems: "center",
                          gap: 14,
                          fontSize: 24,
                          fontWeight: 700,
                          color: "#F1F5F9",
                        }}
                      >
                        <span
                          style={{
                            width: 12,
                            height: 12,
                            borderRadius: "50%",
                            background: accent,
                            flexShrink: 0,
                          }}
                        />
                        <span>{pt}</span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {footerNode}
          </div>
        </div>
      </div>
    );
  }

  // 2. 分屏绘本模式（split）与画框装裱模式（card）
  const isCardLayout = layout === "card";
  const frameHeight = isCardLayout ? (isTall ? 660 : 480) : isTall ? 700 : 510;

  return (
    <div
      style={{
        height: "100%",
        padding: "56px 52px 48px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
      }}
    >
      <div>
        {headerNode}

        {isCardLayout && (
          <div
            style={{
              marginBottom: 20,
              opacity: textEnter,
              transform: `translateY(${interpolate(textEnter, [0, 1], [28, 0])}px)`,
            }}
          >
            <div
              style={{
                fontSize: 54,
                fontWeight: 900,
                lineHeight: 1.2,
                color: theme.textPrimary,
                whiteSpace: "pre-line",
                marginBottom: 10,
              }}
            >
              {slide.title}
            </div>
            {slide.subtitle && (
              <div style={{ fontSize: 25, fontWeight: 600, color: theme.textSecondary, lineHeight: 1.45 }}>
                {slide.subtitle}
              </div>
            )}
          </div>
        )}
      </div>

      {/* 中间主体区：插画视窗 + 要点卡片 */}
      <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center", gap: 22 }}>
        <div
          style={{
            width: "100%",
            height: frameHeight,
            borderRadius: isCardLayout ? 32 : 28,
            padding: isCardLayout ? 14 : 0,
            background: isCardLayout ? theme.surfaceBg : "transparent",
            border: isCardLayout ? `2px solid ${theme.surfaceBorder}` : `3px solid ${accent}33`,
            boxShadow: theme.surfaceShadow,
            overflow: "hidden",
            opacity: cardEnter,
            transform: `scale(${interpolate(cardEnter, [0, 1], [0.94, 1])})`,
          }}
        >
          <div
            style={{
              width: "100%",
              height: "100%",
              borderRadius: isCardLayout ? 22 : 25,
              overflow: "hidden",
              position: "relative",
              background: theme.isDark ? "#1E293B" : "#E2E8F0",
            }}
          >
            {imgSrc ? (
              <Img
                src={imgSrc}
                style={{
                  width: "100%",
                  height: "100%",
                  objectFit: "cover",
                  transform: imgTransform,
                  transformOrigin: "center center",
                }}
              />
            ) : (
              <div
                style={{
                  width: "100%",
                  height: "100%",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontSize: 26,
                  fontWeight: 700,
                  color: theme.textMuted,
                }}
              >
                请在 spec.json 中配置 slide.image 插画路径
              </div>
            )}
          </div>
        </div>

        {/* 下半部文字与要点卡 */}
        <div
          style={{
            background: theme.surfaceBg,
            border: `2px solid ${theme.surfaceBorder}`,
            borderRadius: 26,
            padding: "24px 28px",
            boxShadow: theme.surfaceShadow,
            opacity: textEnter,
            transform: `translateY(${interpolate(textEnter, [0, 1], [30, 0])}px)`,
          }}
        >
          {!isCardLayout && (
            <>
              <div
                style={{
                  fontSize: 44,
                  fontWeight: 900,
                  lineHeight: 1.22,
                  color: theme.textPrimary,
                  whiteSpace: "pre-line",
                  marginBottom: slide.subtitle ? 10 : 12,
                }}
              >
                {slide.title}
              </div>
              {slide.subtitle && (
                <div
                  style={{
                    fontSize: 24,
                    fontWeight: 600,
                    color: theme.textSecondary,
                    lineHeight: 1.45,
                    marginBottom: slide.summary || items.length > 0 ? 14 : 0,
                  }}
                >
                  {slide.subtitle}
                </div>
              )}
            </>
          )}

          {slide.summary && (
            <div
              style={{
                padding: "14px 18px",
                borderRadius: 16,
                background: `${accent}14`,
                borderLeft: `5px solid ${accent}`,
                fontSize: 24,
                fontWeight: 800,
                color: theme.textPrimary,
                lineHeight: 1.45,
                marginBottom: items.length > 0 ? 14 : 0,
              }}
            >
              {slide.summary}
            </div>
          )}

          {items.length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              {items.slice(0, 3).map((pt, i) => {
                const ptSpring = spring({
                  frame: frame - (12 + i * 8),
                  fps,
                  config: { damping: 15, stiffness: 130 },
                });
                return (
                  <div
                    key={i}
                    style={{
                      opacity: ptSpring,
                      transform: `translateY(${interpolate(ptSpring, [0, 1], [20, 0])}px)`,
                      display: "flex",
                      alignItems: "center",
                      gap: 14,
                    }}
                  >
                    <div
                      style={{
                        width: 38,
                        height: 38,
                        borderRadius: 12,
                        background: accent,
                        color: "#FFFFFF",
                        fontSize: 19,
                        fontWeight: 900,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        flexShrink: 0,
                      }}
                    >
                      {String(i + 1).padStart(2, "0")}
                    </div>
                    <div style={{ fontSize: 24, fontWeight: 700, color: theme.textPrimary, lineHeight: 1.4 }}>
                      {pt}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      <div>{footerNode}</div>
    </div>
  );
};
