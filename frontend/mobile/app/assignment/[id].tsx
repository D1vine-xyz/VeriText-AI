import React, { useState } from "react";
import {
  Modal,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import * as DocumentPicker from "expo-document-picker";
import { ImageManipulator, SaveFormat } from "expo-image-manipulator";
import * as ImagePicker from "expo-image-picker";
import { router, useLocalSearchParams, type Href } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Camera,
  CheckCircle2,
  Eye,
  EyeOff,
  FileUp,
  GitCompareArrows,
  Info,
  KeyRound,
  Lock,
  Send,
  ShieldAlert,
  Trash2,
  Unlock,
  Users,
  X,
} from "lucide-react-native";
import {
  deleteAssignmentApi,
  fetchAssignmentDetailApi,
  fetchSubmissionDiffApi,
  patchAssignmentApi,
  reviewSubmissionApi,
  submitAssignmentFileApi,
  submitAssignmentTextOrScanApi,
  type SubmissionDiffResponse,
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
import { getPresetShortLabel } from "../../src/constants/presets";

const STATUS_META: Record<
  SubmissionReviewStatus,
  { label: string; tone: SemanticTone }
> = {
  submitted: { label: "Chờ duyệt", tone: "neutral" },
  approved: { label: "Đạt yêu cầu", tone: "success" },
  revise: { label: "Cần sửa lại", tone: "warning" },
  interview: { label: "Mời trao đổi", tone: "danger" },
};

function getSafeStatusMeta(status?: string): {
  label: string;
  tone: SemanticTone;
} {
  if (status && status in STATUS_META) {
    return STATUS_META[status as SubmissionReviewStatus];
  }
  return STATUS_META.submitted;
}

export default function AssignmentDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const parsedId = Number(id);
  const isValidId = Number.isInteger(parsedId) && parsedId > 0;
  const assignmentId = isValidId ? parsedId : 0;
  const theme = useAppTheme();
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const isAuthenticated = Boolean(user && token);
  const teacherMode = isTeacherUser(user);

  const [submitMsg, setSubmitMsg] = useState<string | null>(null);
  const [submitErr, setSubmitErr] = useState<string | null>(null);
  const [textDraft, setTextDraft] = useState("");
  const [showTextBox, setShowTextBox] = useState(false);

  // Teacher inline review & patch state
  const [reviewingId, setReviewingId] = useState<number | null>(null);
  const [reviewStatus, setReviewStatus] =
    useState<SubmissionReviewStatus>("approved");
  const [reviewGrade, setReviewGrade] = useState("");
  const [reviewFeedback, setReviewFeedback] = useState("");
  const [reviewErr, setReviewErr] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);
  const [deleteArmed, setDeleteArmed] = useState(false);

  // Diff modal state (v1 -> v2)
  const [diffModalOpen, setDiffModalOpen] = useState(false);
  const [diffLoading, setDiffLoading] = useState(false);
  const [diffError, setDiffError] = useState<string | null>(null);
  const [diffData, setDiffData] = useState<SubmissionDiffResponse | null>(null);

  const assignQuery = useQuery({
    queryKey: ["drive-assignment", assignmentId],
    queryFn: () => fetchAssignmentDetailApi(assignmentId),
    enabled: isAuthenticated && assignmentId > 0,
  });

  const invalidateAfterChange = () => {
    queryClient.invalidateQueries({
      queryKey: ["drive-assignment", assignmentId],
    });
    queryClient.invalidateQueries({ queryKey: ["drive-course-detail"] });
    queryClient.invalidateQueries({ queryKey: ["drive-courses"] });
    queryClient.invalidateQueries({ queryKey: ["notifications-summary"] });
    queryClient.invalidateQueries({ queryKey: ["history"] });
    queryClient.invalidateQueries({ queryKey: ["scan"] });
  };

  const submitFileMutation = useMutation({
    mutationFn: (file: {
      uri: string;
      name: string;
      mimeType: string;
      webFile?: File;
    }) => submitAssignmentFileApi(assignmentId, file),
    onSuccess: (res) => {
      setSubmitErr(null);
      setSubmitMsg(res.message || "Đã nộp bài thành công!");
      invalidateAfterChange();
    },
    onError: (err: unknown) => {
      setSubmitMsg(null);
      setSubmitErr(
        err instanceof Error ? err.message : "Không thể nộp tệp bài làm."
      );
    },
  });

  const submitTextMutation = useMutation({
    mutationFn: (text: string) =>
      submitAssignmentTextOrScanApi(assignmentId, {
        text,
        title: assignQuery.data?.title || "bai_nop",
      }),
    onSuccess: (res) => {
      setSubmitErr(null);
      setSubmitMsg(res.message || "Đã nộp văn bản thành công!");
      setTextDraft("");
      setShowTextBox(false);
      invalidateAfterChange();
    },
    onError: (err: unknown) => {
      setSubmitMsg(null);
      setSubmitErr(
        err instanceof Error ? err.message : "Không thể nộp văn bản."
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
    onSuccess: (res) => {
      setReviewErr(null);
      setActionMsg(res.message || "Đã lưu phê duyệt & đồng bộ PDF QR!");
      setReviewingId(null);
      invalidateAfterChange();
    },
    onError: (err: unknown) => {
      setReviewErr(
        err instanceof Error ? err.message : "Không thể lưu phê duyệt bài nộp."
      );
    },
  });

  const patchAssignMutation = useMutation({
    mutationFn: (payload: { status?: "open" | "closed"; allow_student_see_ai?: boolean }) =>
      patchAssignmentApi(assignmentId, payload),
    onSuccess: () => {
      setActionErr(null);
      setActionMsg("Đã cập nhật cấu hình đợt bài tập.");
      invalidateAfterChange();
    },
    onError: (err: unknown) => {
      setActionMsg(null);
      setActionErr(
        err instanceof Error ? err.message : "Không thể cập nhật đợt bài tập."
      );
    },
  });

  const deleteAssignMutation = useMutation({
    mutationFn: () => deleteAssignmentApi(assignmentId),
    onSuccess: () => {
      setDeleteArmed(false);
      invalidateAfterChange();
      handleBack();
    },
    onError: (err: unknown) => {
      setDeleteArmed(false);
      setActionMsg(null);
      setActionErr(
        err instanceof Error ? err.message : "Không thể xóa đợt bài tập."
      );
    },
  });

  const handleDeleteAssignmentPress = () => {
    if (!deleteArmed) {
      setDeleteArmed(true);
      setActionErr(null);
      setActionMsg("Nhấn 'Xác nhận xóa đợt' lần nữa trong 5 giây để xóa vĩnh viễn.");
      setTimeout(() => {
        setDeleteArmed(false);
      }, 5000);
      return;
    }
    deleteAssignMutation.mutate();
  };

  const handleOpenDiff = async (subId: number) => {
    setDiffModalOpen(true);
    setDiffLoading(true);
    setDiffError(null);
    setDiffData(null);
    try {
      const res = await fetchSubmissionDiffApi(subId);
      setDiffData(res);
    } catch (err: unknown) {
      setDiffError(
        err instanceof Error ? err.message : "Không thể đối chiếu phiên bản."
      );
    } finally {
      setDiffLoading(false);
    }
  };

  const normalizeImageBeforeSubmit = async (
    uri: string,
    origWidth: number,
    fallbackName: string,
    fallbackMime: string,
    webFile?: File
  ) => {
    const jpgName = fallbackName.replace(/\.[^.]+$/, "") + ".jpg";
    const ctx = ImageManipulator.manipulate(uri);
    let rendered: Awaited<ReturnType<typeof ctx.renderAsync>> | null = null;
    try {
      if (origWidth > 1600) {
        ctx.resize({ width: 1600 });
      }
      rendered = await ctx.renderAsync();
      const saved = await rendered.saveAsync({
        compress: 0.85,
        format: SaveFormat.JPEG,
      });
      return {
        uri: saved.uri,
        name: jpgName,
        mimeType: "image/jpeg",
      };
    } catch {
      return {
        uri,
        name: fallbackName,
        mimeType: fallbackMime || "image/jpeg",
        webFile,
      };
    } finally {
      try {
        ctx.release();
      } catch {
        // Bỏ qua
      }
      try {
        rendered?.release();
      } catch {
        // Bỏ qua
      }
    }
  };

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
          "image/*",
        ],
        copyToCacheDirectory: true,
      });
      if (res.canceled || !res.assets || res.assets.length === 0) return;
      const asset = res.assets[0];
      const mime = asset.mimeType || "application/octet-stream";
      const fname = asset.name || "bai_nop.docx";
      const webFile = (asset as { file?: File }).file;
      if (mime.startsWith("image/") || /\.(heic|heif|png|jpe?g|webp|bmp|tiff?)$/i.test(fname)) {
        const prepared = await normalizeImageBeforeSubmit(asset.uri, 2000, fname, mime, webFile);
        submitFileMutation.mutate(prepared);
      } else {
        submitFileMutation.mutate({
          uri: asset.uri,
          name: fname,
          mimeType: mime,
          webFile,
        });
      }
    } catch (err) {
      setSubmitErr(
        err instanceof Error ? err.message : "Không thể chọn tệp từ thiết bị."
      );
    }
  };

  const handleCameraSubmit = async () => {
    setSubmitErr(null);
    setSubmitMsg(null);
    try {
      const perm = await ImagePicker.requestCameraPermissionsAsync();
      if (!perm.granted) {
        setSubmitErr("Ứng dụng cần quyền Camera để chụp ảnh bài nộp OCR.");
        return;
      }
      const res = await ImagePicker.launchCameraAsync({
        mediaTypes: ["images"],
        quality: 0.85,
      });
      if (res.canceled || !res.assets || res.assets.length === 0) return;
      const asset = res.assets[0];
      const prepared = await normalizeImageBeforeSubmit(
        asset.uri,
        asset.width || 2000,
        asset.fileName || `bai_nop_ocr_${Date.now()}.jpg`,
        asset.mimeType || "image/jpeg",
        asset.file
      );
      submitFileMutation.mutate(prepared);
    } catch (err) {
      setSubmitErr(
        err instanceof Error ? err.message : "Không thể mở Camera chụp ảnh."
      );
    }
  };

  const handleSubmitText = () => {
    const clean = textDraft.trim();
    if (clean.length < 30) {
      setSubmitErr("Vui lòng nhập tối thiểu 30 ký tự để nộp bài.");
      return;
    }
    setSubmitErr(null);
    setSubmitMsg(null);
    submitTextMutation.mutate(clean);
  };

  const handleBack = () => {
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace("/(tabs)/classroom" as Href);
    }
  };

  const openInlineReview = (row: TeacherSubmissionRow) => {
    setReviewErr(null);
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

  if (!isAuthenticated) {
    return (
      <ScreenContainer>
        <View style={styles.topRow}>
          <Pressable
            onPress={handleBack}
            style={[
              styles.backBtn,
              { backgroundColor: theme.card, borderColor: theme.border },
            ]}
          >
            <ArrowLeft size={18} color={theme.text} />
          </Pressable>
          <Text style={[styles.title, { color: theme.text }]}>Đợt nộp bài</Text>
        </View>
        <Card style={styles.sectionCard}>
          <Text style={[styles.cardTitle, { color: theme.text }]}>
            Vui lòng đăng nhập để xem chi tiết đợt bài tập
          </Text>
          <AppButton
            label="Đăng nhập ngay"
            icon={<KeyRound size={16} color={theme.primaryText} />}
            onPress={() => router.push("/auth" as Href)}
          />
        </Card>
      </ScreenContainer>
    );
  }

  const data = assignQuery.data;
  const submittingBusy =
    submitFileMutation.isPending || submitTextMutation.isPending;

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
          onPress={handleBack}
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

      {!isValidId ? (
        <ErrorState
          message="Mã đợt bài tập không hợp lệ."
          onRetry={handleBack}
        />
      ) : assignQuery.isLoading ? (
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
                label={data.preset_label || getPresetShortLabel(data.strictness_preset)}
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

            {/* Teacher Quick Controls (Open/Close & Show/Hide AI) */}
            {teacherMode ? (
              <View style={styles.teacherCtrlRow}>
                <AppButton
                  label={data.status === "open" ? "Đóng đợt" : "Mở lại đợt"}
                  variant="outline"
                  compact
                  loading={patchAssignMutation.isPending}
                  icon={
                    data.status === "open" ? (
                      <Lock size={14} color={theme.text} />
                    ) : (
                      <Unlock size={14} color={theme.text} />
                    )
                  }
                  onPress={() =>
                    patchAssignMutation.mutate({
                      status: data.status === "open" ? "closed" : "open",
                    })
                  }
                  style={styles.flex1}
                />
                <AppButton
                  label={
                    data.allow_student_see_ai ? "Ẩn % AI với SV" : "Hiện % AI cho SV"
                  }
                  variant="secondary"
                  compact
                  loading={patchAssignMutation.isPending}
                  icon={
                    data.allow_student_see_ai ? (
                      <EyeOff size={14} color={theme.secondaryText} />
                    ) : (
                      <Eye size={14} color={theme.secondaryText} />
                    )
                  }
                  onPress={() =>
                    patchAssignMutation.mutate({
                      allow_student_see_ai: !data.allow_student_see_ai,
                    })
                  }
                  style={styles.flex1}
                />
                <AppButton
                  label={deleteArmed ? "Xác nhận xóa đợt" : "Xóa đợt nộp"}
                  variant="danger"
                  compact
                  loading={deleteAssignMutation.isPending}
                  icon={<Trash2 size={14} color="#FFFFFF" />}
                  onPress={handleDeleteAssignmentPress}
                  style={styles.flex1}
                />
              </View>
            ) : null}

            {actionMsg ? (
              <Text style={[styles.msgTxt, { color: theme.success }]}>
                {actionMsg}
              </Text>
            ) : null}
            {actionErr ? (
              <Text style={[styles.msgTxt, { color: theme.danger }]}>
                {actionErr}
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
                        getSafeStatusMeta(
                          data.latest_submission.submission_status
                        ).label
                      }
                      tone={
                        getSafeStatusMeta(
                          data.latest_submission.submission_status
                        ).tone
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

                  <View style={styles.actionRowWrap}>
                    {!data.latest_submission.ai_hidden_by_teacher &&
                    data.latest_submission.scan_id ? (
                      <AppButton
                        label="Xem XAI & PDF"
                        variant="outline"
                        compact
                        icon={<Eye size={14} color={theme.text} />}
                        onPress={() =>
                          router.push(
                            `/scan/${data.latest_submission?.scan_id}` as Href
                          )
                        }
                      />
                    ) : null}
                    {!data.latest_submission.ai_hidden_by_teacher &&
                    data.latest_submission.has_previous_version ? (
                      <AppButton
                        label={`So sánh v${data.latest_submission.version_number - 1}→v${data.latest_submission.version_number}`}
                        variant="secondary"
                        compact
                        icon={
                          <GitCompareArrows
                            size={14}
                            color={theme.secondaryText}
                          />
                        }
                        onPress={() =>
                          handleOpenDiff(data.latest_submission!.id)
                        }
                      />
                    ) : null}
                  </View>
                </Card>
              ) : null}

              {/* Upload DOCX/PDF/TXT/OCR or Paste Text directly from Phone */}
              {data.status === "open" &&
              (!data.latest_submission || data.allow_resubmit) ? (
                <Card style={styles.sectionCard}>
                  <Text style={[styles.cardTitle, { color: theme.text }]}>
                    {data.latest_submission
                      ? `Nộp lại bản chỉnh sửa (v${data.latest_submission.version_number + 1})`
                      : "Nộp bài vào thư mục đợt nộp"}
                  </Text>
                  <Text style={[styles.subMeta, { color: theme.textSub }]}>
                    Chọn tệp .DOCX / .PDF / .TXT / ảnh, chụp OCR trực tiếp hoặc
                    dán nội dung văn bản.
                  </Text>
                  <View style={styles.actionRowWrap}>
                    <AppButton
                      label="Chọn tệp"
                      loading={submittingBusy}
                      compact
                      icon={<FileUp size={15} color={theme.primaryText} />}
                      onPress={handlePickAndSubmit}
                      style={styles.flex1}
                    />
                    <AppButton
                      label="Chụp OCR"
                      variant="outline"
                      compact
                      disabled={submittingBusy}
                      icon={<Camera size={15} color={theme.text} />}
                      onPress={handleCameraSubmit}
                    />
                    <AppButton
                      label={showTextBox ? "Ẩn dán chữ" : "Dán chữ"}
                      variant="secondary"
                      compact
                      disabled={submittingBusy}
                      onPress={() => setShowTextBox((v) => !v)}
                    />
                  </View>

                  {showTextBox ? (
                    <View style={styles.textSubmitBox}>
                      <TextInput
                        value={textDraft}
                        onChangeText={setTextDraft}
                        placeholder="Dán nội dung bài làm vào đây (tối thiểu 30 ký tự)..."
                        placeholderTextColor={theme.textMuted}
                        multiline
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
                        label="Nộp văn bản trực tiếp"
                        compact
                        loading={submitTextMutation.isPending}
                        disabled={submittingBusy}
                        icon={<Send size={14} color={theme.primaryText} />}
                        onPress={handleSubmitText}
                      />
                    </View>
                  ) : null}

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

              {/* Student Version History (v1, v2...) */}
              {(data.my_submissions?.length ?? 0) > 1 ? (
                <Card style={styles.sectionCard}>
                  <Text style={[styles.cardTitle, { color: theme.text }]}>
                    Lịch sử các phiên bản đã nộp ({data.my_submissions?.length})
                  </Text>
                  {data.my_submissions?.map((v) => (
                    <View
                      key={v.id}
                      style={[
                        styles.versionRow,
                        {
                          borderColor: theme.border,
                          backgroundColor: theme.bgSubtle,
                        },
                      ]}
                    >
                      <View style={styles.flex1}>
                        <Text style={[styles.fileTxt, { color: theme.text }]}>
                          v{v.version_number} • {v.original_filename}
                        </Text>
                        <Text style={[styles.subMeta, { color: theme.textSub }]}>
                          {v.submitted_at}
                          {!v.ai_hidden_by_teacher && v.ai_probability !== null
                            ? ` • ${(v.ai_probability * 100).toFixed(1)}% AI`
                            : " • Ẩn % AI"}
                        </Text>
                      </View>
                      {!v.ai_hidden_by_teacher && v.has_previous_version ? (
                        <AppButton
                          label="Diff"
                          variant="outline"
                          compact
                          onPress={() => handleOpenDiff(v.id)}
                        />
                      ) : null}
                    </View>
                  ))}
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
                      • {p.student_a} ↔ {p.student_b} (
                      {p.similarity_pct.toFixed(1)}%)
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
                    const stMeta = getSafeStatusMeta(s.submission_status);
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
                              MSSV: {s.student_code || "--"} • v
                              {s.version_number} • {s.original_filename}
                            </Text>
                          </View>
                          <StatusBadge label={stMeta.label} tone={stMeta.tone} />
                        </View>

                        {s.is_late || s.has_bypass_warning ? (
                          <View style={styles.badgeRow}>
                            {s.has_bypass_warning ? (
                              <StatusBadge label="Anti-Bypass" tone="danger" />
                            ) : null}
                            {s.is_late ? (
                              <StatusBadge label="Nộp muộn" tone="warning" />
                            ) : null}
                          </View>
                        ) : null}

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
                            {s.has_previous_version ? (
                              <AppButton
                                label={`v${s.version_number - 1}→v${s.version_number}`}
                                variant="outline"
                                compact
                                onPress={() => handleOpenDiff(s.id)}
                              />
                            ) : null}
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
                              label={isOpen ? "Đóng" : "Duyệt"}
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
                            {reviewErr ? (
                              <Text
                                style={[styles.msgTxt, { color: theme.danger }]}
                              >
                                {reviewErr}
                              </Text>
                            ) : null}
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

              {/* Teacher: Not-Submitted Students List */}
              {(data.not_submitted_students?.length ?? 0) > 0 ? (
                <Card style={[styles.sectionCard, { marginTop: SPACING.md }]}>
                  <View style={styles.inlineRow}>
                    <Users size={15} color={theme.textSub} />
                    <Text style={[styles.cardTitle, { color: theme.text }]}>
                      Sinh viên chưa nộp bài ({data.not_submitted_students?.length})
                    </Text>
                  </View>
                  {data.not_submitted_students?.map((st) => (
                    <View
                      key={st.student_id}
                      style={[
                        styles.versionRow,
                        {
                          borderColor: theme.border,
                          backgroundColor: theme.bgSubtle,
                        },
                      ]}
                    >
                      <View style={styles.flex1}>
                        <Text style={[styles.fileTxt, { color: theme.text }]}>
                          {st.student_name}
                        </Text>
                        <Text style={[styles.subMeta, { color: theme.textSub }]}>
                          MSSV: {st.student_code || "--"} • {st.student_email}
                        </Text>
                      </View>
                      <StatusBadge label="Chưa nộp" tone="neutral" />
                    </View>
                  ))}
                </Card>
              ) : null}
            </>
          )}
        </>
      )}

      {/* Version Diff Modal (v1 -> v2) */}
      <Modal
        visible={diffModalOpen}
        transparent
        animationType="fade"
        onRequestClose={() => setDiffModalOpen(false)}
      >
        <View style={styles.modalOverlay}>
          <View
            style={[
              styles.modalCard,
              { backgroundColor: theme.card, borderColor: theme.border },
            ]}
          >
            <View style={styles.cardHeader}>
              <Text style={[styles.cardTitle, { color: theme.text }]}>
                Đối chiếu thay đổi phiên bản
              </Text>
              <Pressable
                onPress={() => setDiffModalOpen(false)}
                hitSlop={8}
                accessibilityLabel="Đóng"
              >
                <X size={20} color={theme.textSub} />
              </Pressable>
            </View>
            {diffLoading ? (
              <LoadingBlock message="Đang đối chiếu câu v1 → v2..." />
            ) : diffError ? (
              <Text style={[styles.msgTxt, { color: theme.danger }]}>
                {diffError}
              </Text>
            ) : diffData ? (
              <ScrollView style={styles.diffScroll}>
                <View style={styles.kpiRow}>
                  <Card style={styles.kpiCard}>
                    <Text style={[styles.kpiLbl, { color: theme.textSub }]}>
                      v{diffData.old_version.version_number}
                    </Text>
                    <Text style={[styles.kpiVal, { color: theme.text }]}>
                      {(diffData.old_version.ai_probability * 100).toFixed(1)}%
                    </Text>
                  </Card>
                  <Card style={styles.kpiCard}>
                    <Text style={[styles.kpiLbl, { color: theme.textSub }]}>
                      v{diffData.new_version.version_number}
                    </Text>
                    <Text style={[styles.kpiVal, { color: theme.text }]}>
                      {(diffData.new_version.ai_probability * 100).toFixed(1)}%
                    </Text>
                  </Card>
                  <Card style={styles.kpiCard}>
                    <Text style={[styles.kpiLbl, { color: theme.textSub }]}>
                      Cải thiện
                    </Text>
                    <Text style={[styles.kpiVal, { color: theme.success }]}>
                      {diffData.comparison.improved_count} câu
                    </Text>
                  </Card>
                </View>
                {diffData.comparison.diff_items.slice(0, 12).map((d, idx) => (
                  <View
                    key={idx}
                    style={[
                      styles.diffItem,
                      {
                        borderColor: theme.border,
                        backgroundColor: theme.bgSubtle,
                      },
                    ]}
                  >
                    <Text style={[styles.subMeta, { color: theme.textSub }]}>
                      {d.status}
                      {d.old_ai_pct != null && d.new_ai_pct != null
                        ? ` • ${d.old_ai_pct}% → ${d.new_ai_pct}%`
                        : ""}
                    </Text>
                    <Text style={[styles.instructions, { color: theme.text }]}>
                      {d.new_sentence || d.old_sentence || ""}
                    </Text>
                  </View>
                ))}
              </ScrollView>
            ) : null}
          </View>
        </View>
      </Modal>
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
  teacherCtrlRow: { flexDirection: "row", gap: 8 },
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
  actionRowWrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  textSubmitBox: { gap: 8 },
  versionRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    padding: 10,
    borderRadius: RADIUS.md,
    borderWidth: 1,
  },
  msgTxt: { fontSize: 12.5, fontWeight: "600" },
  kpiRow: { flexDirection: "row", gap: 8, marginBottom: SPACING.md },
  kpiCard: { flex: 1, alignItems: "center", paddingVertical: 12, gap: 4 },
  kpiLbl: { fontSize: 11.5, fontWeight: "600" },
  kpiVal: { fontSize: 18, fontWeight: "800", fontVariant: ["tabular-nums"] },
  inlineRow: { flexDirection: "row", alignItems: "center", gap: 6, flexWrap: "wrap" },
  subList: { gap: 10 },
  subCard: { gap: 10 },
  subMetricsRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
    flexWrap: "wrap",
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
  modalOverlay: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.48)",
    justifyContent: "center",
    padding: SPACING.lg,
  },
  modalCard: {
    borderRadius: RADIUS.lg,
    borderWidth: 1,
    padding: SPACING.md,
    maxHeight: "82%",
    gap: 10,
  },
  diffScroll: { maxHeight: 420 },
  diffItem: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 10,
    marginBottom: 8,
    gap: 4,
  },
});
