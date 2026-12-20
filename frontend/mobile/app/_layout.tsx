import React, { useEffect } from "react";
import { ActivityIndicator, AppState, Platform, StyleSheet, View } from "react-native";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { QueryClient, QueryClientProvider, focusManager } from "@tanstack/react-query";
import { fetchMeApi } from "../src/api/auth";
import { registerLogoutCleanup, useAuthStore } from "../src/stores/authStore";
import { useSettingsStore } from "../src/stores/settingsStore";
import { useAppTheme } from "../src/theme/theme";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 15_000,
      refetchOnReconnect: true,
    },
  },
});

registerLogoutCleanup(() => {
  queryClient.clear();
});

function RootNavigator() {
  const theme = useAppTheme();
  const authHydrated = useAuthStore((s) => s.hydrated);
  const settingsHydrated = useSettingsStore((s) => s.hydrated);
  const token = useAuthStore((s) => s.token);
  const hydrateAuth = useAuthStore((s) => s.hydrate);
  const updateUser = useAuthStore((s) => s.updateUser);
  const hydrateSettings = useSettingsStore((s) => s.hydrate);

  // Hydrate settings + JWT session một lần khi mở ứng dụng
  useEffect(() => {
    void hydrateSettings();
    void hydrateAuth();
  }, [hydrateAuth, hydrateSettings]);

  // Đồng bộ AppState -> TanStack Query focusManager để quay lại App tự làm mới dữ liệu với Web
  useEffect(() => {
    if (Platform.OS === "web") return;
    const sub = AppState.addEventListener("change", (status) => {
      focusManager.setFocused(status === "active");
    });
    return () => sub.remove();
  }, []);

  const serverBaseUrl = useSettingsStore((s) => s.serverBaseUrl);

  // Chỉ xác thực lại /auth/me khi ĐÃ có JWT lưu trữ hoặc đổi Server URL (tuyệt đối không gọi khi ở chế độ Khách -> 0 lỗi 401)
  useEffect(() => {
    if (!authHydrated || !settingsHydrated || !token) return;
    let active = true;
    void fetchMeApi()
      .then((res) => {
        if (active && res?.user) {
          void updateUser(res.user);
        }
      })
      .catch(() => {
        // Nếu token hết hạn (401), apiClient đã tự động clearSession sạch sẽ
      });
    return () => {
      active = false;
    };
  }, [authHydrated, settingsHydrated, token, serverBaseUrl, updateUser]);

  if (!authHydrated || !settingsHydrated) {
    return (
      <View style={[styles.bootContainer, { backgroundColor: theme.bg }]}>
        <StatusBar style={theme.isDark ? "light" : "dark"} />
        <ActivityIndicator size="small" color={theme.text} />
      </View>
    );
  }

  return (
    <View style={[styles.root, { backgroundColor: theme.bg }]}>
      <StatusBar style={theme.isDark ? "light" : "dark"} />
      <Stack
        screenOptions={{
          headerShown: false,
          contentStyle: { backgroundColor: theme.bg },
          animation: "slide_from_right",
        }}
      >
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen
          name="auth"
          options={{
            headerShown: false,
            presentation: "modal",
            animation: "slide_from_bottom",
          }}
        />
        <Stack.Screen name="scan/[id]" options={{ headerShown: false }} />
        <Stack.Screen name="compare" options={{ headerShown: false }} />
        <Stack.Screen name="classroom/[id]" options={{ headerShown: false }} />
        <Stack.Screen name="courses" options={{ headerShown: false }} />
        <Stack.Screen name="assignment/[id]" options={{ headerShown: false }} />
      </Stack>
    </View>
  );
}

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <QueryClientProvider client={queryClient}>
        <RootNavigator />
      </QueryClientProvider>
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  root: {
    flex: 1,
  },
  bootContainer: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
  },
});
