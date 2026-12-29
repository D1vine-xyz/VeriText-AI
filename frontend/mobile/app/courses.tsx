import React, { useEffect, useState } from "react";
import {
  Pressable,
  RefreshControl,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { router, type Href } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Bell,
  ChevronRight,
  FolderOpen,
  GraduationCap,
  KeyRound,
  Plus,
  PlusCircle,
  User,
  Users,
} from "lucide-react-native";
import { loginApi } from "../src/api/auth";
import {
  createAssignmentApi,
  createCourseApi,
  fetchCourseDetailApi,
  fetchCoursesApi,
  fetchNotificationsSummaryApi,
  joinCourseByCodeApi,
  type CourseSummaryItem,
  type SubmissionReviewStatus,
} from "../src/api/courses";
import {
  AppButton,
  Card,
  EmptyState,
  ErrorState,
  LoadingBlock,
  PresetChipPicker,
  ScreenContainer,
  StatusBadge,
} from "../src/components/ui/Primitives";
import type { StrictnessPreset } from "../src/api/types";
import {
  getPresetMeta,
  getPresetShortLabel,
  normalizePreset,
} from "../src/constants/presets";
import { isTeacherUser, useAuthStore } from "../src/stores/authStore";
import { RADIUS, SPACING, useAppTheme } from "../src/theme/theme";
import type { SemanticTone } from "../src/utils/formatters";

function getSubStatusInfo(status?: SubmissionReviewStatus): {
  label: string;
  tone: SemanticTone;
} {
  switch (status) {
    case "approved":
      return { label: "Đạt yêu cầu", tone: "success" };
    case "revise":
      return { label: "Cần sửa lại", tone: "warning" };
    case "interview":
      return { label: "Mời trao đổi", tone: "danger" };
    default:
      return { label: "Chờ duyệt", tone: "neutral" };
  }
}

export function CoursesContent({ embeddedInTab = false }: { embeddedInTab?: boolean }) {
  const theme = useAppTheme();
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const setSession = useAuthStore((s) => s.setSession);
  const isAuthenticated = Boolean(user && token);
  const teacherMode = isTeacherUser(user);

  const [demoLoading, setDemoLoading] = useState<"teacher" | "student" | null>(null);
  const [demoErr, setDemoErr] = useState<string | null>(null);

  // Student join form
  const [joinCode, setJoinCode] = useState("");
  const [joinMsg, setJoinMsg] = useState<string | null>(null);
  const [joinErr, setJoinErr] = useState<string | null>(null);

  // Teacher create course inline form
  const [showCreateCourse, setShowCreateCourse] = useState(false);
  const [newCourseCode, setNewCourseCode] = useState("");
  const [newCourseName, setNewCourseName] = useState("");
  const [newCourseSem, setNewCourseSem] = useState("HK1 2026-2027");
  const [courseFormMsg, setCourseFormMsg] = useState<string | null>(null);
  const [courseFormErr, setCourseFormErr] = useState<string | null>(null);

  // Teacher create assignment inline form
  const [showCreateAssign, setShowCreateAssign] = useState(false);
  const [newAssignTitle, setNewAssignTitle] = useState("");
  const [newAssignInst, setNewAssignInst] = useState("");
  const [newAssignPreset, setNewAssignPreset] = useState<StrictnessPreset>(
    normalizePreset(user?.default_preset)
  );
  const [assignFormMsg, setAssignFormMsg] = useState<string | null>(null);
  const [assignFormErr, setAssignFormErr] = useState<string | null>(null);

  const [selectedCourseId, setSelectedCourseId] = useState<number | null>(null);

  useEffect(() => {
    setSelectedCourseId(null);
  }, [user?.id]);

  const coursesQuery = useQuery({
    queryKey: ["drive-courses", user?.id],
    queryFn: fetchCoursesApi,
    enabled: isAuthenticated,
  });

  const notifQuery = useQuery({
    queryKey: ["notifications-summary", user?.id],
    queryFn: fetchNotificationsSummaryApi,
    enabled: isAuthenticated,
    staleTime: 20_000,
  });

  const loadedCourses = coursesQuery.data?.courses ?? [];
  const activeCourseId =
    (selectedCourseId !== null && loadedCourses.some((c) => c.id === selectedCourseId)
      ? selectedCourseId
      : null) ??
    loadedCourses[0]?.id ??
    null;

  const courseDetailQuery = useQuery({
    queryKey: ["drive-course-detail", user?.id, activeCourseId],
    queryFn: () => fetchCourseDetailApi(activeCourseId as number),
    enabled: isAuthenticated && Boolean(activeCourseId),
  });

  const joinMutation = useMutation({
    mutationFn: (code: string) => joinCourseByCodeApi(code),
    onSuccess: (res) => {
      setJoinErr(null);
      setJoinMsg(res.message);
      setJoinCode("");
      setSelectedCourseId(res.course.id);
      queryClient.invalidateQueries({ queryKey: ["drive-courses"] });
      queryClient.invalidateQueries({ queryKey: ["drive-course-detail"] });
      queryClient.invalidateQueries({ queryKey: ["notifications-summary"] });
    },
    onError: (err: unknown) => {
      setJoinMsg(null);
      setJoinErr(
        err instanceof Error ? err.message : "Không thể tham gia lớp học."
      );
    },
  });

  const createCourseMutation = useMutation({
    mutationFn: () =>
      createCourseApi({
        course_code: newCourseCode.trim(),
        course_name: newCourseName.trim(),
        semester: newCourseSem.trim() || "HK1 2026-2027",
      }),
    onSuccess: (res) => {
      setCourseFormErr(null);
      setCourseFormMsg(
        `Đã tạo lớp ${res.course.course_code} — Mã mời: ${res.course.join_code}`
      );
      setNewCourseCode("");
      setNewCourseName("");
      setShowCreateCourse(false);
      setSelectedCourseId(res.course.id);
      queryClient.invalidateQueries({ queryKey: ["drive-courses"] });
      queryClient.invalidateQueries({ queryKey: ["drive-course-detail"] });
    },
    onError: (err: unknown) => {
      setCourseFormMsg(null);
      setCourseFormErr(
        err instanceof Error ? err.message : "Không thể tạo lớp học."
      );
    },
  });

  const createAssignMutation = useMutation({
    mutationFn: () => {
      const meta = getPresetMeta(newAssignPreset);
      return createAssignmentApi(activeCourseId as number, {
        title: newAssignTitle.trim(),
        instructions: newAssignInst.trim(),
        threshold: meta.threshold,
        strictness_preset: meta.key,
        filter_quotes: meta.recommendedFilterQuotes,
        filter_references: meta.recommendedFilterReferences,
        allow_student_see_ai: true,
        allow_resubmit: true,
      });
    },
    onSuccess: () => {
      setAssignFormErr(null);
      setAssignFormMsg("Đã mở đợt nộp bài mới thành công!");
      setNewAssignTitle("");
      setNewAssignInst("");
      setShowCreateAssign(false);
      queryClient.invalidateQueries({ queryKey: ["drive-course-detail"] });
      queryClient.invalidateQueries({ queryKey: ["drive-courses"] });
      queryClient.invalidateQueries({ queryKey: ["notifications-summary"] });
    },
    onError: (err: unknown) => {
      setAssignFormMsg(null);
      setAssignFormErr(
        err instanceof Error ? err.message : "Không thể tạo đợt nộp bài."
      );
    },
  });

  const handleDemoLogin = async (role: "teacher" | "student") => {
    setDemoErr(null);
    setDemoLoading(role);
    try {
      const email =
        role === "teacher" ? "giangvien@veritext.ai" : "sinhvien@veritext.ai";
      const res = await loginApi(email, "123456");
      await setSession(res.access_token, res.user);
    } catch (err: unknown) {
      setDemoErr(
        err instanceof Error
          ? err.message
          : "Không thể đăng nhập dùng thử. Kiểm tra máy chủ FastAPI."
      );
    } finally {
      setDemoLoading(null);
    }
  };

  const handleBack = () => {
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace("/(tabs)" as Href);
    }
  };

  if (!isAuthenticated) {
    return (
      <ScreenContainer>
        <View style={styles.topRow}>
          {!embeddedInTab ? (
            <Pressable
              onPress={handleBack}
              style={[
                styles.backBtn,
                { backgroundColor: theme.card, borderColor: theme.border },
              ]}
              accessibilityLabel="Quay lại"
            >
              <ArrowLeft size={18} color={theme.text} />
            </Pressable>
          ) : null}
          <View style={styles.flex1}>
            <Text style={[styles.title, { color: theme.text }]}>
              Lớp Học & Nộp Bài
            </Text>
            <Text style={[styles.subtitle, { color: theme.textSub }]}>
              Kho lưu bài trực tuyến đồng bộ thời gian thực với Web & SQL Server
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
            Đăng nhập để vào Lớp Học & Nộp Bài
          </Text>
          <Text style={[styles.guestDesc, { color: theme.textSub }]}>
            Sinh viên nhập mã mời (VD: VT-23D5) để nộp bài v1 → v2 và nhận lời
            phê. Giảng viên tạo lớp, mở đợt nộp bài, xem trùng lặp chéo và duyệt
            nhanh ngay trên điện thoại.
          </Text>
          {demoErr ? (
            <Text style={[styles.feedbackText, { color: theme.danger }]}>
              {demoErr}
            </Text>
          ) : null}
          <View style={styles.guestActions}>
            <AppButton
              label="Đăng nhập / Đăng ký"
              onPress={() => router.push("/auth" as Href)}
              icon={<KeyRound size={16} color={theme.primaryText} />}
              disabled={demoLoading !== null}
            />
            <AppButton
              label="Dùng thử Giảng viên"
              variant="outline"
              loading={demoLoading === "teacher"}
              disabled={demoLoading !== null && demoLoading !== "teacher"}
              icon={<GraduationCap size={16} color={theme.text} />}
              onPress={() => handleDemoLogin("teacher")}
            />
            <AppButton
              label="Dùng thử Sinh viên"
              variant="secondary"
              loading={demoLoading === "student"}
              disabled={demoLoading !== null && demoLoading !== "student"}
              icon={<User size={16} color={theme.secondaryText} />}
              onPress={() => handleDemoLogin("student")}
            />
          </View>
        </Card>
      </ScreenContainer>
    );
  }

  const courses: CourseSummaryItem[] = coursesQuery.data?.courses ?? [];
  const detail = courseDetailQuery.data;
  const notifItems = notifQuery.data?.items ?? [];

  const handleRefresh = () => {
    void coursesQuery.refetch();
    void notifQuery.refetch();
    if (activeCourseId) void courseDetailQuery.refetch();
  };

  return (
    <ScreenContainer
      refreshControl={
        <RefreshControl
          refreshing={
            coursesQuery.isRefetching ||
            courseDetailQuery.isRefetching ||
            notifQuery.isRefetching
          }
          onRefresh={handleRefresh}
          tintColor={theme.text}
        />
      }
    >
      {/* Top Bar */}
      <View style={styles.topRow}>
        {!embeddedInTab ? (
          <Pressable
            onPress={handleBack}
            style={[
              styles.backBtn,
              { backgroundColor: theme.card, borderColor: theme.border },
            ]}
            accessibilityLabel="Quay lại"
          >
            <ArrowLeft size={18} color={theme.text} />
          </Pressable>
        ) : null}
        <View style={styles.flex1}>
          <Text style={[styles.title, { color: theme.text }]}>
            Lớp Học & Nộp Bài
          </Text>
          <Text style={[styles.subtitle, { color: theme.textSub }]}>
            {teacherMode
              ? "Tạo lớp, mở đợt thu bài & phê duyệt ngay trên Mobile"
              : "Nhập mã lớp (VT-23D5), nộp bài v1 → v2 & nhận lời phê"}
          </Text>
        </View>
        {teacherMode ? (
          <AppButton
            label={showCreateCourse ? "Đóng" : "Tạo lớp"}
            compact
            variant={showCreateCourse ? "outline" : "primary"}
            icon={<Plus size={15} color={showCreateCourse ? theme.text : theme.primaryText} />}
            onPress={() => {
              setCourseFormErr(null);
              setCourseFormMsg(null);
              setShowCreateCourse((v) => !v);
            }}
          />
        ) : null}
      </View>

      {/* Live Actionable Notifications Strip */}
      {notifItems.length > 0 ? (
        <Card style={styles.notifCard}>
          <View style={styles.notifHead}>
            <Bell size={15} color={theme.text} />
            <Text style={[styles.sectionLabel, { color: theme.text }]}>
              Cần xử lý ({notifQuery.data?.badge_count ?? notifItems.length})
            </Text>
          </View>
          {notifItems.slice(0, 3).map((item, idx) => (
            <Pressable
              key={`${item.type}-${item.assignment_id ?? "a"}-${item.submission_id ?? idx}`}
              onPress={() => {
                if (item.assignment_id) {
                  router.push(`/assignment/${item.assignment_id}` as Href);
                }
              }}
              style={({ pressed }) => [
                styles.notifRow,
                {
                  backgroundColor: theme.bgSubtle,
                  borderColor: theme.border,
                  opacity: pressed ? 0.8 : 1,
                },
              ]}
            >
              <View style={styles.flex1}>
                <Text
                  style={[styles.notifTitle, { color: theme.text }]}
                  numberOfLines={1}
                >
                  {item.title}
                </Text>
                <Text
                  style={[styles.notifSub, { color: theme.textSub }]}
                  numberOfLines={1}
                >
                  {item.subtitle}
                </Text>
              </View>
              <ChevronRight size={15} color={theme.textMuted} />
            </Pressable>
          ))}
        </Card>
      ) : null}

      {/* Teacher Create Course Inline Form */}
      {teacherMode && showCreateCourse ? (
        <Card style={styles.joinCard}>
          <Text style={[styles.sectionLabel, { color: theme.text }]}>
            Tạo lớp học phần mới (tự sinh mã mời)
          </Text>
          <TextInput
            value={newCourseCode}
            onChangeText={setNewCourseCode}
            placeholder="Mã lớp (VD: 23DTHD5)"
            placeholderTextColor={theme.textMuted}
            style={[
              styles.joinInput,
              {
                color: theme.text,
                borderColor: theme.border,
                backgroundColor: theme.bg,
              },
            ]}
          />
          <TextInput
            value={newCourseName}
            onChangeText={setNewCourseName}
            placeholder="Tên môn học / lớp học phần"
            placeholderTextColor={theme.textMuted}
            style={[
              styles.joinInput,
              {
                color: theme.text,
                borderColor: theme.border,
                backgroundColor: theme.bg,
              },
            ]}
          />
          <TextInput
            value={newCourseSem}
            onChangeText={setNewCourseSem}
            placeholder="Học kỳ (VD: HK1 2026-2027)"
            placeholderTextColor={theme.textMuted}
            style={[
              styles.joinInput,
              {
                color: theme.text,
                borderColor: theme.border,
                backgroundColor: theme.bg,
              },
            ]}
          />
          {courseFormErr ? (
            <Text style={[styles.feedbackText, { color: theme.danger }]}>
              {courseFormErr}
            </Text>
          ) : null}
          <AppButton
            label="Tạo lớp & Sinh mã mời"
            compact
            loading={createCourseMutation.isPending}
            disabled={!newCourseCode.trim() || !newCourseName.trim()}
            onPress={() => createCourseMutation.mutate()}
          />
        </Card>
      ) : null}

      {courseFormMsg ? (
        <Text style={[styles.feedbackText, { color: theme.success, marginBottom: 8 }]}>
          {courseFormMsg}
        </Text>
      ) : null}

      {/* Student Join Course Input */}
      {!teacherMode ? (
        <Card style={styles.joinCard}>
          <Text style={[styles.sectionLabel, { color: theme.text }]}>
            Tham gia lớp học mới
          </Text>
          <View style={styles.joinRow}>
            <TextInput
              value={joinCode}
              onChangeText={(t) => {
                setJoinCode(t.toUpperCase());
                setJoinErr(null);
              }}
              placeholder="Nhập mã mời (VD: VT-23D5)"
              placeholderTextColor={theme.textMuted}
              autoCapitalize="characters"
              style={[
                styles.joinInput,
                {
                  color: theme.text,
                  borderColor: theme.border,
                  backgroundColor: theme.bg,
                },
              ]}
            />
            <AppButton
              label="Vào lớp"
              compact
              loading={joinMutation.isPending}
              disabled={!joinCode.trim()}
              icon={<PlusCircle size={15} color={theme.primaryText} />}
              onPress={() => joinMutation.mutate(joinCode)}
            />
          </View>
          {joinMsg ? (
            <Text style={[styles.feedbackText, { color: theme.success }]}>
              {joinMsg}
            </Text>
          ) : null}
          {joinErr ? (
            <Text style={[styles.feedbackText, { color: theme.danger }]}>
              {joinErr}
            </Text>
          ) : null}
        </Card>
      ) : null}

      {/* Course Selector Chips */}
      {coursesQuery.isLoading ? (
        <LoadingBlock message="Đang tải danh sách lớp học..." />
      ) : coursesQuery.isError ? (
        <ErrorState
          message={
            coursesQuery.error instanceof Error
              ? coursesQuery.error.message
              : "Không thể tải danh sách lớp học."
          }
          onRetry={() => coursesQuery.refetch()}
        />
      ) : courses.length === 0 ? (
        <EmptyState
          title="Chưa có lớp học nào"
          description={
            teacherMode
              ? "Nhấn nút 'Tạo lớp' ở góc trên phải để tạo lớp học phần mới và lấy mã mời cho sinh viên."
              : "Nhập mã mời lớp từ Giảng viên (ví dụ VT-23D5) ở phía trên để tham gia."
          }
        />
      ) : (
        <>
          <View style={styles.courseList}>
            {courses.map((c) => {
              const selected = c.id === activeCourseId;
              return (
                <Pressable
                  key={c.id}
                  onPress={() => {
                    setSelectedCourseId(c.id);
                    setShowCreateAssign(false);
                  }}
                  style={[
                    styles.courseCard,
                    {
                      backgroundColor: selected ? theme.secondaryBg : theme.card,
                      borderColor: selected ? theme.text : theme.border,
                    },
                  ]}
                >
                  <View style={styles.courseCardHead}>
                    <View style={styles.coursePillRow}>
                      <StatusBadge label={c.course_code} tone="neutral" />
                      <Text style={[styles.joinCodeTxt, { color: theme.textSub }]}>
                        Mã: {c.join_code}
                      </Text>
                    </View>
                    <View style={styles.metaInline}>
                      <Users size={13} color={theme.textMuted} />
                      <Text style={[styles.metaTxt, { color: theme.textSub }]}>
                        {c.student_count} SV
                      </Text>
                    </View>
                  </View>
                  <Text style={[styles.courseName, { color: theme.text }]}>
                    {c.course_name}
                  </Text>
                  <Text style={[styles.courseTeacher, { color: theme.textSub }]}>
                    GV: {c.teacher_name} • {c.assignment_count} đợt bài tập
                  </Text>
                </Pressable>
              );
            })}
          </View>

          {/* Assignments of Active Course */}
          <View style={styles.sectionHeadRow}>
            <View style={styles.sectionHead}>
              <FolderOpen size={16} color={theme.text} />
              <Text style={[styles.sectionTitle, { color: theme.text }]}>
                Đợt Nộp Bài — {detail?.course_code || ""}
              </Text>
            </View>
            {teacherMode && activeCourseId ? (
              <AppButton
                label={showCreateAssign ? "Đóng" : "Mở đợt mới"}
                compact
                variant="outline"
                icon={<Plus size={14} color={theme.text} />}
                onPress={() => {
                  setAssignFormErr(null);
                  setAssignFormMsg(null);
                  setShowCreateAssign((v) => !v);
                }}
              />
            ) : null}
          </View>

          {teacherMode && showCreateAssign && activeCourseId ? (
            <Card style={styles.joinCard}>
              <Text style={[styles.sectionLabel, { color: theme.text }]}>
                Mở thư mục đợt nộp bài mới
              </Text>
              <TextInput
                value={newAssignTitle}
                onChangeText={setNewAssignTitle}
                placeholder="Tên đợt bài tập (VD: Tiểu luận Giữa kỳ)"
                placeholderTextColor={theme.textMuted}
                style={[
                  styles.joinInput,
                  {
                    color: theme.text,
                    borderColor: theme.border,
                    backgroundColor: theme.bg,
                  },
                ]}
              />
              <TextInput
                value={newAssignInst}
                onChangeText={setNewAssignInst}
                placeholder="Hướng dẫn nộp bài (tùy chọn)..."
                placeholderTextColor={theme.textMuted}
                multiline
                style={[
                  styles.joinInput,
                  styles.multilineInput,
                  {
                    color: theme.text,
                    borderColor: theme.border,
                    backgroundColor: theme.bg,
                  },
                ]}
              />
              <Text style={[styles.sectionLabel, { color: theme.textSub, fontSize: 12 }]}>
                Thể loại văn bản kiểm tra AI
              </Text>
              <PresetChipPicker
                value={newAssignPreset}
                onChange={setNewAssignPreset}
              />
              {assignFormErr ? (
                <Text style={[styles.feedbackText, { color: theme.danger }]}>
                  {assignFormErr}
                </Text>
              ) : null}
              <AppButton
                label="Tạo đợt nộp bài"
                compact
                loading={createAssignMutation.isPending}
                disabled={!newAssignTitle.trim()}
                onPress={() => createAssignMutation.mutate()}
              />
            </Card>
          ) : null}

          {assignFormMsg ? (
            <Text style={[styles.feedbackText, { color: theme.success, marginBottom: 8 }]}>
              {assignFormMsg}
            </Text>
          ) : null}

          {courseDetailQuery.isLoading ? (
            <LoadingBlock message="Đang tải danh sách đợt bài tập..." />
          ) : courseDetailQuery.isError ? (
            <ErrorState
              message={
                courseDetailQuery.error instanceof Error
                  ? courseDetailQuery.error.message
                  : "Không thể tải chi tiết lớp học phần."
              }
              onRetry={() => courseDetailQuery.refetch()}
            />
          ) : !detail || detail.assignments.length === 0 ? (
            <EmptyState
              title="Chưa có đợt nộp bài"
              description={
                teacherMode
                  ? "Bấm 'Mở đợt mới' ngay phía trên để mở thư mục thu bài cho lớp."
                  : "Giảng viên chưa mở thư mục nộp bài nào trong lớp này."
              }
            />
          ) : (
            <View style={styles.assignList}>
              {detail.assignments.map((a) => {
                const ms = a.my_submission;
                const statusInfo = ms
                  ? getSubStatusInfo(ms.submission_status)
                  : null;
                return (
                  <Pressable
                    key={a.id}
                    onPress={() =>
                      router.push(`/assignment/${a.id}` as Href)
                    }
                    style={({ pressed }) => [
                      styles.assignCard,
                      {
                        backgroundColor: theme.card,
                        borderColor: theme.border,
                        opacity: pressed ? 0.85 : 1,
                      },
                    ]}
                  >
                    <View style={styles.assignTop}>
                      <Text
                        style={[styles.assignTitle, { color: theme.text }]}
                        numberOfLines={2}
                      >
                        {a.title}
                      </Text>
                      <ChevronRight size={17} color={theme.textMuted} />
                    </View>
                    <Text style={[styles.assignMeta, { color: theme.textSub }]}>
                      Hạn nộp: {a.due_at || "Không giới hạn"} •{" "}
                      {a.preset_label || getPresetShortLabel(a.strictness_preset)}
                    </Text>
                    <View style={styles.assignBadges}>
                      <StatusBadge
                        label={a.status === "open" ? "Đang mở" : "Đã đóng"}
                        tone={a.status === "open" ? "success" : "neutral"}
                      />
                      {teacherMode ? (
                        <StatusBadge
                          label={`Đã nộp ${a.submitted_count ?? 0}/${a.enrolled_count ?? 0}`}
                          tone="neutral"
                        />
                      ) : ms && statusInfo ? (
                        <StatusBadge
                          label={`v${ms.version_number} · ${statusInfo.label}`}
                          tone={statusInfo.tone}
                        />
                      ) : (
                        <StatusBadge label="Chưa nộp bài" tone="warning" />
                      )}
                      {teacherMode && (a.similarity_pair_count ?? 0) > 0 ? (
                        <StatusBadge
                          label={`${a.similarity_pair_count} cặp trùng`}
                          tone="danger"
                        />
                      ) : null}
                    </View>
                  </Pressable>
                );
              })}
            </View>
          )}
        </>
      )}

      {/* Subtle sync hint */}
      <View style={styles.footerNote}>
        <GraduationCap size={14} color={theme.textMuted} />
        <Text style={[styles.footerNoteTxt, { color: theme.textMuted }]}>
          Đồng bộ thời gian thực với Web Workspace & SQL Server VeriTextAI
        </Text>
      </View>
    </ScreenContainer>
  );
}

export default function CoursesScreen() {
  return <CoursesContent embeddedInTab={false} />;
}

const styles = StyleSheet.create({
  flex1: { flex: 1 },
  topRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.sm,
    marginBottom: SPACING.md,
  },
  backBtn: {
    width: 38,
    height: 38,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  title: { fontSize: 19, fontWeight: "700" },
  subtitle: { fontSize: 12.5, marginTop: 2 },
  guestCard: {
    alignItems: "center",
    paddingVertical: 24,
    paddingHorizontal: 18,
    gap: 12,
  },
  guestIconBox: {
    width: 50,
    height: 50,
    borderRadius: 14,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  guestTitle: { fontSize: 17, fontWeight: "700", textAlign: "center" },
  guestDesc: { fontSize: 13, lineHeight: 19, textAlign: "center" },
  guestActions: { width: "100%", gap: 8, marginTop: 4 },
  notifCard: { marginBottom: SPACING.md, gap: 8 },
  notifHead: { flexDirection: "row", alignItems: "center", gap: 6 },
  notifRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    padding: 10,
    borderRadius: RADIUS.md,
    borderWidth: 1,
  },
  notifTitle: { fontSize: 12.5, fontWeight: "700" },
  notifSub: { fontSize: 11.5, marginTop: 2 },
  joinCard: { marginBottom: SPACING.md, gap: 8 },
  sectionLabel: { fontSize: 13.5, fontWeight: "700" },
  joinRow: { flexDirection: "row", gap: 8, alignItems: "center" },
  joinInput: {
    flex: 1,
    minHeight: 40,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    paddingHorizontal: 12,
    paddingVertical: 8,
    fontSize: 13.5,
    fontWeight: "500",
  },
  multilineInput: { minHeight: 68, textAlignVertical: "top" },
  feedbackText: { fontSize: 12.5, fontWeight: "600" },
  courseList: { gap: 10, marginBottom: SPACING.lg },
  courseCard: {
    borderWidth: 1,
    borderRadius: RADIUS.lg,
    padding: 14,
    gap: 5,
  },
  courseCardHead: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  coursePillRow: { flexDirection: "row", alignItems: "center", gap: 8 },
  joinCodeTxt: { fontSize: 12, fontWeight: "600" },
  metaInline: { flexDirection: "row", alignItems: "center", gap: 4 },
  metaTxt: { fontSize: 12, fontWeight: "600" },
  courseName: { fontSize: 15, fontWeight: "700", marginTop: 2 },
  courseTeacher: { fontSize: 12.5 },
  sectionHeadRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 10,
    gap: 8,
  },
  sectionHead: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    flex: 1,
  },
  sectionTitle: { fontSize: 15, fontWeight: "700" },
  assignList: { gap: 10 },
  assignCard: {
    borderWidth: 1,
    borderRadius: RADIUS.lg,
    padding: 14,
    gap: 6,
  },
  assignTop: {
    flexDirection: "row",
    alignItems: "flex-start",
    justifyContent: "space-between",
    gap: 8,
  },
  assignTitle: { flex: 1, fontSize: 14.5, fontWeight: "700" },
  assignMeta: { fontSize: 12 },
  assignBadges: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
    marginTop: 4,
  },
  footerNote: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    marginTop: SPACING.lg,
    marginBottom: SPACING.md,
  },
  footerNoteTxt: { fontSize: 11.5 },
});
