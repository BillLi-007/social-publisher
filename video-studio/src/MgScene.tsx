import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { MgIcon } from "./MgIcons";
import { MgIconName, VideoSlide, VideoThemePalette } from "./types";

interface MgSceneBodyProps {
  slide: VideoSlide;
  accent: string;
  theme: VideoThemePalette;
}

const DEFAULT_PALETTE = ["#2563EB", "#4F46E5", "#059669", "#EA580C", "#7C3AED"];

/**
 * MG 组件 1：矢量流程图生长动画（kind: "mg_flow"）
 *
 * 特性：
 * - 步骤卡片依次弹簧弹入，矢量图标带柔和浮动脉冲；
 * - 节点之间采用 SVG 动态描边连接线（strokeDashoffset）+ 流动光点 + 动态箭头。
 */
export const MgFlowScene: React.FC<MgSceneBodyProps> = ({ slide, accent, theme }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const steps = slide.steps || [];

  return (
    <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center" }}>
      {steps.map((step, i) => {
        const nodeColor = step.color || DEFAULT_PALETTE[i % DEFAULT_PALETTE.length] || accent;
        const startFrame = 8 + i * 12;
        const enter = spring({ frame: frame - startFrame, fps, config: { damping: 14, stiffness: 125 } });
        const slideX = interpolate(enter, [0, 1], [i % 2 === 0 ? -42 : 42, 0]);
        const iconPulse = 1 + 0.05 * Math.sin((frame - startFrame) * 0.16);

        // 连接箭头描边生长进度（在当前节点出现后展开）
        const lineProgress = interpolate(frame, [startFrame + 6, startFrame + 18], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
        const dotY = interpolate((frame + i * 11) % 30, [0, 30], [4, 42]);

        return (
          <React.Fragment key={i}>
            <div
              style={{
                opacity: enter,
                transform: `translateX(${slideX}px) scale(${interpolate(enter, [0, 1], [0.95, 1])})`,
                background: theme.surfaceBg,
                border: `2px solid ${theme.surfaceBorder}`,
                borderLeft: `8px solid ${nodeColor}`,
                borderRadius: 24,
                padding: "22px 26px",
                boxShadow: theme.surfaceShadow,
                display: "flex",
                alignItems: "center",
                gap: 20,
              }}
            >
              {/* 矢量图标徽章 */}
              <div
                style={{
                  width: 68,
                  height: 68,
                  borderRadius: 20,
                  background: `linear-gradient(135deg, ${nodeColor}, ${nodeColor}CC)`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  flexShrink: 0,
                  boxShadow: `0 10px 22px ${nodeColor}44`,
                  transform: `scale(${iconPulse.toFixed(4)})`,
                }}
              >
                <MgIcon name={step.icon || "spark"} size={34} color="#FFFFFF" />
              </div>

              <div style={{ flex: 1 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: step.desc ? 6 : 0 }}>
                  <span
                    style={{
                      fontSize: 18,
                      fontWeight: 900,
                      color: nodeColor,
                      background: `${nodeColor}1A`,
                      padding: "4px 12px",
                      borderRadius: 999,
                    }}
                  >
                    {step.badge || `STEP 0${i + 1}`}
                  </span>
                  <span style={{ fontSize: 29, fontWeight: 900, color: theme.textPrimary }}>{step.title}</span>
                </div>
                {step.desc && (
                  <div style={{ fontSize: 23, fontWeight: 600, color: theme.textSecondary, lineHeight: 1.4 }}>
                    {step.desc}
                  </div>
                )}
              </div>
            </div>

            {/* 节点之间的 SVG 动态生长连线 + 流动信号光点 */}
            {i < steps.length - 1 && (
              <div style={{ height: 48, display: "flex", alignItems: "center", justifyContent: "center" }}>
                <svg width="64" height="48" viewBox="0 0 64 48" fill="none">
                  <line
                    x1="32"
                    y1="2"
                    x2="32"
                    y2="38"
                    stroke={nodeColor}
                    strokeWidth="4"
                    strokeDasharray="36"
                    strokeDashoffset={36 * (1 - lineProgress)}
                    strokeLinecap="round"
                  />
                  <polyline
                    points="22,30 32,42 42,30"
                    stroke={nodeColor}
                    strokeWidth="4"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    opacity={lineProgress > 0.7 ? 1 : 0}
                  />
                  {lineProgress >= 0.95 && <circle cx="32" cy={dotY} r="5" fill={nodeColor} opacity={0.85} />}
                </svg>
              </div>
            )}
          </React.Fragment>
        );
      })}
    </div>
  );
};

/**
 * MG 组件 2：双栏 VS 对比动效（kind: "mg_compare"）
 *
 * 特性：
 * - 左右对比卡片从两侧弹簧滑入，中央 VS 徽章旋转缩放弹出；
 * - 要点带勾/叉矢量图标逐条显现，适合「旧方式 vs 新方式」「踩坑 vs 正解」。
 */
export const MgCompareScene: React.FC<MgSceneBodyProps> = ({ slide, accent, theme }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const left = slide.left || { title: "传统做法", positive: false, points: [] };
  const right = slide.right || { title: "升级方案", positive: true, points: [] };
  const leftColor = left.color || "#DC2626";
  const rightColor = right.color || "#059669";

  const leftEnter = spring({ frame: frame - 6, fps, config: { damping: 15, stiffness: 120 } });
  const rightEnter = spring({ frame: frame - 12, fps, config: { damping: 15, stiffness: 120 } });
  const vsEnter = spring({ frame: frame - 16, fps, config: { damping: 11, stiffness: 150 } });

  const renderSide = (
    side: typeof left,
    color: string,
    enter: number,
    fromX: number,
    baseDelay: number,
    isPositive: boolean,
    sidePos: "left" | "right",
  ) => (
    <div
      style={{
        flex: 1,
        opacity: enter,
        transform: `translateX(${interpolate(enter, [0, 1], [fromX, 0])}px)`,
        background: theme.surfaceBg,
        border: `2.5px solid ${color}44`,
        borderTop: `10px solid ${color}`,
        borderRadius: 26,
        padding: sidePos === "left" ? "26px 36px 26px 22px" : "26px 22px 26px 36px",
        boxShadow: theme.surfaceShadow,
        display: "flex",
        flexDirection: "column",
        gap: 18,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
        <div
          style={{
            width: 56,
            height: 56,
            borderRadius: 16,
            background: `${color}1D`,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            flexShrink: 0,
          }}
        >
          <MgIcon name={side.icon || (isPositive ? "check" : "warning")} size={30} color={color} />
        </div>
        <div>
          <div style={{ fontSize: 30, fontWeight: 900, color: theme.textPrimary, lineHeight: 1.2 }}>{side.title}</div>
          {side.subtitle && (
            <div style={{ fontSize: 20, fontWeight: 700, color: color, marginTop: 4 }}>{side.subtitle}</div>
          )}
        </div>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        {side.points.map((pt, idx) => {
          const itemSpring = spring({
            frame: frame - (baseDelay + idx * 8),
            fps,
            config: { damping: 15, stiffness: 135 },
          });
          return (
            <div
              key={idx}
              style={{
                opacity: itemSpring,
                transform: `translateY(${interpolate(itemSpring, [0, 1], [22, 0])}px)`,
                background: theme.isDark ? "rgba(15,23,42,0.55)" : "#F8FAFC",
                borderRadius: 16,
                padding: "16px 16px",
                display: "flex",
                alignItems: "flex-start",
                gap: 12,
              }}
            >
              <div style={{ marginTop: 2, flexShrink: 0 }}>
                <MgIcon name={isPositive ? "check" : "cross"} size={24} color={color} />
              </div>
              <div style={{ fontSize: 23, fontWeight: 700, color: theme.textPrimary, lineHeight: 1.4 }}>{pt}</div>
            </div>
          );
        })}
      </div>
    </div>
  );

  return (
    <div style={{ flex: 1, display: "flex", alignItems: "center", position: "relative" }}>
      <div style={{ width: "100%", display: "flex", gap: 28, alignItems: "stretch" }}>
        {renderSide(left, leftColor, leftEnter, -56, 16, Boolean(left.positive), "left")}
        {renderSide(right, rightColor, rightEnter, 56, 22, right.positive !== false, "right")}
      </div>

      {/* 中央旋转弹出 VS 徽章 */}
      <div
        style={{
          position: "absolute",
          left: "50%",
          top: "50%",
          transform: `translate(-50%, -50%) scale(${vsEnter}) rotate(${interpolate(vsEnter, [0, 1], [-180, 0])}deg)`,
          width: 68,
          height: 68,
          boxSizing: "border-box",
          borderRadius: "50%",
          background: accent,
          border: `5px solid ${theme.bgColor}`,
          color: "#FFFFFF",
          fontSize: 25,
          fontWeight: 900,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          boxShadow: "0 14px 32px rgba(15, 23, 42, 0.28)",
          zIndex: 4,
        }}
      >
        {slide.vsLabel || "VS"}
      </div>
    </div>
  );
};

/**
 * MG 组件 3：气泡对话 / 问答演绎动画（kind: "mg_chat"）
 *
 * 特性：
 * - 左右角色矢量头像 + 聊天气泡依次弹出；
 * - 极适合科普场景提问、误区澄清、AI 对话演示。
 */
export const MgChatScene: React.FC<MgSceneBodyProps> = ({ slide, accent, theme }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const messages = slide.messages || [];

  return (
    <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center", gap: 22 }}>
      {messages.map((msg, idx) => {
        const isRight = msg.role === "right";
        const delay = 8 + idx * 14;
        const enter = spring({ frame: frame - delay, fps, config: { damping: 14, stiffness: 130 } });
        const bubbleColor = msg.color || (isRight ? accent : "#475569");
        const iconName: MgIconName = msg.icon || (isRight ? "robot" : "user");

        return (
          <div
            key={idx}
            style={{
              opacity: enter,
              transform: `translateY(${interpolate(enter, [0, 1], [28, 0])}px) scale(${interpolate(enter, [0, 1], [0.94, 1])})`,
              display: "flex",
              flexDirection: isRight ? "row-reverse" : "row",
              alignItems: "flex-start",
              gap: 16,
            }}
          >
            {/* 矢量角色头像 */}
            <div
              style={{
                width: 64,
                height: 64,
                borderRadius: 20,
                background: bubbleColor,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                flexShrink: 0,
                boxShadow: `0 10px 22px ${bubbleColor}38`,
              }}
            >
              <MgIcon name={iconName} size={32} color="#FFFFFF" />
            </div>

            <div
              style={{
                maxWidth: "78%",
                display: "flex",
                flexDirection: "column",
                alignItems: isRight ? "flex-end" : "flex-start",
                gap: 6,
              }}
            >
              <div style={{ fontSize: 20, fontWeight: 800, color: theme.textMuted, padding: "0 6px" }}>
                {msg.sender}
              </div>
              <div
                style={{
                  background: isRight ? bubbleColor : theme.surfaceBg,
                  color: isRight ? "#FFFFFF" : theme.textPrimary,
                  border: isRight ? "none" : `2px solid ${theme.surfaceBorder}`,
                  borderRadius: isRight ? "24px 6px 24px 24px" : "6px 24px 24px 24px",
                  padding: "20px 24px",
                  fontSize: 26,
                  fontWeight: 700,
                  lineHeight: 1.45,
                  boxShadow: theme.surfaceShadow,
                }}
              >
                {msg.text}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
};

/**
 * MG 组件 4：SVG 环形仪表盘扫弧动效（kind: "mg_rings"）
 *
 * 特性：
 * - 2~4 个环形进度环按弹簧曲线从 0% 平滑扫到目标值；
 * - 中心百分比数字同步滚动递增，直观展示指标占比与提升幅度。
 */
export const MgRingsScene: React.FC<MgSceneBodyProps> = ({ slide, accent, theme }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rings = slide.rings || [];
  const columns = rings.length <= 2 ? 1 : 2;
  const radius = columns === 1 ? 82 : 66;
  const stroke = columns === 1 ? 16 : 14;
  const svgSize = (radius + stroke) * 2;
  const circumference = 2 * Math.PI * radius;

  return (
    <div
      style={{
        flex: 1,
        display: "grid",
        gridTemplateColumns: columns === 1 ? "1fr" : "1fr 1fr",
        gap: 22,
        alignContent: "center",
      }}
    >
      {rings.map((ring, idx) => {
        const color = ring.color || DEFAULT_PALETTE[idx % DEFAULT_PALETTE.length] || accent;
        const delay = 8 + idx * 10;
        const enter = spring({ frame: frame - delay, fps, config: { damping: 16, stiffness: 110 } });
        const sweep = interpolate(frame, [delay, delay + 32], [0, Math.max(0, Math.min(100, ring.percent))], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
        const dashOffset = circumference * (1 - sweep / 100);
        const displayValue = ring.valueLabel && sweep >= ring.percent * 0.96 ? ring.valueLabel : `${Math.round(sweep)}%`;

        return (
          <div
            key={idx}
            style={{
              opacity: enter,
              transform: `scale(${interpolate(enter, [0, 1], [0.9, 1])})`,
              background: theme.surfaceBg,
              border: `2px solid ${theme.surfaceBorder}`,
              borderRadius: 26,
              padding: columns === 1 ? "26px 32px" : "24px 20px",
              boxShadow: theme.surfaceShadow,
              display: "flex",
              flexDirection: columns === 1 ? "row" : "column",
              alignItems: "center",
              justifyContent: columns === 1 ? "flex-start" : "center",
              gap: columns === 1 ? 30 : 14,
              textAlign: columns === 1 ? "left" : "center",
            }}
          >
            <div style={{ position: "relative", width: svgSize, height: svgSize, flexShrink: 0 }}>
              <svg width={svgSize} height={svgSize} style={{ transform: "rotate(-90deg)" }}>
                <circle
                  cx={svgSize / 2}
                  cy={svgSize / 2}
                  r={radius}
                  fill="none"
                  stroke={theme.trackBg}
                  strokeWidth={stroke}
                />
                <circle
                  cx={svgSize / 2}
                  cy={svgSize / 2}
                  r={radius}
                  fill="none"
                  stroke={color}
                  strokeWidth={stroke}
                  strokeDasharray={circumference}
                  strokeDashoffset={dashOffset}
                  strokeLinecap="round"
                />
              </svg>
              <div
                style={{
                  position: "absolute",
                  inset: 0,
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <span style={{ fontSize: columns === 1 ? 42 : 34, fontWeight: 900, color, lineHeight: 1 }}>
                  {displayValue}
                </span>
              </div>
            </div>

            <div>
              <div style={{ display: "inline-flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
                {ring.icon && <MgIcon name={ring.icon} size={24} color={color} />}
                <span style={{ fontSize: columns === 1 ? 32 : 25, fontWeight: 900, color: theme.textPrimary }}>
                  {ring.label}
                </span>
              </div>
              {ring.sub && (
                <div style={{ fontSize: columns === 1 ? 23 : 20, fontWeight: 600, color: theme.textSecondary, lineHeight: 1.4 }}>
                  {ring.sub}
                </div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
};
