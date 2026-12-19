import React from "react";
import { Platform } from "react-native";
import { Tabs } from "expo-router";
import { useQuery } from "@tanstack/react-query";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import {
  GraduationCap,
  History,
  QrCode,
  ScanSearch,
  User,
} from "lucide-react-native";
import { fetchNotificationsSummaryApi } from "../../src/api/courses";
import { useAuthStore } from "../../src/stores/authStore";
import { useAppTheme } from "../../src/theme/theme";

export default function TabsLayout() {
  const theme = useAppTheme();
  const insets = useSafeAreaInsets();
  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const isAuthenticated = Boolean(user && token);

  const notifQuery = useQuery({
    queryKey: ["notifications-summary", user?.id],
    queryFn: fetchNotificationsSummaryApi,
    enabled: isAuthenticated,
    staleTime: 25_000,
  });

  const badgeCount = notifQuery.data?.badge_count ?? 0;
  const bottomPadding =
    Platform.OS === "ios"
      ? Math.max(insets.bottom, 12)
      : Math.max(insets.bottom, 8);

  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: theme.tabActive,
        tabBarInactiveTintColor: theme.tabInactive,
        tabBarStyle: {
          backgroundColor: theme.tabBarBg,
          borderTopColor: theme.border,
          borderTopWidth: 1,
          height: 58 + bottomPadding,
          paddingTop: 6,
          paddingBottom: bottomPadding,
          elevation: 0,
        },
        tabBarLabelStyle: {
          fontSize: 11,
          fontWeight: "600",
          marginTop: 2,
        },
        sceneStyle: {
          backgroundColor: theme.bg,
        },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: "Quét AI",
          tabBarIcon: ({ color, size }) => (
            <ScanSearch size={size - 2} color={color} />
          ),
        }}
      />
      <Tabs.Screen
        name="classroom"
        options={{
          title: "Lớp học",
          tabBarBadge:
            isAuthenticated && badgeCount > 0
              ? badgeCount > 99
                ? "99+"
                : badgeCount
              : undefined,
          tabBarBadgeStyle: {
            backgroundColor: theme.danger,
            color: "#FFFFFF",
            fontSize: 10,
            fontWeight: "700",
          },
          tabBarIcon: ({ color, size }) => (
            <GraduationCap size={size - 2} color={color} />
          ),
        }}
      />
      <Tabs.Screen
        name="verify-qr"
        options={{
          title: "Quét QR",
          tabBarIcon: ({ color, size }) => (
            <QrCode size={size - 2} color={color} />
          ),
        }}
      />
      <Tabs.Screen
        name="history"
        options={{
          title: "Lịch sử",
          tabBarIcon: ({ color, size }) => (
            <History size={size - 2} color={color} />
          ),
        }}
      />
      <Tabs.Screen
        name="account"
        options={{
          title: "Tài khoản",
          tabBarIcon: ({ color, size }) => <User size={size - 2} color={color} />,
        }}
      />
    </Tabs>
  );
}
