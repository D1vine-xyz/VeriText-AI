import React, { useState } from "react";
import {
  Pressable,
  RefreshControl,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import * as DocumentPicker from "expo-document-picker";
import { router, useLocalSearchParams, type Href } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CheckCircle2,
  Eye,
  FileUp,
  Info,
  ShieldAlert,
} from "lucide-react-native";
import {
  fetchAssignmentDetailApi,
  reviewSubmissionApi,
  submitAssignmentFileApi,
  type SubmissionReviewStatus,
  type TeacherSubmissionRow,
} from "../../src/api/courses";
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
import type { SemanticTone } from "../../src/utils/formatters";

const STATUS_META: Record<
  SubmissionReviewStatus,
  { label: string; tone: SemanticTone }
> = {
  submitted: { label: "Chờ duyệt", tone: "neutral" },
  approved: { label: "Đạt yêu cầu", tone: "success" },
  revise: { label: "Cần sửa lại", tone: "warning" },
  interview: { label: "Mời trao đổi", tone: "danger" },
};

export default function AssignmentDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const assignmentId = Number(id || 0);
  const theme = useAppTheme();
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const teacherMode = isTeacherUser(user);

  const [submitMsg, setSubmitMsg] = useState<string | null>(null);
  const [submitErr, setSubmitErr] = useState<string | null>(null);

  // Teacher inline review state
  const [reviewingId, setReviewingId] = useState<number | null>(null);
  const [reviewStatus, setReviewStatus] =
    useState<SubmissionReviewStatus>("approved");
  const [reviewGrade, setReviewGrade] = useState("");
  const [reviewFeedback, setReviewFeedback] = useState("");

  const assignQuery = useQuery({
    queryKey: ["drive-assignment", assignmentId],
    queryFn: () => fetchAssignmentDetailApi(assignmentId),
    enabled: assignmentId > 0,
  });

  const submitMutation = useMutation({
    mutationFn: (file: {
      uri: string;
      name: string;
      mimeType: string;
      webFile?: File;
    }) => submitAssignmentFileApi(assignmentId, file),
    onSuccess: (res) => {
      setSubmitErr(null);
      setSubmitMsg(res.message || "Đã nộp bài thành công!");
      queryClient.invalidateQueries({
        queryKey: ["drive-assignment", assignmentId],
      });
      queryClient.invalidateQueries({ queryKey: ["drive-course-detail"] });
      queryClient.invalidateQueries({ queryKey: ["history"] });
    },
    onError: (err: unknown) => {
      setSubmitMsg(null);
      setSubmitErr(
        err instanceof Error ? err.message : "Không thể nộp tệp bài làm."
      );
    },
  });

  const reviewMutation = useMutation({
    mutationFn: (vars: {
      subId: number;
      status: SubmissionReviewStatus;
      grade: string;
      feedback: string;
    }) =>
      reviewSubmissionApi(vars.subId, {
        submission_status: vars.status,
        teacher_grade: vars.grade,
        teacher_feedback: vars.feedback,
      }),
    onSuccess: () => {
      setReviewingId(null);
      queryClient.invalidateQueries({
        queryKey: ["drive-assignment", assignmentId],
      });
    },
  });

  const handlePickAndSubmit = async () => {
    setSubmitErr(null);
    setSubmitMsg(null);
    try {
      const res = await DocumentPicker.getDocumentAsync({
        type: [
          "application/pdf",
          "application/msword",
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          "text/plain",
        ],
        copyToCacheDirectory: true,
      });
      if (res.canceled || !res.assets || res.assets.length === 0) return;
      const asset = res.assets[0];
      submitMutation.mutate({
        uri: asset.uri,
        name: asset.name || "bai_nop.docx",
        mimeType: asset.mimeType || "application/octet-stream",
        webFile: (asset as { file?: File }).file,
      });
    } catch (err) {
      setSubmitErr(
        err instanceof Error ? err.message : "Không thể chọn tệp từ thiết bị."
      );
    }
  };

  const openInlineReview = (row: TeacherSubmissionRow) => {
    if (reviewingId === row.id) {
      setReviewingId(null);
      return;
    }
    setReviewingId(row.id);
    setReviewStatus(
      row.submission_status === "submitted" ? "approved" : row.submission_status
    );
    setReviewGrade(row.teacher_grade || "");
    setReviewFeedback(row.teacher_feedback || "");
  };

  const data = assignQuery.data;

  return (
    <ScreenContainer
      refreshControl={
        <RefreshControl
          refreshing={assignQuery.isRefetching}
          onRefresh={() => {
            void assignQuery.refetch();
          }}
          tintColor={theme.text}
        />
      }
    >
      <View style={styles.topRow}>
        <Pressable
          onPress={() => router.back()}
          style={[
            styles.backBtn,
            { backgroundColor: theme.card, borderColor: theme.border },
          ]}
          accessibilityLabel="Quay lại danh sách đợt bài"
        >
          <ArrowLeft size={18} color={theme.text} />
        </Pressable>
        <View style={styles.flex1}>
          <Text style={[styles.courseTag, { color: theme.textSub }]}>
            {data ? `${data.course_code} • ${data.course_name}` : "Đợt nộp bài"}
          </Text>
          <Text style={[styles.title, { color: theme.text }]} numberOfLines={2}>
            {data?.title || "Đang tải..."}
          </Text>
        </View>
      </View>

      {assignQuery.isLoading ? (
        <LoadingBlock message="Đang tải chi tiết đợt bài tập..." />
      ) : assignQuery.isError || !data ? (
        <ErrorState
          message={
            assignQuery.error instanceof Error
              ? assignQuery.error.message
              : "Không thể tải đợt bài tập."
          }
          onRetry={() => assignQuery.refetch()}
        />
      ) : (
        <>
          {/* Instructions & Metadata */}
          <Card style={styles.infoCard}>
            <View style={styles.badgeRow}>
              <StatusBadge
                label={data.status === "open" ? "Đang mở nộp" : "Đã đóng"}
                tone={data.status === "open" ? "success" : "neutral"}
              />
              <StatusBadge
                label={`Ngưỡng ${Math.round(data.threshold * 100)}%`}
                tone="neutral"
              />
              {data.due_at ? (
                <StatusBadge label={`Hạn: ${data.due_at}`} tone="warning" />
              ) : null}
            </View>
            {data.instructions ? (
              <Text style={[styles.instructions, { color: theme.textSub }]}>
                {data.instructions}
              </Text>
            ) : null}

            {/* Reference-Only Academic Disclaimer */}
            <View
              style={[
                styles.disclaimerBox,
                {
                  backgroundColor: theme.warningBg,
                  borderColor: theme.warningBorder,
                },
              ]}
            >
              <Info size={15} color={theme.warning} />
              <Text style={[styles.disclaimerTxt, { color: theme.textSub }]}>
                Lưu ý học thuật: Kết quả AI chỉ mang tính tham khảo hỗ trợ rà
                soát, không dùng làm căn cứ duy nhất để đánh giá bài làm.
              </Text>
            </View>
          </Card>

          {/* STUDENT VIEW */}
          {!teacherMode ? (
            <>
              {data.latest_submission ? (
                <Card style={styles.sectionCard}>
                  <View style={styles.cardHeader}>
                    <Text style={[styles.cardTitle, { color: theme.text }]}>
                      Bài nộp mới nhất (v
                      {data.latest_submission.version_number})
                    </Text>
                    <StatusBadge
                      label={
                        STATUS_META[data.latest_submission.submission_status]
                          .label
                      }
                      tone={
                        STATUS_META[data.latest_submission.submission_status]
                          .tone
                      }
                    />
                  </View>
                  <Text style={[styles.fileTxt, { color: theme.text }]}>
                    {data.latest_submission.original_filename}
                  </Text>
                  <Text style={[styles.subMeta, { color: theme.textSub }]}>
                    Nộp lúc {data.latest_submission.submitted_at} •{" "}
                    {data.latest_submission.is_late ? "Nộp muộn" : "Đúng hạn"}
                  </Text>
                  {data.latest_submission.ai_hidden_by_teacher ? (
                    <Text style={[styles.subMeta, { color: theme.textSub }]}>
                      Giảng viên đang tạm ẩn điểm % AI cho đợt bài này.
                    </Text>
                  ) : data.latest_submission.ai_probability !== null ? (
                    <Text style={[styles.aiVal, { color: theme.text }]}>
                      Tham khảo AI:{" "}
                      {(data.latest_submission.ai_probability * 100).toFixed(1)}
                      %
                    </Text>
                  ) : null}

                  {data.latest_submission.teacher_feedback ||
                  data.latest_submission.teacher_grade ? (
                    <View
                      style={[
                        styles.feedbackBox,
                        {
                          backgroundColor: theme.secondaryBg,
                          borderLeftColor: theme.text,
                        },
                      ]}
                    >
                      <Text
                        style={[styles.feedbackHead, { color: theme.text }]}
                      >
                        Lời phê Giảng viên
                        {data.latest_submission.teacher_grade
                          ? ` • Điểm: ${data.latest_submission.teacher_grade}`
                          : ""}
                      </Text>
                      <Text
                        style={[styles.feedbackBody, { color: theme.textSub }]}
                      >
                        {data.latest_submission.teacher_feedback ||
                          "Đã ghi nhận trạng thái duyệt."}
                      </Text>
                    </View>
                  ) : null}

                  {!data.latest_submission.ai_hidden_by_teacher &&
                  data.latest_submission.scan_id ? (
                    <AppButton
                      label="Xem phân tích XAI từng câu"
                      variant="outline"
                      compact
                      icon={<Eye size={15} color={theme.text} />}
                      onPress={() =>
                        router.push(
                          `/scan/${data.latest_submission?.scan_id}` as Href
                        )
                      }
                    />
                  ) : null}
                </Card>
              ) : null}

              {/* Upload DOCX/PDF/TXT directly from Phone */}
              {data.status === "open" &&
              (!data.latest_submission || data.allow_resubmit) ? (
                <Card style={styles.sectionCard}>
                  <Text style={[styles.cardTitle, { color: theme.text }]}>
                    {data.latest_submission
                      ? `Nộp lại bản chỉnh sửa (v${data.latest_submission.version_number + 1})`
                      : "Nộp tệp bài làm từ điện thoại"}
                  </Text>
                  <Text style={[styles.subMeta, { color: theme.textSub }]}>
                    Chọn tệp .DOCX, .PDF hoặc .TXT đã lưu trên máy. Hệ thống sẽ
                    tự lưu tệp gốc và đồng bộ ngay tới Giảng viên.
                  </Text>
                  <AppButton
                    label={
                      data.latest_submission
                        ? "Chọn tệp nộp lại bản mới"
                        : "Chọn tệp .DOCX / .PDF để nộp bài"
                    }
                    loading={submitMutation.isPending}
                    icon={<FileUp size={16} color={theme.primaryText} />}
                    onPress={handlePickAndSubmit}
                  />
                  {submitMsg ? (
                    <Text style={[styles.msgTxt, { color: theme.success }]}>
                      {submitMsg}
                    </Text>
                  ) : null}
                  {submitErr ? (
                    <Text style={[styles.msgTxt, { color: theme.danger }]}>
                      {submitErr}
                    </Text>
                  ) : null}
                </Card>
              ) : null}
            </>
          ) : (
            /* TEACHER VIEW */
            <>
              <View style={styles.kpiRow}>
                <Card style={styles.kpiCard}>
                  <Text style={[styles.kpiLbl, { color: theme.textSub }]}>
                    Đã nộp
                  </Text>
                  <Text style={[styles.kpiVal, { color: theme.text }]}>
                    {data.submitted_count ?? 0}/{data.enrolled_count ?? 0}
                  </Text>
                </Card>
                <Card style={styles.kpiCard}>
                  <Text style={[styles.kpiLbl, { color: theme.textSub }]}>
                    Nguy cơ cao
                  </Text>
                  <Text style={[styles.kpiVal, { color: theme.danger }]}>
                    {data.high_risk_count ?? 0}
                  </Text>
                </Card>
                <Card style={styles.kpiCard}>
                  <Text style={[styles.kpiLbl, { color: theme.textSub }]}>
                    Trùng lặp
                  </Text>
                  <Text style={[styles.kpiVal, { color: theme.warning }]}>
                    {data.similarity_pairs?.length ?? 0}
                  </Text>
                </Card>
              </View>

              {(data.similarity_pairs?.length ?? 0) > 0 ? (
                <Card
                  style={[
                    styles.sectionCard,
                    { borderColor: theme.dangerBorder },
                  ]}
                >
                  <View style={styles.cardHeader}>
                    <View style={styles.inlineRow}>
                      <ShieldAlert size={16} color={theme.danger} />
                      <Text style={[styles.cardTitle, { color: theme.danger }]}>
                        Cảnh báo trùng lặp chéo (&ge; 75%)
                      </Text>
                    </View>
                  </View>
                  {data.similarity_pairs?.map((p, idx) => (
                    <Text
                      key={idx}
                      style={[styles.subMeta, { color: theme.text }]}
                    >
                      • {p.student_a} ↔ {p.student_b} ({p.similarity_pct.toFixed(1)}
                      %)
                    </Text>
                  ))}
                </Card>
              ) : null}

              {!data.submissions || data.submissions.length === 0 ? (
                <EmptyState
                  title="Chưa có bài nộp nào"
                  description="Khi sinh viên nộp bài trên Web hoặc Mobile, danh sách sẽ cập nhật ngay tại đây."
                />
              ) : (
                <View style={styles.subList}>
                  {data.submissions.map((s) => {
                    const stMeta = STATUS_META[s.submission_status];
                    const isOpen = reviewingId === s.id;
                    return (
                      <Card key={s.id} style={styles.subCard}>
                        <View style={styles.cardHeader}>
                          <View style={styles.flex1}>
                            <Text
                              style={[styles.cardTitle, { color: theme.text }]}
                            >
                              {s.student_name}
                            </Text>
                            <Text
                              style={[styles.subMeta, { color: theme.textSub }]}
                            >
                              MSSV: {s.student_code || "--"} • v{s.version_number}{" "}
                              • {s.original_filename}
                            </Text>
                          </View>
                          <StatusBadge label={stMeta.label} tone={stMeta.tone} />
                        </View>

                        <View style={styles.subMetricsRow}>
                          <Text
                            style={[
                              styles.aiVal,
                              {
                                color:
                                  s.risk_level === "high"
                                    ? theme.danger
                                    : s.risk_level === "moderate"
                                      ? theme.warning
                                      : theme.success,
                              },
                            ]}
                          >
                            {(s.ai_probability * 100).toFixed(1)}% AI
                          </Text>
                          <View style={styles.inlineRow}>
                            {s.scan_id ? (
                              <AppButton
                                label="Xem XAI"
                                variant="outline"
                                compact
                                icon={<Eye size={14} color={theme.text} />}
                                onPress={() =>
                                  router.push(`/scan/${s.scan_id}` as Href)
                                }
                              />
                            ) : null}
                            <AppButton
                              label={isOpen ? "Đóng" : "Duyệt nhanh"}
                              variant="secondary"
                              compact
                              icon={
                                <CheckCircle2
                                  size={14}
                                  color={theme.secondaryText}
                                />
                              }
                              onPress={() => openInlineReview(s)}
                            />
                          </View>
                        </View>

                        {isOpen ? (
                          <View
                            style={[
                              styles.reviewPanel,
                              { borderTopColor: theme.border },
                            ]}
                          >
                            <View style={styles.statusChips}>
                              {(
                                ["approved", "revise", "interview"] as const
                              ).map((st) => {
                                const act = reviewStatus === st;
                                return (
                                  <Pressable
                                    key={st}
                                    onPress={() => setReviewStatus(st)}
                                    style={[
                                      styles.chip,
                                      {
                                        backgroundColor: act
                                          ? theme.primaryBg
                                          : theme.bg,
                                        borderColor: act
                                          ? theme.primaryBg
                                          : theme.border,
                                      },
                                    ]}
                                  >
                                    <Text
                                      style={[
                                        styles.chipTxt,
                                        {
                                          color: act
                                            ? theme.primaryText
                                            : theme.text,
                                        },
                                      ]}
                                    >
                                      {STATUS_META[st].label}
                                    </Text>
                                  </Pressable>
                                );
                              })}
                            </View>
                            <TextInput
                              value={reviewGrade}
                              onChangeText={setReviewGrade}
                              placeholder="Điểm tham khảo (tùy chọn, VD: 8.5)"
                              placeholderTextColor={theme.textMuted}
                              style={[
                                styles.input,
                                {
                                  color: theme.text,
                                  borderColor: theme.border,
                                  backgroundColor: theme.bg,
                                },
                              ]}
                            />
                            <TextInput
                              value={reviewFeedback}
                              onChangeText={setReviewFeedback}
                              placeholder="Lời phê gửi sinh viên (đồng bộ PDF QR)..."
                              placeholderTextColor={theme.textMuted}
                              multiline
                              numberOfLines={3}
                              style={[
                                styles.input,
                                styles.textarea,
                                {
                                  color: theme.text,
                                  borderColor: theme.border,
                                  backgroundColor: theme.bg,
                                },
                              ]}
                            />
                            <AppButton
                              label="Lưu phê duyệt"
                              compact
                              loading={reviewMutation.isPending}
                              onPress={() =>
                                reviewMutation.mutate({
                                  subId: s.id,
                                  status: reviewStatus,
                                  grade: reviewGrade,
                                  feedback: reviewFeedback,
                                })
                              }
                            />
                          </View>
                        ) : null}
                      </Card>
                    );
                  })}
                </View>
              )}
            </>
          )}
        </>
      )}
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
  courseTag: { fontSize: 12, fontWeight: "600" },
  title: { fontSize: 17.5, fontWeight: "700", marginTop: 2 },
  infoCard: { marginBottom: SPACING.md, gap: 10 },
  badgeRow: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  instructions: { fontSize: 13, lineHeight: 19 },
  disclaimerBox: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 8,
    padding: 10,
    borderRadius: RADIUS.md,
    borderWidth: 1,
  },
  disclaimerTxt: { flex: 1, fontSize: 12, lineHeight: 17 },
  sectionCard: { marginBottom: SPACING.md, gap: 10 },
  cardHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  cardTitle: { fontSize: 14.5, fontWeight: "700" },
  fileTxt: { fontSize: 13.5, fontWeight: "600" },
  subMeta: { fontSize: 12, lineHeight: 17 },
  aiVal: { fontSize: 15, fontWeight: "700", fontVariant: ["tabular-nums"] },
  feedbackBox: {
    borderLeftWidth: 3,
    padding: 10,
    borderRadius: RADIUS.sm,
    gap: 3,
  },
  feedbackHead: { fontSize: 12.5, fontWeight: "700" },
  feedbackBody: { fontSize: 12.5, lineHeight: 18 },
  msgTxt: { fontSize: 12.5, fontWeight: "600" },
  kpiRow: { flexDirection: "row", gap: 8, marginBottom: SPACING.md },
  kpiCard: { flex: 1, alignItems: "center", paddingVertical: 12, gap: 4 },
  kpiLbl: { fontSize: 11.5, fontWeight: "600" },
  kpiVal: { fontSize: 18, fontWeight: "800", fontVariant: ["tabular-nums"] },
  inlineRow: { flexDirection: "row", alignItems: "center", gap: 6 },
  subList: { gap: 10 },
  subCard: { gap: 10 },
  subMetricsRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  reviewPanel: {
    borderTopWidth: 1,
    paddingTop: 10,
    gap: 8,
  },
  statusChips: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  chip: {
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 10,
    paddingVertical: 6,
  },
  chipTxt: { fontSize: 12, fontWeight: "600" },
  input: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingHorizontal: 10,
    paddingVertical: 8,
    fontSize: 13,
  },
  textarea: { minHeight: 68, textAlignVertical: "top" },
});
