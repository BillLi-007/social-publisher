import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { MgIcon } from "./MgIcons";
import {
  StickmanAccessory,
  StickmanExpression,
  StickmanPose,
  StickmanSketchStep,
  StickmanSketchStyle,
  VideoSlide,
  VideoThemePalette,
} from "./types";

const FONT_HAND = '"Kaiti SC", "STKaiti", "KaiTi", "Microsoft YaHei", "PingFang SC", sans-serif';

interface StickmanFigureProps {
  pose: StickmanPose;
  expression: StickmanExpression;
  accessory: StickmanAccessory;
  strokeColor: string;
  fillColor: string;
  accentColor: string;
  /** 0~1 人声包络，用于同步嘴巴开合与轻微点头 */
  mouthOpen: number;
  /** 0~1 入场一笔画生长进度 */
  drawProgress: number;
  frame: number;
  fps: number;
  size?: number;
  flipX?: boolean;
  glow?: boolean;
}

/**
 * 程序化矢量火柴人角色组件（纯 SVG 骨架 + 10 种自然动作姿态 + 5 种角色标识配饰 + 音频包络口型同步）。
 * 吸收经典黑白火柴人与手绘科普动画文法，零外部图片 API 依赖，支持任意清晰度缩放。
 */
const StickmanFigure: React.FC<StickmanFigureProps> = ({
  pose,
  expression,
  accessory,
  strokeColor,
  fillColor,
  accentColor,
  mouthOpen,
  drawProgress,
  frame,
  fps,
  size = 300,
  flipX = false,
  glow = false,
}) => {
  const t = frame / fps;
  // 温和的手绘沸腾抖动（每 5 帧微调 0.6px，模拟真实逐帧手绘线条呼吸感）
  const boilStep = Math.floor(frame / 5);
  const boilX = Math.sin(boilStep * 12.7) * 0.7;
  const boilY = Math.cos(boilStep * 9.3) * 0.7;

  // 自动眨眼周期（每 3.4 秒轻眨一次）
  const blinkPhase = (frame % Math.round(fps * 3.4)) / fps;
  const isBlinking = blinkPhase > 3.22 && blinkPhase < 3.34;

  // 基础呼吸与走路/奔跑周期
  const breathe = Math.sin(t * 2.8) * 2.4;
  const talkNod = mouthOpen > 0.14 ? Math.sin(t * 15) * 2.5 * mouthOpen : 0;
  const walkCycle = Math.sin(t * (pose === "run" ? 13 : 7.5));
  const jumpOffset = pose === "celebrate" ? -Math.abs(Math.sin(t * 7.2)) * 18 : 0;
  const trembleX = pose === "stressed" ? Math.sin(t * 36) * 2.5 : 0;

  // 头部与躯干中心坐标（在 260x300 viewBox 中）
  const headCx = 130 + (pose === "run" ? 14 : pose === "desk" ? 10 : 0) + trembleX;
  const headCy = 68 + breathe * 0.6 + talkNod + jumpOffset + (pose === "desk" ? 16 : 0);
  const neckY = headCy + 34;
  const hipX = 130 + (pose === "run" ? -8 : 0) + trembleX * 0.5;
  const hipY = 178 + breathe * 0.4 + jumpOffset + (pose === "desk" ? 12 : 0);

  // 根据 10 种动作姿态计算左右手肘/手掌与左右脚坐标
  let lElbow: [number, number] = [94, 138];
  let lHand: [number, number] = [84, 174];
  let rElbow: [number, number] = [166, 138];
  let rHand: [number, number] = [176, 174];
  let lKnee: [number, number] = [110, 226];
  let lFoot: [number, number] = [102, 272];
  let rKnee: [number, number] = [150, 226];
  let rFoot: [number, number] = [158, 272];

  if (pose === "wave") {
    const waveOsc = Math.sin(t * 10) * 16;
    rElbow = [176, 108];
    rHand = [196 + waveOsc, 66 + Math.abs(waveOsc) * 0.3];
    lElbow = [96, 144];
    lHand = [86, 178];
  } else if (pose === "think") {
    rElbow = [162, 132];
    rHand = [146, 98];
    lElbow = [92, 142];
    lHand = [114, 152];
  } else if (pose === "point_right") {
    const nudge = Math.sin(t * 6) * 5;
    rElbow = [178, 122];
    rHand = [232 + nudge, 114];
    lElbow = [96, 142];
    lHand = [86, 176];
  } else if (pose === "point_up") {
    const nudge = Math.sin(t * 6) * 5;
    rElbow = [174, 102];
    rHand = [184, 42 + nudge];
    lElbow = [95, 142];
    lHand = [84, 176];
  } else if (pose === "walk") {
    lElbow = [104 - walkCycle * 18, 142];
    lHand = [92 - walkCycle * 28, 172];
    rElbow = [156 + walkCycle * 18, 142];
    rHand = [168 + walkCycle * 28, 172];
    lKnee = [118 + walkCycle * 22, 226];
    lFoot = [108 + walkCycle * 34, 272 - Math.max(0, walkCycle) * 10];
    rKnee = [142 - walkCycle * 22, 226];
    rFoot = [152 - walkCycle * 34, 272 - Math.max(0, -walkCycle) * 10];
  } else if (pose === "run") {
    lElbow = [102 - walkCycle * 26, 136];
    lHand = [78 - walkCycle * 34, 150];
    rElbow = [166 + walkCycle * 26, 132];
    rHand = [194 + walkCycle * 34, 118];
    lKnee = [114 + walkCycle * 30, 222];
    lFoot = [86 + walkCycle * 42, 266 - Math.max(0, walkCycle) * 18];
    rKnee = [150 - walkCycle * 30, 222];
    rFoot = [172 - walkCycle * 42, 266 - Math.max(0, -walkCycle) * 18];
  } else if (pose === "eureka") {
    lElbow = [86, 116];
    lHand = [64, 78 + Math.sin(t * 6) * 4];
    rElbow = [174, 116];
    rHand = [196, 78 - Math.sin(t * 6) * 4];
  } else if (pose === "stressed") {
    lElbow = [80, 96];
    lHand = [100, 62];
    rElbow = [180, 96];
    rHand = [160, 62];
  } else if (pose === "celebrate") {
    const cheer = Math.sin(t * 11) * 10;
    lElbow = [84, 102 + jumpOffset * 0.4];
    lHand = [66, 52 + cheer + jumpOffset * 0.4];
    rElbow = [176, 102 + jumpOffset * 0.4];
    rHand = [194, 52 - cheer + jumpOffset * 0.4];
    lKnee = [108, 224 + jumpOffset * 0.7];
    lFoot = [92, 264 + jumpOffset];
    rKnee = [152, 224 + jumpOffset * 0.7];
    rFoot = [168, 264 + jumpOffset];
  } else if (pose === "desk") {
    const typeOsc = Math.sin(t * 18) * 3;
    lElbow = [112, 154];
    lHand = [156, 166 + typeOsc];
    rElbow = [150, 150];
    rHand = [178, 166 - typeOsc];
    lKnee = [118, 214];
    lFoot = [114, 264];
    rKnee = [148, 214];
    rFoot = [152, 264];
  } else {
    // stand：自然站立，说话时微微手势抬动
    const talkLift = mouthOpen * 18;
    rElbow = [166, 138 - talkLift * 0.4];
    rHand = [180 + talkLift * 0.3, 172 - talkLift];
    lElbow = [94, 140];
    lHand = [84, 174];
  }

  // SVG 一笔画描边计算
  const strokeDash = (len: number, startP: number, endP: number): { strokeDasharray: number; strokeDashoffset: number } => {
    const local = interpolate(drawProgress, [startP, endP], [0, 1], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    });
    return {
      strokeDasharray: len,
      strokeDashoffset: len * (1 - local),
    };
  };

  // 嘴巴路径（根据音频包络或静态表情切换）
  const mouthH = Math.max(0, Math.min(11, mouthOpen * 12));
  const renderFace = () => {
    const eyeY = headCy - 4;
    const eyeL = headCx - 11;
    const eyeR = headCx + 11;
    const mouthY = headCy + 14;

    const eyesNode = isBlinking ? (
      <>
        <path d={`M ${eyeL - 4} ${eyeY} L ${eyeL + 4} ${eyeY}`} stroke={strokeColor} strokeWidth={3} strokeLinecap="round" />
        <path d={`M ${eyeR - 4} ${eyeY} L ${eyeR + 4} ${eyeY}`} stroke={strokeColor} strokeWidth={3} strokeLinecap="round" />
      </>
    ) : expression === "happy" ? (
      <>
        <path d={`M ${eyeL - 5} ${eyeY + 2} Q ${eyeL} ${eyeY - 6} ${eyeL + 5} ${eyeY + 2}`} fill="none" stroke={strokeColor} strokeWidth={3.2} strokeLinecap="round" />
        <path d={`M ${eyeR - 5} ${eyeY + 2} Q ${eyeR} ${eyeY - 6} ${eyeR + 5} ${eyeY + 2}`} fill="none" stroke={strokeColor} strokeWidth={3.2} strokeLinecap="round" />
      </>
    ) : expression === "stressed" ? (
      <>
        <path d={`M ${eyeL - 4} ${eyeY - 4} L ${eyeL + 4} ${eyeY + 4} M ${eyeL + 4} ${eyeY - 4} L ${eyeL - 4} ${eyeY + 4}`} stroke={strokeColor} strokeWidth={2.8} strokeLinecap="round" />
        <path d={`M ${eyeR - 4} ${eyeY - 4} L ${eyeR + 4} ${eyeY + 4} M ${eyeR + 4} ${eyeY - 4} L ${eyeR - 4} ${eyeY + 4}`} stroke={strokeColor} strokeWidth={2.8} strokeLinecap="round" />
      </>
    ) : (
      <>
        <circle cx={eyeL} cy={eyeY} r={expression === "surprised" ? 4.2 : 3.2} fill={strokeColor} />
        <circle cx={eyeR} cy={eyeY} r={expression === "surprised" ? 4.2 : 3.2} fill={strokeColor} />
        {expression === "think" && (
          <path d={`M ${eyeR - 6} ${eyeY - 8} Q ${eyeR} ${eyeY - 12} ${eyeR + 6} ${eyeY - 8}`} fill="none" stroke={strokeColor} strokeWidth={2.6} strokeLinecap="round" />
        )}
      </>
    );

    const mouthNode =
      mouthH >= 2.2 ? (
        <ellipse cx={headCx} cy={mouthY} rx={7} ry={Math.max(2.5, mouthH * 0.65)} fill={strokeColor} />
      ) : expression === "happy" ? (
        <path d={`M ${headCx - 10} ${mouthY - 2} Q ${headCx} ${mouthY + 9} ${headCx + 10} ${mouthY - 2}`} fill="none" stroke={strokeColor} strokeWidth={3.2} strokeLinecap="round" />
      ) : expression === "surprised" ? (
        <circle cx={headCx} cy={mouthY + 1} r={5.2} fill="none" stroke={strokeColor} strokeWidth={3} />
      ) : expression === "stressed" ? (
        <path
          d={`M ${headCx - 10} ${mouthY + 2} Q ${headCx - 5} ${mouthY - 4} ${headCx} ${mouthY + 2} Q ${headCx + 5} ${mouthY + 7} ${headCx + 10} ${mouthY + 2}`}
          fill="none"
          stroke={strokeColor}
          strokeWidth={3}
          strokeLinecap="round"
        />
      ) : (
        <path d={`M ${headCx - 8} ${mouthY} Q ${headCx} ${mouthY + 4} ${headCx + 8} ${mouthY}`} fill="none" stroke={strokeColor} strokeWidth={3} strokeLinecap="round" />
      );

    return (
      <g opacity={interpolate(drawProgress, [0.45, 0.72], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })}>
        {eyesNode}
        {mouthNode}
      </g>
    );
  };

  // 可选角色标识配饰（固定频道 IP 形象）
  const renderAccessory = () => {
    const accOpacity = interpolate(drawProgress, [0.55, 0.85], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    if (accessory === "red_beanie") {
      return (
        <g opacity={accOpacity}>
          <path
            d={`M ${headCx - 31} ${headCy - 12} C ${headCx - 28} ${headCy - 46}, ${headCx + 28} ${headCy - 46}, ${headCx + 31} ${headCy - 12} Z`}
            fill="#EF4444"
            stroke={strokeColor}
            strokeWidth={3.4}
            strokeLinejoin="round"
          />
          <rect
            x={headCx - 33}
            y={headCy - 18}
            width={66}
            height={11}
            rx={5}
            fill="#DC2626"
            stroke={strokeColor}
            strokeWidth={3}
          />
        </g>
      );
    }
    if (accessory === "glasses") {
      const ey = headCy - 4;
      return (
        <g opacity={accOpacity} fill="none" stroke={accentColor} strokeWidth={3.2}>
          <circle cx={headCx - 12} cy={ey} r={9} />
          <circle cx={headCx + 12} cy={ey} r={9} />
          <line x1={headCx - 3} y1={ey} x2={headCx + 3} y2={ey} />
        </g>
      );
    }
    if (accessory === "tie") {
      return (
        <polygon
          opacity={accOpacity}
          points={`${headCx},${neckY + 4} ${headCx - 7},${neckY + 34} ${headCx},${neckY + 46} ${headCx + 7},${neckY + 34}`}
          fill={accentColor}
          stroke={strokeColor}
          strokeWidth={2.5}
          strokeLinejoin="round"
        />
      );
    }
    if (accessory === "crown") {
      return (
        <path
          opacity={accOpacity}
          d={`M ${headCx - 20} ${headCy - 30} L ${headCx - 24} ${headCy - 50} L ${headCx - 8} ${headCy - 39} L ${headCx} ${headCy - 54} L ${headCx + 8} ${headCy - 39} L ${headCx + 24} ${headCy - 50} L ${headCx + 20} ${headCy - 30} Z`}
          fill="#FACC15"
          stroke={strokeColor}
          strokeWidth={2.8}
          strokeLinejoin="round"
        />
      );
    }
    if (accessory === "cape") {
      const flutter = Math.sin(t * 9) * 8;
      return (
        <path
          opacity={accOpacity * 0.9}
          d={`M ${headCx - 4} ${neckY + 4} Q ${headCx - 54} ${neckY + 40} ${headCx - 64 + flutter} ${hipY + 14} L ${hipX - 10} ${hipY - 4} Z`}
          fill={accentColor}
          stroke={strokeColor}
          strokeWidth={3}
          strokeLinejoin="round"
        />
      );
    }
    return null;
  };

  // 姿态专属小道具（灵感灯泡 / 问号 / 抓狂旋涡 / 办公桌电脑 / 礼花线）
  const renderPoseProps = () => {
    const propOpacity = interpolate(drawProgress, [0.68, 0.95], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    if (pose === "eureka") {
      const pulse = 1 + Math.sin(t * 8) * 0.08;
      return (
        <g opacity={propOpacity} transform={`translate(${headCx + 46}, ${headCy - 44}) scale(${pulse.toFixed(3)})`}>
          <circle cx={0} cy={0} r={16} fill="#FEF08A" stroke={accentColor} strokeWidth={3.2} />
          <line x1={-6} y1={18} x2={6} y2={18} stroke={strokeColor} strokeWidth={3} strokeLinecap="round" />
          <line x1={0} y1={-25} x2={0} y2={-32} stroke={accentColor} strokeWidth={3} strokeLinecap="round" />
          <line x1={21} y1={-12} x2={27} y2={-16} stroke={accentColor} strokeWidth={3} strokeLinecap="round" />
          <line x1={-21} y1={-12} x2={-27} y2={-16} stroke={accentColor} strokeWidth={3} strokeLinecap="round" />
        </g>
      );
    }
    if (pose === "think") {
      const bob = Math.sin(t * 4.5) * 4;
      return (
        <text
          x={headCx + 46}
          y={headCy - 24 + bob}
          fill={accentColor}
          fontSize={38}
          fontWeight={900}
          fontFamily={FONT_HAND}
          opacity={propOpacity}
        >
          ?
        </text>
      );
    }
    if (pose === "stressed") {
      return (
        <g opacity={propOpacity} stroke={accentColor} strokeWidth={3.2} fill="none" strokeLinecap="round">
          <path d={`M ${headCx - 34} ${headCy - 42} q 10 -12 20 0 t 20 0 t 20 0`} />
          <path d={`M ${headCx - 26} ${headCy - 52} q 10 -10 18 0 t 18 0`} />
        </g>
      );
    }
    if (pose === "desk") {
      return (
        <g opacity={propOpacity} stroke={strokeColor} strokeWidth={3.5} fill="none" strokeLinecap="round" strokeLinejoin="round">
          <line x1={142} y1={174} x2={244} y2={174} />
          <line x1={228} y1={174} x2={228} y2={266} />
          <path d="M 164 172 L 194 172 L 204 134 L 176 134 Z" fill={`${accentColor}26`} />
        </g>
      );
    }
    if (pose === "celebrate") {
      return (
        <g opacity={propOpacity} stroke={accentColor} strokeWidth={3.2} strokeLinecap="round">
          <line x1={48} y1={42} x2={34} y2={28} />
          <line x1={212} y1={42} x2={226} y2={28} />
          <line x1={130} y1={16} x2={130} y2={4} />
          <circle cx={42} cy={72} r={4} fill={accentColor} />
          <circle cx={218} cy={72} r={4} fill={accentColor} />
        </g>
      );
    }
    return null;
  };

  const flipTransform = flipX ? `translate(260, 0) scale(-1, 1)` : undefined;

  return (
    <svg
      width={size}
      height={Math.round(size * 1.12)}
      viewBox="0 0 260 292"
      style={{
        overflow: "visible",
        filter: glow ? `drop-shadow(0 0 10px ${strokeColor}88)` : undefined,
      }}
    >
      <g transform={`${flipTransform || ""} translate(${boilX.toFixed(2)}, ${boilY.toFixed(2)})`}>
        {/* 地面柔和手绘投影 */}
        <ellipse
          cx={130}
          cy={278}
          rx={44}
          ry={7}
          fill={strokeColor}
          opacity={0.12 * drawProgress}
        />

        {/* 若有披风先画在底层 */}
        {accessory === "cape" && renderAccessory()}

        {/* 躯干 */}
        <path
          d={`M ${headCx} ${neckY} Q ${(headCx + hipX) / 2} ${(neckY + hipY) / 2} ${hipX} ${hipY}`}
          fill="none"
          stroke={strokeColor}
          strokeWidth={6}
          strokeLinecap="round"
          {...strokeDash(120, 0.16, 0.42)}
        />

        {/* 左右手臂（带自然肘部弯曲） */}
        <path
          d={`M ${headCx} ${neckY + 12} Q ${lElbow[0]} ${lElbow[1]} ${lHand[0]} ${lHand[1]}`}
          fill="none"
          stroke={strokeColor}
          strokeWidth={5.6}
          strokeLinecap="round"
          {...strokeDash(130, 0.34, 0.64)}
        />
        <path
          d={`M ${headCx} ${neckY + 12} Q ${rElbow[0]} ${rElbow[1]} ${rHand[0]} ${rHand[1]}`}
          fill="none"
          stroke={strokeColor}
          strokeWidth={5.6}
          strokeLinecap="round"
          {...strokeDash(130, 0.38, 0.68)}
        />

        {/* 左右腿部 */}
        <path
          d={`M ${hipX} ${hipY} Q ${lKnee[0]} ${lKnee[1]} ${lFoot[0]} ${lFoot[1]}`}
          fill="none"
          stroke={strokeColor}
          strokeWidth={5.8}
          strokeLinecap="round"
          {...strokeDash(140, 0.50, 0.82)}
        />
        <path
          d={`M ${hipX} ${hipY} Q ${rKnee[0]} ${rKnee[1]} ${rFoot[0]} ${rFoot[1]}`}
          fill="none"
          stroke={strokeColor}
          strokeWidth={5.8}
          strokeLinecap="round"
          {...strokeDash(140, 0.56, 0.88)}
        />

        {/* 头部圆圈 */}
        <circle
          cx={headCx}
          cy={headCy}
          r={33}
          fill={fillColor}
          stroke={strokeColor}
          strokeWidth={6}
          strokeLinecap="round"
          {...strokeDash(220, 0.0, 0.28)}
        />

        {renderFace()}
        {accessory !== "cape" && renderAccessory()}
        {renderPoseProps()}
      </g>
    </svg>
  );
};

/**
 * 跟随一笔画进度的轻量马克笔光标（绘制中出现，完成后平滑淡出）。
 */
const MarkerPenCursor: React.FC<{ x: number; y: number; color: string; opacity: number }> = ({
  x,
  y,
  color,
  opacity,
}) => {
  if (opacity <= 0.02) {
    return null;
  }
  return (
    <g transform={`translate(${x.toFixed(1)}, ${y.toFixed(1)}) rotate(-32)`} opacity={opacity}>
      <path d="M 0 0 L 14 -6 L 48 -6 L 48 6 L 14 6 Z" fill="#1E293B" stroke="#0F172A" strokeWidth={1.8} />
      <polygon points="0,0 13,-5 13,5" fill={color} />
      <rect x={44} y={-6} width={10} height={12} rx={2} fill={color} />
    </g>
  );
};

interface StickmanSceneProps {
  slide: VideoSlide;
  accent: string;
  theme: VideoThemePalette;
  durationFrames: number;
  leadInFrames: number;
  headerNode: React.ReactNode;
  footerNode: React.ReactNode;
}

/**
 * 方案 B-P1：火柴人与白板一笔画声明式分镜（stickman_sketch）。
 *
 * 融合三大爆款风格：
 * - whiteboard   : 纯净纸白画布 + 逐笔描边路径生长 + 马克笔光标（吸收 B9 Live Sketch）
 * - minimal_dark : 经典黑底白线极简火柴人 + 高饱和重点色（吸收 A1/B1 Dark）
 * - retro_crt    : 复古 CRT 电视荧光屏 + 细密扫描线与暗角（吸收 B3 Retro TV）
 */
export const StickmanScene: React.FC<StickmanSceneProps> = ({
  slide,
  accent,
  theme,
  durationFrames,
  leadInFrames,
  headerNode,
  footerNode,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isLandscape = width > height;

  // 解析视觉风格：优先显式 sketchStyle，其次按主题名自动推断
  const sketchStyle: StickmanSketchStyle =
    slide.sketchStyle ||
    (theme.bgColor.toLowerCase() === "#071318"
      ? "retro_crt"
      : theme.isDark
        ? "minimal_dark"
        : "whiteboard");

  const isCrt = sketchStyle === "retro_crt";
  const isDarkCanvas = sketchStyle === "minimal_dark" || isCrt;
  const inkColor = isCrt ? "#E0F7FA" : isDarkCanvas ? "#F8FAFC" : "#18181B";
  const headFill = isCrt ? "#0A1E26" : isDarkCanvas ? "#0D1117" : "#FEFEFC";
  const cardBg = isCrt
    ? "rgba(8, 30, 38, 0.78)"
    : isDarkCanvas
      ? "rgba(24, 30, 42, 0.84)"
      : "rgba(255, 255, 255, 0.92)";
  const subTextColor = isCrt ? "#99E2EA" : isDarkCanvas ? "#CBD5E1" : "#475569";
  const canvasBg = isCrt ? "#071318" : isDarkCanvas ? "#0D1117" : "#FEFEFC";

  // 计算当前口播节拍（支持 beats 多轮联动：自动切换火柴人姿态/表情/当前高亮步骤）
  const audioFrame = Math.max(0, frame - leadInFrames);
  const audioSec = audioFrame / fps;
  const beats = slide.beats && slide.beats.length > 0 ? slide.beats : [];
  let activeBeatIdx = -1;
  if (beats.length > 0) {
    activeBeatIdx = beats.findIndex((b) => audioSec >= (b.startSec ?? 0) && audioSec <= (b.endSec ?? 999) + 0.15);
    if (activeBeatIdx === -1) {
      activeBeatIdx = audioSec < (beats[0].startSec ?? 0) ? 0 : beats.length - 1;
    }
  }
  const activeBeat = activeBeatIdx >= 0 ? beats[activeBeatIdx] : undefined;

  // 提取当前帧音频包络（0~1），驱动火柴人说话口型
  const env = slide.audioEnvelope;
  const mouthOpen =
    env && env.length > 0 && frame >= leadInFrames
      ? env[Math.min(env.length - 1, Math.max(0, Math.floor(audioFrame)))] ?? 0
      : 0;

  const pose: StickmanPose =
    (activeBeat?.pose as StickmanPose | undefined) || slide.stickmanPose || "point_up";
  const expression: StickmanExpression =
    (activeBeat?.expression as StickmanExpression | undefined) || slide.stickmanExpression || "happy";
  const accessory: StickmanAccessory = slide.stickmanAccessory || "none";
  const layout = slide.sketchLayout || "split";

  // 角色开场 0.65s 一笔画描边完成
  const charDrawProgress = interpolate(frame, [2, Math.round(fps * 0.65)], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  // 组装白板图解步骤列表（优先 sketchSteps，若只写了 bullets/points 自动兼容）
  const rawSteps: StickmanSketchStep[] =
    slide.sketchSteps && slide.sketchSteps.length > 0
      ? slide.sketchSteps
      : (slide.bullets || slide.points || []).map((text) => ({ label: text }));

  // 自动确定当前正在强调的步骤索引
  const stepCount = Math.max(1, rawSteps.length);
  const usableFrames = Math.max(fps, durationFrames - Math.round(fps * 0.6));
  const stepWindow = usableFrames / stepCount;
  const autoActiveStep = Math.min(stepCount - 1, Math.floor(Math.max(0, frame - 8) / Math.max(1, stepWindow)));
  const activeStepIdx =
    activeBeat?.boardHighlight !== undefined ? activeBeat.boardHighlight : autoActiveStep;

  // 渲染单个一笔画白板步骤卡片（SVG 描边外框 + 笔尖跟随 + 重点下划线）
  const renderSketchStepCard = (step: StickmanSketchStep, idx: number, cardW: number, cardH: number) => {
    const startF =
      step.atRatio !== undefined
        ? Math.round(step.atRatio * usableFrames)
        : Math.round(8 + idx * stepWindow * 0.72);
    const drawDur = Math.round(fps * 0.55);
    const strokeP = interpolate(frame, [startF, startF + drawDur], [0, 1], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    });
    const textPop = spring({
      frame: Math.max(0, frame - (startF + Math.round(drawDur * 0.35))),
      fps,
      config: { damping: 16, stiffness: 180 },
    });

    const isFocused = idx === activeStepIdx;
    const stepColor = step.color || (step.highlight ? accent : inkColor);
    const perimeter = (cardW + cardH) * 2;
    const dashOffset = perimeter * (1 - strokeP);

    // 近似计算笔尖沿矩形外框滑动的位置
    const penDist = perimeter * strokeP;
    let penX = 16;
    let penY = 6;
    if (penDist <= cardW) {
      penX = penDist;
      penY = 4;
    } else if (penDist <= cardW + cardH) {
      penX = cardW - 4;
      penY = penDist - cardW;
    } else if (penDist <= cardW * 2 + cardH) {
      penX = cardW - (penDist - cardW - cardH);
      penY = cardH - 4;
    } else {
      penX = 4;
      penY = cardH - (penDist - cardW * 2 - cardH);
    }
    const showPen = strokeP > 0.04 && strokeP < 0.96;

    return (
      <div
        key={idx}
        style={{
          position: "relative",
          width: cardW,
          minHeight: cardH,
          borderRadius: 20,
          background: isFocused ? cardBg : `${cardBg}`,
          opacity: strokeP > 0.01 ? 1 : 0,
          transform: `scale(${isFocused ? 1.015 : 0.99})`,
          boxShadow: isFocused && !isDarkCanvas ? `0 10px 24px ${accent}1F` : "none",
        }}
      >
        {/* 一笔画手绘矩形外框 + 笔尖 */}
        <svg
          width={cardW}
          height={cardH}
          viewBox={`0 0 ${cardW} ${cardH}`}
          style={{ position: "absolute", inset: 0, overflow: "visible", pointerEvents: "none" }}
        >
          <rect
            x={3}
            y={3}
            width={cardW - 6}
            height={cardH - 6}
            rx={18}
            fill="none"
            stroke={isFocused || step.highlight ? accent : inkColor}
            strokeWidth={isFocused || step.highlight ? 4.2 : 3}
            strokeLinecap="round"
            strokeDasharray={perimeter}
            strokeDashoffset={dashOffset}
          />
          {showPen && (
            <MarkerPenCursor x={penX} y={penY} color={accent} opacity={interpolate(strokeP, [0.82, 0.96], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })} />
          )}
        </svg>

        <div
          style={{
            position: "relative",
            zIndex: 1,
            padding: "16px 22px",
            display: "flex",
            alignItems: "center",
            gap: 16,
            opacity: textPop,
            transform: `translateY(${interpolate(textPop, [0, 1], [10, 0]).toFixed(1)}px)`,
          }}
        >
          <div
            style={{
              width: 48,
              height: 48,
              borderRadius: 14,
              border: `2.8px solid ${stepColor}`,
              background: isFocused ? `${accent}22` : "transparent",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              color: isFocused ? accent : inkColor,
              fontSize: 22,
              fontWeight: 900,
              fontFamily: FONT_HAND,
              flexShrink: 0,
            }}
          >
            {step.icon ? <MgIcon name={step.icon} size={26} color={isFocused ? accent : inkColor} /> : String(idx + 1)}
          </div>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div
              style={{
                fontSize: isLandscape ? 26 : 28,
                fontWeight: 900,
                color: inkColor,
                fontFamily: FONT_HAND,
                lineHeight: 1.28,
                textDecoration: isFocused ? "underline" : "none",
                textDecorationColor: `${accent}AA`,
                textDecorationThickness: "3px",
                textUnderlineOffset: "5px",
              }}
            >
              {step.label}
            </div>
            {step.detail && (
              <div style={{ fontSize: 20, fontWeight: 600, color: subTextColor, marginTop: 4, lineHeight: 1.38 }}>
                {step.detail}
              </div>
            )}
          </div>
        </div>
      </div>
    );
  };

  // 渲染左右对比手绘白板（compare 版式）
  const renderCompareBoard = () => {
    const halfW = isLandscape ? 430 : 450;
    const leftSide = slide.left;
    const rightSide = slide.right;
    const lineDraw = interpolate(frame, [6, Math.round(fps * 0.65)], [0, 1], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    });

    const renderCol = (side: typeof leftSide, isRight: boolean) => {
      if (!side) {
        return null;
      }
      const colColor = side.color || (isRight ? "#16A34A" : "#DC2626");
      return (
        <div
          style={{
            flex: 1,
            width: halfW,
            borderRadius: 20,
            border: `3.2px solid ${colColor}`,
            background: cardBg,
            padding: "20px 22px",
          }}
        >
          <div
            style={{
              fontSize: 28,
              fontWeight: 900,
              color: colColor,
              fontFamily: FONT_HAND,
              marginBottom: 12,
              display: "flex",
              alignItems: "center",
              gap: 10,
            }}
          >
            <span>{isRight ? "✓" : "✗"}</span>
            <span>{side.title}</span>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {side.points.map((pt, pIdx) => {
              const ptPop = spring({
                frame: Math.max(0, frame - (14 + pIdx * 10 + (isRight ? 12 : 0))),
                fps,
                config: { damping: 16, stiffness: 160 },
              });
              return (
                <div
                  key={pIdx}
                  style={{
                    fontSize: 22,
                    fontWeight: 700,
                    color: inkColor,
                    lineHeight: 1.4,
                    opacity: ptPop,
                    transform: `translateX(${interpolate(ptPop, [0, 1], [isRight ? 14 : -14, 0]).toFixed(1)}px)`,
                  }}
                >
                  • {pt}
                </div>
              );
            })}
          </div>
        </div>
      );
    };

    return (
      <div style={{ display: "flex", gap: 20, alignItems: "stretch", width: "100%", opacity: lineDraw }}>
        {renderCol(leftSide, false)}
        {renderCol(rightSide, true)}
      </div>
    );
  };

  // 标题手绘下划线长度动画
  const titleUnderlinePct = interpolate(frame, [4, 24], [0, 100], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  // 舞台气泡文案（支持当前 beat 台词或 slide.callout）
  const bubbleText = activeBeat?.text || slide.callout || "";

  const stageBody = () => {
    // 1. stage 版式：火柴人居中大特写 + 顶部手绘对话气泡 + 可选关键词胶囊
    if (layout === "stage") {
      return (
        <div
          style={{
            flex: 1,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            gap: 20,
          }}
        >
          {bubbleText && (
            <div
              style={{
                maxWidth: isLandscape ? 920 : 820,
                padding: "18px 28px",
                borderRadius: 24,
                border: `3.4px solid ${inkColor}`,
                background: cardBg,
                color: inkColor,
                fontFamily: FONT_HAND,
                fontSize: 32,
                fontWeight: 800,
                textAlign: "center",
                lineHeight: 1.4,
                boxShadow: isDarkCanvas ? "none" : `5px 5px 0px ${inkColor}22`,
              }}
            >
              “{bubbleText}”
            </div>
          )}

          <StickmanFigure
            pose={pose}
            expression={expression}
            accessory={accessory}
            strokeColor={inkColor}
            fillColor={headFill}
            accentColor={accent}
            mouthOpen={mouthOpen}
            drawProgress={charDrawProgress}
            frame={frame}
            fps={fps}
            size={isLandscape ? 320 : 370}
            glow={isCrt}
          />

          {rawSteps.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "center", gap: 12, maxWidth: 920 }}>
              {rawSteps.slice(0, 4).map((st, i) => (
                <div
                  key={i}
                  style={{
                    padding: "10px 20px",
                    borderRadius: 999,
                    border: `2.6px solid ${i === activeStepIdx ? accent : inkColor}`,
                    background: i === activeStepIdx ? `${accent}22` : cardBg,
                    color: i === activeStepIdx ? accent : inkColor,
                    fontSize: 22,
                    fontWeight: 800,
                    fontFamily: FONT_HAND,
                  }}
                >
                  {st.label}
                </div>
              ))}
            </div>
          )}
        </div>
      );
    }

    // 2. compare 版式：手绘左右对比白板 + 底部火柴人互动解说
    if (layout === "compare" && (slide.left || slide.right)) {
      return (
        <div
          style={{
            flex: 1,
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 16,
            paddingTop: 10,
          }}
        >
          {renderCompareBoard()}
          <div style={{ display: "flex", alignItems: "center", gap: 22 }}>
            <StickmanFigure
              pose={pose}
              expression={expression}
              accessory={accessory}
              strokeColor={inkColor}
              fillColor={headFill}
              accentColor={accent}
              mouthOpen={mouthOpen}
              drawProgress={charDrawProgress}
              frame={frame}
              fps={fps}
              size={isLandscape ? 210 : 240}
              glow={isCrt}
            />
            {bubbleText && (
              <div
                style={{
                  maxWidth: 520,
                  padding: "16px 22px",
                  borderRadius: 20,
                  border: `3px solid ${inkColor}`,
                  background: cardBg,
                  color: inkColor,
                  fontFamily: FONT_HAND,
                  fontSize: 25,
                  fontWeight: 800,
                  lineHeight: 1.42,
                }}
              >
                {bubbleText}
              </div>
            )}
          </div>
        </div>
      );
    }

    // 3. 默认 split 版式：横屏左图解右人物，竖屏上图解下人物，留白充足清晰可读
    const cardW = isLandscape ? 980 : 940;
    const cardH = rawSteps.length >= 4 ? 104 : 122;

    return (
      <div
        style={{
          flex: 1,
          display: "flex",
          flexDirection: isLandscape ? "row" : "column",
          alignItems: "center",
          justifyContent: "space-between",
          gap: isLandscape ? 42 : 16,
          paddingTop: 8,
        }}
      >
        <div
          style={{
            flex: 1,
            display: "flex",
            flexDirection: "column",
            justifyContent: "center",
            gap: 16,
            width: isLandscape ? "auto" : "100%",
            alignItems: "center",
          }}
        >
          {rawSteps.slice(0, 4).map((step, idx) => renderSketchStepCard(step, idx, cardW, cardH))}
        </div>

        <div
          style={{
            display: "flex",
            flexDirection: isLandscape ? "column" : "row",
            alignItems: "center",
            justifyContent: "center",
            gap: 20,
            paddingBottom: isLandscape ? 0 : 4,
          }}
        >
          <StickmanFigure
            pose={pose}
            expression={expression}
            accessory={accessory}
            strokeColor={inkColor}
            fillColor={headFill}
            accentColor={accent}
            mouthOpen={mouthOpen}
            drawProgress={charDrawProgress}
            frame={frame}
            fps={fps}
            size={isLandscape ? 290 : 235}
            glow={isCrt}
          />
          {bubbleText && (
            <div
              style={{
                maxWidth: isLandscape ? 380 : 560,
                padding: "14px 20px",
                borderRadius: 18,
                border: `3px solid ${accent}`,
                background: cardBg,
                color: inkColor,
                fontFamily: FONT_HAND,
                fontSize: 24,
                fontWeight: 800,
                lineHeight: 1.4,
              }}
            >
              {bubbleText}
            </div>
          )}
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
        backgroundColor: canvasBg,
        // 细腻白板点阵或暗黑微格底纹
        backgroundImage: isCrt
          ? "radial-gradient(circle at 50% 40%, rgba(34,211,238,0.12) 0%, rgba(2,10,14,0.92) 85%)"
          : isDarkCanvas
            ? "radial-gradient(rgba(255,255,255,0.06) 1.2px, transparent 1.2px)"
            : "radial-gradient(rgba(15,23,42,0.07) 1.2px, transparent 1.2px)",
        backgroundSize: isCrt ? "100% 100%" : "28px 28px",
        padding: isLandscape ? "40px 64px 34px" : "50px 52px 40px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        overflow: "hidden",
      }}
    >
      {/* 复古 CRT 专属扫描线 + 暗角边框 + REC 标识 */}
      {isCrt && (
        <>
          <div
            style={{
              position: "absolute",
              inset: 0,
              backgroundImage:
                "repeating-linear-gradient(0deg, rgba(0,0,0,0.22) 0px, rgba(0,0,0,0.22) 2px, transparent 2px, transparent 5px)",
              pointerEvents: "none",
              zIndex: 20,
            }}
          />
          <div
            style={{
              position: "absolute",
              inset: 16,
              borderRadius: 34,
              border: "4px solid rgba(56, 189, 248, 0.32)",
              boxShadow: "inset 0 0 80px rgba(0, 0, 0, 0.72)",
              pointerEvents: "none",
              zIndex: 21,
            }}
          />
          <div
            style={{
              position: "absolute",
              top: 32,
              right: 48,
              zIndex: 22,
              fontFamily: "monospace",
              fontSize: 20,
              fontWeight: 800,
              color: "#38BDF8",
              letterSpacing: 2,
              opacity: Math.floor(frame / 18) % 2 === 0 ? 0.92 : 0.45,
            }}
          >
            CH-03 ● REC
          </div>
        </>
      )}

      {/* 顶部栏（cleanStage 时隐藏默认进度条，保持极简纯白板沉浸感） */}
      {!slide.cleanStage && <div style={{ position: "relative", zIndex: 5 }}>{headerNode}</div>}

      {/* 手绘标题区 */}
      <div style={{ position: "relative", zIndex: 5, marginBottom: 8 }}>
        <div
          style={{
            fontSize: isLandscape ? 52 : 58,
            fontWeight: 900,
            color: inkColor,
            fontFamily: FONT_HAND,
            lineHeight: 1.18,
            whiteSpace: "pre-line",
            textShadow: isCrt ? "0 0 14px rgba(56,189,248,0.45)" : "none",
          }}
        >
          {slide.title}
        </div>
        <div
          style={{
            marginTop: 8,
            width: `${Math.min(100, titleUnderlinePct * 0.48).toFixed(1)}%`,
            height: 6,
            borderRadius: 999,
            background: accent,
          }}
        />
        {slide.subtitle && (
          <div
            style={{
              marginTop: 10,
              fontSize: isLandscape ? 23 : 26,
              fontWeight: 600,
              color: subTextColor,
              lineHeight: 1.4,
            }}
          >
            {slide.subtitle}
          </div>
        )}
      </div>

      {/* 主体白板与火柴人舞台 */}
      <div style={{ position: "relative", zIndex: 5, flex: 1, display: "flex", flexDirection: "column" }}>
        {stageBody()}
      </div>

      {/* 底部动态字幕与页脚 */}
      <div style={{ position: "relative", zIndex: 5 }}>{footerNode}</div>
    </div>
  );
};
