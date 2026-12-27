import React from "react";
import {
  Loop,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import {
  ComicBubbleOverlay,
  ComicEffectsOverlay,
  ComicSfxOverlay,
  computeShakeTransform,
} from "./ComicEffects";
import { VideoClipAudioMode, VideoClipLayout, VideoSlide, VideoThemePalette } from "./types";

interface VideoClipSceneProps {
  slide: VideoSlide;
  accent: string;
  theme: VideoThemePalette;
  durationFrames: number;
  headerNode: React.ReactNode;
  footerNode: React.ReactNode;
  showCaptions: boolean;
}

interface NormalizedClip {
  src: string;
  startFrom: number;
  endAt?: number;
  playbackRate: number;
  effectiveFrames: number;
}

/**
 * 解析视频源地址（优先 Remotion staticFile，其次远程 HTTPS URL）。
 */
const resolveVideoUrl = (localSrc?: string, remoteUrl?: string): string | null => {
  if (localSrc) {
    return staticFile(localSrc);
  }
  if (remoteUrl) {
    return remoteUrl;
  }
  return null;
};

/**
 * 将单段 slide.video 或多段 slide.clips 归一化为带帧边界的视频片段序列。
 */
const normalizeClips = (slide: VideoSlide, fps: number, fallbackFrames: number): NormalizedClip[] => {
  const result: NormalizedClip[] = [];

  if (slide.clips && slide.clips.length > 0) {
    for (const item of slide.clips) {
      const src = resolveVideoUrl(item.videoSrc, item.videoUrl);
      if (!src) {
        continue;
      }
      const rate = Math.max(0.25, Math.min(4.0, item.playbackRate ?? slide.playbackRate ?? 1.0));
      const startSec = Math.max(0, item.startSec ?? 0);
      const rawDur = item.clipDurationSec && item.clipDurationSec > 0 ? item.clipDurationSec : fallbackFrames / fps;
      const endSec = item.endSec && item.endSec > startSec ? Math.min(item.endSec, rawDur) : rawDur;
      const effectiveSec = Math.max(0.5, (endSec - startSec) / rate);
      result.push({
        src,
        startFrom: Math.round(startSec * fps),
        endAt: Math.max(Math.round(startSec * fps) + 15, Math.round(endSec * fps)),
        playbackRate: rate,
        effectiveFrames: Math.max(15, Math.round(effectiveSec * fps)),
      });
    }
    return result;
  }

  const singleSrc = resolveVideoUrl(slide.videoSrc, slide.videoUrl);
  if (!singleSrc) {
    return [];
  }

  const rate = Math.max(0.25, Math.min(4.0, slide.playbackRate ?? 1.0));
  const startSec = Math.max(0, slide.clipStartSec ?? 0);
  const rawDur = slide.clipDurationSec && slide.clipDurationSec > 0 ? slide.clipDurationSec : fallbackFrames / fps;
  const endSec =
    slide.clipEndSec && slide.clipEndSec > startSec ? Math.min(slide.clipEndSec, rawDur) : rawDur;
  const effectiveSec = Math.max(0.5, (endSec - startSec) / rate);

  result.push({
    src: singleSrc,
    startFrom: Math.round(startSec * fps),
    endAt: Math.max(Math.round(startSec * fps) + 15, Math.round(endSec * fps)),
    playbackRate: rate,
    effectiveFrames: Math.max(15, Math.round(effectiveSec * fps)),
  });
  return result;
};

/**
 * 计算原片静音与混音音量（支持 mute / keep / duck 三档）。
 */
const resolveClipAudioProps = (
  audioMode: VideoClipAudioMode,
  hasVoiceover: boolean,
  customVolume?: number,
): { muted: boolean; volume: number } => {
  if (audioMode === "mute") {
    return { muted: true, volume: 0 };
  }
  if (audioMode === "duck") {
    const vol = hasVoiceover ? (customVolume ?? 0.22) : 0.85;
    return { muted: false, volume: Math.max(0, Math.min(1, vol)) };
  }
  return { muted: false, volume: Math.max(0, Math.min(1, customVolume ?? 0.85)) };
};

/**
 * 内部视频播放器：统一支持单段无缝循环、多段串联播放、裁切起止点与变速。
 */
const VideoTrackPlayer: React.FC<{
  clips: NormalizedClip[];
  durationFrames: number;
  loop: boolean;
  fit: "cover" | "contain";
  muted: boolean;
  volume: number;
}> = ({ clips, durationFrames, loop, fit, muted, volume }) => {
  if (clips.length === 0) {
    return (
      <div
        style={{
          width: "100%",
          height: "100%",
          background: "linear-gradient(155deg, #0F172A 0%, #1E1B4B 100%)",
        }}
      />
    );
  }

  const videoStyle: React.CSSProperties = {
    width: "100%",
    height: "100%",
    objectFit: fit,
  };

  // 单段视频（自动处理短片无缝循环以对齐较长口播）
  if (clips.length === 1) {
    const clip = clips[0];
    const videoEl = (
      <OffthreadVideo
        src={clip.src}
        startFrom={clip.startFrom}
        endAt={clip.endAt}
        playbackRate={clip.playbackRate}
        muted={muted}
        volume={volume}
        style={videoStyle}
      />
    );
    if (loop && clip.effectiveFrames < durationFrames) {
      return <Loop durationInFrames={clip.effectiveFrames}>{videoEl}</Loop>;
    }
    return videoEl;
  }

  // 多段视频首尾串联（适合长口播自动切换多个 4~6s AI 动漫镜头）
  let cursor = 0;
  const segments = clips.map((clip) => {
    const seg = { clip, from: cursor, dur: clip.effectiveFrames };
    cursor += clip.effectiveFrames;
    return seg;
  });
  const totalChainFrames = Math.max(15, cursor);

  const chainNode = (
    <div style={{ position: "relative", width: "100%", height: "100%" }}>
      {segments.map((seg, idx) => (
        <Sequence key={idx} from={seg.from} durationInFrames={seg.dur}>
          <OffthreadVideo
            src={seg.clip.src}
            startFrom={seg.clip.startFrom}
            endAt={seg.clip.endAt}
            playbackRate={seg.clip.playbackRate}
            muted={muted}
            volume={volume}
            style={videoStyle}
          />
        </Sequence>
      ))}
    </div>
  );

  if (loop && totalChainFrames < durationFrames) {
    return <Loop durationInFrames={totalChainFrames}>{chainNode}</Loop>;
  }
  return chainNode;
};

/**
 * 电影级番剧字幕条（纯净模式下替代厚重 PPT 底栏）。
 */
const CinemaCaptionBar: React.FC<{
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
        background: "rgba(6, 9, 18, 0.86)",
        border: `2.5px solid ${accent}`,
        boxShadow: "0 12px 30px rgba(0,0,0,0.55)",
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
 * 路线 A：AI 动漫 / 番剧视频片段合成场景组件（kind: "video_clip"）。
 *
 * 支持 3 种版式：
 * - full（默认）：全幅沉浸竖屏视频 + 电影暗角 + 可选漫画特效/拟声词/对白气泡 + 字幕
 * - letterbox：电影宽银幕信箱模式（完美呈现 16:9 横屏 AI 动漫片段，上下黑边承载番剧标题与电影字幕）
 * - split：上视频视窗 + 下标题/金句/要点解说卡
 */
export const VideoClipScene: React.FC<VideoClipSceneProps> = ({
  slide,
  accent,
  theme,
  durationFrames,
  headerNode,
  footerNode,
  showCaptions,
}) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const isTall = height >= 1700;

  const layout: VideoClipLayout = slide.clipLayout || "full";
  const fit = slide.clipFit || (layout === "letterbox" ? "contain" : "cover");
  const loop = slide.loop ?? true;
  const cleanStage = slide.cleanStage ?? (layout !== "split");
  const audioProps = resolveClipAudioProps(
    slide.clipAudio || "mute",
    Boolean(slide.audioSrc),
    slide.clipVolume,
  );

  const clips = normalizeClips(slide, fps, durationFrames);
  const effects = slide.effects || [];
  const shakeTransform = effects.includes("shake")
    ? computeShakeTransform(frame, fps, slide.impactAtSec ?? 0.18, slide.shakeIntensity ?? "medium")
    : "";

  const enter = spring({ frame: Math.max(0, frame - 3), fps, config: { damping: 16, stiffness: 135 } });
  const items = slide.points && slide.points.length > 0 ? slide.points : slide.bullets || [];

  // 1. 电影宽银幕信箱模式（letterbox：专为 16:9 横屏 AI 动漫镜头打造）
  if (layout === "letterbox") {
    return (
      <div
        style={{
          position: "relative",
          width: "100%",
          height: "100%",
          overflow: "hidden",
          background:
            "radial-gradient(circle at 50% 48%, rgba(30,41,59,0.55) 0%, #05070E 72%)",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          padding: cleanStage ? "46px 44px 44px" : "52px 48px 44px",
        }}
      >
        {/* 顶栏区域：番剧集数标签与宽银幕主标题 */}
        <div style={{ display: "flex", flexDirection: "column", gap: 16, zIndex: 12 }}>
          {cleanStage ? (
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              {slide.tag ? (
                <div
                  style={{
                    padding: "8px 18px",
                    borderRadius: 999,
                    background: "rgba(15,23,42,0.92)",
                    border: `2.5px solid ${accent}`,
                    color: "#FFFFFF",
                    fontSize: 21,
                    fontWeight: 900,
                    letterSpacing: 1.5,
                  }}
                >
                  {slide.tag}
                </div>
              ) : (
                <div />
              )}
              <div style={{ fontSize: 19, fontWeight: 800, color: "#94A3B8", letterSpacing: 3 }}>
                CINEMA {(slide.clipAspectRatio || "16 / 9").replace(/\s*\/\s*/, ":")}
              </div>
            </div>
          ) : (
            headerNode
          )}

          {slide.title && (
            <div
              style={{
                opacity: enter,
                transform: `translateY(${interpolate(enter, [0, 1], [22, 0]).toFixed(1)}px)`,
                textAlign: "center",
                paddingTop: isTall ? 28 : 8,
              }}
            >
              <div
                style={{
                  fontSize: isTall ? 52 : 44,
                  fontWeight: 900,
                  color: "#FFFFFF",
                  lineHeight: 1.18,
                  whiteSpace: "pre-line",
                  textShadow: `0 6px 26px ${accent}55`,
                }}
              >
                {slide.title}
              </div>
              {slide.subtitle && (
                <div style={{ fontSize: 24, fontWeight: 600, color: "#CBD5E1", marginTop: 10 }}>
                  {slide.subtitle}
                </div>
              )}
            </div>
          )}
        </div>

        {/* 中央宽银幕视频画框（支持 16:9 或 4:3 复古画幅） */}
        <div
          style={{
            position: "relative",
            width: "100%",
            aspectRatio: slide.clipAspectRatio || "16 / 9",
            borderRadius: 20,
            overflow: "hidden",
            border: `4px solid ${accent}`,
            boxShadow: `0 22px 54px rgba(0,0,0,0.75), 0 0 36px ${accent}33`,
            background: "#000000",
            transform: shakeTransform || "none",
            zIndex: 10,
          }}
        >
          <VideoTrackPlayer
            clips={clips}
            durationFrames={durationFrames}
            loop={loop}
            fit={fit}
            muted={audioProps.muted}
            volume={audioProps.volume}
          />
          <ComicEffectsOverlay effects={effects} accent={accent} impactAtSec={slide.impactAtSec} />
          {(slide.sfx || []).map((sfxItem, i) => (
            <ComicSfxOverlay key={`lb-sfx-${i}`} item={sfxItem} accent={accent} compact />
          ))}
        </div>

        {/* 底部区域：金句卡片 + 电影字幕 */}
        <div style={{ display: "flex", flexDirection: "column", gap: 16, zIndex: 12 }}>
          {slide.summary && (
            <div
              style={{
                padding: "14px 22px",
                borderRadius: 14,
                background: "rgba(15, 23, 42, 0.84)",
                borderLeft: `6px solid ${accent}`,
                color: "#F8FAFC",
                fontSize: 24,
                fontWeight: 700,
                lineHeight: 1.4,
              }}
            >
              {slide.summary}
            </div>
          )}
          {(slide.bubbles || []).map((b, i) => (
            <ComicBubbleOverlay key={`lb-b-${i}`} item={b} accent={accent} compact />
          ))}
          {cleanStage ? (
            <CinemaCaptionBar slide={slide} accent={accent} theme={theme} showCaptions={showCaptions} />
          ) : (
            footerNode
          )}
        </div>
      </div>
    );
  }

  // 2. 上片下卡解说模式（split）
  if (layout === "split") {
    return (
      <div
        style={{
          position: "relative",
          width: "100%",
          height: "100%",
          padding: "52px 48px 44px",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          gap: 20,
        }}
      >
        {headerNode}

        <div
          style={{
            position: "relative",
            width: "100%",
            height: isTall ? 740 : 540,
            borderRadius: 26,
            overflow: "hidden",
            border: `4px solid ${accent}`,
            boxShadow: "0 18px 40px rgba(2,6,23,0.35)",
            background: "#09090B",
            transform: shakeTransform || "none",
          }}
        >
          <VideoTrackPlayer
            clips={clips}
            durationFrames={durationFrames}
            loop={loop}
            fit={fit}
            muted={audioProps.muted}
            volume={audioProps.volume}
          />
          <ComicEffectsOverlay effects={effects} accent={accent} impactAtSec={slide.impactAtSec} />
          {(slide.sfx || []).map((sfxItem, i) => (
            <ComicSfxOverlay key={`sp-sfx-${i}`} item={sfxItem} accent={accent} compact />
          ))}
        </div>

        <div
          style={{
            flex: 1,
            background: theme.surfaceBg,
            border: `2px solid ${theme.surfaceBorder}`,
            borderRadius: 24,
            padding: "24px 28px",
            boxShadow: theme.surfaceShadow,
            display: "flex",
            flexDirection: "column",
            justifyContent: "center",
            gap: 14,
          }}
        >
          {slide.title && (
            <div style={{ fontSize: 38, fontWeight: 900, color: theme.textPrimary, lineHeight: 1.2 }}>
              {slide.title}
            </div>
          )}
          {slide.summary && (
            <div style={{ fontSize: 24, fontWeight: 700, color: accent, lineHeight: 1.38 }}>
              {slide.summary}
            </div>
          )}
          {items.slice(0, 3).map((pt, idx) => {
            const sp = spring({ frame: Math.max(0, frame - (8 + idx * 7)), fps, config: { damping: 16, stiffness: 140 } });
            return (
              <div
                key={idx}
                style={{
                  opacity: sp,
                  transform: `translateY(${interpolate(sp, [0, 1], [18, 0]).toFixed(1)}px)`,
                  display: "flex",
                  alignItems: "center",
                  gap: 12,
                  fontSize: 24,
                  fontWeight: 700,
                  color: theme.textSecondary,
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

        {footerNode}
      </div>
    );
  }

  // 3. 全幅沉浸番剧模式（full，默认）
  return (
    <div style={{ position: "relative", width: "100%", height: "100%", overflow: "hidden", background: "#05070E" }}>
      <div
        style={{
          position: "absolute",
          inset: effects.includes("shake") ? -24 : 0,
          transform: shakeTransform || "none",
        }}
      >
        <VideoTrackPlayer
          clips={clips}
          durationFrames={durationFrames}
          loop={loop}
          fit={fit}
          muted={audioProps.muted}
          volume={audioProps.volume}
        />
        {/* 顶部与底部电影柔暗角，保证文字绝对可读 */}
        <div
          style={{
            position: "absolute",
            inset: 0,
            background:
              "linear-gradient(180deg, rgba(5,7,14,0.46) 0%, rgba(5,7,14,0.04) 24%, rgba(5,7,14,0.08) 64%, rgba(5,7,14,0.84) 100%)",
          }}
        />
        <ComicEffectsOverlay effects={effects} accent={accent} impactAtSec={slide.impactAtSec} />
      </div>

      {/* 叠加漫画拟声词与对白气泡 */}
      {(slide.sfx || []).map((sfxItem, i) => (
        <ComicSfxOverlay key={`full-sfx-${i}`} item={sfxItem} accent={accent} />
      ))}
      {(slide.bubbles || []).map((b, i) => (
        <ComicBubbleOverlay key={`full-b-${i}`} item={b} accent={accent} />
      ))}

      <div
        style={{
          position: "relative",
          zIndex: 20,
          height: "100%",
          padding: cleanStage ? "42px 44px 40px" : "52px 48px 44px",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          pointerEvents: "none",
        }}
      >
        {cleanStage ? (
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            {slide.tag ? (
              <div
                style={{
                  padding: "8px 18px",
                  borderRadius: 10,
                  background: "rgba(5, 7, 14, 0.84)",
                  border: `3px solid ${accent}`,
                  boxShadow: "4px 4px 0 rgba(0,0,0,0.6)",
                  color: "#FFFFFF",
                  fontSize: 22,
                  fontWeight: 900,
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

        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          {slide.title && (
            <div
              style={{
                opacity: enter,
                transform: `translateY(${interpolate(enter, [0, 1], [24, 0]).toFixed(1)}px)`,
                alignSelf: "flex-start",
                maxWidth: "92%",
                padding: "14px 22px",
                background: "rgba(5, 7, 14, 0.80)",
                borderLeft: `7px solid ${accent}`,
                boxShadow: "6px 6px 0 rgba(0,0,0,0.55)",
              }}
            >
              <div style={{ fontSize: 40, fontWeight: 900, color: "#FFFFFF", lineHeight: 1.2, whiteSpace: "pre-line" }}>
                {slide.title}
              </div>
              {slide.subtitle && (
                <div style={{ fontSize: 22, fontWeight: 600, color: "#E2E8F0", marginTop: 6 }}>
                  {slide.subtitle}
                </div>
              )}
            </div>
          )}

          {cleanStage ? (
            <CinemaCaptionBar slide={slide} accent={accent} theme={theme} showCaptions={showCaptions} />
          ) : (
            footerNode
          )}
        </div>
      </div>
    </div>
  );
};
