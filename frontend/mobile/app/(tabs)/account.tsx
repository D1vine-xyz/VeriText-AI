import { useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Modal,
  Platform,
  Pressable,
  RefreshControl,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { useRouter, type Href } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import * as Haptics from "expo-haptics";
import {
  AlertCircle,
  BookOpen,
  BookmarkCheck,
  Check,
  ChevronRight,
  ChevronUp,
  CircleCheck,
  Cpu,
  FolderKanban,
  GraduationCap,
  Hash,
  Layers,
  LogIn,
  LogOut,
  Plus,
  RefreshCw,
  RotateCcw,
  Server,
  Shield,
  SlidersHorizontal,
  SquarePen,
  SunMoon,
  Usb,
  UserRound,
  Users,
  Wifi,
  X,
} from "lucide-react-native";
import {
  fetchMeApi,
  loginApi,
  unlinkGoogleApi,
  updatePreferencesApi,
  updateProfileApi,
} from "../../src/api/auth";
import { ApiClientError, apiRequest, pingHealth } from "../../src/api/client";
import { fetchCoursesApi } from "../../src/api/courses";
import type {
  ClassSummaryItem,
  ClassroomBatchSummary,
  HealthResponse,
  StrictnessPreset,
  UserRole,
} from "../../src/api/types";
import { isTeacherUser, useAuthStore } from "../../src/stores/authStore";
import {
  DEFAULT_SERVER_URL,
  type ThemeMode,
  useSettingsStore,
} from "../../src/stores/settingsStore";
import { RADIUS, SPACING, useAppTheme } from "../../src/theme/theme";
import {
  AppButton,
  Card,
  Divider,
  EmptyState,
  ErrorState,
  LoadingBlock,
  PresetChipPicker,
  ScreenContainer,
  SectionHeader,
  SegmentedControl,
  StatusBadge,
  TextField,
} from "../../src/components/ui/Primitives";
import {
  formatCompactDate,
  formatPercent,
  getGoogleAuthMeta,
  normalizeServerUrl,
  stripLeadingSymbols,
} from "../../src/utils/formatters";

interface ClassesSummaryApiResponse {
  classes: Record<string, ClassSummaryItem> | ClassSummaryItem[];
}

interface ClassroomBatchesApiResponse {
  total: number;
  batches: ClassroomBatchSummary[];
}

interface MergedClassChip {
  code: string;
  name?: string;
  semester?: string;
  joinCode?: string;
  isDrive?: boolean;
  totalScans: number;
  avgAiPct: number | null;
}

function getApiErrorText(err: unknown): string {
  if (err instanceof ApiClientError) {
    return stripLeadingSymbols(err.detail) || err.detail;
  }
  if (err instanceof Error && err.message) {
    return stripLeadingSymbols(err.message) || err.message;
  }
  return "Đã xảy ra lỗi. Vui lòng thử lại.";
}

function getInitials(name: string | null | undefined): string {
  const clean = (name || "").trim();
  if (!clean) return "VT";
  const parts = clean.split(/\s+/).filter(Boolean);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] || ""}${parts[parts.length - 1][0] || ""}`.toUpperCase();
}

function getRoleMeta(role: UserRole | undefined): {
  label: string;
  tone: "info" | "success" | "warning" | "neutral";
} {
  if (role === "teacher") return { label: "Giảng viên", tone: "info" };
  if (role === "admin") return { label: "Quản trị viên", tone: "warning" };
  if (role === "student") return { label: "Sinh viên", tone: "success" };
  return { label: "Chế độ Khách", tone: "neutral" };
}

import {
  getPresetLabel,
  normalizePreset,
} from "../../src/constants/presets";

function triggerLightHaptic() {
  if (Platform.OS === "web") return;
  Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => undefined);
}

function normalizeClassSummaryMap(
  raw: Record<string, ClassSummaryItem> | ClassSummaryItem[] | undefined
): Record<string, ClassSummaryItem> {
  if (!raw) return {};
  if (Array.isArray(raw)) {
    const out: Record<string, ClassSummaryItem> = {};
    for (const item of raw) {
      if (item && item.class_code) {
        out[item.class_code] = item;
      }
    }
    return out;
  }
  return raw;
}

export default function AccountScreen() {
  const theme = useAppTheme();
  const router = useRouter();
  const queryClient = useQueryClient();

  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const setSession = useAuthStore((s) => s.setSession);
  const updateUser = useAuthStore((s) => s.updateUser);
  const clearSession = useAuthStore((s) => s.clearSession);

  const serverBaseUrl = useSettingsStore((s) => s.serverBaseUrl);
  const themeMode = useSettingsStore((s) => s.themeMode);
  const setServerBaseUrl = useSettingsStore((s) => s.setServerBaseUrl);
  const resetServerUrl = useSettingsStore((s) => s.resetServerUrl);
  const setThemeMode = useSettingsStore((s) => s.setThemeMode);

  const isAuthenticated = Boolean(user && token);
  const isTeacher = Boolean(isAuthenticated && isTeacherUser(user));

  // Demo quick login (Guest mode)
  const [demoLoadingRole, setDemoLoadingRole] = useState<
    "teacher" | "student" | null
  >(null);
  const [guestAuthError, setGuestAuthError] = useState<string | null>(null);

  // Inline Edit Profile state
  const [editingProfile, setEditingProfile] = useState(false);
  const [profileFullName, setProfileFullName] = useState("");
  const [profileAcademicCode, setProfileAcademicCode] = useState("");
  const [profileSchool, setProfileSchool] = useState("");
  const [profileDept, setProfileDept] = useState("");
  const [profileClass, setProfileClass] = useState("");
  const [profilePreset, setProfilePreset] =
    useState<StrictnessPreset>("balanced");
  const [profileError, setProfileError] = useState<string | null>(null);
  const [profileSuccess, setProfileSuccess] = useState<string | null>(null);

  // Logout confirmation modal
  const [logoutModalOpen, setLogoutModalOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  // Domain whitelist state
  const [whitelistDraft, setWhitelistDraft] = useState("");
  const [whitelistFeedback, setWhitelistFeedback] = useState<{
    tone: "error" | "success";
    text: string;
  } | null>(null);

  // FastAPI Server Connection state
  const [draftUrl, setDraftUrl] = useState(serverBaseUrl);
  const [urlSavedNotice, setUrlSavedNotice] = useState<string | null>(null);
  const [checkingHealth, setCheckingHealth] = useState(false);
  const [healthData, setHealthData] = useState<HealthResponse | null>(null);
  const [healthCheckedUrl, setHealthCheckedUrl] = useState<string | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  // Pull-to-refresh state
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    setDraftUrl(serverBaseUrl);
  }, [serverBaseUrl]);

  useEffect(() => {
    if (!user) {
      setEditingProfile(false);
      setProfileError(null);
      setProfileSuccess(null);
      setWhitelistFeedback(null);
    }
  }, [user]);

  const openEditProfile = () => {
    if (!user) return;
    setProfileFullName(user.full_name || "");
    setProfileAcademicCode(user.academic_code || "");
    setProfileSchool(user.school_name || "");
    setProfileDept(user.department_name || "");
    setProfileClass(user.class_name || "");
    setProfilePreset(normalizePreset(user.default_preset));
    setProfileError(null);
    setProfileSuccess(null);
    setEditingProfile(true);
  };

  // Option 2 RBAC: strictly gated with enabled: isAuthenticated (0 HTTP 401 for Guest)
  const driveCoursesQuery = useQuery({
    queryKey: ["drive-courses", user?.id],
    queryFn: fetchCoursesApi,
    enabled: isAuthenticated,
    staleTime: 30_000,
  });

  const classesSummaryQuery = useQuery({
    queryKey: ["account", "classes-summary", user?.id],
    queryFn: () =>
      apiRequest<ClassesSummaryApiResponse>("/api/v1/classes/summary", {
        method: "GET",
        requireAuth: true,
      }),
    enabled: isAuthenticated,
    staleTime: 30_000,
  });

  // Option 2 RBAC: strictly gated with enabled: isTeacher (0 HTTP 401/403 for Guest & Student)
  const batchesQuery = useQuery({
    queryKey: ["account", "classroom-batches", user?.id],
    queryFn: () =>
      apiRequest<ClassroomBatchesApiResponse>(
        "/api/v1/classroom/batches?limit=15",
        {
          method: "GET",
          requireAuth: true,
        }
      ),
    enabled: isTeacher,
    staleTime: 30_000,
  });

  const mergedClasses = useMemo<MergedClassChip[]>(() => {
    if (!user) return [];
    const summaryMap = normalizeClassSummaryMap(classesSummaryQuery.data?.classes);
    const seen = new Set<string>();
    const list: MergedClassChip[] = [];

    // Nguồn chuẩn duy nhất: Classroom Drive (/api/v1/courses)
    for (const c of driveCoursesQuery.data?.courses || []) {
      const code = String(c.course_code || "").trim();
      if (!code || seen.has(code.toLowerCase())) continue;
      seen.add(code.toLowerCase());
      const stat = summaryMap[code];
      list.push({
        code,
        name: c.course_name,
        semester: c.semester,
        joinCode: c.join_code,
        isDrive: true,
        totalScans: stat ? stat.total_scans : c.submission_count,
        avgAiPct: stat ? stat.avg_ai_pct : null,
      });
    }

    for (const mc of user.managed_classes || []) {
      const code = String(mc.code || "").trim();
      if (!code || seen.has(code.toLowerCase())) continue;
      seen.add(code.toLowerCase());
      const stat = summaryMap[code];
      list.push({
        code,
        name: mc.name,
        semester: mc.semester,
        isDrive: false,
        totalScans: stat ? stat.total_scans : 0,
        avgAiPct: stat ? stat.avg_ai_pct : null,
      });
    }

    for (const stat of Object.values(summaryMap)) {
      const code = String(stat.class_code || "").trim();
      if (!code || seen.has(code.toLowerCase())) continue;
      seen.add(code.toLowerCase());
      list.push({
        code,
        isDrive: false,
        totalScans: stat.total_scans,
        avgAiPct: stat.avg_ai_pct,
      });
    }

    return list;
  }, [user, driveCoursesQuery.data, classesSummaryQuery.data]);

  const updateProfileMutation = useMutation({
    mutationFn: updateProfileApi,
    onSuccess: async (res) => {
      await setSession(res.access_token, res.user);
      setEditingProfile(false);
      setProfileError(null);
      setProfileSuccess(
        stripLeadingSymbols(res.message) || "Đã cập nhật thông tin hồ sơ."
      );
      triggerLightHaptic();
    },
    onError: (err) => {
      setProfileError(getApiErrorText(err));
    },
  });

  const unlinkGoogleMutation = useMutation({
    mutationFn: unlinkGoogleApi,
    onSuccess: async (res) => {
      await setSession(res.access_token, res.user);
      setProfileError(null);
      setProfileSuccess(
        stripLeadingSymbols(res.message) ||
          "Đã hủy liên kết tài khoản Google OAuth 2.0."
      );
      triggerLightHaptic();
    },
    onError: (err) => {
      setProfileError(getApiErrorText(err));
    },
  });

  const updateWhitelistMutation = useMutation({
    mutationFn: (nextList: string[]) =>
      updatePreferencesApi({ domain_whitelist: nextList }),
    onSuccess: async (res) => {
      await updateUser(res.user);
      setWhitelistFeedback({
        tone: "success",
        text: "Đã đồng bộ từ điển miễn trừ lên SQL Server.",
      });
      triggerLightHaptic();
    },
    onError: (err) => {
      setWhitelistFeedback({
        tone: "error",
        text: getApiErrorText(err),
      });
    },
  });

  const handleSaveProfile = () => {
    const trimmedName = profileFullName.trim();
    if (trimmedName.length < 2) {
      setProfileError("Họ và tên cần tối thiểu 2 ký tự.");
      return;
    }
    setProfileError(null);
    updateProfileMutation.mutate({
      full_name: trimmedName,
      academic_code: profileAcademicCode.trim(),
      school_name: profileSchool.trim(),
      department_name: profileDept.trim(),
      class_name: profileClass.trim(),
      default_preset: profilePreset,
    });
  };

  const handleGuestDemoLogin = async (role: "teacher" | "student") => {
    if (demoLoadingRole) return;
    setGuestAuthError(null);
    setDemoLoadingRole(role);
    const email =
      role === "teacher" ? "giangvien@veritext.ai" : "sinhvien@veritext.ai";
    try {
      const res = await loginApi(email, "123456");
      await setSession(res.access_token, res.user);
      await queryClient.invalidateQueries();
      triggerLightHaptic();
    } catch (err) {
      setGuestAuthError(getApiErrorText(err));
    } finally {
      setDemoLoadingRole(null);
    }
  };

  const handleConfirmLogout = async () => {
    if (loggingOut) return;
    setLoggingOut(true);
    try {
      await clearSession();
      queryClient.removeQueries({ queryKey: ["account"] });
      await queryClient.invalidateQueries();
      setLogoutModalOpen(false);
      triggerLightHaptic();
    } finally {
      setLoggingOut(false);
    }
  };

  const currentWhitelist = user?.preferences?.domain_whitelist ?? [];

  const handleAddWhitelistTerm = () => {
    if (!isAuthenticated || updateWhitelistMutation.isPending) return;
    const incoming = whitelistDraft
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (incoming.length === 0) {
      setWhitelistFeedback({
        tone: "error",
        text: "Nhập ít nhất một thuật ngữ chuyên ngành cần miễn trừ.",
      });
      return;
    }

    const existingLower = new Set(
      currentWhitelist.map((item) => item.trim().toLowerCase())
    );
    const additions: string[] = [];
    for (const term of incoming) {
      const lower = term.toLowerCase();
      if (!existingLower.has(lower)) {
        existingLower.add(lower);
        additions.push(term);
      }
    }

    if (additions.length === 0) {
      setWhitelistFeedback({
        tone: "error",
        text: "Thuật ngữ này đã tồn tại trong danh sách miễn trừ.",
      });
      return;
    }

    setWhitelistFeedback(null);
    setWhitelistDraft("");
    updateWhitelistMutation.mutate([...currentWhitelist, ...additions]);
  };

  const handleRemoveWhitelistTerm = (termToRemove: string) => {
    if (!isAuthenticated || updateWhitelistMutation.isPending) return;
    setWhitelistFeedback(null);
    const nextList = currentWhitelist.filter((item) => item !== termToRemove);
    updateWhitelistMutation.mutate(nextList);
  };

  const handleSaveServerUrl = async () => {
    const normalized = await setServerBaseUrl(draftUrl);
    setDraftUrl(normalized);
    queryClient.clear();
    setUrlSavedNotice(`Đã lưu địa chỉ máy chủ: ${normalized}`);
    triggerLightHaptic();
  };

  const handlePresetUsb = async () => {
    const normalized = await setServerBaseUrl("http://localhost:8000");
    setDraftUrl(normalized);
    queryClient.clear();
    setUrlSavedNotice("Đã chọn chế độ USB (http://localhost:8000).");
    triggerLightHaptic();
  };

  const handleResetServerUrl = async () => {
    await resetServerUrl();
    setDraftUrl(DEFAULT_SERVER_URL);
    setHealthData(null);
    setHealthError(null);
    setHealthCheckedUrl(null);
    queryClient.clear();
    setUrlSavedNotice(`Đã khôi phục mặc định (${DEFAULT_SERVER_URL}).`);
    triggerLightHaptic();
  };

  const handlePingHealth = async () => {
    if (checkingHealth) return;
    const normalized = normalizeServerUrl(draftUrl);
    setCheckingHealth(true);
    setHealthError(null);
    setUrlSavedNotice(null);
    try {
      const res = await pingHealth(normalized);
      if (!res || typeof res !== "object" || !res.models_loaded || typeof res.models_loaded !== "object") {
        throw new Error("Phản hồi /health không đúng cấu trúc của VeriText AI Backend.");
      }
      setHealthData(res);
      setHealthCheckedUrl(normalized);
      if (normalized !== serverBaseUrl) {
        const saved = await setServerBaseUrl(normalized);
        setDraftUrl(saved);
        queryClient.clear();
        setUrlSavedNotice(`Kết nối thành công và đã tự động lưu ${saved}`);
      }
      triggerLightHaptic();
    } catch (err) {
      setHealthData(null);
      setHealthCheckedUrl(normalized);
      setHealthError(getApiErrorText(err));
    } finally {
      setCheckingHealth(false);
    }
  };

  const handlePullRefresh = async () => {
    if (refreshing) return;
    setRefreshing(true);
    try {
      if (isAuthenticated) {
        try {
          const meRes = await fetchMeApi();
          if (meRes?.user) {
            await updateUser(meRes.user);
          }
        } catch {
          // Bỏ qua nếu server tạm gián đoạn; các query bên dưới sẽ hiển thị trạng thái lỗi rõ ràng
        }
        const tasks: Promise<unknown>[] = [classesSummaryQuery.refetch()];
        if (isTeacher) {
          tasks.push(batchesQuery.refetch());
        }
        await Promise.allSettled(tasks);
      } else {
        await handlePingHealth();
      }
    } finally {
      setRefreshing(false);
    }
  };

  const healthBadge = (() => {
    if (checkingHealth) {
      return { label: "Đang kiểm tra", tone: "info" as const };
    }
    if (healthError) {
      return { label: "Chưa kết nối", tone: "danger" as const };
    }
    if (healthData) {
      return healthData.ready
        ? { label: "Sẵn sàng", tone: "success" as const }
        : { label: "Đang nạp mô hình", tone: "warning" as const };
    }
    return { label: "Chưa kiểm tra", tone: "neutral" as const };
  })();

  const roleMeta = getRoleMeta(user?.role);
  const googleMeta = getGoogleAuthMeta(user);

  const modelStatusList = healthData?.models_loaded
    ? [
        { key: "phobert", label: "PhoBERT v4.4", loaded: Boolean(healthData.models_loaded.phobert) },
        ...(typeof healthData.models_loaded.phobert_v3_anchor === "boolean"
          ? [
              {
                key: "phobert_v3_anchor",
                label: "PhoBERT Anchor",
                loaded: healthData.models_loaded.phobert_v3_anchor,
              },
            ]
          : []),
        ...(typeof healthData.models_loaded.xlmr === "boolean"
          ? [{ key: "xlmr", label: "XLM-R 512", loaded: healthData.models_loaded.xlmr }]
          : []),
        ...(typeof healthData.models_loaded.gpt2_vi === "boolean"
          ? [{ key: "gpt2_vi", label: "GPT-2 VI", loaded: healthData.models_loaded.gpt2_vi }]
          : []),
        { key: "bert", label: "BERT", loaded: healthData.models_loaded.bert },
        { key: "roberta", label: "RoBERTa", loaded: healthData.models_loaded.roberta },
        {
          key: "longformer",
          label: "Longformer",
          loaded: healthData.models_loaded.longformer,
        },
        ...(typeof healthData.models_loaded.gpt2_en === "boolean"
          ? [{ key: "gpt2_en", label: "GPT-2 EN", loaded: healthData.models_loaded.gpt2_en }]
          : []),
        {
          key: "stacking",
          label: "Stacking EN",
          loaded: healthData.models_loaded.stacking_meta_learner,
        },
        ...(typeof healthData.models_loaded.vi_hybrid_stacking === "boolean"
          ? [
              {
                key: "vi_hybrid_stacking",
                label: "Blend VI",
                loaded: healthData.models_loaded.vi_hybrid_stacking,
              },
            ]
          : []),
      ]
    : [];

  return (
    <ScreenContainer
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={handlePullRefresh}
          tintColor={theme.text}
        />
      }
    >
      <View style={styles.pageHeader}>
        <Text style={[styles.pageTitle, { color: theme.text }]}>
          Tài khoản & Máy chủ
        </Text>
        <Text style={[styles.pageSubtitle, { color: theme.textSub }]}>
          Quản lý phiên đăng nhập RBAC, lớp học phần và kết nối FastAPI.
        </Text>
      </View>

      {/* SECTION 1: TÀI KHOẢN & VAI TRÒ */}
      <SectionHeader
        title="Tài khoản & Vai trò"
        right={<StatusBadge label={roleMeta.label} tone={roleMeta.tone} />}
      />

      {!isAuthenticated || !user ? (
        <Card style={styles.cardGap}>
          <View style={styles.guestTopRow}>
            <View
              style={[
                styles.iconSquare,
                {
                  backgroundColor: theme.secondaryBg,
                  borderColor: theme.border,
                },
              ]}
            >
              <Shield size={20} color={theme.text} />
            </View>
            <View style={styles.flex1}>
              <Text style={[styles.guestTitle, { color: theme.text }]}>
                Chế độ Khách — Kiểm tra nhanh & Quét QR công khai
              </Text>
              <Text style={[styles.guestDesc, { color: theme.textSub }]}>
                Bạn có thể kiểm định văn bản, ảnh OCR và tra cứu chứng chỉ QR
                ngay mà không cần đăng nhập. Đăng nhập để lưu lịch sử SQL Server
                và quản lý lớp học phần.
              </Text>
            </View>
          </View>

          {guestAuthError ? (
            <View
              style={[
                styles.inlineBanner,
                {
                  backgroundColor: theme.dangerBg,
                  borderColor: theme.dangerBorder,
                },
              ]}
            >
              <AlertCircle size={16} color={theme.danger} />
              <Text style={[styles.inlineBannerText, { color: theme.danger }]}>
                {guestAuthError}
              </Text>
            </View>
          ) : null}

          <AppButton
            label="Đăng nhập / Đăng ký"
            onPress={() => router.push("/auth")}
            disabled={demoLoadingRole !== null}
            icon={<LogIn size={16} color={theme.primaryText} />}
          />

          <View style={styles.twoColRow}>
            <AppButton
              label="Dùng thử Giảng viên"
              variant="secondary"
              compact
              loading={demoLoadingRole === "teacher"}
              disabled={demoLoadingRole !== null}
              icon={<BookOpen size={14} color={theme.secondaryText} />}
              onPress={() => handleGuestDemoLogin("teacher")}
              style={styles.flex1}
            />
            <AppButton
              label="Dùng thử Sinh viên"
              variant="outline"
              compact
              loading={demoLoadingRole === "student"}
              disabled={demoLoadingRole !== null}
              icon={<GraduationCap size={14} color={theme.text} />}
              onPress={() => handleGuestDemoLogin("student")}
              style={styles.flex1}
            />
          </View>
        </Card>
      ) : (
        <Card style={styles.cardGap}>
          <View style={styles.profileTopRow}>
            <View
              style={[
                styles.avatarCircle,
                { backgroundColor: theme.primaryBg },
              ]}
            >
              <Text
                style={[styles.avatarInitials, { color: theme.primaryText }]}
              >
                {getInitials(user.full_name)}
              </Text>
            </View>
            <View style={styles.flex1}>
              <Text
                numberOfLines={1}
                style={[styles.profileName, { color: theme.text }]}
              >
                {user.full_name}
              </Text>
              <Text
                numberOfLines={1}
                style={[styles.profileEmail, { color: theme.textSub }]}
              >
                {user.email}
              </Text>
              <View style={styles.profileBadgeRow}>
                <StatusBadge label={roleMeta.label} tone={roleMeta.tone} />
                <StatusBadge label={googleMeta.label} tone={googleMeta.tone} />
              </View>
            </View>
          </View>

          <Divider />

          <View
            style={[
              styles.editFormBox,
              {
                backgroundColor: theme.bgSubtle,
                borderColor: theme.border,
              },
            ]}
          >
            <View
              style={{
                flexDirection: "row",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 8,
              }}
            >
              <Text style={[styles.subCardTitle, { color: theme.text }]}>
                Liên kết Google OAuth 2.0
              </Text>
              <StatusBadge label={googleMeta.label} tone={googleMeta.tone} />
            </View>
            <Text style={[styles.guestDesc, { color: theme.textSub }]}>
              {googleMeta.detail}
            </Text>
            {googleMeta.linked && !googleMeta.pureGoogle ? (
              <AppButton
                label="Hủy liên kết Google"
                variant="outline"
                compact
                loading={unlinkGoogleMutation.isPending}
                onPress={() => unlinkGoogleMutation.mutate()}
              />
            ) : null}
          </View>

          <View style={styles.metaGrid}>
            <View style={styles.metaItem}>
              <Hash size={14} color={theme.textMuted} />
              <Text style={[styles.metaLabel, { color: theme.textMuted }]}>
                Mã số:
              </Text>
              <Text
                numberOfLines={1}
                style={[styles.metaValue, { color: theme.text }]}
              >
                {user.academic_code || "Chưa cập nhật"}
              </Text>
            </View>

            <View style={styles.metaItem}>
              <BookOpen size={14} color={theme.textMuted} />
              <Text style={[styles.metaLabel, { color: theme.textMuted }]}>
                Trường:
              </Text>
              <Text
                numberOfLines={1}
                style={[styles.metaValue, { color: theme.text }]}
              >
                {user.school_name || "Chưa cập nhật"}
              </Text>
            </View>

            <View style={styles.metaItem}>
              <Layers size={14} color={theme.textMuted} />
              <Text style={[styles.metaLabel, { color: theme.textMuted }]}>
                Khoa / Bộ môn:
              </Text>
              <Text
                numberOfLines={1}
                style={[styles.metaValue, { color: theme.text }]}
              >
                {user.department_name || "Chưa cập nhật"}
              </Text>
            </View>

            <View style={styles.metaItem}>
              <Users size={14} color={theme.textMuted} />
              <Text style={[styles.metaLabel, { color: theme.textMuted }]}>
                Lớp hành chính:
              </Text>
              <Text
                numberOfLines={1}
                style={[styles.metaValue, { color: theme.text }]}
              >
                {user.class_name || "Chưa cập nhật"}
              </Text>
            </View>

            <View style={styles.metaItem}>
              <SlidersHorizontal size={14} color={theme.textMuted} />
              <Text style={[styles.metaLabel, { color: theme.textMuted }]}>
                Ngưỡng mặc định:
              </Text>
              <Text
                numberOfLines={1}
                style={[styles.metaValue, { color: theme.text }]}
              >
                {getPresetLabel(user.default_preset)}
              </Text>
            </View>
          </View>

          {profileSuccess ? (
            <View
              style={[
                styles.inlineBanner,
                {
                  backgroundColor: theme.successBg,
                  borderColor: theme.successBorder,
                },
              ]}
            >
              <CircleCheck size={16} color={theme.success} />
              <Text style={[styles.inlineBannerText, { color: theme.success }]}>
                {profileSuccess}
              </Text>
            </View>
          ) : null}

          <View style={styles.twoColRow}>
            <AppButton
              label={editingProfile ? "Đóng chỉnh sửa" : "Chỉnh sửa hồ sơ"}
              variant="secondary"
              compact
              icon={
                editingProfile ? (
                  <ChevronUp size={15} color={theme.secondaryText} />
                ) : (
                  <SquarePen size={15} color={theme.secondaryText} />
                )
              }
              onPress={() => {
                if (editingProfile) {
                  setEditingProfile(false);
                  setProfileError(null);
                } else {
                  openEditProfile();
                }
              }}
              style={styles.flex1}
            />
            <AppButton
              label="Đăng xuất"
              variant="danger"
              compact
              icon={<LogOut size={15} color={theme.danger} />}
              onPress={() => setLogoutModalOpen(true)}
            />
          </View>

          {editingProfile ? (
            <View
              style={[
                styles.editFormBox,
                {
                  backgroundColor: theme.bgSubtle,
                  borderColor: theme.border,
                },
              ]}
            >
              <Text style={[styles.subCardTitle, { color: theme.text }]}>
                Cập nhật hồ sơ học thuật
              </Text>

              {profileError ? (
                <View
                  style={[
                    styles.inlineBanner,
                    {
                      backgroundColor: theme.dangerBg,
                      borderColor: theme.dangerBorder,
                    },
                  ]}
                >
                  <AlertCircle size={16} color={theme.danger} />
                  <Text
                    style={[styles.inlineBannerText, { color: theme.danger }]}
                  >
                    {profileError}
                  </Text>
                </View>
              ) : null}

              <TextField
                label="Họ và tên *"
                value={profileFullName}
                onChangeText={setProfileFullName}
                placeholder="Nhập họ và tên"
              />
              <TextField
                label="Mã số Sinh viên / Giảng viên"
                value={profileAcademicCode}
                onChangeText={setProfileAcademicCode}
                placeholder="VD: GV-CNTT-01 hoặc 22110045"
                autoCapitalize="characters"
              />
              <TextField
                label="Trường / Đơn vị"
                value={profileSchool}
                onChangeText={setProfileSchool}
                placeholder="VD: Đại học Bách khoa / Đại học Công nghệ"
              />
              <TextField
                label="Khoa / Bộ môn"
                value={profileDept}
                onChangeText={setProfileDept}
                placeholder="VD: Khoa Công nghệ Thông tin"
              />
              <TextField
                label="Lớp hành chính"
                value={profileClass}
                onChangeText={setProfileClass}
                placeholder="VD: SE2026-A"
              />

              <View style={styles.fieldGroup}>
                <Text style={[styles.smallLabel, { color: theme.textSub }]}>
                  Thể loại & ngưỡng kiểm tra AI mặc định
                </Text>
                <PresetChipPicker
                  value={profilePreset}
                  onChange={setProfilePreset}
                />
              </View>

              <View style={styles.twoColRow}>
                <AppButton
                  label="Hủy"
                  variant="outline"
                  compact
                  disabled={updateProfileMutation.isPending}
                  onPress={() => {
                    setEditingProfile(false);
                    setProfileError(null);
                  }}
                  style={styles.flex1}
                />
                <AppButton
                  label="Lưu hồ sơ"
                  compact
                  loading={updateProfileMutation.isPending}
                  icon={<Check size={15} color={theme.primaryText} />}
                  onPress={handleSaveProfile}
                  style={styles.flex1}
                />
              </View>
            </View>
          ) : null}
        </Card>
      )}

      {/* SECTION 2: LỚP HỌC, ĐỢT CHẤM LỚP & TỪ ĐIỂN MIỄN TRỪ (CHỈ KHI ĐÃ ĐĂNG NHẬP) */}
      {isAuthenticated && user ? (
        <>
          <SectionHeader
            title="Lớp học & Học thuật"
            subtitle="Thống kê lớp học phần, đợt chấm lớp và từ điển thuật ngữ cá nhân"
          />

          {/* Lớp học phần & số lượt quét */}
          <Card style={styles.cardGap}>
            <View style={styles.cardHeaderRow}>
              <View style={styles.cardTitleGroup}>
                <Users size={16} color={theme.textSub} />
                <Text style={[styles.subCardTitle, { color: theme.text }]}>
                  Lớp học phần (Classroom Drive)
                </Text>
              </View>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                <Pressable onPress={() => router.push("/(tabs)/classroom" as Href)}>
                  <Text style={{ fontSize: 12, fontWeight: "700", color: theme.info }}>
                    Mở lớp →
                  </Text>
                </Pressable>
                <Pressable
                  onPress={() => {
                    void driveCoursesQuery.refetch();
                    void classesSummaryQuery.refetch();
                  }}
                  hitSlop={8}
                  disabled={classesSummaryQuery.isFetching || driveCoursesQuery.isFetching}
                >
                  <RefreshCw size={15} color={theme.textMuted} />
                </Pressable>
              </View>
            </View>

            {classesSummaryQuery.isLoading ? (
              <View style={styles.inlineLoadingRow}>
                <ActivityIndicator size="small" color={theme.text} />
                <Text style={[styles.mutedNote, { color: theme.textSub }]}>
                  Đang tải thống kê lớp học...
                </Text>
              </View>
            ) : classesSummaryQuery.isError ? (
              <ErrorState
                title="Không thể tải thống kê lớp"
                message={getApiErrorText(classesSummaryQuery.error)}
                onRetry={() => classesSummaryQuery.refetch()}
              />
            ) : mergedClasses.length === 0 ? (
              <Text style={[styles.mutedNote, { color: theme.textSub }]}>
                Chưa có lớp học phần nào được gắn mã lớp trong lịch sử kiểm
                định.
              </Text>
            ) : (
              <View style={styles.chipWrap}>
                {mergedClasses.map((cls) => (
                  <Pressable
                    key={cls.code}
                    onPress={() => router.push("/(tabs)/classroom" as Href)}
                    style={[
                      styles.classChip,
                      {
                        backgroundColor: theme.bgSubtle,
                        borderColor: cls.isDrive ? theme.text : theme.border,
                      },
                    ]}
                  >
                    <View style={styles.classChipTop}>
                      <Text
                        style={[styles.classChipCode, { color: theme.text }]}
                      >
                        {cls.code}
                      </Text>
                      <View
                        style={[
                          styles.countPill,
                          {
                            backgroundColor: theme.card,
                            borderColor: theme.border,
                          },
                        ]}
                      >
                        <Text
                          style={[
                            styles.countPillText,
                            { color: theme.textSub },
                          ]}
                        >
                          {cls.joinCode ? cls.joinCode : `${cls.totalScans} bài`}
                        </Text>
                      </View>
                    </View>
                    {cls.name ? (
                      <Text
                        numberOfLines={1}
                        style={[styles.classChipName, { color: theme.textSub }]}
                      >
                        {cls.name}
                      </Text>
                    ) : null}
                    {cls.avgAiPct !== null && cls.totalScans > 0 ? (
                      <Text
                        style={[
                          styles.classChipStat,
                          { color: theme.textMuted },
                        ]}
                      >
                        AI TB: {cls.avgAiPct.toFixed(1)}%
                      </Text>
                    ) : null}
                  </Pressable>
                ))}
              </View>
            )}
          </Card>

          {/* Đợt chấm lớp đã lưu (Chỉ Giảng viên / Admin) */}
          {isTeacher ? (
            <Card style={styles.cardGap}>
              <View style={styles.cardHeaderRow}>
                <View style={styles.cardTitleGroup}>
                  <FolderKanban size={16} color={theme.textSub} />
                  <Text style={[styles.subCardTitle, { color: theme.text }]}>
                    Đợt chấm lớp đã lưu
                  </Text>
                </View>
                <Pressable
                  onPress={() => batchesQuery.refetch()}
                  hitSlop={8}
                  disabled={batchesQuery.isFetching}
                >
                  <RefreshCw size={15} color={theme.textMuted} />
                </Pressable>
              </View>

              {batchesQuery.isLoading ? (
                <LoadingBlock message="Đang tải danh sách đợt chấm lớp..." />
              ) : batchesQuery.isError ? (
                <ErrorState
                  title="Không thể tải đợt chấm lớp"
                  message={getApiErrorText(batchesQuery.error)}
                  onRetry={() => batchesQuery.refetch()}
                />
              ) : !batchesQuery.data || batchesQuery.data.batches.length === 0 ? (
                <EmptyState
                  title="Chưa có đợt chấm lớp nào"
                  description="Tải lên tệp .ZIP bài nộp lớp học từ Web Workspace hoặc công cụ Chấm lớp để xem xếp hạng sinh viên tại đây."
                  icon={<FolderKanban size={20} color={theme.textSub} />}
                />
              ) : (
                <View style={styles.batchList}>
                  {batchesQuery.data.batches.map((batch) => (
                    <Pressable
                      key={batch.id}
                      onPress={() => router.push(`/classroom/${batch.id}`)}
                      style={({ pressed }) => [
                        styles.batchRowCard,
                        {
                          backgroundColor: theme.bgSubtle,
                          borderColor: theme.border,
                          opacity: pressed ? 0.8 : 1,
                        },
                      ]}
                    >
                      <View style={styles.batchHeader}>
                        <View style={styles.flex1}>
                          <Text
                            numberOfLines={1}
                            style={[styles.batchName, { color: theme.text }]}
                          >
                            {batch.batch_name}
                          </Text>
                          <Text
                            style={[
                              styles.batchMeta,
                              { color: theme.textMuted },
                            ]}
                          >
                            {batch.class_code ? `${batch.class_code} · ` : ""}
                            {formatCompactDate(batch.created_at)} · AI TB{" "}
                            {formatPercent(batch.avg_ai_probability)}
                          </Text>
                        </View>
                        <ChevronRight size={18} color={theme.textMuted} />
                      </View>

                      <View style={styles.batchBadgeRow}>
                        <StatusBadge
                          label={`${batch.total_files} bài`}
                          tone="neutral"
                        />
                        <StatusBadge
                          label={`${batch.high_risk_count} nguy cơ cao`}
                          tone={batch.high_risk_count > 0 ? "danger" : "success"}
                        />
                        <StatusBadge
                          label={`${batch.similarity_pair_count} cặp tương đồng`}
                          tone={
                            batch.similarity_pair_count > 0
                              ? "warning"
                              : "neutral"
                          }
                        />
                      </View>
                    </Pressable>
                  ))}
                </View>
              )}
            </Card>
          ) : null}

          {/* Từ điển thuật ngữ miễn trừ (Domain Whitelist) */}
          <Card style={styles.cardGap}>
            <View style={styles.cardHeaderRow}>
              <View style={styles.cardTitleGroup}>
                <BookmarkCheck size={16} color={theme.textSub} />
                <Text style={[styles.subCardTitle, { color: theme.text }]}>
                  Từ điển thuật ngữ miễn trừ
                </Text>
              </View>
              <Text style={[styles.countMuted, { color: theme.textMuted }]}>
                {currentWhitelist.length} mục
              </Text>
            </View>

            <Text style={[styles.mutedNote, { color: theme.textSub }]}>
              Các cụm từ chuyên ngành bên dưới được loại trừ khỏi danh sách văn
              mẫu AI khi phân tích XAI.
            </Text>

            <View style={styles.whitelistInputRow}>
              <View style={styles.flex1}>
                <TextField
                  placeholder="VD: học sâu, Transformer, PhoBERT"
                  value={whitelistDraft}
                  onChangeText={setWhitelistDraft}
                  returnKeyType="done"
                  onSubmitEditing={handleAddWhitelistTerm}
                />
              </View>
              <AppButton
                label="Thêm"
                compact
                loading={updateWhitelistMutation.isPending}
                icon={<Plus size={15} color={theme.primaryText} />}
                onPress={handleAddWhitelistTerm}
              />
            </View>

            {whitelistFeedback ? (
              <View
                style={[
                  styles.inlineBanner,
                  {
                    backgroundColor:
                      whitelistFeedback.tone === "error"
                        ? theme.dangerBg
                        : theme.successBg,
                    borderColor:
                      whitelistFeedback.tone === "error"
                        ? theme.dangerBorder
                        : theme.successBorder,
                  },
                ]}
              >
                {whitelistFeedback.tone === "error" ? (
                  <AlertCircle size={15} color={theme.danger} />
                ) : (
                  <CircleCheck size={15} color={theme.success} />
                )}
                <Text
                  style={[
                    styles.inlineBannerText,
                    {
                      color:
                        whitelistFeedback.tone === "error"
                          ? theme.danger
                          : theme.success,
                    },
                  ]}
                >
                  {whitelistFeedback.text}
                </Text>
              </View>
            ) : null}

            {currentWhitelist.length === 0 ? (
              <Text style={[styles.mutedNote, { color: theme.textMuted }]}>
                Danh sách đang trống. Thêm thuật ngữ chuyên ngành hoặc nhiều từ
                ngăn cách bởi dấu phẩy.
              </Text>
            ) : (
              <View style={styles.chipWrap}>
                {currentWhitelist.map((term) => (
                  <View
                    key={term}
                    style={[
                      styles.termChip,
                      {
                        backgroundColor: theme.secondaryBg,
                        borderColor: theme.border,
                      },
                    ]}
                  >
                    <Text style={[styles.termChipText, { color: theme.text }]}>
                      {term}
                    </Text>
                    <Pressable
                      onPress={() => handleRemoveWhitelistTerm(term)}
                      disabled={updateWhitelistMutation.isPending}
                      hitSlop={6}
                      accessibilityRole="button"
                      accessibilityLabel={`Xóa thuật ngữ ${term}`}
                    >
                      <X size={13} color={theme.textMuted} />
                    </Pressable>
                  </View>
                ))}
              </View>
            )}
          </Card>
        </>
      ) : null}

      {/* SECTION 3: KẾT NỐI MÁY CHỦ FASTAPI (LUÔN HIỂN THỊ CHO CẢ KHÁCH & ĐÃ ĐĂNG NHẬP) */}
      <SectionHeader
        title="Kết nối Máy chủ FastAPI"
        right={<StatusBadge label={healthBadge.label} tone={healthBadge.tone} />}
      />

      <Card style={styles.cardGap}>
        <View style={styles.cardHeaderRow}>
          <View style={styles.cardTitleGroup}>
            <Server size={16} color={theme.textSub} />
            <Text style={[styles.subCardTitle, { color: theme.text }]}>
              Địa chỉ API Backend
            </Text>
          </View>
        </View>

        <TextField
          label="Server Base URL"
          placeholder="http://192.168.1.x:8000"
          value={draftUrl}
          onChangeText={(txt) => {
            setDraftUrl(txt);
            setUrlSavedNotice(null);
          }}
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="url"
          returnKeyType="done"
          onSubmitEditing={handleSaveServerUrl}
        />

        <View style={styles.serverActionRow}>
          <AppButton
            label="Lưu"
            compact
            icon={<Check size={14} color={theme.primaryText} />}
            onPress={handleSaveServerUrl}
            style={styles.saveUrlBtn}
          />
          <AppButton
            label="USB: localhost:8000"
            variant="secondary"
            compact
            icon={<Usb size={14} color={theme.secondaryText} />}
            onPress={handlePresetUsb}
            style={styles.flex1}
          />
          <AppButton
            label="Reset"
            variant="outline"
            compact
            icon={<RotateCcw size={14} color={theme.text} />}
            onPress={handleResetServerUrl}
          />
        </View>

        <AppButton
          label="Kiểm tra kết nối (/health)"
          variant="outline"
          loading={checkingHealth}
          icon={<RefreshCw size={15} color={theme.text} />}
          onPress={handlePingHealth}
        />

        {urlSavedNotice ? (
          <View
            style={[
              styles.inlineBanner,
              {
                backgroundColor: theme.infoBg,
                borderColor: theme.infoBorder,
              },
            ]}
          >
            <CircleCheck size={15} color={theme.info} />
            <Text style={[styles.inlineBannerText, { color: theme.info }]}>
              {urlSavedNotice}
            </Text>
          </View>
        ) : null}

        {healthError ? (
          <View
            style={[
              styles.inlineBanner,
              {
                backgroundColor: theme.dangerBg,
                borderColor: theme.dangerBorder,
              },
            ]}
          >
            <AlertCircle size={16} color={theme.danger} />
            <Text style={[styles.inlineBannerText, { color: theme.danger }]}>
              {healthError}
            </Text>
          </View>
        ) : null}

        {healthData ? (
          <View
            style={[
              styles.healthBox,
              {
                backgroundColor: theme.bgSubtle,
                borderColor: theme.border,
              },
            ]}
          >
            <View style={styles.healthRow}>
              <Cpu size={15} color={theme.textSub} />
              <Text style={[styles.healthLabel, { color: theme.textSub }]}>
                Thiết bị suy luận:
              </Text>
              <Text
                numberOfLines={1}
                style={[styles.healthValueMono, { color: theme.text }]}
              >
                {healthData.device || "unknown"}
              </Text>
            </View>
            {healthCheckedUrl ? (
              <Text
                numberOfLines={1}
                style={[styles.healthUrlHint, { color: theme.textMuted }]}
              >
                Endpoint: {healthCheckedUrl}/health
              </Text>
            ) : null}
            <View style={styles.modelPillWrap}>
              {modelStatusList.map((m) => (
                <View
                  key={m.key}
                  style={[
                    styles.modelPill,
                    {
                      backgroundColor: m.loaded
                        ? theme.successBg
                        : theme.dangerBg,
                      borderColor: m.loaded
                        ? theme.successBorder
                        : theme.dangerBorder,
                    },
                  ]}
                >
                  <View
                    style={[
                      styles.modelDot,
                      { backgroundColor: m.loaded ? theme.success : theme.danger },
                    ]}
                  />
                  <Text
                    style={[
                      styles.modelPillText,
                      { color: m.loaded ? theme.success : theme.danger },
                    ]}
                  >
                    {m.label}
                  </Text>
                </View>
              ))}
            </View>
          </View>
        ) : null}

        <View
          style={[
            styles.tipBox,
            { backgroundColor: theme.bgSubtle, borderColor: theme.border },
          ]}
        >
          <View style={styles.tipItem}>
            <Usb size={14} color={theme.textSub} style={styles.tipIcon} />
            <Text style={[styles.tipText, { color: theme.textSub }]}>
              Cáp USB Android: chạy{" "}
              <Text style={[styles.monoInline, { color: theme.text }]}>
                adb reverse tcp:8000 tcp:8000
              </Text>{" "}
              trên laptop, sau đó dùng{" "}
              <Text style={[styles.monoInline, { color: theme.text }]}>
                http://localhost:8000
              </Text>
              .
            </Text>
          </View>
          <View style={styles.tipItem}>
            <Wifi size={14} color={theme.textSub} style={styles.tipIcon} />
            <Text style={[styles.tipText, { color: theme.textSub }]}>
              Wi-Fi LAN: dùng cùng mạng Wi-Fi với laptop và nhập địa chỉ{" "}
              <Text style={[styles.monoInline, { color: theme.text }]}>
                http://192.168.x.x:8000
              </Text>{" "}
              hiển thị khi bật server.
            </Text>
          </View>
        </View>
      </Card>

      {/* SECTION 4: GIAO DIỆN */}
      <SectionHeader title="Giao diện" />

      <Card style={styles.cardGap}>
        <View style={styles.cardTitleGroup}>
          <SunMoon size={16} color={theme.textSub} />
          <Text style={[styles.subCardTitle, { color: theme.text }]}>
            Chế độ hiển thị Paper & Graphite
          </Text>
        </View>
        <SegmentedControl<ThemeMode>
          value={themeMode}
          onChange={(next) => {
            setThemeMode(next).catch(() => undefined);
            triggerLightHaptic();
          }}
          options={[
            { value: "system", label: "Hệ thống" },
            { value: "light", label: "Sáng" },
            { value: "dark", label: "Tối" },
          ]}
        />
      </Card>

      {/* CUSTOM FLAT LOGOUT CONFIRMATION MODAL */}
      <Modal
        visible={logoutModalOpen}
        transparent
        animationType="fade"
        onRequestClose={() => {
          if (!loggingOut) setLogoutModalOpen(false);
        }}
      >
        <View style={[styles.modalOverlay, { backgroundColor: theme.overlay }]}>
          <View
            style={[
              styles.modalCard,
              { backgroundColor: theme.card, borderColor: theme.border },
            ]}
          >
            <View
              style={[
                styles.modalIconBox,
                {
                  backgroundColor: theme.dangerBg,
                  borderColor: theme.dangerBorder,
                },
              ]}
            >
              <UserRound size={20} color={theme.danger} />
            </View>
            <Text style={[styles.modalTitle, { color: theme.text }]}>
              Đăng xuất khỏi tài khoản?
            </Text>
            <Text style={[styles.modalDesc, { color: theme.textSub }]}>
              Ứng dụng sẽ chuyển về Chế độ Khách (chỉ kiểm tra nhanh và quét QR
              công khai). Dữ liệu đã lưu trên SQL Server vẫn được giữ nguyên.
            </Text>
            <View style={styles.modalActions}>
              <AppButton
                label="Hủy"
                variant="outline"
                compact
                disabled={loggingOut}
                onPress={() => setLogoutModalOpen(false)}
                style={styles.flex1}
              />
              <AppButton
                label="Đăng xuất"
                variant="danger"
                compact
                loading={loggingOut}
                icon={<LogOut size={14} color={theme.danger} />}
                onPress={handleConfirmLogout}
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
  flex1: {
    flex: 1,
  },
  pageHeader: {
    gap: 4,
    marginBottom: 4,
  },
  pageTitle: {
    fontSize: 22,
    fontWeight: "700",
    letterSpacing: -0.4,
  },
  pageSubtitle: {
    fontSize: 13.5,
    lineHeight: 19,
  },
  cardGap: {
    gap: SPACING.md,
  },
  guestTopRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: SPACING.md,
  },
  iconSquare: {
    width: 44,
    height: 44,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  guestTitle: {
    fontSize: 15,
    fontWeight: "700",
    lineHeight: 21,
  },
  guestDesc: {
    fontSize: 13,
    lineHeight: 19,
    marginTop: 4,
  },
  twoColRow: {
    flexDirection: "row",
    gap: SPACING.sm,
  },
  profileTopRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.md,
  },
  avatarCircle: {
    width: 52,
    height: 52,
    borderRadius: RADIUS.full,
    alignItems: "center",
    justifyContent: "center",
  },
  avatarInitials: {
    fontSize: 18,
    fontWeight: "700",
    letterSpacing: 0.4,
  },
  profileName: {
    fontSize: 16,
    fontWeight: "700",
    letterSpacing: -0.2,
  },
  profileEmail: {
    fontSize: 13,
    marginTop: 2,
  },
  profileBadgeRow: {
    marginTop: 6,
  },
  metaGrid: {
    gap: 8,
  },
  metaItem: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  metaLabel: {
    fontSize: 12.5,
    fontWeight: "500",
  },
  metaValue: {
    flex: 1,
    fontSize: 13,
    fontWeight: "600",
    textAlign: "right",
  },
  editFormBox: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: SPACING.md,
    gap: SPACING.md,
  },
  fieldGroup: {
    gap: 6,
  },
  smallLabel: {
    fontSize: 13,
    fontWeight: "600",
  },
  cardHeaderRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: SPACING.sm,
  },
  cardTitleGroup: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  subCardTitle: {
    fontSize: 14.5,
    fontWeight: "700",
  },
  countMuted: {
    fontSize: 12,
    fontWeight: "600",
    fontVariant: ["tabular-nums"],
  },
  inlineLoadingRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingVertical: 6,
  },
  mutedNote: {
    fontSize: 13,
    lineHeight: 19,
  },
  chipWrap: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: SPACING.sm,
  },
  classChip: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingHorizontal: 12,
    paddingVertical: 9,
    minWidth: "47%",
    flexGrow: 1,
    gap: 3,
  },
  classChipTop: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  classChipCode: {
    fontSize: 13.5,
    fontWeight: "700",
    fontVariant: ["tabular-nums"],
  },
  countPill: {
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 8,
    paddingVertical: 2,
  },
  countPillText: {
    fontSize: 11,
    fontWeight: "600",
    fontVariant: ["tabular-nums"],
  },
  classChipName: {
    fontSize: 12,
  },
  classChipStat: {
    fontSize: 11.5,
    fontVariant: ["tabular-nums"],
  },
  batchList: {
    gap: SPACING.sm,
  },
  batchRowCard: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: SPACING.md,
    gap: 10,
  },
  batchHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  batchName: {
    fontSize: 14,
    fontWeight: "700",
  },
  batchMeta: {
    fontSize: 12,
    marginTop: 2,
    fontVariant: ["tabular-nums"],
  },
  batchBadgeRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
  },
  whitelistInputRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.sm,
  },
  termChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 11,
    paddingVertical: 6,
  },
  termChipText: {
    fontSize: 12.5,
    fontWeight: "500",
  },
  serverActionRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.sm,
  },
  saveUrlBtn: {
    minWidth: 74,
  },
  inlineBanner: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 8,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingHorizontal: 12,
    paddingVertical: 10,
  },
  inlineBannerText: {
    flex: 1,
    fontSize: 12.5,
    lineHeight: 18,
    fontWeight: "500",
  },
  healthBox: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: SPACING.md,
    gap: 10,
  },
  healthRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  healthLabel: {
    fontSize: 12.5,
    fontWeight: "600",
  },
  healthValueMono: {
    flex: 1,
    fontSize: 12.5,
    fontWeight: "700",
    textAlign: "right",
    fontVariant: ["tabular-nums"],
  },
  healthUrlHint: {
    fontSize: 11.5,
    fontVariant: ["tabular-nums"],
  },
  modelPillWrap: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
  },
  modelPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  modelDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
  },
  modelPillText: {
    fontSize: 12,
    fontWeight: "600",
  },
  tipBox: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: SPACING.md,
    gap: 8,
  },
  tipItem: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 8,
  },
  tipIcon: {
    marginTop: 2,
  },
  tipText: {
    flex: 1,
    fontSize: 12,
    lineHeight: 18,
  },
  monoInline: {
    fontWeight: "600",
    fontVariant: ["tabular-nums"],
  },
  modalOverlay: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    padding: SPACING.xl,
  },
  modalCard: {
    width: "100%",
    maxWidth: 380,
    borderWidth: 1,
    borderRadius: RADIUS.lg,
    padding: SPACING.xl,
    gap: SPACING.md,
  },
  modalIconBox: {
    width: 44,
    height: 44,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  modalTitle: {
    fontSize: 16,
    fontWeight: "700",
  },
  modalDesc: {
    fontSize: 13,
    lineHeight: 19,
  },
  modalActions: {
    flexDirection: "row",
    gap: SPACING.sm,
    marginTop: 4,
  },
});
