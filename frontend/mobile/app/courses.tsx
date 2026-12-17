import React, { useState } from "react";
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
  ChevronRight,
  FolderOpen,
  GraduationCap,
  PlusCircle,
  Users,
} from "lucide-react-native";
import {
  fetchCourseDetailApi,
  fetchCoursesApi,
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
  ScreenContainer,
  StatusBadge,
} from "../src/components/ui/Primitives";
import { isTeacherUser, useAuthStore } from "../src/stores/authStore";
import { RADIUS, SPACING, useAppTheme } from "../src/theme/theme";
import type { SemanticTone } from "../src/utils/formatters";

function getSubStatusInfo(status: SubmissionReviewStatus): {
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

export default function CoursesScreen() {
  const theme = useAppTheme();
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const teacherMode = isTeacherUser(user);

  const [joinCode, setJoinCode] = useState("");
  const [joinMsg, setJoinMsg] = useState<string | null>(null);
  const [joinErr, setJoinErr] = useState<string | null>(null);
  const [selectedCourseId, setSelectedCourseId] = useState<number | null>(null);

  const coursesQuery = useQuery({
    queryKey: ["drive-courses", user?.id],
    queryFn: fetchCoursesApi,
    enabled: Boolean(user?.id),
  });

  const activeCourseId =
    selectedCourseId ?? coursesQuery.data?.courses?.[0]?.id ?? null;

  const courseDetailQuery = useQuery({
    queryKey: ["drive-course-detail", activeCourseId],
    queryFn: () => fetchCourseDetailApi(activeCourseId as number),
    enabled: Boolean(activeCourseId),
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
    },
    onError: (err: unknown) => {
      setJoinMsg(null);
      setJoinErr(
        err instanceof Error ? err.message : "Không thể tham gia lớp học."
      );
    },
  });

  const courses: CourseSummaryItem[] = coursesQuery.data?.courses ?? [];
  const detail = courseDetailQuery.data;

  const handleRefresh = () => {
    void coursesQuery.refetch();
    if (activeCourseId) void courseDetailQuery.refetch();
  };

  return (
    <ScreenContainer
      refreshControl={
        <RefreshControl
          refreshing={coursesQuery.isRefetching || courseDetailQuery.isRefetching}
          onRefresh={handleRefresh}
          tintColor={theme.text}
        />
      }
    >
      {/* Top Bar */}
      <View style={styles.topRow}>
        <Pressable
          onPress={() => router.back()}
          style={[
            styles.backBtn,
            { backgroundColor: theme.card, borderColor: theme.border },
          ]}
          accessibilityLabel="Quay lại"
        >
          <ArrowLeft size={18} color={theme.text} />
        </Pressable>
        <View style={styles.flex1}>
          <Text style={[styles.title, { color: theme.text }]}>
            Lớp Học & Nộp Bài
          </Text>
          <Text style={[styles.subtitle, { color: theme.textSub }]}>
            {teacherMode
              ? "Theo dõi tiến độ nộp bài & duyệt nhanh"
              : "Tham gia lớp bằng mã mời & nộp bài trực tuyến"}
          </Text>
        </View>
      </View>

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
              ? "Hãy tạo lớp học phần trên Web Workspace để đồng bộ lên ứng dụng di động."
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
                  onPress={() => setSelectedCourseId(c.id)}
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
          <View style={styles.sectionHead}>
            <FolderOpen size={16} color={theme.text} />
            <Text style={[styles.sectionTitle, { color: theme.text }]}>
              Đợt Nộp Bài — {detail?.course_code || ""}
            </Text>
          </View>

          {courseDetailQuery.isLoading ? (
            <LoadingBlock message="Đang tải danh sách đợt bài tập..." />
          ) : !detail || detail.assignments.length === 0 ? (
            <EmptyState
              title="Chưa có đợt nộp bài"
              description="Giảng viên chưa mở thư mục nộp bài nào trong lớp này."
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
                      Hạn nộp: {a.due_at || "Không giới hạn"} • Ngưỡng{" "}
                      {Math.round(a.threshold * 100)}%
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
  joinCard: { marginBottom: SPACING.md, gap: 8 },
  sectionLabel: { fontSize: 13.5, fontWeight: "700" },
  joinRow: { flexDirection: "row", gap: 8, alignItems: "center" },
  joinInput: {
    flex: 1,
    height: 40,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    paddingHorizontal: 12,
    fontSize: 13.5,
    fontWeight: "600",
  },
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
  sectionHead: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    marginBottom: 10,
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
