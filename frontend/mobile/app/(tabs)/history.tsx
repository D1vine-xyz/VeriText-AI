import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  FlatList,
  Modal,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { router, type Href } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  ChevronRight,
  Clock,
  FileText,
  GitCompareArrows,
  GraduationCap,
  KeyRound,
  RefreshCw,
  Search,
  ShieldAlert,
  Star,
  Trash2,
  TrendingUp,
  User,
  X,
} from "lucide-react-native";
import { apiRequest } from "../../src/api/client";
import {
  deleteScanApi,
  fetchHistoryApi,
  fetchStatsApi,
  togglePinScanApi,
  type FetchHistoryParams,
} from "../../src/api/history";
import type { AuthResponse, HistoryListItem } from "../../src/api/types";
import {
  AppButton,
  Card,
  EmptyState,
  ErrorState,
  LoadingBlock,
  ScreenContainer,
  StatusBadge,
} from "../../src/components/ui/Primitives";
import { isTeacherUser, useAuthStore } from "../../src/stores/authStore";
import { RADIUS, SPACING, useAppTheme } from "../../src/theme/theme";
import {
  formatCompactDate,
  formatNumber,
  formatPercent,
  getReviewStatusMeta,
  stripLeadingSymbols,
  type SemanticTone,
} from "../../src/utils/formatters";

type FilterChipId = "all" | "vi" | "en" | "ai" | "human" | "bypass" | "pinned";

const FILTER_CHIPS: { id: FilterChipId; label: string }[] = [
  { id: "all", label: "Tất cả" },
  { id: "vi", label: "Tiếng Việt" },
  { id: "en", label: "Tiếng Anh" },
  { id: "ai", label: "Do AI sinh" },
  { id: "human", label: "Người viết" },
  { id: "bypass", label: "Anti-Bypass" },
  { id: "pinned", label: "Đã ghim" },
];

function getAiTone(aiProb: number): SemanticTone {
  if (aiProb >= 0.7) return "danger";
  if (aiProb >= 0.45) return "warning";
  return "success";
}

export default function HistoryTabScreen() {
  const theme = useAppTheme();
  const queryClient = useQueryClient();

  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const setSession = useAuthStore((s) => s.setSession);
  const isAuthenticated = Boolean(user && token);
  const teacherMode = isTeacherUser(user);

  const [searchInput, setSearchInput] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [activeFilter, setActiveFilter] = useState<FilterChipId>("all");
  const [demoLoading, setDemoLoading] = useState<"teacher" | "student" | null>(null);
  const [demoError, setDemoError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<HistoryListItem | null>(null);
  const [manualRefreshing, setManualRefreshing] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedQuery(searchInput.trim());
    }, 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const historyParams = useMemo<FetchHistoryParams>(() => {
    const base: FetchHistoryParams = { limit: 60, offset: 0 };
    if (debouncedQuery) base.q = debouncedQuery;
    switch (activeFilter) {
      case "vi":
        base.language = "vi";
        break;
      case "en":
        base.language = "en";
        break;
      case "ai":
        base.verdict = "AI-generated";
        break;
      case "human":
        base.verdict = "Human-written";
        break;
      case "bypass":
        base.bypass_only = true;
        break;
      case "pinned":
        base.pinned_only = true;
        break;
      default:
        break;
    }
    return base;
  }, [activeFilter, debouncedQuery]);

  const statsQuery = useQuery({
    queryKey: ["stats", user?.id],
    queryFn: fetchStatsApi,
    enabled: isAuthenticated,
  });

  const historyQuery = useQuery({
    queryKey: ["history", user?.id, debouncedQuery, activeFilter],
    queryFn: () => fetchHistoryApi(historyParams),
    enabled: isAuthenticated,
  });

  const pinMutation = useMutation({
    mutationFn: ({ scanId, isPinned }: { scanId: number; isPinned: boolean }) =>
      togglePinScanApi(scanId, isPinned),
    onSuccess: (_res, vars) => {
      setActionError(null);
      queryClient.invalidateQueries({ queryKey: ["history"] });
      queryClient.invalidateQueries({ queryKey: ["scan", vars.scanId] });
    },
    onError: (err: unknown) => {
      setActionError(
        err instanceof Error ? err.message : "Không thể cập nhật trạng thái ghim."
      );
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (scanId: number) => deleteScanApi(scanId),
    onSuccess: () => {
      setActionError(null);
      setDeleteTarget(null);
      queryClient.invalidateQueries({ queryKey: ["history"] });
      queryClient.invalidateQueries({ queryKey: ["stats"] });
    },
    onError: (err: unknown) => {
      setDeleteTarget(null);
      setActionError(
        err instanceof Error ? err.message : "Không thể xóa bản ghi khỏi lịch sử."
      );
    },
  });

  const handleDemoLogin = useCallback(
    async (role: "teacher" | "student") => {
      setDemoError(null);
      setDemoLoading(role);
      try {
        const email =
          role === "teacher" ? "giangvien@veritext.ai" : "sinhvien@veritext.ai";
        const res = await apiRequest<AuthResponse>("/api/v1/auth/login", {
          method: "POST",
          body: { email, password: "123456" },
          skipAuth: true,
        });
        await setSession(res.access_token, res.user);
      } catch (err: unknown) {
        const msg =
          err instanceof Error
            ? err.message
            : "Đăng nhập dùng thử thất bại. Kiểm tra kết nối máy chủ FastAPI.";
        setDemoError(msg);
      } finally {
        setDemoLoading(null);
      }
    },
    [setSession]
  );

  const handleRefresh = useCallback(async () => {
    if (!isAuthenticated) return;
    setManualRefreshing(true);
    try {
      await Promise.all([statsQuery.refetch(), historyQuery.refetch()]);
    } finally {
      setManualRefreshing(false);
    }
  }, [historyQuery, isAuthenticated, statsQuery]);

  const confirmDelete = useCallback((item: HistoryListItem) => {
    setActionError(null);
    setDeleteTarget(item);
  }, []);

  // OPTION 2 GUEST GATE: Không kích hoạt bất kỳ API authenticated nào khi chưa đăng nhập
  if (!isAuthenticated) {
    return (
      <ScreenContainer>
        <View style={styles.headerRow}>
          <View style={styles.flex1}>
            <Text style={[styles.pageTitle, { color: theme.text }]}>
              Lịch sử & KPI
            </Text>
            <Text style={[styles.pageSubtitle, { color: theme.textSub }]}>
              Đồng bộ thời gian thực với Microsoft SQL Server & Web Workspace
            </Text>
          </View>
        </View>

        <Card style={styles.guestCard}>
          <View
            style={[
              styles.guestIconBox,
              { backgroundColor: theme.secondaryBg, borderColor: theme.border },
            ]}
          >
            <KeyRound size={24} color={theme.text} />
          </View>
          <Text style={[styles.guestTitle, { color: theme.text }]}>
            Đăng nhập để lưu & xem Lịch sử SQL Server
          </Text>
          <Text style={[styles.guestDesc, { color: theme.textSub }]}>
            Chế độ Khách vẫn sử dụng Quét AI, OCR và Xác thực QR công khai bình
            thường. Đăng nhập tài khoản Sinh viên hoặc Giảng viên để lưu vết lịch
            sử, tải Biên bản PDF QR, so sánh 2 phiên bản và xem thống kê KPI.
          </Text>

          {demoError ? (
            <View
              style={[
                styles.errorBanner,
                {
                  backgroundColor: theme.dangerBg,
                  borderColor: theme.dangerBorder,
                },
              ]}
            >
              <Text style={[styles.errorBannerText, { color: theme.danger }]}>
                {demoError}
              </Text>
            </View>
          ) : null}

          <View style={styles.guestActions}>
            <AppButton
              label="Đăng nhập / Đăng ký"
              onPress={() => router.push("/auth" as Href)}
              variant="primary"
              icon={<KeyRound size={16} color={theme.primaryText} />}
              disabled={demoLoading !== null}
            />
            <AppButton
              label="Dùng thử Giảng viên"
              onPress={() => handleDemoLogin("teacher")}
              variant="outline"
              loading={demoLoading === "teacher"}
              disabled={demoLoading !== null && demoLoading !== "teacher"}
              icon={<GraduationCap size={16} color={theme.text} />}
            />
            <AppButton
              label="Dùng thử Sinh viên"
              onPress={() => handleDemoLogin("student")}
              variant="secondary"
              loading={demoLoading === "student"}
              disabled={demoLoading !== null && demoLoading !== "student"}
              icon={<User size={16} color={theme.secondaryText} />}
            />
          </View>
        </Card>
      </ScreenContainer>
    );
  }

  const stats = statsQuery.data;
  const items = historyQuery.data?.history ?? [];

  const renderHeader = () => (
    <View style={styles.listHeaderWrap}>
      {/* Top Action Bar */}
      <View style={styles.headerRow}>
        <View style={styles.flex1}>
          <Text style={[styles.pageTitle, { color: theme.text }]}>
            Lịch sử & KPI
          </Text>
          <Text style={[styles.pageSubtitle, { color: theme.textSub }]}>
            {teacherMode
              ? "Chế độ Giảng viên — Toàn bộ bài nộp & đánh giá"
              : "Chế độ Sinh viên — Hồ sơ kiểm định cá nhân"}
          </Text>
        </View>
        <View style={styles.topActions}>
          <AppButton
            label="So sánh 2 bản"
            variant="outline"
            compact
            icon={<GitCompareArrows size={15} color={theme.text} />}
            onPress={() => router.push("/compare" as Href)}
          />
          <Pressable
            onPress={handleRefresh}
            accessibilityLabel="Làm mới lịch sử"
            style={({ pressed }) => [
              styles.iconBtn,
              {
                backgroundColor: theme.card,
                borderColor: theme.border,
                opacity: pressed ? 0.75 : 1,
              },
            ]}
          >
            <RefreshCw size={17} color={theme.text} />
          </Pressable>
        </View>
      </View>

      {/* Classroom & Submission Drive Quick Banner (Student & Teacher) */}
      <Pressable
        onPress={() => router.push("/(tabs)/classroom" as Href)}
        style={({ pressed }) => [
          {
            flexDirection: "row",
            alignItems: "center",
            justifyContent: "space-between",
            padding: 13,
            borderRadius: RADIUS.lg,
            borderWidth: 1,
            borderColor: theme.border,
            backgroundColor: theme.card,
            marginBottom: SPACING.sm,
            opacity: pressed ? 0.85 : 1,
            gap: 10,
          },
        ]}
      >
        <View style={{ flexDirection: "row", alignItems: "center", gap: 10, flex: 1 }}>
          <GraduationCap size={20} color={theme.text} />
          <View style={{ flex: 1 }}>
            <Text style={{ fontSize: 14, fontWeight: "700", color: theme.text }}>
              Lớp Học & Nộp Bài Trực Tuyến
            </Text>
            <Text style={{ fontSize: 12, color: theme.textSub, marginTop: 2 }}>
              {teacherMode
                ? "Xem tiến độ nộp bài, trùng lặp chéo & duyệt nhanh từng lớp"
                : "Nhập mã lớp (VT-23D5), nộp tệp bài tập & xem lời phê GV"}
            </Text>
          </View>
        </View>
        <ChevronRight size={17} color={theme.textMuted} />
      </Pressable>

      {/* 2x2 KPI Grid */}
      <View style={styles.kpiGrid}>
        <View style={styles.kpiRow}>
          <Card style={styles.kpiCard}>
            <View style={styles.kpiHead}>
              <Text style={[styles.kpiLabel, { color: theme.textSub }]}>
                Tổng lượt quét
              </Text>
              <FileText size={15} color={theme.textMuted} />
            </View>
            <Text style={[styles.kpiValue, { color: theme.text }]}>
              {stats ? formatNumber(stats.total_scans) : "--"}
            </Text>
          </Card>

          <Card style={styles.kpiCard}>
            <View style={styles.kpiHead}>
              <Text style={[styles.kpiLabel, { color: theme.textSub }]}>
                Tỷ lệ AI
              </Text>
              <TrendingUp size={15} color={theme.textMuted} />
            </View>
            <Text
              style={[
                styles.kpiValue,
                {
                  color:
                    stats && stats.ai_percentage >= 50
                      ? theme.danger
                      : theme.text,
                },
              ]}
            >
              {stats ? `${Number(stats.ai_percentage || 0).toFixed(1)}%` : "--"}
            </Text>
          </Card>
        </View>

        <View style={styles.kpiRow}>
          <Card style={styles.kpiCard}>
            <View style={styles.kpiHead}>
              <Text style={[styles.kpiLabel, { color: theme.textSub }]}>
                Tổng từ đã quét
              </Text>
              <BookOpen size={15} color={theme.textMuted} />
            </View>
            <Text style={[styles.kpiValue, { color: theme.text }]}>
              {stats ? formatNumber(stats.total_words_scanned) : "--"}
            </Text>
          </Card>

          <Card style={styles.kpiCard}>
            <View style={styles.kpiHead}>
              <Text style={[styles.kpiLabel, { color: theme.textSub }]}>
                Độ trễ TB
              </Text>
              <Clock size={15} color={theme.textMuted} />
            </View>
            <Text style={[styles.kpiValue, { color: theme.text }]}>
              {stats ? `${formatNumber(stats.avg_inference_time_ms)} ms` : "--"}
            </Text>
          </Card>
        </View>
      </View>

      {/* Search Bar */}
      <View
        style={[
          styles.searchBox,
          { backgroundColor: theme.card, borderColor: theme.border },
        ]}
      >
        <Search size={16} color={theme.textMuted} />
        <TextInput
          value={searchInput}
          onChangeText={setSearchInput}
          placeholder="Tìm theo tên tài liệu, người nộp, mã quét..."
          placeholderTextColor={theme.textMuted}
          returnKeyType="search"
          style={[styles.searchInput, { color: theme.text }]}
        />
        {searchInput ? (
          <Pressable
            onPress={() => setSearchInput("")}
            hitSlop={8}
            accessibilityLabel="Xóa từ khóa tìm kiếm"
          >
            <X size={16} color={theme.textMuted} />
          </Pressable>
        ) : null}
      </View>

      {/* Horizontal Filter Chips */}
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={styles.filterScroll}
      >
        {FILTER_CHIPS.map((chip) => {
          const active = chip.id === activeFilter;
          return (
            <Pressable
              key={chip.id}
              onPress={() => setActiveFilter(chip.id)}
              style={[
                styles.filterChip,
                {
                  backgroundColor: active ? theme.primaryBg : theme.card,
                  borderColor: active ? theme.primaryBg : theme.border,
                },
              ]}
            >
              <Text
                style={[
                  styles.filterChipText,
                  { color: active ? theme.primaryText : theme.textSub },
                ]}
              >
                {chip.label}
              </Text>
            </Pressable>
          );
        })}
      </ScrollView>

      {/* Action Error Banner (inline, no browser alert) */}
      {actionError ? (
        <View
          style={[
            styles.errorBanner,
            {
              backgroundColor: theme.dangerBg,
              borderColor: theme.dangerBorder,
            },
          ]}
        >
          <Text style={[styles.errorBannerText, { color: theme.danger }]}>
            {actionError}
          </Text>
        </View>
      ) : null}

      {/* Result Count Bar */}
      {!historyQuery.isLoading && !historyQuery.isError ? (
        <View style={styles.countBar}>
          <Text style={[styles.countText, { color: theme.textMuted }]}>
            Hiển thị {formatNumber(items.length)} bản ghi đồng bộ
          </Text>
          {activeFilter !== "all" || debouncedQuery ? (
            <Pressable
              onPress={() => {
                setActiveFilter("all");
                setSearchInput("");
              }}
            >
              <Text style={[styles.resetLink, { color: theme.info }]}>
                Đặt lại bộ lọc
              </Text>
            </Pressable>
          ) : null}
        </View>
      ) : null}
    </View>
  );

  const renderItem = ({ item }: { item: HistoryListItem }) => {
    const aiTone = getAiTone(item.ai_probability);
    const reviewMeta = item.review_status
      ? getReviewStatusMeta(item.review_status)
      : null;
    const cleanSnippet = (item.text_snippet || "").replace(/\s+/g, " ").trim();

    return (
      <Pressable
        onPress={() =>
          router.push({
            pathname: "/scan/[id]",
            params: { id: String(item.id) },
          } as Href)
        }
        style={({ pressed }) => [
          styles.historyCard,
          {
            backgroundColor: theme.card,
            borderColor: theme.border,
            opacity: pressed ? 0.88 : 1,
          },
        ]}
      >
        <View style={styles.cardTopRow}>
          <View style={styles.flex1}>
            <Text
              numberOfLines={1}
              style={[styles.cardTitle, { color: theme.text }]}
            >
              {stripLeadingSymbols(item.title) || `Lượt quét #${item.id}`}
            </Text>
            <Text
              numberOfLines={1}
              style={[styles.cardMetaLine, { color: theme.textMuted }]}
            >
              {item.author_name || "Cá nhân"} |{" "}
              {formatCompactDate(item.timestamp)}
            </Text>
          </View>

          <View style={styles.cardActions}>
            <Pressable
              onPress={(e) => {
                e.stopPropagation?.();
                pinMutation.mutate({
                  scanId: item.id,
                  isPinned: !item.is_pinned,
                });
              }}
              hitSlop={8}
              accessibilityLabel={item.is_pinned ? "Bỏ ghim" : "Ghim bài"}
              style={styles.actionIconBtn}
            >
              <Star
                size={17}
                color={item.is_pinned ? theme.warning : theme.textMuted}
                fill={item.is_pinned ? theme.warning : "none"}
              />
            </Pressable>

            <Pressable
              onPress={(e) => {
                e.stopPropagation?.();
                confirmDelete(item);
              }}
              hitSlop={8}
              accessibilityLabel="Xóa bản ghi"
              style={styles.actionIconBtn}
            >
              <Trash2 size={17} color={theme.textMuted} />
            </Pressable>

            <ChevronRight size={17} color={theme.textMuted} />
          </View>
        </View>

        {cleanSnippet ? (
          <Text
            numberOfLines={2}
            style={[styles.cardSnippet, { color: theme.textSub }]}
          >
            {cleanSnippet}
          </Text>
        ) : null}

        <View style={styles.badgeWrap}>
          <StatusBadge
            label={`AI ${formatPercent(item.ai_probability, 1)}`}
            tone={aiTone}
          />
          <View
            style={[
              styles.miniPill,
              { backgroundColor: theme.bgSubtle, borderColor: theme.border },
            ]}
          >
            <Text style={[styles.miniPillText, { color: theme.textSub }]}>
              {item.language === "vi" ? "Tiếng Việt" : "Tiếng Anh"}
            </Text>
          </View>
          <View
            style={[
              styles.miniPill,
              { backgroundColor: theme.bgSubtle, borderColor: theme.border },
            ]}
          >
            <Text style={[styles.miniPillText, { color: theme.textSub }]}>
              {formatNumber(item.word_count)} từ
            </Text>
          </View>
          {item.class_code ? (
            <View
              style={[
                styles.miniPill,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Text style={[styles.miniPillText, { color: theme.textSub }]}>
                Lớp {item.class_code}
              </Text>
            </View>
          ) : null}
          {reviewMeta ? (
            <StatusBadge label={reviewMeta.label} tone={reviewMeta.tone} />
          ) : null}
          {item.has_bypass_warning ? (
            <StatusBadge label="Anti-Bypass" tone="danger" />
          ) : null}
        </View>
      </Pressable>
    );
  };

  const renderEmptyOrStatus = () => {
    if (historyQuery.isLoading) {
      return <LoadingBlock message="Đang đồng bộ lịch sử từ SQL Server..." />;
    }
    if (historyQuery.isError) {
      const msg =
        historyQuery.error instanceof Error
          ? historyQuery.error.message
          : "Không thể tải danh sách lịch sử.";
      return <ErrorState message={msg} onRetry={handleRefresh} />;
    }
    return (
      <EmptyState
        title="Chưa có bản ghi phù hợp"
        description={
          activeFilter !== "all" || debouncedQuery
            ? "Không tìm thấy kết quả khớp với bộ lọc hiện tại."
            : "Hãy thực hiện lượt kiểm định đầu tiên ở tab Quét AI để lưu vào SQL Server."
        }
        actionLabel={
          activeFilter !== "all" || debouncedQuery
            ? "Xóa bộ lọc"
            : "Quét bài mới"
        }
        onAction={() => {
          if (activeFilter !== "all" || debouncedQuery) {
            setActiveFilter("all");
            setSearchInput("");
          } else {
            router.push("/" as Href);
          }
        }}
      />
    );
  };

  return (
    <ScreenContainer scroll={false}>
      <FlatList
        data={historyQuery.isLoading || historyQuery.isError ? [] : items}
        keyExtractor={(item) => String(item.id)}
        renderItem={renderItem}
        ListHeaderComponent={renderHeader()}
        ListEmptyComponent={renderEmptyOrStatus()}
        contentContainerStyle={styles.listContent}
        showsVerticalScrollIndicator={false}
        keyboardShouldPersistTaps="handled"
        refreshControl={
          <RefreshControl
            refreshing={manualRefreshing || historyQuery.isRefetching}
            onRefresh={handleRefresh}
            tintColor={theme.text}
            colors={[theme.text]}
          />
        }
      />

      {/* Flat Delete Confirm Modal (replaces native window.confirm/Alert) */}
      <Modal
        visible={Boolean(deleteTarget)}
        transparent
        animationType="fade"
        onRequestClose={() => setDeleteTarget(null)}
      >
        <View
          style={{
            flex: 1,
            backgroundColor: "rgba(0,0,0,0.45)",
            justifyContent: "center",
            padding: SPACING.lg,
          }}
        >
          <View
            style={{
              backgroundColor: theme.card,
              borderColor: theme.border,
              borderWidth: 1,
              borderRadius: RADIUS.lg,
              padding: SPACING.md,
              gap: 12,
            }}
          >
            <Text style={{ fontSize: 16, fontWeight: "700", color: theme.text }}>
              Xác nhận xóa bản ghi
            </Text>
            <Text style={{ fontSize: 13.5, lineHeight: 20, color: theme.textSub }}>
              Bạn có chắc chắn muốn xóa &quot;
              {deleteTarget?.title || `Lượt quét #${deleteTarget?.id ?? ""}`}
              &quot; khỏi lịch sử SQL Server?
            </Text>
            <View style={{ flexDirection: "row", gap: 8 }}>
              <AppButton
                label="Hủy"
                variant="outline"
                compact
                onPress={() => setDeleteTarget(null)}
                style={styles.flex1}
              />
              <AppButton
                label="Xóa vĩnh viễn"
                variant="danger"
                compact
                loading={deleteMutation.isPending}
                onPress={() => {
                  if (deleteTarget) deleteMutation.mutate(deleteTarget.id);
                }}
                style={styles.flex1}
              />
            </View>
          </View>
        </View>
      </Modal>
    </ScreenContainer>
  );
}

const styles = StyleSheet.create({
  flex1: { flex: 1 },
  listContent: {
    padding: SPACING.lg,
    paddingBottom: 40,
    gap: SPACING.md,
  },
  listHeaderWrap: {
    gap: SPACING.md,
    marginBottom: 4,
  },
  headerRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 12,
  },
  pageTitle: {
    fontSize: 22,
    fontWeight: "700",
    letterSpacing: -0.4,
  },
  pageSubtitle: {
    fontSize: 12.5,
    lineHeight: 18,
    marginTop: 2,
  },
  topActions: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  iconBtn: {
    width: 40,
    height: 40,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  guestCard: {
    marginTop: 8,
    alignItems: "center",
    paddingVertical: 26,
    paddingHorizontal: 20,
    gap: 12,
  },
  guestIconBox: {
    width: 52,
    height: 52,
    borderRadius: 14,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  guestTitle: {
    fontSize: 17,
    fontWeight: "700",
    textAlign: "center",
  },
  guestDesc: {
    fontSize: 13.5,
    lineHeight: 20,
    textAlign: "center",
  },
  errorBanner: {
    width: "100%",
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
  },
  errorBannerText: {
    fontSize: 13,
    lineHeight: 18,
  },
  guestActions: {
    width: "100%",
    gap: 10,
    marginTop: 4,
  },
  kpiGrid: {
    gap: 10,
  },
  kpiRow: {
    flexDirection: "row",
    gap: 10,
  },
  kpiCard: {
    flex: 1,
    padding: 14,
    gap: 6,
  },
  kpiHead: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 6,
  },
  kpiLabel: {
    fontSize: 12,
    fontWeight: "600",
  },
  kpiValue: {
    fontSize: 20,
    fontWeight: "700",
    fontVariant: ["tabular-nums"],
  },
  searchBox: {
    minHeight: 44,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingHorizontal: 12,
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  searchInput: {
    flex: 1,
    fontSize: 14,
    paddingVertical: 8,
  },
  filterScroll: {
    gap: 8,
    paddingRight: 8,
  },
  filterChip: {
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 13,
    paddingVertical: 7,
  },
  filterChipText: {
    fontSize: 12.5,
    fontWeight: "600",
  },
  countBar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  countText: {
    fontSize: 12,
    fontWeight: "500",
  },
  resetLink: {
    fontSize: 12,
    fontWeight: "600",
  },
  historyCard: {
    borderWidth: 1,
    borderRadius: RADIUS.lg,
    padding: SPACING.md,
    gap: 10,
  },
  cardTopRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    justifyContent: "space-between",
    gap: 10,
  },
  cardTitle: {
    fontSize: 15,
    fontWeight: "700",
  },
  cardMetaLine: {
    fontSize: 12,
    marginTop: 2,
  },
  cardActions: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  actionIconBtn: {
    padding: 4,
  },
  cardSnippet: {
    fontSize: 13,
    lineHeight: 19,
  },
  badgeWrap: {
    flexDirection: "row",
    flexWrap: "wrap",
    alignItems: "center",
    gap: 6,
  },
  miniPill: {
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 9,
    paddingVertical: 3,
  },
  miniPillText: {
    fontSize: 11.5,
    fontWeight: "600",
  },
});
