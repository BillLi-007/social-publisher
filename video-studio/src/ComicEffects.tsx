import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { ComicBubble, ComicEffectName, ComicSfx } from "./types";

/**
 * 确定性伪随机函数（保证 Remotion 并发渲染时同一帧输出 100% 稳定一致）。
 */
const seededRand = (seed: number): number => {
  const x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453;
  return x - Math.floor(x);
};

/**
 * 计算镜头震屏偏移量（在 impactFrame 瞬间爆发并按指数阻尼衰减）。
 */
export const computeShakeTransform = (
  frame: number,
  fps: number,
  impactAtSec: number,
  intensity: "light" | "medium" | "heavy" = "medium",
): string => {
  const startFrame = Math.round(impactAtSec * fps);
  const elapsed = frame - startFrame;
  const duration = Math.round(fps * 0.55);
  if (elapsed < 0 || elapsed > duration) {
    return "";
  }
  const ampMap = { light: 9, medium: 18, heavy: 30 };
  const rotMap = { light: 0.6, medium: 1.3, heavy: 2.3 };
  const decay = Math.exp((-elapsed / Math.max(duration, 1)) * 4.2);
  const dx = Math.sin(elapsed * 2.9) * ampMap[intensity] * decay;
  const dy = Math.cos(elapsed * 3.7) * ampMap[intensity] * 0.85 * decay;
  const rot = Math.sin(elapsed * 2.2) * rotMap[intensity] * decay;
  return `translate(${dx.toFixed(1)}px, ${dy.toFixed(1)}px) rotate(${rot.toFixed(2)}deg)`;
};

/**
 * 集中线（放射状动态漫画速度线，每 2 帧切换微扰动制造热血抖动感）。
 */
const SpeedLinesLayer: React.FC<{ color: string; opacity?: number }> = ({ color, opacity = 0.72 }) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const step = Math.floor(frame / 2);
  const cx = width / 2;
  const cy = height / 2;
  const maxR = Math.hypot(cx, cy) * 1.15;
  const count = 48;

  return (
    <svg
      width="100%"
      height="100%"
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      style={{ position: "absolute", inset: 0, pointerEvents: "none", opacity }}
    >
      {Array.from({ length: count }).map((_, i) => {
        const baseAngle = (i / count) * Math.PI * 2;
        const jitter = (seededRand(i * 31 + step * 7) - 0.5) * 0.045;
        const angle = baseAngle + jitter;
        const innerR = maxR * (0.34 + seededRand(i * 19 + step * 11) * 0.24);
        const halfSpread = 0.006 + seededRand(i * 13 + step * 5) * 0.014;

        const x0 = cx + Math.cos(angle) * innerR;
        const y0 = cy + Math.sin(angle) * innerR;
        const x1 = cx + Math.cos(angle - halfSpread) * maxR;
        const y1 = cy + Math.sin(angle - halfSpread) * maxR;
        const x2 = cx + Math.cos(angle + halfSpread) * maxR;
        const y2 = cy + Math.sin(angle + halfSpread) * maxR;
        const isAccent = i % 5 === 0;

        return (
          <polygon
            key={i}
            points={`${x0.toFixed(1)},${y0.toFixed(1)} ${x1.toFixed(1)},${y1.toFixed(1)} ${x2.toFixed(1)},${y2.toFixed(1)}`}
            fill={isAccent ? color : "#FFFFFF"}
            opacity={isAccent ? 0.88 : 0.65}
          />
        );
      })}
    </svg>
  );
};

/**
 * 横向冲刺速度线（高速对决 / 冲锋感）。
 */
const ActionLinesLayer: React.FC<{ color: string }> = ({ color }) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const count = 24;

  return (
    <svg
      width="100%"
      height="100%"
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      style={{ position: "absolute", inset: 0, pointerEvents: "none", opacity: 0.68 }}
    >
      {Array.from({ length: count }).map((_, i) => {
        const y = ((i + 0.5) / count) * height + (seededRand(i * 17) - 0.5) * 32;
        const len = 180 + seededRand(i * 23) * 440;
        const speed = 52 + seededRand(i * 29) * 65;
        const rawX = ((seededRand(i * 41) * (width + len) - frame * speed) % (width + len) + (width + len)) % (width + len) - len;
        const h = 2 + seededRand(i * 11) * 5;
        return (
          <rect
            key={i}
            x={rawX.toFixed(1)}
            y={y.toFixed(1)}
            width={len.toFixed(1)}
            height={h.toFixed(1)}
            rx={h / 2}
            fill={i % 4 === 0 ? color : "#FFFFFF"}
            opacity={0.35 + seededRand(i * 7) * 0.5}
          />
        );
      })}
    </svg>
  );
};

/**
 * 经典漫画半调网点纹理（四周网点渐隐，保留画面中心通透）。
 */
const HalftoneLayer: React.FC = () => {
  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        pointerEvents: "none",
        backgroundImage: "radial-gradient(rgba(15,23,42,0.42) 2.2px, transparent 2.2px)",
        backgroundSize: "14px 14px",
        WebkitMaskImage: "radial-gradient(circle at 50% 48%, transparent 32%, rgba(0,0,0,0.88) 100%)",
        maskImage: "radial-gradient(circle at 50% 48%, transparent 32%, rgba(0,0,0,0.88) 100%)",
        opacity: 0.58,
      }}
    />
  );
};

/**
 * 确定性 2D 氛围粒子层（火星 / 樱花瓣 / 斜雨丝 / 雪花 / 赛博光点）。
 */
const ParticleLayer: React.FC<{
  kind: "sparks" | "petals" | "rain" | "snow" | "cyber";
  accent: string;
}> = ({ kind, accent }) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const count = kind === "rain" ? 42 : 28;

  return (
    <svg
      width="100%"
      height="100%"
      viewBox={`0 0 ${width} ${height}`}
      style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
    >
      {Array.from({ length: count }).map((_, i) => {
        const s1 = seededRand(i * 13 + 3);
        const s2 = seededRand(i * 29 + 7);
        const s3 = seededRand(i * 47 + 11);

        if (kind === "rain") {
          const speed = 32 + s2 * 26;
          const x = ((s1 * width - frame * speed * 0.28) % width + width) % width;
          const y = ((s3 * height + frame * speed) % height + height) % height;
          const len = 34 + s2 * 44;
          return (
            <line
              key={i}
              x1={x}
              y1={y}
              x2={x - len * 0.26}
              y2={y + len}
              stroke="#E0F2FE"
              strokeWidth={1.6 + s1 * 1.4}
              strokeLinecap="round"
              opacity={0.35 + s3 * 0.45}
            />
          );
        }

        if (kind === "sparks") {
          const riseSpeed = 5 + s2 * 9;
          const x = s1 * width + Math.sin(frame * 0.08 + i) * (18 + s3 * 24);
          const y = ((s3 * height - frame * riseSpeed) % height + height) % height;
          const r = 2.5 + s2 * 5.5;
          const flicker = 0.55 + 0.45 * Math.sin(frame * 0.35 + i * 2.1);
          return (
            <circle
              key={i}
              cx={x}
              cy={y}
              r={r}
              fill={i % 3 === 0 ? "#FEF08A" : i % 3 === 1 ? "#FB923C" : accent}
              opacity={flicker * 0.9}
            />
          );
        }

        if (kind === "petals") {
          const fallSpeed = 3.2 + s2 * 4.5;
          const x = ((s1 * width + Math.sin(frame * 0.05 + i) * 65 + frame * 1.4) % width + width) % width;
          const y = ((s3 * height + frame * fallSpeed) % height + height) % height;
          const rot = frame * (2.5 + s1 * 3) + i * 37;
          const rx = 6 + s2 * 7;
          const ry = 3.5 + s3 * 3.5;
          return (
            <ellipse
              key={i}
              cx={x}
              cy={y}
              rx={rx}
              ry={ry}
              fill={i % 2 === 0 ? "#FDA4AF" : "#FECDD3"}
              opacity={0.78}
              transform={`rotate(${rot.toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)})`}
            />
          );
        }

        if (kind === "snow") {
          const fallSpeed = 2.4 + s2 * 4.2;
          const x = ((s1 * width + Math.sin(frame * 0.04 + i) * 38) % width + width) % width;
          const y = ((s3 * height + frame * fallSpeed) % height + height) % height;
          const r = 2.5 + s2 * 6;
          return <circle key={i} cx={x} cy={y} r={r} fill="#FFFFFF" opacity={0.42 + s1 * 0.48} />;
        }

        // cyber 霓虹光粒
        const drift = 2.5 + s2 * 5.5;
        const x = s1 * width + Math.cos(frame * 0.06 + i) * 20;
        const y = ((s3 * height - frame * drift) % height + height) % height;
        const sz = 4 + s2 * 7;
        return (
          <rect
            key={i}
            x={x}
            y={y}
            width={sz}
            height={sz}
            rx={1.5}
            fill={i % 2 === 0 ? "#38BDF8" : "#A855F7"}
            opacity={0.35 + 0.55 * Math.abs(Math.sin(frame * 0.12 + i))}
          />
        );
      })}
    </svg>
  );
};

/**
 * 统一渲染一组 2.5D 漫画叠加特效（集中线 / 冲刺线 / 闪白 / 暗角 / 网点 / 粒子）。
 */
export const ComicEffectsOverlay: React.FC<{
  effects?: ComicEffectName[];
  accent: string;
  impactAtSec?: number;
}> = ({ effects = [], accent, impactAtSec = 0.18 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (!effects || effects.length === 0) {
    return null;
  }

  const effectSet = new Set(effects);
  const impactFrame = Math.round(impactAtSec * fps);
  const flashOpacity = effectSet.has("flash")
    ? interpolate(frame, [impactFrame - 1, impactFrame + 1, impactFrame + 9], [0, 0.85, 0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 0;

  return (
    <div style={{ position: "absolute", inset: 0, pointerEvents: "none", overflow: "hidden" }}>
      {effectSet.has("halftone") && <HalftoneLayer />}
      {effectSet.has("speed_lines") && <SpeedLinesLayer color={accent} />}
      {effectSet.has("action_lines") && <ActionLinesLayer color={accent} />}
      {effectSet.has("sparks") && <ParticleLayer kind="sparks" accent={accent} />}
      {effectSet.has("petals") && <ParticleLayer kind="petals" accent={accent} />}
      {effectSet.has("rain") && <ParticleLayer kind="rain" accent={accent} />}
      {effectSet.has("snow") && <ParticleLayer kind="snow" accent={accent} />}
      {effectSet.has("cyber") && <ParticleLayer kind="cyber" accent={accent} />}
      {effectSet.has("vignette") && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            background: "radial-gradient(circle at 50% 48%, transparent 46%, rgba(2,6,23,0.72) 100%)",
          }}
        />
      )}
      {flashOpacity > 0.01 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            background: "#FFFFFF",
            opacity: flashOpacity,
          }}
        />
      )}
    </div>
  );
};

/**
 * 漫画拟声词（SFX）炸裂字效组件。
 */
export const ComicSfxOverlay: React.FC<{
  item: ComicSfx;
  accent: string;
  compact?: boolean;
}> = ({ item, accent, compact = false }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const delayFrames = Math.round((item.delaySec ?? 0.25) * fps);
  const localFrame = frame - delayFrames;
  if (localFrame < 0) {
    return null;
  }

  const pop = spring({
    frame: localFrame,
    fps,
    config: { damping: 10, stiffness: 220, mass: 0.7 },
  });

  const style = item.style || "impact";
  const baseScale = (item.scale ?? 1.0) * (compact ? 0.64 : 1.0);
  const enterScale = interpolate(pop, [0, 1], [2.1, 1.0]) * baseScale;
  const rotate = item.rotate ?? -12;
  const textColor = item.color || (style === "neon" ? "#38BDF8" : "#FACC15");
  const strokeColor = item.strokeColor || "#09090B";

  // 颤抖/冲击微动效
  const jitterX = style === "tremble" ? Math.sin(localFrame * 3.1) * 5 : 0;
  const jitterY = style === "tremble" ? Math.cos(localFrame * 3.7) * 4 : 0;
  const skew = style === "slash" ? -16 : -6;
  const fontSize = compact ? 54 : 84;

  return (
    <div
      style={{
        position: "absolute",
        left: `${item.x ?? 74}%`,
        top: `${item.y ?? 24}%`,
        transform: `translate(-50%, -50%) translate(${jitterX.toFixed(1)}px, ${jitterY.toFixed(1)}px) rotate(${rotate}deg) skewX(${skew}deg) scale(${enterScale.toFixed(3)})`,
        opacity: Math.min(1, pop * 1.4),
        pointerEvents: "none",
        zIndex: 18,
        whiteSpace: "nowrap",
      }}
    >
      {/* 爆发锯齿光晕底（impact 风格） */}
      {style === "impact" && (
        <div
          style={{
            position: "absolute",
            inset: "-20px -28px",
            background: `radial-gradient(circle, ${accent}66 0%, transparent 72%)`,
            filter: "blur(6px)",
            zIndex: -1,
          }}
        />
      )}
      <div
        style={{
          fontSize,
          fontWeight: 900,
          letterSpacing: 3,
          lineHeight: 1,
          color: textColor,
          WebkitTextStroke: `${compact ? 4 : 6}px ${strokeColor}`,
          paintOrder: "stroke fill",
          textShadow:
            style === "neon"
              ? `0 0 18px ${textColor}, 0 0 38px ${accent}, 6px 6px 0 ${strokeColor}`
              : `8px 8px 0 ${strokeColor}, -3px -3px 0 ${strokeColor}`,
        }}
      >
        {item.text}
      </div>
    </div>
  );
};

/**
 * 漫画对白气泡 / 喊叫尖刺框 / 旁白条组件。
 */
export const ComicBubbleOverlay: React.FC<{
  item: ComicBubble;
  accent: string;
  compact?: boolean;
}> = ({ item, accent, compact = false }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const delayFrames = Math.round((item.delaySec ?? 0.35) * fps);
  const localFrame = frame - delayFrames;
  if (localFrame < 0) {
    return null;
  }

  const pop = spring({
    frame: localFrame,
    fps,
    config: { damping: 13, stiffness: 180 },
  });
  const scale = interpolate(pop, [0, 1], [0.72, 1]);
  const ty = interpolate(pop, [0, 1], [22, 0]);
  const style = item.style || "speech";
  const tail = item.tail ?? (style === "narration" ? "none" : "bottom-left");
  const maxWidth = item.maxWidth ?? (compact ? 460 : 720);

  // 不同漫画气泡风格的视觉配色
  const isNarration = style === "narration";
  const isShout = style === "shout";
  const isThought = style === "thought";
  const isWhisper = style === "whisper";

  const bg = item.color || (isNarration ? "#FEF08A" : isShout ? "#FFF7ED" : isWhisper ? "rgba(255,255,255,0.88)" : "#FFFFFF");
  const borderColor = isShout ? accent : "#09090B";
  const borderStyle = isWhisper ? "dashed" : "solid";
  const radius = isNarration ? 8 : isThought ? 36 : isShout ? 18 : 26;

  return (
    <div
      style={{
        position: "absolute",
        left: `${item.x ?? 50}%`,
        top: `${item.y ?? 26}%`,
        maxWidth,
        transform: `translate(-50%, -50%) translateY(${ty.toFixed(1)}px) scale(${scale.toFixed(3)})`,
        opacity: Math.min(1, pop * 1.5),
        zIndex: 16,
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          position: "relative",
          background: bg,
          border: `${compact ? 3 : 4}px ${borderStyle} ${borderColor}`,
          borderRadius: radius,
          padding: compact ? "14px 20px" : isShout ? "22px 30px" : "18px 28px",
          boxShadow: isShout
            ? `7px 7px 0 ${borderColor}, 0 0 24px ${accent}55`
            : `6px 6px 0 #09090B`,
          transform: isShout ? "rotate(-1.5deg)" : "none",
        }}
      >
        {item.speaker && (
          <div
            style={{
              display: "inline-block",
              marginBottom: 8,
              padding: "3px 12px",
              borderRadius: 6,
              background: isNarration ? "#09090B" : accent,
              color: "#FFFFFF",
              fontSize: compact ? 17 : 20,
              fontWeight: 900,
              letterSpacing: 1,
            }}
          >
            {item.speaker}
          </div>
        )}
        <div
          style={{
            fontSize: compact ? 22 : isShout ? 32 : 27,
            fontWeight: isShout ? 900 : 800,
            color: "#09090B",
            lineHeight: 1.38,
            whiteSpace: "pre-line",
          }}
        >
          {item.text}
        </div>

        {/* 经典对话尖角（speech / shout） */}
        {!isThought && tail !== "none" && (
          <svg
            width="28"
            height="24"
            viewBox="0 0 28 24"
            style={{
              position: "absolute",
              bottom: tail.startsWith("bottom") ? -21 : "auto",
              top: tail === "left" || tail === "right" ? "50%" : "auto",
              left: tail === "bottom-left" ? 36 : tail === "left" ? -24 : "auto",
              right: tail === "bottom-right" ? 36 : tail === "right" ? -24 : "auto",
              transform:
                tail === "left"
                  ? "translateY(-50%) rotate(90deg)"
                  : tail === "right"
                    ? "translateY(-50%) rotate(-90deg)"
                    : tail === "bottom-right"
                      ? "scaleX(-1)"
                      : "none",
            }}
          >
            <polygon points="4,0 24,0 8,22" fill={bg} stroke={borderColor} strokeWidth="4" strokeLinejoin="round" />
            <line x1="6" y1="0" x2="22" y2="0" stroke={bg} strokeWidth="6" />
          </svg>
        )}

        {/* 思考气泡圆点尾 */}
        {isThought && tail !== "none" && (
          <>
            <div
              style={{
                position: "absolute",
                bottom: -16,
                left: tail === "bottom-right" ? "auto" : 44,
                right: tail === "bottom-right" ? 44 : "auto",
                width: 14,
                height: 14,
                borderRadius: "50%",
                background: bg,
                border: `3px solid ${borderColor}`,
              }}
            />
            <div
              style={{
                position: "absolute",
                bottom: -30,
                left: tail === "bottom-right" ? "auto" : 32,
                right: tail === "bottom-right" ? 32 : "auto",
                width: 9,
                height: 9,
                borderRadius: "50%",
                background: bg,
                border: `3px solid ${borderColor}`,
              }}
            />
          </>
        )}
      </div>
    </div>
  );
};
