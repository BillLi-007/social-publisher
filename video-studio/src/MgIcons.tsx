import React from "react";
import { MgIconName } from "./types";

interface MgIconProps {
  name?: MgIconName;
  size?: number;
  color?: string;
  strokeWidth?: number;
}

/**
 * 离线内置扁平矢量图标库（纯 SVG，无需外部字体/网络请求，100% 适配 Remotion 逐帧渲染）。
 */
export const MgIcon: React.FC<MgIconProps> = ({
  name = "spark",
  size = 32,
  color = "#FFFFFF",
  strokeWidth = 2.2,
}) => {
  const common = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: color,
    strokeWidth,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
  };

  switch (name) {
    case "brain":
      return (
        <svg {...common}>
          <path d="M9.5 4.5a3 3 0 0 0-5.4 1.8A3 3 0 0 0 3 9a3 3 0 0 0 1.2 5.7A3 3 0 0 0 9.5 19.5V4.5z" />
          <path d="M14.5 4.5a3 3 0 0 1 5.4 1.8A3 3 0 0 1 21 9a3 3 0 0 1-1.2 5.7 3 3 0 0 1-5.3 4.8V4.5z" />
          <path d="M9.5 9h-2" />
          <path d="M14.5 9h2" />
          <path d="M9.5 14h-2" />
          <path d="M14.5 14h2" />
        </svg>
      );
    case "robot":
      return (
        <svg {...common}>
          <rect x="4" y="8" width="16" height="11" rx="3" />
          <path d="M12 4v4" />
          <circle cx="12" cy="3" r="1" fill={color} />
          <circle cx="9" cy="13" r="1.2" fill={color} />
          <circle cx="15" cy="13" r="1.2" fill={color} />
          <path d="M9 16.5h6" />
          <path d="M2 12h2" />
          <path d="M20 12h2" />
        </svg>
      );
    case "code":
      return (
        <svg {...common}>
          <polyline points="8 7 3 12 8 17" />
          <polyline points="16 7 21 12 16 17" />
          <line x1="14" y1="5" x2="10" y2="19" />
        </svg>
      );
    case "bolt":
      return (
        <svg {...common}>
          <polygon points="13 2 4 14 11 14 10 22 20 10 13 10 13 2" fill={color} fillOpacity={0.18} />
        </svg>
      );
    case "chart":
      return (
        <svg {...common}>
          <line x1="4" y1="20" x2="20" y2="20" />
          <rect x="6" y="12" width="3" height="8" rx="1" fill={color} fillOpacity={0.22} />
          <rect x="10.5" y="7" width="3" height="13" rx="1" fill={color} fillOpacity={0.22} />
          <rect x="15" y="4" width="3" height="16" rx="1" fill={color} fillOpacity={0.22} />
        </svg>
      );
    case "cloud":
      return (
        <svg {...common}>
          <path d="M6.5 19h11a4 4 0 0 0 .8-7.9A5.5 5.5 0 0 0 7.6 9.3 3.8 3.8 0 0 0 6.5 19z" fill={color} fillOpacity={0.14} />
        </svg>
      );
    case "shield":
      return (
        <svg {...common}>
          <path d="M12 3l7 3v5c0 4.8-3.1 8.9-7 10-3.9-1.1-7-5.2-7-10V6l7-3z" fill={color} fillOpacity={0.16} />
          <polyline points="9 12 11 14 15.5 9.5" />
        </svg>
      );
    case "book":
      return (
        <svg {...common}>
          <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5V5.5z" />
          <path d="M8 7h8" />
          <path d="M8 11h6" />
        </svg>
      );
    case "rocket":
      return (
        <svg {...common}>
          <path d="M14.5 4.5c2.6-.9 5-.8 5-.8s.1 2.4-.8 5c-.9 2.6-3.2 4.9-5.8 5.8l-3.4-3.4c.9-2.6 3.2-4.9 5.8-5.8z" fill={color} fillOpacity={0.18} />
          <path d="M9.5 11.1L6 11.6 4.4 14l3.5 1.1" />
          <path d="M12.9 14.5l-.5 3.5-2.4 1.6-1.1-3.5" />
          <circle cx="15" cy="9" r="1.2" fill={color} />
        </svg>
      );
    case "layers":
      return (
        <svg {...common}>
          <polygon points="12 3 3 8 12 13 21 8 12 3" fill={color} fillOpacity={0.18} />
          <polyline points="3 12.5 12 17.5 21 12.5" />
          <polyline points="3 17 12 22 21 17" />
        </svg>
      );
    case "search":
      return (
        <svg {...common}>
          <circle cx="10.5" cy="10.5" r="6.5" />
          <line x1="15.5" y1="15.5" x2="21" y2="21" />
        </svg>
      );
    case "check":
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" fill={color} fillOpacity={0.15} />
          <polyline points="8.5 12.3 11 14.8 16 9.5" />
        </svg>
      );
    case "cross":
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" fill={color} fillOpacity={0.15} />
          <line x1="9" y1="9" x2="15" y2="15" />
          <line x1="15" y1="9" x2="9" y2="15" />
        </svg>
      );
    case "warning":
      return (
        <svg {...common}>
          <path d="M12 3L2.5 19.5h19L12 3z" fill={color} fillOpacity={0.16} />
          <line x1="12" y1="9.5" x2="12" y2="14" />
          <circle cx="12" cy="17" r="0.8" fill={color} />
        </svg>
      );
    case "target":
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <circle cx="12" cy="12" r="5" />
          <circle cx="12" cy="12" r="1.6" fill={color} />
        </svg>
      );
    case "gear":
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="3.2" />
          <path d="M12 2.5v2.5M12 19v2.5M4.8 4.8l1.8 1.8M17.4 17.4l1.8 1.8M2.5 12H5M19 12h2.5M4.8 19.2l1.8-1.8M17.4 6.6l1.8-1.8" />
        </svg>
      );
    case "user":
      return (
        <svg {...common}>
          <circle cx="12" cy="8" r="3.8" fill={color} fillOpacity={0.18} />
          <path d="M4.5 20a7.5 7.5 0 0 1 15 0" />
        </svg>
      );
    case "message":
      return (
        <svg {...common}>
          <path d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7A2.5 2.5 0 0 1 17.5 16H10l-4.5 3.5V16H6.5A2.5 2.5 0 0 1 4 13.5v-7z" fill={color} fillOpacity={0.16} />
        </svg>
      );
    case "spark":
    default:
      return (
        <svg {...common}>
          <path
            d="M12 2.5l2.2 6.3 6.3 2.2-6.3 2.2-2.2 6.3-2.2-6.3-6.3-2.2 6.3-2.2L12 2.5z"
            fill={color}
            fillOpacity={0.22}
          />
        </svg>
      );
  }
};
