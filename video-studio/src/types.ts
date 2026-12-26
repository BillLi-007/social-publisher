/**
 * Remotion 竖屏动画视频公共类型、主题调色板与常量定义。
 *
 * 兼容 3 大类分镜：
 * 1. 基础类 PPT 数据分镜：cover / bullets / bars / outro
 * 2. 方案 1 动态插画绘本分镜：illustration（支持 split / poster / card 版式 + 6 种运镜）
 * 3. 方案 2 扁平矢量 MG 科普动画分镜：mg_flow / mg_compare / mg_chat / mg_rings
 */

export type VideoThemeName =
  | "editorial_light"
  | "warm_paper"
  | "mint_tech"
  | "storybook_dark"
  | "cyber_tech";

export type SlideKind =
  | "cover"
  | "bullets"
  | "bars"
  | "outro"
  | "illustration"
  | "mg_flow"
  | "mg_compare"
  | "mg_chat"
  | "mg_rings";

export type IllustrationLayout = "split" | "poster" | "full" | "card";

export type KenBurnsMotion =
  | "zoom_in"
  | "zoom_out"
  | "pan_left"
  | "pan_right"
  | "ken_burns"
  | "float"
  | "none";

export type SceneTransition = "fade" | "slide_up" | "zoom";

export type MgIconName =
  | "brain"
  | "robot"
  | "code"
  | "spark"
  | "bolt"
  | "chart"
  | "cloud"
  | "shield"
  | "book"
  | "rocket"
  | "layers"
  | "search"
  | "check"
  | "cross"
  | "warning"
  | "target"
  | "gear"
  | "user"
  | "message";

export interface BarMetric {
  name: string;
  valueLabel: string;
  percent: number;
  color?: string;
}

export interface MgFlowStep {
  title: string;
  desc?: string;
  badge?: string;
  icon?: MgIconName;
  color?: string;
}

export interface MgCompareSide {
  title: string;
  subtitle?: string;
  icon?: MgIconName;
  color?: string;
  positive?: boolean;
  points: string[];
}

export interface MgChatMessage {
  role: "left" | "right";
  sender: string;
  text: string;
  icon?: MgIconName;
  color?: string;
}

export interface MgRingItem {
  label: string;
  percent: number;
  valueLabel?: string;
  sub?: string;
  color?: string;
  icon?: MgIconName;
}

export interface VideoSlide {
  kind?: SlideKind;
  tag?: string;
  title: string;
  subtitle?: string;
  accent?: string;
  footer?: string;

  // --- 基础数据分镜字段 ---
  metricNumber?: number;
  metricSuffix?: string;
  metricLabel?: string;
  bullets?: string[];
  bars?: BarMetric[];

  // --- 方案 1：插画绘本分镜字段 ---
  /** 原始 spec.json 中的本地路径或 URL（由 Python 预处理解析为 imageSrc / imageUrl） */
  image?: string;
  /** Remotion staticFile() 相对路径（预处理自动填充） */
  imageSrc?: string;
  /** 外部 HTTPS 图片 URL（可选） */
  imageUrl?: string;
  /** 插画排版模式：split(上画下字) | poster/full(全幅毛玻璃) | card(画框装裱) */
  layout?: IllustrationLayout;
  /** 镜头运镜效果：zoom_in | zoom_out | pan_left | pan_right | ken_burns | float | none */
  motion?: KenBurnsMotion;
  /** 插画下方一句核心高亮金句（可选） */
  summary?: string;
  /** 插画要点列表（与 bullets 兼容，便于复用图文 spec 写法） */
  points?: string[];

  // --- 方案 2：扁平矢量 MG 科普动画字段 ---
  /** 封面/收尾/辅助装饰矢量图标 */
  icon?: MgIconName;
  /** mg_flow: 流程图步骤列表（建议 3~4 步） */
  steps?: MgFlowStep[];
  /** mg_compare: 左右对比双栏配置 */
  left?: MgCompareSide;
  right?: MgCompareSide;
  vsLabel?: string;
  /** mg_chat: 气泡对话演绎列表（建议 3~4 条） */
  messages?: MgChatMessage[];
  /** mg_rings: 环形进度仪表盘列表（建议 2~4 项） */
  rings?: MgRingItem[];

  // --- 动效、口播与时长控制 ---
  transition?: SceneTransition;
  narration?: string;
  audioFile?: string;
  audioSrc?: string;
  audioLeadInSec?: number;
  durationSec?: number;
}

export interface AudioResolvedConfig {
  mode: "silent" | "bgm" | "voiceover" | "full";
  bgmSrc?: string;
  bgmVolume?: number;
  bgmDuckVolume?: number;
  voiceVolume?: number;
  showCaptions?: boolean;
}

export type DeckVideoProps = {
  brand?: string;
  theme?: VideoThemeName;
  slides?: VideoSlide[];
  audioResolved?: AudioResolvedConfig;
};

export interface VideoThemePalette {
  isDark: boolean;
  bgColor: string;
  bgImage: string;
  textPrimary: string;
  textSecondary: string;
  textMuted: string;
  surfaceBg: string;
  surfaceBorder: string;
  surfaceShadow: string;
  pillBg: string;
  pillText: string;
  trackBg: string;
  footerBg: string;
  footerText: string;
  captionBg: string;
  captionText: string;
  defaultAccent: string;
}

export const VIDEO_THEMES: Record<VideoThemeName, VideoThemePalette> = {
  editorial_light: {
    isDark: false,
    bgColor: "#F5F7FB",
    bgImage:
      "radial-gradient(circle at 15% 10%, rgba(59,130,246,0.12) 0%, transparent 45%), radial-gradient(circle at 85% 90%, rgba(239,68,68,0.10) 0%, transparent 45%), linear-gradient(rgba(15,23,42,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(15,23,42,0.03) 1px, transparent 1px)",
    textPrimary: "#0F172A",
    textSecondary: "#475569",
    textMuted: "#64748B",
    surfaceBg: "#FFFFFF",
    surfaceBorder: "#E2E8F0",
    surfaceShadow: "0 12px 30px rgba(15,23,42,0.06)",
    pillBg: "#0F172A",
    pillText: "#FFFFFF",
    trackBg: "#E2E8F0",
    footerBg: "#0F172A",
    footerText: "#E2E8F0",
    captionBg: "rgba(15, 23, 42, 0.90)",
    captionText: "#FFFFFF",
    defaultAccent: "#2563EB",
  },
  warm_paper: {
    isDark: false,
    bgColor: "#FAF7F2",
    bgImage:
      "radial-gradient(circle at 18% 12%, rgba(234,88,12,0.11) 0%, transparent 46%), radial-gradient(circle at 84% 88%, rgba(217,119,6,0.09) 0%, transparent 46%), linear-gradient(rgba(120,53,15,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(120,53,15,0.03) 1px, transparent 1px)",
    textPrimary: "#1C1917",
    textSecondary: "#57534E",
    textMuted: "#78716C",
    surfaceBg: "#FFFDF9",
    surfaceBorder: "#E7E5E4",
    surfaceShadow: "0 12px 30px rgba(120,53,15,0.07)",
    pillBg: "#292524",
    pillText: "#FFFBEB",
    trackBg: "#E7E5E4",
    footerBg: "#292524",
    footerText: "#F5F5F4",
    captionBg: "rgba(28, 25, 23, 0.90)",
    captionText: "#FFFBEB",
    defaultAccent: "#EA580C",
  },
  mint_tech: {
    isDark: false,
    bgColor: "#F2FBF8",
    bgImage:
      "radial-gradient(circle at 16% 10%, rgba(16,185,129,0.12) 0%, transparent 46%), radial-gradient(circle at 85% 90%, rgba(14,165,233,0.10) 0%, transparent 46%), linear-gradient(rgba(6,78,59,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(6,78,59,0.03) 1px, transparent 1px)",
    textPrimary: "#064E3B",
    textSecondary: "#334155",
    textMuted: "#64748B",
    surfaceBg: "#FFFFFF",
    surfaceBorder: "#D1FAE5",
    surfaceShadow: "0 12px 30px rgba(6,78,59,0.07)",
    pillBg: "#064E3B",
    pillText: "#ECFDF5",
    trackBg: "#D1FAE5",
    footerBg: "#064E3B",
    footerText: "#D1FAE5",
    captionBg: "rgba(6, 78, 59, 0.92)",
    captionText: "#FFFFFF",
    defaultAccent: "#059669",
  },
  storybook_dark: {
    isDark: true,
    bgColor: "#0B1120",
    bgImage:
      "radial-gradient(circle at 18% 12%, rgba(56,189,248,0.16) 0%, transparent 48%), radial-gradient(circle at 84% 88%, rgba(129,140,248,0.15) 0%, transparent 48%), linear-gradient(rgba(148,163,184,0.05) 1px, transparent 1px), linear-gradient(90deg, rgba(148,163,184,0.05) 1px, transparent 1px)",
    textPrimary: "#F8FAFC",
    textSecondary: "#CBD5E1",
    textMuted: "#94A3B8",
    surfaceBg: "rgba(30, 41, 59, 0.86)",
    surfaceBorder: "rgba(148, 163, 184, 0.24)",
    surfaceShadow: "0 16px 38px rgba(2, 6, 23, 0.45)",
    pillBg: "#38BDF8",
    pillText: "#0B1120",
    trackBg: "rgba(148, 163, 184, 0.22)",
    footerBg: "rgba(15, 23, 42, 0.92)",
    footerText: "#E2E8F0",
    captionBg: "rgba(2, 6, 23, 0.88)",
    captionText: "#F8FAFC",
    defaultAccent: "#38BDF8",
  },
  cyber_tech: {
    isDark: true,
    bgColor: "#060B18",
    bgImage:
      "radial-gradient(circle at 14% 10%, rgba(6,182,212,0.24) 0%, transparent 46%), radial-gradient(circle at 86% 90%, rgba(139,92,246,0.22) 0%, transparent 46%), linear-gradient(rgba(56,189,248,0.08) 1px, transparent 1px), linear-gradient(90deg, rgba(56,189,248,0.08) 1px, transparent 1px)",
    textPrimary: "#F8FAFC",
    textSecondary: "#CBD5E1",
    textMuted: "#94A3B8",
    surfaceBg: "rgba(13, 21, 38, 0.88)",
    surfaceBorder: "rgba(56, 189, 248, 0.34)",
    surfaceShadow: "0 16px 40px rgba(2, 6, 23, 0.62)",
    pillBg: "#0EA5E9",
    pillText: "#04101E",
    trackBg: "rgba(56, 189, 248, 0.20)",
    footerBg: "rgba(10, 17, 34, 0.94)",
    footerText: "#E0F2FE",
    captionBg: "rgba(6, 11, 24, 0.92)",
    captionText: "#F8FAFC",
    defaultAccent: "#38BDF8",
  },
};

export const resolveTheme = (name?: string): VideoThemePalette => {
  if (name && name in VIDEO_THEMES) {
    return VIDEO_THEMES[name as VideoThemeName];
  }
  return VIDEO_THEMES.editorial_light;
};
