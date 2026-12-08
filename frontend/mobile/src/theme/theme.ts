import { useColorScheme } from "react-native";
import { useSettingsStore } from "../stores/settingsStore";

export interface ThemeColors {
  isDark: boolean;
  bg: string;
  bgSubtle: string;
  card: string;
  cardElevated: string;
  border: string;
  borderStrong: string;
  text: string;
  textSub: string;
  textMuted: string;
  primaryBg: string;
  primaryText: string;
  secondaryBg: string;
  secondaryText: string;
  danger: string;
  dangerBg: string;
  dangerBorder: string;
  warning: string;
  warningBg: string;
  warningBorder: string;
  success: string;
  successBg: string;
  successBorder: string;
  info: string;
  infoBg: string;
  infoBorder: string;
  tabBarBg: string;
  tabActive: string;
  tabInactive: string;
  overlay: string;
}

export const LIGHT_THEME: ThemeColors = {
  isDark: false,
  bg: "#F8F9FA",
  bgSubtle: "#F1F3F5",
  card: "#FFFFFF",
  cardElevated: "#FFFFFF",
  border: "#E5E7EB",
  borderStrong: "#D1D5DB",
  text: "#111827",
  textSub: "#4B5563",
  textMuted: "#6B7280",
  primaryBg: "#111827",
  primaryText: "#FFFFFF",
  secondaryBg: "#F3F4F6",
  secondaryText: "#111827",
  danger: "#DC2626",
  dangerBg: "#FEF2F2",
  dangerBorder: "#FECACA",
  warning: "#D97706",
  warningBg: "#FFFBEB",
  warningBorder: "#FDE68A",
  success: "#059669",
  successBg: "#ECFDF5",
  successBorder: "#A7F3D0",
  info: "#2563EB",
  infoBg: "#EFF6FF",
  infoBorder: "#BFDBFE",
  tabBarBg: "#FFFFFF",
  tabActive: "#111827",
  tabInactive: "#6B7280",
  overlay: "rgba(17, 24, 39, 0.45)",
};

export const DARK_THEME: ThemeColors = {
  isDark: true,
  bg: "#0C0E12",
  bgSubtle: "#11141B",
  card: "#14171F",
  cardElevated: "#1A1F2A",
  border: "#232836",
  borderStrong: "#323A4D",
  text: "#F3F4F6",
  textSub: "#9CA3AF",
  textMuted: "#6B7280",
  primaryBg: "#F9FAFB",
  primaryText: "#0C0E12",
  secondaryBg: "#1E2430",
  secondaryText: "#F3F4F6",
  danger: "#F87171",
  dangerBg: "rgba(239, 68, 68, 0.14)",
  dangerBorder: "rgba(239, 68, 68, 0.34)",
  warning: "#FBBF24",
  warningBg: "rgba(245, 158, 11, 0.14)",
  warningBorder: "rgba(245, 158, 11, 0.34)",
  success: "#34D399",
  successBg: "rgba(16, 185, 129, 0.14)",
  successBorder: "rgba(16, 185, 129, 0.34)",
  info: "#60A5FA",
  infoBg: "rgba(59, 130, 246, 0.14)",
  infoBorder: "rgba(59, 130, 246, 0.34)",
  tabBarBg: "#10131A",
  tabActive: "#F9FAFB",
  tabInactive: "#6B7280",
  overlay: "rgba(0, 0, 0, 0.65)",
};

export const RADIUS = {
  sm: 8,
  md: 12,
  lg: 16,
  xl: 20,
  full: 999,
} as const;

export const SPACING = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 20,
  xxl: 28,
} as const;

export function useAppTheme(): ThemeColors {
  const systemScheme = useColorScheme();
  const themeMode = useSettingsStore((s) => s.themeMode);
  if (themeMode === "dark") return DARK_THEME;
  if (themeMode === "light") return LIGHT_THEME;
  return systemScheme === "dark" ? DARK_THEME : LIGHT_THEME;
}
