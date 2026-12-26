import React from "react";
import { Img, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { PuppetAction, PuppetActor, PuppetExpression } from "./types";

export interface PuppetAvatarProps {
  actor: PuppetActor;
  /** 当前帧生效的表情（可被 beat 覆盖） */
  expression: PuppetExpression;
  /** 当前帧生效的动作（可被 beat 覆盖） */
  action: PuppetAction;
  /** 当前帧是否处于说话状态 */
  isSpeaking: boolean;
  /** 当前帧归一化人声响度（0~1，驱动真实口型开合） */
  mouthOpenness: number;
  /** 是否为当前聚焦角色（双人剧场时非聚焦角色轻微退隐） */
  isFocused?: boolean;
  /** 角色编号种子（错开不同角色的眨眼与呼吸相位） */
  seedOffset?: number;
  width?: number;
  height?: number;
}

/**
 * 确定性自然眨眼判断：每 ~3.6 秒眨眼一次（含偶发双连眨），不同角色错开相位。
 */
const computeIsBlinking = (frame: number, fps: number, seedOffset: number): boolean => {
  const period = Math.round(fps * 3.7);
  const f = (frame + seedOffset * 41) % period;
  // 主眨眼（5 帧）
  if (f >= 18 && f <= 22) {
    return true;
  }
  // 偶数周期追加一次灵动双连眨
  const cycle = Math.floor((frame + seedOffset * 41) / period);
  if (cycle % 2 === 1 && f >= 29 && f <= 32) {
    return true;
  }
  return false;
};

/**
 * 将连续响度（0~1）量化为 4 档经典 2D 动画口型级别（0=闭嘴, 1=微张, 2=半开, 3=重音大开）。
 */
const quantizeMouthLevel = (openness: number, isSpeaking: boolean): 0 | 1 | 2 | 3 => {
  if (!isSpeaking || openness < 0.08) {
    return 0;
  }
  if (openness < 0.28) {
    return 1;
  }
  if (openness < 0.58) {
    return 2;
  }
  return 3;
};

/**
 * 解析自定义部件图片地址。
 */
const resolvePartUrl = (src?: string, url?: string): string | null => {
  if (src) {
    return staticFile(src);
  }
  if (url) {
    return url;
  }
  return null;
};

/**
 * 计算角色全身骨骼运动参数（呼吸、点头、手势旋转角、惊吓抖动）。
 */
const computeRigPose = (
  action: PuppetAction,
  isSpeaking: boolean,
  mouthOpenness: number,
  frame: number,
  seedOffset: number,
) => {
  const t = frame * 0.12 + seedOffset * 1.7;
  const breatheY = Math.sin(t) * 4.5;
  const talkBounce = isSpeaking ? -mouthOpenness * 7.5 : 0;
  const hairSway = Math.sin(t * 0.9) * 5 + (isSpeaking ? mouthOpenness * 4 : 0);

  let bodyY = breatheY + talkBounce;
  let bodyX = 0;
  let bodyRot = 0;
  let headTilt = Math.sin(t * 0.65) * 2.2 + (isSpeaking ? Math.sin(frame * 0.35) * 2.6 : 0);
  let headNod = isSpeaking ? mouthOpenness * 3.5 : 0;
  let leftArmRot = 8 + Math.sin(t) * 4;
  let rightArmRot = -8 - Math.sin(t) * 4;

  switch (action) {
    case "talk":
      leftArmRot = 18 + Math.sin(frame * 0.28 + seedOffset) * 18;
      rightArmRot = -24 - Math.cos(frame * 0.24 + seedOffset) * 24;
      break;
    case "wave":
      rightArmRot = -132 + Math.sin(frame * 0.45) * 22;
      leftArmRot = 16 + Math.sin(t) * 5;
      headTilt = -6 + Math.sin(frame * 0.22) * 3;
      break;
    case "point":
      rightArmRot = -88 + Math.sin(frame * 0.25) * 7;
      leftArmRot = 24;
      headTilt = -4;
      break;
    case "cheer":
      bodyY = -Math.abs(Math.sin(frame * 0.22)) * 22;
      leftArmRot = 138 + Math.sin(frame * 0.35) * 12;
      rightArmRot = -138 - Math.sin(frame * 0.35) * 12;
      headTilt = Math.sin(frame * 0.22) * 6;
      break;
    case "think":
      headTilt = 9 + Math.sin(t * 0.5) * 2;
      rightArmRot = -112;
      leftArmRot = 18;
      break;
    case "shock":
      bodyX = Math.sin(frame * 2.9) * 6;
      bodyY = -10 + Math.cos(frame * 3.5) * 4;
      bodyRot = Math.sin(frame * 2.4) * 2.5;
      leftArmRot = 115 + Math.sin(frame * 1.8) * 10;
      rightArmRot = -115 - Math.sin(frame * 1.8) * 10;
      break;
    case "idle":
    default:
      if (isSpeaking) {
        rightArmRot = -16 - Math.sin(frame * 0.26) * 14;
      }
      break;
  }

  return { bodyX, bodyY, bodyRot, headTilt, headNod, leftArmRot, rightArmRot, hairSway };
};

/**
 * 渲染通用动漫表情符号（感叹号 / 生气青筋 / 思考问号 / 冷汗滴 / 欢呼星星）。
 */
const EmotionEmblem: React.FC<{ expression: PuppetExpression; action: PuppetAction; frame: number }> = ({
  expression,
  action,
  frame,
}) => {
  const pulse = 1 + Math.sin(frame * 0.3) * 0.1;

  if (expression === "surprised" || action === "shock") {
    return (
      <g transform={`translate(285, 58) scale(${pulse.toFixed(3)})`}>
        <rect x="-8" y="-34" width="16" height="40" rx="8" fill="#EF4444" stroke="#09090B" strokeWidth="4" />
        <circle cx="0" cy="20" r="9" fill="#EF4444" stroke="#09090B" strokeWidth="4" />
      </g>
    );
  }
  if (expression === "angry") {
    return (
      <g transform={`translate(274, 72) scale(${pulse.toFixed(3)})`} stroke="#EF4444" strokeWidth="6" strokeLinecap="round" fill="none">
        <path d="M-16,-6 Q-4,-4 -6,-16" />
        <path d="M16,-6 Q4,-4 6,-16" />
        <path d="M-16,12 Q-4,10 -6,22" />
        <path d="M16,12 Q4,10 6,22" />
      </g>
    );
  }
  if (expression === "thinking" || action === "think") {
    const floatY = Math.sin(frame * 0.16) * 5;
    return (
      <g transform={`translate(284, ${(64 + floatY).toFixed(1)})`}>
        <circle cx="0" cy="0" r="26" fill="#FEF08A" stroke="#09090B" strokeWidth="4" />
        <text x="0" y="11" textAnchor="middle" fontSize="34" fontWeight="900" fill="#09090B">
          ?
        </text>
      </g>
    );
  }
  if (expression === "sweat") {
    const dropY = (frame % 24) * 0.8;
    return (
      <path
        d={`M258,${(96 + dropY).toFixed(1)} C258,${(96 + dropY).toFixed(1)} 271,${(116 + dropY).toFixed(1)} 271,${(124 + dropY).toFixed(1)} A13,13 0 1,1 245,${(124 + dropY).toFixed(1)} C245,${(116 + dropY).toFixed(1)} 258,${(96 + dropY).toFixed(1)} 258,${(96 + dropY).toFixed(1)} Z`}
        fill="#38BDF8"
        stroke="#09090B"
        strokeWidth="4"
      />
    );
  }
  if (action === "cheer" || expression === "happy") {
    const rot = frame * 3;
    return (
      <g transform={`translate(284, 62) rotate(${rot.toFixed(1)})`}>
        <polygon
          points="0,-24 7,-7 24,0 7,7 0,24 -7,7 -24,0 -7,-7"
          fill="#FACC15"
          stroke="#09090B"
          strokeWidth="3.5"
        />
      </g>
    );
  }
  return null;
};

/**
 * 渲染通用 4 档音频驱动嘴型（闭嘴 / 微张 / 半开 / 重音大开）。
 */
const PuppetMouth: React.FC<{
  level: 0 | 1 | 2 | 3;
  expression: PuppetExpression;
  isCat?: boolean;
}> = ({ level, expression, isCat = false }) => {
  if (level === 0) {
    if (expression === "angry") {
      return <path d="M162,216 Q180,204 198,216" fill="none" stroke="#09090B" strokeWidth="5.5" strokeLinecap="round" />;
    }
    if (expression === "surprised") {
      return <ellipse cx="180" cy="212" rx="11" ry="13" fill="#7F1D1D" stroke="#09090B" strokeWidth="5" />;
    }
    if (expression === "thinking" || expression === "sweat") {
      return <path d="M165,213 Q180,210 195,215" fill="none" stroke="#09090B" strokeWidth="5" strokeLinecap="round" />;
    }
    if (isCat) {
      return (
        <path
          d="M161,208 Q170,218 180,209 Q190,218 199,208"
          fill="none"
          stroke="#09090B"
          strokeWidth="5"
          strokeLinecap="round"
        />
      );
    }
    return <path d="M162,208 Q180,224 198,208" fill="none" stroke="#09090B" strokeWidth="5.5" strokeLinecap="round" />;
  }

  if (level === 1) {
    return <ellipse cx="180" cy="212" rx="13" ry="8" fill="#991B1B" stroke="#09090B" strokeWidth="4.8" />;
  }
  if (level === 2) {
    return (
      <g>
        <path d="M160,204 Q180,200 200,204 Q198,228 180,228 Q162,228 160,204 Z" fill="#991B1B" stroke="#09090B" strokeWidth="4.8" />
        <path d="M167,205 L193,205 L191,211 L169,211 Z" fill="#FFFFFF" />
        <ellipse cx="180" cy="222" rx="10" ry="5" fill="#FB7185" />
      </g>
    );
  }
  // level === 3 重音大开
  return (
    <g>
      <path d="M156,202 Q180,197 204,202 Q202,237 180,237 Q158,237 156,202 Z" fill="#7F1D1D" stroke="#09090B" strokeWidth="5" />
      <path d="M164,203 L196,203 L194,211 L166,211 Z" fill="#FFFFFF" />
      <ellipse cx="180" cy="228" rx="13" ry="7" fill="#FB7185" />
    </g>
  );
};

/**
 * 渲染通用 7 情绪动漫眼睛（支持自动眨眼）。
 */
const PuppetEyes: React.FC<{
  expression: PuppetExpression;
  isBlinking: boolean;
  eyeColor: string;
}> = ({ expression, isBlinking, eyeColor }) => {
  if (isBlinking || expression === "happy") {
    return (
      <g fill="none" stroke="#09090B" strokeWidth="6" strokeLinecap="round">
        <path d="M126,170 Q143,154 160,170" />
        <path d="M200,170 Q217,154 234,170" />
      </g>
    );
  }

  if (expression === "cool") {
    return (
      <g>
        <rect x="115" y="148" width="60" height="36" rx="10" fill="#09090B" stroke="#38BDF8" strokeWidth="4" />
        <rect x="185" y="148" width="60" height="36" rx="10" fill="#09090B" stroke="#38BDF8" strokeWidth="4" />
        <line x1="175" y1="162" x2="185" y2="162" stroke="#38BDF8" strokeWidth="5" />
        <line x1="126" y1="158" x2="148" y2="174" stroke="#FFFFFF" strokeWidth="5" opacity="0.7" strokeLinecap="round" />
        <line x1="196" y1="158" x2="218" y2="174" stroke="#FFFFFF" strokeWidth="5" opacity="0.7" strokeLinecap="round" />
      </g>
    );
  }

  const pupilShiftX = expression === "thinking" ? 6 : 0;
  const pupilShiftY = expression === "thinking" ? -5 : 0;
  const eyeScaleY = expression === "surprised" ? 1.18 : expression === "sweat" ? 0.62 : 1.0;

  return (
    <g>
      {[143, 217].map((cx, idx) => (
        <g key={idx} transform={`translate(${cx}, 168) scale(1, ${eyeScaleY})`}>
          <ellipse cx="0" cy="0" rx="18" ry="20" fill="#FFFFFF" stroke="#09090B" strokeWidth="4.8" />
          <circle cx={pupilShiftX} cy={pupilShiftY} r="11" fill={eyeColor} />
          <circle cx={pupilShiftX} cy={pupilShiftY} r="6" fill="#09090B" />
          <circle cx={pupilShiftX - 4} cy={pupilShiftY - 5} r="4.2" fill="#FFFFFF" />
          <circle cx={pupilShiftX + 5} cy={pupilShiftY + 4} r="2" fill="#FFFFFF" />
        </g>
      ))}
      {/* 眉毛随情绪变化 */}
      {expression === "angry" ? (
        <g stroke="#09090B" strokeWidth="6" strokeLinecap="round">
          <line x1="124" y1="136" x2="162" y2="148" />
          <line x1="236" y1="136" x2="198" y2="148" />
        </g>
      ) : expression === "surprised" ? (
        <g fill="none" stroke="#09090B" strokeWidth="5.5" strokeLinecap="round">
          <path d="M126,134 Q143,122 160,134" />
          <path d="M200,134 Q217,122 234,134" />
        </g>
      ) : expression === "sweat" ? (
        <g stroke="#09090B" strokeWidth="5.5" strokeLinecap="round">
          <line x1="124" y1="146" x2="162" y2="146" />
          <line x1="198" y1="146" x2="236" y2="146" />
        </g>
      ) : (
        <g fill="none" stroke="#09090B" strokeWidth="5" strokeLinecap="round">
          <path d="M126,140 Q143,134 160,140" />
          <path d="M200,140 Q217,134 234,140" />
        </g>
      )}
    </g>
  );
};

/**
 * 萌系 AI 机器人部件角色（带悬浮能量环、发光天线与声波 LED 表情屏）。
 */
const ChibiBotRig: React.FC<{
  primary: string;
  accent: string;
  expression: PuppetExpression;
  action: PuppetAction;
  isBlinking: boolean;
  isSpeaking: boolean;
  mouthOpenness: number;
  frame: number;
  pose: ReturnType<typeof computeRigPose>;
}> = ({ primary, accent, expression, action, isBlinking, isSpeaking, mouthOpenness, frame, pose }) => {
  const hoverY = Math.sin(frame * 0.14) * 10;
  const barHeights = [0.45, 0.9, 1.0, 0.85, 0.5].map((w, idx) => {
    if (!isSpeaking) {
      return 6;
    }
    const wave = 0.5 + 0.5 * Math.sin(frame * 0.55 + idx * 1.3);
    return 8 + mouthOpenness * 34 * w * (0.55 + 0.45 * wave);
  });

  return (
    <g transform={`translate(${pose.bodyX.toFixed(1)}, ${(pose.bodyY + hoverY).toFixed(1)}) rotate(${pose.bodyRot.toFixed(1)} 180 280)`}>
      {/* 底部悬浮光圈 */}
      <ellipse cx="180" cy="408" rx="68" ry="14" fill={accent} opacity={0.35 + 0.2 * Math.sin(frame * 0.2)} />
      {/* 左机械臂 */}
      <g transform={`rotate(${pose.leftArmRot.toFixed(1)} 114 275)`}>
        <rect x="74" y="260" width="44" height="84" rx="22" fill={primary} stroke="#09090B" strokeWidth="7" />
        <circle cx="96" cy="342" r="16" fill={accent} stroke="#09090B" strokeWidth="6" />
      </g>
      {/* 右机械臂 */}
      <g transform={`rotate(${pose.rightArmRot.toFixed(1)} 246 275)`}>
        <rect x="242" y="260" width="44" height="84" rx="22" fill={primary} stroke="#09090B" strokeWidth="7" />
        <circle cx="264" cy="342" r="16" fill={accent} stroke="#09090B" strokeWidth="6" />
      </g>
      {/* 机身 */}
      <rect x="108" y="246" width="144" height="132" rx="46" fill="#F8FAFC" stroke="#09090B" strokeWidth="8" />
      <rect x="132" y="274" width="96" height="58" rx="18" fill={primary} stroke="#09090B" strokeWidth="5" />
      <circle cx="180" cy="303" r={14 + mouthOpenness * 6} fill={accent} opacity="0.92" />
      <circle cx="180" cy="303" r="7" fill="#FFFFFF" />

      {/* 头部 + 双天线 + LED 屏幕 */}
      <g transform={`translate(0, ${pose.headNod.toFixed(1)}) rotate(${pose.headTilt.toFixed(1)} 180 220)`}>
        <line x1="142" y1="88" x2="128" y2="54" stroke="#09090B" strokeWidth="7" strokeLinecap="round" />
        <circle cx="126" cy="48" r="12" fill={accent} stroke="#09090B" strokeWidth="5" />
        <line x1="218" y1="88" x2="232" y2="54" stroke="#09090B" strokeWidth="7" strokeLinecap="round" />
        <circle cx="234" cy="48" r="12" fill={accent} stroke="#09090B" strokeWidth="5" />

        <rect x="82" y="84" width="196" height="160" rx="48" fill="#F8FAFC" stroke="#09090B" strokeWidth="8" />
        {/* 黑色 LED 显示屏 */}
        <rect x="104" y="108" width="152" height="114" rx="28" fill="#0F172A" stroke="#09090B" strokeWidth="5" />

        {/* LED 发光像素眼 */}
        {isBlinking || expression === "happy" ? (
          <g fill="none" stroke={accent} strokeWidth="7" strokeLinecap="round">
            <path d="M126,154 Q142,138 158,154" />
            <path d="M202,154 Q218,138 234,154" />
          </g>
        ) : expression === "angry" ? (
          <g stroke="#F43F5E" strokeWidth="8" strokeLinecap="round">
            <line x1="126" y1="142" x2="158" y2="156" />
            <line x1="234" y1="142" x2="202" y2="156" />
          </g>
        ) : (
          <g fill={expression === "surprised" ? "#FACC15" : accent}>
            <circle cx="142" cy="148" r={expression === "surprised" ? 16 : 13} />
            <circle cx="218" cy="148" r={expression === "surprised" ? 16 : 13} />
            <circle cx="137" cy="143" r="4" fill="#FFFFFF" />
            <circle cx="213" cy="143" r="4" fill="#FFFFFF" />
          </g>
        )}

        {/* LED 音频实时声波口型 */}
        <g>
          {barHeights.map((h, i) => (
            <rect
              key={i}
              x={146 + i * 16}
              y={194 - h / 2}
              width="10"
              height={h}
              rx="5"
              fill={isSpeaking ? "#38BDF8" : accent}
            />
          ))}
        </g>

        <EmotionEmblem expression={expression} action={action} frame={frame} />
      </g>
    </g>
  );
};

/**
 * 2D 部件化角色动画引擎组件（路线 B 核心组件）。
 *
 * - 支持 4 套开箱即用的矢量分层角色：`coder_boy` / `anime_girl` / `chibi_bot` / `mentor_cat`
 * - 支持自定义透明部件贴图（`actor.customParts`）
 * - 实时响应 30fps 音频包络（`mouthOpenness`）驱动 4 档精准对口型 + 自动自然眨眼 + 7 情绪/7 动作状态机
 */
export const PuppetAvatar: React.FC<PuppetAvatarProps> = ({
  actor,
  expression,
  action,
  isSpeaking,
  mouthOpenness,
  isFocused = true,
  seedOffset = 0,
  width = 360,
  height = 440,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const isBlinking = computeIsBlinking(frame, fps, seedOffset);
  const mouthLevel = quantizeMouthLevel(mouthOpenness, isSpeaking);
  const pose = computeRigPose(action, isSpeaking, mouthOpenness, frame, seedOffset);
  const flipScale = actor.flipX ? -1 : 1;

  // 分支 1：用户自定义 2D 透明部件贴图模式
  const customBody = resolvePartUrl(actor.customParts?.bodyImageSrc, actor.customParts?.bodyImageUrl);
  if (customBody) {
    const mouthOpenImg = resolvePartUrl(actor.customParts?.mouthOpenImageSrc, actor.customParts?.mouthOpenImageUrl);
    const mouthClosedImg = resolvePartUrl(actor.customParts?.mouthClosedImageSrc, actor.customParts?.mouthClosedImageUrl);
    const eyesClosedImg = resolvePartUrl(actor.customParts?.eyesClosedImageSrc, actor.customParts?.eyesClosedImageUrl);

    return (
      <div
        style={{
          position: "relative",
          width,
          height,
          transform: `scaleX(${flipScale}) translate(${pose.bodyX.toFixed(1)}px, ${pose.bodyY.toFixed(1)}px) rotate(${pose.bodyRot.toFixed(1)}deg)`,
          filter: isFocused ? "drop-shadow(0 18px 26px rgba(0,0,0,0.45))" : "brightness(0.72) saturate(0.8)",
        }}
      >
        <Img src={customBody} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain" }} />
        {mouthLevel >= 1 && mouthOpenImg ? (
          <Img src={mouthOpenImg} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain" }} />
        ) : mouthClosedImg ? (
          <Img src={mouthClosedImg} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain" }} />
        ) : null}
        {isBlinking && eyesClosedImg && (
          <Img src={eyesClosedImg} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain" }} />
        )}
      </div>
    );
  }

  // 分支 2：内置 4 套高质感矢量分层部件角色
  const preset = actor.preset || "coder_boy";
  const defaults: Record<string, { primary: string; accent: string; hair: string; skin: string; eye: string }> = {
    coder_boy: { primary: "#2563EB", accent: "#38BDF8", hair: "#1E293B", skin: "#FDE2CF", eye: "#1D4ED8" },
    anime_girl: { primary: "#EC4899", accent: "#FACC15", hair: "#4C1D95", skin: "#FFE8D6", eye: "#9333EA" },
    chibi_bot: { primary: "#0EA5E9", accent: "#38BDF8", hair: "#0F172A", skin: "#F8FAFC", eye: "#38BDF8" },
    mentor_cat: { primary: "#1E293B", accent: "#EF4444", hair: "#18181B", skin: "#27272A", eye: "#F59E0B" },
  };
  const palette = defaults[preset] || defaults.coder_boy;
  const primary = actor.primaryColor || palette.primary;
  const accent = actor.accentColor || palette.accent;
  const hair = actor.hairColor || palette.hair;
  const skin = actor.skinColor || palette.skin;
  const eyeColor = palette.eye;

  return (
    <svg
      width={width}
      height={height}
      viewBox="0 0 360 440"
      style={{
        overflow: "visible",
        transform: `scaleX(${flipScale})`,
        filter: isFocused ? "drop-shadow(0 18px 26px rgba(0,0,0,0.42))" : "brightness(0.72) saturate(0.75)",
      }}
    >
      {preset === "chibi_bot" ? (
        <ChibiBotRig
          primary={primary}
          accent={accent}
          expression={expression}
          action={action}
          isBlinking={isBlinking}
          isSpeaking={isSpeaking}
          mouthOpenness={mouthOpenness}
          frame={frame}
          pose={pose}
        />
      ) : (
        <g transform={`translate(${pose.bodyX.toFixed(1)}, ${pose.bodyY.toFixed(1)}) rotate(${pose.bodyRot.toFixed(1)} 180 300)`}>
          {/* 1. 背部动效层：少女双马尾 / 黑猫摇摆尾巴 */}
          {preset === "anime_girl" && (
            <g>
              <path
                d={`M96,154 C46,195 36,285 ${(62 + pose.hairSway).toFixed(1)},346 C94,322 108,255 112,188 Z`}
                fill={hair}
                stroke="#09090B"
                strokeWidth="7"
                strokeLinejoin="round"
              />
              <path
                d={`M264,154 C314,195 324,285 ${(298 - pose.hairSway).toFixed(1)},346 C266,322 252,255 248,188 Z`}
                fill={hair}
                stroke="#09090B"
                strokeWidth="7"
                strokeLinejoin="round"
              />
            </g>
          )}
          {preset === "mentor_cat" && (
            <path
              d={`M238,370 C300,360 325,305 ${(304 + Math.sin(frame * 0.16) * 18).toFixed(1)},255`}
              fill="none"
              stroke={hair}
              strokeWidth="22"
              strokeLinecap="round"
            />
          )}

          {/* 2. 左臂部件（肩关节旋转） */}
          <g transform={`rotate(${pose.leftArmRot.toFixed(1)} 122 276)`}>
            <path
              d="M114,264 C84,286 76,336 88,368 C100,382 122,374 128,354 L136,284 Z"
              fill={primary}
              stroke="#09090B"
              strokeWidth="7"
              strokeLinejoin="round"
            />
            <circle cx="104" cy="366" r="15" fill={skin} stroke="#09090B" strokeWidth="6" />
          </g>

          {/* 3. 右臂部件（肩关节旋转） */}
          <g transform={`rotate(${pose.rightArmRot.toFixed(1)} 238 276)`}>
            <path
              d="M246,264 C276,286 284,336 272,368 C260,382 238,374 232,354 L224,284 Z"
              fill={primary}
              stroke="#09090B"
              strokeWidth="7"
              strokeLinejoin="round"
            />
            <circle cx="256" cy="366" r="15" fill={skin} stroke="#09090B" strokeWidth="6" />
          </g>

          {/* 4. 躯干服装层 */}
          <path
            d="M112,262 C126,244 234,244 248,262 L268,426 L92,426 Z"
            fill={primary}
            stroke="#09090B"
            strokeWidth="8"
            strokeLinejoin="round"
          />
          {preset === "anime_girl" ? (
            <>
              {/* 学院白衬衫领 + 蝴蝶结 */}
              <polygon points="146,252 214,252 180,312" fill="#FFFFFF" stroke="#09090B" strokeWidth="5.5" />
              <polygon points="154,288 180,300 154,314" fill={accent} stroke="#09090B" strokeWidth="4.5" />
              <polygon points="206,288 180,300 206,314" fill={accent} stroke="#09090B" strokeWidth="4.5" />
              <circle cx="180" cy="300" r="8" fill={accent} stroke="#09090B" strokeWidth="4" />
            </>
          ) : preset === "mentor_cat" ? (
            <>
              {/* 西装白衬衣 + 领带 */}
              <polygon points="152,252 208,252 180,348" fill="#FFFFFF" stroke="#09090B" strokeWidth="5.5" />
              <polygon points="171,264 189,264 195,332 180,350 165,332" fill={accent} stroke="#09090B" strokeWidth="4.5" />
            </>
          ) : (
            <>
              {/* 机能卫衣拉链与科技胸徽 */}
              <line x1="180" y1="260" x2="180" y2="420" stroke="#09090B" strokeWidth="5.5" />
              <rect x="134" y="294" width="32" height="14" rx="7" fill={accent} stroke="#09090B" strokeWidth="4" />
              <path d="M138,254 Q180,280 222,254" fill="none" stroke={accent} strokeWidth="7" strokeLinecap="round" />
            </>
          )}

          {/* 脖颈 */}
          <rect x="164" y="226" width="32" height="32" rx="10" fill={skin} stroke="#09090B" strokeWidth="6" />

          {/* 5. 头部骨骼组（点头 + 歪头 + 五官 + 发型） */}
          <g transform={`translate(0, ${pose.headNod.toFixed(1)}) rotate(${pose.headTilt.toFixed(1)} 180 232)`}>
            {/* 猫耳（独立微动） */}
            {preset === "mentor_cat" && (
              <g>
                <polygon points="104,126 116,58 160,104" fill={hair} stroke="#09090B" strokeWidth="7" strokeLinejoin="round" />
                <polygon points="115,116 121,76 147,104" fill="#FDA4AF" />
                <polygon points="256,126 244,58 200,104" fill={hair} stroke="#09090B" strokeWidth="7" strokeLinejoin="round" />
                <polygon points="245,116 239,76 213,104" fill="#FDA4AF" />
              </g>
            )}

            {/* 人类耳朵 */}
            {preset !== "mentor_cat" && (
              <>
                <circle cx="94" cy="176" r="16" fill={skin} stroke="#09090B" strokeWidth="6" />
                <circle cx="266" cy="176" r="16" fill={skin} stroke="#09090B" strokeWidth="6" />
              </>
            )}

            {/* 头部轮廓 */}
            <rect x="96" y="84" width="168" height="162" rx="76" fill={skin} stroke="#09090B" strokeWidth="8" />

            {/* 黑猫白色口鼻绒毛区 */}
            {preset === "mentor_cat" && (
              <ellipse cx="180" cy="206" rx="44" ry="30" fill="#F4F4F5" />
            )}

            {/* 腮红 */}
            {(expression === "happy" || preset === "anime_girl") && (
              <g fill="#FB7185" opacity="0.45">
                <ellipse cx="122" cy="196" rx="14" ry="8" />
                <ellipse cx="238" cy="196" rx="14" ry="8" />
              </g>
            )}

            {/* 眼睛 */}
            <PuppetEyes expression={expression} isBlinking={isBlinking} eyeColor={eyeColor} />

            {/* 黑猫导师的金色圆框眼镜（cool 墨镜外生效） */}
            {preset === "mentor_cat" && expression !== "cool" && (
              <g fill="none" stroke="#FACC15" strokeWidth="4.5">
                <circle cx="143" cy="168" r="24" />
                <circle cx="217" cy="168" r="24" />
                <line x1="167" y1="168" x2="193" y2="168" />
              </g>
            )}

            {/* 4 档音频同步嘴型 */}
            <PuppetMouth level={mouthLevel} expression={expression} isCat={preset === "mentor_cat"} />

            {/* 前发与头饰 */}
            {preset === "coder_boy" && (
              <g>
                <path
                  d="M88,154 C84,82 138,54 186,56 C244,58 278,94 272,154 L250,126 L228,144 L204,114 L176,144 L148,114 L116,144 Z"
                  fill={hair}
                  stroke="#09090B"
                  strokeWidth="7"
                  strokeLinejoin="round"
                />
                {/* 额头科技发带/护目镜 */}
                <rect x="116" y="92" width="128" height="24" rx="12" fill={accent} stroke="#09090B" strokeWidth="5" />
                <rect x="134" y="98" width="38" height="12" rx="6" fill="#FFFFFF" opacity="0.7" />
              </g>
            )}
            {preset === "anime_girl" && (
              <g>
                <path
                  d="M88,162 C86,84 134,54 180,54 C226,54 274,84 272,162 L252,126 L232,146 L210,122 L180,148 L150,122 L128,146 L108,126 Z"
                  fill={hair}
                  stroke="#09090B"
                  strokeWidth="7"
                  strokeLinejoin="round"
                />
                {/* 亮黄发卡 + 耳机 */}
                <rect x="220" y="106" width="30" height="11" rx="5.5" transform="rotate(14 235 111)" fill={accent} stroke="#09090B" strokeWidth="4" />
                <circle cx="94" cy="176" r="18" fill={accent} stroke="#09090B" strokeWidth="5" />
                <circle cx="266" cy="176" r="18" fill={accent} stroke="#09090B" strokeWidth="5" />
              </g>
            )}

            {/* 头顶动漫情绪特效徽章 */}
            <EmotionEmblem expression={expression} action={action} frame={frame} />
          </g>
        </g>
      )}
    </svg>
  );
};
