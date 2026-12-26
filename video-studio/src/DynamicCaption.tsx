import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { CaptionPhrase, CaptionStyleName, VideoSlide, VideoThemePalette } from "./types";

const FONT_HAND = '"Kaiti SC", "STKaiti", "KaiTi", "Comic Sans MS", "Microsoft YaHei", "PingFang SC", sans-serif';

interface DynamicCaptionProps {
  slide: VideoSlide;
  accent: string;
  theme: VideoThemePalette;
  captionStyle: CaptionStyleName;
  leadInFrames: number;
  /** 可选紧凑模式（白板/火柴人等画布底部更克制） */
  compact?: boolean;
}

/**
 * 词级时间轴动态字幕渲染组件（支持 4 种模式）：
 * - karaoke     : 语义短句 + 逐词高亮卡拉 OK 推进（默认）
 * - word_flash  : 高冲击短语大字弹跳闪现（吸收 B5 Avatar Explainer 风格）
 * - handwritten : 极简轻底手绘风单行字幕（吸收 B1/B9 白板手绘风格，不压画面）
 * - classic     : 传统整段口播静态字幕条（100% 向后兼容）
 */
export const DynamicCaption: React.FC<DynamicCaptionProps> = ({
  slide,
  accent,
  theme,
  captionStyle,
  leadInFrames,
  compact = false,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const cues: CaptionPhrase[] = slide.captionCues && slide.captionCues.length > 0 ? slide.captionCues : [];

  // 若无口播也无预生成字幕时间轴，直接不渲染
  if (cues.length === 0 && !slide.narration) {
    return null;
  }

  // classic 模式或无词级 cues 时回退为经典整段字幕条
  if (captionStyle === "classic" || cues.length === 0) {
    if (!slide.narration) {
      return null;
    }
    return (
      <div
        style={{
          marginTop: compact ? 10 : 16,
          padding: compact ? "12px 20px" : "16px 24px",
          borderRadius: 18,
          background: theme.captionBg,
          border: `2px solid ${accent}`,
          color: theme.captionText,
          fontSize: compact ? 23 : 24,
          fontWeight: 700,
          lineHeight: 1.45,
          textAlign: "center",
          boxShadow: "0 10px 24px rgba(15,23,42,0.18)",
        }}
      >
        {slide.narration}
      </div>
    );
  }

  // 当前相对口播起点的播放秒数
  const audioSec = Math.max(0, (frame - leadInFrames) / fps);

  // 查找当前激活的语义短句（开场前显示首句，结束后保留末句，避免闪烁空白）
  let activeIdx = cues.findIndex((c) => audioSec >= c.startSec && audioSec <= c.endSec + 0.08);
  if (activeIdx === -1) {
    if (audioSec < cues[0].startSec) {
      activeIdx = 0;
    } else {
      let lastStarted = 0;
      for (let i = 0; i < cues.length; i++) {
        if (audioSec >= cues[i].startSec) {
          lastStarted = i;
        }
      }
      activeIdx = lastStarted;
    }
  }

  const phrase = cues[activeIdx];
  const phraseStartFrame = leadInFrames + Math.round(phrase.startSec * fps);
  const phraseEnter = spring({
    frame: Math.max(0, frame - phraseStartFrame),
    fps,
    config: { damping: 16, stiffness: 220 },
  });

  const words = phrase.words && phrase.words.length > 0 ? phrase.words : [{ text: phrase.text, startSec: phrase.startSec, endSec: phrase.endSec }];

  // 模式 1：handwritten（极简白板手绘单行字幕，无厚重黑框，轻量干净）
  if (captionStyle === "handwritten") {
    const isDark = theme.isDark;
    const baseText = isDark ? "rgba(241, 245, 249, 0.72)" : "rgba(30, 41, 59, 0.62)";
    const activeText = isDark ? "#FFFFFF" : "#0F172A";
    const bgPill = isDark ? "rgba(15, 23, 42, 0.56)" : "rgba(254, 254, 252, 0.86)";
    return (
      <div
        style={{
          marginTop: 10,
          padding: "10px 22px",
          borderRadius: 14,
          background: bgPill,
          borderBottom: `3px solid ${accent}66`,
          textAlign: "center",
          fontFamily: FONT_HAND,
          fontSize: compact ? 29 : 31,
          fontWeight: 700,
          lineHeight: 1.38,
          letterSpacing: 0.5,
          transform: `translateY(${interpolate(phraseEnter, [0, 1], [8, 0]).toFixed(1)}px)`,
          opacity: interpolate(phraseEnter, [0, 1], [0.4, 1]),
        }}
      >
        {words.map((w, idx) => {
          const isCurrent = audioSec >= w.startSec - 0.03 && audioSec <= w.endSec + 0.06;
          const isSpoken = audioSec >= w.startSec - 0.03;
          return (
            <span
              key={idx}
              style={{
                color: isCurrent ? accent : isSpoken ? activeText : baseText,
                fontWeight: isCurrent ? 900 : 700,
                textDecoration: isCurrent ? "underline" : "none",
                textDecorationThickness: "3px",
                textUnderlineOffset: "5px",
                transition: "color 80ms linear",
              }}
            >
              {w.text}
            </span>
          );
        })}
      </div>
    );
  }

  // 模式 2：word_flash（高冲击逐词弹跳大字，极适合抖音/无脸科普吸睛）
  if (captionStyle === "word_flash") {
    const activeWordIdx = Math.max(
      0,
      words.findIndex((w) => audioSec >= w.startSec - 0.02 && audioSec <= w.endSec + 0.08),
    );
    return (
      <div
        style={{
          marginTop: compact ? 10 : 14,
          padding: "14px 22px",
          borderRadius: 20,
          background: "rgba(9, 13, 24, 0.86)",
          border: `2.5px solid ${accent}`,
          textAlign: "center",
          boxShadow: `0 12px 30px rgba(2, 6, 23, 0.32)`,
          transform: `scale(${interpolate(phraseEnter, [0, 1], [0.94, 1]).toFixed(4)})`,
        }}
      >
        <div
          style={{
            display: "inline-flex",
            flexWrap: "wrap",
            justifyContent: "center",
            alignItems: "baseline",
            gap: "2px 4px",
            fontSize: compact ? 30 : 33,
            fontWeight: 900,
            lineHeight: 1.32,
          }}
        >
          {words.map((w, idx) => {
            const isCurrent = idx === activeWordIdx && audioSec >= w.startSec - 0.04;
            const isPast = audioSec > w.endSec + 0.06;
            const wStartFrame = leadInFrames + Math.round(w.startSec * fps);
            const pop = isCurrent
              ? spring({
                  frame: Math.max(0, frame - wStartFrame),
                  fps,
                  config: { damping: 12, stiffness: 280 },
                })
              : 1;
            const scale = isCurrent ? interpolate(pop, [0, 1], [0.92, 1.12]) : 1;
            return (
              <span
                key={idx}
                style={{
                  display: "inline-block",
                  padding: isCurrent ? "1px 8px" : "1px 2px",
                  borderRadius: 10,
                  background: isCurrent ? accent : "transparent",
                  color: isCurrent ? "#FFFFFF" : isPast ? "#F8FAFC" : "rgba(226, 232, 240, 0.56)",
                  transform: `scale(${scale.toFixed(3)})`,
                  textShadow: isCurrent ? "0 2px 10px rgba(0,0,0,0.35)" : "none",
                }}
              >
                {w.text}
              </span>
            );
          })}
        </div>
      </div>
    );
  }

  // 模式 3：karaoke（默认，语义分句 + 柔和逐词高亮推进，兼顾阅读舒适度与节奏感）
  return (
    <div
      style={{
        marginTop: compact ? 10 : 16,
        padding: compact ? "12px 20px" : "15px 24px",
        borderRadius: 18,
        background: theme.captionBg,
        border: `2px solid ${accent}`,
        textAlign: "center",
        boxShadow: "0 10px 26px rgba(15,23,42,0.20)",
        transform: `translateY(${interpolate(phraseEnter, [0, 1], [10, 0]).toFixed(1)}px)`,
        opacity: interpolate(phraseEnter, [0, 1], [0.55, 1]),
      }}
    >
      <div
        style={{
          fontSize: compact ? 26 : 28,
          fontWeight: 800,
          lineHeight: 1.42,
          letterSpacing: 0.4,
        }}
      >
        {words.map((w, idx) => {
          const isCurrent = audioSec >= w.startSec - 0.03 && audioSec <= w.endSec + 0.06;
          const isSpoken = audioSec >= w.startSec - 0.03;
          return (
            <span
              key={idx}
              style={{
                color: isCurrent ? "#FDE047" : isSpoken ? theme.captionText : "rgba(226, 232, 240, 0.52)",
                background: isCurrent ? `${accent}44` : "transparent",
                borderRadius: 6,
                padding: isCurrent ? "0 4px" : "0",
              }}
            >
              {w.text}
            </span>
          );
        })}
      </div>
    </div>
  );
};
