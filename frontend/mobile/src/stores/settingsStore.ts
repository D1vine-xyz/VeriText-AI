import { create } from "zustand";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { normalizeServerUrl } from "../utils/formatters";

export type ThemeMode = "system" | "light" | "dark";

const KEY_SERVER_URL = "veritext_mobile_server_url";
const KEY_THEME_MODE = "veritext_mobile_theme_mode";

export const DEFAULT_SERVER_URL = "http://localhost:8000";

interface SettingsState {
  serverBaseUrl: string;
  themeMode: ThemeMode;
  hydrated: boolean;
  hydrate: () => Promise<void>;
  setServerBaseUrl: (rawUrl: string) => Promise<string>;
  resetServerUrl: () => Promise<void>;
  setThemeMode: (mode: ThemeMode) => Promise<void>;
}

export const useSettingsStore = create<SettingsState>((set) => ({
  serverBaseUrl: DEFAULT_SERVER_URL,
  themeMode: "system",
  hydrated: false,

  hydrate: async () => {
    try {
      const [savedUrl, savedTheme] = await Promise.all([
        AsyncStorage.getItem(KEY_SERVER_URL),
        AsyncStorage.getItem(KEY_THEME_MODE),
      ]);
      const validTheme: ThemeMode =
        savedTheme === "dark" || savedTheme === "light" || savedTheme === "system"
          ? savedTheme
          : "system";
      set({
        serverBaseUrl: savedUrl ? normalizeServerUrl(savedUrl) : DEFAULT_SERVER_URL,
        themeMode: validTheme,
        hydrated: true,
      });
    } catch {
      set({ hydrated: true });
    }
  },

  setServerBaseUrl: async (rawUrl: string) => {
    const normalized = normalizeServerUrl(rawUrl);
    set({ serverBaseUrl: normalized });
    try {
      await AsyncStorage.setItem(KEY_SERVER_URL, normalized);
    } catch {
      // Bỏ qua lỗi storage cục bộ
    }
    return normalized;
  },

  resetServerUrl: async () => {
    set({ serverBaseUrl: DEFAULT_SERVER_URL });
    try {
      await AsyncStorage.setItem(KEY_SERVER_URL, DEFAULT_SERVER_URL);
    } catch {
      // Bỏ qua
    }
  },

  setThemeMode: async (mode: ThemeMode) => {
    set({ themeMode: mode });
    try {
      await AsyncStorage.setItem(KEY_THEME_MODE, mode);
    } catch {
      // Bỏ qua
    }
  },
}));
