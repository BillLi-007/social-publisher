import React from "react";
import { Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { ComicEffectsOverlay, ComicSfxOverlay, computeShakeTransform } from "./ComicEffects";
import { PuppetAvatar } from "./PuppetAvatar";
import {
  ComicBubbleStyle,
  PuppetActor,
  PuppetBackdropPreset,
  PuppetBeat,
  PuppetStageLayout,
  VideoSlide,
  VideoThemePalette,
} from "./types";

interface PuppetStageSceneProps {
  slide: VideoSlide;
  accent: string;
  theme: VideoThemePalette;
  durationFrames: number;
  leadInFrames: number;
  headerNode: React.ReactNode;
  footerNode: React.ReactNode;
  showCaptions: boolean;
}

/**
 * 解析舞台背景/白板插图地址。
 */
const resolveMedia = (src?: string, url?: string): string | null => {
  if (src) {
    return staticFile(src);
  }
  if (url) {
    return url;
  }
  return null;
};

/**
 * 内置 4 套离线矢量卡通剧场背景（无外部依赖，直接替代纯色底板）。
 */
const StageBackdrop: React.FC<{ preset: PuppetBackdropPreset; accent: string }> = ({ preset, accent }) => {
  if (preset === "none") {
    return null;
  }

  if (preset === "classroom") {
    return (
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: "linear-gradient(180deg, #FEF3C7 0%, #FDE68A 58%, #D97706 58.4%, #92400E 100%)",
        }}
      >
        {/* 教室窗格与暖光 */}
        <div
          style={{
            position: "absolute",
            top: 90,
            left: 56,
            width: 300,
            height: 360,
            background: "linear-gradient(180deg, #BAE6FD 0%, #E0F2FE 100%)",
            border: "10px solid #78350F",
            borderRadius: 12,
            opacity: 0.72,
          }}
        />
        <div
          style={{
            position: "absolute",
            inset: 0,
            background: "radial-gradient(circle at 25% 20%, rgba(255,255,255,0.45), transparent 55%)",
          }}
        />
      </div>
    );
  }

  if (preset === "cyber_lab") {
    return (
      <div
        style={{
          position: "absolute",
          inset: 0,
          background:
            "radial-gradient(circle at 50% 25%, rgba(56,189,248,0.22) 0%, transparent 50%), linear-gradient(180deg, #050816 0%, #0F172A 68%, #1E1B4B 100%)",
        }}
      >
        <div
          style={{
            position: "absolute",
            inset: 0,
            backgroundImage:
              "linear-gradient(rgba(56,189,248,0.08) 1px, transparent 1px), linear-gradient(90deg, rgba(56,189,248,0.08) 1px, transparent 1px)",
            backgroundSize: "48px 48px",
          }}
        />
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            bottom: 0,
            height: "28%",
            background: "linear-gradient(180deg, rgba(14,165,233,0.16) 0%, rgba(2,6,23,0.92) 100%)",
            borderTop: `4px solid ${accent}`,
          }}
        />
      </div>
    );
  }

  if (preset === "night_cafe") {
    return (
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: "linear-gradient(180deg, #1E1B4B 0%, #312E81 55%, #18181B 56%, #09090B 100%)",
        }}
      >
        {/* 暖黄吊灯氛围光晕 */}
        <div
          style={{
            position: "absolute",
            top: 40,
            left: "22%",
            width: 220,
            height: 220,
            borderRadius: "50%",
            background: "radial-gradient(circle, rgba(251,191,36,0.34), transparent 70%)",
          }}
        />
        <div
          style={{
            position: "absolute",
            top: 40,
            right: "20%",
            width: 220,
            height: 220,
            borderRadius: "50%",
            background: "radial-gradient(circle, rgba(244,114,182,0.28), transparent 70%)",
          }}
        />
      </div>
    );
  }

  // studio_warm 默认温暖演播室舞台
  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        background:
          "radial-gradient(circle at 50% 18%, rgba(251,191,36,0.22) 0%, transparent 52%), linear-gradient(180deg, #FFFBEB 0%, #FEF3C7 66%, #FDE68A 66.5%, #F59E0B 100%)",
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          backgroundImage: "radial-gradient(rgba(180,83,9,0.08) 2px, transparent 2px)",
          backgroundSize: "26px 26px",
        }}
      />
    </div>
  );
};

/**
 * 确定性模拟人声响度兜底（用于 silent / bgm 模式，或未提供真实 audioEnvelope 时）。
 */
const synthFallbackMouth = (frame: number, isSpeaking: boolean): number => {
  if (!isSpeaking) {
    return 0;
  }
  const syllable = Math.abs(Math.sin(frame * 0.42)) * 0.65 + Math.abs(Math.sin(frame * 0.93)) * 0.35;
  const pauseGate = Math.sin(frame * 0.085) > -0.68 ? 1 : 0.05;
  return Math.min(1, syllable * pauseGate);
};

/**
 * 舞台对白气泡卡（贴合当前说话角色上方，清晰可读且不挡角色五官）。
 */
const StageDialogueBubble: React.FC<{
  speaker: string;
  text: string;
  style?: ComicBubbleStyle;
  accent: string;
  align: "left" | "center" | "right";
  localFrame: number;
}> = ({ speaker, text, style = "speech", accent, align, localFrame }) => {
  const { fps } = useVideoConfig();
  const pop = spring({
    frame: Math.max(0, localFrame),
    fps,
    config: { damping: 14, stiffness: 190 },
  });

  const isShout = style === "shout";
  const isNarration = style === "narration";
  const bg = isNarration ? "#FEF08A" : isShout ? "#FFF7ED" : "#FFFFFF";
  const borderColor = isShout ? accent : "#09090B";

  return (
    <div
      style={{
        alignSelf: align === "left" ? "flex-start" : align === "right" ? "flex-end" : "center",
        maxWidth: "88%",
        transform: `translateY(${interpolate(pop, [0, 1], [18, 0]).toFixed(1)}px) scale(${interpolate(pop, [0, 1], [0.88, 1]).toFixed(3)})`,
        opacity: Math.min(1, pop * 1.5),
      }}
    >
      <div
        style={{
          position: "relative",
          background: bg,
          border: `4px solid ${borderColor}`,
          borderRadius: isNarration ? 10 : 24,
          padding: "20px 26px",
          boxShadow: isShout ? `7px 7px 0 ${borderColor}` : "6px 6px 0 #09090B",
        }}
      >
        <div
          style={{
            display: "inline-block",
            marginBottom: 8,
            padding: "4px 14px",
            borderRadius: 8,
            background: accent,
            color: "#FFFFFF",
            fontSize: 20,
            fontWeight: 900,
          }}
        >
          {speaker}
        </div>
        <div
          style={{
            fontSize: isShout ? 31 : 27,
            fontWeight: isShout ? 900 : 800,
            color: "#09090B",
            lineHeight: 1.4,
            whiteSpace: "pre-line",
          }}
        >
          {text}
        </div>
        {!isNarration && (
          <svg
            width="28"
            height="22"
            viewBox="0 0 28 22"
            style={{
              position: "absolute",
              bottom: -20,
              left: align === "left" ? 56 : align === "center" ? "48%" : "auto",
              right: align === "right" ? 56 : "auto",
              transform: align === "right" ? "scaleX(-1)" : "none",
            }}
          >
            <polygon points="4,0 24,0 8,20" fill={bg} stroke={borderColor} strokeWidth="4" strokeLinejoin="round" />
            <line x1="6" y1="0" x2="22" y2="0" stroke={bg} strokeWidth="6" />
          </svg>
        )}
      </div>
    </div>
  );
};

/**
 * 路线 B：2D 部件化角色动画剧场分镜（puppet_stage）。
 *
 * 支持 3 种舞台版式：
 * - presenter（虚拟主播科普模式）：顶部高清知识黑板/信息板 + 底部 2D 角色自动对口型讲解并联动高亮要点
 * - dialogue（双人情景剧 / 脱口秀）：左右双角色面对面轮流发声（支持独立音色 TTS + 精准对口型 + 情绪动作状态机）
 * - stage_full（全屏角色演绎）：自定义背景 + 全屏角色表演 + 漫画特效/拟声词
 */
export const PuppetStageScene: React.FC<PuppetStageSceneProps> = ({
  slide,
  accent,
  theme,
  durationFrames,
  leadInFrames,
  headerNode,
  footerNode,
  showCaptions,
}) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const isTall = height >= 1700;

  const actors: PuppetActor[] =
    slide.actors && slide.actors.length > 0
      ? slide.actors.slice(0, 2)
      : [{ id: "host", name: "AI 讲解员", preset: "coder_boy", slot: "center" }];

  const layout: PuppetStageLayout =
    slide.stageLayout || (slide.board ? "presenter" : actors.length >= 2 ? "dialogue" : "stage_full");
  const backdrop: PuppetBackdropPreset =
    slide.stageBackdrop || (theme.isDark ? "cyber_lab" : "studio_warm");
  const cleanStage = slide.cleanStage ?? true;
  const bgSrc = resolveMedia(slide.bgImageSrc || slide.imageSrc, slide.bgImageUrl || slide.imageUrl);
  const boardImgSrc = resolveMedia(slide.board?.imageSrc, slide.board?.imageUrl);

  // 计算当前帧对应的台词节拍（beats）：优先使用 Python 回填的精确 startSec/endSec，否则按字数比例自动切分
  const beats: PuppetBeat[] = slide.beats || [];
  const audioTimeSec = Math.max(0, (frame - leadInFrames) / fps);
  let activeBeatIndex = -1;
  let activeBeatLocalFrame = frame;

  if (beats.length > 0) {
    const hasExactTimes = beats.every((b) => typeof b.startSec === "number" && typeof b.endSec === "number");
    if (hasExactTimes) {
      activeBeatIndex = beats.findIndex(
        (b, idx) =>
          audioTimeSec >= (b.startSec ?? 0) &&
          (audioTimeSec < (b.endSec ?? 9999) || idx === beats.length - 1),
      );
      if (activeBeatIndex === -1 && frame >= leadInFrames) {
        activeBeatIndex = 0;
      }
      if (activeBeatIndex >= 0) {
        activeBeatLocalFrame = Math.max(0, frame - leadInFrames - Math.round((beats[activeBeatIndex].startSec ?? 0) * fps));
      }
    } else {
      const weights = beats.map((b) => Math.max(4, b.text.length));
      const totalW = weights.reduce((a, b) => a + b, 0) || 1;
      let cursor = 0;
      for (let i = 0; i < beats.length; i++) {
        const seg = i === beats.length - 1 ? durationFrames - cursor : Math.round((weights[i] / totalW) * durationFrames);
        if (frame >= cursor && frame < cursor + seg) {
          activeBeatIndex = i;
          activeBeatLocalFrame = frame - cursor;
          break;
        }
        cursor += seg;
      }
    }
  }

  const activeBeat = activeBeatIndex >= 0 ? beats[activeBeatIndex] : undefined;
  const activeActorId = activeBeat?.actorId || actors[0].id;
  const activeActor = actors.find((a) => a.id === activeActorId) || actors[0];

  // 计算当前帧的真实人声口型开合度（0~1）
  const envIdx = frame - leadInFrames;
  const hasRealEnvelope = Array.isArray(slide.audioEnvelope) && slide.audioEnvelope.length > 0;
  const inSpeechWindow = frame >= leadInFrames && frame < durationFrames - Math.round(fps * 0.25);
  const rawMouth =
    hasRealEnvelope && envIdx >= 0 && envIdx < (slide.audioEnvelope?.length ?? 0)
      ? slide.audioEnvelope![envIdx]
      : synthFallbackMouth(frame, inSpeechWindow && Boolean(activeBeat?.text || slide.narration));

  const effects = slide.effects || [];
  const shakeTransform = effects.includes("shake")
    ? computeShakeTransform(frame, fps, slide.impactAtSec ?? 0.18, slide.shakeIntensity ?? "medium")
    : "";

  const isDarkBg = backdrop === "cyber_lab" || backdrop === "night_cafe" || Boolean(bgSrc);
  const captionText = activeBeat?.text || slide.narration || "";

  // 渲染单个角色与名牌
  const renderActor = (actor: PuppetActor, idx: number, baseW: number, baseH: number) => {
    const isThisSpeaking = actor.id === activeActorId && (Boolean(activeBeat) || Boolean(slide.narration));
    const isFocused = actors.length === 1 || actor.id === activeActorId;
    const expr = (isThisSpeaking && activeBeat?.expression) || actor.expression || "neutral";
    const act =
      (isThisSpeaking && activeBeat?.action) ||
      actor.action ||
      (isThisSpeaking ? "talk" : "idle");

    const focusScale = (actor.scale ?? 1.0) * (actors.length >= 2 ? (isFocused ? 1.05 : 0.94) : 1.0);
    const enter = spring({
      frame: Math.max(0, frame - idx * 5),
      fps,
      config: { damping: 14, stiffness: 140 },
    });

    return (
      <div
        key={actor.id}
        style={{
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          transform: `translateY(${interpolate(enter, [0, 1], [65, 0]).toFixed(1)}px) scale(${focusScale.toFixed(3)})`,
          transformOrigin: "center bottom",
          zIndex: isFocused ? 10 : 6,
        }}
      >
        <PuppetAvatar
          actor={actor}
          expression={expr}
          action={act}
          isSpeaking={isThisSpeaking}
          mouthOpenness={isThisSpeaking ? rawMouth : 0}
          isFocused={isFocused}
          seedOffset={idx + 1}
          width={baseW}
          height={baseH}
        />
        {/* 角色名牌 */}
        <div
          style={{
            marginTop: -12,
            padding: "6px 18px",
            borderRadius: 999,
            background: isFocused ? actor.primaryColor || accent : "#27272A",
            border: "3px solid #09090B",
            boxShadow: "3px 3px 0 #09090B",
            color: "#FFFFFF",
            fontSize: 20,
            fontWeight: 900,
          }}
        >
          {actor.name}
        </div>
      </div>
    );
  };

  return (
    <div
      style={{
        position: "relative",
        width: "100%",
        height: "100%",
        overflow: "hidden",
        transform: shakeTransform || "none",
      }}
    >
      {/* 背景层：支持自定义 bgImage 或内置 4 套矢量剧场背景 */}
      {bgSrc ? (
        <Img
          src={bgSrc}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
            filter: "brightness(0.84)",
          }}
        />
      ) : (
        <StageBackdrop preset={backdrop} accent={accent} />
      )}

      {/* 漫画特效叠加层（无缝复用方案 3 特效） */}
      <ComicEffectsOverlay effects={effects} accent={accent} impactAtSec={slide.impactAtSec} />

      {/* 本句台词触发的拟声词（SFX） */}
      {activeBeat?.sfx && (
        <ComicSfxOverlay
          key={`beat-sfx-${activeBeatIndex}`}
          item={{
            text: activeBeat.sfx,
            x: actors.length >= 2 && activeActor.slot === "left" ? 24 : 76,
            y: layout === "presenter" ? 56 : 42,
            rotate: -12,
            style: "impact",
            delaySec: 0.05,
          }}
          accent={accent}
          compact
        />
      )}
      {(slide.sfx || []).map((sfxItem, i) => (
        <ComicSfxOverlay key={`stage-sfx-${i}`} item={sfxItem} accent={accent} />
      ))}

      {/* 主体舞台布局 */}
      <div
        style={{
          position: "relative",
          zIndex: 14,
          height: "100%",
          padding: cleanStage ? "40px 44px 36px" : "52px 48px 44px",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          gap: 16,
        }}
      >
        {/* 顶栏 */}
        {cleanStage ? (
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            {slide.tag ? (
              <div
                style={{
                  padding: "8px 18px",
                  borderRadius: 12,
                  background: "#09090B",
                  border: `3px solid ${accent}`,
                  boxShadow: "4px 4px 0 #09090B",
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
            {slide.title && (
              <div
                style={{
                  padding: "8px 18px",
                  borderRadius: 12,
                  background: isDarkBg ? "rgba(9,9,11,0.78)" : "rgba(255,255,255,0.92)",
                  border: "3px solid #09090B",
                  color: isDarkBg ? "#FFFFFF" : "#09090B",
                  fontSize: 24,
                  fontWeight: 900,
                }}
              >
                {slide.title}
              </div>
            )}
          </div>
        ) : (
          headerNode
        )}

        {/* 模式 1：虚拟主播科普讲解台（上方白板 + 下方主讲角色与实时对白） */}
        {layout === "presenter" && (
          <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 18 }}>
            {/* 知识黑板 / 信息白板 */}
            {slide.board && (
              <div
                style={{
                  background: isDarkBg ? "rgba(15, 23, 42, 0.92)" : "#FFFFFF",
                  border: "5px solid #09090B",
                  borderRadius: 24,
                  padding: isTall ? "28px 30px" : "22px 26px",
                  boxShadow: "8px 8px 0 #09090B",
                  display: "flex",
                  flexDirection: "column",
                  gap: 14,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
                  <div>
                    {slide.board.badge && (
                      <div
                        style={{
                          display: "inline-block",
                          marginBottom: 8,
                          padding: "4px 12px",
                          borderRadius: 8,
                          background: accent,
                          color: "#FFFFFF",
                          fontSize: 18,
                          fontWeight: 900,
                        }}
                      >
                        {slide.board.badge}
                      </div>
                    )}
                    <div
                      style={{
                        fontSize: 36,
                        fontWeight: 900,
                        color: isDarkBg ? "#F8FAFC" : "#09090B",
                        lineHeight: 1.2,
                      }}
                    >
                      {slide.board.title}
                    </div>
                  </div>
                  {slide.board.metric && (
                    <div
                      style={{
                        padding: "10px 18px",
                        borderRadius: 16,
                        background: accent,
                        border: "3px solid #09090B",
                        color: "#FFFFFF",
                        textAlign: "center",
                        flexShrink: 0,
                      }}
                    >
                      <div style={{ fontSize: 38, fontWeight: 900, lineHeight: 1 }}>{slide.board.metric}</div>
                      {slide.board.metricLabel && (
                        <div style={{ fontSize: 16, fontWeight: 700, marginTop: 4 }}>{slide.board.metricLabel}</div>
                      )}
                    </div>
                  )}
                </div>

                {boardImgSrc && (
                  <div
                    style={{
                      width: "100%",
                      height: isTall ? 260 : 190,
                      borderRadius: 14,
                      overflow: "hidden",
                      border: "3px solid #09090B",
                    }}
                  >
                    <Img src={boardImgSrc} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                  </div>
                )}

                {slide.board.points && slide.board.points.length > 0 && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                    {slide.board.points.map((pt, i) => {
                      const highlighted = activeBeat?.boardHighlight === i;
                      return (
                        <div
                          key={i}
                          style={{
                            display: "flex",
                            alignItems: "center",
                            gap: 12,
                            padding: "12px 16px",
                            borderRadius: 14,
                            background: highlighted
                              ? accent
                              : isDarkBg
                                ? "rgba(30,41,59,0.85)"
                                : "#F8FAFC",
                            border: `3px solid ${highlighted ? "#09090B" : isDarkBg ? "rgba(148,163,184,0.28)" : "#CBD5E1"}`,
                            color: highlighted ? "#FFFFFF" : isDarkBg ? "#E2E8F0" : "#0F172A",
                            fontSize: 23,
                            fontWeight: highlighted ? 900 : 700,
                            transform: highlighted ? "scale(1.02)" : "none",
                          }}
                        >
                          <span
                            style={{
                              width: 32,
                              height: 32,
                              borderRadius: 8,
                              background: highlighted ? "#09090B" : accent,
                              color: "#FFFFFF",
                              fontSize: 18,
                              fontWeight: 900,
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "center",
                              flexShrink: 0,
                            }}
                          >
                            {i + 1}
                          </span>
                          <span>{pt}</span>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {/* 底部：左侧主讲角色 + 右侧实时对白气泡 */}
            <div style={{ display: "flex", alignItems: "flex-end", justifyContent: "space-between", gap: 20 }}>
              <div style={{ flexShrink: 0 }}>
                {renderActor(actors[0], 0, 310, 378)}
              </div>
              <div style={{ flex: 1, paddingBottom: 38, display: "flex", flexDirection: "column" }}>
                {captionText && (
                  <StageDialogueBubble
                    speaker={activeActor.name}
                    text={captionText}
                    style={activeBeat?.bubbleStyle || "speech"}
                    accent={activeActor.primaryColor || accent}
                    align="left"
                    localFrame={activeBeatLocalFrame}
                  />
                )}
              </div>
            </div>
          </div>
        )}

        {/* 模式 2：双人卡通对话剧场（上方实时对话气泡 + 下方双角色同台飙戏） */}
        {layout === "dialogue" && (
          <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "flex-end", gap: 26 }}>
            <div style={{ minHeight: 200, display: "flex", flexDirection: "column", justifyContent: "flex-end" }}>
              {captionText && (
                <StageDialogueBubble
                  key={`dlg-${activeBeatIndex}`}
                  speaker={activeActor.name}
                  text={captionText}
                  style={activeBeat?.bubbleStyle || "speech"}
                  accent={activeActor.primaryColor || accent}
                  align={
                    actors.length >= 2
                      ? activeActor.id === actors[0].id
                        ? "left"
                        : "right"
                      : "center"
                  }
                  localFrame={activeBeatLocalFrame}
                />
              )}
            </div>

            <div
              style={{
                display: "flex",
                justifyContent: actors.length >= 2 ? "space-between" : "center",
                alignItems: "flex-end",
                padding: "0 14px",
              }}
            >
              {actors.map((actor, idx) => renderActor(actor, idx, 360, 440))}
            </div>
          </div>
        )}

        {/* 模式 3：全屏单/双角色剧场演绎 */}
        {layout === "stage_full" && (
          <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "flex-end", gap: 22 }}>
            {captionText && (
              <StageDialogueBubble
                key={`full-${activeBeatIndex}`}
                speaker={activeActor.name}
                text={captionText}
                style={activeBeat?.bubbleStyle || "speech"}
                accent={activeActor.primaryColor || accent}
                align="center"
                localFrame={activeBeatLocalFrame}
              />
            )}
            <div style={{ display: "flex", justifyContent: "center", alignItems: "flex-end", gap: 28 }}>
              {actors.map((actor, idx) => renderActor(actor, idx, 380, 464))}
            </div>
          </div>
        )}

        {/* 底栏：纯净模式显示紧凑字幕条（仅在没有气泡重复时或非纯净模式展示 footerNode） */}
        {!cleanStage ? (
          footerNode
        ) : (
          showCaptions &&
          !captionText &&
          slide.subtitle && (
            <div
              style={{
                padding: "14px 22px",
                borderRadius: 14,
                background: "rgba(9,9,11,0.86)",
                border: `3px solid ${accent}`,
                color: "#FFFFFF",
                fontSize: 24,
                fontWeight: 800,
                textAlign: "center",
              }}
            >
              {slide.subtitle}
            </div>
          )
        )}
      </div>
    </div>
  );
};
