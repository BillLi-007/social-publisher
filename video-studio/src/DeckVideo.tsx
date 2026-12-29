import React from "react";
import {
  AbsoluteFill,
  Audio,
  Img,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { CedarBloomScene } from "./CedarBloomScene";
import { computeShakeTransform } from "./ComicEffects";
import { ComicPanelsScene, ComicStageScene } from "./ComicScene";
import { DynamicCaption } from "./DynamicCaption";
import { IllustrationScene, computeMotionTransform, resolveSlideImageSrc } from "./IllustrationScene";
import { MgIcon } from "./MgIcons";
import { MgChatScene, MgCompareScene, MgFlowScene, MgRingsScene } from "./MgScene";
import { PuppetStageScene } from "./PuppetStageScene";
import { StickmanScene } from "./StickmanScene";
import { VideoClipScene } from "./VideoClipScene";
import { CaptionStyleName, DeckVideoProps, VideoSlide, VideoThemePalette, resolveTheme } from "./types";

export type { DeckVideoProps, VideoSlide } from "./types";

export const DEFAULT_DECK_PROPS: DeckVideoProps = {
  brand: "2025 ANNUAL AI BRIEF",
  theme: "editorial_light",
  slides: [
    {
      kind: "cover",
      tag: "年度硬核复盘",
      title: "2025 中外 AI\n年度大事件速览",
      subtitle: "从开源推理破局，到编程 Agent 全面落地",
      accent: "#2563EB",
      footer: "30 秒看懂 2025 最关键的 3 条主线",
      durationSec: 2.8,
    },
  ],
};

const FONT_FAMILY = '"Microsoft YaHei", "PingFang SC", "Noto Sans SC", "Segoe UI", sans-serif';

/**
 * 渲染通用顶部进度条与标签/页码栏（在插画 poster 深色背景下自动切换高对比浅色样式）。
 */
const SceneHeader: React.FC<{
  slide: VideoSlide;
  index: number;
  total: number;
  brand: string;
  accent: string;
  theme: VideoThemePalette;
  progressRatio: number;
  overlayDark?: boolean;
}> = ({ slide, index, total, brand, accent, theme, progressRatio, overlayDark = false }) => {
  const trackBg = overlayDark ? "rgba(255,255,255,0.24)" : theme.trackBg;
  const pillBg = overlayDark ? "rgba(15,23,42,0.72)" : theme.pillBg;
  const pillText = overlayDark ? "#FFFFFF" : theme.pillText;
  const pageText = overlayDark ? "#F1F5F9" : theme.textMuted;

  return (
    <div>
      <div style={{ width: "100%", height: 8, borderRadius: 999, background: trackBg, overflow: "hidden", marginBottom: 22 }}>
        <div style={{ width: `${progressRatio}%`, height: "100%", background: accent, borderRadius: 999 }} />
      </div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 24 }}>
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 10,
            padding: "10px 22px",
            borderRadius: 999,
            background: pillBg,
            border: overlayDark ? "1px solid rgba(255,255,255,0.22)" : "none",
            color: pillText,
            fontSize: 22,
            fontWeight: 800,
          }}
        >
          <span style={{ width: 10, height: 10, borderRadius: "50%", background: "#38BDF8" }} />
          {slide.tag || brand}
        </div>
        <div style={{ fontSize: 24, fontWeight: 800, color: pageText, letterSpacing: 2 }}>
          {String(index + 1).padStart(2, "0")} / {String(total).padStart(2, "0")}
        </div>
      </div>
    </div>
  );
};

/**
 * 渲染底部词级动态口播字幕条与品牌页脚。
 */
const SceneFooter: React.FC<{
  slide: VideoSlide;
  brand: string;
  accent: string;
  theme: VideoThemePalette;
  showCaptions: boolean;
  captionStyle: CaptionStyleName;
  leadInFrames: number;
  hideBrandBar?: boolean;
}> = ({ slide, brand, accent, theme, showCaptions, captionStyle, leadInFrames, hideBrandBar = false }) => (
  <div>
    {showCaptions && (
      <DynamicCaption
        slide={slide}
        accent={accent}
        theme={theme}
        captionStyle={captionStyle}
        leadInFrames={leadInFrames}
        compact={hideBrandBar}
      />
    )}

    {!hideBrandBar && (
      <div
        style={{
          marginTop: 14,
          padding: "16px 24px",
          borderRadius: 20,
          background: theme.footerBg,
          color: theme.footerText,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
        }}
      >
        <span style={{ fontSize: 21, fontWeight: 600 }}>{slide.footer || brand}</span>
        <span style={{ fontSize: 21, fontWeight: 800, color: "#38BDF8" }}>点赞收藏 · 持续更新</span>
      </div>
    )}
  </div>
);

/**
 * 渲染单页分镜的口播与所有 SFX 音效触发轨（DRY：所有分镜分支统一复用）。
 */
const SceneAudioLayer: React.FC<{
  slide: VideoSlide;
  leadInFrames: number;
  voiceVolume: number;
  fps: number;
}> = ({ slide, leadInFrames, voiceVolume, fps }) => (
  <>
    {slide.audioSrc && (
      <Sequence from={leadInFrames}>
        <Audio src={staticFile(slide.audioSrc)} volume={voiceVolume} />
      </Sequence>
    )}
    {slide.sfxTracks &&
      slide.sfxTracks.map((track, idx) => (
        <Sequence key={`sfx-${idx}`} from={Math.max(0, Math.round(track.atSec * fps))}>
          <Audio src={staticFile(track.src)} volume={track.volume} />
        </Sequence>
      ))}
  </>
);

const SlideScene: React.FC<{
  slide: VideoSlide;
  index: number;
  total: number;
  brand: string;
  theme: VideoThemePalette;
  durationFrames: number;
  showCaptions: boolean;
  captionStyle: CaptionStyleName;
  voiceVolume: number;
}> = ({ slide, index, total, brand, theme, durationFrames, showCaptions, captionStyle, voiceVolume }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const accent = slide.accent || theme.defaultAccent;
  const kind = slide.kind || "bullets";

  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const fadeOut = interpolate(frame, [durationFrames - 10, durationFrames], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  // 场景级入场转场支持（fade / slide_up / zoom / slash / impact / wipe_left）
  const transition = slide.transition || "fade";
  const slashProgress = interpolate(frame, [0, 12], [0, 100], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const sceneOpacity =
    transition === "fade"
      ? Math.min(interpolate(frame, [0, 8], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }), fadeOut)
      : fadeOut;
  const sceneTransform =
    transition === "slide_up"
      ? `translateY(${interpolate(enter, [0, 1], [60, 0]).toFixed(1)}px)`
      : transition === "zoom"
        ? `scale(${interpolate(enter, [0, 1], [0.94, 1]).toFixed(4)})`
        : transition === "impact"
          ? `scale(${interpolate(enter, [0, 1], [1.14, 1]).toFixed(4)}) ${computeShakeTransform(frame, fps, 0.04, "light")}`
          : "none";
  const sceneClipPath =
    transition === "slash"
      ? `polygon(0 0, ${Math.min(100, slashProgress + 18).toFixed(1)}% 0, ${slashProgress.toFixed(1)}% 100%, 0 100%)`
      : transition === "wipe_left"
        ? `inset(0 ${(100 - slashProgress).toFixed(1)}% 0 0)`
        : undefined;

  const progressRatio = ((index + Math.min(frame / Math.max(durationFrames, 1), 1)) / total) * 100;
  const leadInFrames = Math.max(0, Math.round((slide.audioLeadInSec ?? 0.25) * fps));

  const isPosterIllustration = kind === "illustration" && (slide.layout === "poster" || slide.layout === "full");
  const headerNode = (
    <SceneHeader
      slide={slide}
      index={index}
      total={total}
      brand={brand}
      accent={accent}
      theme={theme}
      progressRatio={progressRatio}
      overlayDark={isPosterIllustration}
    />
  );
  const footerNode = (
    <SceneFooter
      slide={slide}
      brand={brand}
      accent={accent}
      theme={theme}
      showCaptions={showCaptions}
      captionStyle={captionStyle}
      leadInFrames={leadInFrames}
      hideBrandBar={Boolean(slide.cleanStage)}
    />
  );

  const audioLayerNode = (
    <SceneAudioLayer slide={slide} leadInFrames={leadInFrames} voiceVolume={voiceVolume} fps={fps} />
  );

  const bgStyle: React.CSSProperties = {
    backgroundColor: theme.bgColor,
    backgroundImage: theme.bgImage,
    backgroundSize: "100% 100%, 100% 100%, 40px 40px, 40px 40px",
    fontFamily: FONT_FAMILY,
    color: theme.textPrimary,
    opacity: sceneOpacity,
    transform: sceneTransform,
    clipPath: sceneClipPath,
  };

  // 分支 -1：Cedar Shed 局部显色电影感卡点分镜（透明背景配合 DeckVideo 叠化变速转场，实现无缝丝滑衔接）
  if (kind === "cedar_bloom") {
    return (
      <AbsoluteFill style={{ backgroundColor: "transparent", fontFamily: FONT_FAMILY }}>
        {audioLayerNode}
        <CedarBloomScene
          slide={slide}
          accent={accent}
          durationFrames={durationFrames}
          overlapFrames={0}
          index={index}
          total={total}
        />
      </AbsoluteFill>
    );
  }

  // 分支 0：方案 3（2.5D 分层动态漫）、路线 B（2D 角色对口型）、路线 A（AI 视频片段）与方案 B（火柴人白板一笔画）
  if (
    kind === "comic_stage" ||
    kind === "comic_panels" ||
    kind === "puppet_stage" ||
    kind === "video_clip" ||
    kind === "stickman_sketch"
  ) {
    return (
      <AbsoluteFill style={bgStyle}>
        {audioLayerNode}
        {kind === "stickman_sketch" ? (
          <StickmanScene
            slide={slide}
            accent={accent}
            theme={theme}
            durationFrames={durationFrames}
            leadInFrames={leadInFrames}
            headerNode={headerNode}
            footerNode={footerNode}
          />
        ) : kind === "comic_stage" ? (
          <ComicStageScene
            slide={slide}
            accent={accent}
            theme={theme}
            durationFrames={durationFrames}
            headerNode={headerNode}
            footerNode={footerNode}
            showCaptions={showCaptions}
          />
        ) : kind === "comic_panels" ? (
          <ComicPanelsScene
            slide={slide}
            accent={accent}
            theme={theme}
            durationFrames={durationFrames}
            headerNode={headerNode}
            footerNode={footerNode}
            showCaptions={showCaptions}
          />
        ) : kind === "video_clip" ? (
          <VideoClipScene
            slide={slide}
            accent={accent}
            theme={theme}
            durationFrames={durationFrames}
            headerNode={headerNode}
            footerNode={footerNode}
            showCaptions={showCaptions}
          />
        ) : (
          <PuppetStageScene
            slide={slide}
            accent={accent}
            theme={theme}
            durationFrames={durationFrames}
            leadInFrames={leadInFrames}
            headerNode={headerNode}
            footerNode={footerNode}
            showCaptions={showCaptions}
          />
        )}
      </AbsoluteFill>
    );
  }

  // 分支 1：方案 1 动态插画绘本分镜（illustration）
  if (kind === "illustration") {
    return (
      <AbsoluteFill style={bgStyle}>
        {audioLayerNode}
        <IllustrationScene
          slide={slide}
          accent={accent}
          theme={theme}
          durationFrames={durationFrames}
          headerNode={headerNode}
          footerNode={footerNode}
        />
      </AbsoluteFill>
    );
  }

  // 分支 2：带背景插画的沉浸式封面（cover + image）
  const coverImgSrc = kind === "cover" ? resolveSlideImageSrc(slide) : null;
  if (kind === "cover" && coverImgSrc) {
    const coverTransform = computeMotionTransform(slide.motion || "zoom_in", frame, durationFrames);
    return (
      <AbsoluteFill style={{ ...bgStyle, overflow: "hidden" }}>
        {audioLayerNode}
        <Img
          src={coverImgSrc}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
            transform: coverTransform,
          }}
        />
        <div
          style={{
            position: "absolute",
            inset: 0,
            background:
              "linear-gradient(180deg, rgba(15,23,42,0.58) 0%, rgba(15,23,42,0.28) 40%, rgba(15,23,42,0.86) 80%, rgba(15,23,42,0.96) 100%)",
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
          <SceneHeader
            slide={slide}
            index={index}
            total={total}
            brand={brand}
            accent={accent}
            theme={theme}
            progressRatio={progressRatio}
            overlayDark
          />
          <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
            <div
              style={{
                opacity: enter,
                transform: `translateY(${interpolate(enter, [0, 1], [40, 0])}px)`,
              }}
            >
              {slide.icon && (
                <div
                  style={{
                    width: 82,
                    height: 82,
                    borderRadius: 24,
                    background: accent,
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    marginBottom: 22,
                    boxShadow: `0 14px 30px ${accent}66`,
                  }}
                >
                  <MgIcon name={slide.icon} size={42} color="#FFFFFF" />
                </div>
              )}
              <div
                style={{
                  fontSize: 78,
                  fontWeight: 900,
                  lineHeight: 1.16,
                  color: "#FFFFFF",
                  whiteSpace: "pre-line",
                  textShadow: "0 8px 28px rgba(2,6,23,0.45)",
                  marginBottom: 18,
                }}
              >
                {slide.title}
              </div>
              {slide.subtitle && (
                <div style={{ fontSize: 30, fontWeight: 600, color: "#E2E8F0", lineHeight: 1.48 }}>
                  {slide.subtitle}
                </div>
              )}
            </div>
            {footerNode}
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  // 分支 3：MG 矢量动画分镜（mg_flow / mg_compare / mg_chat / mg_rings）及经典 PPT 数据分镜（cover / bullets / bars / outro）
  const titleY = interpolate(enter, [0, 1], [38, 0]);
  const metricVal =
    slide.metricNumber !== undefined
      ? Math.round(
          interpolate(frame, [6, 36], [0, slide.metricNumber], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
        )
      : null;

  const isMgKind = kind === "mg_flow" || kind === "mg_compare" || kind === "mg_chat" || kind === "mg_rings";

  return (
    <AbsoluteFill style={{ ...bgStyle, padding: "58px 54px 48px" }}>
      {audioLayerNode}

      <div style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", height: "100%" }}>
        <div>
          {headerNode}

          <div style={{ transform: `translateY(${titleY}px)`, opacity: enter }}>
            <div style={{ display: "flex", alignItems: "center", gap: 18, marginBottom: 16 }}>
              {slide.icon && (
                <div
                  style={{
                    width: kind === "cover" ? 80 : 64,
                    height: kind === "cover" ? 80 : 64,
                    borderRadius: 20,
                    background: `linear-gradient(135deg, ${accent}, ${accent}CC)`,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    flexShrink: 0,
                    boxShadow: `0 12px 24px ${accent}40`,
                  }}
                >
                  <MgIcon name={slide.icon} size={kind === "cover" ? 42 : 34} color="#FFFFFF" />
                </div>
              )}
              <div
                style={{
                  fontSize: kind === "cover" ? 78 : isMgKind ? 54 : 60,
                  fontWeight: 900,
                  lineHeight: 1.18,
                  color: theme.textPrimary,
                  whiteSpace: "pre-line",
                }}
              >
                {slide.title}
              </div>
            </div>
            {slide.subtitle && (
              <div
                style={{
                  fontSize: isMgKind ? 26 : 29,
                  fontWeight: 600,
                  color: theme.textSecondary,
                  lineHeight: 1.46,
                  marginBottom: 22,
                }}
              >
                {slide.subtitle}
              </div>
            )}
          </div>

          {metricVal !== null && (
            <div
              style={{
                background: theme.surfaceBg,
                border: `3px solid ${accent}`,
                borderRadius: 26,
                padding: "24px 32px",
                marginBottom: 22,
                boxShadow: theme.surfaceShadow,
                display: "flex",
                alignItems: "baseline",
                justifyContent: "space-between",
                transform: `scale(${interpolate(enter, [0, 1], [0.92, 1])})`,
              }}
            >
              <div style={{ fontSize: 74, fontWeight: 900, color: accent, lineHeight: 1 }}>
                {metricVal}
                {slide.metricSuffix || ""}
              </div>
              <div style={{ fontSize: 23, fontWeight: 800, color: theme.textPrimary, maxWidth: "60%", textAlign: "right" }}>
                {slide.metricLabel || ""}
              </div>
            </div>
          )}
        </div>

        {/* 主体区域：按分镜类型分发 */}
        {kind === "mg_flow" ? (
          <MgFlowScene slide={slide} accent={accent} theme={theme} />
        ) : kind === "mg_compare" ? (
          <MgCompareScene slide={slide} accent={accent} theme={theme} />
        ) : kind === "mg_chat" ? (
          <MgChatScene slide={slide} accent={accent} theme={theme} />
        ) : kind === "mg_rings" ? (
          <MgRingsScene slide={slide} accent={accent} theme={theme} />
        ) : (
          <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center", gap: 20 }}>
            {slide.bullets &&
              slide.bullets.map((b, i) => {
                const itemSpring = spring({
                  frame: frame - (10 + i * 9),
                  fps,
                  config: { damping: 15, stiffness: 130 },
                });
                const itemY = interpolate(itemSpring, [0, 1], [36, 0]);
                return (
                  <div
                    key={i}
                    style={{
                      opacity: itemSpring,
                      transform: `translateY(${itemY}px)`,
                      background: theme.surfaceBg,
                      border: `2px solid ${theme.surfaceBorder}`,
                      borderRadius: 24,
                      padding: "24px 26px",
                      boxShadow: theme.surfaceShadow,
                      display: "flex",
                      alignItems: "center",
                      gap: 18,
                    }}
                  >
                    <div
                      style={{
                        width: 52,
                        height: 52,
                        borderRadius: 16,
                        background: accent,
                        color: "#FFFFFF",
                        fontSize: 23,
                        fontWeight: 900,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        flexShrink: 0,
                      }}
                    >
                      {String(i + 1).padStart(2, "0")}
                    </div>
                    <div style={{ fontSize: 27, fontWeight: 700, color: theme.textPrimary, lineHeight: 1.4 }}>{b}</div>
                  </div>
                );
              })}

            {slide.bars &&
              slide.bars.map((bar, i) => {
                const barSpring = spring({
                  frame: frame - (10 + i * 10),
                  fps,
                  config: { damping: 18, stiffness: 90 },
                });
                const widthPct = interpolate(barSpring, [0, 1], [0, Math.max(8, Math.min(100, bar.percent))]);
                return (
                  <div
                    key={i}
                    style={{
                      background: theme.surfaceBg,
                      border: `2px solid ${theme.surfaceBorder}`,
                      borderRadius: 24,
                      padding: "22px 26px",
                      boxShadow: theme.surfaceShadow,
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 14 }}>
                      <span style={{ fontSize: 26, fontWeight: 800, color: theme.textPrimary }}>{bar.name}</span>
                      <span style={{ fontSize: 30, fontWeight: 900, color: bar.color || accent }}>{bar.valueLabel}</span>
                    </div>
                    <div style={{ width: "100%", height: 22, borderRadius: 999, background: theme.trackBg, overflow: "hidden" }}>
                      <div
                        style={{
                          width: `${widthPct}%`,
                          height: "100%",
                          borderRadius: 999,
                          background: bar.color || accent,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
          </div>
        )}

        {footerNode}
      </div>
    </AbsoluteFill>
  );
};

export const DeckVideo: React.FC<DeckVideoProps> = ({
  brand = "XHS MOTION DECK",
  theme: themeName,
  slides,
  audioResolved,
}) => {
  const { fps, durationInFrames } = useVideoConfig();
  const safeSlides = slides && slides.length > 0 ? slides : (DEFAULT_DECK_PROPS.slides ?? []);
  const theme = resolveTheme(themeName);

  // 预先计算每页起止帧与是否包含口播（cedar_bloom 卡点分镜允许短至 0.6s 严丝合缝对齐真实鼓点）
  const timeline: Array<{ slide: VideoSlide; from: number; dur: number }> = [];
  let cursor = 0;
  for (const slide of safeSlides) {
    const minFrames = slide.kind === "cedar_bloom" ? Math.round(fps * 0.6) : fps * 1.5;
    const dur = Math.max(minFrames, Math.round((slide.durationSec ?? 3.5) * fps));
    timeline.push({ slide, from: cursor, dur });
    cursor += dur;
  }

  const bgmSrc = audioResolved?.bgmSrc || "";
  const baseBgmVol = audioResolved?.bgmVolume ?? 0.3;
  const duckBgmVol = audioResolved?.bgmDuckVolume ?? 0.13;
  const voiceVol = audioResolved?.voiceVolume ?? 1.0;
  const showCaptions = Boolean(audioResolved?.showCaptions);
  const captionStyle: CaptionStyleName = audioResolved?.captionStyle || "karaoke";

  const isCedarDeck = safeSlides.length > 0 && safeSlides[0].kind === "cedar_bloom";
  // 动态计算每一帧的 BGM 音量：cedar_bloom 首拍不淡入（音频已做 8ms 无损斜坡），结尾保留最后 0.35s 干脆收尾
  const calcBgmVolume = (f: number): number => {
    const fadeInFrames = isCedarDeck ? 1 : Math.max(1, Math.round(fps * 0.6));
    const fadeOutFrames = Math.max(1, Math.round(fps * (isCedarDeck ? 0.35 : 1.2)));
    const fadeIn = isCedarDeck
      ? 1
      : interpolate(f, [0, fadeInFrames], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
    const fadeOut = interpolate(f, [Math.max(0, durationInFrames - fadeOutFrames), durationInFrames], [1, 0], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    });
    const activeSeg = timeline.find((seg) => f >= seg.from && f < seg.from + seg.dur);
    const targetVol = activeSeg?.slide.audioSrc ? duckBgmVol : baseBgmVol;
    return targetVol * fadeIn * fadeOut;
  };

  const rootBg: React.CSSProperties = isCedarDeck
    ? { backgroundColor: "#05070B" }
    : {
        backgroundColor: theme.bgColor,
        backgroundImage: theme.bgImage,
        backgroundSize: "100% 100%, 100% 100%, 40px 40px, 40px 40px",
      };

  const cedarOverlapFrames = 0;

  return (
    <AbsoluteFill style={rootBg}>
      {bgmSrc && <Audio src={staticFile(bgmSrc)} loop volume={calcBgmVolume} />}
      {timeline.map((seg, idx) => {
        // cedar_bloom 启用 8 帧底部延展叠化，与下一幕变速入场无缝融合且不改变任何小节精确起止帧
        const extraTail =
          seg.slide.kind === "cedar_bloom" && idx < timeline.length - 1 ? cedarOverlapFrames : 0;
        return (
          <Sequence key={idx} from={seg.from} durationInFrames={seg.dur + extraTail}>
            <SlideScene
              slide={seg.slide}
              index={idx}
              total={timeline.length}
              brand={brand}
              theme={theme}
              durationFrames={seg.dur}
              showCaptions={showCaptions}
              captionStyle={captionStyle}
              voiceVolume={voiceVol}
            />
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
