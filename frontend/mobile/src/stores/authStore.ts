import { create } from "zustand";
import AsyncStorage from "@react-native-async-storage/async-storage";
import type { UserProfile } from "../api/types";
import { deleteSecureItem, getSecureItem, setSecureItem } from "../utils/secureStorage";

const KEY_JWT_TOKEN = "veritext_mobile_jwt";
const KEY_CACHED_USER = "veritext_mobile_user";

let onLogoutCleanup: (() => void) | null = null;

export function registerLogoutCleanup(fn: () => void): void {
  onLogoutCleanup = fn;
}

interface AuthState {
  token: string | null;
  user: UserProfile | null;
  hydrated: boolean;
  hydrate: () => Promise<void>;
  setSession: (token: string, user: UserProfile) => Promise<void>;
  updateUser: (user: UserProfile) => Promise<void>;
  clearSession: () => Promise<void>;
}

export const useAuthStore = create<AuthState>((set) => ({
  token: null,
  user: null,
  hydrated: false,

  hydrate: async () => {
    try {
      const [token, userJson] = await Promise.all([
        getSecureItem(KEY_JWT_TOKEN),
        AsyncStorage.getItem(KEY_CACHED_USER),
      ]);
      if (token && userJson) {
        const parsed = JSON.parse(userJson) as UserProfile;
        if (parsed && typeof parsed.id === "number") {
          set({ token, user: parsed, hydrated: true });
          return;
        }
      }
      set({ token: null, user: null, hydrated: true });
    } catch {
      set({ token: null, user: null, hydrated: true });
    }
  },

  setSession: async (token: string, user: UserProfile) => {
    set({ token, user });
    await Promise.all([
      setSecureItem(KEY_JWT_TOKEN, token),
      AsyncStorage.setItem(KEY_CACHED_USER, JSON.stringify(user)),
    ]);
  },

  updateUser: async (user: UserProfile) => {
    set({ user });
    try {
      await AsyncStorage.setItem(KEY_CACHED_USER, JSON.stringify(user));
    } catch {
      // Bỏ qua
    }
  },

  clearSession: async () => {
    set({ token: null, user: null });
    await Promise.all([
      deleteSecureItem(KEY_JWT_TOKEN),
      AsyncStorage.removeItem(KEY_CACHED_USER).catch(() => undefined),
    ]);
    if (onLogoutCleanup) {
      try {
        onLogoutCleanup();
      } catch {
        // Bỏ qua
      }
    }
  },
}));

export function isTeacherUser(user: UserProfile | null | undefined): boolean {
  return Boolean(user && (user.role === "teacher" || user.role === "admin"));
}
